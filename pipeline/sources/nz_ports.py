"""New Zealand seaports: the US NGA World Port Index (Pub 150) NZ entries, from a keyless ArcGIS Online mirror.

Layer `New_Zealand_Ports_(Prototype)` (services.arcgis.com/XTtANUDT8Va4DLwI): the 22 World Port Index entries for New
Zealand, with WPI index number, name, position and harbour size/type. The World Port Index is a US Government work
(public domain). WPI names are kept as `wpi_name`; `name` is the port's usual NZ name with macrons and corrected
spelling (NAMES below; e.g. "Wanganui" → "Whanganui", "Manukau Habour" → "Manukau Harbour").

Cargo tonnage: no keyless official series by port was found. The Ministry of Transport's FIGS port tables stop at
March 2016 (archived) and transport.govt.nz blocks scripts. An optional hand-made seed `pipeline/seeds/port_tonnage.csv`
(columns `wpi_index,tonnes,year,basis,source_url,retrieved,transcriber`) adds total cargo tonnes per port; without
it every `tonnes` is None (DATA_CONTRACTS infrastructure.json).
"""

from __future__ import annotations

import csv
import json
import urllib.parse

from ..core.paths import ROOT
from ..core.source import Source, SourceInfo

SERVICE = "https://services.arcgis.com/XTtANUDT8Va4DLwI/arcgis/rest/services/New_Zealand_Ports_(Prototype)/FeatureServer/0"
FIELDS = "OBJECTID,INDEX_NO,PORT_NAME,COUNTRY,LATITUDE,LONGITUDE,HARBORSIZE,HARBORTYPE,SHELTER,MAX_VESSEL"
SEED = ROOT / "pipeline" / "seeds" / "port_tonnage.csv"

# WPI name → usual NZ name (macrons as in the LINZ Gazetteer; misspellings fixed). Unlisted names are kept.
NAMES = {
    "Opua": "Ōpua",
    "Whangarei": "Whangārei (Northport, Marsden Point)",
    "Wanganui": "Whanganui",
    "Manukau Habour": "Manukau Harbour",
    "Port Lyttelton": "Lyttelton",
    "Bluff Harbour": "Bluff",
    "New Plymouth": "New Plymouth (Port Taranaki)",
    "Otago Harbour": "Otago Harbour (Port Chalmers)",
}
# WPI name → (lon, lat, source): ports whose WPI point is not where the cargo port is. Whangārei's WPI point is the
# town wharf; the deep-water cargo port is Northport at Marsden Point, 6.7 km away.
POSITION_FIX = {
    "Whangarei": (174.499711, -35.840303, "LINZ NZ Gazetteer 'Marsden Point' (Point, feat_id 138836), beside Northport"),
}
HARBOUR_SIZE = {"L": "large", "M": "medium", "S": "small", "V": "very small"}
HARBOUR_TYPE = {"CN": "coastal natural", "CB": "coastal breakwater", "CT": "coastal tide gate", "RN": "river natural",
                "RB": "river basin", "RT": "river tide gate", "LC": "lake or canal", "OR": "open roadstead",
                "TH": "typhoon harbour"}


def query_url(count_only: bool = False) -> str:
    q = {"where": "1=1", "f": "json" if count_only else "geojson"}
    if count_only:
        q["returnCountOnly"] = "true"
    else:
        q.update({"outFields": FIELDS, "outSR": "4326", "orderByFields": "INDEX_NO", "resultRecordCount": "2000"})
    return f"{SERVICE}/query?{urllib.parse.urlencode(q)}"


def clean(v):
    if v is None:
        return None
    s = str(v).strip()
    return None if s in ("", "-99", "-999", "-997", "NULL", "..", "C", "S", "U") else s


def num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f in (-999.0, -997.0, -99.0) else f


