"""sources.statsnz_business_demography: area/industry parsing, the two-year streaming reduction, sentinels, names.

Tiny inline samples only; no network.
"""

import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from pipeline.sources import statsnz_business_demography as bd

HEADER = "anzsic06,Area,year,geo_count,ec_count\n"
ROWS = """Total,RTotal,2026,90,1000
Total,TTotal,2026,90,1000
A,RTotal,2026,30,400
A01,RTotal,2026,30,400
A011,RTotal,2026,30,400
C,RTotal,2026,60,600
Total,R09,2026,60,700
Total,T047,2026,60,700
Total,C07610,2026,3,20
Total,A100100,2026,9,25
A,A100100,2026,6,C
A011,A100100,2026,6,15
C,A100100,2026,3,..
Total,RTotal,2025,87,990
A,RTotal,2025,27,380
B,RTotal,2025,3,6
Total,A100100,2025,6,20
A011,A100200,2025,3,3
Total,RTotal,2024,999,9999
Z99,RTotal,2024,1,1
"""


def _rows(text):
    return [line.split(",") for line in text.strip().splitlines()]


def _xlsx() -> bytes:
    """A minimal two-sheet xlsx (inline strings) like the release's metadata workbook."""
    m = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

    def sheet(rows):
        body = "".join(
            f'<row r="{i}">' + "".join(f'<c r="{col}{i}" t="inlineStr"><is><t>{v}</t></is></c>'
                                        for col, v in zip("ABC", row)) + "</row>"
            for i, row in enumerate(rows, 1))
        return f'<worksheet xmlns="{m}"><sheetData>{body}</sheetData></worksheet>'

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{m}" xmlns:r="{r}"><sheets>'
                   '<sheet name="LookupAREA" sheetId="1" r:id="rId1"/>'
                   '<sheet name="LookupANZSIC06" sheetId="2" r:id="rId2"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                   '<Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", sheet([
            ["Area", "Description", "Sort Order"], ["RTotal", "Total NZ", "1"], ["R09", "Wellington Region", "2"],
            ["T047", "Wellington City", "3"], ["C07610", "Waitemata Local Board Area", "4"]]))
        z.writestr("xl/worksheets/sheet2.xml", sheet([
            ["Anzsic06", "Description", "SortOrder"], ["Total", "Total Industry", "1"],
            ["A", "A Agriculture, Forestry and Fishing", "2"], ["B", "B Mining", "3"], ["C", "C Manufacturing", "4"],
            ["A01", "A01 Agriculture", "5"], ["A011", "A011 Nursery and Floriculture Production", "6"]]))
    return buf.getvalue()


class HelpersTest(unittest.TestCase):
    def test_count_sentinels(self):
        for v in ("", " ", "C", "..", "S", "-999", "-997", "NULL", "Suppress", None):
            self.assertIsNone(bd.count(v), v)
        self.assertEqual(bd.count("0"), 0)
        self.assertEqual(bd.count(" 2446100 "), 2446100)

    def test_parse_area(self):
        self.assertEqual(bd.parse_area("RTotal"), ("nz", None))
        self.assertEqual(bd.parse_area("TTotal"), ("nz_ta", None))
        self.assertEqual(bd.parse_area("CTotal"), ("auckland_lb", None))
        self.assertEqual(bd.parse_area("R99"), ("region", "99"))
        self.assertEqual(bd.parse_area("T076"), ("ta", "076"))
        self.assertEqual(bd.parse_area("C07621"), ("local_board", "07621"))
        self.assertEqual(bd.parse_area("A100301"), ("sa2", "100301"))
        for bad in ("X01", "R1", "A1234", "Total"):
            with self.assertRaises(ValueError):
                bd.parse_area(bad)

    def test_level(self):
        self.assertEqual(bd.level("Total"), "total")
        self.assertEqual(bd.level("S"), "division")
        self.assertEqual(bd.level("O76"), "subdivision")
        self.assertEqual(bd.level("O760"), "group")
        for bad in ("Z", "A0111", "a01"):
            with self.assertRaises(ValueError):
                bd.level(bad)

    def test_clean_title(self):
        self.assertEqual(bd.clean_title("C12  Beverage and Tobacco Product Manufacturing", "C12"),
                         "Beverage and Tobacco Product Manufacturing")
        self.assertEqual(bd.clean_title("Total Industry", "Total"), "Total Industry")


