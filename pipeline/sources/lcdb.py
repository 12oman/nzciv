"""Land Cover Database v6.0 (LCDB), 2023 classes, rasterised to a 500 m NZTM2000 grid.

Two routes to the same polygons (Manaaki Whenua – Landcare Research, CC BY 4.0):

* **LRIS** (official), when `LRIS_API_KEY` is set: WFS GetFeature on LRIS layers 123148 (mainland) and 123145
  (Chatham Islands) as GeoJSON in EPSG:2193, paged with count/startIndex. The key travels in an
  `Authorization: key …` header, never in a URL, so it never reaches the manifest.
* **Eagle** (keyless, default): Eagle Technology's ArcGIS Online mirror (New_Zealand_Land_Cover FeatureServer),
  queried as Esri JSON in NZTM (outSR=2193, the layer's native SR), integer metres, generalised with
  maxAllowableOffset = 50 m (a tenth of a pixel), 2,000 features a page, paged with resultOffset until
  exceededTransferLimit is false. The total is checked against returnCountOnly.

Every page is its own cached file. process() streams the pages one at a time and burns each polygon into a
character raster: even-odd scanline fill sampled at pixel centres (LCDB is a planar partition, so each centre
falls in at most one polygon). The interim has the same shape as the old NLCD one (crs, x0, dx, y0, dy, cols,
rows_n, legend, classes, rows), plus a small separate grid for the Chathams under "chathams".

The Chathams grid is also NZTM2000. The Chathams lie about 10.5° east of NZTM's central meridian, but the
projection is still exact there (the Krüger series in core/nztm.py is good to well under a millimetre within 30°
of the meridian; checked against Esri's GeometryServer to 4 mm). Only the scale grows, to about 1.0083, so a
"500 m" pixel there is about 496 m on the ground. The polygons arrive in NZTM, so a local TM would only add a
reprojection step for no gain.
"""

from __future__ import annotations

import json
import math
import re
import urllib.parse
from collections import Counter
from pathlib import Path
from typing import Iterable, Iterator

from ..core import env
from ..core.nztm import NZTM
from ..core.source import Source, SourceInfo

RES = 500.0  # pixel size, metres
PAGE = 2000  # features per request (the Eagle layer's maxRecordCount)

EAGLE_LAYER = (
    "https://services.arcgis.com/XTtANUDT8Va4DLwI/arcgis/rest/services/New_Zealand_Land_Cover/FeatureServer/0"
)
EAGLE_PARAMS = {
    "where": "1=1", "outFields": "Class_2023", "orderByFields": "OBJECTID", "outSR": "2193",
    "geometryPrecision": "0", "maxAllowableOffset": "50", "f": "json",
}
LRIS_WFS = "https://lris.scinfo.org.nz/services/wfs/"
LRIS_LAYERS = {"mainland": 123148, "chathams": 123145}

# Grids: (west edge, north edge, cols, rows) in NZTM metres. Snapped to 500 m from the service extents
# (mainland x 1,089,971–2,092,000, y 4,747,979–6,223,117; Chathams x 2,412,815–2,470,505, y 5,023,170–5,125,911).
GRIDS = {
    "mainland": (1_089_500.0, 6_223_500.0, 2006, 2952),
    "chathams": (2_412_500.0, 5_126_000.0, 117, 206),
}

