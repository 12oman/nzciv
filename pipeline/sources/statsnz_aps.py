"""Stats NZ Agricultural Production Statistics (APS): 2022 final (census year) results by region and territorial
authority, plus the latest annual (survey-year) livestock numbers by region.

Two keyless xlsx workbooks (CC BY 4.0), read with ``_resource_util.xlsx_rows``:

* ``2022 final``  "Agricultural production statistics: Year to June 2022 (final) – results by region, territorial
  authority, and farm type" (revised, published 3 May 2024). Table 1 is by region (16 regions + Chatham Islands +
  island and NZ totals), Table 2 by territorial authority (67 TAs, Auckland being one, + island and NZ totals),
  Table 3 by farm type (not used). Wide layout: rows "Linecode" / "Description" / "Unit" head 221 line columns
  (``lc7193`` TOTAL dairy cattle, …), then one row per area. 2022 was an agricultural *census* year.
* ``2025 annual`` "Agricultural production statistics: Year to June 2025". Table 1 "Selected livestock numbers, by
  region": total sheep, dairy cattle, beef cattle and deer at 30 June 2024 and 2025, published in thousands. 2024 and
  2025 were *survey* years (sample estimates); there is no TA breakdown in a survey year.

Areas are published by name only (no codes, and without macrons in 2022). Names are mapped to the REGC 2025 and TA 2025
codes used in world.json through the tables below; an unknown area name is an error, so a renamed area is noticed.

Confidentiality. In the 2022 tables Stats NZ applied input perturbation (noise added to each farm's data), so small
values are perturbed and parts do not sum exactly to totals. ``S`` means suppressed: it becomes None (never 0), as do
the other house sentinels. In the 2025 workbook ``-`` means "nil or zero" (a published zero, kept as 0) and ``S`` is
suppressed; Nelson's 2025 values are all suppressed because their sampling error could not be calculated.

Plantation forest (lc6009) is the farm-survey area of exotic plantations on surveyed farms: it undercounts large
corporate forests, so builders must mark it ≈ (PORT_PLAN §4).
"""

from __future__ import annotations

import re
import unicodedata

from ..core.source import Source, SourceInfo
from ._resource_util import download_checked, xlsx_rows

BASE = "https://www.stats.govt.nz/assets/Uploads/Agricultural-production-statistics/"
URL_2022 = (BASE + "Agricultural-production-statistics-Year-to-June-2022-final/Download-data/"
            "agricultural-production-statistics-year-to-june-2022-final-results-by-regional-territorial-authority-"
            "and-farm-type-revised.xlsx")
FILE_2022 = "aps-2022-final-by-region-ta-farm-type-revised.xlsx"
RELEASE_2022 = ("Agricultural production statistics: Year to June 2022 (final) – results by region, territorial "
                "authority, and farm type (revised; published 3 May 2024)")
URL_2025 = (BASE + "Agricultural-production-statistics-Year-to-June-2025/Download-data/"
            "agricultural-production-statistics-year-to-june-2025.xlsx")
FILE_2025 = "aps-2025-annual.xlsx"
RELEASE_2025 = "Agricultural production statistics: Year to June 2025"
HOMEPAGE = ("https://www.stats.govt.nz/information-releases/"
            "agricultural-production-statistics-year-to-june-2022-final/")

SENTINELS = {"", "-999", "-997", "C", "..", "...", "S", "NULL", "Null", "null", "Suppress", "SUPPRESS"}
NIL = "-"  # 2025 workbook: "nil or zero"

CONFIDENTIALITY = (
    "In the 2022 tables confidentiality has been implemented using an input perturbation method which involves "
    "adding noise to data at an individual farm level.")  # quoted from the workbook; process() checks it is there
CONFIDENTIALITY_NOTE = (
    "Stats NZ perturbed the 2022 farm data for confidentiality (noise added to each farm's values), so small values are "
    "approximate and areas or parts need not add up to totals; values marked S (suppressed) are null, not zero. "
    "2024 and 2025 are sample-survey estimates published in thousands.")
PLANTATION_NOTE = ("Exotic plantation area on farms covered by the agricultural census: it undercounts large "
                   "corporate forests, so show it as an estimate (≈).")

