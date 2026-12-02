"""Territorial authorities: one row per TA on the map for the Explorer table (DATA_CONTRACTS tas.json; was
counties.py in usaciv; PORT_PLAN §5.6).

The metrics come from Stats NZ's published TA values (2023 Census place summaries, TA rows; Auckland is TA 076, the
same area as Auckland Region, and its local boards are not used), computed with the same formulas as the lenses
(lenses.unit_metrics). A field read straight from one published value says so (PUB); a derived one (a median decile
of published counts, a sum or ratio of published percentages, the largest of published counts) says it is derived
(DERIVED). Land area is Stats NZ LAND_AREA_SQ_KM; land-cover shares are averaged over the TA's hex
samples; `fua` is the functional urban area holding most of the TA's people; `quakes` uses the same helper and rule as
the quakes lens.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web
from . import lenses as L

REQUIRES = ["_world", "world.json", "cities.json", "place_summaries", "statsnz_boundaries", "statsnz_concordance",
            "census23", "geonet_quakes"]
PRODUCES = ["tas.json"]

LAND = {  # column → (_world pct keys, label, description)
    "forest": (["forest"], "Forest", "Share of the TA's land in forest (LCDB 54, 64, 68, 69, 71)"),
    "indigenous": (["indigenous"], "Native forest", "Share of the TA's land in indigenous forest (LCDB 54 + 69)"),
    "crop": (["crop"], "Cropland", "Share of the TA's land in cropping or horticulture (LCDB 30 + 33)"),
    "pasture": (["pasture"], "Pasture", "Share of the TA's land in exotic grassland (LCDB 40 + 41)"),
    "developed": (["developed"], "Built-up", "Share of the TA's land that is built-up (LCDB 1 + 5)"),
}
LAND_TAIL = (", averaged over the hex samples that fall in the TA (each hex's LCDB v6.0 share counted once per "
             "sample). ≈ at hex scale.")
PUB = " Stats NZ's published TA value (2023 Census place summaries)."
DERIVED = {  # columns computed here from published TA figures (Stats NZ publishes no such TA value)
    "deprivation": " Derived from Stats NZ's published TA counts (2023 Census place summaries); Stats NZ publishes no "
                   "TA NZDep decile.",
    "overseas_born": " Derived from Stats NZ's published TA percentages (2023 Census place summaries): a sum of eight "
                     "rounded percentages.",
    "degree": " Derived from Stats NZ's published TA percentages (2023 Census place summaries): a sum of four rounded "
              "percentages.",
    "religion": " Derived from Stats NZ's published TA percentages (2023 Census place summaries): a ratio of rounded "
                "percentages.",
    "largest_religion": " Derived from Stats NZ's published TA counts (2023 Census place summaries).",
}
COLUMNS = ["code", "name", "region", "regions", "population", "land_km2", "density", "income", "rent", "deprivation",
           "median_age", "overseas_born", "degree", "internet", "homeownership", "te_reo", "maori_descent",
           "no_vehicle", "forest", "indigenous", "crop", "pasture", "developed", "fua", "cell",
           "religion", "largest_religion", "quakes"]
# column → lens id whose formula and caveat it shares
LENS_OF = {"income": "income", "rent": "rent", "deprivation": "deprivation", "median_age": "age",
           "overseas_born": "overseas_born", "degree": "degree", "internet": "internet",
           "homeownership": "homeownership", "te_reo": "te_reo", "maori_descent": "maori_descent",
           "no_vehicle": "no_vehicle", "religion": "religion", "largest_religion": "largest_religion"}


TA_MEDIAN_NOTE = "Noise-protected median published by Stats NZ for the TA; never recomputed or averaged."
# TA wording of the lens recipes that talk about hexes.
TA_RECIPE = {
    "deprivation": "NZDep2023 (University of Otago) decile of the TA's middle resident: the median decile of Stats "
                   "NZ's published counts of the TA's residents living in SA1s of each NZDep2023 decile",
    "largest_religion": "The religious affiliation other than Christian with the most usual residents in the TA, over "
                        "Stats NZ's published counts by religious affiliation (Judaism, Spiritualism and New Age, and "
                        "other religions grouped as 'other'); null where no such affiliation is counted. 'Largest' "
                        "can be a plurality of a small share",
}


def _field(key, label, fmt, unit, higher_is, source, description):
    return {"key": key, "label": label, "format": fmt, "unit": unit, "higher_is": higher_is, "source": source,
            "description": description}


def fields() -> list[dict]:
    f = {
        "code": _field("code", "Code", "text", None, "neutral", "statsnz_boundaries", "Stats NZ TA 2025 code (3 digits)."),
        "name": _field("name", "Territorial authority", "text", None, "neutral", "statsnz_boundaries",
                       "TA name as Stats NZ publishes it, with macrons where the official place name has them (Whangārei, "
                       "Taupō, Whakatāne, Kaikōura, Kāpiti, Manawatū, Rangitīkei)."),
        "region": _field("region", "Region", "text", None, "neutral", "statsnz_concordance",
                         "ISO abbreviation of the region holding the TA's largest land part (Stats NZ SA2 land areas)."),
        "regions": _field("regions", "Regions", "text", None, "neutral", "statsnz_concordance",
                          "Every region the TA's land touches, largest part first (a list)."),
        "population": _field("population", "Population", "int", "people", "neutral", "place_summaries",
                             "Census usually resident population count, 2023 (randomly rounded)." + PUB),
        "land_km2": _field("land_km2", "Land area", "km2", "km²", "neutral", "statsnz_boundaries",
                           "Land area (Stats NZ LAND_AREA_SQ_KM, TA 2025)."),
        "density": _field("density", "Density", "float", "people / km²", "neutral", "place_summaries",
                          "Usual residents per km² of land: census usually resident population ÷ land area."),
        "fua": _field("fua", "Urban area", "text", None, "neutral", "statsnz_concordance",
                      "cities.json id of the functional urban area holding the largest share of the TA's people "
                      "(2023 Census SA1 counts on the 2026 concordance); null if most live outside any FUA."),
        "cell": _field("cell", "Map hex", "int", None, "neutral", "statsnz_boundaries",
                       "A representative land hex: the TA's own hex (world.json ta) nearest the centroid of its "
                       "largest polygon part, so a TA smaller than a hex can still be found on the map."),
        "quakes": _field("quakes", "Earthquakes", "int", "events", "bad", "geonet_quakes",
                         f"{L.QUAKE_RULE} with an epicentre inside the TA's Stats NZ polygon (its land and sea to "
                         "12 nautical miles); 0 = none (a real zero). " + L.QUAKES_NOTE),
    }
    for col, lid in LENS_OF.items():
        kind, meta = L.CENSUS[lid]
        fmt = "text" if kind == "category" else meta["format"]
        note = meta["note"].replace(L.MEDIAN_NOTE, TA_MEDIAN_NOTE) if kind == "median" else meta["note"]
        desc = TA_RECIPE.get(lid, meta["recipe"]) + "." + DERIVED.get(col, PUB) + " " + note
        if kind == "category":
            desc += " Values: " + "; ".join(f"{c['id']} = {c['name']}" for c in L.RELIGION_CATEGORIES) + "."
        f[col] = _field(col, meta["name"], fmt, meta["unit"], meta["higher_is"], "place_summaries", desc)
        if meta.get("maori_caveat"):
            f[col]["maori_caveat"] = meta["maori_caveat"]
    for col, (_, label, desc) in LAND.items():
        f[col] = _field(col, label, "pct", "share of land", "neutral", "lcdb", desc + LAND_TAIL)
    return [f[c] for c in COLUMNS]


def _round(v, fmt):
    if v is None:
        return None
    if fmt == "pct":
        return round(v, 4)
    if fmt in ("int", "nzd"):
        return int(round(v))
    return round(v, 1)


def ta_regions(conc: dict, region_abbr: dict) -> dict[str, list[str]]:
    """TA code → region abbrs by land area (largest first), from the SA2 concordance rows."""
    cols = conc["sa2_cols"]
    ti, ri, li = cols.index("ta"), cols.index("regc"), cols.index("land_km2")
    land = defaultdict(Counter)
    for row in conc["sa2"]:
        land[row[ti]][row[ri]] += row[li] or 0
    out = {}
    for ta, by in land.items():
        ordered = sorted(by, key=lambda r: (-by[r], r))
        out[ta] = [region_abbr[r] for r in ordered if r in region_abbr and (by[r] > 0 or r == ordered[0])]
    return out


def ta_fua(conc: dict, census: dict, city_ids: set) -> dict[str, str | None]:
    """TA code → the cities.json FUA holding most of its people (SA1 census counts), or None."""
    cols = conc["sa1_cols"]
    si, ti, fi = cols.index("sa1"), cols.index("ta"), cols.index("fua")
    ccols = census["sa1"]["cols"]
    pi = ccols.index("VAR_1_3")  # census usually resident population 2023
    rows = census["sa1"]["rows"]
    pop = defaultdict(Counter)
    for r in conc["sa1"]:
        rec = rows.get(r[si])
        p = rec[pi] if rec else None
        if p:
            pop[r[ti]][r[fi]] += p
    out = {}
    for ta, by in pop.items():
        top = max(by, key=lambda f: (by[f], f))
        out[ta] = top if top in city_ids else None
    return out


def build() -> None:
    world = load_interim("_world")
    wj = json.loads((WEB_DATA / "world.json").read_text())
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    ps = load_interim_payload("place_summaries")
    ta_rows = ps["data"]["levels"]["TA"]
    bounds = load_interim("statsnz_boundaries")
    conc = load_interim("statsnz_concordance")
    census = load_interim("census23")
    proj, grid = MapProjection(**world["projection"]), HexGrid(**world["grid"])
    owner, pct, cover = world["owner"], world.get("pct"), world.get("cover")
    tas = world["tas"]
    names = {t["code"]: t["name"] for t in wj["tas"]}
    region_abbr = {r["code"]: r["abbr"] for r in wj["regions"]}
    btas = {t["code"]: t for t in bounds["tas"]}
    regions_of = ta_regions(conc, region_abbr)
    fua_of = ta_fua(conc, census, {c["id"] for c in cities})

    # Land shares over each TA's samples.
    land_sum = [Counter() for _ in tas]
    land_n = Counter()
    if pct and cover:
        for cell, s in enumerate(world["ta_samples"]):
            if not s or not cover[cell] or owner[cell] < 0:
                continue
            for k in s:
                if k < 0:
                    continue
                land_n[k] += 1
                for col, (keys, _, _) in LAND.items():
                    land_sum[k][col] += sum(pct[p][cell] for p in keys)

    # Representative cell: the TA's own hex nearest its largest part's centroid.
    own = defaultdict(list)
    for i, k in enumerate(world["ta"]):
        if k >= 0 and owner[i] >= 0:
            own[k].append(i)

    def rep_cell(k: int, code: str):
        c = L.largest_part_centroid(proj, (btas.get(code) or {}).get("rings"))
        if c is None:
            return None
        cands = own.get(k)
        if cands:
            return min(cands, key=lambda i: math.dist(grid.center(*grid.col_row(i)), c))
        cell = L.place_point(grid, owner, *c)
        return cell if cell >= 0 else None

    quakes = None
    try:
        q = load_interim("geonet_quakes")
        quakes = L.quakes_per_ta([(btas.get(c) or {}).get("rings") or [] for c in tas], L.quake_events(q))
    except FileNotFoundError:
        print("    ! interim geonet_quakes missing: quakes column is null")

    fs = fields()
    fmt = {f["key"]: f["format"] for f in fs}
    rows = []
    for k, code in enumerate(tas):
        vals = (ta_rows.get(code) or {}).get("values")
        m = L.unit_metrics(vals) or {}
        pop = m.get("pop")
        area = (btas.get(code) or {}).get("land_km2")
        regs = regions_of.get(code) or []
        row = {
            "code": code, "name": names.get(code) or (btas.get(code) or {}).get("name"),
            "region": regs[0] if regs else None, "regions": regs,
            "population": pop, "land_km2": round(area, 1) if area else None,
            "density": round(pop / area, 1) if pop is not None and area else None,
            "fua": fua_of.get(code), "cell": rep_cell(k, code),
            "quakes": quakes[k] if quakes else None,
        }
        for col, lid in LENS_OF.items():
            v = m.get(lid)
            if col == "largest_religion":
                row[col] = L.RELIGION_CATEGORIES[v]["id"] if v is not None else None
            else:
                row[col] = _round(v, fmt[col])
        for col in LAND:
            row[col] = round(land_sum[k][col] / land_n[k] / 100, 4) if land_n[k] else None
        rows.append([row[c] for c in COLUMNS])

    write_web("tas.json", {"vintage": "2023 Census", "fields": fs, "columns": COLUMNS, "rows": rows})
    multi = sum(1 for r in rows if len(r[COLUMNS.index("regions")]) > 1)
    in_fua = sum(1 for r in rows if r[COLUMNS.index("fua")])
    print(f"    {len(rows)} TAs, {multi} spanning regions, {in_fua} with a cities.json FUA; "
          f"population {sum(r[COLUMNS.index('population')] or 0 for r in rows):,}")


MAORI_COLUMNS = ("te_reo", "maori_descent", "largest_religion")
FORMATS = {"int", "float", "pct", "nzd", "years", "text", "km2"}


def check(web_dir) -> list[tuple[str, str]]:
    """tas.json: shape, one row per world.json TA in order, published populations, ranges, Māori caveats."""
    from pathlib import Path

    path = Path(web_dir) / "tas.json"
    if not path.exists():
        return [("NOTE", "tas.json missing (optional until built)")]
    doc = json.loads(path.read_text())
    out = []
    for key in ("vintage", "fields", "columns", "rows"):
        if key not in doc:
            return [("FAIL", f"tas.json: missing {key}")]
    cols, fs, rows = doc["columns"], doc["fields"], doc["rows"]
    if cols != COLUMNS:
        out.append(("FAIL", f"tas.json columns must be {COLUMNS}"))
        return out
    if [f.get("key") for f in fs] != cols:
        out.append(("FAIL", "tas.json fields[j].key must equal columns[j]"))
    for f in fs:
        if f.get("format") not in FORMATS or not f.get("description"):
            out.append(("FAIL", f"tas.json field {f.get('key')}: format in {sorted(FORMATS)} and a description required"))
        cav = f.get("maori_caveat")
        if f.get("key") in MAORI_COLUMNS and (not isinstance(cav, str) or "Te Kāhui Raraunga" not in cav
                                              or cav not in (f.get("description") or "")):
            out.append(("FAIL", f"tas.json field {f.get('key')}: Māori data columns carry maori_caveat (naming Te Kāhui "
                                "Raraunga), contained in the description"))
        if "Derived from" in (f.get("description") or "") and PUB.strip() in (f.get("description") or ""):
            out.append(("FAIL", f"tas.json field {f.get('key')}: a derived value is not 'Stats NZ's published TA value'"))
    wpath = Path(web_dir) / "world.json"
    world = json.loads(wpath.read_text()) if wpath.exists() else None
    ix = {c: j for j, c in enumerate(cols)}
    if world:
        codes = [t["code"] for t in world.get("tas", [])]
        if [r[0] for r in rows] != codes:
            out.append(("FAIL", f"tas.json rows must follow world.json tas order ({len(codes)} TAs), got {len(rows)}"))
        abbrs = {r["abbr"] for r in world.get("regions", [])}
        n = len(world.get("owner", []))
        for r in rows:
            if r[ix["region"]] not in abbrs or not r[ix["regions"]] or r[ix["regions"]][0] != r[ix["region"]] \
                    or any(a not in abbrs for a in r[ix["regions"]]):
                out.append(("FAIL", f"tas.json {r[0]}: region/regions must be region abbrs, largest first"))
            c = r[ix["cell"]]
            if c is not None and not (isinstance(c, int) and 0 <= c < n and world["owner"][c] >= 0):
                out.append(("FAIL", f"tas.json {r[0]}: cell must be an NZ land cell"))
    for r in rows:
        if len(r) != len(cols):
            out.append(("FAIL", f"tas.json {r[0]}: row length {len(r)} != {len(cols)}"))
            continue
        for f in fs:
            v = r[ix[f["key"]]]
            if v is None:
                continue
            if f["format"] == "pct" and not (isinstance(v, (int, float)) and 0 <= v <= 1):
                out.append(("FAIL", f"tas.json {r[0]} {f['key']}: pct must be a 0..1 fraction, got {v!r}"))
        dep = r[ix["deprivation"]]
        if dep is not None and not (isinstance(dep, int) and 1 <= dep <= 10):
            out.append(("FAIL", f"tas.json {r[0]}: deprivation must be a decile 1..10"))
        lr = r[ix["largest_religion"]]
        if lr is not None and lr not in {c["id"] for c in L.RELIGION_CATEGORIES}:
            out.append(("FAIL", f"tas.json {r[0]}: unknown largest_religion {lr!r}"))
        q = r[ix["quakes"]]
        if q is not None and not (isinstance(q, int) and q >= 0):
            out.append(("FAIL", f"tas.json {r[0]}: quakes must be a non-negative integer"))
        if r[ix["population"]] == 0:
            out.append(("WARN", f"tas.json {r[0]}: population 0 (a stand-in for unknown?)"))
    akl = next((r for r in rows if r[0] == "076"), None)
    if akl is None:
        out.append(("FAIL", "tas.json: Auckland (076) must be one TA row"))
    if not any(lv == "FAIL" for lv, _ in out):
        pop = sum(r[ix["population"]] or 0 for r in rows)
        multi = [r[0] for r in rows if len(r[ix["regions"]]) > 1]
        nulls = {c: sum(1 for r in rows if r[ix[c]] is None) for c in cols}
        out.append(("PASS", f"tas.json: {len(rows)} TAs, population {pop:,}, {len(multi)} spanning regions; null "
                            f"cells: {({c: n for c, n in nulls.items() if n}) or 'none'}"))
    return out
