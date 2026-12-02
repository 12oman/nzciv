"""Tile improvements: state highways, rail and the Cook Strait ferry rasterised onto hex links, plus ports and airports.

Lines are never shipped as polylines. Each line is sampled every SAMPLE_KM (0.4 R) along its length, each sample is
mapped to its hex, repeats in a row are dropped, a cell whose neighbours on the line already touch is dropped (the
line only clipped its corner; this keeps a road along a row boundary from zigzagging), and every step between two
cells becomes a link between neighbouring cells (a step that skips cells is filled with a hex line walk). The browser
draws a link as a road or rail segment from hex centre to hex centre. A pair of cells appears once, with its best
class; no link joins the Chathams inset to the mainland.

* Roads: Natural Earth 1:10m roads, NZ subset (`natural_earth_roads`; DECISIONS D5.2). Class 0 motorway = NE "Major
  Highway" (the Auckland and Wellington motorways), class 1 state highway = every other NE road in NZ (numbered
  "SH1"… where NE has the number; NE's 25 unnumbered "Road" features mostly follow state highways and are drawn as
  state highways without a name), class 2 ferry = the Cook Strait ferry route (Wellington–Picton).
* Rail: KiwiRail line sections (`kiwirail`). Tier 0 main line = the five main trunk lines, tier 1 secondary = the
  rest; tier 2 rail ferry = the same Cook Strait crossing (the Interislander carries rail wagons). Mothballed lines
  and heritage railways are left out (RAIL_STATUSES).
* Ports: the 22 NZ entries of the World Port Index (`nga_ports`); tonnage only from the manual seed, else null.
* Airports: OurAirports NZ airports with scheduled service (`ourairports`); passengers = Stats NZ short-term
  international arrivals (`statsnz_intl_travel`, four airports) plus seeded domestic passengers (none yet).

A site's `cell` is the NZ land cell at its point, or the nearest one up to SITE_RINGS rings away (ports on harbours);
x/y stay the true position. `ta`, `fua` and `region` come from that cell.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "world.json", "cities.json", "natural_earth_roads", "kiwirail", "nga_ports", "ourairports",
            "statsnz_intl_travel"]
PRODUCES = ["infrastructure.json"]

SAMPLE_R = 0.4   # sample lines every 0.4 R (2 km at R 5): well under a hex width
SITE_KM = 10.0   # snap a site on water to land within this distance: ceil(10 / (√3 R)) rings (2 at R 5)
ROAD_CLASSES = [{"id": "motorway", "name": "Motorway"}, {"id": "state_highway", "name": "State highway"},
                {"id": "ferry", "name": "Ferry"}]
RAIL_TIERS = [{"id": "main", "name": "Main line"}, {"id": "secondary", "name": "Secondary line"},
              {"id": "ferry", "name": "Rail ferry"}]
HUBS = {"international": "International airport", "regional": "Regional airport"}
INTERNATIONAL = ("AKL", "CHC", "WLG", "ZQN")
# KiwiRail section statuses drawn (kiwirail.py): open freight lines, lines with only metro passenger trains, and the
# short network sections outside the freight layer (East Link, Southdown, Oamaru Port). Not drawn: mothballed, heritage.
RAIL_STATUSES = ("open", "metro", "unknown")
# The Cook Strait ferry: NE "Ferry Route" features with an end near each terminal (lon, lat).
FERRY_ENDS = {"Wellington": (174.78, -41.28), "Picton": (174.01, -41.28)}
FERRY_END_KM = 15.0

RULES = {
    "roads": "Natural Earth 1:10m roads in New Zealand (public domain), sampled every 2 km and snapped to links "
             "between neighbouring hexes. Motorway: Natural Earth's 'Major Highway' features (the Auckland and "
             "Wellington motorways). State highway: every other Natural Earth road in New Zealand, named SH1, SH2 … "
             "where Natural Earth gives the number (its 25 unnumbered roads mostly follow state highways and carry no "
             "name). Where routes share a link the lowest number names it, and a motorway beats a state highway. "
             "Natural Earth line work is generalised map art: it is not the full state highway network and carries "
             "no traffic data. The NZTA state highway layer is not used because its licence is not stated.",
    "rail": "KiwiRail's line sections (CC BY 4.0), sampled every 2 km and snapped to hex links. Main line: the North "
            "Island Main Trunk, Main North Line, Main South Line, East Coast Main Trunk and Midland Line. Secondary: "
            "every other open line, the Johnsonville, Melling, Onehunga and Manukau lines (metro passenger trains "
            "only), and short network sections outside KiwiRail's freight layer (East Link, Southdown, Oamaru "
            "Port). Left out: lines KiwiRail lists as non-operational for freight with no metro service "
            "(mothballed, e.g. Stratford–Okahukura, Napier–Gisborne north of Wairoa, Dargaville) and heritage "
            "railways (Taieri Gorge, Weka Pass, Kingston).",
    "ferry": "The Cook Strait ferry between Wellington and Picton (Natural Earth ferry route), drawn as a chain of "
             "hexes over the water in both the road layer and the rail layer (rail wagons cross on the Interislander). "
             "Other ferries (Foveaux Strait to Stewart Island, Hauraki Gulf) are not drawn.",
    "ports": "The 22 New Zealand ports of the US World Port Index (public domain), named as they are known in New "
             "Zealand, at the WPI position except Whangārei, moved from the town wharf to Northport at Marsden Point "
             "(LINZ Gazetteer). Cargo tonnage is shown only where a sourced figure has been added (Ministry of Transport or "
             "port company annual reports); there is no open, keyless port tonnage series, so it is otherwise blank "
             "and ports are not ranked.",
    "airports": "OurAirports' New Zealand airports with scheduled passenger service (public domain), as flagged by "
                "OurAirports (community-maintained, so a flag can lag a route change) with two hand-checked "
                "corrections against airline timetables (2026-12-02): Ōtaki (a private airfield) is dropped and "
                "Kāpiti Coast (Paraparaumu; Sounds Air, Air Chathams) is added. International: "
                "Auckland, Christchurch, Wellington and Queenstown; regional: the others. Passengers = Stats NZ "
                "short-term international arrivals (visitors plus returning New Zealand residents) by the airport "
                "where they cleared Customs, in the year to the latest release month; Stats NZ lists only these four "
                "airports. Domestic passengers have no open official source, so they are not included and the "
                "regional airports show no count.",
}


# ------------------------------------------------------------------ hex helpers


def _axial(grid: HexGrid, cell: int) -> tuple[int, int]:
    col, row = grid.col_row(cell)
    return col - (row - (row & 1)) // 2, row


def _from_axial(grid: HexGrid, q: int, r: int) -> int:
    col = q + (r - (r & 1)) // 2
    if 0 <= col < grid.cols and 0 <= r < grid.rows:
        return grid.index(col, r)
    return -1


def hex_distance(grid: HexGrid, a: int, b: int) -> int:
    (q1, r1), (q2, r2) = _axial(grid, a), _axial(grid, b)
    return (abs(q1 - q2) + abs(r1 - r2) + abs((q1 + r1) - (q2 + r2))) // 2


def hex_walk(grid: HexGrid, a: int, b: int) -> list[int]:
    """Cells on the hex line from a to b, both included (cube lerp with a tiny nudge to break ties)."""
    n = hex_distance(grid, a, b)
    if n <= 1:
        return [a, b] if a != b else [a]
    (q1, r1), (q2, r2) = _axial(grid, a), _axial(grid, b)
    out = []
    for i in range(n + 1):
        t = i / n
        x = q1 + (q2 - q1) * t + 1e-6
        z = r1 + (r2 - r1) * t + 1e-6
        y = -x - z
        rx, ry, rz = round(x), round(y), round(z)
        dx, dy, dz = abs(rx - x), abs(ry - y), abs(rz - z)
        if dx > dy and dx > dz:
            rx = -ry - rz
        elif dy <= dz:
            rz = -rx - ry
        c = _from_axial(grid, rx, rz)
        if c >= 0 and (not out or out[-1] != c):
            out.append(c)
    return out


def sample_cells(grid: HexGrid, pts: list[tuple[float, float]], keep=None, step_km: float | None = None) -> list[list[int]]:
    """Runs of distinct consecutive cells along a projected line, sampled every `step_km` (default 0.4 R).
    `keep(x, y)` False breaks the run (the sample is dropped)."""
    step = step_km or SAMPLE_R * grid.radius
    runs, run = [], []

    def add(x, y):
        nonlocal run
        if keep is not None and not keep(x, y):
            if len(run) > 1:
                runs.append(run)
            run = []
            return
        c = grid.cell_at(x, y)
        if c < 0:
            return
        if not run or run[-1] != c:
            run.append(c)

    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        steps = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / step))
        for i in range(steps):
            t = i / steps
            add(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
    if pts:
        add(*pts[-1])
    if len(run) > 1:
        runs.append(run)
    return runs


def straighten(grid: HexGrid, run: list[int]) -> list[int]:
    """Drop detour cells: where the cells before and after a cell are neighbours themselves, the line only clipped
    that cell's corner. Without this, a road running along a row boundary zigzags between two rows."""
    out = []
    for c in run:
        while len(out) >= 2 and c in grid.neighbours(out[-2]):
            out.pop()
        if not out or out[-1] != c:
            out.append(c)
    return out


