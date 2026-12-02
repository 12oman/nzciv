"""Stats NZ regional gross domestic product, year ended March 2025 (keyless CSV).

One CSV, 11,736 rows: GDP at current prices by region and industry (published in NZD millions) and GDP per person by
region (NZD), years ended March 2000-2025. Year 2025 means the year ended 31 March 2025. The latest year (2025,
provisional) has only the regional totals; the industry breakdown ends one year earlier (2024).

Areas: 15 regions, of which Tasman and Nelson are published as one combined series ("Tasman/Nelson"); the Total
North Island, Total South Island and New Zealand rows. The Chatham Islands have no series (DECISIONS D5.8). Region
names are mapped to the Stats NZ REGC codes used in world.json; the combined record has the key "16+17", `combined:
true` and `members: ["16", "17"]` so builders can split it (≈, D7) instead of mistaking it for either region.

Industries are the published Series_title_3 lines (ANZSIC06-based groupings; some are parts of a division, some are
aggregates). They nest: GDP = total all industries + taxes on production; the total = 18 lines; "Forestry, fishing,
mining, electricity, gas, water and waste" = forestry/fishing/mining + utilities; manufacturing = primary + other
manufacturing. Regions nest as well: North Island = its nine regions, South Island = its six areas, NZ = NI + SI.
These identities are kept in `hierarchy` so that builders can recover a CONFIDENTIAL cell as parent minus disclosed
siblings where it is the only unknown in an identity. Each value is rounded to NZD 1 m by Stats NZ, so an identity holds
only to within its `max_residual_nzd` (measured here over every fully published instance); a recovered value is exact
up to that rounding, never better.

CONFIDENTIAL cells (blank Data_value) become None, never 0, and are counted.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict

from ..core.source import Source, SourceInfo

URL = ("https://www.stats.govt.nz/assets/Uploads/Regional-gross-domestic-product/"
       "Regional-gross-domestic-product-Year-ended-March-2025/Download-data/"
       "regional-gross-domestic-product-year-ended-march-2025.csv")
FILE = "regional-gross-domestic-product-year-ended-march-2025.csv"
RELEASE = "Regional gross domestic product: Year ended March 2025 (released 24 March 2026)"
YEARS_KEPT = 6  # the latest year plus five before it, for context

GROUP_GDP = "Gross domestic product, by region and industry"
GROUP_PER_PERSON = "Gross domestic product per person, by region"
CONFIDENTIAL = "CONFIDENTIAL"

# Series_title_2 → (key, REGC codes, island). Names as Stats NZ publishes them in this file (no macrons).
REGIONS = {
    "Northland": ("01", ["01"], "NI"),
    "Auckland": ("02", ["02"], "NI"),
    "Waikato": ("03", ["03"], "NI"),
    "Bay of Plenty": ("04", ["04"], "NI"),
    "Gisborne": ("05", ["05"], "NI"),
    "Hawke's Bay": ("06", ["06"], "NI"),
    "Taranaki": ("07", ["07"], "NI"),
    "Manawatu-Whanganui": ("08", ["08"], "NI"),
    "Wellington": ("09", ["09"], "NI"),
    "West Coast": ("12", ["12"], "SI"),
    "Canterbury": ("13", ["13"], "SI"),
    "Otago": ("14", ["14"], "SI"),
    "Southland": ("15", ["15"], "SI"),
    "Tasman/Nelson": ("16+17", ["16", "17"], "SI"),
    "Marlborough": ("18", ["18"], "SI"),
}
REGION_NAMES = {  # official names (world.json)
    "01": "Northland", "02": "Auckland", "03": "Waikato", "04": "Bay of Plenty", "05": "Gisborne",
    "06": "Hawke's Bay", "07": "Taranaki", "08": "Manawatū-Whanganui", "09": "Wellington", "12": "West Coast",
    "13": "Canterbury", "14": "Otago", "15": "Southland", "16": "Tasman", "17": "Nelson", "18": "Marlborough",
}
TOTALS = {"Total North Island": "NI", "Total South Island": "SI", "New Zealand": "NZ"}

# Series_title_3 → (key, series code suffix, ANZSIC06 divisions, part of a division?). The divisions are read from
# the series codes (e.g. JRS = J + R + S); "part" means the line is only part of those divisions.
INDUSTRIES = [
    ("Agriculture", "agriculture", "AA1", ["A"], True),
    ("Forestry, Fishing, and Mining", "forestry_fishing_mining", "AB1", ["A", "B"], True),
    ("Forestry, Fishing, Mining, Electricity, Gas, Water and Waste Services", "primary_utilities", "ABD",
     ["A", "B", "D"], True),
    ("Primary Manufacturing", "primary_manufacturing", "CCA", ["C"], True),
    ("Other Manufacturing", "other_manufacturing", "CCC", ["C"], True),
    ("Manufacturing", "manufacturing", "CCZ", ["C"], False),
    ("Electricity, Gas, Water, and Waste services", "utilities", "DD1", ["D"], False),
    ("Construction", "construction", "EE1", ["E"], False),
    ("Wholesale Trade", "wholesale", "FF1", ["F"], False),
    ("Retail Trade", "retail", "GH1", ["G"], False),
    ("Accommodation", "accommodation", "GH3", ["H"], True),
    ("Food and beverage services", "food_beverage", "GH4", ["H"], True),
    ("Transport, Postal and Warehousing", "transport", "II1", ["I"], False),
    ("Information Media, Telecommunications and Other Services", "information_other", "JRS", ["J", "R", "S"], False),
    ("Financial and Insurance Services", "financial", "KK1", ["K"], False),
    ("Rental, Hiring and Real Estate Services", "rental_real_estate", "LL1", ["L"], True),
    ("Owner-Occupied Property Operation", "owner_occupied", "LL2", ["L"], True),
    ("Professional, Scientific, and Technical Services", "professional", "MN1", ["M"], False),
    ("Administrative and Support Services", "administrative", "MN2", ["N"], False),
    ("Public Administration and Safety", "public_admin", "OOZ", ["O"], False),
    ("Education and Training", "education", "PP1", ["P"], False),
    ("Health Care and Social Assistance", "health", "QQ1", ["Q"], False),
    ("Total All Industries", "total_industries", "ZZ9", [], False),
    ("GST on Production, Import Duties and Other Taxes", "taxes", "ZZA", [], False),
    ("Gross Domestic Product", "gdp", "ZZB", [], False),
]
IND_KEY = {title: key for title, key, *_ in INDUSTRIES}

# Additive identities: parent = sum(children). The 18 lines of the total do not overlap.
TOTAL_LINES = ["agriculture", "primary_utilities", "manufacturing", "construction", "wholesale", "retail",
               "accommodation", "food_beverage", "transport", "information_other", "financial", "rental_real_estate",
               "owner_occupied", "professional", "administrative", "public_admin", "education", "health"]
INDUSTRY_IDENTITIES = [
    ("gdp", ["total_industries", "taxes"]),
    ("total_industries", TOTAL_LINES),
    ("primary_utilities", ["forestry_fishing_mining", "utilities"]),
    ("manufacturing", ["primary_manufacturing", "other_manufacturing"]),
]
GEO_IDENTITIES = [
    ("NI", [k for k, _, isl in REGIONS.values() if isl == "NI"]),
    ("SI", [k for k, _, isl in REGIONS.values() if isl == "SI"]),
    ("NZ", ["NI", "SI"]),
]


# --- pure helpers (unit-tested) --------------------------------------------------------


def year_of(period: str) -> int:
    """'2025.03' (year ended March) → 2025."""
    y, _, m = period.strip().partition(".")
    if m != "03":
        raise ValueError(f"unexpected period {period!r} (expected YYYY.03)")
    return int(y)


def to_nzd(value: str, units: str, magnitude: str) -> int | float | None:
    """Data_value in NZD: blank (CONFIDENTIAL) → None; `Dollars` × 10^MAGNTUDE (an int when whole)."""
    value = (value or "").strip()
    if not value:
        return None
    if units.strip() != "Dollars":
        raise ValueError(f"unexpected UNITS {units!r}")
    v = float(value) * 10 ** int(magnitude)
    return int(round(v)) if abs(v - round(v)) < 1e-6 else v


def parse_rows(rows) -> dict:
    """CSV dict rows → {"cells": {(area, key, year): nzd|None}, "status": {...}, "per_person": {(area, year): nzd},
    "suppressed": [(area, key, year)], "unknown": Counter}. `area` is a REGIONS key or NI/SI/NZ."""
    cells, status, per_person, suppressed, unknown = {}, {}, {}, [], Counter()
    for r in rows:
        name = (r.get("Series_title_2") or "").strip()
        area = REGIONS[name][0] if name in REGIONS else TOTALS.get(name)
        if area is None:
            unknown[f"area {name!r}"] += 1
            continue
        year = year_of(r["Period"])
        st = (r.get("STATUS") or "").strip()
        v = to_nzd(r.get("Data_value"), r.get("UNITS", ""), r.get("MAGNTUDE", "0"))
        group = (r.get("Group") or "").strip()
        if group == GROUP_PER_PERSON:
            per_person[(area, year)] = v
            continue
        if group != GROUP_GDP:
            unknown[f"group {group!r}"] += 1
            continue
        key = IND_KEY.get((r.get("Series_title_3") or "").strip())
        if key is None:
            unknown[f"industry {r.get('Series_title_3')!r}"] += 1
            continue
        if (st == CONFIDENTIAL) != (v is None):
            raise ValueError(f"{name} {key} {year}: status {st} with value {r.get('Data_value')!r}")
        cells[(area, key, year)] = v
        status[(area, key, year)] = st
        if v is None:
            suppressed.append((area, key, year))
    return {"cells": cells, "status": status, "per_person": per_person, "suppressed": suppressed, "unknown": unknown}


def identity_instances(cells: dict) -> list[tuple[tuple, list[tuple]]]:
    """Every (parent cell, child cells) instance of the industry and geography identities present in `cells`."""
    areas = sorted({a for a, _, _ in cells})
    keys = sorted({k for _, k, _ in cells})
    years = sorted({y for _, _, y in cells})
    out = []
    for y in years:
        for a in areas:
            for p, ch in INDUSTRY_IDENTITIES:
                if (a, p, y) in cells and all((a, c, y) in cells for c in ch):
                    out.append(((a, p, y), [(a, c, y) for c in ch]))
        for k in keys:
            for p, ch in GEO_IDENTITIES:
                if (p, k, y) in cells and all((c, k, y) in cells for c in ch):
                    out.append(((p, k, y), [(c, k, y) for c in ch]))
    return out


def max_residuals(cells: dict) -> dict[str, float]:
    """Largest |parent − Σ children| over fully published instances, per identity (publication rounding)."""
    res: dict[str, float] = defaultdict(float)
    for parent, children in identity_instances(cells):
        vals = [cells[parent]] + [cells[c] for c in children]
        if any(v is None for v in vals):
            continue
        name = _identity_name(parent, children)
        res[name] = max(res[name], abs(vals[0] - sum(vals[1:])))
    return dict(res)


def _identity_name(parent: tuple, children: list[tuple]) -> str:
    if parent[0] == children[0][0]:  # same area: an industry identity
        return f"industry:{parent[1]}"
    return f"geography:{parent[0]}"


def recoverable(cells: dict, residuals: dict[str, float]) -> list[dict]:
    """Suppressed cells that are the only unknown in some identity, solved by repeated passes (a recovered cell may
    unlock another). Each: {area, key, year, value_nzd, tolerance_nzd, via}. The tolerance is the identity's measured
    rounding residual plus that of any recovered input. Published cells are never changed."""
    known = {c: (v, 0.0) for c, v in cells.items() if v is not None}
    found = []
    inst = identity_instances(cells)
    changed = True
    while changed:
        changed = False
        for parent, children in inst:
            members = [parent] + children
            unknown = [c for c in members if c not in known]
            if len(unknown) != 1:
                continue
            u = unknown[0]
            tol = residuals.get(_identity_name(parent, children), 0.0) + sum(known[c][1] for c in members if c != u)
            if u == parent:
                val = sum(known[c][0] for c in children)
            else:
                val = known[parent][0] - sum(known[c][0] for c in children if c != u)
            known[u] = (val, tol)
            found.append({"area": u[0], "key": u[1], "year": u[2], "value_nzd": val, "tolerance_nzd": tol,
                          "via": _identity_name(parent, children)})
            changed = True
    return found


def area_record(area: str, years: list[int], cells: dict, status: dict, per_person: dict) -> dict:
    """{gdp: {year: nzd}, by_industry: {year: {key: nzd|None}}, confidential: {year: [keys]},
    status: {year: {key: status}} (REVISED/PROVISIONAL only), per_person: {year: nzd}}. A year with no industry detail
    (the latest) has an empty `by_industry` entry, not a row of nulls."""
    rec = {"gdp": {}, "by_industry": {}, "confidential": {}, "status": {}, "per_person": {}}
    for y in years:
        ys = str(y)
        rec["gdp"][ys] = cells.get((area, "gdp", y))
        rec["per_person"][ys] = per_person.get((area, y))
        row = {k: cells[(area, k, y)] for _, k, *_ in INDUSTRIES if k != "gdp" and (area, k, y) in cells}
        rec["by_industry"][ys] = row
        conf = sorted(k for k in [*row, "gdp"] if (area, k, y) in cells and cells[(area, k, y)] is None)
        if conf:
            rec["confidential"][ys] = conf
        st = {k: status[(area, k, y)] for _, k, *_ in INDUSTRIES
              if status.get((area, k, y)) not in (None, "FINAL", CONFIDENTIAL)}
        if st:
            rec["status"][ys] = st
    return rec


# --- the source ----------------------------------------------------------------------------


class StatsnzRegionalGdp(Source):
    info = SourceInfo(
        id="statsnz_regional_gdp",
        title="Regional gross domestic product, year ended March 2025",
        publisher="Stats NZ (Tatauranga Aotearoa)",
        homepage="https://www.stats.govt.nz/information-releases/regional-gross-domestic-product-year-ended-march-2025/",
        license="CC BY 4.0 (Stats NZ, Tatauranga Aotearoa)",
        description="Gross domestic product at current prices for each region, the North and South Islands and New "
        "Zealand, by industry (ANZSIC06-based groupings), years ended March. Tasman and Nelson are published as one "
        "combined region, and the Chatham Islands have no series. The latest year has regional totals only; the "
        "industry breakdown ends a year earlier. Stats NZ keeps some region-industry values confidential; those are "
        "shown as 'no data', never as zero.",
        used_for=["Gold yield (GDP)", "GDP by industry in city and region panels",
                  "City GDP apportioned by employee counts (≈)",
                  "Release for YE March 2025; city GDP uses the YE March 2024 industry detail"],
    )

    def fetch(self, force=False):
        path = self.download(URL, FILE, force=force)
        with open(path, encoding="utf-8-sig") as f:
            head = f.readline()
        if not head.startswith("Series_reference,Period,Data_value"):
            self.discard(FILE)
            raise RuntimeError(f"{URL} did not return the regional GDP CSV (got {head[:60]!r})")

    def process(self):
        with open(self.raw_dir / FILE, encoding="utf-8-sig", newline="") as f:
            parsed = parse_rows(csv.DictReader(f))
        if parsed["unknown"]:
            raise RuntimeError(f"{FILE}: unrecognised rows {dict(parsed['unknown'])}")
        cells, status, per_person = parsed["cells"], parsed["status"], parsed["per_person"]
        all_years = sorted({y for _, _, y in cells})
        latest = all_years[-1]
        years = all_years[-YEARS_KEPT:]
        ind_years = sorted({y for a, k, y in cells if k != "gdp"})
        industry_year = ind_years[-1]

        residuals = max_residuals(cells)
        kept_cells = {c: v for c, v in cells.items() if c[2] in years}
        recov = recoverable(kept_cells, residuals)
        suppressed_kept = [c for c in parsed["suppressed"] if c[2] in years]

        def rec(area):
            return area_record(area, years, cells, status, per_person)

        regions = {}
        for gdp_name, (key, members, island) in REGIONS.items():
            r = {
                "name": " and ".join(REGION_NAMES[m] for m in members),
                "gdp_name": gdp_name,
                "members": members,
                "combined": len(members) > 1,
                "island": island,
                **rec(key),
            }
            regions[key] = r
        islands = {k: {"name": n, **rec(k)} for n, k in TOTALS.items() if k != "NZ"}
        nation = {"name": "New Zealand", **rec("NZ")}

        nz = cells.get(("NZ", "gdp", latest))
        reg_sum = sum(cells.get((k, "gdp", latest)) or 0 for k, _, _ in REGIONS.values())
        print(f"    {len(cells)} region-industry-year cells, {len(parsed['suppressed'])} CONFIDENTIAL "
              f"({len(suppressed_kept)} in {years[0]}-{years[-1]}); {len(recov)} recoverable from identities")
        print(f"    NZ GDP YE March {latest}: NZD {nz / 1e9:,.1f} bn; Σ 15 regional areas NZD {reg_sum / 1e9:,.1f} bn; "
              f"industry detail ends {industry_year}")
        print(f"    identity rounding residuals (NZD m): "
              + ", ".join(f"{k} {v / 1e6:g}" for k, v in sorted(residuals.items())))
        return {
            "vintage": f"Stats NZ {RELEASE}",
            "_files": [FILE],
            "release": RELEASE,
            "unit": "nzd",
            "unit_note": "current prices, NZD (published in NZD millions; converted to NZD)",
            "period_note": "Years ended March: 2025 is 1 April 2024 to 31 March 2025",
            "year": latest,
            "industry_year": industry_year,
            "years": years,
            "industries": [
                {"key": k, "title": t, "series": s, "anzsic": d, "part_of_division": p}
                for t, k, s, d, p in INDUSTRIES
            ],
            "hierarchy": {
                "industry": [{"parent": p, "children": ch,
                              "max_residual_nzd": residuals.get(f"industry:{p}")} for p, ch in INDUSTRY_IDENTITIES],
                "geography": [{"parent": p, "children": ch,
                               "max_residual_nzd": residuals.get(f"geography:{p}")} for p, ch in GEO_IDENTITIES],
                "rule": "parent = Σ children. Values are rounded to NZD 1 m, so an identity holds to within "
                        "max_residual_nzd (largest gap over every fully published instance, all years). Recover a "
                        "CONFIDENTIAL cell only where it is the single unknown in an identity; the result is exact "
                        "to within that residual.",
            },
            "suppressed": {
                "count": len(suppressed_kept),
                "count_all_years": len(parsed["suppressed"]),
                "cells": [[a, k, y] for a, k, y in sorted(suppressed_kept)],
                "note": "CONFIDENTIAL in the source (blank value); null here, never 0",
            },
            "recoverable": recov,
            "regions": regions,
            "islands": islands,
            "nation": nation,
            "notes": [
                "Tasman and Nelson are one combined series (key '16+17', combined: true); any split is an estimate (≈).",
                "No separate Chatham Islands series: its GDP is null (DECISIONS D5.8). New Zealand = North Island + "
                "South Island to within rounding.",
                f"YE March {latest} is provisional and has regional totals only; industry detail ends {industry_year}.",
            ],
        }
