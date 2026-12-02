"""Stats NZ 2023 Census place summaries: published values, including medians, for every area.

One source, ``place_summaries``: the "Download all data" zip behind every place page on
https://tools.summaries.stats.govt.nz/ (``/api/export-zip/5001/``, about 50 MB, one CSV of about 1.7 GB and 8.2 million
rows). It is not a documented API, so the zip is cached like any download and ``last_updated_at_source`` is kept.

The CSV is long: one row per (section, area, period, category, value type). It is streamed out of the zip row by row
and only the indicators in ``SPEC`` are kept, for the six geography levels in ``LEVELS``. This is where the pipeline
reads **published medians** (median household income, median personal income, median weekly rent, median age) for
NZ, regions, TAs, SA3, SA2 and Urban Rural areas (DECISIONS D5.9: medians only where Stats NZ publishes them; they
are never averaged or recomputed).

Confidentiality: a row with a confidentiality flag (``C`` confidential, ``..`` not available, ``S`` not applicable to
that census) has a blank value. Every such value is ``None`` (never 0), its flag is kept in the area's ``flags`` and
counted in ``suppressed``. Census counts are randomly rounded to base 3 (FRR3), so categories need not sum to totals.
Percents are kept as published, 0..100 (builders turn them into 0..1 fractions).

Codes are zero-padded (RC "09", TALB "04700", SA3 "50010", SA2 "100100", UR "1001"). ``levels["TA"]`` is a view of
the TALB rows for whole TAs (3-digit TA codes), with Auckland (076) taken from the Auckland Region (RC 02), because
Stats NZ publishes Auckland only as 21 local boards at that level.
"""

from __future__ import annotations

import csv
import io
import zipfile
from collections import Counter, defaultdict

from ..core.source import Source, SourceInfo

URL = "https://tools.summaries.stats.govt.nz/api/export-zip/5001/"  # the trailing slash matters (301 without)
ZIP_REL = "place-summaries-all-data.csv.zip"
HOMEPAGE = "https://tools.summaries.stats.govt.nz/"
LICENCE = "CC BY 4.0 (Stats NZ, Tatauranga Aotearoa)"
NZ_CURP_2023 = 4993923  # published 2023 Census usually resident population count of New Zealand

# classification_label → (level key, code width). Codes come without leading zeros; they are zero-padded to the
# Stats NZ code widths (RC "09", TALB "04700"). SA3 2023 codes are 5 digits, SA2 6, UR 4.
LEVELS = {
    "New Zealand": ("NZ", 0),
    "Regional council": ("RC", 2),
    "Territorial authority local board": ("TALB", 5),
    "Statistical area 3": ("SA3", 5),
    "Statistical area 2": ("SA2", 6),
    "Urban Rural": ("UR", 4),
}
CENSUS_PERIODS = {"2018", "2023"}  # census sections: the two censuses on 2023 boundaries (2013 is dropped)

