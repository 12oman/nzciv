"""Defence layer: the nzdf_sites seed reader, position checks, the annual-report personnel parser, tiers, the
Encampment rule and defence.json's check(). Inline samples only, no network."""

import json
import tempfile
import unittest
import zlib
from pathlib import Path

from pipeline.build import defence
from pipeline.sources import nzdf

HEADER = ",".join(nzdf.SEED_COLUMNS)
ROW = ('linton,Linton Military Camp,army,-40.400698,175.582631,linz_gazetteer,26565,'
       'https://gazetteer.linz.govt.nz/place/26565,"AR2026 pdf p.90 (homes, camp)",Near Palmerston North')


class SeedTest(unittest.TestCase):
    def test_reads_rows_skipping_comments_and_blanks(self):
        rows = nzdf.read_seed(f"# doc line\n# another\n{HEADER}\n{ROW}\n\n")
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["id"], r["component"], r["position_ref"]), ("linton", "army", "26565"))
        self.assertAlmostEqual(r["lat"], -40.400698)
        self.assertEqual(r["active_ref"], "AR2026 pdf p.90 (homes, camp)")

    def test_blank_note_is_none(self):
        row = ROW.rsplit(",", 1)[0] + ","
        self.assertIsNone(nzdf.read_seed(f"{HEADER}\n{row}\n")[0]["note"])

    def test_rejects_bad_rows(self):
        bad = {
            "component": ROW.replace(",army,", ",marines,"),
            "source": ROW.replace(",linz_gazetteer,", ",osm,"),
            "outside": ROW.replace("-40.400698", "-12.0"),
            "dup": ROW + "\n" + ROW,
        }
        for name, body in bad.items():
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    nzdf.read_seed(f"{HEADER}\n{body}\n")
        with self.assertRaises(ValueError):
            nzdf.read_seed("id,name\nx,y\n")

    def test_real_seed_is_valid_and_small(self):
        rows = nzdf.read_seed(nzdf.SEED.read_text(encoding="utf-8"))
        self.assertLessEqual(len(rows), defence.SITES_MAX)
        self.assertEqual({r["component"] for r in rows} - set(nzdf.COMPONENTS), set())
        for r in rows:
            self.assertTrue(r["position_url"].startswith("https://"), r["id"])


class PositionTest(unittest.TestCase):
    def test_distance(self):
        self.assertAlmostEqual(nzdf.distance_km(-41.0, 175.0, -41.0, 175.0), 0.0)
        self.assertAlmostEqual(nzdf.distance_km(-41.0, 175.0, -42.0, 175.0), 111.19, delta=0.1)

    def test_ourairports_rows(self):
        rows = [{"ident": "NZOH", "latitude_deg": "-40.206", "longitude_deg": "175.388"},
                {"ident": "NZAA", "latitude_deg": "-37.0", "longitude_deg": "174.8"}]
        self.assertEqual(nzdf.ourairports_positions(rows, {"NZOH"}), {"NZOH": (-40.206, 175.388)})

    def test_wikidata_p625_and_redirect(self):
        ent = {"entities": {"Q1": {"claims": {"P625": [{"mainsnak": {"datavalue": {"value": {
            "latitude": -36.83, "longitude": 174.786}}}}]}}}}
        self.assertEqual(nzdf.wikidata_position(ent, "Q1"), (-36.83, 174.786))
        self.assertEqual(nzdf.wikidata_position(ent, "Q9"), (-36.83, 174.786))  # redirected item
        self.assertIsNone(nzdf.wikidata_position({"entities": {"Q1": {"claims": {}}}}, "Q1"))

    def test_gazetteer_check(self):
        sites = [{"id": "a", "position_source": "linz_gazetteer", "position_ref": "5", "lat": -40.0, "lon": 175.0},
                 {"id": "b", "position_source": "wikidata", "position_ref": "Q1", "lat": 0, "lon": 0}]
        self.assertEqual(defence.check_gazetteer(sites, [{"id": 5, "lat": -40.0, "lon": 175.0}]), {"a": 0.0})
        with self.assertRaises(RuntimeError):
            defence.check_gazetteer(sites, [{"id": 5, "lat": -40.1, "lon": 175.0}])
        with self.assertRaises(RuntimeError):
            defence.check_gazetteer(sites, [])


