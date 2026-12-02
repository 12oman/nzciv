"""NZ lenses (pipeline/build/lenses.py) and the TA table (pipeline/build/tas.py): unit formulas, the spreading rules
(shares weighted, medians never averaged, every unit's people placed once), quake counts and the builder checks.
Ported from the US tests/test_county_lenses.py."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import lenses as L
from pipeline.build import tas as T
from pipeline.core.geo import MapProjection
from pipeline.core.hexgrid import HexGrid

ROOT = Path(__file__).resolve().parents[1]


def ps_values(**kw):
    """A place-summaries values dict for one area (2023 only)."""
    base = {
        "curp": 900, "median_age": 40.1, "median_household_income": 80000, "median_rent": 450,
        "te_reo_pct": 8.0, "homeownership_pct": 65.0,
        "maori_descent_pct": {"1": 20.0, "2": 78.0, "4": 2.0},
        "birthplace_overseas_pct": {str(k): 1.0 for k in range(1, 9)},
        "qualification_pct": {"7": 10.0, "8": 3.0, "9": 2.0, "10": 0.5},
        "telecommunication_pct": {"4": 90.0}, "vehicles_pct": {"0": 5.0},
        "travel_to_work_pct": {"6": 4.0, "7": 1.0, "9": 2.0, "10": 5.0, "12": 0.5},
        "religion_pct": {"0": 50.0, "80": 10.0},
        "religion": {"0": 450, "1": 3, "2": 300, "3": 30, "4": 6, "5": 0, "6": 60, "7": 3, "8": 9, "80": 90},
        "nzdep": {"1": 0, "2": 0, "3": 100, "4": 200, "5": 300, "6": 300, "7": 0, "8": 0, "9": 0, "10": 0},
    }
    base.update(kw)
    return {k: {"2023": v} for k, v in base.items()}


class UnitFormulaTest(unittest.TestCase):
    def test_shares_are_fractions_of_published_percentages(self):
        m = L.unit_metrics(ps_values())
        self.assertAlmostEqual(m["te_reo"], 0.08)
        self.assertAlmostEqual(m["maori_descent"], 0.20)
        self.assertAlmostEqual(m["overseas_born"], 0.08)
        self.assertAlmostEqual(m["degree"], 0.155)
        self.assertAlmostEqual(m["active_travel"], 0.125)
        self.assertAlmostEqual(m["religion"], 40 / 90)  # objectors are not "stated"
        self.assertEqual(m["pop"], 900)
        self.assertEqual(m["income"], 80000)

    def test_suppressed_parts_make_null_not_zero(self):
        v = ps_values(qualification_pct={"7": 10.0, "8": None, "9": 2.0, "10": 0.5}, median_rent=None)
        del v["te_reo_pct"]
        m = L.unit_metrics(v)
        self.assertIsNone(m["degree"])
        self.assertIsNone(m["rent"])
        self.assertIsNone(m["te_reo"])
        self.assertIsNone(L.unit_metrics(None))

    def test_deprivation_is_the_middle_residents_decile(self):
        self.assertEqual(L.median_decile([0, 0, 100, 200, 300, 300, 0, 0, 0, 0]), 5)
        self.assertEqual(L.median_decile([10] + [0] * 9), 1)
        self.assertIsNone(L.median_decile([0] * 10))
        self.assertIsNone(L.median_decile(None))
        self.assertEqual(L.unit_metrics(ps_values())["deprivation"], 5)

    def test_largest_religion_other_than_christian(self):
        m = L.unit_metrics(ps_values())
        ids = [c["id"] for c in L.RELIGION_CATEGORIES]
        self.assertEqual(ids, ["hindu", "buddhist", "islam", "maori_religions", "other"])  # Christian left out (D6b)
        self.assertEqual(ids[m["largest_religion"]], "maori_religions")  # 60, though Christian (300) is larger
        self.assertEqual(m["rel"][ids.index("other")], 12)  # Judaism + Spiritualism/New Age + other
        self.assertIsNone(L.largest_category([0.0] * 5))  # no one counted: null, not the first category
        only_christian = ps_values(religion={"0": 450, "2": 300, "80": 90})
        self.assertIsNone(L.unit_metrics(only_christian)["largest_religion"])

    def test_household_shares_are_household_weighted(self):
        a = L.unit_metrics(ps_values(curp=1000, families_households={"H": 500}, homeownership_pct=40.0))
        b = L.unit_metrics(ps_values(curp=1000, families_households={"H": 250}, homeownership_pct=80.0))
        parts = [(0, 1000.0, 7), (1, 1000.0, 7)]
        self.assertAlmostEqual(L.hex_share(parts, [a, b], "homeownership"), (0.4 * 500 + 0.8 * 250) / 750)
        self.assertAlmostEqual(L.hex_share(parts, [a, b], "te_reo"), 0.08)  # people shares stay people-weighted
        c = dict(b, hh=None)  # a unit without a household count: people weights for the whole hex
        self.assertAlmostEqual(L.hex_share(parts, [a, c], "homeownership"), 0.6)


class SpreadTest(unittest.TestCase):
    """A 3×2 all-land grid. Unit 0 covers cell 0 and half of cell 1, unit 1 the other half of cell 1; unit 2 is
    sampled nowhere and sits at cell 4's centre; unit 3 (no published row) is sampled nowhere either."""

    def setUp(self):
        self.grid = HexGrid(5.0, 3, 2)
        samples = [[0] * 7, [0, 0, 0, 1, 1, 1, 1], [], [], [], []]
        self.world = {"grid": {"radius": 5.0, "cols": 3, "rows": 2}, "owner": [0] * 6, "unit_samples": samples,
                      "units": ["a", "b", "c", "d"]}
        self.metrics = [L.unit_metrics(ps_values(curp=1000, median_household_income=50000)),
                        L.unit_metrics(ps_values(curp=400, median_household_income=90000, te_reo_pct=20.0)),
                        L.unit_metrics(ps_values(curp=300)), None]
        self.centroids = [None, None, self.grid.center(*self.grid.col_row(4)), None]
        self.sp = L.spread(self.world, "SA3", self.metrics, self.centroids)

    def test_every_unit_is_counted_once(self):
        people = sum(p for parts in self.sp["parts"] for _, p, _ in parts if p is not None)
        self.assertAlmostEqual(people, 1000 + 400 + 300)
        self.assertEqual(self.sp["unsampled"], [2, 3])
        self.assertEqual(self.sp["unplaced"], [])
        self.assertEqual([k for k, _, _ in self.sp["parts"][4]], [2])  # placed by its centroid

    def test_medians_are_never_averaged(self):
        parts = self.sp["parts"][1]  # unit 0: 1000 × 3/10 = 300 people; unit 1: all 400
        self.assertEqual(L.hex_majority(parts, self.metrics, "income"), 90000)
        self.assertEqual(L.hex_majority(self.sp["parts"][0], self.metrics, "income"), 50000)

    def test_shares_are_people_weighted(self):
        parts = self.sp["parts"][1]
        self.assertAlmostEqual(L.hex_share(parts, self.metrics, "te_reo"), (0.08 * 300 + 0.20 * 400) / 700)

    def test_majority_skips_suppressed_medians(self):
        metrics = list(self.metrics)
        metrics[1] = dict(metrics[1], income=None)
        self.assertEqual(L.hex_majority(self.sp["parts"][1], metrics, "income"), 50000)
        self.assertIsNone(L.hex_majority([], metrics, "income"))

    def test_counts_are_taken_in_proportion(self):
        tot = L.hex_counts(self.sp["parts"][1], self.metrics, "nzdep")
        # unit 0 puts 300 of its 1,000 people here (its 900 counted by decile × 0.3), unit 1 all of its 400 (× 1)
        self.assertAlmostEqual(sum(tot), 900 * 0.3 + 900 * 1.0)
        self.assertEqual(L.median_decile(tot), 5)


