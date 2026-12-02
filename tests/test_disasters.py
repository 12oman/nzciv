"""disasters.json: the NEMA and ICNZ source parsers, NEMA area mapping, and the disasters builder's helpers and check.

Tiny inline samples only; no network. (Replaces the US FEMA/NOAA tests of tests/test_county_lenses.py.)
"""

import gzip
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import disasters as D
from pipeline.build import lenses as L
from pipeline.sources import icnz, nema

NEMA_HTML = """<html><body><p>intro</p><table><thead><tr><th style="w">Year</th><th>Region</th><th>Hazard Type</th>
<th>Locality</th><th>Start Date</th><th>End Date</th><th>Declared Days</th><th>Comment</th></tr></thead><tbody>
<tr><td><p>2023</p></td><td>National</td><td>Severe Weather</td>
<td>Northland, Auckland, Waikato,&nbsp;Tairāwhiti and Hawke's Bay Regions and Tararua District</td>
<td>14/02/23</td><td>14/03/23</td><td>28</td><td>State of National Emergency</td></tr>
<tr><td>2014</td><td>Nil</td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td><td>no SOE&#39;s declared</td></tr>
<tr><td>2017</td><td>Otago</td><td>Flooding</td><td>Waitaki, Clutha and Dunedin City</td><td>21/07/2017</td>
<td>24/07/2017</td><td>4</td><td>Group declaration</td></tr>
<tr><td>2004</td><td>Marlborough</td><td>Flooding</td><td>Picton Ward</td><td>17/02/2004</td><td>-</td><td>-</td>
<td></td></tr>
</tbody></table></body></html>"""

TAS = [("001", "Far North District"), ("013", "Waikato District"), ("021", "Taupo District"),
       ("041", "Tararua District"), ("043", "Kapiti Coast District"), ("047", "Wellington City"),
       ("053", "Marlborough District"),
       ("060", "Christchurch City"), ("062", "Selwyn District"), ("068", "Waitaki District"),
       ("070", "Queenstown-Lakes District"), ("071", "Dunedin City"), ("072", "Clutha District"),
       ("076", "Auckland")]
TA_REGION = {"001": "01", "013": "03", "021": "03", "041": "08", "043": "09", "047": "09", "053": "18", "060": "13",
             "062": "13", "068": "13", "070": "14", "071": "14", "072": "14", "076": "02"}
ALL = ["01", "02", "03", "04", "05", "06", "07", "08", "09", "12", "13", "14", "15", "16", "17", "18", "99"]


class NemaParseTest(unittest.TestCase):
    def test_rows_dates_and_nil_years(self):
        rows, nil = nema.parse_page(NEMA_HTML)
        self.assertEqual(nil, [2014])
        self.assertEqual(len(rows), 3)
        gab = rows[0]
        self.assertEqual((gab["start"], gab["end"], gab["days"]), ("2023-02-14", "2023-03-14", 28))  # d/m/yy
        self.assertEqual(gab["type"], "severe_weather")
        self.assertNotIn("\xa0", gab["locality"])
        pic = rows[2]
        self.assertIsNone(pic["end"])  # '-' is None, never 0
        self.assertIsNone(pic["days"])
        self.assertIsNone(pic["comment"])

    def test_gzip_body_and_bad_page(self):
        self.assertTrue(nema.looks_like_list(nema.decode(gzip.compress(NEMA_HTML.encode()))))
        self.assertFalse(nema.looks_like_list("<html>Attention Required! | Cloudflare</html>"))
        with self.assertRaises(ValueError):
            nema.parse_page("<table><tr><th>Year</th></tr></table>")

    def test_dates(self):
        self.assertEqual(nema.parse_date("4/10/2003"), "2003-10-04")
        self.assertEqual(nema.parse_date("23/08/22"), "2022-08-23")
        self.assertIsNone(nema.parse_date("31/02/2020"))
        self.assertIsNone(nema.parse_date("-"))


