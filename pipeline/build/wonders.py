"""Wonders: national parks, Great Walks, universities and a few Heritage New Zealand Category 1 places, each picked
by a rule published in the file.

* national_park: all 13 national parks (DOC NaPALIS, constituted under s 4 of the National Parks Act 1980), placed at
  the pole of inaccessibility of the park's outline and ranked by area. UNESCO World Heritage parks carry a flag.
* great_walk: the 5 Great Walks with the most bednights booked in DOC's latest season (bednights are not walkers).
* university: all 8 universities at their main campus, ranked by students enrolled (Education Counts), if published.
* heritage: a curated list (12) of Category 1 historic places, chosen from the Wikidata extract of the Heritage New
  Zealand List and verified against the List; ranked alphabetically, not by importance.

Writes web/data/wonders.json (loaded eagerly; a few tens of kB).
"""

from __future__ import annotations

import heapq
import json
import math
import re
from collections import Counter
from pathlib import Path

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "world.json", "cities.json", "statsnz_boundaries", "doc_conservation_land", "doc_great_walks",
            "doc_walks", "universities", "wikidata_hnzpt"]
PRODUCES = ["wonders.json"]
SOURCES = ["doc_conservation_land", "doc_great_walks", "doc_walks", "universities", "wikidata_hnzpt"]

N_PARKS, N_WALKS, N_UNIVERSITIES, MAX_HERITAGE, MAX_HERITAGE_PER_TA = 13, 5, 8, 12, 2
PLACE_RINGS = 2           # a site off land snaps to the nearest land hex within this many rings
JITTER_R = (0.2, 0.4, 0.8, 1.6)  # × hex radius: probe distances for the TA of a point just outside every TA polygon
POLE_PRECISION_KM = 0.5   # pole of inaccessibility search precision
MIN_PARK_CELLS_KM2 = 5.0  # parks of at least this area list the hexes whose centre they cover

# UNESCO World Heritage areas (whc.unesco.org 421, 551): DOC NaPALIS id → (inscribed name, park name as DOC writes it).
UNESCO = {
    2793719: ("Tongariro National Park", "Tongariro National Park"),
    2801633: ("Te Wāhipounamu – South West New Zealand", "Fiordland National Park"),
    2801099: ("Te Wāhipounamu – South West New Zealand", "Mount Aspiring National Park"),
    2805070: ("Te Wāhipounamu – South West New Zealand", "Aoraki/Mount Cook National Park"),
    2805330: ("Te Wāhipounamu – South West New Zealand", "Westland National Park/Tai Poutini National Park"),
}

KINDS = {"natural", "recreation", "university", "landmark"}
ID_RE = {"national_park": re.compile(r"^doc-\d+$"), "great_walk": re.compile(r"^gw-[a-z0-9-]+$"),
         "university": re.compile(r"^uni-[a-z0-9-]+$"), "heritage": re.compile(r"^hnz-\d+$")}
RULE_ORDER = ["national_park", "great_walk", "university", "heritage"]
SNAP_TEXT = (f"x/y is the true position; a point on a water hex keeps it, and only its hex (`cell`) moves to the "
             f"nearest land hex within {PLACE_RINGS} rings, so the icon can sit up to one hex from x/y.")
FORBIDDEN = re.compile(r"marae|urup[āa]|wharenui|w[āa]hi\s+t|t[ūu]puna|\bp[āa]\b|\biwi\b", re.I)


# --- geometry ---------------------------------------------------------------------------------------------


def signed_area(ring: list[tuple[float, float]]) -> float:
    s = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        s += x0 * y1 - x1 * y0
    return s / 2


def rings_area_km2(rings: list[list[tuple[float, float]]]) -> float:
    """Area of projected even-odd rings (GeoJSON order: outer rings counter-clockwise, holes clockwise)."""
    return abs(sum(signed_area(r) for r in rings))


def _seg_dist2(px, py, ax, ay, bx, by) -> float:
    dx, dy = bx - ax, by - ay
    if dx or dy:
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
        ax, ay = ax + t * dx, ay + t * dy
    return (px - ax) ** 2 + (py - ay) ** 2


