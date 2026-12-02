"""Lenses: per-hex map overlays (DATA_CONTRACTS lenses.json; PORT_PLAN §5.7, gate D6).

Census lenses come from the 2023 Census place summaries (Stats NZ's published values per area), read at the **lens
unit** (gate D6: SA3 by default; `NZCIV_LENS_UNIT=TA|SA3|SA2` overrides it for the trial only). Each NZ land hex is
sampled at 7 points (`_world`): a unit's people are spread over the hexes in proportion to how many of all its sample
points fall in each hex, so every unit's people are counted exactly once, and a unit that no sample hits is added in
full to the hex holding the centroid of its largest polygon part (or the nearest land hex, if that is water).

* Density = the hex's people ÷ the hex's land area (the share of its samples inside a unit).
* Shares (pct) = the mean of the units' published percentages, weighted by the people each unit puts in the hex
  (household shares by its households: published household count × its share of people in the hex).
* Medians (age, income, rent) are **never averaged**: a hex shows the published median of its *majority unit* (the
  unit with a published median that puts the most people in the hex; ties: more sample points).
* Deprivation = the NZDep2023 decile of the hex's middle resident: the units' published counts of people by decile,
  each taken in proportion to the unit's people in the hex, give a distribution whose median decile is shown.
* Largest religion = the affiliation other than Christian with the most people over the same proportional counts
  (Christian is the largest affiliation on every hex at SA3: DECISIONS D6b).
* Wellbeing is regional (NZ Health Survey), dairy and sheep are by TA (Agricultural Production Statistics 2022, spread
  over the TA's hexes by their pasture), quakes and land cover are per hex.

tas.py imports the unit formulas here (`unit_metrics`) so tas.json computes identical numbers, and the quake counts
(`quake_events`, `quakes_per_hex`, `quakes_per_ta`) so the lens, tas.json and disasters.json agree.
"""

from __future__ import annotations

import math
import os
from collections import Counter

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web
from .cities import nearest_land

REQUIRES = ["_world", "place_summaries", "statsnz_boundaries", "lcdb", "geonet_quakes", "statsnz_aps", "nzhs_regional"]
PRODUCES = ["lenses.json"]

# Gate D6 (DECISIONS D6a): the lens spreading unit. NZCIV_LENS_UNIT overrides it for the trial only.
DEFAULT_UNIT = "SA3"
# unit → (_world samples key, _world code-list key, place_summaries level, statsnz_boundaries key, name)
UNITS = {
    "TA": ("ta_samples", "tas", "TA", "tas", "territorial authority (TA 2025, 67)"),
    "SA3": ("unit_samples", "units", "SA3", "sa3", "statistical area 3 (SA3 2026, 925)"),
    "SA2": ("sa2_samples", "sa2s", "SA2", "sa2", "statistical area 2 (SA2 2026, 2,380)"),
}
YEAR = "2023"

GROUPS = [
    {"id": "people", "name": "People"},
    {"id": "prosperity", "name": "Prosperity"},
    {"id": "knowledge", "name": "Knowledge"},
    {"id": "life", "name": "Daily life"},
    {"id": "faith", "name": "Faith"},
    {"id": "hazards", "name": "Hazards"},
    {"id": "land", "name": "Land"},
]

# ---------------------------------------------------------------- caveats (notes)

FRR3_HEAD = ("Census counts are randomly rounded to base 3 (fixed random rounding) and small counts are suppressed "
             "(null, never 0)")
FRR3 = FRR3_HEAD + ", so shares are approximate (≈)."
MEDIAN_NOTE = ("Noise-protected median published by Stats NZ for each area; null where Stats NZ suppressed it "
               "(very small areas). Medians are never averaged: a hex shows one area's published median, that of the "
               "area putting the most people in it, so a city hex holding several areas can hide neighbourhoods with "
               "very different medians.")
MAORI_DATA = ("Māori data: aggregate counts published by Stats NZ from the 2023 Census. Māori data sovereignty "
              "applies; see Te Kāhui Raraunga's Māori Data Governance model. Shown as a description of places, not of "
              "people or iwi.")
DEPRIVATION_NOTE = ("NZDep2023 (University of Otago) is an ordinal, area-level index (deciles of small areas, 10 = "
                    "most deprived). It describes areas, never individual people, whānau or iwi, and a decile is a "
                    "rank, not an amount. " + FRR3_HEAD + ", so deciles are approximate (≈).")
QUAKES_NOTE = ("Counts epicentres, not damage or shaking; deep earthquakes are often barely felt. A 0 does not mean low "
               "seismic hazard: Wellington, for one, sits on the Wellington Fault near the Hikurangi subduction margin, "
               "and strong shaking reaches far beyond 25 km.")
LAND_NOTE = "LCDB v6.0 (2023 land cover) shares of the hex's land, from a 0.5 km lattice; ≈ at hex scale."
WELLBEING_NOTE = ("NZ Health Survey estimates (≈) with 95% confidence intervals, age-standardised and pooled over "
                  "three survey years: one value per region (whole regions share a colour). No estimate for the "
                  "Chatham Islands.")
APS_NOTE = ("Stats NZ perturbed the 2022 farm data for confidentiality (noise added to each farm), so values are ≈; "
            "suppressed TAs are null. Each TA total is spread over its hexes by their pasture share, so the colour "
            "shows where pasture is, not where each herd grazes.")

DOMAIN_NOTE = " Colours span the 2nd–98th percentile of hexes; values beyond are drawn at the end colours."


# ---------------------------------------------------------------- unit formulas (shared with tas.py)


def _get(values: dict, key: str, cat: str | None = None):
    v = (values.get(key) or {}).get(YEAR)
    if cat is not None:
        v = v.get(cat) if isinstance(v, dict) else None
    return v


def pct_sum(values: dict, key: str, cats: list[str]) -> float | None:
    """Sum of published percentages (0..100) of `cats` as a 0..1 fraction; None if any is missing."""
    vs = [_get(values, key, c) for c in cats]
    if any(v is None for v in vs):
        return None
    return min(max(sum(vs) / 100, 0.0), 1.0)


def pct_one(values: dict, key: str, cat: str | None = None) -> float | None:
    v = _get(values, key, cat)
    return None if v is None else min(max(v / 100, 0.0), 1.0)


def religion_share(values: dict) -> float | None:
    """People with any religious affiliation ÷ people who stated one (no religion included, objectors excluded):
    (100 − no religion − object to answering) ÷ (100 − object to answering), from the published percentages."""
    none, obj = _get(values, "religion_pct", "0"), _get(values, "religion_pct", "80")
    if none is None or obj is None or obj >= 100:
        return None
    return min(max((100 - none - obj) / (100 - obj), 0.0), 1.0)


# Religion categories of the largest_religion lens (Stats NZ "Religious affiliation" codes, place summaries).
# Christian (code 2) is the largest affiliation on every hex and in every TA at SA3, so the lens shows the largest
# affiliation *other than* Christian (DECISIONS D6b). No colour is grey (grey reads as "no data") or water blue.
CHRISTIAN_CODES = ["2"]
RELIGION_CATEGORIES = [
    {"id": "hindu", "name": "Hinduism", "color": "#e39a3c", "codes": ["3"], "description": "Hinduism."},
    {"id": "buddhist", "name": "Buddhism", "color": "#e3d23c", "codes": ["1"], "description": "Buddhism."},
    {"id": "islam", "name": "Islam", "color": "#2f9e65", "codes": ["4"], "description": "Islam."},
    {"id": "maori_religions", "name": "Māori religions", "color": "#c0503a", "codes": ["6"],
     "description": "Māori religions, beliefs and philosophies (e.g. Rātana, Ringatū), as Stats NZ classifies them."},
    {"id": "other", "name": "Other religions", "color": "#a58fc9", "codes": ["5", "7", "8"],
     "description": "Judaism; Spiritualism and New Age religions; other religions, beliefs and philosophies."},
]


