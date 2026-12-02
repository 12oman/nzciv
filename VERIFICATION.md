# nzciv: M7 verification

Date: 2026-12-02. Base commit `d6e421e` (Tick M6), plus the uncommitted M7 fixes recorded in DECISIONS.md D10.

## 1. Summary

This file records what was checked before calling the port finished (M7 Hardening), how, and with what result.

- **Gates:** `check` gives 64 pass, 0 warn, 0 fail. All 434 unit tests pass. `web/data` is 2,674,108 bytes (2.6 MB) over 15 files, and `nzciv.zip` is 5.0 MB.
- **Rebuild from publishers:** a fresh clone with no `data/` ran `pipeline all` online with no keys and no manual steps (26 min, 37 sources, 14 builders, exit 0). The map and game data were byte-identical to the committed files. Only provenance metadata differed.
- **Offline reproducibility:** `pipeline all --offline` reproduces `web/data` byte for byte. It does so with the network blocked, with any hash seed, and again after the M7 fixes (re-run for this file).
- **Fresh clone serving:** the site works from a fresh clone under the `/nzciv/` subpath, offline and with no keys. There were 0 console errors and 0 external requests.
- **Playwright:** 55 baseline shots plus 61 extension shots after the fixes, with 0 console entries. All 51 US baseline surfaces have an NZ equivalent.
- **Hand checks:** for 15 cities, population, growth and GDP match exactly. For 30 random hexes, region, TA, SA3, land cover and lenses match live publisher queries.
- **US-term grep:** `web/data` has 0 geographic US leftovers, and there are none in user-visible copy outside credits.
- **Honesty rules:** all pass.
- **Fixes:** the verifiers raised 25 minor issues and no blockers. 17 are fixed, 2 are partly fixed and 6 are not fixed, each with a recorded reason (D10).

The working tree holds the M7 fixes, and they are **not yet committed**. That includes the new `web/og-image.jpg` (untracked) and the deletion of `web/og-image.png`.

## 2. Gate results (re-run for this file, main repo, 2026-12-02)

### check

`PATH="$HOME/.local/bin:$PATH" uv run --frozen python -m pipeline check`

```
check: 64 pass, 0 warn, 0 fail
```

There are 0 WARN lines. The 14 NOTE lines are explained in §10.

### Tests

`uv run --frozen python -m unittest discover -s tests` ran **434 tests** in 2.9 s with result OK.

### Sizes

`du -sh web/data` gives **2.6M**. The total is 2,674,108 bytes raw and 385,247 bytes gzip -9 for all files together. The budget is about 6 MB, with no file over 5 MB.

| File | Raw (bytes) | gzip -9 (bytes) | Loaded |
|---|---:|---:|---|
| world.json | 1,182,220 | 126,179 | eager (D2 budget 1.5 MB raw / 350 kB gzip) |
| lenses.json | 478,772 | 78,912 | eager |
| sources.json | 254,722 | 45,786 | eager |
| cities.json | 157,108 | 19,074 | eager |
| disasters.json | 122,963 | 21,006 | lazy (budget 600 kB) |
| resources.json | 105,285 | 13,371 | eager |
| citizens.json | 102,133 | 17,455 | lazy |
| regions.json | 68,846 | 13,156 | eager |
| districts.json | 68,489 | 15,063 | lazy |
| infrastructure.json | 56,809 | 12,951 | eager |
| tas.json | 27,125 | 8,379 | eager |
| wonders.json | 19,480 | 5,372 | eager |
| trade.json | 12,990 | 3,615 | eager |
| defence.json | 11,703 | 3,719 | eager |
| nation.json | 5,463 | 1,880 | eager |

Every layer file apart from world.json and lenses.json is under 300 kB.

### Package

`uv run --frozen python -m pipeline package` builds `nzciv.zip`:
- 5.0 MB and 98 entries;
- it unzips to `nzciv/`, with 97 site files plus `nzciv-source.zip` (226 files, 4.0 MB);
- sha1 `4312a068…`.

I rebuilt it in a separate copy of the working tree and got the same sha1, so the build is deterministic. It has no `dev/` folder, which is intended. The source zip leaves out `data/raw`, `data/interim`, `out/`, `dist/`, `.env`, `CLAUDE.md`, `.venv`, `__pycache__` and `.git`. Compared with `git ls-files`, it leaves out only DECISIONS.md, PLAN.md and PORT_PLAN.md, as package.py says it should.

