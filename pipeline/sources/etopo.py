import csv
import math
from collections.abc import Iterable, Iterator

from ..core.source import Source, SourceInfo

# ETOPO 2022 v1, 15 arc-second, through NOAA CoastWatch ERDDAP. The Lon0360 variant runs 0..360 E, so one
# frame covers the main islands and the Chathams (183-184.5 E) without a split at the antimeridian.
#
# Three kinds of window, all on the dataset's own cell-centred grid (cell i sits at origin + (i + 0.5) / 240):
#   * land: NZ mainland + Stewart Island at stride 4 (1 arc-minute, about 1.85 x 1.35 km), fetched in
#     2-degree latitude bands that tile the same stride-4 lattice with no shared rows; one cached file per band.
#   * chathams: the Chatham Islands at stride 4, one file.
#   * ocean: the whole frame at stride 12 (3 arc-minutes); points inside a stride-4 window are dropped, so the
#     finer windows win and no area is counted twice.
DATASET = "ETOPO_2022_v1_15s_Lon0360"
BASE = f"https://coastwatch.pfeg.noaa.gov/erddap/griddap/{DATASET}.csv"
CELLS_PER_DEG = 240
LAT_ORIGIN, LON_ORIGIN = -90.0, 0.0
FINE, COARSE = 4, 12
BAND_DEG = 2

LAND = {"lat": (-47.5, -34.0), "lon": (166.0, 179.0)}
CHATHAMS = {"lat": (-44.5, -43.5), "lon": (183.0, 184.0)}
FRAME = {"lat": (-48.0, -33.0), "lon": (165.0, 185.0)}
FINE_WINDOWS = (LAND, CHATHAMS)

NODATA = {"", "NaN", "nan", "NULL", "-999", "-999.0", "-997", "-997.0", "C", "..", "S", "Suppress"}


def cell(v: float, origin: float) -> int:
    """Index of the grid cell that contains v."""
    return math.floor((v - origin) * CELLS_PER_DEG + 1e-9)


def centre(i: int, origin: float) -> float:
    return origin + (i + 0.5) / CELLS_PER_DEG


def span(lo: float, hi: float, origin: float, stride: int) -> tuple[int, int]:
    """First and last cell index of a stride-`stride` run from lo up to (at most) hi."""
    i0, i1 = cell(lo, origin), cell(hi, origin)
    return i0, i0 + (i1 - i0) // stride * stride


def query(lat: tuple[int, int], lon: tuple[int, int], stride: int) -> str:
    """ERDDAP griddap query for cell-index ranges, written with exact cell-centre coordinates."""
    la0, la1 = (f"{centre(i, LAT_ORIGIN):.6f}" for i in lat)
    lo0, lo1 = (f"{centre(j, LON_ORIGIN):.6f}" for j in lon)
    return f"{BASE}?z%5B({la0}):{stride}:({la1})%5D%5B({lo0}):{stride}:({lo1})%5D"


def requests() -> list[tuple[str, str]]:
    """(url, cached file name) for every window: land bands, the Chathams, the ocean frame."""
    out = []
    lon = span(*LAND["lon"], LON_ORIGIN, FINE)
    i0, i1 = span(*LAND["lat"], LAT_ORIGIN, FINE)
    rows = BAND_DEG * CELLS_PER_DEG  # a multiple of FINE, so every band stays on the same lattice
    for start in range(i0, i1 + 1, rows):
        end = min(start + rows - FINE, i1)
        name = f"etopo2022_land_lat{centre(start, LAT_ORIGIN):.3f}_{centre(end, LAT_ORIGIN):.3f}_stride{FINE}.csv"
        out.append((query((start, end), lon, FINE), name))
    for key, win, stride in (("chathams", CHATHAMS, FINE), ("ocean", FRAME, COARSE)):
        lat, lon = span(*win["lat"], LAT_ORIGIN, stride), span(*win["lon"], LON_ORIGIN, stride)
        name = f"etopo2022_{key}_lat{win['lat'][0]:g}_{win['lat'][1]:g}_lon{win['lon'][0]:g}_{win['lon'][1]:g}_stride{stride}.csv"
        out.append((query(lat, lon, stride), name))
    return out