def pole_of_inaccessibility(rings: list[list[tuple[float, float]]], precision: float = POLE_PRECISION_KM):
    """The point inside the (even-odd) rings farthest from any edge, to within `precision` (polylabel). Returns
    (x, y, distance to the nearest edge)."""
    shape = Shape(rings)
    segs = [(r[i - 1], r[i]) for r in shape.rings for i in range(len(r))]

    def dist(x, y):
        d = min(_seg_dist2(x, y, a[0], a[1], b[0], b[1]) for a, b in segs) ** 0.5
        return d if shape.contains(x, y) else -d

    x0, y0, x1, y1 = shape.bbox
    size = min(x1 - x0, y1 - y0)
    if size <= 0:
        return x0, y0, 0.0
    h = size / 2
    heap = []

    def push(cx, cy, ch):
        d = dist(cx, cy)
        heapq.heappush(heap, (-(d + ch * math.sqrt(2)), cx, cy, ch, d))

    x = x0
    while x < x1:
        y = y0
        while y < y1:
            push(x + h, y + h, h)
            y += size
        x += size
    # start from the area-weighted centroid of the largest ring (often inside), else the bbox centre
    big = max(shape.rings, key=lambda r: abs(signed_area(r)))
    a = signed_area(big) or 1e-9
    cx = sum((p[0] + q[0]) * (p[0] * q[1] - q[0] * p[1]) for p, q in zip(big, big[1:] + big[:1])) / (6 * a)
    cy = sum((p[1] + q[1]) * (p[0] * q[1] - q[0] * p[1]) for p, q in zip(big, big[1:] + big[:1])) / (6 * a)
    best = (cx, cy, dist(cx, cy))
    mid = ((x0 + x1) / 2, (y0 + y1) / 2)
    dm = dist(*mid)
    if dm > best[2]:
        best = (mid[0], mid[1], dm)
    while heap:
        neg_max, cx, cy, ch, d = heapq.heappop(heap)
        if d > best[2]:
            best = (cx, cy, d)
        if -neg_max - best[2] <= precision:
            continue
        ch /= 2
        for sx in (-ch, ch):
            for sy in (-ch, ch):
                push(cx + sx, cy + sy, ch)
    return best


# --- placing a site -----------------------------------------------------------------------------------------