# Kept 2022 measures: key → line code. Units come from the workbook ("Count" → "head" for livestock).
MEASURES = {
    # livestock (head, at 30 June 2022)
    "dairy": "lc7193", "beef": "lc7077", "sheep": "lc6731", "deer": "lc7699", "pigs": "lc6954",
    "dairy_sheep": "lc6780", "dairy_goats": "lc8040",
    # horticulture (ha)
    "kiwifruit": "lc8555", "kiwifruit_green": "lc8551", "kiwifruit_gold": "lc8552",
    "vineyard": "lc8600", "apples": "lc8500", "avocados": "lc8570", "cherries": "lc8540",
    "potatoes": "lc9135", "onions": "lc9120", "vegetables_outdoor": "lc6580",
    # arable (ha harvested)
    "wheat_milling": "lc6345", "wheat_other": "lc6346", "barley": "lc6347", "maize_grain": "lc6350",
    "maize_silage": "lc6409",
    # land use (ha)
    "plantation": "lc6009", "plantation_awaiting_restock": "lc6019", "grassland": "lc6002", "tussock": "lc6003",
    "horticultural_land": "lc6007", "grain_seed_fodder_land": "lc6012", "native_bush": "lc6015",
    "native_scrub": "lc6016", "total_land": "lc6013", "irrigated": "lc5506",
}
LIVESTOCK = {"dairy", "beef", "sheep", "deer", "pigs", "dairy_sheep", "dairy_goats"}

# Area names as the 2022 workbook publishes them → REGC 2025 code. Chatham Islands → "99" (Area Outside Region).
REGION_CODES = {
    "Northland Region": "01", "Auckland Region": "02", "Waikato Region": "03", "Bay of Plenty Region": "04",
    "Gisborne Region": "05", "Hawke's Bay Region": "06", "Taranaki Region": "07", "Manawatu-Whanganui Region": "08",
    "Wellington Region": "09", "West Coast Region": "12", "Canterbury Region": "13", "Otago Region": "14",
    "Southland Region": "15", "Tasman Region": "16", "Nelson Region": "17", "Marlborough Region": "18",
    "Chatham Islands": "99",
}
# 2025 workbook names (with macrons, no "Region") → code; matched macron-insensitively.
REGION_CODES_2025 = {re.sub(r" Region$", "", k): v for k, v in REGION_CODES.items()}
TOTALS = {"North Island": "NI", "Total North Island": "NI", "South Island": "SI", "Total South Island": "SI",
          "Total New Zealand": "NZ"}
# Area names as the 2022 workbook publishes them → TA 2025 code.
TA_CODES = {
    "Far North District": "001", "Whangarei District": "002", "Kaipara District": "003",
    "Thames-Coromandel District": "011", "Hauraki District": "012", "Waikato District": "013",
    "Matamata-Piako District": "015", "Hamilton City": "016", "Waipa District": "017", "Otorohanga District": "018",
    "South Waikato District": "019", "Waitomo District": "020", "Taupo District": "021",
    "Western Bay of Plenty District": "022", "Tauranga City": "023", "Rotorua District": "024",
    "Whakatane District": "025", "Kawerau District": "026", "Opotiki District": "027", "Gisborne District": "028",
    "Wairoa District": "029", "Hastings District": "030", "Napier City": "031", "Central Hawke's Bay District": "032",
    "New Plymouth District": "033", "Stratford District": "034", "South Taranaki District": "035",
    "Ruapehu District": "036", "Whanganui District": "037", "Rangitikei District": "038", "Manawatu District": "039",
    "Palmerston North City": "040", "Tararua District": "041", "Horowhenua District": "042",
    "Kapiti Coast District": "043", "Porirua City": "044", "Upper Hutt City": "045", "Lower Hutt City": "046",
    "Wellington City": "047", "Masterton District": "048", "Carterton District": "049",
    "South Wairarapa District": "050", "Tasman District": "051", "Nelson City": "052", "Marlborough District": "053",
    "Kaikoura District": "054", "Buller District": "055", "Grey District": "056", "Westland District": "057",
    "Hurunui District": "058", "Waimakariri District": "059", "Christchurch City": "060", "Selwyn District": "062",
    "Ashburton District": "063", "Timaru District": "064", "Mackenzie District": "065", "Waimate District": "066",
    "Chatham Islands Territory": "067", "Waitaki District": "068", "Central Otago District": "069",
    "Queenstown-Lakes District": "070", "Dunedin City": "071", "Clutha District": "072", "Southland District": "073",
    "Gore District": "074", "Invercargill City": "075", "Auckland": "076",
}
# 2025 Table 1 column groups: label in the header row → key.
ANNUAL_MEASURES = {"Total sheep": "sheep", "Total dairy cattle": "dairy", "Total beef cattle": "beef",
                   "Total deer": "deer"}


