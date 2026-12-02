"""Trade routes: the largest freight flows between regions, from the National Freight Demand Study 2017/18.

The study (`mot_freight` interim) estimates freight moved in 2017/18 between 14 zones: 13 regions plus Tasman,
Nelson and Marlborough as one zone ("TNM"), in million tonnes to one decimal, for all modes and for road, rail and
coastal shipping. Here:

* Zones are those 14; the Chatham Islands are not in the study (off-network).
* A route is a pair of different zones, both directions summed, from the all-modes table.
* A route needs its two zones' anchors at least MIN_KM apart, so neighbours on the map do not crowd it.
* The TOP_N largest by tonnes are kept (ties broken by zone ids).

Each zone is anchored on its biggest city's banner cell (cities.json; a city belongs to the zone of its main
region, the first in its `regions`), or the land cell nearest the middle of the zone's cells if it has no city. Each
route has a `path` of neighbouring cells along the links in infrastructure.json (motorway, state highway, rail, the
Cook Strait ferry; a cross-country or water step where no link joins): the study says where freight starts and
ends, not which way it went, so the path is a drawing aid, not data.
"""

from __future__ import annotations

import heapq
import json
import math
from collections import defaultdict
from pathlib import Path

from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "world.json", "cities.json", "mot_freight", "infrastructure.json"]
PRODUCES = ["trade.json"]

TOP_N = 15
MIN_KM = 60  # Hamilton–Tauranga (the largest flow, Waikato–Bay of Plenty) are 79 km apart on the map
PARTNERS = 5
KT_PER_MT = 1000.0
# Path costs per hex step: motorway, state highway, rail, ferry, cross-country land, water.
STEP_COST = {"motorway": 1.0, "state_highway": 1.2, "rail": 1.6, "ferry": 2.0, "land": 4.0, "water": 10.0}

RULE = (f"The {TOP_N} largest freight flows by tonnes between different zones of the National Freight Demand Study "
        "2017/18 (13 regions, plus Tasman, Nelson and Marlborough, which the study reports as one zone), both "
        f"directions summed, between zones whose anchor cities are at least {MIN_KM} km apart. Tonnes are the "
        "study's modelled estimates for the year to June 2018 (≈), printed in million tonnes to one decimal place, "
        "so a flow is known to ±50,000 tonnes and a mode share under about 0.05 million tonnes shows as 0. The "
        "study has no value (NZ$) and no tonne-km by region pair.")
PATH_NOTE = ("The study gives a flow's origin and destination regions, not its route: the drawn line follows mapped "
             "roads, rail and the Cook Strait ferry between the two regions' largest urban areas as a drawing aid, "
             "not the way the goods travel.")


# ------------------------------------------------------------------ zones


def build_zones(src: dict, world: dict, web_world: dict, cities: list[dict]) -> dict:
    """Zones keyed by id, with cities, TA count and anchor."""
    grid = HexGrid(**world["grid"])
    owner, ta = world["owner"], world["ta"]
    abbrs = [r["abbr"] for r in web_world["regions"]]
    zone_of_region = {r: z["id"] for z in src["zones"] for r in z["regions"]}
    zones = {z["id"]: {"id": z["id"], "kind": "region" if len(z["regions"]) == 1 else "region_group",
                       "name": z["name"], "short": z["name"] if len(z["regions"]) == 1 else "Tasman–Nelson–Marlborough",
                       "regions": list(z["regions"]), "cities": [], "tas": 0, "anchor": None}
             for z in src["zones"]}

    for c in sorted(cities, key=lambda c: (-(c.get("population") or 0), c["id"])):
        regs = c.get("regions") or []
        z = zone_of_region.get(regs[0]) if regs else None
        if z:
            zones[z]["cities"].append(c["id"])

    cells_of = defaultdict(list)
    ta_cells = defaultdict(lambda: defaultdict(int))
    for i, o in enumerate(owner):
        if o < 0:
            continue
        z = zone_of_region.get(abbrs[o])
        if z:
            cells_of[z].append(i)
        if ta[i] >= 0:
            ta_cells[ta[i]][z] += 1
    for t, by_zone in ta_cells.items():
        z = max(by_zone, key=lambda k: (by_zone[k], k or ""))
        if z:
            zones[z]["tas"] += 1

    by_id = {c["id"]: c for c in cities}
    for zid, z in zones.items():
        if z["cities"]:
            c = by_id[z["cities"][0]]
            z["anchor"] = {"cell": c["cell"], "x": c["x"], "y": c["y"], "city": c["id"]}
        elif cells_of.get(zid):
            cells = cells_of[zid]
            pts = [grid.center(*grid.col_row(i)) for i in cells]
            mx, my = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
            cell = min(cells, key=lambda i: (math.dist(grid.center(*grid.col_row(i)), (mx, my)), i))
            x, y = grid.center(*grid.col_row(cell))
            z["anchor"] = {"cell": cell, "x": round(x, 1), "y": round(y, 1), "city": None}
    return zones


