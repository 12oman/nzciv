"""Offline tests for the LINZ sources (coastline, lakes, gazetteer) and the ArcGIS paging helper."""

import io
import json
import tempfile
import unittest
import urllib.parse
from pathlib import Path

from pipeline.sources import _linz_arcgis as ag
from pipeline.sources.linz_coastline import frame_of, polygons_from_features
from pipeline.sources.linz_gazetteer import parse
from pipeline.sources.linz_lakes import lakes_from_features


def square(lon, lat, d=0.01):
    return {"type": "Polygon", "coordinates": [[[lon, lat], [lon + d, lat], [lon + d, lat + d], [lon, lat + d], [lon, lat]]]}


class FakeSource:
    """Serves canned ArcGIS answers by resultOffset; no network."""

    id = "fake"

    def __init__(self, root, total, page_size, count=None):
        self.root, self.total, self.page_size = Path(root), total, page_size
        self.count = total if count is None else count
        self.urls, self.discarded = [], []

    def download(self, url, rel, force=False):
        self.urls.append(url)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        if q.get("returnCountOnly") == "true":
            body = {"count": self.count}
        else:
            off = int(q["resultOffset"])
            n = max(0, min(self.page_size, self.total - off))
            feats = [{"type": "Feature", "properties": {"OBJECTID": off + i}, "geometry": square(170, -40)}
                     for i in range(n)]
            body = {"type": "FeatureCollection", "features": feats}
            if off + n < self.total:
                body["properties"] = {"exceededTransferLimit": True}
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(body))
        return p

    def discard(self, rel):
        self.discarded.append(rel)
        (self.root / rel).unlink(missing_ok=True)


class PagingTest(unittest.TestCase):
    def test_pages_until_limit_not_exceeded(self):
        with tempfile.TemporaryDirectory() as d:
            src = FakeSource(d, total=4500, page_size=2000)
            self.assertEqual(ag.fetch_paged(src, "https://x/0", "1=1", {"outSR": 4326}, "q"), 4500)
            offsets = [dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(u).query)).get("resultOffset") for u in src.urls]
            self.assertEqual(offsets, [None, "0", "2000", "4000"])
            feats, files = ag.read_features(Path(d), "q")
            self.assertEqual(len(feats), 4500)
            self.assertEqual(files, ["q/page_000.geojson", "q/page_001.geojson", "q/page_002.geojson", "q/count.json"])

    def test_count_mismatch_fails_and_discards(self):
        with tempfile.TemporaryDirectory() as d:
            src = FakeSource(d, total=10, page_size=2000, count=11)
            with self.assertRaises(RuntimeError):
                ag.fetch_paged(src, "https://x/0", "1=1", {}, "q")
            self.assertIn("q/count.json", src.discarded)

    def test_wrap_lon(self):
        self.assertEqual(ag.wrap_lon(183.5), -176.5)
        self.assertEqual(ag.wrap_lon(-180.0), 180.0)
        self.assertEqual(ag.wrap_lon(172.5), 172.5)


class CoastlineTest(unittest.TestCase):
    def test_frame_filter(self):
        feats = [
            {"properties": {"id": 1, "Shape__Area": 150_433e6}, "geometry": square(170.0, -44.0, 1.0)},
            {"properties": {"id": 2, "Shape__Area": 743e6}, "geometry": square(-176.6, -44.0, 0.3)},   # Chatham Island
            {"properties": {"id": 3, "Shape__Area": 3.8e6}, "geometry": square(172.12, -34.17, 0.03)},  # Three Kings
            {"properties": {"id": 4, "Shape__Area": 461e6}, "geometry": square(165.9, -50.8, 0.3)},     # Auckland Is
            {"properties": {"id": 5, "Shape__Area": 29e6}, "geometry": square(-177.98, -29.3, 0.1)},    # Raoul (Kermadecs)
            {"properties": {"id": 6, "Shape__Area": 2.8e6}, "geometry": square(166.57, -48.04, 0.04)},  # Snares
            {"properties": {"id": 7, "Shape__Area": 1e6}, "geometry": square(183.4, -44.3, 0.02)},      # 0-360 input
            {"properties": {"id": 8, "Shape__Area": 1e6}, "geometry": None},
        ]
        polys, dropped = polygons_from_features(feats)
        self.assertEqual([p["id"] for p in polys], [1, 2, 3, 7])
        self.assertEqual(dropped, 4)
        self.assertEqual([p["frame"] for p in polys], ["main", "chathams", "main", "chathams"])
        self.assertAlmostEqual(polys[0]["area_km2"], 150433.0)
        self.assertTrue(all(-180 < x <= 180 for p in polys for r in p["rings"] for x, _ in r))
        self.assertIsNone(frame_of([179.02, -47.75, 179.03, -47.74]))  # Bounty Islands


