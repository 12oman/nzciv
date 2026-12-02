"""pipeline.check on a tiny synthetic dataset (a 3×2 grid): a v3 world.json plus the other files in their v2 shapes."""

import copy
import json
import math
import tempfile
import unittest
from pathlib import Path

from pipeline import check

YIELDS = {"food": 10, "production": 20, "gold": 3.5e9, "science": 5, "culture": None}
ECON = {"population": 1000, "employed": 500, "yields": YIELDS, "jobs": {"agriculture": 10, "mining": None},
        "median_income": 60000, "median_rent": 1200, "home_value": 300000, "unemployment": 0.05, "rent_burden": 0.3,
        "gdp": 3.5e9, "gdp_year": 2024, "growth": 0.031, "growth_years": [2021, 2025]}
HEX_AREA = 1.5 * math.sqrt(3) * 25.0**2


def world_v3():
    """The world part of the fixture (DATA_CONTRACTS v3): grid 3×2, cells 0 and 1 Northland (TAs 001/002), cells 3
    and 4 Auckland, cells 2 and 5 sea. No inset (the inset rules have their own tests below)."""
    owner = [0, 0, -1, 1, 1, -1]
    return {
        "version": 3, "grid": {"radius": 25.0, "cols": 3, "rows": 2}, "width": 120.0, "height": 60.0, "margin": 0,
        "projection": {"kind": "albers", "lat1": -36.0, "lat2": -46.0, "lat0": -41.0, "lon0": 173.0, "R": 6371.0088,
                       "min_x": -100.0, "max_y": 700.0, "margin": 0, "insets": []},
        "owner": owner, "ta": [0, 0, -1, 1, 1, -1], "elev": [10, 20, -50, 30, 40, -100],
        "water": [0, 0, 1, 0, 0, 1], "relief": [0, 1, 0, 0, 2, 0], "cover": [1, 7, 0, 9, 5, 0],
        "pct": {k: [(50 if k == "forest" else 20 if k == "indigenous" else 0) if o >= 0 else 0 for o in owner]
                for k in check.PCT_KEYS},
        "tables": {
            "water": [{"id": i, "name": n} for i, n in enumerate(["Land", "Ocean", "Coast", "Lake"])],
            "relief": [{"id": i, "name": n} for i, n in enumerate(["Flat", "Hills", "Mountains", "Peaks"])],
            "cover": [{"id": 0, "key": "none", "name": "None"}]
            + [{"id": i, "key": k, "name": k, "color": "#123456", "lcdb": [i]} for i, k in enumerate(check.COVER_KEYS) if i],
        },
        "regions": [{"code": "01", "abbr": "NTL", "name": "Northland", "full": "Northland Region", "ranked": True},
                    {"code": "02", "abbr": "AUK", "name": "Auckland", "full": "Auckland", "ranked": True}],
        "tas": [{"code": "001", "name": "Far North District"}, {"code": "002", "name": "Whangarei District"}],
        "rivers": [{"name": "Wairoa", "rank": 1, "pts": [1.0, 1.0, 50.0, 30.0]}],
    }


