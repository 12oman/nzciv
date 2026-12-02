"""sources.statsnz_regional_gdp: units, CONFIDENTIAL → None, region codes, identities and exact recovery.

Tiny inline samples only; no network.
"""

import csv
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline.core import fetch
from pipeline.sources import statsnz_regional_gdp as g

HEAD = ("Series_reference,Period,Data_value,STATUS,Group,Subject,Series_title_1,Series_title_2,Series_title_3,"
        "Series_title_4,Series_title_5,UNITS,MAGNTUDE")
GRP = '"Gross domestic product, by region and industry",Regional Gross Domestic Product - RNA,' \
      'Gross Domestic Product - production measure'
PP = '"Gross domestic product per person, by region",Regional Gross Domestic Product - RNA,' \
     'Gross Domestic Product - production measure'


def row(region, industry, period, value, status="FINAL"):
    return f'RNAA.X,{period},{value},{status},{GRP},{region},"{industry}",,,Dollars,6'


def pp_row(region, period, value):
    return f"RNAA.Y,{period},{value},PROVISIONAL,{PP},{region},,,,Dollars,0"


SAMPLE = [
    row("Northland", "Manufacturing", "2024.03", 884),
    row("Northland", "Primary Manufacturing", "2024.03", "", "CONFIDENTIAL"),
    row("Northland", "Other Manufacturing", "2024.03", 300),
    row("Northland", "Gross Domestic Product", "2024.03", 11000, "REVISED"),
    row("Northland", "Gross Domestic Product", "2025.03", 11645, "PROVISIONAL"),
    row("Tasman/Nelson", "Gross Domestic Product", "2025.03", 7788, "PROVISIONAL"),
    row("Manawatu-Whanganui", "Agriculture", "2024.03", 1500),
    row("New Zealand", "Gross Domestic Product", "2025.03", 431457, "PROVISIONAL"),
    row("Total North Island", "Gross Domestic Product", "2025.03", 332016, "PROVISIONAL"),
    pp_row("Southland", "2025.03", 95061),
]


def parse(lines):
    return g.parse_rows(csv.DictReader(io.StringIO("\n".join([HEAD] + lines) + "\n")))


class HelpersTest(unittest.TestCase):
    def test_units_and_blanks(self):
        self.assertEqual(g.to_nzd("884", "Dollars", "6"), 884_000_000)
        self.assertIsInstance(g.to_nzd("884", "Dollars", "6"), int)
        self.assertEqual(g.to_nzd("95061", "Dollars", "0"), 95061)
        self.assertIsNone(g.to_nzd("", "Dollars", "6"))
        with self.assertRaises(ValueError):
            g.to_nzd("1", "Number", "0")

    def test_year_of(self):
        self.assertEqual(g.year_of("2025.03"), 2025)
        with self.assertRaises(ValueError):
            g.year_of("2025.06")

    def test_parse_codes_confidential_and_per_person(self):
        p = parse(SAMPLE)
        self.assertEqual(p["cells"][("01", "manufacturing", 2024)], 884_000_000)
        self.assertIsNone(p["cells"][("01", "primary_manufacturing", 2024)])  # CONFIDENTIAL → None, never 0
        self.assertEqual(p["suppressed"], [("01", "primary_manufacturing", 2024)])
        self.assertEqual(p["cells"][("16+17", "gdp", 2025)], 7_788_000_000)
        self.assertEqual(p["cells"][("08", "agriculture", 2024)], 1_500_000_000)  # no-macron name → REGC 08
        self.assertEqual(p["per_person"][("15", 2025)], 95061)
        self.assertFalse(p["unknown"])

    def test_confidential_status_must_match_blank(self):
        with self.assertRaises(ValueError):
            parse([row("Northland", "Agriculture", "2024.03", 5, "CONFIDENTIAL")])

    def test_unknown_area_and_industry_are_reported(self):
        p = parse([row("Atlantis", "Agriculture", "2024.03", 5), row("Northland", "Space", "2024.03", 5)])
        self.assertEqual(len(p["unknown"]), 2)

    def test_hierarchy_is_complete(self):
        keys = {k for _, k, *_ in g.INDUSTRIES}
        for parent, children in g.INDUSTRY_IDENTITIES:
            self.assertIn(parent, keys)
            self.assertTrue(set(children) <= keys)
        self.assertEqual(len(g.TOTAL_LINES), 18)
        self.assertEqual(sorted(g.GEO_IDENTITIES[0][1] + g.GEO_IDENTITIES[1][1]),
                         sorted(k for k, _, _ in g.REGIONS.values()))


