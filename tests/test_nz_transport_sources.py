"""Parsing logic of the nga_ports, ourairports, statsnz_intl_travel and mot_freight sources (inline samples, no network)."""

import datetime as dt
import unittest
import zlib

from pipeline.sources import mot_freight as mf
from pipeline.sources import nz_airports as na
from pipeline.sources import nz_ports as npo


class PortsTest(unittest.TestCase):
    def test_port_records(self):
        feats = [
            {"properties": {"INDEX_NO": 55180, "PORT_NAME": "Wanganui", "COUNTRY": "NZ", "LATITUDE": -39.95,
                            "LONGITUDE": 175.033333, "HARBORSIZE": "V", "HARBORTYPE": "RN"},
             "geometry": {"type": "Point", "coordinates": [175.03, -39.95]}},
            {"properties": {"INDEX_NO": 55060, "PORT_NAME": "Auckland", "COUNTRY": "NZ", "LATITUDE": None,
                            "LONGITUDE": None, "HARBORSIZE": "L", "HARBORTYPE": " "},
             "geometry": {"type": "Point", "coordinates": [174.766667, -36.85]}},
            {"properties": {"INDEX_NO": 1, "PORT_NAME": "Sydney", "COUNTRY": "AU", "LATITUDE": -33.8, "LONGITUDE": 151.2}},
            {"properties": {"INDEX_NO": None, "PORT_NAME": "Nowhere", "COUNTRY": "NZ"}},
        ]
        ports = npo.port_records(feats)
        self.assertEqual([p["id"] for p in ports], ["wpi-55060", "wpi-55180"])
        akl, wag = ports
        self.assertEqual((akl["lon"], akl["lat"]), (174.76667, -36.85))  # geometry when the fields are blank
        self.assertEqual((akl["harbour_size"], akl["harbour_type"]), ("large", None))
        self.assertEqual((wag["name"], wag["wpi_name"]), ("Whanganui", "Wanganui"))
        self.assertEqual(wag["harbour_type"], "river natural")

    def test_seed_blank_is_none(self):
        seed = npo.read_seed([{"wpi_index": "55080", "tonnes": "26000000", "year": "2025", "basis": "AR"},
                              {"wpi_index": "55060", "tonnes": "", "year": "2025"},
                              {"wpi_index": "", "tonnes": "5"}])
        self.assertEqual(seed[55080]["tonnes"], 26000000)
        self.assertIsNone(seed[55060]["tonnes"])
        self.assertEqual(len(seed), 2)


