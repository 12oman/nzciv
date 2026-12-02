"""Stats NZ statistical and administrative boundaries, functional urban areas and the area concordance.

Three sources, all from the keyless Stats NZ ArcGIS Online organisation (StatsNZGeospatial, CC BY 4.0):

* ``statsnz_boundaries``  Regional Council 2025 (16 regions + 99 Area Outside Region, i.e. the Chathams),
  Territorial Authority 2025 (67 TAs + 999 Area Outside TA), SA3 2026 and SA2 2026 polygons.
* ``statsnz_fua``         Functional Urban Areas 2026: component polygons dissolved by FUA code (55 FUAs), with
  the FUA class (TFUA) and the component types (IFUA). The two "outside FUA" polygons (TFUA 9) are not fetched.
* ``statsnz_concordance`` Meshblock Higher Geographies 2026, grouped server-side to SA1 × SA2 × SA3 × TA × TALB ×
  REGC × FUA/IFUA/TFUA × UR/IUR, with land area and meshblock counts. Also rolled up to SA2 rows and to one
  "main" assignment per SA2 (the row with the most land).

SA2 and SA3 are the 2026 versions, so their codes match the 2026 concordance (SA2 → FUA for city footprints).
Regions stay REGC 2025 (there is no 2026 version; MB 2026 carries REGC2025), and TAs are TA 2025 as planned
(TA 2026 has the same codes and names).

These are the full "definitive" layers, not the clipped ones: regions reach 12 nautical miles out to sea and TA 999
is the sea outside TAs. Land and sea are decided elsewhere (LINZ coastline); these polygons only assign owners by
point-in-polygon. The server generalises the outlines (maxAllowableOffset, in degrees) and rounds to 4 decimals.

Every query is paged with resultOffset/resultRecordCount; each page is its own cached raw file, and the total is
checked against returnCountOnly (for the group-by, the meshblock counts must add up to the meshblock total).
Coordinates are lon/lat degrees (EPSG:4326) with longitudes in (-180, 180]: the Chathams come out near -176.5.
"""

from __future__ import annotations

import json
import urllib.parse
from collections import defaultdict
from datetime import datetime, timezone
from typing import Callable, Iterator

from ..core.source import Source, SourceInfo

HOST = "https://services2.arcgis.com/vKb0s8tBIA3bdocZ/arcgis/rest/services"
HOMEPAGE = "https://datafinder.stats.govt.nz/"
LICENCE = "CC BY 4.0 (Stats NZ, Tatauranga Aotearoa)"
ATTRIB = "Stats NZ (Tatauranga Aotearoa), StatsNZGeospatial ArcGIS Online services"

REGC_YEAR = 2025
TA_YEAR = 2025
SA_YEAR = 2026  # SA2 and SA3: the year of the Meshblock Higher Geographies concordance
FUA_YEAR = 2026
MB_YEAR = 2026

SENTINELS = {"", "-999", "-997", "C", "..", "S", "NULL", "Null", "null", "Suppress", "SUPPRESS"}


# --- pure helpers (unit-tested) --------------------------------------------------------


def clean(v):
    """Attribute value with suppression sentinels and blanks mapped to None; strings stripped."""
    if v is None:
        return None
    if isinstance(v, str):
        v = v.strip()
        return None if v in SENTINELS else v
    if isinstance(v, (int, float)) and v in (-999, -997):
        return None
    return v


def norm_lon(lon: float) -> float:
    """Longitude wrapped into (-180, 180]."""
    while lon > 180:
        lon -= 360
    while lon <= -180:
        lon += 360
    return lon


def esri_rings(geom: dict | None, ndigits: int = 4) -> list[list[list[float]]]:
    """All rings of an Esri JSON polygon as [[lon, lat], ...] lists (even-odd rings, like core.geo.Shape), with
    longitudes in (-180, 180]. Rings under 4 points are dropped. A ring that straddles the antimeridian after
    wrapping is an error (none of these layers has one; the Chathams are wholly west of 180°)."""
    out = []
    for ring in (geom or {}).get("rings") or []:
        pts = [[round(norm_lon(float(p[0])), ndigits), round(float(p[1]), ndigits)] for p in ring]
        if len(pts) < 4:
            continue
        xs = [p[0] for p in pts]
        if max(xs) - min(xs) > 180:
            raise ValueError(f"ring crosses the antimeridian ({min(xs)} to {max(xs)})")
        out.append(pts)
    return out


