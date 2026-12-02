"""Population growth: census 2023 ÷ census 2018 − 1, one method for every row (DECISIONS D5.10).

Helper module (no build()): used by cities.py and regions.py.

Stats NZ publishes the 2018 and 2023 census usually resident population counts on the same 2023 SA2
boundaries, so a sum over a fixed set of SA2s compares like with like: no area is added or dropped between
the two years. Cities sum the counts of their SA2s (census23); regions and the nation use the published
counts of the same censuses (place_summaries RC and NZ rows). growth_years is [2018, 2023] everywhere and
ends at nation.json "year" (2023).

growth is null (never a guess, with a reason) when:

* a member SA2 has no published count (null) in either census;
* |growth| > MAX_GROWTH (a sanity cap, 40% over the five years: the fastest real FUA, Wānaka, grew 28.5%).

The subnational population estimates (statsnz_spe, 30 June 2023-2026) are a separate series: they give the
regions' pop_series, never a growth rate (estimates and census counts are not compared with each other).
"""

from __future__ import annotations

MAX_GROWTH = 0.40  # DECISIONS D8: 5-year census span; Wānaka grew 28.5% 2018→2023
BASELINE_YEAR = 2018  # census years: 2018 and 2023, both on 2023 SA2 boundaries
END_YEAR = 2023
GROWTH_YEARS = [BASELINE_YEAR, END_YEAR]
POP_2018, POP_2023 = "VAR_1_2", "VAR_1_3"  # census23 SA2 fields (census usually resident population count)


def rate(latest: float | None, earlier: float | None) -> float | None:
    """latest / earlier - 1, rounded; None if either is missing or |rate| > MAX_GROWTH."""
    if not latest or not earlier:
        return None
    g = latest / earlier - 1
    return round(g, 4) if abs(g) <= MAX_GROWTH else None


def sa2_growth(rows: dict, cols: list[str], members) -> tuple[float | None, str | None]:
    """(growth, reason when None) for a set of SA2s from the census23 `sa2` block {code: [values]}.

    Every member must have both counts; a member SA2 missing from the census table counts as a missing value.
    """
    i18, i23 = cols.index(POP_2018), cols.index(POP_2023)
    members = list(members)
    if not members:
        return None, "no SA2s"
    p18 = p23 = 0
    for code in members:
        row = rows.get(code)
        if row is None or row[i18] is None or row[i23] is None:
            return None, "a member SA2 has no published count in 2018 or 2023"
        p18 += row[i18]
        p23 += row[i23]
    if not p18:
        return None, "no 2018 population"
    g = rate(p23, p18)
    return (g, None) if g is not None else (None, f"|growth| > {MAX_GROWTH:.0%} (sanity cap)")


def published_growth(curp: dict | None) -> float | None:
    """Growth from a place_summaries `curp` value {"2018": n, "2023": n} (regions and the nation)."""
    if not curp:
        return None
    return rate(curp.get(str(END_YEAR)), curp.get(str(BASELINE_YEAR)))
