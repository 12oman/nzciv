"""Small, dependency-free geometry helpers.

Everything on the map lives in "map km": a spherical Albers equal-area projection of New Zealand (standard
parallels 36°S and 46°S, origin 41°S, central meridian 173°E; DECISIONS D1), shifted so the top-left of the map is
(0, 0) and y points *down* (like screen coordinates). Both the hex grid and the browser use this space. Outlying
islands (the Chathams) can be drawn as insets: same projection, moved by a fixed offset (PORT_PLAN §2.3).
"""

from __future__ import annotations

import json
import math
import xml.etree.ElementTree as ET
from collections import defaultdict
from typing import IO, Callable, Iterable, Iterator

R_EARTH_KM = 6371.0088

# New Zealand Albers parameters (PORT_PLAN §2.1, DECISIONS D1).
NZ_LAT1, NZ_LAT2, NZ_LAT0, NZ_LON0 = -36.0, -46.0, -41.0, 173.0


def wrap_lon(deg: float) -> float:
    """Longitude (or longitude difference) in degrees, normalised into (-180, 180]."""
    d = math.fmod(deg + 180.0, 360.0)
    if d < 0:
        d += 360.0
    d -= 180.0
    return 180.0 if d == -180.0 else d


class Albers:
    """Spherical Albers equal-area conic (Snyder 1987, eqs. 14-1..14-8), output in km. y points north.

    Works for either hemisphere: for a southern cone (n < 0) the inverse uses sign(n) so the angle comes out right.
    Longitudes are wrapped, so 183.5° and -176.5° are the same point.
    """

    def __init__(self, lat1=NZ_LAT1, lat2=NZ_LAT2, lat0=NZ_LAT0, lon0=NZ_LON0):
        p1, p2, p0 = map(math.radians, (lat1, lat2, lat0))
        self.lon0_deg = float(lon0)
        self.n = (math.sin(p1) + math.sin(p2)) / 2
        self.c = math.cos(p1) ** 2 + 2 * self.n * math.sin(p1)
        self.rho0 = R_EARTH_KM * math.sqrt(self.c - 2 * self.n * math.sin(p0)) / self.n

    def __call__(self, lon: float, lat: float) -> tuple[float, float]:
        rho = R_EARTH_KM * math.sqrt(self.c - 2 * self.n * math.sin(math.radians(lat))) / self.n
        theta = self.n * math.radians(wrap_lon(lon - self.lon0_deg))
        return rho * math.sin(theta), self.rho0 - rho * math.cos(theta)

    def inverse(self, x: float, y: float) -> tuple[float, float]:
        """Albers km → (lon, lat), lon in (-180, 180]."""
        s = 1.0 if self.n >= 0 else -1.0
        dy = self.rho0 - y
        rho = s * math.hypot(x, dy)
        theta = math.atan2(s * x, s * dy)
        q = (self.c - (rho * self.n / R_EARTH_KM) ** 2) / (2 * self.n)
        lon = wrap_lon(self.lon0_deg + math.degrees(theta / self.n))
        return lon, math.degrees(math.asin(max(-1.0, min(1.0, q))))


def _in_lon_range(lon: float, lon_min: float, lon_max: float) -> bool:
    """True if lon lies in [lon_min, lon_max] going east from lon_min (handles the antimeridian: 183.5 ≡ -176.5)."""
    span = (lon_max - lon_min) % 360.0
    if span == 0 and lon_max != lon_min:
        span = 360.0
    return (lon - lon_min) % 360.0 <= span + 1e-12