class AirportsTest(unittest.TestCase):
    def test_airport_records(self):
        rows = [
            {"ident": "NZAP", "type": "medium_airport", "name": "Taupo Airport", "latitude_deg": "-38.74",
             "longitude_deg": "176.084", "iso_country": "NZ", "municipality": "Taupo", "scheduled_service": "yes",
             "icao_code": "", "iata_code": "TUO"},
            {"ident": "NZ-0026", "type": "small_airport", "name": "Pitt Island Aerodrome", "latitude_deg": "-44.29",
             "longitude_deg": "-176.2", "iso_country": "NZ", "municipality": "", "scheduled_service": "yes",
             "icao_code": "", "iata_code": ""},
            {"ident": "NZ-H1", "type": "heliport", "name": "H", "latitude_deg": "-41", "longitude_deg": "174",
             "iso_country": "NZ", "scheduled_service": "no"},
            {"ident": "YSSY", "type": "large_airport", "name": "Sydney", "latitude_deg": "-33.9",
             "longitude_deg": "151.2", "iso_country": "AU", "scheduled_service": "yes"},
        ]
        out = na.airport_records(rows)
        self.assertEqual([a["ident"] for a in out], ["NZ-0026", "NZAP"])
        pitt, taupo = out
        self.assertIsNone(pitt["icao"])
        self.assertIsNone(pitt["municipality"])
        self.assertEqual((taupo["icao"], taupo["iata"], taupo["name"], taupo["municipality"]),
                         ("NZAP", "TUO", "Taupō Airport", "Taupō"))
        self.assertTrue(taupo["scheduled"])

    def test_macronise_whole_words(self):
        self.assertEqual(na.macronise("Wanganui Airport"), "Whanganui Airport")
        self.assertEqual(na.macronise("Taupoville"), "Taupoville")
        self.assertIsNone(na.macronise(None))

    def test_pax_seed(self):
        s = na.read_pax_seed([{"iata": "chc", "domestic_passengers": "4500000", "year": "2025"},
                              {"iata": "DUD", "domestic_passengers": ""}])
        self.assertEqual(s["CHC"]["domestic"], 4500000)
        self.assertIsNone(s["DUD"]["domestic"])

    def test_release_months(self):
        self.assertEqual(na.recent_months(dt.date(2026, 2, 10), 3), [(2026, 1), (2025, 12), (2025, 11)])
        self.assertTrue(na.travel_url(2026, 9).endswith(
            "International-travel-September-2026/Download-data/international-travel-september-2026.xlsx"))

    def test_parse_table8(self):
        rows = [
            {"A": "Table 8"},
            {"A": "Key characteristics of short-term travellers"},
            {"A": "Characteristic", "B": "September month", "C": "m2", "D": "m3", "E": "Year ended September",
             "F": "m2", "G": "m3", "H": "Change from 2025 to 2026"},
            {"A": "", "B": "2024", "C": "2025", "D": "2026", "E": "2024", "F": "2025", "G": "2026", "H": "Month"},
            {"A": "", "H": "Number", "I": "Percent"},
            {"A": "Overseas visitor arrivals(1)"},
            {"A": "Overseas airport(4) (top 6)"},
            {"A": "Sydney", "B": "1", "C": "2", "D": "3", "E": "10", "F": "20", "G": "30"},
            {"A": "New Zealand airport(5) (top 4)"},
            {"B": ""},
            {"A": "Auckland airport", "B": "1", "C": "2", "D": "3", "E": "100", "F": "200", "G": "300", "H": "9"},
            {"A": "Queenstown airport", "B": "1", "C": "2", "D": "3", "E": "40", "F": "50", "G": "60"},
            {"A": "New Zealand-resident traveller arrivals(6)"},
            {"A": "Age group (years)"},
            {"A": "Under 15", "B": "5", "E": "5"},
            {"A": "New Zealand airport(5) (top 4)"},
            {"B": ""},
            {"A": "Auckland airport", "E": "110", "F": "210", "G": "310"},
            {"A": "Queenstown airport", "E": "4", "F": "5", "G": "6"},
            {"A": "1. Overseas residents arriving …"},
        ]
        t = na.parse_table8(rows)
        self.assertEqual(t["month"], "September")
        self.assertEqual(t["years"], ["2024", "2025", "2026"])
        self.assertEqual(set(t["airports"]), {"Auckland airport", "Queenstown airport"})
        akl = t["airports"]["Auckland airport"]
        self.assertEqual(akl["code"], "AKL")
        self.assertEqual(akl["visitors"]["year"]["2026"], 300)
        self.assertEqual(akl["residents"]["year"]["2026"], 310)
        self.assertEqual(akl["visitors"]["month"]["2024"], 1)


ZONE_WORDS = ["Northland", "Auckland", "Waikato", "Plenty", "Gisborne", "Bay", "Taranaki", "Wanganui",
              "Wellington", "TNM", "Coast", "Canterbury", "Otago", "Southland"]


def table_lines(m, total_override=None):
    lines = [["Total", "movements", "by", "road", "in", "2017/18", "(m", "tonnes)"],
             ["Northland", "Auckland", "Waikato", "Gisborne", "Taranaki", "Wellington", "TNM", "Otago", "Total"],
             ["Bay", "of"]]
    for k, row in zip(ZONE_WORDS, m):
        label = ["Origin", k] if k == "Wanganui" else (["Hawke", "\x19", "s", "Bay"] if k == "Bay" else [k])
        lines.append(label + [f"{v:.1f}" for v in row] + [f"{sum(row):.1f}"])
    cols = [sum(r[j] for r in m) for j in range(14)]
    grand = total_override if total_override is not None else sum(cols)
    lines.append(["Total"] + [f"{v:.1f}" for v in cols] + [f"{grand:.1f}"])
    return lines


