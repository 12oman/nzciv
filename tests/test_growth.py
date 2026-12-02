"""Population growth (pipeline/build/growth.py): census 2023 ÷ 2018 − 1 on 2023 SA2 boundaries (DECISIONS D5.10, D8)."""

import unittest

from pipeline.build import growth


class RateTest(unittest.TestCase):
    def test_rate(self):
        self.assertEqual(growth.rate(110, 100), 0.1)
        self.assertEqual(growth.rate(95, 100), -0.05)
        self.assertIsNone(growth.rate(None, 100))
        self.assertIsNone(growth.rate(100, 0))
        self.assertIsNone(growth.rate(100, None))

    def test_cap(self):
        self.assertEqual(growth.MAX_GROWTH, 0.40)
        self.assertEqual(growth.rate(12657 + round(12657 * 0.285), 12657), 0.285, "Wānaka's +28.5% is real growth")
        self.assertEqual(growth.rate(140, 100), 0.4)
        self.assertIsNone(growth.rate(141, 100), "more than 40% in five years is an artefact, not growth")
        self.assertIsNone(growth.rate(59, 100))

    def test_window(self):
        self.assertEqual(growth.GROWTH_YEARS, [2018, 2023])
        self.assertEqual(growth.GROWTH_YEARS[-1], growth.END_YEAR)


class Sa2GrowthTest(unittest.TestCase):
    cols = ["VAR_1_2", "VAR_1_3", "VAR_2_429"]
    rows = {"100100": [1602, 1905, 700], "100200": [400, 420, None], "100300": [None, 30, 9], "100400": [10, 30, 9]}

    def test_like_for_like_sum(self):
        g, why = growth.sa2_growth(self.rows, self.cols, ["100100", "100200"])
        self.assertIsNone(why)
        self.assertEqual(g, round((1905 + 420) / (1602 + 400) - 1, 4))

    def test_member_without_a_count(self):
        self.assertEqual(growth.sa2_growth(self.rows, self.cols, ["100100", "100300"])[0], None)
        self.assertIn("no published count", growth.sa2_growth(self.rows, self.cols, ["100300"])[1])
        self.assertIn("no published count", growth.sa2_growth(self.rows, self.cols, ["999999"])[1])
        self.assertEqual(growth.sa2_growth(self.rows, self.cols, []), (None, "no SA2s"))

    def test_capped(self):
        g, why = growth.sa2_growth(self.rows, self.cols, ["100400"])  # +200%
        self.assertIsNone(g)
        self.assertIn("40%", why)


class PublishedGrowthTest(unittest.TestCase):
    def test_nation_and_regions(self):
        # place_summaries NZ row: 4,699,755 → 4,993,923 (+6.26%)
        self.assertEqual(growth.published_growth({"2018": 4699755, "2023": 4993923}), 0.0626)
        self.assertEqual(growth.published_growth({"2018": 669, "2023": 633}), -0.0538)  # Chatham Islands
        self.assertIsNone(growth.published_growth({"2023": 633}))
        self.assertIsNone(growth.published_growth(None))


if __name__ == "__main__":
    unittest.main()