# (indicator key, section_title, section_type, value_type_description, variable1 codes kept or None for all,
#  categorical, census). A categorical indicator keeps {category code: value}; a two-variable section's category is
# "<variable1 code>|<variable2 code>". `census` sections keep CENSUS_PERIODS only; the others keep every period.
SPEC = [
    # population and medians (scalars)
    ("curp", "Population", "", "Count", {"CURPC"}, False, True),
    ("erp", "Population", "", "Count", {"ERP"}, False, False),
    ("median_age", "Median age", "", "Median", None, False, True),
    ("median_household_income", "Median household income", "", "Median", None, False, True),
    ("median_personal_income", "Median personal income of adults", "Quick stats", "Median", None, False, True),
    ("median_personal_income_by_age", "Median personal income by age", "", "Median", None, True, True),
    ("median_rent", "Median weekly rent paid by households", "", "Median", None, False, True),
    ("homeownership_pct", "Households who own their home or hold in a family trust", "Quick stats", "Percent",
     None, False, True),
    ("te_reo_pct", "People who can speak te reo Māori", "Quick stats", "Percent", None, False, True),
    ("post_school_qualification_pct", "Adults with a post-school qualification", "Quick stats", "Percent", None,
     False, True),
    ("private_dwellings", "Number of private dwellings", "Quick stats", "Count", None, False, True),
    ("families_households", "Number of families and households", "", "Count", None, True, True),
    ("dwelling_occupancy", "Dwelling occupancy status", "", "Count", None, True, True),
    # business demography and life expectancy (not census)
    ("employee_count", "Employee count", "", "Count", None, False, False),
    ("businesses", "Number of businesses", "", "Count", None, False, False),
    ("life_expectancy", "Life expectancy at birth by sex", "", "Median", None, True, False),
]
_CATEGORICAL = [  # (key, section): census categories, kept as counts and as published percents (key + "_pct");
    # the two by-gender/by-age cross-tabs keep counts only (their percents are within each gender or age group)
    ("age_lifecycle", "Life-cycle age groups"),
    ("birthplace_overseas", "Birthplace"),
    ("maori_descent", "Māori descent"),
    ("languages", "Languages spoken"),
    ("religion", "Religious affiliation"),
    ("qualification", "Highest qualification"),
    ("labour_force", "Work and labour force status"),
    ("industry", "Industry"),
    ("occupation_by_gender", "Occupation by gender"),
    ("travel_to_work", "Main means of travel to work (usual residence address)"),
    ("personal_income_by_age", "Total personal income by age"),
    ("tenure", "Tenure of household"),
    ("vehicles", "Number of motor vehicles"),
    ("telecommunication", "Access to telecommunication systems"),
    ("weekly_rent", "Weekly rent paid by households"),
    ("nzdep", "New Zealand index of socioeconomic deprivation"),
]
_COUNTS_ONLY = {"occupation_by_gender", "personal_income_by_age"}
for _k, _s in _CATEGORICAL:
    SPEC.append((_k, _s, "", "Count", None, True, True))
    if _k not in _COUNTS_ONLY:
        SPEC.append((_k + "_pct", _s, "", "Percent", None, True, True))

_BY_SECTION: dict[tuple[str, str, str], list[tuple]] = defaultdict(list)
for _sp in SPEC:
    _BY_SECTION[(_sp[1], _sp[2], _sp[3])].append(_sp)
SECTIONS = {s for s, _, _ in _BY_SECTION}

FLAGS = {"C": "confidential", "..": "not available", "S": "not applicable in that census"}


# --- pure helpers (unit-tested) --------------------------------------------------------


def pad(code: str, width: int) -> str:
    return code.zfill(width) if width and code.isdigit() else code


def num(text: str, decimals: str = ""):
    """A CSV value as int (when whole or decimals == 0) or float rounded to `decimals`; blank → None."""
    text = (text or "").strip()
    if not text:
        return None
    v = float(text)
    if v.is_integer():
        return int(v)
    try:
        d = int(decimals)
    except ValueError:
        d = 6
    return int(round(v)) if d == 0 else round(v, d)


def ta_view(talb: dict, rc: dict) -> tuple[dict, str]:
    """TA rows from TALB rows: a TALB code ending in 00 is a whole TA (00100 → TA 001). Auckland (TA 076) is not
    published as one TALB (only its 21 local boards, 07601..07621), so it is the Auckland Region (RC 02), the same
    area (Auckland Council is a unitary authority)."""
    out = {c[:3]: rec for c, rec in talb.items() if c.endswith("00")}
    rule = "TA = TALB rows whose code ends in 00 (00100 → 001); "
    if "02" in rc:
        out["076"] = rc["02"]
        rule += "Auckland (076) = Auckland Region (RC 02), the same area; its local boards are not used"
    return {k: out[k] for k in sorted(out)}, rule


