"""The map itself: hex grid, land/water, relief, land cover, regions, territorial authorities, rivers.

Also saves interim "_world" (grid + projection + per-cell region/TA/unit samples/water/cover) so the other builders
can drop their data onto the same hexes. Contract: docs/DATA_CONTRACTS.md "world.json" (v3); plan: PORT_PLAN §2, §5.1.

The hex radius is fixed below (gate D2, DECISIONS D2a). For the radius trial it can be overridden with the
environment variable NZCIV_HEX_R (km); rebuild with --force after changing it.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from ..core import env
from ..core.geo import Albers, MapProjection, wrap_lon
from ..core.hexgrid import SQRT3, HexGrid
from ..core.names import dual_parts, fold
from ..core.nztm import NZTM
from ..core.store import load_interim, save_interim, write_web

REQUIRES = ["statsnz_boundaries", "linz_coastline", "linz_lakes", "natural_earth", "etopo", "lcdb", "linz_gazetteer"]
PRODUCES = ["_world", "world.json"]

HEX_RADIUS_KM = 5.0  # gate D2 (DECISIONS D2a); NZCIV_HEX_R overrides it for the trial only
MARGIN_KM = 100.0
INDEX_CELL_KM = 20.0  # bucket size of the point-in-polygon indexes

# Cell owner codes (besides region index >= 0). -2 (foreign land) is reserved by the contract and never written.
WATER, FOREIGN = -1, -2

# Region abbreviations: ISO 3166-2:NZ suffixes (DECISIONS D5.11), keyed by Stats NZ REGC code.
REGION_ABBR = {
    "01": "NTL", "02": "AUK", "03": "WKO", "04": "BOP", "05": "GIS", "06": "HKB", "07": "TKI", "08": "MWT",
    "09": "WGN", "12": "WTC", "13": "CAN", "14": "OTA", "15": "STL", "16": "TAS", "17": "NSN", "18": "MBH", "99": "CIT",
}
CHATHAMS_CODE = "99"
CHATHAMS_NAME = "Chatham Islands"
TA_OUTSIDE = "999"  # "Area Outside Territorial Authority": not a TA
TA_MIN_CAP = 3  # every TA gets at least min(3, max(1, round(land area / hex area))) hexes (small cities, Kawerau)

# --- Chatham Islands inset (PORT_PLAN §2.3, DECISIONS D3) -------------------------------------------------------
INSET_ID = "chathams"
INSET_LABEL = "Chatham Islands / Rēkohu"
INSET_PAD_HEXES = 2.0  # frame margin around the islands' land, in hex widths (so frame-edge cells are sea)
INSET_BUFFER_HEXES = 3  # open ocean (water == 1) required between the frame and any mainland land/coast cell
INSET_SEARCH_KM = 5.0  # step of the placement search

# --- tables (written to world.json so the frontend and Almanac read one definition) ---------

LAND, OCEAN, COAST, LAKE = range(4)
TIDAL_SEA_SHARE = 0.5  # share of ETOPO samples below 0 m that keeps a sea-centred hex as water
COAST_DEPTH_M = -200
LAKE_MIN_KM2 = 5.0  # LINZ Topo50 lakes larger than this take part in the per-hex lake test
LAKE_MIN_SHARE = 0.5  # ... a hex at least this much covered by them (on a 1 km lattice) is lake,
LAKE_FLOOR_SHARE = 0.15  # ... and each lake gets round(area / hex area) hexes (>= 1 from 40% of a hex), best covered
LAKE_STEP_KM = 1.0  # first, among those at least this much covered
LAKE_SHAPE_SHARE = 0.3  # ... and any hex one lake covers at least this much, so long narrow lakes keep their arms
SMALL_ISLAND_SHARE = 0.4  # an island that wins no hex but covers >= 40% of a hex gets one (DECISIONS D5.12)

# Sounds and fiords narrower than a hex. Around each one's LINZ Gazetteer point, a land hex within `reach` km whose
# area (0.5 km lattice) is at least `share` sea in the LINZ coastline becomes sea, so the drowned valley shows as a
# channel. Wellington Harbour is not listed: its only candidate hex is Lower Hutt / Petone's urban hex.
SOUNDS = [
    ("Milford Sound/Piopiotahi", 12.0, 0.2),
    ("Doubtful Sound/Patea", 12.0, 0.2),
    ("Tamatea / Dusky Sound", 12.0, 0.2),
    ("Te Puaitaha / Breaksea Sound", 10.0, 0.2),
    ("Queen Charlotte Sound / Tōtaranui", 10.0, 0.4),
    ("Pelorus Sound / Te Hoiere", 10.0, 0.4),
    # Manukau Harbour's mouth is narrower than a hex: without this the harbour is drawn as a lake cut off from the
    # Tasman Sea. The Gazetteer point is the North Head hill (Manukau Heads).
    ("Manukau Heads", 5.0, 0.3),
]
# Harbours whose water hexes the sliver rule would otherwise fill in (ETOPO's coarse relief puts their mean above sea
# level): around the Gazetteer point, a hex within reach_km that is at least `share` sea in the LINZ coastline is sea
# and is kept from the sliver rule. Wellington Harbour (≈ 76 km², about one hex) otherwise shrinks to a notch.
HARBOURS = [
    ("Wellington Harbour / Port Nicholson", 6.0, 0.4),
]
SOUND_STEP_KM = 0.5

FLAT, HILLS, MOUNTAINS, PEAKS = range(4)
LAND_MIN_ALT_M = -100  # ETOPO samples below this inside a land hex are treated as sea floor
# Relief thresholds, re-derived for ETOPO 2022 15″ at stride 4 (≈ 1.85 × 1.35 km, ≈ 26 samples per 5 km hex) from
# the NZ distributions: see DECISIONS D2a and the comment in classify_relief.
HILLS_STD_M = 75
MOUNTAINS_STD_M = 230
MOUNTAINS_MEAN_M = 900
PEAKS_MEAN_M = 1700
PEAKS_MAX_M = 2500
# Named summits that hex sampling flattens or under-reads (an isolated cone such as Taranaki Maunga loses its top in
# a 5 km hex average). The hex under each summit's LINZ Gazetteer point is a peak, its elev_max is the summit height,
# and its land neighbours are at least mountains. Heights (m) are the published summit heights, entered by hand.
SUMMITS = [
    ("Aoraki/Mount Cook", 3724),
    ("Mount Aspiring/Tititea", 3033),
    ("Tapuae-o-Uenuku", 2885),
    ("Mount Ruapehu", 2797),
    ("Taranaki Maunga", 2518),
]

URBAN_MIN_PCT = 30
LCDB_STEP_KM = 0.5

# id, key, name, colour, LCDB classes, rule. Ids are fixed by docs/DATA_CONTRACTS.md.
COVER = [
    (1, "forest_deciduous", "Deciduous hardwoods", "#4f7a35", [68],
     "Forest (LCDB 54, 68, 69, 71) is the largest group and deciduous hardwoods (68: mostly willow and poplar) are its "
     "largest part. Rare in New Zealand."),
    (2, "forest_evergreen", "Native forest", "#2f5a3a", [54, 69],
     "Forest is the largest group and native forest is its largest part: indigenous forest (69) or broadleaved "
     "indigenous hardwoods (54). Ties with plantation go to native forest."),
    (3, "forest_mixed", "Plantation forest", "#4d7a3c", [71],
     "Forest is the largest group and exotic plantation forest (71, mostly radiata pine) is its largest part. The key "
     "keeps its old name so the cover ids stay fixed."),
    (4, "scrub", "Scrub & shrubland", "#c9b07a", [50, 51, 52, 55, 56, 58, 64, 81],
     "Shrubland is the largest group: fernland (50), gorse and broom (51), mānuka and kānuka (52), subalpine (55), "
     "mixed exotic (56), matagouri (58) and dune shrubland (81), plus harvested forest (64), which is bare or "
     "regrowing between plantation rotations."),
    (5, "grassland", "Grassland", "#a9b35a", [2, 15, 43, 44],
     "Tall tussock (43), depleted (44) and alpine grassland (15), plus urban parkland and open space (2), is the "
     "largest group."),
    (6, "pasture", "Pasture", "#8fb04e", [40, 41], "High producing exotic grassland (40) plus low producing grassland (41) is the largest group."),
    (7, "cropland", "Cropland", "#c2b84e", [30, 33], "Short-rotation cropland (30) plus orchards and vineyards (33) is the largest group."),
    (8, "wetland", "Wetland", "#4f8a6e", [45, 46, 47, 70, 80],
     "Freshwater and saline herbaceous vegetation (45, 46), flaxland (47), mangrove (70) and peat shrubland (80) is the largest group."),
    (9, "urban", "Urban", "#8a8378", [1, 5],
     f"Built-up area (1) plus transport infrastructure (5) is ≥ {URBAN_MIN_PCT}% of the hex's land, whatever else is there."),
    (10, "barren", "Barren", "#bfae95", [6, 10, 12, 16], "Gravel and rock (16), sand and gravel (10), landslides (12) and mines (6) is the largest group."),
    (11, "ice", "Ice & snow", "#e8eef2", [14], "Permanent snow and ice (14) is the largest group."),
]
# Groups competing for the dominant cover (urban is decided by its threshold first). Dict order breaks ties.
GROUPS = {
    "forest": (54, 68, 69, 71), "scrub": (50, 51, 52, 55, 56, 58, 64, 81), "grassland": (2, 15, 43, 44),
    "pasture": (40, 41), "cropland": (30, 33), "wetland": (45, 46, 47, 70, 80), "barren": (6, 10, 12, 16), "ice": (14,),
}
GROUP_ID = {"scrub": 4, "grassland": 5, "pasture": 6, "cropland": 7, "wetland": 8, "barren": 10, "ice": 11}
DECIDUOUS, NATIVE, PLANTATION = (68,), (54, 69), (71,)
URBAN_ID = 9
URBAN_CODES = (1, 5)
WATER_CODES = (0, 20, 21, 22)  # sea/no data, lake, river, estuarine open water: not land
PCT = {
    "forest": (54, 64, 68, 69, 71), "crop": (30, 33), "pasture": (40, 41), "grass": (2, 15, 43, 44),
    "shrub": (50, 51, 52, 55, 56, 58, 81), "wetland": (45, 46, 47, 70, 80), "developed": (1, 5),
    "indigenous": (54, 69),
}

# Natural Earth river names → gazetteer names, where the folded lookup would miss or pick the wrong feature.
# Rivers the gazetteer lists only as unofficial (Rakaia, Buller, Taieri, …) keep the Natural Earth spelling, which
# has no macron to restore.
RIVER_ALIASES = {
    "Clutha": "Clutha River/Mata-Au",
    "Hutt": "Te Awa Kairangi / Hutt River",
    "Clarence": "Waiau Toa / Clarence River",
    "Waihou": "Waihou River",  # the Hauraki river, not Northland's Waihōu
}
RIVER_MIN_KM = 0.5
RIVER_SIMPLIFY_KM = 1.0


def hex_radius() -> float:
    """HEX_RADIUS_KM, or NZCIV_HEX_R from the environment / .env (radius trial only)."""
    v = env.get("NZCIV_HEX_R")
    return float(v) if v else HEX_RADIUS_KM


# --- tables text -----------------------------------------------------------------------------------------------


def water_table(radius: float) -> list[dict]:
    return [
        {"id": LAND, "name": "Land", "rule": (
            "At least 4 of the hex's 7 sample points (centre + 6 at 0.6 R) fall on land in the LINZ NZ coastline "
            "(mean high water springs) polygons and not in a lake, unless the centre is sea and the ETOPO 2022 mean "
            "is at or below sea level, or at least half its ETOPO samples are (tidal harbours stay water). An island "
            f"that wins no hex but covers at least {SMALL_ISLAND_SHARE:.0%} of a hex "
            f"({SMALL_ISLAND_SHARE * 1.5 * SQRT3 * radius ** 2:.0f} km²) gets the hex nearest its centroid as land.")},
        {"id": OCEAN, "name": "Ocean", "color": "#1b4266", "rule": "Sea deeper than 200 m and not next to land."},
        {"id": COAST, "name": "Coast", "color": "#2d6d97", "rule": (
            "Sea next to a land hex, or shallower than 200 m (ETOPO 2022 mean). Sounds and fiords narrower than a hex "
            "keep a channel: around the LINZ Gazetteer point of " + ", ".join(n for n, _, _ in SOUNDS) + ", a land hex "
            "within 10–12 km whose area is at least 20% sea (Fiordland) or 40% sea (Marlborough) in the LINZ coastline "
            "is sea; at Manukau Heads (the mouth of Manukau Harbour), a land hex within 5 km that is at least 30% "
            "sea. A hex this rule would make sea but that has no water link to the open sea stays land (it would "
            "read as an inland lake). Around the Gazetteer point of " + ", ".join(n for n, _, _ in HARBOURS) + ", a hex within 6 km that is "
            "at least 40% sea is sea (so the harbour keeps its water).")},
        {"id": LAKE, "name": "Lake", "color": "#3a80b0", "rule": (
            f"LINZ Topo50 lakes larger than {LAKE_MIN_KM2:g} km² cover at least {LAKE_MIN_SHARE:.0%} of the hex "
            f"(a {LAKE_STEP_KM:g} km lattice); or the hex is one of the round(lake area / hex area) hexes its lake "
            f"covers most (at least one for a lake of {SMALL_ISLAND_SHARE:.0%} of a hex or more; each at least "
            f"{LAKE_FLOOR_SHARE:.0%} covered), so narrow lakes such as Wakatipu keep their length; or one lake covers at "
            f"least {LAKE_SHAPE_SHARE:.0%} of the hex, so long lakes keep their arms (Wakatipu its dog-leg); or the hex is "
            "water by the 7-point rule and its lake points outnumber its sea points or its ETOPO mean is above sea level.")},
    ]


WATER_NOTE = (
    "The LINZ coastline and the ETOPO 2022 relief don't meet exactly. A sea hex whose ETOPO mean is above sea level "
    "(and under half of its samples below it) becomes land when at least 4 of its 6 neighbours are land; it takes the "
    "neighbours' majority region. Narrow lakes and hydro lakes that cover less than the lake share are land, and "
    "their river is drawn through them. Tidal harbours stay water when the hex centre is sea and its ETOPO mean is at "
    "or below sea level or at least half of its ETOPO samples are. A sea hex's elevation is the mean of its ETOPO "
    "samples below sea level (its water depth). The Chatham Islands are drawn in an inset (see projection.insets): "
    "the inset's hexes are sampled at the islands' true position."
)


def relief_table() -> list[dict]:
    return [
        {"id": FLAT, "name": "Flat", "rule": (
            f"Elevation standard deviation inside the hex (ETOPO samples ≈ 1.85 km apart; see the relief note) under "
            f"{HILLS_STD_M} m, or a hills hex eased one class because it is mostly valley floor or plain.")},
        {"id": HILLS, "name": "Hills", "rule": (
            f"Elevation standard deviation ≥ {HILLS_STD_M} m, or a mountains hex eased one class because it is mostly "
            "valley floor or plain.")},
        {"id": MOUNTAINS, "name": "Mountains", "rule": (
            f"Elevation standard deviation ≥ {MOUNTAINS_STD_M} m, or mean elevation ≥ {MOUNTAINS_MEAN_M:,} m.")},
        {"id": PEAKS, "name": "Peaks", "rule": (
            f"Mean elevation ≥ {PEAKS_MEAN_M:,} m, or a mountain hex whose highest sample is ≥ {PEAKS_MAX_M:,} m (alpine). "
            "The hex under each of these summits is a peak and its land neighbours at least mountains, because hex "
            "sampling flattens them: " + ", ".join(f"{n} ({h:,} m)" for n, h in SUMMITS) + ".")},
    ]


RELIEF_NOTE = (
    "From ETOPO 2022 15″ samples taken every 4th row and column (≈ 1.85 × 1.35 km apart, about 26 per 5 km hex) with "
    "altitude ≥ -100 m, so harbours and sea floor don't count; all samples are used if none qualify. A hill or "
    "mountain hex whose lower 60% of land samples is flat lowland (spread under 60 m, below 400 m) is eased one class "
    "(valley floors and plains beside a range). Water hexes are always flat. Peaks under-read at this sampling "
    "(Aoraki / Mount Cook's highest sample is ≈ 3,150 m, Ruapehu's ≈ 2,550 m, Taranaki's ≈ 2,210 m), so the hex under "
    "each named summit in the relief table carries the published summit height in elev_max instead. Every other "
    "elev_max under-reads its highest point. Lake hexes' elev is min(mean, 0), not the lake's surface level."
)

COVER_NOTE = (
    "From LCDB v6.0 (Class_2023, Manaaki Whenua – Landcare Research), rasterised to 500 m NZTM pixels and sampled on a "
    f"{LCDB_STEP_KM:g} km lattice inside each land hex. Lakes, rivers, estuarine water (20, 21, 22) and pixels off "
    "the database are ignored; shares are of the remaining land points, rounded to whole percent, and the urban "
    "threshold is applied to the rounded developed share. `indigenous` (54, 69) is a subset of `forest`, so the "
    "shares need not sum to 100. Harvested forest (64) counts as forest in `forest` but as scrub for the dominant "
    "cover, because it is bare or regrowing."
)


# --- small helpers ------------------------------------------------------------------------------------------------


def classify_relief(mean: float, std: float, top: float | None = None) -> int:
    """Relief class from a land hex's ETOPO statistics (metres).

    Cut-offs from the NZ distributions at stride-4 sampling (DECISIONS D2a, retuned in D2b): the Canterbury Plains, the
    Hauraki and Waikato lowlands, the Manawatū plain and the Taranaki ring plain have a spread under ~75 m (medians
    15–50 m); the hill country of the East Coast and the Ruahine/Tararua foothills 75–230 m; the Southern Alps, the
    Kaikōura ranges and the roughest North Island ranges over 230 m. Peaks are the high alpine core (Aoraki / Mount
    Cook and the main divide), whose mean or top sample is high; SUMMITS adds the named summits hex sampling flattens.
    """
    if mean >= PEAKS_MEAN_M:
        return PEAKS
    if std >= MOUNTAINS_STD_M or mean >= MOUNTAINS_MEAN_M:
        return PEAKS if top is not None and top >= PEAKS_MAX_M else MOUNTAINS
    if std >= HILLS_STD_M:
        return HILLS
    return FLAT


def is_valley_floor(samples: list) -> bool:
    """True when the lower 60% of a hex's land samples is flat lowland (within 60 m, under 400 m): the hex is mostly
    valley floor or plain even if a range at its edge makes the whole hex's spread look hilly or mountainous."""
    if len(samples) < 6:
        return False
    v = sorted(samples)
    lo = v[: max(3, int(len(v) * 0.6))]
    return lo[-1] < 400 and lo[-1] - lo[0] < 60


