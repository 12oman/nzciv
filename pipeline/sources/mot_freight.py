"""National Freight Demand Study 2017/18 (Ministry of Transport): region-to-region freight tonnes by mode.

The study (Richard Paling Consulting, Murray King & Francis Small Consultancy and EROAD for the Ministry of
Transport, final report September 2019, revision 1 October 2019) publishes four origin-destination tables for
2017/18, in million tonnes to one decimal:

* "Total movements by rail in 2017/18 (m tonnes)" (printed as "Table" with no number, after Table 5.3)
* Table 5.4 "Total movements by coastal shipping in 2017/18 (m tonnes)"
* Table 5.5 "Total movements by road in 2017/18 (m tonnes)"
* Table 5.6 "Total movements by all modes in 2017/18 (m tonnes)" (also the executive summary's Table 4)

The tables use 14 zones: 13 regions plus "TNM" (Tasman, Nelson and Marlborough, published as one zone). A cell
printed as 0.0 is a flow under 0.05 m tonnes, not a missing value. The commodity tables (Table 4.3 ff.) have uneven
layouts and are not read.

Source file (DECISIONS D5.5): transport.govt.nz answers scripts with an Incapsula bot wall, so the fetch tries the
publisher's URL once with the normal client and then the pinned Internet Archive snapshot of the same PDF. The
manifest records both URLs. The PDF is read with a small standard-library text extractor (FlateDecode content
streams, Tm/Td positioned Tj/TJ strings, grouped into lines by their y position): no PDF library is needed because
this PDF uses plain literal strings with a standard font encoding.
"""

from __future__ import annotations

import json
import re
import zlib

from ..core import fetch
from ..core.source import Source, SourceInfo
from ..core.store import atomic_write_text
from ._resource_util import download_checked

PDF_URL = "https://www.transport.govt.nz/assets/Uploads/Report/NFDS3-Final-Report-Oct2019-Rev1.pdf"
SNAPSHOT = "20210224185745"
PDF_MIRROR = f"https://web.archive.org/web/{SNAPSHOT}id_/{PDF_URL}"
PDF_FILE = "NFDS3-Final-Report-Oct2019-Rev1.pdf"
TITLE = "National Freight Demand Study 2017/18"
YEAR = "2017/18"

# Zones in the tables' row and column order; the key is the last word of the row label.
ZONES = [
    ("NTL", "Northland", "Northland", ["NTL"]),
    ("AUK", "Auckland", "Auckland", ["AUK"]),
    ("WKO", "Waikato", "Waikato", ["WKO"]),
    ("BOP", "Plenty", "Bay of Plenty", ["BOP"]),
    ("GIS", "Gisborne", "Gisborne", ["GIS"]),
    ("HKB", "Bay", "Hawke's Bay", ["HKB"]),
    ("TKI", "Taranaki", "Taranaki", ["TKI"]),
    ("MWT", "Wanganui", "Manawatū-Whanganui", ["MWT"]),
    ("WGN", "Wellington", "Wellington", ["WGN"]),
    ("TNM", "TNM", "Tasman, Nelson and Marlborough", ["TAS", "NSN", "MBH"]),
    ("WTC", "Coast", "West Coast", ["WTC"]),
    ("CAN", "Canterbury", "Canterbury", ["CAN"]),
    ("OTA", "Otago", "Otago", ["OTA"]),
    ("STL", "Southland", "Southland", ["STL"]),
]
# The column header is printed over one or two lines ("Bay of / Plenty"); its first line always reads in this order.
HEADER = ["Northland", "Auckland", "Waikato", "Gisborne", "Taranaki", "Wellington", "TNM", "Otago", "Total"]
TABLES = {
    "all": "Total movements by all modes in 2017/18 (m tonnes)",
    "road": "Total movements by road in 2017/18 (m tonnes)",
    "rail": "Total movements by rail in 2017/18 (m tonnes)",
    "coastal": "Total movements by coastal shipping in 2017/18 (m tonnes)",
}
MODES = [("road", "Road"), ("rail", "Rail"), ("coastal", "Coastal shipping")]
ROUND_TOL = 0.05 * 15 + 1e-9  # a row of 14 values each rounded to 0.1, against its rounded total
NUM = re.compile(r"^-?\d+(?:\.\d+)?$")