def links_of(grid: HexGrid, run: list[int]) -> list[tuple[int, int]]:
    out = []
    run = straighten(grid, [c for path in ([run[0]], *(hex_walk(grid, a, b)[1:] for a, b in zip(run, run[1:])))
                            for c in path])
    for a, b in zip(run, run[1:]):
        path = hex_walk(grid, a, b)
        for u, v in zip(path, path[1:]):
            if u != v:
                out.append((u, v) if u < v else (v, u))
    return out


def rings_for(grid: HexGrid, km: float) -> int:
    """Rings that reach `km` (one ring = √3 R between centres)."""
    return max(1, math.ceil(km / (math.sqrt(3) * grid.radius)))


class Frame:
    """Which side of the Chathams inset frame a cell is on (a link must not cross it)."""

    def __init__(self, grid: HexGrid, proj: MapProjection):
        self.grid, self.proj = grid, proj

    def side(self, cell: int) -> str | None:
        i = self.proj.inset_for_xy(*self.grid.center(*self.grid.col_row(cell)))
        return i["id"] if i else None

    def crosses(self, a: int, b: int) -> bool:
        return self.side(a) != self.side(b)


# ------------------------------------------------------------------ roads, rail, ferry


def _route_key(name: str) -> tuple:
    """Lowest SH number first ("SH1" < "SH2" < "SH25A" < "SH100")."""
    digits = "".join(ch for ch in name if ch.isdigit())
    return (int(digits) if digits else 10_000, name)


