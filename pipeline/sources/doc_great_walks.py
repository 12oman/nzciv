"""DOC Great Walks: bookings and bednights by walk (``doc_great_walks``), and a map point for each walk (``doc_walks``).

* ``doc_great_walks``: the HTML tables on DOC's "Great Walks booking numbers" page: per walk and season (year to
  30 June), realised bookings, revenue, bednights booked by New Zealanders and by international visitors, and total
  bednights. A bednight is one person for one night in a DOC hut or campsite on the walk, so a three-night walker counts
  three times: bednights are not walkers. "-" (no data, e.g. Lake Waikaremoana in 2020/21) is null. The page notes that
  its Great Walks total leaves out Lake Waikaremoana (managed with Te Uru Taumatua), which has its own table.
* ``doc_walks``: one point per Great Walk from DOC's keyless ArcGIS Online layers (CC BY 4.0): the DOC Walking and
  Tramping Experiences point of the walk; for the Heaphy and Milford tracks, which have no point in that layer, a hut
  on the track (DOC Huts); for the Whanganui Journey (a river journey), DOC's Whanganui Journey point. The anchor of
  every walk is listed in ``WALKS`` and copied into the interim.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser

from ..core.source import Source, SourceInfo
from . import _linz_arcgis as ag

PAGE_URL = ("https://www.doc.govt.nz/about-us/our-role/managing-conservation/recreation-management/"
            "great-walks-management/great-walks-visitor-numbers/")
PAGE_FILE = "great-walks-visitor-numbers.html"

AGOL = "https://services1.arcgis.com/3JjYDyG3oajxU6HO/arcgis/rest/services"
WALKS_LAYER = f"{AGOL}/DOC_Walking_Experiences/FeatureServer/0"
HUTS_LAYER = f"{AGOL}/DOC_Huts_Open_Data/FeatureServer/0"
JOURNEY_LAYER = f"{AGOL}/DOC_WhanganuiJourneyPoint_DTO/FeatureServer/0"

# Table caption on DOC's page → (slug, official name, anchor layer, anchor feature name). The captions call two walks
# by other names ("Tongariro Track", "Whanganui Track"); DOC's own bookings table and walk pages use the names here.
WALKS = {
    "Abel Tasman Track Great Walk": ("abel-tasman-coast-track", "Abel Tasman Coast Track", "walk", "Abel Tasman Coast Track"),
    "Heaphy Track Great Walk": ("heaphy-track", "Heaphy Track", "hut", "Perry Saddle Hut"),
    "Kepler Track Great Walk": ("kepler-track", "Kepler Track", "walk", "Kepler Track"),
    "Lake Waikaremoana Great Walk": ("lake-waikaremoana-track", "Lake Waikaremoana Track", "walk", "Lake Waikaremoana Track"),
    "Milford Track Great Walk": ("milford-track", "Milford Track", "hut", "Mintaro Hut (2021)"),
    "Paparoa Track Great Walk": ("paparoa-track", "Paparoa Track", "walk", "Paparoa Track"),
    "Rakiura Track Great Walk": ("rakiura-track", "Rakiura Track", "walk", "Rakiura Track"),
    "Routeburn Track Great Walk": ("routeburn-track", "Routeburn Track", "walk", "Routeburn Track"),
    "Tongariro Track Great Walk": ("tongariro-northern-circuit", "Tongariro Northern Circuit", "walk", "Tongariro Northern Circuit"),
    "Whanganui Track Great Walk": ("whanganui-journey", "Whanganui Journey", "journey", "Whanganui Journey"),
}
TOTAL_CAPTION = "Great Walks total"
ANCHOR_LAYERS = {"walk": "DOC Walking and Tramping Experiences", "hut": "DOC Huts",
                 "journey": "DOC Whanganui Journey point"}
ROW_KEYS = {"Bookings": "bookings", "Revenue (excl GST)": "revenue_nzd", "Bednights NZ": "bednights_nz",
            "Bednights Int": "bednights_intl", "Total bednights": "bednights"}
SEASON = re.compile(r"^\d{4}/\d{2}$")
SENTINELS = {"", "-", "–", "..", "C", "S", "NULL", "-999", "-997", "Suppress"}


# --- page parsing (pure, unit-tested) -----------------------------------------------------------------


class _Tables(HTMLParser):
    """Every <table>: {"caption": str, "rows": [[cell text, ...], ...]} (th and td alike)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self._t, self._row, self._cell, self._cap = [], None, None, None, None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._t = {"caption": "", "rows": []}
        elif self._t is not None and tag == "caption":
            self._cap = []
        elif self._t is not None and tag == "tr":
            self._row = []
        elif self._row is not None and tag in ("td", "th"):
            self._cell = []

    def handle_endtag(self, tag):
        if tag == "table" and self._t is not None:
            self.tables.append(self._t)
            self._t = None
        elif tag == "caption" and self._cap is not None:
            self._t["caption"] = " ".join("".join(self._cap).split())
            self._cap = None
        elif tag == "tr" and self._row is not None:
            self._t["rows"].append(self._row)
            self._row = None
        elif tag in ("td", "th") and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None

    def handle_data(self, data):
        if self._cap is not None:
            self._cap.append(data)
        elif self._cell is not None:
            self._cell.append(data)


