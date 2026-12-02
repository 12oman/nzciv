"""ICNZ cost of natural disasters. Replaces the US NOAA billion-dollar disasters source.

* ``icnz_disasters``  The Insurance Council of New Zealand's "Cost of natural disasters" table
  (https://www.icnz.org.nz/industry/cost-of-natural-disasters/): one row per event since 1968 with the year, a date,
  the event's name, categories (recent rows only), the insured cost in NZ$ millions and the cost adjusted for
  inflation (CPI, NZ$ millions) as ICNZ publishes them. National figures only: no locations.

**Licence (DECISIONS D5.3).** The page is ICNZ copyright with no open licence. Only facts are used (event, year,
date, insured cost, CPI-adjusted cost), with attribution to the Insurance Council of New Zealand and a link; no prose
is copied (the per-event claim breakdowns and notes are not kept). If the page cannot be parsed, ``process()`` fails
and the disasters builder leaves the series out.

The table is a wpDataTables table (``id="table_1"``) served in the page HTML (the page answered this pipeline's
normal client on 2026-12-02, so no archived copy is needed). Quirks handled here:

* Year is printed with a thousands separator ("2.026"): digits only are kept.
* Rows named "Annual total" (2018 onward; category "Extreme weather" from 2020) are ICNZ's yearly totals of
  extreme-weather losses, which include smaller events that are not listed; they are kept apart
  (``annual_totals``) and never added to the events.
* Empty filler rows (year 0, no name) are dropped.
* A few names carry UTF-8 bytes mis-decoded as Latin-1 with Excel's ``_x0081_`` escapes
  ("WhakatÄ_x0081_ne"): repaired to the intended text ("Whakatāne").
* Dates are free text ("2026 Apr 18 - 21", "2024 25-27 June", "2025 Apr 29 - May 1", "2011 Feb 1"): ``when`` keeps
  the text, ``date`` is the ISO start day when it can be read (else None). Many older rows give only a month or
  1 January, which ICNZ prints as day 1.
"""

from __future__ import annotations

import re
from datetime import date

from ..core.fetch import read_manifest
from ..core.source import Source, SourceInfo
from .nema import decode, html_tables, norm

PAGE_URL = "https://www.icnz.org.nz/industry/cost-of-natural-disasters/"
FILE = "cost-of-natural-disasters.html"
ATTRIB = "Insurance Council of New Zealand (ICNZ), Te Kāhui Inihua o Aotearoa"
LICENCE = ("© Insurance Council of New Zealand; no open licence. Facts only (event, year, date, insured cost and "
           "CPI-adjusted cost) are used, with attribution to ICNZ and a link to the page; no text is copied "
           "(DECISIONS D5.3).")

COLS = {"year": "year", "date": "date", "event": "event", "categories": "categories", "cost": "cost m",
        "cpi": "inflation adjusted cpi m"}
SENTINELS = {"", "-", "–", "n/a", "N/A", "NULL", "null"}
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"], start=1)}


# --- pure helpers (unit-tested) --------------------------------------------------------


def fix_text(s: str | None) -> str | None:
    """Strip; undo Excel `_xHHHH_` escapes and UTF-8 read as Latin-1; sentinels → None."""
    if s is None:
        return None
    s = re.sub(r"_x([0-9A-Fa-f]{4})_", lambda m: chr(int(m.group(1), 16)), s)
    if any("\x80" <= c <= "\xff" for c in s):
        try:
            s = s.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    s = " ".join(s.replace("\xa0", " ").split())
    return None if s in SENTINELS else s


def parse_year(s: str | None) -> int | None:
    digits = re.sub(r"\D", "", s or "")
    if not digits:
        return None
    y = int(digits)
    return y if 1800 <= y <= 2100 else None


def parse_money_m(s: str | None) -> float | None:
    """'1,835.2' → 1835.2 (NZ$ millions); blank → None."""
    s = fix_text(s)
    if s is None:
        return None
    s = s.replace(",", "").replace("$", "")
    try:
        return float(s)
    except ValueError:
        return None


def to_nzd(m: float | None) -> int | None:
    return None if m is None else int(round(m * 1_000_000))


