"""Natural Earth 1:10m rivers and roads, New Zealand subset.

NZ has no land border, so the US-era foreign-country mask is gone, and lakes now come from `linz_lakes`
(LINZ Topo50, macronised names). What is left from Natural Earth is the line work LINZ does not offer with a rank:

* `natural_earth`       — `ne_10m_rivers_lake_centerlines`: about 60 NZ river lines with `scalerank`. Names are
                          Natural Earth's (no macrons); the `world` builder macronises them from the LINZ gazetteer.
* `natural_earth_roads` — `ne_10m_roads`: state highways labelled "SH1", "SH2"… (DECISIONS D5.2: the NZTA SH_Network
                          licence is unclear, so roads come from Natural Earth). Rail comes from `kiwirail`.

Natural Earth leaves `sov_a3` empty for the NZ roads, so both sets are selected by the NZ frame below.
"""

from __future__ import annotations

from ..core.geo import load_geojson
from ..core.source import Source, SourceInfo

# Pinned to a release tag so the content (and sha256) cannot change under the same URL.
TAG = "v5.1.2"
BASE = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{TAG}/geojson"

# The NZ frame as (lon_min, lat_min, lon_max, lat_max) boxes, longitudes in (-180, 180]:
# the main islands, Stewart Island and the near islands; and the Chatham Islands east of the antimeridian.
NZ_FRAME = ((165.0, -48.0, 179.0, -34.0), (-177.5, -45.0, -175.5, -43.0))


def norm_lon(lon: float) -> float:
    """Longitude in (-180, 180]."""
    lon = ((lon + 180.0) % 360.0) - 180.0
    return 180.0 if lon == -180.0 else lon


def in_nz_frame(lon: float, lat: float) -> bool:
    return any(x0 <= lon <= x1 and y0 <= lat <= y1 for x0, y0, x1, y1 in NZ_FRAME)


def clip_lines(geom: dict | None, ndigits: int = 4) -> list[list[tuple[float, float]]]:
    """A (Multi)LineString as lon/lat lines inside the NZ frame.

    Points outside the frame are dropped and the line is split there, so a line that leaves the frame becomes
    separate pieces rather than a chord. Pieces of fewer than two points are dropped.
    """
    if not geom:
        return []
    t, c = geom.get("type"), geom.get("coordinates") or []
    lines = [c] if t == "LineString" else c if t == "MultiLineString" else []
    out = []
    for line in lines:
        run: list[tuple[float, float]] = []
        for x, y, *_ in line:
            x = norm_lon(x)
            if in_nz_frame(x, y):
                pt = (round(x, ndigits), round(y, ndigits))
                if not run or run[-1] != pt:
                    run.append(pt)
            else:
                if len(run) >= 2:
                    out.append(run)
                run = []
        if len(run) >= 2:
            out.append(run)
    return out


def clean(v):
    """Natural Earth text field → stripped str, or None for blank/sentinel values."""
    if v is None:
        return None
    s = str(v).strip()
    return None if s in ("", "-99", "-999", "-997", "NULL", "..", "C", "S", "Suppress") else s


def river_records(features: list[dict]) -> list[dict]:
    """NE river/lake-centreline features → [{name, rank, featurecla, lines}] for the parts inside the NZ frame."""
    rivers = []
    for f in features:
        lines = clip_lines(f.get("geometry"))
        if not lines:
            continue
        p = f.get("properties") or {}
        rank = p.get("scalerank")
        rivers.append({
            "name": clean(p.get("name")),
            "rank": int(rank) if isinstance(rank, (int, float)) and rank >= 0 else None,
            "featurecla": clean(p.get("featurecla")),
            "lines": lines,
        })
    rivers.sort(key=lambda r: (r["rank"] if r["rank"] is not None else 99, r["name"] or ""))
    return rivers


def sh_ref(label) -> str | None:
    """NE road label → state highway ref ("SH1", "SH25A"), or None."""
    s = clean(label)
    if not s:
        return None
    s = s.upper().replace(" ", "")
    if s.startswith("STATEHIGHWAY"):
        s = "SH" + s[len("STATEHIGHWAY"):]
    return s if s.startswith("SH") and len(s) > 2 and s[2].isdigit() else None