class NemaAreaTest(unittest.TestCase):
    def area(self, region, locality):
        return nema.map_area(region, locality, TAS, TA_REGION, ALL)

    def test_national_lists_regions_and_a_district(self):
        a = self.area("National", "Northland, Auckland, Waikato, Tairāwhiti and Hawke's Bay Regions and Tararua "
                                  "District")
        self.assertTrue(a["national"])
        self.assertEqual(a["whole_regions"], ["01", "02", "03", "05", "06"])
        self.assertIn("041", a["tas"])
        self.assertNotIn("013", a["tas"])  # "Waikato" is the region here, not Waikato District

    def test_nationwide(self):
        a = self.area("National", "National")
        self.assertEqual(a["whole_regions"], ALL)
        self.assertTrue(a["national"])

    def test_national_in_one_region_has_no_extent(self):
        a = self.area("Canterbury", "National")
        self.assertEqual((a["regions"], a["whole_regions"], a["national"]), (["13"], [], True))

    def test_named_tas_stems_and_aliases(self):
        self.assertEqual(self.area("Otago", "Waitaki, Clutha and Dunedin City")["tas"], ["068", "071", "072"])
        self.assertEqual(self.area("Canterbury", "Christchurch & Selwyn")["tas"], ["060", "062"])
        self.assertEqual(self.area("Otago", "Queenstown")["tas"], ["070"])
        self.assertEqual(self.area("Waikato", "Waikato District")["tas"], ["013"])
        self.assertEqual(self.area("Wellington", "Wellington City Southern and Eastern wards")["tas"], ["047"])
        self.assertEqual(self.area("Wellington", "District")["tas"], [])  # 'District' alone: region only

    def test_district_as_group_and_whole_region(self):
        a = self.area("Kaikoura", "District")
        self.assertEqual(a["regions"], [])  # Kaikōura is not in TAS here; nothing invented
        a = self.area("Dunedin", "Dunedin City")
        self.assertEqual((a["regions"], a["tas"]), (["14"], ["071"]))
        a = self.area("Canterbury", "Region")
        self.assertEqual((a["regions"], a["whole_regions"], a["tas"]), (["13"], ["13"], []))
        a = self.area("Nelson-Tasman", "Nelson Tasman Emergency Management Group Area")
        self.assertEqual(sorted(a["whole_regions"]), ["16", "17"])

    def test_single_ta_region_names_its_ta(self):
        self.assertEqual(self.area("Marlborough", "Picton Ward")["tas"], ["053"])
        self.assertEqual(self.area("Auckland", "Region")["tas"], ["076"])


ICNZ_HTML = """<table id="other"><tr><td>x</td></tr></table>
<table id="table_1"><thead><tr><th>Year</th><th>Date</th><th>Event</th><th>Categories</th><th>Cost ($m)</th>
<th>Inflation Adjusted CPI ($m)</th><th>More info</th></tr></thead><tbody>
<tr><td>2.023</td><td>2024 Jan 1</td><td>Annual total</td><td>Extreme weather</td><td>3875.5</td><td>4164.4</td>
<td>i</td></tr>
<tr><td>2.023</td><td>2023 Feb 11 -17</td><td>Cyclone Gabrielle to 1 Mar 2024</td><td>Storm</td><td>1835.2</td>
<td>1970.2</td><td>i<table class="table"><tr><td>CLAIMS</td><td>$1</td></tr></table></td></tr>
<tr><td>2.024</td><td>2024 25-27 June</td><td>North Island East Coast</td><td>Storm</td><td>29.7</td><td>30.3</td>
<td></td></tr>
<tr><td>2.018</td><td>2018 Aug 20</td><td>New Plymouth-WhakatÄ_x0081_ne tornadoes</td><td></td><td>2.9</td><td>3.7</td>
<td></td></tr>
<tr><td>0</td><td>0</td><td></td><td></td><td>0.0</td><td>0.0</td><td></td></tr>
</tbody><tfoot><tr><th>Year</th><th></th><th></th><th></th><th></th><th></th><th></th></tr></tfoot></table>"""


class IcnzTest(unittest.TestCase):
    def test_parse_events_totals_and_fillers(self):
        events, totals = icnz.parse_page(ICNZ_HTML)
        self.assertEqual([t["year"] for t in totals], [2023])
        self.assertEqual(len(events), 3)
        gab = events[0]
        self.assertEqual((gab["year"], gab["date"], gab["cost_m"], gab["cost_cpi_m"]),
                         (2023, "2023-02-11", 1835.2, 1970.2))
        self.assertEqual(events[1]["date"], "2024-06-25")
        self.assertEqual(events[2]["name"], "New Plymouth-Whakatāne tornadoes")
        self.assertIsNone(events[2]["categories"])

    def test_helpers(self):
        self.assertEqual(icnz.parse_year("2.026"), 2026)
        self.assertIsNone(icnz.parse_year("0"))
        self.assertEqual(icnz.parse_when("2025 Apr 29 - May 1"), "2025-04-29")
        self.assertEqual(icnz.parse_when("2023 9-10 May"), "2023-05-09")
        self.assertIsNone(icnz.parse_when("sometime"))
        self.assertEqual(icnz.to_nzd(1835.2), 1_835_200_000)
        self.assertIsNone(icnz.parse_money_m(""))
        with self.assertRaises(ValueError):
            icnz.parse_page("<table><tr><th>Year</th></tr></table>")