def dominant_cover(counts: Counter, land: int) -> int:
    """Cover id for a hex from its LCDB class counts (land = points that are not water or off the database)."""
    if not land:
        return 0
    if round(100 * sum(counts[c] for c in URBAN_CODES) / land) >= URBAN_MIN_PCT:  # same rounding as pct.developed
        return URBAN_ID
    best, best_n = None, 0
    for g, codes in GROUPS.items():  # dict order breaks ties
        n = sum(counts[c] for c in codes)
        if n > best_n:
            best, best_n = g, n
    if best is None:
        return 0  # only developed land below the urban threshold
    if best == "forest":
        parts = [(sum(counts[c] for c in NATIVE), 2), (sum(counts[c] for c in PLANTATION), 3),
                 (sum(counts[c] for c in DECIDUOUS), 1)]
        return max(parts, key=lambda p: p[0])[1]  # ties: native, then plantation (list order)
    return GROUP_ID[best]


def simplify(points: list[tuple[float, float]], min_km: float) -> list[tuple[float, float]]:
    out = [points[0]]
    for p in points[1:-1]:
        if math.dist(p, out[-1]) >= min_km:
            out.append(p)
    out.append(points[-1])
    return out


def clip_segment(p, q, w, h):
    """Liang–Barsky: the part of segment p→q inside [0,w]×[0,h], or None."""
    (x0, y0), (x1, y1) = p, q
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for pk, qk in ((-dx, x0), (dx, w - x0), (-dy, y0), (dy, h - y0)):
        if pk == 0:
            if qk < 0:
                return None
            continue
        t = qk / pk
        if pk < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return None
    return (x0 + t0 * dx, y0 + t0 * dy), (x0 + t1 * dx, y0 + t1 * dy)