class FreightTest(unittest.TestCase):
    def matrix(self):
        return [[float((i * 3 + j) % 5) / 10 + (1.0 if i == j else 0.0) for j in range(14)] for i in range(14)]

    def test_parse_od_table(self):
        m = self.matrix()
        out, grand = mf.parse_od_table(table_lines(m))
        self.assertEqual(out, [[round(v, 1) for v in r] for r in m])
        self.assertAlmostEqual(grand, round(sum(map(sum, m)), 1), places=1)

    def test_parse_rejects_bad_totals_and_missing_rows(self):
        m = self.matrix()
        lines = table_lines(m)
        bad = [l[:-1] + ["99.9"] if l and l[0] == "Auckland" and len(l) > 10 else l for l in lines]
        with self.assertRaises(ValueError):
            mf.parse_od_table(bad)
        short = [l for l in lines if not (l and l[0] == "Otago" and len(l) > 10)]
        self.assertIsNone(mf.parse_od_table(short))
        self.assertIsNone(mf.parse_od_table([l for l in lines if l is not lines[1]]))  # no column header

    def test_literal_and_text_runs(self):
        self.assertEqual(mf._literal(rb"(Hawke\222s \(Bay\))"), "Hawke\x92s (Bay)")
        content = (b"BT /F1 1 Tf 10 0 0 10 72 700 Tm (Auckland) Tj ET\n"
                   b"BT 10 0 0 10 150 700 Tm [(6)5.2(1.8)] TJ ET\n"
                   b"BT 10 0 0 10 72 680 Tm (Total) Tj 50 0 Td (278.7) Tj ET")
        runs = mf.text_runs(content)
        self.assertEqual(runs, [(72.0, 700.0, "Auckland"), (150.0, 700.0, "61.8"), (72.0, 680.0, "Total"),
                                (122.0, 680.0, "278.7")])
        self.assertEqual(mf.text_lines(runs), [["Auckland", "61.8"], ["Total", "278.7"]])

    def test_find_tables_in_a_tiny_pdf(self):
        m = self.matrix()

        def page(title_words, mat):
            ops, y = [], 800
            for line in [title_words] + table_lines(mat)[1:]:
                x = 50
                for w in line:
                    esc = w.replace("(", "\\(").replace(")", "\\)")  # PDF strings escape parentheses
                    ops.append(f"BT 9 0 0 9 {x} {y} Tm ({esc}) Tj ET".encode("latin-1"))
                    x += 30
                y -= 15
            return zlib.compress(b"\n".join(ops))

        streams = []
        for key, title in mf.TABLES.items():
            mat = m if key in ("all", "road") else [[0.0] * 14 for _ in range(14)]
            streams.append(page(title.split(), mat))
        pdf = b"%PDF-1.5\n" + b"".join(b"1 0 obj\n<<>>\nstream\n" + s + b"\nendstream\nendobj\n" for s in streams)
        tables, printed = mf.find_tables(pdf)
        self.assertEqual(set(tables), set(mf.TABLES))
        self.assertEqual(tables["all"][0][0], round(m[0][0], 1))
        s = mf.summarise(tables, printed)
        self.assertAlmostEqual(s["total_m"], round(sum(map(sum, tables["all"])), 1))
        self.assertEqual(s["worst_mode_sum_gap_m"], 0.0)
        with self.assertRaises(ValueError):
            mf.find_tables(b"%PDF-1.5\n" + b"stream\n" + streams[0] + b"\nendstream\n")


if __name__ == "__main__":
    unittest.main()