def _num(v, ndigits=3):
    v = clean(v)
    return None if v is None else round(float(v), ndigits)


# TA names as Stats NZ publishes them (the councils' legal names) mostly lack macrons; the map shows the official
# place name's spelling (NZ Geographic Board, as in the LINZ Gazetteer and in the urban-area names). Whole words.
TA_MACRONS = {"Whangarei": "Whangārei", "Taupo": "Taupō", "Whakatane": "Whakatāne", "Kaikoura": "Kaikōura",
              "Kapiti": "Kāpiti", "Manawatu": "Manawatū", "Rangitikei": "Rangitīkei"}


def ta_display_name(name: str | None) -> str | None:
    """'Whangarei District' → 'Whangārei District' (TA_MACRONS); other names unchanged."""
    if not name:
        return name
    return " ".join(TA_MACRONS.get(w, w) for w in name.split(" "))


def area_records(features: list[dict], code_f: str, name_f: str) -> list[dict]:
    """[{code, name, land_km2, rings}] from Esri JSON features, sorted by code."""
    recs = []
    for f in features:
        a = f.get("attributes") or {}
        code = clean(a.get(code_f))
        if code is None:
            continue
        recs.append({
            "code": str(code),
            "name": clean(a.get(name_f)),
            "land_km2": _num(a.get("LAND_AREA_SQ_KM")),
            "rings": esri_rings(f.get("geometry")),
        })
    recs.sort(key=lambda r: r["code"])
    return recs


def dissolve_fuas(features: list[dict], year: int = FUA_YEAR) -> list[dict]:
    """FUA component polygons → one record per FUA: {code, name, class, class_name, land_km2, components, rings}.
    `class` is the TFUA code (1 metropolitan, 2 large, 3 medium, 4 small regional centre); TFUA 9 (outside any FUA)
    is skipped. Components keep the IFUA type (101 urban core, 102 secondary core, 103 satellite, 201 hinterland).
    Components do not overlap, so concatenating their rings keeps even-odd point-in-polygon correct."""
    y = year
    by: dict[str, dict] = {}
    for f in features:
        a = f.get("attributes") or {}
        code, tfua = clean(a.get(f"FUA{y}_V1_00")), clean(a.get(f"TFUA{y}_V1_00"))
        if code is None or tfua is None or str(tfua).startswith("9"):
            continue
        code = str(code)
        rec = by.setdefault(code, {
            "code": code,
            "name": clean(a.get(f"FUA{y}_V1_00_NAME")),
            "class": str(tfua),
            "class_name": clean(a.get(f"TFUA{y}_V1_00_NAME")),
            "land_km2": 0.0,
            "components": [],
            "rings": [],
        })
        land = _num(a.get("LAND_AREA_SQ_KM"))
        rec["land_km2"] = round(rec["land_km2"] + (land or 0.0), 3)
        rec["components"].append({
            "type": clean(a.get(f"IFUA{y}_V1_00")),
            "type_name": clean(a.get(f"IFUA{y}_V1_00_NAME")),
            "land_km2": land,
        })
        rec["rings"] += esri_rings(f.get("geometry"))
    for rec in by.values():
        rec["components"].sort(key=lambda c: (c["type"] or "", -(c["land_km2"] or 0)))
    return [by[k] for k in sorted(by)]


# Concordance: (output key, code field, name field or None). Names go to a lookup table, rows carry codes.
CONC_LEVELS = [
    ("sa1", f"SA1{MB_YEAR}_V1_00", None),
    ("sa2", f"SA2{MB_YEAR}_V1_00", f"SA2{MB_YEAR}_V1_00_NAME"),
    ("sa3", f"SA3{MB_YEAR}_V1_00", f"SA3{MB_YEAR}_V1_00_NAME"),
    ("ta", f"TA{MB_YEAR}_V1_00", f"TA{MB_YEAR}_V1_00_NAME"),
    ("talb", f"TALB{MB_YEAR}_V1_00", f"TALB{MB_YEAR}_V1_00_NAME"),
    ("regc", "REGC2025_V1_00", "REGC2025_V1_00_NAME"),
    ("fua", f"FUA{MB_YEAR}_V1_00", f"FUA{MB_YEAR}_V1_00_NAME"),
    ("ifua", f"IFUA{MB_YEAR}_V1_00", f"IFUA{MB_YEAR}_V1_00_NAME"),
    ("tfua", f"TFUA{MB_YEAR}_V1_00", f"TFUA{MB_YEAR}_V1_00_NAME"),
    ("ur", f"UR{MB_YEAR}_V1_00", f"UR{MB_YEAR}_V1_00_NAME"),
    ("iur", f"IUR{MB_YEAR}_V1_00", f"IUR{MB_YEAR}_V1_00_NAME"),
]
CONC_KEYS = [k for k, _, _ in CONC_LEVELS]
SA2_KEYS = [k for k in CONC_KEYS if k != "sa1"]


