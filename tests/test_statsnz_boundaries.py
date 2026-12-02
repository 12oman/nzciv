"""sources.statsnz_boundaries: Esri JSON parsing, longitude wrapping, FUA dissolve, concordance roll-up, paging.

Tiny inline samples only; no network.
"""

import unittest

from pipeline.core.geo import Shape
from pipeline.sources import statsnz_boundaries as sb


def _sq(x0, y0, d=1.0):
    return [[x0, y0], [x0 + d, y0], [x0 + d, y0 + d], [x0, y0 + d], [x0, y0]]


class HelpersTest(unittest.TestCase):
    def test_clean_maps_sentinels(self):
        for v in ("", " ", "-999", "C", "..", "S", "NULL", "Suppress", None, -999, -997):
            self.assertIsNone(sb.clean(v), v)
        self.assertEqual(sb.clean(" Wellington City "), "Wellington City")
        self.assertEqual(sb.clean(0), 0)

    def test_norm_lon(self):
        self.assertEqual(sb.norm_lon(183.5), -176.5)
        self.assertEqual(sb.norm_lon(180.0), 180.0)
        self.assertEqual(sb.norm_lon(-180.0), 180.0)
        self.assertEqual(sb.norm_lon(174.78), 174.78)

    def test_esri_rings_chathams_and_short_rings(self):
        geom = {"rings": [
            [[183.4, -44.0], [183.6, -44.0], [183.6, -43.8], [183.4, -43.8], [183.4, -44.0]],  # 0-360 style
            [[-176.6, -44.0], [-176.4, -44.0], [-176.4, -43.8], [-176.6, -44.0]],
            [[174.0, -41.0], [174.1, -41.0], [174.0, -41.0]],  # under 4 points: dropped
        ]}
        rings = sb.esri_rings(geom)
        self.assertEqual(len(rings), 2)
        self.assertEqual(rings[0][0], [-176.6, -44.0])
        self.assertTrue(all(-180 < p[0] <= 180 for r in rings for p in r))
        self.assertEqual(sb.esri_rings(None), [])
        with self.assertRaises(ValueError):
            sb.esri_rings({"rings": [[[179.9, -40], [-179.9, -40], [-179.9, -41], [179.9, -41], [179.9, -40]]]})

    def test_area_records(self):
        feats = [
            {"attributes": {"REGC2025_V1_00": "99", "REGC2025_V1_00_NAME": "Area Outside Region",
                            "LAND_AREA_SQ_KM": 799.5251}, "geometry": {"rings": [_sq(183.0, -44.5)]}},
            {"attributes": {"REGC2025_V1_00": "09", "REGC2025_V1_00_NAME": "Wellington Region",
                            "LAND_AREA_SQ_KM": 8049.44}, "geometry": {"rings": [_sq(174.5, -41.5)]}},
            {"attributes": {"REGC2025_V1_00": "", "REGC2025_V1_00_NAME": "junk"}, "geometry": None},
        ]
        recs = sb.area_records(feats, "REGC2025_V1_00", "REGC2025_V1_00_NAME")
        self.assertEqual([r["code"] for r in recs], ["09", "99"])
        self.assertEqual(recs[1]["land_km2"], 799.525)
        chathams = Shape([[tuple(p) for p in g] for g in recs[1]["rings"]])
        self.assertTrue(chathams.contains(-176.5, -44.0))