# --- pure helpers (unit-tested) --------------------------------------------------------


def fold(name: str) -> str:
    """Name without macrons (NFD, drop U+0304), lower-cased, single-spaced: for matching published area names."""
    s = unicodedata.normalize("NFD", name or "").replace("̄", "")
    return re.sub(r"\s+", " ", s).strip().lower()


def clean_num(v, nil_is_zero: bool = False):
    """Cell text → int/float, or None for a suppression sentinel. "-" is 0 only where the table defines it as
    "nil or zero" (2025); elsewhere it is None. Any other non-number raises, so a new symbol is noticed."""
    if v is None:
        return None
    s = str(v).strip()
    if s == NIL:
        return 0 if nil_is_zero else None
    if s in SENTINELS:
        return None
    s = s.replace(",", "")
    try:
        f = float(s)
    except ValueError:
        raise ValueError(f"unexpected cell value {v!r}") from None
    return int(f) if f.is_integer() else round(f, 6)


def unit_of(unit: str, key: str) -> str:
    """Workbook unit → contract unit: livestock "Count" → "head", "Hectares" → "ha", else lower-case."""
    u = (unit or "").strip()
    if u == "Count":
        return "head" if key in LIVESTOCK else "count"
    return {"Hectares": "ha", "Tonnes": "tonnes", "Square_metres": "m2", "Kilograms": "kg"}.get(u, u.lower())


def parse_wide(rows) -> dict:
    """A 2022 final table (rows as from xlsx_rows) → {"lines": {lc: {description, unit}}, "areas": [(name, {lc:
    raw text})], "notes": [text]}. Areas are the rows after the Unit row up to the first blank name; notes are the
    non-blank column-A texts after that."""
    cols, lines, areas, notes = None, {}, [], []
    desc = unit = None
    state = "head"
    for r in rows:
        a = (r.get("A") or "").strip()
        if state == "head":
            if a == "Linecode":
                cols = {c: v.strip() for c, v in r.items() if c != "A" and v.strip()}
            elif a == "Description" and cols:
                desc = r
            elif a == "Unit" and cols:
                unit = r
                for c, lc in cols.items():
                    lines[lc] = {"description": re.sub(r"\s+", " ", (desc or {}).get(c, "")).strip(),
                                 "unit": (unit.get(c) or "").strip()}
                state = "areas"
        elif state == "areas":
            if not a:
                state = "notes"
                continue
            areas.append((a, {lc: r.get(c, "") for c, lc in cols.items()}))
        elif a:
            notes.append(a)
    if cols is None or unit is None:
        raise ValueError("no Linecode/Description/Unit header found")
    return {"lines": lines, "areas": areas, "notes": notes}


def area_values(raw: dict) -> tuple[dict, list]:
    """{lc: raw} → ({measure key: value or None}, [suppressed keys])."""
    vals, sup = {}, []
    for key, lc in MEASURES.items():
        v = clean_num(raw.get(lc))
        vals[key] = v
        if v is None:
            sup.append(key)
    return vals, sup


def parse_annual(rows) -> dict:
    """2025 Table 1 rows → {"years": [y0, y1], "areas": [(name, {key: {year: head or None}})], "notes": [...]}.
    The header row with "Total sheep" etc. gives each measure's first column; the next row holds the years
    ("% change" columns are skipped). Values are published in thousands and are returned ×1000 (head)."""
    groups, years_row, areas, notes = None, None, [], []
    years = []
    for r in rows:
        a = (r.get("A") or "").strip()
        if groups is None:
            hits = {c: ANNUAL_MEASURES[v.strip()] for c, v in r.items() if v.strip() in ANNUAL_MEASURES}
            if hits:
                groups = hits
            continue
        if years_row is None:
            years_row = {c: v.strip() for c, v in r.items() if re.fullmatch(r"\d{4}", v.strip())}
            years = sorted(set(years_row.values()))
            continue
        if not a:
            continue
        if re.fullmatch(r"\d+\.", a):
            notes.append((r.get("B") or "").strip())
            continue
        if a in ("Symbols:", "Source: Stats NZ") or len(a) <= 1:
            continue
        if not any(r.get(c, "").strip() for c in years_row):
            continue
        vals = {}
        order = sorted(groups, key=_col_index)
        for c0 in order:
            key = groups[c0]
            vals[key] = {}
            for c, y in years_row.items():
                i, i0 = _col_index(c), _col_index(c0)
                nxt = [_col_index(g) for g in order if _col_index(g) > i0]
                if i0 <= i < (min(nxt) if nxt else 10 ** 6):
                    v = clean_num(r.get(c), nil_is_zero=True)
                    vals[key][y] = None if v is None else int(round(v * 1000))
        areas.append((a, vals))
    if groups is None or not years:
        raise ValueError("2025 Table 1: livestock header not found")
    return {"years": years, "areas": areas, "notes": notes}


