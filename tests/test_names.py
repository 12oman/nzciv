import unittest

from pipeline.core.names import dual_parts, fold


class FoldTest(unittest.TestCase):
    def test_macrons_and_case(self):
        self.assertEqual(fold("Taupō"), "taupo")
        self.assertEqual(fold("WHANGĀREI"), "whangarei")
        self.assertEqual(fold("Ōhakea"), fold("ohakea"))
        self.assertEqual(fold("Manawatū-Whanganui"), "manawatu-whanganui")

    def test_precomposed_and_decomposed_agree(self):
        self.assertEqual(fold("Tāupō"), fold("Tāupō"))  # combining macron vs precomposed

    def test_dual_separator_and_spaces(self):
        self.assertEqual(fold("Aoraki / Mount Cook"), fold("Aoraki/Mount Cook"))
        self.assertEqual(fold("  Lake  Taupō /Taupōmoana "), "lake taupo/taupomoana")

    def test_other_accents_kept(self):
        self.assertEqual(fold("Café"), "café")
        self.assertEqual(fold(None), "")

    def test_dual_parts(self):
        self.assertEqual(dual_parts("Aoraki/Mount Cook"), ["Aoraki", "Mount Cook"])
        self.assertEqual(dual_parts("Lake Taupō / Taupōmoana"), ["Lake Taupō", "Taupōmoana"])
        self.assertEqual(dual_parts("Wellington"), ["Wellington"])


if __name__ == "__main__":
    unittest.main()