class QuakeTest(unittest.TestCase):
    def test_events_filter_and_dedupe(self):
        g = {"columns": ["id", "time", "lon", "lat", "depth_km", "magnitude", "mag_type", "type", "name"],
             # the M >= 4 list holds a "5.0" row (a rounded 4.97) that the server-side M >= 5 list leaves out
             "events": {"min_magnitude": 4.0, "rows": [
                 ["7", "2002-03-26T05:22:50", 176.4, -40.4, 44, 5.0, "ML", "earthquake", "rounded up"]]},
             "m5": {"min_magnitude": 5.0, "start": "2000-01-01", "rows": [
                 ["1", "2001-01-01T00:00:00", 174.0, -41.0, 10, 5.2, "ML", "earthquake", "x"],
                 ["1", "2001-01-01T00:00:00", 174.0, -41.0, 10, 5.2, "ML", "earthquake", "dup"],
                 ["2", "1999-12-31T23:59:59", 174.0, -41.0, 10, 6.0, "ML", "earthquake", "too early"],
                 ["4", "2005-01-01T00:00:00", 174.0, -41.0, 10, 5.5, "ML", "outside of network interest", "type"],
                 ["5", "2010-09-03T16:35:00", 172.2, -43.5, 10, 7.1, "Mw", "earthquake", "Darfield"],
                 ["6", "2010-09-03T16:35:00", -176.5, -44.0, 10, 5.0, "Mw", "earthquake", "Chathams"]]}}
        ev = L.quake_events(g)
        self.assertEqual([e[2] for e in ev], [5.2, 7.1, 5.0])
        with self.assertRaises(ValueError):  # no rounded-magnitude fallback
            L.quake_events({k: v for k, v in g.items() if k != "m5"})

    def test_per_hex_and_per_ta(self):
        proj = MapProjection(min_x=-500.0, max_y=800.0, margin=100.0)
        grid = HexGrid(5.0, 300, 300)
        x, y = proj(174.0, -41.0)
        cell = grid.cell_at(x, y)
        owner = [-1] * grid.size
        owner[cell] = 0
        far = grid.cell_at(*proj(176.0, -39.0))
        owner[far] = 0
        ev = [(174.0, -41.0, 5.2), (174.1, -41.1, 6.0), (174.0, -42.0, 5.0)]  # the last is ~111 km south
        counts = L.quakes_per_hex(grid, owner, proj, ev)
        self.assertEqual(counts[cell], 2)
        self.assertEqual(counts[far], 0)  # a real zero
        self.assertIsNone(counts[0])  # off land
        square = [[(173.5, -41.5), (174.5, -41.5), (174.5, -40.5), (173.5, -40.5)]]
        chathams = [[(-177.0, -44.5), (-176.0, -44.5), (-176.0, -43.5), (-177.0, -43.5)]]
        self.assertEqual(L.quakes_per_ta([square, chathams], ev + [(-176.5, -44.0, 5.0)]), [2, 1])