def is_cook_strait(f: dict, proj) -> bool:
    """An NE ferry feature with one end near Wellington and one near Picton."""
    if f.get("class") != "ferry":
        return False
    pts = [p for line in f["lines"] for p in line]
    if len(pts) < 2:
        return False
    ends = [proj(*pts[0]), proj(*pts[-1])]
    term = [proj(*ll) for ll in FERRY_ENDS.values()]
    near = lambda p, q: math.dist(p, q) <= FERRY_END_KM
    return (near(ends[0], term[0]) and near(ends[1], term[1])) or (near(ends[0], term[1]) and near(ends[1], term[0]))


def ferry_links(grid, proj, frame, roads_src) -> list[tuple[int, int]]:
    out = []
    for f in roads_src:
        if not is_cook_strait(f, proj):
            continue
        for line in f["lines"]:
            pts = [proj(lon, lat) for lon, lat in line]
            for run in sample_cells(grid, pts):
                out += [l for l in links_of(grid, run) if not frame.crosses(*l)]
    return sorted(set(out))


def connect_ferry(grid: HexGrid, ferry: list[tuple[int, int]], network: set[int], frame: Frame,
                  max_rings: int = 2) -> list[tuple[int, int]]:
    """The ferry chain plus, at each end that misses the network, a short hex walk to the nearest network cell
    (up to `max_rings` away), so the crossing joins the roads or rail it carries."""
    deg = Counter(c for l in ferry for c in l)
    out = set(ferry)
    for end in sorted(c for c, k in deg.items() if k == 1):
        if end in network:
            continue
        x, y = grid.center(*grid.col_row(end))
        near = [c for c in network if hex_distance(grid, c, end) <= max_rings and not frame.crosses(c, end)]
        if not near:
            continue
        target = min(near, key=lambda c: (hex_distance(grid, c, end), math.dist(grid.center(*grid.col_row(c)), (x, y)), c))
        path = hex_walk(grid, end, target)
        out.update((u, v) if u < v else (v, u) for u, v in zip(path, path[1:]))
    return sorted(out)


