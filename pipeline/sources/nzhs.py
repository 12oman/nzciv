"""New Zealand Health Survey regional data release (Ministry of Health – Manatū Hauora, 16 April 2026): adult
age-standardised estimates by regional council, with 95% confidence intervals.

Source files (DECISIONS D5.5: publisher first with a normal client, then a pinned Internet Archive copy):

* ``adult-age-standardised-statistics.zip`` (12.3 MB, 21 topic CSVs, 191 MB unzipped). health.govt.nz answers
  scripts with a Cloudflare 403, so the fetch tries the publisher URL once and then the Wayback snapshot
  ``20260416003548`` of the same file. The manifest entry records both URLs (``url`` = what was downloaded,
  ``original_url`` = the publisher's URL, ``snapshot`` = the Wayback timestamp, or nothing when the publisher served it).
* ``indicator-reference-guide-2024-25.xlsx``: the publisher's indicator descriptions (served directly).

Each CSV has the columns Topic, Indicator, Year from, Year to, Geography type, Geography value, Demographic type,
Demographic value, Age standardised, Value type, Value, Low, High, Quality flag. Only the needed topic files are read,
each streamed from the zip. Kept: Geography type "Regional council" (the 16 regional councils; the Chatham Islands
have no estimate) and "All" (New Zealand); Demographic type "All"; the indicators in INDICATORS, every pooled period.
The release also has health regions, DHBs, GCH and iwi Māori partnership boards (IMPB); IMPB areas are never read
(DECISIONS D5.6: no iwi-based geographies), and the others are not needed.

Values are as published: a Proportion is 0..1, a Mean is on the indicator's own scale (K10 score 0-40, life
satisfaction 0-10). Estimates pool three survey years (e.g. 2022/23-2024/25) and are age-standardised to the WHO world
standard population, so they compare regions with different age structures rather than measure actual prevalence.
Quality flag "Suppress" (RSE > 100%, sample < 30 or zero numerator) → value, low and high None; "Low Quality Flag"
(RSE 30-100%) is kept with the value and listed in the record's ``flags``.
"""

from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
import zipfile

from ..core import fetch
from ..core.source import Source, SourceInfo
from ..core.store import atomic_write_text
from ._resource_util import download_checked, xlsx_rows

PAGE = "https://www.health.govt.nz/publications/regional-data-release-new-zealand-health-survey"
ZIP_URL = "https://www.health.govt.nz/system/files/2026-04/adult-age-standardised-statistics.zip"
SNAPSHOT = "20260416003548"
ZIP_MIRROR = f"https://web.archive.org/web/{SNAPSHOT}id_/{ZIP_URL}"
ZIP_FILE = "adult-age-standardised-statistics.zip"
GUIDE_URL = "https://www.health.govt.nz/system/files/2026-04/indicator-reference-guide-2024-25.xlsx"
GUIDE_FILE = "indicator-reference-guide-2024-25.xlsx"
RELEASE = "Regional Data Release: New Zealand Health Survey (Ministry of Health, 16 April 2026)"
CITATION = ("Ministry of Health. 2026. Regional Data Release: New Zealand Health Survey [Data File]. URL: "
            "https://www.health.govt.nz/publications/regional-data-release-new-zealand-health-survey/")
LICENCE = ("CC BY 4.0: \"Unless otherwise specified, copyright content on this website is licensed for re-use under a "
           "Creative Commons Attribution 4.0 International Licence\" (health.govt.nz Copyright page, read from the "
           "Internet Archive snapshot 20260501084230 because the live site blocks scripts)")

SENTINELS = {"", "-999", "-997", "C", "..", "S", "NULL", "Null", "null", "NA", "Suppress", "SUPPRESS"}
SUPPRESS = "Suppress"
LOW_QUALITY = "Low Quality Flag"
GEO_RC = "Regional council"
GEO_NZ = "All"
ZIP_DIR = "Adult age-standardised statistics/"

