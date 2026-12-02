"""Builder helpers for the City view, Explorer and Advisors (pure functions on tiny inputs): FUA footprints, census
counts summed to FUAs, gazetteer positions, ranks and peers, region land shares / energy / gdp_parts / labels.
The resources summary is tested here against the NZ builder (build/resources.py, M5)."""

import unittest

from pipeline.build import cities, regions
from pipeline.build import tas
from pipeline.build import resources
from pipeline.build.yields import GDP_LINES
from pipeline.core.hexgrid import HexGrid


class FootprintTest(unittest.TestCase):
    def test_majority_of_samples(self):
        owner = [0, 0, 0, -1]
        # SA2 index → FUA: 0, 1 in 1001; 2 in 2001; 3 outside any FUA
        fua_of = ["1001", "1001", "2001", None]
        samples = [[0, 0, 1, 1, -1, 0, 3],      # 5 of 7 in 1001
                   [0, 0, 0, 2, 2, 2, -1],      # 3 + 3: nobody
                   [2] * 7,                      # 2001
                   [0] * 7]                      # water: never
        self.assertEqual(cities.footprints(owner, samples, fua_of), {"1001": {0}, "2001": {2}})

    def test_outside_fua_samples_do_not_count(self):
        self.assertEqual(cities.footprints([0], [[3, 3, 3, 3, 0, 0, 0]], ["1001", None, None, None]), {})

    def test_split_sa2_samples_decided_by_point(self):
        # SA2 0 is split between 2003 and outside any FUA: each sample point is tested against the FUA polygons
        # (point_fua), so a big rural SA2 straddling the edge counts where its points fall.
        fua_of = [cities.SPLIT, "2003"]
        inside = {(0, j) for j in range(4)}  # cell 0: samples 0-3 fall inside 2003
        point_fua = lambda cell, j: "2003" if (cell, j) in inside else None  # noqa: E731
        samples = [[0] * 7, [0] * 7]
        self.assertEqual(cities.footprints([0, 0], samples, fua_of, point_fua=point_fua), {"2003": {0}})
        self.assertEqual(cities.footprints([0, 0], samples, fua_of), {})  # without the polygons: no vote

    def test_assign_shared(self):
        feet = {"1001": {1, 2, 3}, "1002": {7}}
        moved = cities.assign_shared(feet, {"1001": 2, "1002": 3, "1003": 9})
        self.assertEqual(feet, {"1001": {1, 2}, "1002": {3, 7}, "1003": {9}})  # 3 is 1002's banner cell
        self.assertEqual(moved, [3])


class FuaCountsTest(unittest.TestCase):
    """SA2 value when the SA2 is wholly in one FUA, SA1 sums when it is split; confidential cells are left out."""

    def test_whole_and_split_sa2s(self):
        sa1_geo = {"7000001": ("100100", "1001"), "7000002": ("100100", "1001"),  # SA2 100100 wholly in 1001
                   "7000003": ("100200", "1001"), "7000004": ("100200", "2001")}  # SA2 100200 split
        cols = ["VAR_1_2", "VAR_1_3"]
        sa1 = {"7000001": [10, 12], "7000002": [20, 21], "7000003": [30, None], "7000004": [6, 9],
               "7999999": [3, 3]}  # no concordance row
        sa2 = {"100100": [33, 36], "100200": [36, 39]}
        totals, left, stats = cities.fua_counts(sa1_geo, sa1, cols, sa2, cols, fields=cols)
        self.assertEqual(totals["1001"], {"VAR_1_2": 33 + 30, "VAR_1_3": 36})  # 100100 from SA2; 100200 SA1 30 / null
        self.assertEqual(totals["2001"], {"VAR_1_2": 6, "VAR_1_3": 9})
        self.assertEqual(left["1001"]["VAR_1_3"], 1)
        self.assertEqual(stats, {"split_sa2": 1, "unmatched_sa1": 1})

    def test_confidential_sa2_cell_falls_back_to_sa1s(self):
        sa1_geo = {"7000001": ("100100", "1001"), "7000002": ("100100", "1001")}
        totals, left, _ = cities.fua_counts(sa1_geo, {"7000001": [3], "7000002": [None]}, ["X"],
                                            {"100100": [None]}, ["X"], fields=["X"])
        self.assertEqual(totals["1001"]["X"], 3)
        self.assertEqual(left["1001"]["X"], 1)