def build_roads(grid, proj, owner, roads_src, frame) -> list[list]:
    cls_of: dict[tuple[int, int], int] = {}
    names: dict[tuple[int, int], set] = defaultdict(set)
    for f in roads_src:
        if f["class"] == "ferry":
            continue
        cls = 0 if f["class"] == "motorway" else 1
        name = f.get("ref")
        for line in f["lines"]:
            pts = [proj(lon, lat) for lon, lat in line]
            for run in sample_cells(grid, pts):
                for a, b in links_of(grid, run):
                    if (owner[a] < 0 and owner[b] < 0) or frame.crosses(a, b):
                        continue
                    if cls < cls_of.get((a, b), 9):
                        cls_of[(a, b)] = cls
                        names[(a, b)].clear()
                    if cls == cls_of[(a, b)] and name:
                        names[(a, b)].add(name)
    net = {c for l in cls_of for c in l}
    for l in connect_ferry(grid, ferry_links(grid, proj, frame, roads_src), net, frame):
        cls_of.setdefault(l, 2)
    return [[a, b, cls, min(names[(a, b)], key=_route_key) if names.get((a, b)) else None]
            for (a, b), cls in sorted(cls_of.items())]


def build_rail(grid, proj, owner, rail_src, roads_src, frame) -> list[list]:
    tier_of: dict[tuple[int, int], int] = {}
    votes: dict[tuple[int, int], Counter] = defaultdict(Counter)
    for r in rail_src:
        if r["status"] not in RAIL_STATUSES:
            continue
        tier = 0 if r.get("main") else 1
        for line in r["lines"]:
            pts = [proj(lon, lat) for lon, lat in line]
            for run in sample_cells(grid, pts):
                for a, b in links_of(grid, run):
                    if (owner[a] < 0 and owner[b] < 0) or frame.crosses(a, b):
                        continue
                    if tier < tier_of.get((a, b), 9):
                        tier_of[(a, b)] = tier
                        votes[(a, b)].clear()
                    if tier == tier_of[(a, b)] and r.get("name"):
                        votes[(a, b)][r["name"]] += 1
    net = {c for l in tier_of for c in l}
    for l in connect_ferry(grid, ferry_links(grid, proj, frame, roads_src), net, frame):
        tier_of.setdefault(l, 2)
    out = []
    for (a, b), tier in sorted(tier_of.items()):
        v = votes.get((a, b))
        out.append([a, b, tier, min(v, key=lambda n: (-v[n], n)) if v else None])
    return out


# ------------------------------------------------------------------ sites