def dataset():
    """A v3 world plus the files not yet ported to v3 (cities, states, lenses, resources, counties: v2 shapes with NZ
    region abbreviations), so every section of check still has a fixture until its milestone lands."""
    world = world_v3()
    # v2 key kept only for the builder checks not yet ported (military, disasters: M5); check_world ignores it.
    world["counties"] = [{"geoid": "01001", "name": "A County"}, {"geoid": "01003", "name": "B County"}]
    # Ranks: equal values keep population order; Small has the higher GDP per person (same GDP, fewer people).
    city_ranks = {"population": 1, "gdp": 1, "gdp_per_capita": 2, "growth": 1,
                  **{k: (None if v is None else 1) for k, v in YIELDS.items()}}
    cities = [
        {"id": "10000", "name": "Big", "full": "Big, NTL", "states": ["NTL"], "metro": True, "capital": True,
         "x": 1.0, "y": 1.0, "cell": 0, **ECON, "counties": ["01001"], "footprint": [0, 1],
         "pop_series": {"2020": 990, "2021": 995, "2025": 1020}, "ranks": city_ranks, "peers": ["10001"]},
        {"id": "10001", "name": "Small", "full": "Small, NTL", "states": ["NTL"], "metro": False, "capital": False,
         "x": 40.0, "y": 40.0, "cell": 4, **ECON, "population": 10, "counties": ["01003"], "footprint": [3, 4],
         "pop_series": None, "ranks": {k: (None if v is None else (1 if k == "gdp_per_capita" else 2))
                                       for k, v in city_ranks.items()}, "peers": ["10000"]},
    ]
    # Two states, so ranks have an order to check. Yields: AL > AK except culture (null in both).
    ranks = {k: (None if v is None else 1) for k, v in YIELDS.items()}
    small = {k: (None if v is None else v / 2) for k, v in YIELDS.items()}
    land = {k: (0.5 if k == "forest" else 0.0) for k in check.PCT_KEYS}
    energy = {"unit": "MW", "total": 100, "by_type": {"nuclear": 100}, "sites": {"nuclear": 1}, "note": "mapped sites only"}
    states = [{"fips": "01", "abbr": "NTL", "name": "Northland", **ECON, "ranks": ranks,
               "label": {"x": 10, "y": 10, "angle": 0, "size": 12}, "land": land, "energy": energy},
              {"fips": "02", "abbr": "AUK", "name": "Auckland", **ECON, "yields": small,
               "ranks": {k: (None if v is None else 2) for k, v in ranks.items()}, "land": None,
               "energy": {**energy, "total": 0, "by_type": {"nuclear": 0}, "sites": {"nuclear": 0}}}]
    nation = {"vintage": "ACS 2025 1-year", "year": 2025, "gdp_vintage": None, "nation": ECON, "industries": {"agriculture": "Agriculture"},
              "yields": [{"key": k, "icon": f"y-{k}", "emoji": "*", "label": k, "color": "#7fbf3f", "unit": "workers", "description": "d"}
                         for k in check.YIELD_KEYS]}
    # Population 2000 + 1000 spread as density over full-land cells → conserves exactly.
    d0, d1 = 1000 / (2 * HEX_AREA), 2000 / (2 * HEX_AREA)
    lenses = {"vintage": "ACS 2024 5-year", "groups": [{"id": "people", "name": "People"}],
              "lenses": [{"id": "density", "group": "people", "name": "Population", "icon": "l-people", "emoji": "*",
                          "unit": "people / km²", "format": "float", "scale": "log", "domain": [1, 2000],
                          "ramp": ["#000000", "#ffffff"], "higher_is": "neutral", "source": "acs_5yr", "description": "d",
                          "values": [d0, d0, None, d1, d1, None]}]}
    sources = [{"id": "acs_5yr", "title": "ACS", "publisher": "Census", "homepage": "h", "license": "pd", "description": "d",
                "used_for": ["lenses"], "vintage": "2024", "files": [{"file": "a", "url": "u", "retrieved": "t", "sha256": "s", "bytes": 1}]}]
    resources = {"types": [{"id": "nuclear", "name": "Nuclear", "category": "energy", "emoji": "*", "icon": "r-n", "color": "#e8d44d",
                            "unit": "MW", "description": "≥ 1 MW", "source": "acs_5yr"}],
                 "items": [{"type": "nuclear", "name": "P", "x": 5.0, "y": 5.0, "cell": 0, "value": 100, "detail": "",
                            "state": "NTL", "cbsa": "10000"}],
                 "summary": {"note": "mapped sites only", "national": {"nuclear": {"count": 1, "value": 100, "unit": "MW"}},
                             "states": {"NTL": {"nuclear": {"count": 1, "value": 100, "unit": "MW"}}}}}
    county_fields = [{"key": k, "label": k, "format": f, "unit": None, "higher_is": "neutral", "source": "acs_5yr",
                      "description": "d"}
                     for k, f in [("geoid", "text"), ("name", "text"), ("state", "text"), ("population", "int"),
                                  ("land_km2", "km2"), ("density", "float"), ("poverty", "pct"), ("cbsa", "text")]]
    counties = {"vintage": "ACS 2024 5-year", "fields": county_fields, "columns": [f["key"] for f in county_fields],
                "rows": [["01001", "A County", "NTL", 1000, 100.0, 10.0, 0.12, "10000"],
                         ["01003", "B County", "NTL", 2000, 50.0, 40.0, None, None]]}
    interim = {
        "_world": {"data": {"counties": ["01001", "01003"], "county_samples": [[0] * 7, [0] * 7, [], [1] * 7, [1] * 7, []]}},
        "acs_5yr": {"data": {"geos": {"0500000US01001": {"B01003_001": 1000.0}, "0500000US01003": {"B01003_001": 2000.0}}}},
    }
    return {"world.json": world, "cities.json": cities, "states.json": states, "nation.json": nation,
            "lenses.json": lenses, "sources.json": sources, "resources.json": resources, "counties.json": counties}, interim


