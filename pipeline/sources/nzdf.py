"""New Zealand Defence Force: the curated camps-and-bases seed and national personnel by Service.

Two sources (replacing usaciv's mirta, dmdc_personnel and oldcc_spending; PORT_PLAN §3, §5.14):

* ``nzdf_sites``      The documented seed ``pipeline/seeds/nzdf_sites.csv``: about ten NZDF camps and bases, one row
  each, with the component (army, navy, air_force, joint), a position copied from a cited record (LINZ NZ Gazetteer
  name_id, OurAirports ident or Wikidata item) and a citation showing the site is still active (NZDF Annual Report
  page). ``fetch`` downloads the OurAirports airports table and each cited Wikidata item, and ``process`` re-checks
  that every OurAirports or Wikidata row is within ``MAX_OFFSET_KM`` of its record (Gazetteer rows are checked by
  the defence builder against the ``linz_gazetteer`` interim). No boundary polygons: no open boundary of a camp or
  of the Waiouru Military Training Area was found (OpenStreetMap is not used: ODbL share-alike).
* ``nzdf_personnel``  "Total personnel by Service/Arm" from the latest NZDF Annual Report (year to 30 June 2026,
  "Our People"): Regular Force, Reserve Force (Ready and Standby) and civilian staff for the Navy, Army and Air
  Force, plus civilian staff outside the three Services. www.nzdf.mil.nz answers scripts with a 502, so ``fetch``
  tries the publisher's URL once and then the pinned Internet Archive snapshot of the same PDF (DECISIONS D5.5);
  the manifest records both URLs. ``process`` reads the figures straight out of the PDF with the standard library
  (Flate-decoded content streams, literal text strings) and checks that they add up to the report's stated totals.

There is no per-base headcount in any NZDF publication; nothing here invents one.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import zlib

from ..core import fetch
from ..core.paths import ROOT
from ..core.source import Source, SourceInfo
from ..core.store import atomic_write_text
from ._resource_util import download_checked

SEED = ROOT / "pipeline" / "seeds" / "nzdf_sites.csv"
SEED_REL = "pipeline/seeds/nzdf_sites.csv"
SEED_COLUMNS = ["id", "name", "component", "lat", "lon", "position_source", "position_ref", "position_url",
                "active_ref", "note"]
COMPONENTS = ("army", "navy", "air_force", "joint")
POSITION_SOURCES = ("linz_gazetteer", "ourairports", "wikidata")
MAX_OFFSET_KM = 0.5
SENTINELS = {"", "NULL", "null", "..", "-", "C", "S", "-999", "-997"}

OURAIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
OURAIRPORTS_FILE = "ourairports_airports.csv"
WIKIDATA_URL = "https://www.wikidata.org/wiki/Special:EntityData/{qid}.json"

REPORT_PAGE = "https://www.nzdf.mil.nz/nzdf/corporate-documents/"
REPORT_URL = "https://www.nzdf.mil.nz/assets/Uploads/DocumentLibrary/26-0450-2026-Annual-Report-FA-WEB.pdf"
REPORT_SNAPSHOT = "20261023075959"
REPORT_MIRROR = f"https://web.archive.org/web/{REPORT_SNAPSHOT}id_/{REPORT_URL}"
REPORT_FILE = "nzdf-annual-report-2026.pdf"
REPORT_TITLE = "New Zealand Defence Force Annual Report 2026 (G.55), year ended 30 June 2026"
REPORT_SECTION = "Organisational Health: Our People, 'Total personnel by Service/Arm as of 30 June 2026' (pp. 82-83)"
REPORT_LICENCE = ("CC BY 4.0: \"Crown Copyright © 2026 ... This copyright work is licensed under the Creative Commons "
                  "Attribution 4.0 International license\" (NZDF Annual Report 2026, inside cover). Read from the "
                  "Internet Archive copy because www.nzdf.mil.nz refuses scripts (HTTP 502).")


# --- pure helpers (unit-tested) --------------------------------------------------------


def clean(v):
    """Cell text with blanks and sentinels → None; other text stripped."""
    s = (v or "").strip()
    return None if s in SENTINELS else s


def read_seed(text: str) -> list[dict]:
    """Seed CSV text (lines starting '#' are documentation) → validated rows with float lat/lon.

    Raises ValueError on a missing column, an unknown component or position source, a duplicate id, or a position
    outside New Zealand."""
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    if reader.fieldnames != SEED_COLUMNS:
        raise ValueError(f"nzdf_sites.csv columns must be {SEED_COLUMNS}, got {reader.fieldnames}")
    rows, seen = [], set()
    for r in reader:
        row = {k: clean(r.get(k)) for k in SEED_COLUMNS}
        sid = row["id"]
        if not sid or not re.fullmatch(r"[a-z0-9-]+", sid) or sid in seen:
            raise ValueError(f"nzdf_sites.csv: missing, malformed or duplicate id {sid!r}")
        seen.add(sid)
        if row["component"] not in COMPONENTS:
            raise ValueError(f"nzdf_sites.csv {sid}: component must be one of {COMPONENTS}")
        if row["position_source"] not in POSITION_SOURCES or not row["position_ref"]:
            raise ValueError(f"nzdf_sites.csv {sid}: position_source must be one of {POSITION_SOURCES} with a ref")
        if not row["name"] or not row["active_ref"]:
            raise ValueError(f"nzdf_sites.csv {sid}: name and active_ref are required")
        try:
            row["lat"], row["lon"] = float(row["lat"]), float(row["lon"])
        except (TypeError, ValueError):
            raise ValueError(f"nzdf_sites.csv {sid}: lat/lon must be numbers") from None
        if not (-48 <= row["lat"] <= -34 and 165 <= row["lon"] <= 179):
            raise ValueError(f"nzdf_sites.csv {sid}: position outside the New Zealand mainland frame")
        rows.append(row)
    return rows


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (haversine, R = 6371 km)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))


def ourairports_positions(rows, idents) -> dict[str, tuple[float, float]]:
    """OurAirports airports.csv dict rows → {ident: (lat, lon)} for the wanted idents."""
    out = {}
    for r in rows:
        if r.get("ident") in idents:
            out[r["ident"]] = (float(r["latitude_deg"]), float(r["longitude_deg"]))
    return out


def wikidata_position(entity_json: dict, qid: str) -> tuple[float, float] | None:
    """Special:EntityData JSON → (lat, lon) of the item's first P625 claim, or None."""
    ent = (entity_json.get("entities") or {}).get(qid)
    if ent is None and entity_json.get("entities"):  # a redirected item comes back under its new id
        ent = next(iter(entity_json["entities"].values()))
    for claim in ((ent or {}).get("claims") or {}).get("P625", []):
        v = (claim.get("mainsnak") or {}).get("datavalue", {}).get("value")
        if v and v.get("latitude") is not None:
            return float(v["latitude"]), float(v["longitude"])
    return None