class Locator:
    """lon/lat → {x, y, cell, ta, fua, region}: the NZ land cell at the point, or the nearest within SITE_KM."""

    def __init__(self, world: dict, web_world: dict, cities: list[dict], grid: HexGrid, proj: MapProjection):
        self.grid, self.proj = grid, proj
        self.owner, self.ta = world["owner"], world["ta"]
        self.ta_codes = world["tas"]
        self.abbrs = [r["abbr"] for r in web_world["regions"]]
        self.fua_of = {c: city["id"] for city in cities for c in (city.get("footprint") or [])}
        for city in cities:  # a banner cell is in its city's footprint (D8a); make sure
            self.fua_of.setdefault(city["cell"], city["id"])
        self.rings = rings_for(grid, SITE_KM)

    def land_cell(self, x: float, y: float) -> int:
        grid, owner = self.grid, self.owner
        cell = grid.cell_at(x, y)
        if cell < 0:
            return -1
        if owner[cell] >= 0:
            return cell
        seen, frontier = {cell}, [cell]
        for _ in range(self.rings):
            ring = list(dict.fromkeys(n for c in frontier for n in grid.neighbours(c) if n not in seen))
            seen.update(ring)
            land = [n for n in ring if owner[n] >= 0]
            if land:
                return min(land, key=lambda n: (math.dist(grid.center(*grid.col_row(n)), (x, y)), n))
            frontier = ring
        return -1

    def place(self, lon, lat) -> dict | None:
        if lon is None or lat is None:
            return None
        x, y = self.proj(lon, lat)
        cell = self.land_cell(x, y)
        if cell < 0:
            return None
        ti = self.ta[cell]
        return {"x": round(x, 1), "y": round(y, 1), "cell": cell,
                "ta": self.ta_codes[ti] if ti >= 0 else None,
                "fua": self.fua_of.get(cell), "region": self.abbrs[self.owner[cell]]}


def build_ports(loc: Locator, src: dict) -> list[dict]:
    out = []
    for p in src["ports"]:
        at = loc.place(p["lon"], p["lat"])
        if at is None:
            print(f"      port {p['name']}: no NZ land within {SITE_KM:g} km, left out")
            continue
        out.append({"id": p["id"], "name": p["name"], "wpi_name": p["wpi_name"], "type": "coastal", "rank": None,
                    "tonnes": p.get("tonnes"), "year": p.get("year"), "basis": p.get("basis"),
                    "harbour_size": p.get("harbour_size"), **at})
    ranked = sorted((p for p in out if p["tonnes"] is not None), key=lambda p: (-p["tonnes"], p["name"]))
    for i, p in enumerate(ranked, 1):
        p["rank"] = i
    out.sort(key=lambda p: (p["tonnes"] is None, -(p["tonnes"] or 0), p["name"]))
    return out


def build_airports(loc: Locator, oa: dict, travel: dict | None, cities_by_id: dict) -> list[dict]:
    latest = travel["latest"] if travel else None
    prev = str(int(latest) - 1) if latest else None
    period = travel["period"] if travel else None
    seed = oa.get("domestic_seed") or {}
    out = []
    for a in oa["airports"]:
        if not a["scheduled"]:
            continue
        at = loc.place(a["lon"], a["lat"])
        if at is None:
            print(f"      airport {a['ident']}: no NZ land within {SITE_KM:g} km, left out")
            continue
        code = a["iata"] or a["icao"] or a["ident"]
        intl = (travel or {}).get("airports", {}).get(a["iata"] or "", {}).get("arrivals") or {}
        dom = seed.get(a["iata"] or "") or {}
        i_now, i_prev, d_now = intl.get(latest), intl.get(prev), dom.get("domestic")
        if i_now is not None and d_now is not None:
            pax, basis, approx = i_now + d_now, (f"International arrivals ({period} {latest}, Stats NZ) plus "
                                                 f"domestic passengers ({dom.get('basis') or 'airport annual report'}, "
                                                 f"{dom.get('year')})"), True
        elif i_now is not None:
            pax, basis, approx = i_now, (f"Short-term international arrivals only ({period} {latest}, Stats NZ); "
                                         "domestic passengers not included"), False
        elif d_now is not None:
            pax, basis, approx = d_now, f"Domestic passengers ({dom.get('basis') or 'airport annual report'})", True
        else:
            pax, basis, approx = None, None, False
        city = a["municipality"] or (cities_by_id.get(at["fua"]) or {}).get("name")
        out.append({
            "id": code, "icao": a["icao"], "name": a["name"], "city": city,
            "hub": "international" if a["iata"] in INTERNATIONAL else "regional",
            "passengers": pax, "passengers_prev": i_prev if (i_now is not None and d_now is None) else None,
            "passengers_basis": basis, "approx": approx,
            "year": (int(latest) if i_now is not None else (int(dom["year"]) if d_now is not None and
                                                              str(dom.get("year") or "").isdigit() else None)),
            **at,
        })
    out.sort(key=lambda a: (a["passengers"] is None, -(a["passengers"] or 0), a["hub"] != "international", a["name"]))
    return out


