"""NEMA declared states of emergency (civildefence.govt.nz). Replaces nothing in usaciv (FEMA declarations were the
nearest US analogue; their module is gone).

* ``nema_emergencies``  The National Emergency Management Agency's historical list "Declared states of emergency"
  (one HTML table: Year, Region, Hazard Type, Locality, Start Date, End Date, Declared Days, Comment; every local and
  national declaration since 2002, newest first).

civildefence.govt.nz answers scripts with a Cloudflare 403 (checked 2026-12-02 with this pipeline's normal client and
with a browser User-Agent). DECISIONS D5.5: the fetch tries the publisher's page once, then the pinned Internet Archive
snapshot ``20260930100232`` of the same page (the page moved from ``/resources/previous-emergencies/…`` to
``/emergency-events/previous-emergencies/…`` in 2025; the older path's last snapshot, 2025-08-29, stops in July 2025).
The manifest entry records the downloaded URL, the publisher's ``original_url`` and the ``snapshot`` timestamp. The
Archive serves the stored page gzip-encoded, and urllib does not decode it, so ``process()`` gunzips when it must.

Rows are kept as published (strings stripped, ``-`` and blanks → None). Dates are d/m/yyyy, sometimes d/m/yy
(→ 20yy). "Nil" rows (a year with no declaration: 2012, 2014) are kept apart as ``nil_years``. Hazard types are
published with mixed case ("Severe weather" / "Severe Weather"): ``type`` is a lower-case id, ``hazard`` the text.

Area mapping (used by the disasters builder, unit-tested here): the Region column is a CDEM group name (mostly a
region, sometimes a district such as "Kaikoura" or "Buller", or "Nelson-Tasman", "National", "Nil"); the Locality is
"Region", "District", a ward, one or more districts or cities, or a list of regions. ``map_area`` turns both into
region codes, whole-region declarations and named TAs (rules in AREA_RULE). Iwi or hapū areas are never mapped.
"""

from __future__ import annotations

import gzip
import json
import re
import unicodedata
from datetime import date
from html.parser import HTMLParser

from ..core import fetch
from ..core.source import Source, SourceInfo
from ..core.store import atomic_write_text
from ._resource_util import download_checked

PAGE_URL = "https://www.civildefence.govt.nz/emergency-events/previous-emergencies/declared-states-of-emergency"
SNAPSHOT = "20260930100232"
MIRROR_URL = f"https://web.archive.org/web/{SNAPSHOT}id_/{PAGE_URL}"
FILE = "declared-states-of-emergency.html"
LICENCE = ("CC BY 4.0: \"Unless indicated otherwise for specific items or collections of content …, this copyright "
           "material is licensed for re-use under the Creative Commons Attribution 4.0 International licence\" "
           "(National Emergency Management Agency, civildefence.govt.nz/about/copyright, read from the Internet "
           "Archive snapshot 20261118075839 because the live site blocks scripts)")
ATTRIB = "National Emergency Management Agency (NEMA), Te Rākau Whakamarumaru"

HEADER = ["Year", "Region", "Hazard Type", "Locality", "Start Date", "End Date", "Declared Days", "Comment"]
SENTINELS = {"", "-", "–", "—", "n/a", "N/A", "NULL", "null", "None"}

# REGC 2025 codes by normalised CDEM group / region name (see norm()).
REGION_NAMES = {
    "northland": ["01"], "auckland": ["02"], "waikato": ["03"], "bay of plenty": ["04"], "gisborne": ["05"],
    "tairawhiti": ["05"], "hawkes bay": ["06"], "taranaki": ["07"], "manawatu wanganui": ["08"],
    "manawatu whanganui": ["08"], "wellington": ["09"], "west coast": ["12"], "canterbury": ["13"], "otago": ["14"],
    "southland": ["15"], "nelson tasman": ["16", "17"], "tasman": ["16"], "nelson": ["17"], "marlborough": ["18"],
    "chatham islands": ["99"],
}
# Short forms the list uses for a TA whose Stats NZ name differs (normalised): → TA code.
TA_ALIASES = {"queenstown": "070", "queenstown lakes": "070"}
TA_SUFFIXES = (" district", " city", " territory")

AREA_RULE = (
    "Areas are read from NEMA's Region and Locality columns. Region names (CDEM group names such as Tairāwhiti or "
    "Nelson-Tasman included) give the regions. A Locality of 'Region', the region's own name or a CDEM 'Group Area' "
    "is a whole-region declaration; a state of national emergency for 'National' (Region and Locality) covers every "
    "region, and one that lists regions covers those regions. A TA is named when its Stats NZ name ('Selwyn "
    "District', 'Dunedin City') or its name without 'District'/'City' ('Selwyn', 'Dunedin') appears in either column "
    "(short names that are also region names, e.g. Waikato or Wellington, count only with 'District'/'City'); "
    "'Queenstown' is Queenstown-Lakes; a ward named after its TA ('Taupo Ward') names that TA. A region with a single "
    "TA (Auckland, Gisborne, Marlborough, Nelson, Tasman, the Chatham Islands) names that TA. Other wards, towns and "
    "'District' alone are not mapped below the region. "
    "A TA is counted as covered by a declaration that names it or covers a whole region it lies in (in part)."
)


