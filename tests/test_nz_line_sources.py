"""Parsing logic of the natural_earth, natural_earth_roads and kiwirail sources (tiny inline samples, no network)."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline.sources import kiwirail as kr
from pipeline.sources import natural_earth as ne


def line(*pts, multi=False):
    return {"type": "MultiLineString", "coordinates": [list(pts)]} if multi else {"type": "LineString", "coordinates": list(pts)}


class FrameTest(unittest.TestCase):
    def test_norm_lon(self):
        self.assertEqual(ne.norm_lon(183.5), -176.5)
        self.assertEqual(ne.norm_lon(-180.0), 180.0)
        self.assertEqual(ne.norm_lon(174.0), 174.0)

    def test_frame_includes_chathams_and_excludes_australia(self):
        self.assertTrue(ne.in_nz_frame(174.78, -41.29))    # Wellington
        self.assertTrue(ne.in_nz_frame(-176.56, -43.95))   # Waitangi, Chatham Islands
        self.assertTrue(ne.in_nz_frame(183.44, -43.95) is False)  # unnormalised input is not in the frame
        self.assertFalse(ne.in_nz_frame(151.2, -33.9))     # Sydney

    def test_clip_splits_at_frame_edge_and_normalises(self):
        g = line([174.0, -41.0], [174.5, -41.5], [160.0, -41.5], [175.0, -40.0], [175.5, -40.5])
        self.assertEqual(ne.clip_lines(g), [[(174.0, -41.0), (174.5, -41.5)], [(175.0, -40.0), (175.5, -40.5)]])
        chat = line([183.2, -44.0], [183.5, -43.9], [183.5, -43.9])  # 0–360 longitudes, duplicate point
        self.assertEqual(ne.clip_lines(chat), [[(-176.8, -44.0), (-176.5, -43.9)]])
        self.assertEqual(ne.clip_lines(None), [])
        self.assertEqual(ne.clip_lines(line([140.0, -30.0], [141.0, -31.0])), [])


class RiversTest(unittest.TestCase):
    def test_river_records(self):
        feats = [
            {"properties": {"name": "Waikato", "scalerank": 6.0, "featurecla": "River"},
             "geometry": line([175.0, -38.5], [175.1, -38.4], multi=True)},
            {"properties": {"name": "Tongariro", "scalerank": 0.0, "featurecla": "River"},
             "geometry": line([175.79, -38.95], [175.80, -38.97])},
            {"properties": {"name": "Murray", "scalerank": 2, "featurecla": "River"},
             "geometry": line([140.0, -35.0], [141.0, -35.5])},
            {"properties": {"name": " ", "scalerank": -99, "featurecla": "Lake Centerline"},
             "geometry": line([170.0, -44.0], [170.1, -44.1])},
        ]
        rivers = ne.river_records(feats)
        self.assertEqual([r["name"] for r in rivers], ["Tongariro", "Waikato", None])
        self.assertEqual(rivers[1]["rank"], 6)
        self.assertEqual(rivers[1]["featurecla"], "River")
        self.assertIsNone(rivers[2]["rank"])
        self.assertEqual(rivers[1]["lines"], [[(175.0, -38.5), (175.1, -38.4)]])


class RoadsTest(unittest.TestCase):
    def test_sh_ref(self):
        self.assertEqual(ne.sh_ref("SH1"), "SH1")
        self.assertEqual(ne.sh_ref("sh 25a"), "SH25A")
        self.assertEqual(ne.sh_ref("State Highway 6"), "SH6")
        self.assertIsNone(ne.sh_ref("I-95"))
        self.assertIsNone(ne.sh_ref(None))
        self.assertIsNone(ne.sh_ref(""))

    def test_road_records(self):
        base = {"sov_a3": None, "name": None, "scalerank": 3, "expressway": 0, "featurecla": "Road"}
        feats = [
            {"properties": {**base, "label": "SH1", "type": "Secondary Highway"}, "geometry": line([174.7, -36.8], [174.8, -36.9])},
            {"properties": {**base, "label": "SH16", "type": "Major Highway", "expressway": 1},
             "geometry": line([174.6, -36.8], [174.62, -36.85])},
            {"properties": {**base, "label": None, "type": "Ferry Route", "featurecla": "Ferry"},
             "geometry": line([174.77, -41.28], [174.0, -41.29])},
            {"properties": {**base, "label": None, "type": "Road", "scalerank": 9}, "geometry": line([172.0, -43.5], [172.1, -43.6])},
            {"properties": {**base, "label": "M1", "type": "Major Highway"}, "geometry": line([151.0, -33.0], [151.1, -33.1])},
        ]
        roads = ne.road_records(feats)
        self.assertEqual(len(roads), 4)  # the Sydney motorway is outside the frame
        self.assertEqual([r["class"] for r in roads], ["state_highway", "motorway", "ferry", "road"])
        self.assertEqual((roads[0]["ref"], roads[0]["sh"], roads[0]["name"]), ("SH1", "1", "State Highway 1"))
        self.assertEqual(roads[1]["ref"], "SH16")
        self.assertIsNone(roads[2]["ref"])
        self.assertEqual(roads[2]["name"], "Ferry")
        self.assertIsNone(roads[3]["name"])


class KiwiRailTest(unittest.TestCase):
    def test_status_rule(self):
        self.assertEqual(kr.line_status("Main South Line", "Live", True), "open")
        self.assertEqual(kr.line_status("Stratford - Okahukura Line", "Non-Operational", True), "mothballed")
        self.assertEqual(kr.line_status("Johnsonville Line", "Non-Operational", True), "metro")
        self.assertEqual(kr.line_status("Weka Pass Railway", None, False), "heritage")
        self.assertEqual(kr.line_status("Southdown", None, False), "unknown")
        self.assertEqual(kr.line_status("Main South Line", None, True), "unknown")

    def test_rail_records(self):
        freight = [
            {"properties": {"LINESECTIO": "North Island Main Trunk", "LINECODE": "1", "FreightStatus": "Live"},
             "geometry": line([174.77, -41.27], [175.0, -40.0], multi=True)},
            {"properties": {"LINESECTIO": "Stratford - Okahukura Line", "LINECODE": "46", "FreightStatus": "Non-Operational"},
             "geometry": line([174.28, -39.33], [175.0, -38.9])},
            {"properties": {"LINESECTIO": "North Island Main Trunk", "LINECODE": "1", "FreightStatus": "Live"},
             "geometry": None},
        ]
        network = [
            {"properties": {"LINESECTIO": "North Island Main Trunk", "LINECODE": "1"}, "geometry": line([174.7, -41.2], [175.0, -40.0])},
            {"properties": {"LINESECTIO": "Taieri Gorge Railway", "LINECODE": None}, "geometry": line([170.3, -45.8], [170.1, -45.6])},
        ]
        rail = kr.rail_records(freight, network)
        self.assertEqual([(r["name"], r["status"], r["layer"]) for r in rail], [
            ("North Island Main Trunk", "open", "freight"),
            ("Stratford - Okahukura Line", "mothballed", "freight"),
            ("Taieri Gorge Railway", "heritage", "network"),
        ])
        self.assertTrue(rail[0]["main"])
        self.assertEqual(rail[0]["code"], "1")
        self.assertIsNone(rail[2]["code"])
        self.assertEqual(rail[1]["freight_status"], "Non-Operational")

    def test_exceeded(self):
        self.assertTrue(kr.exceeded({"exceededTransferLimit": True}))
        self.assertTrue(kr.exceeded({"properties": {"exceededTransferLimit": True}}))
        self.assertFalse(kr.exceeded({"features": []}))

    def test_paging_and_count_check(self):
        """fetch pages with resultOffset until exceededTransferLimit is false, and checks returnCountOnly."""
        feat = {"type": "Feature", "properties": {}, "geometry": line([174.0, -41.0], [174.1, -41.1])}
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp)
            seen = []

            def fake_download(url, rel, force=False):
                seen.append(url)
                p = raw / rel
                if p.exists() and not force:  # cached, as core.fetch does
                    return p
                p.parent.mkdir(parents=True, exist_ok=True)
                if rel.endswith("count.json"):
                    body = {"count": 3}
                elif "resultOffset=0" in url:
                    body = {"features": [feat, feat], "properties": {"exceededTransferLimit": True}}
                else:
                    body = {"features": [feat]}
                p.write_text(json.dumps(body))
                return p

            src = kr.KiwiRail()
            with mock.patch.object(kr.KiwiRail, "raw_dir", raw), mock.patch.object(src, "download", fake_download), \
                    contextlib.redirect_stdout(io.StringIO()):
                src._fetch_layer("freight", force=False)
                self.assertEqual(len(src._features("freight")), 3)
                self.assertIn("resultOffset=2", seen[-1])
                (raw / "freight" / "count.json").write_text(json.dumps({"count": 4}))
                with self.assertRaises(RuntimeError):
                    src._fetch_layer("freight", force=False)


if __name__ == "__main__":
    unittest.main()
