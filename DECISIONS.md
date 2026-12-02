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
9. **City medians.** A median is shown only where Stats NZ publishes one. Medians are never averaged or recomputed
   from bands. Stats NZ publishes no FUA medians, so a city shows its principal urban area's published median
   (labelled with that area and its share of the FUA's people) when that urban area holds at least 60% of the FUA's
   census population, and null otherwise (D8a; PORT_PLAN open question 9).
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

## D2a — Hex radius: R = 5 km (2026-12-02, M2)

**Decision.** `HEX_RADIUS_KM = 5.0` (`pipeline/build/world.py`). The world was built at R = 5, 6 and 8 km from the
same inputs (`NZCIV_HEX_R=<R> … build world --force`; the override is for trials only). Measurements (land = owner ≥ 0;
sizes of `web/data/world.json` as written, gzip level 9):

| | R = 5 km | R = 6 km | R = 8 km |
|---|---|---|---|
| land hexes | **4,081** | 2,840 | 1,589 |
| grid (cols × rows = cells) | 140 × 225 = 31,500 | 117 × 188 = 21,996 | 88 × 141 = 12,408 |
| world.json raw / gzip | 1,181 kB / 125 kB | 840 kB / 96 kB | 496 kB / 65 kB |
| relief: flat / hills / mountains / peaks | 1,027 / 1,651 / 1,380 / 23 | 601 / 1,225 / 1,000 / 14 | 256 / 701 / 621 / 11 |
| cover: pasture / evergreen forest / grassland / scrub / barren / urban / cropland / wetland / ice | 1,872 / 1,512 / 423 / 114 / 97 / 25 / 24 / 7 / 7 | 1,306 / 1,063 / 285 / 70 / 65 / 20 / 19 / 5 / 7 | 736 / 603 / 165 / 29 / 34 / 11 / 8 / 1 / 2 |
| water cells: ocean / coast / lake | 23,764 / 3,599 / 56 | 16,610 / 2,512 / 34 | 9,380 / 1,421 / 18 |
| smallest region | Nelson 6 | Nelson 3 | Nelson 2 |
| region hexes (CAN, OTA, STL, WKO, WTC, MWT, HKB, NTL, BOP, MBH, TAS, GIS, WGN, TKI, AUK, CIT, NSN) | 687, 481, 480, 369, 354, 339, 216, 198, 186, 163, 149, 130, 127, 110, 75, 11, 6 | 473, 325, 340, 263, 248, 235, 150, 140, 129, 118, 102, 91, 84, 78, 54, 7, 3 | 264, 185, 188, 142, 147, 133, 84, 73, 73, 61, 58, 50, 47, 42, 35, 5, 2 |
| lake hexes with the centre on the lake: Taupō / Wakatipu / Te Anau / Wānaka / Rotorua | 11 / 4 / 3 / 4 / 1 | 6 / 1 / 2 / 2 / 1 | 3 / 1 / 1 / 1 / 1 |
| Banks Peninsula box (172.6–173.15° E, 43.55–43.95° S): land / water hexes | 16 / 9 | 12 / 10 | 6 / 6 |
| Marlborough Sounds box (173.55–174.45° E, 40.75–41.35° S): land / water hexes | 33 / 44 | 26 / 34 | 12 / 21 |
| Chathams inset offset (dx, dy) | (−328.0, −0.7) km | (−337.6, −0.3) km | (−361.9, +0.5) km |

The raw numbers and the previews are in `out/nz/m2/` (`trial_<R>.json`, `preview_<R>.png`, `R<R>/world.json`; made
by `out/nz/m2/trial.py` and `out/nz/m2/make_preview.py`).

**Why.** R = 5 is the only trial radius inside the 3,000–4,500 land-hex target, and its world.json (1.18 MB raw,
125 kB gzip) is within the 1.5 MB / 350 kB budget. It keeps Nelson at 6 hexes, every named lake on the map with its
shape (Wakatipu keeps its length, Taupō its bulk), Banks Peninsula as a hilly peninsula off the plains (its
harbours, 2–3 km wide, are narrower than a hex and do not show), and the Marlborough Sounds as a broken coast. R = 6 falls under the target (2,840) and collapses Wakatipu to one hex; R = 8
is a performance fallback only. Not measured at M2 (no NZ lenses or browser port yet): lenses.json size, home-view
Rpx and frame time. They are measured when those land; if the home view misses 16 ms on the desktop the fallback is
R = 6, recorded as a new decision.

**Thresholds set at R = 5** (from the NZ distributions, `out/nz/m2/` analysis):

- **Relief** (std of the land samples of ETOPO 2022 15″ at stride 4, ≈ 25 per hex): hills ≥ 50 m, mountains ≥ 180 m
  or mean ≥ 900 m, peaks mean ≥ 1,700 m or a mountain hex whose top sample is ≥ 2,500 m. Medians of the std: Waikato
  basin 7 m, Southland plains 9 m, Canterbury Plains 15 m, Manawatū 22 m, Taranaki ring plain 38 m, Northland hill
  country 43 m, East Coast hill country 98 m, Ruahine 208 m, Tararua 210 m, Kaikōura ranges 249 m, Fiordland 319 m,
  Aoraki area 439 m. Result: the plains are flat (Waikato 23/23, Southland 17/18, Canterbury Plains 49/58, the rest
  foothills), Northland is mixed flat and hills, the East Coast hills, the ranges mountains, and the 23 peak hexes are
  the main divide around Aoraki / Mount Cook and Tasman (19, with the Arrowsmith and Two Thumb ranges), Mount Aspiring
  / Tititea (1), the Kaikōura peaks (2) and Ruapehu (1). Taranaki
  (top sample 2,208 m at this sampling) stays a mountain. The valley-floor easing is kept (141 hexes).
- **Urban**: LCDB 1 + 5 ≥ 30% of the hex's land. Developed share of the hex under each city's gazetteer point:
  Auckland 85%, Christchurch 74%, Dunedin 57%, Tauranga 46%, Lower Hutt 46%, Wellington 40%, Palmerston North 40%,
  Hamilton 33% (40% next door), Rotorua 30%; Hastings 29%, Gisborne 28%, Timaru 26%, Invercargill 25%; every town
  under 10,000 people 12% or less. 25 urban hexes at 30% (32 at 25%, 20 at 35%).
- **Lakes**: a hex ≥ 50% covered by LINZ lakes > 5 km² is lake, and each lake gets round(area / hex area) hexes (at
  least one from 40% of a hex), the ones it covers most. The plain majority rule lost narrow lakes (Ōhau, Rotoiti,
  Tarawera, Waikaremoana) and cut Wakatipu to a stub.
- **Chathams inset**: the frame is the islands' land plus 2 hex widths, moved by the smallest offset that puts it,
  plus 4 hex widths around it, inside the map over mainland-free sea deeper than 200 m. At R = 5 that is 328 km west,
  east of Banks Peninsula, frame [1069.7, 1194.6, 1161.0, 1315.1] km. `check` confirms 3 hexes of open ocean around
  it. Chatham Island itself is a ring around Te Whanga Lagoon, so at this radius it is 10 land hexes with the lagoon as
  sea, plus Pitt Island by the small-island rule.

**Cost.** Per-cell arrays are 3.0× the US map's (31,500 vs 10,530 cells), so every per-cell payload (lenses at M4)
grows by the same factor. Small urban SA2s and SA3s are often missed by the 7 sample points (SA3: 477 of 925 hit, SA2:
927 of 2,380); lenses must place unsampled units by their centre (gate D6, M4).

## D2b — M2 review fixes to the world build (2026-12-02)

The M2 review found the home view hard to read: too much land drawn as hills and mountains, no snow on the divide,
Taranaki without its cone, lakes cut to stubs, Fiordland without fiords, and Hamilton City credited to its rural
neighbours. Changes, all at R = 5 and written into world.json's rule text:

- **Relief**: hills from a spread of 75 m (was 50), mountains from 230 m (was 180) or a mean of 900 m. Result: flat
  1,493 / hills 1,404 / mountains 1,132 / peaks 25 (was 1,027 / 1,651 / 1,380 / 23). The lowlands read flatter
  (Taranaki 79 flat of 110, Waikato 228 of 368, Northland 155 of 198), and the North Island keeps only its roughest
  ranges as mountains (Manawatū-Whanganui 28, Hawke's Bay 29, Wellington 7, Gisborne 6, Bay of Plenty 5), while the
  South Island's ranges stay mountains (West Coast 214, Canterbury 283, Otago 187, Southland 202). The valley-floor
  easing rule is unchanged (it now eases 56 hexes).
- **Named summits** (`SUMMITS`): the hex under Aoraki / Mount Cook, Mount Aspiring / Tititea, Tapuae-o-Uenuku,
  Ruapehu and Taranaki Maunga is a peak with the published summit height in `elev_max`, and its land neighbours are at
  least mountains, because a 5 km hex average flattens an isolated cone. Heights are entered by hand.
- **Snow** is drawn from `elev_max` against a 2,000 m snow line (`web/js/terrain.js` `SNOW_LINE_M`; 141 hexes).
  LCDB's permanent snow and ice class stays the only source of the `ice` cover (7 hexes); the art does the rest.
- **Lakes**: any hex one lake covers at least 30% is lake too, so long lakes keep their arms (Wakatipu 8 hexes with its
  dog-leg, Tekapō 2). 67 lake hexes (was 56).
- **Sounds and fiords** (`SOUNDS`): 14 land hexes in Fiordland and the Marlborough Sounds become sea channels.
  Wellington Harbour is left out because its only candidate hex is Lower Hutt / Petone's urban hex.
- **TA minimum**: every TA gets at least min(3, max(1, round(land area / hex area))) land hexes. Hamilton City gets its
  CBD hex, and Kawerau (which had none), Napier and Porirua get one each.

Cost: land hexes fall from 4,081 to 4,054. Lakes and sound channels are wider than the real water, by design.

## D8 — M3 thresholds and calls (cities, regions, nation, yields; 2026-12-02)

The M3 builders (`pipeline/build/cities.py`, `regions.py`, `yields.py`, `growth.py`) re-tune every US-scale number.
Each one, with the reason:

- **Cities = all 55 FUA 2026**, no minimum population (the US code dropped small metros). The size classes are Stats
  NZ's own (TFUA 1–4 → `fua_class`), so the pipeline has no city tiers; the browser's tiers are PORT_PLAN §8.2.
- **Snapping a city to land**: within `ceil(40 km / (√3 R))` rings (`NEAREST_KM = 40`, 5 rings at R 5; was 8 rings of
  25 km hexes ≈ 350 km). Seven cities snap off a water cell (Nelson, New Plymouth, Napier, Whanganui, Motueka, Thames,
  Waiheke West: coastal centres whose gazetteer point sits in a coast hex). **Free cell**: 2 rings (≈ 17 km), unchanged;
  no two cities share a cell.
- **Footprint**: 4 of 7 samples, unchanged. Superseded in D8a: a sample in an SA2 split between FUAs is tested
  against the FUA polygons, and every cell is in one footprint. (Was: SA2 → FUA by the SA2's largest land part,
  which dropped big rural SA2s straddling an FUA edge; Gisborne had 3 hexes for 1,114 km² of land.)
- **Position fallbacks**: the FUA name as a gazetteer City/Town inside the FUA polygon (52 of 55); else the principal
  urban area's name (the largest Urban Rural area of the urban core: Kapiti Coast → Paraparaumu, Whitianga); else the
  footprint centroid (Waiheke West, whose name is no gazetteer place).
- **Counts** (population, employed, unemployed, workers by industry): an SA2 wholly inside one FUA counts with its
  SA2 value; an SA2 split between FUAs (177 of 2,396) with its SA1s. SA2 values are preferred because SA1 cells are
  far more often confidential (≈ 2,600 SA1s per industry). Confidential cells are left out of the sum, never replaced:
  2,124 SA1 cells across the 55 FUAs (none of them population; 38 of them employment). Every count carries
  `population_note` (≈, random rounding).
- **Growth cap** `MAX_GROWTH` = **0.40** (was 0.25 over the US 4-year PEP window). The census window is 5 years and
  Wānaka grew 28.4% (12,657 → 16,269) and Cromwell 24.5%; a 25% cap nulled a real figure. Range now +0.4% (Thames) …
  +28.4%; regions −5.4% (Chathams) … +10.3% (Tasman); nation +6.3%.
- **GDP year 2024**: the YE March 2025 release has regional totals for 2025 but industry detail only to 2024, and
  apportioning needs industries, so every GDP value (cities, regions, nation, `gdp_parts`) is YE March 2024. One year
  everywhere keeps the Gold ranks like for like. Cost: regional totals are one year older than the newest published.
- **GDP lines** (`gdp_industries`, 18 keys): the 17 lines of "Total All Industries" plus taxes. Apportioning at this
  level touches no CONFIDENTIAL cell (all 60 sit in sub-lines: primary/other manufacturing, forestry-mining/utilities),
  so `gdp_undisclosed` is null everywhere. Weights: Business Demography employee counts at **February 2024** (inside
  YE March 2024, the GDP year; corrected in D8a, which was February 2025) by SA2, summed over each line's ANZSIC06 codes (Agriculture = A01;
  forestry, fishing, mining and utilities = A02–A05 + B + D; Accommodation and food = H; J + R + S; …); an SA2 split
  between FUAs is shared by its SA1s' census population; owner-occupied property (no employees) by census population;
  taxes by the FUA's share of the region's industry total. Exact-sum largest remainder to NZD 0.1 m, the rest last, so
  Σ FUA parts + rest equals the published value exactly (check: 285 region × line values, worst gap 0.0 m). An FUA's
  `gdp` is the sum of its lines; the region's rest absorbs Stats NZ's own rounding residual (up to NZD 4 m).
- **Tasman and Nelson** (published as one series): split line by line with the same weights, Nelson last, so each line
  and the total add back to the published series exactly; both carry `gdp_estimated` (≈). YE March 2024: Tasman
  ≈ NZ$3.405 bn, Nelson ≈ NZ$4.217 bn (published together: NZ$7.622 bn).
- **Region labels**: font height clamped to `max(2.5 R, 6) .. 60` km = 12.5 .. 60 km at R 5 (was 14 .. 110 km).
  Canterbury gets 45 km, Otago 37 km; seven regions and the Chathams sit at the 12.5 km minimum (long, narrow or
  small at this hex size).
  Candidates are now compared to 0.1 km, not 1 km, because most NZ labels are under 20 km.
- **Region medians** are the published RC values (`median_basis` = Stats NZ's region name); the Chathams use RC 99
  (Area Outside Region). Region `pop_series` are the subnational estimates 2023–2026; the Chathams use TA 067.
- **Energy** stays null until resources.json maps MW types (M5); the code path (`energy_by_region`) is kept.
- **Not yet ported** builders (TAs, lenses, citizens, districts, resources, infrastructure, trade, defence, wonders,
  disasters) moved to `pipeline/build/_pending/`, which discovery does not import; lenses.json and resources.json are
  written by small placeholder builders so the files still exist and validate. sources.json cites only the sources
  an active builder reads (14), not the US sources kept for the pending builders.

## D8a — M3 review fixes (2026-12-02)

- **GDP weights are February 2024.** The first M3 build weighted the city GDP split by Business Demography employee
  counts at February 2025 and said that was the count nearest YE March 2024 and that the file only had 2025 and 2026.
  Both were wrong: the February 2026 file has every year 2000–2026, and February 2024 lies inside April 2023 – March
  2024 (February 2025 is 11 months after the GDP year). The source now also keeps the February 2024 employee counts
  of regions and SA2s (`ec_by_year`, `EXTRA_EC_YEARS`), and `cities.py` picks the February of the GDP year (it fails
  if the source does not carry it). NZ employees: 2,504,200 (Feb 2024), 2,451,000 (2025), 2,446,100 (2026). Every
  city GDP value moved a little (Hamilton NZ$18.88 bn → 19.11 bn, Te Puke 1.15 → 1.08 bn, Christchurch 42.69 →
  42.59 bn); the D7 sum check is still exact.
- **Footprints by point.** A cell's 7 samples vote for an FUA as before, but a sample in an SA2 that is split between
  FUAs (or lies partly outside every FUA: 177 SA2s) is tested against the FUA polygons themselves, so big rural SA2s
  that straddle an FUA's edge count where each point falls. Footprint area ÷ FUA land area is now 0.70–1.18 for all
  37 FUAs of 200 km² or more (was down to 0.17; Gisborne 3 → 19 hexes, 1.11; Hastings 13 → 20; Whanganui 4 → 9).
  FUAs under 200 km² are a few 65 km² hexes, so they land between 0.73 and 1.75, and Waihī (10 km², one hex) at 6.8.
  FUAs with no majority cell of their own fall from 19 to 4 (Tokoroa, Motueka, Ōtaki, Waihī); 7 footprints are one
  hex.
- **One footprint per cell.** A city's own banner cell joins its footprint and leaves any neighbour's majority
  footprint (one cell at M3, 15771); `check` fails on a cell in two footprints.
- **City medians** (settles PORT_PLAN open question 9): the principal urban area's published median only where that
  urban area holds at least 60% of the FUA's census population (`MEDIAN_MIN_SHARE`); `median_basis` names the urban
  area and its share ("urban core Hamilton (79% of the FUA's people)"). Five cities are null: Wellington (Wellington
  urban area 48% of the FUA), Hastings (just under 60%), Nelson 57%, Kaitāia 46%, Warkworth 46%. The UI says
  no published median covers most of the area.
- **Commuting caveat.** City GDP is counted where people work and population where they live, so GDP per person runs
  high in job centres (Queenstown, Wellington) and low in commuter towns (Huntly, Levin). `gdp_basis`, the Gold yield
  description and the Economy advisor say so. Employee counts are randomly rounded, so a small line can be 0 (≈ 0).
- **Growth is ≈** for cities (same rounded counts as population; the note says so and the UI marks it).
- **Region display names**: regions.json `full` is "Auckland Region" (Stats NZ's boundary name is plain "Auckland")
  and "Chatham Islands (Area Outside Region)"; world.json keeps the boundary names.
- **Urban-area size cut-off is 40,000** (`SIZE.urbanMin`, was 30,000 in PORT_PLAN §8.2): it picks exactly the 17 FUAs
  Stats NZ classes metropolitan or large regional (Gisborne 43.8 k is the smallest; Timaru 39.8 k is medium). The
  Explorer's presets read it ("100k+ people", "40k+").
- **Banners at the home view**: a plate that would collide is slid sideways, lifted one plate up, or hung below its
  city with a leader line before it is dropped, and avoids other banner cities' spots and region names when it can.
  All five (Auckland, Christchurch, Wellington, Hamilton, Tauranga) show at 1440 × 900 and 390 × 844
  (`app.bannerHits()`). The 14–24 Rpx floor is 8 k (was 15 k), so most small regional centres get a banner at middle
  zooms.
- **City art on built-up footprint hexes**: every footprint hex of an FUA of 50 k+ with at least 20% of its land
  developed is drawn as an extra city tile (was: one or two urban neighbours of Auckland only), and the City View
  counts the same hexes as built-up. Wellington: 1 → 5 built-up hexes (the Hutt Valley and Porirua are 21–29%
  developed per hex, under the world's 30% urban-cover rule, which is unchanged); Auckland 9, Christchurch 5.
- Not changed: the phone home view. The land box (the Chathams inset included) is 1,066 × 1,440 km, so fitting its
  width on a 390 px screen fills only about 505 of the 748 px of map height; filling the height would crop East Cape
  and Fiordland.

## D6a — Lens unit: SA3 (gate D6, 2026-12-02, M4)

**Decision.** Lenses are spread from **SA3 2026** areas (925), reading Stats NZ's published 2023 Census place
summaries per SA3 (`DEFAULT_UNIT = "SA3"` in `pipeline/build/lenses.py`; lenses.json `"unit": "SA3"` and
`unit_rule`; DATA_CONTRACTS lenses.json). The same 23 lenses were built at TA, SA3 and SA2 from the same inputs
(`NZCIV_LENS_UNIT=<unit> … build lenses --force`; the override is for trials only), on the R 5 world (4,054 land hexes).
Measurements (sizes of `web/data/lenses.json` as written, gzip level 9; density Σ = Σ density × hex land area, the
`check` formula, against the census usually resident total 4,993,923; neighbour Δ = mean absolute difference between
adjacent land hexes on the lens's colour scale, 0..1):

| | TA | **SA3** | SA2 |
|---|---|---|---|
| areas / hit by a hex sample / unsampled | 67 / 67 / 0 | 925 / 475 / **450** | 2,380 / 924 / 1,456 |
| people in unsampled areas (placed at their largest part's centroid hex) | 0 | 2,065,905 | 3,473,019 |
| areas not placed at all | 0 | 0 | 0 |
| lenses.json raw / gzip | 3,629 kB / 99 kB | 3,631 kB / 116 kB | 3,631 kB / 132 kB |
| density Σ vs census total | +0.022% | −0.016% | −0.002% |
| null share of land hexes, census lenses | 0% everywhere | 0% everywhere | rent, deprivation, internet, no_vehicle 4.6%; homeownership 0.5%; income 0.3%; te_reo, degree, active_travel 0.2% |
| null share, other lenses (all units) | wellbeing 0.3% (Chathams), dairy 0.2%, sheep 0.5% (suppressed TAs) | same | same |
| distinct income values on the map | 61 | 267 | 498 |
| neighbour Δ: income / te_reo / density / age / deprivation | 0.030 / 0.014 / 0.032 / 0.035 / 0.025 | 0.055 / 0.020 / 0.050 / 0.057 / 0.050 | 0.047 / 0.025 / 0.066 / 0.082 / 0.073 |

Shots of income, density and te reo Māori at the home view and over Auckland for each unit (1440 × 900, 0 console
messages) are in `out/nz/m4/d6/` (`<unit>-<lens>-<home|auckland>.png`); the final SA3 build's are in `out/nz/m4/final/`.

**Why SA3.** TA is too coarse: Auckland (1.66 M people) is one colour, the whole Hauraki Gulf and Waitākere fringe
included, and the Explorer already shows TA values (tas.json). SA2 is the finest, but at R 5 most SA2s are smaller
than a hex (1,456 of 2,380 are hit by no sample point and 70% of New Zealanders live in them), so the extra detail is
mostly averaged away inside urban hexes, while large, near-empty rural SA2s (Kaimanawa, Fiordland) carry suppressed
household medians and shares: four lenses reach 4.6% nulls, just under the 5% limit, and rural medians come from units
of a few hundred people (age neighbour Δ 0.082 vs 0.057: visibly speckled). SA3 keeps urban structure (Auckland's
income and density gradients show at the city zoom) with no nulls in any census lens, every published median coming
from an area of typically 2,700–7,300 people (interquartile range of SA3 populations; median 4,665), and a gzip payload of 116 kB. Cost: half the SA3s (the small urban
ones) are placed whole on the hex holding their centroid rather than spread, so a dense city hex can carry several
SA3s; the people still land exactly once (density Σ −0.016%).

**Other M4 lens calls.**

- **Medians are never averaged** (D5.9). A hex shows the published median of its *majority unit*: the unit with a
  published median that puts the most people in the hex (ties: more sample points). The v3 draft said "population-
  weighted mean of published medians"; DATA_CONTRACTS now says majority unit. `tests/test_lenses.py` asserts that
  every income value on the map is a value Stats NZ published for an SA3.
- **Shares** are the people-weighted mean of the units' published percentages (several are sums of published
  category percentages, each rounded to 0.1: overseas born = 8 regions, degree = 4 levels, active travel = 5 modes).
  Religion = (100 − no religion − object to answering) ÷ (100 − object to answering).
- **Deprivation** is an `int` decile 1–10: the median NZDep2023 decile of the hex's residents, from the published
  counts of residents by the decile of their SA1 (place summaries `nzdep`), each unit's counts taken in proportion to
  its people in the hex. Ordinal, never averaged as a number. tas.json uses the same rule per TA.
- **Wellbeing** is `pct` (a proportion), not `float`: NZHS K10 high/very high distress, latest pooled period, by region.
- **Dairy and sheep** are ≈ head per km² of *land*, not of pasture: the TA total (APS 2022) spread over the TA's hexes by
  their pasture share, so a hex with no pasture is ≈ 0 and the colour shows where the herds can be. The per-km²-of-
  pasture value would paint forest hexes the same colour as the farmland next to them.
- **Quakes** count GeoNet events of type `earthquake` only (the interim also keeps "outside of network interest",
  "other" and others), M ≥ 5 since 2000-01-01, both query boxes: 792 events. tas.json counts the epicentres inside each
  TA's full Stats NZ polygon (land plus 12 nmi sea): 279 of the 792 fall in a TA (Southland 55, Marlborough 29,
  Selwyn 23, Kaikōura 21, Hurunui 19).
- **Largest religion is Christian on every hex at SA3** (4,054 of 4,054). At SA3 only Matapihi-Kairua (Tauranga) has
  another largest affiliation (Māori religions), and its hex is outweighed; at SA2, 8 areas differ (Mount Roskill
  Nirvana and Donegal Park East: Hinduism; 5 Bay of Plenty SA2s: Māori religions). The lens is kept as the contract
  defines it; a "largest affiliation other than Christian" or "no religion vs affiliated" lens would say more, and is
  left as an M6 copy/design question rather than changed here.
- **Size.** lenses.json is 3.6 MB raw (116 kB gzip): under the 5 MB per-file cap but over the 2.5 MB wish. 87% of its
  bytes are the `null`s of the 27,446 water cells (23 lenses × 31,500 cells). web/data is now ≈ 5.3 MB, so the M5
  layers will push past the ≈ 6 MB budget unless lenses shrink. The fix is a shape change for the browser (values for
  land cells only, in `world.json` land order: ≈ 0.5–0.6 MB raw, estimated, not built), proposed for M7, not done here.

## D6b — M4 review fixes to the lenses and the TA table (2026-12-02, M4-fix)

Supersedes the D6a bullets on quakes and largest religion. DATA_CONTRACTS was edited first.

- **Quakes count GeoNet's own M ≥ 5 selection.** FDSN `format=text` prints magnitudes to one decimal, so the old
  `magnitude >= 5` test on the M ≥ 4 list let in 111 events of preferred magnitude 4.95–4.999 (e.g. 1858571 = 4.973).
  `geonet_quakes` now also fetches `minmagnitude=5` since 2000 for both boxes (the service filters on the unrounded
  value) and keeps it as the `m5` list; `lenses.quake_events` reads only that list and fails without it. 681
  earthquakes (was 792); 241 epicentres fall inside a TA's polygon (Southland 52, Marlborough 24, Kaikōura 20, Selwyn
  19, Hurunui 14). The Christchurch hex 21486 now reads 22 (was 28).
- **Wellington reads 0, and the rule stays** (25 km, M ≥ 5): the count is right for the rule, and widening it only for
  the capital would be a different lens. The note now says a 0 is not low seismic hazard (Wellington Fault, Hikurangi
  margin). A felt-shaking lens (M ≥ 4.5 or 50 km) is an M6 copy/design option.
- **largest_religion = the largest affiliation other than Christian.** Christian led all 4,054 land hexes and all 67
  TAs, so the lens drew one colour (and Christian blue read as sea). Same id, five categories (hindu, buddhist, islam,
  maori_religions, other), no grey or water-blue colour; the note says Christian is the largest affiliation everywhere
  and that the next one is often a fraction of a percent. Map: other 2,663 hexes, Māori religions 1,157, Hinduism 143,
  Buddhism 90, Islam 1; TAs: other 38, Māori religions 22, Hinduism 7. Name: "Largest non-Christian faith".
- **Ramps.** Every lens ramp's first stop has CIE L* ≥ 20 (checked by `lenses.check`), no ramp passes through neutral
  grey (median age moved off cividis), and `developed`, `quakes`, `dairy_density` and `sheep_density` use the new
  `sqrt` scale. Māori descent (plum to lilac) and te reo Māori (dark teal to pale lime) have their own ramps: the shared
  brown-to-peach ramp read as skin tones on a descent lens. The Māori descent emoji is 👪, not the native-forest 🌿.
- **No data is hatched.** Null land hexes are a cool grey (#5d636d) with a light diagonal hatch, and the legend shows a
  "no data" swatch whenever a lens has null land hexes. Advisor lenses defined only on urban areas opt out
  (`nulls: "outside"`): their other hexes are out of scope, not missing.
- **Māori data caveat as a field.** Māori data lenses and tas.json fields carry `maori_caveat` (also inside the note /
  description); the legend, tooltip (now the full caveat), Explorer and Culture advisor render the field rather than
  parsing the note. The Explorer shows the caveat above a table or chart that holds a Māori data column, and such a
  table has no rank numbers.
- **Forbidden geographies are grep-checked.** `pipeline/check.py` `check_forbidden_geographies` FAILs on rohe, marae,
  wāhi tapu/tūpuna, urupā, Treaty settlement, iwi affiliation/boundaries or IMPB in source ids, sources.json titles and
  used_for, and any `feat_type` / Wikidata class field of the interims and web data files (none found: 37 source ids,
  28 files). The NZ Health Survey zip cached in `data/raw/nzhs_regional/` is the publisher's bundle and also holds iwi
  Māori partnership board (IMPB) rows; `nzhs.process()` keeps only the "Regional council" rows, so no interim
  or web file holds them. That meets "no iwi-based data ingested": a raw cache is not ingestion. Stripping the cached
  copy would break its checksum against the publisher's file.
- **Household shares are household-weighted** (homeownership, internet, no car): each SA3's published household count
  (`families_households` H) × the share of its people in the hex; people again if a unit lacks a count.
- **Farm lenses** divide by the land of the hex's samples in TAs with a value, and a hex whose samples are mostly in
  suppressed TAs is null (dairy 0.4%, sheep 0.8% of land hexes, up from 0.2% / 0.5%). Before, a hex straddling a
  suppressed TA took only the known TA's head but divided it by all its land, so it read too low.
- **tas.json wording.** Fields read straight from one published value say "Stats NZ's published TA value"; deprivation,
  overseas_born, degree, religion and largest_religion say "derived from Stats NZ's published TA counts/percentages"
  (Stats NZ publishes no TA NZDep decile). NZDep2023 is credited to the University of Otago; its note says deciles (not
  shares) are approximate; the Prosperity advisor shows whole deciles and lists TAs alphabetically, without ranks.
- **unit_rule** now says SA3 2023 values are drawn on SA3 2026 polygons (Inlets Southland 62500 → 62501), and the
  median note says a city hex shows the median of the area with the most people in it.

## D9 — M5 layers (resources, infrastructure, trade, wonders, defence, citizens, districts, disasters, lens compaction; 2026-12-02)

Every builder below publishes its selection rules inside its file; the contract sections in `docs/DATA_CONTRACTS.md`
hold the detail. Integration build: `build --force` then `check` = 64 pass, 0 warn, 0 fail; 430 tests OK; web/data
2.6 MB on disk (≈ 393 kB gzip).

**Resources** (`resources.json`, 100 kB)
- Power sites: a site is the plant name without its unit/stage suffix, per type; letters stay separate (Ōhau A, B, C).
  Whareroa's cogeneration rows repeat one 68 MW figure per unit, so it is counted once. MW floors per site: hydro 30;
  geothermal, wind, solar, battery 20; gas 100; diesel 50; Huntly's coal/gas units always. 80 sites, 10,976 MW.
- Power positions are EA grid connection points (Network Supply Points), which can be km from the station (Cobb in
  Nelson City, Mahinerangi in Dunedin City, Ngāwhā at Kaikohe); 5 pinned from Wikidata (`seeds/ea_poc_pins.csv`);
  Junction Road (130 MW) has none and is left out (listed in `notes`).
- Minerals: coal mines ≥ 100,000 t/yr; gold = the mines NZP&M reports by mine (placer ≈ 1.1 t not mapped); ironsand
  value null (withheld); oil/gas value = permit area km², not production, never summed; Tui (ceased 2019) off the map.
  A summary value is null when the type is not additive **or every item's value is null** (`check.py` now counts
  numeric item values; an all-null type no longer compares null with a sum of 0).
- Offshore fields keep their true position and tie to the nearest Taranaki land hex within 120 km (the contract's
  15 km would have dropped Māui and Maari).
- Farm placement: the top N TAs per type each get icons on their K highest hexes (dairy, sheep, beef, plantation
  10×3; deer 8×3; kiwifruit 5×4; vineyard 6×4); kiwifruit/vineyard spread on LCDB class 33, plantation on class 71.
  The planned share-of-TA rule put 18 of 19 sheep icons in Dunedin City.
- New keys `notes` and `agri_rule`; units "MW", "tonnes/yr", "kg/yr", "km² permit area", "head", "ha". No fisheries
  type (no open landings-by-port source). regions.json `ENERGY_NOTE` takes its wording from
  `resources.energy_threshold_text()`.

**Infrastructure and trade** (`infrastructure.json` 56 kB, `trade.json` 13 kB)
- Roads: motorway = Natural Earth `type == "Major Highway"` (11 features, Auckland and Wellington); every other NE road
  is a state highway; the 25 unnumbered "Road" features are drawn as unnamed state highway; lowest SH number wins on a
  shared link.
- Ferry: Wellington–Picton only (the NE ferry route with an end within 15 km of each terminal), joined to the road and
  rail networks by a ≤ 2-ring walk; Foveaux Strait and Hauraki Gulf not drawn.
- Rail: KiwiRail `open`, `metro` and `unknown` sections drawn; `mothballed` and `heritage` excluded.
- Ports: the 22 NGA World Port Index NZ ports, NZ names with macrons (`wpi_name` keeps WPI's); tonnes/rank null without
  the optional seed. Airports: OurAirports scheduled-service airports (30); passengers only for AKL, CHC, ZQN, WLG
  (Stats NZ international travel Table 8, year ended September 2026; visitors + returning residents by Customs port).
- Trade: source `mot_freight` = National Freight Demand Study 2017/18 (Internet Archive snapshot 20210224185745; the
  publisher bot-walls). Its four 14×14 OD tables are checked against printed row/column totals and the 278.7 m t grand
  total. 14 zones, pairs ≥ 80 km apart, top 15 routes (40.6 m t; #1 Auckland–Waikato 7.8 m t). Commodity, tonne-km and
  value are null.

**Wonders** (`wonders.json`, 19 kB; 38 wonders)
- National parks: rows with `Section = S4_NATIONAL_PARK` (DOC NaPALIS), ranked by DOC's recorded area, placed at the
  pole of inaccessibility (snapped to land ≤ 2 rings); Fiordland's area is measured (≈). UNESCO flags keyed on NaPALIS
  id (Tongariro; Te Wāhipounamu for Fiordland, Mount Aspiring, Aoraki/Mount Cook, Westland Tai Poutini).
  Te Papa-Kura-o-Taranaki carries `formerly: "Egmont National Park"`. DOC's `Start_Date` is a record date and is not
  published.
- Great Walks: top 5 by total bednights 2023/24 (Abel Tasman, Kepler, Routeburn, Whanganui Journey, Milford; the last
  two differ by 80). Heaphy and Milford fall back to hut positions. DOC's own walk names are used.
- Universities: scripted source (Wikidata item JSON + Education Counts via the Internet Archive) instead of the planned
  seed; ranked by 2025 enrolment rounded to 5; enrolment null and listed by name if the file cannot be fetched.
- Heritage: 12 curated HNZPT Category 1 places, alphabetical, at most two per TA, each confirmed on its List page.
  Exclusions (in the SPARQL query and again in `process()`): wāhi tapu/wāhi tūpuna designations and any class or name
  that is a marae, meeting house, pā, kāinga, urupā, burial ground, cemetery, archaeological site, maunga or volcano;
  deliberately broad (it drops some harmless names too). Waitangi Treaty Grounds is List 6 (List 10001 is not
  Category 1); its extent includes Te Whare Rūnanga — open for owner review (NEEDS).

**Defence** (`defence.json`, 11 kB; small by design, D5.5)
- Tier comes from Business Demography O760 (Defence) employees, February 2026, in the site's SA2: major ≥ 1,000, base
  ≥ 250, else site (the plan's area thresholds need boundaries that are not open). The rule says it is the SA2 count,
  not the site's headcount.
- Encampment: an FUA holding a major or base site's SA2; fortress when O760 ≥ 3% of the FUA's employees, else garrison;
  naval when its Navy sites' SA2 counts outweigh the rest. The plan's 1% floor was dropped (Auckland, the Navy's only
  base, is 0.47%).
- 10 sites, including HQ NZDF (joint, Wikidata Q117120423). Waiouru from the Gazetteer (name_id 46476); Trentham from
  Wikidata Q7838503. Every site cites an AR2025/AR2026 page as evidence of use; Tekapo Military Camp is left out to
  keep the layer unpadded. No Waiouru training-area polygon (no open source).
- Personnel from the NZDF Annual Report 2026 (archive snapshot 20261023075959): 15,252 = 9,182 Regular + 3,184 Reserve
  + 2,886 civilian, with a `by_service` breakdown (`other` = 2,150 civilians outside the Services); `check` asserts the
  sum. Source ids are `nzdf_sites` (OurAirports and Wikidata are verification files inside it) and `nzdf_personnel`.
- Defence and wonders each carry a small local `Locator`; a shared `core/locate.py` is left for later.

**Citizens and districts** (`citizens.json` 102 kB, `districts.json` 69 kB, lazy)
- An SA2 split between FUAs is shared by SA1 census population (≈), as cities.json does for GDP. Row totals exclude
  "not elsewhere included"/residual answers; a row is null only when no cell is published; suppressed SA2s are left out
  of sums, never 0.
- Age bands 0–14, 15–34, 35–64, 65+; median age = Stats NZ's published median of the main urban area when it holds
  ≥ 60% of the FUA (D5.9), else null (5 cities, incl. Wellington). Commute excludes "did not go to work". Education:
  `school` = level 1–3 certificates + overseas secondary; `post_school` = level 4 certificate + level 5–6 diplomas.
  Birthplace: Australia is in `other_overseas`. `reliable` is false for the `small_regional` FUA class.
- Districts: `MIN_JOBS` 150, `SPECIALTY_JOBS` 600, plus an NZ `JOB_FLOOR` of 100 jobs under the 1% share test. All
  ANZSIC06 codes are checked against the interim (build fails if one is missing); O755 does not exist and is dropped;
  O753 local government is out of Government plaza; "Wine country" reads C121 (C1214 unpublished; caveat says so).
  The college-town fallback is dropped (Business Demography withholds nothing). Badge vocabulary as in the contract.

**Disasters** (`disasters.json`, 123 kB, lazy)
- NEMA declarations come from the live page (urllib is served; curl gets 403); archive fallback pinned to
  20260930100232. Emergencies stay a newest-first array with added `end`, `days`, `type`, `hazard`, `region_text`,
  `locality`, `whole_regions`, `tas`, `comment`, plus `emergency_summary`.
- Area rule (`area_rule` in the file): "Region", the region's name or a Group Area = whole region; national = every
  region (or those listed); a TA by full or short name (region-name collisions need "District"/"City"; "Queenstown" =
  Queenstown-Lakes; a ward named after its TA maps to it); single-TA regions name the TA; other wards stay at region
  level; the 2011 Canterbury national emergency is Canterbury only. A TA counts declarations covering any region it
  touches (COVID-19 covers all 67).
- Quakes reuse `lenses.QUAKE_RULE`; `largest` = top 10 since 2000 (earlier first on ties); `historic` = top 10 of
  GeoNet's M ≥ 6 list since 1900 (≈ before the 1960s); Chathams query box used. Volcano names use the LINZ official
  name (Whakaari / White Island, Mayor Island / Tūhua, Taupō); offshore vents snap to land ≤ 12 rings; Kermadecs null.
- ICNZ (facts only, D5.3): "Annual total" rows go to `annual_totals` and are never added to events; compare
  CPI-adjusted costs. The US `_pending/disasters.py` and `tests/test_county_lenses.py` were removed at integration.

**Lens compaction** (`lenses.json` 3,634 kB → 478 kB raw, 116 → 80 kB gzip)
- The D6a "M7 option" is brought forward: `values` hold one entry per NZ land cell (world.json `owner >= 0`) in cell
  order, published as `values_rule`; the browser expands once at load (`expandLensValues`, lenient with old files).
  `check` FAILs a file without `values_rule` or with any other length. Expanded values equal the M4 file on all 23
  lenses; the 23 lens screenshots are byte-identical. The DATA_CONTRACTS R table still shows the M4 size.

## D9a — M5 review fixes (2026-12-02, M5-fix)

Calls made while fixing the M5 review; the contract sections in `docs/DATA_CONTRACTS.md` carry the detail.

- **Power station positions** (supersedes D9 "Power positions are EA grid connection points"): a station more than
  about 5 km (one hex radius) from its grid connection point is pinned to its Wikidata P625 point in
  `pipeline/seeds/ea_poc_pins.csv` (new `plant_name` column = a station pin that overrides the connection point).
  19 stations pinned in M5-fix (the 12 the review found, plus Waipori 9.8 km, Waipipi 7.9 km, Tararua 5.7 km, Te Rere
  Hau 5.6 km, Mill Creek 5.5 km); the largest remaining offset is ≈ 4.8 km (Turitea), stated in the rule. Junction Road
  is no longer dropped: it takes McKee's Wikidata point (it stands beside McKee; ≈, said in the seed and the detail).
  The TA in a station's `detail` is now the TA holding the true point (polygons), so Coleridge reads Selwyn District.
  EMI's "Pirirpaua" is shown as Piripaua; "N units" became "N EA dispatch units"; all-caps operators keep acronyms
  (OMV).
- **Heritage**: List 6 Waitangi Treaty Grounds is dropped (it contains a recognised wāhi tapu and overlaps a recognised
  wāhi tūpuna; the open NEEDS question is closed). Replaced by List 4 Pompallier, Russell (Far North; still two per TA).
  `wikidata_hnzpt.verify()` now rejects any List entry whose text mentions a wāhi tapu or wāhi tūpuna, whatever its
  own class.
- **Wonder positions**: x/y is always the true point; only `cell` snaps to land (universities and heritage rule texts
  say so). University of Auckland and Rotorua Bath House no longer move ≈ 5 km.
- **Trade**: `MIN_KM` 80 → 60, so Waikato–Bay of Plenty (10.0 m t) is route #1; the rule now names any flow big enough
  for the list that is still dropped for distance (none). The app draws routes along their `path` (roads, rail, the
  Cook Strait ferry), so no route crosses open sea and routes on a shared corridor bundle.
- **Workplace counts by FUA** (supersedes D9 "An SA2 split between FUAs is shared by SA1 census population" for
  districts.json only): Business Demography jobs go whole to the SA2's main FUA (`sa2_main`), as defence.json already
  did. Palmerston North O760 is 3,000 in both files (was 3,489 in districts.json, Ōhakea shared in by residents).
  citizens.json (residents) keeps the population share.
- **Defence vocabulary** (D5.5 presence framing): defence.json city tiers `fortress`/`garrison` → `defence_town` /
  `presence` (labels "Defence town" / "Defence presence", in `city_tiers`); threshold key `town_share`; the
  districts.json `encampment` district is shown as "Defence base" (id kept for the art) and its badge id
  `militaristic` → `defence`. The defence builder check FAILs war words (fortress, garrison, fort, encampment,
  conquest, militaristic) in any text value. Headcounts are Stats NZ's graduated random rounding (to 10 under 1,000, to
  50 or 100 above), which the text now says; they are real counts, not curated estimates.
- **Medians below the 60% rule (D5.9 kept, open for revisit)**: cities.json `median_core` and citizens.json
  `age.median_core` carry the main urban area's own published median, which the UI shows labelled as that urban
  area's (Wellington urban area 48.2% of the FUA, Nelson 57.4%, Hastings 59.6%, Warkworth 46.1%, Kaitāia 46.0%);
  where nothing is published the UI says "not published at this level". Owner: D5.9's 60% could be lowered (Hastings
  is 59.6%) or replaced by this labelled display everywhere.
- **Airports**: OurAirports' scheduled flag is corrected by `SCHEDULED_FIX` (Ōtaki dropped; Kāpiti Coast added from
  the Sounds Air and Air Chathams timetables). Wānaka stays (flag kept; not verified against a timetable).
- **Ports**: WPI harbour size "S" is "small" (no longer a sentinel); Whangārei is placed at Northport, Marsden Point.
- **World**: forest cover split: id 2 "Native forest" (LCDB 54, 69), id 3 "Plantation forest" (71; was unused
  "Mixed forest"), id 1 "Deciduous hardwoods" (68); keys unchanged. Manukau Harbour's mouth is opened like the sounds
  (`SOUNDS` entry "Manukau Heads", 5 km, ≥ 30% sea). TA names take macrons where the official place name has them
  (Whangārei, Taupō, Whakatāne, Kaikōura, Kāpiti, Manawatū, Rangitīkei; `stats_name` keeps Stats NZ's spelling).
- **Lenses**: no ramp's low end is blue/teal (dairy, degrees, active travel, rent, age moved off the sea colours);
  deprivation and distress run light → dark saturated (higher is worse); Māori descent runs pale lilac → deep plum.
  New `sparse_rule`: census-area lens hexes under 1 resident/km² are drawn faded (rule text in the file and in
  `unit_rule`). "Active and public travel" → "Car-free commute", "Largest non-Christian faith" → "Top non-Christian
  faith". The largest-faith tooltip shows the Māori data caveat only on a Māori-religions hex (legend and panels keep
  it in full) — a narrowing of the DATA_CONTRACTS "caveat wherever values are shown" rule for that one category lens.
- **Home view**: banner floor 150 k → 100 k, so Dunedin is labelled (six metropolitan FUAs).
- **Licences**: MoT's CC BY 4.0 confirmed from the Internet Archive copy of its copyright statement (snapshot
  20260214061901); sources.json files fetched from the Internet Archive now also carry `original_url` and `snapshot`;
  resources.json lists every source per type (`types[].sources`) and in a top-level `sources`.

## D10 — M7 verification fixes and allow-lists (2026-12-02, M7-fix)

- **Gazetteer order**: `linz_gazetteer` sorts its interim by name id, and world.py picks a gazetteer point by category
  (a peak for `SUMMITS`, a bay for `SOUNDS`/`HARBOURS`), then lowest id. "Aoraki/Mount Cook" is both the summit (Hill)
  and the village (Town); the summit was chosen only because it was the later row.
- **Online rebuilds**: the byte-identical rebuild criterion applies to `--offline` from the same cache. An online run
  differs in provenance only (`sources.json` retrieval times, checksums and sizes of re-served files; `original_url`
  and `snapshot` when a publisher bot-walls and the Internet Archive copy is used). The vintage strings of
  universities, nzdf_personnel, nzhs_regional and mot_freight no longer add "(Internet Archive copy)", so the built
  data does not depend on the fetch path; sources.json still records it.
- **Sound hexes cut off from the sea** stay land (Breaksea Sound's Vancouver Arm, cell 25915, drew as an inland
  lake). Fiords and the Marlborough Sounds still read only as notches at R 5 km: drawing them as sub-hex coastline art
  is left for later (known limitation).
- **Search scope**: the 55 urban areas (FUAs) and 17 regions, with the region's other map name (the inset label
  "Chatham Islands / Rēkohu") and apostrophes dropped ("hawkes" finds Hawke's Bay). Localities (Paekākāriki), TAs and
  te reo alternates not in the data (Ōtautahi) are not indexed: the map has no selection for them, as usaciv searched
  only metros and states. `full` keeps Stats NZ's published FUA name ("Kapiti Coast functional urban area") beside
  the macronned display name (D5.7, `DISPLAY_NAMES` in cities.py).
- **Labels and banners**: banners now keep off the Chathams inset label (it is recorded with the region-name boxes)
  and out from under the minimap. Region names are still placed before banners, so at the home view a plate may sit
  on a region name (Bay of Plenty, Hawke's Bay) when every candidate spot costs something: known limitation.
- **Regional GDP estimates**: the Explorer marks Tasman's and Nelson's GDP and GDP per person with ≈ per row
  (`gdp_approx`), as the Economy advisor does.
- **Mapped power of 0 MW** (Gisborne, West Coast, Nelson, Marlborough, Chathams) is kept: the field is "Mapped power"
  (MW of mapped sites) with its note, and the Energy advisor lists these regions as "No mapped power station".
- **US-term grep allow-list** (M6/M7 "zero hits outside credits"): hits are allowed in (1) planning and contract
  docs (PORT_PLAN.md, PLAN.md, DECISIONS.md, docs/DATA_CONTRACTS.md); (2) rename tables and tests asserting that old
  US names are rejected; (3) code comments and docstrings recording usaciv lineage; (4) compatibility paths kept for
  the dev gallery's synthetic v2 worlds and older links: world.js reading a v2 world's `states` and `ref.fips`, and
  main.js `RETIRED_DATA` (usaciv file names answered with null and never requested). None is user-visible. The
  unused usaciv glyphs `m-marines` and `m-guard` were removed from icons.js.
- **Dev pages**: `web/dev/` (art gallery, trailer maker) and the `nzciv-source.zip` link are local-dev only under
  `pipeline serve`: the zip exists only in the package (dist/nzciv), and the dev pages are left out of it.
- **Package hygiene**: `package` leaves out git-ignored files and warns about untracked ones it ships.
- **Social card**: og-image is a JPEG (≈ 190 kB, was a 973 kB PNG).