class CheckTest(unittest.TestCase):
    def run_check(self, web, interim):
        with tempfile.TemporaryDirectory() as tmp:
            wd, idir = Path(tmp) / "web", Path(tmp) / "interim"
            wd.mkdir()
            idir.mkdir()
            for name, doc in web.items():
                if doc is not None:
                    (wd / name).write_text(json.dumps(doc))
            for name, doc in interim.items():
                (idir / f"{name}.json").write_text(json.dumps(doc))
            return check.run(wd, idir, quiet=True)

    def levels(self, rep, level):
        return [m for lv, m in rep.lines if lv == level]

    def test_clean_dataset_passes(self):
        rep = self.run_check(*dataset())
        self.assertEqual(self.levels(rep, "FAIL"), [])
        self.assertEqual(self.levels(rep, "WARN"), [])
        self.assertTrue(any("density conservation" in m and "100.00%" in m for m in self.levels(rep, "PASS")))

    def test_missing_optional_is_a_note(self):
        web, interim = dataset()
        web["resources.json"] = None
        web["counties.json"] = None
        for s in web["states.json"]:
            s["energy"] = None  # what states.py writes when resources.json is not built
        rep = self.run_check(web, interim)
        self.assertFalse(rep.failed)
        notes = " | ".join(self.levels(rep, "NOTE"))
        self.assertIn("resources.json", notes)
        self.assertIn("counties.json", notes)

    def test_oil_summary_value_is_null(self):
        web, interim = dataset()
        res = web["resources.json"]
        res["types"].append({**res["types"][0], "id": "oil", "unit": "km² play area"})
        res["items"].append({**res["items"][0], "type": "oil", "value": 5000})
        res["summary"]["national"]["oil"] = {"count": 1, "value": None, "unit": "km² play area"}
        res["summary"]["states"]["NTL"]["oil"] = {"count": 1, "value": None, "unit": "km² play area"}
        self.assertFalse(self.run_check(web, interim).failed)
        res["summary"]["national"]["oil"]["value"] = 5000
        self.assertTrue(self.run_check(web, interim).failed)

    def test_missing_required_fails(self):
        web, interim = dataset()
        web["world.json"] = None
        self.assertTrue(self.run_check(web, interim).failed)

    def test_v1_world_fails(self):
        web, interim = dataset()
        del web["world.json"]["version"]
        rep = self.run_check(web, interim)
        self.assertTrue(any("version" in m for m in self.levels(rep, "FAIL")))

    def test_contract_violations(self):
        cases = {
            "lens value on water": lambda w: w["lenses.json"]["lenses"][0]["values"].__setitem__(2, 5.0),
            "lens wrong length": lambda w: w["lenses.json"]["lenses"][0]["values"].pop(),
            "owner out of range": lambda w: w["world.json"]["owner"].__setitem__(0, 7),
            "relief on water": lambda w: w["world.json"]["relief"].__setitem__(2, 2),
            "pct over 100": lambda w: w["world.json"]["pct"]["crop"].__setitem__(0, 90),
            "cities unsorted": lambda w: w["cities.json"].reverse(),
            "duplicate city id": lambda w: w["cities.json"][1].__setitem__("id", "10000"),
            "bad yield key": lambda w: w["cities.json"][0].__setitem__("yields", {"food": 1}),
            "unemployment as percent": lambda w: w["states.json"][0].__setitem__("unemployment", 5.0),
            "state order": lambda w: w["states.json"].reverse(),
            "bad resource type": lambda w: w["resources.json"]["items"][0].__setitem__("type", "unicorn"),
            "sources without sha": lambda w: w["sources.json"][0]["files"][0].pop("sha256"),
            "rank too big": lambda w: w["states.json"][0]["ranks"].__setitem__("food", 9),
            "string population": lambda w: w["nation.json"]["nation"].__setitem__("population", "1000"),
            "water above sea level": lambda w: w["world.json"]["elev"].__setitem__(2, 500),
            "state missing econ fields": lambda w: [w["states.json"][0].pop(k) for k in ("gdp", "median_income", "unemployment")],
            "ranks missing yield keys": lambda w: w["states.json"][0].__setitem__("ranks", {"food": 1}),
            "ranks not a permutation": lambda w: w["states.json"][1]["ranks"].__setitem__("food", 1),
            "ranks against yield order": lambda w: (w["states.json"][0]["ranks"].__setitem__("gold", 2),
                                                   w["states.json"][1]["ranks"].__setitem__("gold", 1)),
            "rank on null yield": lambda w: w["states.json"][0]["ranks"].__setitem__("culture", 1),
            "nation missing econ fields": lambda w: [w["nation.json"]["nation"].pop(k) for k in ("population", "gdp", "median_income")],
            "pct lens as percent": lambda w: w["lenses.json"]["lenses"].append(
                {**w["lenses.json"]["lenses"][0], "id": "share", "format": "pct", "scale": "linear",
                 "values": [50.0, 20.0, None, 10.0, 5.0, None]}),
            "city in unknown state": lambda w: w["cities.json"][0].__setitem__("states", ["ZZ"]),
            "metro not a bool": lambda w: w["cities.json"][0].__setitem__("metro", "yes"),
            "capital not a bool": lambda w: w["cities.json"][1].__setitem__("capital", 0),
            "river rank not int": lambda w: w["world.json"]["rivers"][0].__setitem__("rank", "x"),
            "pct on non-US cell": lambda w: w["world.json"]["pct"]["forest"].__setitem__(5, 30),
            "growth over 25%": lambda w: w["cities.json"][0].__setitem__("growth", 0.4),
            "growth as percent": lambda w: w["states.json"][0].__setitem__("growth", 3.1),
            "growth_years reversed": lambda w: w["cities.json"][0].__setitem__("growth_years", [2025, 2021]),
            "growth without years": lambda w: w["nation.json"]["nation"].__setitem__("growth_years", None),
            "city missing growth": lambda w: w["cities.json"][1].pop("growth"),
            "state growth null within a window": lambda w: w["states.json"][0].__setitem__("growth", None),
            "nation growth null within a window": lambda w: w["nation.json"]["nation"].__setitem__("growth", None),
            "growth window ends before nation year": lambda w: [
                o.__setitem__("growth_years", [2021, 2024])
                for o in (*w["cities.json"], *w["states.json"], w["nation.json"]["nation"])],
            "growth windows differ": lambda w: w["cities.json"][1].__setitem__("growth_years", [2020, 2025]),
            # City view
            "footprint without own cell": lambda w: w["cities.json"][0].__setitem__("footprint", [1]),
            "footprint unsorted": lambda w: w["cities.json"][0].__setitem__("footprint", [1, 0]),
            "footprint on water": lambda w: w["cities.json"][0].__setitem__("footprint", [0, 2]),
            "city missing footprint": lambda w: w["cities.json"][0].pop("footprint"),
            "county geoid not a string": lambda w: w["cities.json"][0].__setitem__("counties", [1001]),
            "pop_series negative": lambda w: w["cities.json"][0]["pop_series"].__setitem__("2021", -5),
            "pop_series bad year": lambda w: w["cities.json"][0]["pop_series"].__setitem__("y2", 5),
            "peer is self": lambda w: w["cities.json"][0].__setitem__("peers", ["10000"]),
            "unknown peer": lambda w: w["cities.json"][0].__setitem__("peers", ["99999"]),
            "city ranks missing key": lambda w: w["cities.json"][0]["ranks"].pop("gdp_per_capita"),
            "city ranks against value": lambda w: (w["cities.json"][0]["ranks"].__setitem__("gdp_per_capita", 1),
                                                   w["cities.json"][1]["ranks"].__setitem__("gdp_per_capita", 2)),
            "city rank on null yield": lambda w: w["cities.json"][0]["ranks"].__setitem__("culture", 1),
            # states land / energy
            "land as percent": lambda w: w["states.json"][0]["land"].__setitem__("forest", 50),
            "land missing key": lambda w: w["states.json"][0]["land"].pop("crop"),
            "energy total wrong": lambda w: w["states.json"][0]["energy"].__setitem__("total", 999),
            "energy without note": lambda w: w["states.json"][0]["energy"].pop("note"),
            "energy sites disagree": lambda w: w["states.json"][0]["energy"]["sites"].__setitem__("nuclear", 0),
            # resources state / cbsa / summary
            "resource unknown state": lambda w: w["resources.json"]["items"][0].__setitem__("state", "ZZ"),
            "resource unknown cbsa": lambda w: w["resources.json"]["items"][0].__setitem__("cbsa", "99999"),
            "resource missing cbsa": lambda w: w["resources.json"]["items"][0].pop("cbsa"),
            "summary missing": lambda w: w["resources.json"].pop("summary"),
            "summary count off": lambda w: w["resources.json"]["summary"]["national"]["nuclear"].__setitem__("count", 2),
            "summary value off": lambda w: w["resources.json"]["summary"]["states"]["NTL"]["nuclear"].__setitem__("value", 5),
            "summary missing state": lambda w: w["resources.json"]["summary"].__setitem__("states", {}),
            # counties.json
            "county columns vs fields": lambda w: w["counties.json"]["columns"].reverse(),
            "county row too short": lambda w: w["counties.json"]["rows"][0].pop(),
            "county pct as percent": lambda w: w["counties.json"]["rows"][0].__setitem__(6, 12.0),
            "county unknown cbsa": lambda w: w["counties.json"]["rows"][1].__setitem__(7, "99999"),
            # (v2 "county order" against world.json counties is gone: world.json v3 has tas; tas.json replaces
            # counties.json in M4.)
            "county bad format": lambda w: w["counties.json"]["fields"][3].__setitem__("format", "weird"),
        }
        for label, mutate in cases.items():
            web, interim = dataset()
            web = copy.deepcopy(web)
            mutate(web)
            with self.subTest(label):
                self.assertTrue(self.run_check(web, interim).failed, label)

    def test_published_zero_is_a_note(self):
        web, interim = dataset()
        web["cities.json"][0]["yields"] = {**YIELDS, "food": 0}
        interim["acs_1yr"] = {"data": {"cbsa": {"10000": {"C24030_004": 0.0, "C24030_031": 0.0}}}}
        rep = self.run_check(web, interim)
        self.assertEqual(self.levels(rep, "WARN"), [])
        self.assertTrue(any("published as 0" in m for m in self.levels(rep, "NOTE")))

    def test_null_growth_is_fine(self):
        web, interim = dataset()
        web["cities.json"][1] = {**web["cities.json"][1], "growth": None}
        web["cities.json"][1]["ranks"] = {**web["cities.json"][1]["ranks"], "growth": None}
        web["states.json"][1] = {**web["states.json"][1], "growth": None, "growth_years": None}
        rep = self.run_check(web, interim)
        self.assertFalse(rep.failed)
        self.assertTrue(any("cities growth 2021→2025: 1 of 2" in m for m in self.levels(rep, "NOTE")))
        self.assertTrue(any(m.startswith("growth: one window 2021→2025") for m in self.levels(rep, "PASS")))

    def test_quality_warnings(self):
        web, interim = dataset()
        web["cities.json"][1]["cell"] = 0  # shares Big's cell
        web["cities.json"][1]["footprint"] = [0, 3, 4]
        web["lenses.json"]["lenses"][0]["values"][0] *= 3  # breaks conservation
        web["world.json"]["rivers"].append({"name": "Lost", "rank": 5, "pts": [-500.0, -500.0, -400.0, -450.0]})
        web["cities.json"][0]["yields"] = {**YIELDS, "food": 0}
        web["cities.json"][0]["ranks"] = {**web["cities.json"][0]["ranks"], "food": 2}
        web["cities.json"][1]["ranks"] = {**web["cities.json"][1]["ranks"], "food": 1}
        rep = self.run_check(web, interim)
        warns = " | ".join(self.levels(rep, "WARN"))
        self.assertFalse(rep.failed)
        for text in ("density conservation", "more than one city", "outside the map", "exactly 0"):
            self.assertIn(text, warns)

    def test_city_on_water_and_null_lens_share(self):
        web, interim = dataset()
        web["cities.json"][1]["cell"] = 2
        web["cities.json"][1]["footprint"] = [2, 3, 4]
        web["lenses.json"]["lenses"][0]["values"][3] = None
        rep = self.run_check(web, interim)
        warns = " | ".join(self.levels(rep, "WARN"))
        self.assertIn("non-land cells: 1", warns)
        self.assertIn("lens density: 25.0%", warns)

    def test_partial_land_share(self):
        """Cells half covered by county samples count half their area."""
        web, interim = dataset()
        interim["_world"]["data"]["county_samples"][0] = [0, 0, 0, -1, -1, -1, 0]  # 4/7 land
        rep = self.run_check(web, interim)
        self.assertTrue(any("density conservation" in m for m in self.levels(rep, "WARN")))

    def _add_unsampled_county(self, web, interim, pop):
        interim["_world"]["data"]["counties"].append("01005")
        web["world.json"]["tas"].append({"code": "003", "name": "Kaipara District"})
        interim["acs_5yr"]["data"]["geos"]["0500000US01005"] = {"B01003_001": pop}

    def test_unsampled_county_placed_is_noted(self):
        """The lens carries the unsampled county's people (ratio exactly 1), so the line is only a NOTE."""
        web, interim = dataset()
        self._add_unsampled_county(web, interim, 1000.0)
        web["lenses.json"]["lenses"][0]["values"][0] *= 2  # cells 0/1 now carry 2000 = counties 01001 + 01005
        web["lenses.json"]["lenses"][0]["values"][1] *= 2
        rep = self.run_check(web, interim)
        self.assertTrue(any("hit by no sample" in m and "consistent" in m for m in self.levels(rep, "NOTE")))

    def test_dropped_unsampled_county_warns(self):
        """A county dropped by the builders: the ratio is short by exactly its share, so the check can't vouch for it."""
        web, interim = dataset()
        self._add_unsampled_county(web, interim, 5.0)  # 0.17%: inside CONSERVATION_TOLERANCE, so only this line can tell
        rep = self.run_check(web, interim)
        self.assertTrue(any("density conservation" in m for m in self.levels(rep, "PASS")))
        self.assertTrue(any("hit by no sample" in m for m in self.levels(rep, "WARN")))


