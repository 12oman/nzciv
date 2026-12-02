"""KiwiRail NZ rail network: line sections with name, line code and freight status.

Two keyless KiwiRail ArcGIS Online layers (owner gis.support@kiwirail.co.nz, both CC BY 4.0):

* `KiwiRai_Freight_All_Lines` (the publisher's spelling): 55 sections of the KiwiRail freight network with
  `FreightStatus` "Live" or "Non-Operational". A line can be split into a live part and a non-operational part
  (e.g. North Auckland Line north of Whangārei).
* `NZ_Rail_Network`: 50 named line sections. It has no status field. It is used for the six lines the freight layer
  leaves out (heritage and private lines such as the Taieri Gorge Railway and the Weka Pass Railway, and short
  yards such as Southdown and East Link).

Status published per section (`status`):

* `open`       — freight status Live.
* `metro`      — freight Non-Operational, but the line carries Auckland or Wellington metro passenger trains (KiwiRail
                 `MetroServices` layer: Johnsonville, Melling, Onehunga and Manukau lines). Open to passengers.
* `mothballed` — freight Non-Operational and no metro service (e.g. Stratford–Okahukura, Dargaville, Gisborne).
* `heritage`   — not in the freight network; run by a heritage operator (or closed heritage line: Kingston).
* `unknown`    — not in the freight network and not a known heritage line (East Link, Southdown, Oamaru Port).

KiwiRail publishes no "closed" category: lifted lines are simply absent.
"""

from __future__ import annotations

import json
import urllib.parse

from ..core.source import Source, SourceInfo
from .natural_earth import clip_lines

BASE = "https://services6.arcgis.com/eqX2HMCD3H8MUs6Q/arcgis/rest/services"
LAYERS = {
    # key: (layer path, object-id field, out fields)
    "freight": ("KiwiRai_Freight_All_Lines/FeatureServer/9", "OBJECTID", "OBJECTID,LINESECTIO,LINECODE,FreightStatus"),
    "network": ("NZ_Rail_Network/FeatureServer/0", "FID", "FID,LINESECTIO,LINECODE"),
}
PAGE = 2000
SIMPLIFY_DEG = 0.0005  # maxAllowableOffset in degrees (~50 m): far below the 5 km hex radius

# Lines whose freight status is Non-Operational but which carry metro passenger services (KiwiRail MetroServices
# layer, MetroLine Johnsonville / Melling / Onehunga / Eastern-Manukau, checked 2 December 2026).
METRO_LINES = {"Johnsonville Line", "Melling Branch", "Onehunga Branch", "Manukau Branch"}
# Lines outside the freight network run (or last run) by heritage operators.
HERITAGE_LINES = {"Taieri Gorge Railway", "Weka Pass Railway", "Kingston Branch"}
MAIN_LINES = {"North Island Main Trunk", "Main North Line", "Main South Line", "East Coast Main Trunk", "Midland Line"}


def query_url(layer: str, oid: str, fields: str, offset: int | None = None, count_only: bool = False) -> str:
    q = {"where": "1=1", "f": "json" if count_only else "geojson"}
    if count_only:
        q["returnCountOnly"] = "true"
    else:
        q.update({
            "outFields": fields, "outSR": "4326", "geometryPrecision": "5",
            "maxAllowableOffset": str(SIMPLIFY_DEG), "orderByFields": oid,
            "resultOffset": str(offset or 0), "resultRecordCount": str(PAGE),
        })
    return f"{BASE}/{layer}/query?{urllib.parse.urlencode(q)}"


def exceeded(page: dict) -> bool:
    """ArcGIS puts exceededTransferLimit at the top level (f=json) or under properties (f=geojson)."""
    return bool(page.get("exceededTransferLimit") or (page.get("properties") or {}).get("exceededTransferLimit"))


def clean(v):
    if v is None:
        return None
    s = str(v).strip()
    return None if s in ("", "-999", "-997", "NULL", "..", "C", "S", "Suppress") else s


def line_status(name: str | None, freight_status: str | None, in_freight: bool) -> str:
    if in_freight:
        if freight_status == "Live":
            return "open"
        if freight_status == "Non-Operational":
            return "metro" if name in METRO_LINES else "mothballed"
        return "unknown"
    return "heritage" if name in HERITAGE_LINES else "unknown"