def clip_polyline(pts, w, h) -> list[list[tuple[float, float]]]:
    """Split a polyline into the pieces that lie inside the map rectangle."""
    pieces, cur = [], []
    for p, q in zip(pts, pts[1:]):
        seg = clip_segment(p, q, w, h)
        if seg is None:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = []
            continue
        a, b = seg
        if cur and math.dist(cur[-1], a) < 1e-9:
            cur.append(b)
        else:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = [a, b]
        if b != q:  # left the map inside this segment
            pieces.append(cur)
            cur = []
    if len(cur) >= 2:
        pieces.append(cur)
    return pieces


def land_runs(pts, is_land, step: float = 1.0) -> list[list[tuple[float, float]]]:
    """Split a projected polyline (densified every `step` km) into the runs whose points satisfy is_land."""
    runs, cur = [], []
    for k, (p, q) in enumerate(zip(pts, pts[1:])):
        n = max(1, math.ceil(math.dist(p, q) / step))
        for j in range(0 if k == 0 else 1, n + 1):
            t = j / n
            pt = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
            if is_land(pt):
                cur.append(pt)
            else:
                if len(cur) >= 2:
                    runs.append(cur)
                cur = []
    if len(cur) >= 2:
        runs.append(cur)
    return runs


def join_lines(lines: list[list[tuple[float, float]]], tol: float = 0.5) -> list[list[tuple[float, float]]]:
    """Greedily join polylines whose ends meet (within `tol` km), reversing pieces as needed."""
    lines = [list(l) for l in lines]
    joined = True
    while joined:
        joined = False
        for a in range(len(lines)):
            for b in range(len(lines)):
                if a == b or not lines[a] or not lines[b]:
                    continue
                la, lb = lines[a], lines[b]
                for la2, lb2 in ((la, lb), (la, lb[::-1]), (la[::-1], lb), (la[::-1], lb[::-1])):
                    if math.dist(la2[-1], lb2[0]) <= tol:
                        lines[a] = la2 + lb2[1:]
                        lines[b] = []
                        joined = True
                        break
        lines = [l for l in lines if l]
    return lines