# ------------------------------------------------------------------ build


def build() -> None:
    world = load_interim("_world")
    web_world = json.loads((WEB_DATA / "world.json").read_text())
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    grid, proj, owner = HexGrid(**world["grid"]), MapProjection(**world["projection"]), world["owner"]
    frame = Frame(grid, proj)
    roads_p = load_interim_payload("natural_earth_roads")
    rail_p = load_interim_payload("kiwirail")
    roads_src, rail_src = roads_p["data"]["roads"], rail_p["data"]["rail"]

    roads = build_roads(grid, proj, owner, roads_src, frame)
    rail = build_rail(grid, proj, owner, rail_src, roads_src, frame)

    loc = Locator(world, web_world, cities, grid, proj)
    ports_p = load_interim_payload("nga_ports")
    oa_p = load_interim_payload("ourairports")
    travel_p = load_interim_payload("statsnz_intl_travel")
    ports = build_ports(loc, ports_p["data"])
    airports = build_airports(loc, oa_p["data"], travel_p["data"], {c["id"]: c for c in cities})

    seeded_ports = ports_p["data"].get("seed")
    doc = {
        "version": 1,
        "vintage": {"roads": roads_p["vintage"], "rail": rail_p["vintage"],
                    "ports": ports_p["vintage"] + ("; tonnage from the seed" if seeded_ports else "; no tonnage"),
                    "airports": oa_p["vintage"] + "; " + travel_p["vintage"]},
        "sources": ["natural_earth_roads", "kiwirail", "nga_ports", "ourairports", "statsnz_intl_travel"],
        "rules": RULES,
        "road_classes": ROAD_CLASSES,
        "rail_tiers": RAIL_TIERS,
        "hubs": HUBS,
        "roads": roads,
        "rail": rail,
        "ports": ports,
        "airports": airports,
    }
    write_web("infrastructure.json", doc)
    land = sum(1 for o in owner if o >= 0)
    rc = Counter(r[2] for r in roads)
    tc = Counter(r[2] for r in rail)
    road_cells = {c for a, b, cls, _ in roads if cls < 2 for c in (a, b) if owner[c] >= 0}
    rail_cells = {c for a, b, t, _ in rail if t < 2 for c in (a, b) if owner[c] >= 0}
    print(f"    roads: {rc[0]} motorway + {rc[1]} state highway + {rc[2]} ferry links on {len(road_cells)} of {land} "
          f"land hexes; rail: {tc[0]} main + {tc[1]} secondary + {tc[2]} ferry links on {len(rail_cells)} hexes; "
          f"{len(ports)} ports, {len(airports)} airports "
          f"({sum(1 for a in airports if a['passengers'] is not None)} with passengers)")


# ------------------------------------------------------------------ check


