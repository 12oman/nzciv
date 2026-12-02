"""The game-concept → real-data mapping, in one place (PORT_PLAN §5.3, DATA_CONTRACTS nation.json).

Each yield is defined once here and exported to the browser, so the UI and the Almanac always describe exactly what
was computed. Gold is GDP (Stats NZ regional GDP, apportioned to cities: DECISIONS D7, D8); the other yields count
workers by ANZSIC06 division where they live (2023 Census, "Industry, by usual residence address").

Helper module (no build()): used by cities.py and regions.py.
"""

from __future__ import annotations

# ANZSIC06 divisions A–S: key → (division, label). The census fields are VAR_2_591 (A) … VAR_2_609 (S), in this order
# (census23 VARS: "Industry, by usual residence address"); place_summaries "industry" uses the division letters.
INDUSTRIES = {
    "agriculture": ("A", "Agriculture, Forestry and Fishing"),
    "mining": ("B", "Mining"),
    "manufacturing": ("C", "Manufacturing"),
    "utilities": ("D", "Electricity, Gas, Water and Waste Services"),
    "construction": ("E", "Construction"),
    "wholesale": ("F", "Wholesale Trade"),
    "retail": ("G", "Retail Trade"),
    "accommodation": ("H", "Accommodation and Food Services"),
    "transportation": ("I", "Transport, Postal and Warehousing"),
    "information": ("J", "Information Media and Telecommunications"),
    "finance": ("K", "Financial and Insurance Services"),
    "real_estate": ("L", "Rental, Hiring and Real Estate Services"),
    "professional": ("M", "Professional, Scientific and Technical Services"),
    "admin": ("N", "Administrative and Support Services"),
    "public_admin": ("O", "Public Administration and Safety"),
    "education": ("P", "Education and Training"),
    "health": ("Q", "Health Care and Social Assistance"),
    "arts": ("R", "Arts and Recreation Services"),
    "other": ("S", "Other Services"),
}
INDUSTRY_FIELDS = {key: f"VAR_2_{591 + i}" for i, key in enumerate(INDUSTRIES)}  # census23 field per division
POP_FIELD, POP_2018_FIELD = "VAR_1_3", "VAR_1_2"
FULL_TIME, PART_TIME, UNEMPLOYED = "VAR_2_429", "VAR_2_430", "VAR_2_431"  # work and labour force status, 15+
COUNT_FIELDS = [POP_2018_FIELD, POP_FIELD, FULL_TIME, PART_TIME, UNEMPLOYED, *INDUSTRY_FIELDS.values()]

_CENSUS = "2023 Census, Stats NZ: industry by usual residence address, so workers are counted where they live"
YIELDS = [
    {
        "key": "food",
        "icon": "y-food",
        "emoji": "🌾",
        "label": "Food",
        "color": "#7fbf3f",
        "unit": "workers",
        "industries": ["agriculture"],
        "description": f"Workers in agriculture, forestry and fishing (ANZSIC06 division A; {_CENSUS}).",
    },
    {
        "key": "production",
        "icon": "y-production",
        "emoji": "⚙️",
        "label": "Production",
        "color": "#d9823b",
        "unit": "workers",
        "industries": ["mining", "manufacturing", "construction"],
        "description": f"Workers in mining, manufacturing and construction (ANZSIC06 B, C and E; {_CENSUS}).",
    },
    {
        "key": "gold",
        "icon": "y-gold",
        "emoji": "💰",
        "label": "Gold",
        "color": "#f2c94c",
        "unit": "nzd",
        "industries": [],
        "description": "Gross domestic product, NZD per year, current prices, year ended March 2024 (Stats NZ "
        "regional GDP, the latest year with industry detail). Regions show the published values (Tasman and Nelson, "
        "published together, are split by employee counts, ≈). A city's GDP is its share of each region's GDP, "
        "industry by industry, in proportion to the employees working in the city (Stats NZ Business Demography, "
        "February 2024, inside YE March 2024), so every city value is an estimate (≈). GDP is counted where people "
        "work and population where they live, so GDP per person runs high in job centres and low in commuter towns.",
    },
    {
        "key": "science",
        "icon": "y-science",
        "emoji": "🔬",
        "label": "Science",
        "color": "#4fa3e0",
        "unit": "workers",
        "industries": ["professional", "information"],
        "description": "Workers in professional, scientific and technical services and in information media and "
        f"telecommunications (ANZSIC06 M and J; {_CENSUS}).",
    },
    {
        "key": "culture",
        "icon": "y-culture",
        "emoji": "🎭",
        "label": "Culture",
        "color": "#b07ce0",
        "unit": "workers",
        "industries": ["arts"],
        "description": f"Workers in arts and recreation services (ANZSIC06 division R; {_CENSUS}).",
    },
]
YIELD_KEYS = [y["key"] for y in YIELDS]


