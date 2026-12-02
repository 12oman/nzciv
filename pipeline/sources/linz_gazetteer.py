"""New Zealand Gazetteer (NZGB / LINZ): place names with macrons and dual names, and their positions.

The keyless bulk CSV (about 21 MB, 54,752 rows, UTF-8 with a BOM) is streamed row by row and cut down
to the names the map can use, inside the map frame (mainland, offshore islands, Chathams; not the
Kermadecs, the sub-Antarctic islands, Antarctica or the sea floor):

* settlement: City, Town, Village, Suburb, Locality
* peak: Hill (the gazetteer's type for mountains, e.g. "Aoraki/Mount Cook"), Peak, Volcano, Range
* lake, stream (rivers and streams), island, bay
* cape: Cape, Point, Peninsula, and Place names beginning "Cape " (Cape Reinga is a Place)
* defence: Place/Facility/Area names of military camps and bases (Linton, Burnham, Waiouru Military Camp)

Status. Many names in everyday use are not official: Auckland, Christchurch, Hamilton and Dunedin are
"City, Unofficial Recorded", Waiheke Island is "Unofficial Recorded". So every *current* name is kept
with its published status and an ``official`` flag (status starting "Official"), and consumers prefer
official names. Names whose status is "Unofficial Replaced" or "Unofficial Discontinued" are dropped
(the name is no longer in use); the one exception is the defence category, whose camp names are all
"Unofficial Discontinued" in the gazetteer but still mark the camp's position. Streams and peaks are
kept only when official (17,000 streams and 9,000 hills otherwise; the major rivers are official).

Names are exactly as published. ``parts`` splits a dual name on "/" (the separator is written both
"a/b" and "a / b"). Match names with ``core.names.fold``.
"""

from __future__ import annotations

import csv
import re

from ..core.source import Source, SourceInfo
from .linz_coastline import FRAMES

URL = "https://gazetteer.linz.govt.nz/gaz.csv"
FILE = "gaz.csv"
HEADER_START = "name_id,name,status,feat_id,feat_type"

CATEGORY = {
    "City": "settlement", "Town": "settlement", "Village": "settlement", "Suburb": "settlement",
    "Locality": "settlement",
    "Hill": "peak", "Peak": "peak", "Volcano": "peak", "Range": "peak",
    "Lake": "lake", "Stream": "stream", "Island": "island", "Bay": "bay",
    "Cape": "cape", "Point": "cape", "Peninsula": "cape",
}
OFFICIAL_ONLY = {"stream", "peak"}
DROPPED_STATUS = {"Unofficial Replaced", "Unofficial Discontinued"}
DEFENCE = re.compile(r"\b(military camp|army camp|defence|air base|airbase|naval base|rnzaf)\b", re.I)
SENTINELS = {"", "NULL", "..", "C", "S", "-999", "-997", "Suppress", "TBI"}


def _clean(v: str | None) -> str | None:
    v = (v or "").strip()
    return None if v in SENTINELS else v


def _int(v: str | None) -> int | None:
    v = _clean(v)
    return int(v) if v and v.isdigit() else None


def _height(v: str | None) -> int | None:
    """"1,240m", "2400", "600m" → metres; anything else → None."""
    v = _clean(v)
    if not v:
        return None
    m = re.fullmatch(r"(\d[\d,]*)\s*m?", v)
    return int(m.group(1).replace(",", "")) if m else None


def in_frame(lon: float, lat: float) -> bool:
    return any(x0 <= lon <= x1 and y0 <= lat <= y1 for _, x0, y0, x1, y1 in FRAMES)


def category_of(feat_type: str, name: str) -> str | None:
    if feat_type in ("Place", "Facility", "Area", "Government Purpose Reserve") and DEFENCE.search(name):
        return "defence"
    if feat_type == "Place" and name.startswith("Cape "):
        return "cape"
    return CATEGORY.get(feat_type)