def rail_records(freight: list[dict], network: list[dict]) -> list[dict]:
    """Freight-layer sections (with status) plus network-layer lines absent from the freight layer."""
    out = []
    freight_names = set()
    for f in freight:
        p = f.get("properties") or {}
        name, fs = clean(p.get("LINESECTIO")), clean(p.get("FreightStatus"))
        freight_names.add(name)
        lines = clip_lines(f.get("geometry"))
        if lines:
            out.append({"name": name, "code": clean(p.get("LINECODE")), "freight_status": fs,
                        "status": line_status(name, fs, True), "main": name in MAIN_LINES,
                        "layer": "freight", "lines": lines})
    for f in network:
        p = f.get("properties") or {}
        name = clean(p.get("LINESECTIO"))
        if name in freight_names:
            continue
        lines = clip_lines(f.get("geometry"))
        if lines:
            out.append({"name": name, "code": clean(p.get("LINECODE")), "freight_status": None,
                        "status": line_status(name, None, False), "main": False, "layer": "network", "lines": lines})
    return out


class KiwiRail(Source):
    info = SourceInfo(
        id="kiwirail",
        title="KiwiRail NZ rail network and freight line status",
        publisher="KiwiRail",
        homepage="https://www.arcgis.com/home/item.html?id=0b38bbe20d3f4ebdab4e15e90ba3edbc",
        license="Creative Commons Attribution 4.0 International (CC BY 4.0). KiwiRail adds: \"This data is made "
        "available in good faith but its accuracy or completeness is not guaranteed.\"",
        description="Rail line sections from KiwiRail's public ArcGIS layers: the freight network ('KiwiRail "
        "Freight All Lines', each section Live or Non-Operational) plus the lines in 'NZ Railway Network' that "
        "the freight layer leaves out (heritage and private lines). Each section carries its line name, KiwiRail "
        "line code and a status: open, metro (no freight but metro passenger trains), mothballed (non-operational), "
        "heritage, or unknown. Geometry simplified to about 50 m.",
        used_for=["Railways on the map", "Rail status (open / mothballed)"],
    )

    def _pages(self, key: str) -> list[str]:
        cached = sorted((self.raw_dir / key).glob("page_*.geojson")) if (self.raw_dir / key).exists() else []
        return [f"{key}/{p.name}" for p in cached]

    def _fetch_layer(self, key: str, force: bool) -> None:
        layer, oid, fields = LAYERS[key]
        count_path = self.download(query_url(layer, oid, fields, count_only=True), f"{key}/count.json", force=force)
        expected = json.loads(count_path.read_text(encoding="utf-8"))["count"]
        got, offset, i = 0, 0, 0
        while True:
            # Pages are numbered, not named by offset: the server may return fewer than PAGE rows per page.
            rel = f"{key}/page_{i:03d}.geojson"
            i += 1
            path = self.download(query_url(layer, oid, fields, offset), rel, force=force)
            page = json.loads(path.read_text(encoding="utf-8"))
            if "features" not in page:
                self.discard(rel)
                raise RuntimeError(f"{layer}: not a GeoJSON page ({str(page)[:200]})")
            n = len(page["features"])
            got += n
            offset += n
            if not exceeded(page) or n == 0:
                break
        if got != expected:
            raise RuntimeError(f"{layer}: fetched {got} features, returnCountOnly says {expected}")
        print(f"    {key}: {got} features")

    def fetch(self, force=False):
        for key in LAYERS:
            self._fetch_layer(key, force)

    def _features(self, key: str) -> list[dict]:
        feats = []
        for rel in self._pages(key):
            with open(self.raw_dir / rel, encoding="utf-8") as f:
                feats += json.load(f)["features"]
        expected = json.loads((self.raw_dir / key / "count.json").read_text(encoding="utf-8"))["count"]
        if len(feats) != expected:
            raise RuntimeError(f"kiwirail {key}: {len(feats)} cached features, expected {expected} (re-fetch)")
        return feats

    def process(self):
        rail = rail_records(self._features("freight"), self._features("network"))
        counts: dict[str, int] = {}
        for r in rail:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        print(f"    {len(rail)} rail sections {counts}")
        files = ["freight/count.json", *self._pages("freight"), "network/count.json", *self._pages("network")]
        return {
            "vintage": "KiwiRail ArcGIS layers, retrieved " + self._fetched_date(files),
            "_files": files,
            "status_rule": "open = freight Live; metro = freight Non-Operational with metro passenger trains "
            "(Johnsonville, Melling, Onehunga, Manukau); mothballed = freight Non-Operational otherwise; heritage = "
            "outside the freight network, heritage operator; unknown = outside the freight network otherwise.",
            "rail": rail,
        }

    def _fetched_date(self, files: list[str]) -> str:
        from ..core.fetch import read_manifest
        m = read_manifest(self.id)
        dates = sorted(str(m.get(rel, {}).get("retrieved") or "")[:10] for rel in files)
        dates = [d for d in dates if d]
        return dates[-1] if dates else "unknown date"
