"""New Zealand Petroleum and Minerals (NZP&M, MBIE): coal production by mine, gold and ironsand production, and
the minerals and petroleum permits.

Three sources (all keyless):

* ``nzpam_coal``    The "<year> production figures" page of operating coal mines (an HTML table: coalfield, mine,
  operator, rank, type, production in tonnes; region header rows). Markers on the mine name: ``*`` private coal
  operation (production not published: blank → None, never 0), ``#`` mixture of Crown and private coal (only the
  Crown-owned production is shown), ``$`` production from stockpiles. The newest year page that exists is used.
* ``nzpam_gold``    The annual "<year> mining production statistics" workbook (sheet "Metallic Minerals <year>":
  gold in kg by mine for Waihi and Macraes, placer gold by district, and the ironsand mines, whose production NZP&M
  withholds for confidentiality → None) and the "gold production 1993–<year>" series (Macraes, Waihi, other).
  Both links are discovered on the minerals industry-statistics index page.
* ``nzpam_permits`` The NZP&M permits layers from the keyless NIWA ArcGIS Online mirror (``Petroleum_and_minerals``
  FeatureServer, a snapshot of the NZP&M data of May 2025): mining permits and licences (layer 30, mining types only),
  petroleum permits (layer 23) and offshore platforms (layer 37). The official NZP&M ArcGIS server
  (data.nzpam.govt.nz) is tried first and resets the connection from outside NZ networks; the interim records which
  one was used. Polygons are reduced to an area-weighted centroid and a bounding box (no outlines are kept). The
  seed ``pipeline/seeds/petroleum_fields.csv`` names the producing oil and gas fields by permit.

NZP&M publishes its statistics under CC BY 4.0 (Crown copyright, MBIE). The NIWA mirror item carries no licence of
its own; its copyright text credits NZP&M, so the data is attributed to NZP&M as a mirror.
"""

from __future__ import annotations

import csv
import html
import io
import json
import re
import urllib.error
import urllib.parse
from datetime import date

from ..core import fetch
from ..core.paths import ROOT
from ..core.source import Source, SourceInfo
from ._resource_util import download_checked, xlsx_rows

SITE = "https://www.nzpam.govt.nz"
PUBLISHER = "New Zealand Petroleum and Minerals (NZP&M), Ministry of Business, Innovation and Employment"
LICENCE = "CC BY 4.0 (Crown copyright, NZP&M / MBIE)"
SENTINELS = {"", "-", "–", "-999", "-997", "C", "..", "S", "NULL", "Null", "null", "Suppress", "Withheld",
             "Not available", "Not available*", "n/a", "N/A"}


def clean_num(v) -> float | None:
    """'908,897' → 908897; sentinels and blanks → None (never 0)."""
    if v is None:
        return None
    s = str(v).strip()
    if s in SENTINELS:
        return None
    try:
        x = float(s.replace(",", "").replace("$", ""))
    except ValueError:
        return None
    return int(x) if x.is_integer() else x