def number(text: str | None):
    """'11,777' → 11777, '$1,178,689' → 1178689; '-' and other sentinels → None."""
    t = (text or "").strip().replace("$", "").replace(",", "").replace(" ", "")
    if t in SENTINELS:
        return None
    try:
        v = float(t)
    except ValueError:
        return None
    return int(v) if v.is_integer() else v


def parse_tables(page: str) -> dict:
    """{caption: {"seasons": [...], "values": {key: {season: value}}}} for every walk table on the page."""
    p = _Tables()
    p.feed(page)
    out = {}
    for t in p.tables:
        rows = t["rows"]
        if not t["caption"] or not rows:
            continue
        head = rows[0]
        seasons = [(i, c) for i, c in enumerate(head) if SEASON.match(c)]
        if not seasons:
            continue
        values = {}
        for r in rows[1:]:
            key = ROW_KEYS.get(r[0] if r else "")
            if key:
                values[key] = {s: number(r[i]) if i < len(r) else None for i, s in seasons}
        out[html.unescape(t["caption"])] = {"seasons": [s for _, s in seasons], "values": values}
    return out


def walks_from_tables(tables: dict) -> tuple[list[dict], dict | None, str]:
    """(walk records, the published total, latest season). Every caption in WALKS must be on the page."""
    missing = [c for c in WALKS if c not in tables]
    if missing:
        raise RuntimeError(f"Great Walks tables not found on the page: {missing}")
    seasons = sorted({s for c in WALKS for s in tables[c]["seasons"]})
    latest = seasons[-1]
    walks = []
    for cap, (slug, name, _, _) in WALKS.items():
        t = tables[cap]
        walks.append({"slug": slug, "name": name, "caption": cap, "seasons": t["seasons"],
                      **{k: t["values"].get(k, {}) for k in ROW_KEYS.values()}})
    total = tables.get(TOTAL_CAPTION)
    total = {k: total["values"].get(k, {}) for k in ROW_KEYS.values()} if total else None
    return walks, total, latest


class DocGreatWalks(Source):
    info = SourceInfo(
        id="doc_great_walks",
        title="Great Walks booking numbers (bookings and bednights by walk)",
        publisher="Department of Conservation Te Papa Atawhai (DOC)",
        homepage=PAGE_URL,
        license="CC BY 4.0 (Department of Conservation; doc.govt.nz content is licensed for re-use under Creative "
                "Commons Attribution 4.0 International unless stated otherwise).",
        description="DOC's published realised bookings, revenue and bednights (New Zealand and international) for "
        "each Great Walk, by season (year to 30 June). A bednight is one person for one night in a DOC hut or "
        "campsite, so these count nights booked, not walkers. Lake Waikaremoana is managed with Te Uru Taumatua and "
        "is not in DOC's Great Walks total.",
        used_for=["Wonders: the five Great Walks with the most bednights in the latest season"],
    )

    def fetch(self, force=False):
        self.download(PAGE_URL, PAGE_FILE, force=force)

    def process(self):
        page = (self.raw_dir / PAGE_FILE).read_text(encoding="utf-8")
        walks, total, latest = walks_from_tables(parse_tables(page))
        top = sorted(walks, key=lambda w: -(w["bednights"].get(latest) or 0))
        print(f"    {len(walks)} Great Walks, latest season {latest}; bednights: "
              + ", ".join(f"{w['name']} {w['bednights'].get(latest)}" for w in top))
        return {
            "vintage": f"DOC Great Walks booking numbers, seasons to {latest} (year to 30 June)",
            "_files": [PAGE_FILE],
            "url": PAGE_URL,
            "latest_season": latest,
            "basis": "Realised bookings at year end (30 June). A bednight is one person for one night in a DOC hut "
                     "or campsite on the walk; bednights are not walkers.",
            "note": "DOC's Great Walks total does not include Lake Waikaremoana (managed with Te Uru Taumatua).",
            "walks": walks,
            "total": total,
        }


