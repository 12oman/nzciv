"""LINZ NZ Lake Polygons (Topo50): lakes of at least 1 km², with official macronised names.

LINZ's keyless ArcGIS Online copy of the Topo50 lake layer (61,280 polygons). Only lakes of at least
1 km² (Shape__Area in NZTM m²; 156 lakes) are fetched, generalised by the server to about 50 m. Names
are kept exactly as published ("Lake Taupō / Taupōmoana", "Lake Wānaka"), with the ASCII form beside
them for matching. Topo50 records elevation 0 both for sea-level lagoons and where no elevation was
captured (Lake Rotorua, at about 280 m, reads 0), so 0 is mapped to null.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from ..core.source import Source, SourceInfo
from . import _linz_arcgis as ag
from .linz_coastline import frame_of

LAYER = "https://services.arcgis.com/xdsHIIxuCWByZiCB/arcgis/rest/services/NZ_Lake_Polygons_Topo_1_50k/FeatureServer/0"
MIN_AREA_M2 = 1_000_000  # 1 km²
OFFSET_DEG = 0.0005
PREFIX = f"lakes_gt{MIN_AREA_M2}_off{OFFSET_DEG}"
FIELDS = "OBJECTID,t50_fid,name,name_ascii,macronated,grp_name,elevation,lake_use,Shape__Area"


def _text(v) -> str | None:
    v = (v if isinstance(v, str) else "" if v is None else str(v)).strip()
    return None if v in ("", "NULL", "..", "-999", "-997") else v


def lakes_from_features(features: list[dict]) -> list[dict]:
    """Lake records inside the map frame, largest first."""
    out = []
    for f in features:
        p = f.get("properties") or {}
        rings = [r for r in ag.polygon_rings(f.get("geometry")) if len(r) >= 4]
        bbox = ag.rings_bbox(rings)
        if bbox is None or frame_of(bbox) is None:
            continue
        elev = p.get("elevation")
        out.append({
            "id": p.get("t50_fid"),
            "name": _text(p.get("name")),
            "name_ascii": _text(p.get("name_ascii")),
            "group": _text(p.get("grp_name")),
            "use": _text(p.get("lake_use")),  # hydro-electric | reservoir | null
            "elevation_m": elev if isinstance(elev, (int, float)) and elev not in (0, -999, -997) else None,
            "area_km2": round(p["Shape__Area"] / 1e6, 3),
            "bbox": bbox,
            "rings": rings,
        })
    out.sort(key=lambda r: -r["area_km2"])
    return out


class LinzLakes(Source):
    info = SourceInfo(
        id="linz_lakes",
        title="NZ Lake Polygons (Topo, 1:50k)",
        publisher="Toitū Te Whenua Land Information New Zealand (LINZ)",
        homepage=LAYER,
        license="CC BY 4.0 (Toitū Te Whenua LINZ)",
        description="Every lake of at least 1 km² from the Topo50 lake layer, with its official name as published "
        "(macrons and dual names), simplified by the server to about 50 m.",
        used_for=["Lakes on the map", "Lake names"],
    )

    def fetch(self, force=False):
        self.download(f"{LAYER}?f=json", "layer.json", force=force)
        ag.fetch_paged(self, LAYER, f"Shape__Area>{MIN_AREA_M2}",
                       {"outFields": FIELDS, "outSR": 4326, "geometryPrecision": 5, "maxAllowableOffset": OFFSET_DEG},
                       PREFIX, force=force)

    def process(self):
        feats, files = ag.read_features(self.raw_dir, PREFIX)
        lakes = lakes_from_features(feats)
        if len(lakes) < 100 or lakes[0]["area_km2"] < 500:
            raise RuntimeError(f"{self.id}: unexpected contents ({len(lakes)} lakes)")
        layer = json.loads((self.raw_dir / "layer.json").read_text())
        edited = (layer.get("editingInfo") or {}).get("dataLastEditDate")
        updated = datetime.fromtimestamp(edited / 1000, timezone.utc).date().isoformat() if edited else None
        print(f"    {len(lakes)} lakes ≥ 1 km² ({sum(1 for x in lakes if x['name'])} named, "
              f"{len(feats) - len(lakes)} outside the frame dropped)")
        return {
            "vintage": f"LINZ Topo50 lake polygons (data last edited {updated})" if updated else "LINZ Topo50 lake polygons",
            "last_updated_at_source": updated,
            "min_area_km2": MIN_AREA_M2 / 1e6,
            "simplify_deg": OFFSET_DEG,
            "lakes": lakes,
            "_files": ["layer.json", *files],
        }
