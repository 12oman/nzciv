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
