"""infrastructure builder: hex rasterisation of lines, ferry, site placement rules and its check()."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import infrastructure as infra
from pipeline.core.hexgrid import HexGrid

GRID = HexGrid(10.0, 12, 10)


class IdentityProj:
    """lon/lat are already map km in these tests; no insets."""

    insets = []

    def __call__(self, lon, lat):
        return lon, lat

    def inset_for_xy(self, x, y):
        return None


class InsetProj(IdentityProj):
    """Everything right of x = 150 is 'inset'."""

    def inset_for_xy(self, x, y):
        return {"id": "chathams"} if x > 150 else None


def centre(cell):
    return GRID.center(*GRID.col_row(cell))


class HexLineTest(unittest.TestCase):
    def test_walk_steps_are_neighbours_and_ends_are_kept(self):
        for a, b in [(0, GRID.size - 1), (13, 58), (5, 5), (40, 41), (GRID.index(11, 0), GRID.index(0, 9))]:
            path = infra.hex_walk(GRID, a, b)
            self.assertEqual(path[0], a)
            self.assertEqual(path[-1], b)
            self.assertEqual(len(path), infra.hex_distance(GRID, a, b) + 1)
            for u, v in zip(path, path[1:]):
                self.assertIn(v, GRID.neighbours(u))

    def test_straighten_drops_corner_clips(self):
        a, b, c = GRID.index(2, 2), GRID.index(2, 3), GRID.index(3, 2)
        self.assertIn(c, GRID.neighbours(a))
        self.assertEqual(infra.straighten(GRID, [a, b, c]), [a, c])

    def test_sampling_step_is_0_4_R(self):
        y = centre(GRID.index(0, 4))[1]
        runs = infra.sample_cells(GRID, [(1.0, y), (180.0, y)])
        self.assertEqual(len(runs), 1)
        self.assertGreaterEqual(len(runs[0]), 9)  # every column crossed: no skipped cells at 4 km steps

    def test_rings_for_site_km(self):
        self.assertEqual(infra.rings_for(HexGrid(5.0, 10, 10), infra.SITE_KM), 2)


def road(cls, ref, *lines):
    return {"class": cls, "ref": ref, "lines": [list(l) for l in lines]}


class LinksTest(unittest.TestCase):
    def setUp(self):
        self.owner = [0] * GRID.size
        self.frame = infra.Frame(GRID, IdentityProj())
        self.y5 = centre(GRID.index(0, 5))[1]
        self.y7 = centre(GRID.index(0, 7))[1]

    def test_road_classes_names_and_lowest_number_wins(self):
        src = [road("state_highway", "SH2", [(1.0, self.y5), (100.0, self.y5)]),
               road("state_highway", "SH1", [(1.0, self.y5), (60.0, self.y5)]),
               road("motorway", "SH16", [(1.0, self.y7), (100.0, self.y7)]),
               road("road", None, [(1.0, centre(GRID.index(0, 1))[1]), (80.0, centre(GRID.index(0, 1))[1])])]
        roads = infra.build_roads(GRID, IdentityProj(), self.owner, src, self.frame)
        pairs = [(a, b) for a, b, *_ in roads]
        self.assertEqual(len(pairs), len(set(pairs)))
        for a, b, cls, name in roads:
            self.assertLess(a, b)
            self.assertIn(b, GRID.neighbours(a))
        row = lambda r, k: [l for l in roads if GRID.col_row(l[0])[1] == k and GRID.col_row(l[1])[1] == k]
        r5 = row(roads, 5)
        self.assertTrue(r5 and all(l[2] == 1 for l in r5))
        self.assertIn("SH1", {l[3] for l in r5})  # SH1 beats SH2 where both run
        self.assertTrue(all(l[2] == 0 and l[3] == "SH16" for l in row(roads, 7)))
        r1 = row(roads, 1)
        self.assertTrue(r1 and all(l[2] == 1 and l[3] is None for l in r1), "unnumbered NE roads: SH class, no name")

    def test_route_key(self):
        self.assertEqual(min(["SH25A", "SH2", "SH100", "SH1"], key=infra._route_key), "SH1")
        self.assertEqual(sorted(["SH25A", "SH25", "SH3"], key=infra._route_key), ["SH3", "SH25", "SH25A"])

    def test_water_only_links_dropped_except_ferry(self):
        owner = [-1] * GRID.size
        src = [road("state_highway", "SH1", [(1.0, self.y5), (100.0, self.y5)])]
        self.assertEqual(infra.build_roads(GRID, IdentityProj(), owner, src, self.frame), [])

    def test_inset_frame_is_never_crossed(self):
        frame = infra.Frame(GRID, InsetProj())
        src = [road("state_highway", "SH1", [(1.0, self.y5), (200.0, self.y5)])]
        roads = infra.build_roads(GRID, InsetProj(), self.owner, src, frame)
        self.assertTrue(roads)
        self.assertFalse(any(frame.crosses(a, b) for a, b, *_ in roads))

    def test_rail_tiers_status_rule_and_names(self):
        rail = [{"name": "North Island Main Trunk", "status": "open", "main": True, "lines": [[(1.0, self.y5), (100.0, self.y5)]]},
                {"name": "Kinleith Branch", "status": "open", "main": False, "lines": [[(1.0, self.y5), (60.0, self.y5)]]},
                {"name": "Stratford - Okahukura Line", "status": "mothballed", "main": False,
                 "lines": [[(1.0, self.y7), (100.0, self.y7)]]},
                {"name": "Taieri Gorge Railway", "status": "heritage", "main": False,
                 "lines": [[(1.0, centre(GRID.index(0, 2))[1]), (100.0, centre(GRID.index(0, 2))[1])]]},
                {"name": "Johnsonville Line", "status": "metro", "main": False,
                 "lines": [[(1.0, centre(GRID.index(0, 8))[1]), (50.0, centre(GRID.index(0, 8))[1])]]}]
        out = infra.build_rail(GRID, IdentityProj(), self.owner, rail, [], self.frame)
        names = {l[3] for l in out}
        self.assertNotIn("Stratford - Okahukura Line", names)
        self.assertNotIn("Taieri Gorge Railway", names)
        self.assertIn("Johnsonville Line", names)
        r5 = [l for l in out if GRID.col_row(l[0])[1] == 5 and GRID.col_row(l[1])[1] == 5]
        self.assertTrue(all(l[2] == 0 and l[3] == "North Island Main Trunk" for l in r5), "main line wins")

    def test_cook_strait_ferry_joins_both_networks(self):
        # Two land blobs (cols 0-3 and 8-11) with water between; the ferry line stops one hex short of the west road.
        owner = [-1] * GRID.size
        for c in range(GRID.size):
            col, _ = GRID.col_row(c)
            if col <= 3 or col >= 8:
                owner[c] = 0
        x_w, x_e = centre(GRID.index(1, 5))[0], centre(GRID.index(10, 5))[0]
        x_f0 = centre(GRID.index(3, 5))[0]

        class FerryProj(IdentityProj):
            def __call__(self, lon, lat):
                return lon, lat

        old = infra.FERRY_ENDS
        infra.FERRY_ENDS = {"Wellington": (x_e, self.y5), "Picton": (x_f0, self.y5)}
        try:
            src = [road("state_highway", "SH1", [(x_e, self.y5), (x_e + 10, self.y5)]),
                   road("state_highway", "SH1", [(x_w - 10, self.y5), (x_w, self.y5)]),
                   {"class": "ferry", "ref": None, "lines": [[(x_f0, self.y5), (x_e, self.y5)]]},
                   {"class": "ferry", "ref": None, "lines": [[(x_w, self.y7), (x_e, self.y7)]]}]  # not Cook Strait
            roads = infra.build_roads(GRID, FerryProj(), owner, src, self.frame)
        finally:
            infra.FERRY_ENDS = old
        ferry = [l for l in roads if l[2] == 2]
        self.assertTrue(ferry)
        self.assertTrue(any(owner[a] < 0 and owner[b] < 0 for a, b, *_ in ferry), "ferry links may join water cells")
        self.assertFalse(any(GRID.col_row(l[0])[1] == 7 for l in ferry), "only the Wellington–Picton route")
        net = {c for l in roads if l[2] != 2 for c in l[:2]}
        fcells = {c for l in ferry for c in l[:2]}
        self.assertGreaterEqual(len(fcells & net), 2, "the ferry touches the road network at both ends")


class SitesTest(unittest.TestCase):
    def setUp(self):
        owner = [-1] * GRID.size
        for c in range(GRID.size):
            if GRID.col_row(c)[0] <= 5:
                owner[c] = 0
        self.owner = owner
        world = {"owner": owner, "ta": [0 if o >= 0 else -1 for o in owner], "tas": ["047"]}
        web_world = {"regions": [{"abbr": "WGN"}]}
        land = GRID.index(5, 5)
        cities = [{"id": "1004", "name": "Wellington", "cell": land, "footprint": [land]}]
        self.loc = infra.Locator(world, web_world, cities, GRID, IdentityProj())
        self.loc.rings = 2
        self.land = land

    def test_place_snaps_to_land_and_keeps_true_position(self):
        x, y = centre(GRID.index(6, 5))  # water next to land
        at = self.loc.place(x, y)
        self.assertEqual(at["cell"], self.land)
        self.assertEqual((at["x"], at["y"]), (round(x, 1), round(y, 1)))
        self.assertEqual((at["ta"], at["fua"], at["region"]), ("047", "1004", "WGN"))
        self.assertIsNone(self.loc.place(*centre(GRID.index(11, 5))))  # too far from land
        self.assertIsNone(self.loc.place(None, 1.0))

    def test_ports_without_tonnes_are_unranked(self):
        x, y = centre(self.land)
        src = {"ports": [{"id": "wpi-2", "name": "B", "wpi_name": "B", "lon": x, "lat": y, "harbour_size": None},
                         {"id": "wpi-1", "name": "A", "wpi_name": "A", "lon": x, "lat": y, "tonnes": 5000,
                          "year": "2025", "basis": "annual report"}]}
        ports = infra.build_ports(self.loc, src)
        self.assertEqual([p["id"] for p in ports], ["wpi-1", "wpi-2"])
        self.assertEqual((ports[0]["rank"], ports[1]["rank"]), (1, None))
        self.assertIsNone(ports[1]["tonnes"])
        self.assertTrue(all(p["type"] == "coastal" for p in ports))

    def test_airports_hub_and_passengers(self):
        x, y = centre(self.land)
        oa = {"airports": [
            {"ident": "NZWN", "icao": "NZWN", "iata": "WLG", "name": "Wellington", "municipality": "Wellington",
             "lon": x, "lat": y, "scheduled": True},
            {"ident": "NZPM", "icao": "NZPM", "iata": "PMR", "name": "Palmerston North", "municipality": None,
             "lon": x, "lat": y, "scheduled": True},
            {"ident": "NZOH", "icao": "NZOH", "iata": "OHA", "name": "Ōhakea", "municipality": None,
             "lon": x, "lat": y, "scheduled": False}]}
        travel = {"latest": "2026", "period": "year ended September",
                  "airports": {"WLG": {"arrivals": {"2025": 400, "2026": 393}}}}
        out = infra.build_airports(self.loc, oa, travel, {"1004": {"name": "Wellington"}})
        self.assertEqual([a["id"] for a in out], ["WLG", "PMR"])
        wlg, pmr = out
        self.assertEqual((wlg["hub"], wlg["passengers"], wlg["passengers_prev"], wlg["year"]),
                         ("international", 393, 400, 2026))
        self.assertIn("international", wlg["passengers_basis"])
        self.assertEqual((pmr["hub"], pmr["passengers"], pmr["passengers_basis"]), ("regional", None, None))
        self.assertEqual(pmr["city"], "Wellington")  # no municipality: the city of its footprint


def write_world(web, owner=None):
    owner = owner if owner is not None else [0] * GRID.size
    (web / "world.json").write_text(json.dumps({
        "grid": GRID.to_dict(), "owner": owner, "tas": [{"code": "047", "name": "Wellington City"}],
        "regions": [{"abbr": "WGN"}]}))
    (web / "cities.json").write_text(json.dumps([{"id": "1004"}]))


def good_doc():
    a = GRID.index(3, 3)
    b = GRID.neighbours(a)[0]
    x, y = centre(a)
    lo, hi = min(a, b), max(a, b)
    return {
        "version": 1, "vintage": {"roads": "v"}, "sources": ["natural_earth_roads"],
        "rules": {k: "rule" for k in ("roads", "rail", "ferry", "ports", "airports")},
        "road_classes": infra.ROAD_CLASSES, "rail_tiers": infra.RAIL_TIERS, "hubs": infra.HUBS,
        "roads": [[lo, hi, 1, "SH1"]], "rail": [[lo, hi, 0, "North Island Main Trunk"]],
        "ports": [{"id": "wpi-1", "name": "P", "type": "coastal", "tonnes": None, "rank": None, "year": None,
                   "basis": None, "x": x, "y": y, "cell": a, "ta": "047", "fua": "1004", "region": "WGN"}],
        "airports": [{"id": "WLG", "hub": "international", "passengers": 10, "passengers_prev": None,
                      "passengers_basis": "b", "x": x + 3, "y": y, "cell": a, "ta": None, "fua": None,
                      "region": "WGN"}],
    }


class CheckTest(unittest.TestCase):
    def run_check(self, doc, owner=None):
        with tempfile.TemporaryDirectory() as tmp:
            web = Path(tmp)
            write_world(web, owner)
            if doc is not None:
                (web / "infrastructure.json").write_text(json.dumps(doc))
            return infra.check(web)

    def levels(self, lines):
        return {lv for lv, _ in lines}

    def test_missing_file_is_a_note(self):
        self.assertEqual(self.levels(self.run_check(None)), {"NOTE"})

    def test_good_file_passes(self):
        lines = self.run_check(good_doc())
        self.assertNotIn("FAIL", self.levels(lines), lines)
        self.assertIn("PASS", self.levels(lines))

    def test_violations_fail(self):
        def non_neighbour(d):
            d["roads"][0][1] = d["roads"][0][0] + 5

        def dup(d):
            d["rail"].append(list(d["rail"][0]))

        def water_site(d):
            d["ports"][0]["cell"] = 0

        def bad_fua(d):
            d["airports"][0]["fua"] = "9999"

        def zero_not_null(d):
            d["ports"][0]["tonnes"] = 0

        def rank_without_tonnes(d):
            d["ports"][0]["rank"] = 1

        def water_road(d):
            d["roads"][0] = [0, 1, 1, None]

        def missing_rule(d):
            del d["rules"]["ferry"]

        def missing_key(d):
            del d["airports"]

        owner = [0] * GRID.size
        owner[0] = owner[1] = -1
        for change in (non_neighbour, dup, water_site, bad_fua, zero_not_null, rank_without_tonnes, water_road,
                       missing_rule, missing_key):
            doc = good_doc()
            change(doc)
            with self.subTest(change.__name__):
                self.assertIn("FAIL", self.levels(self.run_check(doc, owner)))

    def test_ferry_link_over_water_is_allowed(self):
        owner = [0] * GRID.size
        owner[0] = owner[1] = -1
        doc = good_doc()
        doc["roads"].append([0, 1, 2, None])
        self.assertNotIn("FAIL", self.levels(self.run_check(doc, owner)))


if __name__ == "__main__":
    unittest.main()