class MapProjection:
    """lon/lat → map km (origin top-left, y down), with optional insets.

    An inset is {"id", "lon_min", "lon_max", "lat_min", "lat_max", "dx", "dy", "frame": [x0, y0, x1, y1]}: points
    inside its lon/lat box are moved by (dx, dy) map km on the way in; map points inside its frame (map km) are moved
    back by (-dx, -dy) on the way out. `kind` and `R` are accepted so that `MapProjection(**world["projection"])`
    works on what to_dict() writes; they must match this implementation.
    """

    def __init__(
        self, min_x: float, max_y: float, margin: float,
        lat1: float = NZ_LAT1, lat2: float = NZ_LAT2, lat0: float = NZ_LAT0, lon0: float = NZ_LON0,
        insets: list[dict] | None = None, *, kind: str = "albers", R: float = R_EARTH_KM,
    ):
        if kind != "albers":
            raise ValueError(f"unsupported projection kind {kind!r} (only 'albers')")
        if abs(R - R_EARTH_KM) > 1e-6:
            raise ValueError(f"projection R {R} km does not match R_EARTH_KM {R_EARTH_KM}")
        self.min_x, self.max_y, self.margin = min_x, max_y, margin
        self.lat1, self.lat2, self.lat0, self.lon0 = lat1, lat2, lat0, lon0
        self.insets = [self._inset(i) for i in (insets or [])]
        self._albers = Albers(lat1, lat2, lat0, lon0)

    @staticmethod
    def _inset(i: dict) -> dict:
        keys = ("id", "lon_min", "lon_max", "lat_min", "lat_max", "dx", "dy", "frame")
        missing = [k for k in keys if k not in i]
        if missing:
            raise ValueError(f"inset {i.get('id', '?')!r} is missing {', '.join(missing)}")
        x0, y0, x1, y1 = i["frame"]
        return {**{k: i[k] for k in keys}, "frame": [x0, y0, x1, y1]}

    @classmethod
    def from_dict(cls, d: dict) -> "MapProjection":
        return cls(**d)

    def _raw(self, lon: float, lat: float) -> tuple[float, float]:
        x, y = self._albers(lon, lat)
        return x - self.min_x + self.margin, self.max_y - y + self.margin

    def inset_for_lonlat(self, lon: float, lat: float) -> dict | None:
        for i in self.insets:
            if i["lat_min"] <= lat <= i["lat_max"] and _in_lon_range(lon, i["lon_min"], i["lon_max"]):
                return i
        return None

    def inset_for_xy(self, x: float, y: float) -> dict | None:
        for i in self.insets:
            x0, y0, x1, y1 = i["frame"]
            if min(x0, x1) <= x <= max(x0, x1) and min(y0, y1) <= y <= max(y0, y1):
                return i
        return None

    def __call__(self, lon: float, lat: float) -> tuple[float, float]:
        x, y = self._raw(lon, lat)
        i = self.inset_for_lonlat(lon, lat)
        return (x + i["dx"], y + i["dy"]) if i else (x, y)

    def inverse(self, x: float, y: float) -> tuple[float, float]:
        """map km → (lon, lat), lon in (-180, 180]."""
        i = self.inset_for_xy(x, y)
        if i:
            x, y = x - i["dx"], y - i["dy"]
        return self._albers.inverse(x + self.min_x - self.margin, self.max_y + self.margin - y)

    def to_dict(self) -> dict:
        return {
            "kind": "albers", "lat1": self.lat1, "lat2": self.lat2, "lat0": self.lat0, "lon0": self.lon0,
            "R": R_EARTH_KM, "min_x": self.min_x, "max_y": self.max_y, "margin": self.margin,
            "insets": [dict(i, frame=list(i["frame"])) for i in self.insets],
        }

    def __eq__(self, other) -> bool:
        return isinstance(other, MapProjection) and self.to_dict() == other.to_dict()

    def __repr__(self) -> str:
        return f"MapProjection({self.to_dict()!r})"


def _ring_area(ring, proj: Callable[[float, float], tuple[float, float]]) -> float:
    pts = [proj(lon, lat) for lon, lat, *_ in ring]
    s = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        s += x0 * y1 - x1 * y0
    return abs(s) / 2


