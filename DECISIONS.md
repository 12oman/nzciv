# nzciv: decisions log

Calls made during the port, newest last. Each one says what was decided, why, and what it costs.
The working plan is [PORT_PLAN.md](PORT_PLAN.md); open checklists are in [PLAN.md](PLAN.md).

## D0 — Fork, not rewrite (2026-12-02)

The usaciv tree is imported unchanged as the first commit, so every later change shows up as a diff against
Karpathy's original. The architecture, the art engine, the UI and the honesty rules stay. The port replaces the
geography, the sources and the US assumptions.

## D1 — Projection: Albers equal-area for NZ

Spherical Albers with standard parallels 36°S and 46°S, origin 41°S and central meridian 173°E. NZTM is not used for
the grid because the grid needs equal area. Longitudes are wrapped into (−180°, 180°] around the central meridian,
so the Chathams at −176.5° project next to the mainland. The inverse is fixed for n < 0 (the southern-hemisphere cone).
The projection's parameters are written into `world.json`, so the browser no longer carries its own copy.

## D2 — Hex radius

The hex radius is decided by measurement in M2 (5, 6 and 8 km). The result is recorded below as D2a.

## D3 — Extent

The map covers the North Island, the South Island and Stewart Island/Rakiura. The Chatham Islands are an inset: the
same projection, moved by a fixed offset into empty ocean. Nothing crosses the inset frame (no roads, routes or
distances). There is no foreign land, so `owner == -2` is unused and `check` asserts that.

## D4 — Units

- state becomes **region**: the 16 regional council areas, plus the Chatham Islands as an unranked map entry.
- county becomes **territorial authority** (TA, 67).
- CBSA becomes the Stats NZ **functional urban area** (FUA).
- The capital is **Wellington**.
- The unit that lenses are spread over (TA, SA3 or SA2) is decided by measurement in M4, as D6a.

## D5 — Open questions from PORT_PLAN §10.2, resolved without stopping

1. **Host.** GitHub Pages project site `https://12oman.github.io/nzciv/`. This is `SITE_URL` and the social-card URL.
   Every asset path stays relative, so the site also works under any other path.
2. **Roads.** The NZTA SH_Network licence is not stated clearly, so roads come from Natural Earth (public domain), NZ
   subset, and rail from KiwiRail (CC BY 4.0). The source module has a switch for NZTA if its licence is confirmed later.
3. **ICNZ disaster costs.** Facts (event, year, insured cost) are used with attribution to the Insurance Council of
   New Zealand and a link. No prose is copied. If the page cannot be parsed, the series is left out.
4. **LIC and NZ Winegrowers tables.** Not used. Stats NZ Agricultural Production Statistics (CC BY 4.0) is the only
   farm source on the map.
5. **Bot-walled government files** (MBIE, Education Counts, MPI and others). Fetch them from the publisher first, with
   a normal client. If that fails, use a pinned Internet Archive snapshot of the same official file. The manifest records
   the snapshot URL and the original URL, and the Almanac says it is an archived copy. These are Crown CC BY 4.0
   files, so an archived copy is still the publisher's data.
6. **Ethnicity lenses.** Only the two the brief names: Māori descent and te reo Māori speakers. Both are aggregate,
   published Stats NZ census figures, and each carries a Māori data sovereignty caveat pointing to Te Kāhui Raraunga.
   There are no other ethnicity lenses in v1.
7. **Te reo names.** Use the official names as gazetted (LINZ NZ Gazetteer), with macrons and dual names (e.g.
   "Aoraki / Mount Cook"). Stats NZ area names are shown as Stats NZ publishes them. The Chathams inset label reads
   "Chatham Islands / Rēkohu"; Rēkohu is in common official use (e.g. the Chatham Islands Council) and is the
   Moriori name.
8. **Chathams GDP.** Stats NZ publishes no Chathams series, so it is null.
9. **City medians.** A median is shown only where Stats NZ publishes one for that geography. Medians are never averaged
   or recomputed from bands, so many FUA medians are null and say so.
10. **City growth.** Keyless and like for like: census 2023 ÷ census 2018 − 1 on 2023 SA2 boundaries, summed to the
    FUA. Stats NZ publishes 2018 and 2023 counts on the same 2023 SA2 boundaries. Region and nation growth use the
    same census basis, so every growth figure is one method. The subnational estimates (keyless, regions and TAs)
    give region `pop_series`. FUA `pop_series` needs `STATSNZ_ADE_KEY`; without it, it is null and NEEDS.md says so.
11. **Region abbreviations.** ISO 3166-2:NZ codes (AUK, BOP, CAN, CIT, GIS, HKB, MBH, MWT, NSN, NTL, OTA, STL, TAS,
    TKI, WGN, WKO, WTC).
12. **Small islands.** The 7-point majority rule stays. An island that wins no hex but whose area is at least 40% of a
    hex gets the hex nearest its centroid as land. The rule is written into `tables.water`.
13. **Commits.** Plain human register, no AI attribution lines or co-author trailers (the brief says so explicitly).

## D7 — Gold (GDP) at city level

Regional GDP by industry is apportioned to FUAs using Business Demography employee counts, by industry. The share of
region r and industry i that goes to an FUA is `GDP(r,i) × EC(FUA ∩ r, i) / EC(r, i)`, and the remainder is the
region's non-FUA rest. Every apportioned value is marked ≈ and the method is in the Almanac. `check` asserts that the
parts sum to the published regional total. Region-only Gold was rejected because it would leave Gold empty on every
city banner, rank and leaderboard.