def road_class(p: dict, ref: str | None) -> str:
    """motorway (NE Major Highway or expressway) | state_highway (an SH ref) | ferry | road."""
    if p.get("featurecla") == "Ferry" or p.get("type") == "Ferry Route":
        return "ferry"
    if p.get("type") == "Major Highway" or p.get("expressway") == 1:
        return "motorway"
    return "state_highway" if ref else "road"


def road_records(features: list[dict]) -> list[dict]:
    """NE road features → NZ roads [{ref, sh, name, class, ne_type, scalerank, lines}]."""
    roads = []
    for f in features:
        lines = clip_lines(f.get("geometry"))
        if not lines:
            continue
        p = f.get("properties") or {}
        ref = sh_ref(p.get("label")) or sh_ref(p.get("name"))
        sh = ref[2:] if ref else None
        cls = road_class(p, ref)
        roads.append({
            "ref": ref,
            "sh": sh,
            "name": clean(p.get("name")) or (f"State Highway {sh}" if sh else "Ferry" if cls == "ferry" else None),
            "class": cls,
            "ne_type": clean(p.get("type")),
            "scalerank": p.get("scalerank"),
            "lines": lines,
        })
    return roads


class _NaturalEarth(Source):
    FILES: list[str] = []

    def _path(self, name):
        return f"{TAG}/{name}.geojson"

    def fetch(self, force=False):
        for name in self.FILES:
            self.download(f"{BASE}/{name}.geojson", self._path(name), force=force, expect_binary=True)

    def _features(self, name):
        return load_geojson(self.raw_dir / self._path(name))


class NaturalEarth(_NaturalEarth):
    info = SourceInfo(
        id="natural_earth",
        title="Natural Earth 1:10m rivers (New Zealand)",
        publisher="Natural Earth",
        homepage="https://www.naturalearthdata.com/",
        license="Public domain",
        description="Major New Zealand rivers as 1:10m centre lines with Natural Earth's scalerank (0 = most "
        "prominent, 10 = least), clipped to the NZ frame (main islands, Stewart Island and the Chathams). Names are "
        "Natural Earth's, without macrons; the map macronises them from the LINZ gazetteer. Lakes come from LINZ "
        f"(linz_lakes) instead. File pinned to the natural-earth-vector release {TAG}.",
        used_for=["Rivers on the map"],
    )

    FILES = ["ne_10m_rivers_lake_centerlines"]

    def process(self):
        rivers = river_records(self._features("ne_10m_rivers_lake_centerlines"))
        print(f"    {len(rivers)} river lines in the NZ frame, "
              f"{len({r['name'] for r in rivers if r['name']})} distinct names")
        return {
            "vintage": f"Natural Earth {TAG} (1:10m)",
            "_files": [self._path(n) for n in self.FILES],
            "rivers": rivers,
        }


class NaturalEarthRoads(_NaturalEarth):
    """Natural Earth 1:10m roads, NZ subset. A separate source from the rivers so the `world` builder does not
    depend on this ~50 MB file."""

    info = SourceInfo(
        id="natural_earth_roads",
        title="Natural Earth 1:10m roads (New Zealand state highways)",
        publisher="Natural Earth",
        homepage="https://www.naturalearthdata.com/",
        license="Public domain",
        description="New Zealand state highways as 1:10m line work, with the route number (SH1, SH2…) and a class: "
        "motorway (Natural Earth 'Major Highway' or expressway), state_highway, road (unnumbered), and ferry (the "
        "Cook Strait and Foveaux Strait ferry routes). Shown as map art, not statistics: the alignment is "
        "generalised and carries no traffic or owner data. Used instead of the NZTA state highway layer because "
        f"that layer's licence is not stated. File pinned to the natural-earth-vector release {TAG}.",
        used_for=["State highways on the map", "Cook Strait ferry link"],
    )

    FILES = ["ne_10m_roads"]

    def process(self):
        roads = road_records(self._features("ne_10m_roads"))
        classes: dict[str, int] = {}
        for r in roads:
            classes[r["class"]] = classes.get(r["class"], 0) + 1
        print(f"    {len(roads)} NZ road features {classes}, {len({r['ref'] for r in roads if r['ref']})} SH refs")
        return {
            "vintage": f"Natural Earth {TAG} (1:10m)",
            "_files": [self._path(n) for n in self.FILES],
            "roads": roads,
        }