def _month(tok: str) -> int | None:
    return MONTHS.get(tok[:3].lower()) if tok and tok[:3].isalpha() else None


def parse_when(s: str | None) -> str | None:
    """ISO start date of an ICNZ date text, or None. Handles 'YYYY Mon D[ - …]' and 'YYYY D[-D] Month'."""
    s = fix_text(s)
    if not s:
        return None
    toks = re.findall(r"[A-Za-z]+|\d+", s)
    if len(toks) < 2 or not toks[0].isdigit() or len(toks[0]) != 4:
        return None
    y = int(toks[0])
    mo = _month(toks[1])
    if mo is not None and len(toks) >= 3 and toks[2].isdigit():
        d = int(toks[2])
    elif toks[1].isdigit():
        d = int(toks[1])
        mo = next((_month(t) for t in toks[2:] if _month(t)), None)
    else:
        return None
    if mo is None:
        return None
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def parse_page(text: str) -> tuple[list[dict], list[dict]]:
    """(events, annual totals) from the page's cost table. Raises if no table has the expected header."""
    for rows in html_tables(text):
        if not rows:
            continue
        head = [norm(h) for h in rows[0]]
        if not all(c in head for c in COLS.values()):
            continue
        ix = {k: head.index(c) for k, c in COLS.items()}
        events, totals = [], []
        for r in rows[1:]:
            if len(r) < len(head):
                continue
            year = parse_year(r[ix["year"]])
            name = fix_text(r[ix["event"]])
            if year is None or not name or norm(name) == "year":
                continue
            rec = {
                "year": year, "when": fix_text(r[ix["date"]]), "date": parse_when(r[ix["date"]]), "name": name,
                "categories": fix_text(r[ix["categories"]]),
                "cost_m": parse_money_m(r[ix["cost"]]), "cost_cpi_m": parse_money_m(r[ix["cpi"]]),
            }
            (totals if norm(name) == "annual total" else events).append(rec)
        return events, totals
    raise ValueError(f"no table with the columns {list(COLS.values())}")


# --- source ----------------------------------------------------------------------------


class IcnzDisasters(Source):
    info = SourceInfo(
        id="icnz_disasters",
        title="ICNZ cost of natural disasters, 1968 onward",
        publisher=ATTRIB,
        homepage=PAGE_URL,
        license=LICENCE,
        description="The Insurance Council of New Zealand's table of insured losses from natural disasters in New "
        "Zealand since 1968: event, year, date, insured cost and the cost adjusted for inflation (CPI), in NZ$ "
        "millions as published. Insured losses only (not total economic losses, and the Canterbury earthquakes row "
        "covers private insurers only); national, with no locations.",
        used_for=["Disasters: insured losses from natural disasters (national, attributed facts)"],
    )

    def fetch(self, force=False):
        self.download(PAGE_URL, FILE, force=force)

    def process(self):
        p = self.raw_dir / FILE
        if not p.exists():
            raise FileNotFoundError(f"{self.id}: {FILE} not downloaded (run fetch {self.id})")
        events, totals = parse_page(decode(p.read_bytes()))
        if not events:
            raise RuntimeError(f"{self.id}: no events parsed from {FILE}; the series is left out (DECISIONS D5.3)")
        events.sort(key=lambda e: (e["date"] or f"{e['year']}", e["name"]), reverse=True)
        years = [e["year"] for e in events]
        asof = str(read_manifest(self.id).get(FILE, {}).get("retrieved") or "")[:10] or date.today().isoformat()
        no_date = sum(1 for e in events if e["date"] is None)
        print(f"    {len(events)} events {min(years)}–{max(years)} ({no_date} without a readable date), "
              f"{len(totals)} annual totals; NZ$ {sum(e['cost_m'] or 0 for e in events):,.1f} m listed")
        return {
            "vintage": f"ICNZ cost of natural disasters, {min(years)}–{max(years)} (as of {asof})",
            "_files": [FILE],
            "url": PAGE_URL,
            "as_of": asof,
            "attribution": "Insurance Council of New Zealand",
            "years": [min(years), max(years)],
            "unit": "NZ$ millions as published (cost, and cost adjusted for inflation by CPI)",
            "events": events,
            "annual_totals": sorted(totals, key=lambda t: t["year"]),
        }