class Locator:
    """lon/lat → map km, NZ land hex, TA, region (ISO suffix) and FUA (city id)."""

    def __init__(self, world: dict, world_json: dict, cities: list[dict], bounds: dict):
        self.proj = MapProjection(**world["projection"])
        self.grid = HexGrid(**world["grid"])
        self.owner = world["owner"]
        self.cell_ta = world["ta"]
        self.ta_codes = world["tas"]
        self.region_codes = world["regions"]
        abbr = {r["code"]: r["abbr"] for r in world_json.get("regions") or []}
        self.abbr = abbr
        self.ta_set = {t["code"] for t in world_json.get("tas") or []} or set(self.ta_codes)
        self.fua_of = {c: city["id"] for city in cities for c in city.get("footprint") or []}
        self.ta_ids, ta_shapes = [], []
        for t in bounds["tas"]:
            if t["code"] in self.ta_set:
                self.ta_ids.append(t["code"])
                ta_shapes.append(Shape([[self.proj(lon, lat) for lon, lat in r] for r in t["rings"]]))
        self.ta_index = ShapeIndex(ta_shapes, 50.0)
        self.rc_ids, rc_shapes = [], []
        for r in bounds["regions"]:
            if r["code"] in abbr:
                self.rc_ids.append(r["code"])
                rc_shapes.append(Shape([[self.proj(lon, lat) for lon, lat in ring] for ring in r["rings"]]))
        self.rc_index = ShapeIndex(rc_shapes, 50.0)

    def land_cell(self, x: float, y: float, rings: int = PLACE_RINGS) -> int:
        cell = self.grid.cell_at(x, y)
        if cell < 0:
            return -1
        if self.owner[cell] >= 0:
            return cell
        seen, frontier = {cell}, [cell]
        for _ in range(rings):
            ring = [n for c in frontier for n in self.grid.neighbours(c) if n not in seen]
            seen.update(ring)
            land = [n for n in ring if self.owner[n] >= 0]
            if land:
                return min(land, key=lambda n: _d2(self.grid.center(*self.grid.col_row(n)), (x, y)))
            frontier = ring
        return -1

    def _probe(self, index: ShapeIndex, ids: list[str], x: float, y: float) -> str | None:
        k = index.locate(x, y)
        if k >= 0:
            return ids[k]
        r = self.grid.radius
        for f in JITTER_R:
            d = f * r
            for dx, dy in ((d, 0), (-d, 0), (0, d), (0, -d), (d, d), (-d, d), (d, -d), (-d, -d)):
                k = index.locate(x + dx, y + dy)
                if k >= 0:
                    return ids[k]
        return None

    def ta_at(self, x: float, y: float, cell: int) -> str | None:
        ta = self._probe(self.ta_index, self.ta_ids, x, y)
        if ta is None and cell >= 0 and self.cell_ta[cell] >= 0:
            ta = self.ta_codes[self.cell_ta[cell]]
        return ta

    def region_at(self, x: float, y: float, cell: int) -> str | None:
        rc = self._probe(self.rc_index, self.rc_ids, x, y)
        if rc is None and cell >= 0 and self.owner[cell] >= 0:
            rc = self.region_codes[self.owner[cell]]
        return self.abbr.get(rc) if rc else None

    def settle(self, x: float, y: float, cell: int) -> tuple[float, float]:
        """The true position, rounded. A site whose point falls on a water hex keeps its x/y; only `cell` is snapped
        to the nearest land hex (as in infrastructure.json)."""
        return round(x, 1), round(y, 1)

    def place_xy(self, x: float, y: float) -> dict | None:
        cell = self.land_cell(x, y)
        if cell < 0:
            return None
        xs, ys = self.settle(x, y, cell)
        return {"x": xs, "y": ys, "cell": cell, "ta": self.ta_at(x, y, cell), "fua": self.fua_of.get(cell),
                "region": self.region_at(x, y, cell)}

    def place(self, lon: float, lat: float) -> dict | None:
        return self.place_xy(*self.proj(lon, lat))

    def covered_cells(self, shape: Shape) -> list[int]:
        g, out = self.grid, []
        x0, y0, x1, y1 = shape.bbox
        dy = 1.5 * g.radius
        for row in range(max(0, int(y0 / dy) - 1), min(g.rows, int(y1 / dy) + 2)):
            for col in range(g.cols):
                cx, cy = g.center(col, row)
                if x0 <= cx <= x1 and y0 <= cy <= y1 and shape.contains(cx, cy):
                    idx = g.index(col, row)
                    if self.owner[idx] >= 0:
                        out.append(idx)
        return sorted(out)


def _d2(a, b) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


# --- the four rules -------------------------------------------------------------------------------------------


def parks(loc: Locator, doc: dict) -> tuple[list[dict], list[str]]:
    out, notes = [], []
    for p in doc["parks"]:
        rings = [[loc.proj(lon, lat) for lon, lat in r] for r in p["rings"]]
        computed = rings_area_km2(rings)
        area, estimated = (p["area_km2"], False) if p.get("area_km2") else (round(computed, 1), True)
        if not estimated and computed:
            notes.append(f"{p['short']} {computed / area:.3f}")
        x, y, _ = pole_of_inaccessibility(rings)
        pos = loc.place_xy(x, y)
        if pos is None:
            raise RuntimeError(f"{p['name']}: pole of inaccessibility is off the map")
        cells = loc.covered_cells(Shape(rings)) if area >= MIN_PARK_CELLS_KM2 else []
        un = UNESCO.get(p["napalis_id"])
        if un and un[1] != p["name"]:
            raise RuntimeError(f"UNESCO table names {un[1]!r} but NaPALIS {p['napalis_id']} is {p['name']!r}")
        out.append({"id": f"doc-{p['napalis_id']}", "name": p["name"].split(" (formerly")[0], "short": p["short"],
                    "kind": "natural", "rule": "national_park", "rank": None,
                    "metrics": {"area_km2": area, "area_estimated": estimated},
                    "unesco": un[0] if un else None, **pos, "cells": cells or None, "curated": False,
                    **({"formerly": "Egmont National Park"} if "formerly Egmont" in p["name"] else {})})
    out.sort(key=lambda w: (-w["metrics"]["area_km2"], w["name"]))
    for k, w in enumerate(out, 1):
        w["rank"] = k
    if len(out) != N_PARKS:
        raise RuntimeError(f"expected {N_PARKS} national parks, got {len(out)}")
    return out, notes


