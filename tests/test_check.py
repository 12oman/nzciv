"""pipeline.check on a tiny synthetic dataset (a 3×2 grid) in the DATA_CONTRACTS v3 shapes: world, cities (FUAs),
regions, nation, lenses, resources, sources, plus the interims check reads (_world, census23, statsnz_regional_gdp)."""

import copy
import json
import math
import tempfile
import unittest
from pathlib import Path

from pipeline import check
from pipeline.build.lenses import VALUES_RULE
from pipeline.build.yields import GDP_INDUSTRIES, GDP_LINES, INDUSTRIES, gdp_lines

HEX_AREA = 1.5 * math.sqrt(3) * 25.0**2
GDP_YEAR = 2024
SRC_KEYS = sorted({p for _, parts, _ in GDP_LINES.values() for p in parts})


def published(scale: float) -> dict:
    """A published regional GDP row (statsnz_regional_gdp shape): every source line `scale` × NZ$1 m."""
    by = {k: int(scale * 1_000_000) for k in SRC_KEYS}
    lines = gdp_lines(by)
    return {"gdp": {str(GDP_YEAR): sum(lines.values())}, "by_industry": {str(GDP_YEAR): by}}


def lines_of(pub: dict) -> dict:
    return gdp_lines(pub["by_industry"][str(GDP_YEAR)])


def split(lines: dict, shares: dict) -> tuple[dict, dict]:
    """{fua: {key: nzd}}, {key: nzd} with the rest last (shares of 0.1 m multiples; the fixture's lines are whole m)."""
    parts = {f: {k: round(v * s) for k, v in lines.items()} for f, s in shares.items()}
    rest = {k: v - sum(parts[f][k] for f in parts) for k, v in lines.items()}
    return parts, rest


def gdp_parts(lines: dict, shares: dict) -> dict:
    parts, rest = split(lines, shares)
    return {"fuas": {f: sum(p.values()) for f, p in parts.items()}, "rest": sum(rest.values()),
            "by_industry": {k: {"fuas": {f: parts[f][k] for f in parts}, "rest": rest[k]} for k in lines}}


def econ(pop, gdp_lines_, yields=None, growth=0.031):
    gdp = sum(gdp_lines_.values())
    ys = {"food": 10, "production": 20, "gold": gdp, "science": 5, "culture": None} if yields is None else yields
    return {"population": pop, "employed": 500, "yields": ys,
            "jobs": {k: (10 if k == "agriculture" else None) for k in INDUSTRIES},
            "median_income": 60000, "median_rent": 450, "median_basis": "urban core X", "home_value": None,
            "unemployment": 0.05, "rent_burden": None, "gdp": gdp, "gdp_year": GDP_YEAR,
            "gdp_by_industry": dict(gdp_lines_), "gdp_undisclosed": None, "gdp_estimated": None,
            "growth": growth, "growth_years": [2018, 2023]}


def world_v3():
    """The world part of the fixture (DATA_CONTRACTS v3): grid 3×2, cells 0 and 1 Northland (TAs 001/002), cells 3
    and 4 Auckland, cells 2 and 5 sea. No inset (the inset rules have their own tests below)."""
    owner = [0, 0, -1, 1, 1, -1]
    return {
        "version": 3, "grid": {"radius": 25.0, "cols": 3, "rows": 2}, "width": 120.0, "height": 60.0, "margin": 0,
        "projection": {"kind": "albers", "lat1": -36.0, "lat2": -46.0, "lat0": -41.0, "lon0": 173.0, "R": 6371.0088,
                       "min_x": -100.0, "max_y": 700.0, "margin": 0, "insets": []},
        "owner": owner, "ta": [0, 0, -1, 1, 1, -1], "elev": [10, 20, -50, 30, 40, -100],
        "water": [0, 0, 1, 0, 0, 1], "relief": [0, 1, 0, 0, 2, 0], "cover": [1, 7, 0, 9, 5, 0],
        "pct": {k: [(50 if k == "forest" else 20 if k == "indigenous" else 0) if o >= 0 else 0 for o in owner]
                for k in check.PCT_KEYS},
        "tables": {
            "water": [{"id": i, "name": n} for i, n in enumerate(["Land", "Ocean", "Coast", "Lake"])],
            "relief": [{"id": i, "name": n} for i, n in enumerate(["Flat", "Hills", "Mountains", "Peaks"])],
            "cover": [{"id": 0, "key": "none", "name": "None"}]
            + [{"id": i, "key": k, "name": k, "color": "#123456", "lcdb": [i]} for i, k in enumerate(check.COVER_KEYS) if i],
        },
        "regions": [{"code": "01", "abbr": "NTL", "name": "Northland", "full": "Northland Region", "ranked": True},
                    {"code": "02", "abbr": "AUK", "name": "Auckland", "full": "Auckland", "ranked": True}],
        "tas": [{"code": "001", "name": "Far North District"}, {"code": "002", "name": "Whangarei District"}],
        "rivers": [{"name": "Wairoa", "rank": 1, "pts": [1.0, 1.0, 50.0, 30.0]}],
    }


