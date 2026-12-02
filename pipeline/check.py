"""Validate web/data/*.json against docs/DATA_CONTRACTS.md (v3) and report data quality.

    uv run python -m pipeline check

Part 1 checks each file's shape: required keys, types, per-cell array lengths
and value ranges, cross references (lens sources, resource types, region order),
and the GDP apportionment sum check (DECISIONS D7: for every region and industry the
FUA parts plus the rest equal Stats NZ's published regional value).
Part 2 is a data-quality report: population conservation of the density lens,
cities on water or sharing a cell, footprints, null yields, growth coverage, rivers
outside the map, TA/lens-unit sample coverage and per-lens null shares.

Every line is PASS, WARN or FAIL (NOTE for information). The exit code is 1 if
anything FAILed. WARN thresholds are the constants below.

Part 3 runs builder-level checks: any module in pipeline/build/ may define

    def check(web_dir: Path) -> list[tuple[str, str]]   # [(level, message)], level in PASS/NOTE/WARN/FAIL

to validate the files it PRODUCES, so a new builder never has to edit this file. It is discovered
automatically (see run_builder_checks); a missing output should be reported as a NOTE (or WARN), not a FAIL,
unless the file is required. A check that raises is reported as a FAIL with the error.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from .core.paths import INTERIM, WEB_DATA

# Density lens total vs the census usually resident total. Tight because lenses.py uses the same
# land-share formula, so this mainly catches dropped or double-counted people.
CONSERVATION_TOLERANCE = 0.005
LENS_NULL_WARN = 0.05  # share of NZ land cells with a null lens value

# M3 made cities, regions and nation required. lenses.json (M4) is checked here and by pipeline/build/lenses.py check();
# tas.json (M4) by pipeline/build/tas.py check(); resources.json is a placeholder until M5. A missing optional file is
# a NOTE.
REQUIRED = ["world.json", "cities.json", "regions.json", "nation.json"]
OPTIONAL = ["lenses.json", "sources.json", "resources.json"]

WATER_IDS = range(0, 4)
RELIEF_IDS = range(0, 4)
COVER_KEYS = [
    "none", "forest_deciduous", "forest_evergreen", "forest_mixed", "scrub", "grassland",
    "pasture", "cropland", "wetland", "urban", "barren", "ice",
]
PCT_KEYS = ["forest", "crop", "pasture", "grass", "shrub", "wetland", "developed", "indigenous"]
PCT_SUBSETS = {"indigenous": "forest"}  # a subset share (not added into the 100%) and its parent
PROJECTION_KEYS = ["kind", "lat1", "lat2", "lat0", "lon0", "R", "min_x", "max_y", "margin", "insets"]
REGION_CODE = re.compile(r"^\d{2}$")
REGION_ABBR = re.compile(r"^[A-Z]{3}$")
TA_CODE = re.compile(r"^(?!999)\d{3}$")
CHATHAMS_CODE = "99"
INSET_REGION = {"chathams": "CIT"}  # inset id → the region abbr it holds
INSET_BUFFER_HEXES = 3
YIELD_KEYS = ["food", "production", "gold", "science", "culture"]
LENS_FORMATS = {"int", "nzd", "pct", "float", "years", "category"}
LENS_UNITS = {"TA": "ta_samples", "SA3": "unit_samples", "SA2": "sa2_samples"}  # lenses.json unit → _world samples
LENS_UNIT_LEVELS = {"unit", "TA", "RC", "hex"}
MAORI_CAVEAT = "Te Kāhui Raraunga"  # a maori_data lens's note must name it (DATA_CONTRACTS Global rules)
NO_ZERO_FORMATS = {"nzd", "years"}  # a median income, rent or age of exactly 0 is a stand-in for "suppressed"
LENS_SCALES = {"log", "linear", "sqrt"}
# DATA_CONTRACTS Global rules (Māori data): never stored, mapped or drawn. Matched against source ids, sources.json
# titles and used_for entries, and every feat_type / Wikidata class field of the interims and web data files.
FORBIDDEN_GEOGRAPHY = re.compile(
    r"\brohe\b|\bmarae\b|w[āa]hi\s+tapu|w[āa]hi\s+t[ūu]puna|\bt[ūu]puna\b|\burup[āa]\b|treaty\s+settlement"
    r"|iwi\s+affiliation|iwi\s+boundar|iwi\s+rohe|\bIMPB\b|iwi\s+m[āa]ori\s+partnership", re.I)
FORBIDDEN_KEYS = {"feat_type", "wikidata_class", "wikidata_classes", "instance_of", "p31"}
FORBIDDEN_SCAN_MAX_BYTES = 12_000_000  # interims larger than this are numeric grids (etopo, place summaries, …)
HIGHER_IS = {"good", "bad", "neutral"}
RESOURCE_CATEGORIES = {"energy", "mineral", "agri"}
COLOR = re.compile(r"^#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?([0-9a-fA-F]{2})?$")
ECON_NUMBERS = ["population", "employed", "median_income", "median_rent", "home_value", "unemployment", "rent_burden", "gdp"]
# The economic shape shared by a city, a region and nation.json "nation".
ECON_KEYS = ["population", "employed", "yields", "jobs", "median_income", "median_rent", "median_basis", "home_value",
             "unemployment", "rent_burden", "gdp", "gdp_year", "gdp_by_industry", "growth", "growth_years"]
GROWTH_MAX = 0.40  # the pipeline nulls |growth| above this (pipeline/build/growth.py MAX_GROWTH, DECISIONS D8)
CITY_RANK_BASE = ["population", "gdp", "gdp_per_capita", "growth"]
CITY_KEYS = ["id", "name", "full", "regions", "fua_class", "fua_class_name", "capital", "x", "y", "cell",
             "population_note", "gdp_estimated", "gdp_basis", "growth_note", "tas", "footprint", "pop_series", "ranks",
             "peers"]
FUA_ID = re.compile(r"^\d{4}$")
FUA_CLASSES = {"metropolitan", "large_regional", "medium_regional", "small_regional"}
CAPITAL_FUA = "1004"  # Wellington, the only capital
REGION_KEYS = ["code", "abbr", "name", "full", "ranked", "ranks", "label", "land", "energy", "gdp_parts", "pop_series",
               "growth_note"]
CURRENCY = "NZD"
GDP_TOLERANCE_NZD = 500_000  # the D7 sum check: Σ FUA parts + rest vs the published regional value
PEERS = 5
NOT_ADDITIVE = {"oil", "gas"}  # resource types whose item values are field areas (summary value is null)


# ---------------------------------------------------------------- reporting


class Report:
    """Collects PASS/WARN/FAIL/NOTE lines and prints them as they come."""

    def __init__(self, quiet: bool = False):
        self.lines: list[tuple[str, str]] = []
        self.quiet = quiet

    def _add(self, level: str, msg: str) -> None:
        self.lines.append((level, msg))
        if not self.quiet:
            print(f"  {level:4}  {msg}")

    def ok(self, msg):
        self._add("PASS", msg)

    def warn(self, msg):
        self._add("WARN", msg)

    def fail(self, msg):
        self._add("FAIL", msg)

    def note(self, msg):
        self._add("NOTE", msg)

    def section(self, title):
        if not self.quiet:
            print(f"\n[{title}]")

    def count(self, level: str) -> int:
        return sum(1 for lv, _ in self.lines if lv == level)

    @property
    def failed(self) -> bool:
        return self.count("FAIL") > 0


def is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _sample(items, n=5) -> str:
    items = list(items)
    more = f" … (+{len(items) - n})" if len(items) > n else ""
    return ", ".join(str(x) for x in items[:n]) + more


def need_keys(r: Report, what: str, obj, keys) -> bool:
    """FAIL (once per object kind) if `obj` is not a dict or lacks keys. Returns True if all present."""
    if not isinstance(obj, dict):
        r.fail(f"{what}: expected an object, got {type(obj).__name__}")
        return False
    missing = [k for k in keys if k not in obj]
    if missing:
        r.fail(f"{what}: missing {', '.join(missing)}")
        return False
    return True


def check_cells(r: Report, name: str, arr, n: int, lo=None, hi=None, *, kind="int") -> bool:
    """A per-cell array: length n, every value an int (or number) within [lo, hi]."""
    if not isinstance(arr, list) or len(arr) != n:
        got = len(arr) if isinstance(arr, list) else type(arr).__name__
        r.fail(f"{name}: expected {n} values, got {got}")
        return False
    test = is_int if kind == "int" else is_num
    bad = [i for i, v in enumerate(arr) if not test(v) or (lo is not None and v < lo) or (hi is not None and v > hi)]
    if bad:
        r.fail(f"{name}: {len(bad)} values not {kind} in [{lo}, {hi}] (cells {_sample(bad)}; e.g. {arr[bad[0]]!r})")
        return False
    return True


# ---------------------------------------------------------------- validators


def _projection(r: Report, w: dict):
    """Validate world.json `projection` (required in v3) and return a MapProjection, or None."""
    p = w.get("projection")
    if p is None:
        r.fail("world.json projection: missing (required in v3; the browser has no built-in copy)")
        return None
    if not need_keys(r, "world.json projection", p, PROJECTION_KEYS):
        return None
    if p["kind"] != "albers" or not all(is_num(p[k]) for k in PROJECTION_KEYS if k not in ("kind", "insets")):
        r.fail(f"world.json projection: kind must be 'albers' and the parameters numbers, got {_sample(p.items(), 10)}")
        return None
    insets = p["insets"]
    if not isinstance(insets, list):
        r.fail("world.json projection.insets: must be a list")
        return None
    fixed = []
    for ins in insets:
        what = f"world.json projection.insets[{ins.get('id') if isinstance(ins, dict) else '?'}]"
        if not need_keys(r, what, ins, ["id", "dx", "dy", "frame", "geo"]):
            return None
        geo, frame = ins["geo"], ins["frame"]
        if not (isinstance(frame, list) and len(frame) == 4 and all(is_num(v) for v in frame) and frame[0] < frame[2] and frame[1] < frame[3]):
            r.fail(f"{what}: frame must be [x0, y0, x1, y1] with x0 < x1, y0 < y1, got {frame!r}")
            return None
        if not (isinstance(geo, list) and len(geo) == 4 and all(is_num(v) for v in geo) and geo[1] < geo[3]):
            r.fail(f"{what}: geo must be [lon_min, lat_min, lon_max, lat_max], got {geo!r}")
            return None
        fixed.append({**ins, "lon_min": geo[0], "lat_min": geo[1], "lon_max": geo[2], "lat_max": geo[3]})
    try:
        from .core.geo import MapProjection

        proj = MapProjection(**{**p, "insets": fixed})
    except Exception as exc:  # a bad dict must not take the report down
        r.fail(f"world.json projection: MapProjection rejects it ({type(exc).__name__}: {exc})")
        return None
    W, H = w.get("width"), w.get("height")
    probes = [((f[0] + f[2]) / 2, (f[1] + f[3]) / 2) for f in (i["frame"] for i in fixed)]
    if is_num(W) and is_num(H):
        probes.append(next(((x, y) for x, y in ((W / 2, H / 2), (W / 3, H / 3), (W / 4, H / 2)) if proj.inset_for_xy(x, y) is None), (W / 2, H / 2)))
    worst = 0.0
    for x, y in probes:
        x2, y2 = proj(*proj.inverse(x, y))
        worst = max(worst, math.hypot(x2 - x, y2 - y))
    if worst > 0.001:
        r.fail(f"world.json projection: map → lon/lat → map round trip is off by {worst * 1000:.1f} m (> 1 m)")
        return None
    r.ok(f"world.json projection: albers ({p['lat1']}, {p['lat2']}, {p['lat0']}, {p['lon0']}), {len(fixed)} inset(s), "
         f"round trip within 1 m inside and outside the insets")
    return proj


def _check_insets(r: Report, w: dict, proj, grid, owner, water, regions) -> None:
    """Inset rules (DATA_CONTRACTS "Chatham Islands inset"): the inset's land (and only it) lies inside the frame, and
    INSET_BUFFER_HEXES hexes of open ocean separate the frame from any other land or coast."""
    from .core.hexgrid import HexGrid

    g = HexGrid(**grid)
    w_hex = math.sqrt(3) * g.radius
    centres = [g.center(*g.col_row(i)) for i in range(g.size)]
    for ins in proj.insets:
        fails_before = r.count("FAIL")
        x0, y0, x1, y1 = ins["frame"]
        inside = [x0 <= x <= x1 and y0 <= y <= y1 for x, y in centres]
        if not (0 <= x0 and x1 <= (w.get("width") or math.inf) and 0 <= y0 and y1 <= (w.get("height") or math.inf)):
            r.fail(f"inset {ins['id']}: frame {ins['frame']} is not inside the map")
        held = {owner[i] for i in range(g.size) if inside[i] and owner[i] >= 0}
        cit = [k for k, reg in enumerate(regions) if reg.get("abbr") == INSET_REGION.get(ins["id"])]
        expect = set(cit) if cit else held
        if held - expect or len(held) > 1:
            r.fail(f"inset {ins['id']}: land cells inside the frame belong to {sorted(held)}, expected only {sorted(expect)}")
        outside = [i for i in range(g.size) if not inside[i] and owner[i] in expect]
        if outside:
            r.fail(f"inset {ins['id']}: {len(outside)} cells of the inset's region lie outside its frame (cells {_sample(outside)})")
        if not held:
            r.fail(f"inset {ins['id']}: no land cell inside the frame")
        if water is not None:
            reach = INSET_BUFFER_HEXES * w_hex
            near = [i for i, (x, y) in enumerate(centres) if not inside[i]
                    and math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1)) <= reach and water[i] != 1]
            if near:
                r.fail(f"inset {ins['id']}: {len(near)} land/coast/lake cells within {INSET_BUFFER_HEXES} hexes of the frame "
                       f"(need open ocean; cells {_sample(near)})")
        if r.count("FAIL") == fails_before:
            r.ok(f"inset {ins['id']}: {sum(1 for i in range(g.size) if inside[i] and owner[i] >= 0)} land cells, all inside the "
                 f"frame and all {', '.join(regions[k].get('abbr', '?') for k in sorted(held))}; ≥ {INSET_BUFFER_HEXES} hexes of "
                 f"open ocean around it")


def check_world(r: Report, w) -> dict | None:
    """Validate world.json (v3). Returns a small context (n, owner, regions, tas, …) for the other checks, or None."""
    if not isinstance(w, dict):
        r.fail("world.json: not an object")
        return None
    fails_before = r.count("FAIL")
    if w.get("version") != 3:
        r.fail(f"world.json: version is {w.get('version')!r}, expected 3 (still the v2 US world?)")
    if not need_keys(r, "world.json grid", w.get("grid"), ["radius", "cols", "rows"]):
        return None
    g = w["grid"]
    if not (is_num(g["radius"]) and g["radius"] > 0 and is_int(g["cols"]) and is_int(g["rows"]) and g["cols"] > 0 and g["rows"] > 0):
        r.fail(f"world.json grid: bad values {g}")
        return None
    n = g["cols"] * g["rows"]
    need_keys(r, "world.json", w, ["width", "height", "margin", "projection", "owner", "ta", "elev", "water", "relief",
                                   "cover", "pct", "tables", "regions", "tas", "rivers"])
    for k in ("width", "height", "margin"):
        if k in w and not is_num(w[k]):
            r.fail(f"world.json {k}: not a number ({w[k]!r})")

    regions, tas = w.get("regions") or [], w.get("tas") or []
    bad = [x for x in regions if not isinstance(x, dict) or not {"code", "abbr", "name", "full", "ranked"} <= x.keys()
           or not REGION_CODE.match(str(x["code"])) or not REGION_ABBR.match(str(x["abbr"]))
           or not isinstance(x["ranked"], bool) or not isinstance(x["name"], str) or not x["name"]]
    if bad:
        r.fail(f"world.json regions: {len(bad)} entries need code (2 digits), abbr (3 capitals), name, full, ranked (bool): {_sample(bad, 2)}")
    for key in ("code", "abbr"):
        dup = [v for v, k in Counter(x.get(key) for x in regions if isinstance(x, dict)).items() if k > 1]
        if dup:
            r.fail(f"world.json regions: duplicate {key} {dup}")
    chat = [k for k, x in enumerate(regions) if isinstance(x, dict) and x.get("code") == CHATHAMS_CODE]
    if chat and (chat[0] != len(regions) - 1 or regions[chat[0]].get("ranked") is not False or regions[chat[0]].get("abbr") != "CIT"):
        r.fail("world.json regions: the Chatham Islands entry (99, CIT) must be last and ranked: false")
    unranked = [x.get("abbr") for x in regions if isinstance(x, dict) and x.get("ranked") is False and x.get("code") != CHATHAMS_CODE]
    if unranked:
        r.fail(f"world.json regions: only the Chatham Islands may be unranked, got {unranked}")
    if not all(isinstance(t, dict) and {"code", "name"} <= t.keys() and TA_CODE.match(str(t["code"])) for t in tas):
        r.fail("world.json tas: every entry needs code (3 digits, not 999) and name")

    ok = True
    owner = w.get("owner")
    ok &= check_cells(r, "world.json owner", owner, n, -2, len(regions) - 1)
    ok &= check_cells(r, "world.json ta", w.get("ta"), n, -1, len(tas) - 1)
    ok &= check_cells(r, "world.json elev", w.get("elev"), n)
    if "elev_max" in w:
        ok &= check_cells(r, "world.json elev_max", w["elev_max"], n, 0, 9000)
    water = w.get("water")
    if "water" in w:
        ok &= check_cells(r, "world.json water", water, n, 0, 3)
    if "relief" in w:
        ok &= check_cells(r, "world.json relief", w["relief"], n, 0, 3)
    if "cover" in w:
        ok &= check_cells(r, "world.json cover", w["cover"], n, 0, len(COVER_KEYS) - 1)
    owner_ok = isinstance(owner, list) and len(owner) == n and all(is_int(v) for v in owner)
    water_ok = isinstance(water, list) and len(water) == n and all(is_int(v) for v in water)

    if owner_ok:
        foreign = [i for i, o in enumerate(owner) if o == -2]
        if foreign:
            r.fail(f"world.json owner: {len(foreign)} cells are -2 (foreign land); nzciv has none (cells {_sample(foreign)})")
        counts = Counter(o for o in owner if o >= 0)
        empty = [x.get("abbr") for k, x in enumerate(regions) if isinstance(x, dict) and not counts[k]]
        if empty:
            r.fail(f"world.json regions without a hex: {empty}")
        elif regions and not foreign:
            k_min = min(range(len(regions)), key=lambda k: counts[k])
            r.ok(f"world.json owner: {sum(counts.values())} land cells, no -2; every region has a hex "
                 f"(fewest: {regions[k_min].get('abbr')} {counts[k_min]})")
        ta = w.get("ta")
        if isinstance(ta, list) and len(ta) == n:
            stray = [i for i in range(n) if owner[i] < 0 and is_int(ta[i]) and ta[i] >= 0]
            if stray:
                r.fail(f"world.json ta: {len(stray)} water cells have a TA (cells {_sample(stray)})")
            no_ta = sum(1 for i in range(n) if owner[i] >= 0 and ta[i] == -1)
            if no_ta:
                r.note(f"world.json ta: {no_ta} land cells have no TA (-1)")
            # Owner is a 7-sample majority and TA a centre rule, so a cell's TA can sit in another region. Count the
            # cells whose owner differs from their TA's most common owner, so a regression shows.
            by_ta: dict = {}
            for o, t in zip(owner, ta):
                if o >= 0 and is_int(t) and t >= 0:
                    by_ta.setdefault(t, Counter())[o] += 1
            off = sum(sum(c.values()) - c.most_common(1)[0][1] for c in by_ta.values())
            r.note(f"world.json ta: {off} land cells lie outside their TA's main region (owner ≠ the TA's most common owner)")
            ta_list = w.get("tas")
            if isinstance(ta_list, list):
                missing = [x.get("code") for k, x in enumerate(ta_list) if isinstance(x, dict) and k not in by_ta]
                if missing:
                    r.note(f"world.json ta: TAs with no land cell: {missing}")

    if owner_ok and water_ok:
        wet_land = sum(1 for o, wt in zip(owner, water) if o != -1 and wt != 0)
        dry_water = sum(1 for o, wt in zip(owner, water) if o == -1 and wt == 0)
        if wet_land or dry_water:
            r.warn(f"world.json: owner/water disagree on {wet_land} land cells with water>0 and {dry_water} water cells with water=0")
        if isinstance(w.get("relief"), list) and len(w["relief"]) == n:
            bad = sum(1 for wt, rl in zip(water, w["relief"]) if is_int(wt) and wt != 0 and rl != 0)
            if bad:
                r.fail(f"world.json relief: {bad} water cells have relief != 0")
        elev = w.get("elev")
        if isinstance(elev, list) and len(elev) == n:
            high = [i for i, (wt, e) in enumerate(zip(water, elev)) if is_int(wt) and wt != 0 and is_num(e) and e > 0]
            if high:
                r.fail(f"world.json elev: {len(high)} water cells have elev > 0 (water elev is mean depth, <= 0; cells {_sample(high)})")

    pct = w.get("pct")
    if "pct" in w:
        if need_keys(r, "world.json pct", pct, PCT_KEYS):
            for k in PCT_KEYS:
                ok &= check_cells(r, f"world.json pct.{k}", pct[k], n, 0, 100)
            if owner_ok and all(isinstance(pct[k], list) and len(pct[k]) == n and all(is_num(v) for v in pct[k]) for k in PCT_KEYS):
                additive = [k for k in PCT_KEYS if k not in PCT_SUBSETS]
                over = [i for i in range(n) if sum(pct[k][i] for k in additive) > 100 + len(additive)]
                outside = [i for i in range(n) if owner[i] < 0 and any(pct[k][i] for k in PCT_KEYS)]
                subset = [i for i in range(n) for k, sup in PCT_SUBSETS.items() if pct[k][i] > pct[sup][i] + 1]
                if over:
                    r.fail(f"world.json pct: {len(over)} cells sum above 100% (cells {_sample(over)})")
                if outside:
                    r.fail(f"world.json pct: {len(outside)} non-land cells have non-zero land-cover shares (must be 0)")
                if subset:
                    r.fail(f"world.json pct: {len(subset)} cells have a subset share above its parent ({PCT_SUBSETS}; cells {_sample(subset)})")

    tables = w.get("tables")
    if "tables" in w and need_keys(r, "world.json tables", tables, ["water", "relief", "cover"]):
        for t, ids in (("water", WATER_IDS), ("relief", RELIEF_IDS)):
            got = sorted(e.get("id") for e in tables[t] if isinstance(e, dict))
            if got != list(ids) or not all("name" in e for e in tables[t]):
                r.fail(f"world.json tables.{t}: expected ids {list(ids)} with names, got {got}")
        bad = [e for e in tables["cover"] if not isinstance(e, dict) or not is_int(e.get("id")) or not 0 <= e["id"] < len(COVER_KEYS)
               or e.get("key") != COVER_KEYS[e["id"]] or "name" not in e or (e["id"] and not COLOR.match(str(e.get("color", ""))))
               or (e["id"] and not (isinstance(e.get("lcdb"), list) and all(is_int(c) for c in e["lcdb"])))]
        if bad:
            r.fail(f"world.json tables.cover: {len(bad)} entries don't match the fixed cover ids/keys or lack name/color/lcdb: {_sample(bad, 2)}")

    rivers = w.get("rivers") or []
    bad = [i for i, rv in enumerate(rivers) if not isinstance(rv, dict) or not {"name", "rank", "pts"} <= rv.keys()
           or not is_int(rv["rank"]) or not isinstance(rv["pts"], list) or len(rv["pts"]) < 4 or len(rv["pts"]) % 2 or not all(is_num(v) for v in rv["pts"])]
    if bad:
        r.fail(f"world.json rivers: {len(bad)} malformed (need name, int rank, pts=[x0,y0,x1,y1,…])")

    proj = _projection(r, w)
    if proj is not None and owner_ok and all(-2 <= o < len(regions) for o in owner) and all(isinstance(x, dict) for x in regions):
        _check_insets(r, w, proj, g, owner, water if water_ok else None, regions)

    if ok and r.count("FAIL") == fails_before:
        land = sum(1 for o in owner if o >= 0) if owner_ok else "?"
        r.ok(f"world.json: {g['cols']}×{g['rows']} grid (R {g['radius']:g} km), {land} land cells, {len(regions)} regions, "
             f"{len(tas)} TAs, {len(rivers)} rivers")
    return {
        "n": n, "grid": g, "owner": owner if owner_ok else None, "regions": regions, "tas": tas,
        "width": w.get("width"), "height": w.get("height"), "rivers": rivers,
        "water": water if isinstance(water, list) and len(water) == n else None,
    }


def _check_econ(r: Report, what: str, obj: dict, yield_keys) -> None:
    """The economic fields shared by cities, regions and the nation."""
    bad = [k for k in ECON_NUMBERS if k in obj and obj[k] is not None and not is_num(obj[k])]
    if bad:
        r.fail(f"{what}: non-numeric {', '.join(bad)}")
    y = obj.get("yields")
    if not isinstance(y, dict) or set(y) != set(yield_keys) or not all(v is None or is_num(v) for v in y.values()):
        r.fail(f"{what}: yields must have exactly {list(yield_keys)} with number|null values, got {y!r}"[:240])
    if not isinstance(obj.get("jobs"), dict) or not all(v is None or is_num(v) for v in obj["jobs"].values()):
        r.fail(f"{what}: jobs must be {{industry: number|null}}")
    for k in ("unemployment", "rent_burden"):
        v = obj.get(k)
        if is_num(v) and not 0 <= v <= 1:
            r.fail(f"{what}: {k}={v} is not a 0..1 fraction")
    g, gy = obj.get("growth"), obj.get("growth_years")
    if g is not None and not (is_num(g) and abs(g) <= GROWTH_MAX):
        r.fail(f"{what}: growth={g!r} must be null or a fraction within ±{GROWTH_MAX:.0%}")
    if gy is not None and not (isinstance(gy, list) and len(gy) == 2 and all(is_int(v) for v in gy) and gy[0] < gy[1]):
        r.fail(f"{what}: growth_years must be null or [earlier, later] ints, got {gy!r}")
    elif g is not None and gy is None:
        r.fail(f"{what}: growth without growth_years")


def check_growth(r: Report, docs: dict) -> None:
    """Growth invariants across files (DATA_CONTRACTS "Growth"): one growth window everywhere, ending at
    nation.json's year, and every ranked region and the nation have a rate whenever the window is set."""
    nat = docs.get("nation.json") if isinstance(docs.get("nation.json"), dict) else None
    nation = nat.get("nation") if nat and isinstance(nat.get("nation"), dict) else None
    regions = [s for s in docs.get("regions.json") or [] if isinstance(s, dict)]
    cities = [c for c in docs.get("cities.json") or [] if isinstance(c, dict)]
    fixed = [("nation.json nation", nation)] if nation else []  # published census counts: always a rate
    fixed += [(f"regions.json {s.get('abbr') or s.get('code')}", s) for s in regions if s.get("ranked") is not False]
    rows = fixed + [(f"regions.json {s.get('abbr')}", s) for s in regions if s.get("ranked") is False]
    rows += [(f"cities.json {c.get('id')}", c) for c in cities]
    windows = {tuple(o["growth_years"]) for _, o in rows if isinstance(o.get("growth_years"), list)}
    bad = 0
    if len(windows) > 1:
        r.fail(f"growth_years differ between rows: {sorted(windows)}")
        bad += 1
    if nat and nat.get("growth_years") is not None and windows and {tuple(nat["growth_years"])} != windows:
        r.fail(f"nation.json growth_years {nat['growth_years']} differ from the rows' {sorted(windows)}")
        bad += 1
    year = nat.get("year") if nat else None
    for w in windows:
        if is_int(year) and len(w) == 2 and w[1] != year:
            r.fail(f"growth_years end in {w[1]} but nation.json year is {year} (growth must end at the year shown)")
            bad += 1
    for what, o in fixed:
        if o.get("growth_years") is not None and o.get("growth") is None:
            r.fail(f"{what}: growth is null although growth_years is set (ranked regions and the nation always have one)")
            bad += 1
    for what, o in rows:
        if o.get("growth") is None and o.get("growth_years") is not None and "growth_note" in o and not o.get("growth_note"):
            r.fail(f"{what}: growth is null without a growth_note saying why")
            bad += 1
    if not bad and windows:
        (w,) = windows
        r.ok(f"growth: one window {w[0]}→{w[1]} ending at nation.json year; every ranked region and the nation have a rate")


