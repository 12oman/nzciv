"""districts builder: ANZSIC06 catalogue, FUA sums of SA2 employee counts, LQs, the district rule, badges, council seats
and check()."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import districts as D

NZ_TOTAL = 1_000_000


def nz():
    """A nation of 1,000,000 jobs: every catalogue code at 1% unless set."""
    frac = {"C": 0.09, "C113": 0.006, "C111": 0.012, "C121": 0.0035, "I48": 0.001, "I521": 0.003, "O751": 0.023,
            "O754": 0.002, "O771": 0.02, "O772": 0.003, "O760": 0.005, "B06": 0.0003, "B07": 0.0002, "B08": 0.0007,
            "A030": 0.002}
    codes = {c for d in D.CATALOG for c in [*d["anzsic"], *d["sub"]]}
    out = {c: [int(NZ_TOTAL * frac.get(c, 0.01)), int(NZ_TOTAL * frac.get(c, 0.01))] for c in codes}
    out["Total"] = [NZ_TOTAL, NZ_TOTAL]
    return out


def metrics():
    return D.Metrics(nz(), {})


def area(total, **codes):
    rec = {"Total": [total, total]}
    for c, v in codes.items():
        rec[c] = [v, v]
    return rec


class CatalogTest(unittest.TestCase):
    def test_ids_and_codes(self):
        self.assertEqual(D.IDS, ["campus", "commercial_hub", "industrial_zone", "harbor", "theater_square",
                                 "entertainment_complex", "aerodrome", "government_plaza", "encampment", "aqueduct"])
        for d in D.CATALOG:
            self.assertNotIn("naics", d)
            for code in [*d["anzsic"], *d["sub"]]:
                self.assertRegex(code, r"^[A-S](\d{2,3})?$", f"{d['id']}: {code} is not a published ANZSIC06 level")
        # the summed codes of a district are disjoint (no code inside another)
        for d in D.CATALOG:
            for a in d["anzsic"]:
                for b in d["anzsic"]:
                    self.assertTrue(a == b or not b.startswith(a), f"{d['id']}: {b} is inside {a}")

    def test_codes_checked_against_industries(self):
        published = {c: "t" for d in D.CATALOG for c in [*d["anzsic"], *d["sub"]]}
        self.assertEqual(D.check_codes(published), [])
        published.pop("C113")
        self.assertEqual(D.check_codes(published), ["C113"])

    def test_nz_badges(self):
        labels = {code: lab for d in D.CATALOG for code, lab in d["badge"]["labels"].items()}
        self.assertEqual(labels["C113"], "Dairy town")
        self.assertEqual(labels["C121"], "Wine country")
        self.assertEqual(labels["A030"], "Timber town")
        self.assertEqual(labels["C14"], "Timber town")
        self.assertEqual(labels["P810"], "University town")
        self.assertEqual(D.BY_ID["harbor"]["badge"]["label"], "Port town")
        self.assertEqual(D.BY_ID["entertainment_complex"]["badge"]["label"], "Tourism town")
        self.assertEqual(D.BY_ID["government_plaza"]["badge"]["label"], "Government town")
        self.assertNotIn("O753", D.BY_ID["government_plaza"]["anzsic"])  # local government is everywhere
        for d in D.CATALOG:
            self.assertIn(" ", d["badge"]["label"])  # nicknames, not bare adjectives


class RuleTest(unittest.TestCase):
    def test_lq_and_excess(self):
        self.assertAlmostEqual(D.lq(20000, 100000, 80000, 1_000_000), 2.5)
        self.assertIsNone(D.lq(None, 100000, 80000, 1_000_000))
        self.assertIsNone(D.lq(5, 0, 80000, 1_000_000))
        self.assertEqual(D.excess(1000, 0.8), 0)
        self.assertAlmostEqual(D.excess(1000, 4), 750)

    def test_broad_district(self):
        # 20,000 jobs; manufacturing 3,600 (LQ 2), dairy products 1,200 (LQ 10)
        ds = D.evaluate(metrics(), area(20000, C=3600, C113=1200))
        iz = next(d for d in ds if d["id"] == "industrial_zone")
        # NZ share of C + B06-B08 + A030 = 9.32%
        self.assertEqual((iz["via"], iz["sub"], iz["lq"], iz["sub_lq"]), ("broad", "C113", 1.93, 10.0))
        self.assertEqual(D.badge_for(D.badge_district(ds))["label"], "Dairy town")

    def test_specialty_district(self):
        # factory jobs at the national share, but forestry and logging at 9× with 900 jobs (≥ 600)
        ds = D.evaluate(metrics(), area(50000, C=4000, A030=900), wet=False)
        iz = next(d for d in ds if d["id"] == "industrial_zone")
        self.assertEqual((iz["via"], iz["sub"]), ("specialty", "A030"))
        self.assertLess(iz["lq"], D.MIN_LQ)

    def test_specialty_needs_jobs(self):
        ds = D.evaluate(metrics(), area(200000, C=17000, A030=500), wet=False)  # 0.25% < 0.5% and < 600
        self.assertNotIn("industrial_zone", [d["id"] for d in ds])

    def test_job_floor(self):
        # 3,000 jobs: 1% share is 30, but a district needs ≥ JOB_FLOOR (100) jobs
        self.assertNotIn("aqueduct", [d["id"] for d in D.evaluate(metrics(), area(3000, D26=60, D27=0, D28=0))])
        self.assertIn("aqueduct", [d["id"] for d in D.evaluate(metrics(), area(3000, D26=120))])

    def test_harbour_needs_water(self):
        rec = area(30000, I48=200, I521=400)
        self.assertIn("harbor", [d["id"] for d in D.evaluate(metrics(), rec, wet=True)])
        self.assertNotIn("harbor", [d["id"] for d in D.evaluate(metrics(), rec, wet=False)])

    def test_ranked_and_capped(self):
        rec = area(100000, C=15000, C113=3000, K=5000, I48=500, I521=900, H440=4000, O751=9000, O760=2000,
                   D26=3000, P810=6000)
        ds = D.evaluate(metrics(), rec)
        self.assertEqual([d["strength"] for d in ds], sorted((d["strength"] for d in ds), reverse=True))
        self.assertEqual(len(ds), D.MAX_PER_CITY)

    def test_extreme_district_names_the_badge(self):
        ds = [{"id": "industrial_zone", "lq": 1.6, "share": 0.13, "strength": 13245},
              {"id": "encampment", "lq": 12.0, "share": 0.06, "strength": 3200}]
        self.assertEqual(D.badge_district(ds)["id"], "encampment")
        ds[1]["share"] = 0.02
        self.assertEqual(D.badge_district(ds)["id"], "industrial_zone")
        self.assertIsNone(D.badge_district([]))

    def test_badge_labels(self):
        self.assertIsNone(D.badge_for(None))
        best = {"id": "industrial_zone", "lq": 1.4, "sub": "C121", "sub_lq": 7.0}
        b = D.badge_for(best)
        self.assertEqual((b["label"], b["basis"]), ("Wine country", "business_demography"))
        self.assertEqual(D.badge_for(dict(best, sub_lq=2.0))["label"], "Factory town")
        gov = {"id": "government_plaza", "lq": 3.6, "sub": "O751", "sub_lq": 4.9}
        self.assertEqual(D.badge_for(gov, capital=True)["label"], "Capital city")
        self.assertEqual(D.badge_for(gov, council_seat=True)["label"], "Council seat")
        self.assertEqual(D.badge_for(gov)["label"], "Government town")
        self.assertEqual(D.badge_for(dict(gov, sub="O771"), council_seat=True)["label"], "Government town")
        self.assertIn("4.9×", D.badge_for(gov)["text"])


class AreaTest(unittest.TestCase):
    def test_fua_records_share_split_sa2s(self):
        bd = {"sa2": {"A": {"Total": [100, 90, 3, 3], "C113": [40, 30, 3, 3]}, "B": {"Total": [10, 10, 3, 3]}}}
        recs = D.fua_records(bd, {"A": {"1001": 0.75, None: 0.25}, "B": {"1001": 1.0}})
        self.assertEqual(recs["1001"]["Total"], [85.0, 77.5])
        self.assertEqual(recs["1001"]["C113"], [30.0, 22.5])

    def test_top_groups(self):
        rec = area(20000, C113=1200, C111=100)
        top = D.top_groups(metrics(), rec, ["C113", "C111"])
        self.assertEqual([t["anzsic"] for t in top], ["C113"])  # C111 is under MIN_JOBS
        self.assertEqual(top[0]["oty_pct"], 0.0)

    def test_council_seats(self):
        towns = [t for _, _, t in D.COUNCIL_SEATS]
        for town in ("Whangārei", "Whakatāne", "Stratford", "Palmerston North", "Richmond", "Blenheim", "Greymouth"):
            self.assertIn(town, towns)
        self.assertEqual(len({r for _, r, _ in D.COUNCIL_SEATS}), len(D.COUNCIL_SEATS))  # one per region
        cols = ["sa1", "sa2", "sa3", "ta", "talb", "regc", "fua", "ifua", "tfua", "ur", "iur", "land_km2", "n_mb"]
        sa1 = []
        for i, (_, regc, town) in enumerate(D.COUNCIL_SEATS):
            sa1.append([str(i), "", "", "", "", regc, f"F{i}", "", "", f"U{i}", "", 1, 1])
        conc = {"sa1_cols": cols, "sa1": sa1, "names": {"ur": {f"U{i}": t for i, (_, _, t) in
                                                               enumerate(D.COUNCIL_SEATS)}}}
        seats = D.council_seat_fuas(conc, {"F2"})
        self.assertEqual(seats, {"F2": ["Waikato Regional Council"]})
        conc["names"]["ur"].pop("U0")
        with self.assertRaises(ValueError):
            D.council_seat_fuas(conc, set())


class CheckTest(unittest.TestCase):
    def doc(self):
        m = metrics()
        ds = D.evaluate(m, area(20000, C=3600, C113=1200))
        return {"version": 1, "vintage": "v", "year": 2026, "sources": ["statsnz_business_demography"],
                "rounded": True, "rule": {"text": D.RULE_TEXT, "ta_note": D.TA_NOTE},
                "catalog": [dict(x) for x in D.CATALOG],
                "industries": {c: {"title": "x", "nz_emp": 1} for d in D.CATALOG for c in [*d["anzsic"], *d["sub"]]},
                "national": {"emp": NZ_TOTAL},
                "cities": {"A": {"emp": 20000, "tas": ["001"], "top": [{"anzsic": "C113", "emp": 1200, "lq": 10.0}],
                                 "districts": ds, "badge": D.badge_for(ds[0])},
                           "B": None},
                "tas": {"001": {"emp": 20000, "districts": [["industrial_zone", 2.0, 3600]]}}}

    def run_check(self, doc, cities=None):
        with tempfile.TemporaryDirectory() as tmp:
            if doc is not None:
                (Path(tmp) / "districts.json").write_text(json.dumps(doc))
            if cities is not None:
                (Path(tmp) / "cities.json").write_text(json.dumps(cities))
            return D.check(Path(tmp))

    def test_missing_file_is_a_note(self):
        self.assertEqual([lv for lv, _ in self.run_check(None)], ["NOTE"])

    def test_valid(self):
        lines = self.run_check(self.doc(), [{"id": "A"}, {"id": "B"}])
        self.assertFalse([m for lv, m in lines if lv == "FAIL"], lines)

    def test_violations(self):
        cases = {
            "badge": lambda d: d["cities"]["A"].update(badge=None),
            "badge district": lambda d: d["cities"]["A"]["badge"].update(district="spaceport"),
            "basis": lambda d: d["cities"]["A"]["badge"].update(basis="ipeds"),
            "capital": lambda d: d["cities"]["A"]["badge"].update(label="Capital city"),
            "unknown": lambda d: d["cities"]["A"]["districts"].append({"id": "spaceport", "emp": 1}),
            "catalog": lambda d: d["catalog"].pop(),
            "top": lambda d: d["cities"]["A"]["top"].append({"anzsic": "Z999"}),
            "rounded": lambda d: d.update(rounded=False),
            "ta": lambda d: d["tas"].update({"1": {"emp": 1, "districts": []}}),
            "ta districts": lambda d: d["tas"]["001"].update(districts=[["industrial_zone"]]),
        }
        for what, change in cases.items():
            d = self.doc()
            change(d)
            with self.subTest(what=what):
                self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(d)), what)
        self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(self.doc(), [{"id": "A"}, {"id": "C"}])))


if __name__ == "__main__":
    unittest.main()