class ReduceTest(unittest.TestCase):
    def setUp(self):
        self.d = bd.reduce_rows(_rows(ROWS))

    def test_years_and_levels(self):
        d = self.d
        self.assertEqual((d["year"], d["prev_year"]), (2026, 2025))
        # 2024 rows are skipped before parsing, so the unknown code there never raises
        self.assertEqual(d["levels"], {"division": ["A", "B", "C"], "subdivision": ["A01"], "group": ["A011"]})
        self.assertEqual(d["stats"]["rows"], 20)
        self.assertEqual(d["stats"]["rows_2026"], 13)
        self.assertEqual(d["stats"]["rows_2025"], 5)

    def test_cells(self):
        d = self.d
        self.assertEqual(d["nz"]["Total"], [1000, 990, 90, 87])
        self.assertEqual(d["nz"]["A"], [400, 380, 30, 27])
        self.assertEqual(d["nz"]["C"], [600, 0, 60, 0])        # no 2025 row → 0
        self.assertEqual(d["nz"]["B"], [0, 6, 0, 3])           # no 2026 row → 0
        self.assertEqual(d["nz_ta"]["Total"][0], 1000)
        self.assertEqual(d["region"]["09"]["Total"][0], 700)
        self.assertEqual(d["ta"]["047"]["Total"][0], 700)
        self.assertEqual(d["local_board"]["07610"]["Total"][0], 20)
        self.assertEqual(d["sa2"]["100100"]["Total"], [25, 20, 9, 6])
        self.assertEqual(d["sa2"]["100200"]["A011"], [0, 3, 0, 3])

    def test_suppressed_is_none_never_zero(self):
        d = self.d
        self.assertIsNone(d["sa2"]["100100"]["A"][0])
        self.assertEqual(d["sa2"]["100100"]["A"][2], 6)
        self.assertIsNone(d["sa2"]["100100"]["C"][0])
        self.assertEqual(d["stats"]["suppressed"], 2)

    def test_checks(self):
        c = bd.checks(self.d)
        self.assertEqual(c["nz_ec"], 1000)
        self.assertEqual(c["sum_divisions_ec"], 1000)
        self.assertEqual(c["sum_sa2_ec"], 25)
        self.assertEqual(c["sum_sa2_division_ec"], 0)          # both SA2 division cells are suppressed
        self.assertEqual(c["n_sa2"], 2)

    def test_extra_ec_years(self):
        d = bd.reduce_rows(_rows(ROWS.replace("Z99,", "A,") + "A011,A100100,2024,3,12\nTotal,R09,2024,6,C"), (2024,))
        self.assertEqual(d["ec_by_year"]["2024"]["sa2"], {"100100": {"A011": 12}})
        self.assertEqual(d["ec_by_year"]["2024"]["region"], {"09": {"Total": None}})   # suppressed stays None
        self.assertEqual(d["nz"]["Total"], [1000, 990, 90, 87])
        self.assertEqual(bd.reduce_rows(_rows(ROWS))["ec_by_year"], {})

    def test_rejects_ascending_years(self):
        with self.assertRaises(ValueError):
            bd.reduce_rows(_rows("Total,RTotal,2025,1,1\nTotal,RTotal,2026,1,1"))
        with self.assertRaises(ValueError):
            bd.reduce_rows([])


class ProcessTest(unittest.TestCase):
    def test_process_from_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            with zipfile.ZipFile(tmp / bd.ZIP_FILE, "w") as z:
                z.writestr("geographic-units-february-2026.csv",
                           "﻿" + HEADER + ROWS.replace("Z99,", "A,") + "A011,A100100,2024,3,12\n")
                z.writestr("metadata.xlsx", _xlsx())

            class Local(bd.StatsnzBusinessDemography):
                raw_dir = tmp

            out = Local().process()
        self.assertEqual(out["_files"], [bd.ZIP_FILE])
        self.assertIn("February 2026", out["vintage"])
        self.assertEqual(out["cols"], ["ec", "ec_prev", "gc", "gc_prev"])
        self.assertEqual(out["industries"]["A011"], "Nursery and Floriculture Production")
        self.assertEqual(next(iter(out["industries"])), "Total")
        self.assertEqual(out["areas"]["region"], {"09": "Wellington Region"})
        self.assertEqual(out["areas"]["local_board"], {"07610": "Waitemata Local Board Area"})
        self.assertEqual(out["sa2"]["100100"]["A011"], [15, 0, 6, 0])
        self.assertEqual(out["stats"]["suppressed"], 2)
        # February 2024 (inside YE March 2024, the GDP year) is kept for regions and SA2s: the GDP weights
        self.assertEqual(out["ec_by_year"]["2024"]["sa2"], {"100100": {"A011": 12}})
        self.assertIn("randomly rounded", out["rounding"]["text"])


if __name__ == "__main__":
    unittest.main()
