"""GeoNet earthquakes (FDSN event service) and volcanic alert levels. Replaces the US OpenFEMA and NOAA sources.

Two sources, both keyless, from GeoNet (CC BY 4.0):

* ``geonet_quakes``     FDSN event web service, ``format=text``. Two lists:

  - ``events``: magnitude ≥ 4 since 2000-01-01 (the lens and disasters.json use M ≥ 5 since 2000; keeping M ≥ 4 lets
    a builder change the threshold without a refetch).
  - ``m5``: magnitude ≥ 5 since 2000-01-01, filtered **server-side** (``minmagnitude=5``). ``format=text`` prints
    magnitudes rounded to one decimal, so a ``magnitude >= 5`` test on ``events`` would let in 4.95–4.999 events
    (about 110 of them); the service filters on the unrounded preferred magnitude. The quakes lens, tas.json and
    disasters.json count this list.
  - ``large``: magnitude ≥ 6 since 1900-01-01, for the "largest events" table (the GeoNet catalogue reaches back to
    historical events such as 1931 Hawke's Bay; older magnitudes are estimates).

  Both lists use two query boxes (latitude −48 to −34): the main box 165° to 180°E, and a second box −180° to −175°
  (i.e. 180°–185° in 0–360 longitudes) for the Chatham Islands side. The service refuses ``maxlongitude > 180`` and
  does not wrap a box across 180°, hence two boxes. The second box also takes in the southern Kermadec arc north-east
  of East Cape; builders decide what counts (region polygons, 12 nmi).

  The service answers HTTP 413 (it does not truncate) above 10,000 events per query, so the M ≥ 4 list is fetched in
  decade windows (each well under the cap). Windows are half-open on ``endtime`` and events are de-duplicated by
  publicID anyway. The last window has no ``endtime``: it is "as of" the fetch date, recorded in the manifest.

* ``geonet_volcanoes``  ``https://api.geonet.org.nz/volcano/val``: the current volcanic alert level (0–5), the
  aviation colour code, activity and hazards text, and a point for each monitored volcano (12 at the time of writing).
  Titles are kept as GeoNet publishes them (e.g. "Taupo" without a macron); builders may show the official name.

Rows keep: publicID, origin time (UTC, as published), lon/lat (longitudes wrapped into (−180, 180]), depth in km,
magnitude, magnitude type, GeoNet's location description and event type. Blank fields are None, never 0. Magnitude
types differ (ML, MLv, Mw, M …): GeoNet's preferred magnitude is kept as is, not converted. Event types other than
"earthquake" (e.g. "outside of network interest", "other") are kept and counted; builders choose which to use.
"""

from __future__ import annotations

import json
import urllib.parse
from collections import Counter
from datetime import date

from ..core.fetch import read_manifest
from ..core.source import Source, SourceInfo

FDSN = "https://service.geonet.org.nz/fdsnws/event/1/query"
VAL_URL = "https://api.geonet.org.nz/volcano/val"
HOMEPAGE = "https://www.geonet.org.nz/"
LICENCE = "CC BY 4.0 (GeoNet)"
ATTRIB = "GeoNet, Aotearoa New Zealand's geological hazard monitoring system"

MIN_LAT, MAX_LAT = -48.0, -34.0
BOXES = [  # (key, minlongitude, maxlongitude)
    ("nz", 165.0, 180.0),
    ("chathams", -180.0, -175.0),  # 180°–185° in 0–360 longitudes
]
MIN_MAG, START = 4.0, "2000-01-01"
M5_MIN_MAG = 5.0  # server-side threshold of the counted list (same START)
LARGE_MIN_MAG, LARGE_START = 6.0, "1900-01-01"
WINDOWS = [("2000-01-01", "2010-01-01"), ("2010-01-01", "2020-01-01"), ("2020-01-01", None)]
CAP = 10000  # events per FDSN query; the service answers 413 above this

