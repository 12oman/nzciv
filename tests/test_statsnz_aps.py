"""sources.statsnz_aps: wide-table parsing, S → None, units, area codes, the 2025 annual table.

Tiny inline samples only (rows shaped like _resource_util.xlsx_rows output); no network.
"""

import unittest

from pipeline.sources import statsnz_aps as a


def wide_rows(areas):
    """A 2022-final-style table: title rows, Linecode/Description/Unit, area rows, blank, notes."""
    lcs = ["lc7193", "lc6731", "lc8600", "lc6009"]
    cols = ["B", "C", "D", "E"]
    rows = [{"A": "Table 2."}, {"A": "Final results by territorial authority: Year to June 2022"}, {"A": ""},
            {"A": "Linecode", **dict(zip(cols, lcs))},
            {"A": "Description", **dict(zip(cols, ["TOTAL dairy cattle", "TOTAL sheep", "Wine grapes   (planted area)",
                                                   "Plantations of exotic trees intended for harvest"]))},
            {"A": "Unit", **dict(zip(cols, ["Count", "Count", "Hectares", "Hectares"]))}]
    for name, vals in areas:
        rows.append({"A": name, **dict(zip(cols, vals))})
    rows += [{"A": "", "B": ""}, {"A": "Confidentiality"}, {"A": a.CONFIDENTIALITY}, {"A": "S = suppression"}]
    return rows


class HelpersTest(unittest.TestCase):
    def test_clean_num(self):
        self.assertEqual(a.clean_num("5121"), 5121)
        self.assertEqual(a.clean_num("12.5"), 12.5)
        self.assertEqual(a.clean_num("1,234"), 1234)
        self.assertEqual(a.clean_num("0"), 0)
        for s in ("S", "C", "..", "", "-999", "Suppress", None):
            self.assertIsNone(a.clean_num(s), s)
        self.assertIsNone(a.clean_num("-"))
        self.assertEqual(a.clean_num("-", nil_is_zero=True), 0)
        with self.assertRaises(ValueError):
            a.clean_num("n/a")

    def test_units(self):
        self.assertEqual(a.unit_of("Count", "dairy"), "head")
        self.assertEqual(a.unit_of("Hectares", "vineyard"), "ha")
        self.assertEqual(a.unit_of("Tonnes", "x"), "tonnes")

    def test_fold_and_region_codes(self):
        self.assertEqual(a.fold("Manawatū-Whanganui"), "manawatu-whanganui")
        self.assertEqual(a.region_code_2025("Manawatū-Whanganui"), "08")
        self.assertEqual(a.region_code_2025("Chatham Islands"), "99")
        self.assertIsNone(a.region_code_2025("Atlantis"))

    def test_code_tables(self):
        self.assertEqual(len(a.TA_CODES), 67)
        self.assertEqual(len(set(a.TA_CODES.values())), 67)
        self.assertEqual(len(a.REGION_CODES), 17)
        self.assertEqual(a.TA_CODES["Auckland"], "076")


class WideTableTest(unittest.TestCase):
    def test_parse_wide(self):
        t = a.parse_wide(wide_rows([("Far North District", ["120000", "S", "12", "40000"]),
                                    ("Wellington City", ["2458", "32448", "", "951"]),
                                    ("North Island", ["122458", "32448", "12", "40951"])]))
        self.assertEqual(t["lines"]["lc8600"], {"description": "Wine grapes (planted area)", "unit": "Hectares"})
        self.assertEqual([n for n, _ in t["areas"]], ["Far North District", "Wellington City", "North Island"])
        self.assertIn(a.CONFIDENTIALITY, t["notes"])
        self.assertEqual(t["areas"][0][1]["lc6731"], "S")

    def test_area_values_suppression_is_null(self):
        raw = {"lc7193": "120000", "lc6731": "S", "lc8600": "0"}
        vals, sup = a.area_values(raw)
        self.assertEqual(vals["dairy"], 120000)
        self.assertIsNone(vals["sheep"])
        self.assertEqual(vals["vineyard"], 0)          # a published zero stays 0
        self.assertIn("sheep", sup)
        self.assertNotIn("vineyard", sup)
        self.assertIsNone(vals["kiwifruit"])            # not in the sample → missing → None, never 0

    def test_no_header(self):
        with self.assertRaises(ValueError):
            a.parse_wide([{"A": "nothing"}])


class AnnualTest(unittest.TestCase):
    ROWS = [
        {"A": "Table 1"}, {"A": "Selected livestock numbers(1)"}, {"A": "By region"},
        {"A": "Region", "C": "At 30 June"},
        {"A": "", "C": "Total sheep", "F": "Total dairy cattle", "I": "Total beef cattle", "L": "Total deer"},
        {"A": "", "C": "2024", "D": "2025", "E": "% change", "F": "2024", "G": "2025", "H": "% change",
         "I": "2024", "J": "2025", "K": "% change", "L": "2024", "M": "2025", "N": "% change"},
        {"A": "", "C": "(000)", "F": "(000)"},
        {"A": "Northland", "C": "182", "D": "174", "E": "-4.2", "F": "292", "G": "275", "H": "-5.8",
         "I": "322", "J": "320", "K": "-0.7", "L": "2", "M": "3", "N": "9.4"},
        {"A": "Nelson", "C": "2", "D": "S", "E": "S", "F": "2", "G": "S", "H": "S", "I": "1", "J": "S", "K": "S",
         "L": "-", "M": "-", "N": "-"},
        {"A": "Total New Zealand", "C": "23583", "D": "23252", "E": "-1.4", "F": "5837", "G": "5750", "H": "-1.5",
         "I": "3679", "J": "3833", "K": "4.2", "L": "709", "M": "712", "N": "0.5"},
        {"A": "1.", "B": "2024 and 2025 were agricultural production survey years."},
        {"A": "Symbols:"}, {"A": "S", "B": "suppressed"}, {"A": "-", "B": "nil or zero"},
    ]

    def test_parse_annual(self):
        t = a.parse_annual(self.ROWS)
        self.assertEqual(t["years"], ["2024", "2025"])
        areas = dict(t["areas"])
        self.assertEqual(set(areas), {"Northland", "Nelson", "Total New Zealand"})
        self.assertEqual(areas["Northland"]["sheep"], {"2024": 182000, "2025": 174000})
        self.assertEqual(areas["Northland"]["deer"], {"2024": 2000, "2025": 3000})
        self.assertEqual(areas["Nelson"]["dairy"], {"2024": 2000, "2025": None})   # S → None
        self.assertEqual(areas["Nelson"]["deer"], {"2024": 0, "2025": 0})          # "-" = nil → 0
        self.assertEqual(t["notes"], ["2024 and 2025 were agricultural production survey years."])


if __name__ == "__main__":
    unittest.main()
