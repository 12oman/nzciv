"""DOC Public Conservation Land (NaPALIS): the national parks.

The Department of Conservation's keyless ArcGIS Online layer of public conservation land (NaPALIS protected areas,
CC BY 4.0). Only ``Type = 'NATIONAL_PARK'`` rows are fetched (14 rows), generalised by the server to about 0.005°
(≈ 400-550 m). A national park is a row constituted under section 4 of the National Parks Act 1980
(``Section = 'S4_NATIONAL_PARK'``): 13 named parks. The other row, a 2 ha parcel of "Land held for National Park
Purposes" (s 9(2)), is not a park and is left out; the rule is kept in the interim.

``Recorded_Area`` is in hectares and is the area DOC records for the unit; it is blank for Fiordland, so that park's
area is computed from its polygon by the builder (and shown with ≈). ``Shape__Area`` is a Web Mercator figure
(inflated by about 1/cos² of the latitude) and is not used. Te Urewera is not a national park (Te Urewera Act 2014)
and is not in this layer as one.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from ..core.source import Source, SourceInfo
from . import _linz_arcgis as ag

LAYER = ("https://services1.arcgis.com/3JjYDyG3oajxU6HO/arcgis/rest/services/"
         "DOC_Public_Conservation_Land_FHV/FeatureServer/0")
WHERE = "Type='NATIONAL_PARK'"
FIELDS = "OBJECTID,NaPALIS_ID,Name,Type,Legislation,Section,Start_Date,Recorded_Area"
OFFSET_DEG = 0.005
PREFIX = f"national_parks_off{OFFSET_DEG}"
PARK_SECTION = "S4_NATIONAL_PARK"
SENTINELS = {"", "NULL", "Null", "null", "-999", "-997", "..", "C", "S", "Suppress"}


def clean(v):
    """Strings stripped; publisher sentinels and blanks → None (numbers -999/-997 too)."""
    if v is None:
        return None
    if isinstance(v, str):
        v = v.strip()
        return None if v in SENTINELS else v
    if isinstance(v, (int, float)) and v in (-999, -997):
        return None
    return v


def epoch_ms_year(ms) -> int | None:
    """Calendar year (NZ, UTC+12) of an Esri epoch-milliseconds date; dates before 1970 are negative."""
    ms = clean(ms)
    if not isinstance(ms, (int, float)):
        return None
    return (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=ms, hours=12)).year


def short_name(name: str) -> str:
    """Map label: 'Aoraki/Mount Cook National Park' → 'Aoraki / Mount Cook'; 'Te Papa-Kura-o-Taranaki (formerly
    Egmont National Park)' → 'Te Papa-Kura-o-Taranaki'; 'Westland National Park/Tai Poutini National Park' →
    'Westland Tai Poutini'."""
    s = name.split(" (formerly")[0].strip()
    parts = [p.strip().removesuffix("National Park").strip() for p in s.split("/")]
    if len(parts) == 2 and name.count("National Park") >= 2:
        return f"{parts[0]} {parts[1]}"
    return " / ".join(p for p in parts if p)


def parks_from_features(features: list[dict]) -> tuple[list[dict], list[dict]]:
    """(parks, left out) from GeoJSON features. A park is a row with Section S4_NATIONAL_PARK and a name."""
    parks, dropped = [], []
    for f in features:
        p = f.get("properties") or {}
        name, section = clean(p.get("Name")), clean(p.get("Section"))
        if section != PARK_SECTION or not name:
            dropped.append({"napalis_id": clean(p.get("NaPALIS_ID")), "name": name, "section": section,
                            "recorded_area_ha": clean(p.get("Recorded_Area"))})
            continue
        ha = clean(p.get("Recorded_Area"))
        ha = float(ha) if isinstance(ha, (int, float)) and ha > 0 else None
        parks.append({
            "napalis_id": int(p["NaPALIS_ID"]),
            "name": name,
            "short": short_name(name),
            "legislation": clean(p.get("Legislation")),
            "section": section,
            "established": epoch_ms_year(p.get("Start_Date")),
            "recorded_area_ha": ha,
            "area_km2": round(ha / 100, 1) if ha else None,
            "rings": [r for r in ag.polygon_rings(f.get("geometry"), 4) if len(r) >= 4],
        })
    parks.sort(key=lambda r: r["napalis_id"])
    return parks, dropped


class DocConservationLand(Source):
    info = SourceInfo(
        id="doc_conservation_land",
        title="Public Conservation Land: national parks (NaPALIS)",
        publisher="Department of Conservation Te Papa Atawhai (DOC), ArcGIS Online",
        homepage="https://doc-deptconservation.opendata.arcgis.com/",
        license="CC BY 4.0 (Department of Conservation). Polygons generalised by the server.",
        description="DOC's register of public conservation land (NaPALIS), national parks only: the 13 parks "
        "constituted under section 4 of the National Parks Act 1980, with the area DOC records for each (in hectares; "
        "blank for Fiordland, whose area is then computed from the outline). The outlines are generalised to about "
        "half a kilometre.",
        used_for=["Wonders: the 13 national parks, their area, position and the hexes they cover"],
    )

    def fetch(self, force=False):
        self.download(f"{LAYER}?f=json", f"{PREFIX}/layer.json", force=force)
        ag.fetch_paged(self, LAYER, WHERE, {"outFields": FIELDS, "outSR": "4326", "geometryPrecision": "4",
                                            "maxAllowableOffset": f"{OFFSET_DEG:g}"}, PREFIX, force=force)

    def _edited(self) -> str | None:
        p = self.raw_dir / PREFIX / "layer.json"
        if not p.exists():
            return None
        ms = (json.loads(p.read_text()).get("editingInfo") or {}).get("dataLastEditDate")
        return datetime.fromtimestamp(ms / 1000, timezone.utc).date().isoformat() if ms else None

    def process(self):
        feats, files = ag.read_features(self.raw_dir, PREFIX)
        parks, dropped = parks_from_features(feats)
        if len(parks) != 13:
            raise RuntimeError(f"expected 13 national parks, got {len(parks)}: {[p['name'] for p in parks]}")
        edited = self._edited()
        print(f"    {len(parks)} national parks ({sum(1 for p in parks if p['area_km2'] is None)} without a recorded "
              f"area); left out: {[d['name'] for d in dropped]}")
        return {
            "vintage": f"DOC Public Conservation Land (NaPALIS), national parks, edited {edited or 'n/a'}",
            "_files": files + [f"{PREFIX}/layer.json"],
            "edited": edited,
            "rule": f"Type = NATIONAL_PARK and Section = {PARK_SECTION} (parks constituted under s 4 of the National "
                    "Parks Act 1980); other NATIONAL_PARK rows (land held for national park purposes) are left out",
            "area_unit": "Recorded_Area is hectares; area_km2 = Recorded_Area / 100 (null where DOC records none)",
            "generalised_deg": OFFSET_DEG,
            "parks": parks,
            "left_out": dropped,
        }
