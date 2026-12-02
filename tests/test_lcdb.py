"""LCDB page parsing and the even-odd scanline rasteriser (no network)."""

import json
import unittest

from pipeline.core.nztm import NZTM
from pipeline.sources.lcdb import LEGEND, NODATA, Raster, class_code, histogram, parse_page, rasterise

# A tiny Esri JSON page as the Eagle FeatureServer returns it (outSR=2193, integer metres).
# Feature 1: a 2 km square of exotic forest (71) with a 1 km hole; feature 2: the hole, pasture (40);
# feature 3: a null class; feature 4: an unknown code.
ESRI_PAGE = json.loads("""{
  "spatialReference": {"wkid": 2193, "latestWkid": 2193},
  "exceededTransferLimit": true,
  "features": [
    {"attributes": {"Class_2023": 71}, "geometry": {"rings": [
      [[1000000,5002000],[1002000,5002000],[1002000,5000000],[1000000,5000000],[1000000,5002000]],
      [[1000500,5001500],[1000500,5000500],[1001500,5000500],[1001500,5001500],[1000500,5001500]]]}},
    {"attributes": {"Class_2023": 40}, "geometry": {"rings": [
      [[1000500,5001500],[1001500,5001500],[1001500,5000500],[1000500,5000500],[1000500,5001500]]]}},
    {"attributes": {"Class_2023": null}, "geometry": {"rings": [
      [[1003000,5001000],[1003500,5001000],[1003500,5000000],[1003000,5001000]]]}},
    {"attributes": {"Class_2023": 99}, "geometry": {"rings": [
      [[1003000,5001000],[1003500,5001000],[1003500,5000000],[1003000,5001000]]]}}
  ]
}""")

# The same pasture square as WFS GeoJSON in EPSG:2193 with (northing, easting) axis order, as a MultiPolygon.
GEOJSON_NE = {
    "type": "FeatureCollection",
    "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::2193"}},
    "features": [{"type": "Feature", "properties": {"Class_2023": "40"}, "geometry": {
        "type": "MultiPolygon",
        "coordinates": [[[[5001500, 1000500], [5001500, 1001500], [5000500, 1001500], [5000500, 1000500],
                          [5001500, 1000500]]]]}}],
}


class LcdbParseTest(unittest.TestCase):
    def test_class_code_sentinels(self):
        for v in (None, "", "NULL", "-999", -997, "C", "..", "S", "Suppress", "abc"):
            self.assertIsNone(class_code(v), v)
        self.assertEqual(class_code("71"), 71)
        self.assertEqual(class_code(0), 0)

    def test_parse_esri(self):
        feats = list(parse_page(ESRI_PAGE))
        self.assertEqual([c for c, _ in feats], [71, 40, None, 99])
        self.assertEqual(len(feats[0][1]), 2)  # outer ring + hole
        self.assertEqual(feats[1][1][0][0], (1000500.0, 5001500.0))

    def test_parse_geojson_swaps_northing_easting(self):
        (code, rings), = parse_page(GEOJSON_NE)
        self.assertEqual(code, 40)
        self.assertEqual(rings[0][0], (1000500.0, 5001500.0))

    def test_parse_geographic_is_projected(self):
        page = {"spatialReference": {"wkid": 4326}, "features": [
            {"attributes": {"Class_2023": 1}, "geometry": {"rings": [[[173, -41], [173.01, -41], [173, -41.01]]]}}]}
        (_, rings), = parse_page(page)
        self.assertEqual(rings[0][0], NZTM(173, -41))

    def test_service_error_raises(self):
        with self.assertRaises(ValueError):
            list(parse_page({"error": {"code": 400}}))


class LcdbRasterTest(unittest.TestCase):
    def test_square_with_hole(self):
        # 500 m pixels over x 1,000,000–1,004,000, y 5,000,000–5,002,000: 8 cols × 4 rows.
        g = Raster(1_000_000, 5_002_000, 8, 4, 500)
        stats = rasterise(parse_page(ESRI_PAGE), {"g": g})
        self.assertEqual(stats, {"features": 4, "null_class": 1, "unknown": {99: 1}, "outside_grids": 0})
        rows = g.row_strings()
        self.assertEqual(rows, ["EEEE....", "EppE....", "EppE....", "EEEE...."])
        hist = histogram(g)
        self.assertEqual(hist, {0: 16, 71: 12, 40: 4})
        d = g.to_dict()
        self.assertEqual((d["x0"], d["y0"], d["dx"], d["dy"]), (1_000_250, 5_001_750, 500, -500))
        self.assertEqual(LEGEND[NODATA], 0)

    def test_shared_edges_claim_each_pixel_once(self):
        # Two triangles splitting a square along its diagonal: every pixel centre is filled exactly once.
        g = Raster(0, 4000, 8, 8, 500)
        a = [[(0, 0), (4000, 0), (0, 4000)]]
        b = [[(4000, 0), (4000, 4000), (0, 4000)]]
        n = g.fill(a, ord("a")) + g.fill(b, ord("b"))
        self.assertEqual(n, 64)
        self.assertNotIn(NODATA, "".join(g.row_strings()))

    def test_clipping_outside_grid(self):
        g = Raster(0, 1000, 2, 2, 500)
        n = g.fill([[(-5000, -5000), (5000, -5000), (5000, 5000), (-5000, 5000)]], ord("x"))
        self.assertEqual(n, 4)
        self.assertFalse(g.overlaps(2000, 0, 3000, 1000))


if __name__ == "__main__":
    unittest.main()