# ------------------------------------------------------------------ paths


def link_costs(infra: dict | None) -> dict:
    cost = {}
    if not infra:
        return cost
    rail_ids = [t["id"] for t in infra.get("rail_tiers", [])]
    road_ids = [c["id"] for c in infra.get("road_classes", [])]
    for a, b, t, *_ in infra.get("rail", []):
        kind = rail_ids[t] if t < len(rail_ids) else "rail"
        cost[(a, b)] = STEP_COST["ferry"] if kind == "ferry" else STEP_COST["rail"]
    for a, b, cls, *_ in infra.get("roads", []):
        kind = road_ids[cls] if cls < len(road_ids) else "state_highway"
        cost[(a, b)] = min(cost.get((a, b), 99.0), STEP_COST.get(kind, STEP_COST["state_highway"]))
    return cost


def shortest_path(grid: HexGrid, owner: list, links: dict, src: int, dst: int) -> list[int]:
    """Cheapest chain of neighbouring cells from src to dst (Dijkstra with an A* bound)."""
    tx, ty = grid.center(*grid.col_row(dst))
    step_km = math.sqrt(3) * grid.radius

    def h(c):
        x0, y0 = grid.center(*grid.col_row(c))
        return math.hypot(tx - x0, ty - y0) / step_km * STEP_COST["motorway"]

    best, prev = {src: 0.0}, {}
    heap = [(h(src), 0.0, src)]
    while heap:
        _, d, c = heapq.heappop(heap)
        if c == dst:
            break
        if d > best.get(c, math.inf):
            continue
        for n in grid.neighbours(c):
            step = links.get((c, n) if c < n else (n, c))
            if step is None:
                step = STEP_COST["land"] if owner[n] >= 0 else STEP_COST["water"]
            nd = d + step
            if nd < best.get(n, math.inf):
                best[n] = nd
                prev[n] = c
                heapq.heappush(heap, (nd + h(n), nd, n))
    if dst not in best:
        return []
    path = [dst]
    while path[-1] != src:
        path.append(prev[path[-1]])
    return path[::-1]


# ------------------------------------------------------------------ flows


def pair_flows(src: dict) -> dict[tuple[str, str], dict]:
    """Unordered zone pairs → {"all": m t, "modes": {mode: m t}} (both directions summed, as printed)."""
    ids = [z["id"] for z in src["zones"]]
    t = src["tables"]
    out = {}
    for i, a in enumerate(ids):
        for j, b in enumerate(ids):
            if j <= i:
                continue
            out[(a, b)] = {"all": t["all"][i][j] + t["all"][j][i],
                           "modes": {m["id"]: t[m["id"]][i][j] + t[m["id"]][j][i] for m in src["modes"]}}
    return out


def shares(modes: dict[str, float]) -> dict[str, float] | None:
    tot = sum(modes.values())
    if tot <= 0:
        return None
    s = {m: round(v / tot, 4) for m, v in modes.items()}
    top = max(s, key=lambda m: (s[m], m))
    s[top] = round(s[top] + 1 - sum(s.values()), 4)  # rounding residue to the largest share: sums to 1
    return s