class LakesTest(unittest.TestCase):
    def test_names_and_sentinels(self):
        feats = [
            {"properties": {"t50_fid": 1, "name": "Lake Rotorua", "name_ascii": "Lake Rotorua", "grp_name": None,
                            "elevation": 0, "lake_use": None, "Shape__Area": 80.6e6}, "geometry": square(176.2, -38.1, 0.1)},
            {"properties": {"t50_fid": 2, "name": "Lake Taupō / Taupōmoana", "name_ascii": "Lake Taupo / Taupomoana",
                            "grp_name": "", "elevation": 357, "lake_use": "", "Shape__Area": 613.5e6},
             "geometry": square(175.8, -38.9, 0.3)},
            {"properties": {"t50_fid": 3, "name": " ", "name_ascii": None, "elevation": -999,
                            "lake_use": "hydro-electric", "Shape__Area": 1.2e6}, "geometry": square(170.1, -44.6)},
        ]
        lakes = lakes_from_features(feats)
        self.assertEqual([x["id"] for x in lakes], [2, 1, 3])
        self.assertEqual(lakes[0]["name"], "Lake Taupō / Taupōmoana")
        self.assertEqual(lakes[0]["elevation_m"], 357)
        self.assertIsNone(lakes[0]["group"])
        self.assertIsNone(lakes[1]["elevation_m"])  # 0 = not captured
        self.assertIsNone(lakes[2]["name"])
        self.assertIsNone(lakes[2]["elevation_m"])
        self.assertEqual(lakes[2]["use"], "hydro-electric")


GAZ = """name_id,name,status,feat_id,feat_type,crd_datum,crd_latitude,crd_longitude,maori_name,label_hierarchy,height
1,Taupō,Official Approved,10,Town,NZGD2000,-38.686234,176.070963,Yes,10,
2,Auckland,Unofficial Recorded,11,City,NZGD2000,-36.852472,174.76225,No,,
3,Wanganui,Unofficial Replaced,12,City,NZGD2000,-39.93,175.03,No,,
4,Aoraki/Mount Cook,Official Altered,13,Hill,NZGD2000,-43.595348,170.141926,Yes,6,"3,724m"
5,Some Hill,Unofficial Recorded,14,Hill,NZGD2000,-41.0,174.0,No,,
6,Linton Military Camp,Unofficial Discontinued,15,Place,NZGD2000,-40.400698,175.582631,No,,
7,Cape Reinga,Unofficial Recorded,16,Place,NZGD2000,-34.430039,172.682116,Yes,,
8,Waitangi,Official Assigned,17,Locality,NZGD2000,-43.951183,183.438957,TBI,,
9,Raoul Island / Rangitāhua,Official Altered,18,Island,NZGD2000,-29.27,-177.92,Yes,,
10,Acarospora Peak,Official Validated,19,Hill,RSRGD2000,-86.33748,-148.44893,No,,
11,Ōhau Scenic Reserve,Official Validated,20,Scenic Reserve,NZGD2000,-44.2,169.8,Yes,,
"""


class GazetteerTest(unittest.TestCase):
    def test_parse(self):
        names, rows = parse(io.StringIO(GAZ))
        self.assertEqual(rows, 11)
        by = {r["name"]: r for r in names}
        self.assertEqual(sorted(by), ["Aoraki/Mount Cook", "Auckland", "Cape Reinga", "Linton Military Camp",
                                      "Taupō", "Waitangi"])
        self.assertTrue(by["Taupō"]["official"])
        self.assertEqual(by["Taupō"]["label_hierarchy"], 10)
        self.assertFalse(by["Auckland"]["official"])
        self.assertEqual(by["Auckland"]["category"], "settlement")
        self.assertIsNone(by["Auckland"]["label_hierarchy"])
        self.assertEqual(by["Aoraki/Mount Cook"]["parts"], ["Aoraki", "Mount Cook"])
        self.assertEqual(by["Aoraki/Mount Cook"]["height_m"], 3724)
        self.assertEqual(by["Aoraki/Mount Cook"]["category"], "peak")
        self.assertEqual(by["Linton Military Camp"]["category"], "defence")
        self.assertEqual(by["Cape Reinga"]["category"], "cape")
        self.assertAlmostEqual(by["Waitangi"]["lon"], -176.561043)  # wrapped into (-180, 180]
        self.assertIsNone(by["Waitangi"]["maori_name"])  # TBI → null


if __name__ == "__main__":
    unittest.main()