def concordance(features: list[dict]) -> dict:
    """Group-by rows (attributes with the CONC_LEVELS fields + land_km2 + n_mb) → tidy concordance.

    * `sa1`: [[sa1, sa2, sa3, ta, talb, regc, fua, ifua, tfua, ur, iur, land_km2, n_mb], ...] (columns in `sa1_cols`)
    * `sa2`: the same rolled up without SA1 (an SA2 can sit on several rows: split by FUA, TA, UR, ...)
    * `sa2_main`: {sa2: {sa3, ta, talb, regc, fua, ifua, tfua, ur, iur}} from the SA2's row with the most land
      (ties and all-water SA2s: most meshblocks, then lowest codes)
    * `names`: {level: {code: name}}
    """
    names: dict[str, dict] = {k: {} for k, _, n in CONC_LEVELS if n}
    sa1_rows = []
    sa2_acc: dict[tuple, list] = {}
    for f in features:
        a = f.get("attributes") or f
        codes = []
        for k, cf, nf in CONC_LEVELS:
            c = clean(a.get(cf))
            c = None if c is None else str(c)
            codes.append(c)
            if nf and c is not None:
                nm = clean(a.get(nf))
                if nm is not None:
                    names[k].setdefault(c, nm)
        land = _num(a.get("land_km2"), 6) or 0.0
        n_mb = int(clean(a.get("n_mb")) or 0)
        sa1_rows.append(codes + [round(land, 4), n_mb])
        acc = sa2_acc.setdefault(tuple(codes[1:]), [0.0, 0])
        acc[0] += land
        acc[1] += n_mb
    sa1_rows.sort(key=lambda r: [x or "" for x in r[:len(CONC_KEYS)]])
    sa2_rows = sorted(([*k, round(v[0], 4), v[1]] for k, v in sa2_acc.items()),
                      key=lambda r: [x or "" for x in r[:len(SA2_KEYS)]])
    main: dict[str, dict] = {}
    best: dict[str, tuple] = {}
    for r in sa2_rows:
        sa2 = r[0]
        if sa2 is None:
            continue
        rank = (r[-2], r[-1])
        if sa2 not in best or rank > best[sa2]:
            best[sa2] = rank
            main[sa2] = dict(zip(SA2_KEYS[1:], r[1:len(SA2_KEYS)]))
    return {
        "sa1_cols": CONC_KEYS + ["land_km2", "n_mb"],
        "sa1": sa1_rows,
        "sa2_cols": SA2_KEYS + ["land_km2", "n_mb"],
        "sa2": sa2_rows,
        "sa2_main": {k: main[k] for k in sorted(main)},
        "names": {k: dict(sorted(v.items())) for k, v in names.items()},
        "n_mb": sum(r[-1] for r in sa1_rows),
    }


def page_chain(load: Callable[[int], dict | None]) -> Iterator[tuple[int, dict]]:
    """Follow cached ArcGIS pages 0, 1, 2, ... until one says exceededTransferLimit is false (or is missing)."""
    n = 0
    while True:
        d = load(n)
        if d is None:
            raise FileNotFoundError(f"page {n} missing")
        if "error" in d:
            raise RuntimeError(f"ArcGIS error on page {n}: {d['error']}")
        yield n, d
        if not d.get("exceededTransferLimit"):
            return
        if not d.get("features"):
            raise RuntimeError(f"page {n} is empty but says exceededTransferLimit")
        n += 1


# --- ArcGIS paging on top of Source.download ---------------------------------------------