def check_cities(r: Report, cities, ctx: dict | None, yield_keys=YIELD_KEYS) -> None:
    if not isinstance(cities, list) or not cities:
        r.fail("cities.json: expected a non-empty list")
        return
    keys = CITY_KEYS + ECON_KEYS
    fails_before = r.count("FAIL")
    missing = Counter(k for c in cities for k in keys if not isinstance(c, dict) or k not in c)
    if missing:
        r.fail(f"cities.json: missing keys {dict(missing)} (counts of cities)")
    ids = Counter(c.get("id") for c in cities)
    dup = [i for i, k in ids.items() if k > 1]
    if dup:
        r.fail(f"cities.json: duplicate ids {_sample(dup)}")
    bad_id = [c.get("id") for c in cities if not (isinstance(c.get("id"), str) and FUA_ID.match(c["id"]))]
    if bad_id:
        r.fail(f"cities.json: ids must be 4-digit FUA 2026 codes (strings): {_sample(bad_id)}")
    pops = [c.get("population") for c in cities]
    if any(not is_num(p) or p <= 0 for p in pops):
        r.fail("cities.json: every city needs a positive population")
    elif pops != sorted(pops, reverse=True):
        r.fail("cities.json: not sorted by population, descending")
    capitals = [(c.get("id"), c.get("name")) for c in cities if c.get("capital") is True]
    if capitals != [(CAPITAL_FUA, "Wellington")]:
        r.fail(f"cities.json: Wellington ({CAPITAL_FUA}) must be the only capital, found {capitals}")
    n = ctx["n"] if ctx else None
    abbrs = {s.get("abbr") for s in ctx["regions"] if isinstance(s, dict)} if ctx and ctx["regions"] else None
    ta_codes = {t.get("code") for t in ctx["tas"] if isinstance(t, dict)} if ctx and ctx["tas"] else None
    for c in cities:
        what = f"cities.json {c.get('id')} {c.get('name')}"
        if not (is_num(c.get("x")) and is_num(c.get("y"))):
            r.fail(f"{what}: x/y must be numbers")
        if not is_int(c.get("cell")) or (n is not None and not 0 <= c["cell"] < n):
            r.fail(f"{what}: cell {c.get('cell')!r} out of range")
        if not isinstance(c.get("regions"), list) or not c.get("regions"):
            r.fail(f"{what}: regions must be a non-empty list")
        elif abbrs is not None and not set(c["regions"]) <= abbrs:
            r.fail(f"{what}: regions {sorted(set(map(str, c['regions'])) - abbrs)} are not world.json region abbrs")
        if c.get("fua_class") not in FUA_CLASSES or not isinstance(c.get("fua_class_name"), str):
            r.fail(f"{what}: fua_class must be one of {sorted(FUA_CLASSES)} with fua_class_name text")
        if not isinstance(c.get("capital"), bool):
            r.fail(f"{what}: capital must be true/false")
        if not isinstance(c.get("population_note"), str) or not c.get("population_note"):
            r.fail(f"{what}: population_note must say the counts are sums of rounded counts")
        est = c.get("gdp_estimated")
        if not isinstance(est, list) or (c.get("gdp") is not None and not est):
            r.fail(f"{what}: gdp_estimated must always be a list (the apportioned industries)")
        tas = c.get("tas")
        if not (isinstance(tas, list) and all(isinstance(t, str) and TA_CODE.match(t) for t in tas)):
            r.fail(f"{what}: tas must be a list of 3-digit TA codes")
        elif ta_codes is not None and not set(tas) <= ta_codes:
            r.fail(f"{what}: tas {sorted(set(tas) - ta_codes)} are not world.json TA codes")
        _check_econ(r, what, c, yield_keys)
        _check_city_view(r, what, c, ctx, set(ids))
        if r.count("FAIL") - fails_before > 20:
            r.fail("cities.json: too many errors, stopping")
            return
    _check_city_ranks(r, cities, CITY_RANK_BASE + list(yield_keys))
    if r.count("FAIL") == fails_before:
        r.ok(f"cities.json: {len(cities)} cities (FUAs), footprints {sum(len(c.get('footprint') or []) for c in cities)} hexes, "
             f"Wellington the only capital, ranks are 1..N permutations")


