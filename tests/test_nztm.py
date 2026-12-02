"""NZTM2000 (EPSG:2193) transverse Mercator against independent control values."""

import math
import unittest

from pipeline.core.nztm import NZTM, TransverseMercator, normalize_lon

# (lon, lat, easting, northing). Reference values from Esri's GeometryServer `project` operation
# (utility.arcgisonline.com, inSR 4326 → outSR 2193, retrieved 2026-12-02): an implementation
# independent of ours. NZGD2000 is treated as WGS84, as the pipeline does.
CONTROL = [
    ("Beehive, Wellington (approx.)", 174.7766, -41.2784, 1748787.453, 5428815.071),
    ("Cape Reinga (approx.)", 172.6802, -34.4287, 1570616.294, 6190262.591),
    ("Bluff (approx.)", 168.3528, -46.5986, 1244078.278, 4828941.900),
    ("East Cape (approx.)", 178.5481, -37.6893, 2089350.508, 5814145.994),
    ("Waitangi, Chatham Islands (approx.)", -176.5597, -43.9536, 2437848.551, 5079996.023),
    ("Central meridian 41°S", 173.0, -41.0, 1600000.000, 5461242.938),
    ("Fiordland coast", 166.5, -46.0, 1096728.103, 4885373.764),
]

# Electricity Authority Network Supply Points (NZTM coordinates, out/research/nz_layers.md), with the lon/lat
# Esri's GeometryServer returns for them (inSR 2193 → outSR 4326).
NSP = [
    ("WRK2201 Wairakei", 1870348, 5720182, 176.1054633, -38.6257056),
    ("BEN2202 Benmore", 1377144, 5061473, 170.1935706, -44.5655963),
    ("HLY2201 Huntly", 1790105, 5842869, 175.1518131, -37.5415876),
]

TOL_M = 0.01  # the task asks for < 0.5 m; the series is far better than that


class NztmTest(unittest.TestCase):
    def test_forward_control_points(self):
        for name, lon, lat, e, n in CONTROL:
            with self.subTest(name):
                got_e, got_n = NZTM(lon, lat)
                self.assertLess(abs(got_e - e), TOL_M, f"easting {got_e:.3f} vs {e}")
                self.assertLess(abs(got_n - n), TOL_M, f"northing {got_n:.3f} vs {n}")

    def test_inverse_control_points(self):
        for name, lon, lat, e, n in CONTROL:
            with self.subTest(name):
                got_lon, got_lat = NZTM.inverse(e, n)
                self.assertAlmostEqual(got_lon, lon, places=7)
                self.assertAlmostEqual(got_lat, lat, places=7)

    def test_nsp_inverse(self):
        for name, e, n, lon, lat in NSP:
            with self.subTest(name):
                got_lon, got_lat = NZTM.inverse(e, n)
                self.assertAlmostEqual(got_lon, lon, places=6)
                self.assertAlmostEqual(got_lat, lat, places=6)

    def test_round_trip_grid(self):
        # Mainland and the Chathams (across the antimeridian): round trip to well under a millimetre.
        for lon in (166.0, 170.0, 173.0, 176.0, 179.9, -179.9, -176.5):
            for lat in (-34.0, -38.0, -42.0, -44.0, -47.5):
                e, n = NZTM(lon, lat)
                lon2, lat2 = NZTM.inverse(e, n)
                e2, n2 = NZTM(lon2, lat2)
                self.assertLess(math.hypot(e2 - e, n2 - n), 1e-3)
                self.assertAlmostEqual(normalize_lon(lon2 - lon), 0.0, places=9)
                self.assertAlmostEqual(lat2, lat, places=9)

    def test_longitude_normalised(self):
        lon, _ = NZTM.inverse(2437848.551, 5079996.023)
        self.assertTrue(-180 < lon <= 180)
        self.assertLess(lon, 0)  # the Chathams are west of the antimeridian in (-180, 180]
        a, b = NZTM(183.4403, -43.9536), NZTM(-176.5597, -43.9536)
        self.assertLess(math.hypot(a[0] - b[0], a[1] - b[1]), 1e-6)
        self.assertEqual(normalize_lon(180.0), 180.0)
        self.assertEqual(normalize_lon(-180.0), 180.0)
        self.assertEqual(normalize_lon(540.5), -179.5)

    def test_central_meridian_and_equator(self):
        e, n = NZTM(173.0, 0.0)
        self.assertAlmostEqual(e, 1_600_000.0, places=6)
        self.assertAlmostEqual(n, 10_000_000.0, places=6)

    def test_custom_meridian(self):
        tm = TransverseMercator(lon0=-176.5, fe=500_000.0)
        e, _ = tm(-176.5, -44.0)
        self.assertAlmostEqual(e, 500_000.0, places=6)
        self.assertEqual(tm.to_dict()["lon0"], -176.5)


if __name__ == "__main__":
    unittest.main()
