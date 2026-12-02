"""Stats NZ Business Demography: geographic units and employee counts by ANZSIC06 industry and area, at February.

One zip from the "New Zealand business demography statistics: At February <YEAR>" release (CC BY 4.0) holds a CSV
(`anzsic06,Area,year,geo_count,ec_count`, about 7.3 million rows, 159 MB, years 2000–<YEAR> in descending order)
and a metadata xlsx with the area and industry names. The CSV is streamed straight out of the zip, row by row.

What the file publishes (checked on the February 2026 release):

* Industry levels: `Total`, the 19 ANZSIC06 divisions (A–S), 86 subdivisions (A01) and 212 groups (A011).
  There is no class (A0111) level. **Every level is published for every area, SA2 included**, so FUA values at
  subdivision or group level can be built by summing member SA2s (each SA2 cell is rounded separately, so such
  sums are ≈).
* Areas: `RTotal` (NZ), `TTotal` (NZ again, summed over TAs), `CTotal` (Auckland, over local boards), regional
  councils `R01`…`R18`, `R99` (Area Outside Region, the Chathams), territorial authorities `T001`…`T076`
  (T076 Auckland), Auckland local boards `C07601`…`C07621`, and SA2s `A<6-digit SA2 code>`.
* The table is a full count from the Statistical Business Register, not a sample: a combination with no units in
  a year has no row (or a zero row) for that year. Within the two years kept, an absent row is therefore 0.

Only the latest February (`year`) and the one before (`prev_year`, for change) are kept in full. Employee counts of
the Februaries in EXTRA_EC_YEARS are kept too (`ec_by_year`, regions and SA2s only): February 2024 falls inside the
year that regional GDP's industry detail ends at (YE March 2024), so it is the GDP apportionment weight (DECISIONS D8).

Confidentiality. The metadata says, verbatim: "Geographic unit, and EC counts in the tables are randomly rounded.
Due to rounding, individual figures may not sum to the stated total(s)." There are no suppressed or confidential
cells: every value in the file is an integer (any sentinel would still map to None and be counted in
`stats.suppressed`). The rounding bases are not documented in the file; observed in the 2026 file, `geo_count` is
always a multiple of 3, and `ec_count` is a multiple of 3 below 20 (0–18, plus 21), of 5 from 20 to 99, of 10 from
100 to 999, and of 10 or 100 from 1,000 up (all multiples of 100 from 5,000), i.e. graduated random rounding.

Interim shape (`data`):
    year, prev_year, release                     2026, 2025, release page URL
    rounding: {text, observed}                    the rule above, quotable
    cols: ["ec", "ec_prev", "gc", "gc_prev"]      the order of every cell list below
    levels: {"division": [codes], "subdivision": [...], "group": [...]}
    industries: {code: title}                     "Total" and every published code, Stats NZ's titles
    areas: {"region": {"01": name}, "ta": {"001": name}, "local_board": {"07601": name}}
    nz:    {code: cell}                           RTotal
    nz_ta: {code: cell}                           TTotal (differs from RTotal only by rounding)
    auckland_lb: {code: cell}                     CTotal
    region: {"01": {code: cell}}                  REGC 2025 codes (2-digit; 99 = Area Outside Region)
    ta:     {"001": {code: cell}}                 TA 2025 codes (3-digit; 076 Auckland)
    local_board: {"07601": {code: cell}}          TALB codes (5-digit)
    sa2:    {"100100": {code: cell}}              SA2 codes as published (6-digit)
    ec_by_year: {"2024": {"region": {"01": {code: ec}}, "sa2": {"100100": {code: ec}}}}   EXTRA_EC_YEARS only
    stats: {...}                                  row counts, suppressed cells, rounding-gap checks
A cell is [ec, ec_prev, gc, gc_prev]; a code an area has no row for in either year is left out (= 0 everywhere).
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections import Counter

from ..core.source import Source, SourceInfo
from ._resource_util import xlsx_rows

YEAR = 2026  # the release (February of this year)
RELEASE = (f"https://www.stats.govt.nz/information-releases/new-zealand-business-demography-statistics-at-february-"
           f"{YEAR}/")
ZIP_URL = (
    "https://www.stats.govt.nz/assets/Uploads/New-Zealand-business-demography-statistics/"
    f"New-Zealand-business-demography-statistics-At-February-{YEAR}/Download-data/"
    f"geographic-units-by-industry-and-statistical-area-2000-{YEAR}-descending-order.zip"
)
ZIP_FILE = f"bd_{YEAR}.zip"
COLS = ["ec", "ec_prev", "gc", "gc_prev"]
# Older Februaries whose employee counts are also kept (regions and SA2s): Feb 2024 lies inside YE March 2024, the
# last year of regional GDP by industry, so it weights the GDP apportionment (DECISIONS D8).
EXTRA_EC_YEARS = (2024,)
EXTRA_EC_KINDS = ("region", "sa2")

SENTINELS = {"", "-999", "-997", "C", "..", "S", "NULL", "Null", "null", "Suppress", "SUPPRESS"}

ROUNDING_TEXT = ("Stats NZ: \"Geographic unit, and EC counts in the tables are randomly rounded. Due to rounding, "
                 "individual figures may not sum to the stated total(s).\"")
ROUNDING_OBSERVED = ("Observed in the file (not documented in it): geographic unit counts are multiples of 3; "
                     "employee counts are multiples of 3 below 20, of 5 from 20 to 99, of 10 from 100 to 999, and "
                     "of 10 or 100 above (all multiples of 100 from 5,000).")

# Area code prefix → (interim key, code length after the prefix)
_AREA_KINDS = {"R": ("region", 2), "T": ("ta", 3), "C": ("local_board", 5), "A": ("sa2", 6)}
_TOTALS = {"RTotal": "nz", "TTotal": "nz_ta", "CTotal": "auckland_lb"}


# --- pure helpers (unit-tested) --------------------------------------------------------


def count(v):
    """Published count → int, or None for a suppression sentinel / blank."""
    if v is None:
        return None
    v = v.strip()
    if v in SENTINELS:
        return None
    n = int(v)
    return None if n in (-999, -997) else n


def parse_area(area: str) -> tuple[str, str | None]:
    """'RTotal' → ('nz', None); 'R09' → ('region', '09'); 'T047' → ('ta', '047'); 'C07610' → ('local_board',
    '07610'); 'A100100' → ('sa2', '100100'). Anything else raises ValueError."""
    area = area.strip()
    if area in _TOTALS:
        return _TOTALS[area], None
    kind = _AREA_KINDS.get(area[:1])
    if kind and len(area) == 1 + kind[1] and area[1:].isdigit():
        return kind[0], area[1:]
    raise ValueError(f"unknown Business Demography area {area!r}")


def level(code: str) -> str:
    """ANZSIC06 level of a code as published: Total, division (A), subdivision (A01), group (A011)."""
    if code == "Total":
        return "total"
    if re.fullmatch(r"[A-S]", code):
        return "division"
    if re.fullmatch(r"[A-S]\d\d", code):
        return "subdivision"
    if re.fullmatch(r"[A-S]\d\d\d", code):
        return "group"
    raise ValueError(f"unknown ANZSIC06 code {code!r}")


def clean_title(desc: str, code: str) -> str:
    """'C12  Beverage and Tobacco Product Manufacturing' → 'Beverage and Tobacco Product Manufacturing'."""
    desc = re.sub(r"\s+", " ", desc or "").strip()
    if code != "Total" and desc.startswith(code + " "):
        desc = desc[len(code) + 1:]
    return desc


def reduce_rows(rows, extra_ec_years=()) -> dict:
    """Stream (anzsic06, Area, year, geo_count, ec_count) rows (years descending, as published) into the interim
    shape (without names). Keeps the first row's year and the year before, plus the employee counts of regions and
    SA2s in `extra_ec_years` (in `ec_by_year`; absent = 0, as above)."""
    out = {"nz": {}, "nz_ta": {}, "auckland_lb": {}, "region": {}, "ta": {}, "local_board": {}, "sa2": {}}
    extra = {int(y): {k: {} for k in EXTRA_EC_KINDS} for y in extra_ec_years}
    codes: dict[str, set] = {"division": set(), "subdivision": set(), "group": set()}
    st = Counter()
    year = None
    for row in rows:
        if len(row) != 5:
            raise ValueError(f"expected 5 columns, got {row!r}")
        code, area, y, gc, ec = (c.strip() for c in row)
        y = int(y)
        if year is None:
            year = y
        if y > year:
            raise ValueError(f"years are not in descending order ({y} after {year})")
        st["rows"] += 1
        if y < year - 1:
            if y in extra:
                level(code)  # validates the code
                kind, acode = parse_area(area)
                if kind in EXTRA_EC_KINDS:
                    ec_v = count(ec)
                    st["suppressed_extra"] += ec_v is None
                    extra[y][kind].setdefault(acode, {})[code] = ec_v
                    st[f"rows_{y}"] += 1
            continue
        lv = level(code)
        if lv != "total":
            codes[lv].add(code)
        kind, acode = parse_area(area)
        off = 0 if y == year else 1
        gc_v, ec_v = count(gc), count(ec)
        st["suppressed"] += (gc_v is None) + (ec_v is None)
        st["cells"] += 2
        st[f"rows_{y}"] += 1
        target = out[kind] if acode is None else out[kind].setdefault(acode, {})
        cell = target.get(code)
        if cell is None:
            # Absent in a kept year = 0 (the file lists every combination that ever had units, zeros included,
            # so a missing row means none). A suppressed value stays None.
            cell = target[code] = [0, 0, 0, 0]
        cell[0 + off] = ec_v
        cell[2 + off] = gc_v
    if year is None:
        raise ValueError("no data rows")
    out["year"], out["prev_year"] = year, year - 1
    out["levels"] = {k: sorted(v) for k, v in codes.items()}
    out["ec_by_year"] = {str(y): v for y, v in extra.items() if y < year - 1}
    out["stats"] = dict(st)
    return out


def checks(d: dict) -> dict:
    """Rounding-gap checks: published NZ total vs sums of its parts (all rounded, so only close)."""
    def ec(cells, code="Total"):
        c = cells.get(code)
        return None if c is None else c[0]

    nz_total = ec(d["nz"])
    out = {"nz_ec": nz_total, "nz_gc": (d["nz"].get("Total") or [None] * 4)[2], "nz_ta_ec": ec(d["nz_ta"])}
    out["sum_divisions_ec"] = sum(ec(d["nz"], c) or 0 for c in d["levels"]["division"])
    out["sum_regions_ec"] = sum(ec(v) or 0 for v in d["region"].values())
    out["sum_tas_ec"] = sum(ec(v) or 0 for v in d["ta"].values())
    out["sum_sa2_ec"] = sum(ec(v) or 0 for v in d["sa2"].values())
    out["sum_sa2_division_ec"] = sum(ec(v, c) or 0 for v in d["sa2"].values() for c in d["levels"]["division"])
    out["n_region"], out["n_ta"], out["n_local_board"], out["n_sa2"] = (
        len(d["region"]), len(d["ta"]), len(d["local_board"]), len(d["sa2"]))
    out["n_sa2_with_ec"] = sum(1 for v in d["sa2"].values() if (ec(v) or 0) > 0)
    return out


def read_names(xlsx_bytes: bytes) -> tuple[dict, dict]:
    """(industries {code: title}, areas {kind: {code: name}}) from the release's metadata xlsx."""
    bio = io.BytesIO(xlsx_bytes)
    industries = {}
    for r in xlsx_rows(bio, "LookupANZSIC06"):
        code = (r.get("A") or "").strip()
        if not code or code == "Anzsic06":
            continue
        industries[code] = clean_title(r.get("B", ""), code)
    areas: dict[str, dict] = {"region": {}, "ta": {}, "local_board": {}}
    bio.seek(0)
    for r in xlsx_rows(bio, "LookupAREA"):
        code = (r.get("A") or "").strip()
        if not code or code == "Area" or code in _TOTALS:
            continue
        kind, acode = parse_area(code)
        if kind in areas:
            areas[kind][acode] = (r.get("B") or "").strip()
    return industries, areas