class Collector:
    """Accumulates the kept rows of the long CSV into {level: {code: {name, values, flags}}}."""

    def __init__(self):
        self.levels: dict[str, dict] = {lv: {} for lv, _ in LEVELS.values()}
        self.indicators: dict[str, dict] = {}
        self.flags = Counter()
        self.flags_by_ind = Counter()
        self.missing = 0
        self.duplicates = 0
        self.rows_kept = 0
        self.updated: dict[str, str] = {}

    def add(self, r: dict) -> None:
        lv = LEVELS.get(r["classification_label"])
        if lv is None:
            return
        specs = _BY_SECTION.get((r["section_title"], r["section_type"], r["value_type_description"]))
        if not specs:
            return
        v1, v2 = r["variable1_code"], r["variable2_code"]
        for key, _, _, vtype, v1s, categorical, census in specs:
            if v1s is not None and v1 not in v1s:
                continue
            period = r["period"]
            if census and (r["duration"] != "Census" or period not in CENSUS_PERIODS):
                continue
            self._put(lv, key, vtype, categorical, period, r, v1, v2)

    def _put(self, lv, key, vtype, categorical, period, r, v1, v2):
        level, width = lv
        code = pad(r["code"], width)
        rec = self.levels[level].setdefault(code, {"name": r["descriptor"], "values": {}, "flags": {}})
        ind = self.indicators.setdefault(key, {
            "section": r["section_title"], "section_type": r["section_type"] or None, "value_type": vtype,
            "unit": r["value_label"] or None, "variables": [x for x in (r["variable1_label"], r["variable2_label"]) if x]
            if categorical else [], "categories": {} if categorical else None, "periods": set(),
            "duration": r["duration"]})
        ind["periods"].add(period)
        if ind["unit"] is None and r["value_label"]:
            ind["unit"] = r["value_label"]
        flag = r["confidentiality_indicator"].strip()
        val = None if flag else num(r["value"], r["decimals"])
        if not flag and val is None:
            self.missing += 1
        values = rec["values"].setdefault(key, {})
        path = f"{key}/{period}"
        if categorical:
            cat = f"{v1}|{v2}" if v2 else v1
            ind["categories"].setdefault(cat, " | ".join(x for x in (r["variable1_descriptor"],
                                                                     r["variable2_descriptor"]) if x))
            slot = values.setdefault(period, {})
            if cat in slot:
                self.duplicates += 1
                return
            slot[cat] = val
            path += f"/{cat}"
        else:
            if period in values:
                self.duplicates += 1
                return
            values[period] = val
        if flag:
            rec["flags"][path] = flag
            self.flags[flag] += 1
            self.flags_by_ind[key] += 1
        self.rows_kept += 1
        upd = r["last_updated_at_source"]
        if upd and upd > self.updated.get(key, ""):
            self.updated[key] = upd

    def result(self) -> dict:
        for ind in self.indicators.values():
            ind["periods"] = sorted(ind["periods"])
            if ind["categories"] is not None:
                ind["categories"] = dict(sorted(ind["categories"].items(),
                                                key=lambda kv: [int(p) if p.isdigit() else p for p in
                                                                kv[0].split("|")] if all(
                                                    p.isdigit() for p in kv[0].split("|")) else [kv[0]]))
        levels = {lv: {c: recs[c] for c in sorted(recs)} for lv, recs in self.levels.items()}
        ta, rule = ta_view(levels["TALB"], levels["RC"])
        return {
            "levels": {**levels, "TA": ta},
            "ta_rule": rule,
            "indicators": {k: self.indicators[k] for k in sorted(self.indicators)},
            "suppressed": {"total": sum(self.flags.values()), "by_flag": dict(sorted(self.flags.items())),
                           "flag_meaning": FLAGS, "by_indicator": dict(sorted(self.flags_by_ind.items())),
                           "blank_without_flag": self.missing},
            "duplicates_ignored": self.duplicates,
            "values_kept": self.rows_kept,
            "last_updated_at_source": dict(sorted(self.updated.items())),
        }