def nz_lenses() -> list[dict]:
    """The rest of the required NZ lens set (pipeline/build/lenses.py REQUIRED_LENSES) on the 3×2 fixture: every lens
    has a note and source; Māori data lenses carry the Te Kāhui Raraunga caveat; deprivation is a decile."""
    from pipeline.build import lenses as L

    out = []
    for lid, src in L.REQUIRED_LENSES.items():
        if lid == "density":
            continue
        kind = L.CENSUS[lid][0] if lid in L.CENSUS else "land"
        lens = {"id": lid, "group": "people", "name": lid, "icon": "l-x", "emoji": "*", "unit": "", "format": "pct",
                "scale": "linear", "domain": [0, 1], "ramp": ["#3e2b60", "#ffffff"], "higher_is": "neutral",
                "source": src, "unit_level": "hex" if kind == "land" else "unit", "description": "d",
                "note": "Census counts are randomly rounded to base 3.", "values": [0.5, 0.25, 0.5, 0.75]}
        if lid in L.MAORI_LENSES:
            lens.update(maori_data=True, maori_caveat=L.MAORI_DATA, note=L.MAORI_DATA + " Randomly rounded.",
                        ramp=["#3e2b60", "#ffffff"] if lid == "te_reo" else ["#45285a", "#f3def2"])
        if kind == "median":
            lens.update(format="nzd", domain=[1, 100], values=[40, 50, 60, 70])
        if kind == "decile":
            lens.update(format="int", domain=[1, 10], values=[1, 5, 10, 7], note=L.DEPRIVATION_NOTE)
        if kind == "category":
            cats = [{k: c[k] for k in ("id", "name", "color")} for c in L.RELIGION_CATEGORIES]
            lens.update(format="category", categories=cats, ramp=[c["color"] for c in cats], domain=[0, len(cats) - 1],
                        values=[0, 4, 1, 0])
        out.append(lens)
    return out


def dataset():
    """A v3 world plus every other v3 file: two cities in Northland (Wellington 1004, the capital, and Whangārei 2001),
    two regions (Northland with both FUAs, Auckland with none), the nation, one density lens, one resource."""
    world = world_v3()
    pub = {"01": published(1.0), "02": published(0.5)}
    nat_pub = published(1.5)
    ntl, auk = lines_of(pub["01"]), lines_of(pub["02"])
    shares = {"1004": 0.6, "2001": 0.1}
    parts, _ = split(ntl, shares)
    big_ys = {"food": 10, "production": 20, "gold": sum(parts["1004"].values()), "science": 5, "culture": None}
    small_ys = {**big_ys, "gold": sum(parts["2001"].values())}
    # Ranks: equal values keep population order; Whangārei has the higher GDP per person (fewer people).
    city_ranks = {"population": 1, "gdp": 1, "gdp_per_capita": 2, "growth": 1,
                  **{k: (None if v is None else 1) for k, v in big_ys.items()}}
    common = {"fua_class_name": "Metropolitan area", "population_note": "≈ sum of rounded counts",
              "gdp_basis": "apportioned", "growth_note": None, "pop_series": None}
    cities = [
        {"id": "1004", "name": "Wellington", "full": "Wellington functional urban area (Metropolitan area)",
         "regions": ["NTL"], "fua_class": "metropolitan", "capital": True, "x": 1.0, "y": 1.0, "cell": 0,
         **common, **econ(1000, parts["1004"], big_ys), "gdp_estimated": list(GDP_LINES), "tas": ["001"],
         "footprint": [0, 1], "ranks": city_ranks, "peers": ["2001"]},
        {"id": "2001", "name": "Whangārei", "full": "Whangārei functional urban area (Large regional centre)",
         "regions": ["NTL"], "fua_class": "large_regional", "capital": False, "x": 40.0, "y": 40.0, "cell": 4,
         **common, **econ(10, parts["2001"], small_ys), "gdp_estimated": list(GDP_LINES), "tas": ["002"],
         "footprint": [3, 4], "fua_class_name": "Large regional centre",
         "ranks": {k: (None if v is None else (1 if k == "gdp_per_capita" else 2)) for k, v in city_ranks.items()},
         "peers": ["1004"]},
    ]
    cities[1]["pop_series"] = {"2023": 11, "2026": 12}
    # Two regions, so ranks have an order to check. Yields: NTL > AUK except culture (null in both).
    ntl_ys = {"food": 10, "production": 20, "gold": sum(ntl.values()), "science": 5, "culture": None}
    auk_ys = {k: (None if v is None else v / 2) for k, v in ntl_ys.items()}
    ranks = {k: (None if v is None else 1) for k, v in ntl_ys.items()}
    land = {k: (0.5 if k == "forest" else 0.2 if k == "indigenous" else 0.0) for k in check.PCT_KEYS}
    energy = {"unit": "MW", "total": 100, "by_type": {"hydro": 100}, "sites": {"hydro": 1}, "note": "mapped sites only"}
    reg_common = {"growth_note": None, "pop_series": {"2023": 1100, "2026": 1200}}
    regions = [{"code": "01", "abbr": "NTL", "name": "Northland", "full": "Northland Region", "ranked": True,
                **econ(1000, ntl, ntl_ys), **reg_common, "ranks": ranks, "gdp_parts": gdp_parts(ntl, shares),
                "label": {"x": 10, "y": 10, "angle": 0, "size": 12.5}, "land": land, "energy": energy},
               {"code": "02", "abbr": "AUK", "name": "Auckland", "full": "Auckland", "ranked": True,
                **econ(1000, auk, auk_ys), **reg_common,
                "ranks": {k: (None if v is None else 2) for k, v in ranks.items()}, "gdp_parts": gdp_parts(auk, {}),
                "label": None, "land": None,
                "energy": {**energy, "total": 0, "by_type": {"hydro": 0}, "sites": {"hydro": 0}}}]
    nat_lines = lines_of(nat_pub)
    nation = {"vintage": "2023 Census", "year": 2023, "gdp_vintage": "Stats NZ regional GDP", "gdp_year": GDP_YEAR,
              "growth_vintage": "2018 and 2023 Censuses", "growth_years": [2018, 2023], "currency": "NZD",
              "rent_period": "week", "locale": "en-NZ", "nation": econ(1010, nat_lines),
              "industries": {k: label for k, (_, label) in INDUSTRIES.items()}, "gdp_industries": dict(GDP_INDUSTRIES),
              "yields": [{"key": k, "icon": f"y-{k}", "emoji": "*", "label": k, "color": "#7fbf3f",
                          "unit": "nzd" if k == "gold" else "workers", "description": "d"} for k in check.YIELD_KEYS]}
    # Population 2000 + 1000 spread as density over full-land cells → conserves the census total exactly.
    d0, d1 = 1000 / (2 * HEX_AREA), 2000 / (2 * HEX_AREA)
    lenses = {"vintage": "2023 Census", "unit": "SA3", "unit_rule": "r", "values_rule": VALUES_RULE, "groups": [{"id": "people", "name": "People"}],
              "lenses": [{"id": "density", "group": "people", "name": "Population", "icon": "l-people", "emoji": "*",
                          "unit": "people / km²", "format": "float", "scale": "log", "domain": [1, 2000],
                          "ramp": ["#3e2b60", "#ffffff"], "higher_is": "neutral", "source": "place_summaries",
                          "unit_level": "unit", "description": "d",
                          "note": "usual residents; randomly rounded counts", "values": [d0, d0, d1, d1]}]
              + nz_lenses()}
    sources = [{"id": sid, "title": sid, "publisher": "Stats NZ", "homepage": "h", "license": "CC BY 4.0",
                "description": "d", "used_for": ["cities"], "vintage": "2023",
                "files": [{"file": "a", "url": "u", "retrieved": "t", "sha256": "s", "bytes": 1}]}
               for sid in ("census23", "place_summaries", "lcdb")]
    resources = {"types": [{"id": "hydro", "name": "Hydro station", "category": "energy", "emoji": "*", "icon": "r-hydro",
                            "color": "#4fa3e0", "unit": "MW", "description": "≥ 30 MW", "source": "census23"}],
                 "items": [{"type": "hydro", "name": "P", "x": 5.0, "y": 5.0, "cell": 0, "value": 100, "detail": "",
                            "region": "NTL", "fua": "1004"}],
                 "summary": {"note": "mapped sites only", "national": {"hydro": {"count": 1, "value": 100, "unit": "MW"}},
                             "regions": {"NTL": {"hydro": {"count": 1, "value": 100, "unit": "MW"}}}}}
    interim = {
        "_world": {"data": {"unit_samples": [[0] * 7, [0] * 7, [], [1] * 7, [1] * 7, []]}},
        "census23": {"data": {"checks": {"curp_2023_published": 3000}}},
        "statsnz_regional_gdp": {"data": {"regions": pub, "nation": nat_pub}},
    }
    return {"world.json": world, "cities.json": cities, "regions.json": regions, "nation.json": nation,
            "lenses.json": lenses, "sources.json": sources, "resources.json": resources}, interim