def _unescape(s: bytes) -> bytes:
    """PDF literal-string escapes (\\n \\( \\) \\\\ \\ddd) → bytes."""
    out, i = bytearray(), 0
    while i < len(s):
        c = s[i]
        if c == 0x5C and i + 1 < len(s):  # backslash
            n = s[i + 1]
            if 0x30 <= n <= 0x37:
                j = i + 1
                while j < len(s) and j < i + 4 and 0x30 <= s[j] <= 0x37:
                    j += 1
                out.append(int(s[i + 1:j], 8) & 0xFF)
                i = j
                continue
            out.append({0x6E: 0x0A, 0x72: 0x0D, 0x74: 0x09, 0x62: 0x08, 0x66: 0x0C}.get(n, n))
            i += 2
            continue
        out.append(c)
        i += 1
    return bytes(out)


_STREAM = re.compile(rb"stream\r?\n")
_LITERAL = re.compile(rb"\(((?:\\.|[^\\)])*)\)", re.S)


def pdf_texts(data: bytes):
    """Yield the concatenated literal text strings of each Flate-compressed stream in a PDF (page content streams
    of a PDF with simple fonts; other streams yield noise or nothing). Standard library only."""
    for m in _STREAM.finditer(data):
        start = m.end()
        end = data.find(b"endstream", start)
        if end < 0:
            continue
        try:
            raw = zlib.decompress(data[start:end])
        except zlib.error:
            continue
        if b"BT" not in raw:
            continue
        yield b"".join(_unescape(s) for s in _LITERAL.findall(raw)).decode("latin-1")