def religion_counts(values: dict) -> list[float] | None:
    """People affiliated with each RELIGION_CATEGORIES entry, i.e. every affiliation but Christian (published counts;
    suppressed cells count as none)."""
    v = _get(values, "religion")
    if not isinstance(v, dict):
        return None
    return [float(sum(v.get(code) or 0 for code in c["codes"])) for c in RELIGION_CATEGORIES]


def largest_category(counts: list[float] | None) -> int | None:
    """Index of the largest count, or None when no one is counted in any category."""
    if not counts or max(counts) <= 0:
        return None
    return max(range(len(counts)), key=lambda i: counts[i])


DECILES = [str(d) for d in range(1, 11)]


def nzdep_counts(values: dict) -> list[float] | None:
    """People living in NZDep2023 deciles 1..10 (published counts), or None."""
    v = _get(values, "nzdep")
    if not isinstance(v, dict) or not any(v.get(d) for d in DECILES):
        return None
    return [float(v.get(d) or 0) for d in DECILES]


def median_decile(counts: list[float] | None) -> int | None:
    """The decile (1..10) of the middle person of a people-by-decile distribution."""
    if not counts:
        return None
    total = sum(counts)
    if total <= 0:
        return None
    run = 0.0
    for d, c in enumerate(counts, 1):
        run += c
        if run >= total / 2:
            return d
    return 10


# Census lenses: id → formula on one area's place-summaries values. Kind: share | median | (special).
SHARES = {
    "overseas_born": lambda v: pct_sum(v, "birthplace_overseas_pct", ["1", "2", "3", "4", "5", "6", "7", "8"]),
    "maori_descent": lambda v: pct_one(v, "maori_descent_pct", "1"),
    "te_reo": lambda v: pct_one(v, "te_reo_pct"),
    "homeownership": lambda v: pct_one(v, "homeownership_pct"),
    "degree": lambda v: pct_sum(v, "qualification_pct", ["7", "8", "9", "10"]),
    "internet": lambda v: pct_one(v, "telecommunication_pct", "4"),
    "no_vehicle": lambda v: pct_one(v, "vehicles_pct", "0"),
    "active_travel": lambda v: pct_sum(v, "travel_to_work_pct", ["6", "7", "9", "10", "12"]),
    "religion": religion_share,
}
MEDIANS = {
    "age": lambda v: _get(v, "median_age"),
    "income": lambda v: _get(v, "median_household_income"),
    "rent": lambda v: _get(v, "median_rent"),
}


def unit_metrics(values: dict | None) -> dict | None:
    """One area's lens inputs from its place-summaries values: pop, every share and median, the NZDep and religion
    count vectors, and the derived deprivation decile and largest religion. None if the area has no row."""
    if values is None:
        return None
    hh = _get(values, "families_households", "H")
    out = {"pop": _get(values, "curp"), "hh": hh if hh else None}
    out.update({k: f(values) for k, f in SHARES.items()})
    out.update({k: f(values) for k, f in MEDIANS.items()})
    out["nzdep"] = nzdep_counts(values)
    out["deprivation"] = median_decile(out["nzdep"])
    out["rel"] = religion_counts(values)
    out["largest_religion"] = largest_category(out["rel"])
    return out


# ---------------------------------------------------------------- geometry helpers


def ring_xy(proj: MapProjection, ring) -> list[tuple[float, float]]:
    """Project a lon/lat ring as a whole, into an inset when its bounding-box centre is in the inset's box
    (the same rule as world.py, so the Chathams' units stay in one piece)."""
    raw = [proj._raw(lon, lat) for lon, lat in ring]
    lons = [((lon + 180) % 360) - 180 for lon, _ in ring]
    lats = [lat for _, lat in ring]
    ins = proj.inset_for_lonlat((min(lons) + max(lons)) / 2, (min(lats) + max(lats)) / 2)
    return [(x + ins["dx"], y + ins["dy"]) for x, y in raw] if ins else raw


def ring_centroid(pts) -> tuple[float, float, float]:
    """(area, cx, cy) of a planar ring (shoelace; area unsigned)."""
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        f = x0 * y1 - x1 * y0
        a += f
        cx += (x0 + x1) * f
        cy += (y0 + y1) * f
    if abs(a) < 1e-12:
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return 0.0, sum(xs) / len(xs), sum(ys) / len(ys)
    return abs(a) / 2, cx / (3 * a), cy / (3 * a)


def largest_part_centroid(proj: MapProjection, rings) -> tuple[float, float] | None:
    """Map-km centroid of the largest ring (the largest polygon part) of an area."""
    best = None
    for r in rings or []:
        if len(r) < 3:
            continue
        a, x, y = ring_centroid(ring_xy(proj, r))
        if best is None or a > best[0]:
            best = (a, x, y)
    return (best[1], best[2]) if best else None


def place_point(grid: HexGrid, owner: list[int], x: float, y: float) -> int:
    """The land hex holding (x, y), or the nearest land hex; -1 if none is near."""
    cell = grid.cell_at(x, y)
    if 0 <= cell < grid.size and owner[cell] >= 0:
        return cell
    return nearest_land(grid, owner, max(cell, 0), x, y, -1, max_rings=12)


