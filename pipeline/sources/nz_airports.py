"""New Zealand airports: OurAirports (positions, scheduled service) and Stats NZ international arrivals by airport.

* `ourairports` — the OurAirports `airports.csv` (public domain), New Zealand rows (`iso_country == NZ`) except
  heliports, seaplane bases and closed airfields. Each keeps its ICAO/IATA codes, type, name, municipality, position
  and the `scheduled_service` flag. Names are OurAirports' with macrons added where the LINZ Gazetteer has them
  (MACRONS below). RNZAF bases (Ōhakea NZOH, Whenuapai NZWP, Woodbourne NZWB) are in the list too.
* `statsnz_intl_travel` — the Stats NZ "International travel" monthly release workbook, Table 8 (key characteristics
  of short-term travellers): overseas visitor arrivals and New Zealand-resident traveller arrivals by the New Zealand
  airport where they cleared Customs (the top 4 airports: Auckland, Christchurch, Queenstown, Wellington), for the
  month and the year ended that month, three years each. The newest release is discovered by trying the predicted
  file URL for recent months.

Domestic passengers by airport have no keyless official source (airport companies publish them in annual reports).
An optional seed `pipeline/seeds/airport_pax.csv` (columns `iata,year,domestic_passengers,basis,source_url,retrieved,
transcriber`) adds them; without it they are None.
"""

from __future__ import annotations

import csv
import datetime as dt
import re

from ..core import fetch
from ..core.paths import ROOT
from ..core.source import Source, SourceInfo
from ._resource_util import download_checked, xlsx_rows

OURAIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
KEEP_TYPES = {"large_airport", "medium_airport", "small_airport"}
# OurAirports spelling → official name with macrons (LINZ Gazetteer). Whole words only.
MACRONS = {"Taupo": "Taupō", "Wanganui": "Whanganui", "Whangarei": "Whangārei", "Otaki": "Ōtaki",
           "Wanaka": "Wānaka", "Ohakea": "Ōhakea", "Whakatane": "Whakatāne", "Oamaru": "Ōamaru",
           "Te Kuiti": "Te Kūiti", "Kaikoura": "Kaikōura"}
SEED = ROOT / "pipeline" / "seeds" / "airport_pax.csv"
# Hand-checked corrections to OurAirports' scheduled_service flag: ident → (scheduled, reason with source). Checked
# 2026-12-02 against the operators' own sites.
SCHEDULED_FIX = {
    "NZOT": (False, "Ōtaki Airport is a small private airfield; no airline lists it (OurAirports flag is 'yes')."),
    "NZPP": (True, "Kāpiti Coast (Paraparaumu): Sounds Air schedules Blenheim–Paraparaumu and Nelson–Paraparaumu "
                   "(https://www.soundsair.com/) and Air Chathams lists Kapiti Coast (https://www.airchathams.co.nz/), "
                   "retrieved 2026-12-02 (OurAirports flag is 'no')."),
}

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
TRAVEL_FILE = ("https://www.stats.govt.nz/assets/Uploads/International-travel/International-travel-{M}-{Y}/"
               "Download-data/international-travel-{m}-{Y}.xlsx")
TRAVEL_PAGE = "https://www.stats.govt.nz/information-releases/international-travel-{m}-{Y}/"
LOOKBACK_MONTHS = 6
SECTIONS = {"Overseas visitor arrivals": "visitors", "New Zealand-resident traveller arrivals": "residents"}
# Stats NZ airport label → IATA code.
TRAVEL_AIRPORTS = {"Auckland airport": "AKL", "Christchurch airport": "CHC", "Queenstown airport": "ZQN",
                   "Wellington airport": "WLG", "Dunedin airport": "DUD", "Hamilton airport": "HLZ",
                   "Rotorua airport": "ROT"}


# ------------------------------------------------------------------ OurAirports


def clean(v):
    if v is None:
        return None
    s = str(v).strip()
    return None if s in ("", "-999", "-997", "NULL", "..") else s


def macronise(s: str | None) -> str | None:
    if not s:
        return s
    for plain, official in MACRONS.items():
        s = re.sub(rf"\b{re.escape(plain)}\b", official, s)
    return s


def airport_records(rows) -> list[dict]:
    """OurAirports CSV rows → NZ airports (no heliports, seaplane bases or closed fields), sorted by ident."""
    out = []
    for r in rows:
        if r.get("iso_country") != "NZ" or r.get("type") not in KEEP_TYPES:
            continue
        try:
            lat, lon = float(r["latitude_deg"]), float(r["longitude_deg"])
        except (KeyError, TypeError, ValueError):
            continue
        ident = clean(r.get("ident"))
        icao = clean(r.get("icao_code")) or (ident if ident and re.fullmatch(r"NZ[A-Z]{2}", ident) else None)
        out.append({
            "ident": ident, "icao": icao, "iata": clean(r.get("iata_code")), "type": r.get("type"),
            "name": macronise(clean(r.get("name"))), "municipality": macronise(clean(r.get("municipality"))),
            "lon": round(lon, 5), "lat": round(lat, 5),
            "scheduled": SCHEDULED_FIX[ident][0] if ident in SCHEDULED_FIX else r.get("scheduled_service") == "yes",
            "scheduled_fix": SCHEDULED_FIX[ident][1] if ident in SCHEDULED_FIX else None,
        })
    out.sort(key=lambda a: a["ident"] or "")
    return out