# LCDB v6.0 class → (one character for the raster, name). "." is no data / not land (sea, outside every polygon).
CLASSES = {
    1: ("b", "Built-up Area (settlement)"),
    2: ("u", "Urban Parkland/Open Space"),
    5: ("t", "Transport Infrastructure"),
    6: ("m", "Surface Mine or Dump"),
    10: ("s", "Sand and Gravel"),
    12: ("l", "Landslide"),
    14: ("i", "Permanent Snow and Ice"),
    15: ("a", "Alpine Grass/Herbfield"),
    16: ("r", "Gravel and Rock"),
    20: ("w", "Lake or Pond"),
    21: ("v", "River"),
    22: ("e", "Estuarine Open Water"),
    30: ("c", "Short-rotation Cropland"),
    33: ("o", "Orchard, Vineyard or Other Perennial Crop"),
    40: ("p", "High Producing Exotic Grassland"),
    41: ("q", "Low Producing Grassland"),
    43: ("g", "Tall Tussock Grassland"),
    44: ("d", "Depleted Grassland"),
    45: ("h", "Herbaceous Freshwater Vegetation"),
    46: ("z", "Herbaceous Saline Vegetation"),
    47: ("x", "Flaxland"),
    50: ("f", "Fernland"),
    51: ("G", "Gorse and/or Broom"),
    52: ("k", "Mānuka and/or Kānuka"),
    54: ("B", "Broadleaved Indigenous Hardwoods"),
    55: ("S", "Sub Alpine Shrubland"),
    56: ("M", "Mixed Exotic Shrubland"),
    58: ("y", "Matagouri or Grey Scrub"),
    64: ("H", "Forest - Harvested"),
    68: ("D", "Deciduous Hardwoods"),
    69: ("n", "Indigenous Forest"),
    70: ("j", "Mangrove"),
    71: ("E", "Exotic Forest"),
    80: ("P", "Peat Shrubland (Chatham Is)"),
    81: ("U", "Dune Shrubland (Chatham Is)"),
}
NODATA = "."
LEGEND = {ch: code for code, (ch, _) in CLASSES.items()} | {NODATA: 0}
SENTINELS = {None, "", "NULL", "Null", "null", "-999", "-997", "C", "..", "S", "Suppress", -999, -997}


# --- parsing -----------------------------------------------------------------------------------------------------

def class_code(value) -> int | None:
    """Class_2023 attribute → int, or None for suppression sentinels / blanks / non-numbers."""
    if value in SENTINELS:
        return None
    if isinstance(value, str):
        value = value.strip()
        if value in SENTINELS:
            return None
    try:
        code = int(value)
    except (TypeError, ValueError):
        return None
    return None if code in (-999, -997) else code


def _wkid(sr: dict | None) -> int | None:
    if not sr:
        return None
    return sr.get("latestWkid") or sr.get("wkid")


def _to_nztm(rings: list, wkid: int | None) -> list[list[tuple[float, float]]]:
    """Rings in NZTM metres. Degrees (4326/4167) are projected; NZTM pairs in (northing, easting) order are swapped."""
    out = []
    geographic = wkid in (4326, 4167)
    for ring in rings:
        if len(ring) < 3:
            continue
        if not geographic and wkid is None:
            x, y = ring[0][0], ring[0][1]
            if abs(x) <= 360 and abs(y) <= 90:
                geographic = True
        if geographic:
            out.append([NZTM(p[0], p[1]) for p in ring])
        elif ring[0][0] > 3_000_000 > ring[0][1]:  # EPSG:2193 axis order is N, E; some WFS servers keep it
            out.append([(float(p[1]), float(p[0])) for p in ring])
        else:
            out.append([(float(p[0]), float(p[1])) for p in ring])
    return out


def parse_page(doc: dict) -> Iterator[tuple[int | None, list[list[tuple[float, float]]]]]:
    """(class code, rings in NZTM metres) for each feature of an Esri JSON or GeoJSON page.

    Holes and multipolygon parts are just more rings: the even-odd fill handles both."""
    if "error" in doc:
        raise ValueError(f"service error: {doc['error']}")
    if doc.get("type") == "FeatureCollection":  # GeoJSON (LRIS WFS, or an ArcGIS f=geojson page)
        crs = ((doc.get("crs") or {}).get("properties") or {}).get("name", "")
        m = re.search(r"(\d+)$", crs)
        wkid = int(m.group(1)) if m else None
        if wkid == 84:  # urn:ogc:def:crs:OGC:1.3:CRS84
            wkid = 4326
        for f in doc.get("features", []):
            props = f.get("properties") or {}
            code = class_code(props.get("Class_2023", props.get("class_2023")))
            g = f.get("geometry") or {}
            if g.get("type") == "Polygon":
                rings = g["coordinates"]
            elif g.get("type") == "MultiPolygon":
                rings = [r for poly in g["coordinates"] for r in poly]
            else:
                rings = []
            yield code, _to_nztm(rings, wkid)
    else:  # Esri JSON
        wkid = _wkid(doc.get("spatialReference"))
        for f in doc.get("features", []):
            code = class_code((f.get("attributes") or {}).get("Class_2023"))
            rings = (f.get("geometry") or {}).get("rings") or []
            yield code, _to_nztm(rings, wkid)