# --- pure helpers (unit-tested) --------------------------------------------------------


def clean(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.replace("\xa0", " ").split())
    return None if v in SENTINELS else v


def norm(s: str | None) -> str:
    """Lower case, macrons and other accents stripped, apostrophes dropped, punctuation to spaces, single-spaced."""
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"['’‘`]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def parse_date(s: str | None) -> str | None:
    """d/m/yyyy or d/m/yy (→ 20yy) → ISO date; anything else None."""
    s = clean(s)
    if not s:
        return None
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})", s)
    if not m:
        return None
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if y < 100:
        y += 2000
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def parse_int(s: str | None) -> int | None:
    s = clean(s)
    return int(s) if s and s.isdigit() else None


def type_id(hazard: str | None) -> str | None:
    """'Severe Weather' → 'severe_weather' (case and spacing folded)."""
    n = norm(hazard)
    return n.replace(" ", "_") or None


class _Tables(HTMLParser):
    """Rows of every top-level <table> (cells' text; nested tables are folded into their cell's text)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self.depth = 0
        self.row: list[str] | None = None
        self.cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.depth += 1
            if self.depth == 1:
                self.tables.append([])
        elif self.depth == 1 and tag == "tr":
            self.row = []
        elif self.depth == 1 and tag in ("td", "th") and self.row is not None:
            self.cell = []
        elif tag == "br" and self.cell is not None:
            self.cell.append(" ")

    def handle_endtag(self, tag):
        if tag == "table":
            self.depth = max(0, self.depth - 1)
        elif self.depth == 1 and tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).replace("\xa0", " ").split()))
            self.cell = None
        elif self.depth == 1 and tag == "tr" and self.row is not None:
            self.tables[-1].append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def html_tables(text: str) -> list[list[list[str]]]:
    p = _Tables()
    p.feed(text)
    p.close()
    return p.tables


def decode(raw: bytes) -> str:
    """Page bytes → text; gunzips an Internet Archive body stored gzip-encoded."""
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", errors="replace")


def parse_page(text: str) -> tuple[list[dict], list[int]]:
    """(declarations, nil years) from the page. Raises if no table has the expected header."""
    for rows in html_tables(text):
        if not rows or [norm(h) for h in rows[0]] != [norm(h) for h in HEADER]:
            continue
        out, nil = [], []
        for r in rows[1:]:
            if len(r) != len(HEADER):
                continue
            year, region, hazard, locality, start, end, days, comment = (clean(c) for c in r)
            if norm(region) == "nil":
                if year and year.isdigit():
                    nil.append(int(year))
                continue
            if not (region or locality):
                continue
            out.append({
                "year": int(year) if year and year.isdigit() else None,
                "region": region, "hazard": hazard, "type": type_id(hazard), "locality": locality,
                "start": parse_date(start), "end": parse_date(end), "days": parse_int(days), "comment": comment,
            })
        return out, sorted(set(nil))
    raise ValueError(f"no table with the header {HEADER}")


def looks_like_list(text: str) -> bool:
    """True if the page holds the declarations table (a Cloudflare challenge or error page does not)."""
    try:
        return len(parse_page(text)[0]) > 0
    except ValueError:
        return False


def _has(text: str, phrase: str) -> bool:
    return bool(phrase) and f" {phrase} " in f" {text} "


def _blank(text: str, phrase: str) -> str:
    return f" {text} ".replace(f" {phrase} ", " | ").strip()


def regions_in(text: str) -> list[str]:
    """REGC codes of the region names in a normalised text, longest names first (so 'nelson tasman' wins)."""
    out = []
    for name in sorted(REGION_NAMES, key=len, reverse=True):
        if _has(text, name):
            for c in REGION_NAMES[name]:
                if c not in out:
                    out.append(c)
            text = _blank(text, name)
    return out


def tas_in(text: str, tas: list[tuple[str, str]]) -> list[str]:
    """TA codes named in a normalised text (see AREA_RULE). `tas` = [(code, Stats NZ name)]."""
    found = []
    for code, name in sorted(tas, key=lambda t: -len(norm(t[1]))):
        full = norm(name)
        if full.endswith(TA_SUFFIXES) and _has(text, full):
            found.append(code)
            text = _blank(text, full)
    for name in sorted(REGION_NAMES, key=len, reverse=True):
        text = _blank(text, name) if _has(text, name) else text
    for code, name in tas:
        full = norm(name)
        stem = next((full[: -len(s)] for s in TA_SUFFIXES if full.endswith(s)), full)
        if code not in found and stem not in REGION_NAMES and _has(text, stem):
            found.append(code)
    for alias, code in TA_ALIASES.items():
        if code not in found and _has(text, alias):
            found.append(code)
    return found


def map_area(region: str | None, locality: str | None, tas: list[tuple[str, str]], ta_region: dict[str, str],
             all_regions: list[str]) -> dict:
    """{regions, whole_regions, tas, national} for one declaration (REGC codes and TA codes; see AREA_RULE).

    `ta_region` = TA code → the REGC code of its largest part; `all_regions` = every REGC code on the map."""
    nr, nl = norm(region), norm(locality)
    national = nr == "national" or nl == "national"
    reg_r = regions_in(nr)
    reg_l = regions_in(nl)
    whole: list[str] = []
    if nr == "national" and nl == "national":
        whole = list(all_regions)
    elif nl == "region" or nl in REGION_NAMES or "group area" in nl:
        whole = reg_r or reg_l
    elif reg_l and (nr == "national" or _has(nl, "regions") or _has(nl, "region")):
        whole = reg_l
    named = tas_in(f"{nr} | {nl}", tas)
    regions = []
    for c in reg_r + reg_l + whole:
        if c not in regions:
            regions.append(c)
    if not regions:
        for t in named:
            c = ta_region.get(t)
            if c and c not in regions:
                regions.append(c)
    single = {}
    for t, c in ta_region.items():
        single.setdefault(c, []).append(t)
    for c in regions:
        if len(single.get(c, [])) == 1 and single[c][0] not in named:
            named.append(single[c][0])
    return {"regions": regions, "whole_regions": [c for c in all_regions if c in whole], "tas": sorted(named),
            "national": national}


# --- source ----------------------------------------------------------------------------


class NemaEmergencies(Source):
    info = SourceInfo(
        id="nema_emergencies",
        title="NEMA declared states of emergency, 2002 onward",
        publisher=ATTRIB,
        homepage=PAGE_URL,
        license=LICENCE,
        description="The National Emergency Management Agency's list of declared states of local and national "
        "emergency since 2002: region (CDEM group), hazard type, locality, start and end dates, days declared and a "
        "short comment. civildefence.govt.nz blocks automated downloads, so the page is an archived copy (Internet "
        f"Archive snapshot {SNAPSHOT}) of NEMA's own page. A declaration is an administrative act that gives "
        "emergency powers, not a measure of damage.",
        used_for=["Disasters: declared states of emergency, by region and TA"],
    )

    def fetch(self, force=False):
        cached = self.raw_dir / FILE
        if cached.exists() and not force:
            return
        path = download_checked(self, PAGE_URL, FILE, force=True, skip_errors=True)
        if path is not None and looks_like_list(decode(path.read_bytes())):
            return
        if path is not None:
            print("      publisher page has no declarations table (bot wall?); discarding it")
            self.discard(FILE)
        print("      publisher refused the download (bot wall); using the Internet Archive copy")
        path = download_checked(self, MIRROR_URL, FILE, force=True, skip_errors=True)
        if path is None or not looks_like_list(decode(path.read_bytes())):
            if path is not None:
                self.discard(FILE)
            raise RuntimeError(f"NEMA declarations not available from {PAGE_URL} or {MIRROR_URL}")
        self._note_archive(FILE, PAGE_URL, SNAPSHOT)

    def _note_archive(self, rel: str, original: str, snapshot: str) -> None:
        """Add the publisher's URL and the snapshot timestamp to the manifest entry (DECISIONS D5.5)."""
        manifest = fetch.read_manifest(self.id)
        if rel in manifest:
            manifest[rel]["original_url"] = original
            manifest[rel]["snapshot"] = snapshot
            manifest[rel]["note"] = "archived copy (Internet Archive) of the publisher's page"
            atomic_write_text(fetch.manifest_path(self.id), json.dumps(manifest, indent=2, sort_keys=True))

    def process(self):
        p = self.raw_dir / FILE
        if not p.exists():
            raise FileNotFoundError(f"{self.id}: {FILE} not downloaded (run fetch {self.id})")
        rows, nil = parse_page(decode(p.read_bytes()))
        entry = fetch.read_manifest(self.id).get(FILE, {})
        snap = entry.get("snapshot")
        bad = [r for r in rows if r["start"] is None]
        if bad:
            print(f"    ! {len(bad)} rows without a readable start date, e.g. {bad[0]}")
        rows.sort(key=lambda r: (r["start"] or "", r["end"] or "", r["region"] or "", r["locality"] or ""),
                  reverse=True)
        years = [r["start"][:4] for r in rows if r["start"]]
        span = f"{min(years)}–{max(years)}" if years else "?"
        retrieved = str(entry.get("retrieved"))[:10]
        archived = f"archived {snap[:4]}-{snap[4:6]}-{snap[6:8]}" if snap else f"as of {retrieved}"
        print(f"    {len(rows)} declarations {span}; nil years {nil}; {archived}")
        return {
            "vintage": f"NEMA declared states of emergency {span} (list {archived})",
            "_files": [FILE],
            "url": PAGE_URL,
            "archived_url": entry.get("url") if snap else None,
            "snapshot": snap,
            "area_rule": AREA_RULE,
            "nil_years": nil,
            "declarations": rows,
        }
