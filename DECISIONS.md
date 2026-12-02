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
