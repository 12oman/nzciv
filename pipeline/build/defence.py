"""Defence layer: NZDF camps and bases, national personnel by Service, and the defence-presence rule for cities.
Writes web/data/defence.json (loaded eagerly, so kept small: a few kB). Was military.py in usaciv (PORT_PLAN §5.14).

* Installations: the curated seed `nzdf_sites` (about ten camps and bases, each position cited from the LINZ NZ
  Gazetteer, OurAirports or Wikidata; Gazetteer positions are re-checked here against the `linz_gazetteer` interim).
  NZDF publishes no headcount by base and no open boundary of a camp or training area was found, so `area_km2` and
  `cells` are null and the `tier` comes from a published neighbourhood count: Stats NZ Business Demography employees
  in ANZSIC O760 Defence in the SA2 that holds the site (≈: randomly rounded, by workplace, and an SA2 can hold
  other employers classed as Defence).
* National: NZDF personnel by Service from the NZDF Annual Report (`nzdf_personnel`), null if that source is absent.
* Cities: the defence-presence rule (a camp or base in the FUA; tier 'defence_town' or 'presence' from the FUA's
  O760 share of employees). Tier ids and labels are neutral presence words (DECISIONS: no conquest framing).

Framing: presence and capability. No spending, no ranges, nothing about conquest.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from ..core.geo import MapProjection, Shape
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "world.json", "cities.json", "nzdf_sites", "nzdf_personnel", "linz_gazetteer",
            "statsnz_boundaries", "statsnz_concordance", "statsnz_business_demography"]
PRODUCES = ["defence.json"]

COMPONENTS = [
    {"id": "army", "name": "Army", "full": "New Zealand Army – Ngāti Tūmatauenga"},
    {"id": "navy", "name": "Navy", "full": "Royal New Zealand Navy – Te Taua Moana o Aotearoa"},
    {"id": "air_force", "name": "Air Force", "full": "Royal New Zealand Air Force – Te Tauaarangi o Aotearoa"},
    {"id": "joint", "name": "Joint", "full": "Headquarters New Zealand Defence Force (all three Services)"},
]
COMPONENT_IDS = [c["id"] for c in COMPONENTS]
TIERS = ["major", "base", "site"]
POSITION_SOURCES = ("linz_gazetteer", "ourairports", "wikidata")
INDUSTRY = "O760"  # ANZSIC06 Defence

MAJOR_EMP = 1000  # O760 employees in the site's SA2
BASE_EMP = 250
TOWN_SHARE = 0.03  # O760 share of the FUA's employees for a 'defence_town'
WAR_WORDS = re.compile(r"\b(fortress|garrison|fort|encampment|conquest|militaristic)\b", re.I)  # never in text values
CITY_TIERS = {"defence_town": "Defence town", "presence": "Defence presence"}  # tier id → label shown to users
GAZ_MAX_KM = 0.5
SITES_MAX = 12  # a curated layer: more than this is padding (check WARN)


def hex_area_km2(radius: float) -> float:
    return 1.5 * 3 ** 0.5 * radius * radius


def tier_of(emp: int | None) -> str:
    if emp is None:
        return "site"
    return "major" if emp >= MAJOR_EMP else "base" if emp >= BASE_EMP else "site"


def tier_rule(year) -> str:
    return (f"NZDF publishes no headcount by camp or base, and no open boundary of a camp was found, so size comes from "
            f"the neighbourhood: Stats NZ Business Demography employees in ANZSIC O760 Defence (February {year}, by "
            f"workplace) in the SA2 that holds the site. 'major' = at least {MAJOR_EMP:,}, 'base' = at least "
            f"{BASE_EMP:,}, 'site' = fewer or not published. The count is ≈ (Stats NZ's graduated random rounding: to "
            f"10 under 1,000 and to 50 or 100 above) and belongs to the SA2, "
            "not the site: it can include any other employer classed as Defence in that SA2, and it leaves out Reserve Force members not paid that month.")


def city_rule(year) -> str:
    return (f"An urban area (FUA) shows a defence presence when one of this layer's NZDF camps or bases of tier "
            f"'major' or 'base' lies in it (the site's SA2 has the FUA as its main FUA in Stats NZ's 2026 concordance). "
            f"Tier: 'defence_town' (shown as Defence town) when employees in ANZSIC O760 Defence (Business Demography, "
            f"February {year}, summed over the SA2s whose main FUA it is, by workplace: the same method as "
            f"districts.json) are at least {TOWN_SHARE:.0%} of the FUA's employees, otherwise 'presence' (shown as "
            "Defence presence). 'naval' when the FUA's Navy sites count more O760 employees in their SA2s than its "
            "Army, Air Force and joint sites together.")


def positions_rule(radius: float) -> str:
    return (f"Each site is a point copied from a cited record (LINZ NZ Gazetteer name_id, OurAirports ident or Wikidata "
            f"item P625; `position_source` and `position_ref`), checked to be within {GAZ_MAX_KM} km of it. It sits on "
            f"the NZ land hex that holds it, or the nearest land hex within two rings for a point on the shore. A hex "
            f"is about {hex_area_km2(radius):,.0f} km² (R = {radius:g} km), so a camp is one hex. No boundaries are "
            "drawn: no open boundary of a camp or of the Waiouru Military Training Area was found (OpenStreetMap is "
            "not used), so `area_km2` and `cells` are null.")


INSTALLATIONS_RULE = ("Curated (`curated: true`), not padded: the main camps and bases of the New Zealand Army (Linton, "
                      "Burnham, Waiouru, Papakura, Trentham), the Royal New Zealand Navy (Devonport) and the Royal New "
                      "Zealand Air Force (Ōhakea, Whenuapai, Woodbourne), and Headquarters NZDF in Wellington (joint). "
                      "Each is shown to be in use by a page of the NZDF Annual Report 2025 or 2026 (`active_ref`). "
                      "Smaller sites (Tekapo Military Camp, reserve halls, regional offices) are left out on purpose.")

CAVEATS = ("Positions: LINZ NZ Gazetteer (CC BY 4.0), OurAirports (public domain) and Wikidata (CC0). Sites are a curated "
           "list of the main camps and bases, not every NZDF property. NZDF publishes no per-base headcount: a site's "
           "`defence_emp` is Stats NZ's count of Defence employees in the SA2 around it (≈: graduated random rounding, to 10 "
           "under 1,000 and to 50 or 100 above; by workplace; can include other employers classed as Defence), used "
           "only to size the site marker. National personnel are NZDF's "
           "own totals at 30 June from its Annual Report (an archived copy, because nzdf.mil.nz refuses automated "
           "downloads). Shown as presence and capability: where people serve and train.")


# --- geography --------------------------------------------------------------------------


class Locator:
    """lon/lat → (map x, y, NZ land cell); lon/lat → SA2 code. (usaciv kept this in military.py; PORT_PLAN §5.14
    moves a shared one to core, which wonders may also need. This is the small subset the Defence layer uses.)"""

    def __init__(self, world: dict, sa2_polys: list[dict]):
        self.proj = MapProjection(**world["projection"])
        self.grid = HexGrid(**world["grid"])
        self.owner = world["owner"]
        self.sa2 = [(p["code"], Shape(p["rings"])) for p in sa2_polys if p.get("rings")]

    def land_cell(self, x: float, y: float, rings: int = 2) -> int:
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

    def place(self, lon: float, lat: float):
        x, y = self.proj(lon, lat)
        return round(x, 1), round(y, 1), self.land_cell(x, y)

    def sa2_at(self, lon: float, lat: float) -> str | None:
        hits = [code for code, s in self.sa2 if s.contains(lon, lat)]
        return hits[0] if hits else None


def _d2(a, b) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def _dist_km(lat1, lon1, lat2, lon2) -> float:
    import math

    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6371.0 * math.asin(min(1.0, a ** 0.5))


def check_gazetteer(sites: list[dict], gaz_names: list[dict]) -> dict[str, float]:
    """Seed rows cited to the Gazetteer → distance (km) from the cited name_id; raises if missing or too far."""
    by_id = {n["id"]: n for n in gaz_names}
    out = {}
    for s in sites:
        if s["position_source"] != "linz_gazetteer":
            continue
        rec = by_id.get(int(s["position_ref"]))
        if rec is None or rec.get("lat") is None:
            raise RuntimeError(f"defence: {s['id']} cites Gazetteer name_id {s['position_ref']}, which the "
                               "linz_gazetteer interim does not hold")
        d = _dist_km(s["lat"], s["lon"], rec["lat"], rec["lon"])
        if d > GAZ_MAX_KM:
            raise RuntimeError(f"defence: {s['id']} is {d:.2f} km from Gazetteer name_id {s['position_ref']}")
        out[s["id"]] = round(d, 3)
    return out


# --- pure assembly (unit-tested) ------------------------------------------------------------


def installation(site: dict, x: float, y: float, cell: int, sa2: str | None, sa2_name: str | None,
                 main: dict | None, region_abbr: dict, ta_codes: set, city_ids: set, emp: int | None) -> dict:
    ta = (main or {}).get("ta")
    fua = (main or {}).get("fua")
    return {
        "id": site["id"], "name": site["name"], "component": site["component"],
        "joint": site["component"] == "joint", "tier": tier_of(emp), "curated": True,
        "area_km2": None, "cells": None,
        "position_source": site["position_source"], "position_ref": site["position_ref"],
        "position_url": site["position_url"], "active_ref": site["active_ref"], "note": site.get("note"),
        "x": x, "y": y, "cell": cell,
        "ta": ta if ta in ta_codes else None,
        "fua": fua if fua in city_ids else None,
        "region": region_abbr.get((main or {}).get("regc")),
        "sa2": sa2, "sa2_name": sa2_name, "defence_emp": emp,
    }


def sort_installations(inst: list[dict]) -> list[dict]:
    return sorted(inst, key=lambda i: (TIERS.index(i["tier"]), -(i["area_km2"] or 0), -(i["defence_emp"] or 0),
                                       i["name"]))


def cities_block(inst: list[dict], fua_emp: dict[str, tuple[int | None, int | None]]) -> dict:
    """fua_emp: FUA id → (O760 employees, all employees), summed over the FUA's SA2s."""
    out = {}
    for fua in sorted({i["fua"] for i in inst if i["fua"]}):
        sites = [i for i in inst if i["fua"] == fua and i["tier"] in ("major", "base")]
        if not sites:
            continue
        emp, total = fua_emp.get(fua, (None, None))
        share = round(emp / total, 4) if emp is not None and total else None
        navy = sum(i["defence_emp"] or 0 for i in sites if i["component"] == "navy")
        rest = sum(i["defence_emp"] or 0 for i in sites if i["component"] != "navy")
        sites = sort_installations(sites)
        out[fua] = {"tier": "defence_town" if share is not None and share >= TOWN_SHARE else "presence",
                    "naval": navy > rest, "installations": [i["id"] for i in sites],
                    "installation_count": len(sites), "defence_emp": emp, "share": share}
    return dict(sorted(out.items(), key=lambda kv: -(kv[1]["share"] or 0)))