def inset_world():
    """A 16×12 grid (R 10 km): Northland on the left, the Chathams (one cell) inside an inset frame on the right,
    open ocean between them."""
    from pipeline.core.hexgrid import HexGrid

    g = HexGrid(10.0, 16, 12)
    frame = [195.0, 55.0, 265.0, 125.0]
    cit = g.cell_at(230.0, 90.0)
    owner = [-1] * g.size
    for i in range(g.size):
        col, row = g.col_row(i)
        if col <= 2 and 2 <= row <= 9:
            owner[i] = 0
    owner[cit] = 1
    water = [0 if o >= 0 else 1 for o in owner]
    for i in range(g.size):
        if water[i] == 1 and any(owner[j] >= 0 for j in g.neighbours(i)):
            water[i] = 2
    w = world_v3()
    w.update({
        "grid": g.to_dict(), "width": 280.0, "height": 180.0, "owner": owner, "water": water,
        "ta": [0 if o == 0 else 1 if o == 1 else -1 for o in owner],
        "elev": [100 if o >= 0 else -500 for o in owner], "elev_max": [200 if o >= 0 else 0 for o in owner],
        "relief": [0] * g.size, "cover": [6 if o >= 0 else 0 for o in owner],
        "pct": {k: [(50 if k == "pasture" else 0) if o >= 0 else 0 for o in owner] for k in check.PCT_KEYS},
        "regions": [w["regions"][0], {"code": "99", "abbr": "CIT", "name": "Chatham Islands",
                                      "full": "Area Outside Region", "ranked": False}],
        "tas": [{"code": "001", "name": "Far North District"}, {"code": "067", "name": "Chatham Islands Territory"}],
        "rivers": [],
    })
    # The geo box is the frame's preimage (its corners moved back by the offset), so the round trip holds.
    from pipeline.core.geo import MapProjection

    p0 = MapProjection(**{**w["projection"], "insets": []})
    dx, dy = -400.0, 0.0
    corners = [p0.inverse(x - dx, y - dy) for x in (frame[0], frame[2]) for y in (frame[1], frame[3])]
    geo = [min(c[0] for c in corners) - 0.05, min(c[1] for c in corners) - 0.05,
           max(c[0] for c in corners) + 0.05, max(c[1] for c in corners) + 0.05]
    w["projection"]["insets"] = [{"id": "chathams", "dx": dx, "dy": dy, "frame": frame, "geo": geo,
                                  "label": "Chatham Islands / Rēkohu"}]
    return w, g, cit