def hex_lattice(radius: float, step: float) -> list[tuple[float, float]]:
    """Offsets of a square lattice (spacing `step`) that fall inside a pointy-top hex."""
    half_w = SQRT3 / 2 * radius
    n = int(radius // step) + 1
    out = []
    for iy in range(-n, n + 1):
        for ix in range(-n, n + 1):
            x, y = (ix + 0.5) * step, (iy + 0.5) * step
            if abs(x) <= half_w and abs(y) <= radius - abs(x) / SQRT3:
                out.append((x, y))
    return out


def majority(values: list, centre) -> object:
    """Most common value; ties go to `centre` if it is among the tied, else to the first seen."""
    counts = Counter(values)
    top = max(counts.values())
    tied = [v for v in counts if counts[v] == top]
    return centre if centre in tied else tied[0]


def sample_offsets(radius: float) -> list[tuple[float, float]]:
    """The centre plus six points 60% of the way to each corner."""
    return [(0.0, 0.0)] + [
        (0.6 * radius * math.cos(math.radians(60 * k - 30)), 0.6 * radius * math.sin(math.radians(60 * k - 30)))
        for k in range(6)
    ]


def rect_distance(x: float, y: float, rect) -> float:
    """Distance from (x, y) to an axis-aligned rectangle [x0, y0, x1, y1] (0 inside)."""
    x0, y0, x1, y1 = rect
    dx = max(x0 - x, 0.0, x - x1)
    dy = max(y0 - y, 0.0, y - y1)
    return math.hypot(dx, dy)


def in_rect(x: float, y: float, rect) -> bool:
    return rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]


def inset_buffer_violations(grid: HexGrid, water: list[int], frame, hexes: int = INSET_BUFFER_HEXES) -> list[int]:
    """Cells outside the frame but within `hexes` hex widths of it that are not open ocean."""
    reach = hexes * SQRT3 * grid.radius
    bad = []
    for i in range(grid.size):
        cx, cy = grid.center(*grid.col_row(i))
        if in_rect(cx, cy, frame):
            continue
        if rect_distance(cx, cy, frame) <= reach and water[i] != OCEAN:
            bad.append(i)
    return bad


# --- fast point-in-polygon ----------------------------------------------------------------------------------------


class BandShape:
    """A (multi)polygon in map km whose edges are bucketed by horizontal band, so a point test only crosses the
    edges near its y. Even-odd rule over all rings (holes work)."""

    __slots__ = ("bbox", "band", "bands")

    def __init__(self, rings, band: float = 2.0):
        rings = [r for r in rings if len(r) >= 3]
        xs = [p[0] for r in rings for p in r] or [0.0]
        ys = [p[1] for r in rings for p in r] or [0.0]
        self.bbox = (min(xs), min(ys), max(xs), max(ys)) if rings else (1.0, 1.0, -1.0, -1.0)
        self.band = band
        self.bands: dict[int, list] = defaultdict(list)
        for r in rings:
            for (x0, y0), (x1, y1) in zip(r, r[1:] + r[:1]):
                if y0 == y1:
                    continue
                lo, hi = (y0, y1) if y0 < y1 else (y1, y0)
                e = (x0, y0, x1, y1)
                for b in range(int(math.floor(lo / band)), int(math.floor(hi / band)) + 1):
                    self.bands[b].append(e)

    def contains(self, x: float, y: float) -> bool:
        b0, b1, b2, b3 = self.bbox
        if x < b0 or x > b2 or y < b1 or y > b3:
            return False
        inside = False
        for x0, y0, x1, y1 in self.bands.get(int(math.floor(y / self.band)), ()):
            if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
                inside = not inside
        return inside


