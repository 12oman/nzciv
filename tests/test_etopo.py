"""ETOPO 2022 parsing: ERDDAP CSV rows, longitude wrap, no-data rows, window lattice, fine-over-coarse merge."""

import unittest

from pipeline.sources import etopo

SAMPLE = """latitude,longitude,z
degrees_north,degrees_east,
-43.53125,170.14791666666667,3149.0
-43.53125,183.50208333333333,-12.4
-43.53125,180.0,5.0
-43.54791666666667,183.51875,NaN
-43.56458333333333,172.0,
"""


class ParseTest(unittest.TestCase):
    def test_rows(self):
        rows = list(etopo.parse_csv(SAMPLE.splitlines(keepends=True)))
        self.assertEqual(
            rows,
            [(-43.5312, 170.1479, 3149), (-43.5312, -176.4979, -12), (-43.5312, 180.0, 5)],
        )

    def test_bad_header(self):
        with self.assertRaises(ValueError):
            list(etopo.parse_csv(["lat,lon,altitude\n", "u,u,u\n"]))

    def test_norm_lon(self):
        self.assertEqual(etopo.norm_lon(180.0), 180.0)
        self.assertEqual(etopo.norm_lon(183.5), -176.5)
        self.assertEqual(etopo.norm_lon(-180.0), 180.0)
        self.assertEqual(etopo.norm_lon(359.5), -0.5)


class WindowTest(unittest.TestCase):
    def test_cell_centres(self):
        # ERDDAP's first latitude cell centre is -89.997917; -47.5 falls in a cell centred 1/480 deg north of it
        self.assertAlmostEqual(etopo.centre(0, etopo.LAT_ORIGIN), -89.99791666666667)
        self.assertAlmostEqual(etopo.centre(etopo.cell(-47.5, etopo.LAT_ORIGIN), etopo.LAT_ORIGIN), -47.49791666666667)

    def test_land_bands_tile_one_lattice(self):
        reqs = etopo.requests()
        land = [n for _, n in reqs if "_land_" in n]
        self.assertEqual(len(land), 7)  # 13.5 deg in 2-deg bands
        self.assertEqual(len(set(n for _, n in reqs)), len(reqs))
        i0, i1 = etopo.span(*etopo.LAND["lat"], etopo.LAT_ORIGIN, etopo.FINE)
        starts = list(range(i0, i1 + 1, etopo.BAND_DEG * etopo.CELLS_PER_DEG))
        for a, b in zip(starts, starts[1:]):
            self.assertEqual((b - a) % etopo.FINE, 0)  # next band continues the stride-4 lattice, no shared row

    def test_merge_fine_wins(self):
        fine = [(-43.6, 170.0, 2000), (-43.6, 170.0, 2000), (-44.0, -176.5, 50)]
        coarse = [
            (-43.6, 170.0, 1500),  # same point as a fine one: dropped
            (-40.0, 172.0, 300),  # inside the land window: dropped
            (-44.0, -176.4, -20),  # inside the Chathams window (183.6 E): dropped
            (-47.9, 165.5, -4000),  # open ocean outside both: kept
            (-33.5, 178.0, -3000),  # north of the land window: kept
        ]
        lat, lon, alt = etopo.merge(fine, coarse)
        self.assertEqual(list(zip(lat, lon, alt)), [(-43.6, 170.0, 2000), (-44.0, -176.5, 50), (-47.9, 165.5, -4000), (-33.5, 178.0, -3000)])


if __name__ == "__main__":
    unittest.main()