def _n(s: str) -> int:
    return int(s.replace(",", ""))


_NUM = r"([\d,]+)"
_SERVICE = (r"{name}\s*Regular Force\s*" + _NUM + r"\s*Reserve Force\s*" + _NUM + r"\s*Civilian\s*" + _NUM)
PERSONNEL_RE = re.compile(
    _SERVICE.format(name="NAVY") + r"\s*" + _SERVICE.format(name="ARMY") + r"\s*" + _SERVICE.format(name="AIR FORCE")
    + r"\s*CIVILIAN\s*Civilian\s*" + _NUM + r"\s*Total personnel by Service/Arm as of (\d{1,2} \w+ \d{4})")
TOTAL_RE = re.compile(r"As of (\d{1,2} \w+ \d{4}), the NZDF\s*is made up of\s*" + _NUM + r"\s*Regular Force personnel")


def parse_personnel(text: str) -> dict | None:
    """Annual-report page text → personnel by Service, or None if the table is not in this text.

    Raises ValueError when the figures do not add up to the report's stated total."""
    m = PERSONNEL_RE.search(text)
    if not m:
        return None
    v = [_n(x) for x in m.groups()[:10]]
    as_of = m.group(11)
    by = {"navy": {"regular": v[0], "reserve": v[1], "civilian": v[2]},
          "army": {"regular": v[3], "reserve": v[4], "civilian": v[5]},
          "air_force": {"regular": v[6], "reserve": v[7], "civilian": v[8]},
          "other": {"regular": None, "reserve": None, "civilian": v[9]}}
    for rec in by.values():
        rec["total"] = sum(x for x in (rec["regular"], rec["reserve"], rec["civilian"]) if x is not None)
    totals = {k: sum(by[s][k] or 0 for s in by) for k in ("regular", "reserve", "civilian")}
    totals["total"] = sum(totals.values())
    t = TOTAL_RE.search(text)
    stated = _n(t.group(2)) if t else None
    if stated is not None and stated != totals["total"]:
        raise ValueError(f"NZDF personnel: by-Service figures sum to {totals['total']}, the report says {stated}")
    return {"as_of": as_of, "by_service": by, "totals": totals, "stated_total": stated}


def iso_date(text: str) -> str | None:
    """'30 June 2026' → '2026-06-30'."""
    months = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
              "november", "december"]
    m = re.fullmatch(r"(\d{1,2}) (\w+) (\d{4})", (text or "").strip())
    if not m or m.group(2).lower() not in months:
        return None
    return f"{m.group(3)}-{months.index(m.group(2).lower()) + 1:02d}-{int(m.group(1)):02d}"


# --- sources -----------------------------------------------------------------------------


