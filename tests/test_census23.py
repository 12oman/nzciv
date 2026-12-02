"""sources.census23 and sources.place_summaries: sentinels, field metadata checks, row merging, the long-CSV
collector and the TA view. Tiny inline samples only; no network."""

import io
import json
import tempfile
import unittest
import zipfile
from collections import Counter
from pathlib import Path
from unittest import mock

from pipeline.core import fetch
from pipeline.sources import census23 as c23
from pipeline.sources import place_summaries as ps


class VarsTableTest(unittest.TestCase):
    def test_vars_unique_and_complete(self):
        names = [v[0] for v in c23.VARS]
        self.assertEqual(len(names), len(set(names)))
        for v in c23.VARS:
            self.assertIn(v[2], c23.UNIVERSES)
            self.assertIn(v[4], ("Count", "Median", "Mean"))
        self.assertTrue(set(c23.SA1_VARS) <= set(names))
        self.assertEqual(c23.VAR_INFO["VAR_1_2"]["year"], 2018)  # growth needs both censuses
        self.assertEqual(c23.VAR_INFO["VAR_1_3"]["year"], 2023)
        self.assertEqual(c23.VAR_INFO["VAR_4_225"]["measure"], "Median")

    def test_every_var_is_requested_from_its_layer(self):
        for key, (_, prefix) in {**c23.LAYERS_SA2, **c23.LAYERS_SA1}.items():
            fields = c23.LAYERS[key][1]["outFields"].split(",")
            wanted = c23.SA2_VARS if key.startswith("sa2") else c23.SA1_VARS
            self.assertEqual([f for f in fields if f.startswith("VAR_")], [v for v in wanted if v.startswith(prefix)])
            self.assertEqual(c23.LAYERS[key][1]["returnGeometry"], "false")

    def test_expected_alias_and_check(self):
        alias = ("Subject pop: Census usually resident population count, Year: 2023, Measure: Count, "
                 "Var1: Census usually resident population count (Total)")
        self.assertEqual(c23.expected_alias("VAR_1_3"), alias)
        meta = {"fields": [{"name": "VAR_1_3", "alias": alias},
                           {"name": "VAR_1_2", "alias": alias}]}  # wrong year for VAR_1_2
        bad = c23.check_aliases(meta, ["VAR_1_3", "VAR_1_2", "VAR_1_69"])
        self.assertEqual(len(bad), 2)
        self.assertTrue(bad[0].startswith("VAR_1_2: alias"))
        self.assertEqual(bad[1], "VAR_1_69: not in layer")


class ValueTest(unittest.TestCase):
    def test_sentinels_are_none_and_tallied(self):
        t = Counter()
        self.assertIsNone(c23.value(-999, t, "A"))
        self.assertIsNone(c23.value("-997", t, "A"))
        self.assertIsNone(c23.value(None, t, "B"))
        self.assertEqual(c23.value(0, t, "A"), 0)  # a real zero stays 0
        self.assertEqual(c23.value(12.0), 12)
        self.assertEqual(c23.value(38.25), 38.25)
        self.assertEqual(t, Counter({("A", "confidential"): 1, ("A", "not_available"): 1, ("B", "missing"): 1}))
        s = c23.suppressed(t)
        self.assertEqual(s["total"], 3)
        self.assertEqual(s["by_var"]["A"], {"confidential": 1, "not_available": 1})


class MergeTest(unittest.TestCase):
    def test_merge_and_totals(self):
        l1 = [{"attributes": {"SA22023_V1_00": "100100", "SA22023_V1_00_NAME": "North Cape", "VAR_1_3": 1905,
                              "VAR_1_69": 44.5}},
              {"attributes": {"SA22023_V1_00": "100301", "SA22023_V1_00_NAME": "Inlets", "VAR_1_3": 45,
                              "VAR_1_69": -999}}]
        l2 = [{"attributes": {"SA22023_V1_00": "100301", "VAR_2_429": -999}},
              {"attributes": {"SA22023_V1_00": "100100", "VAR_2_429": 600}}]
        t = Counter()
        cols = ["VAR_1_3", "VAR_1_69", "VAR_2_429"]
        rows, names = c23.merge_rows([l1, l2], "SA22023_V1_00", cols, t, "SA22023_V1_00_NAME")
        self.assertEqual(rows, {"100100": [1905, 44.5, 600], "100301": [45, None, None]})
        self.assertEqual(names["100100"], "North Cape")
        self.assertEqual(sum(t.values()), 2)
        block = {"cols": cols, "rows": rows}
        self.assertEqual(c23.totals(block), {"VAR_1_3": 1950, "VAR_2_429": 600})  # medians are not summed
        self.assertEqual(c23.table(block)["100301"]["VAR_1_3"], 45)

    def test_layers_must_cover_the_same_areas(self):
        l1 = [{"attributes": {"SA22023_V1_00": "100100", "VAR_1_3": 1}}]
        l2 = [{"attributes": {"SA22023_V1_00": "100200", "VAR_2_429": 1}}]
        with self.assertRaises(ValueError):
            c23.merge_rows([l1, l2], "SA22023_V1_00", ["VAR_1_3", "VAR_2_429"], Counter())
        with self.assertRaises(ValueError):  # a field nobody returned
            c23.merge_rows([l1], "SA22023_V1_00", ["VAR_1_3", "VAR_1_69"], Counter())
        with self.assertRaises(ValueError):  # duplicate code
            c23.merge_rows([l1 + l1], "SA22023_V1_00", ["VAR_1_3"], Counter())


