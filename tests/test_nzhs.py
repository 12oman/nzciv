"""sources.nzhs (nzhs_regional): row filtering, Suppress → None, low-quality flags, region codes, guide parsing.

Tiny inline samples only; no network.
"""

import csv
import io
import unittest

from pipeline.sources import nzhs as h

HEAD = ('"Topic","Indicator","Year from","Year to","Geography type","Geography value","Demographic type",'
        '"Demographic value","Age standardised","Value type","Value","Low","High","Quality flag"')


def row(ind, geo_type, geo, value, low, high, flag="None", dem="All", frm="2022/23", to="2024/25", std="TRUE"):
    return (f'"Mental health","{ind}","{frm}","{to}","{geo_type}","{geo}","{dem}","{dem}","{std}","Proportion",'
            f'"{value}","{low}","{high}","{flag}"')


SAMPLE = [
    row("k10high", "Regional council", "Manawatū-Wanganui Region", 0.183, 0.158, 0.21),
    row("k10high", "Regional council", "Nelson Region", 0.15, 0.10, 0.20, flag="Low Quality Flag"),
    row("k10high", "Regional council", "West Coast Region", "", "", "", flag="Suppress"),
    row("k10high", "All", "All", 0.147, 0.139, 0.155),
    row("k10high", "IMPB", "Some board", 0.2, 0.1, 0.3),                       # never kept
    row("k10high", "DHB", "Capital and Coast", 0.2, 0.1, 0.3),                 # not kept
    row("k10high", "Regional council", "Otago Region", 0.2, 0.1, 0.3, dem="Gender"),  # breakdowns not kept
    row("k10high", "Regional council", "Otago Region", 0.12, 0.1, 0.14, frm="2011/12", to="2013/14"),
    row("loneliness_none_little", "Regional council", "Otago Region", 0.5, 0.4, 0.6),  # not a kept indicator
]


def parse(lines, inds=("k10high",)):
    return h.parse_rows(csv.DictReader(io.StringIO("\n".join([HEAD] + lines) + "\n")), set(inds))


class HelpersTest(unittest.TestCase):
    def test_region_code(self):
        self.assertEqual(h.region_code("Manawatū-Wanganui Region"), "08")
        self.assertEqual(h.region_code("Manawatu-Whanganui Region"), "08")
        self.assertEqual(h.region_code("Hawke's Bay Region"), "06")
        self.assertIsNone(h.region_code("Chatham Islands"))
        self.assertEqual(len(set(h.REGION_CODES.values())), 16)

    def test_num(self):
        self.assertEqual(h.num("0.183"), 0.183)
        for s in ("", "NA", "Suppress", "-999", ".."):
            self.assertIsNone(h.num(s))
        with self.assertRaises(ValueError):
            h.num("high")

    def test_period_key(self):
        ps = ["2022/23-2024/25", "2011/12-2013/14", "2015/16-2017/18"]
        self.assertEqual(sorted(ps, key=h.period_key)[0], "2011/12-2013/14")


class ParseRowsTest(unittest.TestCase):
    def test_parse(self):
        p = parse(SAMPLE)
        areas = p["areas"]
        self.assertEqual(set(areas), {"08", "17", "12", "NZ", "14"})
        self.assertEqual(areas["08"]["values"]["k10high"]["2022/23-2024/25"], [0.183, 0.158, 0.21])
        self.assertEqual(areas["NZ"]["name"], "New Zealand")
        # Suppress → nulls, flagged; never 0
        self.assertEqual(areas["12"]["values"]["k10high"]["2022/23-2024/25"], [None, None, None])
        self.assertEqual(areas["12"]["flags"], {"k10high/2022/23-2024/25": "Suppress"})
        # Low quality kept with its value
        self.assertEqual(areas["17"]["values"]["k10high"]["2022/23-2024/25"], [0.15, 0.1, 0.2])
        self.assertEqual(areas["17"]["flags"], {"k10high/2022/23-2024/25": "Low Quality Flag"})
        # Otago: only the All-demographic rows of the kept indicator, every period
        self.assertEqual(areas["14"]["values"], {"k10high": {"2011/12-2013/14": [0.12, 0.1, 0.14]}})
        self.assertEqual(p["periods"], {"2022/23-2024/25", "2011/12-2013/14"})
        self.assertEqual(p["counts"], {"kept": 5, "suppressed": 1, "low_quality": 1})
        self.assertEqual(p["unknown_geo"], set())

    def test_unknown_region_reported(self):
        p = parse([row("k10high", "Regional council", "Atlantis Region", 0.1, 0.0, 0.2)])
        self.assertEqual(p["unknown_geo"], {"Atlantis Region"})

    def test_not_age_standardised_skipped(self):
        p = parse([row("k10high", "All", "All", 0.1, 0.0, 0.2, std="FALSE")])
        self.assertEqual(p["areas"], {})


class GuideTest(unittest.TestCase):
    def test_guide(self):
        rows = [{"A": "Population", "B": "Topic", "C": "Indicator name", "D": "Description", "E": "Years available"},
                {"A": "Adults", "B": "Mental health", "C": "k10high",
                 "D": "Experienced high or very high levels of psychological distress", "E": "2011/12 - Present"},
                {"A": "Children", "B": "Sleep", "C": "kid_sufficient_sleep", "D": "x", "E": "y"}]
        g = h.guide_descriptions(rows)
        self.assertEqual(set(g), {"k10high"})
        self.assertEqual(g["k10high"]["topic"], "Mental health")


if __name__ == "__main__":
    unittest.main()