def keep(row: dict) -> dict | None:
    """The interim record for one CSV row, or None if the row is not kept."""
    name = (row.get("name") or "").strip()
    status = (row.get("status") or "").strip()
    cat = category_of((row.get("feat_type") or "").strip(), name)
    if not name or cat is None:
        return None
    official = status.startswith("Official")
    if cat != "defence" and (status in DROPPED_STATUS or (cat in OFFICIAL_ONLY and not official)):
        return None
    try:
        lat, lon = float(row["crd_latitude"]), float(row["crd_longitude"])
    except (TypeError, ValueError):
        return None
    lon = lon - 360.0 if lon > 180.0 else lon
    if (row.get("crd_datum") or "").strip() not in ("NZGD2000", "") or not in_frame(lon, lat):
        return None
    parts = [p.strip() for p in name.split("/") if p.strip()]
    return {
        "id": _int(row.get("name_id")),
        "feat_id": _int(row.get("feat_id")),
        "name": name,
        "parts": parts if len(parts) > 1 else None,
        "feat_type": row["feat_type"].strip(),
        "category": cat,
        "status": status,
        "official": official,
        "maori_name": _clean(row.get("maori_name")),  # as published: Yes | No | Moriori | Yes Moriori
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "label_hierarchy": _int(row.get("label_hierarchy")),
        "height_m": _height(row.get("height")),
    }


def parse(lines) -> tuple[list[dict], int]:
    """Stream CSV text lines (BOM already stripped) → (kept records, rows read)."""
    reader = csv.DictReader(lines)
    out, n = [], 0
    for row in reader:
        n += 1
        rec = keep(row)
        if rec is not None:
            out.append(rec)
    return out, n


class LinzGazetteer(Source):
    info = SourceInfo(
        id="linz_gazetteer",
        title="New Zealand Gazetteer of place names",
        publisher="Toitū Te Whenua Land Information New Zealand (LINZ) for the New Zealand Geographic Board "
        "Ngā Pou Taunaha o Aotearoa",
        homepage="https://gazetteer.linz.govt.nz/",
        license="CC BY 4.0 (Toitū Te Whenua LINZ / New Zealand Geographic Board)",
        description="Official and recorded place names with their macrons and dual names, feature type, status and "
        "position: settlements, mountains, lakes, rivers, islands, bays, capes and military camps inside the map "
        "frame. Each name keeps its gazetteer status; official names are preferred wherever there is a choice.",
        used_for=["City and town positions", "Official names with macrons (rivers, lakes, peaks)", "Defence camp positions"],
    )

    def fetch(self, force=False):
        path = self.download(URL, FILE, force=force)
        with open(path, encoding="utf-8-sig") as f:
            first = f.readline()
        if not first.startswith(HEADER_START):
            self.discard(FILE)
            raise RuntimeError(f"{URL}: not the gazetteer CSV (first line {first[:80]!r})")

    def process(self):
        with open(self.raw_dir / FILE, encoding="utf-8-sig", newline="") as f:
            names, rows = parse(f)
        # The publisher's row order changes between downloads; sort by name id so the interim (and anything that
        # picks among rows sharing a name) does not depend on it.
        names.sort(key=lambda r: (r["id"] is None, r["id"] or 0))
        by_cat: dict[str, int] = {}
        for r in names:
            by_cat[r["category"]] = by_cat.get(r["category"], 0) + 1
        if rows < 50_000 or by_cat.get("settlement", 0) < 1000 or by_cat.get("defence", 0) < 3:
            raise RuntimeError(f"{self.id}: unexpected contents ({rows} rows, {by_cat})")
        print(f"    {len(names)} of {rows} names kept: {dict(sorted(by_cat.items()))}")
        return {
            "vintage": f"NZ Gazetteer bulk CSV ({rows} names)",
            "rows_in_file": rows,
            "rules": {
                "categories": {**{k: v for k, v in CATEGORY.items()}, "Place 'Cape …'": "cape",
                               "Place/Facility/Area military camp or base": "defence"},
                "official_only": sorted(OFFICIAL_ONLY),
                "dropped_status": sorted(DROPPED_STATUS),
                "frames": {name: [x0, y0, x1, y1] for name, x0, y0, x1, y1 in FRAMES},
            },
            "names": names,
            "_files": [FILE],
        }