class GazetteerTest(unittest.TestCase):
    names = [
        {"name": "Whangārei", "feat_type": "City", "official": True, "lon": 174.32, "lat": -35.72},
        {"name": "Whangarei Heads", "feat_type": "Locality", "official": True, "lon": 174.5, "lat": -35.8},
        {"name": "Cambridge", "feat_type": "Town", "official": False, "lon": 175.47, "lat": -37.88},
        {"name": "Cambridge", "feat_type": "Town", "official": True, "lon": 170.0, "lat": -45.0},  # a namesake
        {"name": "Paraparaumu", "feat_type": "Town", "official": True, "lon": 175.0, "lat": -40.91},
    ]

    def test_macron_insensitive(self):
        self.assertEqual(cities.gazetteer_point(self.names, "Whangarei")["lat"], -35.72)

    def test_inside_the_fua_beats_official_status(self):
        inside = lambda lon, lat: lon > 175  # noqa: E731
        self.assertEqual(cities.gazetteer_point(self.names, "Cambridge", inside=inside)["lat"], -37.88)
        self.assertEqual(cities.gazetteer_point(self.names, "Cambridge")["lat"], -45.0)  # no polygon: official first

    def test_namesake_outside_only_is_no_match(self):
        self.assertIsNone(cities.gazetteer_point(self.names, "Cambridge", inside=lambda lon, lat: False))
        self.assertIsNone(cities.gazetteer_point(self.names, "Kapiti Coast"))
        self.assertEqual(cities.gazetteer_point(self.names, "Paraparaumu")["lon"], 175.0)


class CellsTest(unittest.TestCase):
    def test_nearest_land_rings_follow_the_radius(self):
        self.assertEqual(cities.rings_for(HexGrid(5.0, 4, 4), cities.NEAREST_KM), 5)
        self.assertEqual(cities.rings_for(HexGrid(25.0, 4, 4), cities.NEAREST_KM), 1)

    def test_nearest_land_prefers_the_region(self):
        g = HexGrid(5.0, 5, 5)
        owner = [-1] * g.size
        a, b = g.index(1, 2), g.index(3, 2)
        owner[a], owner[b] = 0, 1
        x, y = g.center(2, 2)
        self.assertEqual(cities.nearest_land(g, owner, g.index(2, 2), x, y, 1), b)
        self.assertEqual(cities.nearest_land(g, owner, g.index(2, 2), x, y, 0), a)


class RanksTest(unittest.TestCase):
    def city(self, id, pop, gdp, growth, food):
        return {"id": id, "population": pop, "gdp": gdp, "growth": growth,
                "yields": {"food": food, "production": 1, "gold": gdp, "science": None, "culture": 1}}

    def test_ranks_and_peers(self):
        cs = [self.city("1001", 1000, 100.0, 0.01, 5), self.city("1002", 500, 100.0, None, 9),
              self.city("1003", 450, None, 0.05, 1), self.city("2001", 100, 1.0, 0.02, 1)]
        cities.add_ranks(cs)
        r = [c["ranks"] for c in cs]
        self.assertEqual([x["population"] for x in r], [1, 2, 3, 4])
        self.assertEqual([x["gdp_per_capita"] for x in r], [2, 1, None, 3])
        self.assertEqual([x["growth"] for x in r], [3, None, 1, 2])
        self.assertEqual([x["food"] for x in r], [2, 1, 3, 4])  # tie keeps population order
        self.assertIsNone(r[0]["science"])
        self.assertEqual(set(r[0]), set(cities.RANK_KEYS))
        self.assertEqual(cs[1]["peers"][:2], ["1003", "1001"])  # by ratio: 450/500 is closer than 1000/500
        self.assertTrue(all(c["id"] not in c["peers"] and len(c["peers"]) == 3 for c in cs))


class RegionLandTest(unittest.TestCase):
    def test_land_shares(self):
        keys = regions.PCT_KEYS
        world = {"owner": [0, 0, 0, 1], "cover": [1, 7, 0, 1],
                 "pct": {k: ([100, 50, 0, 10] if k == "forest" else [0, 50, 0, 0] if k == "crop" else [0] * 4) for k in keys}}
        land = regions.land_shares(world, 0)  # cell 2 has no land-cover samples: left out
        self.assertEqual(land["forest"], 0.75)
        self.assertEqual(land["crop"], 0.25)
        self.assertIn("indigenous", land)
        self.assertIsNone(regions.land_shares(world, 5))