def _check_city_view(r: Report, what: str, c: dict, ctx: dict | None, ids: set) -> None:
    """footprint, pop_series, peers of one city (ranks are checked across cities)."""
    fp = c.get("footprint")
    if not (isinstance(fp, list) and fp and all(is_int(v) for v in fp) and fp == sorted(set(fp))):
        r.fail(f"{what}: footprint must be a non-empty sorted list of distinct cell ints")
    else:
        if c.get("cell") not in fp:
            r.fail(f"{what}: footprint does not include the city's own cell {c.get('cell')}")
        owner = ctx["owner"] if ctx else None
        if owner and any(not 0 <= v < ctx["n"] or owner[v] < 0 for v in fp):
            r.fail(f"{what}: footprint has cells that are not NZ land")
    ps = c.get("pop_series")
    if ps is not None and not (isinstance(ps, dict) and ps and all(re.fullmatch(r"\d{4}", str(y)) for y in ps)
                               and all(v is None or (is_num(v) and v > 0) for v in ps.values())):
        r.fail(f"{what}: pop_series must be null or {{year: positive number|null}}")
    peers, n_peers = c.get("peers"), min(PEERS, len(ids) - 1)
    if not (isinstance(peers, list) and len(peers) == n_peers and len(set(peers)) == len(peers)
            and c.get("id") not in peers and set(peers) <= ids):
        r.fail(f"{what}: peers must be {n_peers} distinct other city ids, got {peers!r}"[:200])