def norm_lon(lon: float) -> float:
    """Longitude in (-180, 180]."""
    lon = math.fmod(lon, 360.0)
    if lon > 180:
        lon -= 360
    elif lon <= -180:
        lon += 360
    return lon


def parse_csv(lines: Iterable[str]) -> Iterator[tuple[float, float, int]]:
    """(lat, lon in (-180, 180], altitude in whole metres) from an ERDDAP griddap CSV; no-data rows skipped."""
    rows = csv.reader(lines)
    header = next(rows)
    if header[:3] != ["latitude", "longitude", "z"]:
        raise ValueError(f"unexpected ETOPO CSV header {header!r}")
    next(rows)  # units row
    for row in rows:
        if len(row) < 3:
            continue
        la, lo, z = (v.strip() for v in row[:3])
        if z in NODATA:
            continue
        yield round(float(la), 4), round(norm_lon(float(lo)), 4), int(round(float(z)))


def in_window(lat: float, lon: float, win: dict) -> bool:
    """True if (lat, lon) lies inside a window given in 0..360 longitudes."""
    lon360 = lon + 360 if lon < 0 else lon
    return win["lat"][0] <= lat <= win["lat"][1] and win["lon"][0] <= lon360 <= win["lon"][1]


def merge(fine: Iterable[tuple[float, float, int]], coarse: Iterable[tuple[float, float, int]], windows=FINE_WINDOWS):
    """Parallel lat/lon/alt lists: every fine point (deduplicated), then coarse points outside the fine windows."""
    lat, lon, alt, seen = [], [], [], set()
    for la, lo, z in fine:
        if (la, lo) in seen:
            continue
        seen.add((la, lo))
        lat.append(la), lon.append(lo), alt.append(z)
    for la, lo, z in coarse:
        if (la, lo) in seen or any(in_window(la, lo, w) for w in windows):
            continue
        seen.add((la, lo))
        lat.append(la), lon.append(lo), alt.append(z)
    return lat, lon, alt


class Etopo(Source):
    info = SourceInfo(
        id="etopo",
        title="ETOPO 2022 global relief model (15 arc-second)",
        publisher="NOAA National Centers for Environmental Information (via NOAA CoastWatch ERDDAP)",
        homepage="https://www.ncei.noaa.gov/products/etopo-global-relief-model",
        license="Free use and redistribution, no warranty (NOAA NCEI). Cite: NOAA National Centers for "
        "Environmental Information, ETOPO 2022 15 Arc-Second Global Relief Model, doi:10.25921/fd45-gt74.",
        description="Land elevation and ocean depth. The NZ mainland, Stewart Island and the Chatham Islands are "
        "sampled every 1 arc-minute (about 1.85 km north-south, 1.35 km east-west); the surrounding ocean every "
        "3 arc-minutes. Each hex's relief (flat, hills, mountains, peaks) comes from the mean and roughness "
        "(standard deviation) of the land samples inside it. Sampling smooths summits: Aoraki/Mount Cook reads "
        "about 3,150 m against a true 3,724 m.",
        used_for=["Relief (hills, mountains)", "Hill-shading", "Ocean depth"],
    )

    def fetch(self, force=False):
        for url, name in requests():
            self.download(url, name, force=force)

    def process(self):
        files = [name for _, name in requests()]
        fine_files, coarse_file = files[:-1], files[-1]

        def read(names):
            for name in names:
                with open(self.raw_dir / name, newline="") as f:
                    yield from parse_csv(f)

        lat, lon, alt = merge(read(fine_files), read([coarse_file]))
        return {
            "vintage": "ETOPO 2022 v1, 15 arc-second; land and Chathams every 1 arc-minute, ocean every 3 arc-minutes",
            "_files": files,
            "lat": lat,
            "lon": lon,
            "alt": alt,
        }
