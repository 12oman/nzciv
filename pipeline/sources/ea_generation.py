"""Electricity Authority EMI: the dispatched generating fleet, positioned at its grid connection points.

Two keyless CSV files from the Electricity Market Information (EMI) website (CC BY 4.0), both redirected to the
EMI public blob store:

* ``DispatchedGenerationPlant.csv`` (Wholesale / Generation / GenerationFleet / Existing): one row per generating
  unit and validity period: plant name, point of connection (POC), unit code, technology, fuel, operator, nameplate
  MW, commissioning and decommissioning dates. It has **no coordinates**.
* ``<YYYYMMDD>_NetworkSupplyPointsTable.csv`` (Wholesale / MappingsAndGeospatial): every network supply point with
  its POC code and, for most, NZTM2000 easting/northing. A new dated file is published almost daily; fetch picks the
  newest one listed on the index page (under --offline, the newest cached one).

A unit is **current** when its row's ``EffectiveEndDate`` is in the future (EMI uses 2099-12-31) and
``DateDecommissioned`` is blank. Its position is its POC's NZTM point (the substation or connection point; the POC
table has no station coordinates), converted to lon/lat with ``core.nztm``, except for plants pinned in the documented
seed ``pipeline/seeds/ea_poc_pins.csv`` (Wikidata coordinates of the station): station rows (``plant_name`` set)
replace the POC point for plants more than about 5 km from it; POC rows position POCs without coordinates. A unit with
no position is kept with ``lon``/``lat`` null and listed in ``unpositioned``, so the builder can drop it with a note.

Nameplate MW is per unit as EMI publishes it. Sentinels (blank, ``N/A``, ``-999`` …) become None.
"""

from __future__ import annotations

import csv
import io
import re
import urllib.error
from collections import Counter, defaultdict
from datetime import date

from ..core.nztm import NZTM
from ..core.paths import ROOT
from ..core.source import Source, SourceInfo

EMI = "https://www.emi.ea.govt.nz"
FLEET_URL = EMI + "/Wholesale/Datasets/Generation/GenerationFleet/Existing/DispatchedGenerationPlant.csv"
FLEET_FILE = "DispatchedGenerationPlant.csv"
NSP_INDEX = EMI + "/Wholesale/Datasets/MappingsAndGeospatial/NetworkSupplyPointsTable"
NSP_RE = re.compile(r"(\d{8})_NetworkSupplyPointsTable\.csv")
PINS = ROOT / "pipeline" / "seeds" / "ea_poc_pins.csv"
LICENCE = ("CC BY 4.0. Electricity Authority copyright statement: \"licensed for re-use under the Creative Commons "
           "Attribution (CC-BY) 4.0 international licence\" (https://www.ea.govt.nz/copyright-disclaimer-transparency/). "
           "Station positions pinned from Wikidata (CC0) where the POC has no coordinates.")
SENTINELS = {"", "N/A", "NA", "-999", "-997", "C", "..", "S", "NULL", "Null", "null", "Suppress"}

# EMI FuelCode → plain fuel name used downstream (resources.py maps these to resource types).
FUELS = {"HYD": "hydro", "GEO": "geothermal", "WIN": "wind", "SOL": "solar", "ELE": "battery", "GAS": "gas",
         "CLG": "coal_gas", "DSL": "diesel"}


# --- pure helpers (unit-tested) --------------------------------------------------------


def clean(v):
    """Stripped text, or None for a sentinel/blank."""
    if v is None:
        return None
    v = str(v).strip()
    return None if v in SENTINELS else v


def num(v) -> float | None:
    v = clean(v)
    if v is None:
        return None
    try:
        return float(v.replace(",", ""))
    except ValueError:
        return None


def read_csv(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))


def is_current(row: dict, today: str) -> bool:
    """In service on `today` (ISO date): validity ends after today and no decommissioning date."""
    end = clean(row.get("EffectiveEndDate"))
    return (end is None or end > today) and clean(row.get("DateDecommissioned")) is None


def nsp_points(rows: list[dict]) -> dict[str, tuple[float, float]]:
    """POC code → (easting, northing) in NZTM metres. Current rows (flag 1) win over historical ones; rows without
    both coordinates are skipped."""
    out: dict[str, tuple[float, float]] = {}
    rank: dict[str, int] = {}
    for r in rows:
        poc = clean(r.get("POC code"))
        e, n = num(r.get("NZTM easting")), num(r.get("NZTM northing"))
        if not poc or e is None or n is None:
            continue
        k = 1 if clean(r.get("Current flag")) == "1" else 0
        if poc not in out or k > rank[poc]:
            out[poc], rank[poc] = (e, n), k
    return out