def great_walks(loc: Locator, gw: dict, anchors: dict) -> list[dict]:
    season = gw["latest_season"]
    ranked = sorted((w for w in gw["walks"] if (w["bednights"] or {}).get(season)),
                    key=lambda w: (-w["bednights"][season], w["name"]))
    out = []
    for w in ranked[:N_WALKS]:
        a = anchors[w["slug"]]
        pos = loc.place(a["lon"], a["lat"])
        if pos is None:
            raise RuntimeError(f"{w['name']}: map point is off the map")
        out.append({"id": f"gw-{w['slug']}", "name": w["name"], "short": w["name"].replace(" Track", ""),
                    "kind": "recreation", "rule": "great_walk", "rank": len(out) + 1,
                    "metrics": {"bednights": w["bednights"].get(season), "bednights_nz": w["bednights_nz"].get(season),
                                "bednights_intl": w["bednights_intl"].get(season),
                                "bookings": w["bookings"].get(season), "season": season},
                    "unesco": None, **pos, "cells": None, "curated": False, "position_from": f"{a['layer']}: "
                    f"{a['feature']}"})
    return out


def universities(loc: Locator, uni: dict) -> list[dict]:
    rows = sorted(uni["universities"], key=lambda u: (u["enrolment"] is None, -(u["enrolment"] or 0), u["name"]))
    out = []
    for u in rows:
        pos = loc.place(u["lon"], u["lat"])
        if pos is None:
            raise RuntimeError(f"{u['name']}: campus is off the map")
        out.append({"id": f"uni-{u['slug']}", "name": u["name"], "short": u["short"], "kind": "university",
                    "rule": "university", "rank": len(out) + 1,
                    "metrics": {"enrolment": u["enrolment"], "enrolment_year": u["enrolment_year"]},
                    "unesco": None, **pos, "cells": None, "curated": False, "wikidata": u["qid"]})
    if len(out) != N_UNIVERSITIES:
        raise RuntimeError(f"expected {N_UNIVERSITIES} universities, got {len(out)}")
    return out


def heritage(loc: Locator, hz: dict) -> list[dict]:
    out = []
    for h in hz["curated"]:
        if FORBIDDEN.search(h["listed_as"]):
            raise RuntimeError(f"curated heritage place {h['listed_as']!r} looks like a place never shown")
        pos = loc.place(h["lon"], h["lat"])
        if pos is None:
            raise RuntimeError(f"List {h['listno']}: off the map")
        out.append({"id": f"hnz-{h['listno']}", "name": h["listed_as"], "short": h["short"], "kind": "landmark",
                    "rule": "heritage", "rank": None,
                    "metrics": {"listno": h["listno"], "category": 1, "theme": h["theme"]},
                    "unesco": None, **pos, "cells": None, "curated": True, "listed_as": h["listed_as"],
                    "url": h["url"]})
    if len(out) > MAX_HERITAGE:
        raise RuntimeError(f"at most {MAX_HERITAGE} curated heritage places, got {len(out)}")
    crowded = [ta for ta, n in Counter(w["ta"] for w in out).items() if n > MAX_HERITAGE_PER_TA]
    if crowded:
        raise RuntimeError(f"more than {MAX_HERITAGE_PER_TA} curated heritage places in TA {crowded}")
    out.sort(key=lambda w: w["name"].lower())
    for k, w in enumerate(out, 1):
        w["rank"] = k
    return out