# Kept indicators: id → topic file. Descriptions come from the indicator reference guide.
INDICATORS = {
    "k10high": "topic_mental_health.csv",          # the `wellbeing` lens (DATA_CONTRACTS §lenses)
    "k10": "topic_mental_health.csv",
    "loneliness_mostly_always": "topic_mental_health.csv",
    "health_goodvgexc": "topic_self_rated_health.csv",
    "health_fairpoor": "topic_self_rated_health.csv",
    "life_as_whole": "topic_life_satisfaction.csv",
    "life_as_whole_hi_vhi": "topic_life_satisfaction.csv",
    "life_as_whole_low": "topic_life_satisfaction.csv",
    "fam_wellbeing_mean_exclu_no_fam": "topic_family_wellbeing.csv",
    "fam_wellbeing_7up_exclu_no_fam": "topic_family_wellbeing.csv",
    "sufficient_sleep": "topic_sleep.csv",
    "active": "topic_physical_activity.csv",
    "adult_unmet_need_mh_care": "topic_mental_health_care.csv",
    "unmetneed_gp_costs": "topic_barriers_to_accessing_primary_health_care.csv",
}

# Geography values as published → REGC 2025 code (matched macron-insensitively; note "Manawatū-Wanganui").
REGION_CODES = {
    "Northland Region": "01", "Auckland Region": "02", "Waikato Region": "03", "Bay of Plenty Region": "04",
    "Gisborne Region": "05", "Hawke's Bay Region": "06", "Taranaki Region": "07", "Manawatu-Wanganui Region": "08",
    "Manawatu-Whanganui Region": "08", "Wellington Region": "09", "West Coast Region": "12",
    "Canterbury Region": "13", "Otago Region": "14", "Southland Region": "15", "Tasman Region": "16",
    "Nelson Region": "17", "Marlborough Region": "18",
}


# --- pure helpers (unit-tested) --------------------------------------------------------


def fold(name: str) -> str:
    s = unicodedata.normalize("NFD", name or "").replace("̄", "")
    return re.sub(r"\s+", " ", s).strip().lower()


_RC = {fold(k): v for k, v in REGION_CODES.items()}


def region_code(name: str) -> str | None:
    return _RC.get(fold(name))


def num(v):
    """Cell text → float, or None for a sentinel. Any other text raises."""
    s = (v or "").strip()
    if s in SENTINELS:
        return None
    try:
        return round(float(s), 6)
    except ValueError:
        raise ValueError(f"unexpected value {v!r}") from None


def period_of(row: dict) -> str:
    """'2022/23' + '2024/25' → '2022/23-2024/25'."""
    return f"{row['Year from'].strip()}-{row['Year to'].strip()}"


def parse_rows(rows, indicators) -> dict:
    """Topic CSV rows → {"areas": {code or "NZ": {"name", "values": {ind: {period: [v, lo, hi]}}, "flags":
    {"ind/period": flag}}}, "types": {ind: value type}, "periods": set, "unknown_geo": set, "counts": {...}}.
    Keeps Regional council and All rows with Demographic type All and Age standardised TRUE."""
    areas, types, periods, unknown = {}, {}, set(), set()
    counts = {"kept": 0, "suppressed": 0, "low_quality": 0}
    for r in rows:
        ind = r.get("Indicator", "").strip()
        if ind not in indicators or r.get("Demographic type", "").strip() != "All":
            continue
        if r.get("Age standardised", "").strip().upper() != "TRUE":
            continue
        geo = r.get("Geography type", "").strip()
        if geo == GEO_NZ:
            key, name = "NZ", "New Zealand"
        elif geo == GEO_RC:
            name = r["Geography value"].strip()
            key = region_code(name)
            if key is None:
                unknown.add(name)
                continue
        else:
            continue
        per = period_of(r)
        periods.add(per)
        types[ind] = r.get("Value type", "").strip()
        flag = (r.get("Quality flag") or "").strip()
        rec = areas.setdefault(key, {"name": name, "values": {}, "flags": {}})
        if flag == SUPPRESS:
            triple = [None, None, None]
            counts["suppressed"] += 1
        else:
            triple = [num(r.get("Value")), num(r.get("Low")), num(r.get("High"))]
        if flag in (SUPPRESS, LOW_QUALITY):
            rec["flags"][f"{ind}/{per}"] = flag
            counts["low_quality"] += flag == LOW_QUALITY
        rec["values"].setdefault(ind, {})[per] = triple
        counts["kept"] += 1
    return {"areas": areas, "types": types, "periods": periods, "unknown_geo": unknown, "counts": counts}