COLS = ["id", "time", "lon", "lat", "depth_km", "magnitude", "mag_type", "type", "name"]
GEONET = {"columns": COLS, "m5": {"min_magnitude": 5.0, "start": "2000-01-01", "rows": [
    ["a", "2016-11-13T11:02:56", 173.0, -42.7, 15.1, 7.8, "Mw", "earthquake", "Culverden"],
    ["b", "2009-07-15T09:22:29", 166.6, -45.8, 12.0, 7.8, "Mw", "earthquake", "Tuatapere"],
    ["c", "2011-02-21T23:51:42", 172.7, -43.6, 5.4, 6.2, "Mw", "earthquake", "Christchurch"],
    ["c", "2011-02-21T23:51:42", 172.7, -43.6, 5.4, 6.2, "Mw", "earthquake", "Christchurch"],
    ["d", "2018-09-18T08:13:28", -178.9, -35.0, 120.0, 5.3, "M", "outside of network interest", "far"],
    ["e", "1999-12-31T23:59:59", 174.0, -41.0, 10.0, 5.1, "ML", "earthquake", "too early"],
]}}


class QuakeHelpersTest(unittest.TestCase):
    def test_same_rule_as_the_lens(self):
        rows = D.quake_rows(GEONET)
        self.assertEqual([r["id"] for r in rows], ["a", "b", "c"])
        self.assertEqual([(r["lon"], r["lat"], r["magnitude"]) for r in rows], L.quake_events(GEONET))

    def test_by_year_and_largest(self):
        rows = D.quake_rows(GEONET)
        years = D.by_year(rows, 2009, 2016)
        self.assertEqual(len(years), 8)
        self.assertEqual(sum(y["count"] for y in years), 3)
        self.assertEqual(years[1], {"year": 2010, "count": 0})  # a real zero inside the window
        self.assertEqual([r["id"] for r in D.largest(rows, 2)], ["b", "a"])  # ties: earlier first

    def test_locate_matches_the_helper(self):
        box = [[[172.0, -44.0], [174.0, -44.0], [174.0, -42.0], [172.0, -42.0], [172.0, -44.0]]]
        events = L.quake_events(GEONET)
        self.assertEqual(L.quakes_per_ta([box], events), [2])
        shapes = D._shapes([box])
        self.assertEqual(sum(1 for lon, lat, _ in events if D.locate(shapes, lon, lat) == 0), 2)

    def test_titles(self):
        self.assertEqual(D.hazard_name("Severe Weather"), "Severe weather")
        self.assertEqual(D._place("Canterbury", "Region"), "Canterbury region")
        self.assertEqual(D._place("Tairāwhiti Region", "Region"), "Tairāwhiti Region")
        self.assertEqual(D._place("Buller", "District"), "Buller (district)")
        self.assertEqual(D._place("National", "National"), "national")


class CheckTest(unittest.TestCase):
    def doc(self):
        return {
            "version": 1, "vintage": {}, "sources": [],
            "quakes": {"window": ["2000-01-01", "2026-12-02"], "rule": "r", "count": 3, "offshore": 1,
                       "by_year": [{"year": 2000, "count": 3}], "largest": [{"magnitude": 7.0}, {"magnitude": 6.0}],
                       "regions": {"CAN": {"count": 2, "max_magnitude": 7.0, "last_date": "2016-11-13"}},
                       "tas": {"columns": ["code", "count", "last_date"], "rows": [["060", 2, "2016-11-13"]]}},
            "volcanoes": [{"id": "ruapehu", "name": "Ruapehu", "level": 1, "cell": 1}], "volcano_rule": "v",
            "events": None, "emergencies": None,
        }

    def run_check(self, doc, world=None):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "disasters.json").write_text(json.dumps(doc))
            if world:
                (Path(tmp) / "world.json").write_text(json.dumps(world))
            return D.check(tmp)

    def test_missing_file_is_a_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual({lv for lv, _ in D.check(tmp)}, {"NOTE"})

    def test_valid_passes_and_broken_fails(self):
        world = {"regions": [{"abbr": "CAN"}], "tas": [{"code": "060"}], "owner": [-1, 0]}
        self.assertNotIn("FAIL", {lv for lv, _ in self.run_check(self.doc(), world)})
        bad = self.doc()
        bad["quakes"]["offshore"] = 0
        self.assertIn("FAIL", {lv for lv, _ in self.run_check(bad, world)})
        bad = self.doc()
        bad["volcanoes"][0]["cell"] = 0  # a water cell
        self.assertIn("FAIL", {lv for lv, _ in self.run_check(bad, world)})
        bad = self.doc()
        bad["events"] = {"attribution": "", "url": "https://example.org/", "national": {}, "list": []}
        self.assertIn("FAIL", {lv for lv, _ in self.run_check(bad, world)})


if __name__ == "__main__":
    unittest.main()