# ------------------------------------------------------------------ minimal PDF text extraction

_TOKEN = re.compile(rb"\((?:\\.|[^\\)])*\)|\[|\]|/[^\s/\[\]()<>{}]+|[-+]?\d*\.?\d+|[A-Za-z'\"*]+|<[0-9A-Fa-f\s]*>")
_ESC = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}


def _literal(b: bytes) -> str:
    """A PDF literal string token "(...)" → text (escapes resolved; bytes read as Latin-1)."""
    b, out, i = b[1:-1], bytearray(), 0
    while i < len(b):
        c = b[i]
        if c == 0x5C and i + 1 < len(b):
            n = b[i + 1]
            if n in _ESC:
                out.append(_ESC[n])
                i += 2
            elif 0x30 <= n <= 0x37:
                j, digits = i + 1, b""
                while j < len(b) and len(digits) < 3 and 0x30 <= b[j] <= 0x37:
                    digits += bytes([b[j]])
                    j += 1
                out.append(int(digits, 8) & 0xFF)
                i = j
            elif n in (0x0A, 0x0D):  # line continuation
                i += 2
            else:
                out.append(n)
                i += 2
        else:
            out.append(c)
            i += 1
    return out.decode("latin-1")


def pdf_streams(data: bytes):
    """Every FlateDecode stream body of a PDF that inflates (fonts and images included; callers filter)."""
    for m in re.finditer(rb"stream\r?\n", data):
        start = m.end()
        end = data.find(b"endstream", start)
        if end < 0:
            continue
        try:
            yield zlib.decompress(data[start:end])
        except zlib.error:
            continue


def text_runs(content: bytes) -> list[tuple[float, float, str]]:
    """(x, y, text) for each Tj / TJ / ' string in a content stream, positioned by Tm and Td/TD."""
    out, stack, arr = [], [], None
    x = y = lx = ly = 0.0
    for t in _TOKEN.findall(content):
        if t == b"[":
            arr = []
            continue
        if t == b"]":
            stack.append(("arr", arr or []))
            arr = None
            continue
        if arr is not None:
            if t.startswith(b"("):
                arr.append(_literal(t))
            continue
        if t.startswith(b"("):
            stack.append(("s", _literal(t)))
            continue
        if re.fullmatch(rb"[-+]?\d*\.?\d+", t):
            stack.append(("n", float(t)))
            continue
        if t.startswith(b"/") or t.startswith(b"<"):
            stack.append(("o", t))
            continue
        op = t.decode("latin-1")
        nums = [v for k, v in stack if k == "n"]
        if op == "Tm" and len(nums) >= 6:
            x, y = nums[-2], nums[-1]
            lx, ly = x, y
        elif op in ("Td", "TD") and len(nums) >= 2:
            lx, ly = lx + nums[-2], ly + nums[-1]
            x, y = lx, ly
        elif op in ("Tj", "'") and stack and stack[-1][0] == "s":
            out.append((x, y, stack[-1][1]))
        elif op == "TJ" and stack and stack[-1][0] == "arr":
            out.append((x, y, "".join(stack[-1][1])))
        stack = []
    return out


def text_lines(runs: list[tuple[float, float, str]]) -> list[list[str]]:
    """Runs grouped into lines by rounded y (top to bottom), each line split into words left to right."""
    rows: dict[int, list[tuple[float, str]]] = {}
    for x, y, s in runs:
        rows.setdefault(round(y), []).append((x, s))
    return [" ".join(s for _, s in sorted(r)).split() for _, r in sorted(rows.items(), reverse=True)]


# ------------------------------------------------------------------ tables