def _col_index(col: str) -> int:
    n = 0
    for ch in col:
        n = n * 26 + ord(ch) - 64
    return n


def region_code_2025(name: str) -> str | None:
    by = {fold(k): v for k, v in REGION_CODES_2025.items()}
    return by.get(fold(name))


# --- source ---------------------------------------------------------------------------


class StatsnzAps(Source):
    info = SourceInfo(
        id="statsnz_aps",
        title="Agricultural production statistics: 2022 final results by region and territorial authority; 2025 "
              "livestock by region",
        publisher="Stats NZ (Tatauranga Aotearoa)",
        homepage=HOMEPAGE,
        license="CC BY 4.0 (Stats NZ, Tatauranga Aotearoa)",
        description="Farm numbers from the 2022 agricultural census (year to June 2022, final, revised May 2024) for "
        "each region and territorial authority: dairy and beef cattle, sheep, deer and pigs (head at 30 June), "
        "kiwifruit canopy, wine-grape, orchard, vegetable and arable hectares, and land use including exotic "
        "plantations on farms. Stats NZ perturbed the 2022 data for confidentiality, so small values are "
        "approximate and suppressed values are shown as 'no data', never zero. The plantation figure covers farms "
        "only and undercounts corporate forests. Also the 2025 sample survey's sheep, dairy, beef and deer numbers "
        "by region (in thousands; no district breakdown).",
        used_for=["Agricultural resources (dairy, sheep, beef, deer, kiwifruit, vineyard, plantation), spread from TA "
                  "totals (≈)", "Dairy and sheep density lenses", "Farm totals in the land advisor and region panels"],
    )

    def fetch(self, force=False):
        if download_checked(self, URL_2022, FILE_2022, force=force, magic=b"PK", binary=True) is None:
            raise RuntimeError(f"APS 2022 final workbook not available at {URL_2022}")
        if download_checked(self, URL_2025, FILE_2025, force=force, magic=b"PK", binary=True,
                            skip_errors=True) is None:
            print("      APS 2025 annual workbook not available; region series will be missing")

    def process(self):
        path = self.raw_dir / FILE_2022
        files = [FILE_2022]
        t1 = parse_wide(xlsx_rows(path, "Table 1"))
        t2 = parse_wide(xlsx_rows(path, "Table 2"))
        if CONFIDENTIALITY not in t2["notes"] or CONFIDENTIALITY not in t1["notes"]:
            raise RuntimeError("APS 2022: the confidentiality note changed; re-read it and update CONFIDENTIALITY")
        missing = [lc for lc in MEASURES.values() if lc not in t2["lines"] or lc not in t1["lines"]]
        if missing:
            raise RuntimeError(f"APS 2022: line codes not found: {missing}")
        measures = {k: {"linecode": lc, "description": t2["lines"][lc]["description"],
                        "unit": unit_of(t2["lines"][lc]["unit"], k)} for k, lc in MEASURES.items()}
        measures["plantation"]["note"] = PLANTATION_NOTE

        suppressed = {"regions": 0, "tas": 0, "by_measure": {k: 0 for k in MEASURES}}
        totals = {}

        def collect(table, codes, level):
            out = {}
            for name, raw in table["areas"]:
                if name in TOTALS:
                    vals, _ = area_values(raw)
                    totals.setdefault(level, {})[TOTALS[name]] = vals
                    continue
                code = codes.get(name)
                if code is None:
                    raise RuntimeError(f"APS 2022 {level}: unknown area {name!r}")
                vals, sup = area_values(raw)
                out[code] = {"name": name, "values": vals}
                if sup:
                    out[code]["suppressed"] = sup
                suppressed[level] += len(sup)
                for k in sup:
                    suppressed["by_measure"][k] += 1
            want = set(codes.values())
            if set(out) != want:
                raise RuntimeError(f"APS 2022 {level}: missing {sorted(want - set(out))}")
            return out

        regions = collect(t1, REGION_CODES, "regions")
        tas = collect(t2, TA_CODES, "tas")
        if totals["regions"]["NZ"] != totals["tas"]["NZ"]:
            raise RuntimeError("APS 2022: Table 1 and Table 2 NZ totals differ")
        nz = totals["tas"]["NZ"]
        islands = {k: totals["tas"][k] for k in ("NI", "SI")}

        checks = {}
        for k in ("dairy", "sheep", "beef", "deer", "kiwifruit", "vineyard", "plantation"):
            ta_sum = sum(r["values"][k] or 0 for r in tas.values())
            checks[k] = {"nz": nz[k], "ta_sum_disclosed": ta_sum,
                         "ta_suppressed": sum(1 for r in tas.values() if r["values"][k] is None)}

        annual = None
        p25 = self.raw_dir / FILE_2025
        if p25.exists():
            files.append(FILE_2025)
            annual = self._annual(p25)

        print(f"    2022: {len(regions)} regions, {len(tas)} TAs, {len(MEASURES)} measures; suppressed "
              f"{suppressed['regions']} region and {suppressed['tas']} TA values")
        print("    NZ 2022: " + ", ".join(f"{k} {nz[k]:,}" for k in ("dairy", "beef", "sheep", "deer")) +
              f"; kiwifruit {nz['kiwifruit']:,} ha, wine grapes {nz['vineyard']:,} ha, plantation {nz['plantation']:,} ha")
        for k, c in checks.items():
            print(f"      {k}: Σ disclosed TAs {c['ta_sum_disclosed']:,} vs NZ {c['nz']:,} "
                  f"({c['ta_suppressed']} TAs suppressed)")
        if annual:
            y = annual["years"][-1]
            print(f"    {y} annual: {len(annual['regions'])} regions; NZ " +
                  ", ".join(f"{k} {annual['nz'][k][y]:,}" for k in ("sheep", "dairy", "beef", "deer")
                            if annual["nz"][k].get(y) is not None))
        return {
            "vintage": f"Stats NZ {RELEASE_2022}" + (f"; {RELEASE_2025}" if annual else ""),
            "_files": files,
            "year": 2022,
            "release": RELEASE_2022,
            "basis": "agricultural census, year to June 2022; livestock at 30 June 2022",
            "url": URL_2022,
            "confidentiality": CONFIDENTIALITY,
            "confidentiality_note": CONFIDENTIALITY_NOTE,
            "symbols": {"S": "suppression (null here)"},
            "measures": measures,
            "regions": regions,
            "tas": tas,
            "islands": islands,
            "nz": nz,
            "suppressed": suppressed,
            "checks": checks,
            "annual": annual,
        }

    def _annual(self, path) -> dict:
        t = parse_annual(xlsx_rows(path, "Table 1"))
        regions, totals = {}, {}
        for name, vals in t["areas"]:
            if name in TOTALS:
                totals[TOTALS[name]] = vals
                continue
            code = region_code_2025(name)
            if code is None:
                raise RuntimeError(f"APS 2025 Table 1: unknown region {name!r}")
            regions[code] = {"name": name, "values": vals}
        if len(regions) != len(REGION_CODES) or "NZ" not in totals:
            raise RuntimeError(f"APS 2025 Table 1: got {len(regions)} regions, totals {sorted(totals)}")
        return {
            "release": RELEASE_2025,
            "url": URL_2025,
            "years": t["years"],
            "basis": "agricultural production survey (sample) years; livestock at 30 June",
            "unit": "head (published in thousands, so rounded to the nearest 1,000)",
            "symbols": {"S": "suppressed (null here)", "-": "nil or zero (0 here)"},
            "notes": t["notes"],
            "measures": {v: k for k, v in ANNUAL_MEASURES.items()},
            "regions": regions,
            "islands": {k: totals[k] for k in ("NI", "SI") if k in totals},
            "nz": totals["NZ"],
        }