def national_block(pers: dict | None) -> dict:
    if not pers:
        return {"personnel": None, "personnel_year": None, "personnel_note": None}
    by, tot = pers["by_service"], pers["totals"]
    return {
        "personnel": {
            "army": by["army"]["total"], "navy": by["navy"]["total"], "air_force": by["air_force"]["total"],
            "civilian": tot["civilian"], "total": tot["total"],
            "regular": tot["regular"], "reserve": tot["reserve"],
            "by_service": by,
        },
        "personnel_year": pers.get("as_of"),
        "personnel_note": ("NZDF Annual Report 2026, 'Total personnel by Service/Arm' at "
                           f"{pers.get('as_of_text')}: army/navy/air_force = each Service's Regular Force + Reserve "
                           "Force + civilian staff; civilian = all civilian staff (the three Services' and the "
                           "NZDF-wide 'other'); regular + reserve + civilian = total. Reserve Force includes the Ready "
                           "and Standby Reserve." + (" Archived copy (Internet Archive)." if pers.get("archived")
                                                     else "")),
    }


# --- build --------------------------------------------------------------------------------


def build() -> None:
    world = load_interim("_world")
    wjson = json.loads((WEB_DATA / "world.json").read_text())
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    city_ids = {c["id"] for c in cities}
    sites_p = load_interim_payload("nzdf_sites")
    sites = sites_p["data"]["sites"]
    try:
        pers_p = load_interim_payload("nzdf_personnel")
    except FileNotFoundError:
        pers_p = None
    gaz = load_interim("linz_gazetteer")["names"]
    gaz_off = check_gazetteer(sites, gaz)
    bounds = load_interim("statsnz_boundaries")
    conc = load_interim("statsnz_concordance")
    bd_p = load_interim_payload("statsnz_business_demography")
    bd = bd_p["data"]
    year = bd["year"]

    loc = Locator(world, bounds["sa2"])
    sa2_names = {p["code"]: p["name"] for p in bounds["sa2"]}
    main = conc["sa2_main"]
    region_abbr = {r["code"]: r["abbr"] for r in wjson["regions"]}
    ta_codes = {t["code"] for t in wjson["tas"]}

    def ec(code, ind):
        v = (bd["sa2"].get(code) or {}).get(ind)
        return v[0] if v else None

    inst, notes = [], []
    for s in sites:
        x, y, cell = loc.place(s["lon"], s["lat"])
        if cell < 0:
            raise RuntimeError(f"defence: {s['id']} is not on or next to NZ land")
        sa2 = loc.sa2_at(s["lon"], s["lat"])
        if sa2 is None:
            notes.append(f"{s['id']}: no SA2 polygon holds the point")
        emp = ec(sa2, INDUSTRY) if sa2 else None  # no O760 line → null (not published), never 0
        inst.append(installation(s, x, y, cell, sa2, sa2_names.get(sa2), main.get(sa2), region_abbr, ta_codes,
                                 city_ids, emp))
    inst = sort_installations(inst)

    fua_emp: dict[str, list] = {}
    for code, m in main.items():
        if m.get("fua") in city_ids and code in bd["sa2"]:
            acc = fua_emp.setdefault(m["fua"], [0, 0])
            acc[0] += ec(code, INDUSTRY) or 0
            acc[1] += ec(code, "Total") or 0
    fua_emp = {k: (v[0], v[1] or None) for k, v in fua_emp.items()}
    cities_out = cities_block(inst, fua_emp)

    regions = {}
    for i in inst:
        if i["region"]:
            regions.setdefault(i["region"], {"installations": []})["installations"].append(i["id"])
    regions = dict(sorted(regions.items()))

    pers = pers_p["data"] if pers_p else None
    radius = world["grid"]["radius"]
    doc = {
        "version": 1,
        "vintage": {"sites": sites_p.get("vintage"), "personnel": pers_p.get("vintage") if pers_p else None,
                    "defence_emp": bd_p.get("vintage") or f"Business Demography February {year}"},
        "sources": ["nzdf_sites", "linz_gazetteer", "nzdf_personnel", "statsnz_business_demography",
                    "statsnz_boundaries", "statsnz_concordance"] if pers else
                   ["nzdf_sites", "linz_gazetteer", "statsnz_business_demography", "statsnz_boundaries",
                    "statsnz_concordance"],
        "curated": True,
        "rule": city_rule(year),
        "rules": {"tier": tier_rule(year), "installations": INSTALLATIONS_RULE, "positions": positions_rule(radius),
                  "encampment": city_rule(year)},
        "city_tiers": CITY_TIERS,
        "thresholds": {"major_emp": MAJOR_EMP, "base_emp": BASE_EMP, "town_share": TOWN_SHARE,
                       "industry": INDUSTRY, "year": year},
        "caveats": CAVEATS,
        "components": COMPONENTS,
        "installations": inst,
        "regions": regions,
        "national": national_block(pers),
        "cities": cities_out,
    }
    write_web("defence.json", doc)
    tiers = Counter(i["tier"] for i in inst)
    print(f"    {len(inst)} installations ({', '.join(f'{v} {k}' for k, v in tiers.items())}); Gazetteer positions "
          f"within {max(gaz_off.values(), default=0):.3f} km of their records")
    for i in inst:
        print(f"      {i['id']:11} {i['component']:9} {i['tier']:5} cell {i['cell']:5} {i['region']} TA {i['ta']} "
              f"FUA {i['fua']} SA2 {i['sa2']} {i['sa2_name']!s:24} O760 {i['defence_emp']}")
    print(f"    {len(cities_out)} cities with a defence presence: "
          + ", ".join(f"{k} {v['tier']}{' naval' if v['naval'] else ''} ({v['share']})" for k, v in cities_out.items()))
    if pers:
        print(f"    national personnel {pers['totals']['total']:,} at {pers.get('as_of')}")
    for n in notes:
        print(f"    NOTE {n}")


