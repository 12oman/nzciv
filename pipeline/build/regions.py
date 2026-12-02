"""Regions: the 16 regions + the Chatham Islands, with the same economic profile as a city, ranks and a label anchor
(DATA_CONTRACTS regions.json; was states.py in usaciv).

Economic values are the published regional rows: population, labour force, workers by industry and medians from the
2023 Census place summaries (RC rows), GDP from Stats NZ regional GDP (YE March 2024, the latest year with industry
detail; Tasman and Nelson, published together, are split by employee counts and flagged ≈). `gdp_parts` gives, per
region and industry, the FUA parts and the rest (cities.py apportions them; check asserts they add up to the
published values). Growth is census 2023 ÷ 2018 (D5.10); `pop_series` is the subnational population estimates at
30 June 2023–2026. The Chatham Islands are on the map but unranked, with no GDP (no published series).

Ranks are among the 16 ranked regions (1 = largest). The label anchor is the region's "pole of inaccessibility" on the
hex map (the hex farthest from the border, by hex steps, or one nearly as deep that fits a bigger name), turned along
the region's long axis when that helps, and sized to fit the run of the region's own hexes through the anchor.
`size` assumes ~0.6 em per character and is clamped to MIN_LABEL_KM .. MAX_LABEL_KM; for small regions (Nelson) the
minimum can exceed the region, so the frontend should still clamp or hide those labels. Also land-cover shares over
the region's hexes and the MW of the power stations mapped in resources.json (only the sites above each type's
threshold, so not the region's total capacity; null until resources.json has MW types, M5).
"""

from __future__ import annotations

import json
import math
from collections import deque

from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web
from . import growth as G
from .resources import energy_threshold_text
from .yields import GDP_LINES, YIELDS, economy, gdp_profile, published_economy

REQUIRES = ["_world", "world.json", "place_summaries", "statsnz_spe", "_gdp", "cities.json", "resources.json"]
PRODUCES = ["regions.json"]

CHATHAMS = "99"
CHATHAMS_TA = "067"  # Stats NZ has no Chathams region row in the population estimates; TA 067 is the same area


def label_range(radius_km: float) -> tuple[float, float]:
    """Suggested font height range in map km: max(2.5 R, 6) .. 60 (Nelson needs ≈ 6 km, Canterbury ≈ 60 km)."""
    return max(2.5 * radius_km, 6.0), 60.0


def label_anchor(grid: HexGrid, owner: list[int], s: int, name: str) -> dict | None:
    """{x, y, angle, size} for region index `s`, or None if it owns no hex.

    angle: degrees, clockwise on screen (y down), in (-90, 90]. size: suggested font height in map km.
    """
    min_km, max_km = label_range(grid.radius)
    cells = [i for i, o in enumerate(owner) if o == s]
    if not cells:
        return None
    # Multi-source BFS from the border hexes inward.
    dist = {}
    queue = deque()
    for c in cells:
        nb = grid.neighbours(c)
        if len(nb) < 6 or any(owner[n] != s for n in nb):
            dist[c] = 0
            queue.append(c)
    while queue:
        c = queue.popleft()
        for n in grid.neighbours(c):
            if owner[n] == s and n not in dist:
                dist[n] = dist[c] + 1
                queue.append(n)
    pts = {c: grid.center(*grid.col_row(c)) for c in cells}
    mx = sum(p[0] for p in pts.values()) / len(cells)
    my = sum(p[1] for p in pts.values()) / len(cells)

    # Principal axis of the hex centres. Labels stay horizontal unless tilting them
    # along a clearly elongated region (at most 45°) allows a much bigger name.
    sxx = sum((p[0] - mx) ** 2 for p in pts.values())
    syy = sum((p[1] - my) ** 2 for p in pts.values())
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts.values())
    theta = 0.5 * math.atan2(2 * sxy, sxx - syy)  # (-90°, 90°], clockwise on screen
    angles = [0.0] + ([theta] if 1 <= abs(math.degrees(theta)) <= 45 else [])
    step = grid.radius / 4

    def reach(x: float, y: float, ux: float, uy: float) -> float:
        """Distance (km) from (x, y) along (ux, uy) before leaving the region's hexes."""
        t = 0.0
        while True:
            c = grid.cell_at(x + (t + step) * ux, y + (t + step) * uy)
            if c < 0 or owner[c] != s:
                return t + step / 2
            t += step

    def fit(c: int, t: float) -> float:
        """Font height (km) for a label centred on hex c at angle t: ~0.6 em per character
        over 90% of the local run through c, and no taller than 80% of the local breadth.
        The run is then re-measured along the label's top and bottom edges (twice), so the
        whole box, not just its centre line, stays inside the region."""
        (x, y), ux, uy = pts[c], math.cos(t), math.sin(t)
        across = 2 * min(reach(x, y, -uy, ux), reach(x, y, uy, -ux))
        h, offsets = 0.8 * across, [0.0]
        for _ in range(3):
            along = min(
                2 * min(reach(x - o * uy, y + o * ux, ux, uy), reach(x - o * uy, y + o * ux, -ux, -uy))
                for o in offsets
            )
            h = min(h, 0.9 * along / (0.6 * max(len(name), 4)))
            offsets = [0.0, h / 2, -h / 2]
        return h

    # Candidates: the pole of inaccessibility and hexes nearly as deep; pick the one (and angle)
    # that fits the biggest label, a tilted label only if it is 25% bigger than a flat one.
    far = max(dist.values())
    best = None
    for c in cells:
        if dist[c] < far - 1:
            continue
        for t in angles:
            size = fit(c, t) / (1.25 if t else 1.0)
            score = (round(size, 1), -math.hypot(pts[c][0] - mx, pts[c][1] - my))
            if best is None or score > best[0]:
                best = (score, c, t, size * (1.25 if t else 1.0))
    _, pole, angle, size = best
    px, py = pts[pole]
    return {
        "x": round(px, 1),
        "y": round(py, 1),
        "angle": round(math.degrees(angle), 1),
        "size": round(max(min_km, min(max_km, size)), 1),
    }