class NzdfSites(Source):
    info = SourceInfo(
        id="nzdf_sites",
        title="NZDF camps and bases (curated seed)",
        publisher="nzciv (curated); positions from LINZ NZ Gazetteer, OurAirports and Wikidata",
        homepage="https://www.nzdf.mil.nz/",
        license="The list is this project's own selection. Positions: LINZ NZ Gazetteer, CC BY 4.0 (Toitū Te Whenua "
                "LINZ / New Zealand Geographic Board); OurAirports, public domain (\"all of our data is in the Public "
                "Domain\"); Wikidata, CC0 1.0. Activity citations: NZDF Annual Reports 2025 and 2026, CC BY 4.0 (Crown "
                "copyright).",
        description="About ten New Zealand Defence Force camps and bases (Army, Navy, Air Force) and Headquarters NZDF, "
        "each placed from a named public record and shown to be in use by a mention in a recent NZDF Annual Report. "
        "A curated list, kept small on purpose: no per-base headcount or boundary is published.",
        used_for=["Defence layer (camps and bases on the map)", "Encampment rule for cities"],
    )

    def _rows(self) -> list[dict]:
        return read_seed(SEED.read_text(encoding="utf-8"))

    def fetch(self, force=False):
        rows = self._rows()
        if any(r["position_source"] == "ourairports" for r in rows):
            self.download(OURAIRPORTS_URL, OURAIRPORTS_FILE, force=force)
        for r in rows:
            if r["position_source"] == "wikidata":
                qid = r["position_ref"]
                self.download(WIKIDATA_URL.format(qid=qid), f"wikidata/{qid}.json", force=force)

    def process(self):
        rows = self._rows()
        files, checked = [], {}
        idents = {r["position_ref"] for r in rows if r["position_source"] == "ourairports"}
        ref = {}
        if idents:
            with open(self.raw_dir / OURAIRPORTS_FILE, encoding="utf-8", newline="") as f:
                ref.update({("ourairports", k): v for k, v in ourairports_positions(csv.DictReader(f), idents).items()})
            files.append(OURAIRPORTS_FILE)
        for r in rows:
            if r["position_source"] == "wikidata":
                rel = f"wikidata/{r['position_ref']}.json"
                pos = wikidata_position(json.loads((self.raw_dir / rel).read_text()), r["position_ref"])
                if pos:
                    ref[("wikidata", r["position_ref"])] = pos
                files.append(rel)
        for r in rows:
            src = r["position_source"]
            if src == "linz_gazetteer":
                checked[r["id"]] = None  # checked by the defence builder against the linz_gazetteer interim
                continue
            pos = ref.get((src, r["position_ref"]))
            if pos is None:
                raise RuntimeError(f"nzdf_sites {r['id']}: {src} record {r['position_ref']} not found or has no position")
            d = distance_km(r["lat"], r["lon"], *pos)
            if d > MAX_OFFSET_KM:
                raise RuntimeError(f"nzdf_sites {r['id']}: seed position is {d:.2f} km from {src} {r['position_ref']}")
            checked[r["id"]] = round(d, 3)
        by = {c: sum(r["component"] == c for r in rows) for c in COMPONENTS}
        print(f"    {len(rows)} sites ({', '.join(f'{v} {k}' for k, v in by.items())}); positions re-checked against "
              f"their records: {sum(v is not None for v in checked.values())} (max offset "
              f"{max((v for v in checked.values() if v is not None), default=0):.3f} km), "
              f"{sum(v is None for v in checked.values())} left to the builder (Gazetteer)")
        return {
            "vintage": "nzciv curated NZDF sites (seed retrieved 2026-12-02)",
            "_files": files,
            "seed": SEED_REL,
            "max_offset_km": MAX_OFFSET_KM,
            "rule": "Curated: the main camps and bases of the New Zealand Army, Royal New Zealand Navy and Royal New "
                    "Zealand Air Force, and Headquarters NZDF. Each is still in use (cited NZDF Annual Report page); "
                    "smaller sites are left out on purpose.",
            "sites": rows,
            "position_offset_km": checked,
        }