def port_records(features: list[dict]) -> list[dict]:
    """WPI features → [{id, index, wpi_name, name, lon, lat, harbour_size, harbour_type}], NZ only, sorted by index."""
    out = []
    for f in features:
        p = f.get("properties") or {}
        if clean(p.get("COUNTRY")) not in (None, "NZ"):
            continue
        idx = num(p.get("INDEX_NO"))
        coords = (f.get("geometry") or {}).get("coordinates") or [None, None]
        lon, lat = num(p.get("LONGITUDE")), num(p.get("LATITUDE"))
        if lon is None or lat is None:
            lon, lat = num(coords[0]), num(coords[1])
        wpi = clean(p.get("PORT_NAME"))
        if idx is None or wpi is None or lon is None or lat is None:
            continue
        fix = POSITION_FIX.get(wpi)
        if fix:
            lon, lat = fix[0], fix[1]
        out.append({
            "id": f"wpi-{int(idx)}", "index": int(idx), "wpi_name": wpi, "name": NAMES.get(wpi, wpi),
            "lon": round(lon, 5), "lat": round(lat, 5), "position_fix": fix[2] if fix else None,
            # WPI codes, mapped directly: 'S' is "small" here, not a suppression sentinel.
            "harbour_size": HARBOUR_SIZE.get(str(p.get("HARBORSIZE") or "").strip().upper()),
            "harbour_type": HARBOUR_TYPE.get(str(p.get("HARBORTYPE") or "").strip().upper()),
        })
    out.sort(key=lambda r: r["index"])
    return out


def read_seed(rows) -> dict[int, dict]:
    """port_tonnage.csv rows → {wpi index: {tonnes, year, basis, source_url}}; blank tonnes → None (never 0)."""
    out = {}
    for r in rows:
        idx = num(r.get("wpi_index"))
        if idx is None:
            continue
        t = num(r.get("tonnes"))
        out[int(idx)] = {"tonnes": None if t is None else int(round(t)), "year": clean(r.get("year")),
                         "basis": clean(r.get("basis")), "source_url": clean(r.get("source_url"))}
    return out


class NgaPorts(Source):
    info = SourceInfo(
        id="nga_ports",
        title="World Port Index: New Zealand ports",
        publisher="US National Geospatial-Intelligence Agency (World Port Index, Pub 150), via an ArcGIS Online "
                  "mirror ('New Zealand Ports (Prototype)')",
        homepage="https://msi.nga.mil/Publications/WPI",
        license="Public domain (US Government work). The ArcGIS Online mirror adds no licence terms.",
        description="The 22 New Zealand entries of the World Port Index: name, position and harbour size and type. "
                    "Names are shown in their usual New Zealand form with macrons (the WPI spelling is kept as "
                    "`wpi_name`). The index has no cargo figures; tonnage needs a manual seed (Ministry of Transport "
                    "or port company annual reports) and is otherwise left blank.",
        used_for=["Ports on the map", "Commerce advisor: ports"],
    )

    def fetch(self, force=False):
        count = self.download(query_url(count_only=True), "count.json", force=force)
        expected = json.loads(count.read_text(encoding="utf-8"))["count"]
        path = self.download(query_url(), "ports.geojson", force=force)
        got = len(json.loads(path.read_text(encoding="utf-8")).get("features") or [])
        if got != expected:
            self.discard("ports.geojson")
            raise RuntimeError(f"nga_ports: fetched {got} features, returnCountOnly says {expected}")
        print(f"    {got} ports")

    def process(self):
        feats = json.loads((self.raw_dir / "ports.geojson").read_text(encoding="utf-8"))["features"]
        ports = port_records(feats)
        seed = {}
        if SEED.exists():
            with open(SEED, encoding="utf-8-sig", newline="") as f:
                seed = read_seed(csv.DictReader(r for r in f if not r.startswith("#")))
        for p in ports:
            s = seed.get(p["index"]) or {}
            p["tonnes"], p["year"], p["basis"] = s.get("tonnes"), s.get("year"), s.get("basis")
            p["tonnes_source"] = s.get("source_url")
        n_t = sum(1 for p in ports if p["tonnes"] is not None)
        print(f"    {len(ports)} NZ ports, {n_t} with seeded tonnage" + ("" if SEED.exists() else " (no seed)"))
        return {
            "vintage": "World Port Index (NGA Pub 150), NZ mirror",
            "_files": ["count.json", "ports.geojson"],
            "seed": str(SEED.relative_to(ROOT)) if SEED.exists() else None,
            "tonnage_rule": ("Total cargo tonnes per port from the manual seed pipeline/seeds/port_tonnage.csv "
                             "(Ministry of Transport or port company annual reports), with its year and basis. No "
                             "keyless official series by port exists, so without the seed tonnage is blank."),
            "ports": ports,
        }