def worker_yields(jobs: dict, gdp: float | None) -> dict:
    """{yield key: value}: worker yields sum their divisions (null if any is null); gold is the GDP."""
    out = {}
    for y in YIELDS:
        if y["key"] == "gold":
            out["gold"] = gdp
        else:
            vals = [jobs.get(k) for k in y["industries"]]
            out[y["key"]] = None if any(v is None for v in vals) else sum(vals)
    return out


def economy(population, jobs: dict, full_time, part_time, unemployed, gdp: dict | None = None,
            median_income=None, median_rent=None, median_basis=None) -> dict:
    """The economic shape shared by a city, a region and the nation (DATA_CONTRACTS cities.json).

    `gdp` is {"total", "year", "by_industry", "undisclosed", "estimated"} or None. `unemployment` =
    unemployed ÷ (employed full-time + part-time + unemployed). home_value and rent_burden have no open NZ source.
    """
    gdp = gdp or {}
    employed = full_time + part_time if full_time is not None and part_time is not None else None
    labour = employed + unemployed if employed is not None and unemployed is not None else None
    return {
        "population": population,
        "employed": employed,
        "yields": worker_yields(jobs, gdp.get("total")),
        "jobs": {k: jobs.get(k) for k in INDUSTRIES},
        "median_income": median_income,
        "median_rent": median_rent,
        "median_basis": median_basis if (median_income is not None or median_rent is not None) else None,
        "home_value": None,
        "rent_burden": None,
        "unemployment": round(unemployed / labour, 4) if labour else None,
        "gdp": gdp.get("total"),
        "gdp_year": gdp.get("year"),
        "gdp_by_industry": gdp.get("by_industry"),
        "gdp_undisclosed": gdp.get("undisclosed"),
        "gdp_estimated": gdp.get("estimated"),
    }


def published_economy(rec: dict | None, year: str = "2023") -> dict:
    """Population, labour force and jobs from a place_summaries record (RC or NZ row), as economy() arguments."""
    vals = (rec or {}).get("values", {})
    lf = (vals.get("labour_force") or {}).get(year) or {}
    ind = (vals.get("industry") or {}).get(year) or {}
    return {
        "population": (vals.get("curp") or {}).get(year),
        "jobs": {k: ind.get(div) for k, (div, _) in INDUSTRIES.items()},
        "full_time": lf.get("1"),
        "part_time": lf.get("2"),
        "unemployed": lf.get("3"),
        "median_income": (vals.get("median_household_income") or {}).get(year),
        "median_rent": (vals.get("median_rent") or {}).get(year),
    }


# ---------------------------------------------------------------- GDP (Gold)