def parse_od_table(lines: list[list[str]]) -> tuple[list[list[float]], float] | None:
    """(14 × 14 origin-destination matrix, printed grand total), m tonnes as printed, from a page's lines, or None.

    A data row ends in 15 numbers (14 destinations + total); its zone is the last word of its label. The header and
    every row total are checked against the matrix (within rounding).
    """
    header_ok = any(_contains(l, HEADER) for l in lines)
    if not header_ok:
        return None
    keys = [z[1] for z in ZONES]
    rows: dict[str, list[float]] = {}
    total_row = None
    for line in lines:
        words, nums = list(line), []
        while words and NUM.match(words[-1]):
            nums.insert(0, float(words.pop()))
        if len(nums) != 15 or not words:
            continue
        key = words[-1]
        if key == "Total":
            total_row = nums
        elif key in keys and key not in rows:
            rows[key] = nums
    if len(rows) != 14 or total_row is None:
        return None
    m = [rows[k][:14] for k in keys]
    for k, row in zip(keys, m):
        if abs(sum(row) - rows[k][14]) > ROUND_TOL:
            raise ValueError(f"NFDS row {k}: values sum to {sum(row):.1f}, printed total {rows[k][14]}")
    for j in range(14):
        col = sum(r[j] for r in m)
        if abs(col - total_row[j]) > ROUND_TOL:
            raise ValueError(f"NFDS column {keys[j]}: values sum to {col:.1f}, printed total {total_row[j]}")
    return m, total_row[14]


def _contains(line: list[str], seq: list[str]) -> bool:
    """True if `seq` appears in `line` in order (other words may sit between)."""
    it = iter(line)
    return all(any(w == s for w in it) for s in seq)


def find_tables(data: bytes) -> tuple[dict[str, list[list[float]]], dict[str, float]]:
    """The four OD tables from the report PDF and their printed grand totals. A title found twice (executive summary
    and main report) must give the same matrix."""
    found: dict[str, list[list[float]]] = {}
    printed: dict[str, float] = {}
    for content in pdf_streams(data):
        if b"BT" not in content:
            continue
        lines = text_lines(text_runs(content))
        joined = [" ".join(l) for l in lines]
        for key, title in TABLES.items():
            if not any(title in j for j in joined):
                continue
            parsed = parse_od_table(lines)
            if parsed is None:
                continue
            m, printed[key] = parsed
            if key in found and found[key] != m:
                raise ValueError(f"NFDS table '{title}' printed twice with different values")
            found[key] = m
    missing = [TABLES[k] for k in TABLES if k not in found]
    if missing:
        raise ValueError(f"NFDS report: tables not found: {missing}")
    return found, printed


def summarise(tables: dict[str, list[list[float]]], printed: dict[str, float]) -> dict:
    """Totals and consistency checks (m tonnes). `*_m` are sums of the printed one-decimal cells; `printed_total_m`
    are the tables' own printed grand totals (278.7 for all modes), which differ by rounding."""
    total = lambda m: round(sum(map(sum, m)), 1)
    diag = lambda m: round(sum(m[i][i] for i in range(len(m))), 1)
    worst = max(abs(tables["all"][i][j] - sum(tables[k][i][j] for k, _ in MODES))
                for i in range(14) for j in range(14))
    return {
        "total_m": total(tables["all"]),
        "within_m": diag(tables["all"]),
        "inter_regional_m": round(total(tables["all"]) - diag(tables["all"]), 1),
        "by_mode_m": {k: total(tables[k]) for k, _ in MODES},
        "worst_mode_sum_gap_m": round(worst, 2),
        "printed_total_m": {k: printed.get(k) for k in TABLES},
    }


