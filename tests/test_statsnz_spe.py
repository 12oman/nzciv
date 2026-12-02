"""sources.statsnz_spe: name → code matching, table parsing, base check and release stitching.

Tiny inline samples only (a minimal xlsx is written to a temp dir); no network.
"""

import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.sax.saxutils import escape

from pipeline.core import fetch
from pipeline.sources import statsnz_spe as spe


def _col(i):
    return chr(ord("A") + i)


def write_xlsx(path: Path, sheets: dict[str, list[list[str]]]) -> None:
    """A minimal workbook with inline-string cells (enough for _resource_util.xlsx_rows)."""
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rns = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns} {rns}><sheets>' + "".join(
            f'<sheet name="{escape(n)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, n in enumerate(sheets))
            + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
                       f'<Relationship Id="rId{i + 1}" Target="worksheets/sheet{i + 1}.xml"/>'
                       for i in range(len(sheets))) + "</Relationships>")
        for i, rows in enumerate(sheets.values()):
            body = "".join(
                f'<row r="{r + 1}">' + "".join(
                    f'<c r="{_col(c)}{r + 1}" t="inlineStr"><is><t>{escape(v)}</t></is></c>'
                    for c, v in enumerate(cells) if v != "") + "</row>"
                for r, cells in enumerate(rows))
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", f"<worksheet {ns}><sheetData>{body}</sheetData></worksheet>")


FOOT = ["1. The estimated resident population is based on the {base} census usually resident population count",
        "2. Boundaries at 1 January {rel}."]


def tables(rel: int, years: list[int], base: int = 2023, value=lambda code, y: 1000, drop_lb: bool = False):
    hdr = [str(years[0])] + [f"{y} P" for y in years[1:]]
    t1 = [["Table 1"], ["Regional council area(2)", "At 30 June"], [""] + hdr]
    for code, name in spe.REGIONS.items():
        t1.append([f"{name} region"] + [str(value(code, y)) for y in years])
    t1.append(["North Island regions"] + ["9"] * 3)
    t1.append(["South Island regions"] + ["9"] * 3)
    t1.append(["New Zealand(3)"] + [str(5_300_000 + y - years[0]) for y in years])
    t1 += [[f.format(base=base, rel=rel)] for f in FOOT]
    t2 = [["Table 2"], ["Territorial authority and Auckland local board area(2)", "", "At 30 June"], ["", ""] + hdr]
    for code, name in spe.TAS.items():
        t2.append([name.lower().replace("ā", "a")] + [""] + [str(value(code, y)) for y in years])
        if code == "076" and not drop_lb:
            t2 += [["", f"{lb} local board area"] + ["5"] * 3 for lb in spe.LOCAL_BOARDS.values()]
    t2.append(["New Zealand(3)", ""] + [str(5_300_000 + y - years[0]) for y in years])
    t2 += [[f.format(base=base, rel=rel)] for f in FOOT]
    return {"Contents": [["x"]], "Table 1": t1, "Table 2": t2}