def rules(season: str, enrol_year: int | None, n_heritage: int, n_extract: int) -> list[dict]:
    return [
        {"id": "national_park", "kind": "natural", "kinds": ["natural"],
         "text": f"All {N_PARKS} national parks (constituted under section 4 of the National Parks Act 1980; DOC "
                 "Public Conservation Land, NaPALIS), ranked by area. The area is the one DOC records; Fiordland has "
                 "none, so its area is measured from DOC's outline on an equal-area projection (≈). Each park is "
                 "placed at the point of its outline farthest from any edge (pole of inaccessibility); its hexes are "
                 "those whose centre lies inside the outline. Te Urewera is not a national park (Te Urewera Act "
                 "2014). Parks inside a UNESCO World Heritage Area carry its name."},
        {"id": "great_walk", "kind": "natural", "kinds": ["recreation"], "season": season,
         "text": f"The {N_WALKS} Great Walks with the most total bednights booked in DOC huts and campsites in "
                 f"{season} (year to 30 June; DOC Great Walks booking numbers). A bednight is one person for one "
                 "night, so a three-night walker counts three times: bednights are not walkers. Each walk is placed "
                 "at DOC's point for it (a hut on the track for the Heaphy and Milford tracks)."},
        {"id": "university", "kind": "university", "kinds": ["university"],
         "text": f"All {N_UNIVERSITIES} universities, placed at their main campus's Wikidata coordinate, ranked by students "
                 + (f"enrolled during {enrol_year} (Education Counts provider summary tables: all campuses and "
                    "distance students, rounded to the nearest 5)." if enrol_year else
                    "enrolled when Education Counts publishes it; without it they are listed by name.")
                 + " There is no research-spending rank: no per-university series can be scripted. " + SNAP_TEXT},
        {"id": "heritage", "kind": "landmark", "kinds": ["landmark"], "curated": True,
         "text": f"Hand-picked by this project, not ranked by any data: {n_heritage} Category 1 historic places of "
                 "the Heritage New Zealand List / Rārangi Kōrero, chosen from the "
                 f"{n_extract:,} Category 1 places recorded on Wikidata and each verified against its List entry "
                 "(List number, Category 1, status Listed). Widely recognised places, at most two per territorial "
                 "authority, spread over both islands and over themes (missions, government, settlement, faith, "
                 "industry, engineering, the arts, homes). Listed alphabetically; positioned at the List's location. "
                 "Wāhi tapu, wāhi tūpuna, marae, pā and burial grounds are never included, and no place is picked "
                 "for its Māori cultural values: a place whose List entry mentions a wāhi tapu or wāhi tūpuna "
                 "(for example inside its extent) is rejected when the entry is read. " + SNAP_TEXT},
    ]


def build() -> None:
    world = load_interim("_world")
    world_json = json.loads((WEB_DATA / "world.json").read_text())
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    loc = Locator(world, world_json, cities, load_interim("statsnz_boundaries"))
    pk_p, gw_p, wk_p, un_p, hz_p = (load_interim_payload(n) for n in SOURCES)
    gw, uni, hz = gw_p["data"], un_p["data"], hz_p["data"]

    pk, area_notes = parks(loc, pk_p["data"])
    walks = great_walks(loc, gw, wk_p["data"]["anchors"])
    unis = universities(loc, uni)
    hnz = heritage(loc, hz)
    season = gw["latest_season"]
    total = (gw.get("total") or {}).get("bednights") or {}
    doc = {
        "version": 1,
        "vintage": {"parks": pk_p.get("vintage"), "great_walks": gw_p.get("vintage"),
                    "walk_positions": wk_p.get("vintage"), "universities": un_p.get("vintage"),
                    "heritage": hz_p.get("vintage")},
        "sources": SOURCES,
        "rules": rules(season, uni.get("enrolment_year"), len(hnz), len(hz["places"])),
        "national": {
            "national_parks": len(pk),
            "park_area_km2": round(sum(w["metrics"]["area_km2"] for w in pk), 1),
            "park_area_estimated": any(w["metrics"]["area_estimated"] for w in pk),
            "great_walks": len(gw["walks"]),
            "great_walk_bednights": total.get(season),
            "great_walk_bednights_note": "DOC's Great Walks total; it leaves out Lake Waikaremoana (managed with Te "
                                         "Uru Taumatua).",
            "great_walk_season": season,
            "universities": len(unis),
            "university_enrolment_year": uni.get("enrolment_year"),
            "heritage_category1_on_wikidata": len(hz["places"]),
        },
        "wonders": pk + walks + unis + hnz,
    }
    write_web("wonders.json", doc)
    kinds = Counter(x["rule"] for x in doc["wonders"])
    print(f"    {len(doc['wonders'])} wonders: {dict(kinds)}; recorded vs measured park area (measured / recorded): "
          + ", ".join(area_notes))