def _check_city_ranks(r: Report, cities: list, keys: list) -> None:
    """ranks: exactly `keys`; per key the non-null ranks are a permutation of 1..N, null exactly where the value is."""
    def value(c, k):
        if k == "gdp_per_capita":
            return c["gdp"] / c["population"] if is_num(c.get("gdp")) and is_num(c.get("population")) and c["population"] else None
        return c.get(k) if k in CITY_RANK_BASE else (c.get("yields") or {}).get(k)

    rows = [c for c in cities if isinstance(c, dict)]
    bad = [c.get("id") for c in rows if not isinstance(c.get("ranks"), dict) or set(c["ranks"]) != set(keys)]
    if bad:
        r.fail(f"cities.json ranks: must have exactly {keys} ({_sample(bad)})")
        return
    for k in keys:
        ranked = [(c["ranks"][k], value(c, k), c.get("id")) for c in rows]
        mismatch = [i for rk, v, i in ranked if (rk is None) != (v is None)]
        have = sorted((rk, v) for rk, v, _ in ranked if is_int(rk) and is_num(v))
        if mismatch:
            r.fail(f"cities.json ranks.{k}: rank and value disagree on null for {_sample(mismatch)}")
        if [rk for rk, _ in have] != list(range(1, len(have) + 1)):
            r.fail(f"cities.json ranks.{k}: not a permutation of 1..{len(have)}")
        elif any(have[i][1] < have[i + 1][1] - 1e-9 * abs(have[i + 1][1]) for i in range(len(have) - 1)):
            r.fail(f"cities.json ranks.{k}: rank order does not follow the value (1 = highest)")


def check_regions(r: Report, regions, ctx: dict | None, yield_keys=YIELD_KEYS, city_ids: set | None = None) -> None:
    if not isinstance(regions, list) or not regions:
        r.fail("regions.json: expected a non-empty list")
        return
    fails_before = r.count("FAIL")
    if ctx and [s.get("code") for s in regions if isinstance(s, dict)] != [s.get("code") for s in ctx["regions"] if isinstance(s, dict)]:
        r.fail("regions.json: not in the same order (code) as world.json regions")
    n_ranked = sum(1 for s in regions if isinstance(s, dict) and s.get("ranked") is not False)
    for s in regions:
        what = f"regions.json {s.get('abbr') if isinstance(s, dict) else s!r}"
        if not need_keys(r, what, s, REGION_KEYS + ECON_KEYS):
            continue
        _check_econ(r, what, s, yield_keys)
        ranks = s["ranks"]
        if not isinstance(ranks, dict) or set(ranks) != set(yield_keys) or not all(v is None or (is_int(v) and 1 <= v <= n_ranked) for v in ranks.values()):
            r.fail(f"{what}: ranks must be {{yieldKey: 1..{n_ranked}}} for exactly {list(yield_keys)}, got {ranks!r}"[:240])
        elif s["ranked"] is False and any(v is not None for v in ranks.values()):
            r.fail(f"{what}: an unranked region (the Chatham Islands) must have null ranks")
        if s.get("code") == CHATHAMS_CODE and (s.get("ranked") is not False or s.get("gdp") is not None):
            r.fail(f"{what}: the Chatham Islands are unranked (ranked: false) with gdp null (no published series)")
        lab = s.get("label")
        if lab is not None and not (isinstance(lab, dict) and all(is_num(lab.get(k)) for k in ("x", "y", "angle", "size"))):
            r.fail(f"{what}: label must be {{x, y, angle, size}} numbers")
        land = s.get("land", "missing")
        if land is not None and not (isinstance(land, dict) and set(land) == set(PCT_KEYS)
                                     and all(is_num(v) and 0 <= v <= 1 for v in land.values())
                                     and sum(v for k, v in land.items() if k not in PCT_SUBSETS) <= 1 + 0.01 * len(PCT_KEYS)):
            r.fail(f"{what}: land must be null or {{{', '.join(PCT_KEYS)}}} 0..1 fractions, got {land!r}"[:240])
        _check_energy(r, what, s.get("energy", "missing"))
        _check_gdp_parts_shape(r, what, s, city_ids)
        ps = s.get("pop_series")
        if ps is not None and not (isinstance(ps, dict) and ps and all(re.fullmatch(r"\d{4}", str(y)) for y in ps)
                                   and all(v is None or (is_num(v) and v > 0) for v in ps.values())):
            r.fail(f"{what}: pop_series must be null or {{year: positive number|null}}")
        if r.count("FAIL") - fails_before > 20:
            r.fail("regions.json: too many errors, stopping")
            return
    _check_ranks(r, regions, yield_keys)
    if r.count("FAIL") == fails_before:
        r.ok(f"regions.json: {len(regions)} regions ({n_ranked} ranked), ranks are 1..{n_ranked} permutations ordered by yield")