def haversine_km(lon1, lat1, lon2, lat2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0088 * math.asin(min(1.0, math.sqrt(a)))


# ---------------------------------------------------------------- quakes (shared with tas.py and disasters)

QUAKE_MIN_MAG = 5.0
QUAKE_RADIUS_KM = 25.0
QUAKE_START = "2000-01-01"
QUAKE_TYPES = ("earthquake",)
QUAKE_RULE = (f"GeoNet earthquakes (event type 'earthquake') of preferred magnitude ≥ {QUAKE_MIN_MAG:g} (selected by "
              f"GeoNet's event service on the unrounded magnitude) since {QUAKE_START} (UTC)")


def quake_events(geonet: dict) -> list[tuple[float, float, float]]:
    """(lon, lat, magnitude) of the events the quakes counts use (QUAKE_RULE), de-duplicated by event id.

    Reads the interim's server-side M ≥ 5 list (`m5`): FDSN text prints magnitudes rounded to one decimal, so a
    `magnitude >= 5` test on the rounded values would let in 4.95–4.999 events."""
    cols = geonet["columns"]
    ix = {c: cols.index(c) for c in ("id", "time", "lon", "lat", "magnitude", "type")}
    m5 = geonet.get("m5")
    if not m5 or m5.get("min_magnitude") != QUAKE_MIN_MAG or (m5.get("start") or "") > QUAKE_START:
        raise ValueError(f"geonet_quakes interim lacks the server-side M ≥ {QUAKE_MIN_MAG:g} list since {QUAKE_START} "
                         "(m5): rerun fetch and process geonet_quakes")
    seen, out = set(), []
    for row in m5["rows"]:
        eid, t, lon, lat, mag, typ = (row[ix[c]] for c in ("id", "time", "lon", "lat", "magnitude", "type"))
        if eid in seen or lon is None or lat is None or typ not in QUAKE_TYPES:
            continue
        if (t or "") < QUAKE_START:
            continue
        seen.add(eid)
        out.append((lon, lat, mag))
    return out


def quakes_per_hex(grid: HexGrid, owner: list[int], proj: MapProjection, events) -> list[int | None]:
    """Events whose epicentre is within QUAKE_RADIUS_KM (great circle) of each land hex's centre; null off land."""
    dlat = QUAKE_RADIUS_KM / 111.0
    by_band: dict[int, list] = {}
    for lon, lat, _ in events:
        by_band.setdefault(int(math.floor(lat / dlat)), []).append((lon, lat))
    out: list[int | None] = [None] * grid.size
    for i in range(grid.size):
        if owner[i] < 0:
            continue
        lon0, lat0 = proj.inverse(*grid.center(*grid.col_row(i)))
        b = int(math.floor(lat0 / dlat))
        n = 0
        for bb in (b - 1, b, b + 1):
            for lon, lat in by_band.get(bb, ()):
                if haversine_km(lon0, lat0, lon, lat) <= QUAKE_RADIUS_KM:
                    n += 1
        out[i] = n
    return out


def _lon360(lon: float) -> float:
    return lon % 360.0


def quakes_per_ta(ta_rings: list, events) -> list[int]:
    """Events whose epicentre lies inside each TA's full Stats NZ polygon (land plus sea to 12 nautical miles).
    Longitudes are compared in 0..360 so the Chathams (−176.5°) need no special case."""
    from ..core.geo import Shape

    shapes = [Shape([[(_lon360(lon), lat) for lon, lat in r] for r in rings]) for rings in ta_rings]
    out = [0] * len(shapes)
    for lon, lat, _ in events:
        x = _lon360(lon)
        for k, s in enumerate(shapes):
            if s.contains(x, lat):
                out[k] += 1
                break
    return out


# ---------------------------------------------------------------- domain helpers


def nice(v: float, up: bool) -> float:
    """v rounded outward (up or down) to 2 significant digits."""
    if v == 0:
        return 0
    mag = 10 ** (math.floor(math.log10(abs(v))) - 1)
    return round((math.ceil if up else math.floor)(v / mag) * mag, 10)


def percentile_domain(values: list, log: bool) -> list[float] | None:
    """[2nd, 98th] percentile of the non-null hex values, rounded outward; positive values only on a log scale."""
    vals = sorted(v for v in values if v is not None and (v > 0 or not log))
    if not vals:
        return None
    lo, hi = vals[int(0.02 * (len(vals) - 1))], vals[int(0.98 * (len(vals) - 1))]
    lo, hi = nice(lo, False), nice(hi, True)
    return [lo, hi] if hi > lo else [lo, nice(vals[-1], True) if nice(vals[-1], True) > lo else lo + 1]


def _r(v, digits: int):
    if v is None:
        return None
    if digits == 0:
        return int(round(v))
    return round(v, digits)


# ---------------------------------------------------------------- spreading


def lens_unit() -> str:
    u = os.environ.get("NZCIV_LENS_UNIT", DEFAULT_UNIT).upper()
    if u not in UNITS:
        raise ValueError(f"NZCIV_LENS_UNIT must be one of {', '.join(UNITS)}, got {u!r}")
    return u


def spread(world: dict, unit: str, metrics: list, centroids: list) -> dict:
    """Spread unit people over hexes. Returns parts[i] = [(k, people, hits)], land[i] (samples in any unit, 0..7),
    and the placement statistics."""
    samples_key = UNITS[unit][0]
    samples = world[samples_key]
    grid, owner = HexGrid(**world["grid"]), world["owner"]
    total_hits = Counter(k for s in samples for k in s if k >= 0)
    n_units = len(world[UNITS[unit][1]])
    extra: dict[int, list[int]] = {}
    unsampled, unsampled_people, unplaced = [], 0.0, []
    for k in range(n_units):
        if total_hits[k]:
            continue
        unsampled.append(k)
        m = metrics[k]
        if not m or not m.get("pop"):
            continue  # no people to place (oceanic and inlet units, unpublished areas)
        c = centroids[k]
        cell = place_point(grid, owner, *c) if c else -1
        if cell < 0:
            unplaced.append(k)
            continue
        extra.setdefault(cell, []).append(k)
        unsampled_people += m["pop"]
    parts: list[list] = [[] for _ in range(grid.size)]
    land = [0] * grid.size
    for i in range(grid.size):
        s = samples[i] or []
        if owner[i] < 0 or not (s or i in extra):
            continue
        land[i] = sum(1 for k in s if k >= 0)
        hits = Counter(k for k in s if k >= 0)
        ps = []
        for k, h in hits.items():
            pop = (metrics[k] or {}).get("pop")
            ps.append((k, (pop * h / total_hits[k]) if pop is not None else None, h))
        for k in extra.get(i, []):
            ps.append((k, metrics[k]["pop"], 0))
        parts[i] = ps
    return {"parts": parts, "land": land, "n_units": n_units, "unsampled": unsampled,
            "unsampled_people": unsampled_people, "unplaced": unplaced}


HOUSEHOLD_SHARES = {"homeownership", "internet", "no_vehicle"}  # shares of households, not of people


def hex_share(parts, metrics, key: str) -> float | None:
    """People-weighted mean of the units' values (sample-weighted if the hex has no people). A household share
    (HOUSEHOLD_SHARES) is weighted by households: the unit's published household count × the share of its people in
    the hex (people again if any of the units lacks a household count)."""
    vals = [(metrics[k][key], p, h, k) for k, p, h in parts if metrics[k] and metrics[k].get(key) is not None]
    if not vals:
        return None
    if key in HOUSEHOLD_SHARES and all(metrics[k].get("hh") and metrics[k].get("pop") for *_, k in vals):
        vals = [(v, (p or 0) * metrics[k]["hh"] / metrics[k]["pop"], h, k) for v, p, h, k in vals]
    vals = [(v, p, h) for v, p, h, _ in vals]
    w = sum(p or 0 for _, p, _ in vals)
    if w > 0:
        return sum(v * (p or 0) for v, p, _ in vals) / w
    hw = sum(h for _, _, h in vals)
    return sum(v * h for v, _, h in vals) / hw if hw else None


def hex_majority(parts, metrics, key: str):
    """The value of the majority unit: among units with a value, the one with the most people in the hex
    (then the most sample points)."""
    best = None
    for k, p, h in parts:
        m = metrics[k]
        if not m or m.get(key) is None:
            continue
        score = (p or 0, h)
        if best is None or score > best[0]:
            best = (score, m[key])
    return best[1] if best else None


def hex_counts(parts, metrics, key: str) -> list[float] | None:
    """Sum of the units' count vectors, each scaled by the share of the unit's people in the hex."""
    tot = None
    for k, p, _ in parts:
        m = metrics[k]
        if not m or not m.get(key) or not m.get("pop") or not p:
            continue
        f = p / m["pop"]
        vec = m[key]
        tot = [a + b * f for a, b in zip(tot, vec)] if tot else [b * f for b in vec]
    return tot


# ---------------------------------------------------------------- lens metadata

# Ramps (DATA_CONTRACTS lenses.json "Scales and ramps"): every first stop has CIE L* >= 20 so the low end reads on the
# navy basemap, and no ramp passes through neutral grey (null hexes are drawn hatched grey). The two Māori data lenses
# have their own non-skin-tone ramps, different from each other (DECISIONS D6b). No ramp's low end is blue or teal
# (it would merge with the sea, #1b4266 / #2d6d97), and "higher is worse" lenses (deprivation, distress) run from
# light to a dark, saturated high end so the places that need to stand out do (M5-fix review).
R_PEOPLE = ["#44236b", "#5f2a85", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"]
R_INCOME = ["#4a2810", "#7a4413", "#b8781f", "#e3b23c", "#f6e27f", "#fffbe0"]
R_HOME = ["#4c302e", "#6a3934", "#8f4f3e", "#bb7556", "#e0a581", "#f8dcc6"]  # brick to sand (no teal on the sea)
R_BAD = ["#fbe9d0", "#f5bd8c", "#ec865e", "#d84a45", "#a8203f", "#6f1037"]  # higher is worse: light → dark crimson
R_AGE = ["#40286a", "#6a3486", "#9a4686", "#c96a72", "#eca363", "#fde84a"]  # violet to yellow (no blue on the sea)
R_WORLD = ["#3a2a5a", "#45498c", "#3a72a8", "#3497a9", "#60ceac", "#def5e5"]
R_DESCENT = ["#f1dcf0", "#d9abda", "#b97bc0", "#9452a6", "#71338c", "#52206c"]  # pale lilac to deep plum
R_REO = ["#18403d", "#1f6655", "#2f8c5f", "#62b265", "#a8d579", "#eef7c8"]  # dark teal to pale lime
R_DEGREE = ["#4c2e1a", "#6c3b1e", "#945222", "#c4752e", "#eba45a", "#fde1b4"]  # rust to peach (no blue on the sea)
R_PURPLE = ["#3b2760", "#4f2e80", "#6a3fa0", "#9a72c9", "#c9a9e6", "#f3e8ff"]
R_PINK = ["#55223f", "#6a1f4b", "#93275f", "#c84f7c", "#ea8fa8", "#fbd9e1"]
R_OLIVE = ["#35320f", "#55501a", "#76701d", "#a8a033", "#d4ce62", "#f8f6c4"]
R_ACTIVE = ["#313c1c", "#405e24", "#4f8030", "#7fae45", "#bcd877", "#eef7cf"]  # moss to pale lime (no teal on the sea)
R_WELL = ["#fdf0c8", "#f8d27a", "#efa54a", "#d9702f", "#b0461f", "#7a2a12"]  # higher is worse: pale amber → dark rust
R_FAITH = ["#3e2b60", "#4f3278", "#6b3d8f", "#a5649c", "#d99a8f", "#f7dca0"]
R_QUAKE = ["#33305c", "#4a3a72", "#713f7d", "#a14862", "#d6704c", "#f4b860"]
R_FOREST = ["#173a1f", "#1d5228", "#1f6b2b", "#3a9443", "#7fc07a", "#d5efcd"]
R_FARM = ["#2b3a10", "#3f5a14", "#557019", "#84a02a", "#b8cf55", "#eef7b8"]
R_DEV = ["#42294a", "#62305a", "#8f4566", "#bd6670", "#e3988a", "#f8d9c4"]
R_NATIVE = ["#173d26", "#1d4f31", "#24613a", "#2f7d4f", "#6fae7e", "#cfe9d3"]
R_DAIRY = ["#3a3014", "#5c4e1c", "#857526", "#b3a23a", "#dccd6c", "#faf4c8"]  # olive-gold (no blue on the sea)
R_SHEEP = ["#3a3020", "#55462e", "#76643f", "#9a8760", "#c8b892", "#f6efdc"]
RAMP_MIN_LSTAR = 20.0
SPARSE_MIN_DENSITY = 1.0  # people / km²: below it a census-area lens hex is drawn faded (sparse_rule)


def lstar(color: str) -> float:
    """CIE L* (D65) of a #rrggbb colour."""
    h = color.lstrip("#")
    lin = [(c / 12.92) if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
           for c in (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))]
    y = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return 116 * (y ** (1 / 3) if y > 0.008856 else 7.787 * y + 16 / 116) - 16

# Census lenses (unit-level). id → (kind, meta). kind: share | median | decile | category
CENSUS = {
    "age": ("median", {
        "group": "people", "name": "Median age", "icon": "l-age", "emoji": "🎂", "unit": "years", "format": "years",
        "scale": "linear", "higher_is": "neutral", "ramp": R_AGE, "digits": 1,
        "recipe": "Median age of the usually resident population (Stats NZ place summaries, 2023 Census)",
        "note": MEDIAN_NOTE}),
    "overseas_born": ("share", {
        "group": "people", "name": "Born overseas", "icon": "l-foreign-born", "emoji": "🌏",
        "unit": "share of residents born overseas", "format": "pct", "scale": "linear", "higher_is": "neutral",
        "ramp": R_WORLD,
        "recipe": "Share of usual residents who stated a birthplace and were born outside New Zealand: the sum of "
                  "Stats NZ's eight overseas birthplace regions' published percentages (each rounded to 0.1)",
        "note": "Of people who stated a birthplace. " + FRR3}),
    "maori_descent": ("share", {
        "group": "people", "name": "Māori descent", "icon": "l-maori-descent", "emoji": "👪",
        "unit": "share of residents of Māori descent", "format": "pct", "scale": "linear", "higher_is": "neutral",
        "ramp": R_DESCENT, "maori_data": True, "maori_caveat": MAORI_DATA,
        "recipe": "Share of usual residents who stated whether they are of Māori descent and said yes (Stats NZ "
                  "place summaries, 'Māori descent', 2023 Census; 'don't know' counts as stated)",
        "note": MAORI_DATA + " Descent is self-identified ancestry, not ethnicity or iwi affiliation. " + FRR3}),
    "te_reo": ("share", {
        "group": "people", "name": "Te reo Māori", "icon": "l-te-reo", "emoji": "💬",
        "unit": "share of residents who can speak te reo Māori", "format": "pct", "scale": "linear",
        "higher_is": "neutral", "ramp": R_REO, "maori_data": True, "maori_caveat": MAORI_DATA,
        "recipe": "Share of usual residents who stated their languages and can hold a conversation about everyday "
                  "things in te reo Māori (Stats NZ place summaries, 2023 Census)",
        "note": MAORI_DATA + " Self-reported ability to hold an everyday conversation. " + FRR3}),
    "income": ("median", {
        "group": "prosperity", "name": "Income", "icon": "l-income", "emoji": "💵",
        "unit": "median household income, NZD per year", "format": "nzd", "scale": "linear", "higher_is": "good",
        "ramp": R_INCOME, "digits": 0,
        "recipe": "Median total household income (before tax, year to 2023 Census day) of households in occupied "
                  "private dwellings (Stats NZ place summaries)",
        "note": "Before tax, annual. " + MEDIAN_NOTE}),
    "rent": ("median", {
        "group": "prosperity", "name": "Rent", "icon": "l-home", "emoji": "🏠",
        "unit": "median weekly rent, NZD per week", "format": "nzd", "scale": "linear", "higher_is": "neutral",
        "ramp": R_HOME, "digits": 0,
        "recipe": "Median weekly rent paid by households renting their dwelling (Stats NZ place summaries, 2023 "
                  "Census)",
        "note": "Census rents of all renting households, not market rents of new bonds (MBIE). " + MEDIAN_NOTE}),
    "deprivation": ("decile", {
        "group": "prosperity", "name": "Deprivation", "icon": "l-poverty", "emoji": "🧭",
        "unit": "NZDep2023 decile (1 = least, 10 = most deprived)", "format": "int", "scale": "linear",
        "higher_is": "bad", "ramp": R_BAD, "domain": [1, 10],
        "recipe": "NZDep2023 (University of Otago) decile of the hex's middle resident: Stats NZ's published counts of residents living "
                  "in SA1s of each NZDep2023 decile (place summaries), each area's counts taken in proportion to "
                  "the people it puts in the hex, and the median decile of that distribution shown",
        "note": DEPRIVATION_NOTE}),
    "homeownership": ("share", {
        "group": "prosperity", "name": "Homeowners", "icon": "l-homeownership", "emoji": "🔑",
        "unit": "households owning their home or holding it in a family trust", "format": "pct", "scale": "linear",
        "higher_is": "neutral", "ramp": R_OLIVE,
        "recipe": "Households in occupied private dwellings who own their home or hold it in a family trust ÷ "
                  "households who stated tenure (Stats NZ place summaries, 2023 Census)",
        "household": True,
        "note": "Household tenure. " + FRR3}),
    "degree": ("share", {
        "group": "knowledge", "name": "Degrees", "icon": "l-degrees", "emoji": "🎓",
        "unit": "people 15+ with a bachelor's degree or higher", "format": "pct", "scale": "linear",
        "higher_is": "good", "ramp": R_DEGREE,
        "recipe": "Share of usual residents aged 15+ who stated a qualification whose highest is a bachelor's "
                  "degree or level 7, honours or postgraduate, master's or doctorate (sum of the four published "
                  "percentages)",
        "note": "Highest qualification of people aged 15 and over; overseas school qualifications are below degree "
                "level. " + FRR3}),
    "internet": ("share", {
        "group": "knowledge", "name": "Internet", "icon": "l-broadband", "emoji": "📡",
        "unit": "households with internet access", "format": "pct", "scale": "linear", "higher_is": "good",
        "ramp": R_PURPLE,
        "recipe": "Households in occupied private dwellings with access to the internet at the dwelling ÷ "
                  "households who stated their access to telecommunications (2023 Census)",
        "household": True,
        "note": "Access of any kind (including mobile), not speed. " + FRR3}),
    "no_vehicle": ("share", {
        "group": "life", "name": "No car", "icon": "l-commute", "emoji": "🚶",
        "unit": "households with no motor vehicle", "format": "pct", "scale": "linear", "higher_is": "neutral",
        "ramp": R_PINK,
        "recipe": "Households in occupied private dwellings with no motor vehicle available ÷ households who "
                  "stated the number of vehicles (2023 Census)",
        "household": True,
        "note": "Vehicles available to the household on census day. " + FRR3}),
    "active_travel": ("share", {
        "group": "life", "name": "Car-free commute", "icon": "l-active-travel", "emoji": "🚲",
        "unit": "workers who walk, cycle or take public transport to work", "format": "pct", "scale": "linear",
        "higher_is": "neutral", "ramp": R_ACTIVE,
        "recipe": "Employed usual residents aged 15+ whose main means of travel to work on census day was walk or "
                  "jog, bicycle, public bus, train or ferry ÷ those who stated a main means (work at home included "
                  "in the denominator); by usual residence (sum of the five published percentages)",
        "note": "Census day (a Tuesday in March 2023), by where workers live. " + FRR3}),
    "religion": ("share", {
        "group": "faith", "name": "Religion", "icon": "l-faith", "emoji": "🕊️",
        "unit": "residents with a religious affiliation", "format": "pct", "scale": "linear", "higher_is": "neutral",
        "ramp": R_FAITH,
        "recipe": "Usual residents with any religious affiliation ÷ those who stated one (no religion counts as "
                  "stated, 'object to answering' does not): (100 − no religion % − object %) ÷ (100 − object %), "
                  "from the published percentages",
        "note": "Residents' self-reported affiliation (people may give several). " + FRR3}),
    "largest_religion": ("category", {
        "group": "faith", "name": "Top non-Christian faith", "icon": "l-faith-tradition", "emoji": "🕯️",
        "unit": "largest religious affiliation other than Christian", "format": "category",
        "scale": "linear", "higher_is": "neutral", "maori_data": True, "maori_caveat": MAORI_DATA,
        "recipe": "The religious affiliation other than Christian with the most usual residents, over Stats NZ's "
                  "published counts by religious affiliation (Judaism, Spiritualism and New Age, and other religions "
                  "grouped as 'other'), each area's counts taken in proportion to the people it puts in the hex; null "
                  "where no such affiliation is counted. 'Largest' can be a plurality of a small share",
        "note": "Christian is the largest affiliation in every area at this scale, so the map shows the next one: "
                "often a fraction of a percent of residents. Māori religions (Rātana, Ringatū …) are shown as Stats "
                "NZ classifies them. " + MAORI_DATA + " " + FRR3}),
}
LENS_ORDER = ["density", "age", "overseas_born", "maori_descent", "te_reo", "income", "rent", "deprivation",
              "homeownership", "degree", "internet", "no_vehicle", "active_travel", "wellbeing", "religion",
              "largest_religion", "quakes", "forest", "farmland", "developed", "indigenous_forest", "dairy_density",
              "sheep_density"]

LAND_LENSES = {
    "forest": (["forest"], {
        "name": "Forest", "icon": "l-forest", "emoji": "🌲", "ramp": R_FOREST,
        "recipe": "Share of the hex's land in forest: LCDB classes 54 (indigenous forest), 64 (forest – harvested), "
                  "68 (deciduous hardwoods), 69 (indigenous hardwoods) and 71 (exotic forest)"}),
    "farmland": (["crop", "pasture"], {
        "name": "Farmland", "icon": "l-farmland", "emoji": "🚜", "ramp": R_FARM,
        "recipe": "Share of the hex's land in cropping, horticulture or pasture: LCDB classes 30 (short-rotation "
                  "cropland), 33 (orchards, vineyards or other perennial crops), 40 (high producing exotic "
                  "grassland) and 41 (low producing grassland)"}),
    "developed": (["developed"], {
        "name": "Built-up", "icon": "l-developed", "emoji": "🏙️", "ramp": R_DEV, "scale": "sqrt",
        "recipe": "Share of the hex's land that is built-up: LCDB classes 1 (built-up area) and 5 (transport "
                  "infrastructure); urban parkland (2) is not counted"}),
    "indigenous_forest": (["indigenous"], {
        "name": "Native forest", "icon": "l-indigenous-forest", "emoji": "🌿", "ramp": R_NATIVE,
        "recipe": "Share of the hex's land in indigenous forest: LCDB classes 54 (indigenous forest) and 69 "
                  "(indigenous hardwoods); exotic plantation (71) is not counted"}),
}


def _unit_rule(unit: str) -> str:
    return (f"Census values are read at the {UNITS[unit][4]} level, Stats NZ's published values per area (2023 Census "
            "place summaries). Each land hex is sampled at 7 points (its centre and 6 points 60% of the way to its "
            "corners); an area's usual residents are spread over the hexes in proportion to how many of all its "
            "sample points fall in each hex, so everyone is counted once. An area that no sample point hits is added "
            "in full to the hex holding the centroid of its largest polygon part (or the nearest land hex). Shares "
            "are the people-weighted mean of the areas' published percentages; medians are never averaged: a hex "
            "shows the published median of its majority area (the area with a published median that puts the most "
            "people in the hex). Household shares (homeownership, internet, no car) are weighted by households: "
            "each area's published household count × the share of its people in the hex."
            + (" Values for 2023 Census SA3 areas are drawn on the SA3 2026 polygons (same codes and names; minor "
               "boundary edits; Inlets Southland District is 62500 in 2023 and 62501 in 2026, so its 3 residents have "
               "no published row on the map)." if unit == "SA3" else ""))


def _spread_text(kind: str, unit: str, household: bool = False) -> str:
    u = unit if unit != "TA" else "TA"
    if kind == "share" and household:
        return (f" Spread from {u}s: a hex mixing several areas shows their household-weighted mean (each area's "
                "published household count × the share of its people in the hex).")
    if kind == "share":
        return f" Spread from {u}s: a hex mixing several areas shows their people-weighted mean."
    if kind == "median":
        return (f" Spread from {u}s: a hex shows the published median of its majority {u} (the one with a published "
                "median that puts the most people in the hex), never an average of medians.")
    return f" Spread from {u}s in proportion to the people each puts in the hex."


def build() -> None:
    unit = lens_unit()
    samples_key, codes_key, level, bkey, unit_name = UNITS[unit]
    world = load_interim("_world")
    ps_payload = load_interim_payload("place_summaries")
    ps = ps_payload["data"]["levels"]
    bounds = load_interim("statsnz_boundaries")
    proj = MapProjection(**world["projection"])
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    hex_area = 1.5 * math.sqrt(3) * grid.radius ** 2
    codes = world[codes_key]
    rows = ps[level]
    metrics = [unit_metrics((rows.get(c) or {}).get("values")) for c in codes]
    rings_by_code = {a["code"]: a["rings"] for a in bounds[bkey]}
    centroids = [largest_part_centroid(proj, rings_by_code.get(c)) for c in codes]

    sp = spread(world, unit, metrics, centroids)
    parts, land = sp["parts"], sp["land"]
    land_cells = [i for i in range(grid.size) if owner[i] >= 0]

    # Density.
    density: list = [None] * grid.size
    people_total = 0.0
    for i in land_cells:
        ps_ = [p for _, p, _ in parts[i] if p is not None]
        if not ps_:
            continue
        people = sum(ps_)
        people_total += people
        d = people / (hex_area * max(land[i], 1) / 7)
        density[i] = _r(d, 0 if d >= 10 else 1)
    pub_total = sum(m["pop"] for m in metrics if m and m.get("pop"))
    print(f"    unit {unit}: {sp['n_units']} areas, {len(sp['unsampled'])} unsampled "
          f"({sp['unsampled_people']:,.0f} people placed by centroid), {len(sp['unplaced'])} not placed; "
          f"people on hexes {people_total:,.0f} of {pub_total:,.0f} published")

    lenses = [{
        "id": "density", "group": "people", "name": "Population", "icon": "l-people", "emoji": "👥",
        "unit": "people / km²", "format": "int", "scale": "log", "ramp": R_PEOPLE, "higher_is": "neutral",
        "source": "place_summaries", "unit_level": "unit",
        "description": "Usual residents per km² of land: the census usually resident population count (2023 Census, "
                       f"Stats NZ place summaries) of each {unit} spread over its hexes, ÷ the hex's land area (the "
                       "share of its 7 sample points inside an area × the hex area). Values under 10 keep one "
                       "decimal." + _spread_text("count", unit),
        "note": "Usual residents on census night (7 March 2023), counted where they usually live. Census counts are "
                "randomly rounded to base 3 (fixed random rounding), so densities are approximate (≈).",
        "values": density,
    }]

    for lid, (kind, meta) in CENSUS.items():
        meta = dict(meta)
        recipe, note, digits = meta.pop("recipe"), meta.pop("note"), meta.pop("digits", 3)
        household = meta.pop("household", False)
        values: list = [None] * grid.size
        for i in land_cells:
            if kind == "share":
                values[i] = _r(hex_share(parts[i], metrics, lid), 3)
            elif kind == "median":
                values[i] = _r(hex_majority(parts[i], metrics, lid), digits)
            elif kind == "decile":
                values[i] = median_decile(hex_counts(parts[i], metrics, "nzdep"))
            elif kind == "category":
                values[i] = largest_category(hex_counts(parts[i], metrics, "rel"))
        lens = {"id": lid, **meta, "source": "place_summaries", "unit_level": "unit",
                "description": recipe + "." + _spread_text(kind, unit, household), "note": note, "values": values}
        if kind == "category":
            cats = [{k: c[k] for k in ("id", "name", "color", "description")} for c in RELIGION_CATEGORIES]
            lens.update(categories=cats, ramp=[c["color"] for c in cats], domain=[0, len(cats) - 1])
        lenses.append(lens)

    lenses += wellbeing_lens(world, grid, owner)
    lenses += quakes_lens(grid, owner, proj)

    pct = world.get("pct")
    cover = world.get("cover") or [1] * grid.size
    if pct:
        for lid, (keys, meta) in LAND_LENSES.items():
            meta = dict(meta)
            recipe = meta.pop("recipe")
            scale = meta.pop("scale", "linear")
            values = [round(sum(pct[k][i] for k in keys) / 100, 2) if owner[i] >= 0 and cover[i] else None
                      for i in range(grid.size)]
            lenses.append({"id": lid, "group": "land", **meta, "unit": "share of land", "format": "pct",
                           "scale": scale, "higher_is": "neutral", "source": "lcdb", "unit_level": "hex",
                           "description": recipe + ", from LCDB v6.0 polygons sampled on a 0.5 km lattice over the "
                                                   "hex's land.", "note": LAND_NOTE, "values": values})
    lenses += farm_lenses(world, grid, owner, hex_area)

    order = {lid: n for n, lid in enumerate(LENS_ORDER)}
    lenses.sort(key=lambda l: order.get(l["id"], len(order)))
    for lens in lenses:
        if "domain" not in lens:
            lens["domain"] = percentile_domain(lens["values"], lens["scale"] == "log") or [0, 1]
            lens["description"] += DOMAIN_NOTE
    groups = [g for g in GROUPS if any(l["group"] == g["id"] for l in lenses)]
    nulls = ", ".join(f"{l['id']} {sum(1 for i in land_cells if l['values'][i] is None) / len(land_cells):.1%}"
                      for l in lenses)
    for lens in lenses:
        lens["values"] = land_values(lens["values"], owner)
    sparse = [l["id"] for l in lenses if l.get("unit_level") == "unit" and l["id"] != "density"]
    sparse_rule = {
        "min_density": SPARSE_MIN_DENSITY, "density_lens": "density", "lenses": sparse,
        "text": f"On the census lenses read per area ({', '.join(sparse)}), a hex with fewer than "
                f"{SPARSE_MIN_DENSITY:g} usual resident per km² (the Population lens) is drawn faded, mixed toward a "
                "dull olive-grey: there a few hundred people set the colour of a large, almost empty area (the Southern Alps, "
                "Fiordland, Te Urewera). Its value is unchanged and still shown on hover.",
    }
    write_web("lenses.json", {"vintage": "2023 Census", "unit": unit,
                              "unit_rule": _unit_rule(unit) + " " + sparse_rule["text"],
                              "sparse_rule": sparse_rule,
                              "values_rule": VALUES_RULE, "groups": groups, "lenses": lenses})
    print(f"    null share of land hexes: {nulls}")


# lenses.json stores values for land cells only (DATA_CONTRACTS lenses.json, M5): 87% of the grid is water, whose
# values are always null. The browser expands them once at load (web/js/world.js expandLensValues).
VALUES_RULE = ("values hold one entry per NZ land cell (world.json owner >= 0), in world.json cell order; every other "
               "cell has no value (null). Expand: walk the cells in order and give each land cell the next value.")


def land_values(values: list, owner: list[int]) -> list:
    """A per-cell value list → the land-cell list written to lenses.json (values off land are dropped; they are null)."""
    if len(values) != len(owner):
        raise ValueError(f"lens values have {len(values)} entries for {len(owner)} cells")
    off = [i for i, o in enumerate(owner) if o < 0 and values[i] is not None]
    if off:
        raise ValueError(f"lens values on {len(off)} cells that are not NZ land (first {off[:5]})")
    return [v for v, o in zip(values, owner) if o >= 0]


def expand_values(values: list, owner: list[int]) -> list:
    """The inverse of land_values: land-cell values → one entry per cell (None off land)."""
    land = [i for i, o in enumerate(owner) if o >= 0]
    if len(values) != len(land):
        raise ValueError(f"lens values have {len(values)} entries for {len(land)} land cells")
    out: list = [None] * len(owner)
    for i, v in zip(land, values):
        out[i] = v
    return out


def _optional(name: str):
    try:
        return load_interim_payload(name)
    except FileNotFoundError:
        print(f"    ! interim {name} missing: its lens is skipped (run: uv run --frozen python -m pipeline fetch "
              f"{name} && uv run --frozen python -m pipeline process {name})")
        return None


WELLBEING_KEY = "k10high"


def wellbeing_lens(world: dict, grid: HexGrid, owner: list[int]) -> list[dict]:
    payload = _optional("nzhs_regional")
    if not payload:
        return []
    d = payload["data"]
    latest = d["latest"]
    by_region = {}
    for code, rec in d["regions"].items():
        v = ((rec.get("values") or {}).get(WELLBEING_KEY) or {}).get(latest)
        by_region[code] = v[0] if isinstance(v, list) and v and v[0] is not None else None
    regions = world["regions"]
    values = [(_r(by_region.get(regions[owner[i]]), 3) if owner[i] >= 0 else None) for i in range(grid.size)]
    return [{
        "id": "wellbeing", "group": "life", "name": "Distress", "icon": "l-amenities", "emoji": "🫶",
        "unit": "adults with high or very high psychological distress", "format": "pct", "scale": "linear",
        "higher_is": "bad", "ramp": R_WELL, "source": "nzhs_regional", "unit_level": "RC",
        "vintage": f"NZ Health Survey {latest}",
        "description": f"Share of adults (15+) with high or very high psychological distress in the past four weeks "
                       f"(Kessler K10 score ≥ 12 of 40), age-standardised (WHO world population), NZ Health Survey "
                       f"pooled {latest}, by regional council. Every hex shows its region's estimate (Ministry of "
                       f"Health Regional Data Release). The Chatham Islands have no estimate (null).",
        "note": WELLBEING_NOTE, "values": values,
    }]


def quakes_lens(grid: HexGrid, owner: list[int], proj: MapProjection) -> list[dict]:
    payload = _optional("geonet_quakes")
    if not payload:
        return []
    ev = quake_events(payload["data"])
    values = quakes_per_hex(grid, owner, proj, ev)
    as_of = payload["data"].get("as_of")
    return [{
        "id": "quakes", "group": "hazards", "name": "Earthquakes", "icon": "l-disasters", "emoji": "🌋",
        "unit": f"M ≥ {QUAKE_MIN_MAG:g} earthquakes within {QUAKE_RADIUS_KM:g} km", "format": "int", "scale": "sqrt",
        "higher_is": "bad", "ramp": R_QUAKE, "source": "geonet_quakes", "unit_level": "hex",
        "vintage": payload.get("vintage"),
        "description": f"{QUAKE_RULE} to {as_of}, with an epicentre within {QUAKE_RADIUS_KM:g} km (great circle) of "
                       f"the hex centre, at any depth ({len(ev)} events). 0 means none (a real zero). Colours on a "
                       "square-root scale.",
        "note": QUAKES_NOTE, "values": values,
    }]


FARM = {
    "dairy_density": ("dairy", "Dairy cattle", "🐄", R_DAIRY, "total dairy cattle"),
    "sheep_density": ("sheep", "Sheep", "🐑", R_SHEEP, "total sheep"),
}


def farm_lenses(world: dict, grid: HexGrid, owner: list[int], hex_area: float) -> list[dict]:
    """APS 2022 head by TA, spread over the TA's hexes by pasture: head per km² of hex land."""
    payload = _optional("statsnz_aps")
    pct = world.get("pct")
    if not payload or not pct:
        return []
    aps = payload["data"]
    tas = world["tas"]
    ta_samples = world["ta_samples"]
    pasture = pct["pasture"]
    # Pasture km² of each TA over its sample points (each sample = 1/7 of the hex).
    ta_pasture = Counter()
    for i, s in enumerate(ta_samples):
        if owner[i] < 0 or not s:
            continue
        for k in s:
            if k >= 0:
                ta_pasture[k] += pasture[i] / 100 * hex_area / 7
    out = []
    for lid, (key, name, emoji, ramp, label) in FARM.items():
        head = [((aps["tas"].get(c) or {}).get("values") or {}).get(key) for c in tas]
        values: list = [None] * grid.size
        for i, s in enumerate(ta_samples):
            if owner[i] < 0 or not s:
                continue
            land = sum(1 for k in s if k >= 0)
            # Only the samples in TAs with a published value count, for the head and for the land they spread over;
            # a hex whose land is mostly in suppressed TAs is null.
            known = [k for k in s if k >= 0 and head[k] is not None]
            if not known or 2 * len(known) < land:
                continue
            tot = sum(head[k] * (pasture[i] / 100 * hex_area / 7) / ta_pasture[k] for k in known if ta_pasture[k])
            v = tot / (hex_area * len(known) / 7)
            values[i] = round(v, 1) if v < 100 else int(round(v))
        supp = [tas[k] for k in range(len(tas)) if head[k] is None]
        out.append({
            "id": lid, "group": "land", "name": name, "icon": f"l-{lid.replace('_', '-')}", "emoji": emoji,
            "unit": "≈ head per km² of land", "format": "float", "scale": "sqrt", "higher_is": "neutral",
            "ramp": ramp, "source": "statsnz_aps", "unit_level": "TA", "vintage": f"Agricultural Production "
            f"Statistics {aps['year']} (final)",
            "description": f"≈ {label.capitalize()} per km² of land at 30 June {aps['year']} (Stats NZ Agricultural "
                           "Production Statistics, by territorial authority), spread over each TA's hexes in "
                           "proportion to their pasture (LCDB 40 + 41: the TA total × the hex's share of the TA's "
                           "pasture ÷ the land of the hex's sample points in TAs with a value). Hexes without pasture "
                           "are 0 (≈); TAs whose value Stats NZ suppressed have no value, and a hex whose land is "
                           f"mostly in them is null ({len(supp)} TAs: {', '.join(supp) or 'none'}). Colours on a "
                           "square-root scale.",
            "note": APS_NOTE, "values": values,
        })
    return out


# ---------------------------------------------------------------- check


REQUIRED_LENSES = {
    "density": "place_summaries", "age": "place_summaries", "overseas_born": "place_summaries",
    "maori_descent": "place_summaries", "te_reo": "place_summaries", "income": "place_summaries",
    "rent": "place_summaries", "deprivation": "place_summaries", "homeownership": "place_summaries",
    "degree": "place_summaries", "internet": "place_summaries", "no_vehicle": "place_summaries",
    "active_travel": "place_summaries", "religion": "place_summaries", "largest_religion": "place_summaries",
    "forest": "lcdb", "farmland": "lcdb", "developed": "lcdb", "indigenous_forest": "lcdb",
}
OPTIONAL_LENSES = {"wellbeing": "nzhs_regional", "quakes": "geonet_quakes", "dairy_density": "statsnz_aps",
                   "sheep_density": "statsnz_aps"}
MAORI_LENSES = {"maori_descent", "te_reo", "largest_religion"}
NOT_IN_V1 = {"uninsured", "veterans", "commute", "foreign_born", "bachelors", "broadband", "poverty", "home",
             "faith", "faith_tradition", "amenities", "disasters"}


def check(web_dir) -> list[tuple[str, str]]:
    """The NZ lens set: ids and sources, notes, Māori data caveats, unit, and a short coverage summary
    (pipeline.check validates the general lens shape)."""
    import json
    from pathlib import Path

    path = Path(web_dir) / "lenses.json"
    if not path.exists():
        return [("NOTE", "lenses.json missing (pipeline.check reports it)")]
    doc = json.loads(path.read_text())
    lenses = [l for l in doc.get("lenses", []) if isinstance(l, dict)]
    if not lenses:
        return [("NOTE", "lenses.json has no lenses yet")]
    by_id = {l.get("id"): l for l in lenses}
    out = []
    if doc.get("unit") not in UNITS:
        out.append(("FAIL", f"lenses.json unit must be one of {sorted(UNITS)}, got {doc.get('unit')!r}"))
    if not isinstance(doc.get("unit_rule"), str) or not doc.get("unit_rule"):
        out.append(("FAIL", "lenses.json unit_rule (the spreading rule, in words) is required"))
    for lid, src in {**REQUIRED_LENSES, **OPTIONAL_LENSES}.items():
        lens = by_id.get(lid)
        if lens is None:
            out.append(("FAIL" if lid in REQUIRED_LENSES else "NOTE", f"lens {lid} not built (source {src})"))
        elif lens.get("source") != src:
            out.append(("FAIL", f"lens {lid}: source must be {src!r}, got {lens.get('source')!r}"))
    for lid in sorted(set(by_id) & NOT_IN_V1):
        out.append(("FAIL", f"lens {lid} is a US lens that is not in the NZ set"))
    for lens in lenses:
        lid = lens.get("id")
        if not isinstance(lens.get("note"), str) or not lens["note"].strip():
            out.append(("FAIL", f"lens {lid}: the legend caveat (note) is required"))
        if lens.get("unit_level") not in ("unit", "TA", "RC", "hex"):
            out.append(("FAIL", f"lens {lid}: unit_level must be unit, TA, RC or hex"))
        if lid in MAORI_LENSES and lens.get("maori_data") is not True:
            out.append(("FAIL", f"lens {lid}: Māori data lenses need maori_data: true"))
        if lens.get("maori_data"):
            cav = lens.get("maori_caveat")
            if not isinstance(cav, str) or "Te Kāhui Raraunga" not in cav or cav not in (lens.get("note") or ""):
                out.append(("FAIL", f"lens {lid}: a maori_data lens needs maori_caveat (the Māori data caveat naming "
                                    "Te Kāhui Raraunga), contained in its note"))
        elif "maori_caveat" in lens:
            out.append(("FAIL", f"lens {lid}: maori_caveat is only for maori_data lenses"))
        ramp = lens.get("ramp") or []
        if ramp and lens.get("format") != "category" and lstar(str(ramp[0])) < RAMP_MIN_LSTAR - 0.05:
            out.append(("FAIL", f"lens {lid}: ramp floor {ramp[0]} has L* {lstar(str(ramp[0])):.1f} < "
                                f"{RAMP_MIN_LSTAR:g} (unreadable on the navy basemap)"))
        if lens.get("format") == "pct" and lens.get("unit_level") == "unit" and "rounded" not in (lens.get("note") or ""):
            out.append(("FAIL", f"lens {lid}: a census share's note must mention random rounding"))
    dep = by_id.get("deprivation")
    if dep:
        vals = [v for v in dep.get("values") or [] if v is not None]
        if any(not (isinstance(v, int) and 1 <= v <= 10) for v in vals) or dep.get("domain") != [1, 10]:
            out.append(("FAIL", "lens deprivation: values must be integer deciles 1..10 and domain [1, 10]"))
        if "area" not in (dep.get("note") or "") or "ordinal" not in (dep.get("note") or ""):
            out.append(("FAIL", "lens deprivation: the note must say the index is ordinal and area-level"))
    m_ramps = [tuple(by_id[i].get("ramp") or ()) for i in ("maori_descent", "te_reo") if i in by_id]
    if len(m_ramps) == 2 and m_ramps[0] == m_ramps[1]:
        out.append(("FAIL", "lenses maori_descent and te_reo must have different ramps (DATA_CONTRACTS Global rules)"))
    rel = by_id.get("largest_religion")
    if rel:
        ids = [c.get("id") for c in rel.get("categories") or []]
        if ids != [c["id"] for c in RELIGION_CATEGORIES]:
            out.append(("FAIL", f"lens largest_religion: categories must be {[c['id'] for c in RELIGION_CATEGORIES]}"))
        if len({v for v in rel.get("values") or [] if v is not None}) < 2:
            out.append(("WARN", "lens largest_religion: one category on every hex (the lens carries no information)"))
    q = by_id.get("quakes")
    if q and any(v is not None and not (isinstance(v, int) and v >= 0) for v in q.get("values") or []):
        out.append(("FAIL", "lens quakes: values must be non-negative integers (0 = none) or null"))
    if not any(lv == "FAIL" for lv, _ in out):
        n_land = sum(1 for v in by_id["density"]["values"] if v is not None) if "density" in by_id else 0
        out.append(("PASS", f"{len(lenses)} NZ lenses at unit {doc.get('unit')} ({n_land} populated hexes); every "
                            "lens has a note and source; Māori data lenses carry the Te Kāhui Raraunga caveat"))
    if rel:
        counts = Counter(v for v in rel.get("values") or [] if v is not None)
        cats = rel.get("categories") or []
        mix = ", ".join(f"{cats[i]['id']} {c}" for i, c in counts.most_common() if i < len(cats))
        out.append(("NOTE", f"lens largest_religion: {mix}"))
    return out