class BlockFromRawTest(unittest.TestCase):
    """Census23._block reads cached layer.json/count/pages, checks aliases and counts, and merges."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raw = Path(tmp.name)
        for p in (mock.patch.object(fetch, "RAW", self.raw), mock.patch("pipeline.core.source.RAW", self.raw)):
            p.start()
            self.addCleanup(p.stop)

    def put(self, rel, obj):
        f = self.raw / "census23" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(obj), encoding="utf-8")

    def test_block(self):
        vars_ = ["VAR_1_2", "VAR_1_3"]
        self.put("k/layer.json", {"fields": [{"name": v, "alias": c23.expected_alias(v)} for v in vars_],
                                  "editingInfo": {"dataLastEditDate": 1752011915583}})
        self.put("k/count.json", {"count": 3})
        self.put("k/page_000.json", {"exceededTransferLimit": True, "features": [
            {"attributes": {"SA22023_V1_00": "100100", "SA22023_V1_00_NAME": "A", "VAR_1_2": 10, "VAR_1_3": 12}},
            {"attributes": {"SA22023_V1_00": "100200", "SA22023_V1_00_NAME": "B", "VAR_1_2": 0, "VAR_1_3": 3}}]})
        self.put("k/page_001.json", {"features": [
            {"attributes": {"SA22023_V1_00": "100301", "SA22023_V1_00_NAME": "C", "VAR_1_2": -999, "VAR_1_3": 6}}]})
        files, edited = [], {}
        block, names, tally = c23.Census23()._block({"k": ("svc", "VAR_1_")}, vars_, "SA22023_V1_00",
                                                    "SA22023_V1_00_NAME", files, edited)
        self.assertEqual(block["rows"]["100301"], [None, 6])
        self.assertEqual(block["rows"]["100200"], [0, 3])
        self.assertEqual(names, {"100100": "A", "100200": "B", "100301": "C"})
        self.assertEqual(tally, Counter({("VAR_1_2", "confidential"): 1}))
        self.assertEqual(files, ["k/count.json", "k/layer.json", "k/page_000.json", "k/page_001.json"])
        self.assertEqual(edited["k"], "2025-07-08")
        # a count mismatch or an alias drift is an error
        self.put("k/count.json", {"count": 4})
        with self.assertRaises(RuntimeError):
            c23.Census23()._block({"k": ("svc", "VAR_1_")}, vars_, "SA22023_V1_00", None, [], {})
        self.put("k/count.json", {"count": 3})
        self.put("k/layer.json", {"fields": [{"name": "VAR_1_2", "alias": "something else"},
                                             {"name": "VAR_1_3", "alias": c23.expected_alias("VAR_1_3")}]})
        with self.assertRaises(RuntimeError):
            c23.Census23()._block({"k": ("svc", "VAR_1_")}, vars_, "SA22023_V1_00", None, [], {})


HEADER = ("section_title,section_type,classification_label,code,descriptor,period,duration,variable1_label,"
          "variable1_code,variable1_descriptor,variable2_label,variable2_code,variable2_descriptor,"
          "value_type_description,value,value_label,decimals,confidentiality_indicator,confidentiality_label,"
          "final_indicator,final_label,last_updated_at_source")


def _row(section, label, code, name, period, duration, v1code="", v1desc="", vtype="Count", value="", flag="",
         stype="", v2code="", v2desc="", unit="", decimals="0"):
    cells = [section, stype, label, code, name, period, duration, "v1" if v1code else "", v1code, v1desc,
             "v2" if v2code else "", v2code, v2desc, vtype, value, unit, decimals, flag, "", "", "",
             "2024-07-09 14:59:42+00"]
    return ",".join(f'"{c}"' if "," in c else c for c in cells)


SAMPLE = [
    HEADER,
    _row("Population", "New Zealand", "NZ", "New Zealand", "2023", "Census", "CURPC", "CURP", value="4993923.000000"),
    _row("Population", "New Zealand", "NZ", "New Zealand", "2018", "Census", "CURPC", "CURP", value="4699755.000000"),
    _row("Population", "New Zealand", "NZ", "New Zealand", "2013", "Census", "CURPC", "CURP", value="4242048.000000"),
    _row("Population", "New Zealand", "NZ", "New Zealand", "2025", "At 30 June", "ERP", "ERP", value="5324700.000000"),
    _row("Population", "Regional council", "9", "Wellington Region", "2023", "Census", "CURPC", "CURP",
         value="520971.000000"),
    _row("Population", "Regional council", "2", "Auckland Region", "2023", "Census", "CURPC", "CURP",
         value="1656486.000000"),
    _row("Median household income", "Territorial authority local board", "4700", "Wellington City", "2023", "Census",
         vtype="Median", value="134500.000000", unit="dollars"),
    _row("Median household income", "Territorial authority local board", "7601", "Rodney Local Board Area", "2023",
         "Census", vtype="Median", value="120000.000000", unit="dollars"),
    _row("Median weekly rent paid by households", "Statistical area 2", "100301", "Inlets", "2023", "Census",
         vtype="Median", flag="C", unit="dollars"),
    _row("Median age", "Urban Rural", "1001", "Pukenui", "2023", "Census", "CURPC", "CURP", vtype="Median",
         value="51.400000", decimals="1"),
    _row("Industry", "Regional council", "9", "Wellington Region", "2023", "Census", "A",
         "Agriculture, Forestry and Fishing", value="4482.000000"),
    _row("Industry", "Regional council", "9", "Wellington Region", "2023", "Census", "A",
         "Agriculture, Forestry and Fishing", vtype="Percent", value="1.500000", decimals="1"),
    _row("Industry", "Regional council", "9", "Wellington Region", "2023", "Census", "B", "Mining", flag=".."),
    _row("Occupation by gender", "Regional council", "9", "Wellington Region", "2023", "Census", "1", "Managers",
         v2code="2", v2desc="Female / Wahine", value="30000.000000"),
    _row("Population for the Māori ethnic group", "Regional council", "9", "Wellington Region", "2023", "Census",
         value="80613.000000"),  # not a kept section
    _row("Population", "Ward", "123", "Some ward", "2023", "Census", "CURPC", "CURP", value="5.000000"),  # not kept
]


class PlaceSummariesTest(unittest.TestCase):
    def test_helpers(self):
        self.assertEqual(ps.pad("9", 2), "09")
        self.assertEqual(ps.pad("4700", 5), "04700")
        self.assertEqual(ps.pad("NZ", 0), "NZ")
        self.assertEqual(ps.num("114500.000000", "0"), 114500)
        self.assertEqual(ps.num("37.900000", "1"), 37.9)
        self.assertIsNone(ps.num("", "0"))

    def test_collect(self):
        out = ps.collect(io.StringIO("\n".join(SAMPLE) + "\n")).result()
        lv = out["levels"]
        nz = lv["NZ"]["NZ"]["values"]
        self.assertEqual(nz["curp"], {"2018": 4699755, "2023": 4993923})  # 2013 dropped
        self.assertEqual(nz["erp"], {"2025": 5324700})
        wgn = lv["RC"]["09"]
        self.assertEqual(wgn["values"]["industry"], {"2023": {"A": 4482, "B": None}})
        self.assertEqual(wgn["values"]["industry_pct"], {"2023": {"A": 1.5}})
        self.assertEqual(wgn["flags"], {"industry/2023/B": ".."})
        self.assertEqual(wgn["values"]["occupation_by_gender"], {"2023": {"1|2": 30000}})
        self.assertNotIn("Population for the Māori ethnic group", json.dumps(out["indicators"]))
        self.assertEqual(lv["TALB"]["04700"]["values"]["median_household_income"], {"2023": 134500})
        self.assertEqual(lv["SA2"]["100301"]["values"]["median_rent"], {"2023": None})
        self.assertEqual(lv["SA2"]["100301"]["flags"], {"median_rent/2023": "C"})
        self.assertEqual(lv["UR"]["1001"]["values"]["median_age"], {"2023": 51.4})
        # TA view: whole TAs from TALB xx00 rows; Auckland from RC 02; local boards dropped
        self.assertEqual(sorted(lv["TA"]), ["047", "076"])
        self.assertEqual(lv["TA"]["076"]["name"], "Auckland Region")
        self.assertEqual(out["suppressed"]["by_flag"], {"..": 1, "C": 1})
        self.assertEqual(out["suppressed"]["by_indicator"], {"industry": 1, "median_rent": 1})
        self.assertEqual(out["indicators"]["industry"]["categories"], {"A": "Agriculture, Forestry and Fishing",
                                                                       "B": "Mining"})
        self.assertEqual(out["indicators"]["median_household_income"]["unit"], "dollars")

    def test_missing_column_is_an_error(self):
        with self.assertRaises(ValueError):
            ps.collect(io.StringIO("section_title,code\nPopulation,NZ\n"))

    def test_process_checks_national_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp)
            d = raw / "place_summaries"
            d.mkdir()
            with zipfile.ZipFile(d / ps.ZIP_REL, "w") as z:
                z.writestr("place-summaries-all-data.csv", "﻿" + "\n".join(SAMPLE) + "\n")
            with mock.patch("pipeline.core.source.RAW", raw), mock.patch("builtins.print"):
                with self.assertRaises(RuntimeError) as cm:  # the sample has 2 regions and 1 TA, not 17 and 67
                    ps.PlaceSummaries().process()
            self.assertIn("17 regions", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