class _ArcGISSource(Source):
    """Shared fetch/read for paged Stats NZ FeatureServer queries. Subclasses list LAYERS:
    {key: (service, params, page_size)}; raw files go to <key>/count.json, <key>/layer.json, <key>/page_NNN.json."""

    LAYERS: dict[str, tuple[str, dict, int]] = {}

    @staticmethod
    def _url(service: str, params: dict | None = None, *, query: bool = True) -> str:
        base = f"{HOST}/{service}/FeatureServer/0"
        return (base + "/query?" if query else base + "?") + urllib.parse.urlencode(params or {"f": "json"})

    def _json(self, rel: str) -> dict | None:
        p = self.raw_dir / rel
        if not p.exists():
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def _get_json(self, url: str, rel: str, force: bool) -> dict:
        path = self.download(url, rel, force=force)
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
        except ValueError:
            d = {"error": "not JSON"}
        if "error" in d:
            self.discard(rel)
            raise RuntimeError(f"{url}: ArcGIS error {d['error']}")
        return d

    def _fetch_layer(self, key: str, force: bool) -> None:
        service, params, page_size = self.LAYERS[key]
        where = params.get("where", "1=1")
        self._get_json(self._url(service, query=False), f"{key}/layer.json", force)
        count = self._get_json(self._url(service, {"where": where, "returnCountOnly": "true", "f": "json"}),
                               f"{key}/count.json", force)["count"]
        n, offset, got = 0, 0, 0
        while True:
            q = dict(params, resultOffset=offset, resultRecordCount=page_size, f="json")
            d = self._get_json(self._url(service, q), f"{key}/page_{n:03d}.json", force)
            k = len(d.get("features") or [])
            got += k
            offset += k
            if not d.get("exceededTransferLimit"):
                break
            if k == 0:
                raise RuntimeError(f"{key}: empty page {n} with exceededTransferLimit")
            n += 1
        self._check_count(key, self._read_layer(key)[0], count)
        print(f"    {key}: {n + 1} page(s), {got} rows, count {count}")

    def _check_count(self, key: str, features: list[dict], count: int) -> None:
        if len(features) != count:
            raise RuntimeError(f"{key}: {len(features)} features but returnCountOnly says {count}")

    def _read_layer(self, key: str) -> tuple[list[dict], list[str]]:
        """(features, raw files used) for one layer, following the cached page chain."""
        feats, files = [], [f"{key}/count.json", f"{key}/layer.json"]
        for n, d in page_chain(lambda n: self._json(f"{key}/page_{n:03d}.json")):
            feats += d.get("features") or []
            files.append(f"{key}/page_{n:03d}.json")
        return feats, files

    def _count(self, key: str) -> int:
        d = self._json(f"{key}/count.json")
        if d is None:
            raise FileNotFoundError(f"{self.id}: {key} not downloaded (run fetch {self.id})")
        return d["count"]

    def _edit_date(self, key: str) -> str | None:
        ms = ((self._json(f"{key}/layer.json") or {}).get("editingInfo") or {}).get("dataLastEditDate")
        return datetime.fromtimestamp(ms / 1000, timezone.utc).date().isoformat() if ms else None

    def fetch(self, force=False):
        for key in self.LAYERS:
            self._fetch_layer(key, force)


def _geom_params(fields: list[str], offset: float, where: str = "1=1") -> dict:
    return {
        "where": where,
        "outFields": ",".join(fields),
        "outSR": "4326",
        "maxAllowableOffset": f"{offset:g}",
        "geometryPrecision": "4",
        "orderByFields": "OBJECTID",
    }


# Generalisation in degrees (0.001° ≈ 80-110 m). SA2 is the finest because SA2 samples drive FUA footprints;
# hex sample points are ≥ 0.5 km apart, so 50 m is ample.
OFFSETS = {"regc": 0.002, "ta": 0.001, "sa3": 0.001, "sa2": 0.0005, "fua": 0.0005}


def _layer(prefix: str, year: int, key: str, page: int = 1000):
    code = f"{prefix}{year}_V1_00"
    service = {
        "REGC": f"Regional_Council_{year}", "TA": f"Territorial_Authority_{year}",
        "SA3": f"Statistical_Area_3_{year}", "SA2": f"Statistical_Area_2_{year}",
    }[prefix]
    return (service, _geom_params([code, code + "_NAME", "LAND_AREA_SQ_KM"], OFFSETS[key]), page)