# --- rasterising -------------------------------------------------------------------------------------------------

class Raster:
    """A north-up character grid: west/north edges, square pixels of `res` metres."""

    def __init__(self, west: float, north: float, cols: int, rows: int, res: float = RES):
        self.west, self.north, self.cols, self.rows, self.res = west, north, cols, rows, res
        self.east, self.south = west + cols * res, north - rows * res
        self.cells = bytearray(NODATA.encode()) * (cols * rows)

    def overlaps(self, xmin: float, ymin: float, xmax: float, ymax: float) -> bool:
        return xmin < self.east and xmax > self.west and ymin < self.north and ymax > self.south

    def fill(self, rings: list[list[tuple[float, float]]], ch: int) -> int:
        """Even-odd fill of `rings` at pixel centres with byte `ch`. Returns pixels set.

        An edge counts for the scanlines whose centre y lies in [min y, max y), so a vertex shared by two edges
        is counted once and polygons that share an edge never both claim a pixel."""
        res, north, rows = self.res, self.north, self.rows
        crossings: dict[int, list[float]] = {}
        for ring in rings:
            n = len(ring)
            for i in range(n):
                x1, y1 = ring[i - 1]
                x2, y2 = ring[i]
                if y1 == y2:
                    continue
                ylo, yhi = (y1, y2) if y1 < y2 else (y2, y1)
                # rows r with centre yc = north - (r + 0.5) res and ylo <= yc < yhi
                r0 = math.floor((north - yhi) / res - 0.5) + 1
                r1 = math.floor((north - ylo) / res - 0.5)
                if r0 < 0:
                    r0 = 0
                if r1 > rows - 1:
                    r1 = rows - 1
                if r0 > r1:
                    continue
                slope = (x2 - x1) / (y2 - y1)
                for r in range(r0, r1 + 1):
                    yc = north - (r + 0.5) * res
                    crossings.setdefault(r, []).append(x1 + (yc - y1) * slope)
        set_n = 0
        west, cols, cells = self.west, self.cols, self.cells
        for r, xs in crossings.items():
            xs.sort()
            base = r * cols
            for k in range(0, len(xs) - 1, 2):
                # columns c with centre xc = west + (c + 0.5) res and xa <= xc < xb
                c0 = math.ceil((xs[k] - west) / res - 0.5)
                c1 = math.ceil((xs[k + 1] - west) / res - 0.5) - 1
                if c0 < 0:
                    c0 = 0
                if c1 > cols - 1:
                    c1 = cols - 1
                if c0 <= c1:
                    cells[base + c0:base + c1 + 1] = bytes([ch]) * (c1 - c0 + 1)
                    set_n += c1 - c0 + 1
        return set_n

    def row_strings(self) -> list[str]:
        c = self.cols
        return [self.cells[r * c:(r + 1) * c].decode("ascii") for r in range(self.rows)]

    def to_dict(self) -> dict:
        rows = self.row_strings()
        return {
            "crs": "EPSG:2193",
            # Pixel CENTRE of column 0 / row 0 and pixel size, in metres (y size is negative: rows go south).
            "x0": self.west + self.res / 2, "dx": self.res,
            "y0": self.north - self.res / 2, "dy": -self.res,
            "cols": self.cols, "rows_n": self.rows,
            "rows": rows,
        }


def rasterise(features: Iterable[tuple[int | None, list]], grids: dict[str, Raster]) -> dict:
    """Burn features into every grid they overlap. Returns stats (features, unknown codes, outside-grid count)."""
    unknown: Counter = Counter()
    n = outside = nulls = 0
    for code, rings in features:
        n += 1
        if code is None:
            nulls += 1
            continue
        if code == 0:
            continue
        entry = CLASSES.get(code)
        if entry is None:
            unknown[code] += 1
            continue
        if not rings:
            continue
        xs = [p[0] for ring in rings for p in ring]
        ys = [p[1] for ring in rings for p in ring]
        bbox = (min(xs), min(ys), max(xs), max(ys))
        hit = False
        for g in grids.values():
            if g.overlaps(*bbox):
                hit = True
                g.fill(rings, ord(entry[0]))
        if not hit:
            outside += 1
    return {"features": n, "null_class": nulls, "unknown": dict(unknown), "outside_grids": outside}