class RecoveryTest(unittest.TestCase):
    def test_single_unknown_is_recovered_with_tolerance(self):
        p = parse(SAMPLE)
        found = g.recoverable(p["cells"], {"industry:manufacturing": 1_000_000})
        self.assertEqual(len(found), 1)
        f = found[0]
        self.assertEqual((f["area"], f["key"], f["year"]), ("01", "primary_manufacturing", 2024))
        self.assertEqual(f["value_nzd"], 584_000_000)
        self.assertEqual(f["tolerance_nzd"], 1_000_000)
        self.assertEqual(f["via"], "industry:manufacturing")
        self.assertIsNone(p["cells"][("01", "primary_manufacturing", 2024)])  # the published cell stays null

    def test_two_unknowns_stay_unknown(self):
        lines = SAMPLE[:1] + [row("Northland", "Primary Manufacturing", "2024.03", "", "CONFIDENTIAL"),
                              row("Northland", "Other Manufacturing", "2024.03", "", "CONFIDENTIAL")]
        self.assertEqual(g.recoverable(parse(lines)["cells"], {}), [])

    def test_geography_identity(self):
        # NZ = NI + SI with NZ and NI published and SI CONFIDENTIAL: SI is recovered.
        lines = [row("New Zealand", "Agriculture", "2024.03", 100), row("Total North Island", "Agriculture",
                 "2024.03", 60), row("Total South Island", "Agriculture", "2024.03", "", "CONFIDENTIAL")]
        found = g.recoverable(parse(lines)["cells"], {"geography:NZ": 1_000_000})
        self.assertEqual([(f["area"], f["value_nzd"]) for f in found], [("SI", 40_000_000)])

    def test_max_residuals(self):
        lines = [row("Northland", "Manufacturing", "2024.03", 10), row("Northland", "Primary Manufacturing",
                 "2024.03", 4), row("Northland", "Other Manufacturing", "2024.03", 7)]
        self.assertEqual(g.max_residuals(parse(lines)["cells"]), {"industry:manufacturing": 1_000_000})


class ProcessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        raw = Path(self.tmp.name)
        for p in (mock.patch.object(fetch, "RAW", raw), mock.patch("pipeline.core.source.RAW", raw)):
            p.start()
            self.addCleanup(p.stop)
        d = raw / "statsnz_regional_gdp"
        d.mkdir(parents=True)
        (d / g.FILE).write_text("\n".join([HEAD] + SAMPLE) + "\n", encoding="utf-8")

    def test_process(self):
        with mock.patch("builtins.print"):
            out = g.StatsnzRegionalGdp().process()
        self.assertEqual(out["_files"], [g.FILE])
        self.assertEqual((out["year"], out["industry_year"]), (2025, 2024))
        self.assertEqual(out["unit"], "nzd")
        tn = out["regions"]["16+17"]
        self.assertTrue(tn["combined"])
        self.assertEqual(tn["members"], ["16", "17"])
        self.assertEqual(tn["name"], "Tasman and Nelson")
        self.assertEqual(tn["gdp"]["2025"], 7_788_000_000)
        self.assertFalse(out["regions"]["01"]["combined"])
        nl = out["regions"]["01"]
        self.assertIsNone(nl["by_industry"]["2024"]["primary_manufacturing"])
        self.assertEqual(nl["confidential"], {"2024": ["primary_manufacturing"]})
        self.assertEqual(nl["status"]["2024"], {"gdp": "REVISED"})
        self.assertEqual(nl["by_industry"]["2025"], {})  # latest year: totals only
        self.assertEqual(out["regions"]["08"]["name"], "Manawatū-Whanganui")
        self.assertEqual(out["nation"]["gdp"]["2025"], 431_457_000_000)
        self.assertEqual(out["suppressed"]["count"], 1)
        self.assertEqual(len(out["recoverable"]), 1)
        self.assertNotIn("99", out["regions"])  # Chathams: no series


if __name__ == "__main__":
    unittest.main()