class NzdfPersonnel(Source):
    info = SourceInfo(
        id="nzdf_personnel",
        title="NZDF personnel by Service (NZDF Annual Report 2026)",
        publisher="New Zealand Defence Force – Te Ope Kātua o Aotearoa",
        homepage=REPORT_PAGE,
        license=REPORT_LICENCE,
        description="Regular Force, Reserve Force (Ready and Standby) and civilian staff of the Navy, Army and Air Force, "
        "and civilian staff outside the three Services, as at 30 June 2026, from the NZDF Annual Report. National "
        "totals only: NZDF publishes no headcount by camp or base. www.nzdf.mil.nz blocks automated downloads, so the "
        "report is an archived copy (Internet Archive) of NZDF's own file.",
        used_for=["Defence advisor: national personnel by Service"],
    )

    def fetch(self, force=False):
        cached = self.raw_dir / REPORT_FILE
        if cached.exists() and not force:
            return
        path = download_checked(self, REPORT_URL, REPORT_FILE, force=force, magic=b"%PDF", binary=True,
                                skip_errors=True)
        if path is None:
            print("      publisher refused the download (HTTP 502 to scripts); using the Internet Archive copy")
            path = download_checked(self, REPORT_MIRROR, REPORT_FILE, force=force, magic=b"%PDF", binary=True,
                                    skip_errors=True)
            if path is None:
                raise RuntimeError(f"NZDF Annual Report not available from {REPORT_URL} or {REPORT_MIRROR}")
            self._note_archive(REPORT_FILE, REPORT_URL, REPORT_SNAPSHOT)

    def _note_archive(self, rel: str, original: str, snapshot: str) -> None:
        """Add the publisher's URL and the snapshot timestamp to the manifest entry (DECISIONS D5.5)."""
        manifest = fetch.read_manifest(self.id)
        if rel in manifest:
            manifest[rel]["original_url"] = original
            manifest[rel]["snapshot"] = snapshot
            manifest[rel]["note"] = "archived copy (Internet Archive) of the publisher's file"
            atomic_write_text(fetch.manifest_path(self.id), json.dumps(manifest, indent=2, sort_keys=True))

    def process(self):
        data = (self.raw_dir / REPORT_FILE).read_bytes()
        found = None
        for text in pdf_texts(data):
            found = parse_personnel(text)
            if found:
                break
        if not found:
            raise RuntimeError("NZDF Annual Report: 'Total personnel by Service/Arm' table not found in the PDF text")
        if found["stated_total"] is None:
            raise RuntimeError("NZDF Annual Report: the stated personnel total was not found next to the table")
        manifest = fetch.read_manifest(self.id).get(REPORT_FILE, {})
        archived = bool(manifest.get("snapshot"))
        t = found["totals"]
        print(f"    as of {found['as_of']}: {t['total']:,} personnel = {t['regular']:,} Regular Force + "
              f"{t['reserve']:,} Reserve Force + {t['civilian']:,} civilian staff (matches the stated total); "
              f"report {'archived copy ' + manifest['snapshot'] if archived else 'direct'}")
        return {
            "vintage": f"NZDF Annual Report 2026, personnel as at {found['as_of']}"
                       + (" (Internet Archive copy)" if archived else ""),
            "_files": [REPORT_FILE],
            "report": REPORT_TITLE,
            "section": REPORT_SECTION,
            "urls": {"page": REPORT_PAGE, "original": REPORT_URL, "downloaded": manifest.get("url"),
                     "snapshot": manifest.get("snapshot")},
            "archived": archived,
            "as_of": iso_date(found["as_of"]),
            "as_of_text": found["as_of"],
            "by_service": found["by_service"],
            "totals": found["totals"],
            "stated_total": found["stated_total"],
            "labels": {"navy": "Royal New Zealand Navy", "army": "New Zealand Army",
                       "air_force": "Royal New Zealand Air Force",
                       "other": "Civilian staff outside the three Services (the report's 'Civilian' Service/Arm)"},
            "notes": {"regular": "Regular Force: full-time members of the Armed Forces.",
                      "reserve": "Reserve Force: part-time sailors, soldiers and aviators; includes the Ready and "
                                 "Standby Reserve (report footnote 20).",
                      "civilian": "Civilian staff, including locally employed civilians overseas."},
        }
