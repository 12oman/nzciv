"""sources.ea_generation: current-unit rule, NSP coordinates (NZTM → lon/lat), pins, sentinels.

Tiny inline samples shaped like the EMI CSVs; no network."""

import unittest

from pipeline.sources import ea_generation as e

FLEET = """﻿PlantName,PointOfConnectionCode,UnitCode,ReconciliationTypeCode,TechnologyCode,Technology,FuelCode,Fuel,PeakingPlantFlag,PlantOperatorCode,PlantOperator,DateCommissioned,DateDecommissioned,NameplateMegawatts,EffectiveStartDate,EffectiveEndDate
Manapōuri,MAN2201,MAN0,GG,HYD,Hydro,HYD,Hydro,N,MERI,Meridian Energy Limited,1972-01-01,,802.0,1900-01-01,2099-12-31
Branch River (Arnold),ARG1101,BRR0,GG,HYD,Hydro,HYD,Hydro,N,TRUS,TrustPower Ltd,1983-01-01,,12.0,1900-01-01,2021-10-01
Old Peaker,OLD1101,OLD0,GG,OCGT,Open cycle,GAS,Gas,Y,XX,Old Co,1990-01-01,2019-05-01,50.0,1900-01-01,2099-12-31
Tauhara,TAB2201,TAB0,GG,GEO,Geothermal,GEO,Geothermal,N,CTCT,Contact Energy Limited,2023-01-01,,174.0,1900-01-01,2099-12-31
Junction Road,JRD1101,JRD0,N/A,OCGT,Open cycle,GAS,Gas,Y,NOVA,Nova Energy Limited,,,130.0,1900-01-01,2099-12-31
"""
NSP = """Current flag,NSP,POC code,Description,NZTM easting,NZTM northing
0,MAN2201MERIGG,MAN2201,MANAPOURI,1153000,4943000
1,MAN2201MERIGG,MAN2201,MANAPOURI,1153098,4943235
1,TAB2201CTCTGG,TAB2201,TAUHARA,,
1,JRD1101TODDGG,JRD1101,Junction Road,,
"""
PINS = """# comment line
poc_code,plant,lat,lon,source,source_url,retrieved,transcriber
TAB2201,Tauhara,-38.6681,176.151,Wikidata Q7688687 P625,https://www.wikidata.org/wiki/Q7688687,2026-12-02,test
"""


class HelpersTest(unittest.TestCase):
    def test_clean_and_num(self):
        for s in ("", "N/A", "-999", "S", None):
            self.assertIsNone(e.clean(s))
            self.assertIsNone(e.num(s))
        self.assertEqual(e.num("1,234.5"), 1234.5)
        self.assertEqual(e.clean("  Wairakei "), "Wairakei")

    def test_current(self):
        rows = e.read_csv(FLEET)
        self.assertEqual([r["PlantName"] for r in rows if e.is_current(r, "2026-12-02")],
                         ["Manapōuri", "Tauhara", "Junction Road"])

    def test_nsp_prefers_current_row(self):
        pts = e.nsp_points(e.read_csv(NSP))
        self.assertEqual(pts, {"MAN2201": (1153098.0, 4943235.0)})

    def test_latest_nsp(self):
        names = ["/x/20261128_NetworkSupplyPointsTable.csv", "20261201_NetworkSupplyPointsTable.csv", "other.csv"]
        self.assertEqual(e.latest_nsp(names), "20261201_NetworkSupplyPointsTable.csv")
        self.assertIsNone(e.latest_nsp(["nothing.csv"]))


class UnitsTest(unittest.TestCase):
    def test_positions(self):
        us = e.units(e.read_csv(FLEET), e.nsp_points(e.read_csv(NSP)), e.read_pins(PINS), "2026-12-02")
        by = {u["plant"]: u for u in us}
        man = by["Manapōuri"]
        self.assertEqual(man["fuel"], "hydro")
        self.assertEqual(man["mw"], 802.0)
        self.assertEqual(man["position"], "nsp")
        self.assertAlmostEqual(man["lon"], 167.27, delta=0.05)  # West Arm, Lake Manapōuri
        self.assertAlmostEqual(man["lat"], -45.52, delta=0.05)
        self.assertEqual(by["Tauhara"]["position"], "pin")
        self.assertEqual((by["Tauhara"]["lat"], by["Tauhara"]["lon"]), (-38.6681, 176.151))
        jr = by["Junction Road"]
        self.assertIsNone(jr["lon"])
        self.assertIsNone(jr["position"])
        self.assertIsNone(jr["commissioned"])  # blank date → None, not 0
        self.assertTrue(jr["peaking"])

    def test_pins_skip_comments(self):
        self.assertEqual(list(e.read_pins(PINS)), ["TAB2201"])
        self.assertEqual(e.read_plant_pins(PINS), {})

    def test_station_pin_overrides_the_connection_point(self):
        pins = """poc_code,plant_name,plant,lat,lon,source,source_url,retrieved,transcriber
TAB2201,,Tauhara,-38.6681,176.151,Wikidata Q7688687 P625,https://x,2026-12-02,test
MAN2201,Manapōuri,Manapōuri,-45.5216,167.2777,Wikidata Q1 P625,https://y,2026-12-02,test
"""
        self.assertEqual(list(e.read_pins(pins)), ["TAB2201"])
        self.assertEqual(list(e.read_plant_pins(pins)), ["Manapōuri"])
        us = e.units(e.read_csv(FLEET), e.nsp_points(e.read_csv(NSP)), e.read_pins(pins), "2026-12-02",
                     e.read_plant_pins(pins))
        man = {u["plant"]: u for u in us}["Manapōuri"]
        self.assertEqual((man["position"], man["lat"], man["lon"]), ("pin", -45.5216, 167.2777))
        self.assertEqual(man["pin_source"], "Wikidata Q1 P625")


if __name__ == "__main__":
    unittest.main()