class CheckTest(unittest.TestCase):
    def run_check(self, web, interim):
        with tempfile.TemporaryDirectory() as tmp:
            wd, idir = Path(tmp) / "web", Path(tmp) / "interim"
            wd.mkdir()
            idir.mkdir()
            for name, doc in web.items():
                if doc is not None:
                    (wd / name).write_text(json.dumps(doc))
            for name, doc in interim.items():
                (idir / f"{name}.json").write_text(json.dumps(doc))
            return check.run(wd, idir, quiet=True)

    def levels(self, rep, level):
        return [m for lv, m in rep.lines if lv == level]

    def test_clean_dataset_passes(self):
        rep = self.run_check(*dataset())
        self.assertEqual(self.levels(rep, "FAIL"), [])
        self.assertEqual(self.levels(rep, "WARN"), [])
        passes = self.levels(rep, "PASS")
        self.assertTrue(any("density conservation" in m and "100.00%" in m for m in passes))
        self.assertTrue(any(m.startswith("GDP sum check (D7)") for m in passes), passes)

    def test_missing_optional_is_a_note(self):
        web, interim = dataset()
        web["resources.json"] = None
        web["lenses.json"] = None
        for s in web["regions.json"]:
            s["energy"] = None  # what regions.py writes when resources.json maps no MW type
        rep = self.run_check(web, interim)
        self.assertFalse(rep.failed)
        notes = " | ".join(self.levels(rep, "NOTE"))
        self.assertIn("resources.json", notes)
        self.assertIn("lenses.json", notes)

    def test_placeholders_validate(self):
        """The resources.json placeholder (build/resources.py, until M5) and an empty lenses.json validate."""
        from pipeline.build import resources

        web, interim = dataset()
        web["lenses.json"] = {"vintage": "2023 Census", "unit": None, "unit_rule": None, "groups": [], "lenses": []}
        web["resources.json"] = copy.deepcopy(resources.PLACEHOLDER)
        rep = self.run_check(web, interim)
        self.assertEqual(self.levels(rep, "FAIL"), [])

    def test_lens_rules(self):
        """Lens rules from DATA_CONTRACTS lenses.json: note required, Māori caveat, unit, no medians of 0, water."""
        def lens(w, lid):
            return next(l for l in w["lenses.json"]["lenses"] if l["id"] == lid)

        cases = {
            "no note": lambda w: lens(w, "age").pop("note"),
            "empty note": lambda w: lens(w, "age").__setitem__("note", " "),
            "maori caveat missing": lambda w: lens(w, "te_reo").__setitem__("note", "Self-reported. Randomly rounded."),
            "maori flag missing": lambda w: lens(w, "maori_descent").pop("maori_data"),
            "maori_caveat missing": lambda w: lens(w, "te_reo").pop("maori_caveat"),
            "maori_caveat not in the note": lambda w: lens(w, "te_reo").__setitem__("maori_caveat",
                                                                                   "Te Kāhui Raraunga."),
            "same ramp for both Māori lenses": lambda w: lens(w, "te_reo").__setitem__(
                "ramp", list(lens(w, "maori_descent")["ramp"])),
            "near-black ramp floor": lambda w: lens(w, "degree").__setitem__("ramp", ["#0b0405", "#ffffff"]),
            "negative sqrt domain": lambda w: lens(w, "degree").update(scale="sqrt", domain=[-1, 1]),
            "IMPB source title": lambda w: w["sources.json"][0].__setitem__(
                "title", "NZ Health Survey by iwi Māori partnership board"),
            "bad unit": lambda w: w["lenses.json"].__setitem__("unit", "county"),
            "no unit_rule": lambda w: w["lenses.json"].__setitem__("unit_rule", ""),
            "median of 0": lambda w: lens(w, "income")["values"].__setitem__(0, 0),
            "bad unit_level": lambda w: lens(w, "age").__setitem__("unit_level", "county"),
            "deprivation not a decile": lambda w: lens(w, "deprivation")["values"].__setitem__(0, 11),
            "wrong source": lambda w: lens(w, "degree").__setitem__("source", "acs_5yr"),
            "US lens id": lambda w: w["lenses.json"]["lenses"].append({**lens(w, "degree"), "id": "veterans"}),
            "missing required lens": lambda w: w["lenses.json"]["lenses"].remove(lens(w, "rent")),
        }
        for what, change in cases.items():
            web, interim = dataset()
            change(web)
            with self.subTest(what):
                self.assertTrue(self.run_check(web, interim).failed, what)

    def test_forbidden_geographies(self):
        """DATA_CONTRACTS Global rules (Māori data): rohe, marae, wāhi tapu, urupā, Treaty settlement and IMPB data
        are grep-checked in source ids, sources.json titles/used_for and feat_type / Wikidata class fields."""
        hit = check.FORBIDDEN_GEOGRAPHY.search
        for bad in ("Marae", "iwi rohe", "Wāhi tapu", "wahi tapu", "Urupā", "Treaty settlement areas", "IMPB",
                    "iwi affiliation", "Iwi boundaries", "wāhi tūpuna"):
            self.assertTrue(hit(bad), bad)
        for ok in ("Stream", "Locality", "Te reo Māori", "Rotorua", "Roherangi", "Māori descent"):
            self.assertFalse(hit(ok), ok)
        doc = {"names": [{"feat_type": "Stream"}, {"feat_type": "Marae"}], "rules": {"instance_of": ["Q1", "urupā"]}}
        self.assertEqual([p for p, _ in check.forbidden_hits(doc)], ["names[1].feat_type", "rules.instance_of"])
        self.assertEqual(check.forbidden_hits({"name": "Marae Road", "description": "never marae"}), [])
        web, interim = dataset()
        interim["linz_gazetteer"] = {"data": {"names": [{"name": "X", "feat_type": "Marae"}]}}
        rep = self.run_check(web, interim)
        self.assertTrue(any("Māori data geographies" in m for m in self.levels(rep, "FAIL")))
        r = check.Report(quiet=True)
        check.check_forbidden_geographies(r, [], Path("/nonexistent"), Path("/nonexistent"),
                                          registry_ids=["iwi_rohe_boundaries", "census23"])
        self.assertTrue(r.failed)

    def test_lens_value_on_lake_fails(self):
        """A lake cell owned by a region (should not happen, but water must stay null whatever the owner says)."""
        web, interim = dataset()
        web["world.json"]["water"][1] = 3
        rep = self.run_check(web, interim)
        self.assertTrue(any("water cells" in m for m in self.levels(rep, "FAIL")))

    def test_missing_m3_files_fail(self):
        for name in ("cities.json", "regions.json", "nation.json"):
            web, interim = dataset()
            web[name] = None
            with self.subTest(name):
                self.assertTrue(self.run_check(web, interim).failed)

    def test_oil_summary_value_is_null(self):
        web, interim = dataset()
        res = web["resources.json"]
        res["types"].append({**res["types"][0], "id": "oil", "unit": "km² field area"})
        res["items"].append({**res["items"][0], "type": "oil", "value": 5000})
        res["summary"]["national"]["oil"] = {"count": 1, "value": None, "unit": "km² field area"}
        res["summary"]["regions"]["NTL"]["oil"] = {"count": 1, "value": None, "unit": "km² field area"}
        self.assertFalse(self.run_check(web, interim).failed)
        res["summary"]["national"]["oil"]["value"] = 5000
        self.assertTrue(self.run_check(web, interim).failed)

    def test_missing_required_fails(self):
        web, interim = dataset()
        web["world.json"] = None
        self.assertTrue(self.run_check(web, interim).failed)

    def test_v1_world_fails(self):
        web, interim = dataset()
        del web["world.json"]["version"]
        rep = self.run_check(web, interim)
        self.assertTrue(any("version" in m for m in self.levels(rep, "FAIL")))

    def test_contract_violations(self):
        def bump_rest(w, key=None):
            gp = w["regions.json"][0]["gdp_parts"]
            (gp if key is None else gp["by_industry"][key])["rest"] += 1_000_000

        def bump_published_and_parts(w):  # self-consistent file, but not what Stats NZ published
            s = w["regions.json"][0]
            s["gdp"] += 1_000_000
            s["gdp_parts"]["rest"] += 1_000_000

        cases = {
            "lens per cell, not per land cell": lambda w: w["lenses.json"]["lenses"][0].__setitem__(
                "values", [5.0, 5.0, None, 5.0, 5.0, None]),
            "lens wrong length": lambda w: w["lenses.json"]["lenses"][0]["values"].pop(),
            "lens no values_rule": lambda w: w["lenses.json"].pop("values_rule"),
            "lens usd format": lambda w: w["lenses.json"]["lenses"][0].__setitem__("format", "usd"),
            "owner out of range": lambda w: w["world.json"]["owner"].__setitem__(0, 7),
            "relief on water": lambda w: w["world.json"]["relief"].__setitem__(2, 2),
            "pct over 100": lambda w: w["world.json"]["pct"]["crop"].__setitem__(0, 90),
            "cities unsorted": lambda w: w["cities.json"].reverse(),
            "duplicate city id": lambda w: w["cities.json"][1].__setitem__("id", "1004"),
            "city id not 4 digits": lambda w: w["cities.json"][1].__setitem__("id", "20010"),
            "capital not Wellington": lambda w: (w["cities.json"][0].__setitem__("capital", False),
                                                 w["cities.json"][1].__setitem__("capital", True)),
            "two capitals": lambda w: w["cities.json"][1].__setitem__("capital", True),
            "bad fua_class": lambda w: w["cities.json"][0].__setitem__("fua_class", "metro"),
            "city TA not 3 digits": lambda w: w["cities.json"][0].__setitem__("tas", ["01"]),
            "city TA not in world": lambda w: w["cities.json"][0].__setitem__("tas", ["050"]),
            "city without population_note": lambda w: w["cities.json"][0].pop("population_note"),
            "city gdp_estimated null": lambda w: w["cities.json"][0].__setitem__("gdp_estimated", None),
            "bad yield key": lambda w: w["cities.json"][0].__setitem__("yields", {"food": 1}),
            "unemployment as percent": lambda w: w["regions.json"][0].__setitem__("unemployment", 5.0),
            "region order": lambda w: w["regions.json"].reverse(),
            "bad resource type": lambda w: w["resources.json"]["items"][0].__setitem__("type", "unicorn"),
            "sources without sha": lambda w: w["sources.json"][0]["files"][0].pop("sha256"),
            "rank too big": lambda w: w["regions.json"][0]["ranks"].__setitem__("food", 9),
            "string population": lambda w: w["nation.json"]["nation"].__setitem__("population", "1000"),
            "water above sea level": lambda w: w["world.json"]["elev"].__setitem__(2, 500),
            "region missing econ fields": lambda w: [w["regions.json"][0].pop(k) for k in ("gdp", "median_income", "unemployment")],
            "ranks missing yield keys": lambda w: w["regions.json"][0].__setitem__("ranks", {"food": 1}),
            "ranks not a permutation": lambda w: w["regions.json"][1]["ranks"].__setitem__("food", 1),
            "ranks against yield order": lambda w: (w["regions.json"][0]["ranks"].__setitem__("gold", 2),
                                                   w["regions.json"][1]["ranks"].__setitem__("gold", 1)),
            "rank on null yield": lambda w: w["regions.json"][0]["ranks"].__setitem__("culture", 1),
            "nation missing econ fields": lambda w: [w["nation.json"]["nation"].pop(k) for k in ("population", "gdp", "median_income")],
            "nation in USD": lambda w: w["nation.json"].__setitem__("currency", "USD"),
            "nation monthly rent": lambda w: w["nation.json"].__setitem__("rent_period", "month"),
            "yield unit usd": lambda w: w["nation.json"]["yields"][2].__setitem__("unit", "usd"),
            "nation without gdp_industries": lambda w: w["nation.json"].pop("gdp_industries"),
            "pct lens as percent": lambda w: w["lenses.json"]["lenses"].append(
                {**w["lenses.json"]["lenses"][0], "id": "share", "format": "pct", "scale": "linear",
                 "values": [50.0, 20.0, None, 10.0, 5.0, None]}),
            "city in unknown region": lambda w: w["cities.json"][0].__setitem__("regions", ["ZZZ"]),
            "capital not a bool": lambda w: w["cities.json"][1].__setitem__("capital", 0),
            "river rank not int": lambda w: w["world.json"]["rivers"][0].__setitem__("rank", "x"),
            "pct on water cell": lambda w: w["world.json"]["pct"]["forest"].__setitem__(5, 30),
            "growth over cap": lambda w: w["cities.json"][0].__setitem__("growth", 0.5),
            "growth as percent": lambda w: w["regions.json"][0].__setitem__("growth", 3.1),
            "growth_years reversed": lambda w: w["cities.json"][0].__setitem__("growth_years", [2023, 2018]),
            "growth without years": lambda w: w["nation.json"]["nation"].__setitem__("growth_years", None),
            "city missing growth": lambda w: w["cities.json"][1].pop("growth"),
            "city growth null without a note": lambda w: w["cities.json"][1].__setitem__("growth", None),
            "region growth null within a window": lambda w: w["regions.json"][0].__setitem__("growth", None),
            "nation growth null within a window": lambda w: w["nation.json"]["nation"].__setitem__("growth", None),
            "growth window ends before nation year": lambda w: [
                o.__setitem__("growth_years", [2018, 2022])
                for o in (*w["cities.json"], *w["regions.json"], w["nation.json"]["nation"])],
            "growth windows differ": lambda w: w["cities.json"][1].__setitem__("growth_years", [2013, 2023]),
            # City view
            "footprint without own cell": lambda w: w["cities.json"][0].__setitem__("footprint", [1]),
            "footprint unsorted": lambda w: w["cities.json"][0].__setitem__("footprint", [1, 0]),
            "footprint on water": lambda w: w["cities.json"][0].__setitem__("footprint", [0, 2]),
            "city missing footprint": lambda w: w["cities.json"][0].pop("footprint"),
            "pop_series negative": lambda w: w["cities.json"][1]["pop_series"].__setitem__("2023", -5),
            "pop_series bad year": lambda w: w["cities.json"][1]["pop_series"].__setitem__("y2", 5),
            "peer is self": lambda w: w["cities.json"][0].__setitem__("peers", ["1004"]),
            "unknown peer": lambda w: w["cities.json"][0].__setitem__("peers", ["9999"]),
            "city ranks missing key": lambda w: w["cities.json"][0]["ranks"].pop("gdp_per_capita"),
            "city ranks against value": lambda w: (w["cities.json"][0]["ranks"].__setitem__("gdp_per_capita", 1),
                                                   w["cities.json"][1]["ranks"].__setitem__("gdp_per_capita", 2)),
            "city rank on null yield": lambda w: w["cities.json"][0]["ranks"].__setitem__("culture", 1),
            # regions land / energy / gdp_parts
            "land as percent": lambda w: w["regions.json"][0]["land"].__setitem__("forest", 50),
            "land missing indigenous": lambda w: w["regions.json"][0]["land"].pop("indigenous"),
            "energy total wrong": lambda w: w["regions.json"][0]["energy"].__setitem__("total", 999),
            "energy without note": lambda w: w["regions.json"][0]["energy"].pop("note"),
            "energy sites disagree": lambda w: w["regions.json"][0]["energy"]["sites"].__setitem__("hydro", 0),
            "gdp_parts total off": bump_rest,
            "gdp_parts industry off": lambda w: bump_rest(w, "manufacturing"),
            "gdp_parts missing": lambda w: w["regions.json"][0].__setitem__("gdp_parts", None),
            "gdp_parts unknown FUA": lambda w: w["regions.json"][0]["gdp_parts"]["fuas"].__setitem__(
                "3001", w["regions.json"][0]["gdp_parts"]["fuas"].pop("2001")),
            "region gdp not the published value": bump_published_and_parts,
            "city gdp not its parts": lambda w: w["cities.json"][0].__setitem__("gdp", w["cities.json"][0]["gdp"] + 2e6),
            "nation gdp not published": lambda w: w["nation.json"]["nation"].__setitem__("gdp", 1),
            "pop_series region bad": lambda w: w["regions.json"][0].__setitem__("pop_series", {"2023": -1}),
            # resources region / fua / summary
            "resource unknown region": lambda w: w["resources.json"]["items"][0].__setitem__("region", "ZZZ"),
            "resource unknown fua": lambda w: w["resources.json"]["items"][0].__setitem__("fua", "9999"),
            "resource missing fua": lambda w: w["resources.json"]["items"][0].pop("fua"),
            "resource still keyed by state": lambda w: w["resources.json"]["items"][0].__setitem__(
                "state", w["resources.json"]["items"][0].pop("region")),
            "summary missing": lambda w: w["resources.json"].pop("summary"),
            "summary count off": lambda w: w["resources.json"]["summary"]["national"]["hydro"].__setitem__("count", 2),
            "summary value off": lambda w: w["resources.json"]["summary"]["regions"]["NTL"]["hydro"].__setitem__("value", 5),
            "summary missing region": lambda w: w["resources.json"]["summary"].__setitem__("regions", {}),
        }
        for label, mutate in cases.items():
            web, interim = dataset()
            web = copy.deepcopy(web)
            mutate(web)
            with self.subTest(label):
                self.assertTrue(self.run_check(web, interim).failed, label)

    def test_gdp_sum_check_against_the_source(self):
        web, interim = dataset()
        interim["statsnz_regional_gdp"]["data"]["regions"]["01"]["by_industry"][str(GDP_YEAR)]["construction"] += 2_000_000
        rep = self.run_check(web, interim)
        self.assertTrue(any("GDP sum check" in m and "construction" in m for m in self.levels(rep, "FAIL")))

    def test_combined_region_is_checked_as_a_sum(self):
        """Tasman + Nelson: Stats NZ publishes one series (members 16, 17); the two regions' parts must add up to it."""
        web, interim = dataset()
        pub = interim["statsnz_regional_gdp"]["data"]["regions"]
        both = published(1.5)
        both["members"] = ["01", "02"]
        interim["statsnz_regional_gdp"]["data"]["regions"] = {"01+02": both}
        rep = self.run_check(web, interim)
        self.assertEqual(self.levels(rep, "FAIL"), [])
        both["gdp"][str(GDP_YEAR)] += 5_000_000
        self.assertTrue(self.run_check(web, interim).failed)
        self.assertTrue(pub)

    def test_null_growth_is_fine(self):
        web, interim = dataset()
        web["cities.json"][1] = {**web["cities.json"][1], "growth": None, "growth_note": "|growth| > 40%"}
        web["cities.json"][1]["ranks"] = {**web["cities.json"][1]["ranks"], "growth": None}
        web["regions.json"][1] = {**web["regions.json"][1], "growth": None, "growth_years": None}
        rep = self.run_check(web, interim)
        self.assertFalse(rep.failed)
        self.assertTrue(any("cities growth 2018→2023: 1 of 2" in m for m in self.levels(rep, "NOTE")))
        self.assertTrue(any(m.startswith("growth: one window 2018→2023") for m in self.levels(rep, "PASS")))

    def test_quality_warnings(self):
        web, interim = dataset()
        web["cities.json"][1]["cell"] = 0  # shares Wellington's cell
        web["cities.json"][1]["footprint"] = [0, 3, 4]
        web["lenses.json"]["lenses"][0]["values"][0] *= 3  # breaks conservation
        web["world.json"]["rivers"].append({"name": "Lost", "rank": 5, "pts": [-500.0, -500.0, -400.0, -450.0]})
        web["cities.json"][0]["yields"] = {**web["cities.json"][0]["yields"], "food": 0}
        web["cities.json"][0]["ranks"] = {**web["cities.json"][0]["ranks"], "food": 2}
        web["cities.json"][1]["ranks"] = {**web["cities.json"][1]["ranks"], "food": 1}
        rep = self.run_check(web, interim)
        warns = " | ".join(self.levels(rep, "WARN"))
        self.assertFalse(rep.failed)
        for text in ("density conservation", "more than one city", "outside the map", "exactly 0"):
            self.assertIn(text, warns)
        self.assertTrue(any(m.startswith("city footprints (hexes): Wellington 2") for m in self.levels(rep, "NOTE")))

    def test_footprint_cell_in_two_cities_fails(self):
        web, interim = dataset()
        cell = web["cities.json"][0]["footprint"][0]
        web["cities.json"][1]["footprint"] = sorted({*web["cities.json"][1]["footprint"], cell})
        rep = self.run_check(web, interim)
        self.assertTrue(any("in more than one footprint" in m for m in self.levels(rep, "FAIL")))

    def test_city_on_water_and_null_lens_share(self):
        web, interim = dataset()
        web["cities.json"][1]["cell"] = 2
        web["cities.json"][1]["footprint"] = [2, 3, 4]
        web["lenses.json"]["lenses"][0]["values"][3] = None
        rep = self.run_check(web, interim)
        warns = " | ".join(self.levels(rep, "WARN"))
        self.assertIn("non-land cells: 1", warns)
        self.assertIn("lens density: 25.0%", warns)

    def test_partial_land_share(self):
        """Cells half covered by lens-unit samples count half their area."""
        web, interim = dataset()
        interim["_world"]["data"]["unit_samples"][0] = [0, 0, 0, -1, -1, -1, 0]  # 4/7 land
        rep = self.run_check(web, interim)
        self.assertTrue(any("density conservation" in m for m in self.levels(rep, "WARN")))

    def test_real_data_if_built(self):
        """The built web/data (if it is the NZ M3 build) passes check with no FAIL."""
        root = Path(__file__).resolve().parents[1]
        wd, idir = root / "web" / "data", root / "data" / "interim"
        if not all((wd / n).exists() for n in check.REQUIRED) or not (idir / "statsnz_regional_gdp.json").exists():
            self.skipTest("web/data or the interims not built")
        cities = json.loads((wd / "cities.json").read_text())
        if not cities or not str(cities[0].get("id", "")).isdigit() or len(cities[0]["id"]) != 4:
            self.skipTest("cities.json is not the NZ M3 build")
        rep = check.run(wd, idir, quiet=True)
        self.assertEqual(self.levels(rep, "FAIL"), [])