The package prints one warning: `web/og-image.jpg` is not tracked by git yet. That warning is new and is working as intended: `package` now leaves out git-ignored files and lists any untracked files it ships. Committing the file clears it.

Before the fixes the package was 6.6 MB. It shrank because the 973 kB `og-image.png`, which shipped twice, was replaced by a 189 kB JPEG.

## 3. Rebuild from publishers and offline reproducibility

### Online, fresh clone with no `data/` (at `d6e421e`)

`PATH="$HOME/.local/bin:$PATH" uv run --frozen python -m pipeline all` in a fresh `git clone`. There were no keys in the environment and no `.env` file.

| Result | Value |
|---|---|
| Exit code | 0 |
| Wall time | 1571 s (26 min). Fetching took about 26 min; process, build and check took about 45 s |
| check | 64 pass, 0 warn, 0 fail |
| `data/raw` downloaded | 473 MB (README says "about 470 MB") |
| Keys needed | none. The only key message was `LRIS_API_KEY not set`, so the keyless Eagle mirror was used, as NEEDS.md documents |
| Manual steps | none |

All 37 sources were fetched and processed, and all 14 builders ran. The slowest fetches were:
- ETOPO from NOAA ERDDAP: 784 s (9 chunks);
- LCDB from the keyless mirror: 440 s (274 pages, 171 MB);
- statsnz_boundaries: 97 s;
- census23: 72 s.

Four publisher fallbacks happened automatically, as designed (D5.5):
- **mot_freight:** publisher bot wall, so the Internet Archive copy was used.
- **nzhs_regional:** publisher bot wall, so the Internet Archive copy was used.
- **nzdf_personnel:** nzdf.mil.nz returned HTTP 502 three times, so the IA snapshot 20261023075959 was used.
- **nzpam_permits:** the official service was unreachable, so the NIWA mirror was used.

Education Counts (universities) answered directly this time, where the committed build had used the Internet Archive copy.

**Compared with the committed `web/data`:**
- **13 of 15 files were byte-identical:** world, nation, cities, citizens, defence, tas, disasters, districts, infrastructure, lenses, resources, regions and trade.
- **sources.json:** 530 differences, all of them provenance:
  - 461 retrieval timestamps;
  - 40 sha256 and 25 byte-count changes on files the publisher re-served with the same parsed content;
  - the universities xlsx came from the publisher URL instead of the IA copy (its sha256 is unchanged).
- **wonders.json:** one difference. The vintage string lost " (Internet Archive copy)".

No map or game value changed.

The interim files differed only in processing timestamps, with one exception: the LINZ gazetteer had the same 20,636 rows in a new order. That exposed an order dependence in world.py, issue 1, which is **now fixed**:
- the gazetteer interim is sorted by id;
- named-point lookups prefer a category, then the lowest id.

**Since fixed:** the vintage strings of universities, nzdf_personnel, nzhs_regional and mot_freight no longer carry the " (Internet Archive copy)" suffix. Because of that, `wonders.json`, `defence.json`, `trade.json` and `sources.json` no longer depend on the fetch path. `sources.json` still records `original_url` and `snapshot` whenever an archive copy is used. So an online rebuild now differs only in the `sources.json` provenance fields. README and D10 say that the byte-identical criterion applies to `--offline` from the same cache.

### Offline

| Run | Exit | Time | check | `web/data` compared with the tree's |
|---|---|---|---|---|
| `all --offline`, copy of `d6e421e` with its `data/` | 0 | 43 s | 64/0/0 | byte-identical (`diff -r` gives no output) |
| The same, with the network blocked by a macOS `sandbox-exec` profile and `PYTHONHASHSEED=987` | 0 | ~45 s | 64/0/0 | byte-identical |
| **Re-run for this file:** `all --offline` in a `cp -R` copy of the current (post-fix) tree, with `PYTHONHASHSEED=4242` | 0 | 36 s | 64/0/0 | **byte-identical** to the current `web/data` |

In every run all 14 builders really rebuilt (`[build] world` … `[build] wonders`, then `catalog`). The post-fix log shows the new sound rule: "14 land hexes made sea; 1 cut off from the sea left as land: [25915]".

The M7 exit criterion "`pipeline all --offline` reproduces byte-identical `web/data`" is **met**. Offline mode makes no network calls, and the output does not depend on the hash seed.