class BandIndex:
    """Shapes bucketed by a coarse square grid; locate() returns the first shape containing the point, or -1."""

    def __init__(self, shapes: list[BandShape], cell_km: float = INDEX_CELL_KM):
        self.shapes = shapes
        self.cell = cell_km
        self.buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
        for k, s in enumerate(shapes):
            x0, y0, x1, y1 = s.bbox
            if x1 < x0:
                continue
            for gx in range(int(x0 // cell_km), int(x1 // cell_km) + 1):
                for gy in range(int(y0 // cell_km), int(y1 // cell_km) + 1):
                    self.buckets[(gx, gy)].append(k)

    def locate(self, x: float, y: float) -> int:
        for k in self.buckets.get((int(x // self.cell), int(y // self.cell)), ()):
            if self.shapes[k].contains(x, y):
                return k
        return -1


# --- inset placement ----------------------------------------------------------------------------------------------


def place_inset(proj0: MapProjection, chathams_rings, etopo, mainland_index: BandIndex, width: float, height: float,
                radius: float) -> dict:
    """Choose the Chathams inset: a frame around the islands' land (padded by INSET_PAD_HEXES hex widths) moved by a
    fixed (dx, dy) into open ocean inside the map. The frame plus INSET_BUFFER_HEXES (+1 for safety) hex widths around
    it must hold no mainland land and only ETOPO samples deeper than 200 m at their true position, so the cells there
    come out as open ocean. Among the positions that qualify (searched on a 5 km lattice), the one nearest the
    islands' true position wins, so the inset is moved as little as possible."""
    w = SQRT3 * radius
    pts = [proj0(lon, lat) for ring in chathams_rings for lon, lat in ring]
    bx0, by0 = min(p[0] for p in pts), min(p[1] for p in pts)
    bx1, by1 = max(p[0] for p in pts), max(p[1] for p in pts)
    pad = INSET_PAD_HEXES * w
    true_frame = (bx0 - pad, by0 - pad, bx1 + pad, by1 + pad)
    fw, fh = true_frame[2] - true_frame[0], true_frame[3] - true_frame[1]
    buf = (INSET_BUFFER_HEXES + 1) * w

    # The lon/lat box whose points are moved: the bounding box of the true frame's preimage.
    edge = []
    for k in range(41):
        t = k / 40
        for x, y in ((true_frame[0] + t * fw, true_frame[1]), (true_frame[0] + t * fw, true_frame[3]),
                     (true_frame[0], true_frame[1] + t * fh), (true_frame[2], true_frame[1] + t * fh)):
            edge.append(proj0.inverse(x, y))
    lons = [wrap_lon(lon) for lon, _ in edge]
    lats = [lat for _, lat in edge]
    geo = [min(lons), min(lats), max(lons), max(lats)]

    # Bins of "bad" ground (shallower than 200 m, or mainland land) at their true map position.
    step = INSET_SEARCH_KM
    nx, ny = int(math.ceil(width / step)) + 1, int(math.ceil(height / step)) + 1
    bad = [[0] * nx for _ in range(ny)]
    for lat, lon, alt in zip(etopo["lat"], etopo["lon"], etopo["alt"]):
        if alt <= COAST_DEPTH_M:
            continue
        if geo[1] <= lat <= geo[3] and geo[0] <= wrap_lon(lon) <= geo[2]:
            continue  # the islands' own samples
        x, y = proj0(lon, lat)
        if 0 <= x < width and 0 <= y < height:
            bad[int(y // step)][int(x // step)] = 1
    for gy in range(ny):
        for gx in range(nx):
            if not bad[gy][gx] and mainland_index.locate((gx + 0.5) * step, (gy + 0.5) * step) >= 0:
                bad[gy][gx] = 1
    # 2-D prefix sums for O(1) rectangle tests.
    ps = [[0] * (nx + 1) for _ in range(ny + 1)]
    for gy in range(ny):
        row, acc = bad[gy], 0
        for gx in range(nx):
            acc += row[gx]
            ps[gy + 1][gx + 1] = ps[gy][gx + 1] + acc

    def rect_bad(x0, y0, x1, y1) -> int:
        a, b = max(0, int(x0 // step)), max(0, int(y0 // step))
        c, d = min(nx, int(x1 // step) + 1), min(ny, int(y1 // step) + 1)
        if a >= c or b >= d:
            return 0
        return ps[d][c] - ps[b][c] - ps[d][a] + ps[b][a]

    best = None
    tcx, tcy = (true_frame[0] + true_frame[2]) / 2, (true_frame[1] + true_frame[3]) / 2
    keep = buf  # the buffer stays inside the map rectangle too, so the frame has open ocean on every side
    y = keep
    while y + fh <= height - keep:
        x = keep
        while x + fw <= width - keep:
            if not rect_bad(x - buf, y - buf, x + fw + buf, y + fh + buf):
                d = math.hypot(x + fw / 2 - tcx, y + fh / 2 - tcy)
                if best is None or d < best[0]:
                    best = (d, x, y)
            x += step
        y += step
    if best is None:
        raise RuntimeError("no open-ocean position for the Chathams inset inside the map")
    _, fx, fy = best
    dx, dy = round(fx - true_frame[0], 1), round(fy - true_frame[1], 1)
    frame = [round(true_frame[0] + dx, 1), round(true_frame[1] + dy, 1), round(true_frame[2] + dx, 1), round(true_frame[3] + dy, 1)]
    geo = [round(v, 4) for v in geo]
    return {"id": INSET_ID, "lon_min": geo[0], "lon_max": geo[2], "lat_min": geo[1], "lat_max": geo[3],
            "dx": dx, "dy": dy, "frame": frame}


# --- rivers -------------------------------------------------------------------------------------------------------


def river_display_name(official: str) -> str:
    """A gazetteer stream name without the generic word, per dual part: "Manawatū River" → "Manawatū",
    "Clutha River/Mata-Au" → "Clutha / Mata-Au"."""
    parts = []
    for p in dual_parts(official):
        words = [w for w in p.split() if w != "River"]
        parts.append(" ".join(words) or p)
    return " / ".join(parts)


def river_names(ne_rivers, gazetteer) -> dict[str, str]:
    """{Natural Earth name: display name}: the official LINZ Gazetteer stream name (macrons and dual names), chosen
    as the folded match "<name> River" or "<name>" nearest the river's own line; RIVER_ALIASES pins the rest."""
    streams = [g for g in gazetteer if g.get("category") == "stream"]
    by_fold: dict[str, list] = defaultdict(list)
    by_name: dict[str, list] = defaultdict(list)
    for s in streams:
        by_name[s["name"]].append(s)
        for p in dual_parts(s["name"]):
            by_fold[fold(p)].append(s)
    lines: dict[str, list] = defaultdict(list)
    for r in ne_rivers:
        for line in r["lines"]:
            lines[r["name"]].extend(line)
    out = {}
    for name, pts in lines.items():
        if name in RIVER_ALIASES:
            out[name] = river_display_name(RIVER_ALIASES[name])
            continue
        cands = by_fold.get(fold(f"{name} River")) or by_fold.get(fold(name))
        if not cands:
            out[name] = name
            continue

        def dist(s):
            return min((s["lon"] - lon) ** 2 + (s["lat"] - lat) ** 2 for lon, lat in pts)

        out[name] = river_display_name(min(cands, key=dist)["name"])
    return out


# --- build --------------------------------------------------------------------------------------------------------


def build() -> None:
    radius = hex_radius()
    bounds = load_interim("statsnz_boundaries")
    coast = load_interim("linz_coastline")
    lakes_in = load_interim("linz_lakes")
    ne = load_interim("natural_earth")
    etopo = load_interim("etopo")
    lcdb = load_interim("lcdb")
    gaz = load_interim("linz_gazetteer")

    regions = sorted(bounds["regions"], key=lambda r: (r["code"] == CHATHAMS_CODE, r["code"]))
    unknown = [r["code"] for r in regions if r["code"] not in REGION_ABBR]
    if unknown:
        raise RuntimeError(f"regions without an ISO abbreviation: {unknown}")
    tas = sorted((t for t in bounds["tas"] if t["code"] != TA_OUTSIDE), key=lambda t: t["code"])
    sa3 = sorted((a for a in bounds["sa3"] if a["rings"]), key=lambda a: a["code"])
    sa2 = sorted((a for a in bounds["sa2"] if a["rings"]), key=lambda a: a["code"])
    chat_idx = next(k for k, r in enumerate(regions) if r["code"] == CHATHAMS_CODE)

    # Projection: fit the main islands (the Chathams go in an inset) with a margin.
    probe = MapProjection(0, 0, 0)
    main_polys = [p for p in coast["polygons"] if p["frame"] == "main"]
    chat_polys = [p for p in coast["polygons"] if p["frame"] == "chathams"]
    xs, ys = [], []
    for p in main_polys:
        for ring in p["rings"]:
            for lon, lat in ring:
                x, y = probe._albers(lon, lat)
                xs.append(x)
                ys.append(y)
    proj0 = MapProjection(min(xs), max(ys), MARGIN_KM)
    width = max(xs) - min(xs) + 2 * MARGIN_KM
    height = max(ys) - min(ys) + 2 * MARGIN_KM
    grid = HexGrid.covering(width, height, radius)
    hex_area = 1.5 * SQRT3 * radius ** 2
    print(f"    grid {grid.cols}×{grid.rows} = {grid.size} hexes of {radius:g} km; map {width:.0f} × {height:.0f} km")

    main_index = BandIndex([BandShape([[proj0(lon, lat) for lon, lat in r] for r in p["rings"]]) for p in main_polys])
    inset = place_inset(proj0, [r for p in chat_polys for r in p["rings"]], etopo, main_index, width, height, radius)
    proj = MapProjection(proj0.min_x, proj0.max_y, MARGIN_KM, insets=[inset])
    frame = inset["frame"]
    print(f"    Chathams inset: dx {inset['dx']:+.1f} km, dy {inset['dy']:+.1f} km, frame {frame}")

    def ring_xy(ring):
        """Project a ring as a whole: it is moved into an inset when the centre of its lon/lat bounding box lies in the
        inset's lon/lat box, so a polygon that reaches past the box (the 12 nmi sea of the Chathams' TA, region and
        SA2s) stays in one piece."""
        raw = [proj._raw(lon, lat) for lon, lat in ring]
        lons = [wrap_lon(lon) for lon, _ in ring]
        lats = [lat for _, lat in ring]
        ins = proj.inset_for_lonlat((min(lons) + max(lons)) / 2, (min(lats) + max(lats)) / 2)
        return [(x + ins["dx"], y + ins["dy"]) for x, y in raw] if ins else raw

    def shape(rings, band=2.0):
        return BandShape([ring_xy(r) for r in rings], band)

    coast_shapes = [shape(p["rings"]) for p in coast["polygons"]]
    coast_idx = BandIndex(coast_shapes)
    big_lakes = [l for l in lakes_in["lakes"] if l["area_km2"] > LAKE_MIN_KM2]
    lake_idx = BandIndex([shape(l["rings"], 1.0) for l in big_lakes])
    region_idx = BandIndex([shape(r["rings"]) for r in regions])
    ta_idx = BandIndex([shape(t["rings"]) for t in tas])
    sa3_idx = BandIndex([shape(a["rings"], 1.0) for a in sa3])
    sa2_idx = BandIndex([shape(a["rings"], 1.0) for a in sa2])

    # Inset cells (centre inside the frame) are sampled at the islands' true position, and only there.
    in_frame_cell = [in_rect(*grid.center(*grid.col_row(i)), frame) for i in range(grid.size)]

    # --- elevation statistics per hex (land samples and all samples) -----------------------------
    stats_all = [[0, 0.0, 0.0] for _ in range(grid.size)]
    stats_land = [[0, 0.0, 0.0] for _ in range(grid.size)]
    samples_land = [[] for _ in range(grid.size)]  # land altitudes, for the peak height and the valley-floor test
    below_sea = [0] * grid.size
    below_sum = [0.0] * grid.size
    dropped = 0
    for lat, lon, alt in zip(etopo["lat"], etopo["lon"], etopo["alt"]):
        x, y = proj(lon, lat)
        i = grid.cell_at(x, y)
        if i < 0:
            continue
        if (proj.inset_for_lonlat(lon, lat) is not None) != in_frame_cell[i]:
            dropped += 1  # an unmoved sample under an inset cell, or a moved one landing outside the inset cells
            continue
        if alt < 0:
            below_sea[i] += 1
            below_sum[i] += alt
        for st in (stats_all[i], stats_land[i]) if alt >= LAND_MIN_ALT_M else (stats_all[i],):
            st[0] += 1
            st[1] += alt
            st[2] += alt * alt
        if alt >= LAND_MIN_ALT_M:
            samples_land[i].append(alt)
    print(f"    {dropped} ETOPO samples dropped at the inset frame")

    def sea_share(i):
        return below_sea[i] / stats_all[i][0] if stats_all[i][0] else 0.0

    def mean_std(st):
        n, s1, s2 = st
        if not n:
            return None, None
        m = s1 / n
        return m, math.sqrt(max(0.0, s2 / n - m * m))

    # --- land, lakes and ownership: majority of 7 sample points ----------------------------------
    offsets = sample_offsets(radius)
    # Lakes: each big lake gets lake hexes in proportion to its area (the hexes it covers most, on a 1 km lattice),
    # so narrow lakes such as Wakatipu stay on the map without growing; any hex at least half covered is lake too.
    lake_lattice = hex_lattice(radius, LAKE_STEP_KM)
    lake_share = defaultdict(float)  # union share, for hexes touched by a big lake
    lake_cells: set[int] = set()
    for k, s in enumerate(lake_idx.shapes):
        x0, y0, x1, y1 = s.bbox
        touched = set()
        y = y0 - radius
        while y <= y1 + radius:
            x = x0 - radius
            while x <= x1 + radius:
                c = grid.cell_at(x, y)
                if c >= 0:
                    touched.add(c)
                x += radius / 2
            y += radius / 2
        shares = []
        for c in touched:
            cx, cy = grid.center(*grid.col_row(c))
            sh = sum(1 for ox, oy in lake_lattice if s.contains(cx + ox, cy + oy)) / len(lake_lattice)
            if sh > 0:
                shares.append((sh, c))
                if c not in lake_share:
                    lake_share[c] = sum(1 for ox, oy in lake_lattice if lake_idx.locate(cx + ox, cy + oy) >= 0) / len(lake_lattice)
        area = big_lakes[k]["area_km2"]
        n = round(area / hex_area)
        if area >= SMALL_ISLAND_SHARE * hex_area:
            n = max(1, n)
        shares.sort(reverse=True)
        lake_cells.update(c for sh, c in shares[:n] if sh >= LAKE_FLOOR_SHARE)
        lake_cells.update(c for sh, c in shares if sh >= LAKE_SHAPE_SHARE)
    lake_cells.update(c for c, sh in lake_share.items() if sh >= LAKE_MIN_SHARE)
    owner = [WATER] * grid.size
    water = [OCEAN] * grid.size
    island_of = [Counter() for _ in range(grid.size)]  # coastline polygon hits per hex (for the small-island rule)
    region_pts: list[list[int]] = [[] for _ in range(grid.size)]
    for i in range(grid.size):
        cx, cy = grid.center(*grid.col_row(i))
        kinds = []
        for ox, oy in offsets:
            x, y = cx + ox, cy + oy
            if lake_idx.locate(x, y) >= 0:
                kinds.append("lake")
            elif (k := coast_idx.locate(x, y)) >= 0:
                kinds.append(k)
            else:
                kinds.append("sea")
        land = [k for k in kinds if not isinstance(k, str)]
        island_of[i].update(land)
        m_all, _ = mean_std(stats_all[i])
        tidal = kinds[0] == "sea" and m_all is not None and (m_all <= 0 or sea_share(i) >= TIDAL_SEA_SHARE)
        if i in lake_cells:
            water[i] = LAKE
        elif len(land) * 2 > len(kinds) and not tidal:
            water[i] = LAND
            region_pts[i] = [region_idx.locate(cx + ox, cy + oy) if not isinstance(k, str) else -1
                             for (ox, oy), k in zip(offsets, kinds)]
        else:
            wet = [k for k in kinds if isinstance(k, str)]
            above_sea = m_all is not None and m_all > 0
            lakeish = "lake" in wet and (above_sea or majority(wet, kinds[0] if kinds[0] in wet else "lake") == "lake")
            water[i] = LAKE if lakeish else OCEAN

    # Small islands (DECISIONS D5.12): an island polygon that wins no hex but covers >= 40% of a hex gets the hex
    # nearest its centroid, if that hex is water.
    won = Counter()
    for i in range(grid.size):
        if water[i] == LAND and island_of[i]:
            won[island_of[i].most_common(1)[0][0]] += 1
    islands_added = []
    for k, p in enumerate(coast["polygons"]):
        if won[k] or p["area_km2"] < SMALL_ISLAND_SHARE * hex_area:
            continue
        pts = ring_xy(p["rings"][0])
        a = cxs = cys = 0.0
        for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
            c = x0 * y1 - x1 * y0
            a += c
            cxs += (x0 + x1) * c
            cys += (y0 + y1) * c
        gx, gy = (cxs / (3 * a), cys / (3 * a)) if abs(a) > 1e-9 else pts[0]
        i = grid.cell_at(gx, gy)
        if i < 0 or water[i] == LAND:
            continue
        water[i] = LAND
        region_pts[i] = [region_idx.locate(gx, gy)]
        islands_added.append((round(p["area_km2"], 1), i))
    print(f"    small-island rule added {len(islands_added)} hexes: {islands_added}")

    # Sounds and fiords narrower than a hex keep a channel (SOUNDS; written into tables.water).
    gaz_rows: dict[str, list[dict]] = {}
    for g in gaz["names"]:
        gaz_rows.setdefault(g["name"], []).append(g)

    def gaz_point(name: str, prefer: tuple[str, ...]) -> dict | None:
        """The gazetteer row for `name`, preferring the categories in `prefer` and then the lowest name id, so the
        choice does not depend on the publisher's row order ("Aoraki/Mount Cook" is both the summit and the village)."""
        rows = gaz_rows.get(name)
        if not rows:
            return None
        return min(rows, key=lambda g: (g["category"] not in prefer, g["id"] if g["id"] is not None else 1 << 62))

    sea_lattice = hex_lattice(radius, SOUND_STEP_KM)
    sound_cells: set[int] = set()
    for name, reach, share in SOUNDS:
        g = gaz_point(name, ("bay", "cape", "peak"))
        if g is None:
            print(f"    WARNING sound {name!r} is not in the gazetteer")
            continue
        sx, sy = proj(g["lon"], g["lat"])
        added = []
        for i in range(grid.size):
            cx, cy = grid.center(*grid.col_row(i))
            if water[i] != LAND or math.hypot(cx - sx, cy - sy) > reach:
                continue
            sea = sum(1 for ox, oy in sea_lattice if coast_idx.locate(cx + ox, cy + oy) < 0
                      and lake_idx.locate(cx + ox, cy + oy) < 0) / len(sea_lattice)
            if sea >= share:
                added.append(i)
        for i in added:
            water[i] = OCEAN
        sound_cells.update(added)
    # A sound hex the rule left with no water link to the open sea (an arm whose channel is narrower than the hex
    # beside it, such as Breaksea Sound's Vancouver Arm) would read as an inland lake: it stays land.
    reached, stack = set(), [i for i in sound_cells
                             if any(water[j] not in (LAND, LAKE) and j not in sound_cells for j in grid.neighbours(i))]
    while stack:
        i = stack.pop()
        if i in reached:
            continue
        reached.add(i)
        stack.extend(j for j in grid.neighbours(i) if j in sound_cells and j not in reached)
    cut_off = sorted(sound_cells - reached)
    for i in cut_off:
        water[i] = LAND
    sound_cells = reached
    for i in sound_cells:
        region_pts[i] = []
    print(f"    sounds and fiords: {len(sound_cells)} land hexes made sea; {len(cut_off)} cut off from the sea left as land: "
          f"{cut_off}")
    harbour_cells: set[int] = set()
    for name, reach, share in HARBOURS:
        g = gaz_point(name, ("bay",))
        if g is None:
            print(f"    WARNING harbour {name!r} is not in the gazetteer")
            continue
        sx, sy = proj(g["lon"], g["lat"])
        for i in range(grid.size):
            cx, cy = grid.center(*grid.col_row(i))
            if water[i] not in (LAND, OCEAN) or math.hypot(cx - sx, cy - sy) > reach:
                continue
            sea = sum(1 for ox, oy in sea_lattice if coast_idx.locate(cx + ox, cy + oy) < 0
                      and lake_idx.locate(cx + ox, cy + oy) < 0) / len(sea_lattice)
            if sea >= share:
                if water[i] == LAND:
                    water[i] = OCEAN
                    region_pts[i] = []
                harbour_cells.add(i)
    sound_cells.update(harbour_cells)
    print(f"    harbours kept as sea: {sorted(harbour_cells)}")

    # Owner: majority region of the land sample points (centre breaks ties). The Chathams entry is only valid inside
    # the inset frame, and nothing else is valid inside it.
    unassigned = []
    for i in range(grid.size):
        if water[i] != LAND:
            continue
        cx, cy = grid.center(*grid.col_row(i))
        in_frame = in_rect(cx, cy, frame)
        vals = [v for v in region_pts[i] if v >= 0 and (v == chat_idx) == in_frame]
        if vals:
            owner[i] = majority(vals, region_pts[i][0])
        elif in_frame:
            owner[i] = chat_idx
        else:
            unassigned.append(i)
    # A land hex that hits no region takes the nearest region by hex distance (breadth-first).
    for i in unassigned:
        seen, frontier, found = {i}, [i], None
        while frontier and found is None:
            nxt = []
            for j in frontier:
                for k in grid.neighbours(j):
                    if k in seen:
                        continue
                    seen.add(k)
                    if owner[k] >= 0 and owner[k] != chat_idx:
                        found = owner[k]
                        break
                    nxt.append(k)
                if found is not None:
                    break
            frontier = nxt
        owner[i] = found if found is not None else WATER
        if found is None:
            water[i] = OCEAN
    if unassigned:
        print(f"    NOTE {len(unassigned)} land hexes hit no region polygon; given the nearest region: {unassigned[:10]}")

    # Sliver fix: the LINZ coastline and ETOPO don't meet exactly. A non-lake water hex whose ETOPO mean is above sea
    # level becomes land if at least 4 of its neighbours are land; it takes their majority region.
    slivers = []
    for i in range(grid.size):
        if water[i] != OCEAN:
            continue
        m, _ = mean_std(stats_all[i])
        land_nb = [owner[j] for j in grid.neighbours(i) if water[j] == LAND]
        if i in sound_cells:
            continue
        if m is not None and m > 0 and sea_share(i) < TIDAL_SEA_SHARE and len(land_nb) >= 4:
            slivers.append((i, Counter(land_nb).most_common(1)[0][0]))
    for i, o in slivers:
        owner[i], water[i] = o, LAND
    print(f"    {len(slivers)} sliver water hexes turned into land")

    # --- TA and lens-unit samples for land cells --------------------------------------------------
    ta_samples: list[list[int]] = [[] for _ in range(grid.size)]
    unit_samples: list[list[int]] = [[] for _ in range(grid.size)]
    sa2_samples: list[list[int]] = [[] for _ in range(grid.size)]
    for i in range(grid.size):
        if owner[i] < 0:
            continue
        cx, cy = grid.center(*grid.col_row(i))
        pts = [(cx + ox, cy + oy) for ox, oy in offsets]
        ta_samples[i] = [ta_idx.locate(x, y) for x, y in pts]
        unit_samples[i] = [sa3_idx.locate(x, y) for x, y in pts]
        sa2_samples[i] = [sa2_idx.locate(x, y) for x, y in pts]
    borrowed = 0
    for samples in (ta_samples, unit_samples, sa2_samples):
        # Hexes whose seven points all miss (reclaimed slivers) borrow the most common value of their
        # same-region neighbours for the centre sample.
        for i in range(grid.size):
            smp = samples[i]
            if smp and max(smp) < 0:
                nb = [k for j in grid.neighbours(i) if owner[j] == owner[i] for k in samples[j] if k >= 0]
                if nb:
                    smp[0] = Counter(nb).most_common(1)[0][0]
                    borrowed += 1
    ta = [-1] * grid.size
    for i, smp in enumerate(ta_samples):
        valid = [k for k in smp if k >= 0]
        if valid:
            ta[i] = smp[0] if smp[0] >= 0 else Counter(valid).most_common(1)[0][0]
    print(f"    {borrowed} land-hex sample lists borrowed a neighbour's value; "
          f"{sum(1 for i in range(grid.size) if owner[i] >= 0 and ta[i] < 0)} land hexes without a TA")

    # Small TAs (city councils, Kawerau) lose most of their hexes to the centre rule. Each TA gets at least
    # min(TA_MIN_CAP, max(1, round(land area / hex area))) hexes: those where it holds the most of the 7 samples (then:
    # centre sample first, then nearest the mean of its sample points), never taking a hex its TA needs to keep its
    # own minimum.
    ta_need = [min(TA_MIN_CAP, max(1, round(t.get("land_km2", 0) / hex_area))) for t in tas]
    ta_count = Counter(t for i, t in enumerate(ta) if owner[i] >= 0 and t >= 0)
    ta_moved = []
    for k in range(len(tas)):
        if ta_count[k] >= ta_need[k]:
            continue
        pts = [(grid.center(*grid.col_row(i)), (ox, oy)) for i in range(grid.size) if owner[i] >= 0
               for (ox, oy), v in zip(offsets, ta_samples[i]) if v == k]
        if not pts:
            continue
        mx = sum(c[0] + o[0] for c, o in pts) / len(pts)
        my = sum(c[1] + o[1] for c, o in pts) / len(pts)

        def rank(i):
            cx, cy = grid.center(*grid.col_row(i))
            return (-ta_samples[i].count(k), ta_samples[i][0] != k, math.hypot(cx - mx, cy - my))

        cands = sorted((i for i in range(grid.size) if owner[i] >= 0 and ta[i] != k and k in ta_samples[i]), key=rank)
        for i in cands:
            if ta_count[k] >= ta_need[k]:
                break
            d = ta[i]
            if d >= 0 and ta_count[d] - 1 < ta_need[d]:
                continue
            ta[i] = k
            ta_count[k] += 1
            if d >= 0:
                ta_count[d] -= 1
            ta_moved.append((tas[k]["code"], i, tas[d]["code"] if d >= 0 else None))
    print(f"    TA minimum: {len(ta_moved)} hexes reassigned {ta_moved}")

    # --- elevation, water depth classes and relief -------------------------------------------------
    elev = [0] * grid.size
    relief = [FLAT] * grid.size
    elev_max = [0] * grid.size
    valley_floor = 0
    no_elev = 0
    for i in range(grid.size):
        if water[i] == LAND:
            m, sd = mean_std(stats_land[i])
            if m is None:
                m, sd = mean_std(stats_all[i])
                m = None if m is None else max(m, 0.0)
            if m is None:
                no_elev += 1
                continue  # elev 0, flat
            elev[i] = round(m)
            top = max(samples_land[i]) if samples_land[i] else None
            relief[i] = classify_relief(max(m, 0.0), sd, top)
            if relief[i] in (HILLS, MOUNTAINS) and is_valley_floor(samples_land[i]):
                relief[i] -= 1
                valley_floor += 1
            if top is not None:
                elev_max[i] = max(0, round(top))
        else:
            m, _ = mean_std(stats_all[i])
            if m is None:
                no_elev += 1
                elev[i] = None  # filled from the neighbours below
            elif water[i] != LAKE and below_sea[i]:
                elev[i] = round(below_sum[i] / below_sea[i])
            else:
                elev[i] = min(round(m), 0)
    # Named summits (SUMMITS): the hex under the summit is a peak with the published height, its neighbours mountains.
    summit_cells = []
    for name, summit_m in SUMMITS:
        g = gaz_point(name, ("peak",))
        i = grid.cell_at(*proj(g["lon"], g["lat"])) if g else -1
        if i < 0 or water[i] != LAND:
            print(f"    WARNING summit {name!r} is not on a land hex")
            continue
        relief[i] = PEAKS
        elev_max[i] = max(elev_max[i], summit_m)
        for j in grid.neighbours(i):
            if water[j] == LAND:
                relief[j] = max(relief[j], MOUNTAINS)
        summit_cells.append((name, i))
    print(f"    summits: {summit_cells}")

    # Water hexes the sparse open-ocean ETOPO lattice (stride 12, ≈ 3 samples per hex) misses take the mean of their
    # neighbours that have one, repeated until every reachable hex is filled; -4000 m if none can be.
    while True:
        fill = {}
        for i in range(grid.size):
            if elev[i] is None:
                nb = [elev[j] for j in grid.neighbours(i) if elev[j] is not None]
                if nb:
                    fill[i] = min(0, round(sum(nb) / len(nb)))
        if not fill:
            break
        for i, v in fill.items():
            elev[i] = v
    elev = [-4000 if v is None else v for v in elev]
    for i in range(grid.size):
        if water[i] == OCEAN:
            near_land = any(water[j] == LAND for j in grid.neighbours(i))
            if near_land or elev[i] > COAST_DEPTH_M:
                water[i] = COAST
    print(f"    {no_elev} hexes without elevation samples (water ones filled from neighbours); {valley_floor} valley-floor hexes eased one relief class")

    bad = inset_buffer_violations(grid, water, frame)
    if bad:
        print(f"    WARNING {len(bad)} cells within {INSET_BUFFER_HEXES} hexes of the inset frame are not open ocean: {bad[:10]}")

    # --- land cover from LCDB --------------------------------------------------------------------
    grids = [lcdb, lcdb["chathams"]]
    legend = {ch: int(code) for ch, code in lcdb["legend"].items()}
    lattice = hex_lattice(radius, LCDB_STEP_KM)
    albers = Albers()
    cover = [0] * grid.size
    pct = {k: [0] * grid.size for k in PCT}
    no_cover = 0

    def true_raw(x, y, ins):
        if ins:
            x, y = x - ins["dx"], y - ins["dy"]
        return x + proj.min_x - MARGIN_KM, proj.max_y + MARGIN_KM - y

    for i in range(grid.size):
        if owner[i] < 0:
            continue
        cx, cy = grid.center(*grid.col_row(i))
        ins = proj.inset_for_xy(cx, cy)
        # NZTM is locally affine over a hex (scale changes by < 1e-4 across 10 km), so map the lattice through the
        # Jacobian at the centre: three exact projections per hex instead of ~260.
        rx, ry = true_raw(cx, cy, ins)
        e0, n0 = NZTM(*albers.inverse(rx, ry))
        ex, nx_ = NZTM(*albers.inverse(rx + 1.0, ry))
        ey, ny_ = NZTM(*albers.inverse(rx, ry + 1.0))
        a11, a21, a12, a22 = ex - e0, nx_ - n0, ey - e0, ny_ - n0  # metres per raw km (raw y is north)
        counts: Counter = Counter()
        for ox, oy in lattice:
            dxr, dyr = ox, -oy  # map y is down, raw y is up
            e, n = e0 + a11 * dxr + a12 * dyr, n0 + a21 * dxr + a22 * dyr
            for g in grids:
                c, r = round((e - g["x0"]) / g["dx"]), round((n - g["y0"]) / g["dy"])
                if 0 <= c < g["cols"] and 0 <= r < g["rows_n"]:
                    counts[g["rows"][r][c]] += 1
                    break
        counts = Counter({legend.get(ch, 0): k for ch, k in counts.items()})
        land = sum(k for code, k in counts.items() if code not in WATER_CODES)
        cover[i] = dominant_cover(counts, land)
        if not land:
            no_cover += 1
            continue
        for k, codes in PCT.items():
            pct[k][i] = round(100 * sum(counts[c] for c in codes) / land)
    print(f"    {len(lattice)} LCDB points per hex; {no_cover} land hexes without land-cover samples")

    # --- rivers ----------------------------------------------------------------------------------
    # Lake centerlines are kept only where they cross land hexes (hydro lakes narrower than the lake share, e.g. the
    # Waitaki and Waikato chains), so rivers don't stop in the middle of land; over water hexes they go.
    def on_land(pt):
        c = grid.cell_at(*pt)
        return c >= 0 and water[c] == LAND

    names = river_names(ne["rivers"], gaz["names"])
    by_river: dict[tuple, list] = {}
    for r in ne["rivers"]:
        for raw in r["lines"]:
            line = [proj(lon, lat) for lon, lat in raw]
            if (r.get("featurecla") or "").startswith("Lake Centerline"):
                parts = [run for p in clip_polyline(line, width, height) for run in land_runs(p, on_land)]
            else:
                parts = clip_polyline(line, width, height)
            by_river.setdefault((names[r["name"]], r["rank"]), []).extend(parts)
    rivers = []
    for (name, rank), parts in by_river.items():
        for piece in join_lines(parts):
            if sum(math.dist(a, b) for a, b in zip(piece, piece[1:])) < RIVER_MIN_KM:
                continue
            pts = simplify(piece, RIVER_SIMPLIFY_KM)
            if len(pts) >= 2:
                rivers.append({"name": name, "rank": rank, "pts": [round(v, 1) for p in pts for v in p]})
    rivers.sort(key=lambda r: (r["rank"], r["name"]))
    renamed = sorted({(k, v) for k, v in names.items() if k != v})
    print(f"    {len(rivers)} river lines; names from the gazetteer: {renamed}")

    cover_table = [{"id": 0, "key": "none", "name": "None", "rule": "Water, or no LCDB land pixels."}] + [
        {"id": cid, "key": key, "name": name, "color": color, "lcdb": codes, "rule": rule}
        for cid, key, name, color, codes, rule in COVER
    ]
    tables = {
        "water": water_table(radius),
        "relief": relief_table(),
        "cover": cover_table,
        "notes": {"water": WATER_NOTE, "relief": RELIEF_NOTE, "cover": COVER_NOTE},
    }
    regions_out = [
        {"code": r["code"], "abbr": REGION_ABBR[r["code"]],
         "name": CHATHAMS_NAME if r["code"] == CHATHAMS_CODE else r["name"].removesuffix(" Region"),
         "full": r["name"], "ranked": r["code"] != CHATHAMS_CODE}
        for r in regions
    ]
    projection = proj.to_dict()
    for d in projection["insets"]:
        d["geo"] = [d["lon_min"], d["lat_min"], d["lon_max"], d["lat_max"]]
        d["label"] = INSET_LABEL
    counts = Counter(o for o in owner if o >= 0)
    print("    land hexes per region: " + ", ".join(f"{regions_out[k]['abbr']} {counts[k]}" for k in range(len(regions))))
    print(f"    land hexes: {sum(counts.values())}")
    write_web(
        "world.json",
        {
            "version": 3,
            "grid": grid.to_dict(),
            "width": round(width, 1),
            "height": round(height, 1),
            "margin": MARGIN_KM,
            "projection": projection,
            "owner": owner,
            "ta": ta,
            "elev": elev,
            "elev_max": elev_max,
            "water": water,
            "relief": relief,
            "cover": cover,
            "pct": pct,
            "tables": tables,
            "regions": regions_out,
            "tas": [{"code": t["code"], "name": t["name"]} for t in tas],
            "rivers": rivers,
        },
    )
    save_interim(
        "_world",
        {
            "grid": grid.to_dict(),
            "projection": proj.to_dict(),
            "owner": owner,
            "ta": ta,
            "ta_samples": ta_samples,
            "unit": "sa3",
            "unit_samples": unit_samples,
            "units": [a["code"] for a in sa3],
            "sa2_samples": sa2_samples,
            "sa2s": [a["code"] for a in sa2],
            "regions": [r["code"] for r in regions],
            "tas": [t["code"] for t in tas],
            "water": water,
            "cover": cover,
            "pct": pct,
        },
    )