def _rel_key(key: str, year: int) -> str:
    return f"{key}_{year}_o{OFFSETS[key]:g}"


class StatsnzBoundaries(_ArcGISSource):
    info = SourceInfo(
        id="statsnz_boundaries",
        title=f"Regional councils {REGC_YEAR}, territorial authorities {TA_YEAR}, SA3 and SA2 {SA_YEAR}",
        publisher=ATTRIB,
        homepage=HOMEPAGE,
        license=LICENCE,
        description="Stats NZ's definitive boundaries for the 16 regional council areas (plus 99 Area Outside "
        "Region, the Chatham Islands), the 67 territorial authorities (plus 999 Area Outside TA), statistical area 3 "
        "and statistical area 2, generalised by the server. Regions reach 12 nautical miles out to sea; land and sea "
        "come from the LINZ coastline, and these polygons only say which area a point on land belongs to.",
        used_for=["Region and territorial authority of every hex", "Region borders and labels",
                  "SA2 samples for city footprints and lens spreading"],
    )

    LAYERS = {
        _rel_key("regc", REGC_YEAR): _layer("REGC", REGC_YEAR, "regc"),
        _rel_key("ta", TA_YEAR): _layer("TA", TA_YEAR, "ta"),
        _rel_key("sa3", SA_YEAR): _layer("SA3", SA_YEAR, "sa3"),
        _rel_key("sa2", SA_YEAR): _layer("SA2", SA_YEAR, "sa2"),
    }
    SPEC = [  # (output key, layer key, code prefix, year)
        ("regions", _rel_key("regc", REGC_YEAR), "REGC", REGC_YEAR),
        ("tas", _rel_key("ta", TA_YEAR), "TA", TA_YEAR),
        ("sa3", _rel_key("sa3", SA_YEAR), "SA3", SA_YEAR),
        ("sa2", _rel_key("sa2", SA_YEAR), "SA2", SA_YEAR),
    ]

    def process(self):
        out, files, edited = {}, [], {}
        for name, key, prefix, year in self.SPEC:
            feats, fs = self._read_layer(key)
            self._check_count(key, feats, self._count(key))
            code = f"{prefix}{year}_V1_00"
            out[name] = area_records(feats, code, code + "_NAME")
            if name == "tas":
                for r in out[name]:
                    r["stats_name"] = r["name"]
                    r["name"] = ta_display_name(r["name"])
            files += fs
            edited[name] = self._edit_date(key)
        if len(out["regions"]) != 17 or len(out["tas"]) != 68:
            raise RuntimeError(f"expected 17 regions and 68 TAs, got {len(out['regions'])} and {len(out['tas'])}")
        for name in out:
            nring = sum(len(r["rings"]) for r in out[name])
            empty = sum(1 for r in out[name] if not r["rings"])
            print(f"    {name}: {len(out[name])} areas, {nring} rings, {empty} without geometry")
        return {
            "vintage": f"Stats NZ REGC {REGC_YEAR} V1.00, TA {TA_YEAR} V1.00, SA3 {SA_YEAR} V1.00, SA2 {SA_YEAR} "
                       f"V1.00 (definitive, not clipped; server-generalised "
                       + ", ".join(f"{k} {v:g}°" for k, v in OFFSETS.items() if k != "fua") + ")",
            "_files": files,
            "years": {"regions": REGC_YEAR, "tas": TA_YEAR, "sa3": SA_YEAR, "sa2": SA_YEAR},
            "generalised_deg": {k: v for k, v in OFFSETS.items() if k != "fua"},
            "edited": edited,
            **out,
        }


FUA_KEY = _rel_key("fua", FUA_YEAR)
_F = f"{FUA_YEAR}_V1_00"


