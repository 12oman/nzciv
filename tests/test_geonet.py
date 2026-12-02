"""sources.geonet: FDSN text parsing, de-duplication, magnitude bands, query URLs, volcano alert levels.

Tiny inline samples only; no network.
"""

import unittest
import urllib.parse

from pipeline.sources import geonet as g

HEAD = ("#EventID | Time | Latitude | Longitude | Depth/km | Author | Catalog | Contributor | ContributorID | MagType "
        "| Magnitude | MagAuthor | EventLocationName | EventType")
TEXT = "\n".join([
    HEAD,
    "2016p858000|2016-11-13T11:02:56|-42.693|173.022|15.1|GNS|GNS|GNS|2016p858000|Mw(mB)|7.8|GNS|"
    "15 km north-east of Culverden|earthquake",
    "3468575|2011-02-21T23:51:42|-43.582|172.678|5.4|GNS|GNS|GNS|3468575|Mw|6.2|GNS|5 km south-east of Christchurch|"
    "earthquake",
    "2018p703629|2018-09-18T08:13:28|-35.030|181.132|120.0|GNS|GNS|GNS|2018p703629|M|4.3|GNS|"
    "380 km north-east of Te Araroa|outside of network interest",
    "x1|2020-01-01T00:00:00|-41.0|174.0||GNS|GNS|GNS|x1|ML|4.95|GNS||earthquake",
    "",
])


class ParseTest(unittest.TestCase):
    def test_rows_columns_and_nulls(self):
        rows = g.parse_text(TEXT)
        self.assertEqual(len(rows), 4)
        kai = dict(zip(g.COLUMNS, rows[0]))
        self.assertEqual(kai["id"], "2016p858000")
        self.assertEqual((kai["magnitude"], kai["mag_type"], kai["depth_km"]), (7.8, "Mw(mB)", 15.1))
        self.assertEqual((kai["lon"], kai["lat"]), (173.022, -42.693))
        self.assertEqual(rows[2][g.COLUMNS.index("lon")], -178.868)  # 0–360 longitude wrapped
        blank = dict(zip(g.COLUMNS, rows[3]))
        self.assertIsNone(blank["depth_km"])  # blank is None, never 0
        self.assertIsNone(blank["name"])

    def test_empty_and_bad_header(self):
        self.assertEqual(g.parse_text(""), [])
        self.assertEqual(g.parse_text(HEAD + "\n"), [])
        with self.assertRaises(ValueError):
            g.parse_text("#EventID | Time\n1|2000-01-01")
        with self.assertRaises(ValueError):
            g.parse_text(HEAD + "\n1|2|3")

    def test_merge_dedupes_and_sorts_by_time(self):
        rows = g.parse_text(TEXT)
        merged = g.merge([rows[:2], rows[1:]])
        self.assertEqual(len(merged), 4)
        self.assertEqual([r[0] for r in merged], ["3468575", "2016p858000", "2018p703629", "x1"])


class SummaryTest(unittest.TestCase):
    def test_bands(self):
        self.assertEqual(g.band(4.0), "4–4.9")
        self.assertEqual(g.band(4.95), "5–5.9")  # rounded to one decimal first
        self.assertEqual(g.band(6.2), "6–6.9")
        self.assertEqual(g.band(7.8), "7+")
        self.assertIsNone(g.band(3.9))
        self.assertIsNone(g.band(None))

    def test_summary(self):
        s = g.summary(g.parse_text(TEXT), top=2)
        self.assertEqual(s["events"], 4)
        self.assertEqual(s["by_band"], {"4–4.9": 1, "5–5.9": 1, "6–6.9": 1, "7+": 1})
        self.assertEqual(s["by_band_earthquake"]["4–4.9"], 0)
        self.assertEqual(s["by_type"]["earthquake"], 3)
        self.assertEqual([e["id"] for e in s["largest"]], ["2016p858000", "3468575"])
        self.assertEqual(s["by_year"]["2011"], 1)


class QueryTest(unittest.TestCase):
    def test_url_and_plan(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(g.query_url(4, "2000-01-01", "2010-01-01", -180, -175)).query)
        self.assertEqual(q["minmagnitude"], ["4"])
        self.assertEqual((q["minlongitude"], q["maxlongitude"]), (["-180"], ["-175"]))
        self.assertEqual(q["endtime"], ["2010-01-01"])
        self.assertEqual(q["format"], ["text"])
        self.assertNotIn("endtime", g.query_url(6, "1900-01-01", None, 165, 180))
        plan = g.GeonetQuakes()._plan()
        self.assertEqual(len(plan), len(g.BOXES) * (len(g.WINDOWS) + 2))
        m5 = [url for rel, url in plan if rel.startswith("m5_")]  # the counted list is filtered server-side
        self.assertEqual(len(m5), len(g.BOXES))
        for url in m5:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            self.assertEqual((q["minmagnitude"], q["starttime"]), (["5"], ["2000-01-01"]))
        self.assertEqual(len({rel for rel, _ in plan}), len(plan))
        for _, url in plan:  # the service rejects longitudes outside [-180, 180]
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            self.assertTrue(-180 <= float(q["minlongitude"][0]) < float(q["maxlongitude"][0]) <= 180)


class VolcanoTest(unittest.TestCase):
    def test_parse_val(self):
        doc = {"type": "FeatureCollection", "features": [
            {"geometry": {"type": "Point", "coordinates": [175.641727, -39.133318]},
             "properties": {"acc": "Green", "activity": "No volcanic unrest.", "hazards": "Volcanic environment hazards.",
                            "level": 0, "volcanoID": "tongariro", "volcanoTitle": "Tongariro"}},
            {"geometry": {"type": "Point", "coordinates": [177.183, -37.521]},
             "properties": {"acc": "Yellow", "activity": "Moderate to heightened volcanic unrest.", "hazards": "",
                            "level": 2, "volcanoID": "whiteisland", "volcanoTitle": "Whakaari/White Island"}},
            {"geometry": None, "properties": {"volcanoTitle": "no id"}},
        ]}
        vols = g.parse_val(doc)
        self.assertEqual([v["id"] for v in vols], ["tongariro", "whiteisland"])
        self.assertEqual(vols[0]["level"], 0)  # level 0 is a real value, not missing
        self.assertEqual((vols[1]["level"], vols[1]["acc"]), (2, "Yellow"))
        self.assertIsNone(vols[1]["hazards"])
        self.assertEqual((vols[0]["lon"], vols[0]["lat"]), (175.64173, -39.13332))


if __name__ == "__main__":
    unittest.main()