## 4. Fresh clone, offline, subpath serving (at `d6e421e`)

**Setup:**
- A fresh clone holds all 15 `web/data` files in git, so the site runs with no pipeline run, no network and no keys.
- The clone's `web/` was copied to `pages/nzciv/` and served with `python3 -m http.server`.
- Playwright drove it with a route that aborts every host other than 127.0.0.1.

| Check | Result |
|---|---|
| Requests to external hosts | 0 |
| Console errors or warnings / page errors | 0 / 0 |
| Failed requests / responses ≥ 400 | 0 / 0 (175 responses, 106 unique URLs, all under `/nzciv/`) |
| Data files loaded | all 15, including the lazy citizens, districts and disasters |
| Steps | Home, lens picker, Māori descent lens, Auckland City View, the council and all 10 advisors, all 6 map layers, all 8 Almanac pages, help, search "Taupo" (Taupō, Enter selects it), Share download (1600×900 PNG), `dev/art.html`, `dev/trailer.html` (ready, 1008 frames) |

**Subpath safety:**
- There are no root-absolute `src="/`, `href="/`, `fetch("/…")`, `import … from "/"` or `url(/` references, and no webfonts, `@import` or CDNs.
- Data is fetched as `data/${name}.json`, and extension CSS loads via `new URL(…, import.meta.url)`.
- The only absolute URLs are:
  - the social tags;
  - two outbound links;
  - the trailer's dev-only save receiver on 127.0.0.1, which is never requested on load.

**Tags:** `canonical`, `og:url`, `og:image` and `twitter:image` all use `https://12oman.github.io/nzciv/`, and so does `share.js` `SITE_URL`. **Since fixed:** og:image and twitter:image now point to `og-image.jpg`.

**Tracked files:** `git ls-files` lists 229 files. None are in `data/raw`, `data/interim`, `out/` or `dist/`. There is no `.env`, no `CLAUDE.md` (it is kept out by `.git/info/exclude`) and no raster.

**Served from the package:** the unzipped `nzciv.zip` served under `/nzciv/` gave 0 errors and 0 responses ≥ 400. `nzciv-source.zip` downloads from the help link. `dev/` returns 404 there, which is expected.

**Findings, now resolved:**
- README listed the dev pages at root paths, which 404 on Pages. Fixed: README now says `web/dev/…`, local only.
- README said the trailer was 30 s. Fixed: it now says 34 s (1008 frames at 30 fps).
- The source zip was built from the working tree. Fixed: git-ignored files are now dropped and untracked files trigger a warning.
- og-image was 973 kB. Fixed: it is now a 189 kB JPEG.

## 5. Playwright sweep and console errors

Setup: headless Chromium through `~/.nzciv-tools/pw`, served with `pipeline serve`. Desktop shots are 1440×900; mobile shots are 390×844 at 2× with touch. "Console entries" counts console errors and warnings, page errors, failed requests and HTTP ≥ 400.

| Run | Shots | Console entries |
|---|---:|---:|
| Baseline sweep, pre-fix (`out/nz/m7/sweep`, with 2 extra search queries) | 57 | 0 |
| Extension sweep, pre-fix (`out/nz/m7/sweep-extra`) | 61 | 0 |
| `dist/nzciv` served alone, 5 deep links | | 0 |
| **Baseline sweep, post-fix** (`out/nz/m7-fix/console.json`, rechecked for this file) | **55** | **0** |
| **Extension sweep, post-fix** (`out/nz/m7-fix/sweep-extra/console.json`, rechecked) | **61** | **0** |

The extension sweep covered:
- **City View:** opened for 10 cities by id. Each showed the correct header and all 7 tabs (Citizens, Districts, Economy, Workforce, Resources, Connections, Compare).
- **Search:** 17 queries. Macrons are ignored both ways:
  - Taupo and Taupō find Taupō;
  - Whangarei and Whangārei find Whangārei, and Enter selects city 2001;
  - Ōamaru and Oamaru find Oamaru;
  - Kapiti finds Kāpiti Coast;
  - WGN finds the Wellington region.
- **Search, since fixed:**
  - Rēkohu and Rekohu now find Chatham Islands;
  - Hawkes now finds Hawke's Bay.
