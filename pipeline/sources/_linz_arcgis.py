"""Paged GeoJSON downloads from a keyless ArcGIS Online FeatureServer layer (LINZ's own AGOL mirrors).

One query is fetched as:

* ``<prefix>/count.json``          the ``returnCountOnly`` answer for the same ``where``
* ``<prefix>/page_000.geojson`` …  one cached file per page (``resultOffset``/``resultRecordCount``,
                                   ordered by OBJECTID so the pages are stable)

Paging stops when a page no longer reports ``exceededTransferLimit``; the number of features across
the pages must equal the count, or the pages are discarded and the fetch fails. Every file goes
through ``Source.download`` so it is recorded in the source's manifest.
"""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path

from ..core.source import Source

PAGE = 2000  # the layers' maxRecordCount


def query_url(layer_url: str, params: dict) -> str:
    return f"{layer_url}/query?{urllib.parse.urlencode(params, safe=',')}"


def exceeded(page: dict) -> bool:
    """ArcGIS puts the flag at the top level (f=json) or under "properties" (f=geojson)."""
    return bool(page.get("exceededTransferLimit") or (page.get("properties") or {}).get("exceededTransferLimit"))


def fetch_paged(src: Source, layer_url: str, where: str, params: dict, prefix: str, *, force: bool = False) -> int:
    """Download every page of `where` on `layer_url` into data/raw/<src.id>/<prefix>/. Returns the feature count."""
    count_rel = f"{prefix}/count.json"
    path = src.download(query_url(layer_url, {"where": where, "returnCountOnly": "true", "f": "json"}), count_rel,
                        force=force)
    expected = json.loads(path.read_text())["count"]
    total, n = 0, 0
    while True:
        rel = f"{prefix}/page_{n:03d}.geojson"
        q = {"where": where, **params, "orderByFields": "OBJECTID", "resultOffset": total,
             "resultRecordCount": PAGE, "f": "geojson"}
        page = json.loads(src.download(query_url(layer_url, q), rel, force=force).read_text(encoding="utf-8"))
        if "features" not in page:
            src.discard(rel)
            raise RuntimeError(f"{src.id}: {rel} is not a feature page ({str(page)[:200]})")
        got = len(page["features"])
        total += got
        n += 1
        if not exceeded(page) or got == 0:
            break
    if total != expected:
        for i in range(n):
            src.discard(f"{prefix}/page_{i:03d}.geojson")
        src.discard(count_rel)
        raise RuntimeError(f"{src.id}: paged {total} features but returnCountOnly said {expected}")
    print(f"    {total} features in {n} page(s)")
    return total


def page_files(raw_dir: Path, prefix: str) -> list[str]:
    """The cached page files of one query, in order (relative to raw_dir)."""
    files = sorted((raw_dir / prefix).glob("page_*.geojson"))
    if not files:
        raise FileNotFoundError(f"{raw_dir / prefix}: no pages downloaded yet (run fetch)")
    return [str(p.relative_to(raw_dir)) for p in files]


def read_features(raw_dir: Path, prefix: str) -> tuple[list[dict], list[str]]:
    """(all features across the cached pages, the page files used); checks the total against count.json."""
    rels = page_files(raw_dir, prefix)
    feats: list[dict] = []
    for rel in rels:
        with open(raw_dir / rel, encoding="utf-8") as f:
            feats.extend(json.load(f)["features"])
    expected = json.loads((raw_dir / prefix / "count.json").read_text())["count"]
    if len(feats) != expected:
        raise RuntimeError(f"{raw_dir / prefix}: {len(feats)} cached features, expected {expected} (re-fetch with --force)")
    return feats, rels + [f"{prefix}/count.json"]


def wrap_lon(lon: float) -> float:
    """Longitude into (-180, 180]."""
    lon = (lon + 180.0) % 360.0 - 180.0
    return 180.0 if lon == -180.0 else lon


def polygon_rings(geom: dict | None, ndigits: int = 5) -> list[list[list[float]]]:
    """Every ring of a (Multi)Polygon (outer rings and holes, even-odd), as [[lon, lat], ...] with wrapped longitudes."""
    if not geom:
        return []
    t, c = geom.get("type"), geom.get("coordinates")
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    return [[[round(wrap_lon(x), ndigits), round(y, ndigits)] for x, y, *_ in ring] for poly in polys for ring in poly]


def rings_bbox(rings: list[list[list[float]]]) -> list[float] | None:
    pts = [p for r in rings for p in r]
    if not pts:
        return None
    return [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]