class RegionEnergyTest(unittest.TestCase):
    def test_null_until_resources_map_mw_types(self):
        self.assertIsNone(regions.energy_by_region(None))
        self.assertIsNone(regions.energy_by_region({"types": [], "items": [], "summary": {}}))

    def test_mw_by_region(self):
        res = {"types": [{"id": "hydro", "unit": "MW"}, {"id": "coal_mine", "unit": "tonnes"}],
               "items": [{"type": "hydro", "value": 850, "region": "STL"}, {"type": "hydro", "value": 30.4, "region": "STL"},
                         {"type": "coal_mine", "value": 1e6, "region": "WTC"}]}
        e = regions.energy_by_region(res)
        self.assertEqual(e["STL"]["by_type"], {"hydro": 880})
        self.assertEqual(e["STL"]["sites"], {"hydro": 2})
        self.assertEqual(e[""]["total"], 0)
        self.assertIn("not the region's total", e["STL"]["note"])


class RegionLabelTest(unittest.TestCase):
    def test_label_range(self):
        self.assertEqual(regions.label_range(5.0), (12.5, 60.0))
        self.assertEqual(regions.label_range(2.0), (6.0, 60.0))

    def test_label_is_clamped(self):
        g = HexGrid(5.0, 12, 8)
        owner = [0] * g.size
        lab = regions.label_anchor(g, owner, 0, "Nelson")
        self.assertTrue(12.5 <= lab["size"] <= 60)
        self.assertIsNone(regions.label_anchor(g, owner, 3, "Nowhere"))


class GdpPartsTest(unittest.TestCase):
    def test_from_interim(self):
        lines = {k: 10_000_000 for k in GDP_LINES}
        lines["gdp"] = 180_000_000
        rec = {"lines": lines, "parts": {"1001": {**{k: 6_000_000 for k in GDP_LINES}, "gdp": 108_000_000}},
               "rest": {**{k: 4_000_000 for k in GDP_LINES}, "gdp": 72_000_000}}
        gp = regions.gdp_parts(rec, {"1001"})
        self.assertEqual(gp["fuas"], {"1001": 108_000_000})
        self.assertEqual(gp["rest"], 72_000_000)
        self.assertEqual(gp["by_industry"]["taxes"], {"fuas": {"1001": 6_000_000}, "rest": 4_000_000})
        self.assertIsNone(regions.gdp_parts(None, set()))
        with self.assertRaises(RuntimeError):
            regions.gdp_parts(rec, {"2001"})


class ResourceSummaryTest(unittest.TestCase):
    """build/resources.py summarize(): per type and per region (ISO abbr), field areas not summed."""

    def test_summary(self):
        types = [{"id": "wind", "unit": "MW"}, {"id": "oil", "unit": "km² permit area"}, {"id": "gold", "unit": "kg/yr"},
                 {"id": "ironsand", "unit": "tonnes/yr"}]
        items = [{"type": "wind", "value": 500, "region": "MWT"}, {"type": "wind", "value": 700.4, "region": "MWT"},
                 {"type": "wind", "value": 600, "region": "WGN"}, {"type": "oil", "value": 80, "region": "TKI"},
                 {"type": "oil", "value": 89, "region": "TKI"}, {"type": "ironsand", "value": None, "region": "WKO"}]
        s = resources.summarize(items, types)
        self.assertEqual(s["national"]["wind"], {"count": 3, "value": 1800.4, "unit": "MW"})
        self.assertEqual(s["national"]["oil"], {"count": 2, "value": None, "unit": "km² permit area"})
        self.assertEqual(s["national"]["gold"], {"count": 0, "value": 0, "unit": "kg/yr"})
        self.assertEqual(s["national"]["ironsand"], {"count": 1, "value": None, "unit": "tonnes/yr"})  # never 0
        self.assertEqual(list(s["regions"]), ["MWT", "TKI", "WGN", "WKO"])
        self.assertEqual(s["regions"]["MWT"]["wind"]["value"], 1200.4)
        self.assertNotIn("gold", s["regions"]["MWT"])
        self.assertTrue(s["note"])


class TaFieldsTest(unittest.TestCase):
    """The Explorer's TA table (build/tas.py, which replaced the US counties builder in M4)."""

    def test_fields_cover_requested_metrics(self):
        keys = [f["key"] for f in tas.fields()]
        self.assertEqual(keys, tas.COLUMNS)
        for k in ("code", "name", "region", "regions", "population", "land_km2", "density", "degree", "median_age",
                  "deprivation", "internet", "no_vehicle", "overseas_born", "homeownership", "te_reo", "maori_descent",
                  "income", "rent", "forest", "indigenous", "crop", "pasture", "developed", "fua", "quakes"):
            self.assertIn(k, keys)
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(all("hex" not in f["description"].lower() or f["key"] in tas.LAND or f["key"] == "cell"
                            for f in tas.fields()))


if __name__ == "__main__":
    unittest.main()