def check(web_dir: Path) -> list[tuple[str, str]]:
    path = Path(web_dir) / "infrastructure.json"
    if not path.exists():
        return [("NOTE", "infrastructure.json not built (optional; run: build infrastructure --deps)")]
    out = []
    doc = json.loads(path.read_text())
    for k in ("version", "vintage", "sources", "rules", "road_classes", "rail_tiers", "hubs", "roads", "rail", "ports",
              "airports"):
        if k not in doc:
            out.append(("FAIL", f"infrastructure.json lacks '{k}'"))
    if any(lv == "FAIL" for lv, _ in out):
        return out
    if doc["version"] != 1:
        out.append(("FAIL", f"infrastructure.json version {doc['version']!r} (expected 1)"))
    for key in ("roads", "rail", "ferry", "ports", "airports"):
        if not isinstance(doc["rules"].get(key), str) or not doc["rules"][key]:
            out.append(("FAIL", f"infrastructure.json rules.{key} missing (selection rules are published as text)"))
    if [c.get("id") for c in doc["road_classes"]] != ["motorway", "state_highway", "ferry"]:
        out.append(("FAIL", "infrastructure.json road_classes must be motorway, state_highway, ferry"))
    if [c.get("id") for c in doc["rail_tiers"]] != ["main", "secondary", "ferry"]:
        out.append(("FAIL", "infrastructure.json rail_tiers must be main, secondary, ferry"))
    wpath = Path(web_dir) / "world.json"
    world = json.loads(wpath.read_text()) if wpath.exists() else None
    if not world or "grid" not in world:
        return out + [("NOTE", "infrastructure.json: world.json unavailable, cell checks skipped")]
    g = world["grid"]
    grid = HexGrid(g["radius"], g["cols"], g["rows"])
    owner = world.get("owner") or []
    n = grid.size
    has_owner = len(owner) == n
    ta_codes = {t["code"] for t in world.get("tas") or [] if isinstance(t, dict)}
    regions = {r["abbr"] for r in world.get("regions") or [] if isinstance(r, dict)}
    proj = None
    if isinstance(world.get("projection"), dict):
        try:
            proj = MapProjection(**world["projection"])
        except (TypeError, ValueError):
            proj = None
    frame = Frame(grid, proj) if proj else None
    cpath = Path(web_dir) / "cities.json"
    city_ids = {c["id"] for c in json.loads(cpath.read_text())} if cpath.exists() else None
    spath = Path(web_dir) / "sources.json"
    if spath.exists():
        src = json.loads(spath.read_text())
        ids = {s["id"] for s in (src.get("sources", src) if isinstance(src, dict) else src) if isinstance(s, dict)}
        miss = [s for s in doc["sources"] if s not in ids]
        if ids and miss:
            out.append(("WARN", f"infrastructure.json cites sources missing from sources.json: {miss}"))

    def bad_link(link, ncls):
        if not isinstance(link, list) or len(link) != 4:
            return "shape"
        a, b, c, name = link
        if not all(isinstance(v, int) for v in (a, b, c)):
            return "types"
        if not (name is None or isinstance(name, str)):
            return "name"
        if not (0 <= a < b < n):
            return "order/range"
        if b not in grid.neighbours(a):
            return "not neighbours"
        if not 0 <= c < ncls:
            return "class"
        if has_owner and owner[a] < 0 and owner[b] < 0 and c != 2:
            return "no NZ land end"
        if frame and frame.crosses(a, b):
            return "crosses the Chathams inset frame"
        return None

    for key in ("roads", "rail"):
        ncls = len(doc["road_classes"] if key == "roads" else doc["rail_tiers"])
        links = doc[key]
        bad = [(l, why) for l in links if (why := bad_link(l, ncls))]
        pairs = [tuple(l[:2]) for l in links if isinstance(l, list)]
        dup = len(pairs) - len(set(pairs))
        if bad or dup:
            out.append(("FAIL", f"infrastructure.json {key}: {len(bad)} bad links (e.g. {bad[:2]}), {dup} duplicates"))
            continue
        counts = Counter(l[2] for l in links)
        cells = {c for l in links for c in l[:2]}
        named = sum(1 for l in links if l[3])
        names = (doc["road_classes"] if key == "roads" else doc["rail_tiers"])
        out.append(("PASS", f"infrastructure.json {key}: {len(links)} neighbour links on {len(cells)} hexes ("
                    + ", ".join(f"{names[i]['id']} {counts.get(i, 0)}" for i in range(ncls))
                    + f"; {named} named)"))
        if not counts.get(2):
            out.append(("WARN", f"infrastructure.json {key}: no Cook Strait ferry links"))
        else:
            ferry_cells = {c for l in links if l[2] == 2 for c in l[:2]}
            land_cells = {c for l in links if l[2] != 2 for c in l[:2]}
            if has_owner:
                ni = {c for c in ferry_cells & land_cells}
                if len(ni) < 2:
                    out.append(("WARN", f"infrastructure.json {key}: the ferry touches the {key} network at "
                                        f"{len(ni)} hex(es) (expected both terminals)"))

    def check_sites(key, num_keys):
        probs = []
        for s in doc[key]:
            c = s.get("cell")
            if not isinstance(c, int) or not 0 <= c < n or (has_owner and owner[c] < 0):
                probs.append(f"{s.get('id')}: cell {c!r} is not NZ land")
                continue
            for k in num_keys:
                v = s.get(k)
                if v is not None and (not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0):
                    probs.append(f"{s.get('id')}: {k} {v!r}")
                if v == 0:
                    probs.append(f"{s.get('id')}: {k} is 0 (missing must be null)")
            cx, cy = grid.center(*grid.col_row(c))
            if not all(isinstance(s.get(k), (int, float)) for k in ("x", "y")) or \
                    math.dist((cx, cy), (s["x"], s["y"])) > (rings_for(grid, SITE_KM) + 1) * g["radius"] * 2:
                probs.append(f"{s.get('id')}: x/y far from its cell")
            if s.get("ta") is not None and ta_codes and s["ta"] not in ta_codes:
                probs.append(f"{s.get('id')}: unknown ta {s['ta']}")
            if s.get("fua") is not None and city_ids is not None and s["fua"] not in city_ids:
                probs.append(f"{s.get('id')}: unknown fua {s['fua']}")
            if regions and s.get("region") not in regions:
                probs.append(f"{s.get('id')}: unknown region {s.get('region')!r}")
        ids = [s.get("id") for s in doc[key]]
        if len(ids) != len(set(ids)):
            probs.append("duplicate ids")
        return probs

    for key, nums in (("ports", ("tonnes", "rank")), ("airports", ("passengers", "passengers_prev"))):
        probs = check_sites(key, nums)
        if key == "ports":
            probs += [f"{p.get('id')}: type {p.get('type')!r}" for p in doc[key] if p.get("type") != "coastal"]
            probs += [f"{p.get('id')}: rank without tonnes" for p in doc[key]
                      if p.get("rank") is not None and p.get("tonnes") is None]
        else:
            probs += [f"{a.get('id')}: hub {a.get('hub')!r}" for a in doc[key] if a.get("hub") not in doc["hubs"]]
            probs += [f"{a.get('id')}: passengers without a basis" for a in doc[key]
                      if a.get("passengers") is not None and not a.get("passengers_basis")]
        if probs:
            out.append(("FAIL", f"infrastructure.json {key}: {len(probs)} problems, e.g. {probs[:3]}"))
        else:
            in_city = sum(1 for s in doc[key] if s.get("fua"))
            val = "tonnes" if key == "ports" else "passengers"
            with_val = sum(1 for s in doc[key] if s.get(val) is not None)
            out.append(("PASS", f"infrastructure.json {key}: {len(doc[key])} sites, {in_city} in a city footprint, "
                                f"{with_val} with {val}"))
    hubs = Counter(a.get("hub") for a in doc["airports"])
    out.append(("NOTE", "infrastructure.json airports by hub: " + ", ".join(f"{k} {v}" for k, v in sorted(hubs.items()))))
    size = path.stat().st_size
    if size > 300_000:
        out.append(("WARN", f"infrastructure.json is {size / 1e3:.0f} kB (eager files should stay under ~300 kB)"))
    return out