class MotFreight(Source):
    info = SourceInfo(
        id="mot_freight",
        title="National Freight Demand Study 2017/18: freight between regions by mode",
        publisher="Ministry of Transport – Te Manatū Waka (study by Richard Paling Consulting, Murray King & Francis "
                  "Small Consultancy and EROAD)",
        homepage="https://www.transport.govt.nz/statistics-and-insights/freight-and-logistics/",
        license="Crown copyright, Ministry of Transport, CC BY 4.0. The Ministry's copyright statement: \"Under the "
                "terms of the Creative Commons Attribution 4.0 International (BY) Licence, you are free to copy, "
                "distribute and adapt Crown copyright material on the website as long as you attribute the material "
                "to the Ministry of Transport\" (https://www.transport.govt.nz/footer/disclaimer, which refuses "
                "scripts; read 2026-12-02 from the Internet Archive copy "
                "https://web.archive.org/web/20260214061901/https://www.transport.govt.nz/footer/disclaimer). "
                "Only published figures are used, with attribution.",
        description="Origin-destination tables of freight moved in 2017/18 between 14 zones (13 regions, plus "
                    "Tasman, Nelson and Marlborough as one zone), in million tonnes to one decimal place: all modes, "
                    "road, rail and coastal shipping (report Tables 5.4–5.6 and the rail table before them). A 0.0 is a flow under 0.05 m tonnes. "
                    "The study models freight from production, consumption and trade data and EROAD truck GPS "
                    "records, so the flows are estimates (≈). transport.govt.nz blocks scripts, so the report PDF is "
                    f"an archived copy (Internet Archive snapshot {SNAPSHOT}) of the Ministry's own file.",
        used_for=["Trade routes layer (freight between regions)", "Commerce advisor: freight by region"],
    )

    def fetch(self, force=False):
        cached = self.raw_dir / PDF_FILE
        if cached.exists() and not force:
            return
        path = download_checked(self, PDF_URL, PDF_FILE, force=force, magic=b"%PDF", binary=True, skip_errors=True)
        if path is None:
            print("      publisher refused the download (bot wall); using the Internet Archive copy")
            path = download_checked(self, PDF_MIRROR, PDF_FILE, force=force, magic=b"%PDF", binary=True,
                                    skip_errors=True)
            if path is None:
                raise RuntimeError(f"NFDS report not available from {PDF_URL} or {PDF_MIRROR}")
            self._note_archive(PDF_FILE, PDF_URL, SNAPSHOT)

    def _note_archive(self, rel: str, original: str, snapshot: str) -> None:
        """Record the publisher's URL and the snapshot timestamp in the manifest entry (DECISIONS D5.5)."""
        manifest = fetch.read_manifest(self.id)
        if rel in manifest:
            manifest[rel]["original_url"] = original
            manifest[rel]["snapshot"] = snapshot
            manifest[rel]["note"] = "archived copy (Internet Archive) of the publisher's file"
            atomic_write_text(fetch.manifest_path(self.id), json.dumps(manifest, indent=2, sort_keys=True))

    def process(self):
        data = (self.raw_dir / PDF_FILE).read_bytes()
        tables, printed = find_tables(data)
        summary = summarise(tables, printed)
        if summary["printed_total_m"]["all"] != 278.7 or abs(summary["total_m"] - 278.7) > 1.0:
            raise ValueError(f"NFDS all-modes total {summary['total_m']} m tonnes (the report says 278.7)")
        entry = fetch.read_manifest(self.id).get(PDF_FILE, {})
        archived = bool(entry.get("snapshot"))
        print(f"    4 OD tables × 14 zones; total {summary['total_m']} m t, inter-regional "
              f"{summary['inter_regional_m']} m t, by mode {summary['by_mode_m']}, worst mode-sum gap "
              f"{summary['worst_mode_sum_gap_m']} m t; pdf {'archived ' + entry['snapshot'] if archived else 'direct'}")
        return {
            "vintage": f"{TITLE} (final report, October 2019)",  # fetch path is recorded in sources.json, not here
            "_files": [PDF_FILE],
            "title": TITLE,
            "year": YEAR,
            "unit": "million tonnes, as printed (one decimal; 0.0 = under 0.05)",
            "urls": {"original": PDF_URL, "snapshot": entry.get("snapshot"),
                     "downloaded": entry.get("url")},
            "archived": archived,
            "zones": [{"id": zid, "name": name, "regions": regs} for zid, _, name, regs in ZONES],
            "modes": [{"id": m, "name": n} for m, n in MODES],
            "tables": {k: tables[k] for k in ("all", "road", "rail", "coastal")},   # [origin][destination]
            "table_titles": TABLES,
            "summary": summary,
        }