class WorldV3Test(unittest.TestCase):
    """world.json v3 rules: regions/TAs, owner -2 unused, every region has a hex, projection, Chathams inset."""

    def check(self, w):
        rep = check.Report(quiet=True)
        ctx = check.check_world(rep, w)
        return rep, ctx

    def fails(self, rep):
        return [m for lv, m in rep.lines if lv == "FAIL"]

    def test_inset_world_passes(self):
        w, _, _ = inset_world()
        rep, ctx = self.check(w)
        self.assertEqual(self.fails(rep), [])
        self.assertTrue(any(m.startswith("inset chathams: 1 land cells") for lv, m in rep.lines if lv == "PASS"))
        self.assertEqual([s["fips"] for s in ctx["states"]], ["01", "99"])  # legacy alias for unported sections

    def test_fixture_world_passes(self):
        rep, _ = self.check(world_v3())
        self.assertEqual(self.fails(rep), [])

    def test_violations(self):
        def move_cit_outside(w, g, cit):
            w["owner"][g.index(5, 5)] = 1  # a CIT cell outside the frame
            w["water"][g.index(5, 5)] = 0

        def land_near_frame(w, g, cit):
            i = g.cell_at(180.0, 90.0)  # outside the frame, within 3 hexes of it
            w["owner"][i], w["water"][i], w["ta"][i] = 0, 0, 0

        def coast_near_frame(w, g, cit):
            w["water"][g.cell_at(275.0, 90.0)] = 2

        def mainland_in_frame(w, g, cit):
            w["owner"][g.cell_at(210.0, 70.0)] = 0
            w["water"][g.cell_at(210.0, 70.0)] = 0

        cases = {
            "owner -2": lambda w, g, c: w["owner"].__setitem__(c, -2),
            "region without a hex": lambda w, g, c: [w["owner"].__setitem__(c, -1), w["water"].__setitem__(c, 1)],
            "projection missing": lambda w, g, c: w.pop("projection"),
            "projection without insets": lambda w, g, c: w["projection"].pop("insets"),
            "projection wrong kind": lambda w, g, c: w["projection"].__setitem__("kind", "mercator"),
            "inset without geo": lambda w, g, c: w["projection"]["insets"][0].pop("geo"),
            "inset frame outside the map": lambda w, g, c: w["projection"]["insets"][0].__setitem__("frame", [250.0, 55.0, 320.0, 125.0]),
            "CIT outside the frame": move_cit_outside,
            "land near the frame": land_near_frame,
            "coast near the frame": coast_near_frame,
            "mainland region inside the frame": mainland_in_frame,
            "version 2": lambda w, g, c: w.__setitem__("version", 2),
            "states instead of regions": lambda w, g, c: w.__setitem__("regions", [{"fips": "01", "abbr": "NTL", "name": "N"}]),
            "abbr not ISO": lambda w, g, c: w["regions"][0].__setitem__("abbr", "NL"),
            "ranked not bool": lambda w, g, c: w["regions"][0].__setitem__("ranked", 1),
            "Chathams ranked": lambda w, g, c: w["regions"][1].__setitem__("ranked", True),
            "TA 999": lambda w, g, c: w["tas"][0].__setitem__("code", "999"),
            "TA on water": lambda w, g, c: w["ta"].__setitem__(g.cell_at(150.0, 30.0), 0),
            "ta out of range": lambda w, g, c: w["ta"].__setitem__(c, 5),
            "indigenous above forest": lambda w, g, c: w["pct"]["indigenous"].__setitem__(c, 40),
            "pct missing indigenous": lambda w, g, c: w["pct"].pop("indigenous"),
            "cover without lcdb": lambda w, g, c: w["tables"]["cover"][2].pop("lcdb"),
        }
        for label, mutate in cases.items():
            w, g, cit = inset_world()
            mutate(w, g, cit)
            with self.subTest(label):
                self.assertTrue(self.fails(self.check(w)[0]), label)

    def test_sample_coverage_quality(self):
        rep = check.Report(quiet=True)
        wi = {"tas": ["001", "002", "003"], "ta_samples": [[0, 0, 1], [], [1, -1, 1]],
              "unit": "sa3", "units": ["50010", "50020"], "unit_samples": [[0], [], [0]],
              "sa2s": ["100100"], "sa2_samples": [[0], [], [0]]}
        check.quality_world_samples(rep, {}, wi)
        self.assertTrue(any(lv == "WARN" and "2 of 3 TAs" in m and "003" in m for lv, m in rep.lines), rep.lines)
        self.assertTrue(any(lv == "NOTE" and m.startswith("sa3 coverage: 1 of 2") for lv, m in rep.lines), rep.lines)

    def test_real_world_if_built(self):
        """The built web/data/world.json (if it is the NZ v3 one) passes the world section."""
        path = Path(__file__).resolve().parents[1] / "web" / "data" / "world.json"
        if not path.exists():
            self.skipTest("world.json not built")
        w = json.loads(path.read_text())
        if w.get("version") != 3:
            self.skipTest("web/data/world.json is not v3")
        rep, ctx = self.check(w)
        self.assertEqual(self.fails(rep), [])
        self.assertEqual(len(ctx["regions"]), 17)
        self.assertEqual(ctx["regions"][-1]["abbr"], "CIT")
        land = sum(1 for o in ctx["owner"] if o >= 0)
        self.assertTrue(3000 <= land <= 4500, land)


if __name__ == "__main__":
    unittest.main()