def inset_world():
    """A 16×12 grid (R 10 km): Northland on the left, the Chathams (one cell) inside an inset frame on the right,
    open ocean between them."""
    from pipeline.core.hexgrid import HexGrid

    g = HexGrid(10.0, 16, 12)
    frame = [195.0, 55.0, 265.0, 125.0]
    cit = g.cell_at(230.0, 90.0)
    owner = [-1] * g.size
    for i in range(g.size):
        col, row = g.col_row(i)
        if col <= 2 and 2 <= row <= 9:
            owner[i] = 0
    owner[cit] = 1
    water = [0 if o >= 0 else 1 for o in owner]
    for i in range(g.size):
        if water[i] == 1 and any(owner[j] >= 0 for j in g.neighbours(i)):
            water[i] = 2
    w = world_v3()
    w.update({
        "grid": g.to_dict(), "width": 280.0, "height": 180.0, "owner": owner, "water": water,
        "ta": [0 if o == 0 else 1 if o == 1 else -1 for o in owner],
        "elev": [100 if o >= 0 else -500 for o in owner], "elev_max": [200 if o >= 0 else 0 for o in owner],
        "relief": [0] * g.size, "cover": [6 if o >= 0 else 0 for o in owner],
        "pct": {k: [(50 if k == "pasture" else 0) if o >= 0 else 0 for o in owner] for k in check.PCT_KEYS},
        "regions": [w["regions"][0], {"code": "99", "abbr": "CIT", "name": "Chatham Islands",
                                      "full": "Area Outside Region", "ranked": False}],
        "tas": [{"code": "001", "name": "Far North District"}, {"code": "067", "name": "Chatham Islands Territory"}],
        "rivers": [],
    })
    # The geo box is the frame's preimage (its corners moved back by the offset), so the round trip holds.
    from pipeline.core.geo import MapProjection

    p0 = MapProjection(**{**w["projection"], "insets": []})
    dx, dy = -400.0, 0.0
    corners = [p0.inverse(x - dx, y - dy) for x in (frame[0], frame[2]) for y in (frame[1], frame[3])]
    geo = [min(c[0] for c in corners) - 0.05, min(c[1] for c in corners) - 0.05,
           max(c[0] for c in corners) + 0.05, max(c[1] for c in corners) + 0.05]
    w["projection"]["insets"] = [{"id": "chathams", "dx": dx, "dy": dy, "frame": frame, "geo": geo,
                                  "label": "Chatham Islands / Rēkohu"}]
    return w, g, cit


