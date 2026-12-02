"""trade builder: zones, route selection, mode shares, paths and its check()."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import trade
from pipeline.core.hexgrid import HexGrid

GRID = HexGrid(10.0, 20, 6)


def centre(cell):
    return GRID.center(*GRID.col_row(cell))


def src3():
    """Three zones in a row: A (col 1), B (col 4, 30 km from A), C (col 18)."""
    z = lambda i, regs: {"id": i, "name": i.title(), "regions": regs}
    t = lambda m: m
    return {
        "zones": [z("AAA", ["AAA"]), z("BBB", ["BBB"]), z("CCC", ["CCC", "DDD"])],
        "modes": [{"id": "road", "name": "Road"}, {"id": "rail", "name": "Rail"}, {"id": "coastal", "name": "Coastal"}],
        "tables": {
            "all": t([[9.0, 5.0, 1.0], [4.0, 9.0, 0.5], [1.0, 0.0, 2.0]]),
            "road": t([[9.0, 5.0, 0.6], [4.0, 9.0, 0.5], [0.8, 0.0, 2.0]]),
            "rail": t([[0.0, 0.0, 0.4], [0.0, 0.0, 0.0], [0.2, 0.0, 0.0]]),
            "coastal": t([[0.0] * 3, [0.0] * 3, [0.0] * 3]),
        },
        "summary": {"total_m": 31.5, "within_m": 20.0, "inter_regional_m": 11.5,
                    "by_mode_m": {"road": 30.9, "rail": 0.6, "coastal": 0.0},
                    "printed_total_m": {"all": 31.5, "road": 30.9, "rail": 0.6, "coastal": 0.0}},
    }


def world3():
    owner, ta = [], []
    for c in range(GRID.size):
        col, _ = GRID.col_row(c)
        owner.append(0 if col < 3 else 1 if col < 10 else 2 if col < 15 else 3)
        ta.append(0 if col < 10 else 1)
    return {"grid": GRID.to_dict(), "owner": owner, "ta": ta}


def cities3():
    a, b = GRID.index(1, 3), GRID.index(4, 3)
    return [{"id": "1", "population": 100, "regions": ["AAA"], "cell": a, "x": centre(a)[0], "y": centre(a)[1]},
            {"id": "2", "population": 50, "regions": ["BBB", "AAA"], "cell": b, "x": centre(b)[0], "y": centre(b)[1]}]


WEB_WORLD = {"regions": [{"abbr": "AAA"}, {"abbr": "BBB"}, {"abbr": "CCC"}, {"abbr": "DDD"}]}


class ZonesTest(unittest.TestCase):
    def test_zones_anchor_on_biggest_city_or_middle_cell(self):
        zones = trade.build_zones(src3(), world3(), WEB_WORLD, cities3())
        self.assertEqual(zones["AAA"]["cities"], ["1"])
        self.assertEqual(zones["BBB"]["cities"], ["2"])  # a city counts for its main (first) region
        self.assertEqual(zones["AAA"]["anchor"]["city"], "1")
        self.assertIsNone(zones["CCC"]["anchor"]["city"])  # no city: the land cell nearest the middle
        self.assertEqual(zones["CCC"]["kind"], "region_group")
        self.assertEqual(zones["AAA"]["kind"], "region")
        self.assertEqual(sum(z["tas"] for z in zones.values()), 2)


class FlowsTest(unittest.TestCase):
    def test_pairs_sum_both_directions(self):
        f = trade.pair_flows(src3())
        self.assertAlmostEqual(f[("AAA", "BBB")]["all"], 9.0)
        self.assertAlmostEqual(f[("AAA", "CCC")]["modes"]["rail"], 0.6)
        self.assertNotIn(("BBB", "AAA"), f)

    def test_shares_sum_to_one_or_none(self):
        s = trade.shares({"road": 1.4, "rail": 0.6, "coastal": 0.0})
        self.assertAlmostEqual(sum(s.values()), 1.0, places=6)
        self.assertEqual(s["road"], 0.7)
        self.assertIsNone(trade.shares({"road": 0.0, "rail": 0.0}))

    def test_path_follows_links_and_joins_ends(self):
        owner = [0] * GRID.size
        a, b = GRID.index(0, 0), GRID.index(6, 0)
        p = trade.shortest_path(GRID, owner, {}, a, b)
        self.assertEqual((p[0], p[-1]), (a, b))
        for u, v in zip(p, p[1:]):
            self.assertIn(v, GRID.neighbours(u))


class BuildTest(unittest.TestCase):
    def test_min_km_and_rule(self):
        # A–B anchors are 30 km apart (< MIN_KM 60): never a route even though it is the biggest flow.
        s = src3()
        zones = trade.build_zones(s, world3(), WEB_WORLD, cities3())
        flows = trade.pair_flows(s)
        import math
        d = math.dist((zones["AAA"]["anchor"]["x"], zones["AAA"]["anchor"]["y"]),
                      (zones["BBB"]["anchor"]["x"], zones["BBB"]["anchor"]["y"]))
        self.assertLess(d, trade.MIN_KM)
        self.assertGreater(flows[("AAA", "BBB")]["all"], flows[("AAA", "CCC")]["all"])
        self.assertIn(str(trade.TOP_N), trade.RULE)
        self.assertIn(f"{trade.MIN_KM} km", trade.RULE)


def good_doc():
    a, b = GRID.index(1, 3), GRID.index(4, 3)
    path = [a, GRID.index(2, 3), GRID.index(3, 3), b]
    zone = lambda i, cell: {"id": i, "kind": "region", "name": i, "short": i, "regions": [i], "cities": [],
                            "tas": 1, "anchor": {"cell": cell, "x": 0, "y": 0, "city": None}, "partners": [],
                            "totals_tonnes_k": {"within": 1.0, "other_zones": 2.0}}
    return {
        "version": 1, "vintage": "NFDS", "year": 2018, "sources": ["mot_freight"], "rule": "r", "path_note": "p",
        "units": {}, "modes": [{"id": "road", "name": "Road"}, {"id": "rail", "name": "Rail"}], "commodities": {},
        "national_tonnes_k": {"total": 1.0}, "zones": [zone("AUK", a), zone("WKO", b)],
        "routes": [{"a": "AUK", "b": "WKO", "rank": 1, "tonnes_k": 7800.0, "tkm_m": None, "value_mnzd": None,
                    "modes": {"road": 0.9, "rail": 0.1}, "top_mode": "road", "top_commodity": None, "dist_km": 113,
                    "path": path}],
    }


class CheckTest(unittest.TestCase):
    def run_check(self, doc):
        with tempfile.TemporaryDirectory() as tmp:
            web = Path(tmp)
            (web / "world.json").write_text(json.dumps({"grid": GRID.to_dict(), "owner": [0] * GRID.size,
                                                        "regions": [{"abbr": "AUK"}, {"abbr": "WKO"}, {"abbr": "CIT"}]}))
            if doc is not None:
                (web / "trade.json").write_text(json.dumps(doc))
            return trade.check(web)

    def levels(self, lines):
        return {lv for lv, _ in lines}

    def test_missing_file_is_a_note(self):
        self.assertEqual(self.levels(self.run_check(None)), {"NOTE"})

    def test_good_file_passes(self):
        lines = self.run_check(good_doc())
        self.assertNotIn("FAIL", self.levels(lines), lines)

    def test_violations_fail(self):
        def broken_path(d):
            d["routes"][0]["path"] = d["routes"][0]["path"][:1] + d["routes"][0]["path"][2:]

        def value(d):
            d["routes"][0]["value_mnzd"] = 5

        def shares(d):
            d["routes"][0]["modes"] = {"road": 0.5, "rail": 0.1}

        def chathams(d):
            d["zones"][0]["regions"] = ["CIT"]

        def zero(d):
            d["routes"][0]["tonnes_k"] = 0

        for change in (broken_path, value, shares, chathams, zero):
            doc = good_doc()
            change(doc)
            with self.subTest(change.__name__):
                self.assertIn("FAIL", self.levels(self.run_check(doc)))


if __name__ == "__main__":
    unittest.main()
