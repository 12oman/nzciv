"""Cities = Stats NZ functional urban areas (FUA 2026, 55), placed at their main urban centre (DATA_CONTRACTS cities.json).

Each city keeps its true position (x, y): the LINZ Gazetteer point of the city or town the FUA is named after, or of
its principal urban area (the largest Urban Rural area of its urban core). It gets one land cell for its banner, the
cell under that point, snapped to land within NEAREST_KM and nudged up to 2 rings away when a bigger city already holds
it. Counts (population, employed, workers by industry) are 2023 Census counts summed over the FUA (DECISIONS D8),
medians are the published values of the principal urban area (D5.9), growth is census 2023 ÷ 2018 on the same areas
(D5.10), and Gold is regional GDP apportioned by employee counts (D7, D8; see yields.py). For the City view each city
also gets its TAs, a hex footprint (cells where at least 4 of 7 SA2 samples are SA2s of the FUA), ranks among all
cities and its 5 nearest peers by population. Also writes nation.json and the `_gdp` interim (each region's GDP
lines, FUA parts and rest) that regions.py turns into `gdp_parts`.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict

from ..core import env
from ..core.geo import MapProjection, Shape
from ..core.hexgrid import HexGrid
from ..core.names import dual_parts, fold
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, save_interim, write_web
from . import growth as G
from .yields import (COUNT_FIELDS, FULL_TIME, GDP_BASIS, GDP_INDUSTRIES, GDP_LINES, INDUSTRIES, INDUSTRY_FIELDS,
                     PART_TIME, POP_2018_FIELD, POP_FIELD, UNEMPLOYED, YIELD_KEYS, YIELDS, apportion_gdp, economy,
                     gdp_lines, gdp_profile, largest_remainder, published_economy)

REQUIRES = ["_world", "world.json", "linz_gazetteer", "statsnz_concordance", "statsnz_fua", "census23",
            "place_summaries", "statsnz_regional_gdp", "statsnz_business_demography"]
PRODUCES = ["cities.json", "nation.json", "_gdp"]

CAPITAL_FUA = "1004"  # Wellington
FUA_CLASSES = {"1": "metropolitan", "2": "large_regional", "3": "medium_regional", "4": "small_regional"}
URBAN_CORE = "101"  # IFUA 2026 component type "Urban core"
NEAREST_KM = 40.0  # snap a city point on water to land within this distance: ceil(40 / (√3 R)) rings (5 at R 5)
FREE_RINGS = 2  # move a city off a cell a bigger city holds, up to 2 rings (17 km at R 5); banners declutter by zoom
FOOTPRINT_MAJORITY = 4  # of a cell's 7 SA2 samples
PEERS = 5
# A city shows its principal urban area's published median only when that urban area holds at least this share of
# the FUA's census population (DECISIONS D5.9, D8a): below it the urban area's median does not describe the FUA.
MEDIAN_MIN_SHARE = 0.60
# Display names where Stats NZ's FUA name lacks the official macron or names a statistical part rather than the place
# people know. `name` takes the display name; `full` keeps Stats NZ's ("Waiheke West functional urban area").
DISPLAY_NAMES = {"Kapiti Coast": "Kāpiti Coast", "Waiheke West": "Waiheke Island"}
RANK_KEYS = ["population", "gdp", "gdp_per_capita", "growth"] + YIELD_KEYS
SETTLEMENT_TYPES = ("City", "Town")
POPULATION_NOTE = ("≈ Sum of 2023 Census counts of the FUA's SA2s (SA1s where an SA2 is split between FUAs); each "
                   "count is randomly rounded to base 3, and confidential cells (counts under 6) are left out, so "
                   "worker counts can be slightly low and a small count can show as 0. Growth (2018–2023) is "
                   "built from the same rounded counts, so it is ≈ too (within about 0.3 percentage points).")


# ---------------------------------------------------------------- cells


def ring_search(grid: HexGrid, start: int, max_rings: int):
    """Yield (ring, cell) for every cell within `max_rings` steps of `start`, nearest rings first."""
    seen = {start}
    frontier = [start]
    yield 0, start
    for ring in range(1, max_rings + 1):
        nxt = []
        for c in frontier:
            for n in grid.neighbours(c):
                if n not in seen:
                    seen.add(n)
                    nxt.append(n)
                    yield ring, n
        frontier = nxt


def rings_for(grid: HexGrid, km: float) -> int:
    """Rings that reach `km` (one ring = √3 R between centres)."""
    return max(1, math.ceil(km / (math.sqrt(3) * grid.radius)))


def nearest_land(grid: HexGrid, owner: list[int], cell: int, x: float, y: float, region: int, max_rings=None):
    """Nearest NZ land cell to (x, y), preferring `region` (an owner index): the first ring with land, plus one more.
    max_rings defaults to NEAREST_KM worth of rings. Returns -1 if there is none."""
    max_rings = rings_for(grid, NEAREST_KM) if max_rings is None else max_rings
    found_ring = None
    best = None
    for ring, c in ring_search(grid, cell, max_rings):
        if found_ring is not None and ring > found_ring + 1:
            break
        if owner[c] < 0:
            continue
        found_ring = ring if found_ring is None else found_ring
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != region, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else -1


def free_cell(grid: HexGrid, owner, taken: set, cell: int, x: float, y: float, region: int, max_rings=FREE_RINGS):
    """Nearest untaken land cell within `max_rings`, preferring `region`; None if there is none."""
    best = None
    for ring, c in ring_search(grid, cell, max_rings):
        if owner[c] < 0 or c in taken:
            continue
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != region, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else None


SPLIT = "split"  # fua_of_sample value for an SA2 that lies in more than one FUA (or partly outside every FUA)


def footprints(owner: list[int], samples: list[list[int]], fua_of_sample: list[str | None],
               majority: int = FOOTPRINT_MAJORITY, point_fua=None) -> dict[str, set[int]]:
    """FUA id → NZ land cells where at least `majority` of the 7 samples lie in that FUA.

    fua_of_sample[k] is the FUA of SA2 index k (None outside any FUA). For an SA2 split between FUAs (value SPLIT),
    the sample point itself decides: point_fua(cell, j) gives the FUA under sample j of the cell (None outside), so a
    big rural SA2 that straddles an FUA edge counts on the side each point falls (DECISIONS D8). Without point_fua a
    split sample counts for no FUA."""
    out: dict[str, set[int]] = {}
    for cell, s in enumerate(samples):
        if not s or owner[cell] < 0:
            continue
        votes: dict[str, int] = {}
        for j, k in enumerate(s):
            f = fua_of_sample[k] if k >= 0 else None
            if f == SPLIT:
                f = point_fua(cell, j) if point_fua else None
            if f:
                votes[f] = votes.get(f, 0) + 1
        for f, n in votes.items():
            if n >= majority:
                out.setdefault(f, set()).add(cell)
    return out


def assign_shared(feet: dict[str, set[int]], own: dict[str, int]) -> list[int]:
    """Make every cell belong to one footprint. Each city's own banner cell joins its footprint (so no footprint is
    empty) and leaves any other city's majority footprint; a cell that is two cities' banner cell (none at R 5) stays
    in both. Returns the cells that were moved."""
    banner_of: dict[int, list[str]] = defaultdict(list)
    for fid, cell in own.items():
        banner_of[cell].append(fid)
    moved = []
    for fid, cell in own.items():
        feet.setdefault(fid, set()).add(cell)
        for other, cells in feet.items():
            if other != fid and cell in cells and other not in banner_of[cell]:
                cells.discard(cell)
                moved.append(cell)
    return moved


# ---------------------------------------------------------------- census counts


def fua_counts(sa1_geo: dict, sa1_rows: dict, sa1_cols: list, sa2_rows: dict, sa2_cols: list,
               fields=COUNT_FIELDS) -> tuple[dict, dict, dict]:
    """Sum census counts to FUAs (DECISIONS D8).

    sa1_geo: {SA1 code: (SA2 code, FUA id)} from the concordance. An SA2 whose SA1s all lie in one FUA counts with its
    published SA2 value (a confidential SA2 cell falls back to the sum of its SA1s); an SA2 split between FUAs counts
    with the sum of its SA1s in each FUA. Confidential (null) cells are left out of a sum, never replaced.

    Returns ({fua: {field: total}}, {fua: {field: cells left out}}, {"split_sa2": n, "unmatched_sa1": n}).
    """
    i1 = {f: sa1_cols.index(f) for f in fields}
    i2 = {f: sa2_cols.index(f) for f in fields if f in sa2_cols}
    by_sa2: dict[str, list[tuple[str, str]]] = defaultdict(list)  # SA2 → [(SA1, FUA)]
    unmatched = 0
    for sa1 in sa1_rows:
        geo = sa1_geo.get(sa1)
        if geo is None:
            unmatched += 1
            continue
        by_sa2[geo[0]].append((sa1, geo[1]))
    totals: dict = defaultdict(lambda: dict.fromkeys(fields, 0))
    left_out: dict = defaultdict(lambda: dict.fromkeys(fields, 0))
    split = 0
    for sa2, members in by_sa2.items():
        fuas = {f for _, f in members}
        whole = len(fuas) == 1 and sa2 in sa2_rows
        split += len(fuas) > 1
        for f in fields:
            if whole and f in i2 and sa2_rows[sa2][i2[f]] is not None:
                totals[members[0][1]][f] += sa2_rows[sa2][i2[f]]
                continue
            for sa1, fua in members:
                v = sa1_rows[sa1][i1[f]]
                if v is None:
                    left_out[fua][f] += 1
                else:
                    totals[fua][f] += v
    return dict(totals), dict(left_out), {"split_sa2": split, "unmatched_sa1": unmatched}


# ---------------------------------------------------------------- positions


def gazetteer_point(names: list[dict], wanted: str, types=SETTLEMENT_TYPES, inside=None):
    """The gazetteer row best matching `wanted` (macron- and case-insensitive, either half of a dual name), among
    rows whose feat_type is in `types`: inside the FUA first (`inside(lon, lat)`), then official, then by type order."""
    key = fold(wanted)
    best = None
    for n in names:
        if n.get("feat_type") not in types:
            continue
        if key != fold(n["name"]) and key not in {fold(p) for p in dual_parts(n["name"])}:
            continue
        score = (bool(inside and inside(n["lon"], n["lat"])), bool(n.get("official")), -types.index(n["feat_type"]))
        if best is None or score > best[0]:
            best = (score, n)
    if best and inside and not best[0][0]:
        return None  # only a namesake outside the FUA
    return best[1] if best else None


# ---------------------------------------------------------------- ranks


def add_ranks(cities: list[dict]) -> None:
    """ranks: 1 = highest among all cities, null where the value is null (cities are sorted by population,
    so ties keep population order). peers: the PEERS cities closest in population (by ratio)."""
    def value(c, key):
        if key == "gdp_per_capita":
            return c["gdp"] / c["population"] if c.get("gdp") is not None and c.get("population") else None
        if key in ("population", "gdp", "growth"):
            return c.get(key)
        return c["yields"].get(key)

    for c in cities:
        c["ranks"] = {}
    for key in RANK_KEYS:
        have = [c for c in cities if value(c, key) is not None]
        have.sort(key=lambda c: -value(c, key))  # stable: ties stay in population order
        for r, c in enumerate(have, 1):
            c["ranks"][key] = r
        for c in cities:
            c["ranks"].setdefault(key, None)
    for i, c in enumerate(cities):
        lp = math.log(c["population"])
        near = sorted((abs(math.log(o["population"]) - lp), j) for j, o in enumerate(cities) if j != i)
        c["peers"] = [cities[j]["id"] for _, j in near[:PEERS]]


# ---------------------------------------------------------------- GDP


def split_combined(lines: dict, member_weights: dict[str, dict], members: list[str]) -> dict[str, dict]:
    """Split a combined region's GDP lines (Tasman + Nelson) between `members` the way FUAs are apportioned:
    each industry line by the members' weights for that line (largest remainder to NZD 0.1 m, exact sum), taxes by
    their industry totals. A member's `gdp` is the sum of its lines; the last member's total absorbs the published
    rounding residual, so the members' totals sum to the published combined total."""
    out = {m: {} for m in members}
    keys = [k for k in GDP_LINES if k != "taxes"]
    for key in keys:
        total = lines.get(key)
        if total is None:
            for m in members:
                out[m][key] = None
            continue
        split = largest_remainder(total, [member_weights[m].get(key, 0.0) for m in members])
        for m, v in zip(members, split):
            out[m][key] = v
    if lines.get("taxes") is None:
        for m in members:
            out[m]["taxes"] = None
    else:
        ind = [sum(out[m][k] or 0 for k in keys) for m in members]
        for m, v in zip(members, largest_remainder(lines["taxes"], ind)):
            out[m]["taxes"] = v
    published = lines.get("gdp")
    for m in members:
        vals = [out[m][k] for k in GDP_LINES]
        out[m]["gdp"] = None if published is None or None in vals else sum(vals)
    if published is not None and all(out[m]["gdp"] is not None for m in members):
        out[members[-1]]["gdp"] = published - sum(out[m]["gdp"] for m in members[:-1])
    return out


