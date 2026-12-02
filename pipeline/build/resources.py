"""Tile resources: Aotearoa New Zealand's power stations, mines, oil and gas fields and farm country, placed on the
hex map (DATA_CONTRACTS resources.json; PORT_PLAN §4, §5.11).

Like strategic resources on a Civ tile, but only meaningful sites: each type has a size threshold, stated in its
`description`.

* **Energy** (MW): the Electricity Authority's dispatched fleet (`ea_generation`), current units only. EMI rows are
  units, so units are grouped into **sites**: the plant name without its unit suffix ("Huntly Rankine 1/2/4",
  "Te Mihi 1/2", "Patea unit 1–3", "Tararua stage I/II" + "Tararua Wind Farm 3"), per resource type. A site is mapped
  when its type's summed nameplate reaches the type's threshold. Positions are grid connection points (EMI Network
  Supply Points), or a pinned Wikidata position where the connection point has none.
* **Minerals**: coal mines by 2024 production in tonnes (`nzpam_coal`), gold mines by kg (`nzpam_gold`), ironsand
  mines (production withheld by NZP&M: value null), oil and gas fields by permit area (`nzpam_permits` + the
  documented field seed; not additive). Mines are positioned by `pipeline/seeds/nzpam_sites.csv` (permit centroid
  or gazetteer settlement).
* **Farm** (`statsnz_aps`, APS 2022 by TA, ≈): each TA total is spread over its hexes by the matching land cover, and
  icons go on the hexes that hold a large share of a top TA's total (the rule is in each agri type's description).

Every item carries `region` (ISO abbr of the cell's owner) and `fua` (cities.json id whose footprint holds the
cell, or null). `summary` totals the mapped sites per type, nationally and per region. `types` is in rank order
(rarest or most significant first): the frontend can use that order when only one icon fits a cell.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.nztm import NZTM
from ..core.paths import ROOT, WEB_DATA
from ..core.store import load_interim, write_web

REQUIRES = ["_world", "world.json", "cities.json", "ea_generation", "nzpam_coal", "nzpam_gold", "nzpam_permits",
            "statsnz_aps", "lcdb", "linz_gazetteer", "statsnz_boundaries"]
PRODUCES = ["resources.json"]

ENERGY_SRC = "ea_generation"
SITES_SEED = ROOT / "pipeline" / "seeds" / "nzpam_sites.csv"

# --- thresholds (re-tuned for NZ, PORT_PLAN §8.1) ----------------------------------------------------------------
# Per site, summed nameplate MW of the site's units of that type. 0 = every site (Huntly's Rankine units are the only
# coal-capable plant). Hydro 30 MW keeps the Waikato, Waitaki, Clutha, Manapōuri and Tekapo schemes' stations and the
# larger North Island ones and drops the small run-of-river plants; wind, solar, battery and geothermal 20 MW keeps
# every grid-scale site; gas 100 MW keeps the CCGTs and peakers but not industrial cogeneration; diesel 50 MW is
# Whirinaki.
SITE_MIN_MW = {"hydro": 30, "geothermal": 20, "wind": 20, "solar": 20, "battery": 20, "gas_plant": 100,
               "coal_plant": 0, "diesel": 50}
FUEL_TYPE = {"hydro": "hydro", "geothermal": "geothermal", "wind": "wind", "solar": "solar", "battery": "battery",
             "gas": "gas_plant", "coal_gas": "coal_plant", "diesel": "diesel"}
GOLD_OPERATORS = {"macraes": "OceanaGold", "waihi": "OceanaGold"}  # permit holder of both (nzpam_permits)
COAL_MINE_MIN_T = 100_000  # tonnes in the year (7 of the 15 listed mines in 2024)
OFFSHORE_SNAP_KM = 15  # coastal stations and mines: nearest land hex within this distance
FIELD_SNAP_KM = 120  # oil and gas fields: Māui lies ≈ 40 km and Maari ≈ 100 km off the Taranaki coast
FIELD_REGION = {"Taranaki Basin": "TKI"}  # an offshore field is tied to the nearest land hex of its basin's region

# Agri placement (PORT_PLAN §4): each TA total is spread over the TA's hexes by land cover; the national top N TAs
# for the type each get an icon on their K hexes holding the most (ties: lower cell index). (key in statsnz_aps,
# cover basis, N, K). A share-of-TA threshold was tried first and put 18 of 19 sheep icons in Dunedin City (compact
# TAs have big per-hex shares); top-K per TA spreads icons over the leading districts. Tuned on the R 5 build so each
# type draws 10–40 icons.
AGRI = {
    "dairy": ("dairy", "pasture", 10, 3),
    "sheep": ("sheep", "pasture", 10, 3),
    "beef": ("beef", "pasture", 10, 3),
    "deer": ("deer", "pasture", 8, 3),
    "kiwifruit": ("kiwifruit", "lcdb33", 5, 4),
    "vineyard": ("vineyard", "lcdb33", 6, 4),
    "plantation": ("plantation", "lcdb71", 10, 3),
}
COVER_LABEL = {"pasture": "pasture (LCDB classes 40 and 41)",
               "lcdb33": "orchard, vineyard and other perennial crops (LCDB class 33)",
               "lcdb71": "exotic forest (LCDB class 71)"}

# Largest distance between an unpinned site's grid connection point and its Wikidata coordinate (M5-fix check).
MAX_UNPINNED_KM = 4.8
# EMI plant-name typos → the station's name (Piripaua is on the Waikaremoana scheme).
NAME_FIX = {"Pirirpaua": "Piripaua"}
# Operator words kept in capitals when the source writes the name in capitals.
ACRONYMS = {"OMV", "NZ", "LP", "ENZ", "NZEC", "TAG"}
IN_SERVICE = ("Only units in service in the Electricity Authority's dispatched-plant list count (no decommissioning "
              "date). Units are grouped into sites by plant name without the unit suffix, and the value is the site's "
              "summed nameplate MW. Position: the site's grid connection point (EMI Network Supply Points), except "
              "where that point is more than about 5 km (one hex radius) from the station or has no coordinates: "
              "those sites are pinned to the station's Wikidata coordinate (seed pipeline/seeds/ea_poc_pins.csv; "
              "Junction Road takes the point of McKee beside it). In a check of every site against Wikidata "
              f"(2026-12-02) the largest remaining offset was ≈ {MAX_UNPINNED_KM:g} km. Embedded generation that EMI "
              "does not dispatch is not listed.")
AGRI_RULE = ("Placement rule: (1) take each territorial authority's Agricultural Production Statistics 2022 total "
             "(null where suppressed); (2) spread it over the TA's hexes in proportion to each hex's {cover} area; "
             "(3) each of the national top {n} TAs for this type gets an icon on its {k} hexes holding the most; (4) the value is ≈ the {unit} in that hex, spread from the TA total, not a farm "
             "count.")


def _t(id, name, category, emoji, color, unit, description, source):
    return {"id": id, "name": name, "category": category, "emoji": emoji, "icon": f"r-{id}", "color": color,
            "unit": unit, "description": description, "source": source}


def _mw(t: str) -> str:
    n = SITE_MIN_MW[t]
    return "Every site" if n == 0 else f"Sites of at least {n} MW"


def _agri(id, name, emoji, color, unit, what, extra=""):
    key, cover, n, k = AGRI[id]
    return _t(id, name, "agri", emoji, color, unit,
              f"≈ {what} (Stats NZ Agricultural Production Statistics, year to June 2022, by territorial authority). "
              + AGRI_RULE.format(cover=COVER_LABEL[cover], k=k, n=n, unit=unit) + extra,
              "statsnz_aps")


TYPES = [
    _t("hydro", "Hydro station", "energy", "💧", "#3fa7d6", "MW",
       f"Hydroelectric stations. {_mw('hydro')} nameplate. {IN_SERVICE}", ENERGY_SRC),
    _t("geothermal", "Geothermal station", "energy", "♨️", "#d9534f", "MW",
       f"Geothermal power stations, mostly on the Taupō Volcanic Zone fields and at Ngāwhā. {_mw('geothermal')} "
       f"nameplate. {IN_SERVICE}", ENERGY_SRC),
    _t("coal_plant", "Coal/gas station", "energy", "🏭", "#5a5a5a", "MW",
       f"Huntly's Rankine units, which burn coal or gas (EMI fuel 'coal/gas'). {_mw('coal_plant')}. {IN_SERVICE}",
       ENERGY_SRC),
    _t("gas_plant", "Gas station", "energy", "⚡", "#f08a24", "MW",
       f"Gas-fired stations (combined-cycle, peakers and large cogeneration). {_mw('gas_plant')} nameplate. Cogeneration "
       f"plants whose unit rows all repeat one nameplate are counted once. {IN_SERVICE}", ENERGY_SRC),
    _t("diesel", "Diesel peaker", "energy", "🛢️", "#8a6d3b", "MW",
       f"Diesel-fired peaking stations. {_mw('diesel')} nameplate. {IN_SERVICE}", ENERGY_SRC),
    _t("wind", "Wind farm", "energy", "🌬️", "#9fd8cb", "MW",
       f"Wind farms. {_mw('wind')} nameplate (stages of one farm are one site). {IN_SERVICE}", ENERGY_SRC),
    _t("solar", "Solar farm", "energy", "☀️", "#ffc93c", "MW",
       f"Grid-scale solar farms (rooftop solar is not included). {_mw('solar')} nameplate. {IN_SERVICE}", ENERGY_SRC),
    _t("battery", "Grid battery", "energy", "🔋", "#7bc96f", "MW",
       f"Grid-scale batteries. {_mw('battery')} nameplate. {IN_SERVICE}", ENERGY_SRC),
    _t("gas", "Gas field", "mineral", "🔥", "#8fb3c9", "km² permit area",
       "Producing gas and condensate fields, all in the Taranaki Basin: the fields named in the documented seed "
       "pipeline/seeds/petroleum_fields.csv, with the permit numbers, operators and outlines of NZP&M's petroleum "
       "permits (NIWA mirror, May 2025 snapshot). Value is the permit area, not production (MBIE's production by "
       "field could not be fetched); areas are not added up. Offshore fields keep their true position at sea and are "
       f"attached to the nearest land hex (up to {FIELD_SNAP_KM} km).", "nzpam_permits"),
    _t("oil", "Oil field", "mineral", "🛢️", "#3a2f2a", "km² permit area",
       "Producing oil fields in the Taranaki Basin, chosen and positioned as for gas fields (seeded field list, NZP&M "
       "permit areas, not production; not added up). Tui stopped producing in 2019 and is left off.",
       "nzpam_permits"),
    _t("gold", "Gold mine", "mineral", "🥇", "#d4af37", "kg/yr",
       "Hard-rock gold mines with production reported by mine in NZP&M's 2024 mining production statistics: Macraes "
       "(Otago) and Waihi (Waikato). Value is kilograms of gold in 2024. Placer gold (≈ 1.1 t from many small West "
       "Coast, Otago-Southland and Nelson-Tasman operations) is not reported by mine and is not mapped.",
       "nzpam_gold"),
    _t("coal_mine", "Coal mine", "mineral", "⛏️", "#4a4038", "tonnes/yr",
       f"Coal mines that produced at least {COAL_MINE_MIN_T:,} tonnes in 2024 (NZP&M production figures by mine). "
       "Private coal operations publish no production and are not mapped; Takitimu shows only its Crown-owned coal. "
       "Position: the centroid of the matching NZP&M mining permit, or the coalfield's settlement (seed "
       "pipeline/seeds/nzpam_sites.csv).", "nzpam_coal"),
    _t("ironsand", "Ironsand mine", "mineral", "🧲", "#6b5b73", "tonnes/yr",
       "Ironsand mines listed in NZP&M's 2024 mining production statistics: Taharoa and Waikato North Head (NZ "
       "Steel). NZP&M withholds ironsand production to keep the few producers' figures confidential, so the value "
       "is null. Positioned at the nearest gazetteer settlement.", "nzpam_gold"),
    _agri("dairy", "Dairy country", "🐄", "#f2efe4", "head", "dairy cattle at 30 June 2022"),
    _agri("kiwifruit", "Kiwifruit orchards", "🥝", "#7a9a3a", "ha", "kiwifruit canopy hectares"),
    _agri("vineyard", "Vineyards", "🍇", "#7b2d5b", "ha", "wine grape hectares planted"),
    _agri("sheep", "Sheep country", "🐑", "#e8e4d8", "head", "sheep at 30 June 2022"),
    _agri("beef", "Beef country", "🐂", "#8b5a3c", "head", "beef cattle at 30 June 2022"),
    _agri("deer", "Deer farms", "🦌", "#a0703c", "head", "farmed deer at 30 June 2022"),
    _agri("plantation", "Plantation forest", "🌲", "#2f5d3a", "ha",
          "hectares of exotic plantation forest on farms",
          " The farm survey undercounts large corporate forests (Kaingaroa and other forestry company estates), so "
          "plantation values are low and marked ≈."),
]
# Every source behind a type's values or positions (`source` names the main one). Farm types are spread by LCDB land
# cover; mines are positioned from NZP&M permits or the LINZ Gazetteer.
TYPE_SOURCES = {
    "coal_mine": ["nzpam_coal", "nzpam_permits", "linz_gazetteer"],
    "gold": ["nzpam_gold", "nzpam_permits", "linz_gazetteer"],
    "ironsand": ["nzpam_gold", "linz_gazetteer"],
    "gas": ["nzpam_permits"], "oil": ["nzpam_permits"],
}
for _t_ in TYPES:
    _t_["sources"] = TYPE_SOURCES.get(_t_["id"]) or (["statsnz_aps", "lcdb"] if _t_["category"] == "agri"
                                                    else [_t_["source"]])
RANK = {t["id"]: i for i, t in enumerate(TYPES)}
# An empty, contract-valid resources.json (what M2–M4 shipped); tests use it to check the "no MW types" paths.
PLACEHOLDER = {"types": [], "items": [], "summary": {"note": "No resources mapped.", "national": {}, "regions": {}}}
NOT_ADDITIVE = {"oil", "gas"}
SUMMARY_NOTE = ("Totals of the mapped sites only: each type has a size threshold (see its description), so these are "
                "not a region's or the nation's full capacity or output. Oil and gas values are permit areas and are "
                "not summed. Farm values are ≈, spread from territorial authority totals.")


# --- helpers -------------------------------------------------------------------------------------------------------


def fold(s: str) -> str:
    """Case- and macron-insensitive key."""
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").lower().strip()


_UNIT_SUFFIX = re.compile(r"\s*(\((stage|unit)\s*\w+\)|\b(unit|stage)\s+([ivx]+|\d+)|\b\d+)$", re.I)
_FARM_WORDS = re.compile(r"\s+(wind farm|solar farm|power station|station)$", re.I)


def site_name(plant: str) -> str:
    """Display name of a unit's site: the plant name without its unit/stage suffix ('Huntly Rankine 1' → 'Huntly
    Rankine', 'Patea unit 2' → 'Patea', 'Kaiwera Downs (Stage 2)' → 'Kaiwera Downs', 'Te Mihi 1' → 'Te Mihi').
    Letters are kept: Ōhau A, B and C are separate stations."""
    name = " ".join((plant or "").split())
    while True:
        new = _UNIT_SUFFIX.sub("", name).strip()
        if new == name or not new:
            return name
        name = new


def site_key(plant: str) -> str:
    """Grouping key: the folded site name without a trailing 'wind farm'/'solar farm'/'station'
    ('Tararua Wind Farm 3' and 'Tararua stage I' → 'tararua')."""
    return fold(_FARM_WORDS.sub("", site_name(plant)))


def group_sites(units: list[dict]) -> dict[tuple[str, str], list[dict]]:
    """(resource type, site key) → units. Cogeneration units (tech COG) of one plant that all repeat one nameplate
    are collapsed to a single unit (EMI repeats the plant's nameplate on each unit row: Whareroa)."""
    groups: dict = defaultdict(list)
    for u in units:
        t = FUEL_TYPE.get(u["fuel"])
        if t is None or u["mw"] is None:
            continue
        groups[(t, site_key(u["plant"]))].append(u)
    for k, us in groups.items():
        if len(us) > 1 and all(u["tech_code"] == "COG" for u in us) and len({u["plant"] for u in us}) == 1 \
                and len({u["mw"] for u in us}) == 1:
            groups[k] = [us[0]]
    return dict(groups)


def _years(units) -> str:
    ys = sorted({u["commissioned"] for u in units if u.get("commissioned") and u["commissioned"] > 1900})
    if not ys:
        return ""
    return f", commissioned {ys[0]}" if len(ys) == 1 else f", commissioned {ys[0]}–{ys[-1]}"


def _n(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _tidy_operator(op: str | None) -> str:
    if not op:
        return "operator not listed"
    op = re.sub(r"\s+(Limited|Ltd\.?|LP)$", "", op.strip(), flags=re.I)
    if not op.isupper():
        return op
    return " ".join(w if w in ACRONYMS else w.title() for w in op.split())


def read_seed_csv(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    body = "\n".join(line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#"))
    return list(csv.DictReader(io.StringIO(body)))


class Placer:
    """lon/lat → (x, y, land cell). x/y are the true map position; `cell` is the land hex holding it, else the
    nearest land hex whose centre is within `snap_km` (by hex rings), else -1."""

    def __init__(self, world: dict):
        self.proj = MapProjection(**world["projection"])
        self.grid = HexGrid(**world["grid"])
        self.owner = world["owner"]

    def rings_for(self, km: float) -> int:
        return math.ceil(km / (math.sqrt(3) * self.grid.radius))

    def land_cell(self, x: float, y: float, snap_km: float, region: int | None = None) -> int:
        """`region` (owner index) restricts the snap to that region's hexes (offshore fields → their basin's coast)."""
        cell = self.grid.cell_at(x, y)
        if cell < 0:
            return -1
        if self.owner[cell] >= 0 and (region is None or self.owner[cell] == region):
            return cell
        seen, frontier = {cell}, [cell]
        for _ in range(self.rings_for(snap_km)):
            ring = []
            for c in frontier:
                for n in self.grid.neighbours(c):
                    if n not in seen:
                        seen.add(n)
                        ring.append(n)
            land = [n for n in ring if self.owner[n] >= 0 and (region is None or self.owner[n] == region)
                    and _dist2(self.grid.center(*self.grid.col_row(n)), (x, y)) <= snap_km ** 2 * 1.0001]
            if land:
                return min(land, key=lambda n: _dist2(self.grid.center(*self.grid.col_row(n)), (x, y)))
            frontier = ring
        return -1

    def __call__(self, lon: float, lat: float, snap_km: float = OFFSHORE_SNAP_KM, region: int | None = None):
        x, y = self.proj(lon, lat)
        return x, y, self.land_cell(x, y, snap_km, region)


def _dist2(a, b) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def _item(type_id, name, x, y, cell, value, detail, **extra):
    return {"type": type_id, "name": name, "x": round(x, 1), "y": round(y, 1), "cell": cell, "value": value,
            "detail": detail, **extra}


# --- energy --------------------------------------------------------------------------------------------------------


def power_stations(place: Placer, ta_name) -> tuple[list[dict], list[str]]:
    eg = load_interim("ea_generation")
    notes = []
    dropped = [f"{u['plant']} ({u['mw']:g} MW, {u['poc']})" for u in eg["unpositioned"]]
    if dropped:
        notes.append(f"{len(dropped)} current unit(s) without a position (no NSP coordinates, no pin) left out: "
                     + ", ".join(dropped))
    items = []
    for (t, _), us in sorted(group_sites([u for u in eg["units"] if u["lon"] is not None]).items()):
        mw = sum(u["mw"] for u in us)
        if mw < SITE_MIN_MW[t] or mw <= 0:
            continue
        lon = sum(u["lon"] * u["mw"] for u in us) / mw
        lat = sum(u["lat"] * u["mw"] for u in us) / mw
        x, y, cell = place(lon, lat)
        if cell < 0:
            notes.append(f"{us[0]['plant']}: no land hex within {OFFSHORE_SNAP_KM} km, left out")
            continue
        lead = max(us, key=lambda u: u["mw"])
        names = Counter()
        for u in us:
            names[site_name(u["plant"])] += u["mw"]
        name = names.most_common(1)[0][0]
        name = NAME_FIX.get(name, name)
        ops = list(dict.fromkeys(_tidy_operator(u["operator"]) for u in us))
        pinned = [u for u in us if u["position"] == "pin"]
        pin_src = sorted({u["pin_source"] for u in pinned if u.get("pin_source")})
        detail = (f"{', '.join(ops)}, {ta_name(cell, x, y)}; {_n(len(us), 'EA dispatch unit')}{_years(us)}"
                  + ("; peaking plant" if all(u["peaking"] for u in us) else "")
                  + (f"; position: {'; '.join(pin_src)}" if len(pinned) == len(us) and pin_src else
                     "; position: MW-weighted mean of grid connection points and a Wikidata pin" if pinned else
                     f"; position: grid connection point {lead['poc']}"))
        items.append(_item(t, name, x, y, cell, round(mw, 1), detail))
    return items, notes


# --- minerals ------------------------------------------------------------------------------------------------------


def _site_positions(permits: dict, gaz: list[dict]) -> dict[tuple[str, str], dict]:
    """(kind, folded mine name) → {lon, lat, how} from the nzpam_sites seed."""
    by_place = {}
    for n in gaz:
        if n.get("category") == "settlement" and n["name"] not in by_place:
            by_place[n["name"]] = n
    out = {}
    for r in read_seed_csv(SITES_SEED):
        pos = None
        permit = (r.get("permit") or "").strip()
        place = (r.get("place") or "").strip()
        if permit:
            p = permits.get(permit)
            if p is None or not p.get("centroid"):
                raise RuntimeError(f"nzpam_sites.csv: permit {permit} ({r['name']}) is not in nzpam_permits")
            pos = {"lon": p["centroid"][0], "lat": p["centroid"][1],
                   "how": f"centroid of {p['type'].lower()} {permit} ({p['operation']})"}
        elif place:
            g = by_place.get(place)
            if g is None:
                raise RuntimeError(f"nzpam_sites.csv: settlement {place!r} ({r['name']}) is not in the gazetteer")
            pos = {"lon": g["lon"], "lat": g["lat"], "how": f"at {place} (LINZ Gazetteer settlement)"}
        if pos:
            out[(r["kind"], fold(r["name"]))] = pos
    return out


def _mine_name(name: str) -> str:
    return re.sub(r"\s+mine$", "", name.strip(), flags=re.I)


def mines(place: Placer, ta_name, permits: dict, gaz: list[dict]) -> tuple[list[dict], list[str]]:
    pos = _site_positions(permits, gaz)
    items, notes = [], []

    def put(kind, name, value, detail):
        p = pos.get((kind, fold(name)))
        if p is None:
            notes.append(f"{kind} {name}: no position in nzpam_sites.csv, left out")
            return
        x, y, cell = place(p["lon"], p["lat"])
        if cell < 0:
            notes.append(f"{kind} {name}: no land hex near its position, left out")
            return
        items.append(_item(kind, name, x, y, cell, value, f"{detail}; {ta_name(cell, x, y)}; position {p['how']}"))

    coal = load_interim("nzpam_coal")
    for m in coal["mines"]:
        if m["tonnes"] is None or m["tonnes"] < COAL_MINE_MIN_T:
            continue
        marks = "; " + "; ".join(m["markers"]) if m["markers"] else ""
        put("coal_mine", m["mine"], m["tonnes"],
            f"{m['type'] or 'Mine'} {m['rank'] or 'coal'} mine, {m['coalfield']} coalfield, {m['operator']} "
            f"({coal['year']}{marks})")
    gold = load_interim("nzpam_gold")
    year = gold["year"]
    for m in gold["gold"]["mines"]:
        if m["name"].lower().startswith(("placer", "other")):
            continue
        kg = m["kg"].get(str(year), m["kg"].get(year))
        name = _mine_name(m["name"])
        op = GOLD_OPERATORS.get(fold(name))
        put("gold", name, None if kg is None else round(kg),
            f"Gold mine, kg produced in {year}" + (f", {op}" if op else ""))
    for name in gold["ironsand"]["mines"]:
        put("ironsand", name, None, "Ironsand mine; production withheld by NZP&M for confidentiality (null)")
    return items, notes


def fields(place: Placer, ta_name, abbrs: list[str]) -> tuple[list[dict], list[str]]:
    items, notes = [], []
    pet = load_interim("nzpam_permits")["petroleum"]
    for f in load_interim("nzpam_permits")["fields"]:
        basin = pet[f["permits"][0]].get("basin")
        region = abbrs.index(FIELD_REGION[basin]) if basin in FIELD_REGION else None
        if f["status"] != "producing":
            notes.append(f"{f['field']} ({f['kind']}): {f['status']}, left off the map")
            continue
        x, y, cell = place(f["lon"], f["lat"], FIELD_SNAP_KM, region)
        if cell < 0:
            notes.append(f"{f['field']}: no land hex within {FIELD_SNAP_KM} km, left out")
            continue
        perms = ", ".join(f["permits"])
        detail = (f"{', '.join(_tidy_operator(o) for o in f['operators'])}; "
                  f"{'offshore Taranaki Basin, shown at sea and tied to the coast near ' if f['offshore'] else ''}"
                  f"{ta_name(cell)}; petroleum permit{'s' if len(f['permits']) > 1 else ''} {perms}")
        items.append(_item(f["kind"], f["field"], x, y, cell, round(f["area_km2"]) if f["area_km2"] else None, detail))
    return items, notes


# --- farm ----------------------------------------------------------------------------------------------------------


def lcdb_class_area(place: Placer, codes: dict[str, int]) -> dict[str, list[float]]:
    """Per land cell, km² of the given LCDB classes ({key: class code}), counting each 500 m pixel of the LCDB raster
    (pixel area from dx·dy) in the hex holding its centre."""
    lcdb = load_interim("lcdb")
    grid, proj = place.grid, place.proj
    out = {k: [0.0] * grid.size for k in codes}
    for g in (lcdb, lcdb["chathams"]):
        legend = {ch: int(code) for ch, code in lcdb["legend"].items()}
        want = {ch: k for ch, code in legend.items() for k, c in codes.items() if code == c}
        x0, y0, dx, dy = float(g["x0"]), float(g["y0"]), float(g["dx"]), float(g["dy"])
        px_km2 = abs(dx * dy) / 1e6
        for r, row in enumerate(g["rows"]):
            for ch, key in want.items():
                start = row.find(ch)
                while start >= 0:
                    lon, lat = NZTM.inverse(x0 + start * dx, y0 + r * dy)
                    cell = grid.cell_at(*proj(lon, lat))
                    if cell >= 0 and place.owner[cell] >= 0:
                        out[key][cell] += px_km2
                    start = row.find(ch, start + 1)
    return out


def farm(place: Placer, world: dict, wjson: dict, ta_name) -> tuple[list[dict], dict]:
    aps = load_interim("statsnz_aps")
    grid, owner = place.grid, place.owner
    hex_area = 1.5 * math.sqrt(3) * grid.radius ** 2
    samples, tas = world["ta_samples"], world["tas"]
    pct = world["pct"]
    covers = {"pasture": [pct["pasture"][i] / 100 * hex_area if owner[i] >= 0 else 0.0 for i in range(grid.size)]}
    covers.update(lcdb_class_area(place, {"lcdb33": 33, "lcdb71": 71}))
    # Share of each land cell in each TA (by its sample points).
    shares: list[dict] = [dict() for _ in range(grid.size)]
    for i, s in enumerate(samples):
        if owner[i] < 0 or not s:
            continue
        hit = [k for k in s if k >= 0]
        for k in hit:
            shares[i][k] = shares[i].get(k, 0) + 1 / len(hit)
    items, stats = [], {}
    for tid, (key, cover, top_n, per_ta) in AGRI.items():
        unit, tname = next((t["unit"], t["name"]) for t in TYPES if t["id"] == tid)
        total = [((aps["tas"].get(c) or {}).get("values") or {}).get(key) for c in tas]
        w = covers[cover]
        ta_w = defaultdict(float)
        for i in range(grid.size):
            for k, f in shares[i].items():
                ta_w[k] += w[i] * f
        ranked = sorted((k for k in range(len(tas)) if total[k]), key=lambda k: -total[k])[:top_n]
        top = set(ranked)
        placed = 0
        cand = defaultdict(list)  # top TA → [(value, cell)]
        for i in range(grid.size):
            if not shares[i] or w[i] <= 0:
                continue
            for k, f in shares[i].items():
                if k in top and ta_w[k]:
                    cand[k].append((total[k] * w[i] * f / ta_w[k], i))
        per_cell: dict[int, tuple[float, int]] = {}
        for k in ranked:
            for v, i in sorted(cand[k], key=lambda t: (-t[0], t[1]))[:per_ta]:
                if v > per_cell.get(i, (0, -1))[0]:
                    per_cell[i] = (v, k)
        for i, (v, k) in sorted(per_cell.items()):
            x, y = grid.center(*grid.col_row(i))
            ta = wjson["tas"][k]
            value = int(round(v, -2)) if v >= 1000 else int(round(v))
            items.append(_item(tid, f"{tname}, {ta['name']}", x, y, i, value,
                               f"≈ {value:,} {unit} in this hex (spread from {ta['name']}'s APS 2022 total of "
                               f"{total[k]:,.0f} {unit} by its {COVER_LABEL[cover].split(' (')[0]}); {ta_name(i)}",
                               ta=ta["code"], approx=True))
            placed += 1
        stats[tid] = {"icons": placed, "top_tas": [wjson["tas"][k]["name"] for k in ranked],
                      "suppressed_tas": sum(1 for v in total if v is None)}
    return items, stats


# --- locate / summary / build --------------------------------------------------------------------------------------


def locate(items: list[dict], world: dict, wjson: dict, cities: list[dict]) -> None:
    """Set `region` (ISO abbr of the cell's owner) and `fua` (cities.json id whose footprint holds the cell)."""
    abbrs = [r["abbr"] for r in wjson["regions"]]
    fua_of = {}
    for c in cities:
        for cell in c.get("footprint") or []:
            fua_of.setdefault(cell, c["id"])
        fua_of.setdefault(c["cell"], c["id"])
    owner = world["owner"]
    for it in items:
        c = it["cell"]
        it["region"] = abbrs[owner[c]] if 0 <= c < len(owner) and owner[c] >= 0 else None
        it["fua"] = fua_of.get(c)


def summarize(items: list[dict], types: list[dict]) -> dict:
    """National and per-region {type: {count, value, unit}} over the mapped items."""
    def blank(t):
        return {"count": 0, "value": None if t["id"] in NOT_ADDITIVE else 0, "unit": t["unit"]}

    by_id = {t["id"]: t for t in types}
    national = {t["id"]: blank(t) for t in types}
    regions: dict[str, dict] = {}
    for it in items:
        t = by_id[it["type"]]
        rows = [national[t["id"]]]
        if it.get("region"):
            rows.append(regions.setdefault(it["region"], {}).setdefault(t["id"], blank(t)))
        for row in rows:
            row["count"] += 1
            if row["value"] is not None and it["value"] is not None:
                row["value"] += it["value"]
                row["_known"] = True
    for row in [*national.values(), *(r for st in regions.values() for r in st.values())]:
        # A type whose mapped items all have a null value (ironsand: production withheld) sums to null, not 0.
        if not row.pop("_known", False) and row["count"]:
            row["value"] = None
        if row["value"] is not None:
            row["value"] = round(row["value"], 1) if isinstance(row["value"], float) else row["value"]
    return {"note": SUMMARY_NOTE, "national": national, "regions": dict(sorted(regions.items()))}


def energy_threshold_text() -> str:
    """The MW thresholds in words, for regions.json energy notes."""
    return (f"hydro stations of {SITE_MIN_MW['hydro']} MW or more; wind, solar, battery and geothermal sites of "
            f"{SITE_MIN_MW['wind']} MW or more; gas stations of {SITE_MIN_MW['gas_plant']} MW or more; diesel of "
            f"{SITE_MIN_MW['diesel']} MW or more; Huntly's coal/gas units")


def build() -> None:
    world = load_interim("_world")
    wjson = json.loads((WEB_DATA / "world.json").read_text())
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    place = Placer(world)
    ta_idx = world["ta"]

    ta_by_code = {t["code"]: t["name"] for t in wjson["tas"]}
    ta_ids, ta_shapes = [], []
    for t in load_interim("statsnz_boundaries")["tas"]:
        if t["code"] in ta_by_code and t.get("rings"):
            ta_ids.append(t["code"])
            ta_shapes.append(Shape([[place.proj(lon, lat) for lon, lat in r] for r in t["rings"]]))
    ta_index = ShapeIndex(ta_shapes, 50.0)

    def ta_name(cell: int, x: float | None = None, y: float | None = None) -> str:
        """The TA holding the point (x, y) when given (a site's true position), else the cell's TA."""
        if x is not None:
            k = ta_index.locate(x, y)
            if k >= 0:
                return ta_by_code[ta_ids[k]]
        k = ta_idx[cell] if 0 <= cell < len(ta_idx) else -1
        return wjson["tas"][k]["name"] if k is not None and k >= 0 else "at sea"

    permits = load_interim("nzpam_permits")
    gaz = load_interim("linz_gazetteer")["names"]
    items, notes = power_stations(place, ta_name)
    m_items, m_notes = mines(place, ta_name, permits["minerals"], gaz)
    f_items, f_notes = fields(place, ta_name, [r["abbr"] for r in wjson["regions"]])
    a_items, a_stats = farm(place, world, wjson, ta_name)
    items += m_items + f_items + a_items
    notes += m_notes + f_notes
    items.sort(key=lambda it: (RANK[it["type"]], -(it["value"] or 0), it["name"]))
    locate(items, world, wjson, cities)
    present = {it["type"] for it in items}
    types = [t for t in TYPES if t["id"] in present]
    sources = list(dict.fromkeys(x for t in types for x in t["sources"]))
    doc = {"types": types, "sources": sources, "items": items, "summary": summarize(items, types), "notes": notes,
           "agri_rule": {t: {"top_tas": n, "hexes_per_ta": k, "cover": COVER_LABEL[c]} for t, (_, c, n, k) in AGRI.items()}}
    write_web("resources.json", doc)
    counts = Counter(it["type"] for it in items)
    print("    " + ", ".join(f"{t['id']} {counts[t['id']]}" for t in TYPES))
    for t, s in a_stats.items():
        print(f"    {t}: {s['icons']} icons from the top {len(s['top_tas'])} TAs ({', '.join(s['top_tas'][:4])}…)")
    for n in notes:
        print(f"    note: {n}")


# --- builder check (pipeline check → "builder checks") -------------------------------------------------------------


def check(web_dir: Path) -> list[tuple[str, str]]:
    """Resources-specific checks on top of check.py's core resources.json validation: type list and units against
    the contract, agri items' `ta`/`approx`, MW sanity, the biggest sites, the agri icon range."""
    p = Path(web_dir) / "resources.json"
    if not p.exists():
        return [("NOTE", "resources.json not built")]
    doc = json.loads(p.read_text())
    out: list[tuple[str, str]] = []
    want_units = {t["id"]: t["unit"] for t in TYPES}
    types = {t.get("id"): t for t in doc.get("types", []) if isinstance(t, dict)}
    if not types:
        return [("NOTE", "resources.json has no types (placeholder)")]
    bad = [k for k, t in types.items() if k not in want_units or t.get("unit") != want_units[k]]
    if bad:  # check.py core validates the shape; this is the v3 type list and units, a WARN for a stale file
        out.append(("WARN", f"types not in the v3 list or with a different unit: {bad}"))
    for k, t in types.items():
        if t.get("category") == "agri" and "Placement rule" not in (t.get("description") or ""):
            out.append(("FAIL", f"agri type {k}: description must publish the placement rule"))
    items = [it for it in doc.get("items", []) if isinstance(it, dict)]
    agri_bad = [it.get("name") for it in items if types.get(it.get("type"), {}).get("category") == "agri"
                and (not isinstance(it.get("ta"), str) or it.get("approx") is not True)]
    if agri_bad:
        out.append(("FAIL", f"{len(agri_bad)} agri items without ta / approx: true (e.g. {agri_bad[:3]})"))
    zero = [it.get("name") for it in items if it.get("value") == 0]
    if zero:
        out.append(("WARN", f"{len(zero)} items with value 0 (missing must be null): {zero[:5]}"))
    counts = Counter(it.get("type") for it in items)
    for k, t in types.items():
        if t.get("category") == "agri" and not 10 <= counts[k] <= 40:
            out.append(("WARN", f"agri type {k}: {counts[k]} icons, outside the 10–40 target"))
    mw = sorted((it for it in items if types.get(it.get("type"), {}).get("unit") == "MW"),
                key=lambda it: -(it.get("value") or 0))
    if mw:
        top = mw[0]
        if not (top.get("type") == "hydro" and "manap" in fold(top.get("name", "")) and 700 <= top["value"] <= 900):
            out.append(("NOTE", f"largest power site is {top.get('name')} {top.get('value')} MW, expected Manapōuri ≈ 800"))
        out.append(("PASS", f"{len(mw)} power sites, {sum(it['value'] or 0 for it in mw):,.0f} MW mapped; largest "
                            + ", ".join(f"{it['name']} {it['value']:,.0f}" for it in mw[:5])))
    no_region = sum(1 for it in items if it.get("region") is None)
    if no_region:
        out.append(("WARN", f"{no_region} items without a region"))
    out.append(("PASS", "items per type: " + ", ".join(f"{k} {counts[k]}" for k in types)))
    if not any(lvl in ("FAIL", "WARN", "NOTE") for lvl, _ in out):
        out.append(("PASS", "resources.json matches the v3 type list; agri items carry ta and approx"))
    return out