def _check_gdp_parts_shape(r: Report, what: str, s: dict, city_ids: set | None) -> None:
    """gdp_parts: null iff gdp is null; {fuas: {id: nzd}, rest, by_industry: {key: {fuas, rest} | null}};
    Σ fuas + rest equals the region's own gdp (and gdp_by_industry) within GDP_TOLERANCE_NZD."""
    gp = s.get("gdp_parts")
    if gp is None:
        if s.get("gdp") is not None:
            r.fail(f"{what}: gdp_parts is null but gdp is set (every region with GDP is apportioned, D7)")
        return
    if not need_keys(r, f"{what} gdp_parts", gp, ["fuas", "rest", "by_industry"]):
        return
    fuas = gp["fuas"]
    if not isinstance(fuas, dict) or not all(isinstance(k, str) and FUA_ID.match(k) and (v is None or is_num(v)) for k, v in fuas.items()):
        r.fail(f"{what} gdp_parts.fuas must be {{4-digit FUA id: nzd}}")
        return
    if city_ids is not None and not set(fuas) <= city_ids:
        r.fail(f"{what} gdp_parts.fuas: {sorted(set(fuas) - city_ids)} are not cities.json ids")
    if is_num(gp["rest"]) and all(is_num(v) for v in fuas.values()) and is_num(s.get("gdp")):
        if abs(sum(fuas.values()) + gp["rest"] - s["gdp"]) > GDP_TOLERANCE_NZD:
            r.fail(f"{what} gdp_parts: Σ fuas + rest = {sum(fuas.values()) + gp['rest']:,.0f} ≠ gdp {s['gdp']:,.0f}")
    by = gp["by_industry"]
    gbi = s.get("gdp_by_industry") or {}
    if not isinstance(by, dict) or set(by) != set(gbi):
        r.fail(f"{what} gdp_parts.by_industry must have the gdp_by_industry keys")
        return
    for k, part in by.items():
        if part is None:
            if gbi.get(k) is not None:
                r.fail(f"{what} gdp_parts.by_industry.{k}: null although gdp_by_industry.{k} is set")
            continue
        if not (isinstance(part, dict) and isinstance(part.get("fuas"), dict) and is_num(part.get("rest"))
                and all(is_num(v) for v in part["fuas"].values())):
            r.fail(f"{what} gdp_parts.by_industry.{k}: must be {{fuas: {{id: nzd}}, rest: nzd}}")
            continue
        if is_num(gbi.get(k)) and abs(sum(part["fuas"].values()) + part["rest"] - gbi[k]) > GDP_TOLERANCE_NZD:
            r.fail(f"{what} gdp_parts.by_industry.{k}: Σ fuas + rest ≠ gdp_by_industry.{k}")


def check_gdp_published(r: Report, regions: list, cities: list | None, nat: dict | None, gdp_interim: dict | None) -> None:
    """The D7 sum check against the source (statsnz_regional_gdp interim): for every region and industry,
    Σ FUA parts + rest equals Stats NZ's published regional value within GDP_TOLERANCE_NZD; Tasman + Nelson equal
    the published combined series; each city's GDP is the sum of its parts across regions; the nation is published."""
    if not gdp_interim:
        r.note("GDP sum check: statsnz_regional_gdp interim missing, skipped")
        return
    from .build.yields import GDP_LINES, gdp_lines

    src = gdp_interim.get("data", gdp_interim)
    rows = {s.get("code"): s for s in regions if isinstance(s, dict)}
    year = next((s.get("gdp_year") for s in regions if isinstance(s, dict) and is_int(s.get("gdp_year"))), None)
    if year is None:
        r.fail("GDP sum check: regions.json has no gdp_year")
        return
    ystr = str(year)

    def parts_total(s: dict, key: str | None):
        gp = s.get("gdp_parts")
        if not gp:
            return None
        part = gp if key is None else (gp.get("by_industry") or {}).get(key)
        if not part or not is_num(part.get("rest")) or not all(is_num(v) for v in part["fuas"].values()):
            return None
        return sum(part["fuas"].values()) + part["rest"]

    worst, checked, errs = 0.0, 0, []
    for code, pub in (src.get("regions") or {}).items():
        members = pub.get("members") or [code]
        lines = gdp_lines((pub.get("by_industry") or {}).get(ystr)) or {}
        lines["gdp"] = (pub.get("gdp") or {}).get(ystr)
        for key in ["gdp", *GDP_LINES]:
            want = lines.get(key)
            if want is None:
                continue
            got = [parts_total(rows[m], None if key == "gdp" else key) if m in rows else None for m in members]
            if any(g is None for g in got):
                errs.append(f"{'+'.join(members)} {key}: no gdp_parts for a published value")
                continue
            diff = abs(sum(got) - want)
            worst = max(worst, diff)
            checked += 1
            if diff > GDP_TOLERANCE_NZD:
                errs.append(f"{'+'.join(members)} {key}: Σ FUA parts + rest = {sum(got):,.0f} vs published {want:,.0f}")
    for e in errs[:8]:
        r.fail(f"GDP sum check: {e}")
    if len(errs) > 8:
        r.fail(f"GDP sum check: … {len(errs) - 8} more")
    # Each city's gdp = Σ of its parts over the regions it touches.
    if cities:
        sums: dict = defaultdict(float)
        for s in regions:
            for f, v in ((s.get("gdp_parts") or {}).get("fuas") or {}).items():
                if is_num(v):
                    sums[f] += v
        off = [c.get("id") for c in cities if isinstance(c, dict) and is_num(c.get("gdp")) and abs(sums.get(c.get("id"), 0) - c["gdp"]) > GDP_TOLERANCE_NZD]
        if off:
            r.fail(f"GDP: city gdp ≠ the sum of its regions' gdp_parts for {_sample(off)}")
    nation = (nat or {}).get("nation") if isinstance(nat, dict) else None
    want = ((src.get("nation") or {}).get("gdp") or {}).get(ystr)
    if isinstance(nation, dict) and want is not None and nation.get("gdp") != want:
        r.fail(f"GDP: nation.json gdp {nation.get('gdp')!r} ≠ published New Zealand GDP {want:,.0f} (YE March {year})")
    if not errs:
        r.ok(f"GDP sum check (D7): {checked} region × line values, Σ FUA parts + rest = published within "
             f"NZ${GDP_TOLERANCE_NZD / 1e6:.1f} m (worst {worst / 1e6:.1f} m), YE March {year}; Tasman + Nelson = the combined series")


def _check_energy(r: Report, what: str, e) -> None:
    if e is None:
        return
    if not need_keys(r, f"{what} energy", e, ["unit", "total", "by_type", "sites", "note"]):
        return
    bt, st = e["by_type"], e["sites"]
    if e["unit"] != "MW" or not isinstance(e["note"], str) or not e["note"]:
        r.fail(f"{what} energy: unit must be 'MW' and note a non-empty string")
    if not (isinstance(bt, dict) and isinstance(st, dict) and set(bt) == set(st)
            and all(is_num(v) and v >= 0 for v in bt.values()) and all(is_int(v) and v >= 0 for v in st.values())):
        r.fail(f"{what} energy: by_type/sites must be {{type: MW >= 0}} / {{type: count}} with the same keys")
    elif not is_num(e["total"]) or abs(e["total"] - sum(bt.values())) > 1:
        r.fail(f"{what} energy: total {e['total']!r} != sum of by_type {sum(bt.values())}")
    elif any((bt[k] > 0) != (st[k] > 0) for k in bt):
        r.fail(f"{what} energy: MW and site counts disagree on which types are present")


def _check_ranks(r: Report, regions: list, yield_keys) -> None:
    """Per yield key: ranks of ranked regions with a yield are a permutation of 1..N, null where the yield is null,
    1 = largest. Unranked regions (the Chathams) are left out."""
    rows = [s for s in regions if isinstance(s, dict) and isinstance(s.get("ranks"), dict) and isinstance(s.get("yields"), dict)
            and s.get("ranked") is not False]
    for k in yield_keys:
        ranked = [(s["ranks"].get(k), s["yields"].get(k), s.get("abbr")) for s in rows]
        mismatch = [a for rk, y, a in ranked if (rk is None) != (y is None)]
        have = sorted((rk, y, a) for rk, y, a in ranked if is_int(rk) and is_num(y))
        if mismatch:
            r.fail(f"regions.json ranks.{k}: rank and yield disagree on null for {_sample(mismatch)}")
        if [rk for rk, _, _ in have] != list(range(1, len(have) + 1)):
            r.fail(f"regions.json ranks.{k}: not a permutation of 1..{len(have)}")
        elif any(have[i][1] < have[i + 1][1] for i in range(len(have) - 1)):
            r.fail(f"regions.json ranks.{k}: rank order does not follow the yield (1 = largest)")


def check_nation(r: Report, nat) -> list[str]:
    """Validate nation.json; returns the yield keys it defines (for the city/region checks)."""
    keys_needed = ["vintage", "year", "gdp_vintage", "gdp_year", "growth_vintage", "growth_years", "currency", "rent_period",
                   "locale", "nation", "yields", "industries", "gdp_industries"]
    if not need_keys(r, "nation.json", nat, keys_needed):
        return [y.get("key") for y in nat.get("yields", []) if isinstance(y, dict)] if isinstance(nat, dict) else YIELD_KEYS
    fails_before = r.count("FAIL")
    if not isinstance(nat["vintage"], str) or not is_int(nat["year"]):
        r.fail("nation.json: vintage must be a string and year an int")
    if nat["gdp_vintage"] is not None and not isinstance(nat["gdp_vintage"], str):
        r.fail("nation.json: gdp_vintage must be a string or null")
    if (nat["currency"], nat["rent_period"], nat["locale"]) != (CURRENCY, "week", "en-NZ"):
        r.fail(f"nation.json: currency/rent_period/locale must be NZD/week/en-NZ, got "
               f"{nat['currency']!r}/{nat['rent_period']!r}/{nat['locale']!r}")
    keys = []
    for y in nat["yields"]:
        if not need_keys(r, f"nation.json yield {y.get('key') if isinstance(y, dict) else y!r}", y,
                         ["key", "icon", "emoji", "label", "color", "unit", "description"]):
            continue
        keys.append(y["key"])
        if y["unit"] not in ("workers", "nzd") or not COLOR.match(str(y["color"])):
            r.fail(f"nation.json yield {y['key']}: unit must be workers|nzd and color #hex")
    for k in ("industries", "gdp_industries"):
        if not isinstance(nat[k], dict) or not nat[k] or not all(isinstance(v, str) for v in nat[k].values()):
            r.fail(f"nation.json: {k} must be {{key: label}}")
    if need_keys(r, "nation.json nation", nat["nation"], ECON_KEYS):
        _check_econ(r, "nation.json nation", nat["nation"], keys)
        jobs = nat["nation"].get("jobs")
        if isinstance(jobs, dict) and isinstance(nat["industries"], dict) and set(jobs) != set(nat["industries"]):
            r.fail("nation.json nation: jobs keys must be the industries keys")
        gbi = nat["nation"].get("gdp_by_industry")
        if isinstance(gbi, dict) and isinstance(nat["gdp_industries"], dict) and set(gbi) != set(nat["gdp_industries"]):
            r.fail("nation.json nation: gdp_by_industry keys must be the gdp_industries keys")
    if r.count("FAIL") == fails_before:
        r.ok(f"nation.json: {nat['vintage']}, GDP YE March {nat['gdp_year']}, yields {keys}")
    return keys


