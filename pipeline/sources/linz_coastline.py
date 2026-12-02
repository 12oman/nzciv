"""LINZ NZ Coastline (Mean High Water Springs polygons): the land mask.

LINZ's own keyless ArcGIS Online copy of the NZ Coastline MHWS polygon layer (first published May 2026,
12,499 polygons; fields id and Shape__Area, the area in NZTM square metres). Every polygon of at least
0.1 km² is fetched, generalised by the server (maxAllowableOffset 0.001°, about 80-110 m, far below the
0.5 km test spacing) and kept when its bounding-box centre lies in the map's frame: the North, South and
Stewart islands with their offshore islands (Three Kings to Solander) or the Chatham Islands. The
Kermadecs and the sub-Antarctic islands (Snares, Bounty, Antipodes, Auckland, Campbell) are in the
layer but outside the frame, so they are dropped and counted.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from ..core.source import Source, SourceInfo
from . import _linz_arcgis as ag

LAYER = "https://services.arcgis.com/xdsHIIxuCWByZiCB/arcgis/rest/services/LINZ_NZ_Coastline/FeatureServer/0"
MIN_AREA_M2 = 100_000  # 0.1 km² (Shape__Area is in NZTM m²)
OFFSET_DEG = 0.001
PREFIX = f"mhws_gt{MIN_AREA_M2}_off{OFFSET_DEG}"

# (name, lon0, lat0, lon1, lat1): a polygon is kept when its bbox centre falls in one of these windows.
FRAMES = [
    ("main", 165.5, -47.5, 179.0, -34.0),     # Three Kings (-34.15) to Stewart Island/Solander; not Snares (-48.0)
    ("chathams", -177.2, -44.7, -175.4, -43.4),
]


def frame_of(bbox: list[float]) -> str | None:
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    for name, x0, y0, x1, y1 in FRAMES:
        if x0 <= cx <= x1 and y0 <= cy <= y1:
            return name
    return None


def polygons_from_features(features: list[dict]) -> tuple[list[dict], int]:
    """(kept polygon records, number dropped as outside the frame). Largest first."""
    kept, dropped = [], 0
    for f in features:
        p = f.get("properties") or {}
        rings = ag.polygon_rings(f.get("geometry"))
        rings = [r for r in rings if len(r) >= 4]
        bbox = ag.rings_bbox(rings)
        if bbox is None:
            dropped += 1
            continue
        frame = frame_of(bbox)
        if frame is None:
            dropped += 1
            continue
        kept.append({
            "id": p.get("id"),
            "area_km2": round(p["Shape__Area"] / 1e6, 3) if p.get("Shape__Area") is not None else None,
            "frame": frame,
            "bbox": bbox,
            "rings": rings,
        })
    kept.sort(key=lambda r: -(r["area_km2"] or 0))
    return kept, dropped


class LinzCoastline(Source):
    info = SourceInfo(
        id="linz_coastline",
        title="NZ Coastline - Mean High Water Springs polygons",
        publisher="Toitū Te Whenua Land Information New Zealand (LINZ)",
        homepage=LAYER,
        license="CC BY 4.0 (Toitū Te Whenua LINZ)",
        description="The land mask: every coastline polygon of at least 0.1 km² inside the map frame (mainland, "
        "Stewart Island/Rakiura, the offshore islands and the Chatham Islands), simplified by the server to about "
        "100 m. The Kermadec and sub-Antarctic islands are outside the frame and left out.",
        used_for=["Land and sea on the map (land mask)"],
    )

    def fetch(self, force=False):
        self.download(f"{LAYER}?f=json", "layer.json", force=force)
        ag.fetch_paged(self, LAYER, f"Shape__Area>{MIN_AREA_M2}",
                       {"outFields": "OBJECTID,id,Shape__Area", "outSR": 4326, "geometryPrecision": 5,
                        "maxAllowableOffset": OFFSET_DEG},
                       PREFIX, force=force)

    def process(self):
        feats, files = ag.read_features(self.raw_dir, PREFIX)
        polys, dropped = polygons_from_features(feats)
        layer = json.loads((self.raw_dir / "layer.json").read_text())
        edited = (layer.get("editingInfo") or {}).get("dataLastEditDate")
        updated = datetime.fromtimestamp(edited / 1000, timezone.utc).date().isoformat() if edited else None
        frames = {name: sum(1 for p in polys if p["frame"] == name) for name, *_ in FRAMES}
        if frames["main"] < 100 or frames["chathams"] < 1 or polys[0]["area_km2"] < 100_000:
            raise RuntimeError(f"{self.id}: unexpected contents ({frames}, largest {polys[0]['area_km2'] if polys else None})")
        print(f"    {len(polys)} polygons kept {frames}, {dropped} outside the frame dropped")
        return {
            "vintage": f"LINZ NZ Coastline MHWS polygons (data last edited {updated})" if updated else
            "LINZ NZ Coastline MHWS polygons",
            "last_updated_at_source": updated,
            "min_area_km2": MIN_AREA_M2 / 1e6,
            "simplify_deg": OFFSET_DEG,
            "frames": {name: [x0, y0, x1, y1] for name, x0, y0, x1, y1 in FRAMES},
            "dropped_outside_frame": dropped,
            "polygons": polys,
            "_files": ["layer.json", *files],
        }