class DomainTest(unittest.TestCase):
    def test_percentile_domain(self):
        self.assertEqual(L.percentile_domain([None, 1, 2, 3, 100], log=False)[0], 1)
        self.assertIsNone(L.percentile_domain([None, None], log=False))
        lo, hi = L.percentile_domain([0, 0, 5, 50, 500], log=True)
        self.assertGreater(lo, 0)


class LandValuesTest(unittest.TestCase):
    """lenses.json stores values for land cells only (owner >= 0, world.json cell order); the browser expands them."""

    owner = [-1, 0, 2, -1, -2, 1]

    def test_round_trip(self):
        full = [None, 1.5, None, None, None, 0]
        land = L.land_values(full, self.owner)
        self.assertEqual(land, [1.5, None, 0])  # a real 0 stays 0, a land null stays null
        self.assertEqual(L.expand_values(land, self.owner), full)

    def test_value_off_land_or_wrong_length_raises(self):
        with self.assertRaises(ValueError):
            L.land_values([5, 1, 2, None, None, 3], self.owner)  # a value on water
        with self.assertRaises(ValueError):
            L.land_values([1, 2], self.owner)
        with self.assertRaises(ValueError):
            L.expand_values([1, 2], self.owner)

    def test_rule_is_published(self):
        self.assertIn("land", L.VALUES_RULE)
        self.assertIn("owner >= 0", L.VALUES_RULE)