def check_lenses(r: Report, doc, ctx: dict | None, source_ids: set | None) -> None:
    if not need_keys(r, "lenses.json", doc, ["vintage", "groups", "lenses"]):
        return
    fails_before = r.count("FAIL")
    groups = {g.get("id") for g in doc["groups"] if isinstance(g, dict) and "name" in g}
    if len(groups) != len(doc["groups"]):
        r.fail("lenses.json groups: every group needs id and name")
    ids = Counter(l.get("id") for l in doc["lenses"] if isinstance(l, dict))
    if any(k > 1 for k in ids.values()):
        r.fail(f"lenses.json: duplicate lens ids {[i for i, k in ids.items() if k > 1]}")
    keys = ["id", "group", "name", "icon", "emoji", "unit", "format", "scale", "domain", "ramp", "higher_is", "source", "description", "values"]
    for lens in doc["lenses"]:
        what = f"lenses.json {lens.get('id') if isinstance(lens, dict) else lens!r}"
        if not need_keys(r, what, lens, keys):
            continue
        if lens["group"] not in groups:
            r.fail(f"{what}: unknown group {lens['group']!r}")
        if lens["format"] not in LENS_FORMATS or lens["scale"] not in LENS_SCALES or lens["higher_is"] not in HIGHER_IS:
            r.fail(f"{what}: format/scale/higher_is must be one of {sorted(LENS_FORMATS)}/{sorted(LENS_SCALES)}/{sorted(HIGHER_IS)}")
        d = lens["domain"]
        if not (isinstance(d, list) and len(d) == 2 and all(is_num(v) for v in d) and d[0] < d[1]) \
                or (lens["scale"] == "log" and d[0] <= 0) or (lens["scale"] == "sqrt" and d[0] < 0):
            r.fail(f"{what}: domain must be [lo, hi] with lo < hi (lo > 0 for log, lo ≥ 0 for sqrt): {d!r}")
        if not (isinstance(lens["ramp"], list) and len(lens["ramp"]) >= 2 and all(COLOR.match(str(c)) for c in lens["ramp"])):
            r.fail(f"{what}: ramp must be ≥2 #hex colours")
        if source_ids is not None and lens["source"] not in source_ids:
            r.warn(f"{what}: source {lens['source']!r} is not in sources.json")
        if not isinstance(lens.get("note"), str) or not lens["note"].strip():
            r.fail(f"{what}: note (the legend caveat) is required on every lens")
        if lens.get("maori_data") and MAORI_CAVEAT not in (lens.get("note") or ""):
            r.fail(f"{what}: a maori_data lens's note must carry the Māori data caveat naming {MAORI_CAVEAT}")
        if "maori_data" in lens and lens["maori_data"] is not True:
            r.fail(f"{what}: maori_data is only written as true")
        if "unit_level" in lens and lens["unit_level"] not in LENS_UNIT_LEVELS:
            r.fail(f"{what}: unit_level must be one of {sorted(LENS_UNIT_LEVELS)}")
        if lens["format"] == "category":
            _check_categories(r, what, lens)
        elif "categories" in lens:
            r.fail(f"{what}: categories is only for format 'category'")
        if ctx is None or not ctx["owner"]:
            continue
        vals = lens_cell_values(lens["values"], ctx)
        if vals is None:
            v = lens["values"]
            r.fail(f"{what}: values must have one entry per NZ land cell ({ctx['n_land']}, world.json owner >= 0), "
                   f"got {len(v) if isinstance(v, list) else type(v).__name__}")
            continue
        bad = [i for i, v in enumerate(vals) if v is not None and not is_num(v)]
        if bad:
            r.fail(f"{what}: {len(bad)} values are neither number nor null (cells {_sample(bad)})")
        water = ctx.get("water")
        if isinstance(water, list) and len(water) == len(vals):
            wet = [i for i, v in enumerate(vals) if v is not None and water[i] != 0]
            if wet:
                r.fail(f"{what}: {len(wet)} values on water cells (ocean, coast or lake must be null; cells {_sample(wet)})")
        if lens["format"] in NO_ZERO_FORMATS:
            zeros = [i for i, v in enumerate(vals) if v == 0]
            if zeros:
                r.fail(f"{what}: {len(zeros)} values of exactly 0 for a {lens['format']} median (missing must be null)")
        if lens["format"] == "pct" and any(is_num(v) and not -1e-9 <= v <= 1 + 1e-9 for v in vals):
            r.fail(f"{what}: format pct but some values are outside 0..1 (pct lenses are fractions)")
        if lens["format"] == "category":
            n = len(lens["categories"]) if isinstance(lens.get("categories"), list) else 0
            if any(is_num(v) and not (is_int(v) and 0 <= v < n) for v in vals):
                r.fail(f"{what}: category values must be integer indices into categories (0..{n - 1}) or null")
    if doc["lenses"]:
        if doc.get("unit") not in LENS_UNITS:
            r.fail(f"lenses.json: unit must be one of {sorted(LENS_UNITS)} (gate D6), got {doc.get('unit')!r}")
        if not isinstance(doc.get("unit_rule"), str) or not doc["unit_rule"].strip():
            r.fail("lenses.json: unit_rule (the spreading rule, in words) is required")
        if not isinstance(doc.get("values_rule"), str) or "land" not in doc["values_rule"]:
            r.fail("lenses.json: values_rule (values are stored for land cells only, in words) is required")
    if r.count("FAIL") == fails_before:
        r.ok(f"lenses.json: {len(doc['lenses'])} lenses in {len(groups)} groups ({doc['vintage']}"
             + (f", unit {doc.get('unit')}" if doc["lenses"] else "") + ")")


def lens_cell_values(values, ctx: dict) -> list | None:
    """lenses.json stores a lens's values for NZ land cells only (owner >= 0, world.json cell order; DATA_CONTRACTS
    lenses.json). Expand them to one entry per cell (None off land), or None if the length is not the land-cell count."""
    owner = ctx.get("owner") if ctx else None
    if not owner or not isinstance(values, list):
        return None
    if "n_land" not in ctx:
        ctx["n_land"] = sum(1 for o in owner if o >= 0)
    if len(values) != ctx["n_land"]:
        return None
    it = iter(values)
    return [next(it) if o >= 0 else None for o in owner]


def _check_categories(r: Report, what: str, lens: dict) -> None:
    """A categorical lens: categories [{id, name, color}], ramp = their colours, linear domain [0, n-1]."""
    cats = lens.get("categories")
    if not (isinstance(cats, list) and len(cats) >= 2
            and all(isinstance(c, dict) and {"id", "name", "color"} <= c.keys() and COLOR.match(str(c["color"])) for c in cats)):
        r.fail(f"{what}: format category needs categories: [{{id, name, color}}] (≥2, #hex colours)")
        return
    n = len(cats)
    if [str(c).lower() for c in lens["ramp"]] != [str(c["color"]).lower() for c in cats]:
        r.fail(f"{what}: ramp must list the categories' colours in order")
    if lens["scale"] != "linear" or lens["domain"] != [0, n - 1]:
        r.fail(f"{what}: a categorical lens needs scale 'linear' and domain [0, {n - 1}]")
    if len({c["id"] for c in cats}) != n:
        r.fail(f"{what}: duplicate category ids")


def check_resources(r: Report, doc, ctx: dict | None, source_ids: set | None, city_ids: set | None = None) -> None:
    if not need_keys(r, "resources.json", doc, ["types", "items"]):
        return
    fails_before = r.count("FAIL")
    types = {}
    for t in doc["types"]:
        what = f"resources.json type {t.get('id') if isinstance(t, dict) else t!r}"
        if not need_keys(r, what, t, ["id", "name", "category", "emoji", "icon", "color", "unit", "description", "source"]):
            continue
        types[t["id"]] = t
        if t["category"] not in RESOURCE_CATEGORIES or not COLOR.match(str(t["color"])):
            r.fail(f"{what}: category must be {sorted(RESOURCE_CATEGORIES)} and color #hex")
        if source_ids is not None and t["source"] not in source_ids:
            r.warn(f"{what}: source {t['source']!r} is not in sources.json")
    abbrs = {s.get("abbr") for s in ctx["regions"] if isinstance(s, dict)} if ctx and ctx["regions"] else None
    bad_type, bad_shape, outside, bad_place = Counter(), 0, 0, 0
    for it in doc["items"]:
        if not isinstance(it, dict) or not {"type", "name", "x", "y", "cell", "value", "detail", "region", "fua"} <= it.keys():
            bad_shape += 1
            continue
        if it["type"] not in types:
            bad_type[it["type"]] += 1
        if (it["region"] is not None and abbrs is not None and it["region"] not in abbrs) or not (
                it["fua"] is None or (city_ids is None and isinstance(it["fua"], str)) or (city_ids and it["fua"] in city_ids)):
            bad_place += 1
        if not (is_num(it["x"]) and is_num(it["y"]) and is_int(it["cell"])) or (it["value"] is not None and not is_num(it["value"])):
            bad_shape += 1
        elif ctx and (not 0 <= it["cell"] < ctx["n"] or not (0 <= it["x"] <= (ctx["width"] or math.inf) and 0 <= it["y"] <= (ctx["height"] or math.inf))):
            outside += 1
    if bad_shape:
        r.fail(f"resources.json: {bad_shape} items malformed (need type, name, x, y, cell, value number|null, detail, region, fua)")
    if bad_place:
        r.fail(f"resources.json: {bad_place} items with a region that is not a world.json abbr or an fua that is not a cities.json id")
    _check_resource_summary(r, doc.get("summary"), types, [it for it in doc["items"] if isinstance(it, dict)])
    if bad_type:
        r.fail(f"resources.json: items with unknown types {dict(bad_type)}")
    if outside:
        r.warn(f"resources.json: {outside} items outside the map")
    if r.count("FAIL") == fails_before:
        per = Counter(it.get("type") for it in doc["items"] if isinstance(it, dict))
        r.ok(f"resources.json: {len(types)} types, {len(doc['items'])} items"
             + (f" ({_sample(f'{k} {v}' for k, v in per.most_common())})" if per else " (placeholder until M5)"))