def build() -> None:
    world = load_interim("_world")
    web_world = json.loads((WEB_DATA / "world.json").read_text())
    grid, owner = HexGrid(**world["grid"]), world["owner"]
    try:
        payload = load_interim_payload("mot_freight")
    except FileNotFoundError:
        print("    NOTE: mot_freight is not processed (run: fetch mot_freight; process mot_freight); "
              "trade.json not built, the app hides the layer")
        return
    src = payload["data"]
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    ipath = WEB_DATA / "infrastructure.json"
    infra = json.loads(ipath.read_text()) if ipath.exists() else None

    zones = build_zones(src, world, web_world, cities)
    flows = pair_flows(src)
    mode_ids = [m["id"] for m in src["modes"]]

    cands, near = [], []
    for (a, b), f in flows.items():
        za, zb = zones[a]["anchor"], zones[b]["anchor"]
        if not za or not zb or f["all"] <= 0:
            continue
        dist = math.dist((za["x"], za["y"]), (zb["x"], zb["y"]))
        if dist < MIN_KM:
            near.append((f["all"], dist, a, b))
            continue
        cands.append((f["all"], dist, a, b, f))
    cands.sort(key=lambda t: (-t[0], t[2], t[3]))
    # Flows left out only for being too close, that would otherwise have made the list: named in the rule.
    floor = cands[TOP_N - 1][0] if len(cands) >= TOP_N else 0
    dropped = sorted((n for n in near if n[0] >= floor), key=lambda t: (-t[0], t[2], t[3]))
    rule = RULE + (" Left out for being under that distance: " + "; ".join(
        f"{zones[a]['name']} – {zones[b]['name']} ({mt:.1f} million tonnes, anchors {d:.0f} km apart)"
        for mt, d, a, b in dropped) + "." if dropped else " No flow large enough for the list was left out for "
        "being under that distance.")

    links = link_costs(infra)
    routes = []
    for rank, (mt, dist, a, b, f) in enumerate(cands[:TOP_N], 1):
        s = shares(f["modes"])
        path = shortest_path(grid, owner, links, zones[a]["anchor"]["cell"], zones[b]["anchor"]["cell"])
        routes.append({
            "a": a, "b": b, "rank": rank,
            "tonnes_k": round(mt * KT_PER_MT, 1), "tkm_m": None, "value_mnzd": None, "approx": True,
            "modes": s, "top_mode": max(s, key=lambda m: (s[m], m)) if s else None, "top_commodity": None,
            "dist_km": round(dist),
            "path": path,
        })

    # Each zone's leading partners (either direction, all modes) and its totals.
    ids = [z["id"] for z in src["zones"]]
    t_all = src["tables"]["all"]
    for i, zid in enumerate(ids):
        ps = []
        for j, other in enumerate(ids):
            if i == j:
                continue
            key = (zid, other) if i < j else (other, zid)
            v = flows[key]["all"]
            if v > 0:
                ms = flows[key]["modes"]
                ps.append([other, round(v * KT_PER_MT, 1), max(mode_ids, key=lambda m: (ms[m], m))])
        ps.sort(key=lambda p: (-p[1], p[0]))
        zones[zid]["partners"] = ps[:PARTNERS]
        zones[zid]["totals_tonnes_k"] = {
            "within": round(t_all[i][i] * KT_PER_MT, 1),
            "other_zones": round((sum(t_all[i]) - t_all[i][i] + sum(r[i] for r in t_all) - t_all[i][i]) * KT_PER_MT, 1),
        }

    summ = src["summary"]
    doc = {
        "version": 1,
        "vintage": payload["vintage"],
        "year": 2018,
        "period": "year to June 2018 (2017/18)",
        "sources": ["mot_freight"],
        "rule": rule,
        "path_note": PATH_NOTE,
        "approx": True,
        "units": {"tonnes_k": "thousand tonnes", "tkm_m": "million tonne-km"},
        "modes": src["modes"],
        "commodities": {},
        # As printed in the study's tables (grand totals); inter-regional = the printed all-modes total less the
        # sum of the printed within-zone cells.
        "national_tonnes_k": {"total": round(summ["printed_total_m"]["all"] * KT_PER_MT, 1),
                              "inter_regional": round((summ["printed_total_m"]["all"] - summ["within_m"]) * KT_PER_MT, 1),
                              "by_mode": {m: round(summ["printed_total_m"][m] * KT_PER_MT, 1)
                                          for m in mode_ids}},
        "zones": sorted(zones.values(), key=lambda z: z["id"]),
        "routes": routes,
    }
    write_web("trade.json", doc)
    top = routes[0] if routes else None
    print(f"    {len(zones)} zones, {len(cands)} pairs ≥ {MIN_KM} km, {len(routes)} routes"
          + (f"; #1 {zones[top['a']]['short']} – {zones[top['b']]['short']} {top['tonnes_k'] / 1e3:.1f} m t" if top else ""))


# ------------------------------------------------------------------ check