- **Search, by design:** Paekākāriki and Otautahi still find nothing, because localities, TAs and alternate names not in the data are not indexed (D10).
- **`#region=` links:** abbreviations (WGN, wgn), codes (09, 9), names typed without macrons or apostrophes, the Chathams (CIT, 99) and STL all work. A nonsense value is ignored, and `#city=whangarei` resolves.
- **Share downloads:** home, the income lens and Wellington City View each gave a 1600×900 PNG with 1,272 to 2,965 distinct map colours. **Since fixed:** the home image now shows Rakiura / Stewart Island in full, with the Invercargill and Dunedin plates above their cities (`out/nz/m7-fix/sweep-extra/73-share-home-download.png`, checked by eye for this file).
- **Mobile:** 10 shots, 0 errors.
- **Keyboard:** `?` opens help and Esc closes it; `/` and Ctrl-K focus search; L cycles lenses.
- **Light theme:** it exists only on `dev/art.html`, as in the US build.
- **Trailer page:** **since fixed**, it now draws the koru medallion instead of the US star (`77-trailer.png`).

## 6. Parity with the US baseline

All 51 surfaces in `out/baseline/` have an NZ equivalent. Every difference follows a documented decision.

| Surface | Status | Intentional difference and why |
|---|---|---|
| Home map | match | Adds the Chatham Islands inset (D5.7) |
| Zoom 1/2/3 | match | Auckland instead of New York |
| Lens: density, age, overseas-born (foreign-born), degree (bachelors), internet (broadband), homeownership, forest/farmland/developed, religion (faith) | match | Renamed for NZ census terms |
| Lens: income | match | NZD, by SA3 |
| Lens: home value → rent | intentional | No open home-value source (PORT_PLAN line 391) |
| Lens: poverty → deprivation | intentional | NZDep2023 is the NZ measure |
| Lens: commute → active travel, no vehicle | intentional | Follows the NZ census travel questions |
| Lens: uninsured | dropped | No NZ census question (PORT_PLAN line 486) |
| Lens: veterans | dropped | No NZ census question (PORT_PLAN line 486) |
| Lens: faith tradition → largest religion | intentional | Shows the top non-Christian faith, because Christian leads everywhere |
| Lens: amenities → wellbeing ("Distress") | intentional | NZ Health Survey K10, by region |
| Lens: disasters → quakes | intentional | GeoNet M ≥ 5 (PORT_PLAN line 481) |
| NZ-only lenses: Māori descent, te reo, native forest, dairy, sheep | intentional | D5.6. The Māori data lenses carry the Te Kāhui Raraunga caveat |
| City panel, City View ×3 | match | Auckland, Christchurch and Wellington, plus 10 more in the extension sweep |
| State panel → region panel | match | `#region=` |
| Advisor council, 10 advisors | match | Military is renamed defence |
| Almanac | match | The last page is a new Credits page (US: Sources) |
| Help, search, lens picker, yield report | match | NZ groups and macron-insensitive search |
| Share popover and download | match | Home image crop fixed in M7 |
| Map layers | match | Defence replaces military |
| Mobile home, mobile City View | match | |
| Dev art page | match | Light theme only here, as in the US build |
| Trailer | match | Not in the US baseline. The ★ emblem was replaced by the koru in M7 |

## 7. Hand checks

The primary sources were fetched fresh on 2026-12-02:
- Stats NZ 2023 Census SA1 and SA2 services;
- the MB2026 higher geographies;
- the place-summaries export;
- RGDP YE March 2025 and Business Demography;
- the LINZ gazetteer;
- ETOPO 2022 15″;
- LCDB point queries.

The scripts are in `out/nz/m7/handcheck/scripts/`. These checks ran on the pre-fix data. The fixes did not touch cities.json. In world.json they changed one cell (25915), and they added one land hex to lenses.json. None of the 30 sampled hexes is cell 25915.

### 15 cities