COLUMNS = ["id", "time", "lon", "lat", "depth_km", "magnitude", "mag_type", "type", "name"]
BANDS = [("4–4.9", 4.0, 5.0), ("5–5.9", 5.0, 6.0), ("6–6.9", 6.0, 7.0), ("7+", 7.0, None)]
SENTINELS = {"", "null", "NULL", "None", "-", "--"}


# --- pure helpers (unit-tested) --------------------------------------------------------


def query_url(minmag: float, start: str, end: str | None, minlon: float, maxlon: float) -> str:
    params = {"minmagnitude": f"{minmag:g}", "starttime": start}
    if end:
        params["endtime"] = end
    params.update({"minlatitude": f"{MIN_LAT:g}", "maxlatitude": f"{MAX_LAT:g}",
                   "minlongitude": f"{minlon:g}", "maxlongitude": f"{maxlon:g}", "format": "text"})
    return FDSN + "?" + urllib.parse.urlencode(params)


def clean(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    return None if v in SENTINELS else v


def _float(v: str | None, nd: int) -> float | None:
    v = clean(v)
    return None if v is None else round(float(v), nd)


def norm_lon(lon: float) -> float:
    while lon > 180:
        lon -= 360
    while lon <= -180:
        lon += 360
    return lon


def parse_text(text: str) -> list[list]:
    """FDSN ``format=text`` (pipe-separated, header line starting with '#') → rows in COLUMNS order."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []
    head = [h.strip().lower() for h in lines[0].lstrip("#").split("|")]
    need = ["eventid", "time", "latitude", "longitude", "depth/km", "magtype", "magnitude", "eventlocationname",
            "eventtype"]
    missing = [n for n in need if n not in head]
    if missing:
        raise ValueError(f"FDSN text header lacks {missing}: {lines[0][:120]!r}")
    ix = {n: head.index(n) for n in need}
    rows = []
    for ln in lines[1:]:
        f = ln.split("|")
        if len(f) != len(head):
            raise ValueError(f"FDSN text row has {len(f)} fields, header {len(head)}: {ln[:120]!r}")
        eid = clean(f[ix["eventid"]])
        lat, lon = _float(f[ix["latitude"]], 4), _float(f[ix["longitude"]], 4)
        if eid is None:
            continue
        rows.append([
            eid,
            clean(f[ix["time"]]),
            None if lon is None else round(norm_lon(lon), 4),
            lat,
            _float(f[ix["depth/km"]], 1),
            _float(f[ix["magnitude"]], 2),
            clean(f[ix["magtype"]]),
            clean(f[ix["eventtype"]]),
            clean(f[ix["eventlocationname"]]),
        ])
    return rows


def merge(lists: list[list[list]]) -> list[list]:
    """Concatenate row lists, de-duplicated by publicID (first wins), sorted by time then id."""
    seen, out = set(), []
    for rows in lists:
        for r in rows:
            if r[0] in seen:
                continue
            seen.add(r[0])
            out.append(r)
    out.sort(key=lambda r: (r[1] or "", r[0]))
    return out


def band(mag: float | None) -> str | None:
    if mag is None:
        return None
    m = round(mag, 1)
    for name, lo, hi in BANDS:
        if m >= lo and (hi is None or m < hi):
            return name
    return None


def summary(rows: list[list], top: int = 15) -> dict:
    mi, ti = COLUMNS.index("magnitude"), COLUMNS.index("type")
    by_band = Counter(band(r[mi]) for r in rows)
    quakes = [r for r in rows if r[ti] == "earthquake"]
    by_band_eq = Counter(band(r[mi]) for r in quakes)
    years = Counter((r[1] or "")[:4] for r in rows)
    largest = sorted(rows, key=lambda r: (-(r[mi] or 0), r[1] or ""))[:top]
    return {
        "events": len(rows),
        "by_band": {name: by_band.get(name, 0) for name, _, _ in BANDS},
        "by_band_earthquake": {name: by_band_eq.get(name, 0) for name, _, _ in BANDS},
        "by_type": dict(sorted(Counter(r[ti] for r in rows).items(), key=lambda kv: -kv[1])),
        "by_year": {y: years[y] for y in sorted(years) if y},
        "largest": [dict(zip(COLUMNS, r)) for r in largest],
    }


def parse_val(doc: dict) -> list[dict]:
    """GeoJSON from /volcano/val → [{id, title, level, acc, activity, hazards, lon, lat}], sorted by id."""
    out = []
    for f in doc.get("features") or []:
        p = f.get("properties") or {}
        coords = (f.get("geometry") or {}).get("coordinates") or [None, None]
        vid = p.get("volcanoID")
        if not vid:
            continue
        lvl = p.get("level")
        out.append({
            "id": vid,
            "title": clean(p.get("volcanoTitle")),
            "level": None if lvl is None or lvl == "" else int(lvl),
            "acc": clean(p.get("acc")),
            "activity": clean(p.get("activity")),
            "hazards": clean(p.get("hazards")),
            "lon": None if coords[0] is None else round(norm_lon(float(coords[0])), 5),
            "lat": None if coords[1] is None else round(float(coords[1]), 5),
        })
    out.sort(key=lambda v: v["id"])
    return out


def _retrieved(source_id: str, files: list[str]) -> str:
    m = read_manifest(source_id)
    dates = sorted(str(m.get(rel, {}).get("retrieved") or "")[:10] for rel in files)
    return dates[-1] if dates and dates[-1] else date.today().isoformat()


# --- sources ---------------------------------------------------------------------------


class GeonetQuakes(Source):
    info = SourceInfo(
        id="geonet_quakes",
        title=f"GeoNet earthquakes: magnitude {MIN_MAG:g}+ since {START[:4]}, {LARGE_MIN_MAG:g}+ since {LARGE_START[:4]}",
        publisher=ATTRIB,
        homepage="https://www.geonet.org.nz/data/tools/FDSN",
        license=LICENCE,
        description="Earthquake origins from GeoNet's FDSN event web service: time, epicentre, depth, preferred "
        f"magnitude and type, for magnitude {MIN_MAG:g} or more since {START} (and {M5_MIN_MAG:g} or more, filtered "
        f"by the service on the unrounded magnitude) and magnitude {LARGE_MIN_MAG:g} or more "
        f"since {LARGE_START}, in a box from {MIN_LAT:g}° to {MAX_LAT:g}° latitude and 165°E to 175°W (two queries, "
        "either side of 180°, so the Chatham Islands are covered). Epicentres, not damage or shaking.",
        used_for=["Quakes lens and the TA table's quakes column", "Disasters: earthquakes by year, largest events, "
                  "per-region counts"],
    )

    def _plan(self) -> list[tuple[str, str]]:
        """[(rel_path, url)] for every query."""
        out = []
        for key, lo, hi in BOXES:
            for s, e in WINDOWS:
                tag = f"{s[:4]}-{e[:4] if e else 'now'}"
                out.append((f"m{MIN_MAG:g}_{key}_{tag}.txt", query_url(MIN_MAG, s, e, lo, hi)))
            out.append((f"m{M5_MIN_MAG:g}_{key}_{START[:4]}-now.txt", query_url(M5_MIN_MAG, START, None, lo, hi)))
            out.append((f"m{LARGE_MIN_MAG:g}_{key}_{LARGE_START[:4]}-now.txt",
                        query_url(LARGE_MIN_MAG, LARGE_START, None, lo, hi)))
        return out

    def fetch(self, force=False):
        for rel, url in self._plan():
            self.download(url, rel, force=force)

    def process(self):
        main, m5, large, files = [], [], [], []
        for rel, _ in self._plan():
            p = self.raw_dir / rel
            if not p.exists():
                raise FileNotFoundError(f"{self.id}: {rel} not downloaded (run fetch {self.id})")
            rows = parse_text(p.read_text(encoding="utf-8"))
            if len(rows) >= CAP:
                raise RuntimeError(f"{self.id}: {rel} has {len(rows)} events, at the service cap: split the window")
            if rel.startswith(f"m{LARGE_MIN_MAG:g}_"):
                large.append(rows)
            elif rel.startswith(f"m{M5_MIN_MAG:g}_"):
                m5.append(rows)
            else:
                main.append(rows)
            files.append(rel)
            print(f"    {rel}: {len(rows)} events")
        events, five, big = merge(main), merge(m5), merge(large)
        missing = {r[0] for r in five} - {r[0] for r in events}
        if missing:
            raise RuntimeError(f"{self.id}: {len(missing)} server-side M ≥ {M5_MIN_MAG:g} events are not in the "
                               f"M ≥ {MIN_MAG:g} list (e.g. {sorted(missing)[:3]}): refetch")
        mi = COLUMNS.index("magnitude")
        print(f"    m5: {len(five)} events (server-side minmagnitude={M5_MIN_MAG:g}); "
              f"{sum(1 for r in events if (r[mi] or 0) >= M5_MIN_MAG) - len(five)} rows printed as ≥ 5.0 are below it")
        asof = _retrieved(self.id, files)
        s_events, s_large = summary(events), summary(big)
        for name, s in (("events", s_events), ("large", s_large)):
            print(f"    {name}: {s['events']} events, bands {s['by_band']}, types {s['by_type']}")
        return {
            "vintage": f"GeoNet FDSN events as of {asof}",
            "_files": files,
            "as_of": asof,
            "columns": COLUMNS,
            "boxes": [{"key": k, "min_lat": MIN_LAT, "max_lat": MAX_LAT, "min_lon": lo, "max_lon": hi}
                      for k, lo, hi in BOXES],
            "rule": f"GeoNet FDSN events with preferred magnitude ≥ {MIN_MAG:g} since {START} (UTC), epicentre in "
                    f"{MIN_LAT:g}°–{MAX_LAT:g}° latitude and 165°E–175°W longitude; all event types kept. The m5 and "
                    "large lists are filtered by the service on the unrounded preferred magnitude (the text format "
                    "prints magnitudes to one decimal)",
            "events": {"min_magnitude": MIN_MAG, "start": START, "rows": events},
            "m5": {"min_magnitude": M5_MIN_MAG, "start": START, "rows": five},
            "large": {"min_magnitude": LARGE_MIN_MAG, "start": LARGE_START, "rows": big},
            "summary": {"events": {k: v for k, v in s_events.items() if k != "largest"},
                        "large": s_large},
        }


class GeonetVolcanoes(Source):
    info = SourceInfo(
        id="geonet_volcanoes",
        title="GeoNet volcanic alert levels",
        publisher=ATTRIB,
        homepage="https://www.geonet.org.nz/volcano",
        license=LICENCE,
        description="The current volcanic alert level (0 no unrest to 5 major eruption) of each volcano GeoNet "
        "monitors, with the aviation colour code, activity and hazards text, and a point for the volcano.",
        used_for=["Disasters: volcanoes and their alert levels", "Volcano sites on the map"],
    )

    REL = "volcano_val.json"

    def fetch(self, force=False):
        self.download(VAL_URL, self.REL, force=force)

    def process(self):
        p = self.raw_dir / self.REL
        if not p.exists():
            raise FileNotFoundError(f"{self.id}: {self.REL} not downloaded (run fetch {self.id})")
        vols = parse_val(json.loads(p.read_text(encoding="utf-8")))
        if not vols:
            raise RuntimeError(f"{self.id}: no volcanoes in {self.REL}")
        asof = _retrieved(self.id, [self.REL])
        print(f"    {len(vols)} volcanoes; levels " + ", ".join(f"{v['title']} {v['level']}" for v in vols))
        return {
            "vintage": f"GeoNet volcanic alert levels as of {asof}",
            "_files": [self.REL],
            "as_of": asof,
            "levels": "0 no volcanic unrest, 1 minor unrest, 2 moderate to heightened unrest, 3 minor eruption, "
                      "4 moderate eruption, 5 major eruption (GeoNet Volcanic Alert Level system)",
            "volcanoes": vols,
        }