def _pin_rows(text: str) -> list[dict]:
    body = "\n".join(line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#"))
    return list(csv.DictReader(io.StringIO(body)))


def _pin(r: dict) -> dict:
    return {"lat": float(r["lat"]), "lon": float(r["lon"]), "source": r["source"].strip(),
            "source_url": r["source_url"].strip()}


def read_pins(text: str) -> dict[str, dict]:
    """ea_poc_pins.csv (comment lines start with #) → POC code → {lat, lon, source, source_url}, for the rows that
    pin a connection point (blank or absent `plant_name`)."""
    return {r["poc_code"].strip(): _pin(r) for r in _pin_rows(text) if not (r.get("plant_name") or "").strip()}


def read_plant_pins(text: str) -> dict[str, dict]:
    """ea_poc_pins.csv → exact EMI PlantName → pin, for the station rows (`plant_name` set): these replace the POC
    point, because the plant is more than about one hex radius from its grid connection point."""
    return {r["plant_name"].strip(): _pin(r) for r in _pin_rows(text) if (r.get("plant_name") or "").strip()}


def units(fleet: list[dict], points: dict, pins: dict, today: str, plant_pins: dict | None = None) -> list[dict]:
    """Current units with lon/lat (station pin, else NSP point, else POC pin, else None)."""
    plant_pins = plant_pins or {}
    out = []
    for r in fleet:
        if not is_current(r, today):
            continue
        poc = clean(r.get("PointOfConnectionCode"))
        lon = lat = None
        how = pin = None
        plant = clean(r.get("PlantName"))
        if plant in plant_pins:
            lon, lat = plant_pins[plant]["lon"], plant_pins[plant]["lat"]
            how, pin = "pin", plant_pins[plant]["source"]
        elif poc in points:
            lon, lat = NZTM.inverse(*points[poc])
            how = "nsp"
        elif poc in pins:
            lon, lat = pins[poc]["lon"], pins[poc]["lat"]
            how, pin = "pin", pins[poc]["source"]
        commissioned = clean(r.get("DateCommissioned"))
        fuel_code = clean(r.get("FuelCode"))
        out.append({
            "plant": clean(r.get("PlantName")), "poc": poc, "unit": clean(r.get("UnitCode")),
            "fuel_code": fuel_code, "fuel": FUELS.get(fuel_code or ""), "fuel_name": clean(r.get("Fuel")),
            "tech_code": clean(r.get("TechnologyCode")), "technology": clean(r.get("Technology")),
            "operator": clean(r.get("PlantOperator")), "peaking": clean(r.get("PeakingPlantFlag")) == "Y",
            "commissioned": int(commissioned[:4]) if commissioned and commissioned[:4].isdigit() else None,
            "mw": num(r.get("NameplateMegawatts")),
            "lon": None if lon is None else round(lon, 5), "lat": None if lat is None else round(lat, 5),
            "position": how, "pin_source": pin,
        })
    out.sort(key=lambda u: (u["plant"] or "", u["unit"] or "", u["poc"] or ""))
    return out


def latest_nsp(names) -> str | None:
    """The newest YYYYMMDD_NetworkSupplyPointsTable.csv among `names` (hrefs or file names)."""
    found = sorted({m.group(0) for n in names for m in [NSP_RE.search(n)] if m})
    return found[-1] if found else None


class EaGeneration(Source):
    info = SourceInfo(
        id="ea_generation",
        title="Electricity Authority EMI: dispatched generating plant and network supply points",
        publisher="Electricity Authority (Te Mana Hiko), Electricity Market Information (EMI) website",
        homepage="https://www.emi.ea.govt.nz/Wholesale/Datasets/Generation/GenerationFleet/Existing",
        license=LICENCE,
        description="Every grid-dispatched generating unit (DispatchedGenerationPlant.csv: plant, unit, fuel, "
        "technology, operator, nameplate MW, commissioning and decommissioning dates), positioned at its point of "
        "connection from the Network Supply Points table (NZTM2000 coordinates, converted to lon/lat). Only units in "
        "service (validity ending in the future, no decommissioning date) are kept. Positions are grid connection "
        "points, not the stations themselves; five connection points without coordinates are pinned from Wikidata. "
        "Embedded generation that EMI does not dispatch is not in the list.",
        used_for=["Energy resources: hydro, geothermal, wind, solar, battery, gas, coal/gas and diesel stations",
                  "Region energy totals (regions.json energy)"],
    )

    def _cached_nsp(self) -> str | None:
        return latest_nsp(p.name for p in self.raw_dir.glob("*_NetworkSupplyPointsTable.csv")) \
            if self.raw_dir.exists() else None

    def fetch(self, force=False):
        self.download(FLEET_URL, FLEET_FILE, force=force)
        name = self._cached_nsp()
        if not self.offline:
            try:
                p = self.download(NSP_INDEX, "_nsp_index.html", force=True)
                text = p.read_text(encoding="utf-8", errors="replace")
                self.discard("_nsp_index.html")
                listed = latest_nsp(m.group(0) for m in NSP_RE.finditer(text))
                if listed:
                    name = listed
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                print(f"      NSP index not reachable ({e}); using the newest cached table")
        if name is None:
            raise RuntimeError("no Network Supply Points table listed on the EMI index and none cached")
        self.download(f"{NSP_INDEX}/{name}", name, force=force)

    def process(self):
        fleet_path = self.raw_dir / FLEET_FILE
        nsp_name = self._cached_nsp()
        if not fleet_path.exists() or nsp_name is None:
            raise FileNotFoundError(f"{self.id}: fleet or NSP table not downloaded (run fetch {self.id})")
        fleet = read_csv(fleet_path.read_text(encoding="utf-8"))
        need = {"PlantName", "PointOfConnectionCode", "UnitCode", "FuelCode", "NameplateMegawatts",
                "EffectiveEndDate", "DateDecommissioned", "PlantOperator"}
        if not fleet or not need <= fleet[0].keys():
            raise RuntimeError(f"{self.id}: {FLEET_FILE} lacks columns {sorted(need - set(fleet[0] if fleet else []))}")
        nsp = read_csv((self.raw_dir / nsp_name).read_text(encoding="utf-8"))
        if not nsp or not {"POC code", "NZTM easting", "NZTM northing"} <= nsp[0].keys():
            raise RuntimeError(f"{self.id}: {nsp_name} lacks the POC/NZTM columns")
        points = nsp_points(nsp)
        pin_text = PINS.read_text(encoding="utf-8") if PINS.exists() else ""
        pins, plant_pins = read_pins(pin_text), read_plant_pins(pin_text)
        today = date.today().isoformat()
        us = units(fleet, points, pins, today, plant_pins)
        unknown_fuel = sorted({u["fuel_code"] for u in us if u["fuel"] is None})
        if unknown_fuel:
            raise RuntimeError(f"{self.id}: unknown FuelCode(s) {unknown_fuel}: map them in FUELS")
        unpositioned = [{"plant": u["plant"], "poc": u["poc"], "unit": u["unit"], "mw": u["mw"]}
                        for u in us if u["lon"] is None]
        by_fuel = defaultdict(float)
        for u in us:
            by_fuel[u["fuel"]] += u["mw"] or 0
        how = Counter(u["position"] for u in us)
        print(f"    {len(us)} current units of {len(fleet)} rows, {sum(by_fuel.values()):,.1f} MW nameplate; "
              f"positions: {how.get('nsp', 0)} from the NSP table, {how.get('pin', 0)} pinned, "
              f"{len(unpositioned)} none ({', '.join(u['plant'] for u in unpositioned) or '-'})")
        print("    MW by fuel: " + ", ".join(f"{k} {v:,.1f}" for k, v in sorted(by_fuel.items(), key=lambda kv: -kv[1])))
        nsp_date = nsp_name[:8]
        files = [FLEET_FILE, nsp_name]
        return {
            "vintage": f"EMI dispatched generating plant and network supply points ({nsp_date[:4]}-{nsp_date[4:6]}-"
                       f"{nsp_date[6:]})",
            "_files": files,
            "as_of": today,
            "nsp_table": nsp_name,
            "rule": "Current units: EffectiveEndDate after the processing date and no DateDecommissioned. Position: "
                    "a station pin from pipeline/seeds/ea_poc_pins.csv (Wikidata P625) where the plant lies more than "
                    "about 5 km from its connection point; else the NZTM point of the unit's point of connection "
                    "(Network Supply Points table, current row first), converted to lon/lat; else a connection-point "
                    "pin from the same seed; else null.",
            "fuels": FUELS,
            "units": us,
            "unpositioned": unpositioned,
            "pins": {k: {"source": v["source"], "source_url": v["source_url"]} for k, v in pins.items()},
            "plant_pins": {k: {"source": v["source"], "source_url": v["source_url"]} for k, v in plant_pins.items()},
            "summary": {"units": len(us), "mw_by_fuel": {k: round(v, 1) for k, v in sorted(by_fuel.items())},
                        "positions": dict(how)},
        }