def read_pax_seed(rows) -> dict[str, dict]:
    """airport_pax.csv rows → {IATA: {domestic, year, basis, source_url}}; blank → None (never 0)."""
    out = {}
    for r in rows:
        code = clean(r.get("iata"))
        if not code:
            continue
        try:
            dom = int(round(float(r.get("domestic_passengers"))))
        except (TypeError, ValueError):
            dom = None
        out[code.upper()] = {"domestic": dom, "year": clean(r.get("year")), "basis": clean(r.get("basis")),
                             "source_url": clean(r.get("source_url"))}
    return out


class OurAirports(Source):
    info = SourceInfo(
        id="ourairports",
        title="OurAirports: New Zealand airports",
        publisher="OurAirports (community-maintained; data by David Megginson and contributors)",
        homepage="https://ourairports.com/data/",
        license="Public domain (\"All data is released to the Public Domain, and comes with no guarantee of "
                "accuracy or fitness for use\").",
        description="New Zealand airports and airfields (no heliports, seaplane bases or closed fields) with ICAO "
                    "and IATA codes, position, type and whether they have scheduled passenger service. Names gain "
                    "macrons where the official place name has them. OurAirports is community-maintained, so the "
                    "scheduled-service flag can lag a route change.",
        used_for=["Airports on the map (scheduled-service airports)", "RNZAF base positions (defence layer)"],
    )

    def fetch(self, force=False):
        self.download(OURAIRPORTS_URL, "airports.csv", force=force)

    def process(self):
        with open(self.raw_dir / "airports.csv", encoding="utf-8", newline="") as f:
            airports = airport_records(csv.DictReader(f))
        sched = [a for a in airports if a["scheduled"]]
        seed = {}
        if SEED.exists():
            with open(SEED, encoding="utf-8-sig", newline="") as f:
                seed = read_pax_seed(csv.DictReader(r for r in f if not r.startswith("#")))
        print(f"    {len(airports)} NZ airports, {len(sched)} with scheduled service"
              + (f", domestic passenger seed for {len(seed)}" if seed else " (no domestic passenger seed)"))
        return {
            "vintage": "OurAirports airports.csv, retrieved " + _retrieved(self.id, "airports.csv"),
            "_files": ["airports.csv"],
            "airports": airports,
            "domestic_seed": seed or None,
            "domestic_seed_file": str(SEED.relative_to(ROOT)) if SEED.exists() else None,
        }


# ------------------------------------------------------------------ Stats NZ international travel


def recent_months(today: dt.date, n: int) -> list[tuple[int, int]]:
    """(year, month) for the n months before `today`'s month, newest first."""
    y, m, out = today.year, today.month, []
    for _ in range(n):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        out.append((y, m))
    return out


def travel_url(year: int, month: int) -> str:
    name = MONTHS[month - 1]
    return TRAVEL_FILE.format(M=name, m=name.lower(), Y=year)


def _num(v):
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return None


def _col_key(c: str) -> tuple[int, str]:
    return (len(c), c)


def parse_table8(rows) -> dict:
    """Stats NZ International travel Table 8 rows ({column letter: text}) → airports and periods.

    The header row reads "Characteristic | <Month> month | m2 | m3 | Year ended <Month> | m2 | m3 | Change…" (m2, m3
    are placeholders for the merged heading) and the next row gives each column's year. Within each traveller section
    ("Overseas visitor arrivals", "New Zealand-resident traveller arrivals"), the rows after "New Zealand airport…"
    are airports, up to the first row without numbers.
    """
    month, kinds, cols = None, None, {}
    sect, in_airports = None, False
    data: dict[str, dict] = {}
    for r in rows:
        a = (r.get("A") or "").strip()
        if a == "Characteristic" and kinds is None:
            kinds, kind = {}, None
            for col in sorted(r, key=_col_key):
                v = (r.get(col) or "").strip()
                if v.endswith(" month"):
                    month, kind = v[: -len(" month")], "month"
                elif v.startswith("Year ended"):
                    kind = "year"
                elif v.startswith("Change"):
                    kind = None
                if col != "A" and kind:
                    kinds[col] = kind
            continue
        if kinds is not None and not cols:
            cols = {c: (k, (r.get(c) or "").strip()) for c, k in kinds.items()
                    if re.fullmatch(r"(19|20)\d\d", (r.get(c) or "").strip())}
            continue
        base = re.sub(r"\(\d+\)", "", a).strip()
        if base in SECTIONS:
            sect, in_airports = SECTIONS[base], False
            continue
        if base.startswith("New Zealand airport"):
            in_airports = True
            continue
        if not in_airports or not cols:
            continue
        vals = {(k, y): _num(r.get(c)) for c, (k, y) in cols.items()}
        if not base:
            continue  # spacer row under the sub-heading
        if not any(v is not None for v in vals.values()):
            in_airports = False
            continue
        rec = data.setdefault(base, {"label": base, "code": TRAVEL_AIRPORTS.get(base)})
        rec[sect] = {"month": {y: v for (k, y), v in vals.items() if k == "month"},
                     "year": {y: v for (k, y), v in vals.items() if k == "year"}}
    years = sorted({y for k, y in cols.values() if k == "year"})
    return {"month": month, "years": years, "airports": data}