PCT_KEYS = ["forest", "crop", "pasture", "grass", "shrub", "wetland", "developed", "indigenous"]
# The thresholds come from resources.py (the energy block reads resources.json, built first), so the note cannot drift.
ENERGY_NOTE = ("Only the power stations mapped as resources, each above its type's size threshold ("
               + energy_threshold_text() + "), are counted, at their grid connection points: this is not the "
               "region's total generating capacity.")


def land_shares(world: dict, s: int) -> dict | None:
    """Mean world `pct` (0..100) over the region's cells with land-cover samples, as 0..1 fractions."""
    pct, cover, owner = world.get("pct"), world.get("cover"), world["owner"]
    if not pct or not cover:
        return None
    cells = [i for i, o in enumerate(owner) if o == s and cover[i]]
    if not cells:
        return None
    return {k: round(sum(pct[k][i] for i in cells) / len(cells) / 100, 4) for k in PCT_KEYS if k in pct}


def energy_by_region(res: dict | None) -> dict[str, dict] | None:
    """abbr → {unit, total, by_type, sites, note} summed from resources.json items of every MW type (regions
    without a mapped site get zeros under "", the default row); None if resources.json is not built or maps no MW
    type yet (the M2–M4 placeholder)."""
    if not res:
        return None
    mw_types = [t["id"] for t in res.get("types", []) if t.get("unit") == "MW"]
    if not mw_types:
        return None
    mw: dict[str, dict] = {}
    sites: dict[str, dict] = {}
    for it in res.get("items", []):
        if it["type"] in mw_types and it.get("region"):
            mw.setdefault(it["region"], dict.fromkeys(mw_types, 0))[it["type"]] += it["value"] or 0
            sites.setdefault(it["region"], dict.fromkeys(mw_types, 0))[it["type"]] += 1
    out = {}
    for abbr in ["", *mw]:
        by_type = {k: round(v) for k, v in mw.get(abbr, dict.fromkeys(mw_types, 0)).items()}
        out[abbr] = {"unit": "MW", "total": sum(by_type.values()), "by_type": by_type,
                     "sites": sites.get(abbr, dict.fromkeys(mw_types, 0)), "note": ENERGY_NOTE}
    return out


# Display names where Stats NZ's boundary name differs from its usual "<Name> Region" form (world.json keeps the
# boundary name): Auckland's regional council area is published as plain "Auckland", and the Chathams' as "Area
# Outside Region", which reads oddly on its own.
FULL_NAMES = {"AUK": "Auckland Region", "CIT": "Chatham Islands (Area Outside Region)"}