class CheckTest(unittest.TestCase):
    def test_missing_outputs_are_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual({lv for lv, _ in L.check(tmp)}, {"NOTE"})
            self.assertEqual({lv for lv, _ in T.check(tmp)}, {"NOTE"})
            (Path(tmp) / "lenses.json").write_text(json.dumps({"vintage": "x", "groups": [], "lenses": []}))
            self.assertEqual({lv for lv, _ in L.check(tmp)}, {"NOTE"})

    def test_built_files_pass_their_checks(self):
        wd = ROOT / "web" / "data"
        if not (wd / "tas.json").exists() or not (wd / "lenses.json").exists():
            self.skipTest("web/data/lenses.json or tas.json not built")
        doc = json.loads((wd / "lenses.json").read_text())
        if not doc.get("lenses"):
            self.skipTest("lenses.json is the empty placeholder")
        for name, fn in (("lenses", L.check), ("tas", T.check)):
            fails = [m for lv, m in fn(wd) if lv == "FAIL"]
            self.assertEqual(fails, [], name)


class BuiltLensesTest(unittest.TestCase):
    """The built web/data/lenses.json (skipped when not built)."""

    def setUp(self):
        path = ROOT / "web" / "data" / "lenses.json"
        if not path.exists():
            self.skipTest("web/data/lenses.json not built")
        self.doc = json.loads(path.read_text())
        if not self.doc.get("lenses"):
            self.skipTest("no lenses built")
        self.by = {l["id"]: l for l in self.doc["lenses"]}

    def test_nz_set_and_caveats(self):
        for lid in L.REQUIRED_LENSES:
            self.assertIn(lid, self.by)
        for lid in ("te_reo", "maori_descent", "largest_religion"):
            self.assertTrue(self.by[lid]["maori_data"])
            self.assertIn("Te Kāhui Raraunga", self.by[lid]["maori_caveat"])
            self.assertIn(self.by[lid]["maori_caveat"], self.by[lid]["note"])
        self.assertNotEqual(self.by["te_reo"]["ramp"], self.by["maori_descent"]["ramp"])
        for l in self.doc["lenses"]:
            if l["format"] != "category":
                self.assertGreaterEqual(L.lstar(l["ramp"][0]), L.RAMP_MIN_LSTAR - 0.05, l["id"])
        for l in self.doc["lenses"]:
            self.assertTrue(l["note"].strip(), l["id"])
        self.assertIn(self.doc["unit"], L.UNITS)
        self.assertTrue(self.doc["unit_rule"].strip())

    def test_values_are_land_cells_only(self):
        world = json.loads((ROOT / "web" / "data" / "world.json").read_text())
        n_land = sum(1 for o in world["owner"] if o >= 0)
        self.assertIn("land", self.doc["values_rule"])
        for l in self.doc["lenses"]:
            self.assertEqual(len(l["values"]), n_land, l["id"])

    def test_medians_are_published_values(self):
        """Every income value is the published median of some lens unit (never an average of medians)."""
        from pipeline.core.store import load_interim

        try:
            levels = load_interim("place_summaries")["levels"]
        except FileNotFoundError:
            self.skipTest("place_summaries interim missing")
        level = L.UNITS[self.doc["unit"]][2]
        published = {(r["values"].get("median_household_income") or {}).get("2023") for r in levels[level].values()}
        got = {v for v in self.by["income"]["values"] if v is not None}
        self.assertTrue(got <= published, sorted(got - published)[:5])


if __name__ == "__main__":
    unittest.main()