PAGE = ("OUR PEOPLE As of 30 June 2026, the NZDF is made up of 15,252 Regular Force personnel, Reserves, and civilian "
        "staff. NAVYRegular Force 2,230 Reserve Force 697Civilian 101ARMYRegular Force 4,459Reserve Force 2,040"
        "Civilian 390AIR FORCERegular Force 2,493Reserve Force 447Civilian 245CIVILIANCivilian 2,150Total personnel "
        "by Service/Arm as of 30 June 2026Total personnel Numbers3,028 3,1852,150 6,889")


def tiny_pdf(text: str) -> bytes:
    """A PDF-like byte string with one Flate content stream drawing `text` in TJ/Tj pieces."""
    half = len(text) // 2
    a, b = (s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for s in (text[:half], text[half:]))
    content = f"BT /F1 9 Tf [({a})-20 ({b[:5]})]TJ ({b[5:]})Tj ET".encode("latin-1")
    body = zlib.compress(content)
    head = b"%PDF-1.4\n1 0 obj <</Length " + str(len(body)).encode() + b" /Filter /FlateDecode>>\nstream\n"
    return head + body + b"\nendstream\nendobj\n%%EOF\n"


class PersonnelTest(unittest.TestCase):
    def test_parses_table_and_checks_total(self):
        p = nzdf.parse_personnel(PAGE)
        self.assertEqual(p["as_of"], "30 June 2026")
        self.assertEqual(p["by_service"]["navy"], {"regular": 2230, "reserve": 697, "civilian": 101, "total": 3028})
        self.assertEqual(p["by_service"]["other"]["civilian"], 2150)
        self.assertIsNone(p["by_service"]["other"]["regular"])
        self.assertEqual(p["totals"], {"regular": 9182, "reserve": 3184, "civilian": 2886, "total": 15252})
        self.assertEqual(p["stated_total"], 15252)

    def test_mismatch_raises_and_absent_is_none(self):
        with self.assertRaises(ValueError):
            nzdf.parse_personnel(PAGE.replace("Civilian 101", "Civilian 102"))
        self.assertIsNone(nzdf.parse_personnel("no table here"))

    def test_reads_text_out_of_a_flate_stream(self):
        texts = list(nzdf.pdf_texts(tiny_pdf(PAGE)))
        self.assertEqual(texts, [PAGE])
        self.assertEqual(nzdf.parse_personnel(texts[0])["totals"]["total"], 15252)

    def test_unescape_and_iso_date(self):
        self.assertEqual(nzdf._unescape(rb"a\(b\)\\c\101\n"), b"a(b)\\cA\n")
        self.assertEqual(nzdf.iso_date("30 June 2026"), "2026-06-30")
        self.assertIsNone(nzdf.iso_date("June 2026"))


def inst(i, comp, emp, fua):
    return {"id": i, "component": comp, "tier": defence.tier_of(emp), "defence_emp": emp, "fua": fua,
            "area_km2": None, "name": i}


class RulesTest(unittest.TestCase):
    def test_tiers(self):
        self.assertEqual([defence.tier_of(v) for v in (None, 0, 249, 250, 999, 1000)],
                         ["site", "site", "site", "base", "base", "major"])

    def test_encampment(self):
        sites = [inst("dev", "navy", 2500, "1001"), inst("wp", "air_force", 1150, "1001"),
                 inst("pk", "army", 280, "1001"), inst("lin", "army", 3000, "2008"), inst("tiny", "army", 10, "3001"),
                 inst("wai", "army", 490, None)]
        out = defence.cities_block(sites, {"1001": (4000, 860000), "2008": (3100, 56000), "3001": (10, 9000)})
        self.assertEqual(list(out), ["2008", "1001"])  # by share; a 'site' alone gives no defence presence
        self.assertEqual(out["2008"]["tier"], "defence_town")
        self.assertEqual(out["1001"]["tier"], "presence")
        self.assertTrue(out["1001"]["naval"])  # 2,500 Navy vs 1,430 others
        self.assertEqual(out["1001"]["installations"], ["dev", "wp", "pk"])
        self.assertEqual(out["1001"]["installation_count"], 3)
        none = defence.cities_block([inst("x", "army", 500, "9")], {})
        self.assertEqual(none["9"], {"tier": "presence", "naval": False, "installations": ["x"],
                                     "installation_count": 1, "defence_emp": None, "share": None})

    def test_national_block(self):
        self.assertIsNone(defence.national_block(None)["personnel"])
        p = nzdf.parse_personnel(PAGE)
        n = defence.national_block({**p, "as_of": "2026-06-30", "as_of_text": "30 June 2026", "archived": True})
        self.assertEqual((n["personnel"]["army"], n["personnel"]["civilian"], n["personnel"]["total"]),
                         (6889, 2886, 15252))
        self.assertIn("Archived", n["personnel_note"])

    def test_hex_area_text(self):
        self.assertAlmostEqual(defence.hex_area_km2(5.0), 64.95, delta=0.01)
        self.assertIn("about 65 km²", defence.positions_rule(5.0))