def histogram(raster: Raster) -> dict[int, int]:
    counts = Counter(raster.cells)
    return {LEGEND[chr(b)]: k for b, k in sorted(counts.items(), key=lambda t: -t[1])}


# --- the source --------------------------------------------------------------------------------------------------

class Lcdb(Source):
    info = SourceInfo(
        id="lcdb",
        title="LCDB v6.0 — New Zealand Land Cover Database (2023 classes)",
        publisher="Manaaki Whenua – Landcare Research (data); Eagle Technology (keyless ArcGIS Online mirror)",
        homepage="https://lris.scinfo.org.nz/layer/123148-lcdb-v60-mainland-new-zealand/",
        license="Data: LCDB v6.0 © Manaaki Whenua – Landcare Research, CC BY 4.0. Route: the official LRIS layers "
        "123148/123145 only when LRIS_API_KEY is set; otherwise (the default) Eagle Technology's ArcGIS Online mirror "
        "'New_Zealand_Land_Cover', whose item says use is subject to the Eagle Technology web services terms of use "
        "('use in combination with ArcGIS software'). That makes the keyless route a licence grey area. The manifest "
        "URLs show which route each cached page came from.",
        description="Land cover polygons for the mainland and the Chatham Islands, 2023 epoch (35 classes), "
        "rasterised to 500 m NZTM2000 pixels (class at each pixel centre). Each hex's biome (indigenous and exotic "
        "forest, scrub, tussock, pasture, cropland, wetland, urban…) and its land-cover shares come from the pixels "
        "sampled inside it. The keyless mirror is generalised to 50 m, a tenth of a pixel.",
        used_for=["Hex land cover (biomes)", "Forest / pasture / cropland / developed shares",
                  "Indigenous vs exotic forest"],
    )

    # ---- fetch

    def fetch(self, force=False):
        key = env.get("LRIS_API_KEY")
        if key:
            self._fetch_lris(key, force)
        else:
            print("    LRIS_API_KEY not set: keyless Eagle Technology mirror (licence grey area; see SourceInfo)")
            self._fetch_eagle(force)

    def _load_json(self, rel: str) -> dict:
        path = self.raw_dir / rel
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            self.discard(rel)
            raise RuntimeError(f"{self.id}/{rel}: not JSON ({exc}); discarded, re-run fetch") from exc
        if isinstance(doc, dict) and "error" in doc:
            self.discard(rel)
            raise RuntimeError(f"{self.id}/{rel}: service error {doc['error']}; discarded, re-run fetch")
        return doc

    def _fetch_eagle(self, force):
        q = urllib.parse.urlencode({"where": "1=1", "returnCountOnly": "true", "f": "json"})
        self.download(f"{EAGLE_LAYER}/query?{q}", "eagle/count.json", force=force)
        total = int(self._load_json("eagle/count.json")["count"])
        pages, offset = 0, 0
        while True:
            rel = f"eagle/page_{offset:06d}.json"
            q = urllib.parse.urlencode({**EAGLE_PARAMS, "resultOffset": offset, "resultRecordCount": PAGE})
            self.download(f"{EAGLE_LAYER}/query?{q}", rel, force=force)
            doc = self._load_json(rel)
            n = len(doc.get("features", []))
            pages += 1
            offset += n
            if not doc.get("exceededTransferLimit"):
                break
            if n == 0:
                raise RuntimeError(f"{self.id}/{rel}: empty page with exceededTransferLimit true")
        if offset != total:
            raise RuntimeError(f"{self.id}: paged {offset} features but returnCountOnly says {total}")
        print(f"    {pages} pages, {offset:,} features (returnCountOnly {total:,})")

    def _fetch_lris(self, key, force):
        # UNTESTED: written without a key to hand. Koordinates (LRIS) accepts the key as an "Authorization: key …"
        # header, which keeps it out of URLs and so out of the manifest.
        headers = {"Authorization": f"key {key}"}
        for part, layer in LRIS_LAYERS.items():
            base = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": f"layer-{layer}"}
            hits_rel = f"lris/{part}/hits.xml"
            self.download(f"{LRIS_WFS}?{urllib.parse.urlencode({**base, 'resultType': 'hits'})}", hits_rel,
                          force=force, headers=headers)
            m = re.search(rb'numberMatched="(\d+)"', (self.raw_dir / hits_rel).read_bytes())
            if not m:
                self.discard(hits_rel)
                raise RuntimeError(f"{self.id}: no numberMatched in the LRIS hits response for layer {layer}")
            total = int(m.group(1))
            offset = pages = 0
            while offset < total:
                rel = f"lris/{part}/page_{offset:06d}.json"
                q = urllib.parse.urlencode({**base, "srsName": "EPSG:2193", "outputFormat": "json",
                                            "count": PAGE, "startIndex": offset})
                self.download(f"{LRIS_WFS}?{q}", rel, force=force, headers=headers)
                n = len(self._load_json(rel).get("features", []))
                if n == 0:
                    raise RuntimeError(f"{self.id}/{rel}: empty page before reaching {total} features")
                offset += n
                pages += 1
            if offset != total:
                raise RuntimeError(f"{self.id}: LRIS layer {layer} paged {offset} features, numberMatched {total}")
            print(f"    LRIS layer {layer} ({part}): {pages} pages, {offset:,} features")

    # ---- process

    def _route_files(self) -> tuple[str, list[str]]:
        """('lris' | 'eagle', page files relative to raw_dir). Prefers a complete LRIS download."""
        lris = sorted(self.raw_dir.glob("lris/*/page_*.json"))
        parts = {p.parent.name for p in lris}
        if lris and parts == set(LRIS_LAYERS):
            return "lris", [str(p.relative_to(self.raw_dir)) for p in lris]
        eagle = sorted(self.raw_dir.glob("eagle/page_*.json"))
        if not eagle:
            raise FileNotFoundError(f"{self.id}: nothing downloaded yet (run fetch {self.id})")
        return "eagle", ["eagle/count.json"] + [str(p.relative_to(self.raw_dir)) for p in eagle]

    def process(self):
        route, files = self._route_files()
        grids = {name: Raster(*g) for name, g in GRIDS.items()}
        pages = [f for f in files if "page_" in f]

        def features() -> Iterator:
            for rel in pages:  # one page in memory at a time
                yield from parse_page(json.loads(Path(self.raw_dir / rel).read_text(encoding="utf-8")))

        stats = rasterise(features(), grids)
        if route == "eagle":
            total = int(json.loads((self.raw_dir / "eagle/count.json").read_text())["count"])
            if stats["features"] != total:
                raise ValueError(f"{self.id}: {stats['features']} features in the cached pages, expected {total} "
                                 "(re-run fetch)")
        if stats["unknown"]:
            print(f"    warning: unknown LCDB classes treated as no data: {stats['unknown']}")
        print(f"    {len(pages)} pages, {stats['features']:,} features ({stats['null_class']} null class, "
              f"{stats['outside_grids']} outside both grids)")
        main, chat = grids["mainland"], grids["chathams"]
        hist = histogram(main)
        land = sum(k for c, k in hist.items() if c not in (0, 20, 21, 22))
        print(f"    mainland {main.cols}×{main.rows}, {land:,} land pixels; Chathams {chat.cols}×{chat.rows}")
        for code, k in [(c, k) for c, k in hist.items() if c not in (0, 20, 21, 22)][:12]:
            if code:
                print(f"      {code:>2} {CLASSES[code][1]:<42} {100 * k / land:5.1f}% of land")
        via = "LRIS (official)" if route == "lris" else "Eagle Technology mirror"
        return {
            "vintage": f"LCDB v6.0, 2023 classes (via {via}), rasterised to 500 m NZTM",
            "_files": files,
            "route": route,
            **main.to_dict(),
            "legend": LEGEND,
            "classes": {code: name for code, (_, name) in CLASSES.items()},
            "pixels": {str(c): k for c, k in hist.items()},
            "chathams": {
                **chat.to_dict(),
                "pixels": {str(c): k for c, k in histogram(chat).items()},
                "note": "Same NZTM2000 projection as the mainland grid (exact this far from 173°E; map scale ≈ "
                "1.0083, so pixels are ≈ 496 m on the ground).",
            },
            "projection": NZTM.to_dict(),
        }