class HelpersTest(unittest.TestCase):
    def test_codes(self):
        self.assertEqual(spe.region_code("Manawatū-Whanganui region"), "08")
        self.assertEqual(spe.region_code("Manawatu-Whanganui region"), "08")
        self.assertEqual(spe.region_code("Auckland region"), "02")
        self.assertEqual(spe.region_code("New Zealand(3)"), "NZ")
        self.assertEqual(spe.region_code("South Island regions"), "SI")
        self.assertIsNone(spe.region_code("Area outside region"))
        self.assertEqual(spe.ta_code("Whangārei district"), "002")
        self.assertEqual(spe.ta_code("Whangarei district"), "002")
        self.assertEqual(spe.ta_code("Chatham Islands territory"), "067")
        self.assertEqual(spe.ta_code("Auckland"), "076")
        self.assertEqual(spe.lb_code("Ōrākei local board area"), "07614")
        self.assertEqual(spe.lb_code("Aotea/Great Barrier local board area"), "07608")
        self.assertEqual((len(spe.TAS), len(spe.REGIONS), len(spe.LOCAL_BOARDS)), (67, 16, 21))

    def test_count_sentinels(self):
        self.assertEqual(spe.count("1802700"), 1802700)
        self.assertEqual(spe.count("10850.0"), 10850)
        for s in ("", "..", "C", "S", None):
            self.assertIsNone(spe.count(s))

    def test_year_columns(self):
        self.assertEqual(spe.year_columns({"A": "", "B": "2024", "C": "2025 P", "D": "2026 P"}),
                         {"B": (2024, False), "C": (2025, True), "D": (2026, True)})
        self.assertEqual(spe.year_columns({"A": "Table 1"}), {})

    def test_parse_table(self):
        rows = [{"A": "Table 1"}, {"A": "", "B": "2023", "C": "2024 P"},
                {"A": "Northland region", "B": "198500", "C": "200400"},
                {"A": "Gisborne region", "B": "..", "C": "52800"},
                {"A": "Atlantis region", "B": "1", "C": "2"},
                {"A": "New Zealand(3)", "B": "5200000", "C": "5290000"},
                {"A": "1. The estimated resident population is based on the 2023 census usually resident"},
                {"A": "2. Boundaries at 1 January 2025."}]
        t = spe.parse_table(rows, spe.region_code)
        self.assertEqual(t["years"], [2023, 2024])
        self.assertEqual(t["provisional"], [2024])
        self.assertEqual(t["areas"]["01"]["pop"], {2023: 198500, 2024: 200400})
        self.assertIsNone(t["areas"]["05"]["pop"][2023])  # suppressed → None, never 0
        self.assertEqual(t["areas"]["NZ"]["name"], "New Zealand")
        self.assertEqual(t["unmatched"], ["Atlantis region"])
        self.assertEqual((t["base"], t["boundaries"]), (2023, 2025))

    def test_stitch_newer_release_wins(self):
        old = {"release": 2025, "areas": {"01": {"name": "a", "pop": {2023: 1, 2024: 2, 2025: 3}}}}
        new = {"release": 2026, "areas": {"01": {"name": "b", "pop": {2024: 20, 2025: 30, 2026: 40}}}}
        recs, src = spe.stitch([old, new])
        self.assertEqual(recs["01"]["series"], {"2023": 1, "2024": 20, "2025": 30, "2026": 40})
        self.assertEqual(src, {2023: 2025, 2024: 2026, 2025: 2026, 2026: 2026})


class ProcessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raw = Path(self.tmp.name)
        for p in (mock.patch.object(fetch, "RAW", self.raw), mock.patch("pipeline.core.source.RAW", self.raw)):
            p.start()
            self.addCleanup(p.stop)
        (self.raw / "statsnz_spe").mkdir()

    def write(self, **kw25):
        (rel25, _, f25), (rel26, _, f26) = [(r, u, f) for r, u, f in spe.RELEASES]
        write_xlsx(self.raw / "statsnz_spe" / f25, tables(2025, [2023, 2024, 2025], **kw25))
        write_xlsx(self.raw / "statsnz_spe" / f26,
                   tables(2026, [2024, 2025, 2026], value=lambda c, y: 2000 if y == 2024 else 1000))

    def test_process(self):
        self.write()
        with mock.patch("builtins.print"):
            out = spe.StatsnzSpe().process()
        self.assertEqual(out["base"], 2023)
        self.assertEqual(out["years"], [2023, 2024, 2025, 2026])
        self.assertEqual(out["provisional_years"], [2025, 2026])
        self.assertEqual(out["year_source"], {"2023": 2025, "2024": 2026, "2025": 2026, "2026": 2026})
        self.assertEqual(out["regions"]["08"]["name"], "Manawatū-Whanganui")
        self.assertEqual(out["regions"]["01"]["series"], {"2023": 1000, "2024": 2000, "2025": 1000, "2026": 1000})
        self.assertEqual(out["tas"]["002"]["name"], "Whangarei District")
        self.assertEqual(len(out["tas"]), 67)
        self.assertEqual(len(out["local_boards"]), 21)
        self.assertEqual(out["nation"]["series"]["2025"], 5_300_001)
        self.assertEqual(len(out["_files"]), 2)
        self.assertNotIn("99", out["regions"])

    def test_refuses_a_different_base(self):
        self.write(base=2018)
        with mock.patch("builtins.print"), self.assertRaisesRegex(RuntimeError, "2018 census"):
            spe.StatsnzSpe().process()

    def test_missing_local_boards_is_an_error(self):
        self.write(drop_lb=True)
        with mock.patch("builtins.print"), self.assertRaisesRegex(RuntimeError, "21 local boards"):
            spe.StatsnzSpe().process()


if __name__ == "__main__":
    unittest.main()