def period_key(p: str) -> tuple:
    return tuple(int(x[:4]) for x in p.split("-"))


def guide_descriptions(rows) -> dict:
    """Indicator reference guide rows → {indicator: {"topic", "description", "years"}} (adults only)."""
    out, header = {}, None
    for r in rows:
        if header is None:
            if r.get("C", "").strip() == "Indicator name":
                header = r
            continue
        if r.get("A", "").strip() != "Adults":
            continue
        ind = r.get("C", "").strip()
        if ind:
            out[ind] = {"topic": r.get("B", "").strip(), "description": re.sub(r"\s+", " ", r.get("D", "")).strip(),
                        "years": r.get("E", "").strip()}
    return out


# --- source ---------------------------------------------------------------------------


class Nzhs(Source):
    info = SourceInfo(
        id="nzhs_regional",
        title="New Zealand Health Survey: regional data release (adult, age-standardised)",
        publisher="Ministry of Health – Manatū Hauora",
        homepage=PAGE,
        license=LICENCE,
        description="Survey estimates for adults (15+) in each regional council area, pooled over three survey years "
        "and age-standardised so regions can be compared: high or very high psychological distress (K10), "
        "loneliness, self-rated health, life and family satisfaction, sleep, physical activity and unmet need for "
        "care, each with a 95% confidence interval. Estimates the Ministry suppressed (too few respondents) are "
        "'no data', never zero. health.govt.nz blocks automated downloads, so the data file is an archived copy (Internet Archive) of the "
        "Ministry's own file.",
        used_for=["Wellbeing lens (K10 high/very high distress, by region)", "Region panel health indicators"],
    )

    def fetch(self, force=False):
        cached = self.raw_dir / ZIP_FILE
        if force or not cached.exists():
            path = download_checked(self, ZIP_URL, ZIP_FILE, force=force, magic=b"PK", binary=True,
                                    skip_errors=True)
            if path is None:
                print("      publisher refused the download (bot wall); using the Internet Archive copy")
                path = download_checked(self, ZIP_MIRROR, ZIP_FILE, force=force, magic=b"PK", binary=True,
                                        skip_errors=True)
                if path is None:
                    raise RuntimeError(f"NZHS zip not available from {ZIP_URL} or {ZIP_MIRROR}")
                self._note_archive(ZIP_FILE, ZIP_URL, SNAPSHOT)
        if download_checked(self, GUIDE_URL, GUIDE_FILE, force=force, magic=b"PK", binary=True,
                            skip_errors=True) is None:
            print("      indicator reference guide not available; descriptions fall back to indicator ids")

    def _note_archive(self, rel: str, original: str, snapshot: str) -> None:
        """Add the publisher's URL and the snapshot timestamp to the manifest entry (DECISIONS D5.5)."""
        manifest = fetch.read_manifest(self.id)
        if rel in manifest:
            manifest[rel]["original_url"] = original
            manifest[rel]["snapshot"] = snapshot
            manifest[rel]["note"] = "archived copy (Internet Archive) of the publisher's file"
            atomic_write_text(fetch.manifest_path(self.id), json.dumps(manifest, indent=2, sort_keys=True))

    def process(self):
        zpath = self.raw_dir / ZIP_FILE
        files = [ZIP_FILE]
        areas, types, periods, counts = {}, {}, set(), {"kept": 0, "suppressed": 0, "low_quality": 0}
        with zipfile.ZipFile(zpath) as z:
            for topic in sorted(set(INDICATORS.values())):
                inds = {i for i, t in INDICATORS.items() if t == topic}
                with z.open(ZIP_DIR + topic) as raw:
                    p = parse_rows(csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")), inds)
                if p["unknown_geo"]:
                    raise RuntimeError(f"{topic}: unknown regional council names {sorted(p['unknown_geo'])}")
                missing = inds - set(p["types"])
                if missing:
                    raise RuntimeError(f"{topic}: indicators not found {sorted(missing)}")
                for key, rec in p["areas"].items():
                    a = areas.setdefault(key, {"name": rec["name"], "values": {}, "flags": {}})
                    a["values"].update(rec["values"])
                    a["flags"].update(rec["flags"])
                types.update(p["types"])
                periods |= p["periods"]
                for k in counts:
                    counts[k] += p["counts"][k]
        regions = {k: areas[k] for k in sorted(areas) if k != "NZ"}
        if len(regions) != 16 or "NZ" not in areas:
            raise RuntimeError(f"NZHS: expected 16 regional councils + NZ, got {sorted(areas)}")
        for rec in areas.values():
            if not rec["flags"]:
                del rec["flags"]

        guide = {}
        gpath = self.raw_dir / GUIDE_FILE
        if gpath.exists():
            files.append(GUIDE_FILE)
            guide = guide_descriptions(xlsx_rows(gpath))
        periods = sorted(periods, key=period_key)
        latest = periods[-1]
        indicators = {i: {"topic_file": t, "value_type": types[i],
                          "scale": "0..1" if types[i] == "Proportion" else "mean on the indicator's own scale",
                          "description": guide.get(i, {}).get("description"),
                          "years_available": guide.get(i, {}).get("years")} for i, t in INDICATORS.items()}

        manifest = fetch.read_manifest(self.id).get(ZIP_FILE, {})
        archived = bool(manifest.get("snapshot"))
        nz = areas["NZ"]["values"]["k10high"].get(latest)
        vals = sorted((r["values"]["k10high"].get(latest) or [None])[0] or 0 for r in regions.values())
        print(f"    {len(regions)} regional councils + NZ; {len(INDICATORS)} indicators × {len(periods)} pooled periods "
              f"({periods[0]} … {latest}); {counts['kept']} values, {counts['suppressed']} suppressed, "
              f"{counts['low_quality']} low-quality")
        print(f"    K10 high/very high {latest}: NZ {nz[0]:.3f} [{nz[1]:.3f}, {nz[2]:.3f}]; regions "
              f"{vals[0]:.3f} to {vals[-1]:.3f}; zip {'archived copy ' + manifest['snapshot'] if archived else 'direct'}")
        return {
            "vintage": f"{RELEASE}, pooled {latest}",  # fetch path is recorded in sources.json, not here
            "_files": files,
            "release": RELEASE,
            "citation": CITATION,
            "urls": {"page": PAGE, "original": ZIP_URL, "downloaded": manifest.get("url"),
                     "snapshot": manifest.get("snapshot"), "guide": GUIDE_URL},
            "archived": archived,
            "population": "adults aged 15 years and over",
            "geography": "regional council (REGC; 16 regions). The Chatham Islands have no estimate. 'NZ' is the "
                         "national (All) row",
            "age_standardised": "WHO World Standard Population",
            "pooling": "three-year rolling pool of survey years; weights reflect the average resident population",
            "ci": "95% confidence interval: [value, low, high]",
            "quality": {"Suppress": "RSE > 100%, sample < 30 or zero numerator: value, low and high are null",
                        "Low Quality Flag": "RSE 30-100%: interpret with caution (value kept)"},
            "note": "Survey estimates (≈) with 95% confidence intervals. Age-standardised for comparing regions, not an "
                    "estimate of actual prevalence. Pooled over three survey years.",
            "periods": periods,
            "latest": latest,
            "indicators": indicators,
            "regions": regions,
            "nz": areas["NZ"],
            "counts": counts,
        }