def _check_resource_summary(r: Report, summary, types: dict, items: list) -> None:
    """summary.national/regions recomputed from the items: counts and value sums must match."""
    if not need_keys(r, "resources.json summary", summary, ["note", "national", "regions"]):
        return
    expect_n: dict = defaultdict(lambda: [0, 0, 0])  # count, value sum, items with a numeric value
    expect_s: dict = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
    for it in items:
        v = it.get("value") if is_num(it.get("value")) else 0
        for row in [expect_n[it.get("type")]] + ([expect_s[it["region"]][it.get("type")]] if it.get("region") else []):
            row[0] += 1
            row[1] += v
            row[2] += is_num(it.get("value"))

    def same(what, got, want, t):
        if not (isinstance(got, dict) and {"count", "value", "unit"} <= got.keys()):
            return f"{what}: needs count, value, unit"
        if got["count"] != want[0] or (types.get(t) and got["unit"] != types[t]["unit"]):
            return f"{what}: count/unit {got['count']}/{got['unit']!r} do not match the items ({want[0]})"
        if t in NOT_ADDITIVE:
            return None if got["value"] is None else f"{what}: value must be null (field areas are not additive)"
        if want[2] == 0:  # every item's value is null (e.g. ironsand, withheld): the sum is unknown, not 0
            return None if got["value"] is None else f"{what}: value must be null (no item has a value)"
        if not is_num(got["value"]) or abs(got["value"] - want[1]) > 1:
            return f"{what}: value {got['value']!r} != sum of item values {round(want[1])}"
        return None

    errs = []
    nat = summary["national"]
    if not isinstance(nat, dict) or set(nat) != set(types):
        errs.append(f"national must have exactly the types {sorted(types)}")
    else:
        errs += [e for t in types if (e := same(f"national.{t}", nat[t], expect_n[t], t))]
    st = summary["regions"]
    if not isinstance(st, dict) or set(st) != set(expect_s):
        errs.append(f"regions must have exactly the regions with items {sorted(expect_s)}")
    else:
        for a, rows in expect_s.items():
            if not isinstance(st[a], dict) or set(st[a]) != set(rows):
                errs.append(f"regions.{a}: types {sorted(st[a]) if isinstance(st[a], dict) else st[a]!r} != {sorted(rows)}")
                continue
            errs += [e for t in rows if (e := same(f"regions.{a}.{t}", st[a][t], rows[t], t))]
    for e in errs[:5]:
        r.fail(f"resources.json summary {e}")


def check_sources(r: Report, doc) -> set | None:
    if not isinstance(doc, list):
        r.fail("sources.json: expected a list")
        return None
    fails_before = r.count("FAIL")
    keys = ["id", "title", "publisher", "homepage", "license", "description", "used_for", "vintage", "files"]
    ids = set()
    for s in doc:
        what = f"sources.json {s.get('id') if isinstance(s, dict) else s!r}"
        if not need_keys(r, what, s, keys):
            continue
        if s["id"] in ids:
            r.fail(f"{what}: duplicate id")
        ids.add(s["id"])
        bad = [f for f in s["files"] if not isinstance(f, dict) or not {"file", "url", "retrieved", "sha256", "bytes"} <= f.keys()]
        if bad:
            r.fail(f"{what}: {len(bad)} file entries lack file/url/retrieved/sha256/bytes")
        if not s["files"]:
            r.warn(f"{what}: no files cited (not fetched yet?)")
    if r.count("FAIL") == fails_before:
        r.ok(f"sources.json: {len(doc)} sources, {sum(len(s['files']) for s in doc if isinstance(s, dict))} files")
    return ids


def forbidden_hits(obj, path: str = "") -> list[tuple[str, str]]:
    """[(path, value)] of every FORBIDDEN_KEYS field (at any depth) whose string value(s) match FORBIDDEN_GEOGRAPHY."""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else str(k)
            if str(k).lower() in FORBIDDEN_KEYS:
                for x in (v if isinstance(v, list) else [v]):
                    if isinstance(x, str) and FORBIDDEN_GEOGRAPHY.search(x):
                        out.append((p, x))
            elif isinstance(v, (dict, list)):
                out.extend(forbidden_hits(v, p))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, (dict, list)):
                out.extend(forbidden_hits(v, f"{path}[{i}]"))
    return out


def check_forbidden_geographies(r: Report, sources_doc, web_dir: Path, interim_dir: Path,
                                registry_ids: list[str] | None = None) -> None:
    """No iwi rohe, marae, wāhi tapu, urupā, Treaty settlement or IMPB data (DATA_CONTRACTS Global rules, Māori data):
    source ids, sources.json titles and used_for, and feat_type / Wikidata class fields of interims and web data."""
    fails_before = r.count("FAIL")
    if registry_ids is None:
        try:
            from .sources import SOURCES
            registry_ids = [s.id for s in SOURCES]
        except Exception as e:  # pragma: no cover - a broken source module is reported elsewhere
            r.warn(f"Māori data geographies: could not list the source registry ({e})")
            registry_ids = []
    words = lambda t: re.sub(r"[_\-./]+", " ", t)  # "iwi_rohe" → "iwi rohe", so \b matches inside ids
    for sid in registry_ids:
        if FORBIDDEN_GEOGRAPHY.search(words(sid)):
            r.fail(f"Māori data geographies: source id {sid!r} names a geography that is never ingested")
    for s in sources_doc if isinstance(sources_doc, list) else []:
        if not isinstance(s, dict):
            continue
        texts = [("id", s.get("id")), ("title", s.get("title"))] + [("used_for", u) for u in s.get("used_for") or []]
        for k, v in texts:
            if isinstance(v, str) and FORBIDDEN_GEOGRAPHY.search(words(v)):
                r.fail(f"Māori data geographies: sources.json {s.get('id')} {k} {v!r}")
    scanned = 0
    for d in (interim_dir, web_dir):
        for p in sorted(Path(d).glob("*.json")) if Path(d).exists() else []:
            if p.stat().st_size > FORBIDDEN_SCAN_MAX_BYTES:
                continue
            try:
                doc = json.loads(p.read_text())
            except ValueError:
                continue
            scanned += 1
            hits = forbidden_hits(doc)
            if hits:
                r.fail(f"Māori data geographies: {p.name} has {len(hits)} forbidden feature/class values "
                       f"(e.g. {hits[0][0]} = {hits[0][1]!r})")
    if r.count("FAIL") == fails_before:
        r.ok(f"Māori data geographies: no iwi rohe, marae, wāhi tapu, urupā, Treaty settlement or IMPB data in "
             f"{len(registry_ids)} source ids, sources.json, or the feature/class fields of {scanned} data files")


# ---------------------------------------------------------------- data quality


def _interim(interim_dir: Path, name: str):
    p = interim_dir / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else None


def census_total(census: dict | None) -> float | None:
    """The published 2023 Census usually resident population count (census23 interim checks)."""
    v = ((census or {}).get("data") or {}).get("checks", {}).get("curp_2023_published")
    return v if is_num(v) else None


def quality_density(r: Report, ctx: dict, lenses: dict, samples, total_pop: float | None) -> float | None:
    """Σ density × land area over NZ land cells vs the census usually resident total. Returns the ratio."""
    dens = next((l for l in lenses.get("lenses", []) if isinstance(l, dict) and l.get("id") == "density"), None)
    values = lens_cell_values(dens.get("values"), ctx) if dens else None
    if values is None:
        r.note("density conservation: no usable density lens (none, or values not one per land cell)")
        return None
    if not total_pop:
        r.note("density conservation: no census total (census23 interim missing)")
        return None
    hex_area = 1.5 * math.sqrt(3) * ctx["grid"]["radius"] ** 2
    total = 0.0
    for i, v in enumerate(values):
        if v is None:
            continue
        s = samples[i] if samples and i < len(samples) else None
        land = sum(1 for k in s if k >= 0) / len(s) if s else 1.0
        total += v * hex_area * land
    ratio = total / total_pop
    msg = (f"density conservation: Σ density × land area = {total / 1e6:.2f}M vs census total {total_pop / 1e6:.2f}M "
           f"({ratio:.2%}; tolerance ±{CONSERVATION_TOLERANCE:.1%}; land share {'from _world samples' if samples else 'assumed 1'})")
    (r.ok if abs(ratio - 1) <= CONSERVATION_TOLERANCE else r.warn)(msg)
    return ratio


def quality_cities(r: Report, ctx: dict, cities: list) -> None:
    owner = ctx["owner"]
    if owner:
        wet = [(c["name"], c.get("population")) for c in cities if is_int(c.get("cell")) and 0 <= c["cell"] < ctx["n"] and owner[c["cell"]] < 0]
        (r.warn if wet else r.ok)(f"cities on non-land cells: {len(wet)}" + (f" ({_sample([n for n, _ in wet], 8)})" if wet else ""))
    by_cell = defaultdict(list)
    for c in cities:
        by_cell[c.get("cell")].append(c.get("name"))
    shared = {cell: names for cell, names in by_cell.items() if len(names) > 1}
    (r.warn if shared else r.ok)(
        f"cells holding more than one city: {len(shared)}" + (f" ({_sample(['+'.join(v) for v in shared.values()], 6)})" if shared else ""))


def quality_null_yields(r: Report, name: str, rows: list, published: dict | None = None) -> None:
    """Null and zero yields. A zero is a WARN (a stand-in for unknown?) unless `published`
    ({row id: {yield key: value}}) shows the source said 0 too."""
    nulls, zeros, confirmed = Counter(), Counter(), Counter()
    for row in rows:
        src = (published or {}).get(row.get("id")) or {}
        for k, v in (row.get("yields") or {}).items():
            if v is None:
                nulls[k] += 1
            elif v == 0:
                (confirmed if src.get(k) == 0 else zeros)[k] += 1
    r.note(f"{name} null yields: {dict(nulls) or 'none'}")
    if confirmed:
        r.note(f"{name} yields of 0 published as 0 by Stats NZ: {dict(confirmed)}")
    if zeros:
        r.warn(f"{name} yields exactly 0 (a stand-in for unknown?): {dict(zeros)}")