def collect(lines, collector: Collector | None = None) -> Collector:
    """Stream CSV text lines (header first) into a Collector; rows of other sections are skipped cheaply."""
    c = collector or Collector()
    reader = csv.reader(lines)
    header = next(reader)
    ix = {k: i for i, k in enumerate(header)}
    need = ["section_title", "section_type", "classification_label", "code", "descriptor", "period", "duration",
            "variable1_label", "variable1_code", "variable1_descriptor", "variable2_label", "variable2_code",
            "variable2_descriptor", "value_type_description", "value", "value_label", "decimals",
            "confidentiality_indicator", "last_updated_at_source"]
    lost = [k for k in need if k not in ix]
    if lost:
        raise ValueError(f"place summaries CSV lacks columns {lost}")
    i_sec = ix["section_title"]
    for row in reader:
        if row[i_sec] not in SECTIONS:
            continue
        c.add({k: row[ix[k]] for k in need})
    return c


class PlaceSummaries(Source):
    info = SourceInfo(
        id="place_summaries",
        title="2023 Census place summaries (all areas)",
        publisher="Stats NZ (Tatauranga Aotearoa), 2023 Census place summaries",
        homepage=HOMEPAGE,
        license=LICENCE,
        description="The published figures behind Stats NZ's 2023 Census place summaries, for New Zealand, the "
        "regions, territorial authorities and Auckland local boards, SA3, SA2 and urban/rural areas: population "
        "(census 2018 and 2023, and estimated resident population by year), median age, median household and "
        "personal income, median weekly rent, home ownership, te reo Māori speakers, labour force, industry, "
        "occupation, qualifications, religion, tenure, vehicles, internet access, NZDep2023 deciles, employee and "
        "business counts, and life expectancy. Medians are used only as published, never averaged.",
        used_for=["Published medians (income, rent, age) for regions, TAs and urban areas",
                  "Region, TA and national economic fields", "TA table"],
    )

    def fetch(self, force=False):
        self.download(URL, ZIP_REL, force=force, expect_binary=True)

    def process(self):
        path = self.raw_dir / ZIP_REL
        if not path.exists():
            raise FileNotFoundError(f"{self.id}: {ZIP_REL} not downloaded (run fetch {self.id})")
        with zipfile.ZipFile(path) as z:
            members = [m for m in z.namelist() if m.lower().endswith(".csv")]
            if len(members) != 1:
                raise RuntimeError(f"expected one CSV in {ZIP_REL}, found {members}")
            with z.open(members[0]) as raw:
                c = collect(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
        out = c.result()
        lv = out["levels"]
        counts = {k: len(v) for k, v in lv.items()}
        nz = lv["NZ"].get("NZ") or {}
        curp = (nz.get("values", {}).get("curp") or {}).get("2023")
        if curp != NZ_CURP_2023:
            raise RuntimeError(f"NZ census usually resident population 2023 is {curp}, expected {NZ_CURP_2023:,}")
        if counts["RC"] != 17 or counts["TA"] != 67:
            raise RuntimeError(f"expected 17 regions and 67 TAs, got {counts['RC']} and {counts['TA']}")
        missing = [k for k, *_ in SPEC if k not in out["indicators"]]
        if missing:
            raise RuntimeError(f"indicators not found in the CSV (section renamed?): {missing}")
        s = out["suppressed"]
        print(f"    {out['values_kept']:,} values for {len(out['indicators'])} indicators; areas {counts}")
        print(f"    null (flagged) values {s['total']:,} {s['by_flag']}; blank without flag {s['blank_without_flag']}; "
              f"duplicates ignored {out['duplicates_ignored']}")
        print(f"    NZ 2023 usually resident population {curp:,}; median household income "
              f"{nz['values']['median_household_income'].get('2023')}")
        return {
            "vintage": "Stats NZ 2023 Census place summaries (all data export; ERP to 30 June "
                       f"{max(out['indicators']['erp']['periods'])})",
            "_files": [ZIP_REL],
            "year": 2023,
            "census_periods": sorted(CENSUS_PERIODS),
            "percent_scale": "0..100 as published",
            "level_names": {v[0]: k for k, v in LEVELS.items()} | {"TA": "Territorial authority (from TALB)"},
            **out,
        }
