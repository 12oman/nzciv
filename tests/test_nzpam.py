"""sources.nzpam: coal production table, Metallic Minerals sheet, gold series, permit centroids, field seed.

Tiny inline samples only; no network."""

import unittest

from pipeline.sources import nzpam as z

COAL_PAGE = """<html><body><p>As at the end of 2024 there were 12 operating coal mines.</p>
<table><thead><tr><th>Coalfield</th><th>Mine</th><th>Operator</th><th>Rank</th><th>Type</th>
<th>Production 2024 (tonnes)</th></tr></thead><tbody>
<tr><td colspan="6"><strong>Waikato</strong></td></tr>
<tr><td>Rotowaro</td><td>Awaroa</td><td>BT Mining</td><td>SB</td><td>Opencast</td><td>434,990</td></tr>
<tr><td colspan="6">West Coast</td></tr>
<tr><td>Buller</td><td>Escarpment$</td><td>Buller Coal</td><td>B</td><td>Opencast</td><td>265</td></tr>
<tr><td>Reefton</td><td>Boatmans*</td><td>Boatmans Coal</td><td>SB</td><td>Opencast</td><td></td></tr>
<tr><td>Inangahua</td><td>New Creek</td><td>New Creek Mining</td><td>SB</td><td>Opencast</td><td>0</td></tr>
<tr><td>Ohai</td><td>Takitimu#</td><td>Bathurst Coal</td><td>SB</td><td>Opencast</td><td>223,425</td></tr>
</tbody></table></body></html>"""


class CoalTest(unittest.TestCase):
    def test_parse(self):
        mines = z.parse_coal_table(COAL_PAGE, 2024)
        self.assertEqual([m["mine"] for m in mines], ["Awaroa", "Escarpment", "Boatmans", "New Creek", "Takitimu"])
        by = {m["mine"]: m for m in mines}
        self.assertEqual(by["Awaroa"]["region"], "Waikato")
        self.assertEqual(by["Awaroa"]["tonnes"], 434990)
        self.assertEqual(by["Awaroa"]["rank"], "sub-bituminous")
        self.assertIsNone(by["Boatmans"]["tonnes"])  # private: blank → None, never 0
        self.assertIn(z.MARKERS["*"], by["Boatmans"]["markers"])
        self.assertEqual(by["New Creek"]["tonnes"], 0)  # a published zero stays 0
        self.assertIn(z.MARKERS["#"], by["Takitimu"]["markers"])
        self.assertEqual(by["Escarpment"]["region"], "West Coast")

    def test_wrong_year(self):
        with self.assertRaises(RuntimeError):
            z.parse_coal_table(COAL_PAGE, 2023)


METALLIC = [
    {"A": "Index"},
    {"A": "NEW ZEALAND METAL PRODUCTION"},
    {"A": "", "B": "", "C": "2023", "D": "2023", "E": "2024", "F": "2024"},
    {"A": "METAL", "B": "MINES", "C": "Quantity", "D": "Value", "E": "Quantity", "F": "Value"},
    {"A": "(print to landscape)", "B": "", "D": "(NZ$)", "F": "(NZ$)"},
    {"A": "Gold", "B": "(Quantity in Kgs)"},
    {"B": "Waihi", "C": "1532.97", "D": "157137814.5", "E": "1673.8", "F": "215748667.2"},
    {"B": "Macraes mine", "C": "4261.74", "D": "1", "E": "3900.78", "F": "1"},
    {"B": "Placer West Coast", "C": "939.3", "E": "929.5"},
    {"C": "2023", "E": "2024"},
    {"B": "Total Gold Production (kgs) and Values ($)", "C": "6843.6", "E": "6639.3"},
    {"A": "Ironsand", "B": "(Quantity in kgs)"},
    {"B": "Waikato North Head", "C": "", "E": ""},
    {"B": "Taharoa", "C": "", "E": ""},
    {"B": "Total Ironsand Production (kgs) and Values ($)*", "C": "Not available*", "E": "Not available*"},
]


class GoldTest(unittest.TestCase):
    def test_metallic(self):
        m = z.parse_metallic(METALLIC, 2024)
        gold = {x["name"]: x["kg"] for x in m["gold"]["mines"]}
        self.assertEqual(gold["Macraes mine"][2024], 3900.78)
        self.assertEqual(gold["Waihi"][2023], 1532.97)
        self.assertEqual(m["gold"]["total_kg"][2024], 6639.3)
        self.assertEqual([x["name"] for x in m["ironsand"]["mines"]], ["Waikato North Head", "Taharoa"])
        self.assertIsNone(m["ironsand"]["mines"][0]["kg"][2024])
        self.assertTrue(m["ironsand"]["withheld"])

    def test_series(self):
        rows = [{"B": "Gold Production 1993-2024 (kg)"},
                {"A": "Year", "B": "Macraes", "C": "Waihi", "D": "Other", "E": "Total Production (kg)"},
                {"A": "2024", "B": "3900.78", "C": "1673.8", "D": "1064.72", "E": "6639.3"},
                {"A": "Macraes = includes …"}]
        self.assertEqual(z.parse_gold_series(rows), {"2024": {"macraes": 3900.78, "waihi": 1673.8,
                                                              "other": 1064.72, "total": 6639.3}})

    def test_clean_num(self):
        for s in ("", "-", "Withheld", "Not available*", None):
            self.assertIsNone(z.clean_num(s))
        self.assertEqual(z.clean_num("908,897"), 908897)


class PermitTest(unittest.TestCase):
    def test_centroid_square_with_hole(self):
        outer = [[0, 0], [0, 2], [2, 2], [2, 0], [0, 0]]  # clockwise (Esri outer ring)
        self.assertEqual(z.polygon_centroid([outer]), (1.0, 1.0))
        hole = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]  # counter-clockwise hole in the lower-left quarter
        x, y = z.polygon_centroid([outer, hole])
        self.assertAlmostEqual(x, 7 / 6)
        self.assertAlmostEqual(y, 7 / 6)
        self.assertIsNone(z.polygon_centroid([]))
        self.assertEqual(z.bbox([outer]), [0, 0, 2, 2])

    def test_area_units(self):
        self.assertEqual(z.area_km2(2310.3, "Ha"), 23.103)
        self.assertEqual(z.area_km2(784.71, "SQKM"), 784.71)
        self.assertIsNone(z.area_km2("", "Ha"))

    def test_fields_seed(self):
        seed = z.read_fields_seed("# note\npermit,field,kind,status,note\n"
                                  "38150,McKee/Mangahewa,gas,producing,a\n38086,McKee/Mangahewa,gas,producing,b\n"
                                  "99999,Nowhere,oil,producing,c\n")
        pet = {"38150": {"number": "38150", "operator": "TODD", "area_km2": 30.0, "offshore": False,
                         "centroid": [174.0, -39.0]},
               "38086": {"number": "38086", "operator": "TODD", "area_km2": 10.0, "offshore": False,
                         "centroid": [174.4, -39.4]}}
        fields, missing = z.fields_from_seed(seed, pet)
        self.assertEqual(missing, ["99999"])
        self.assertEqual(len(fields), 1)
        f = fields[0]
        self.assertEqual(f["permits"], ["38150", "38086"])
        self.assertEqual(f["area_km2"], 40.0)
        self.assertAlmostEqual(f["lon"], 174.1)
        self.assertAlmostEqual(f["lat"], -39.1)
        with self.assertRaises(ValueError):
            z.read_fields_seed("permit,field,kind,status,note\n1,X,coal,producing,\n")


if __name__ == "__main__":
    unittest.main()