def quality_growth(r: Report, name: str, rows: list) -> None:
    """How many rows have a growth rate (see pipeline/build/growth.py for when a city has none)."""
    have = [row["growth"] for row in rows if is_num(row.get("growth"))]
    if not rows:
        return
    years = next((row.get("growth_years") for row in rows if row.get("growth_years")), None)
    span = f" {years[0]}→{years[1]}" if isinstance(years, list) and len(years) == 2 else ""
    rng = f", range {min(have):+.1%} … {max(have):+.1%}" if have else ""
    r.note(f"{name} growth{span}: {len(have)} of {len(rows)} have a rate{rng}")


def quality_rivers(r: Report, ctx: dict) -> None:
    W, H = ctx["width"], ctx["height"]
    if not (is_num(W) and is_num(H)):
        return
    outside_all, stray = [], 0
    for rv in ctx["rivers"]:
        pts = rv.get("pts") if isinstance(rv, dict) else None
        if not isinstance(pts, list):
            continue
        inside = [0 <= pts[j] <= W and 0 <= pts[j + 1] <= H for j in range(0, len(pts) - 1, 2)]
        if not any(inside):
            outside_all.append(rv.get("name"))
        stray += inside.count(False)
    if outside_all:
        r.warn(f"rivers entirely outside the map: {len(outside_all)} ({_sample(outside_all)})")
    elif stray:
        r.warn(f"rivers: {stray} vertices outside the map (contract says clipped)")
    else:
        r.ok(f"rivers: all {len(ctx['rivers'])} inside the map")


def quality_footprints(r: Report, cities: list) -> None:
    """Footprint sizes of the biggest cities, one-hex footprints and cells claimed by two footprints."""
    rows = [c for c in cities if isinstance(c.get("footprint"), list)]
    if not rows:
        return
    big = ", ".join(f"{c.get('name')} {len(c['footprint'])}" for c in rows[:6])
    one = [c.get("name") for c in rows if len(c["footprint"]) == 1]
    seen = Counter(cell for c in rows for cell in c["footprint"])
    r.note(f"city footprints (hexes): {big}; {len(one)} cities with a one-hex footprint"
           + (f" ({_sample(one, 6)})" if one else ""))
    # Every cell belongs to at most one footprint (cities.py assign_shared), so a City View never draws two cities
    # on one hex. The only exception is a cell that is the banner cell of every city whose footprint holds it (two
    # cities on one cell, already warned about above).
    banner = Counter(c.get("cell") for c in rows)
    shared = sorted(cell for cell, k in seen.items() if k > 1 and banner.get(cell, 0) < k)
    if shared:
        r.fail(f"cities.json: {len(shared)} cells in more than one footprint ({_sample(shared, 6)})")
    else:
        r.ok("cities.json footprints: no cell is in two footprints")


def quality_world_samples(r: Report, ctx: dict, world_interim: dict | None) -> None:
    """NZ _world sample coverage: every TA should be hit by a land-hex sample; the share of lens units (SA3) and SA2s
    hit is reported for gate D6 (small urban units are often missed and must be placed by their centre)."""
    if not world_interim or "ta_samples" not in world_interim:
        return
    tas = world_interim.get("tas") or []
    hit = {k for smp in world_interim["ta_samples"] for k in smp if is_int(k) and k >= 0}
    miss = [tas[k] for k in range(len(tas)) if k not in hit]
    (r.warn if miss else r.ok)(f"TA coverage: {len(hit)} of {len(tas)} TAs hit by a land-hex sample"
                               + (f"; missed: {_sample(miss)}" if miss else ""))
    for key, codes, what in (("unit_samples", "units", world_interim.get("unit", "lens unit")), ("sa2_samples", "sa2s", "sa2")):
        if key in world_interim and codes in world_interim:
            n_hit = len({k for smp in world_interim[key] for k in smp if is_int(k) and k >= 0})
            r.note(f"{what} coverage: {n_hit} of {len(world_interim[codes])} hit by a land-hex sample (gate D6 input)")


def quality_lens_nulls(r: Report, ctx: dict, lenses: dict) -> None:
    if not ctx["owner"]:
        return
    us = [i for i, o in enumerate(ctx["owner"]) if o >= 0]
    for lens in lenses.get("lenses", []):
        vals = lens_cell_values(lens.get("values"), ctx) if isinstance(lens, dict) else None
        if vals is None or not us:
            continue
        share = sum(1 for i in us if vals[i] is None) / len(us)
        (r.warn if share > LENS_NULL_WARN else r.ok)(f"lens {lens.get('id')}: {share:.1%} of {len(us)} NZ land cells are null (warn above {LENS_NULL_WARN:.0%})")


# ---------------------------------------------------------------- entry point


def _load(r: Report, web_dir: Path, name: str, required: bool):
    p = web_dir / name
    if not p.exists():
        (r.fail if required else r.note)(f"{name}: missing" + ("" if required else " (optional, skipped)"))
        return None
    try:
        return json.loads(p.read_text())
    except ValueError as exc:
        r.fail(f"{name}: invalid JSON ({exc})")
        return None


LEVELS = ("PASS", "NOTE", "WARN", "FAIL")


def builder_checks() -> list[tuple[str, object]]:
    """(builder module name, check function) for every pipeline/build module that defines check(web_dir).

    Helpers without build() count too, so a module can check a file another builder writes.
    """
    import importlib
    import pkgutil

    from . import build as build_pkg

    out = []
    for m in sorted(pkgutil.iter_modules(build_pkg.__path__), key=lambda m: m.name):
        mod = importlib.import_module(f"{build_pkg.__name__}.{m.name}")
        fn = getattr(mod, "check", None)
        if callable(fn):
            out.append((m.name, fn))
    return out


def run_builder_checks(r: Report, web_dir: Path, checks=None) -> None:
    """Run each builder's check(web_dir) and add its lines to the report (prefixed with the builder name)."""
    checks = builder_checks() if checks is None else checks
    if not checks:
        return
    r.section("builder checks")
    for name, fn in checks:
        try:
            lines = fn(web_dir) or []
        except Exception as exc:  # a broken check must not hide the rest of the report
            r.fail(f"{name}: check() raised {type(exc).__name__}: {exc}")
            continue
        for item in lines:
            try:
                level, msg = item
            except (TypeError, ValueError):
                r.fail(f"{name}: check() returned {item!r}, expected (level, message)")
                continue
            level = str(level).upper()
            if level not in LEVELS:
                r.fail(f"{name}: unknown level {level!r} for: {msg}")
                continue
            r._add(level, f"{name}: {msg}")


def run(web_dir: Path = WEB_DATA, interim_dir: Path = INTERIM, quiet: bool = False, builder_checks_=None) -> Report:
    """Run every check and return the report.

    builder_checks_: None = discover the builder check() functions (part 3); a list of (name, fn) to run those
    instead; [] to skip part 3.
    """
    r = Report(quiet)
    r.section("contracts (docs/DATA_CONTRACTS.md v3)")
    docs = {name: _load(r, web_dir, name, True) for name in REQUIRED}
    docs.update({name: _load(r, web_dir, name, False) for name in OPTIONAL})
    ctx = check_world(r, docs["world.json"]) if docs["world.json"] is not None else None
    source_ids = check_sources(r, docs["sources.json"]) if docs["sources.json"] is not None else None
    yield_keys = check_nation(r, docs["nation.json"]) if docs["nation.json"] is not None else YIELD_KEYS
    city_ids = None
    if docs["cities.json"] is not None:
        check_cities(r, docs["cities.json"], ctx, yield_keys)
        if isinstance(docs["cities.json"], list):
            city_ids = {c.get("id") for c in docs["cities.json"] if isinstance(c, dict)}
    if docs["regions.json"] is not None:
        check_regions(r, docs["regions.json"], ctx, yield_keys, city_ids)
        if isinstance(docs["regions.json"], list):
            cities = docs["cities.json"] if isinstance(docs["cities.json"], list) else None
            check_gdp_published(r, docs["regions.json"], cities, docs["nation.json"],
                                _interim(interim_dir, "statsnz_regional_gdp"))
    if docs["lenses.json"] is not None:
        check_lenses(r, docs["lenses.json"], ctx, source_ids)
    if docs["resources.json"] is not None:
        check_resources(r, docs["resources.json"], ctx, source_ids, city_ids)
    check_growth(r, docs)
    check_forbidden_geographies(r, docs["sources.json"], web_dir, interim_dir)

    r.section("data quality")
    if ctx is None:
        r.note("world.json unusable; skipping the data-quality report")
        run_builder_checks(r, web_dir, builder_checks_)
        return r
    wi = _interim(interim_dir, "_world")
    world_interim = wi.get("data") if wi else None
    samples = None
    if world_interim and isinstance(docs["lenses.json"], dict):
        # The density lens's land share comes from the samples of the unit it was spread from (gate D6).
        samples = world_interim.get(LENS_UNITS.get(docs["lenses.json"].get("unit"), "unit_samples")) \
            or world_interim.get("unit_samples")
    if isinstance(docs["lenses.json"], dict):
        quality_density(r, ctx, docs["lenses.json"], samples, census_total(_interim(interim_dir, "census23")))
        quality_lens_nulls(r, ctx, docs["lenses.json"])
    if isinstance(docs["cities.json"], list):
        cities = [c for c in docs["cities.json"] if isinstance(c, dict)]
        quality_cities(r, ctx, cities)
        quality_footprints(r, cities)
        quality_null_yields(r, "cities", cities)
        quality_growth(r, "cities", cities)
    if isinstance(docs["regions.json"], list):
        regions = [s for s in docs["regions.json"] if isinstance(s, dict)]
        quality_null_yields(r, "regions", regions)
        quality_growth(r, f"regions ({sum(1 for s in regions if s.get('ranked') is not False)} + Chatham Islands)", regions)
    quality_rivers(r, ctx)
    quality_world_samples(r, ctx, world_interim)
    run_builder_checks(r, web_dir, builder_checks_)
    return r


def main(web_dir: Path = WEB_DATA, interim_dir: Path = INTERIM) -> int:
    r = run(web_dir, interim_dir)
    print(f"\ncheck: {r.count('PASS')} pass, {r.count('WARN')} warn, {r.count('FAIL')} fail")
    return 1 if r.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