def ec_weights(bd_sa2: dict, codes: list[str]) -> float:
    """Employee count of one SA2 record {code: ec} over Business Demography codes (missing code = no employees)."""
    return float(sum(bd_sa2.get(c) or 0 for c in codes))


def ec_by_sa2(bd: dict, year: int) -> dict:
    """{SA2: {code: employee count}} at February `year`: the February inside YE March `year`, the GDP year (D8).
    Raises if the Business Demography interim does not carry that February."""
    if year in (bd["year"], bd["prev_year"]):
        col = bd["cols"].index("ec" if year == bd["year"] else "ec_prev")
        return {sa2: {c: cell[col] for c, cell in rec.items()} for sa2, rec in bd["sa2"].items()}
    extra = (bd.get("ec_by_year") or {}).get(str(year))
    if not extra or not extra.get("sa2"):
        raise ValueError(f"Business Demography has no February {year} employee counts (GDP year YE March {year})")
    return extra["sa2"]


def apportion_all(gdp_src: dict, year: int, regions_of: dict, sa2_fua_share: dict, bd: dict,
                  pop_by_region_fua: dict) -> dict:
    """Every region's GDP lines (YE March `year`), split to FUAs (D7, D8). Returns the `_gdp` interim data."""
    ystr = str(year)
    # Weights by region: {regc: {line: {fua or None: weight}}}; None is the region's non-FUA part.
    w: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    for sa2, rec in ec_by_sa2(bd, year).items():
        regc = regions_of.get(sa2)
        if regc is None:
            continue
        shares = sa2_fua_share.get(sa2) or {None: 1.0}
        for key, (_, _, codes) in GDP_LINES.items():
            if not isinstance(codes, list):
                continue
            ec = ec_weights(rec, codes)
            if ec:
                for fua, s in shares.items():
                    w[regc][key][fua] += ec * s
    for (regc, fua), pop in pop_by_region_fua.items():
        w[regc]["owner_occupied"][fua] += pop

    def region_lines(src: dict) -> dict:
        lines = gdp_lines((src.get("by_industry") or {}).get(ystr)) or dict.fromkeys(GDP_LINES)
        lines["gdp"] = (src.get("gdp") or {}).get(ystr)
        return lines

    out_regions = {}
    combined = {}
    for code, src in gdp_src["regions"].items():
        lines = region_lines(src)
        if src.get("combined"):
            members = list(src["members"])
            mw = {m: {k: sum(v.values()) for k, v in w[m].items()} for m in members}
            parts = split_combined(lines, mw, members)
            combined[code] = {"members": members, "name": src.get("name"), "lines": lines}
            for m in members:
                out_regions[m] = {"lines": parts[m], "estimated": True, "combined": code}
        else:
            out_regions[code] = {"lines": lines, "estimated": False, "combined": None}
    for regc, rec in out_regions.items():
        weights = {k: {f: v for f, v in fw.items() if f is not None} for k, fw in w[regc].items()}
        totals = {k: sum(fw.values()) for k, fw in w[regc].items()}
        parts, rest = apportion_gdp(rec["lines"], weights, totals)
        rec["parts"] = parts
        rec["rest"] = rest
    nation = region_lines(gdp_src["nation"])
    return {"year": year, "unit": "nzd", "basis": GDP_BASIS, "regions": out_regions, "combined": combined,
            "nation": nation, "keys": list(GDP_LINES), "ec_year": year}


