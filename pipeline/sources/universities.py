"""The eight New Zealand universities: main-campus positions (Wikidata) and student enrolments (Education Counts).

* Positions: the coordinate location (P625) of each university's Wikidata item (CC0), fetched as the item's JSON
  (``Special:EntityData``), one small file per university. The items are listed in ``UNIVERSITIES`` by QID; each
  coordinate is the main campus (Massey's item is its Manawatū campus in Palmerston North, Lincoln's is Lincoln).
* Enrolments: Education Counts "Provider summary tables" (Ministry of Education, CC BY 4.0), table PRO.1: students
  enrolled at any time in the year in formal qualifications (headcount, domestic + international), by provider, rounded
  by the Ministry to the nearest 5. A provider's figure covers all its campuses and distance students, not only the
  main campus. educationcounts.govt.nz refuses scripted downloads (HTTP 403), so the fetch tries the publisher first and
  then a pinned Internet Archive copy of the same file; the manifest then records both URLs (DECISIONS D5.5). Without
  either file, enrolments are null.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core import fetch
from ..core.source import Source, SourceInfo
from ..core.store import atomic_write_text
from ._resource_util import download_checked, xlsx_rows

# (slug, official name, short label, Wikidata QID, Education Counts provider name)
UNIVERSITIES = [
    ("auckland", "University of Auckland", "Auckland", "Q492467", "University of Auckland"),
    ("aut", "Auckland University of Technology", "AUT", "Q758659", "Auckland University of Technology"),
    ("waikato", "University of Waikato", "Waikato", "Q606140", "University of Waikato"),
    ("massey", "Massey University", "Massey", "Q1134606", "Massey University"),
    ("victoria", "Victoria University of Wellington", "Victoria", "Q1150437", "Victoria University of Wellington"),
    ("canterbury", "University of Canterbury", "Canterbury", "Q432475", "University of Canterbury"),
    ("lincoln", "Lincoln University", "Lincoln", "Q1048626", "Lincoln University"),
    ("otago", "University of Otago", "Otago", "Q1201513", "University of Otago"),
]
ENTITY_URL = "https://www.wikidata.org/wiki/Special:EntityData/{qid}.json"
WIKIDATA_HEADERS = {"User-Agent": "nzciv-pipeline/0.1"}

EC_RELEASE = "Provider summary tables 2025"
EC_URL = ("https://www.educationcounts.govt.nz/__data/assets/excel_doc/0017/62513/"
          "Provider-summary-tables-2025.xlsx")
EC_SNAPSHOT = "20261102044111"
EC_MIRROR = f"https://web.archive.org/web/{EC_SNAPSHOT}id_/{EC_URL}"
EC_PAGE = "https://www.educationcounts.govt.nz/statistics/tertiary-participation"
EC_FILE = "provider-summary-tables-2025.xlsx"
EC_SHEET = "PRO.1"
SENTINELS = {"", "..", "-", "C", "S", "NULL", "-999", "-997", "Suppress"}


def _int(text: str | None) -> int | None:
    t = (text or "").strip().replace(",", "")
    if t in SENTINELS:
        return None
    try:
        return int(float(t))
    except ValueError:
        return None


def coordinate(entity: dict) -> tuple[float, float] | None:
    """(lon, lat) of the item's P625: the preferred-rank statement if any, else the first normal one."""
    claims = [c for c in (entity.get("claims") or {}).get("P625", []) if c.get("rank") != "deprecated"]
    claims.sort(key=lambda c: c.get("rank") != "preferred")
    for c in claims:
        v = (c.get("mainsnak") or {}).get("datavalue", {}).get("value") or {}
        if isinstance(v.get("latitude"), (int, float)) and isinstance(v.get("longitude"), (int, float)):
            return round(v["longitude"], 5), round(v["latitude"], 5)
    return None


def enrolments(rows) -> dict[str, dict[str, int | None]]:
    """{provider: {year: total enrolments}} for the Universities subsector of PRO.1. The sheet leaves the subsector
    and provider blank on many rows (merged cells), so both are carried down; the header row has 'Provider'."""
    out: dict[str, dict] = {}
    sub = prov = None
    started = False
    for r in rows:
        if r.get("C") == "Provider":
            started = True
            continue
        if not started:
            continue
        if r.get("B"):
            sub = r["B"]
        if r.get("C"):
            prov = r["C"]
        year = (r.get("D") or "").strip()
        if sub != "Universities" or not prov or prov == "Total" or not year.isdigit():
            continue
        out.setdefault(prov, {})[year] = _int(r.get("G"))
    return out