def good_doc():
    i = {"id": "linton", "name": "Linton Military Camp", "component": "army", "joint": False, "tier": "major",
         "curated": True, "area_km2": None, "cells": None, "position_source": "linz_gazetteer",
         "position_ref": "26565", "position_url": "https://x", "active_ref": "AR2026 p.90", "note": None,
         "x": 1.0, "y": 1.0, "cell": 0, "ta": "001", "fua": "1004", "region": "NTL", "sa2": "1", "sa2_name": "a",
         "defence_emp": 3000}
    return {"version": 1, "vintage": {"sites": "s"}, "sources": ["nzdf_sites"], "curated": True, "rule": "r",
            "rules": {"tier": "t", "installations": "i", "positions": "p", "encampment": "r"}, "caveats": "c",
            "components": defence.COMPONENTS, "installations": [i], "regions": {"NTL": {"installations": ["linton"]}},
            "national": {"personnel": {"army": 1, "navy": 1, "air_force": 1, "civilian": 1, "total": 4, "regular": 2,
                                       "reserve": 1}},
            "cities": {"1004": {"tier": "defence_town", "naval": False, "installations": ["linton"],
                                "installation_count": 1, "defence_emp": 3000, "share": 0.05}}}


class CheckTest(unittest.TestCase):
    def run_check(self, doc):
        with tempfile.TemporaryDirectory() as tmp:
            web = Path(tmp)
            (web / "world.json").write_text(json.dumps({
                "grid": {"radius": 5, "cols": 2, "rows": 2}, "owner": [0, 0, -1, 0],
                "regions": [{"code": "01", "abbr": "NTL"}], "tas": [{"code": "001"}]}))
            (web / "cities.json").write_text(json.dumps([{"id": "1004"}]))
            if doc is not None:
                (web / "defence.json").write_text(json.dumps(doc))
            return defence.check(web)

    def test_missing_file_is_a_note(self):
        self.assertEqual([lv for lv, _ in self.run_check(None)], ["NOTE"])

    def test_good_file_passes(self):
        lines = self.run_check(good_doc())
        self.assertFalse([m for lv, m in lines if lv in ("FAIL", "WARN")], lines)
        self.assertTrue(any("1 installations" in m for lv, m in lines if lv == "PASS"))

    def test_war_vocabulary_fails(self):
        doc = good_doc()
        doc["caveats"] = "used only to size the fort"
        lines = self.run_check(doc)
        self.assertTrue(any("war vocabulary" in m for lv, m in lines if lv == "FAIL"), lines)
        doc = good_doc()
        doc["cities"]["1004"]["tier"] = "garrison"
        self.assertTrue(any("bad tier" in m for lv, m in self.run_check(doc) if lv == "FAIL"))

    def test_bad_values_fail(self):
        cases = {
            "water cell": lambda d: d["installations"][0].update(cell=2),
            "unknown component": lambda d: d["installations"][0].update(component="marines"),
            "zero is not null": lambda d: d["installations"][0].update(area_km2=0),
            "bad fua": lambda d: d["installations"][0].update(fua="9999"),
            "no evidence": lambda d: d["installations"][0].update(active_ref=None),
            "sum": lambda d: d["national"]["personnel"].update(total=5),
            "city id": lambda d: d["cities"]["1004"].update(installations=["nope"]),
            "no rule": lambda d: d["rules"].pop("tier"),
        }
        for name, change in cases.items():
            with self.subTest(name):
                doc = good_doc()
                change(doc)
                self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(doc)), name)


if __name__ == "__main__":
    unittest.main()