def _text(cell: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", cell)).split())


# --- coal --------------------------------------------------------------------------------

COAL_PAGE = SITE + "/nz-industry/nz-minerals/minerals-statistics/coal/operating-mines-3/{year}-production-figures"
COAL_YEAR = 2024  # newest year verified; fetch also looks for the next one
RANKS = {"B": "bituminous", "SB": "sub-bituminous", "L": "lignite"}
MARKERS = {"*": "private coal operation: production not published",
           "#": "mixture of Crown-owned and private coal: only Crown-owned production is shown",
           "$": "production obtained from stockpiles or former stockpiles as part of rehabilitation"}
COAL_COLS = ["Coalfield", "Mine", "Operator", "Rank", "Type"]


def parse_coal_table(page: str, year: int) -> list[dict]:
    """The production table → [{region, coalfield, mine, operator, rank, type, tonnes, markers}].

    Single-cell rows are region headings. The header must read Coalfield, Mine, Operator, Rank, Type,
    Production <year> (tonnes)."""
    tables = re.findall(r"<table.*?</table>", page, re.S | re.I)
    if not tables:
        raise RuntimeError("no table on the coal production page")
    rows = [[_text(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S | re.I)]
            for tr in re.findall(r"<tr.*?</tr>", tables[0], re.S | re.I)]
    header = rows[0]
    if header[:5] != COAL_COLS or not re.match(rf"Production {year}\b", header[5]):
        raise RuntimeError(f"unexpected coal table header {header}")
    out, region = [], None
    for r in rows[1:]:
        cells = [c for c in r]
        if len([c for c in cells if c]) == 1 and len(cells) <= 2:
            region = next(c for c in cells if c)
            continue
        if len(cells) < 6 or not cells[1]:
            continue
        name = cells[1]
        marks = "".join(ch for ch in name if ch in MARKERS)
        out.append({"region": region, "coalfield": cells[0], "mine": name.rstrip("*#$ ").strip(),
                    "operator": cells[2], "rank": RANKS.get(cells[3], cells[3] or None), "type": cells[4] or None,
                    "tonnes": clean_num(cells[5]), "markers": [MARKERS[m] for m in marks]})
    return out


class NzpamCoal(Source):
    info = SourceInfo(
        id="nzpam_coal",
        title="NZP&M coal production by operating mine",
        publisher=PUBLISHER,
        homepage=SITE + "/nz-industry/nz-minerals/minerals-statistics/coal/operating-mines-3",
        license=LICENCE,
        description="Calendar-year coal production in tonnes for each operating coal mine (coalfield, mine, operator, "
        "rank, opencast or underground), from NZP&M's production figures page. Private coal operations do not "
        "report production (null); for mines mixing Crown and private coal only the Crown-owned part is shown.",
        used_for=["Coal mine resources (tonnes per year)"],
    )

    def _year(self) -> int:
        cached = sorted(int(m.group(1)) for p in self.raw_dir.glob("coal_production_*.html")
                        if (m := re.match(r"coal_production_(\d{4})\.html", p.name))) if self.raw_dir.exists() else []
        return cached[-1] if cached else COAL_YEAR

    def fetch(self, force=False):
        year = self._year()
        if not self.offline:
            for y in (date.today().year - 1, year + 1):
                if y > year and fetch.url_exists(COAL_PAGE.format(year=y), timeout=30):
                    year = y
                    break
        self.download(COAL_PAGE.format(year=year), f"coal_production_{year}.html", force=force)

    def process(self):
        year = self._year()
        rel = f"coal_production_{year}.html"
        path = self.raw_dir / rel
        if not path.exists():
            raise FileNotFoundError(f"{self.id}: {rel} not downloaded (run fetch {self.id})")
        page = path.read_text(encoding="utf-8")
        mines = parse_coal_table(page, year)
        text = _text(page)
        for m, meaning in (("*", "Private coal operation"), ("#", "Mixture of Crown owned and private coal"),
                           ("$", "Production obtained from stockpiles")):
            if meaning not in text:
                raise RuntimeError(f"{self.id}: the meaning of marker {m!r} changed on the page; re-read it")
        updated = re.search(r"Last updated:\s*([0-9]{1,2} \w+ [0-9]{4})", text)
        total = sum(m["tonnes"] or 0 for m in mines)
        print(f"    {len(mines)} mines, {total:,.0f} t published for {year} "
              f"({sum(m['tonnes'] is None for m in mines)} without a published figure)")
        return {
            "vintage": f"NZP&M coal production figures {year}",
            "_files": [rel],
            "year": year,
            "url": COAL_PAGE.format(year=year),
            "last_updated_at_source": updated.group(1) if updated else None,
            "unit": "tonnes",
            "markers": MARKERS,
            "mines": mines,
            "published_total_tonnes": total,
        }


# --- gold and ironsand ----------------------------------------------------------------

STATS_INDEX = SITE + "/nz-industry/nz-minerals/minerals-statistics/industry-statistics"
PROD_RE = re.compile(r'href="([^"]*?/(\d{4})-mining-production-statistics\.xlsx)"')
GOLD_RE = re.compile(r'href="([^"]*?/gold-production-1993-(\d{4})\.xlsx)"')
PROD_FALLBACK = SITE + "/assets/Uploads/our-industry/statistics/2023-24-minerals-statistics/2024-mining-production-statistics.xlsx"
GOLD_FALLBACK = SITE + "/assets/Uploads/our-industry/statistics/2023-24-minerals-statistics/gold-production-1993-2024.xlsx"
IRONSAND_NOTE = ("Due to the limited producers for ironsands, NZP&M will not publish production figures")


def parse_metallic(rows, year: int) -> dict:
    """Sheet "Metallic Minerals <year>" → {gold: {mines: [{name, kg: {y: v}}], total_kg: {y: v}},
    silver: {...}, ironsand: {mines: [names], withheld: bool}}. The year columns come from the header row
    that reads 'METAL', 'MINES' (the row above holds the years)."""
    rows = list(rows)
    years_row = None
    for i, r in enumerate(rows):
        if r.get("A") == "METAL" and r.get("B") == "MINES":
            years_row = rows[i - 1]
            start = i + 1
            break
    else:
        raise RuntimeError("Metallic Minerals sheet: header row 'METAL | MINES' not found")
    qty_cols = [(c, int(v)) for c, v in sorted(years_row.items()) if v.isdigit() and rows[start - 1].get(c) == "Quantity"]
    if year not in [y for _, y in qty_cols]:
        raise RuntimeError(f"Metallic Minerals sheet: no {year} quantity column ({qty_cols})")
    out: dict = {}
    section = None
    for r in rows[start:]:
        a, b = (r.get("A") or "").strip(), (r.get("B") or "").strip()
        if a in ("Gold", "Silver", "Ironsand"):
            section = a.lower()
            out[section] = {"unit": "kg", "mines": [], "total_kg": None}
            continue
        if section is None or not b:
            continue
        if b.startswith("Total"):
            if section in ("gold", "silver"):
                out[section]["total_kg"] = {y: clean_num(r.get(c)) for c, y in qty_cols}
            else:
                out[section]["withheld"] = all(clean_num(r.get(c)) is None for c, _ in qty_cols)
            section = None if section == "ironsand" else section
            continue
        if b.startswith("(") or b.startswith("Please"):
            continue
        out[section]["mines"].append({"name": b, "kg": {y: clean_num(r.get(c)) for c, y in qty_cols}})
    for k in ("gold", "ironsand"):
        if k not in out or not out[k]["mines"]:
            raise RuntimeError(f"Metallic Minerals sheet: no {k} mines found")
    return out


def parse_gold_series(rows) -> dict:
    """gold-production-1993-<year>.xlsx → {year: {macraes, waihi, other, total}} in kg."""
    rows = list(rows)
    out, cols = {}, None
    for r in rows:
        if r.get("A") == "Year":
            cols = {v.strip().lower(): c for c, v in r.items()}
            continue
        if cols and (r.get("A") or "").isdigit():
            out[r["A"]] = {"macraes": clean_num(r.get(cols.get("macraes"))), "waihi": clean_num(r.get(cols.get("waihi"))),
                           "other": clean_num(r.get(cols.get("other"))),
                           "total": clean_num(r.get(cols.get("total production (kg)")))}
    if not out:
        raise RuntimeError("gold series: no year rows")
    return out


class NzpamGold(Source):
    info = SourceInfo(
        id="nzpam_gold",
        title="NZP&M mining production statistics: gold by mine and ironsand",
        publisher=PUBLISHER,
        homepage=STATS_INDEX,
        license=LICENCE,
        description="Calendar-year gold production in kilograms by mine (Macraes, Waihi) and placer district, and the "
        "list of ironsand mines (Taharoa, Waikato North Head), from NZP&M's annual mining production statistics "
        "workbook; plus the gold production series since 1993. Ironsand production has been withheld for "
        "confidentiality since 2017 (null).",
        used_for=["Gold mine resources (kg per year)", "Ironsand mine resources (production withheld: null)"],
    )

    def _cached(self, prefix: str) -> str | None:
        names = sorted(p.name for p in self.raw_dir.glob(f"{prefix}*.xlsx")) if self.raw_dir.exists() else []
        return names[-1] if names else None

    def fetch(self, force=False):
        prod, gold = PROD_FALLBACK, GOLD_FALLBACK
        if not self.offline:
            try:
                p = self.download(STATS_INDEX, "_index.html", force=True)
                page = p.read_text(encoding="utf-8", errors="replace")
                self.discard("_index.html")
                if found := sorted(PROD_RE.findall(page), key=lambda t: t[1]):
                    prod = urllib.parse.urljoin(SITE, found[-1][0])
                if found := sorted(GOLD_RE.findall(page), key=lambda t: t[1]):
                    gold = urllib.parse.urljoin(SITE, found[-1][0])
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                print(f"      statistics index not reachable ({e}); using the known 2024 links")
        py = re.search(r"(\d{4})-mining-production", prod).group(1)
        gy = re.search(r"1993-(\d{4})", gold).group(1)
        for url, rel in ((prod, f"mining_production_{py}.xlsx"), (gold, f"gold_production_1993_{gy}.xlsx")):
            if download_checked(self, url, rel, force=force, magic=b"PK", binary=True) is None:
                raise RuntimeError(f"{self.id}: {url} is not available")

    def process(self):
        prod, gold = self._cached("mining_production_"), self._cached("gold_production_1993_")
        if not prod or not gold:
            raise FileNotFoundError(f"{self.id}: workbooks not downloaded (run fetch {self.id})")
        year = int(re.search(r"(\d{4})", prod).group(1))
        metal = parse_metallic(xlsx_rows(self.raw_dir / prod, f"Metallic Minerals {year}"), year)
        notes = " ".join(" ".join(r.values()) for r in xlsx_rows(self.raw_dir / prod, "INDEX"))
        if IRONSAND_NOTE not in notes:
            raise RuntimeError(f"{self.id}: the ironsand confidentiality note changed; re-read the INDEX sheet")
        series = parse_gold_series(xlsx_rows(self.raw_dir / gold))
        g = metal["gold"]
        print(f"    gold {year}: " + ", ".join(f"{m['name']} {m['kg'][year] or 0:,.0f} kg" for m in g["mines"])
              + f"; ironsand mines {[m['name'] for m in metal['ironsand']['mines']]} (withheld)")
        return {
            "vintage": f"NZP&M mining production statistics {year}",
            "_files": [prod, gold],
            "year": year,
            "gold": g,
            "silver": metal.get("silver"),
            "ironsand": {"mines": [m["name"] for m in metal["ironsand"]["mines"]], "unit": "tonnes",
                         "production": None, "withheld": True,
                         "note": "NZP&M does not publish ironsand production since 2017, to keep the few producers' "
                                 "figures confidential."},
            "gold_series": series,
            "gold_note": "Gold production is taken from the annual reporting permit holders provide to NZP&M.",
        }


# --- permits ----------------------------------------------------------------------------

MIRROR = "https://services3.arcgis.com/fp1tibNcN9mbExhG/arcgis/rest/services/Petroleum_and_minerals/FeatureServer"
OFFICIAL = "https://data.nzpam.govt.nz/hosting/rest/services?f=json"
MINERAL_FIELDS = ["PERMIT_NUM", "PERMIT_T_1", "PERMIT_MIN", "MINERALS", "OPERATOR", "PERMIT_OPE", "PERMIT_LOC",
                  "PERMIT_ARE", "PERMIT_A_1", "PERMIT_STA", "PERMIT_OFF"]
PETRO_FIELDS = ["Number", "Type", "Operation", "Operator", "Location", "Area", "AreaUnits", "PERMIT_OFFSHORE_ONSHORE",
                "Status", "Minerals"]
LAYERS = {"minerals": (30, "PERMIT_T_1 LIKE '%Mining%'", MINERAL_FIELDS),
          "petroleum": (23, "1=1", PETRO_FIELDS),
          "platforms": (37, "1=1", ["objnam", "catofp", "prodct"])}
OID = {30: "FID", 23: "OBJECTID_1", 37: "OBJECTID"}  # each layer's objectIdField (stable paging order)
FIELDS_SEED = ROOT / "pipeline" / "seeds" / "petroleum_fields.csv"
PAGE = 2000


def query_url(layer: int, where: str, fields: list[str], offset: int | None = None, count_only: bool = False) -> str:
    q = {"where": where, "f": "json"}
    if count_only:
        q["returnCountOnly"] = "true"
    else:
        q.update({"outFields": ",".join(fields), "outSR": "4326", "geometryPrecision": "5",
                  "maxAllowableOffset": "0.0005", "orderByFields": OID[layer],
                  "resultOffset": str(offset or 0), "resultRecordCount": str(PAGE)})
    return f"{MIRROR}/{layer}/query?" + urllib.parse.urlencode(q)


def ring_area_centroid(ring) -> tuple[float, float, float]:
    """Signed shoelace area and centroid of one ring of [lon, lat] (planar degrees; fine for a permit)."""
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        k = x0 * y1 - x1 * y0
        a += k
        cx += (x0 + x1) * k
        cy += (y0 + y1) * k
    if a == 0:
        n = len(ring)
        return 0.0, sum(p[0] for p in ring) / n, sum(p[1] for p in ring) / n
    return a / 2, cx / (3 * a), cy / (3 * a)


def polygon_centroid(rings) -> tuple[float, float] | None:
    """Area-weighted centroid of Esri rings (outer rings clockwise, holes counter-clockwise: signed areas add up)."""
    parts = [ring_area_centroid([list(p[:2]) for p in r]) for r in rings if len(r) >= 3]
    total = sum(a for a, _, _ in parts)
    if not parts:
        return None
    if abs(total) < 1e-12:
        return parts[0][1], parts[0][2]
    return sum(a * x for a, x, _ in parts) / total, sum(a * y for a, _, y in parts) / total


def bbox(rings) -> list[float] | None:
    pts = [p for r in rings for p in r]
    if not pts:
        return None
    return [round(min(p[0] for p in pts), 4), round(min(p[1] for p in pts), 4),
            round(max(p[0] for p in pts), 4), round(max(p[1] for p in pts), 4)]


def area_km2(value, units) -> float | None:
    v = clean_num(value)
    if v is None:
        return None
    u = (units or "").strip().lower()
    return round(v / 100, 3) if u in ("ha", "hectares") else round(v, 3)


def read_fields_seed(text: str) -> list[dict]:
    body = "\n".join(line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#"))
    rows = list(csv.DictReader(io.StringIO(body)))
    for r in rows:
        if r["kind"] not in ("oil", "gas"):
            raise ValueError(f"petroleum_fields.csv: kind must be oil or gas, not {r['kind']!r}")
    return rows


def fields_from_seed(seed: list[dict], petroleum: dict) -> tuple[list[dict], list[str]]:
    """Group seed rows by field → [{field, kind, status, permits, operator, area_km2, lon, lat, offshore, note}]
    (lon/lat: area-weighted mean of the permits' centroids), plus permits the snapshot lacks."""
    groups: dict[str, dict] = {}
    missing = []
    for r in seed:
        p = petroleum.get(r["permit"].strip())
        if p is None:
            missing.append(r["permit"])
            continue
        g = groups.setdefault(r["field"], {"field": r["field"], "kind": r["kind"], "status": r["status"],
                                           "permits": [], "operators": [], "area_km2": 0.0, "_w": [],
                                           "offshore": False, "note": r["note"]})
        g["permits"].append(p["number"])
        if p["operator"] and p["operator"] not in g["operators"]:
            g["operators"].append(p["operator"])
        g["area_km2"] += p["area_km2"] or 0
        g["offshore"] |= p["offshore"]
        if p["centroid"]:
            g["_w"].append((p["area_km2"] or 1, p["centroid"]))
    out = []
    for g in groups.values():
        w = g.pop("_w")
        tot = sum(a for a, _ in w)
        g["lon"] = round(sum(a * c[0] for a, c in w) / tot, 5) if w else None
        g["lat"] = round(sum(a * c[1] for a, c in w) / tot, 5) if w else None
        g["area_km2"] = round(g["area_km2"], 1)
        out.append(g)
    return out, missing


class NzpamPermits(Source):
    info = SourceInfo(
        id="nzpam_permits",
        title="NZP&M minerals and petroleum permits (NIWA ArcGIS mirror, May 2025 snapshot)",
        publisher=PUBLISHER + "; mirrored by NIWA on ArcGIS Online",
        homepage="https://data.nzpam.govt.nz/",
        license=LICENCE + ". The NIWA mirror item states no licence of its own; its copyright text credits NZP&M, "
        "so the data is attributed to NZP&M. The official NZP&M ArcGIS service was not reachable from the build host.",
        description="Active minerals mining permits and coal mining licences (number, type, operation name, operator, "
        "minerals, area), petroleum permits (mining licences and permits with their field names, exploration "
        "permits) and offshore production platforms, from NZP&M's permit layers as mirrored by NIWA (snapshot of "
        "May 2025, so newer permits are missing). Polygons are reduced to a centroid and a bounding box. The "
        "producing oil and gas fields are named in a small documented seed (pipeline/seeds/petroleum_fields.csv).",
        used_for=["Positions of coal and gold mines (permit centroids)", "Oil and gas field resources (permit area)"],
    )

    def _plan_counts(self) -> dict[str, str]:
        return {k: query_url(lay, where, fields, count_only=True) for k, (lay, where, fields) in LAYERS.items()}

    def fetch(self, force=False):
        if not self.offline:
            ok = fetch.url_exists(OFFICIAL, timeout=20)
            (self.raw_dir).mkdir(parents=True, exist_ok=True)
            (self.raw_dir / "_official_check.json").write_text(json.dumps(
                {"url": OFFICIAL, "checked": date.today().isoformat(), "reachable": ok}))
            print(f"      official NZP&M service {'reachable (still using the documented mirror)' if ok else 'not reachable'}; "
                  "fetching the NIWA mirror")
        for key, (layer, where, fields) in LAYERS.items():
            count_rel = f"{key}_count.json"
            p = self.download(self._plan_counts()[key], count_rel, force=force)
            n = json.loads(p.read_text())["count"]
            for k, off in enumerate(range(0, max(n, 1), PAGE)):
                self.download(query_url(layer, where, fields, off), f"{key}_{k:02d}.json", force=force)

    def _features(self, key: str) -> tuple[list[dict], list[str]]:
        p = self.raw_dir / f"{key}_count.json"
        if not p.exists():
            raise FileNotFoundError(f"{self.id}: {key} not downloaded (run fetch {self.id})")
        n = json.loads(p.read_text())["count"]
        feats, files = [], [p.name]
        for k in range((max(n, 1) + PAGE - 1) // PAGE):
            rel = f"{key}_{k:02d}.json"
            d = json.loads((self.raw_dir / rel).read_text())
            if "error" in d:
                raise RuntimeError(f"{self.id}: {rel} is an error response: {d['error']}")
            feats += d.get("features", [])
            files.append(rel)
        if len(feats) != n:
            raise RuntimeError(f"{self.id}: {key} has {len(feats)} features, returnCountOnly says {n}")
        return feats, files

    def process(self):
        files = []
        minerals = {}
        feats, f = self._features("minerals")
        files += f
        for ft in feats:
            a, g = ft["attributes"], ft.get("geometry") or {}
            num = (a.get("PERMIT_NUM") or "").strip()
            rings = g.get("rings") or []
            c = polygon_centroid(rings)
            minerals[num] = {
                "number": num, "type": (a.get("PERMIT_T_1") or "").strip() or None,
                "group": (a.get("PERMIT_MIN") or "").strip() or None, "minerals": (a.get("MINERALS") or "").strip() or None,
                "operator": (a.get("OPERATOR") or "").strip() or None,
                "operation": (a.get("PERMIT_OPE") or "").strip() or None,
                "location": (a.get("PERMIT_LOC") or "").strip() or None,
                "area_km2": area_km2(a.get("PERMIT_ARE"), a.get("PERMIT_A_1")),
                "status": (a.get("PERMIT_STA") or "").strip() or None,
                "offshore": (a.get("PERMIT_OFF") or "").strip().lower() == "offshore",
                "centroid": [round(c[0], 5), round(c[1], 5)] if c else None, "bbox": bbox(rings),
            }
        petroleum = {}
        feats, f = self._features("petroleum")
        files += f
        for ft in feats:
            a, g = ft["attributes"], ft.get("geometry") or {}
            num = (a.get("Number") or "").strip()
            rings = g.get("rings") or []
            c = polygon_centroid(rings)
            op = (a.get("Operation") or "").strip()
            petroleum[num] = {
                "number": num, "type": (a.get("Type") or "").strip() or None,
                "operation": None if op in ("", "None") else op,
                "operator": (a.get("Operator") or "").strip() or None, "basin": (a.get("Location") or "").strip() or None,
                "area_km2": area_km2(a.get("Area"), a.get("AreaUnits")),
                "offshore": (a.get("PERMIT_OFFSHORE_ONSHORE") or "").strip().lower() == "offshore",
                "status": (a.get("Status") or "").strip() or None, "minerals": (a.get("Minerals") or "").strip() or None,
                "centroid": [round(c[0], 5), round(c[1], 5)] if c else None, "bbox": bbox(rings),
            }
        feats, f = self._features("platforms")
        files += f
        platforms = [{"name": (ft["attributes"].get("objnam") or "").strip() or None,
                      "kind": (ft["attributes"].get("catofp") or "").strip() or None,
                      "product": (ft["attributes"].get("prodct") or "").strip() or None,
                      "lon": round(ft["geometry"]["points"][0][0], 5) if ft.get("geometry", {}).get("points") else None,
                      "lat": round(ft["geometry"]["points"][0][1], 5) if ft.get("geometry", {}).get("points") else None}
                     for ft in feats]
        seed = read_fields_seed(FIELDS_SEED.read_text(encoding="utf-8"))
        fields, missing = fields_from_seed(seed, petroleum)
        if missing:
            print(f"    ! petroleum_fields.csv names permits missing from the snapshot: {missing}")
        check = self.raw_dir / "_official_check.json"
        official = json.loads(check.read_text()) if check.exists() else None
        mining = sum(1 for p in minerals.values())
        print(f"    {mining} mining permits/licences, {len(petroleum)} petroleum permits, {len(platforms)} platforms; "
              f"{len(fields)} seeded fields ({', '.join(f['field'] + ' ' + f['kind'] for f in fields)})")
        return {
            "vintage": "NZP&M permits, NIWA ArcGIS mirror (snapshot May 2025)",
            "_files": files,
            "mirror": MIRROR,
            "snapshot": "2025-05-05 (layer lastEditDate 1746483760899)",
            "official": official,
            "rule": "Mining permits and licences only (layer 30, PERMIT_T_1 contains 'Mining'); every petroleum permit "
                    "(layer 23) and platform (layer 37). Centroid = area-weighted centroid of the permit polygon "
                    "rings in lon/lat; area in km² (minerals published in ha, petroleum in km²).",
            "minerals": minerals,
            "petroleum": petroleum,
            "platforms": platforms,
            "fields": fields,
            "fields_seed": {"file": "pipeline/seeds/petroleum_fields.csv", "missing_permits": missing},
        }
