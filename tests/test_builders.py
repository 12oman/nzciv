"""Builder discovery, dependency ordering, selection and staleness skipping."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import ModuleType
from unittest import mock

import pipeline.__main__ as cli
from pipeline.build import BUILDERS, _order


def fake(name, requires, produces, run_last=False, file=None, log=None):
    m = ModuleType(name)
    m.REQUIRES, m.PRODUCES = requires, produces
    if run_last:
        m.RUN_LAST = True
    m.__file__ = str(file) if file else __file__

    def build():
        if log is not None:
            log.append(name)
        for out in produces:
            p = cli.output_path(out)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("{}")

    m.build = build
    return m


class RealRegistryTest(unittest.TestCase):
    def test_discovered_builders(self):
        self.assertIn("world", BUILDERS)
        self.assertIn("catalog", BUILDERS)
        self.assertNotIn("yields", BUILDERS, "helpers without build() are not builders")
        self.assertNotIn("growth", BUILDERS)
        for name in ("cities", "regions", "lenses", "tas", "resources",  # M3, M4
                     "citizens", "districts", "defence", "disasters", "infrastructure", "trade", "wonders"):  # M5
            self.assertIn(name, BUILDERS)
        for name in ("states", "counties", "_pending", "military"):
            self.assertNotIn(name, BUILDERS, "US builders wait in build/_pending, which is not discovered")
        self.assertEqual(BUILDERS["regions"].PRODUCES, ["regions.json"])
        self.assertIn("_gdp", BUILDERS["cities"].PRODUCES)
        for name, mod in BUILDERS.items():
            self.assertTrue(callable(mod.build), name)
            self.assertIsInstance(mod.PRODUCES, list, name)

    def test_real_order_respects_requires(self):
        names = list(BUILDERS)
        producer = {out: n for n, m in BUILDERS.items() for out in m.PRODUCES}
        for n, m in BUILDERS.items():
            for req in m.REQUIRES:
                if req in producer and producer[req] != n:
                    self.assertLess(names.index(producer[req]), names.index(n), f"{producer[req]} before {n}")
        last = [n for n, m in BUILDERS.items() if getattr(m, "RUN_LAST", False)]
        self.assertEqual(names[len(names) - len(last):], last)


class PlanningTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        for p in (mock.patch.object(cli, "INTERIM", root / "interim"), mock.patch.object(cli, "WEB_DATA", root / "web")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)
        self.root = root
        self.log = []
        code = root / "code"
        code.mkdir()
        (code / "helper.py").write_text("X = 1\n")
        (code / "a.py").write_text("from .helper import X\n")
        (code / "b.py").write_text("import json\n")
        (code / "c.py").write_text("from . import helper\n")
        mods = {
            "c": fake("c", ["_b", "src2"], ["c.json"], file=code / "c.py", log=self.log),
            "cat": fake("cat", [], ["sources.json"], run_last=True, file=code / "b.py", log=self.log),
            "a": fake("a", ["src1"], ["_a", "a.json"], file=code / "a.py", log=self.log),
            "b": fake("b", ["_a"], ["_b"], file=code / "b.py", log=self.log),
        }
        self.builders = {n: mods[n] for n in _order(mods)}
        self.code = code
        for src in ("src1", "src2"):
            self._touch(cli.output_path(src), -100)

    def _touch(self, path, age=0.0):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}")
        t = time.time() + age
        os.utime(path, (t, t))

    def _build(self, names=(), **kw):
        self.log.clear()
        with mock.patch("builtins.print"):
            cli.cmd_build(list(names), builders=self.builders, **kw)
        return list(self.log)

    def test_order(self):
        self.assertEqual(list(self.builders), ["a", "b", "c", "cat"])

    def test_cycle_detected(self):
        with self.assertRaises(RuntimeError):
            _order({"x": fake("x", ["_y"], ["_x"]), "y": fake("y", ["_x"], ["_y"])})

    def test_select(self):
        self.assertEqual(cli.select_builders([], self.builders), ["a", "b", "c", "cat"])
        self.assertEqual(cli.select_builders(["c", "a"], self.builders), ["a", "c"])
        self.assertEqual(cli.select_builders(["c"], self.builders, with_deps=True), ["a", "b", "c"])
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            cli.select_builders(["nope"], self.builders)

    def test_output_paths(self):
        self.assertEqual(cli.output_path("_world"), self.root / "interim" / "_world.json")
        self.assertEqual(cli.output_path("acs_5yr"), self.root / "interim" / "acs_5yr.json")
        self.assertEqual(cli.output_path("world.json"), self.root / "web" / "world.json")

    def test_helper_files(self):
        self.assertEqual(cli.helper_files(self.code / "a.py"), {self.code / "a.py", self.code / "helper.py"})
        self.assertEqual(cli.helper_files(self.code / "c.py"), {self.code / "c.py", self.code / "helper.py"})
        self.assertEqual(cli.helper_files(self.code / "b.py"), {self.code / "b.py"})

    def test_staleness(self):
        for f in self.code.iterdir():
            os.utime(f, (time.time() - 200, time.time() - 200))
        self.assertEqual(self._build(), ["a", "b", "c", "cat"])
        self.assertEqual(self._build(), ["cat"], "up to date; RUN_LAST always runs")
        self.assertEqual(self._build(force=True), ["a", "b", "c", "cat"])

        self._touch(cli.output_path("src2"), +50)  # newer input for c only
        self.assertEqual(self._build(), ["c", "cat"])

        os.utime(self.code / "helper.py", (time.time() + 100, time.time() + 100))  # helper changed → a and c
        self.assertEqual(self._build(), ["a", "b", "c", "cat"], "a's new _a makes b stale, b's _b makes c stale")

        cli.output_path("c.json").unlink()  # missing output
        self.assertEqual(self._build(["c"]), ["c"])

    def test_missing_input_is_stale(self):
        cli.output_path("src1").unlink()
        self.assertTrue(cli.is_stale(self.builders["a"]))



class WorldBuilderTest(unittest.TestCase):
    """pipeline/build/world.py (NZ, DATA_CONTRACTS v3): inputs, the hex-radius override and the pure helpers."""

    def test_requires_nz_sources(self):
        from pipeline.build import world

        self.assertEqual(set(world.REQUIRES), {"statsnz_boundaries", "linz_coastline", "linz_lakes", "natural_earth",
                                               "etopo", "lcdb", "linz_gazetteer"})
        self.assertEqual(world.PRODUCES, ["_world", "world.json"])
        self.assertEqual(world.MARGIN_KM, 100.0)
        self.assertNotIn("nlcd", world.REQUIRES)

    def test_hex_radius_override(self):
        from pipeline.build import world

        with mock.patch.dict(os.environ, {"NZCIV_HEX_R": "6"}):
            self.assertEqual(world.hex_radius(), 6.0)
        with mock.patch.dict(os.environ, {"NZCIV_HEX_R": ""}), mock.patch.object(world.env, "get", return_value=None):
            self.assertEqual(world.hex_radius(), world.HEX_RADIUS_KM)

    def test_region_abbreviations(self):
        from pipeline.build import world

        self.assertEqual(len(world.REGION_ABBR), 17)
        self.assertEqual(world.REGION_ABBR["99"], "CIT")
        self.assertTrue(all(len(a) == 3 and a.isupper() for a in world.REGION_ABBR.values()))

    def test_classify_relief(self):
        from pipeline.build import world as w

        self.assertEqual(w.classify_relief(40, 10), w.FLAT)  # Canterbury Plains
        self.assertEqual(w.classify_relief(150, w.HILLS_STD_M), w.HILLS)  # hill country
        self.assertEqual(w.classify_relief(700, w.MOUNTAINS_STD_M), w.MOUNTAINS)  # Ruahine
        self.assertEqual(w.classify_relief(w.MOUNTAINS_MEAN_M, 20), w.MOUNTAINS)  # high plateau
        self.assertEqual(w.classify_relief(w.PEAKS_MEAN_M, 300), w.PEAKS)  # main divide
        self.assertEqual(w.classify_relief(1400, 380, top=2549), w.PEAKS)  # Ruapehu: a mountain hex with a high top
        self.assertEqual(w.classify_relief(1100, 400, top=2208), w.MOUNTAINS)  # Taranaki at this sampling

    def test_dominant_cover_lcdb(self):
        from collections import Counter

        from pipeline.build import world as w

        self.assertEqual(w.dominant_cover(Counter({40: 60, 69: 40}), 100), 6)  # pasture
        self.assertEqual(w.dominant_cover(Counter({69: 30, 71: 30, 40: 40}), 100), 2)  # forest wins; tie → native
        self.assertEqual(w.dominant_cover(Counter({69: 20, 71: 45, 40: 35}), 100), 3)  # plantation forest
        self.assertEqual(w.dominant_cover(Counter({68: 50, 69: 10, 40: 40}), 100), 1)  # deciduous hardwoods
        self.assertEqual(w.dominant_cover(Counter({1: 25, 5: 5, 40: 70}), 100), 9)  # urban at 30 %
        self.assertEqual(w.dominant_cover(Counter({1: 20, 40: 80}), 100), 6)
        self.assertEqual(w.dominant_cover(Counter({64: 60, 71: 40}), 100), 4)  # harvested forest is scrub
        self.assertEqual(w.dominant_cover(Counter({14: 70, 16: 30}), 100), 11)
        self.assertEqual(w.dominant_cover(Counter({2: 40, 43: 30, 40: 30}), 100), 5)  # parkland + tussock
        self.assertEqual(w.dominant_cover(Counter(), 0), 0)

    def test_cover_table_matches_contract(self):
        from pipeline.build import world as w

        lcdb = {cid: set(codes) for cid, _, _, _, codes, _ in w.COVER}
        self.assertEqual(lcdb[2], {54, 69})  # native forest
        self.assertEqual(lcdb[3], {71})  # plantation forest (key forest_mixed kept so ids stay fixed)
        self.assertEqual(lcdb[9], {1, 5})
        every = [c for codes in lcdb.values() for c in codes]
        self.assertEqual(len(every), len(set(every)), "an LCDB class in two cover ids")
        self.assertEqual(set(w.PCT), {"forest", "crop", "pasture", "grass", "shrub", "wetland", "developed", "indigenous"})
        self.assertLessEqual(set(w.PCT["indigenous"]), set(w.PCT["forest"]))

    def test_band_shape_matches_shape(self):
        from pipeline.build.world import BandIndex, BandShape
        from pipeline.core.geo import Shape

        outer = [(0, 0), (10, 0), (10, 10), (5, 4), (0, 10)]
        hole = [(2, 1), (4, 1), (4, 3), (2, 3)]
        a, b = BandShape([outer, hole], band=1.5), Shape([outer, hole])
        for k in range(400):
            x, y = (k * 0.37) % 11 - 0.5, (k * 0.53) % 11 - 0.5
            self.assertEqual(a.contains(x, y), b.contains(x, y), (x, y))
        idx = BandIndex([BandShape([hole]), a], cell_km=3)
        self.assertEqual(idx.locate(3, 2), 0)
        self.assertEqual(idx.locate(8, 2), 1)
        self.assertEqual(idx.locate(20, 2), -1)

    def test_river_names(self):
        from pipeline.build import world as w

        self.assertEqual(w.river_display_name("Manawatū River"), "Manawatū")
        self.assertEqual(w.river_display_name("Clutha River/Mata-Au"), "Clutha / Mata-Au")
        self.assertEqual(w.river_display_name("Te Awa Kairangi / Hutt River"), "Te Awa Kairangi / Hutt")
        gaz = [
            {"name": "Manawatū River", "category": "stream", "lon": 175.5, "lat": -40.3},
            {"name": "Waihōu River", "category": "stream", "lon": 173.6, "lat": -35.4},
            {"name": "Waihou River", "category": "stream", "lon": 175.7, "lat": -37.4},
            {"name": "Ōhau", "category": "settlement", "lon": 175.2, "lat": -40.7},
        ]
        ne = [{"name": "Manawatu", "lines": [[(175.4, -40.3), (175.6, -40.3)]]},
              {"name": "Rakaia", "lines": [[(172.0, -43.5)]]},
              {"name": "Waihou", "lines": [[(173.7, -35.4)]]}]  # nearest is the Northland one, but the alias pins it
        names = w.river_names(ne, gaz)
        self.assertEqual(names, {"Manawatu": "Manawatū", "Rakaia": "Rakaia", "Waihou": "Waihou"})

    def test_inset_buffer(self):
        from pipeline.build import world as w
        from pipeline.core.hexgrid import HexGrid

        g = HexGrid(5.0, 30, 20)
        water = [w.OCEAN] * g.size
        frame = [80.0, 40.0, 120.0, 80.0]
        self.assertEqual(w.inset_buffer_violations(g, water, frame), [])
        near = g.cell_at(70.0, 60.0)  # outside the frame, < 3 hex widths away
        far = g.cell_at(20.0, 60.0)
        water[near] = water[far] = w.COAST
        self.assertEqual(w.inset_buffer_violations(g, water, frame), [near])


class OfflineCliTest(unittest.TestCase):
    def test_offline_fetch_checks_the_cache(self):
        """--offline: 'fetch' (and the fetch step of 'all') calls each source with fetch.OFFLINE set, so
        it only confirms the cache; a source with a missing file stops 'all' before processing."""
        calls = []

        def ok(force=False):
            calls.append(("ok", cli.fetch.OFFLINE, force))

        def missing(force=False):
            calls.append(("missing", cli.fetch.OFFLINE, force))
            raise cli.fetch.OfflineError("--offline: m/x.csv is not cached")

        good = mock.Mock(fetch=ok)
        with mock.patch.dict(cli.BY_ID, {"x": good}, clear=True), mock.patch("builtins.print"), \
                mock.patch.object(cli.fetch, "OFFLINE", False):
            cli.main(["fetch", "--offline"])
            self.assertEqual(calls, [("ok", True, False)])
            with mock.patch.object(cli, "cmd_process") as proc, mock.patch.object(cli, "cmd_build") as build, \
                    mock.patch.object(cli, "cmd_check", return_value=0):
                cli.main(["all", "--offline"])
            proc.assert_called_once()
            build.assert_called_once()
            with self.assertRaises(SystemExit):
                cli.main(["fetch", "--offline", "--force"])
            cli.main(["fetch"])
            self.assertEqual(calls[-1], ("ok", False, False))

        calls.clear()
        with mock.patch.dict(cli.BY_ID, {"m": mock.Mock(fetch=missing), "x": good}, clear=True), \
                mock.patch("builtins.print"), mock.patch.object(cli.fetch, "OFFLINE", False), \
                mock.patch.object(cli, "cmd_process") as proc:
            with self.assertRaises(SystemExit) as cm:
                cli.main(["all", "--offline"])
            self.assertIn("m", str(cm.exception.code))
            proc.assert_not_called()
            self.assertEqual([c[0] for c in calls], ["missing", "ok"])  # every source is checked


if __name__ == "__main__":
    unittest.main()
