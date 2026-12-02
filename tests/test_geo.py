"""core.geo: the NZ Albers projection, MapProjection (with an inset), equal-area and orientation."""

import json
import math
import unittest

from pipeline.core import geo
from pipeline.core.geo import Albers, MapProjection, R_EARTH_KM, polygon_area_km2, wrap_lon

CAPE_REINGA = (172.68, -34.43)
BLUFF = (168.33, -46.6)
EAST_CAPE = (178.55, -37.69)
CHATHAM_W = (-176.5, -44.0)
CHATHAM_E = (183.5, -44.0)  # the same place, written east of 180°
POINTS = [CAPE_REINGA, BLUFF, EAST_CAPE, CHATHAM_W, CHATHAM_E]

ONE_M_KM = 0.001


def ground_km(a, b):
    """Great-circle distance in km between two (lon, lat) points."""
    (l1, p1), (l2, p2) = map(math.radians, a), map(math.radians, b)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin((l2 - l1) / 2) ** 2
    return 2 * R_EARTH_KM * math.asin(math.sqrt(h))


def chatham_projection():
    """A MapProjection with a Chathams inset like PORT_PLAN §2.3 (dx -450 km), the box written east of 180°."""
    xs, ys = zip(*(Albers()(lon, lat) for lon, lat in (CAPE_REINGA, BLUFF, EAST_CAPE, (166.4, -45.8))))
    base = MapProjection(min(xs), max(ys), 100.0)
    corners = [base(lon, lat) for lon in (182.8, 184.0) for lat in (-44.6, -43.6)]
    dx, dy = -450.0, 0.0
    frame = [min(x for x, _ in corners) + dx, min(y for _, y in corners) + dy,
             max(x for x, _ in corners) + dx, max(y for _, y in corners) + dy]
    inset = {"id": "chathams", "lon_min": 182.8, "lon_max": 184.0, "lat_min": -44.6, "lat_max": -43.6,
             "dx": dx, "dy": dy, "frame": frame}
    return MapProjection(min(xs), max(ys), 100.0, insets=[inset])


class WrapTest(unittest.TestCase):
    def test_wrap_lon(self):
        self.assertEqual(wrap_lon(183.5), -176.5)
        self.assertEqual(wrap_lon(-176.5), -176.5)
        self.assertEqual(wrap_lon(180.0), 180.0)
        self.assertEqual(wrap_lon(-180.0), 180.0)
        self.assertEqual(wrap_lon(540.0), 180.0)
        self.assertAlmostEqual(wrap_lon(-350.0), 10.0)


class AlbersTest(unittest.TestCase):
    def setUp(self):
        self.a = Albers()

    def test_nz_defaults(self):
        self.assertAlmostEqual(self.a.n, -0.6536, places=4)
        self.assertAlmostEqual(self.a.rho0, -7329.0, delta=1.0)
        x, y = self.a(*CAPE_REINGA)
        self.assertAlmostEqual(x, -29, delta=1)
        self.assertAlmostEqual(y, 732, delta=1)
        self.assertEqual(self.a(173.0, -41.0), (0.0, 0.0))

    def test_round_trips_within_1_m(self):
        for p in POINTS:
            with self.subTest(p=p):
                x, y = self.a(*p)
                lon, lat = self.a.inverse(x, y)
                self.assertGreater(lon, -180.0)
                self.assertLessEqual(lon, 180.0)
                self.assertLess(ground_km(p, (lon, lat)), ONE_M_KM)
                x2, y2 = self.a(lon, lat)
                self.assertLess(math.hypot(x2 - x, y2 - y), ONE_M_KM)

    def test_antimeridian(self):
        w, e = self.a(*CHATHAM_W), self.a(*CHATHAM_E)
        self.assertLess(math.hypot(w[0] - e[0], w[1] - e[1]), 1e-9)
        self.assertAlmostEqual(w[0], 837, delta=5)  # PORT_PLAN §2.1: about (837, -374)
        self.assertAlmostEqual(w[1], -380, delta=15)
        self.assertAlmostEqual(self.a.inverse(*e)[0], -176.5, places=9)

    def test_orientation(self):
        x0, y0 = self.a(173.0, -41.0)
        self.assertGreater(self.a(173.0, -40.0)[1], y0)  # north is +y in raw Albers
        self.assertGreater(self.a(174.0, -41.0)[0], x0)  # east is +x

    def test_northern_cone_still_inverts(self):
        us = Albers(29.5, 45.5, 37.5, -96.0)
        for p in [(-122.42, 37.77), (-74.0, 40.71), (-80.19, 25.76)]:
            self.assertLess(ground_km(p, us.inverse(*us(*p))), ONE_M_KM)