class StatsnzFua(_ArcGISSource):
    info = SourceInfo(
        id="statsnz_fua",
        title=f"Functional urban areas {FUA_YEAR}",
        publisher=ATTRIB,
        homepage=HOMEPAGE,
        license=LICENCE,
        description=f"Stats NZ's functional urban areas ({FUA_YEAR}): an urban core plus the hinterland that "
        "commutes to it, built from 2023 Census commuting data. Classes: metropolitan area, large, medium and small "
        "regional centre. The component polygons (urban core, secondary core, satellite, hinterland) are merged into "
        "one outline per FUA.",
        used_for=["Cities: one city per FUA", "City class", "City footprints"],
    )

    LAYERS = {FUA_KEY: (
        f"Functional_Urban_Areas_{FUA_YEAR}",
        _geom_params([f"FUA{_F}", f"FUA{_F}_NAME", f"IFUA{_F}", f"IFUA{_F}_NAME", f"TFUA{_F}", f"TFUA{_F}_NAME",
                      "LAND_AREA_SQ_KM"], OFFSETS["fua"], where=f"TFUA{_F}<>'9'"),
        500,
    )}

    def process(self):
        feats, files = self._read_layer(FUA_KEY)
        self._check_count(FUA_KEY, feats, self._count(FUA_KEY))
        fuas = dissolve_fuas(feats)
        if not 50 <= len(fuas) <= 60:
            raise RuntimeError(f"expected about 55 FUAs, got {len(fuas)}")
        by_class = defaultdict(int)
        for f in fuas:
            by_class[f["class_name"]] += 1
        print(f"    {len(fuas)} FUAs from {len(feats)} component polygons: {dict(by_class)}")
        return {
            "vintage": f"Stats NZ FUA {FUA_YEAR} V1.00 (server-generalised {OFFSETS['fua']:g}°; outside-FUA areas "
                       "omitted)",
            "_files": files,
            "year": FUA_YEAR,
            "edited": self._edit_date(FUA_KEY),
            "fuas": fuas,
        }


CONC_KEY = f"mb{MB_YEAR}_groupby_sa1"
_CONC_FIELDS = [f for _, cf, nf in CONC_LEVELS for f in (cf, nf) if f]


class StatsnzConcordance(_ArcGISSource):
    info = SourceInfo(
        id="statsnz_concordance",
        title=f"Meshblock higher geographies {MB_YEAR} (SA1/SA2 concordance)",
        publisher=ATTRIB,
        homepage=HOMEPAGE,
        license=LICENCE,
        description=f"Which SA2, SA3, territorial authority, Auckland local board, region, functional urban area and "
        f"urban/rural area each SA1 belongs to, from Stats NZ's {MB_YEAR} meshblock table, summed by Stats NZ's map "
        "server. Where an SA2 straddles two areas (most often an FUA edge or land against water), its main area is "
        "the one holding most of its land.",
        used_for=["SA2 → FUA for city footprints and populations", "SA2 → TA, region for lenses"],
    )

    LAYERS = {CONC_KEY: (
        f"Meshblock_Higher_Geographies_{MB_YEAR}",
        {
            "where": "1=1",
            "groupByFieldsForStatistics": ",".join(_CONC_FIELDS),
            "outStatistics": json.dumps([
                {"statisticType": "sum", "onStatisticField": "LAND_AREA_SQ_KM", "outStatisticFieldName": "land_km2"},
                {"statisticType": "count", "onStatisticField": f"MB{MB_YEAR}_V1_00", "outStatisticFieldName": "n_mb"},
            ], separators=(",", ":")),
            "orderByFields": ",".join(cf for _, cf, _ in CONC_LEVELS),
        },
        2000,
    )}

    def _check_count(self, key, features, count):
        n_mb = sum(int((f.get("attributes") or {}).get("n_mb") or 0) for f in features)
        if n_mb != count:
            raise RuntimeError(f"{key}: groups cover {n_mb} meshblocks but returnCountOnly says {count}")

    def process(self):
        feats, files = self._read_layer(CONC_KEY)
        self._check_count(CONC_KEY, feats, self._count(CONC_KEY))
        conc = concordance(feats)
        n_sa2 = len(conc["sa2_main"])
        split = len(conc["sa2"]) - n_sa2
        print(f"    {len(conc['sa1'])} SA1 rows, {len(conc['sa2'])} SA2 rows for {n_sa2} SA2s "
              f"({split} extra rows from split SA2s), {conc['n_mb']} meshblocks")
        return {
            "vintage": f"Stats NZ Meshblock Higher Geographies {MB_YEAR} V1.00 (SA1/SA2/SA3/TA/TALB {MB_YEAR}, "
                       f"REGC 2025, FUA/UR {MB_YEAR})",
            "_files": files,
            "year": MB_YEAR,
            "edited": self._edit_date(CONC_KEY),
            "rule": "sa2_main: the SA2's row with the largest land area (then most meshblocks)",
            **conc,
        }