class FuaTest(unittest.TestCase):
    def test_dissolve(self):
        def comp(code, name, ifua, iname, tfua, tname, land, ring):
            return {"attributes": {
                "FUA2026_V1_00": code, "FUA2026_V1_00_NAME": name, "IFUA2026_V1_00": ifua,
                "IFUA2026_V1_00_NAME": iname, "TFUA2026_V1_00": tfua, "TFUA2026_V1_00_NAME": tname,
                "LAND_AREA_SQ_KM": land}, "geometry": {"rings": [ring]}}
        feats = [
            comp("1004", "Wellington", "201", "Hinterland", "1", "Metropolitan area", 900.0, _sq(175, -41.5)),
            comp("1004", "Wellington", "101", "Urban core", "1", "Metropolitan area", 300.5, _sq(174.7, -41.4, 0.2)),
            comp("4024", "Waiheke West", "101", "Urban core", "4", "Small regional centre", 24.6, _sq(175, -36.8)),
            comp("9001", "Area outside functional urban area", "901", "Land", "9", "Outside", 1e5, _sq(170, -45)),
        ]
        fuas = sb.dissolve_fuas(feats)
        self.assertEqual([f["code"] for f in fuas], ["1004", "4024"])
        w = fuas[0]
        self.assertEqual((w["class"], w["class_name"], w["land_km2"]), ("1", "Metropolitan area", 1200.5))
        self.assertEqual([c["type"] for c in w["components"]], ["101", "201"])
        self.assertEqual(len(w["rings"]), 2)


class ConcordanceTest(unittest.TestCase):
    def row(self, sa1, sa2, fua, ur, land, n):
        return {"attributes": {
            "SA12026_V1_00": sa1, "SA22026_V1_00": sa2, "SA22026_V1_00_NAME": f"SA2 {sa2}",
            "SA32026_V1_00": "50010", "SA32026_V1_00_NAME": "Far North West", "TA2026_V1_00": "001",
            "TA2026_V1_00_NAME": "Far North District", "TALB2026_V1_00": "00100", "TALB2026_V1_00_NAME": "Far North",
            "REGC2025_V1_00": "01", "REGC2025_V1_00_NAME": "Northland Region", "FUA2026_V1_00": fua,
            "FUA2026_V1_00_NAME": "Kaitāia" if fua == "4001" else "Outside", "IFUA2026_V1_00": "101",
            "IFUA2026_V1_00_NAME": "Urban core", "TFUA2026_V1_00": fua[0], "TFUA2026_V1_00_NAME": "x",
            "UR2026_V1_00": ur, "UR2026_V1_00_NAME": "UR " + ur, "IUR2026_V1_00": "14",
            "IUR2026_V1_00_NAME": "Small urban area", "land_km2": land, "n_mb": n}}

    def test_rollup_and_main(self):
        feats = [
            self.row("7000001", "100100", "4001", "1001", 2.0, 3),
            self.row("7000002", "100100", "9001", "1013", 5.0, 2),
            self.row("7000003", "100100", "9001", "1013", 1.5, 1),
            self.row("7000004", "100200", "9002", "1015", 0.0, 1),
            self.row("7000005", "100200", "9001", "1013", 0.0, 4),
        ]
        c = sb.concordance(feats)
        self.assertEqual(c["n_mb"], 11)
        self.assertEqual(len(c["sa1"]), 5)
        self.assertEqual(len(c["sa2"]), 4)  # 100100 splits two ways, 100200 two ways
        r = next(r for r in c["sa2"] if r[0] == "100100" and r[5] == "9001")
        self.assertEqual(r[-2:], [6.5, 3])
        self.assertEqual(c["sa2_main"]["100100"]["fua"], "9001")  # most land
        self.assertEqual(c["sa2_main"]["100200"]["fua"], "9001")  # no land: most meshblocks
        self.assertEqual(c["names"]["fua"]["4001"], "Kaitāia")
        self.assertEqual(c["sa1_cols"][-2:], ["land_km2", "n_mb"])


class PagingTest(unittest.TestCase):
    def test_page_chain(self):
        pages = {0: {"features": [1, 2], "exceededTransferLimit": True}, 1: {"features": [3]},
                 2: {"features": [99]}}
        got = [f for _, d in sb.page_chain(pages.get) for f in d["features"]]
        self.assertEqual(got, [1, 2, 3])

    def test_page_chain_errors(self):
        with self.assertRaises(FileNotFoundError):
            list(sb.page_chain({0: {"features": [1], "exceededTransferLimit": True}}.get))
        with self.assertRaises(RuntimeError):
            list(sb.page_chain({0: {"error": {"code": 400}}}.get))


if __name__ == "__main__":
    unittest.main()
