"""disasters.json: GeoNet earthquakes and volcanic alert levels, NEMA declared states of emergency and ICNZ insured
losses (lazy-loaded by the Culture advisor's hazards section; DATA_CONTRACTS disasters.json, PORT_PLAN §5.8).

* Earthquakes use the quakes lens's rule and helpers (`lenses.QUAKE_RULE`, `quake_events`, `quakes_per_ta`), so the
  per-TA counts here equal the `quakes` column of tas.json, and the per-region counts use the same point-in-polygon
  rule over the regions' full Stats NZ polygons (land plus sea to 12 nautical miles).
* Volcanoes are GeoNet's current alert levels, placed on the hex holding the vent (or the nearest land hex).
* Emergencies are NEMA's declared states of local and national emergency; areas are mapped to regions and TAs by
  `sources.nema.map_area` (its AREA_RULE is published in the file).
* ICNZ insured losses are national facts with attribution (DECISIONS D5.3); left out if the source is missing.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from ..core.geo import MapProjection, Shape
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web
from ..sources.nema import map_area, norm
from . import lenses as L
from .cities import nearest_land

REQUIRES = ["_world", "world.json", "tas.json", "statsnz_boundaries", "geonet_quakes", "geonet_volcanoes",
            "icnz_disasters", "nema_emergencies"]
PRODUCES = ["disasters.json"]

LARGEST_N = 10
COSTLIEST_N = 10
VOLCANO_RINGS = 12  # nearest land hex within this many rings (≈ 100 km at R 5) for offshore vents
# Official names (LINZ NZ Gazetteer) where GeoNet's title differs; others keep GeoNet's title.
VOLCANO_NAMES = {"whiteisland": "Whakaari / White Island", "mayorisland": "Mayor Island / Tūhua", "taupo": "Taupō"}

QUAKES_RULE = (f"{L.QUAKE_RULE}, epicentre in GeoNet's query box 34°–48°S, 165°E–175°W (the Chatham Islands "
               "side included). Regions and TAs count the epicentres inside their full Stats NZ polygon (land and "
               "sea to 12 nautical miles), the same rule as the quakes lens and the TA table; offshore epicentres "
               "beyond count nationally only. Epicentres, not damage or shaking.")
LARGEST_RULE = (f"The {LARGEST_N} largest of these by preferred magnitude (ties: earlier first). GeoNet's preferred "
                "magnitude type varies (ML, Mw …) and is not converted.")
HISTORIC_RULE = (f"The {LARGEST_N} largest GeoNet earthquakes of magnitude 6 or more since 1900 in the same box "
                 "(magnitudes of events before the 1960s are estimates from historical records).")
VOLCANO_RULE = ("GeoNet Volcanic Alert Levels: 0 no volcanic unrest, 1 minor unrest, 2 moderate to heightened "
                "unrest, 3 minor eruption, 4 moderate eruption, 5 major eruption. `cell` is the land hex holding the "
                f"vent, or the nearest land hex within {VOLCANO_RINGS} rings (offshore vents such as Whakaari); null "
                "when the volcano is off the map (Rangitāhua / Kermadec Islands).")
EVENTS_RULE = ("Insured losses from natural disasters in New Zealand as published by the Insurance Council of New "
               "Zealand (event, date, insured cost and cost adjusted for inflation by CPI; published in NZ$ millions, "
               "stored here in NZD). Insured losses only, not total economic losses; national figures with no "
               "location. ICNZ's yearly 'Annual total' rows (extreme weather, 2018 onward) include smaller events "
               "that are not listed, so they are given apart and never added to the events. Sums of nominal costs "
               "mix years; compare CPI-adjusted costs. The costliest list is ranked by CPI-adjusted cost.")
EMERGENCY_RULE = ("States of local or national emergency declared under the Civil Defence Emergency Management Act "
                  "2002, as listed by the National Emergency Management Agency. A declaration gives emergency powers; "
                  "it is an administrative act, not a measure of damage, and some severe events had none.")


def _optional(name: str):
    try:
        return load_interim_payload(name)
    except FileNotFoundError:
        print(f"    ! interim {name} missing: its part of disasters.json is null (run: uv run --frozen python -m "
              f"pipeline fetch {name} && uv run --frozen python -m pipeline process {name})")
        return None


def _lon360(lon: float) -> float:
    return lon % 360.0


def locate(shapes: list[Shape], lon: float, lat: float) -> int:
    """Index of the first shape containing the point (0..360 longitudes, as in lenses.quakes_per_ta), or -1."""
    x = _lon360(lon)
    for k, s in enumerate(shapes):
        if s.contains(x, lat):
            return k
    return -1


def _shapes(rings_list) -> list[Shape]:
    return [Shape([[(_lon360(lon), lat) for lon, lat in r] for r in rings]) for rings in rings_list]


def quake_rows(geonet: dict) -> list[dict]:
    """The events `lenses.quake_events` counts, with time, depth and name (same rule, same order)."""
    cols = geonet["columns"]
    out, seen = [], set()
    for row in (geonet.get("m5") or {}).get("rows") or []:
        r = dict(zip(cols, row))
        if r["id"] in seen or r["lon"] is None or r["lat"] is None or r["type"] not in L.QUAKE_TYPES:
            continue
        if (r["time"] or "") < L.QUAKE_START:
            continue
        seen.add(r["id"])
        out.append(r)
    return out


def by_year(rows: list[dict], y0: int, y1: int) -> list[dict]:
    n = Counter(int(r["time"][:4]) for r in rows if r.get("time"))
    return [{"year": y, "count": n.get(y, 0)} for y in range(y0, y1 + 1)]


def quake_item(r: dict, proj: MapProjection, region: str | None) -> dict:
    x, y = proj(r["lon"], r["lat"])
    return {"id": r["id"], "date": (r["time"] or "")[:10] or None, "time": r["time"], "magnitude": r["magnitude"],
            "mag_type": r["mag_type"], "depth_km": r["depth_km"], "name": r["name"], "lon": r["lon"],
            "lat": r["lat"], "x": round(x, 2), "y": round(y, 2), "region": region}


def largest(rows: list[dict], n: int = LARGEST_N) -> list[dict]:
    return sorted(rows, key=lambda r: (-(r["magnitude"] or 0), r["time"] or "", r["id"]))[:n]


def build_quakes(payload: dict, world: dict, wj: dict, bounds: dict) -> dict:
    q = payload["data"]
    proj = MapProjection(**world["projection"])
    rows = quake_rows(q)
    helper = L.quake_events(q)
    if [(r["lon"], r["lat"], r["magnitude"]) for r in rows] != helper:
        raise RuntimeError("disasters: quake rows differ from lenses.quake_events (rules out of step)")
    abbrs = [r["abbr"] for r in wj["regions"]]
    breg = {r["code"]: r for r in bounds["regions"]}
    btas = {t["code"]: t for t in bounds["tas"]}
    reg_rings = [(breg.get(r["code"]) or {}).get("rings") or [] for r in wj["regions"]]
    ta_codes = world["tas"]
    ta_rings = [(btas.get(c) or {}).get("rings") or [] for c in ta_codes]

    reg_count = L.quakes_per_ta(reg_rings, helper)  # the shared helper, over region polygons
    ta_count = L.quakes_per_ta(ta_rings, helper)
    reg_shapes, ta_shapes = _shapes(reg_rings), _shapes(ta_rings)
    reg_of = [locate(reg_shapes, r["lon"], r["lat"]) for r in rows]
    ta_of = [locate(ta_shapes, r["lon"], r["lat"]) for r in rows]
    if Counter(k for k in reg_of if k >= 0) != Counter({k: n for k, n in enumerate(reg_count) if n}) or \
            Counter(k for k in ta_of if k >= 0) != Counter({k: n for k, n in enumerate(ta_count) if n}):
        raise RuntimeError("disasters: point-in-polygon membership differs from lenses.quakes_per_ta")

    regions = {}
    for k, a in enumerate(abbrs):
        mine = [r for r, j in zip(rows, reg_of) if j == k]
        regions[a] = {"count": reg_count[k], "max_magnitude": max((r["magnitude"] for r in mine
                                                                   if r["magnitude"] is not None), default=None),
                      "last_date": max(((r["time"] or "")[:10] for r in mine), default=None)}
    ta_rows = []
    for k, code in enumerate(ta_codes):
        last = max(((r["time"] or "")[:10] for r, j in zip(rows, ta_of) if j == k), default=None)
        ta_rows.append([code, ta_count[k], last])

    as_of = q["as_of"]
    reg_idx = {id(r): j for r, j in zip(rows, reg_of)}
    big = [quake_item(r, proj, abbrs[reg_idx[id(r)]] if reg_idx[id(r)] >= 0 else None) for r in largest(rows)]
    hist_rows = [dict(zip(q["columns"], x)) for x in (q.get("large") or {}).get("rows") or []]
    hist_rows = [r for r in hist_rows if r["type"] in L.QUAKE_TYPES and r["lon"] is not None and r["lat"] is not None]
    hist_shapes_of = {r["id"]: locate(reg_shapes, r["lon"], r["lat"]) for r in largest(hist_rows)}
    historic = [quake_item(r, proj, abbrs[hist_shapes_of[r["id"]]] if hist_shapes_of[r["id"]] >= 0 else None)
                for r in largest(hist_rows)]
    total = len(rows)
    return {
        "window": [L.QUAKE_START, as_of], "as_of": as_of, "min_magnitude": L.QUAKE_MIN_MAG, "rule": QUAKES_RULE,
        "count": total, "offshore": total - sum(reg_count),
        "by_year": by_year(rows, int(L.QUAKE_START[:4]), int(as_of[:4])),
        "largest_rule": LARGEST_RULE, "largest": big,
        "historic": {"rule": HISTORIC_RULE, "start": (q.get("large") or {}).get("start"),
                     "min_magnitude": (q.get("large") or {}).get("min_magnitude"), "largest": historic},
        "regions": regions,
        "tas": {"columns": ["code", "count", "last_date"], "rows": ta_rows},
    }


def build_volcanoes(payload: dict, world: dict) -> list[dict]:
    proj, grid, owner = MapProjection(**world["projection"]), HexGrid(**world["grid"]), world["owner"]
    out = []
    for v in payload["data"]["volcanoes"]:
        x = y = cell = None
        if v["lon"] is not None and v["lat"] is not None:
            x, y = proj(v["lon"], v["lat"])
            c = grid.cell_at(x, y)
            if c >= 0:
                c = c if owner[c] >= 0 else nearest_land(grid, owner, c, x, y, -1, max_rings=VOLCANO_RINGS)
                cell = c if c >= 0 else None
            x, y = round(x, 2), round(y, 2)
        out.append({"id": v["id"], "name": VOLCANO_NAMES.get(v["id"], v["title"]), "title": v["title"],
                    "level": v["level"], "aviation": v["acc"], "activity": v["activity"], "hazards": v["hazards"],
                    "lon": v["lon"], "lat": v["lat"], "x": x, "y": y, "cell": cell})
    return out


def _nzd(m: float | None) -> int | None:
    return None if m is None else int(round(m * 1_000_000))


def build_events(payload: dict) -> dict:
    d = payload["data"]
    evs = [{"name": e["name"], "date": e["date"], "when": e["when"], "year": e["year"], "categories": e["categories"],
            "cost_nzd": _nzd(e["cost_m"]), "cost_nzd_cpi": _nzd(e["cost_cpi_m"])} for e in d["events"]]
    y0, y1 = d["years"]
    per = {}
    for e in evs:
        p = per.setdefault(e["year"], [0, 0, 0])
        p[0] += 1
        p[1] += e["cost_nzd"] or 0
        p[2] += e["cost_nzd_cpi"] or 0
    costliest = sorted(evs, key=lambda e: (-(e["cost_nzd_cpi"] or 0), e["date"] or ""))[:COSTLIEST_N]
    return {
        "rule": EVENTS_RULE, "attribution": d["attribution"], "url": d["url"], "as_of": d["as_of"],
        "years": [y0, y1], "unit": "NZD; CPI-adjusted as published",
        "national": {"events": len(evs), "cost_nzd": sum(e["cost_nzd"] or 0 for e in evs),
                     "cost_nzd_cpi": sum(e["cost_nzd_cpi"] or 0 for e in evs), "costliest": costliest},
        "by_year": [{"year": y, "events": per[y][0], "cost_nzd": per[y][1], "cost_nzd_cpi": per[y][2]}
                    for y in range(y0, y1 + 1) if y in per],
        "annual_totals": [{"year": t["year"], "categories": t["categories"], "cost_nzd": _nzd(t["cost_m"]),
                           "cost_nzd_cpi": _nzd(t["cost_cpi_m"])} for t in d["annual_totals"]],
        "list": evs,
    }


def hazard_name(hazard: str | None) -> str:
    """'Severe Weather' → 'Severe weather' (NEMA's case varies); None → 'Emergency'."""
    return (hazard[:1].upper() + hazard[1:].lower()) if hazard else "Emergency"


def _place(region: str | None, locality: str | None) -> str:
    """A short place label for a declaration's title."""
    nr, nl = norm(region), norm(locality)
    if nl == "national" or (not locality and nr == "national"):
        return "national" if nr == "national" else f"{region} (national emergency)"
    if not locality or nl == "region":
        return region if nr.endswith("region") else f"{region} region"
    if nl == "district":
        return f"{region} (district)"
    return locality


def build_emergencies(payload: dict, wj: dict, tas_doc: dict) -> tuple[list[dict], dict]:
    d = payload["data"]
    code_abbr = {r["code"]: r["abbr"] for r in wj["regions"]}
    abbr_code = {a: c for c, a in code_abbr.items()}
    all_codes = [r["code"] for r in wj["regions"]]
    ta_list = [(t["code"], t["name"]) for t in wj["tas"]]
    ix = {c: j for j, c in enumerate(tas_doc["columns"])}
    ta_region = {r[0]: abbr_code[r[ix["region"]]] for r in tas_doc["rows"] if r[ix["region"]] in abbr_code}
    ta_regions = {r[0]: set(r[ix["regions"]] or []) for r in tas_doc["rows"]}

    out = []
    for e in d["declarations"]:
        a = map_area(e["region"], e["locality"], ta_list, ta_region, all_codes)
        out.append({
            "date": e["start"], "end": e["end"], "days": e["days"], "year": e["year"],
            "title": f"{hazard_name(e['hazard'])}: {_place(e['region'], e['locality'])}",
            "type": e["type"], "hazard": e["hazard"], "region_text": e["region"], "locality": e["locality"],
            "regions": [code_abbr[c] for c in a["regions"] if c in code_abbr],
            "whole_regions": [code_abbr[c] for c in a["whole_regions"] if c in code_abbr],
            "tas": a["tas"], "national": a["national"], "comment": e["comment"],
        })
    out.sort(key=lambda e: (e["date"] or "", e["end"] or "", e["title"]), reverse=True)

    reg = {r["abbr"]: {"count": 0, "last_date": None} for r in wj["regions"]}
    ta = {t["code"]: [0, None] for t in wj["tas"]}
    for e in out:
        for a in e["regions"]:
            reg[a]["count"] += 1
            reg[a]["last_date"] = max(filter(None, [reg[a]["last_date"], e["date"]]), default=None)
        whole = set(e["whole_regions"])
        for code in ta:
            if code in e["tas"] or (ta_regions.get(code, set()) & whole):
                ta[code][0] += 1
                ta[code][1] = max(filter(None, [ta[code][1], e["date"]]), default=None)
    types = Counter(e["type"] for e in out)
    names = {}
    for e in out:
        names.setdefault(e["type"], hazard_name(e["hazard"]))
    years = [e["date"][:4] for e in out if e["date"]]
    summary = {
        "rule": EMERGENCY_RULE, "area_rule": d["area_rule"],
        "attribution": "National Emergency Management Agency", "url": d["url"],
        "archived_url": d.get("archived_url"), "snapshot": d.get("snapshot"),
        "count": len(out), "years": [int(min(years)), int(max(years))] if years else None,
        "national": sum(1 for e in out if e["national"]), "nil_years": d.get("nil_years") or [],
        "types": [{"id": t, "name": names[t], "count": n} for t, n in types.most_common()],
        "regions": reg,
        "tas": {"columns": ["code", "count", "last_date"], "rows": [[c, v[0], v[1]] for c, v in ta.items()],
                "rule": "Declarations that name the TA or cover a whole region the TA lies in (in part)."},
        "unmapped": sum(1 for e in out if not e["regions"]),
    }
    return out, summary


def build() -> None:
    world = load_interim("_world")
    wj = json.loads((WEB_DATA / "world.json").read_text())
    tas_doc = json.loads((WEB_DATA / "tas.json").read_text())
    bounds = load_interim("statsnz_boundaries")
    qp, vp, ip, np_ = (_optional(n) for n in ("geonet_quakes", "geonet_volcanoes", "icnz_disasters",
                                              "nema_emergencies"))
    quakes = build_quakes(qp, world, wj, bounds) if qp else None
    volcanoes = build_volcanoes(vp, world) if vp else None
    events = build_events(ip) if ip else None
    emergencies, em_summary = build_emergencies(np_, wj, tas_doc) if np_ else (None, None)
    sources = [s for s, p in (("geonet_quakes", qp), ("geonet_volcanoes", vp), ("icnz_disasters", ip),
                              ("nema_emergencies", np_)) if p]
    write_web("disasters.json", {
        "version": 1,
        "vintage": {"quakes": qp and qp["vintage"], "volcanoes": vp and vp["vintage"], "icnz": ip and ip["vintage"],
                    "emergencies": np_ and np_["vintage"]},
        "sources": sources,
        "quakes": quakes,
        "volcanoes": volcanoes,
        "volcano_rule": VOLCANO_RULE if volcanoes is not None else None,
        "events": events,
        "emergencies": emergencies,
        "emergency_summary": em_summary,
    })
    if quakes:
        top = max(quakes["regions"].items(), key=lambda kv: kv[1]["count"])
        print(f"    quakes: {quakes['count']} M ≥ {L.QUAKE_MIN_MAG:g} since {L.QUAKE_START[:4]}, "
              f"{quakes['offshore']} offshore of every region; most: {top[0]} {top[1]['count']}; largest "
              f"M{quakes['largest'][0]['magnitude']} {quakes['largest'][0]['date']}")
    if volcanoes:
        print("    volcanoes: " + ", ".join(f"{v['name']} {v['level']}" for v in volcanoes if v["level"]))
    if events:
        n = events["national"]
        print(f"    ICNZ: {n['events']} events {events['years']}, NZ$ {n['cost_nzd_cpi'] / 1e9:.1f} bn CPI-adjusted")
    if emergencies is not None:
        print(f"    emergencies: {len(emergencies)} declarations, {em_summary['national']} national, "
              f"{em_summary['unmapped']} without a region; TAs covered at least once: "
              f"{sum(1 for r in em_summary['tas']['rows'] if r[1])} of {len(em_summary['tas']['rows'])}")


# ---------------------------------------------------------------- check


def _iso(s) -> bool:
    return isinstance(s, str) and len(s) == 10 and s[4] == "-" and s[7] == "-"


def check(web_dir) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    path = web_dir / "disasters.json"
    if not path.exists():
        return [("NOTE", "disasters.json not built (optional; run: uv run --frozen python -m pipeline build disasters "
                         "--deps)")]
    out = []
    fail = lambda m: out.append(("FAIL", f"disasters.json: {m}"))  # noqa: E731
    doc = json.loads(path.read_text())
    for k in ("version", "vintage", "sources", "quakes", "volcanoes", "events", "emergencies"):
        if k not in doc:
            fail(f"missing key {k!r}")
    if out:
        return out
    try:
        world = json.loads((web_dir / "world.json").read_text())
    except (OSError, ValueError):
        world = {}
    abbrs = {r["abbr"] for r in world.get("regions", [])}
    ta_codes = [t["code"] for t in world.get("tas", [])]
    owner = world.get("owner") or []

    q = doc["quakes"]
    if q is not None:
        n = q.get("count")
        rows = (q.get("tas") or {}).get("rows") or []
        if not isinstance(n, int) or sum(y["count"] for y in q.get("by_year", [])) != n:
            fail("quakes.by_year does not sum to quakes.count")
        elif sum(v["count"] for v in q.get("regions", {}).values()) + q.get("offshore", -1) != n:
            fail("quakes: regions + offshore != count")
        elif abbrs and set(q.get("regions", {})) != abbrs:
            fail("quakes.regions keys are not world.json's region abbrs")
        elif ta_codes and [r[0] for r in rows] != ta_codes:
            fail("quakes.tas rows are not in world.json tas order")
        elif any(not isinstance(r[1], int) or r[1] < 0 or (r[1] == 0) != (r[2] is None) for r in rows):
            fail("quakes.tas: counts must be non-negative ints, last_date null exactly when 0")
        elif [e["magnitude"] for e in q.get("largest", [])] != sorted((e["magnitude"] for e in q.get("largest", [])),
                                                                     reverse=True):
            fail("quakes.largest is not sorted by magnitude")
        elif not q.get("rule"):
            fail("quakes.rule missing")
        else:
            try:
                tj = json.loads((web_dir / "tas.json").read_text())
                qi = tj["columns"].index("quakes")
                theirs = {r[0]: r[qi] for r in tj["rows"]}
            except (OSError, ValueError, KeyError):
                theirs = None
            diff = [r[0] for r in rows if theirs is not None and theirs.get(r[0]) is not None and theirs[r[0]] != r[1]]
            if diff:
                fail(f"quakes.tas counts differ from tas.json quakes for {len(diff)} TAs (e.g. {diff[:3]})")
            else:
                top = max(q["regions"].items(), key=lambda kv: kv[1]["count"])
                out.append(("PASS", f"quakes: {n} events {q['window']}, {q['offshore']} offshore; most {top[0]} "
                                    f"{top[1]['count']}; {sum(1 for r in rows if r[1])} TAs with one or more"
                                    + (" (= tas.json)" if theirs is not None else "")))
    vol = doc["volcanoes"]
    if vol is not None:
        bad = [v.get("id") for v in vol if not (v.get("level") is None or (isinstance(v["level"], int)
                                                                           and 0 <= v["level"] <= 5))
               or (v.get("cell") is not None and not (0 <= v["cell"] < len(owner) and owner[v["cell"]] >= 0))
               or not v.get("name")]
        if bad:
            fail(f"volcanoes with a bad level, cell or name: {bad}")
        elif not doc.get("volcano_rule"):
            fail("volcano_rule missing")
        else:
            out.append(("PASS", f"volcanoes: {len(vol)}, {sum(1 for v in vol if v['cell'] is not None)} placed; "
                                "raised: " + (", ".join(f"{v['name']} {v['level']}" for v in vol if v["level"])
                                              or "none")))
    ev = doc["events"]
    if ev is not None:
        nat = ev.get("national") or {}
        lst = ev.get("list") or []
        if not ev.get("attribution") or not str(ev.get("url", "")).startswith("https://www.icnz.org.nz/"):
            fail("events: ICNZ attribution and link required (DECISIONS D5.3)")
        elif nat.get("events") != len(lst) or sum(y["events"] for y in ev.get("by_year", [])) != len(lst):
            fail("events: national.events, by_year and list disagree")
        elif any(not (e[k] is None or (isinstance(e[k], int) and e[k] >= 0)) for e in lst
                 for k in ("cost_nzd", "cost_nzd_cpi")):
            fail("events: costs must be whole NZD (or null)")
        elif nat.get("cost_nzd_cpi") != sum(e["cost_nzd_cpi"] or 0 for e in lst):
            fail("events: national.cost_nzd_cpi is not the sum of the list")
        else:
            out.append(("PASS", f"ICNZ events: {len(lst)} {ev.get('years')}, NZ$ {nat['cost_nzd_cpi'] / 1e9:.1f} bn "
                                f"CPI-adjusted; costliest {nat['costliest'][0]['name']!r}"))
    em = doc["emergencies"]
    if em is not None:
        s = doc.get("emergency_summary") or {}
        dates = [e.get("date") for e in em]
        if not all(_iso(x) for x in dates) or dates != sorted(dates, reverse=True):
            fail("emergencies: every date ISO, newest first")
        elif abbrs and any(a not in abbrs for e in em for a in e.get("regions", []) + e.get("whole_regions", [])):
            fail("emergencies: unknown region abbr")
        elif ta_codes and any(t not in ta_codes for e in em for t in e.get("tas", [])):
            fail("emergencies: unknown TA code")
        elif not s.get("rule") or not s.get("area_rule") or s.get("count") != len(em):
            fail("emergency_summary: rule, area_rule and count required")
        elif ta_codes and [r[0] for r in (s.get("tas") or {}).get("rows", [])] != ta_codes:
            fail("emergency_summary.tas rows are not in world.json tas order")
        else:
            out.append(("PASS", f"emergencies: {len(em)} declarations {s.get('years')}, {s.get('national')} national, "
                                f"{s.get('unmapped')} without a region"))
    size = path.stat().st_size
    out.append(("PASS" if size < 600_000 else "WARN", f"disasters.json is {size / 1e3:.0f} kB (lazy-loaded; "
                                                      "budget 600 kB)"))
    return out