# --- check --------------------------------------------------------------------------------


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_count(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def check(web_dir) -> list[tuple[str, str]]:
    path = Path(web_dir) / "defence.json"
    if not path.exists():
        return [("NOTE", "defence.json not built (optional)")]
    d = json.loads(path.read_text())
    out: list[tuple[str, str]] = []
    bad: list[str] = []
    wpath, cpath = Path(web_dir) / "world.json", Path(web_dir) / "cities.json"
    world = json.loads(wpath.read_text()) if wpath.exists() else {}
    cities = json.loads(cpath.read_text()) if cpath.exists() else []
    g = world.get("grid") or {}
    n_cells = (g.get("cols") or 0) * (g.get("rows") or 0)
    owner = world.get("owner") or []
    tas = {t["code"] for t in world.get("tas") or []}
    abbrs = {r["abbr"] for r in world.get("regions") or []}
    city_ids = {c["id"] for c in cities}

    def cell_ok(c):
        return isinstance(c, int) and not isinstance(c, bool) and c >= 0 and (not n_cells or c < n_cells) and \
            (not owner or (c < len(owner) and owner[c] >= 0))

    if d.get("version") != 1:
        bad.append("version must be 1")
    if not isinstance(d.get("sources"), list) or not d["sources"]:
        bad.append("sources must be a non-empty list")
    if not isinstance(d.get("vintage"), (str, dict)):
        bad.append("vintage missing")
    if not isinstance(d.get("rule"), str) or not d["rule"]:
        bad.append("rule (defence-presence rule text) missing")
    rules = d.get("rules") or {}
    for k in ("tier", "installations", "positions", "encampment"):
        if not isinstance(rules.get(k), str) or not rules[k]:
            bad.append(f"rules.{k} missing")
    if not isinstance(d.get("caveats"), str):
        bad.append("caveats missing")
    comp_ids = [c.get("id") for c in d.get("components") or []]
    if not comp_ids or any(c not in ("army", "navy", "air_force", "joint", "reserve") for c in comp_ids):
        bad.append("components must be ids from army, navy, air_force, joint, reserve")
    ids = set()
    inst = d.get("installations") or []
    for i in inst:
        tag = f"installation {i.get('id')!r}"
        if not isinstance(i.get("id"), str) or i["id"] in ids:
            bad.append(f"{tag}: missing or duplicate id")
        ids.add(i.get("id"))
        if i.get("component") not in comp_ids:
            bad.append(f"{tag}: unknown component {i.get('component')!r}")
        if i.get("tier") not in TIERS or not isinstance(i.get("joint"), bool) or i.get("curated") is not True:
            bad.append(f"{tag}: bad tier/joint/curated")
        if i.get("area_km2") is not None and not (_is_num(i["area_km2"]) and i["area_km2"] > 0):
            bad.append(f"{tag}: area_km2 must be > 0 or null")
        if i.get("cells") is not None and (not isinstance(i["cells"], list) or not i["cells"]
                                           or not all(cell_ok(c) for c in i["cells"])):
            bad.append(f"{tag}: cells must be null or a non-empty list of NZ land cells")
        if not cell_ok(i.get("cell")) or not _is_num(i.get("x")) or not _is_num(i.get("y")):
            bad.append(f"{tag}: bad cell/x/y")
        if i.get("position_source") not in POSITION_SOURCES or not i.get("position_ref"):
            bad.append(f"{tag}: position_source/position_ref missing")
        if not i.get("active_ref"):
            bad.append(f"{tag}: active_ref (evidence the site is in use) missing")
        if i.get("ta") is not None and tas and i["ta"] not in tas:
            bad.append(f"{tag}: ta {i['ta']} not in world.json")
        if i.get("region") is not None and abbrs and i["region"] not in abbrs:
            bad.append(f"{tag}: region {i['region']} not in world.json")
        if i.get("region") is None:
            bad.append(f"{tag}: region missing")
        if i.get("fua") is not None and city_ids and i["fua"] not in city_ids:
            bad.append(f"{tag}: fua {i['fua']} not in cities.json")
        if i.get("defence_emp") is not None and not _is_count(i["defence_emp"]):
            bad.append(f"{tag}: defence_emp must be an int >= 0 or null")
    order = [(TIERS.index(i["tier"]) if i.get("tier") in TIERS else 9) for i in inst]
    if order != sorted(order):
        bad.append("installations must be sorted major → base → site")
    for abbr, r in (d.get("regions") or {}).items():
        if abbrs and abbr not in abbrs:
            bad.append(f"region {abbr}: not in world.json")
        if not r.get("installations") or not all(x in ids for x in r["installations"]):
            bad.append(f"region {abbr}: installations must be known ids")
    nat = d.get("national") or {}
    p = nat.get("personnel")
    if p is not None:
        for k in ("army", "navy", "air_force", "civilian", "total", "regular", "reserve"):
            if not _is_count(p.get(k)):
                bad.append(f"national.personnel.{k} must be an int >= 0")
        if all(_is_count(p.get(k)) for k in ("regular", "reserve", "civilian", "total")) and \
                p["regular"] + p["reserve"] + p["civilian"] != p["total"]:
            bad.append("national.personnel: regular + reserve + civilian must equal total")
    for cid, c in (d.get("cities") or {}).items():
        if city_ids and cid not in city_ids:
            bad.append(f"city {cid}: not in cities.json")
        if c.get("tier") not in CITY_TIERS or not isinstance(c.get("naval"), bool):
            bad.append(f"city {cid}: bad tier/naval")
        if c.get("share") is not None and not (_is_num(c["share"]) and 0 <= c["share"] <= 1):
            bad.append(f"city {cid}: share must be 0..1 or null")
        if c.get("defence_emp") is not None and not _is_count(c["defence_emp"]):
            bad.append(f"city {cid}: defence_emp must be an int >= 0 or null")
        if not c.get("installations") or not all(x in ids for x in c["installations"]) or \
                c.get("installation_count") != len(c["installations"]):
            bad.append(f"city {cid}: installations must be known ids and match installation_count")
    def strings(v):
        if isinstance(v, str):
            yield v
        elif isinstance(v, dict):
            for x in v.values():
                yield from strings(x)
        elif isinstance(v, list):
            for x in v:
                yield from strings(x)
    war = sorted({m.group(0).lower() for t in strings(d) for m in WAR_WORDS.finditer(t)})
    if war:
        bad.append(f"war vocabulary in text values (presence framing only): {war}")
    for m in bad[:12]:
        out.append(("FAIL", f"defence.json: {m}"))
    if len(bad) > 12:
        out.append(("FAIL", f"defence.json: … and {len(bad) - 12} more problems"))
    size = path.stat().st_size
    out.append(("WARN" if size > 300_000 else "PASS", f"defence.json {size / 1e3:.1f} kB (eager budget ~300 kB)"))
    if len(inst) > SITES_MAX:
        out.append(("WARN", f"defence.json: {len(inst)} installations; the curated layer is meant to stay ≤ {SITES_MAX}"))
    if not bad:
        tiers = Counter(i["tier"] for i in inst)
        comps = Counter(i["component"] for i in inst)
        cs = d.get("cities") or {}
        out.append(("PASS", f"defence.json: {len(inst)} installations ({', '.join(f'{comps[c]} {c}' for c in comp_ids)}; "
                            f"{tiers.get('major', 0)} major, {tiers.get('base', 0)} base, {tiers.get('site', 0)} site), "
                            f"{len(d.get('regions') or {})} regions, {len(cs)} cities with a defence presence "
                            f"({sum(c['tier'] == 'defence_town' for c in cs.values())} defence town)"))
        if p is None:
            out.append(("NOTE", "defence.json: national personnel null (nzdf_personnel not processed)"))
        no_emp = [i["id"] for i in inst if i.get("defence_emp") is None]
        if no_emp:
            out.append(("NOTE", f"defence.json: no SA2 Defence employee count for {', '.join(no_emp)}"))
    return out