# --- positions -----------------------------------------------------------------------------------------


def _point(f: dict) -> tuple[float, float] | None:
    g = f.get("geometry") or {}
    c = g.get("coordinates")
    if g.get("type") != "Point" or not c:
        return None
    return round(ag.wrap_lon(float(c[0])), 5), round(float(c[1]), 5)


def anchors_from(walk_feats: list[dict], hut_feats: list[dict], journey_feats: list[dict]) -> dict:
    """{slug: {lon, lat, layer, feature}} for every walk in WALKS, from the named feature of its anchor layer."""
    by_layer = {
        "walk": {(f.get("properties") or {}).get("name"): f for f in walk_feats},
        "hut": {(f.get("properties") or {}).get("TechObjectName"): f for f in hut_feats},
        "journey": {(f.get("properties") or {}).get("NAME"): f for f in journey_feats},
    }
    out, missing = {}, []
    for slug, name, layer, feature in WALKS.values():
        f = by_layer[layer].get(feature)
        pt = _point(f) if f else None
        if pt is None:
            missing.append(f"{name} ({ANCHOR_LAYERS[layer]} '{feature}')")
            continue
        out[slug] = {"name": name, "lon": pt[0], "lat": pt[1], "layer": ANCHOR_LAYERS[layer], "feature": feature}
    if missing:
        raise RuntimeError(f"no map point for: {missing}")
    return out


HUT_NAMES = sorted(f for _, _, layer, f in WALKS.values() if layer == "hut")
HUT_WHERE = "TechObjectName IN (" + ",".join("'" + n.replace("'", "''") + "'" for n in HUT_NAMES) + ")"
QUERIES = {  # prefix → (layer, where, outFields)
    "walking_experiences": (WALKS_LAYER, "1=1", "OBJECTID,name,walkingAndTrampingWebPage"),
    "huts_great_walks": (HUTS_LAYER, HUT_WHERE, "OBJECTID,TechObjectName,ObjectType"),
    "whanganui_journey": (JOURNEY_LAYER, "1=1", "OBJECTID,NAME"),
}


class DocWalks(Source):
    info = SourceInfo(
        id="doc_walks",
        title="DOC walking and tramping experiences, huts and the Whanganui Journey (points)",
        publisher="Department of Conservation Te Papa Atawhai (DOC), ArcGIS Online",
        homepage="https://doc-deptconservation.opendata.arcgis.com/",
        license="CC BY 4.0 (Department of Conservation)",
        description="DOC's map points for its walking and tramping experiences, two huts on Great Walks that have no "
        "walking-experience point (Perry Saddle Hut on the Heaphy Track, Mintaro Hut on the Milford Track) and the "
        "Whanganui Journey. Used only to place each Great Walk on the map.",
        used_for=["Wonders: the map position of each Great Walk"],
    )

    def fetch(self, force=False):
        for prefix, (layer, where, fields) in QUERIES.items():
            ag.fetch_paged(self, layer, where, {"outFields": fields, "outSR": "4326"}, prefix, force=force)

    def process(self):
        feats, files = {}, []
        for prefix in QUERIES:
            feats[prefix], fs = ag.read_features(self.raw_dir, prefix)
            files += fs
        anchors = anchors_from(feats["walking_experiences"], feats["huts_great_walks"], feats["whanganui_journey"])
        print(f"    {len(feats['walking_experiences'])} walking experiences; anchors for {len(anchors)} Great Walks")
        return {
            "vintage": "DOC Walking and Tramping Experiences, DOC Huts and Whanganui Journey points (ArcGIS Online)",
            "_files": files,
            "rule": "Each Great Walk is placed at DOC's walking-experience point of that walk; the Heaphy and Milford "
                    "tracks (no such point) at a hut on the track, and the Whanganui Journey at DOC's journey point.",
            "anchors": anchors,
            "walking_experiences": len(feats["walking_experiences"]),
        }

