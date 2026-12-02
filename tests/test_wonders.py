"""Wonders (PORT_PLAN §5.15): the four NZ sources' parsers on tiny inline samples (no network), the selection rules
(13 parks ranked by area, top-5 Great Walks by bednights, all 8 universities, the curated Heritage NZ list that never
holds wāhi tapu, marae, pā or urupā), the geometry helpers and wonders.json's check()."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import wonders as W
from pipeline.sources import doc_conservation as DC
from pipeline.sources import doc_great_walks as GW
from pipeline.sources import universities as UN
from pipeline.sources import wikidata_hnzpt as HZ

from test_check import dataset


def square(x0, y0, d):
    return [(x0, y0), (x0 + d, y0), (x0 + d, y0 + d), (x0, y0 + d)]


# --- sources ---------------------------------------------------------------------------------------------------


class DocConservationTest(unittest.TestCase):
    def feature(self, nid, name, section="S4_NATIONAL_PARK", ha=1000.0):
        ring = [[172.0, -41.0], [172.1, -41.0], [172.1, -40.9], [172.0, -40.9], [172.0, -41.0]]
        return {"properties": {"NaPALIS_ID": nid, "Name": name, "Section": section, "Recorded_Area": ha,
                               "Legislation": "NATIONAL_PARK_ACT", "Start_Date": -568126800000},
                "geometry": {"type": "Polygon", "coordinates": [ring]}}

    def test_only_s4_parks_and_null_area(self):
        parks, dropped = DC.parks_from_features([
            self.feature(2, "Fiordland National Park", ha=None),
            self.feature(1, "Abel Tasman National Park", ha=23710.2),
            self.feature(3, "Land held for National Park Purposes", section="S9_2_LAND_HELD_FOR_NATIONAL_PARK_PURPOSES"),
            self.feature(4, " ", ha=-999),
        ])
        self.assertEqual([p["napalis_id"] for p in parks], [1, 2])
        self.assertEqual(parks[0]["area_km2"], 237.1)
        self.assertIsNone(parks[1]["area_km2"])  # blank Recorded_Area → null, never 0
        self.assertIsNone(parks[1]["recorded_area_ha"])
        self.assertEqual(len(dropped), 2)
        self.assertEqual(len(parks[0]["rings"]), 1)

    def test_short_names(self):
        self.assertEqual(DC.short_name("Aoraki/Mount Cook National Park"), "Aoraki / Mount Cook")
        self.assertEqual(DC.short_name("Westland National Park/Tai Poutini National Park"), "Westland Tai Poutini")
        self.assertEqual(DC.short_name("Te Papa-Kura-o-Taranaki (formerly Egmont National Park)"),
                         "Te Papa-Kura-o-Taranaki")
        self.assertEqual(DC.short_name("Arthur's Pass National Park"), "Arthur's Pass")

    def test_sentinels(self):
        for v in ("", "NULL", "-999", "..", None, -997):
            self.assertIsNone(DC.clean(v))
        self.assertEqual(DC.epoch_ms_year(0), 1970)
        self.assertIsNone(DC.epoch_ms_year(None))


def walk_table(caption, nights, season="2023/24", bookings="1,000"):
    return (f"<table><caption>{caption}</caption><tbody><tr><th>Total</th><th>2022/23</th><th>{season}</th>"
            f"<th>% change on previous year</th></tr>"
            f"<tr><th>Bookings</th><td>-</td><td>{bookings}</td><td>5%</td></tr>"
            f"<tr><th>Revenue (excl GST)</th><td>$1,000</td><td>$2,000</td><td>5%</td></tr>"
            f"<tr><th>Bednights NZ</th><td>10</td><td>{nights - 1}</td><td>1%</td></tr>"
            f"<tr><th>Bednights Int</th><td>-</td><td>1</td><td>1%</td></tr>"
            f"<tr><th>Total bednights</th><td>10</td><td>{nights:,}</td><td>1%</td></tr></tbody></table>")


class GreatWalksSourceTest(unittest.TestCase):
    def page(self):
        rows = [walk_table(GW.TOTAL_CAPTION, 999_999)]
        rows += [walk_table(cap, 1000 * (k + 1)) for k, cap in enumerate(GW.WALKS)]
        return "<html><body><p>Great Walks</p>" + "".join(rows) + "</body></html>"

    def test_parse_tables(self):
        t = GW.parse_tables(self.page())
        abel = t["Abel Tasman Track Great Walk"]
        self.assertEqual(abel["seasons"], ["2022/23", "2023/24"])  # the % change column is not a season
        self.assertEqual(abel["values"]["bednights"], {"2022/23": 10, "2023/24": 1000})
        self.assertIsNone(abel["values"]["bookings"]["2022/23"])  # "-" → null
        self.assertEqual(abel["values"]["revenue_nzd"]["2023/24"], 2000)

    def test_walks_and_names(self):
        walks, total, latest = GW.walks_from_tables(GW.parse_tables(self.page()))
        self.assertEqual(latest, "2023/24")
        self.assertEqual(len(walks), 10)
        self.assertEqual(total["bednights"]["2023/24"], 999_999)
        names = {w["slug"]: w["name"] for w in walks}
        self.assertEqual(names["tongariro-northern-circuit"], "Tongariro Northern Circuit")
        self.assertEqual(names["whanganui-journey"], "Whanganui Journey")

    def test_missing_walk_table_fails(self):
        page = self.page().replace("Kepler Track Great Walk", "Something else")
        with self.assertRaises(RuntimeError):
            GW.walks_from_tables(GW.parse_tables(page))

    def test_anchors(self):
        def pt(props, lon=170.0, lat=-45.0):
            return {"properties": props, "geometry": {"type": "Point", "coordinates": [lon, lat]}}

        walks = [pt({"name": f}) for _, _, layer, f in GW.WALKS.values() if layer == "walk"]
        huts = [pt({"TechObjectName": f}) for _, _, layer, f in GW.WALKS.values() if layer == "hut"]
        journey = [pt({"NAME": "Whanganui Journey"}, 175.02, -39.1)]
        a = GW.anchors_from(walks, huts, journey)
        self.assertEqual(len(a), 10)
        self.assertEqual(a["milford-track"]["feature"], "Mintaro Hut (2021)")
        self.assertEqual(a["whanganui-journey"]["lon"], 175.02)
        with self.assertRaises(RuntimeError):
            GW.anchors_from(walks, [], journey)


class UniversitiesSourceTest(unittest.TestCase):
    def test_enrolments_carry_merged_cells_down(self):
        rows = [{"B": "Domestic and international ..."},
                {"B": "Subsector", "C": "Provider", "D": "Year", "G": "Total"},
                {"B": "Universities", "C": "University of Auckland", "D": "2024", "G": "47015"},
                {"B": "", "C": "", "D": "2025", "G": "49255"},
                {"B": "Universities", "C": "Lincoln University", "D": "2025", "G": ".."},
                {"B": "", "C": "Total", "D": "2025", "G": "188710"},
                {"B": "Polytechnics", "C": "Some Polytechnic", "D": "2025", "G": "100"}]
        t = UN.enrolments(rows)
        self.assertEqual(t["University of Auckland"], {"2024": 47015, "2025": 49255})
        self.assertIsNone(t["Lincoln University"]["2025"])  # sentinel → null
        self.assertNotIn("Total", t)
        self.assertNotIn("Some Polytechnic", t)

    def test_coordinate_prefers_preferred_rank(self):
        def claim(rank, lat, lon):
            return {"rank": rank, "mainsnak": {"datavalue": {"value": {"latitude": lat, "longitude": lon}}}}

        e = {"claims": {"P625": [claim("normal", -36.0, 174.0), claim("preferred", -40.3848, 175.6166),
                                 claim("deprecated", 0, 0)]}}
        self.assertEqual(UN.coordinate(e), (175.6166, -40.3848))
        self.assertIsNone(UN.coordinate({"claims": {}}))

    def test_eight_universities(self):
        self.assertEqual(len(UN.UNIVERSITIES), 8)
        self.assertEqual(len({u[0] for u in UN.UNIVERSITIES}), 8)


def flight_page(listno, name, entry_type="Historic Place Category 1", status="Listed", lat=-41.27, lon=174.77,
                text="A building."):
    rec = (f'"listEntry":{{"listNumber":{listno},"name":{json.dumps(name)},"address":"x",'
           f'"location":{{"latitude":{lat},"longitude":{lon}}},"images":[]}},"listEntryStatus":"{status}",'
           f'"webPageStatus":"Summary","listEntryType":"{entry_type}","summary":{json.dumps(text, ensure_ascii=False)}')
    return f"<script>self.__next_f.push([1,{json.dumps(rec)}])</script>"


class HeritageSourceTest(unittest.TestCase):
    def test_extract_excludes_maori_sites(self):
        rows = [
            {"item": "http://www.wikidata.org/entity/Q1", "itemLabel": "Parliament House", "listnos": "223",
             "point": "Point(174.7764 -41.2778)", "classes": "built structure"},
            {"item": "http://www.wikidata.org/entity/Q2", "itemLabel": "Te Koru Pa", "listnos": "1", "point": "",
             "classes": ""},
            {"item": "http://www.wikidata.org/entity/Q3", "itemLabel": "Kauhanganui", "listnos": "2", "point": "",
             "classes": "marae"},
            {"item": "http://www.wikidata.org/entity/Q4", "itemLabel": "Old cemetery", "listnos": "3", "point": "",
             "classes": "urupā|cemetery"},
            {"item": "http://www.wikidata.org/entity/Q5", "itemLabel": "Waitangi Treaty Grounds", "listnos": "6|10001",
             "point": "Point(174.08176 -35.265872)", "classes": "historic site"},
            {"item": "http://www.wikidata.org/entity/Q6", "itemLabel": "Hall", "listnos": "", "point": "",
             "classes": "hall"},
        ]
        places, counts = HZ.parse_extract(rows)
        self.assertEqual([p["qid"] for p in places], ["Q5", "Q1", "Q6"])
        self.assertEqual(counts["excluded"], 3)
        self.assertEqual(counts["no_listno"], 1)
        self.assertEqual(places[0]["listnos"], [6, 10001])
        self.assertEqual((places[0]["lon"], places[0]["lat"]), (174.08176, -35.26587))
        from pipeline import check
        self.assertFalse(check.forbidden_hits({"places": places}))

    def test_query_filters_on_the_server(self):
        q = HZ.QUERY
        self.assertIn(f"wd:{HZ.CATEGORY_1}", q)
        self.assertIn("pq:P582", q)  # ended designations are left out
        self.assertEqual(q.count("FILTER NOT EXISTS"), 3)
        for word in ("marae", "urup", "w[āa]hi", "^p[āa]$", "burial"):
            self.assertIn(word, q)
        self.assertIn("nzciv-pipeline/0.1", HZ.HEADERS["User-Agent"])

    def test_list_entry_and_verify(self):
        e = HZ.list_entry(flight_page(223, "Parliament House"))
        self.assertEqual(e, {"listno": 223, "name": "Parliament House", "entry_type": "Historic Place Category 1",
                             "status": "Listed", "lat": -41.27, "lon": 174.77, "sensitive": None})
        self.assertIsNone(HZ.list_entry("<html>Redirecting...</html>"))
        curated = [(223, "Parliament", "government"), (10001, "Landmark", "x"), (5, "Gone", "x"), (7, "Not in", "x")]
        entries = {223: e, 10001: HZ.list_entry(flight_page(10001, "L", entry_type="National Historic Landmark")),
                   5: HZ.list_entry(flight_page(5, "S", status="Removed")), 7: HZ.list_entry(flight_page(7, "N"))}
        ok, problems = HZ.verify(curated, entries, {223, 10001, 5})
        self.assertEqual([r["listno"] for r in ok], [223])
        self.assertEqual(ok[0]["url"], "https://www.heritage.org.nz/list/223")
        self.assertEqual(len(problems), 3)
        self.assertTrue(any("entry type" in p for p in problems))
        self.assertTrue(any("status" in p for p in problems))
        self.assertTrue(any("Wikidata" in p for p in problems))

    def test_entry_mentioning_wahi_tapu_is_rejected(self):
        # Waitangi Treaty Grounds (List 6): "It contains a recognised wāhi tapu ... recognised as a wāhi tūpuna".
        e = HZ.list_entry(flight_page(6, "Waitangi Treaty Grounds", text="It contains a recognised wāhi tapu, X."))
        self.assertEqual(e["sensitive"].lower(), "wāhi tapu")
        ok, problems = HZ.verify([(6, "Treaty Grounds", "x")], {6: e}, {6})
        self.assertEqual(ok, [])
        self.assertIn("never shown", problems[0])
        e2 = HZ.list_entry(flight_page(7, "Y", text="recognised as a wahi tupuna"))
        self.assertIsNotNone(e2["sensitive"])
        self.assertNotIn(6, [n for n, _, _ in HZ.CURATED])

    def test_curated_list_is_small_and_clean(self):
        self.assertLessEqual(len(HZ.CURATED), 12)
        self.assertEqual(len({n for n, _, _ in HZ.CURATED}), len(HZ.CURATED))
        for _, short, _ in HZ.CURATED:
            self.assertIsNone(W.FORBIDDEN.search(short), short)


# --- builder ---------------------------------------------------------------------------------------------------


class GeometryTest(unittest.TestCase):
    def test_pole_of_a_square_is_its_centre(self):
        x, y, d = W.pole_of_inaccessibility([square(0, 0, 10)], precision=0.01)
        self.assertAlmostEqual(x, 5, delta=0.1)
        self.assertAlmostEqual(y, 5, delta=0.1)
        self.assertAlmostEqual(d, 5, delta=0.1)

    def test_pole_avoids_a_hole_and_picks_the_bigger_island(self):
        rings = [square(0, 0, 10), square(3, 3, 4), square(100, 0, 2)]  # a square with a hole, plus an islet
        x, y, d = W.pole_of_inaccessibility(rings, precision=0.01)
        self.assertLess(x, 20)
        self.assertFalse(3 < x < 7 and 3 < y < 7)
        self.assertGreater(d, 1.0)

    def test_area_with_hole(self):
        outer = square(0, 0, 10)                 # counter-clockwise
        hole = list(reversed(square(3, 3, 2)))   # clockwise
        self.assertAlmostEqual(W.rings_area_km2([outer, hole]), 96.0)


class FakeLoc:
    """Locator stand-in: identity projection, every point on land cell 7 in TA 001 / NTL."""

    def __init__(self, ta="001"):
        self.ta = ta

    def proj(self, lon, lat):
        return lon, lat

    def place_xy(self, x, y):
        return {"x": round(x, 1), "y": round(y, 1), "cell": 7, "ta": self.ta, "fua": None, "region": "NTL"}

    def place(self, lon, lat):
        return self.place_xy(lon, lat)

    def covered_cells(self, shape):
        return [7, 8]


def park(nid, name, area, d=10.0):
    ring = [[0.0, 0.0], [d, 0.0], [d, d], [0.0, d], [0.0, 0.0]]
    return {"napalis_id": nid, "name": name, "short": DC.short_name(name), "area_km2": area, "rings": [ring]}


class RuleTest(unittest.TestCase):
    def thirteen(self):
        ps = [park(1000 + k, f"Park {k} National Park", 100.0 + k) for k in range(12)]
        ps.append(park(2801633, "Fiordland National Park", None, d=200.0))  # no recorded area: measured, ≈
        ps.append(park(2793719, "Tongariro National Park", 786.2))
        return ps[1:]

    def test_parks_ranked_by_area_with_measured_fiordland_and_unesco(self):
        out, _ = W.parks(FakeLoc(), {"parks": self.thirteen()})
        self.assertEqual(len(out), 13)
        self.assertEqual(out[0]["short"], "Fiordland")
        self.assertEqual(out[0]["metrics"], {"area_km2": 40000.0, "area_estimated": True})
        self.assertEqual(out[0]["unesco"], "Te Wāhipounamu – South West New Zealand")
        self.assertEqual(out[1]["unesco"], "Tongariro National Park")
        self.assertEqual([w["rank"] for w in out], list(range(1, 14)))
        self.assertTrue(all(w["id"].startswith("doc-") and w["rule"] == "national_park" for w in out))
        self.assertEqual(out[0]["cells"], [7, 8])

    def test_parks_need_all_thirteen_and_matching_unesco_names(self):
        with self.assertRaises(RuntimeError):
            W.parks(FakeLoc(), {"parks": self.thirteen()[:12]})
        bad = self.thirteen()
        bad[-1] = park(2793719, "Not Tongariro National Park", 1.0)
        with self.assertRaises(RuntimeError):
            W.parks(FakeLoc(), {"parks": bad})

    def test_top_five_great_walks_by_bednights(self):
        def walk(slug, nights):
            return {"slug": slug, "name": slug.title() + " Track", "bednights": {"2023/24": nights},
                    "bednights_nz": {"2023/24": None}, "bednights_intl": {"2023/24": 1}, "bookings": {"2023/24": 5}}

        walks = [walk("a", 10), walk("b", 50), walk("c", None), walk("d", 30), walk("e", 30), walk("f", 40),
                 walk("g", 20), walk("h", 5)]
        gw = {"latest_season": "2023/24", "walks": walks}
        anchors = {w["slug"]: {"lon": 1.0, "lat": 2.0, "layer": "DOC Huts", "feature": "Hut"} for w in walks}
        out = W.great_walks(FakeLoc(), gw, anchors)
        self.assertEqual([w["id"] for w in out], ["gw-b", "gw-f", "gw-d", "gw-e", "gw-g"])  # ties by name
        self.assertEqual(out[0]["metrics"]["season"], "2023/24")
        self.assertIsNone(out[0]["metrics"]["bednights_nz"])
        self.assertEqual(out[0]["kind"], "recreation")

    def test_all_eight_universities_by_enrolment_nulls_last(self):
        unis = [{"slug": s, "name": n, "short": s, "qid": "Q1", "lon": 1.0, "lat": 2.0, "enrolment": e,
                 "enrolment_year": 2025 if e else None}
                for s, n, e in [("a", "A Uni", 10), ("b", "B Uni", None), ("c", "C Uni", 30), ("d", "D Uni", 20),
                                ("e", "E Uni", 5), ("f", "F Uni", 6), ("g", "G Uni", 7), ("h", "H Uni", None)]]
        out = W.universities(FakeLoc(), {"universities": unis})
        self.assertEqual([w["id"] for w in out], ["uni-c", "uni-d", "uni-a", "uni-g", "uni-f", "uni-e", "uni-b",
                                                 "uni-h"])
        self.assertEqual(out[-1]["metrics"], {"enrolment": None, "enrolment_year": None})
        with self.assertRaises(RuntimeError):
            W.universities(FakeLoc(), {"universities": unis[:7]})

    def curated(self, *names):
        return {"curated": [{"listno": k + 1, "short": n, "theme": "t", "listed_as": n, "lon": 1.0, "lat": 2.0,
                             "url": f"https://www.heritage.org.nz/list/{k + 1}"} for k, n in enumerate(names)]}

    def test_heritage_is_curated_alphabetical(self):
        out = W.heritage(FakeLoc(), self.curated("Parliament House", "Larnach Castle"))
        self.assertEqual([w["name"] for w in out], ["Larnach Castle", "Parliament House"])
        self.assertEqual([w["rank"] for w in out], [1, 2])
        self.assertTrue(all(w["curated"] and w["id"].startswith("hnz-") for w in out))
        self.assertEqual(out[1]["metrics"], {"listno": 1, "category": 1, "theme": "t"})

    def test_heritage_never_shows_maori_sites_or_crowds_a_ta(self):
        for name in ("Te Koru Pā", "Some Marae", "Old urupā", "Wāhi Tapu Area"):
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                W.heritage(FakeLoc(), self.curated(name))
        with self.assertRaises(RuntimeError):
            W.heritage(FakeLoc(), self.curated("A", "B", "C"))  # three in one TA

    def test_rules_publish_the_selection(self):
        rules = W.rules("2023/24", 2025, 12, 1084)
        self.assertEqual([r["id"] for r in rules], W.RULE_ORDER)
        text = {r["id"]: r["text"] for r in rules}
        self.assertIn("13 national parks", text["national_park"])
        self.assertIn("bednights are not walkers", text["great_walk"])
        self.assertIn("2025", text["university"])
        self.assertIn("Wāhi tapu", text["heritage"])
        self.assertTrue(rules[3]["curated"])
        self.assertIn("listed by name", W.rules("2023/24", None, 12, 1084)[2]["text"])


# --- check() ---------------------------------------------------------------------------------------------------


def good_doc():
    rules = W.rules("2023/24", 2025, 1, 1084)
    base = {"x": 1.0, "y": 1.0, "cell": 0, "cells": None, "ta": "001", "fua": "1004", "region": "NTL",
            "unesco": None, "curated": False}
    return {
        "version": 1, "vintage": {"parks": "x"}, "sources": W.SOURCES, "rules": rules,
        "national": {"national_parks": 1},
        "wonders": [
            {**base, "id": "doc-2801633", "name": "Fiordland National Park", "short": "Fiordland", "kind": "natural",
             "rule": "national_park", "rank": 1, "metrics": {"area_km2": 12719.5, "area_estimated": True},
             "cells": [0, 1], "unesco": "Te Wāhipounamu – South West New Zealand", "fua": None},
            {**base, "id": "doc-2", "name": "B", "short": "B", "kind": "natural", "rule": "national_park", "rank": 2,
             "metrics": {"area_km2": 10.0, "area_estimated": False}},
            {**base, "id": "gw-kepler-track", "name": "Kepler Track", "short": "Kepler", "kind": "recreation",
             "rule": "great_walk", "rank": 1, "metrics": {"bednights": 31912, "bednights_nz": None,
                                                          "bednights_intl": 1, "bookings": 2, "season": "2023/24"}},
            {**base, "id": "uni-otago", "name": "University of Otago", "short": "Otago", "kind": "university",
             "rule": "university", "rank": 1, "metrics": {"enrolment": None, "enrolment_year": None}, "cell": 4,
             "region": "AUK", "fua": "2001"},
            {**base, "id": "hnz-223", "name": "Parliament House", "short": "Parliament", "kind": "landmark",
             "rule": "heritage", "rank": 1, "metrics": {"listno": 223, "category": 1, "theme": "government"},
             "curated": True, "listed_as": "Parliament House", "url": "https://www.heritage.org.nz/list/223"},
        ],
    }


class WondersCheckTest(unittest.TestCase):
    def run_check(self, doc):
        web, _ = dataset()
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("world.json", "cities.json"):
                (Path(tmp) / name).write_text(json.dumps(web[name]))
            if doc is not None:
                (Path(tmp) / "wonders.json").write_text(json.dumps(doc))
            return W.check(Path(tmp))

    def test_missing_file_is_a_note(self):
        self.assertEqual([lv for lv, _ in self.run_check(None)], ["NOTE"])

    def test_valid_file_passes(self):
        lines = self.run_check(good_doc())
        self.assertFalse([m for lv, m in lines if lv == "FAIL"], lines)
        self.assertTrue(any(lv == "PASS" and "5 wonders" in m for lv, m in lines), lines)
        # the counts are below the rule sizes and the 20-45 band: WARN, not FAIL
        self.assertTrue(any(lv == "WARN" and "national_park" in m for lv, m in lines), lines)
        self.assertTrue(any(lv == "NOTE" and "Fiordland" in m for lv, m in lines), lines)

    def test_violations_fail(self):
        cases = {
            "ocean cell": lambda d: d["wonders"][0].update(cell=2),
            "rule": lambda d: d["wonders"][0].update(rule="nope"),
            "kind not in kinds": lambda d: d["wonders"][2].update(kind="natural"),
            "unknown kinds": lambda d: d["rules"][0].update(kinds=["natural", "castle"]),
            "rank": lambda d: d["wonders"][1].update(rank=1),
            "curated": lambda d: d["wonders"][-1].update(curated=False),
            "zero bednights": lambda d: d["wonders"][2]["metrics"].update(bednights=0),
            "zero area": lambda d: d["wonders"][1]["metrics"].update(area_km2=0),
            "cells off land": lambda d: d["wonders"][0].update(cells=[5]),
            "fua": lambda d: d["wonders"][0].update(fua="9999"),
            "ta": lambda d: d["wonders"][0].update(ta="999"),
            "region": lambda d: d["wonders"][0].update(region="XXX"),
            "id format": lambda d: d["wonders"][2].update(id="walk-kepler"),
            "heritage url": lambda d: d["wonders"][-1].update(url="https://example.org/223"),
            "forbidden": lambda d: d["wonders"][-1].update(listed_as="Te Koru Pā"),
            "unesco on a walk": lambda d: d["wonders"][2].update(unesco="Tongariro National Park"),
            "order": lambda d: d["wonders"].reverse(),
            "park without area flag": lambda d: d["wonders"][1]["metrics"].pop("area_estimated"),
        }
        for what, change in cases.items():
            doc = copy.deepcopy(good_doc())
            change(doc)
            with self.subTest(what=what):
                self.assertTrue([m for lv, m in self.run_check(doc) if lv == "FAIL"], what)


if __name__ == "__main__":
    unittest.main()