class StatsNZIntlTravel(Source):
    info = SourceInfo(
        id="statsnz_intl_travel",
        title="Stats NZ International travel: arrivals by New Zealand airport",
        publisher="Stats NZ – Tatauranga Aotearoa",
        homepage="https://www.stats.govt.nz/topics/tourism",
        license="Creative Commons Attribution 4.0 International (CC BY 4.0), Stats NZ.",
        description="Short-term international arrivals (overseas visitors and New Zealand residents returning from "
                    "a trip) by the New Zealand airport where they cleared Customs, for the year ended in the "
                    "release month (International travel release, Table 8). Stats NZ lists only the four busiest "
                    "airports (Auckland, Christchurch, Queenstown, Wellington). Migrant arrivals, departures, "
                    "transit passengers and domestic flights are not included.",
        used_for=["Airport passengers (international arrivals)"],
    )

    def _cached(self) -> list[str]:
        if not self.raw_dir.exists():
            return []
        return sorted(p.name for p in self.raw_dir.glob("international-travel-*.xlsx"))

    def fetch(self, force=False):
        cached = self._cached()
        if self.offline or (cached and not force):
            if not cached:
                raise fetch.OfflineError("statsnz_intl_travel: no cached workbook")
            return
        for y, m in recent_months(dt.date.today(), LOOKBACK_MONTHS):
            url = travel_url(y, m)
            rel = url.rsplit("/", 1)[1]
            path = download_checked(self, url, rel, force=force, magic=b"PK", binary=True, skip_errors=True)
            if path is not None:
                print(f"    latest release: {MONTHS[m - 1]} {y}")
                return
        raise RuntimeError(f"statsnz_intl_travel: no release workbook in the last {LOOKBACK_MONTHS} months")

    def process(self):
        files = self._cached()
        if not files:
            raise RuntimeError("statsnz_intl_travel: no workbook cached (run fetch)")
        # Newest by the (month, year) in the file name.
        def key(name):
            m = re.match(r"international-travel-([a-z]+)-(\d{4})\.xlsx", name)
            return (int(m.group(2)), [x.lower() for x in MONTHS].index(m.group(1))) if m else (0, 0)
        rel = max(files, key=key)
        t = parse_table8(xlsx_rows(self.raw_dir / rel, "Table 8"))
        if not t["years"] or not t["airports"]:
            raise ValueError(f"{rel}: Table 8 airports not found")
        latest = t["years"][-1]
        airports = {}
        for label, rec in t["airports"].items():
            if not rec.get("code"):
                print(f"      unknown airport label {label!r} (add it to TRAVEL_AIRPORTS)")
                continue
            per = {}
            for y in t["years"]:
                v = [(rec.get(s) or {}).get("year", {}).get(y) for s in ("visitors", "residents")]
                per[y] = None if any(x is None for x in v) else sum(v)
            airports[rec["code"]] = {
                "label": label,
                "arrivals": per,                                    # visitors + residents, year ended <month>
                "visitors": (rec.get("visitors") or {}).get("year"),
                "residents": (rec.get("residents") or {}).get("year"),
            }
        y_rel, m_rel = key(rel)
        release = f"International travel: {MONTHS[m_rel]} {y_rel}"
        print(f"    {release}: {len(airports)} airports, year ended {t['month']} {latest}: "
              + ", ".join(f"{c} {a['arrivals'][latest]:,}" for c, a in sorted(airports.items(),
                                                                             key=lambda kv: -(kv[1]['arrivals'][latest] or 0))))
        return {
            "vintage": f"Stats NZ {release} (year ended {t['month']} {latest})",
            "_files": [rel],
            "release": release,
            "page": TRAVEL_PAGE.format(m=MONTHS[m_rel].lower(), Y=y_rel),
            "period": f"year ended {t['month']}",
            "years": t["years"],
            "latest": latest,
            "basis": ("Short-term international arrivals (overseas visitors staying under 12 months plus New "
                      "Zealand residents returning from trips under 12 months) by the airport where they cleared "
                      "Customs. Not included: migrants, departures, transit passengers, domestic flights."),
            "airports": airports,
        }


def _retrieved(source_id: str, rel: str) -> str:
    entry = fetch.read_manifest(source_id).get(rel) or {}
    return str(entry.get("retrieved") or "")[:10] or "unknown date"