class WorldV3Test(unittest.TestCase):
    """world.json v3 rules: regions/TAs, owner -2 unused, every region has a hex, projection, Chathams inset."""

    def check(self, w):
        rep = check.Report(quiet=True)
        ctx = check.check_world(rep, w)
        return rep, ctx

    def fails(self, rep):
        return [m for lv, m in rep.lines if lv == "FAIL"]

    def test_inset_world_passes(self):
        w, _, _ = inset_world()
        rep, ctx = self.check(w)
        self.assertEqual(self.fails(rep), [])
        self.assertTrue(any(m.startswith("inset chathams: 1 land cells") for lv, m in rep.lines if lv == "PASS"))
        self.assertEqual([s["code"] for s in ctx["regions"]], ["01", "99"])

    def test_fixture_world_passes(self):
        rep, _ = self.check(world_v3())
        self.assertEqual(self.fails(rep), [])

    def test_violations(self):
        def move_cit_outside(w, g, cit):
            w["owner"][g.index(5, 5)] = 1  # a CIT cell outside the frame
            w["water"][g.index(5, 5)] = 0

        def land_near_frame(w, g, cit):
            i = g.cell_at(180.0, 90.0)  # outside the frame, within 3 hexes of it
            w["owner"][i], w["water"][i], w["ta"][i] = 0, 0, 0

        def coast_near_frame(w, g, cit):
            w["water"][g.cell_at(275.0, 90.0)] = 2

        def mainland_in_frame(w, g, cit):
            w["owner"][g.cell_at(210.0, 70.0)] = 0
            w["water"][g.cell_at(210.0, 70.0)] = 0

        cases = {
            "owner -2": lambda w, g, c: w["owner"].__setitem__(c, -2),
            "region without a hex": lambda w, g, c: [w["owner"].__setitem__(c, -1), w["water"].__setitem__(c, 1)],
            "projection missing": lambda w, g, c: w.pop("projection"),
            "projection without insets": lambda w, g, c: w["projection"].pop("insets"),
            "projection wrong kind": lambda w, g, c: w["projection"].__setitem__("kind", "mercator"),
            "inset without geo": lambda w, g, c: w["projection"]["insets"][0].pop("geo"),
            "inset frame outside the map": lambda w, g, c: w["projection"]["insets"][0].__setitem__("frame", [250.0, 55.0, 320.0, 125.0]),
            "CIT outside the frame": move_cit_outside,
            "land near the frame": land_near_frame,
            "coast near the frame": coast_near_frame,
            "mainland region inside the frame": mainland_in_frame,
            "version 2": lambda w, g, c: w.__setitem__("version", 2),
            "states instead of regions": lambda w, g, c: w.__setitem__("regions", [{"fips": "01", "abbr": "NTL", "name": "N"}]),
            "abbr not ISO": lambda w, g, c: w["regions"][0].__setitem__("abbr", "NL"),
            "ranked not bool": lambda w, g, c: w["regions"][0].__setitem__("ranked", 1),
            "Chathams ranked": lambda w, g, c: w["regions"][1].__setitem__("ranked", True),
            "TA 999": lambda w, g, c: w["tas"][0].__setitem__("code", "999"),
            "TA on water": lambda w, g, c: w["ta"].__setitem__(g.cell_at(150.0, 30.0), 0),
            "ta out of range": lambda w, g, c: w["ta"].__setitem__(c, 5),
            "indigenous above forest": lambda w, g, c: w["pct"]["indigenous"].__setitem__(c, 40),
            "pct missing indigenous": lambda w, g, c: w["pct"].pop("indigenous"),
            "cover without lcdb": lambda w, g, c: w["tables"]["cover"][2].pop("lcdb"),
        }
        for label, mutate in cases.items():
            w, g, cit = inset_world()
            mutate(w, g, cit)
            with self.subTest(label):
                self.assertTrue(self.fails(self.check(w)[0]), label)

    def test_sample_coverage_quality(self):
        rep = check.Report(quiet=True)
        wi = {"tas": ["001", "002", "003"], "ta_samples": [[0, 0, 1], [], [1, -1, 1]],
              "unit": "sa3", "units": ["50010", "50020"], "unit_samples": [[0], [], [0]],
              "sa2s": ["100100"], "sa2_samples": [[0], [], [0]]}
        check.quality_world_samples(rep, {}, wi)
        self.assertTrue(any(lv == "WARN" and "2 of 3 TAs" in m and "003" in m for lv, m in rep.lines), rep.lines)
        self.assertTrue(any(lv == "NOTE" and m.startswith("sa3 coverage: 1 of 2") for lv, m in rep.lines), rep.lines)

    def test_real_world_if_built(self):
        """The built web/data/world.json (if it is the NZ v3 one) passes the world section."""
        path = Path(__file__).resolve().parents[1] / "web" / "data" / "world.json"
        if not path.exists():
            self.skipTest("world.json not built")
        w = json.loads(path.read_text())
        if w.get("version") != 3:
            self.skipTest("web/data/world.json is not v3")
        rep, ctx = self.check(w)
        self.assertEqual(self.fails(rep), [])
        self.assertEqual(len(ctx["regions"]), 17)
        self.assertEqual(ctx["regions"][-1]["abbr"], "CIT")
        land = sum(1 for o in ctx["owner"] if o >= 0)
        self.assertTrue(3000 <= land <= 4500, land)


if __name__ == "__main__":
    unittest.main()