def check(web_dir: Path) -> list[tuple[str, str]]:
    path = Path(web_dir) / "trade.json"
    if not path.exists():
        return [("NOTE", "trade.json not built (optional: it needs the mot_freight source; run: build trade --deps)")]
    out = []
    doc = json.loads(path.read_text())
    for k in ("version", "vintage", "year", "sources", "rule", "path_note", "units", "modes", "commodities",
              "national_tonnes_k", "zones", "routes"):
        if k not in doc:
            out.append(("FAIL", f"trade.json lacks '{k}'"))
    if out:
        return out
    if doc["version"] != 1:
        out.append(("FAIL", f"trade.json version {doc['version']!r} (expected 1)"))
    wpath = Path(web_dir) / "world.json"
    world = json.loads(wpath.read_text()) if wpath.exists() else None
    grid = HexGrid(world["grid"]["radius"], world["grid"]["cols"], world["grid"]["rows"]) \
        if world and "grid" in world else None
    owner = (world or {}).get("owner") or []
    region_abbrs = {r["abbr"] for r in (world or {}).get("regions") or [] if isinstance(r, dict)}
    cpath = Path(web_dir) / "cities.json"
    city_ids = {c["id"] for c in json.loads(cpath.read_text())} if cpath.exists() else None

    zones, probs = {}, []
    for z in doc["zones"]:
        for k in ("id", "kind", "name", "short", "regions", "cities", "tas", "anchor", "partners", "totals_tonnes_k"):
            if k not in z:
                probs.append(f"zone {z.get('id')} lacks {k}")
        zones[z.get("id")] = z
        if z.get("kind") not in ("region", "region_group"):
            probs.append(f"zone {z.get('id')} kind {z.get('kind')!r}")
        if region_abbrs and any(r not in region_abbrs for r in z.get("regions") or []):
            probs.append(f"zone {z.get('id')} lists unknown regions")
        if "CIT" in (z.get("regions") or []):
            probs.append(f"zone {z.get('id')} includes the Chatham Islands (off-network)")
        a = z.get("anchor")
        if a is not None and grid is not None:
            c = a.get("cell")
            if not isinstance(c, int) or not 0 <= c < grid.size or (owner and owner[c] < 0):
                probs.append(f"zone {z.get('id')} anchor cell {c!r} is not NZ land")
        if city_ids is not None and any(c not in city_ids for c in z.get("cities") or []):
            probs.append(f"zone {z.get('id')} lists unknown cities")
    if len(zones) != len(doc["zones"]):
        probs.append("duplicate zone ids")
    if probs:
        out.append(("FAIL", f"trade.json zones: {len(probs)} problems, e.g. {probs[:3]}"))
    else:
        out.append(("PASS", f"trade.json zones: {len(zones)} zones, {sum(1 for z in zones.values() if z['anchor'])} "
                            "anchored"))

    mode_ids = {m["id"] for m in doc["modes"]}
    probs, ranks, pairs = [], [], set()
    for r in doc["routes"]:
        a, b = zones.get(r.get("a")), zones.get(r.get("b"))
        if a is None or b is None or r.get("a") == r.get("b"):
            probs.append(f"route {r.get('rank')}: unknown or same zone")
            continue
        pairs.add(tuple(sorted((r["a"], r["b"]))))
        ranks.append(r.get("rank"))
        if not isinstance(r.get("tonnes_k"), (int, float)) or r["tonnes_k"] <= 0:
            probs.append(f"route {r['rank']}: tonnes_k must be positive")
        if not isinstance(r.get("dist_km"), (int, float)) or r["dist_km"] < 0:
            probs.append(f"route {r['rank']}: dist_km {r.get('dist_km')!r}")
        if r.get("value_mnzd") is not None:
            probs.append(f"route {r['rank']}: value_mnzd must be null (the study has no value)")
        if r.get("top_mode") is not None and r["top_mode"] not in mode_ids:
            probs.append(f"route {r['rank']}: unknown top mode")
        m = r.get("modes")
        if m is not None:
            if set(m) - mode_ids:
                probs.append(f"route {r['rank']}: unknown mode")
            elif abs(sum(m.values()) - 1) > 0.01:
                probs.append(f"route {r['rank']}: mode shares sum to {sum(m.values()):.3f}")
        if r.get("top_commodity") is not None and r["top_commodity"] not in doc["commodities"]:
            probs.append(f"route {r['rank']}: commodity {r['top_commodity']} not named")
        p = r.get("path")
        if p is not None and grid is not None:
            if not p or (a["anchor"] and p[0] != a["anchor"]["cell"]) or (b["anchor"] and p[-1] != b["anchor"]["cell"]):
                probs.append(f"route {r['rank']}: path does not join the anchors")
            elif any(v not in grid.neighbours(u) for u, v in zip(p, p[1:])):
                probs.append(f"route {r['rank']}: path steps are not neighbours")
    if ranks != list(range(1, len(ranks) + 1)):
        probs.append("ranks are not 1..N in order")
    vals = [r["tonnes_k"] for r in doc["routes"] if isinstance(r.get("tonnes_k"), (int, float))]
    if vals != sorted(vals, reverse=True):
        probs.append("routes are not sorted by tonnes")
    if len(pairs) != len(doc["routes"]):
        probs.append("duplicate zone pairs")
    if probs:
        out.append(("FAIL", f"trade.json routes: {len(probs)} problems, e.g. {probs[:3]}"))
    elif doc["routes"]:
        top = doc["routes"][0]
        out.append(("PASS", f"trade.json routes: {len(doc['routes'])} routes, {sum(vals) / 1e3:,.1f} m tonnes in all; "
                            f"#1 {zones[top['a']]['short']} – {zones[top['b']]['short']} {top['tonnes_k'] / 1e3:,.1f} m t"))
    else:
        out.append(("WARN", "trade.json has no routes"))
    size = path.stat().st_size
    if size > 300_000:
        out.append(("WARN", f"trade.json is {size / 1e3:.0f} kB (eager files should stay under ~300 kB)"))
    return out