# --- check --------------------------------------------------------------------------------------------------


def _load(web_dir: Path, name: str):
    p = Path(web_dir) / name
    return json.loads(p.read_text()) if p.exists() else None


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check(web_dir) -> list[tuple[str, str]]:
    path = Path(web_dir) / "wonders.json"
    if not path.exists():
        return [("NOTE", "wonders.json not built (optional)")]
    d = json.loads(path.read_text())
    world = _load(web_dir, "world.json") or {}
    cities = _load(web_dir, "cities.json") or []
    g = world.get("grid") or {}
    n_cells = (g.get("cols") or 0) * (g.get("rows") or 0)
    owner = world.get("owner") or []
    tas = {t.get("code") for t in world.get("tas") or []}
    abbrs = {r.get("abbr") for r in world.get("regions") or []}
    city_ids = {c.get("id") for c in cities if isinstance(c, dict)}

    def cell_ok(c):
        return isinstance(c, int) and not isinstance(c, bool) and (not n_cells or 0 <= c < n_cells) and \
            (not owner or (c < len(owner) and owner[c] >= 0))

    bad = []
    if d.get("version") != 1:
        bad.append("version must be 1")
    if not isinstance(d.get("sources"), list) or not d.get("sources"):
        bad.append("sources must be a non-empty list")
    if not isinstance(d.get("vintage"), (str, dict)):
        bad.append("vintage must be a string or an object")
    rules_ = {r.get("id"): r for r in d.get("rules") or [] if isinstance(r, dict)}
    if not rules_ or not all(isinstance(r.get("text"), str) and r.get("text") and r.get("kind") in KINDS
                             and set(r.get("kinds") or [r.get("kind")]) <= KINDS for r in rules_.values()):
        bad.append("rules must each have an id, a kind, kinds and text")
    ids, ranks, order = set(), Counter(), []
    for x in d.get("wonders") or []:
        tag = f"wonder {x.get('id')!r}"
        rule = x.get("rule")
        order.append(rule)
        if not isinstance(x.get("id"), str) or x["id"] in ids:
            bad.append(f"{tag}: missing or duplicate id")
        ids.add(x.get("id"))
        if rule in ID_RE and isinstance(x.get("id"), str) and not ID_RE[rule].match(x["id"]):
            bad.append(f"{tag}: id does not match the {rule} format")
        r = rules_.get(rule)
        if r is None or x.get("kind") not in (r.get("kinds") or [r.get("kind")]):
            bad.append(f"{tag}: unknown rule or kind not allowed by its rule")
        if not isinstance(x.get("rank"), int) or isinstance(x.get("rank"), bool) or x["rank"] < 1:
            bad.append(f"{tag}: rank must be an int >= 1")
        ranks[(rule, x.get("rank"))] += 1
        if not isinstance(x.get("name"), str) or not isinstance(x.get("short"), str):
            bad.append(f"{tag}: name/short missing")
        m = x.get("metrics")
        if not isinstance(m, dict):
            bad.append(f"{tag}: metrics must be an object")
            m = {}
        if not cell_ok(x.get("cell")) or not _is_num(x.get("x")) or not _is_num(x.get("y")):
            bad.append(f"{tag}: bad cell/x/y")
        if x.get("cells") is not None and (not x["cells"] or not all(cell_ok(c) for c in x["cells"])):
            bad.append(f"{tag}: cells must be null or a non-empty list of NZ land cells")
        if x.get("ta") is not None and tas and x["ta"] not in tas:
            bad.append(f"{tag}: ta not in world.json")
        if abbrs and x.get("region") not in abbrs:
            bad.append(f"{tag}: region not in world.json")
        if x.get("fua") is not None and city_ids and x["fua"] not in city_ids:
            bad.append(f"{tag}: fua not in cities.json")
        if not isinstance(x.get("curated"), bool) or x["curated"] != bool((r or {}).get("curated")):
            bad.append(f"{tag}: curated must match its rule")
        if x.get("unesco") is not None and (rule != "national_park" or not isinstance(x["unesco"], str)):
            bad.append(f"{tag}: unesco is a park's World Heritage name or null")
        for k in ("area_km2", "bednights", "bednights_nz", "bednights_intl", "bookings", "enrolment"):
            if m.get(k) is not None and not (_is_num(m[k]) and m[k] > 0):
                bad.append(f"{tag}: metrics.{k} must be > 0 or null")
        if rule == "national_park" and not (_is_num(m.get("area_km2")) and isinstance(m.get("area_estimated"), bool)):
            bad.append(f"{tag}: a park needs area_km2 and area_estimated")
        if rule == "great_walk" and not isinstance(m.get("season"), str):
            bad.append(f"{tag}: a Great Walk needs its season")
        if rule == "heritage":
            n = m.get("listno")
            if not (isinstance(n, int) and m.get("category") == 1 and x.get("url") == f"https://www.heritage.org.nz/list/{n}"
                    and isinstance(x.get("listed_as"), str)):
                bad.append(f"{tag}: heritage needs listno, category 1, listed_as and the List url")
            if FORBIDDEN.search(f"{x.get('name')} {x.get('listed_as')}"):
                bad.append(f"{tag}: names a place that is never shown (wāhi tapu, marae, pā, urupā)")
    dup = [k for k, v in ranks.items() if v > 1]
    if dup:
        bad.append(f"duplicate ranks within a rule: {dup[:3]}")
    seq = [RULE_ORDER.index(r) for r in order if r in RULE_ORDER]
    if seq != sorted(seq):
        bad.append("wonders must be in rule order: national_park, great_walk, university, heritage")
    out = [("FAIL", f"wonders.json: {m}") for m in bad[:12]]
    if len(bad) > 12:
        out.append(("FAIL", f"wonders.json: … and {len(bad) - 12} more problems"))
    size = path.stat().st_size
    out.append(("WARN" if size > 300_000 else "PASS", f"wonders.json {size / 1e3:.0f} kB (eager budget ~300 kB)"))
    w = d.get("wonders") or []
    by_rule = Counter(x.get("rule") for x in w)
    if not bad:
        out.append(("PASS", f"wonders.json: {len(w)} wonders ({', '.join(f'{v} {k}' for k, v in by_rule.items())}); "
                            f"{sum(1 for x in w if x.get('unesco'))} parks in UNESCO World Heritage areas; "
                            f"{sum(1 for x in w if x.get('fua'))} in a city footprint"))
    expect = {"national_park": N_PARKS, "great_walk": N_WALKS, "university": N_UNIVERSITIES}
    for k, n in expect.items():
        if by_rule.get(k, 0) != n:
            out.append(("WARN", f"wonders.json: {by_rule.get(k, 0)} {k} wonders (rule says {n})"))
    if by_rule.get("heritage", 0) > MAX_HERITAGE:
        out.append(("WARN", f"wonders.json: {by_rule['heritage']} heritage places (at most {MAX_HERITAGE})"))
    if not 20 <= len(w) <= 45:
        out.append(("WARN", f"wonders.json: {len(w)} wonders (expected about 20-45)"))
    est = [x.get("short") for x in w if (x.get("metrics") or {}).get("area_estimated")]
    if est:
        out.append(("NOTE", f"wonders.json: park area measured from the outline (≈): {', '.join(est)}"))
    return out