def polygon_area_km2(geom: dict | None, proj: Callable[[float, float], tuple[float, float]] | None = None) -> float | None:
    """Area of a GeoJSON (Multi)Polygon in km², measured in an equal-area projection `proj` (lon, lat → km;
    default: the NZ `Albers`). The first ring of each polygon is the outer ring, the rest are holes. Edges are
    straight in the projection, so rings should be reasonably dense. Pass an `Albers`, not a `MapProjection` with
    insets, if a polygon could straddle an inset box. None for a missing or non-polygon geometry."""
    if not geom:
        return None
    proj = proj or Albers()
    t, c = geom.get("type"), geom.get("coordinates")
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    total = 0.0
    for poly in polys:
        if not poly:
            continue
        total += _ring_area(poly[0], proj) - sum(_ring_area(h, proj) for h in poly[1:])
    return total if polys else None


def ring_contains(ring: list[tuple[float, float]], x: float, y: float) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


class Shape:
    """A (multi)polygon as a bag of rings; even-odd rule handles holes."""

    def __init__(self, rings: Iterable[list[tuple[float, float]]]):
        self.rings = [r for r in rings if len(r) >= 3]
        xs = [p[0] for r in self.rings for p in r] or [0]
        ys = [p[1] for r in self.rings for p in r] or [0]
        self.bbox = (min(xs), min(ys), max(xs), max(ys))

    def contains(self, x: float, y: float) -> bool:
        x0, y0, x1, y1 = self.bbox
        if x < x0 or x > x1 or y < y0 or y > y1:
            return False
        inside = False
        for r in self.rings:
            if ring_contains(r, x, y):
                inside = not inside
        return inside


class ShapeIndex:
    """Bucket shapes by coarse grid square so point lookups only test a few shapes."""

    def __init__(self, shapes: list[Shape], cell_km: float = 100.0):
        self.shapes = shapes
        self.cell = cell_km
        self.buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
        for k, s in enumerate(shapes):
            x0, y0, x1, y1 = s.bbox
            for gx in range(int(x0 // cell_km), int(x1 // cell_km) + 1):
                for gy in range(int(y0 // cell_km), int(y1 // cell_km) + 1):
                    self.buckets[(gx, gy)].append(k)

    def locate(self, x: float, y: float) -> int:
        for k in self.buckets.get((int(x // self.cell), int(y // self.cell)), ()):
            if self.shapes[k].contains(x, y):
                return k
        return -1


# --- file formats -----------------------------------------------------------

KML_NS = "{http://www.opengis.net/kml/2.2}"


def read_kml_placemarks(fileobj: IO[bytes]) -> Iterator[tuple[dict, list[list[tuple[float, float]]]]]:
    """Yield (properties, rings) for each Placemark in a Census cartographic KML."""
    for _, el in ET.iterparse(fileobj):
        if el.tag != KML_NS + "Placemark":
            continue
        props = {sd.get("name"): (sd.text or "") for sd in el.iter(KML_NS + "SimpleData")}
        rings = []
        for coords in el.iter(KML_NS + "coordinates"):
            pts = []
            for tok in (coords.text or "").split():
                lon, lat = tok.split(",")[:2]
                pts.append((round(float(lon), 5), round(float(lat), 5)))
            rings.append(pts)
        yield props, rings
        el.clear()


def geojson_rings(geom: dict) -> list[list[tuple[float, float]]]:
    t, c = geom["type"], geom["coordinates"]
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    return [[(round(x, 5), round(y, 5)) for x, y, *_ in ring] for poly in polys for ring in poly]


def geojson_lines(geom: dict) -> list[list[tuple[float, float]]]:
    t, c = geom["type"], geom["coordinates"]
    lines = [c] if t == "LineString" else c if t == "MultiLineString" else []
    return [[(round(x, 5), round(y, 5)) for x, y, *_ in line] for line in lines]


def load_geojson(path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)["features"]


def bbox_intersects(points: Iterable[tuple[float, float]], bbox: tuple[float, float, float, float]) -> bool:
    x0, y0, x1, y1 = bbox
    return any(x0 <= x <= x1 and y0 <= y <= y1 for x, y in points)
