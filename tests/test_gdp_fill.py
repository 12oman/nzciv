"""GDP apportionment to FUAs (build/yields.py, build/cities.py; DECISIONS D7, D8) and the valley-floor relief rule
(build/world.py)."""

import unittest

from pipeline.build.cities import split_combined
from pipeline.build.world import is_valley_floor
from pipeline.build.yields import (GDP_INDUSTRIES, GDP_LINES, INDUSTRY_LINE_KEYS, ROUND_UNIT, apportion_gdp,
                                   gdp_lines, gdp_profile, largest_remainder)

M = 1_000_000


def region(value=10 * M, taxes=5 * M, residual=0):
    """A region with every industry line at `value`, taxes, and a published total off by `residual` (rounding)."""
    lines = {k: value for k in INDUSTRY_LINE_KEYS}
    lines["taxes"] = taxes
    lines["gdp"] = sum(lines.values()) + residual
    return lines


class LargestRemainderTest(unittest.TestCase):
    def test_exact_sum_in_tenths_of_a_million(self):
        parts = largest_remainder(10 * M, [1, 1, 1])
        self.assertEqual(sum(parts), 10 * M)
        self.assertTrue(all(p % ROUND_UNIT == 0 for p in parts))
        self.assertEqual(parts, [3_400_000, 3_300_000, 3_300_000])  # the leftover unit to the first largest remainder

    def test_sub_unit_remainder_goes_last(self):
        parts = largest_remainder(1_050_000, [1, 1])
        self.assertEqual(sum(parts), 1_050_000)
        self.assertEqual(parts[0] % ROUND_UNIT, 0)

    def test_zero_weights_and_negative_totals(self):
        self.assertEqual(largest_remainder(3 * M, [0, 0, 0]), [0, 0, 3 * M])
        self.assertEqual(largest_remainder(-2 * M, [1, 1]), [-M, -M])
        self.assertEqual(largest_remainder(0, [1, 2]), [0, 0])


class ApportionTest(unittest.TestCase):
    def test_parts_plus_rest_equal_the_published_values(self):
        reg = region(residual=3 * M)  # Stats NZ's total is 3 m above the sum of its rounded lines
        weights = {k: {"1001": 60.0, "2001": 25.0} for k in INDUSTRY_LINE_KEYS}
        totals = {k: 100.0 for k in INDUSTRY_LINE_KEYS}
        parts, rest = apportion_gdp(reg, weights, totals)
        for k in GDP_LINES:
            self.assertEqual(parts["1001"][k] + parts["2001"][k] + rest[k], reg[k], k)
        self.assertEqual(parts["1001"]["farming"], 6 * M)
        self.assertEqual(parts["2001"]["farming"], 2_500_000)
        self.assertEqual(parts["1001"]["gdp"], sum(parts["1001"][k] for k in GDP_LINES))
        self.assertEqual(parts["1001"]["gdp"] + parts["2001"]["gdp"] + rest["gdp"], reg["gdp"])  # rest absorbs residual

    def test_taxes_follow_the_industry_total(self):
        reg = region(taxes=10 * M)
        parts, rest = apportion_gdp(reg, {k: {"1001": 1.0} for k in INDUSTRY_LINE_KEYS},
                                    {k: 4.0 for k in INDUSTRY_LINE_KEYS})
        self.assertEqual(parts["1001"]["taxes"], 2_500_000)
        self.assertEqual(rest["taxes"], 7_500_000)

    def test_no_weight_all_to_rest(self):
        reg = region()
        parts, rest = apportion_gdp(reg, {"farming": {"1001": 0.0}}, {"farming": 0.0})
        self.assertEqual(parts["1001"]["farming"], 0)
        self.assertEqual(rest["farming"], reg["farming"])
        self.assertEqual(parts["1001"]["manufacturing"], 0)  # no weights for the line at all

    def test_null_line_stays_null(self):
        reg = region()
        reg["manufacturing"] = None  # CONFIDENTIAL and not recoverable
        parts, rest = apportion_gdp(reg, {k: {"1001": 1.0} for k in INDUSTRY_LINE_KEYS},
                                    {k: 2.0 for k in INDUSTRY_LINE_KEYS})
        self.assertIsNone(parts["1001"]["manufacturing"])
        self.assertIsNone(rest["manufacturing"])
        self.assertIsNone(parts["1001"]["gdp"], "a total with an unknown line is not a total")
        self.assertIsNotNone(parts["1001"]["taxes"])  # taxes follow the known lines


class TasmanNelsonTest(unittest.TestCase):
    def test_split_adds_back_to_the_combined_series(self):
        comb = region(value=7 * M, taxes=3 * M, residual=2 * M)
        weights = {"16": {k: 45.0 for k in INDUSTRY_LINE_KEYS}, "17": {k: 55.0 for k in INDUSTRY_LINE_KEYS}}
        out = split_combined(comb, weights, ["16", "17"])
        for k in [*GDP_LINES, "gdp"]:
            self.assertEqual(out["16"][k] + out["17"][k], comb[k], k)
        self.assertEqual(out["16"]["farming"], 3_200_000)  # 45% of 7 m = 3.15 m: a tie at 0.1 m goes to the first
        self.assertEqual(out["16"]["gdp"], sum(out["16"][k] for k in GDP_LINES))


class LinesAndProfileTest(unittest.TestCase):
    def test_source_lines_map_to_keys(self):
        src = {"agriculture": 1, "primary_utilities": 2, "manufacturing": 3, "construction": 4, "wholesale": 5,
               "retail": 6, "accommodation": 7, "food_beverage": 8, "transport": 9, "information_other": 10,
               "financial": 11, "rental_real_estate": 12, "owner_occupied": 13, "professional": 14,
               "administrative": 15, "public_admin": 16, "education": 17, "health": 18, "taxes": 19,
               "primary_manufacturing": None}  # a CONFIDENTIAL sub-line: not used
        lines = gdp_lines(src)
        self.assertEqual(lines["accommodation"], 15)  # Accommodation + Food and beverage services = division H
        self.assertEqual(lines["farming"], 1)
        self.assertEqual(set(lines), set(GDP_INDUSTRIES))
        self.assertIsNone(gdp_lines({**src, "food_beverage": None})["accommodation"])
        self.assertIsNone(gdp_lines(None))

    def test_profile_reports_undisclosed(self):
        lines = {k: 100 for k in GDP_LINES}
        lines["manufacturing"] = None
        g = gdp_profile(lines, 2000, 2024)
        self.assertEqual(g["undisclosed"], 2000 - 100 * (len(GDP_LINES) - 1))
        self.assertIsNone(gdp_profile({k: 100 for k in GDP_LINES}, 1800, 2024)["undisclosed"])
        self.assertIsNone(gdp_profile(None, None, 2024)["total"])


class ValleyFloorTest(unittest.TestCase):
    def test_flat_lowland_with_a_range_at_the_edge(self):
        self.assertTrue(is_valley_floor([20, 25, 30, 35, 40, 45, 50, 900, 1500, 2200]))

    def test_real_mountains(self):
        self.assertFalse(is_valley_floor([800, 1100, 1400, 1700, 2000, 2300, 2600, 2900]))

    def test_too_few_samples(self):
        self.assertFalse(is_valley_floor([10, 20, 1500]))


if __name__ == "__main__":
    unittest.main()