# The gdp_by_industry keys: the 17 lines of Stats NZ regional GDP that make up "Total All Industries", plus taxes
# (GDP = industries + taxes). key → (label, source lines in statsnz_regional_gdp, weight). The weight says how the
# line is apportioned to cities: a list of Business Demography codes (ANZSIC06 divisions or subdivisions) whose
# employee counts are the weights, "population" (owner-occupied property has no employees; imputed rent follows
# where people live) or "industries" (taxes follow the city's share of the region's industry total).
GDP_LINES = {
    "farming": ("Agriculture", ["agriculture"], ["A01"]),
    "forestry_mining_utilities": ("Forestry, Fishing, Mining, Electricity, Gas, Water and Waste Services",
                                  ["primary_utilities"], ["A02", "A03", "A04", "A05", "B", "D"]),
    "manufacturing": ("Manufacturing", ["manufacturing"], ["C"]),
    "construction": ("Construction", ["construction"], ["E"]),
    "wholesale": ("Wholesale Trade", ["wholesale"], ["F"]),
    "retail": ("Retail Trade", ["retail"], ["G"]),
    "accommodation": ("Accommodation and Food Services", ["accommodation", "food_beverage"], ["H"]),
    "transportation": ("Transport, Postal and Warehousing", ["transport"], ["I"]),
    "information_arts_other": ("Information Media, Telecommunications and Other Services", ["information_other"],
                               ["J", "R", "S"]),
    "finance": ("Financial and Insurance Services", ["financial"], ["K"]),
    "real_estate": ("Rental, Hiring and Real Estate Services", ["rental_real_estate"], ["L"]),
    "owner_occupied": ("Owner-Occupied Property Operation", ["owner_occupied"], "population"),
    "professional": ("Professional, Scientific and Technical Services", ["professional"], ["M"]),
    "admin": ("Administrative and Support Services", ["administrative"], ["N"]),
    "public_admin": ("Public Administration and Safety", ["public_admin"], ["O"]),
    "education": ("Education and Training", ["education"], ["P"]),
    "health": ("Health Care and Social Assistance", ["health"], ["Q"]),
    "taxes": ("GST on Production, Import Duties and Other Taxes", ["taxes"], "industries"),
}
GDP_INDUSTRIES = {k: label for k, (label, _, _) in GDP_LINES.items()}
INDUSTRY_LINE_KEYS = [k for k, (_, _, w) in GDP_LINES.items() if w != "industries"]
EC_LINE_CODES = {k: w for k, (_, _, w) in GDP_LINES.items() if isinstance(w, list)}
ROUND_UNIT = 100_000  # exact-sum rounding to NZD 0.1 m
GDP_BASIS = ("Apportioned from Stats NZ regional GDP by Business Demography employee counts (by industry, "
             "February 2024, inside the GDP year YE March 2024); owner-occupied property by census population, taxes by "
             "the industry total. GDP is counted where people work and population where they live, so GDP per person "
             "is high in job centres and low in commuter towns. Employee counts are randomly rounded, so a small industry "
             "line can show as 0 (≈ 0, not a true zero).")


def gdp_lines(by_industry: dict | None) -> dict | None:
    """Source industry values {statsnz key: nzd|None} → {gdp key: nzd|None} (a line is None if a part is None)."""
    if not by_industry:
        return None
    out = {}
    for key, (_, parts, _) in GDP_LINES.items():
        vals = [by_industry.get(p) for p in parts]
        out[key] = None if any(v is None for v in vals) else int(round(sum(vals)))
    return out


def largest_remainder(total: int, weights: list[float], unit: int = ROUND_UNIT) -> list[int]:
    """Split integer `total` in proportion to `weights` (≥ 0) into multiples of `unit` that sum exactly to `total`.

    Hamilton's method: floor each share in units, then hand the leftover units to the largest remainders (ties to
    the earlier entry). A total that is not a multiple of `unit` leaves its sub-unit part on the last entry, so the
    sum is always exact; put the "rest" bucket last. All-zero weights give everything to the last entry.
    """
    if not weights:
        return []
    sign = -1 if total < 0 else 1
    total_abs = abs(int(total))
    units, sub = divmod(total_abs, unit)
    w = [max(0.0, float(x)) for x in weights]
    tw = sum(w)
    if tw <= 0:
        out = [0] * len(w)
        out[-1] = total_abs
        return [sign * v for v in out]
    exact = [units * x / tw for x in w]
    base = [int(e) for e in exact]
    left = units - sum(base)
    order = sorted(range(len(w)), key=lambda i: (-(exact[i] - base[i]), i))
    for i in order[:left]:
        base[i] += 1
    out = [b * unit for b in base]
    out[-1] += sub
    return [sign * v for v in out]