class EqualAreaTest(unittest.TestCase):
    @staticmethod
    def cell(lon0, lat0, size=1.0, steps=200):
        """A densified 1° x 1° cell (parallels are arcs in Albers, so edges need intermediate points)."""
        t = [k / steps for k in range(steps)]
        ring = [(lon0 + size * f, lat0) for f in t] + [(lon0 + size, lat0 + size * f) for f in t]
        ring += [(lon0 + size * (1 - f), lat0 + size) for f in t] + [(lon0, lat0 + size * (1 - f)) for f in t]
        return {"type": "Polygon", "coordinates": [ring + [ring[0]]]}

    @staticmethod
    def spherical(lat0, size=1.0):
        p1, p2 = math.radians(lat0), math.radians(lat0 + size)
        return R_EARTH_KM ** 2 * math.radians(size) * abs(math.sin(p2) - math.sin(p1))

    def test_one_degree_cells_match_the_sphere(self):
        for lon0, lat0 in [(172.0, -42.0), (166.0, -47.0), (178.0, -38.0), (183.0, -44.5), (-177.0, -44.5)]:
            with self.subTest(cell=(lon0, lat0)):
                area = polygon_area_km2(self.cell(lon0, lat0))
                self.assertAlmostEqual(area, self.spherical(lat0), delta=self.spherical(lat0) * 1e-4)

    def test_map_projection_and_holes(self):
        proj = MapProjection(-500.0, 800.0, 100.0)
        outer = self.cell(172.0, -42.0)
        a = polygon_area_km2(outer, proj)
        self.assertAlmostEqual(a, self.spherical(-42.0), delta=a * 1e-4)
        holed = {"type": "Polygon", "coordinates": outer["coordinates"] + self.cell(172.25, -41.75, 0.5)["coordinates"]}
        self.assertAlmostEqual(polygon_area_km2(holed), a - polygon_area_km2(self.cell(172.25, -41.75, 0.5)), places=6)
        self.assertIsNone(polygon_area_km2(None))
        self.assertIsNone(polygon_area_km2({"type": "Point", "coordinates": [172, -42]}))


class MapProjectionTest(unittest.TestCase):
    def test_round_trips_and_orientation(self):
        proj = MapProjection(-500.0, 800.0, 100.0)
        for p in POINTS:
            with self.subTest(p=p):
                x, y = proj(*p)
                self.assertLess(ground_km(p, proj.inverse(x, y)), ONE_M_KM)
        self.assertEqual(proj(*CHATHAM_W), proj(*CHATHAM_E))
        x0, y0 = proj(173.0, -41.0)
        self.assertLess(proj(173.0, -40.0)[1], y0)  # north is up: smaller y
        self.assertGreater(proj(174.0, -41.0)[0], x0)  # east is +x
        cr, bl = proj(*CAPE_REINGA), proj(*BLUFF)
        self.assertLess(cr[1], bl[1])
        self.assertGreater(cr[0], 0)
        self.assertGreater(cr[1], 0)

    def test_inset_moves_and_round_trips(self):
        proj = chatham_projection()
        plain = MapProjection(proj.min_x, proj.max_y, proj.margin)
        for p in (CHATHAM_W, CHATHAM_E):
            x, y = proj(*p)
            px, py = plain(*p)
            self.assertAlmostEqual(x, px - 450.0, places=9)
            self.assertAlmostEqual(y, py, places=9)
            self.assertIs(proj.inset_for_xy(x, y), proj.insets[0])
            self.assertLess(ground_km(p, proj.inverse(x, y)), ONE_M_KM)
        for p in (CAPE_REINGA, BLUFF, EAST_CAPE):  # the mainland is untouched
            self.assertEqual(proj(*p), plain(*p))
            self.assertIsNone(proj.inset_for_xy(*proj(*p)))
            self.assertLess(ground_km(p, proj.inverse(*proj(*p))), ONE_M_KM)

    def test_to_dict_and_back(self):
        proj = chatham_projection()
        d = json.loads(json.dumps(proj.to_dict()))
        self.assertEqual(
            sorted(d), sorted(["kind", "lat1", "lat2", "lat0", "lon0", "R", "min_x", "max_y", "margin", "insets"]))
        self.assertEqual((d["kind"], d["lat1"], d["lat2"], d["lat0"], d["lon0"], d["R"]),
                         ("albers", -36.0, -46.0, -41.0, 173.0, 6371.0088))
        self.assertEqual(d["insets"][0]["id"], "chathams")
        back = MapProjection.from_dict(d)
        self.assertEqual(back, proj)
        self.assertEqual(MapProjection(**d), proj)  # how the builders read world.json
        self.assertEqual(back(*CHATHAM_E), proj(*CHATHAM_E))
        with self.assertRaises(ValueError):
            MapProjection.from_dict({**d, "kind": "mercator"})
        with self.assertRaises(ValueError):
            MapProjection.from_dict({**d, "insets": [{"id": "x"}]})

    def test_old_three_field_dict_still_loads(self):
        proj = MapProjection(**{"min_x": -500.0, "max_y": 800.0, "margin": 100.0})
        self.assertEqual(proj.insets, [])
        self.assertEqual(proj.lon0, geo.NZ_LON0)


if __name__ == "__main__":
    unittest.main()