# --- source ----------------------------------------------------------------------------


class StatsnzBusinessDemography(Source):
    info = SourceInfo(
        id="statsnz_business_demography",
        title=f"New Zealand business demography statistics: at February {YEAR} (geographic units and employee "
        "counts by industry and statistical area)",
        publisher="Stats NZ (Tatauranga Aotearoa)",
        homepage=RELEASE,
        license="CC BY 4.0 (Stats NZ, Tatauranga Aotearoa)",
        description="Geographic units (business locations) and employee counts (salary and wage earners in February, "
        "from tax data; self-employed people without employees are not counted) by ANZSIC06 division, subdivision "
        "and group, for New Zealand, regions, territorial authorities, Auckland local boards and SA2s. Counts are "
        "provisional and randomly rounded by Stats NZ; fine area-by-industry figures are less reliable.",
        used_for=["GDP apportionment to FUAs by industry (employee counts by SA2 × industry, February 2024)",
                  "districts: location quotients by subdivision and group (FUA = sum of SA2s; TA as published)"],
    )

    def fetch(self, force=False):
        self.download(ZIP_URL, ZIP_FILE, force=force, expect_binary=True)

    def process(self):
        path = self.raw_dir / ZIP_FILE
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            csv_name = next(n for n in names if n.lower().endswith(".csv"))
            xlsx_name = next(n for n in names if n.lower().endswith(".xlsx"))
            industries, areas = read_names(z.read(xlsx_name))
            with z.open(csv_name) as f:
                reader = csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig", newline=""))
                header = [h.strip().lower() for h in next(reader)]
                if header != ["anzsic06", "area", "year", "geo_count", "ec_count"]:
                    raise ValueError(f"unexpected header {header}")
                d = reduce_rows(reader, EXTRA_EC_YEARS)
        if d["year"] != YEAR:
            raise ValueError(f"latest year in file is {d['year']}, expected {YEAR}")
        for y in EXTRA_EC_YEARS:
            if not (d["ec_by_year"].get(str(y)) or {}).get("sa2"):
                raise ValueError(f"no SA2 employee counts for February {y} in the file")
        used = {"Total", *(c for v in d["levels"].values() for c in v)}
        missing = sorted(used - set(industries))
        if missing:
            raise ValueError(f"industry codes without a title in the metadata: {missing[:10]}")
        d["stats"].update(checks(d))
        d["stats"]["suppressed_share"] = round(d["stats"]["suppressed"] / max(1, d["stats"]["cells"]), 6)
        return {
            "vintage": f"Stats NZ Business Demography, February {YEAR} (provisional; with February {YEAR - 1})",
            "_files": [ZIP_FILE],
            "year": d["year"], "prev_year": d["prev_year"], "release": RELEASE,
            "rounding": {"text": ROUNDING_TEXT, "observed": ROUNDING_OBSERVED},
            "cols": COLS, "levels": d["levels"],
            "industries": {c: industries[c] for c in sorted(used, key=lambda c: (c != "Total", c))},
            "areas": areas,
            "ec_by_year": d["ec_by_year"],
            **{k: d[k] for k in ("nz", "nz_ta", "auckland_lb", "region", "ta", "local_board", "sa2")},
            "stats": d["stats"],
        }