def apportion_gdp(region: dict, weights: dict, totals: dict) -> tuple[dict, dict]:
    """Split one region's GDP lines between its FUAs (DECISIONS D7, D8).

    region: {gdp key: nzd|None} (the 18 lines, see GDP_LINES) and "gdp": the published total.
    weights: {gdp key: {fua id: weight}} for every line weighted by employees or population (FUA ∩ region).
    totals: {gdp key: weight of the whole region} (the same measure summed over the region, ≥ Σ FUA weights).

    For line i the FUA part is GDP(r, i) × w(FUA, i) / W(r, i) and the rest is what is left, rounded exact-sum to
    NZD 0.1 m (largest remainder, the rest last). Taxes are split by each FUA's share of the region's industry total.
    A null line gives null parts. An FUA's `gdp` is the sum of its lines; the rest's `gdp` is the published total
    minus the FUAs, so Σ FUAs + rest = the published total exactly (the rest absorbs Stats NZ's rounding residual).

    Returns ({fua id: {gdp key: nzd|None, "gdp": nzd|None}}, {gdp key: nzd|None, "gdp": nzd|None}).
    """
    fuas = sorted({f for w in weights.values() for f in w})
    parts = {f: {} for f in fuas}
    rest = {}
    for key in INDUSTRY_LINE_KEYS:
        total = region.get(key)
        w = weights.get(key, {})
        if total is None:
            for f in fuas:
                parts[f][key] = None
            rest[key] = None
            continue
        W = totals.get(key) or 0.0
        fw = [w.get(f, 0.0) for f in fuas]
        if W <= 0 or sum(fw) <= 0:
            split = [0] * len(fuas) + [total]
        else:
            split = largest_remainder(total, fw + [max(0.0, W - sum(fw))])
        for f, v in zip(fuas, split):
            parts[f][key] = v
        rest[key] = split[-1]
    known = [k for k in INDUSTRY_LINE_KEYS if region.get(k) is not None]
    taxes = region.get("taxes")
    if taxes is None or not known:
        for f in fuas:
            parts[f]["taxes"] = None
        rest["taxes"] = None
    else:
        ind_total = sum(region[k] for k in known)
        fw = [sum(parts[f][k] for k in known) for f in fuas]
        split = largest_remainder(taxes, fw + [max(0, ind_total - sum(fw))])
        for f, v in zip(fuas, split):
            parts[f]["taxes"] = v
        rest["taxes"] = split[-1]
    published = region.get("gdp")
    for f in fuas:
        lines = [parts[f][k] for k in GDP_LINES]
        parts[f]["gdp"] = None if published is None or any(v is None for v in lines) else sum(lines)
    if published is None or any(parts[f]["gdp"] is None for f in fuas):
        rest["gdp"] = None
    else:
        rest["gdp"] = published - sum(parts[f]["gdp"] for f in fuas)
    return parts, rest


def gdp_profile(lines: dict | None, total: float | None, year: int, estimated: list | None = None) -> dict:
    """The `gdp` argument of economy() from {gdp key: nzd|None} and the total. A line left null (CONFIDENTIAL, not
    recoverable) is counted in `undisclosed` = total − the disclosed lines, so shares can be taken of the real total."""
    if total is None:
        return {"total": None, "year": year, "by_industry": None, "undisclosed": None, "estimated": None}
    by = {k: (lines or {}).get(k) for k in GDP_LINES}
    undisclosed = None
    if any(v is None for v in by.values()):
        undisclosed = max(0, round(total - sum(v for v in by.values() if v is not None)))
    return {"total": total, "year": year, "by_industry": by, "undisclosed": undisclosed, "estimated": estimated}