| City | App pop | Rebuild | Δ | Growth app / rebuild | Pos err (m) | Income / rent vs published | Region |
|---|---:|---:|---:|---|---:|---|---|
| Auckland | 1,638,534 | 1,638,534 | 0 | 5.60 / 5.60% | 33 | 117,300 / 540 ✓ | AUK, WKO ✓ |
| Wellington | 418,455 | 418,455 | 0 | 1.95 / 1.95% | 16 | null (60% rule); core 134,500 / 560 ✓ | WGN ✓ |
| Christchurch | 523,833 | 523,833 | 0 | 9.70 / 9.70% | 36 | 90,600 / 416 ✓ | CAN ✓ |
| Hamilton | 219,882 | 219,882 | 0 | 8.65 / 8.65% | 30 | 96,500 / 465 ✓ | WKO ✓ |
| Tauranga | 175,755 | 175,755 | 0 | 11.95 / 11.95% | 42 | 95,400 / 550 ✓ | BOP ✓ |
| Dunedin | 129,591 | 129,591 | 0 | 2.26 / 2.26% | 50 | 80,300 / 400 ✓ | OTA ✓ |
| Palmerston North | 98,049 | 98,049 | 0 | 3.71 / 3.71% | 28 | 88,300 / 400 ✓ | MWT ✓ |
| Napier | 68,184 | 68,184 | 0 | 3.71 / 3.71% | 50 | 83,400 / 400 ✓ | HKB ✓ |
| Hastings | 80,040 | 80,040 | 0 | 5.65 / 5.65% | 66 | null (59.6%); core 85,200 / 385 ✓ | HKB ✓ |
| Nelson | 85,857 | 85,857 | 0 | 7.03 / 7.03% | 25 | null (57.3%); core 81,600 / 430 ✓ | NSN, TAS ✓ |
| Rotorua | 69,528 | 69,528 | 0 | 2.94 / 2.94% | 48 | 84,400 / 420 ✓ | BOP, WKO ✓ |
| New Plymouth | 85,038 | 85,038 | 0 | 7.75 / 7.75% | 51 | 85,100 / 400 ✓ | TKI ✓ |
| Whangārei | 82,311 | 82,311 | 0 | 4.81 / 4.81% | 24 | 75,000 / 410 ✓ | NTL ✓ |
| Invercargill | 56,358 | 56,358 | 0 | 2.72 / 2.72% | 40 | 79,100 / 350 ✓ | STL ✓ |
| Queenstown | 29,892 | 29,892 | 0 | 19.44 / 19.44% | 11 | 134,200 / 616 ✓ | OTA ✓ |

How to read the table:
- **Rebuild:** uses the contract's SA2/SA1 hybrid. A pure SA1 sum is within ±0.05%.
- **Position error:** the inverse projection of the app's x/y, compared with the gazetteer City or Town point. The error comes from storing x/y to 0.1 km.
- **Regions:** the `regions[]` order matches MB2026 population for all 55 cities.
- **Nelson's share:** shown as 0.574 against 0.573 recomputed. That is a basis difference: the app uses census area counts, the recompute uses the place-summary count. It cannot change the 60% rule outcome (issue 21, no change).

| GDP (independent recompute) | App | Recomputed | Δ | Worst line |
|---|---:|---:|---:|---|
| Christchurch | $42.594 bn | $42.594 bn | 0.00% | 0.0% |
| Dunedin | $8.758 bn | $8.758 bn | 0.00% | 0.0% |
| Queenstown | $3.207 bn | $3.207 bn | 0.00% | farming 0.3% |

### 30 random land hexes (seed 20261202)

The per-hex table is in `out/nz/m7/handcheck/hexes_table.md`.

| Check | Pass | Size of error |
|---|---|---|
| Region (REGC 2025), live meshblock point query | 30/30 | none |
| TA (2026) | 30/30 | none |
| SA3 at the hex centre | 30/30 | none |
| Elevation vs ETOPO 15″ land mean | 30/30 | 0–45 m (largest: cell 26196, 451 vs 496 m) |
| Relief class | 28/30 at 15″; 30/30 under the documented stride-4 rule | Cell 4133: app Flat vs Hills. Cell 25775: app Hills vs Mountains |
| Dominant land cover | 30/30 after a dense re-check | 5 first-pass mismatches at 19 points were sampling noise. A 255-point lattice matches within ±4 pp |
| Income lens median | 30/30 | It is the published SA3 median of a unit sampled in the hex |
| Age lens median | 30/30 | as for income |
| Degree lens share | 30/30 | at most 2.7 pp from the sample-weighted published mean |

Relief, issue 19, is **partly fixed**: the Flat and Hills rule texts now mention the ≈1.85 km sample spacing and the valley-floor easing. The sampling itself was not changed, because that would retune every threshold (D2a/D2b).

### Visual recognisability

