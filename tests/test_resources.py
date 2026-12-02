"""build/resources.py helpers on tiny inputs: site grouping, type list, placer snapping, builder check."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import resources as r
from pipeline.core.hexgrid import HexGrid


def unit(plant, fuel, mw, tech="HYD", poc="X", lon=170.0, lat=-45.0):
    return {"plant": plant, "fuel": fuel, "mw": mw, "tech_code": tech, "poc": poc, "lon": lon, "lat": lat,
            "operator": "Op", "commissioned": 2000, "peaking": False, "position": "nsp", "unit": plant}


class SiteTest(unittest.TestCase):
    def test_operator_and_name_fixes(self):
        self.assertEqual(r._tidy_operator("OMV NEW ZEALAND LIMITED"), "OMV New Zealand")
        self.assertEqual(r._tidy_operator("Meridian Energy Limited"), "Meridian Energy")
        self.assertEqual(r.NAME_FIX["Pirirpaua"], "Piripaua")

    def test_site_name(self):
        self.assertEqual(r.site_name("Huntly Rankine 1"), "Huntly Rankine")
        self.assertEqual(r.site_name("Patea unit 3"), "Patea")
        self.assertEqual(r.site_name("Kaiwera Downs (Stage 2)"), "Kaiwera Downs")
        self.assertEqual(r.site_name("Tararua stage II"), "Tararua")
        self.assertEqual(r.site_name("Ōhau A"), "Ōhau A")  # letters are separate stations
        self.assertEqual(r.site_name("Kaimai 5"), "Kaimai")
        self.assertEqual(r.site_key("Tararua Wind Farm 3"), r.site_key("Tararua stage I"))
        self.assertEqual(r.site_key("Manapōuri"), "manapouri")

    def test_group_sites(self):
        us = [unit("Huntly Rankine 1", "coal_gas", 250), unit("Huntly Rankine 2", "coal_gas", 250),
              unit("Huntly 5", "gas", 403), unit("Huntly Battery", "battery", 100),
              unit("Ōhau A", "hydro", 264), unit("Ōhau B", "hydro", 212),
              unit("Whareroa", "gas", 68, tech="COG"), unit("Whareroa", "gas", 68, tech="COG"),
              unit("Mystery", None, 10)]
        g = r.group_sites(us)
        self.assertEqual(sum(u["mw"] for u in g[("coal_plant", "huntly rankine")]), 500)
        self.assertIn(("gas_plant", "huntly"), g)
        self.assertIn(("battery", "huntly battery"), g)
        self.assertIn(("hydro", "ohau a"), g)
        self.assertEqual(len(g[("gas_plant", "whareroa")]), 1)  # repeated cogeneration nameplate counted once
        self.assertFalse(any(k[0] is None for k in g))

    def test_types_follow_contract(self):
        ids = [t["id"] for t in r.TYPES]
        self.assertEqual(set(ids), {"hydro", "geothermal", "wind", "solar", "battery", "gas_plant", "coal_plant",
                                    "diesel", "coal_mine", "gold", "ironsand", "oil", "gas", "dairy", "sheep", "beef",
                                    "deer", "kiwifruit", "vineyard", "plantation"})
        for t in r.TYPES:
            self.assertTrue(t["description"])
            if t["category"] == "agri":
                self.assertIn("Placement rule", t["description"])
                self.assertIn(t["id"], r.AGRI)
            if t["unit"] == "MW":
                self.assertIn(t["id"], r.SITE_MIN_MW)
        self.assertEqual({k for k, v in r.SITE_MIN_MW.items()}, {t["id"] for t in r.TYPES if t["unit"] == "MW"})
        self.assertIn("30 MW", r.energy_threshold_text())


class PlacerTest(unittest.TestCase):
    def test_snap_within_distance_and_region(self):
        g = HexGrid(5.0, 6, 6)
        owner = [-1] * g.size
        land = g.index(4, 2)
        owner[land] = 1
        pl = r.Placer.__new__(r.Placer)
        pl.grid, pl.owner = g, owner
        x, y = g.center(1, 2)  # three hexes west of the land hex (≈ 26 km)
        self.assertEqual(pl.land_cell(x, y, 15), -1)
        self.assertEqual(pl.land_cell(x, y, 40), land)
        self.assertEqual(pl.land_cell(x, y, 40, region=0), -1)
        self.assertEqual(pl.land_cell(*g.center(4, 2), 0), land)


class CheckTest(unittest.TestCase):
    def run_check(self, doc):
        with tempfile.TemporaryDirectory() as d:
            if doc is not None:
                (Path(d) / "resources.json").write_text(json.dumps(doc))
            return r.check(Path(d))

    def test_missing_is_note(self):
        self.assertEqual([lvl for lvl, _ in self.run_check(None)], ["NOTE"])

    def test_agri_items_need_ta(self):
        types = [t for t in r.TYPES if t["id"] in ("hydro", "dairy")]
        items = [{"type": "hydro", "name": "Manapōuri", "value": 802, "region": "STL"}]
        items += [{"type": "dairy", "name": f"d{i}", "value": 100, "region": "STL", "ta": "073", "approx": True}
                  for i in range(12)]
        levels = [lvl for lvl, _ in self.run_check({"types": types, "items": items})]
        self.assertNotIn("FAIL", levels)
        self.assertNotIn("WARN", levels)
        items[1].pop("ta")
        out = self.run_check({"types": types, "items": items})
        self.assertIn("FAIL", [lvl for lvl, _ in out])

    def test_zero_value_warns(self):
        types = [t for t in r.TYPES if t["id"] == "hydro"]
        out = self.run_check({"types": types, "items": [{"type": "hydro", "name": "Manapōuri", "value": 0,
                                                         "region": "STL"}]})
        self.assertIn("WARN", [lvl for lvl, _ in out])


if __name__ == "__main__":
    unittest.main()