# ---------------------------------------------------------------- build


def build() -> None:
    world = load_interim("_world")
    wjson = json.loads((WEB_DATA / "world.json").read_text())
    gaz = load_interim("linz_gazetteer")["names"]
    conc = load_interim("statsnz_concordance")
    fua_src = load_interim("statsnz_fua")["fuas"]
    c23_payload = load_interim_payload("census23")
    c23 = c23_payload["data"]
    ps = load_interim("place_summaries")
    gdp_payload = load_interim_payload("statsnz_regional_gdp")
    gdp_src = gdp_payload["data"]
    bd = load_interim("statsnz_business_demography")
    proj = MapProjection(**world["projection"])
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    region_index = {r["code"]: i for i, r in enumerate(wjson["regions"])}
    abbr_of = {r["code"]: r["abbr"] for r in wjson["regions"]}
    fua_ids = {f["code"] for f in fua_src}

    # SA1 → (SA2, FUA), and the geography the SA1 populations give.
    I = {k: i for i, k in enumerate(conc["sa1_cols"])}
    sa1_geo = {}
    sa1_info = {}
    for row in conc["sa1"]:
        sa1_geo[row[0]] = (row[I["sa2"]], row[I["fua"]])
        sa1_info[row[0]] = row
    sa1_cols, sa1_rows = c23["sa1"]["cols"], c23["sa1"]["rows"]
    sa2_cols, sa2_rows = c23["sa2"]["cols"], c23["sa2"]["rows"]
    totals, left_out, stats = fua_counts(sa1_geo, sa1_rows, sa1_cols, sa2_rows, sa2_cols)

    ipop = sa1_cols.index(POP_FIELD)
    pop_by_fua_region: dict = defaultdict(lambda: defaultdict(float))
    pop_by_fua_ta: dict = defaultdict(lambda: defaultdict(float))
    pop_by_fua_ur: dict = defaultdict(lambda: defaultdict(float))  # urban-core URs only
    pop_by_sa2_fua: dict = defaultdict(lambda: defaultdict(float))
    pop_by_region_fua: dict = defaultdict(float)
    for sa1, vals in sa1_rows.items():
        row = sa1_info.get(sa1)
        if row is None:
            continue
        pop = vals[ipop] or 0
        fua, regc, sa2 = row[I["fua"]], row[I["regc"]], row[I["sa2"]]
        pop_by_sa2_fua[sa2][fua] += pop
        key_fua = fua if fua in fua_ids else None
        pop_by_region_fua[(regc, key_fua)] += pop
        if fua in fua_ids:
            pop_by_fua_region[fua][regc] += pop
            pop_by_fua_ta[fua][row[I["ta"]]] += pop
            if row[I["ifua"]] == URBAN_CORE:
                pop_by_fua_ur[fua][row[I["ur"]]] += pop

    # SA2 → FUA shares (by SA1 population; an SA2 without people goes to its main FUA by land area).
    sa2_main = conc["sa2_main"]
    sa2_fua_share = {}
    for sa2, m in sa2_main.items():
        pops = pop_by_sa2_fua.get(sa2) or {}
        tot = sum(pops.values())
        if tot > 0:
            sh = {(f if f in fua_ids else None): p / tot for f, p in pops.items() if p > 0}
        else:
            sh = {(m["fua"] if m["fua"] in fua_ids else None): 1.0}
        merged: dict = defaultdict(float)
        for f, s in sh.items():
            merged[f] += s
        sa2_fua_share[sa2] = dict(merged)
    regions_of = {sa2: m["regc"] for sa2, m in sa2_main.items()}

    # GDP: every region's lines split to FUAs.
    gdp_year = gdp_src["industry_year"]
    gdp_all = apportion_all(gdp_src, gdp_year, regions_of, sa2_fua_share, bd, pop_by_region_fua)

    # Footprints: the 7 SA2 samples of each land cell. An SA2 wholly in one FUA (or outside all) votes for it; for an
    # SA2 split between FUAs (or partly outside every FUA) the sample point is tested against the FUA polygons.
    fuas_of_sa2: dict = defaultdict(set)
    for row in conc["sa2"]:
        fuas_of_sa2[row[0]].add(row[5] if row[5] in fua_ids else None)
    fua_of_sample = []
    for code in world["sa2s"]:
        fs = fuas_of_sa2.get(code) or {(sa2_main.get(code) or {}).get("fua")}
        fs = {f if f in fua_ids else None for f in fs}
        fua_of_sample.append(SPLIT if len(fs) > 1 else next(iter(fs)))
    fua_shapes = [(f["code"], Shape([[proj(lon, lat) for lon, lat in r] for r in f["rings"]]))
                  for f in fua_src if f.get("rings")]
    offsets = [(0.0, 0.0)] + [(0.6 * grid.radius * math.cos(math.radians(60 * k - 30)),
                               0.6 * grid.radius * math.sin(math.radians(60 * k - 30))) for k in range(6)]

    def point_fua(cell: int, j: int):
        cx, cy = grid.center(*grid.col_row(cell))
        x, y = cx + offsets[j][0], cy + offsets[j][1]
        return next((fid for fid, sh in fua_shapes if sh.contains(x, y)), None)

    feet = footprints(owner, world["sa2_samples"], fua_of_sample, point_fua=point_fua)

    ur_names = {code: rec["name"] for code, rec in ps["levels"]["UR"].items()}
    ur_vals = ps["levels"]["UR"]
    have_ade = env.has("STATSNZ_ADE_KEY")

    cities = []
    placed_by = defaultdict(list)
    no_median, no_growth = [], defaultdict(list)
    for f in fua_src:
        fid = f["code"]
        t = totals.get(fid)
        if not t or not t[POP_FIELD]:
            print(f"    ! FUA {fid} {f['name']}: no census population, skipped")
            continue
        regs = sorted(pop_by_fua_region[fid].items(), key=lambda kv: -kv[1])
        tas = [ta for ta, _ in sorted(pop_by_fua_ta[fid].items(), key=lambda kv: -kv[1]) if ta != "999"]
        main_region = regs[0][0]

        # Principal urban area: the largest Urban Rural area of the urban core.
        urs = sorted(pop_by_fua_ur[fid].items(), key=lambda kv: -kv[1])
        ur = urs[0][0] if urs else None
        ur_name = ur_names.get(ur)

        # Position.
        shape = Shape(f["rings"]) if f.get("rings") else None
        inside = shape.contains if shape else None
        pt = gazetteer_point(gaz, f["name"], inside=inside)
        how = "FUA name"
        if pt is None and ur_name:
            pt = gazetteer_point(gaz, ur_name, ("City", "Town", "Suburb", "Locality", "Village"), inside=inside)
            how = "principal urban area name"
        if pt is not None:
            x, y = proj(pt["lon"], pt["lat"])
        else:
            pts = [grid.center(*grid.col_row(c)) for c in sorted(feet.get(fid, ()))] or [proj(*f["rings"][0][0])]
            x, y = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
            how = "footprint centroid"
        placed_by[how].append(f["name"])

        # Counts, medians, growth, GDP.
        jobs = {k: int(t[fld]) for k, fld in INDUSTRY_FIELDS.items()}
        ur_share = (urs[0][1] / t[POP_FIELD]) if urs and t[POP_FIELD] else 0.0
        med = ur_vals.get(ur, {}).get("values", {}) if ur and ur_share >= MEDIAN_MIN_SHARE else {}
        income = (med.get("median_household_income") or {}).get("2023")
        rent = (med.get("median_rent") or {}).get("2023")
        core = None
        if income is None and rent is None:
            no_median.append(f"{f['name']} ({ur_name} {ur_share:.0%})")
            # Below the rule, the urban core's own published medians are kept apart, labelled as that urban area's
            # (D5.9: never the FUA's, never averaged), so the UI can show them as such instead of a bare blank.
            cv = ur_vals.get(ur, {}).get("values", {}) if ur else {}
            ci = (cv.get("median_household_income") or {}).get("2023")
            cr = (cv.get("median_rent") or {}).get("2023")
            if ci is not None or cr is not None:
                core = {"area": ur_name, "share": round(ur_share, 3), "median_income": ci, "median_rent": cr,
                        "year": 2023,
                        "note": f"Stats NZ's published 2023 Census medians for the {ur_name} urban area, which holds "
                                f"{ur_share:.1%} of this FUA's people (under the {MEDIAN_MIN_SHARE:.0%} rule, so they "
                                "are not the FUA's medians)."}
        g = G.rate(t[POP_FIELD], t[POP_2018_FIELD])
        why = None
        if g is None:
            why = f"|growth| > {G.MAX_GROWTH:.0%} (sanity cap)" if t[POP_2018_FIELD] else "no 2018 population"
            no_growth[why].append(f["name"])
        lines = {k: 0 for k in GDP_LINES}
        total, null_lines = 0, set()
        for regc, _ in regs:
            part = (gdp_all["regions"].get(regc) or {}).get("parts", {}).get(fid)
            if part is None:
                continue
            for k in GDP_LINES:
                if part.get(k) is None:
                    null_lines.add(k)
                else:
                    lines[k] += part[k]
            total = None if total is None or part.get("gdp") is None else total + part["gdp"]
        by = {k: (None if k in null_lines else v) for k, v in lines.items()}
        gdp = gdp_profile(by, total if total else None, gdp_year, estimated=list(GDP_LINES))
        econ = economy(int(t[POP_FIELD]), jobs, int(t[FULL_TIME]), int(t[PART_TIME]), int(t[UNEMPLOYED]), gdp,
                       income, rent,
                       f"urban core {ur_name} ({ur_share:.0%} of the FUA's people)" if ur_name else None)
        cities.append({
            "id": fid,
            "name": DISPLAY_NAMES.get(f["name"], f["name"]),
            "full": f"{f['name']} functional urban area ({f['class_name']})",
            "regions": [abbr_of[r] for r, _ in regs if r in abbr_of],
            "fua_class": FUA_CLASSES[f["class"]],
            "fua_class_name": f["class_name"],
            "capital": fid == CAPITAL_FUA,
            "x": round(x, 1),
            "y": round(y, 1),
            "cell": grid.cell_at(x, y),
            "_region": region_index.get(main_region, -1),
            **econ,
            "median_core": core,
            "population_note": POPULATION_NOTE,
            "gdp_basis": GDP_BASIS,
            "growth": g,
            "growth_years": G.GROWTH_YEARS,
            "growth_note": why,
            "tas": tas,
            "pop_series": None,
        })
    cities.sort(key=lambda c: -c["population"])

    # Banner cells: on NZ land, one city per cell where possible (bigger cities choose first).
    taken: set[int] = set()
    snapped, moved, shared = [], [], []
    for c in cities:
        region = c.pop("_region")
        cell = c["cell"]
        if cell < 0 or owner[cell] < 0:
            cell = nearest_land(grid, owner, max(cell, 0), c["x"], c["y"], region)
            snapped.append(c["name"])
        if cell in taken:
            alt = free_cell(grid, owner, taken, cell, c["x"], c["y"], region)
            if alt is None:
                shared.append(c["name"])
            else:
                cell = alt
                moved.append(c["name"])
        taken.add(cell)
        c["cell"] = cell
    own_only = [c["name"] for c in cities if not feet.get(c["id"])]
    moved_cells = assign_shared(feet, {c["id"]: c["cell"] for c in cities})
    for c in cities:
        c["footprint"] = sorted(feet[c["id"]])
    add_ranks(cities)

    print(f"    {len(cities)} cities (FUA 2026); SA2s split between FUAs: {stats['split_sa2']}; "
          f"census SA1s without a 2026 concordance row: {stats['unmatched_sa1']}")
    for label, items in (
        *((f"placed by {how}", names) for how, names in placed_by.items()),
        ("snapped off water cells", snapped),
        ("moved to a free neighbouring cell", moved),
        ("still sharing a cell", shared),
        ("with a one-hex footprint (no cell with a sample majority)", own_only),
        ("banner cells taken out of a neighbour's footprint", [str(x) for x in moved_cells]),
        (f"without a median (principal urban area under {MEDIAN_MIN_SHARE:.0%} of the FUA, or unpublished)",
         no_median),
        *((f"without growth: {why}", names) for why, names in sorted(no_growth.items())),
    ):
        if items:
            print(f"    {len(items)} {label}: {', '.join(items[:8])}{' …' if len(items) > 8 else ''}")
    left = defaultdict(int)
    for fid, d in left_out.items():
        if fid in fua_ids:
            for k, v in d.items():
                left[k] += v
    if any(left.values()):
        print(f"    confidential SA1 cells left out of FUA sums: {sum(left.values())} "
              f"(population {left[POP_FIELD]}, employed {left[FULL_TIME] + left[PART_TIME]})")
    if have_ade:
        print("    STATSNZ_ADE_KEY is set, but the ADE FUA estimates source is not built yet: pop_series stays null")

    # Nation (place_summaries "NZ" row; GDP from the published national lines).
    nz = published_economy(ps["levels"]["NZ"]["NZ"])
    nat_lines = gdp_all["nation"]
    nation = economy(nz["population"], nz["jobs"], nz["full_time"], nz["part_time"], nz["unemployed"],
                     gdp_profile({k: nat_lines.get(k) for k in GDP_LINES}, nat_lines.get("gdp"), gdp_year),
                     nz["median_income"], nz["median_rent"], "New Zealand")
    nation["growth"] = G.published_growth(ps["levels"]["NZ"]["NZ"]["values"].get("curp"))
    nation["growth_years"] = G.GROWTH_YEARS
    nation["growth_note"] = None

    save_interim("_gdp", gdp_all)
    write_web("cities.json", cities)
    write_web("nation.json", {
        "vintage": "2023 Census",
        "year": G.END_YEAR,
        "gdp_vintage": f"Stats NZ regional GDP (release for YE March {gdp_src['year']}), YE March {gdp_year} "
                       f"with industry detail",
        "gdp_year": gdp_year,
        "growth_vintage": "2018 and 2023 Censuses (2023 SA2 boundaries)",
        "growth_years": G.GROWTH_YEARS,
        "currency": "NZD",
        "rent_period": "week",
        "locale": "en-NZ",
        "nation": nation,
        "yields": YIELDS,
        "industries": {k: label for k, (_, label) in INDUSTRIES.items()},
        "gdp_industries": GDP_INDUSTRIES,
    })