**Clearly recognisable:**
- Northland, Coromandel, East Cape and the Taranaki cone;
- Cook Strait (with the ferry route), Banks Peninsula and the Southern Alps;
- Stewart Island and the Canterbury Plains;
- Lakes Taupō, Wakatipu, Te Anau, and Wānaka with Hāwea;
- Lake Rotorua, though only weakly: it is 2 hexes, partly under the city banner. No change is needed.

**Partly recognisable:**
- **Fiordland:** it reads by its forest, mountains and lakes, but the fiords barely show.
- **Marlborough Sounds:** at the home zoom they look like a blob.

Both are known limitations at R 5 km (D10).

**Since fixed:** an isolated enclosed sea hex in Fiordland (cell 25915, Vancouver Arm) drew as a round lake. It now stays land, because sound hexes with no water link to the open sea are no longer made sea.

## 8. US-term grep

**Scope:**
- All 221 tracked text files at `d6e421e`, including `web/data`.
- A case-insensitive, word-boundary regex for: state(s), county/counties, FIPS, CBSA, Census Bureau, USD, US$, United States, America, metro(s), mile(s), acre(s), Interstate, usaciv, karpathy, BEA, BLS, ACS, QCEW, FEMA, NOAA, NPS and DoD.
- Outputs are in `out/nz/m7/vocab/`.

| Class | Count | Allowed? |
|---|---:|---|
| Credits and attribution (LICENSE, README, help, Almanac, trailer, share credit; NOAA for ETOPO) | 51 | yes |
| Generic English, code identifiers or NZ terms (the app `state` object; NZ state highway; NEMA "state of local emergency"; Bowen State Building; KiwiRail metro status; 12 nautical miles; "the Americas") | 513 | yes |
| Port-history docs and negative tests (PORT_PLAN 98, DATA_CONTRACTS about 45, DECISIONS 6, tests 16) | 173 | yes (D10 allow-list) |
| Dev comments recording usaciv lineage | 51 | yes (D10 allow-list) |
| Compatibility code (world.js v2 `states`/`fips`; main.js `RETIRED_DATA`) | 9 | yes (D10 allow-list) |
| **Total** | **797** | |

**Results:**
- `web/data` has **0** geographic leftovers.
- No JSON key matches state, county, fips, cbsa, usd, metro, mile, acre or geoid. The only match is `real_estate`, a false positive.
- There are no hits for Census Bureau, US$, United States, Interstate or DoD anywhere.
- User-visible copy has **0** leftovers outside credits.

**Since fixed:**
- The unused `m-marines` and `m-guard` glyphs were removed from `icons.js`.
- D10 now defines the allow-list behind "zero hits outside credits".

**Re-grep for this file (post-fix):**
- `web/data`, `web/index.html` and `web/js` give only the allow-listed compatibility hits (`counties` ×2 in main.js; `fips`/`FIPS` ×3 in world.js).
- `m-marines` and `m-guard` give 0 hits.

## 9. Honesty rules

| Rule | Result |
|---|---|
| Every lens has a note and a source | PASS: 23 of 23, and every source id resolves in sources.json |
| ≈ on apportioned GDP | PASS: banners, info panel, city and region panels, yield report, City View, Economy advisor and Explorer FUA columns. **Since fixed:** the Explorer region table now marks Tasman's and Nelson's GDP and GDP per person (cells and tooltips) with ≈ via `gdp_approx`. Not done: scatter-axis labels, which are formatted per axis, not per row |
| Missing data is null, never 0 | PASS: every field that holds both null and 0 is a documented real zero (quakes, LCDB shares, APS hexes with no pasture), and APS sentinels map to null. The regional "Mapped power" 0 MW for 5 regions is kept with its note, and the Energy advisor lists those regions as "No mapped power station" (D10) |
| Selection rules published in the data | PASS: resources, wonders, defence, districts, citizens, infrastructure, trade, disasters, world tables and lenses. The water-table rule text now covers the cut-off sound rule |
| Māori data caveat names Te Kāhui Raraunga | PASS: lenses.json, tas.json fields, pedia.js, README; lenses.js shows it in full |
| About: not-mapped list and no conquest mechanics | PASS: pedia.js and README list iwi rohe, iwi affiliation, marae, wāhi tapu/tūpuna, urupā, Treaty settlement areas and IMPB areas as deliberately not mapped |
| No Māori data geographies in sources | PASS: a check line on 37 source ids and 52 data files |
| NZ English | PASS: US spellings appear only in CSS, identifiers, JSON keys or proper nouns. Displayed names are "Harbour" and "Theatre square" |
| Credits to Karpathy and usaciv | PASS: README, help and Almanac. LICENSE keeps both copyright lines |