def gdp_parts(rec: dict | None, city_ids: set) -> dict | None:
    """{fuas: {id: nzd}, rest: nzd, by_industry: {key: {fuas, rest} | null}} from the `_gdp` interim, or None."""
    if not rec or rec["lines"].get("gdp") is None:
        return None
    parts = {f: p for f, p in rec["parts"].items() if f in city_ids}
    if len(parts) != len(rec["parts"]):
        raise RuntimeError(f"_gdp has FUA parts for FUAs that are not cities: {sorted(set(rec['parts']) - city_ids)}")
    return {
        "fuas": {f: p["gdp"] for f, p in sorted(parts.items())},
        "rest": rec["rest"]["gdp"],
        "by_industry": {k: (None if rec["lines"].get(k) is None else
                            {"fuas": {f: p[k] for f, p in sorted(parts.items())}, "rest": rec["rest"][k]})
                        for k in GDP_LINES},
    }


def build() -> None:
    world = load_interim("_world")
    wjson = json.loads((WEB_DATA / "world.json").read_text())
    ps = load_interim("place_summaries")["levels"]
    spe = load_interim("statsnz_spe")
    gdp = load_interim("_gdp")
    city_ids = {c["id"] for c in json.loads((WEB_DATA / "cities.json").read_text())}
    res_path = WEB_DATA / "resources.json"
    energy = energy_by_region(json.loads(res_path.read_text()) if res_path.exists() else None)
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    if [r["code"] for r in wjson["regions"]] != list(world["regions"]):
        raise RuntimeError("world.json regions and the _world interim disagree on the region order")

    regions = []
    for i, meta in enumerate(wjson["regions"]):
        code = meta["code"]
        rc = ps["RC"].get(code)
        if rc is None:
            raise RuntimeError(f"place_summaries has no RC row for region {code}")
        pub = published_economy(rc)
        grec = gdp["regions"].get(code)
        if grec is not None:
            profile = gdp_profile({k: grec["lines"].get(k) for k in GDP_LINES}, grec["lines"].get("gdp"), gdp["year"],
                                  estimated=list(GDP_LINES) if grec["estimated"] else None)
        else:
            profile = gdp_profile(None, None, gdp["year"])
        econ = economy(pub["population"], pub["jobs"], pub["full_time"], pub["part_time"], pub["unemployed"],
                       profile, pub["median_income"], pub["median_rent"], rc["name"])
        g = G.published_growth(rc["values"].get("curp"))
        series = (spe["regions"].get(code) or (spe["tas"].get(CHATHAMS_TA) if code == CHATHAMS else None) or {})
        series = series.get("series")
        regions.append({
            "code": code,
            "abbr": meta["abbr"],
            "name": meta["name"],
            "full": FULL_NAMES.get(meta["abbr"], meta["full"]),
            "ranked": meta["ranked"],
            **econ,
            "growth": g,
            "growth_years": G.GROWTH_YEARS,
            "growth_note": None if g is not None else "no published census count in 2018 or 2023, or beyond the cap",
            "pop_series": {y: v for y, v in series.items()} if series else None,
            "ranks": {},
            "gdp_parts": gdp_parts(grec, city_ids),
            "label": label_anchor(grid, owner, i, meta["name"]),
            "land": land_shares(world, i),
            "energy": dict(energy.get(meta["abbr"]) or energy[""]) if energy is not None else None,
        })
    for y in YIELDS:
        key = y["key"]
        ranked = sorted((r for r in regions if r["ranked"] and r["yields"][key] is not None),
                        key=lambda r: -r["yields"][key])
        for n, r in enumerate(ranked, 1):
            r["ranks"][key] = n
        for r in regions:
            r["ranks"].setdefault(key, None)
    write_web("regions.json", regions)
    no_label = [r["abbr"] for r in regions if not r["label"]]
    print(f"    {len(regions)} regions ({sum(r['ranked'] for r in regions)} ranked)"
          + (f"; no hexes (no label anchor): {', '.join(no_label)}" if no_label else "")
          + ("; energy null (resources.json maps no MW type yet)" if energy is None else ""))
