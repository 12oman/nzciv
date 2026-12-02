"""citizens builder: census VAR sums, SA2 → FUA shares, largest-remainder figures, null rows, specialists, check()."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import citizens as C


def rec(scale=1.0, occupations=None, drop=()):
    """Summed census fields for one area (every citizen VAR filled)."""
    r = {f: 0.0 for f in C.ALL_FIELDS}
    occ = occupations or {701: 18, 702: 27, 703: 12, 704: 9, 705: 11, 706: 8, 707: 6, 708: 9}
    for n, v in occ.items():
        r[f"VAR_2_{n}"] = v * scale
    for n in range(49, 68):  # 19 five-year groups: 3 child, 4 young, 6 midlife, 6 elder
        r[f"VAR_1_{n}"] = 6 * scale
    for n, v in {773: 17, 775: 60, 776: 6, 777: 4, 778: 4, 779: 1, 780: 2, 781: 4, 782: 0.5, 783: 1.5}.items():
        r[f"VAR_2_{n}"] = v * scale
    for n, v in {238: 15, 239: 10, 240: 12, 241: 14, 242: 6, 243: 7, 244: 6, 245: 16, 246: 5, 247: 5, 248: 1,
                 249: 3}.items():
        r[f"VAR_2_{n}"] = v * scale
    for n, v in {124: 71, 125: 2, 126: 4, 127: 5, 128: 3, 129: 1, 130: 12, 131: 1, 132: 1}.items():
        r[f"VAR_1_{n}"] = v * scale
    for f in drop:
        r[f] = None
    return r


class LargestRemainderTest(unittest.TestCase):
    def test_sums_exactly(self):
        for vals in ({"a": 1, "b": 1, "c": 1}, {"a": 0.2, "b": 0.3, "c": 99.5}, {"a": 7, "b": 0, "c": 13}):
            for n in (1, 10, 20):
                self.assertEqual(sum(C.largest_remainder(vals, n).values()), n)

    def test_proportional_and_deterministic(self):
        self.assertEqual(C.largest_remainder({"a": 50, "b": 30, "c": 20}, 10), {"a": 5, "b": 3, "c": 2})
        self.assertEqual(C.largest_remainder({"a": 1, "b": 1, "c": 1}, 1), {"a": 1, "b": 0, "c": 0})

    def test_zero_and_negative(self):
        self.assertEqual(C.largest_remainder({"a": 0, "b": 0}, 10), {"a": 0, "b": 0})
        self.assertEqual(C.largest_remainder({"a": -5, "b": 5}, 4), {"a": 0, "b": 4})


class GroupsTest(unittest.TestCase):
    def test_contract_keys_and_fields(self):
        self.assertEqual([g["key"] for g in C.GROUPS["workforce"]],
                         ["executive", "professional", "technician", "healer", "clerk", "service", "maker", "labourer"])
        self.assertEqual([g["key"] for g in C.GROUPS["nativity"]],
                         ["nz_born", "pacific", "asia", "uk_ireland", "other_overseas"])
        # ANZSCO major groups 701..708, each once; the residual (709) and totals are left out
        occ = [f for g in C.GROUPS["workforce"] for f in g["_fields"]]
        self.assertEqual(occ, [f"VAR_2_{n}" for n in range(701, 709)])
        # every 5-year age group once
        ages = sorted(int(f.split("_")[2]) for g in C.GROUPS["age"] for f in g["_fields"])
        self.assertEqual(ages, list(range(49, 68)))
        # 'did not go to work today' (774) is not in any commute group
        self.assertNotIn("VAR_2_774", [f for g in C.GROUPS["commute"] for f in g["_fields"]])
        for gs in C.GROUPS.values():
            fields = [f for g in gs for f in g["_fields"]]
            self.assertEqual(len(fields), len(set(fields)), "a field counts in one category only")

    def test_no_born_in_state(self):
        self.assertNotIn("born_in_state", [g["key"] for g in C.GROUPS["nativity"]])


class RowTest(unittest.TestCase):
    def test_rows_add_up(self):
        r = rec()
        w = C.row(r, "workforce")
        self.assertEqual(w["counts"]["executive"], 18)
        self.assertEqual(sum(w["counts"].values()), w["total"])
        self.assertEqual(sum(w["figures"].values()), 20)
        age = C.row(r, "age", median=38.44)
        self.assertEqual(age["counts"], {"child": 18, "young": 24, "midlife": 36, "elder": 36})
        self.assertEqual(age["median"], 38.4)
        com = C.row(r, "commute")
        self.assertEqual(com["counts"]["drove"], 66)
        self.assertEqual(com["counts"]["transit"], 6)  # bus 4 + train 1 + ferry 0.5 → 5.5 → 6
        self.assertEqual(sum(com["figures"].values()), 10)
        edu = C.row(r, "education")
        self.assertNotIn("figures", edu)
        self.assertEqual(edu["counts"]["school"], 39)  # levels 1-3 + overseas secondary
        self.assertAlmostEqual(edu["degree_plus"], 27 / 100, places=3)
        nat = C.row(r, "nativity")
        self.assertEqual(nat["counts"]["other_overseas"], 8)
        self.assertEqual(nat["overseas_born"], 0.29)
        self.assertIsNone(C.row(r, "age")["median"])

    def test_suppressed_is_null_not_zero(self):
        r = rec(drop=["VAR_2_701"])
        self.assertIsNone(C.row(r, "workforce"))
        full = C.full_row(r, None, True)
        self.assertIsNone(full["workforce"])
        self.assertIsNotNone(full["age"])
        self.assertIsNone(C.full_row(None, None, True))
        self.assertIsNone(C.full_row({f: None for f in C.ALL_FIELDS}, None, True))

    def test_specialists_from_unrounded_shares(self):
        nat = C.full_row(rec(), None, True)
        city = C.full_row(rec(occupations={701: 18, 702: 60, 703: 12, 704: 9, 705: 11, 706: 8, 707: 1, 708: 9}),
                          nat, False)
        sp = city["specialists"]
        self.assertEqual((sp[0]["row"], sp[0]["key"]), ("workforce", "professional"))
        self.assertGreaterEqual(sp[0]["ratio"], C.SPECIALIST_HIGH)
        self.assertTrue(any(s["key"] == "maker" and s["ratio"] <= C.SPECIALIST_LOW for s in sp))
        self.assertFalse(city["reliable"])
        highs = [s for s in sp if s["ratio"] >= 1]
        self.assertEqual(highs, sorted(highs, key=lambda s: -s["ratio"]))
        self.assertNotIn("_raw", C.strip_raw(city)["workforce"])


class SharesTest(unittest.TestCase):
    def conc(self):
        cols = ["sa1", "sa2", "sa3", "ta", "talb", "regc", "fua", "ifua", "tfua", "ur", "iur", "land_km2", "n_mb"]
        rows = [["1", "A", "", "", "", "01", "1001", "101", "", "u1", "", 1, 1],
                ["2", "A", "", "", "", "01", "9001", "901", "", "u2", "", 1, 1],
                ["3", "B", "", "", "", "01", "1001", "101", "", "u1", "", 1, 1]]
        return {"sa1_cols": cols, "sa1": rows,
                "sa2_main": {"A": {"fua": "1001"}, "B": {"fua": "1001"}, "C": {"fua": "1001"}}}

    def census(self):
        return {"sa1": {"cols": ["VAR_1_3"], "rows": {"1": [300], "2": [100], "3": [50]}},
                "sa2": {"cols": ["VAR_2_701"], "rows": {"A": [40], "B": [9], "C": [None], "D": [3]}}}

    def test_split_sa2_shared_by_population(self):
        sh = C.sa2_fua_shares(self.conc(), self.census(), {"1001"})
        self.assertEqual(sh["A"], {"1001": 0.75, None: 0.25})
        self.assertEqual(sh["B"], {"1001": 1.0})
        self.assertEqual(sh["C"], {"1001": 1.0})  # no people: its main FUA
        fua, nz = C.area_sums(self.census()["sa2"]["rows"], ["VAR_2_701"], sh, ["VAR_2_701"])
        self.assertEqual(fua["1001"]["VAR_2_701"], 40 * 0.75 + 9)  # C is suppressed: left out, not 0
        self.assertEqual(nz["NZ"]["VAR_2_701"], 52)  # D has no concordance row: NZ only


class CheckTest(unittest.TestCase):
    def doc(self):
        nat = C.strip_raw(C.full_row(rec(), None, True))
        nat.pop("reliable")
        nat["specialists"] = []
        groups = {n: [{k: v for k, v in g.items() if k != "_fields"} for g in gs] for n, gs in C.GROUPS.items()}
        return {"version": 1, "vintage": "2023 Census", "year": 2023, "sources": ["census23"], "rounded": True,
                "figures": dict(C.FIGURES), "rows": dict(C.ROW_LABELS), "groups": groups, "rule": {"text": "t"},
                "national": nat,
                "cities": {"1": C.strip_raw(C.full_row(rec(2), C.full_row(rec(), None, True), True)), "2": None}}

    def run_check(self, doc, cities=None):
        with tempfile.TemporaryDirectory() as tmp:
            if doc is not None:
                (Path(tmp) / "citizens.json").write_text(json.dumps(doc))
            if cities is not None:
                (Path(tmp) / "cities.json").write_text(json.dumps(cities))
            return C.check(Path(tmp))

    def test_missing_file_is_a_note(self):
        self.assertEqual([lv for lv, _ in self.run_check(None)], ["NOTE"])

    def test_valid(self):
        lines = self.run_check(self.doc(), [{"id": "1"}, {"id": "2"}])
        self.assertFalse([m for lv, m in lines if lv == "FAIL"], lines)

    def test_violations(self):
        cases = {
            "figures": lambda d: d["cities"]["1"]["workforce"]["figures"].update(executive=99),
            "total": lambda d: d["national"]["age"].update(total=1),
            "groups": lambda d: d["groups"]["age"].pop(),
            "rounded": lambda d: d.update(rounded=False),
            "overseas": lambda d: d["cities"]["1"]["nativity"].update(overseas_born=0.9),
            "reliable": lambda d: d["cities"]["1"].update(reliable="yes"),
        }
        for what, change in cases.items():
            d = self.doc()
            change(d)
            with self.subTest(what=what):
                self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(d)), what)
        self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(self.doc(), [{"id": "1"}, {"id": "3"}])))


if __name__ == "__main__":
    unittest.main()