## 10. WARNs and NOTEs explained

There are **0 WARN** and **0 FAIL** lines, here and in every verification run. The 14 NOTE lines are all informational:

| NOTE | Explanation |
|---|---|
| world.json ta: 132 land cells outside their TA's main region | 7 TAs span regions (for example Taupō and Rotorua), so their cells legitimately sit in two regions. The tas check passes |
| City footprints (Auckland 51 … 7 one-hex cities) | Informational: the footprint sizes |
| Cities null yields: none | Every city has every yield |
| Cities growth 2018→2023: 55 of 55, +0.4% … +28.4% | Every city has a rate (D5.10) |
| Regions null yields: {'gold': 1} | Chatham Islands: Stats NZ publishes no GDP for it, so gold is null, not 0. It is unranked (16 ranked regions) |
| Regions growth: 17 of 17, −5.4% … +10.3% | Every region has a rate |
| sa3 coverage 473/925, sa2 coverage 922/2380 | An input to gate D6: many small urban SA3s and SA2s share a 5 km hex. Lenses are at SA3 with sampling by centroid, and 0 areas are left unplaced |
| Citizens: cities with a null row, all 0 | Every city has published workforce, age, commute, education and nativity rows |
| Districts: cities per district | Informational. `harbor` and `theater_square` are internal ids; the displayed names are "Harbour" and "Theatre square" |
| Districts: city types | Informational |
| Infrastructure: airports by hub, international 4, regional 26 | Informational |
| Lenses: largest_religion distribution (islam 1) | Informational: one hex where Islam is the top non-Christian faith |
| Wonders: Fiordland area measured from the outline (≈) | The park area is computed, not published, and is marked ≈ |

## 11. Known limitations and what a second run should do

**Known limitations (recorded in D10 unless noted):**
1. Fiords and the Marlborough Sounds read only as notches at R 5 km. Fixing that needs sub-hex coastline art, which would be a new renderer feature.
2. At the home view, the Bay of Plenty and Hawke's Bay region names can still sit under city plates. Region names are drawn before banners, and changing that would mean reordering the render passes. The Chathams label and the minimap collisions are fixed.
3. Search covers the 55 urban areas and 17 regions only. Localities, TAs and te reo alternates that are not in the data (Paekākāriki, Ōtautahi) are not indexed.
4. The search `full` text keeps Stats NZ's "Kapiti Coast" spelling beside the macronned display name "Kāpiti Coast" (D5.7).
5. The `nzciv-source.zip` link returns 404 under `pipeline serve`. The zip exists only in the package.
6. Relief under-reads in 2 of 30 sampled hexes because of the documented stride-4 sampling. Only the rule text was changed.
7. Online rebuilds differ from the committed files in `sources.json` provenance (timestamps, re-served checksums, archive or direct URL). Byte-identity holds for `--offline` from the same cache.
8. Four sources depend on Internet Archive copies or a mirror when publishers bot-wall or fail (D5.5). A removed snapshot would need a manual seed (NEEDS.md).
9. US compatibility paths (v2 `states`/`fips` in world.js, and `RETIRED_DATA`) still ship. They are allow-listed and are not user-visible.

**A second verification run should:**
1. Commit the M7 fixes, including `web/og-image.jpg` and the deletion of `og-image.png`. Then re-run the package and confirm that the untracked-file warning is gone.
2. Repeat the fresh-clone online `pipeline all` at the new commit. Confirm that the only differences from the committed files are in `sources.json` provenance; wonders, defence and trade should now be identical.
3. Repeat the subpath serve test from a fresh clone of the new commit, now that og-image and the trailer changed.
4. Re-run the baseline sweep with `--extra-query Taupo --extra-query Taupō` (57 shots), so the counts compare directly with the pre-fix run.
5. Re-run the 30-hex check with a new seed, and include cell 25915 and its neighbours.
6. Re-run the US-term scan against the committed tree, apply the D10 allow-list mechanically, and report a single "outside allow-list" count, which should be 0.