class Universities(Source):
    info = SourceInfo(
        id="universities",
        title="New Zealand's eight universities: main campuses (Wikidata) and enrolments (Education Counts)",
        publisher="Wikidata (positions); Ministry of Education Te Tāhuhu o te Mātauranga, Education Counts (enrolments)",
        homepage=EC_PAGE,
        license="Positions: CC0 (Wikidata). Enrolments: CC BY 4.0 (Ministry of Education, Education Counts); fetched "
                "from a pinned Internet Archive copy of the Ministry's file when the site refuses scripts.",
        description="The main-campus coordinates of the eight universities from their Wikidata items, and each "
        "university's students enrolled during the year in formal qualifications (all campuses and distance "
        "students; rounded by the Ministry to the nearest 5) from Education Counts' provider summary tables.",
        used_for=["Wonders: the eight universities, positioned at their main campus and ranked by enrolments"],
    )

    def fetch(self, force=False):
        for _, _, _, qid, _ in UNIVERSITIES:
            self.download(ENTITY_URL.format(qid=qid), f"wikidata/{qid}.json", force=force, headers=WIKIDATA_HEADERS)
        cached = self.raw_dir / EC_FILE
        if cached.exists() and not force:
            return
        if download_checked(self, EC_URL, EC_FILE, force=force, magic=b"PK", binary=True, skip_errors=True):
            return
        print("      publisher refused the download (bot wall); using the Internet Archive copy")
        if download_checked(self, EC_MIRROR, EC_FILE, force=force, magic=b"PK", binary=True, skip_errors=True):
            self._note_archive(EC_FILE, EC_URL, EC_SNAPSHOT)
        else:
            print(f"      enrolments not available from {EC_URL} or {EC_MIRROR}; enrolment will be null")

    def _note_archive(self, rel: str, original: str, snapshot: str) -> None:
        manifest = fetch.read_manifest(self.id)
        if rel in manifest:
            manifest[rel].update(original_url=original, snapshot=snapshot,
                                 note="archived copy (Internet Archive) of the publisher's file")
            atomic_write_text(fetch.manifest_path(self.id), json.dumps(manifest, indent=2, sort_keys=True))

    def process(self):
        files, unis = [], []
        for slug, name, short, qid, ec_name in UNIVERSITIES:
            rel = f"wikidata/{qid}.json"
            entity = json.loads((self.raw_dir / rel).read_text())["entities"]
            entity = entity.get(qid) or next(iter(entity.values()))
            pos = coordinate(entity)
            if pos is None:
                raise RuntimeError(f"{name} ({qid}) has no coordinate on Wikidata")
            files.append(rel)
            unis.append({"slug": slug, "name": name, "short": short, "qid": qid, "ec_provider": ec_name,
                         "lon": pos[0], "lat": pos[1],
                         "name_mi": ((entity.get("labels") or {}).get("mi") or {}).get("value")})
        ec_path: Path = self.raw_dir / EC_FILE
        manifest = fetch.read_manifest(self.id).get(EC_FILE) or {}
        year = None
        if ec_path.exists():
            table = enrolments(xlsx_rows(ec_path, EC_SHEET))
            year = max((y for p in table.values() for y in p), default=None)
            for u in unis:
                u["enrolment"] = (table.get(u["ec_provider"]) or {}).get(year) if year else None
            files.append(EC_FILE)
        for u in unis:
            u.setdefault("enrolment", None)
            u["enrolment_year"] = int(year) if year and u["enrolment"] is not None else None
        archived = bool(manifest.get("snapshot"))
        print(f"    {len(unis)} universities; enrolments {year or 'n/a'}"
              f"{' (Internet Archive copy ' + manifest['snapshot'] + ')' if archived else ''}: "
              + ", ".join(f"{u['short']} {u['enrolment']}" for u in unis))
        return {
            "vintage": f"Wikidata (main-campus coordinates); Education Counts {EC_RELEASE}, enrolments {year or 'n/a'}"
                       + (" (Internet Archive copy)" if archived else ""),
            "_files": files,
            "enrolment_basis": "Students enrolled at any time during the year in formal qualifications of more than "
                               "one week's full-time duration, domestic and international, all campuses and distance "
                               "students; rounded by the Ministry to the nearest 5.",
            "enrolment_year": int(year) if year else None,
            "urls": {"page": EC_PAGE, "original": EC_URL, "downloaded": manifest.get("url"),
                     "snapshot": manifest.get("snapshot")},
            "archived": archived,
            "universities": unis,
        }
