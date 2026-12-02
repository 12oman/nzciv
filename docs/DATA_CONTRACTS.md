# Data contracts (v3)

The pipeline (Python) and the browser (web/js) agree on these files in `web/data/`. Change a contract here first, then on
both sides. All coordinates are **map km**: Albers equal-area (NZ parameters, see world.json `projection`), origin
top-left, y **down** (see `pipeline/core/geo.py`). Per-cell arrays have length `grid.cols * grid.rows`, with index
`row * cols + col` (pointy-top, odd-r layout, see `pipeline/core/hexgrid.py` ⇄ `web/js/hex.js`). `null` always means
"no data". Never write `0` as a stand-in for "unknown".

v3 is the Aotearoa New Zealand contract (nzciv, a port of usaciv by Andrej Karpathy). The plan behind it is
`PORT_PLAN.md` §2, §5 and §6; the calls already made are in `DECISIONS.md`. Anything not yet decided is marked
**TBD (gate …)** or **TBD (M…)**: fill it in here when it is decided, then build both sides. As of M6 nothing is TBD:
every gate is decided and this document matches the built `web/data` files.

## Hex radius

**R = 5 km** (gate D2, decided in M2; DECISIONS D2a). `R` below always means this number. The trial builds are
reproducible with `NZCIV_HEX_R=<R> uv run --frozen python -m pipeline build world --force` (the override is for
trials only; the constant is `HEX_RADIUS_KM` in `pipeline/build/world.py`).

Measured on the M2 build (2026-12-02). lenses.json, home-view Rpx and frame time could not be measured yet (no NZ
lenses or browser port at M2); they are re-measured at M4 and in the browser M2 work.

| R | land hexes | grid (cols × rows) | world.json raw / gzip | lenses.json raw / gzip | smallest region (Nelson) hexes | home Rpx 1440 × 900 / 390 × 844 | home frame (ms) |
|---|---|---|---|---|---|---|---|
| **5 km** | **4,081** | 140 × 225 (31,500 cells) | 1,181 kB / 125 kB | 3,631 kB / 116 kB (M4, 23 lenses, unit SA3); 479 kB / 79 kB from M5 (land cells only) | 6 | not measured | not measured |
| 6 km | 2,840 | 117 × 188 (21,996 cells) | 840 kB / 96 kB | not built (M4) | 3 | not measured | not measured |
| 8 km | 1,589 | 88 × 141 (12,408 cells) | 496 kB / 65 kB | not built (M4) | 2 | not measured | not measured |

Why R = 5 km: it is the only trial radius inside the 3,000–4,500 land-hex target (4,081), and world.json stays under
the 1.5 MB raw / 350 kB gzip budget (1,181 kB / 125 kB). Nelson keeps 6 hexes (3 at R 6, 2 at R 8), the narrow lakes
keep their shape (lake hexes touching each lake: Wakatipu 5, Te Anau 5, Taupō 12, Pukaki 3, Rotorua 1), Banks Peninsula is 16 land hexes
(its harbours are narrower than a hex), and the Marlborough Sounds still read as a broken coast. R 6 drops under the target (2,840) and
shrinks Wakatipu to a single hex; R 8 is a performance fallback only. Per-cell arrays are 3.0× the US map's
(31,500 vs 10,530 cells); a gzip payload of 125 kB leaves room for the M4 lens payload. The full measurements are in
DECISIONS D2a.

After the M2 review fixes (DECISIONS D2b: lake arms, sound and fiord channels, retuned relief, named summits, TA
minimum) the R 5 build has **4,054** land hexes (relief flat 1,493 / hills 1,404 / mountains 1,132 / peaks 25), 67
lake hexes, Nelson 6, and world.json is 1,181 kB raw / 126 kB gzip. The current build (M5) has **4,053** land hexes
(hills 1,403; the rest as above), 67 lake hexes and 25 urban hexes; world.json is 1,182 kB raw / 126 kB gzip.

## Units of geography

| Concept (usaciv) | nzciv | Code | Where |
|---|---|---|---|
| state | **region**: the 16 regions of Stats NZ Regional Council 2025, plus the Chatham Islands as an unranked 17th map entry | `code` = REGC 2-digit (`"01"`…`"18"`, `"99"` for the Chathams); `abbr` = ISO 3166-2:NZ suffix (`AUK`, `BOP`, `CAN`, `CIT`, `GIS`, `HKB`, `MBH`, `MWT`, `NSN`, `NTL`, `OTA`, `STL`, `TAS`, `TKI`, `WGN`, `WKO`, `WTC`) | world.json `regions`, `owner`; regions.json |
| county | **territorial authority (TA)**: 67, including the Chatham Islands Territory; Auckland is one TA (076) | `code` = TA 3-digit (`"001"`…`"076"`); Stats NZ's 999 (area outside TA) is not used | world.json `tas`, `ta`; tas.json |
| (lens spreading unit: county) | **lens unit**: the unit lens values are spread from: **SA3 2026** (925 areas; gate D6, decided in M4, DECISIONS D6a) | the unit's Stats NZ code | `_world.unit_samples`; lenses.json `unit` (`"SA3"`) |
| CBSA (metro/micro) | **functional urban area (FUA 2026)**: 55, in four classes | `id` = 4-digit FUA2026 code (`"1001"` Auckland … `"4024"`) | cities.json |
| national capital (Washington) | **Wellington** (FUA `"1004"`) | | cities.json `capital` |
| foreign land (Canada, Mexico) | none (`owner == -2` reserved, unused) | | world.json `owner` |

* **Regions** are administrative colours, not civilisations: no copy or field says "claim", "conquer" or "territory
  taken". Names are the place names without "Region" ("Northland", "Waikato", "Manawatū-Whanganui", "Hawke's Bay"), so
  labels fit; Stats NZ's official name ("Northland Region") goes in `full`. The Chathams entry is
  `{code: "99", abbr: "CIT", name: "Chatham Islands", ranked: false}` (Stats NZ files it as region 99, "Area Outside
  Region"). It is on the map (in the inset) but is never ranked among the regions, and its GDP is null (DECISIONS D5.8).
* **TAs may span regions** (Taupō, Rangitīkei, Waitomo, Tararua, Waitaki and others). A TA does not have to sit in its
  cell's owner region; tas.json records every region it touches (`regions`) and its largest part (`region`).
* **FUA classes** (Stats NZ TFUA2026): `fua_class` is one of `metropolitan` (TFUA 1 "Metropolitan area", 6 FUAs),
  `large_regional` (2 "Large regional centre", 11), `medium_regional` (3 "Medium regional centre", 15) or
  `small_regional` (4 "Small regional centre", 23). `fua_class_name` carries Stats NZ's exact class name. TFUA 9
  ("Outside FUA") is not a city.
* Names are the official names, with macrons, as the source publishes them (LINZ NZ Gazetteer for places, with dual
  names such as "Aoraki / Mount Cook"; Stats NZ area names exactly as Stats NZ publishes them, even where it drops a
  macron, e.g. "Whangarei District"). `check` compares names in regions, TAs and cities with the source strings.
  Exception (M6-fix): cities.json `name` takes a display name from `DISPLAY_NAMES` in `pipeline/build/cities.py`
  where the FUA name drops an official macron or names a statistical part ("Kapiti Coast" → "Kāpiti Coast",
  "Waiheke West" → "Waiheke Island"); `full` keeps Stats NZ's name.
* Search and hash lookups by name are case- and macron-insensitive: NFD-normalise, strip U+0304 (combining macron),
  lower-case, and fold the "/" of dual names (either half matches).

## Global rules (money, units, confidentiality, Māori data)

* **Money** is NZD (whole dollars, not thousands or millions) unless the key says otherwise: keys end `_nzd`, or
  `_mnzd` for millions; a unit string is `"nzd"`. Display uses `toLocaleString("en-NZ")` and "$" ("NZ$" in share images
  and out-of-context tooltips). Rent is **weekly** (nation.json `rent_period: "week"`).
* **Units** are metric: km, km², tonnes, tonne-km, kg, MW, ha, head (livestock). No short tons, miles, pounds or acres.
* **Confidentiality (FRR3).** Stats NZ census and business counts are randomly rounded to base 3 (fixed random rounding,
  FRR3; large totals may be rounded further). Every source maps the sentinels `-999`, `-997`, `C`, `..`, `S`, `NULL`,
  `Suppress` and blank to `null` in `process()`; a sentinel never reaches a builder as a number and never becomes 0.
  A value that is a **sum of rounded counts** (an FUA built from SA1/SA2 counts, a hex share) is an estimate: it carries
  `approx: true`, or its key is listed in the record's `estimated` field, or the row has a `*_note` saying so, and the
  UI shows it with ≈. A **median** exists only where Stats NZ publishes it for that geography; medians are never
  averaged, recomputed from bands or aggregated, so many are null and say so (DECISIONS D5.9). Every caveat that
  shows a census count mentions random rounding.
* **Māori data (D10, DECISIONS D5.6).** Only aggregated, published Stats NZ census figures are used: the share of
  people of Māori descent, the share who speak te reo Māori, and Māori religions as Stats NZ classifies them inside the
  religion lenses. These fields are **Māori data**:

  | File | Field |
  |---|---|
  | lenses.json | `maori_descent`, `te_reo` (both `maori_data: true`), `largest_religion` (its `maori_religions` category) |
  | tas.json | `maori_descent`, `te_reo`, `largest_religion` |

  Each such lens has `"maori_data": true` and a **`maori_caveat`** string: the caveat below, exactly as it also appears
  inside the lens's `note` (wording may be tightened in M6, but it must keep the three points: aggregate published
  data, Māori data sovereignty with Te Kāhui Raraunga named, no deficit framing). The matching tas.json `fields[]`
  entries carry the same `maori_caveat`, also contained in their `description`. The browser renders `maori_caveat`
  (legend box, tooltip, Explorer and advisor callouts) and removes that exact text from the note it prints beside it;
  it never parses the note to find the caveat:

  > Māori data: aggregate counts published by Stats NZ from the 2023 Census. Māori data sovereignty applies; see
  > Te Kāhui Raraunga's Māori Data Governance model. Shown as a description of places, not of people or iwi.

  `check` FAILs a `maori_data` lens (or a tas.json Māori column) without a `maori_caveat` that names "Te Kāhui
  Raraunga" and is contained in its `note` (`description`). Māori data lenses get their own **non-skin-tone** ramps,
  different from each other (`te_reo` teal to green, `maori_descent` plum to lilac); no brown-to-peach ramp is used on
  a people lens, and a people lens's emoji is never a plant or land glyph. A table that shows a Māori data column shows
  the full caveat above it and does not number its rows as a ranking. No other ethnicity lens exists in v1.
  **Never** stored, mapped or drawn: iwi rohe, iwi affiliation, marae, wāhi tapu, wāhi tūpuna, urupā, Treaty
  settlement areas or iwi Māori partnership board (IMPB) areas. `pipeline/check.py` (`check_forbidden_geographies`)
  FAILs when a source id, a sources.json `title` or `used_for` entry, an interim or web-data `feat_type`, or a
  Wikidata class field (`wikidata_class`, `wikidata_classes`, `instance_of`, `p31`) matches `rohe`, `marae`,
  `wāhi tapu`, `tūpuna`, `urupā`, `treaty settlement`, `iwi affiliation`, `iwi boundar…` or `IMPB` (macrons optional).
  A publisher file cached unread in `data/raw` (the NZ Health Survey bundle also holds IMPB rows) is not ingested:
  its source drops those rows in `process()` and no interim holds them (DECISIONS D6b).
* **Estimates** are marked ≈ wherever they are shown. **Every lens** states its caveat (`note` is required). **Selections**
  (cities' positions, districts, wonders, routes, sites) follow rules that are published inside the data files as text.

## Pipeline conventions

* **Sources** (`pipeline/sources/*.py`) are discovered automatically: any `Source` subclass with `info = SourceInfo(...)`.
  `process()` returns a dict. It may include `"vintage"` (str) and `"_files"` (list of raw-file paths relative to
  `data/raw/<id>/` that this processing actually used; the Almanac cites only those). `SourceInfo` records the licence in
  the publisher's exact words, including grey-area notes.
* **Builders** (`pipeline/build/*.py`) are discovered automatically: a module with `REQUIRES`, `PRODUCES` and `build()`.
  They run in dependency order (`world` → `cities` → `resources` → `regions`, `tas`, `lenses`, `disasters`, `citizens`,
  `districts`, `infrastructure` → `trade`, `defence` → `wonders` → `catalog`). Interims made by builders start with `_`.
  Helpers without `build()` (e.g. `yields.py`, `growth.py`) are fine. US builders not yet ported wait in `pipeline/build/_pending/`, which
  discovery does not import; until M5 `resources.py` is a placeholder that writes an empty, valid file
  (`lenses.py` and `tas.py` were ported in M4). `catalog` cites only the sources some discovered builder `REQUIRES`.
* The **`_world` interim** (made by `world`) holds: `grid`, `projection` (`MapProjection` kwargs, insets included),
  `owner`, `ta`, `ta_samples` (7 TA indices per NZ land cell, `[]` for other cells; sample 0 = centre),
  `unit` (the lens unit's name, `"sa3"`: gate D6 chose SA3, DECISIONS D6a), `unit_samples` (7 lens-unit indices per NZ land cell,
  same points and order; `[]` elsewhere), `units` (the lens unit's codes, the list `unit_samples` index into; SA3 2026
  areas with geometry, sorted by code), `sa2_samples` (7 SA2 indices, same points, used for FUA footprints and for
  measuring gate D6), `sa2s` (the SA2 2026 codes `sa2_samples` index into), `regions` (code list, same order as
  world.json `regions`), `tas` (TA code list), `water`, `cover`, `pct` (same as world.json). A sample that hits no
  polygon is `-1` (sea points of coastal hexes). Builders that need
  to know whether a cell is land must use `owner[cell] >= 0`.
* Python is **standard library only**. Downloads go through `Source.download()` (or `Source.download_prefix()` for the
  leading block of a big sorted file), which cache them and record provenance in `data/raw/<id>/manifest.json`;
  `Source.discard(rel_path)` forgets a cached file that turned out to be bad. All three wrap `core.fetch`. ArcGIS
  queries are paged with `resultOffset`/`resultRecordCount=2000` until `exceededTransferLimit` is false, and the final
  count is asserted against `returnCountOnly`. Big files (the place-summaries CSV, the Business Demography CSV) are
  streamed row by row, never read whole. xlsx is read with `_resource_util.xlsx_rows`.
* **Keys** are optional (the primary build is keyless). They are read from environment variables or a gitignored `.env`
  through `pipeline/core/env.py`, never written to code, manifests, logs or URLs saved to disk. Without a key the
  dependent field is null and `NEEDS.md` says so (e.g. `STATSNZ_ADE_KEY` → FUA `pop_series`).
* **Manual seeds.** A file a person downloads once goes in `data/raw/<id>/` (its manifest records the original URL); a
  small hand-transcribed table goes in `pipeline/seeds/<id>.csv` with source URL, retrieval date and transcriber. A file
  fetched from a pinned Internet Archive snapshot records both the snapshot URL and the original URL, and the Almanac
  says it is an archived copy (DECISIONS D5.5). Seeds are listed in `NEEDS.md`; every output that depends on one is
  optional and null-safe.
* Longitudes: the projection wraps λ − λ0 into (−180°, 180°], so the Chathams at −176.5° (or 183.5°) project next to
  the mainland. Sources may pass either form.
* Under `--offline` (`core.fetch.OFFLINE`, `Source.offline`) sources skip discovery requests and use the newest complete
  cached data; a download of a file that is not cached raises `OfflineError`.
* **Builder checks.** Any module in `pipeline/build/` may define `check(web_dir: Path) -> list[(level, message)]`, level one
  of `PASS`, `NOTE`, `WARN`, `FAIL`. `pipeline check` discovers and runs them after its own checks (section "builder
  checks", each line prefixed with the module name), so a new builder never edits `pipeline/check.py`. Rules: read only
  `web_dir` (tests point it at a tiny synthetic dataset); report a **missing output as a NOTE** (never WARN/FAIL: the unit
  tests run every discovered check against a dataset without your files); a check that raises is reported as a FAIL.
  Validate your file's shape against this document (keys, types, null rules, cell ranges against world.json) and add a
  short data-quality summary (counts, coverage) as PASS/NOTE lines.
* **Census interims.** `census23` keeps the 2023 Census totals by topic as Stats NZ publishes them, by SA2 (and SA1
  where used), keyed by area code and the published `VAR_*` field names (e.g. occupation `VAR_2_701..711`), sentinels
  already null. `place_summaries` keeps the published values (counts, percents and **medians**) for NZ, regions (RC),
  TAs (TALB; Auckland is TA 076, its 21 local boards are not used), SA3, SA2 and Urban Rural areas, for the 2018 and
  2023 censuses, with each value's confidentiality flag. Medians are read only from `place_summaries`. Interim shapes
  (the `data` of `data/interim/<id>.json`):

  ```jsonc
  // census23 (pipeline/sources/census23.py; VARS there documents every field: topic, universe, year, measure, category)
  {"year": 2023, "growth_years": [2018, 2023],
   "vars": {"VAR_1_3": {"topic": "population", "universe": "curp", "year": 2023, "measure": "Count",
                        "label": "Census usually resident population count (Total)"}, "...": {}},
   "universes": {"curp": "Census usually resident population count", "...": "..."},
   "sa2": {"cols": ["VAR_1_2", "VAR_1_3", "..."],          // 2023 SA2 codes (6 digits), 2,395 rows incl. inlets/oceanic
           "rows": {"100100": [1602, 1905, "..."]},          // one value per col; null = suppressed (-999/-997)
           "names": {"100100": "North Cape"}},
   "sa1": {"cols": ["VAR_1_2", "VAR_1_3", "VAR_2_429..435", "VAR_2_591..612"], "rows": {"7000000": ["..."]}},
   "suppressed": {"sa2": {"total": n, "by_kind": {"confidential": n, "not_available": n}, "by_var": {"VAR_…": {}}},
                  "sa1": {}},
   "totals": {"sa2": {"VAR_1_3": 4993920}, "sa1": {}},     // Σ of Count fields over areas (≈, rounded counts)
   "checks": {"curp_2023_sa2_sum": …, "curp_2023_published": 4993923, "...": …}, "edited": {layer: date}}

  // place_summaries (pipeline/sources/place_summaries.py; SPEC there lists the kept sections)
  {"year": 2023, "census_periods": ["2018", "2023"], "percent_scale": "0..100 as published",
   "levels": {"NZ": {"NZ": rec}, "RC": {"09": rec}, "TALB": {"04700": rec}, "TA": {"047": rec, "076": rec},
              "SA3": {"50010": rec}, "SA2": {"100100": rec}, "UR": {"1001": rec}},
   "ta_rule": "TA = TALB rows whose code ends in 00 …; Auckland (076) = Auckland Region (RC 02) …",
   "indicators": {"median_household_income": {"section": "…", "value_type": "Median", "unit": "dollars",
                  "categories": null, "periods": ["2018", "2023"], "duration": "Census"}, "industry": {"categories":
                  {"A": "Agriculture, Forestry and Fishing"}}, "...": {}},
   "suppressed": {"total": n, "by_flag": {"C": n, "..": n}, "by_indicator": {}}, "last_updated_at_source": {}}
  // rec: {"name": "Wellington Region",
  //       "values": {"median_household_income": {"2018": 88300, "2023": 114500},      // scalar indicator
  //                  "industry": {"2023": {"A": 4482, "B": null}}},                   // categorical: {category: value}
  //       "flags": {"industry/2023/B": ".."}}                                         // only flagged (null) values
  ```

  Codes are zero-padded (RC 2, TALB 5, SA3 5, SA2 6, UR 4 digits). Two-variable sections use category
  `"<var1>|<var2>"`. Non-census series (`erp` by 30 June, `employee_count`, `businesses`, `life_expectancy`) keep every
  published period.
* **Farm and health interims.** `statsnz_aps` (pipeline/sources/statsnz_aps.py) keeps the Agricultural Production
  Statistics 2022 final (census year) values by region and TA, as published (perturbed for confidentiality; `S` → null),
  plus the 2025 annual (survey) livestock by region. `nzhs_regional` (pipeline/sources/nzhs.py) keeps NZ Health Survey
  adult age-standardised estimates by regional council with 95% CIs (fetched from a pinned Internet Archive copy when
  health.govt.nz refuses; the manifest entry then carries `original_url` and `snapshot`). Never read: the release's
  iwi Māori partnership board (IMPB) geography.

  ```jsonc
  // statsnz_aps
  {"year": 2022, "release": "…", "url": "…", "basis": "agricultural census, year to June 2022; livestock at 30 June 2022",
   "confidentiality": "In the 2022 tables confidentiality has been implemented using an input perturbation method …",
   "confidentiality_note": "…", "symbols": {"S": "…"},
   "measures": {"dairy": {"linecode": "lc7193", "description": "TOTAL dairy cattle", "unit": "head"},
                "plantation": {"linecode": "lc6009", "unit": "ha", "note": "… undercounts corporate forests (≈)"}, "...": {}},
                // dairy beef sheep deer pigs dairy_sheep dairy_goats (head); kiwifruit(+_green,_gold) vineyard apples
                // avocados cherries potatoes onions vegetables_outdoor wheat_milling wheat_other barley maize_grain
                // maize_silage plantation plantation_awaiting_restock grassland tussock horticultural_land
                // grain_seed_fodder_land native_bush native_scrub total_land irrigated (ha)
   "regions": {"01": {"name": "Northland Region", "values": {"dairy": 123, "sheep": null}, "suppressed": ["sheep"]},
               "99": {"name": "Chatham Islands", "...": {}}},       // REGC codes; 99 = Chatham Islands
   "tas": {"076": {"name": "Auckland", "values": {}}},               // 67 TA 2025 codes; names as APS publishes them
   "islands": {"NI": {}, "SI": {}}, "nz": {"dairy": 5930033},        // published totals (values dicts)
   "suppressed": {"regions": n, "tas": n, "by_measure": {}}, "checks": {"dairy": {"nz": …, "ta_sum_disclosed": …}},
   "annual": {"release": "…Year to June 2025", "years": ["2024", "2025"], "unit": "head (published in thousands)",
              "symbols": {"S": "…", "-": "nil or zero (0 here)"}, "notes": ["…"],
              "regions": {"01": {"name": "Northland", "values": {"sheep": {"2024": 182000, "2025": 174000}}}},
              "islands": {}, "nz": {"sheep": {}, "dairy": {}, "beef": {}, "deer": {}}} | null}

  // nzhs_regional
  {"release": "…", "citation": "…", "archived": true,
   "urls": {"page": "…", "original": "https://www.health.govt.nz/…zip", "downloaded": "https://web.archive.org/…",
            "snapshot": "20260416003548", "guide": "…"},
   "population": "adults aged 15 years and over", "geography": "regional council (REGC; 16 regions) …",
   "age_standardised": "WHO World Standard Population", "pooling": "…", "ci": "95% … [value, low, high]",
   "quality": {"Suppress": "…", "Low Quality Flag": "…"}, "note": "…",
   "periods": ["2011/12-2013/14", "…", "2022/23-2024/25"], "latest": "2022/23-2024/25",
   "indicators": {"k10high": {"topic_file": "topic_mental_health.csv", "value_type": "Proportion", "scale": "0..1",
                  "description": "Experienced high or very high levels of psychological distress …"}, "...": {}},
                  // k10high k10 loneliness_mostly_always health_goodvgexc health_fairpoor life_as_whole
                  // life_as_whole_hi_vhi life_as_whole_low fam_wellbeing_mean_exclu_no_fam
                  // fam_wellbeing_7up_exclu_no_fam sufficient_sleep active adult_unmet_need_mh_care unmetneed_gp_costs
   "regions": {"08": {"name": "Manawatū-Wanganui Region",
                      "values": {"k10high": {"2022/23-2024/25": [0.183, 0.158, 0.21]}},   // [value, low, high]
                      "flags": {"k10high/2011/12-2013/14": "Low Quality Flag"}}},      // only flagged values
   "nz": {"name": "New Zealand", "values": {}}, "counts": {"kept": n, "suppressed": n, "low_quality": n}}
  ```

  Proportions are 0..1 as published (the `wellbeing` lens is `k10high`, latest period). A `Suppress`ed estimate is
  `[null, null, null]`.
* **GeoNet interims** (`pipeline/sources/geonet.py`). `geonet_quakes` keeps every FDSN event of preferred magnitude ≥ 4
  since 2000-01-01 and ≥ 6 since 1900-01-01 in two boxes (lat −48…−34; lon 165…180 and −180…−175, the Chathams side),
  all event types (builders filter, e.g. `type == "earthquake"`). FDSN `format=text` prints magnitudes rounded to one
  decimal, so a "5.0" row may be a 4.95–4.999 event: the M ≥ 5 set is therefore fetched **server-side**
  (`minmagnitude=5` since 2000-01-01, both boxes; the service filters on the unrounded preferred magnitude) and kept
  as its own list, `m5`. Builders that count M ≥ 5 events use `m5`, never a `magnitude >= 5` test on the rounded
  values. `geonet_volcanoes` keeps the current alert levels. Longitudes are in (−180, 180]; blanks are null.

  ```jsonc
  // geonet_quakes
  {"as_of": "2026-12-02", "rule": "…",
   "columns": ["id", "time", "lon", "lat", "depth_km", "magnitude", "mag_type", "type", "name"],  // time: UTC ISO
   "boxes": [{"key": "nz", "min_lat": -48, "max_lat": -34, "min_lon": 165, "max_lon": 180}, {"key": "chathams", …}],
   "events": {"min_magnitude": 4, "start": "2000-01-01", "rows": [["2016p858000", "2016-11-13T11:02:56", 173.022,
              -42.693, 15.1, 7.8, "Mw(mB)", "earthquake", "15 km north-east of Culverden"]]},   // sorted by time
   "m5":     {"min_magnitude": 5, "start": "2000-01-01", "rows": […]},   // server-side minmagnitude=5 (unrounded)
   "large":  {"min_magnitude": 6, "start": "1900-01-01", "rows": […]},   // server-side minmagnitude=6
   "summary": {"events": {"events": n, "by_band": {"4–4.9": n, "5–5.9": n, "6–6.9": n, "7+": n},
                          "by_band_earthquake": {…}, "by_type": {"earthquake": n}, "by_year": {"2000": n}},
               "large": {…, "largest": [{"id": …, "time": …, "magnitude": …, …}]}}}   // top 15 by magnitude
  // geonet_volcanoes
  {"as_of": "…", "levels": "0 no volcanic unrest … 5 major eruption",
   "volcanoes": [{"id": "ruapehu", "title": "Ruapehu", "level": 1, "acc": "Green", "activity": "…", "hazards": "…",
                  "lon": …, "lat": …}]}                                // titles as GeoNet publishes them; level 0 is real
  ```

## world.json

```jsonc
{
  "version": 3,
  "grid": {"radius": R, "cols": …, "rows": …},          // R: see "Hex radius"
  "width": …, "height": …, "margin": 100,
  "projection": {                                       // required; the browser reads it (no built-in copy)
    "kind": "albers", "lat1": -36, "lat2": -46, "lat0": -41, "lon0": 173, "R": 6371.0088,
    "min_x": …, "max_y": …, "margin": 100,
    "insets": [{"id": "chathams", "dx": …, "dy": …,     // map-km offset added after projection (y down)
                "frame": [x0, y0, x1, y1],              // the drawn frame, map km
                "geo": [lon_min, lat_min, lon_max, lat_max],   // the lon/lat box whose points are moved
                "lon_min": …, "lat_min": …, "lon_max": …, "lat_max": …,  // the same box as MapProjection kwargs
                "label": "Chatham Islands / Rēkohu"}]
  },
  "owner":  [int],   // -1 water, >= 0 index into regions. -2 (foreign land) is reserved and unused: check FAILs on it
  "ta":     [int],   // index into tas, -1 if none
  "elev":   [int],   // metres (ETOPO 2022 15″). Land: mean of land samples only. Water: mean of the hex's samples
                     // below sea level (its depth, <= 0); lakes: min(mean, 0), so a lake hex's elev is NOT its surface
                     // level (Taupō reads 0, not ≈ 357 m); -4000 only where no neighbour chain reaches an ETOPO sample
                     // (none at R 5: the one -4000 cell is a real ETOPO depth)
  "elev_max": [int], // optional: metres, the highest land sample in the hex (0 for water); the art uses it for snow
                     // (snow line 2,000 m, web/js/terrain.js SNOW_LINE_M). It under-reads every top at this sampling
                     // (Aoraki's highest sample ≈ 3,150 m, Ruapehu ≈ 2,550, Taranaki ≈ 2,210), so the hexes under
                     // the named summits in tables.relief carry the published summit height instead
  "water":  [int],   // 0 land, 1 ocean, 2 coast (next to land or shallower than 200 m), 3 lake
  "relief": [int],   // 0 flat, 1 hills, 2 mountains, 3 peaks (alpine). 0 for water. A hex whose lower 60% of land
                     // samples is flat lowland (spread < 60 m, under 400 m) is eased one class (valley floors).
                     // Thresholds (std of land samples): hills >= 75 m; mountains >= 230 m or mean >= 900 m; peaks
                     // mean >= 1,700 m, or a mountain hex whose top sample is >= 2,500 m. The hex under each named
                     // summit (world.py SUMMITS: Aoraki / Mount Cook, Mount Aspiring / Tititea, Tapuae-o-Uenuku,
                     // Ruapehu, Taranaki Maunga) is a peak and its land neighbours at least mountains, because hex
                     // sampling flattens an isolated cone. Rule text in tables.relief
  "cover":  [int],   // land-cover id (see tables.cover). 0 = unknown/none (water, cells LCDB does not cover)
  "pct": {           // share of the cell's land samples, 0..100 ints (NZ land cells; 0 elsewhere)
    "forest": [int], "crop": [int], "pasture": [int], "grass": [int], "shrub": [int],
    "wetland": [int], "developed": [int],
    "indigenous": [int]   // native forest (LCDB 54, 69); a subset of forest, so keys need not sum to 100
  },
  "tables": {
    "water":  [{"id": 0, "name": "Land", "rule": "…"}, {"id": 1, "name": "Ocean", "color": "#1b4266", "rule": "..."}, ...],
    "relief": [{"id": 0, "name": "Flat", "rule": "..."}, ...],
    "cover":  [{"id": 0, "key": "none", "name": "None", "rule": "..."},
               {"id": 2, "key": "forest_evergreen", "name": "Native forest", "color": "#…", "lcdb": [54, 69], "rule": "..."}, ...],
    "notes":  {"water": "…", "relief": "…", "cover": "…"}   // prose for the Almanac: how each table was derived
  },                 // id 0 of water (Land) and of cover (none) has no "color"; cover id 0 has no "lcdb" list either
  "regions": [{"code": "01", "abbr": "NTL", "name": "Northland", "full": "Northland Region", "ranked": true}, …,
              {"code": "99", "abbr": "CIT", "name": "Chatham Islands", "full": "Area Outside Region", "ranked": false}],
  "tas":     [{"code": "001", "name": "Far North District"}],
  "rivers":  [{"name": "Waikato", "rank": 1, "pts": [x0, y0, x1, y1, ...]}]   // clipped to the map; lake centerlines
                                                                              // only where they cross land hexes
}
```

* **Land** is decided per cell by the 7-point majority rule against the LINZ MHWS coastline (> 3.5 of 7 samples at
  0.6 R), with the sliver fix. **Small islands** (DECISIONS D5.12): an island that wins no hex but whose area is at least
  40% of a hex gets the hex nearest its centroid as land. Both rules are written into `tables.water` (`rule` text).
* **Owner** is point-in-polygon against the Stats NZ Regional Council 2025 polygons (unclipped, so they reach 12 nmi to
  sea and every land point falls in one). A land sample that hits no region goes to the nearest region by hex
  distance and is reported as a NOTE. `regions` has 17 entries: the 16 regions in REGC code order, then the Chathams.
* **TA per cell**: the TA under the cell centre (the most common sample when the centre is water). It need not lie in
  the owner region. Small TAs lose most of their hexes to the centre rule (Hamilton City's urban hexes have centres in
  Waikato and Waipā Districts), so every TA then gets at least `min(3, max(1, round(land km² / hex area)))` land hexes
  (`TA_MIN_CAP` = 3): the hexes where it holds the most of the 7 samples (then: centre sample first, then nearest the
  mean of its sample points), never taking a hex its own TA needs for its minimum. At R 5 this moves 4 hexes: Hamilton
  City gets the CBD hex, and Kawerau, Napier and Porirua one each, so all 67 TAs have a land hex. Per-cell `ta` is still
  coarse for city TAs (Hamilton has 2 hexes, one of its 2 urban hexes stays Waikato District); TA statistics should
  come from `_world.ta_samples` or the TA's own source figures, never from counting cells. `check` reports, as a NOTE,
  the land cells whose owner is not their TA's most common owner (a regression signal; 132 at R 5, mostly TAs that
  really span regions).
* **Lakes**: LINZ Topo50 lake polygons larger than 5 km² for the per-hex lake test. A hex at least 50% covered by them
  (1 km lattice) is lake; each lake also gets `round(area / hex area)` lake hexes (at least one from 40% of a hex),
  the hexes it covers most (each at least 15% covered), so narrow lakes keep their length; any hex one lake covers
  at least 30% (`LAKE_SHAPE_SHARE`) is lake too, so long lakes keep their arms (Wakatipu its dog-leg, 8 hexes;
  Tekapō 2, Pūkaki 3, Te Anau 7, Wānaka 5, Hāwea 4, Taupō 13, Rotorua 2); and the 7-point rule still makes a water hex
  lake when its lake points outnumber its sea points. Lake hexes are water (owner -1). Wānaka and Hāwea, a kilometre
  apart at The Neck, touch at this radius.
* **Sounds and fiords** (`SOUNDS` in world.py): around the LINZ Gazetteer point of Milford Sound / Piopiotahi,
  Doubtful Sound / Patea, Tamatea / Dusky Sound, Te Puaitaha / Breaksea Sound (within 10–12 km, a land hex at least
  20% sea on a 0.5 km lattice) and Queen Charlotte Sound / Tōtaranui and Pelorus Sound / Te Hoiere (within 10 km, at
  least 40% sea), land hexes become sea, so the drowned valleys show as channels (14 hexes at R 5). A hex the rule
  would make sea but that has no water link to the open sea stays land, so it does not read as an inland lake (one
  at R 5: Breaksea Sound's Vancouver Arm, cell 25915). The sliver fix never turns them back. Gazetteer points are
  chosen by category (a bay for sounds and harbours, a peak for SUMMITS), then lowest name id, never by row order. Wellington Harbour is not listed: its only candidate hex is Lower Hutt / Petone's urban hex.
* **Rivers**: Natural Earth 10m `rivers_lake_centerlines`, NZ subset, any scale rank, at least 0.5 km long, simplified
  to 1 km. Lake centerlines are kept only where they cross land hexes. `rank` is Natural Earth's `scalerank`. Names
  are the LINZ Gazetteer's official stream name (folded match of "<name> River" or "<name>", nearest the line) without
  the generic word "River" in each part of a dual name ("Manawatū", "Clutha / Mata-Au", "Te Awa Kairangi / Hutt"),
  with a pinned alias table (`RIVER_ALIASES`); a river the gazetteer lists only as unofficial (Rakaia, Buller, Taieri)
  keeps the Natural Earth spelling.
* **Water elevation**: a water hex without an ETOPO sample (the open-ocean lattice is stride 12, about 3 samples per
  hex, and stops at 48° S, short of the grid's last row) takes the mean of its neighbours' depths, repeated until every
  hex that a chain of neighbours links to a sample is filled; -4000 only if none is (none at R 5).

Cover ids (fixed): 0 none · 1 forest_deciduous · 2 forest_evergreen · 3 forest_mixed · 4 scrub ("Scrub & shrubland") ·
5 grassland · 6 pasture · 7 cropland · 8 wetland · 9 urban · 10 barren · 11 ice.
Source: LCDB v6.0, `Class_2023`, sampled on a 0.5 km NZTM lattice. Mapping (each entry's `lcdb` list):

| cover id | LCDB classes | note |
|---|---|---|
| 1 forest_deciduous | 68 | "Deciduous hardwoods": rare in NZ (willow, poplar); that is honest |
| 2 forest_evergreen | 54, 69 | "Native forest" (M5-fix: the key keeps its old name so ids stay fixed) |
| 3 forest_mixed | 71 | "Plantation forest" (exotic, mostly radiata pine; M5-fix, was unused) |
| 4 scrub | 50, 51, 52, 55, 56, 58, 64, 81 | 64 (harvested forest) carries a caveat |
| 5 grassland | 2, 15, 43, 44 | 2 (urban parkland/open space) counts as grassland, mirroring the old NLCD 21 rule |
| 6 pasture | 40, 41 | |
| 7 cropland | 30, 33 | |
| 8 wetland | 45, 46, 47, 70, 80 | |
| 9 urban | 1, 5 | |
| 10 barren | 6, 10, 12, 16 | |
| 11 ice | 14 | |
| (water) | 20, 21, 22 | water, not land |

Dominant cover per cell = the largest group among its land samples (groups: forest 54, 68, 69, 71; scrub 50, 51, 52,
55, 56, 58, 64, 81; grassland; pasture; cropland; wetland; barren; ice). A forest cell takes the largest of native (54 + 69,
id 2), plantation (71, id 3) and deciduous hardwoods (68, id 1); ties go native, then plantation. Harvested forest (64) counts as scrub for the dominant cover but as
forest in `pct.forest`. A cell is **urban** if LCDB 1 + 5 ≥ `URBAN_MIN_PCT` = **30%** of land samples (rounded, as
`pct.developed`). Chosen at R 5 (DECISIONS D2a): Auckland, Christchurch, Wellington/Lower Hutt, Hamilton, Tauranga,
Dunedin, Palmerston North, Rotorua (exactly 30%) and one Richmond hex in Tasman District (32%, Nelson's suburbs and
the airport) read urban, 25 hexes. Timaru reads 26%, and towns under 10,000 at most 12%. The hex under a city's
gazetteer point need not be urban (Wellington's CBD point falls in a 28% hex next to the urban one).
`pct` keys: forest = 54, 64, 68, 69, 71 · crop = 30, 33 · pasture = 40, 41 · grass = 2, 15, 43, 44 · shrub = 50, 51,
52, 55, 56, 58, 81 · wetland = 45, 46, 47, 70, 80 · developed = 1, 5 · **indigenous** = 54, 69 (the shrub classes 50, 52, 55 are
not added: `indigenous` is native forest only).

**Chatham Islands inset.** The Chathams are drawn in an inset: the same projection, moved by a fixed offset
(`insets[0].dx`, `dy`) into open ocean inside the frame. The inset adds no cells. Map → lon/lat applies the inverse
offset when a point is inside `frame`; lon/lat → map applies the offset when a point is inside `geo`. Inset cells sample
ETOPO, LCDB and the boundaries at their true position. The frame and its label are drawn by `render/map.js`
("Chatham Islands / Rēkohu", not to position) and by the minimap. Nothing crosses the frame: no road, rail, ferry or
trade link, route or distance joins a cell inside it to a cell outside it. `check` asserts:

* `projection` is present and round-trips (map → lon/lat → map within 1 m) for a point inside and outside the inset;
* every cell whose owner is `CIT` lies inside the frame, and no other land cell does;
* at least 3 hexes of ocean (`water == 1`) lie between the frame and any mainland land or coast cell;
* no cell has `owner == -2`;
* no infrastructure link or trade path has one end inside the frame and the other outside.

## cities.json

A list sorted by population, descending: one city per FUA 2026 (55).

```jsonc
{
  "id": "1001",                   // 4-digit FUA2026 code, a string
  "name": "Auckland", "full": "Auckland functional urban area (Metropolitan area)",
  "regions": ["AUK"],             // ISO abbrs of the regions the FUA touches, largest population first
  "fua_class": "metropolitan",    // metropolitan | large_regional | medium_regional | small_regional
  "fua_class_name": "Metropolitan area",   // Stats NZ's exact TFUA2026 name
  "capital": false,               // true only for Wellington (1004); the browser has no fallback
  "x": …, "y": …,                 // the main urban core's gazetteer point (map km)
  "cell": 4567,                   // land cell (owner >= 0), unique per city where possible; banners anchor here
  "population": …, "employed": …,
  "population_note": "≈ Sum of 2023 Census counts of the FUA's SA2s (SA1s where an SA2 is split), ...",
  "yields": {"food": …, "production": …, "gold": …, "science": …, "culture": …},  // any may be null
  "jobs": {"agriculture": …, "...": null},       // workers by ANZSIC06 division, keys as nation.json industries
  "median_income": …, "median_rent": …,          // published values only (see below), else null; rent is weekly
  "median_basis": "urban core Auckland" | null,
  "home_value": null, "rent_burden": null,       // no open NZ source in v1: always null
  "unemployment": 0.04,
  "gdp": …, "gdp_year": 2024,                    // NZD, apportioned (D7); year = YE March (see Gold below)
  "gdp_by_industry": {"manufacturing": …, "taxes": …},   // keys = nation.json gdp_industries
  "gdp_undisclosed": null,          // NZD: total minus the industries above when some stay null, else null
  "gdp_estimated": ["agriculture", "..."],   // always set: the industries whose value is apportioned (all, in v1)
  "gdp_basis": "Apportioned from Stats NZ regional GDP by Business Demography employee counts",
  "growth": 0.05, "growth_years": [2018, 2023],  // census population change, see below
  "growth_note": null,              // a short reason when growth is null
  "tas": ["076"],                   // TA codes the FUA overlaps, largest population share first
  "footprint": [3721, 3722, 3845, "..."],        // NZ land cells of the FUA, sorted (see below)
  "pop_series": {"2023": …, "...": null, "2026": …} | null,   // ERP; null without STATSNZ_ADE_KEY
  "ranks": {"population": 1, "gdp": 1, "gdp_per_capita": 12, "growth": 30,
            "food": 1, "production": 1, "gold": 1, "science": 1, "culture": 1},     // 1 = top; null if value null
  "peers": ["1005", "1004", "..."]                // ids of the 5 cities closest in population
}
```

* **Position**: the LINZ Gazetteer point of the FUA's main urban core, matching the FUA name to `feat_type` City or
  Town (inside the FUA polygon first, then Official status, macron-insensitive); else the gazetteer point (City, Town,
  Suburb, Locality or Village) named like the FUA's principal urban area (the largest Urban Rural area of its urban
  core, IFUA 101: "Paraparaumu" for Kapiti Coast); else the mean of the FUA's footprint hex centres (Waiheke West).
  `cell` is the land cell there, or the nearest within `ceil(40 km / (√3 R))` rings; `free_cell` keeps cities 2 rings
  apart where it can.
* **`footprint`**: the hexes that make up the FUA on the map (City view). A NZ land cell (`owner >= 0`) belongs to an
  FUA when at least 4 of its 7 samples (`_world.sa2_samples`) lie in the FUA: a sample in an SA2 wholly inside one FUA
  (or outside all) counts for that FUA (via `statsnz_concordance`); a sample in an SA2 split between FUAs, or partly
  outside every FUA, is tested against the FUA polygons (`statsnz_fua`), so a big rural SA2 that straddles an FUA's
  edge counts where each point falls (DECISIONS D8a). The city's own `cell` is always included, so `footprint` is
  never empty, and it leaves any other city's majority footprint: **every cell is in at most one footprint** (`check`
  fails otherwise; the one exception is a cell that is the banner cell of every city holding it). Inset cells belong
  to no footprint (the Chathams have no FUA).
* **`tas`**: the TAs the FUA's SA2s fall in (via the concordance), largest population share first. Member SA2s are a
  pipeline detail and are not in the web data.
* **`population`**: 2023 Census usually resident population count of the FUA (SA1 → FUA via the concordance; DECISIONS
  D8). An SA2 whose SA1s all lie in one FUA counts with its published SA2 value; an SA2 split between FUAs (177 of
  2,396) counts with the sum of its SA1s in each FUA. SA2 values are used where they can be because SA1 cells are far
  more often confidential. It is a sum of randomly rounded counts, so `population_note` says so and the UI shows ≈
  (rounded to three significant figures). A city's `growth` is built from the same rounded counts, so it is ≈ too.
  `employed` (full-time + part-time), unemployed and the yields' worker counts are summed the same way; a confidential
  cell (a count under 6, or a suppressed area) is left out of the sum and not replaced by any number, so worker
  counts can be slightly low (the note says so).
  `unemployment` = unemployed ÷ (employed full-time + part-time + unemployed).
* **Medians** (`median_income` = median household income, `median_rent` = median weekly rent): Stats NZ publishes
  no FUA medians, so a city takes the `place_summaries` value of its principal **Urban Rural** area (the largest UR of
  its urban core), with `median_basis: "urban core <UR name> (<share> of the FUA's people)"`, but only when that urban
  area holds at least 60% of the FUA's 2023 census population (`MEDIAN_MIN_SHARE`); otherwise both are null with
  `median_basis: null` (Wellington, Nelson, Hastings, Kaitāia and Warkworth at M3). Never averaged or recomputed
  (DECISIONS D5.9, D8a). Below the rule, `median_core` (else null) keeps the principal urban area's own published
  values apart, for the UI to show labelled as that urban area's: `{"area": "Wellington", "share": 0.482,
  "median_income": 134500, "median_rent": 560, "year": 2023, "note": "…"}` (M5-fix). citizens.json does the same for
  median age: `age.median_core = {"area", "share", "value"}` when `age.median` is null by the rule.
* **Gold (GDP, DECISIONS D7)**: Stats NZ regional GDP by industry is apportioned to FUAs by Business Demography
  employee counts (EC). For region r and industry i, the FUA's part is `GDP(r,i) × EC(FUA ∩ r, i) / EC(r, i)`; what is left
  is the region's `rest` (regions.json `gdp_parts`). Rounding is exact-sum (largest remainder to 0.1 NZD m). An FUA in two
  regions adds its parts. Tasman and Nelson, which Stats NZ publishes combined, are first split the same way and
  flagged. Every apportioned value is shown with ≈, and the method is in the Almanac. CONFIDENTIAL cells are
  recovered as parent minus disclosed siblings where that is exact, otherwise left null and counted in
  `gdp_undisclosed`. Details (DECISIONS D8, D8a): the industries are the `gdp_industries` lines (all published for
  every region, so no CONFIDENTIAL cell is involved and `gdp_undisclosed` is null); EC is Business Demography February
  2024 (the February inside YE March 2024, the GDP year; the source keeps it as `ec_by_year["2024"]`) by SA2, mapped
  to the lines by ANZSIC06 subdivision; an SA2 split between FUAs is
  shared by its SA1s' 2023 census population; `owner_occupied` (no employees) is apportioned by 2023 census population
  and `taxes` by the FUA's share of the region's industry total. GDP is counted where people work and `population`
  where they live, so GDP per person is high in job centres and low in commuter towns (`gdp_basis` says so), and a
  line built from a small, randomly rounded employee count can be 0 (≈ 0, not a true zero).
* **`pop_series`**: `{year (string): population}` for each 30 June of the subnational estimates (2023 base) on 2026 FUA
  boundaries, from ADE `POPES_SUB_010`. It needs `STATSNZ_ADE_KEY`; without it the field is `null` and NEEDS.md says so.
  These are estimates, so the 2023 value will not equal the census `population`.
* **`ranks`**: rank among all cities in cities.json, 1 = highest, for `population`, `gdp`, `gdp_per_capita`
  (`gdp / population`), `growth` (1 = fastest growing) and each yield key. `null` where the value is null; non-null
  ranks are a permutation of 1..N, ties broken by population.
* **`peers`**: the 5 other cities whose population is closest to this one's, by ratio (|log(p / q)|), nearest first.

**Growth** (cities, regions and `nation.nation`; DECISIONS D5.10): `growth = population(2023) / population(2018) - 1`,
a fraction (0.05 = +5%), over `growth_years = [2018, 2023]`: census usually resident population counts, both on 2023
SA2 boundaries (Stats NZ publishes the 2018 and 2023 counts on the same boundaries). For a city both years are summed
over the FUA the same way as `population` (its SA2s, and the SA1s of an SA2 split between FUAs; the SA1 counts are on
the same 2023 boundaries), so the change is like for like (no area added or dropped between the two years) and keyless. Regions
and the nation use the published census counts on the same basis, so every growth figure in the app is one method.
`growth_years` is the same in every file and ends at nation.json `year`. `growth` is **null** (never a guess, with a
`growth_note`) when:

* |growth| > 40% (a sanity cap; `MAX_GROWTH`, DECISIONS D8: five years between censuses, and the fastest-growing FUA,
  Wānaka, grew 28.4%);
* a member SA2 has no published count (null) in either census.

`check` fails if a ranked region or the nation has no growth while `growth_years` is set, if rows disagree on
`growth_years`, or if it does not end at nation.json `year`.

## regions.json

A list in the same order as world.json `regions` (17 entries), each with the same economic fields as a city
(`population`, `employed`, `yields`, `jobs`, `median_income`, `median_rent`, `median_basis`, `home_value`,
`rent_burden`, `unemployment`, `gdp`, `gdp_year`, `gdp_by_industry`, `gdp_undisclosed`, `gdp_estimated`, `growth`,
`growth_years`, `growth_note`, `pop_series`, `ranks`; not the city-only `id`, `regions`, `fua_class`,
`fua_class_name`, `capital`, `x`, `y`, `cell`, `median_core`, `population_note`, `gdp_basis`, `tas`, `footprint`,
`peers`) plus `code`, `abbr`, `name`, `full`
(world.json's name, except "Auckland Region" and "Chatham Islands (Area Outside Region)" for display: D8a),
`ranked`, `growth`/`growth_years` (as above), `pop_series` (`statsnz_spe` 30 June estimates, keyless, 2023 base; the
2025 and 2026 releases stitched after checking both are "2023-base"; Stats NZ has no Chathams region row, so the
Chathams use TA 067 Chatham Islands Territory, the same area), `ranks: {yieldKey: 1..16}` (1 = largest; null
for the Chathams and wherever the value is null), and `label: {x, y, angle, size}`. `label` is an optional suggested
anchor for the big region name: `angle` in degrees clockwise, `size` a suggested font height in map km, clamped to
`max(2.5 R, 6)` .. 60 km (Nelson needs ≈ 6 km, Canterbury ≈ 60 km). The minimum can exceed very small regions
(Nelson), so the frontend should still clamp or hide those labels; it may compute its own. The Chathams label sits
inside the inset frame.

Economic values are the published RC rows (`place_summaries` for population, employment and medians; Stats NZ regional
GDP). The Chathams entry has `gdp: null` (no published series; DECISIONS D5.8) and `ranked: false`.

Also, per region:

```jsonc
"gdp_parts": {"fuas": {"1001": …}, "rest": …,      // NZD; Σ fuas + rest = the published regional total
              "by_industry": {"manufacturing": {"fuas": {"1001": …}, "rest": …}, "...": null}},   // null if GDP is null
"gdp_estimated": ["agriculture", "..."] | null,    // Tasman and Nelson: industries split from the combined series
"land": {"forest": 0.312, "crop": 0.024, "pasture": 0.41, "grass": 0.12, "shrub": 0.08, "wetland": 0.01,
         "developed": 0.014, "indigenous": 0.25},   // or null (no land cells)
"energy": {"unit": "MW", "total": …,
           "by_type": {"hydro": …, "geothermal": 0, "wind": …, "solar": …, "battery": …, "gas_plant": 0,
                       "coal_plant": 0, "diesel": 0},
           "sites": {"hydro": 3, "...": 0},
           "note": "Only the mapped sites in resources.json ... not the region's total capacity."}
```

* **`gdp_parts`** (D7): for each industry and in total, the FUA parts of this region plus `rest`. `check` asserts that,
  for every region and industry, `Σ fuas + rest` equals the published regional value within 0.5 NZD m, and that
  Tasman + Nelson equal the published combined value. FUA ids are cities.json ids.
* **`land`**: land-cover shares as **0..1 fractions**: the mean of world.json `pct` over the region's cells
  (`owner == index`) that have land-cover samples (`cover > 0`). Keys are world.json `pct` keys. `null` for a region
  without such cells.
* **`energy`**: MW summed from resources.json items whose `region` is this one, for every resource type with unit `MW`
  (all such types appear; `0` means no mapped site, a real zero for the map, not for the region). **It only counts the
  mapped sites above each type's threshold** (see the types' `description`), so it is **not** the region's total
  generating capacity; `note` says so in plain words for the UI. `sites` = number of mapped sites per type.
  `energy` is `null` if resources.json was not built.

## nation.json

```jsonc
{
  "vintage": "2023 Census", "year": 2023,
  "gdp_vintage": "Stats NZ regional GDP (release for YE March 2025), YE March 2024 with industry detail",
  "gdp_year": 2024,
  "growth_vintage": "2018 and 2023 Censuses (2023 SA2 boundaries)", "growth_years": [2018, 2023],
  "currency": "NZD", "rent_period": "week", "locale": "en-NZ",
  "nation": { /* same economic shape as a city; place_summaries code "NZ"; GDP = the published national lines */ },
  "yields": [{"key": "food", "icon": "y-food", "emoji": "🌾", "label": "Food", "color": "#7fbf3f",
              "unit": "workers|nzd", "description": "..."}],
  "industries": {"agriculture": "Agriculture, Forestry and Fishing"},   // one per ANZSIC06 division A–S
  "gdp_industries": {"farming": "Agriculture", "...": "...", "taxes": "GST on Production, Import Duties and Other Taxes"}
}
```

Yields (descriptions name the Stats NZ source): `food` = workers in ANZSIC06 A (Agriculture, Forestry and Fishing),
census by usual residence; `production` = workers in B + C + E (mining, manufacturing, construction); `gold` = GDP in
NZD (unit `nzd`); `science` = workers in M + J (professional, scientific and technical; information media and
telecommunications); `culture` = workers in R (arts and recreation services).

`industries` keys (the `jobs` keys), one per ANZSIC06 division: `agriculture` A, `mining` B, `manufacturing` C,
`utilities` D, `construction` E, `wholesale` F, `retail` G, `accommodation` H, `transportation` I, `information` J,
`finance` K, `real_estate` L, `professional` M, `admin` N, `public_admin` O, `education` P, `health` Q, `arts` R,
`other` S. Labels are the ANZSIC06 division names.

`gdp_industries` (nation.json) lists the keys of every `gdp_by_industry` (cities, regions, nation) with Stats NZ's
regional GDP line names. They are the 17 industry lines that make up "Total All Industries" in Stats NZ regional GDP
plus taxes, so they **sum to `gdp`** (to within NZD 1 m rounding in published rows; exactly in apportioned rows). A key
equals an `industries` key where the line is that ANZSIC06 division (`manufacturing` C, `construction` E, `wholesale` F, `retail` G, `accommodation` H = Stats NZ's "Accommodation" + "Food and beverage
services", `transportation` I, `finance` K, `real_estate` L excluding owner-occupied property, `professional` M,
`admin` N, `public_admin` O, `education` P, `health` Q). The other lines have their own keys: `farming` ("Agriculture",
ANZSIC A01), `forestry_mining_utilities` ("Forestry, Fishing, Mining, Electricity, Gas, Water and Waste Services",
A02–A05 + B + D), `information_arts_other` ("Information Media, Telecommunications and Other Services", J + R + S),
`owner_occupied` ("Owner-Occupied Property Operation", imputed rent of owner-occupied homes, no employees) and `taxes`
("GST on Production, Import Duties and Other Taxes").

**GDP year.** The YE March 2025 release publishes regional totals for 2025 but industry detail only to YE March 2024.
Apportioning needs the industry detail, so every `gdp`, `gdp_by_industry` and `gdp_parts` value in the app is YE March
**2024** (`gdp_year: 2024`), one year everywhere so ranks compare like with like (DECISIONS D8).

## lenses.json

Produced by `pipeline/build/lenses.py`.

```jsonc
{
  "vintage": "2023 Census",
  "unit": "SA3",                  // the lens unit (gate D6, DECISIONS D6a): "SA3"; "TA" | "SA2" only in trial builds
  "unit_rule": "…",               // how unit values are spread to hexes, quotable in the Almanac
  "values_rule": "…",             // (M5) in words: values hold one entry per NZ land cell, world.json order
  "sparse_rule": {"min_density": 1.0, "density_lens": "density", "lenses": ["age", "overseas_born", …],
                  "text": "…"},   // (M5-fix) census-area lens hexes under 1 resident/km² are drawn faded (also in unit_rule)
  "groups": [{"id": "people", "name": "People"}, {"id": "prosperity", "name": "Prosperity"}, {"id": "knowledge", "name": "Knowledge"},
             {"id": "life", "name": "Daily life"}, {"id": "faith", "name": "Faith"}, {"id": "hazards", "name": "Hazards"},
             {"id": "land", "name": "Land"}],
  "lenses": [{
    "id": "density", "group": "people", "name": "Population", "icon": "l-people", "emoji": "👥",
    "unit": "people / km²", "format": "int|nzd|pct|float|years|category",   // pct values are 0..1 fractions
    "scale": "log|linear|sqrt", "domain": [1, 2000],   // 2nd-98th percentile of the hex values (or as the lens says)
    "ramp": ["#..", "..."], "higher_is": "good|bad|neutral",
    "source": "census23", "vintage": "2023 Census",   // per-lens vintage optional (defaults to the file's)
    "unit_level": "unit|TA|RC|hex",   // where the value comes from: the lens unit, TAs, regions, or the hex itself
    "maori_data": true,               // only on Māori data lenses (see Global rules)
    "maori_caveat": "Māori data: …",  // only on Māori data lenses: the caveat text, also contained in `note`
    "description": "...",             // states the recipe and the spreading rule
    "values": [number|null],          // (M5) per NZ LAND cell only (owner >= 0), in world.json cell order
    "note": "..."                     // required on every lens: the caveat the legend always shows
  }]
}
```

* **Land cells only** (M5, `values_rule`). `values` has exactly one entry per NZ land cell (world.json `owner[i] >= 0`),
  in world.json cell order, so `values.length` = the number of land cells (4,053 in the current R 5 build); a null is a land cell with
  no value. Cells off land have no entry (they are null). The browser expands every lens once at load
  (`web/js/world.js` `expandLensValues`, called by `main.js` and the trailer stage) to one entry per grid cell, null off
  land, so in memory `lens.values[cell]` is unchanged for every reader (map, tooltip, legend, advisors). Builders use
  `lenses.land_values()` / `lenses.expand_values()`. `pipeline.check` FAILs any other length (including the pre-M5
  one entry per cell) and a missing `values_rule`.
* **Spreading** (`unit_rule`; gate D6 chose **SA3**, DECISIONS D6a). Census lenses read Stats NZ's published values
  per lens unit (2023 Census place summaries, source `place_summaries`). Each NZ land hex is sampled at 7 points
  (`_world.unit_samples`; `ta_samples`/`sa2_samples` for the trial units). A unit's usual residents are spread over the
  hexes in proportion to how many of all its sample points fall in each hex, so every unit's people are counted
  exactly once; a unit that no sample hits (450 of 925 SA3s: small urban ones) is added in full to the hex holding the
  centroid of its largest polygon part (or the nearest land hex, if that is water). Then, per hex:
  * density = the hex's people ÷ its land area (the share of its 7 samples inside a unit × the hex area);
  * a **share** (`pct`) = the mean of the units' published percentages, weighted by the people each unit puts in the
    hex; a **household** share (`homeownership`, `internet`, `no_vehicle`) is weighted by households instead: the
    unit's published household count (`families_households` H, 2023) × the share of its people in the hex (people if
    any unit in the hex lacks a household count);
  * a **median** (`age`, `income`, `rent`) is **never averaged**: the hex shows the published median of its **majority
    unit**, the unit with a published median that puts the most people in the hex (ties: more sample points). So
    every median value in the file is a value Stats NZ published for one unit;
  * `deprivation` and `largest_religion` sum the units' published counts (people by NZDep decile, people by
    affiliation), each unit's counts scaled by the share of its people in the hex, and show the median decile / the
    largest affiliation of that distribution.

  `unit_rule` and each lens's `description` state this, and the chosen unit, in words. `unit_rule` also says that
  2023 Census values for SA3 2023 areas are drawn on SA3 2026 polygons (same codes and names, minor boundary edits;
  Inlets Southland District 62500 → 62501, so its 3 residents have no published row on the map). A median lens's note says a hex shows one area's median, so a mixed city hex
  can hide neighbourhoods with very different medians. `NZCIV_LENS_UNIT=TA|SA3|SA2` rebuilds lenses at another unit
  (trial only).
* **`unit_level`** says where a lens value comes from: `unit` (the lens unit above), `TA` (`dairy_density`,
  `sheep_density`), `RC` (`wellbeing`: every hex shows its region's value) or `hex` (land cover, `quakes`).
* **Conservation**: the density lens's people sum to the census usually resident total within 0.5%
  (`CONSERVATION_TOLERANCE`).
* **Nulls**: a lens's null share among land hexes stays under 5% (`LENS_NULL_WARN`), except where documented in the
  lens's `description` (e.g. `wellbeing` is regional; suppressed small units).
* `format: "nzd"` replaces `usd`; `minutes` is gone (the census has no travel time). Weekly money says so in `unit`
  ("NZD per week").
* **Scales and ramps.** `scale: "sqrt"` (new in M4-fix) maps `(√v − √d0) ÷ (√d1 − √d0)`; it is used for skewed
  counts and shares whose mass sits near zero (`developed`, `quakes`, `dairy_density`, `sheep_density`). Every ramp's
  first stop has CIE L* ≥ 20 (lifted off the navy basemap; `lenses.check` FAILs a darker floor), no ramp passes
  through neutral grey (so it cannot be read as "no data"), and the browser draws null land hexes in a hatched cool
  grey with a "no data" swatch in the legend whenever the lens has null land hexes.

**Categorical lenses** (`"format": "category"`): each value is an integer index into `categories` (or null);
`"categories": [{"id": "hindu", "name": "Hinduism", "color": "#…", "description"?: "…"}]` (≥ 2), `ramp` = the
categories' colours in the same order, `"scale": "linear"`, `"domain": [0, n - 1]` (so the ramp stops land exactly on the
colours). The legend shows swatches (click one to show only it) and tooltips show the category name. `check` enforces all
of this.

**The NZ lens set** (ids are a contract with the frontend, which may link to them; PORT_PLAN §5.7, DECISIONS D5.6):

| id | group | format, unit | values | note (legend caveat) |
|---|---|---|---|---|
| `density` | people | `int`, people / km² | census usually resident population ÷ hex land km² | usual residents on census night; randomly rounded counts |
| `age` | people | `float`, years | published median age per unit | noise-protected median; null for very small units |
| `overseas_born` | people | `pct` | born overseas ÷ total stated birthplace | of people who stated a birthplace |
| `maori_descent` | people | `pct` | people of Māori descent ÷ total stated (`maori_data: true`) | the Māori data caveat (Global rules) |
| `te_reo` | people | `pct` | people who can hold a conversation in te reo Māori ÷ total stated (`maori_data: true`) | the Māori data caveat; self-reported ability |
| `income` | prosperity | `nzd`, NZD per year | published median household income per unit | before tax, annual; noise-protected median |
| `rent` | prosperity | `nzd`, NZD per week | published median weekly rent per unit | census rents of all renting households, not market rents of new bonds (MBIE) |
| `deprivation` | prosperity | `int` 1–10, `domain: [1, 10]` | NZDep2023 decile of the hex's middle resident: the units' published counts of residents by the NZDep2023 decile of their SA1, taken in proportion, and the median decile of that distribution | ordinal deciles, area-level not individual, 10 = most deprived; describes areas, never people or iwi (`check` requires "ordinal" and "area" in the note) |
| `homeownership` | prosperity | `pct` | owned + held in a family trust ÷ total stated tenure | household tenure |
| `degree` | knowledge | `pct` | bachelor's degree or higher ÷ people 15+ who stated a qualification | |
| `internet` | knowledge | `pct` | households with internet access ÷ stated | access of any kind, not speed |
| `no_vehicle` | life | `pct` | households with no motor vehicle ÷ stated | |
| `active_travel` | life | `pct` | walk/jog + bicycle + bus + train + ferry ÷ people who stated a main means of travel to work | census day; by usual residence |
| `wellbeing` (optional) | life | `pct` | NZ Health Survey K10 high/very high psychological distress (K10 ≥ 12), adults 15+, age-standardised, latest pooled period, `unit_level: "RC"`, source `nzhs_regional`; null on the Chathams (no estimate) | survey estimates with confidence intervals (≈); one value per region |
| `religion` | faith | `pct` | any religious affiliation ÷ total stated | residents' self-reported affiliation |
| `largest_religion` | faith | `category`: `hindu`, `buddhist`, `islam`, `maori_religions`, `other` | the largest affiliation **other than Christian** (Christian is the largest affiliation on every hex and in every TA at SA3, so a "largest of all" lens drew one colour: DECISIONS D6b); null where no non-Christian affiliation is counted | Christian is the largest affiliation everywhere; Māori religions (Rātana, Ringatū …) are shown as Stats NZ classifies them; carries the Māori data caveat |
| `quakes` | hazards | `int`, events, `scale: "sqrt"` | GeoNet events of type `earthquake`, preferred magnitude ≥ 5 as GeoNet's service selects it on the unrounded magnitude (the interim's `m5` list), since 2000-01-01 (UTC), both query boxes (mainland and Chathams), with an epicentre within 25 km (great circle) of the hex centre, any depth; `unit_level: "hex"`, source `geonet_quakes`; 0 = none (a real zero) | epicentres, not damage or shaking; a 0 is not low seismic hazard (Wellington sits on the Wellington Fault, near the Hikurangi margin) |
| `forest`, `farmland`, `developed` | land | `pct` (`developed`: `scale: "sqrt"`) | LCDB shares (world.json `pct`), `unit_level: "hex"` | LCDB 2023 classes |
| `indigenous_forest` | land | `pct` | LCDB 54 + 69 share, `unit_level: "hex"` | native bush, not exotic plantation |
| `dairy_density`, `sheep_density` | land | `float`, ≈ head per km² of land, `scale: "sqrt"` | Agricultural Production Statistics 2022 total dairy cattle / total sheep by TA (`unit_level: "TA"`, source `statsnz_aps`), spread over the TA's hexes in proportion to their pasture (LCDB 40 + 41): TA total × the hex's share of the TA's pasture ÷ the land of the hex's sample points that fall in TAs with a value; hexes without pasture are 0 (≈); a hex whose samples are mostly in suppressed TAs is null | 2022 values are perturbed for confidentiality; spread over pasture hexes |

* Census lenses (`density` … `largest_religion`, except `wellbeing`) have source `place_summaries` and
  `unit_level: "unit"`; land lenses have source `lcdb` and `unit_level: "hex"`. A census `pct` lens's note mentions
  random rounding. Medians of exactly 0 are a FAIL (missing is null).
* Not in v1: `uninsured`, `veterans` (no NZ census question), `commute` minutes (no travel time in the census), any
  other ethnicity lens. `check` FAILs a US lens id.
* Icons fall back to the emoji until `web/js/icons.js` has them. Groups `faith` and `hazards` sit between `life` and
  `land`. New lenses are appended so existing lenses keep their array positions.
* `lenses.py` defines `check(web_dir)` (presence, the NZ lens ids and their sources, a `note` on every lens, the Māori
  data caveat, `unit`/`unit_rule`, deprivation deciles, religion categories, quake integers, a short coverage summary).
  `pipeline.check` also FAILs a values length other than the land-cell count, a lens value on a water cell
  (`water != 0`, on an owned cell) and checks the density lens's conservation
  with the samples of the file's `unit`.
* **Size**: 479 kB raw / 79 kB gzip at R 5 (M5: 23 lenses × 4,053 land cells). It was 3.6 MB raw / 116 kB gzip
  in M4 with one entry per cell (87% of the bytes were the `null`s of water cells); the land-cells-only encoding
  (the M7 option of DECISIONS D6a, brought forward) cut it by 87%, with identical values after expansion.

## resources.json

Built by `pipeline/build/resources.py` (M5). Eager, ≈ 100 kB raw / 13 kB gzip.

```jsonc
{
  "types": [{"id": "hydro", "name": "Hydro station", "category": "energy|mineral|agri",
             "emoji": "💧", "icon": "r-hydro", "color": "#…",
             "unit": "MW", "description": "...(states the threshold or placement rule)...", "source": "ea_generation"}],
  "items": [{"type": "hydro", "name": "Manapōuri", "x": …, "y": …, "cell": 4321,
             "value": 802.0, "detail": "Meridian Energy, Southland District; 1 unit, commissioned 1972; grid connection MAN2201",
             "region": "STL", "fua": null},
            {"type": "dairy", "name": "Dairy country, Matamata-Piako District", "x": …, "y": …, "cell": 9057,
             "value": 14600, "detail": "≈ 14,600 head in this hex (spread from …'s APS 2022 total of 319,870 head …)",
             "region": "WKO", "fua": null, "ta": "015", "approx": true}],
  "summary": {…},                                     // below
  "notes": ["1 current unit(s) without a position … left out: Junction Road (130 MW, JRD1101)", "…"],
  "agri_rule": {"dairy": {"top_tas": 10, "hexes_per_ta": 3, "cover": "pasture (LCDB classes 40 and 41)"}, "...": {}}
}
```

`types` lists only the types with items, in rank order (the frontend's one-icon-per-cell priority). `notes` lists every
site the rules dropped and why (no position, not producing); `agri_rule` repeats the agri parameters as data.

Types (PORT_PLAN §4, §5.11), with the exact `unit` strings:

| category | types (`unit`) | source |
|---|---|---|
| energy | `hydro`, `geothermal`, `coal_plant` (Huntly's Rankine units, EMI fuel coal/gas), `gas_plant`, `diesel`, `wind`, `solar`, `battery` (`"MW"`) | `ea_generation`: EMI DispatchedGenerationPlant, current units, positioned at their Network Supply Point (NZTM → lon/lat) |
| mineral | `gas`, `oil` (`"km² permit area"`), `gold` (`"kg/yr"`), `coal_mine` (`"tonnes/yr"`), `ironsand` (`"tonnes/yr"`, value always null: withheld) | `nzpam_permits` + seed `pipeline/seeds/petroleum_fields.csv`; `nzpam_gold`; `nzpam_coal`; positions from seed `pipeline/seeds/nzpam_sites.csv` |
| agri | `dairy`, `sheep`, `beef`, `deer` (`"head"`), `kiwifruit`, `vineyard`, `plantation` (`"ha"`) | `statsnz_aps` (Agricultural Production Statistics 2022 final, by TA) + LCDB (`lcdb`, `_world` pct) |

There is no `nuclear`, `pumped_storage` or shale play, and no fisheries type (no open landings-by-port source;
PORT_PLAN §4). Thresholds (M5, decided; each type's `description` states its own):

* **Energy, per site.** EMI rows are units; a site is the `PlantName` without its unit suffix ("Huntly Rankine 1/2/4",
  "Patea unit 1–3", "Kaiwera Downs (Stage 2)", "Tararua stage I/II" + "Tararua Wind Farm 3"; letters such as Ōhau A/B/C
  stay separate stations), per type, and its value is the sum of its units' nameplate MW. Mapped when hydro ≥ 30 MW,
  geothermal, wind, solar and battery ≥ 20 MW, gas ≥ 100 MW, diesel ≥ 50 MW, coal/gas any. Cogeneration units of one
  plant that all repeat one nameplate are counted once (EMI repeats Whareroa's 68 MW on each unit row). Result
  (Dec 2026): 30 hydro, 15 geothermal, 1 coal/gas, 4 gas, 1 diesel, 13 wind, 13 solar, 3 battery; 10,976 MW of the
  fleet's 11,827 MW.
* **Coal mines** ≥ 100,000 tonnes in the year (2024: 7 of 15 listed mines). Private mines publish no production
  (null) and are not mapped. **Gold**: the mines NZP&M reports by mine (Macraes, Waihi; kg in the year); placer gold
  is reported by district only and is not mapped. **Ironsand**: the mines NZP&M lists (Taharoa, Waikato North Head),
  value null (production withheld since 2017). **Oil and gas**: the producing fields named in the seed (field = the
  permit's own operation name; several permits may form one field), value = permit area in km² (not production, not
  additive). The seed also lists Tui, which stopped producing in 2019 and is left off (a `notes` entry says so).
* Item `region` = ISO abbr of the region owning the item's `cell`; `fua` = the cities.json id of the FUA whose
  footprint holds the cell (or whose banner cell it is), else `null`. Agri items also carry `ta` (the TA whose total
  was spread) and `approx: true`; a hex holding several TAs' parts takes the TA giving it the largest value.
* **Positions.** `x`/`y` are the true map position (rounded to 0.1 km); `cell` is the land hex holding it, else the
  nearest land hex whose centre is within 15 km (coastal connection points, mines). Power sites sit at their grid
  connection point (MW-weighted mean of their units' points), except that `pipeline/seeds/ea_poc_pins.csv` pins (a)
  every station more than about 5 km (one hex radius) from its connection point, checked against Wikidata P625 on
  2026-12-02 (M5-fix: Pukenui, Kohirā, White Hill, Cobb, Mahinerangi, Kaiwaikawe, Pāmu Rā ki Whitianga, Lauriston,
  Te Uku, Mokai, Waipori, Waipipi, Rotokawa, Ngā Tamariki, Tararua, Te Rere Hau, Mill Creek; the largest remaining
  offset is ≈ 4.8 km, Turitea) and (b) connection points without coordinates (Harapaki, Kaiwera Downs 2, Patea,
  Te Huka 3, Tauhara, and Junction Road beside McKee, ≈). The `detail` TA is the TA holding the true point (TA
  polygons), not the cell's. `detail` counts "EA dispatch units" (EMI rows), not machines. Each type also lists every
  source behind it in `sources` (agri: statsnz_aps + lcdb; mines: their production source + nzpam_permits +
  linz_gazetteer), and the file has a top-level `sources` list. Mines sit at the
  centroid of the matching NZP&M permit or at a gazetteer settlement, as `nzpam_sites.csv` says per mine (the item's
  `detail` names which). Oil and gas fields sit at the area-weighted centroid of their permits; an offshore field keeps
  its true position at sea and its `cell` is the nearest land hex of its basin's region (Taranaki Basin → TKI) within
  120 km (Māui ≈ 40 km, Maari ≈ 100 km offshore).
* **Agri placement rule** (quoted in each agri type's `description`): (1) take each TA's APS 2022 value (null if
  suppressed); (2) spread it over the TA's hexes in proportion to each hex's area of the matching land cover (pasture,
  LCDB 40 + 41, from `_world` pct, for dairy, sheep, beef and deer; LCDB class 33 for kiwifruit and vineyard and class
  71 for plantation, counted from the 500 m LCDB raster's pixels); a hex split between TAs contributes by its share of
  sample points; (3) the national top N TAs for the type each get an icon on their K hexes holding the most (ties: lower
  cell index); (4) the value is "≈ <n> <unit> in this hex (spread from the TA total)". N × K: dairy 10 × 3, sheep 10 × 3,
  beef 10 × 3, deer 8 × 3, kiwifruit 5 × 4, vineyard 6 × 4, plantation 10 × 3 (20–30 icons each). A share-of-TA
  threshold (the M5 starting rule) was dropped: it put 18 of 19 sheep icons in Dunedin City, because compact TAs have
  large per-hex shares. Plantation is APS farm-survey hectares and undercounts corporate forests (≈, said in the
  description).
* Items are the meaningful sites only. The frontend draws at most one icon per cell at low zoom (the highest-ranked type
  wins) and may show more when zoomed in.

```jsonc
"summary": {
  "note": "Totals of the mapped sites only (each type's threshold applies) ...",
  "national": {"hydro": {"count": 30, "value": 5217.0, "unit": "MW"}, "oil": {"count": 3, "value": null, "unit": "km² permit area"},
               "ironsand": {"count": 2, "value": null, "unit": "tonnes/yr"}},
  "regions":  {"STL": {"hydro": {"count": 1, "value": 802.0, "unit": "MW"}, "...": {}}}   // only types present
}
```

`summary.national` has every type in `types`; `summary.regions` has, per region abbr with at least one item, the types
present there. `value` is the sum of the items' `value` (nulls skipped), or `null` for a type whose values are not
additive (oil and gas permit areas) **or whose items' values are all null** (ironsand: never 0 for "unknown"). Agri
sums are sums of spread values, so they are ≈. Builder check (`resources.check`): v3 type list and units, agri items
carry `ta` and `approx`, no item value 0 written for a missing value, agri icon counts in 10–40, the largest power site
(Manapōuri ≈ 800 MW).

## tas.json

One row per TA on the map (67, world.json `tas` order), **column-oriented**:

```jsonc
{
  "vintage": "2023 Census",
  "fields": [{"key": "population", "label": "Population", "format": "int", "unit": "people", "higher_is": "neutral",
              "source": "place_summaries", "description": "..."}],    // one entry per column, in column order
  "columns": ["code", "name", "region", "regions", "population", "land_km2", "density", "income", "rent", "deprivation",
              "median_age", "overseas_born", "degree", "internet", "homeownership", "te_reo", "maori_descent",
              "no_vehicle", "forest", "indigenous", "crop", "pasture", "developed", "fua", "cell",
              "religion", "largest_religion", "quakes"],
  "rows": [["001", "Far North District", "NTL", ["NTL"], …, "2001", 1234, …]]
}
```

`rows[i][j]` is column `columns[j]` of TA i; `fields` describes each column (`fields[j].key == columns[j]`).
`format` is one of the lens formats (`int`, `float`, `pct`, `nzd`, `years`) plus `text` and `km2`; as in lenses, `pct`
values are **0..1 fractions**. Categorical columns (`largest_religion`) are `text` (the category id), not `category`.

* Metrics come from the **published TA values** (`place_summaries`, TALB rows; Auckland is TA 076) computed exactly
  as the matching lenses (lens `age` → `median_age`, `rent` → weekly median rent). A field read straight from one
  published value (`population`, `income`, `rent`, `median_age`, `te_reo`, `maori_descent`, `homeownership`,
  `internet`, `no_vehicle`) says "Stats NZ's published TA value"; a derived field (`deprivation`: the median decile of
  the published counts; `overseas_born`, `degree`: sums of published percentages; `religion`: a ratio of published
  percentages; `largest_religion`: the largest of the published counts) says "derived from Stats NZ's published TA
  counts/percentages". Stats NZ publishes no TA NZDep decile. `land_km2` is Stats NZ `LAND_AREA_SQ_KM`;
  `density` = census usually resident population ÷ `land_km2` (people / km²).
* `region` = the ISO abbr of the region holding the TA's largest land part; `regions` = every region the TA touches,
  largest land part first (format `text`, a list; a one-region TA has a one-item list).
* Land shares (`forest`, `indigenous`, `crop`, `pasture`, `developed`, same groupings as world.json `pct`) are the mean of
  the hex shares over the TA's sample points (`_world.ta_samples`: a hex counts once per sample of the TA in it).
* `fua` is the cities.json id of the FUA holding the largest share of the TA's population, or `null`.
* `cell` (format `int`) is a representative NZ land cell: the TA's own hex (world.json `ta`) nearest the centroid of
  its largest polygon part (every TA owns at least one hex, DECISIONS D2b), so a TA smaller than a hex can still be
  ringed and framed.
* `te_reo`, `maori_descent` and `largest_religion` are Māori data (Global rules): their `fields[]` entry carries
  `maori_caveat`, also contained in its `description`. `largest_religion` is the largest affiliation other than
  Christian, as in the lens. `quakes` is the count of GeoNet M ≥ 5 epicentres (type `earthquake`) since 2000 inside the TA's full
  Stats NZ polygon, i.e. its land and sea to 12 nmi (int, 0 = none, a real zero), from the same helper
  (`lenses.quake_events`, `quakes_per_ta`) as the `quakes` lens and disasters.json. `deprivation` is the TA's median
  NZDep2023 decile (`int` 1–10, same rule as the lens over the TA's published counts).
* `tas.py` defines `check(web_dir)`: columns and fields, rows in world.json `tas` order, region abbrs, land cells,
  pct fractions, deciles, religion ids, quake integers, the Māori data caveat in the three Māori columns.
* A column whose source interim is missing is all null. `null` always means no data.

## Optional map-layer files

Every file below is **optional**: the app and `check` work without it, and each owning builder validates its own file with
a `check(web_dir)` (see Pipeline conventions). Shared rules:

* Top level always has `"version": 1`, `"vintage"` (a human string, or `{part: string}`), and `"sources": [source ids]`
  (sources.json ids, so the Almanac can cite them).
* `cell` = a world.json cell index (pointy-top odd-r, `row * cols + col`); a site's `cell` is a NZ land cell (`owner >= 0`)
  unless stated. `x`, `y` = map km (a site's true position). `ta` = 3-digit TA code from world.json `tas` (or null),
  `fua` = a cities.json `id` (or null), `region` = ISO 3166-2:NZ suffix.
* Money is **NZD** (not thousands or millions) unless the key says otherwise (`_mnzd`); weights are **tonnes** (`_k`
  thousand tonnes), distances km, freight work tonne-km; shares are 0..1 fractions; `null` = unknown, never `0`. A
  value that is a sum of randomly rounded counts says so (`rounded: true` at file level, or `approx: true` on the value).
* Rules that pick things (districts, wonders, routes, sites) are published inside the file as text (`rule` / `rules`) so
  the UI and the Almanac can quote them.
* Nothing joins a cell inside the Chathams inset frame to a cell outside it (links, paths, routes).
* **Loading** (browser): `infrastructure`, `defence`, `wonders`, `trade` load eagerly right after the first frame (keep
  each **under ~300 kB**); `citizens`, `districts`, `disasters` load on demand with `app.loadData(name)` (each under
  ~600 kB).

### citizens.json (lazy)

Per FUA, the citizen mix for the City View's person icons, from the 2023 Census (`census23`), built by
`pipeline/build/citizens.py`. FUA counts are sums over the FUA's SA2s (SA2 → FUA from the 2026 concordance). census23
keeps these topics by SA2 only, so an SA2 split between FUAs (or partly outside every FUA) is shared out by the census
population of its SA1s in each part (≈; the same shares as the cities.json GDP apportionment). Counts are randomly
rounded to base 3 by Stats NZ and cells under 6 are suppressed: a suppressed cell is left out of a sum (never 0)
(`rounded: true`). Figures are computed in the pipeline with **largest-remainder rounding** (each row's figures sum
exactly to its `figures` count), so the frontend only draws icons.

```jsonc
{
  "version": 1, "vintage": "2023 Census", "year": 2023,
  "sources": ["census23", "place_summaries", "statsnz_concordance"], "rounded": true,
  "figures": {"workforce": 20, "age": 10, "commute": 10},   // icons per row (education/nativity have no figures)
  "rows": {"workforce": "Employed people 15+ by occupation (ANZSCO major group), where they live", "age": "…",
           "commute": "…", "education": "…", "nativity": "…"},
  "groups": {   // the categories of each row, in display order
    "workforce": [{"key": "executive", "label": "Managers", "icon": "c-executive", "lines": "VAR_2_701"},
                  {"key": "professional"}, {"key": "technician"}, {"key": "healer"}, {"key": "clerk"},
                  {"key": "service"}, {"key": "maker"}, {"key": "labourer"}],
    "age": [{"key": "child"}, {"key": "young"}, {"key": "midlife"}, {"key": "elder"}],
    "commute": [{"key": "drove"}, {"key": "passenger"}, {"key": "transit"}, {"key": "walk_cycle"}, {"key": "home"}, {"key": "other"}],
    "education": [{"key": "none"}, {"key": "school"}, {"key": "post_school"}, {"key": "bachelors"}, {"key": "postgraduate"}],
    "nativity": [{"key": "nz_born"}, {"key": "pacific"}, {"key": "asia"}, {"key": "uk_ireland"}, {"key": "other_overseas"}]
  },   // every entry has "label", "lines" (the VAR_* fields summed, "VAR_a + VAR_b") and a suggested "icon" id
       // (existing c-* art ids; fall back to a person)
  "rule": {"specialist_high": 1.5, "specialist_low": 0.67, "min_share": 0.01, "max_high": 4, "max_low": 2,
           "median_min_share": 0.6, "unreliable": ["small_regional"], "text": "…(quote this in the UI)…"},
  "national": { /* a row for NZ (sum over every SA2); "specialists": [] and no "reliable" */ },
  "cities": {"1004": { /* a row */ }}   // every cities.json id; a city with no published cell in any row → null
}
// a row:
{
  "workforce": {"total": …, "counts": {"executive": …, …}, "shares": {"executive": 0.2, …},
                "figures": {"executive": 4, …}} | null,
  "age": {"total": …, "counts": {…}, "shares": {…}, "figures": {…}, "median": 38.1 /* published only, else null */,
          "median_core": {"area": "Wellington", "share": 0.482, "value": 34.9} /* only when median is null by the rule */} | null,
  "commute": {"total": …, "counts": {…}, "shares": {…}, "figures": {…}} | null,
  "education": {"total": …, "counts": {…}, "shares": {…}, "degree_plus": 0.27} | null,
  "nativity": {"total": …, "counts": {…}, "shares": {…}, "overseas_born": 0.29} | null,
  "specialists": [{"row": "workforce", "key": "professional", "share": 0.40, "national": 0.27, "ratio": 1.5}],
  "reliable": true   // false for small regional centres (cities.json fua_class small_regional)
}
```

* Workforce = the 8 ANZSCO major groups (census occupation by usual residence, `VAR_2_701..708`): `executive`
  Managers, `professional` Professionals, `technician` Technicians and trades workers, `healer` Community and personal
  service workers, `clerk` Clerical and administrative workers, `service` Sales workers, `maker` Machinery operators
  and drivers, `labourer` Labourers. The residual category (`VAR_2_709`) is left out.
* Age (5-year groups `VAR_1_49..67`): `child` 0–14, `young` 15–34, `midlife` 35–64, `elder` 65+. `median` is Stats NZ's
  published median age (place_summaries): for NZ the national value; for a city its principal urban area's value
  (largest Urban Rural area of the urban core) when that area holds ≥ `median_min_share` (60%) of the FUA's people,
  else null (DECISIONS D5.9, the cities.json rule). Never computed from bands. When `median` is null by that rule and
  the principal urban area has a published median, `median_core` (`{area, share, value}`) keeps it apart, for the UI
  to show labelled as that urban area's; otherwise the key is absent.
* Commute (main means of travel to work on census day, by usual residence, `VAR_2_773..783`): `drove` (private +
  company car, truck or van), `passenger`, `transit` (public bus + train + ferry), `walk_cycle` (walk or jog +
  bicycle), `home` (worked at home), `other`. "Did not go to work today" (`VAR_2_774`) and "not elsewhere included"
  are **not** in `total`, so commute shares are of people who travelled to work or worked at home that day.
* Education (highest qualification, people 15+, `VAR_2_238..249`): `none`; `school` = level 1–3 certificates +
  overseas secondary school (Stats NZ's level 1–3 certificates combine NCEA and post-school level 1–3 certificates, so
  they cannot be split); `post_school` = level 4 certificate + level 5–6 diplomas; `bachelors` = bachelor's degree and
  level 7; `postgraduate` = postgraduate and honours, master's, doctorate. `degree_plus` = (bachelors + postgraduate)
  ÷ total.
* Nativity (birthplace broad geographic areas, `VAR_1_124..132`): `nz_born`, `pacific` (Pacific Islands), `asia`,
  `uk_ireland`, `other_overseas` (Australia, rest of Europe, North America, Middle East and Africa, other). The four
  overseas keys sum to `overseas_born` (= 1 − the NZ-born share). There is no "born in this region" equivalent.
* A row's `total` is the sum of its category counts (people who gave an answer in those categories; "not elsewhere
  included" left out), so `counts` always add up to `total` exactly. `counts` are whole people (sums of rounded counts,
  then rounded); `shares` = count ÷ `total`, 3 decimals; every category of a row is present (a category can be 0). A row
  is null when a category has no published cell at all (suppressed), never zeros. `check` verifies every row's
  categories sum to its total and figures to the row's icon count.
* `specialists`: categories of any row whose share is ≥ 1.5× (up to 4, strongest first) or ≤ 0.67× (up to 2,
  strongest first) the national share; categories under 1% both in the city and nationally are skipped as noise.
  Ratios are computed from unrounded shares. Use them for the up/down chevrons and the "great person" call-out.
  Labels are plain words (the census's own names; no game's unit names).
* `reliable` is false for small regional centres (23 FUAs in 2023): with a few thousand people per row, base-3 rounding
  and suppression move shares by more than a point.

### districts.json (lazy)

Real industry specialisation from Stats NZ Business Demography (`statsnz_business_demography`, employee counts (EC) at
February, by ANZSIC06 division, subdivision and group), as strategy-game districts, built by
`pipeline/build/districts.py`. FUA values are **sums of member SA2s** (SA2 → FUA via `statsnz_concordance`; an SA2 split
between FUAs is shared out by the census population of its SA1s, the cities.json GDP apportionment shares, ≈); TA
values are published directly. LQ = (FUA EC in the district's codes ÷ FUA total EC) ÷ (the same ratio for NZ, the
published `RTotal`). The total is the `Total` industry row. EC is randomly rounded and nothing is suppressed
(`rounded: true`), so small cells are fuzzy and sums are ≈; the UI prefixes LQs and job counts with ≈.

```jsonc
{
  "version": 1, "vintage": "Stats NZ Business Demography, February 2026", "year": 2026, "prev_year": 2025,
  "sources": ["statsnz_business_demography", "statsnz_concordance"], "rounded": true,
  "rule": {"min_lq": 1.25, "min_jobs": 150, "min_share": 0.01, "job_floor": 100, "specialty_lq": 3.0,
           "specialty_jobs": 600, "specialty_share": 0.005, "max_per_city": 5, "harbor_needs_water": true,
           "river_step_r": 0.8, "badge_lq": 6.0, "badge_share": 0.03, "text": "…(quote this in the UI)…",
           "ta_note": "…", "rounding": "Stats NZ: \"…randomly rounded…\"",
           "council_seats": [{"council": "Northland Regional Council", "region": "01", "town": "Whangārei"}, …]},
  "catalog": [{
    "id": "campus", "name": "Campus", "icon": "d-campus", "color": "#4a7bd0",
    "anzsic": ["M691", "P810", "M700", "J542", "J592"],   // ANZSIC06 codes summed for the district's score (disjoint)
    "sub": {"P810": "Universities and polytechnics", "M700": "Computer systems design", …},   // the listed specialities
    "badge": {"id": "scientific", "label": "Knowledge city", "labels": {"P810": "University town", "M700": "Tech city", …}},
    "description": "…", "caveat": null | "…"
  }],
  "industries": {"C113": {"title": "Dairy Product Manufacturing", "nz_emp": 15500}},   // every catalogue code and
                                                    // every code in a city's top list; Stats NZ's titles
  "national": {"emp": 2446100},
  "cities": {"1004": {
    "emp": …, "tas": ["047", "…"],                  // member TAs (cities.json tas; links only, sums are over SA2s)
    "top": [{"anzsic": "O751", "emp": …, "lq": 4.9, "oty_pct": 0.021}],   // up to 8 groups by LQ (≥ min_jobs);
                                                    // oty_pct = change in EC from the previous February
    "districts": [{"id": "government_plaza", "lq": 3.59, "emp": …, "share": 0.174,
                   "sub": "O751", "sub_lq": 4.88, "sub_emp": …,   // strongest speciality (null if none ≥ min_jobs, LQ > 1)
                   "via": "broad",            // "broad" (the district passes) | "specialty" (only a speciality does)
                   "strength": …}],           // jobs above the national norm, emp − emp/LQ: the ranking key
    "badge": {"id": "governmental", "label": "Capital city", "district": "government_plaza",
              "basis": "business_demography",
              "text": "Central government administration: ≈4.9× the national share of jobs"} | null,
    "council_seat": ["Greater Wellington Regional Council"]   // only on FUAs holding a regional council head office
  } | null},                                       // null: no member SA2 has EC data (none in 2026)
  "tas": {"047": {"emp": …, "districts": [["government_plaza", 4.4, …]]}}   // [id, lq, emp], same rule
}                                                    // (no Harbour water test), every TA with a total
```

Districts (fixed ids, in this order; the ids stay as in v2 because the art and City View key on them, the names are NZ
English). Every code was checked against the Business Demography February 2026 industries table (the builder fails if
one is missing). ANZSIC06 classes (4 digits) are not published, so the finest level is the group:

| id | name | summed ANZSIC06 | specialities (`sub`) | badge id |
|---|---|---|---|---|
| campus | Campus | M691, P810, M700, J542, J592 | P810 tertiary education, M691 scientific research, M700 computer systems design, J542 software publishing, J592 data processing and hosting | scientific |
| commercial_hub | Commercial hub | K | K62 finance, K63 insurance and superannuation, K64 auxiliary finance and insurance | commercial |
| industrial_zone | Industrial zone | C, B06, B07, B08, A030 | C113 dairy products, C111 meat, C121 beverages, C14 wood products, A030 forestry and logging, C151 pulp and paper, C211 basic ferrous metal, C213 basic non-ferrous metal, B060 coal, B080 metal ore, B070 oil and gas | industrial |
| harbor | Harbour | I48, I521 | I48 water transport, I521 water transport support (ports) | maritime |
| theater_square | Theatre square | R90, J55, J56 | R900 creative and performing arts, J551 film and video, J56 broadcasting | cultural |
| entertainment_complex | Entertainment complex | H440, R913, R920 | H440 accommodation, R913 amusement and recreation, R920 gambling | entertainment |
| aerodrome | Aerodrome | I490, I522 | I490 air transport, I522 airport operations | aviation |
| government_plaza | Government plaza | O751, O754, O771, O772 | O751 central government administration, O754 justice, O771 public order and safety, O772 regulatory services | governmental |
| encampment | Defence base | O760 | O760 defence | defence |
| aqueduct | Aqueduct & dam | D26, D27, D28 | D261 electricity generation, D263 electricity distribution, D28 water supply and drainage | utility |

Local government administration (O753) is left out of Government plaza: every district has a council. There is no
published "Parliament" group (the v2-era O755 does not exist in the file).

* **Rule** (also in `rule.text`): a district appears when its summed LQ ≥ 1.25 and it has ≥ `min_jobs` (150) jobs or
  ≥ 1% of the FUA's jobs, and never fewer than `job_floor` (100) (`via: "broad"`), or when one of its specialities has
  LQ ≥ 3 with ≥ `specialty_jobs` (600) jobs or ≥ 0.5% of the FUA's jobs, and never under `min_jobs`
  (`via: "specialty"`). Districts are ranked by `strength` (the larger of the district's and its qualifying
  speciality's), up to 5. Harbour needs a footprint hex that is water or next to water, or that a world.json river
  crosses (rivers sampled every 0.8 R). The floors were scaled from the US ones (1,000 and 5,000 → 150 and 600, PORT_PLAN
  §8.1) plus the NZ `job_floor`, and checked on the 2026 build: Auckland gets 4 districts, Gisborne 2.
* **Badge** = the strongest district's `badge`, unless a listed district has LQ ≥ `badge_lq` (6) and ≥ `badge_share`
  (3%) of the FUA's jobs, in which case the strongest such district. The label is the speciality's nickname
  (`labels[sub]`) when that speciality has LQ ≥ 3, else the district's generic nickname. `text` quotes the LQ with ≈.
  NZ vocabulary:

  | badge id | generic | speciality nicknames |
  |---|---|---|
  | scientific | Knowledge city | P810 University town · M691 Research town · M700, J542, J592 Tech city |
  | commercial | Finance city | K62, K64 Finance city · K63 Insurance city |
  | industrial | Factory town | C113 Dairy town · C111 Meat-works town · C121 Wine country · A030, C14, C151 Timber town · C211, C213 Smelter town · B060, B080 Mining town · B070 Energy town |
  | maritime | Port town | |
  | cultural | Arts city | R900 Arts city · J551 Film town · J56 Media city |
  | entertainment | Tourism town | (H440 accommodation, R913, R920) |
  | aviation | Air hub | |
  | governmental | Government town | Wellington (cities.json `capital`): "Capital city"; a regional council head-office FUA whose O751 speciality qualifies: "Council seat" |
  | defence | Defence town | |
  | utility | Power town | D28 Waterworks town |

  "Wine country" is read from C121 Beverage Manufacturing (the wine class C1214 is not published; C121 also counts
  breweries and soft-drink makers; the Industrial zone `caveat` says so).
* Council seats (`COUNCIL_SEATS`, `rule.council_seats`): the regional council head-office towns, verified on the
  councils' own websites on 2026-12-02 (Internet Archive copies of the official pages where the site refused a normal
  client; the URLs are in the builder): Whangārei, Auckland, Hamilton, Whakatāne, Gisborne, Napier, Stratford,
  Palmerston North, Wellington, Greymouth (Paroa), Christchurch, Dunedin, Invercargill, Richmond (Tasman), Nelson,
  Blenheim. Each town is matched to the FUA holding most SA1s of its Urban Rural area (by name, in its region); the
  Chatham Islands Council (Waitangi) has no FUA.
* No college-town fallback: v2 needed one because BLS withheld Campus jobs; Business Demography withholds nothing, so
  Campus (with its P810 "University town" nickname) is always measured and `basis` is always `business_demography`.
* Business Demography counts salary and wage earners (from tax data) at the business location in February. It leaves
  out the self-employed without employees, and counts jobs where the business unit is, not where workers live. Stats NZ
  warns that fine area-by-industry figures are less reliable. It has no pay data, so v2's `avg_pay` is gone, and with no
  suppression v2's `suppressed`/`lower_bound` fields are gone too.
* The `encampment` district (id kept for the art; shown as "Defence base", badge id `defence`, M5-fix: no war
  vocabulary) is O760 Defence employees (NZDF staff on payroll where the business register places the unit).
  defence.json `cities` adds the curated sites: the City View shows a Defence base when either file has one.
* **FUA job counts** (M5-fix): Business Demography counts jobs at the workplace, so a SA2 split between FUAs goes
  whole to its main FUA (`statsnz_concordance` `sa2_main`), not shared out by residents; defence.json uses the same
  rule, so Palmerston North's O760 is 3,000 in both files (it was 3,489 here when Ōhakea's SA2 was shared by
  residents).

### infrastructure.json (eager)

Tile improvements: roads, rail and the Cook Strait ferry rasterised onto hex links (no polylines), plus ports and
airports as sites. Built by `pipeline/build/infrastructure.py` from `natural_earth_roads` (NE 1:10m roads, NZ subset,
public domain; DECISIONS D5.2), `kiwirail` (KiwiRail line sections with freight status, CC BY 4.0), `nga_ports`
(World Port Index NZ, public domain; optional seed `pipeline/seeds/port_tonnage.csv`), `ourairports` (public domain;
optional seed `pipeline/seeds/airport_pax.csv`) and `statsnz_intl_travel` (CC BY 4.0). Under ~300 kB (M5 build: 56 kB).

```jsonc
{
  "version": 1,
  "vintage": {"roads": "Natural Earth v5.1.2 (1:10m)", "rail": "KiwiRail ArcGIS layers, retrieved 2026-12-02",
              "ports": "World Port Index (NGA Pub 150), NZ mirror; no tonnage",
              "airports": "OurAirports airports.csv, retrieved …; Stats NZ International travel: September 2026 (…)"},
  "sources": ["natural_earth_roads", "kiwirail", "nga_ports", "ourairports", "statsnz_intl_travel"],
  "rules": {"roads": "…", "rail": "…", "ferry": "…", "ports": "…", "airports": "…"},   // selection rules, quotable in the UI
  "road_classes": [{"id": "motorway", "name": "Motorway"}, {"id": "state_highway", "name": "State highway"},
                   {"id": "ferry", "name": "Ferry"}],
  "rail_tiers": [{"id": "main", "name": "Main line"}, {"id": "secondary", "name": "Secondary line"},
                 {"id": "ferry", "name": "Rail ferry"}],
  "hubs": {"international": "International airport", "regional": "Regional airport"},
  "roads": [[3721, 3722, 1, "SH1"]],   // [cell a, cell b, class index, route name or null]; a < b, neighbours, unique pair
  "rail": [[3721, 3845, 0, "North Island Main Trunk"]],   // [a, b, tier index, KiwiRail line name or null]; same rules
  "ports": [{"id": "wpi-55080", "name": "Tauranga", "wpi_name": "Tauranga", "type": "coastal", "rank": 1 | null,
             "tonnes": … | null, "year": … | null, "basis": "…" | null,     // seed; null without it
             "harbour_size": "large|medium|small|very small" | null,       // WPI harbour size
             "x": …, "y": …, "cell": …, "ta": "023", "fua": "1003" | null, "region": "BOP"}],  // sorted by tonnes, then name
  "airports": [{"id": "AKL", "icao": "NZAA", "name": "Auckland International Airport", "city": "Auckland" | null,
                "hub": "international|regional",
                "passengers": … | null, "passengers_prev": … | null,   // prev = the year before (international only)
                "passengers_basis": "…" | null, "approx": false, "year": 2026 | null,
                "x": …, "y": …, "cell": …, "ta": …, "fua": … | null, "region": "AUK"}]   // passengers desc, nulls last
}
```

* **Links** join **neighbouring** cells, at least one end on NZ land (`owner >= 0`), except ferry links, which may join
  water cells. Each line is sampled every 0.4 R, gaps are filled by a hex line walk, and a cell the line only clips at a
  corner is dropped. A pair appears once, with its best (lowest) class. No link crosses the Chathams inset frame.
* **Road classes**: 0 `motorway` = NE `type == "Major Highway"` (11 NZ features: the Auckland and Wellington
  motorways); 1 `state_highway` = every other NE road in the NZ frame (`type` "Secondary Highway", 285 features with an
  SH number, and `type` "Road", 25 unnumbered features that mostly follow state highways; drawn without a name);
  2 `ferry`. Route names "SH1", "SH25A" … are NE's numbers; where several share a link the lowest number wins (then
  the suffix). An NZTA State Highway switch is possible if its licence is confirmed (DECISIONS D5.2); not built.
* **Rail tiers**: 0 `main` (North Island Main Trunk, Main North Line, Main South Line, East Coast Main Trunk, Midland
  Line), 1 `secondary` (other drawn lines), 2 `ferry`. Drawn: KiwiRail status `open` (freight Live), `metro`
  (Johnsonville, Melling, Onehunga, Manukau: metro passenger trains only) and `unknown` (short network sections outside
  the freight layer: East Link, Southdown, Oamaru Port). **Excluded**: `mothballed` (freight Non-Operational, no metro
  service, e.g. Stratford–Okahukura, Napier–Gisborne beyond Wairoa, Dargaville) and `heritage` (Taieri Gorge, Weka
  Pass, Kingston). The link's name is the KiwiRail line name with the most samples on it (main lines first).
* **Ferry**: the Wellington–Picton Cook Strait crossing only (the NE "Ferry Route" feature with one end within 15 km
  of each terminal), a chain of neighbouring cells drawn dashed, in both `roads` (class 2) and `rail` (tier 2). Where a
  chain end misses the road or rail network, a short hex walk (≤ 2 rings) joins it to the nearest network cell, so the
  crossing joins what it carries. Other ferries (Foveaux Strait, Hauraki Gulf) are not drawn.
  Natural Earth road work is map art, not statistics.
* **Ports**: the 22 NZ ports of the NGA World Port Index (`type` always `coastal`), named in their usual NZ form with
  macrons (`wpi_name` keeps the WPI spelling, e.g. "Wanganui", "Manukau Habour"). `harbour_size` maps the WPI code
  directly (L/M/S/V; M5-fix: "S" was read as a suppression sentinel and became null). Whangārei is placed at Northport,
  Marsden Point (LINZ Gazetteer), not the WPI town-wharf point 6.7 km away. `tonnes` (total cargo) comes only
  from the seed (Ministry of Transport or port company annual reports) with its `basis` and `year`; there is no keyless
  official series by port (MoT FIGS port tables stop at March 2016 and transport.govt.nz blocks scripts), so without the
  seed `tonnes`, `year`, `basis` and `rank` are null and ports sort by name. `rank` is set only on ports with tonnes.
* **Airports**: OurAirports NZ airports (no heliports, seaplane bases or closed fields) with `scheduled_service = yes`,
  corrected by a hand-checked list in `sources/nz_airports.py` `SCHEDULED_FIX` (M5-fix: Ōtaki dropped, a private
  airfield; Kāpiti Coast/Paraparaumu added, Sounds Air and Air Chathams timetables) (30 in M5, including Chatham Islands Tuuta and Pitt Island in the inset). `id` = IATA, else ICAO, else the
  OurAirports ident. `hub` `international` for AKL, CHC, WLG and ZQN, `regional` for the others. `passengers` =
  Stats NZ short-term international arrivals (overseas visitors + returning NZ-resident travellers, by the airport where
  they cleared Customs, year ended the latest release month; Table 8 lists only AKL, CHC, ZQN, WLG), not ≈; plus
  domestic passengers from the seed when present (then `approx: true` and the basis says so). Null when neither
  exists. `passengers_prev` is the year before, for the international-only figure. `city` = OurAirports municipality,
  else the name of the city whose footprint holds the cell, else null. There is no cargo series.
* A site's `cell` is the NZ land cell at its point, else the nearest within `ceil(10 km / (√3 R))` rings (2 at R 5);
  `x`/`y` stay the true position (a port's may be on water). `ta` (from world.json `tas`), `fua` (the cities.json
  footprint holding the cell, or null) and `region` (ISO suffix) come from that cell.
* `check` (in `infrastructure.py`): keys, class lists, link shape/order/neighbours/uniqueness, land rule (ferry
  excepted), inset frame, ferry touching each network at both ends (WARN), site cells on land, ta/fua/region ids,
  non-negative numbers with no 0 placeholders, rank only with tonnes, passengers only with a basis, size.

### trade.json (eager, conditional)

Freight "trade routes" between regions, from the National Freight Demand Study 2017/18 (`mot_freight`; Ministry of
Transport, report by Richard Paling Consulting et al., October 2019). transport.govt.nz blocks scripts, so the report
PDF is fetched from the pinned Internet Archive snapshot `20210224185745` of the Ministry's own file (DECISIONS D5.5;
the manifest records both URLs), and its four origin-destination tables are read with a small stdlib PDF text
extractor. **Built only when the `mot_freight` interim exists**; otherwise the builder prints a NOTE and writes nothing,
the file is absent and the app hides the layer. Built by `pipeline/build/trade.py` (after infrastructure, whose links the drawn paths follow).

`mot_freight` interim (`pipeline/sources/mot_freight.py`):

```jsonc
{"title": "National Freight Demand Study 2017/18", "year": "2017/18",
 "unit": "million tonnes, as printed (one decimal; 0.0 = under 0.05)", "archived": true,
 "urls": {"original": "https://www.transport.govt.nz/…/NFDS3-Final-Report-Oct2019-Rev1.pdf", "snapshot": "20210224185745",
          "downloaded": "https://web.archive.org/web/20210224185745id_/…"},
 "zones": [{"id": "NTL", "name": "Northland", "regions": ["NTL"]}, "…",
           {"id": "TNM", "name": "Tasman, Nelson and Marlborough", "regions": ["TAS", "NSN", "MBH"]}, "…"],  // 14, table order
 "modes": [{"id": "road", "name": "Road"}, {"id": "rail", "name": "Rail"}, {"id": "coastal", "name": "Coastal shipping"}],
 "tables": {"all": [[11.9, 1.7, …]], "road": […], "rail": […], "coastal": […]},   // [origin][destination], 14 × 14
 "table_titles": {"all": "Total movements by all modes in 2017/18 (m tonnes)", "…": "…"},
 "summary": {"total_m": 278.3, "within_m": 216.2, "inter_regional_m": 62.1,    // sums of the printed cells
             "by_mode_m": {…}, "worst_mode_sum_gap_m": 0.1,
             "printed_total_m": {"all": 278.7, "road": 258.5, "rail": 15.6, "coastal": 4.6}}}   // printed grand totals
```

The parser checks every row and column against its printed total (± rounding), that the executive summary's copy of
the all-modes table equals the main report's, and that the printed all-modes total is 278.7.

```jsonc
{
  "version": 1, "vintage": "National Freight Demand Study 2017/18 (final report, October 2019) (Internet Archive copy)",
  "year": 2018, "period": "year to June 2018 (2017/18)", "sources": ["mot_freight"], "approx": true,
  "rule": "The 15 largest freight flows by tonnes between different zones …",   // quote in the UI
  "path_note": "The study gives a flow's origin and destination regions, not its route: …",   // quote in the UI
  "units": {"tonnes_k": "thousand tonnes", "tkm_m": "million tonne-km"},
  "modes": [{"id": "road", "name": "Road"}, {"id": "rail", "name": "Rail"}, {"id": "coastal", "name": "Coastal shipping"}],
  "commodities": {},                               // empty: the commodity tables are not read (top_commodity is null)
  "national_tonnes_k": {"total": 278700, "inter_regional": 62500,     // printed total less the within-zone cells
                        "by_mode": {"road": 258500, "rail": 15600, "coastal": 4600}},
  "zones": [{"id": "WKO", "kind": "region", "name": "Waikato", "short": "Waikato", "regions": ["WKO"],
             "cities": ["1002", "…"],              // FUAs whose main region (cities.json regions[0]) is in the zone
             "tas": 10,                             // TAs whose largest part (in cells) is in the zone
             "anchor": {"cell": …, "x": …, "y": …, "city": "1002" | null} | null,
             "partners": [["BOP", 10000.0, "road"]],   // top 5 partner zones: [zone, tonnes_k both ways, top mode]
             "totals_tonnes_k": {"within": …, "other_zones": …}}],   // sorted by id; the Chathams are not a zone
  "routes": [{"a": "AUK", "b": "WKO", "rank": 1, "tonnes_k": 7800.0, "tkm_m": null, "value_mnzd": null,
              "approx": true, "modes": {"road": 0.9359, "rail": 0.0641, "coastal": 0.0} | null, "top_mode": "road",
              "top_commodity": null, "dist_km": 113, "path": [7648, 7788, "…"]}]   // rank order (tonnes, desc)
}
```

* **Zones** are the study's 14: 13 regions (`kind: "region"`) and Tasman + Nelson + Marlborough as one zone
  (`id: "TNM"`, `kind: "region_group"`, `short` "Tasman–Nelson–Marlborough"), because the study publishes them
  together. The Chathams are off-network. `anchor` = the biggest city's banner cell, or (no city) the land cell nearest
  the middle of the zone's cells.
* **Routes**: inter-zone flows only, both directions summed from the all-modes table; anchors ≥ `MIN_KM` 60 km apart;
  the `TOP_N` 15 largest by tonnes are kept (ties by zone ids). `tonnes_k` = printed million tonnes × 1000, so values
  are multiples of 100 kt (±50 kt). `modes` are shares of road + rail + coastal from the three mode tables (sum to 1;
  null if all three print 0.0). `tkm_m` and `value_mnzd` are null (the study has neither by region pair);
  `top_commodity` is null. M5-fix lowered MIN_KM from 80 to 60 so the largest flow, Waikato–Bay of Plenty (10.0 m t;
  Hamilton and Tauranga are 79 km apart on the map), is route #1; `rule` names any flow big enough for the list that
  is still left out for distance (none in the 2026 build). The app draws each route along its `path`. `path` is a chain of neighbouring cells from `a`'s
  anchor to `b`'s along the cheapest links (step costs motorway 1.0 < state highway 1.2 < rail 1.6 < ferry 2.0 <
  cross-country 4 < water 10; the Cook Strait ferry joins the islands): a drawing aid, not data.
* Values are the study's modelled estimates (≈), in **thousand tonnes**; say so in the UI.
* `check` (in `trade.py`): keys, zone kinds/regions (no CIT)/anchors on land/known cities, route zones, positive
  tonnes, `value_mnzd` null, mode shares sum to 1, paths join the anchors through neighbours, rank order, no duplicate
  pairs, size.

### defence.json (eager; was military.json)

Built by `pipeline/build/defence.py` from the curated seed `pipeline/seeds/nzdf_sites.csv` (source `nzdf_sites`,
`pipeline/sources/nzdf.py`: 10 camps and bases, each position copied from a cited LINZ Gazetteer name_id, OurAirports
ident or Wikidata item and re-checked to be within 0.5 km of it, each shown to be in use by a cited NZDF Annual Report
page), national personnel from the NZDF Annual Report 2026 (source `nzdf_personnel`, read from the PDF; an Internet
Archive copy, because nzdf.mil.nz answers 502), and Business Demography O760 Defence employees by SA2. About 11 kB. The
advisor and copy are titled **"Defence"** and describe presence and capability, never conquest. No spending, no
regional personnel, no ranges list, no per-base headcount.

```jsonc
{
  "version": 1,
  "vintage": {"sites": "nzciv curated NZDF sites (seed retrieved 2026-12-02)",
              "personnel": "NZDF Annual Report 2026, personnel as at 30 June 2026 (Internet Archive copy)" | null,
              "defence_emp": "…Business Demography February 2026…"},
  "sources": ["nzdf_sites", "linz_gazetteer", "nzdf_personnel", "statsnz_business_demography", "statsnz_boundaries",
              "statsnz_concordance"],                   // nzdf_personnel only when processed
  "curated": true,
  "rule": "An urban area (FUA) shows a defence presence when …",   // the presence rule, quotable as is (= rules.encampment; key kept)
  "rules": {"tier": "…", "installations": "…", "positions": "…", "encampment": "…"},   // every selection rule as text
  "city_tiers": {"defence_town": "Defence town", "presence": "Defence presence"},   // tier id → label shown to users
  "thresholds": {"major_emp": 1000, "base_emp": 250, "town_share": 0.03, "industry": "O760", "year": 2026},
  "caveats": "…",                                       // show where site or personnel numbers appear
  "components": [{"id": "army", "name": "Army", "full": "New Zealand Army – Ngāti Tūmatauenga"},
                 {"id": "navy", "name": "Navy", "full": "…"}, {"id": "air_force", "name": "Air Force", "full": "…"},
                 {"id": "joint", "name": "Joint", "full": "Headquarters New Zealand Defence Force (all three Services)"}],
  "installations": [{"id": "linton", "name": "Linton Military Camp", "component": "army",
                     "joint": false,                    // true only for component "joint" (Headquarters NZDF)
                     "tier": "major|base|site", "curated": true,
                     "area_km2": null, "cells": null,   // no open boundary found (camps, Waiouru Military Training Area)
                     "position_source": "linz_gazetteer|ourairports|wikidata", "position_ref": "26565",
                     "position_url": "https://gazetteer.linz.govt.nz/place/26565",
                     "active_ref": "AR2026 pdf p.90 (…)",   // evidence the site is in use
                     "note": "…" | null,
                     "x": …, "y": …, "cell": …,         // cell: NZ land hex holding the point (else nearest within 2 rings)
                     "ta": "040" | null, "fua": "2008" | null, "region": "MWT",   // from the SA2 (2026 concordance)
                     "sa2": "232101" | null, "sa2_name": "Linton Camp" | null,
                     "defence_emp": 3000 | null}],      // O760 employees in that SA2 (≈, rounded; the SA2's, not the site's)
                                                        // sorted major → base → site, then by defence_emp, then name
  "regions": {"MWT": {"installations": ["linton", "ohakea", "waiouru"]}},   // regions with at least one site
  "national": {"personnel": {"army": 6889, "navy": 3028, "air_force": 3185,   // each Service: regular + reserve + civilian
                             "civilian": 2886,                                 // all civilian staff (incl. NZDF-wide)
                             "total": 15252, "regular": 9182, "reserve": 3184,  // regular + reserve + civilian = total
                             "by_service": {"navy": {"regular": …, "reserve": …, "civilian": …, "total": …},
                                            "army": {…}, "air_force": {…},
                                            "other": {"regular": null, "reserve": null, "civilian": 2150, "total": 2150}}}
                            | null,
               "personnel_year": "2026-06-30" | null, "personnel_note": "…" | null},
  "cities": {"2008": {"tier": "presence|defence_town", "naval": false,
                      "installations": ["linton"], "installation_count": 1,
                      "defence_emp": 3000 | null,      // O760 employees summed over the SA2s whose main FUA it is
                      "share": 0.0546 | null}}         // of the FUA's employees; only FUAs with a major/base site
}
```

* Sites (`curated: true`, 10, not padded): Army: Linton, Burnham, Waiouru, Papakura, Trentham; Navy: Devonport; Air
  Force: Ōhakea, Whenuapai (RNZAF Base Auckland), Woodbourne; joint: Headquarters NZDF (Defence House, Wellington).
  Positions: LINZ Gazetteer (Linton 26565, Burnham 59456, Waiouru 46476, Papakura 35254; re-checked by the builder
  against the `linz_gazetteer` interim), OurAirports (NZOH, NZWP, NZWB), Wikidata (Trentham Q7838503, Devonport
  Q5267834, Defence House Q117120423). Each cites an NZDF Annual Report 2025/2026 page showing it in use. Smaller sites
  (Tekapo Military Camp, reserve halls) are left out on purpose; `check` WARNs above 12 sites.
* Tiers (no per-base headcount or open boundary exists): from O760 Defence employees (Business Demography, February,
  by workplace) in the site's SA2: `major` ≥ 1,000, `base` ≥ 250, else `site` (or null). The 2026 build: major Linton,
  Devonport, Trentham, HQ NZDF, Whenuapai, Burnham; base Ōhakea, Waiouru, Woodbourne, Papakura. The count is the
  SA2's (it can include other employers classed as Defence) and is never shown as the site's headcount.
* Waiouru Military Training Area: not drawn. No open boundary was found (LINZ/DOC publish none keylessly; OpenStreetMap
  is not used), so Waiouru is a point and `cells` is null everywhere. If a CC BY polygon appears, it becomes Waiouru's
  `cells` (hexes whose centre it covers) and `area_km2`.
* **Defence presence** (cities; M5-fix renamed the tiers, which were `fortress`/`garrison`: presence framing, no war
  vocabulary in ids or text, enforced by the builder check): an FUA with a `major` or `base` site (the site's SA2 is
  in the FUA). `defence_town` when the FUA's O760 employees are ≥ 3% of its employees, else `presence`; `naval` when its Navy sites' SA2 O760 counts exceed
  those of its other sites. 2026 build: Palmerston North defence_town; Blenheim, Wellington, Auckland (naval), Christchurch
  presence. Ōhakea and Waiouru lie outside any FUA. The districts.json `encampment` district ("Defence base", O760 LQ) is separate; the
  City View shows a Defence base when either file has one. The O760 counts use the same main-FUA rule as districts.json.

### wonders.json (eager)

Built by `pipeline/build/wonders.py` (M5) from `doc_conservation_land` (DOC NaPALIS national parks, CC BY 4.0),
`doc_great_walks` (DOC Great Walks booking numbers: bookings and bednights by walk and season) and `doc_walks` (DOC
points that place each walk), `universities` (main-campus coordinates from Wikidata, CC0; enrolments from Education
Counts' provider summary tables, CC BY 4.0, via a pinned Internet Archive copy when the site refuses scripts, DECISIONS
D5.5) and `wikidata_hnzpt` (Heritage New Zealand List Category 1 places via Wikidata SPARQL, CC0, plus the List entry
pages of the curated places as a check). It also reads `_world`, world.json, cities.json and `statsnz_boundaries`.
Expected 30–40 wonders (38 at M5); `check` WARNs outside 20–45 and when a rule's count differs from 13 / 5 / 8 / ≤ 12.

```jsonc
{
  "version": 1,
  "vintage": {"parks": "DOC Public Conservation Land (NaPALIS), national parks, edited …",
              "great_walks": "DOC Great Walks booking numbers, seasons to 2023/24 (year to 30 June)",
              "walk_positions": "…", "universities": "Wikidata (main-campus coordinates); Education Counts …",
              "heritage": "Wikidata Heritage NZ Category 1 extract (… places) and 12 List entries, as fetched"},
  "sources": ["doc_conservation_land", "doc_great_walks", "doc_walks", "universities", "wikidata_hnzpt"],
  "rules": [{"id": "national_park", "kind": "natural", "kinds": ["natural"], "text": "All 13 national parks …, ranked by area …"},
            {"id": "great_walk", "kind": "natural", "kinds": ["recreation"], "season": "2023/24",
             "text": "The 5 Great Walks with the most total bednights …; bednights are not walkers …"},
            {"id": "university", "kind": "university", "kinds": ["university"],
             "text": "All 8 universities, placed at their main campus (Wikidata), ranked by students enrolled during 2025 …"},
            {"id": "heritage", "kind": "landmark", "kinds": ["landmark"], "curated": true,
             "text": "Hand-picked by this project, not ranked by any data: 12 Category 1 historic places … Wāhi tapu, wāhi tūpuna, marae, pā and burial grounds are never included …"}],
  "national": {"national_parks": 13, "park_area_km2": 29657.3, "park_area_estimated": true,   // ≈ (Fiordland measured)
               "great_walks": 10, "great_walk_bednights": 249277,      // DOC's total, which leaves out Lake Waikaremoana
               "great_walk_bednights_note": "…", "great_walk_season": "2023/24",
               "universities": 8, "university_enrolment_year": 2025 | null,
               "heritage_category1_on_wikidata": 1084},
  "wonders": [{"id": "doc-2801633", "name": "Fiordland National Park", "short": "Fiordland",
               "kind": "natural|recreation|university|landmark",   // must be in its rule's `kinds`
               "rule": "national_park", "rank": 1,   // 1-based within the rule
               "metrics": {…},                    // see below; unknown values are null, never 0
               "unesco": "Te Wāhipounamu – South West New Zealand" | "Tongariro National Park" | null,  // parks only
               "x": …, "y": …, "cell": …, "cells": [..] | null,   // cells: hexes a park covers (protected land)
               "ta": "073" | null, "fua": "1006" | null, "region": "STL", "curated": false,
               "formerly": "Egmont National Park",   // Te Papa-Kura-o-Taranaki only
               "position_from": "DOC Huts: Mintaro Hut (2021)",   // Great Walks only: the DOC feature placing it
               "wikidata": "Q1201513",               // universities only
               "listed_as": "…",                  // heritage only: the name on the List (also `name`)
               "url": "https://www.heritage.org.nz/list/<listno>"}]   // heritage only
}
```

* Ids: `doc-<NaPALIS_ID>`, `gw-<slug>`, `uni-<slug>`, `hnz-<listno>` (`check` FAILs another form).
* `metrics` by rule. Parks: `{area_km2, area_estimated}`: `area_km2` is DOC's `Recorded_Area` (hectares ÷ 100);
  where it is blank (Fiordland) the area is measured from DOC's outline on the equal-area projection and
  `area_estimated: true` (shown with ≈; measured ÷ recorded is 0.97–1.01 for the other 12). Great Walks: `{bednights,
  bednights_nz, bednights_intl, bookings, season}` for the latest season (a bednight is one person for one night in a
  DOC hut or campsite; bednights are not walkers; "-" on DOC's page is null). Universities: `{enrolment,
  enrolment_year}`: students enrolled during the year in formal qualifications, all campuses and distance students,
  rounded by the Ministry to the nearest 5; both null when Education Counts cannot be fetched (then the universities
  are listed by name). There is no R&D figure (v2's `rd_usd` is gone). Heritage: `{listno, category: 1, theme}`.
* Parks are positioned at the pole of inaccessibility of DOC's outline (generalised to ≈ 0.005°), snapped to the
  nearest land hex within 2 rings; `cells` = NZ land hexes whose centre the outline covers (parks ≥ 5 km²). Great
  Walks are placed at DOC's walking-experience point of the walk; the Heaphy and Milford tracks have none, so at a hut
  on the track (Perry Saddle Hut, Mintaro Hut), and the Whanganui Journey at DOC's journey point. Universities at
  their Wikidata coordinate; heritage places at the List's own location. `x`/`y` is always that true point (M5-fix:
  it was moved to the cell centre when the point fell on a water hex); only `cell` snaps to the nearest land hex
  within 2 rings, and the rule texts say so. `ta` and `region` come from the point in the
  Stats NZ TA / regional council polygons (a point just outside every polygon is probed at 0.2, 0.4, 0.8 and 1.6 × R,
  then the hex's own TA / region); `fua` is the city whose footprint holds the hex.
* `rank`: parks by area, Great Walks by bednights (ties by name), universities by enrolment (nulls last, then name),
  curated heritage places alphabetically (not by importance). Wonders are in rule order: national_park, great_walk,
  university, heritage (`check` FAILs another order).
* UNESCO World Heritage: Tongariro National Park (Tongariro) and Te Wāhipounamu – South West New Zealand (Fiordland,
  Mount Aspiring, Aoraki/Mount Cook, Westland Tai Poutini), keyed on the NaPALIS id and checked against DOC's name.
* Heritage: at most 12 places, at most two per TA, chosen from the Wikidata extract and each verified against its
  List entry page (List number, entry type "Historic Place Category 1", status "Listed", present in the
  extract, and no mention of a wāhi tapu or wāhi tūpuna anywhere in the entry's text); `process()` fails if one does
  not verify. M5-fix replaced List 6 (Waitangi Treaty Grounds: it contains a recognised wāhi tapu and overlaps a
  recognised wāhi tūpuna) with List 4 (Pompallier, Russell). The extract never holds an item with a wāhi tapu / wāhi tūpuna
  designation or a class or name that is a marae, meeting house, pā, kāinga, urupā, burial ground, cemetery,
  archaeological site, maunga or volcano (filtered in the SPARQL query and again in `process()`); the builder and
  `check` FAIL a heritage name that matches marae / urupā / wāhi tapu / tūpuna / pā / iwi. Te Urewera is not a
  national park (Te Urewera Act 2014) and is not listed as one.
* Readers key on `rule` (national_park, great_walk), not `kind`, for park metrics and protected land.

### disasters.json (lazy)

Built by `pipeline/build/disasters.py` (M5) from `geonet_quakes` (GeoNet FDSN events), `geonet_volcanoes` (volcanic
alert levels), `nema_emergencies` (NEMA's list of declared states of emergency, CC BY 4.0) and `icnz_disasters`
(Insurance Council of New Zealand cost of natural disasters: facts with attribution and a link, no prose copied; left
out if the page cannot be parsed: DECISIONS D5.3). It also reads `_world`, world.json, tas.json and
`statsnz_boundaries`. Each part is `null` when its source interim is missing, and `sources` lists only the parts present.

```jsonc
{
  "version": 1, "sources": ["geonet_quakes", "geonet_volcanoes", "icnz_disasters", "nema_emergencies"],
  "vintage": {"quakes": "GeoNet FDSN events as of 2026-12-02", "volcanoes": "GeoNet volcanic alert levels as of …",
              "icnz": "ICNZ cost of natural disasters, 1968–2026 (as of …)",
              "emergencies": "NEMA declared states of emergency 2002–2026 (list as of …)"},   // null for a missing part
  "quakes": {
    "window": ["2000-01-01", "2026-12-02"], "as_of": "2026-12-02", "min_magnitude": 5,
    "rule": "GeoNet earthquakes (event type 'earthquake') of preferred magnitude ≥ 5 … since 2000-01-01 …",  // quote
    "count": 681, "offshore": 313,               // offshore = epicentres in no region polygon (count nationally only)
    "by_year": [{"year": 2000, "count": 22}],    // every year of the window, 0 = none (a real zero); Σ = count
    "largest_rule": "…", "largest": [{"id": "…", "date": "2016-11-13", "time": "…T…", "magnitude": 7.8,
                 "mag_type": "Mw(mB)", "depth_km": 15.1, "name": "15 km north-east of Culverden", "lon": …, "lat": …,
                 "x": …, "y": …, "region": "CAN" | null}],     // top 10 by magnitude (ties: earlier first)
    "historic": {"rule": "…", "start": "1900-01-01", "min_magnitude": 6, "largest": [ /* same items */ ]},
    "regions": {"CAN": {"count": 81, "max_magnitude": 7.8, "last_date": "…"}},   // every world.json region abbr
    "tas": {"columns": ["code", "count", "last_date"], "rows": [["001", 0, null]]}   // world.json tas order
  },
  "volcanoes": [{"id": "whiteisland", "name": "Whakaari / White Island", "title": "White Island", "level": 2,
                 "aviation": "Yellow", "activity": "…", "hazards": "…", "lon": …, "lat": …, "x": …, "y": …,
                 "cell": … | null}],
  "volcano_rule": "GeoNet Volcanic Alert Levels: 0 … 5 …; cell = …",
  "events": {                                           // ICNZ; null if not parsed
    "rule": "…", "attribution": "Insurance Council of New Zealand", "url": "https://www.icnz.org.nz/…",
    "as_of": "…", "years": [1968, 2026], "unit": "NZD; CPI-adjusted as published",
    "national": {"events": 233, "cost_nzd": …, "cost_nzd_cpi": …,
                 "costliest": [{"name": "…", "date": "2011-02-01", "when": "2011 Feb 1", "year": 2011,
                                "categories": "…" | null, "cost_nzd": …, "cost_nzd_cpi": …}]},   // top 10 by CPI cost
    "by_year": [{"year": 1968, "events": 2, "cost_nzd": …, "cost_nzd_cpi": …}],   // years with listed events only
    "annual_totals": [{"year": 2023, "categories": "Extreme weather", "cost_nzd": …, "cost_nzd_cpi": …}],
    "list": [ /* every event, same item shape, newest first */ ]
  } | null,
  "emergencies": [{"date": "2026-07-09", "end": "…" | null, "days": 1 | null, "year": 2026,
                   "title": "Flooding: Wairoa District", "type": "flooding", "hazard": "Flooding",
                   "region_text": "Hawke's Bay", "locality": "Wairoa District",       // NEMA's text as published
                   "regions": ["HKB"], "whole_regions": [], "tas": ["029"], "national": false,
                   "comment": "…" | null}] | null,                                    // newest first
  "emergency_summary": {
    "rule": "…", "area_rule": "…",              // quote area_rule wherever regions/TAs of a declaration are shown
    "attribution": "National Emergency Management Agency", "url": "https://www.civildefence.govt.nz/…",
    "archived_url": null | "https://web.archive.org/web/…id_/…", "snapshot": null | "20260930100232",
    "count": 144, "years": [2002, 2026], "national": 3, "nil_years": [2012, 2014], "unmapped": 0,
    "types": [{"id": "severe_weather", "name": "Severe weather", "count": 65}],
    "regions": {"CAN": {"count": 27, "last_date": "…"}},   // declarations whose `regions` include the region
    "tas": {"columns": ["code", "count", "last_date"], "rows": [["001", 3, "…"]], "rule": "…"}   // world.json order
  } | null
}
```

* **Earthquakes.** The rule is the quakes lens's (`lenses.QUAKE_RULE`: GeoNet's server-side M ≥ 5 list, type
  `earthquake`, since 2000), in both query boxes (the Chathams box, 180°–185° in 0–360 longitudes, is used). Region and
  TA counts come from the shared helper `lenses.quakes_per_ta` over the full Stats NZ polygons (land and sea to 12 nmi),
  so `quakes.tas` equals the tas.json `quakes` column (`check` compares them); epicentres in no region count nationally
  only (`offshore`). `historic` is GeoNet's M ≥ 6 list since 1900 (older magnitudes are estimates).
* **Volcanoes.** GeoNet's current alert levels. `name` is the official (LINZ Gazetteer) name where it differs from
  GeoNet's `title` (Whakaari / White Island, Mayor Island / Tūhua, Taupō). `cell` is the land hex holding the vent or
  the nearest land hex within 12 rings (offshore vents); null for Rangitāhua / Kermadec Islands (off the map).
* **Emergencies.** NEMA's list (fetched from the publisher; if blocked, the pinned Internet Archive snapshot,
  recorded in `archived_url`/`snapshot` and in the manifest: DECISIONS D5.5). Areas are mapped by `sources.nema.map_area`
  as `area_rule` says: regions from the Region column and region names in the Locality; whole-region declarations;
  TAs only where named (wards, towns and "District" alone stay at region level). A TA's summary count includes
  declarations covering a whole region it lies in (in part); the 2020 COVID-19 national emergency covers every TA.
  A declaration is an administrative act, not a measure of damage.
* **ICNZ costs** are insured losses, national only (no location); they are published in NZ$ m and stored here in
  whole NZD. Never split them by region. Insured costs are not total economic losses: the UI says so, and credits ICNZ
  with the link. ICNZ's "Annual total" rows (extreme weather, 2018 onward) include unlisted events, so they are
  `annual_totals` and never added to the events. Nominal sums mix years; compare CPI-adjusted costs.
* `disasters.py` defines `check(web_dir)`: sums (by_year = count; regions + offshore = count), region keys and TA rows
  against world.json, TA counts against tas.json, sorted lists, volcano levels 0–5 and land cells, ICNZ attribution,
  link and sums, emergency dates (ISO, newest first), region abbrs and TA codes, and the size (< 600 kB).

## sources.json

A list of `{id, title, publisher, homepage, license, description, used_for, vintage, files: [{file, url, retrieved,
sha256, bytes, original_url?, snapshot?}]}`, written by `pipeline/build/catalog.py` for the sources some builder
`REQUIRES` (37 in the current build). `used_for` is a list of strings. `files` lists only files the latest `process()`
used (`_files`), or every manifest entry if the source didn't say. A file saved by `download_prefix()` has a `partial`
note in its manifest (not copied here), and its `sha256`/`bytes` describe the saved part. When `url` is an Internet
Archive copy (`web.archive.org/web/<timestamp>…/<url>`, DECISIONS D5.5), the entry also has `original_url` (the
publisher's own URL) and `snapshot` (the timestamp); otherwise both keys are absent (4 files in the current build:
`mot_freight`, `nzdf_personnel`, `nzhs_regional`, `universities`).

## Browser module boundaries (web/js)

* `world.js`: `prepareWorld(world, cities, extras) → w` with `w.grid`, `w.raw`, `w.regionColor[]`, `w.cityByCell: Map<cell, city>`;
  `applyLens(w, lens, band = null)` sets `w.colors`/`w.rgb`; `regionIndex(w, ref)`; exports `WATER = -1`, `FOREIGN = -2`
  (kept; no cell has it).
* Projection and inset maths shared by the terrain art, the minimap and the inset frame read `world.projection`
  (planned module `web/js/geo.js`, or a section of `world.js`). There is no built-in projection constant.
* `camera.js`: `Camera` with `fit()`, `toScreen()`, `toWorld()`, `zoomAt()`, `panBy()`, `centerOn()`, `flyTo(x, y, scale, ms)`,
  `step(dt) → bool stillMoving`, `view()`. Zoom caps are relative to R (Rpx), not absolute px/km.
* `render/*`: map drawing and banners. `main.js` owns input, state and wiring. `ui/*` owns DOM panels
  (`ui/regionPanel.js` was `statePanel.js`).
* The `state` object (owned by `main.js`, read by `render/*`; the name `state` is the app state, not a US state):
  `cities`, `lens` (a lenses.json lens or null = terrain), `band` (`[t0, t1]` in normalised lens units 0..1, or null:
  cells outside are dimmed, see `applyLens`), `hoverCell`, `selectedCity` (a city object or null), `selectedRegion` (a
  region index, ISO abbr, REGC code or `{index|abbr|code}`, or null; resolved with `world.js` `regionIndex(w, ref)`),
  `showResources`.
* `render/snapshot.js`: `renderToCanvas(target, cam, w, state, nation, opts) → {cam, hits}` draws a full frame off-screen
  (share images, OG cards) without touching the on-screen cache. `target` is a canvas, OffscreenCanvas or 2D context;
  `opts`: `banners = true`, `overlay = true`, `dpr = 1`, `fit = "contain"|"cover"|"same"`, or an explicit `scale`, `x`, `y`.

## Browser extension API (window.__app; main.js "extension API", app/api.js)

Extensions live in `web/js/ext/<name>/index.js` and export `install(app)`; `ext/index.js` loads `cityView`, `advisors` and
`layers` (roads, rail, ferry, defence sites, ports, airports, wonders and trade routes). The API:

**Data.**
* `app.data.<name>`: the core files (`world`, `cities`, `regions`, `nation`, `lenses`, `resources`, `sources`) are loaded
  before anything runs. Optional files: `undefined` until loaded, `null` when missing (404) or invalid.
* `app.loadData(name) → Promise<data | null>`: loads `data/<name>.json` once (cached promise; later calls return the same
  promise) and sets `app.data[name]`. Emits `"data"` `{name, data}` when it arrives. `infrastructure`, `defence`,
  `wonders`, `trade` are requested automatically right after the first frame; `citizens`, `districts`, `disasters` (and
  `tas`) only when something calls `loadData`. `app.loadTAs()` = `app.loadData("tas")`.

**Static map layers** (art that belongs in the cached map, drawn once per cache render):

```js
const off = app.registerStaticLayer({
  id: "roads",                 // unique; registering the same id again replaces the layer
  z: 55,                       // where it draws among the built-in steps (app.layerZ / render/map.js Z)
  draw(ctx, vp, w, o) {},      // required. ctx starts in world km (saved/restored around the call)
  visible() { return on; },    // optional; false = not drawn, not hit-tested (part of the cache key)
  sig() { return "v1"; },      // optional; any string that changes when the art must re-render (cache key)
  minRpx: 6, maxRpx: Infinity, // optional zoom range in hex radius css px (drawn when minRpx <= Rpx < maxRpx)
  hit(xKm, yKm, Rpx) { return item | null; },   // optional hover / click test, pointer in world km
  tooltip(item) { return "<b>html</b>" | {text: "plain"} | null; },  // optional; a string is HTML: escape data yourself
  click(item, ev) { return true; },             // optional; true consumes the click (see below)
  warm(ctx, vp, w, o) {},      // optional; paint sprites for vp's zoom in idle time (stamps may land anywhere)
  snapshot: true,              // default true: drawn into share images too
});
off();   // or app.unregisterStaticLayer("roads" | layer)
```

* `o` = `{Rpx, s, dpr, lod, lens, selectedCity, showResources, snapshot, app, cells, range: {r0, r1, c0, c1},
  world(), screen(), toScreen(x, y) → [css px]}`. `cells` are the visible cell indices; `o.screen()` switches ctx to
  screen css px of the cache canvas (use `o.toScreen`), `o.world()` back. Use sprites (`render/art/sprites.js`
  getSprite/drawSprite) for anything richer than a few paths.
* Built-in z steps: `WATER 10`, `LAND 20` (land tiles), `GRID 30`, `GLYPHS 40` (terrain), `RIVERS_BORDERS 50`, `CITIES 60`
  (city tiles), `FOG 70` (edge mist), `RESOURCES 80` (screen-space icons), `LABELS 90` (region names, the inset frame
  label). A layer with z between two steps draws after the lower one; equal to a step = right after it. Suggested
  slots: 45 terrain improvements, **55 roads, rail and ferry**, 58 restricted ground / protected land hatching,
  **65 sites** (ports, airports, defence sites, wonders, plaques), **85 trade routes** (above resources, under region
  names).
* The cache key includes every layer's id, `visible()` and `sig()`, so toggling or restyling re-renders the cache and
  nothing else does. Errors in `draw`/`hit`/`sig`/... are logged once per layer and the layer is skipped.
* **Performance**: nothing may animate continuously (an idle map draws no frames); keep each layer under ~3 ms per cache
  render at typical zooms (time it with `drawStatic(..., {layers: app.staticLayers(), timings: T})`: it reports
  `layer:<id>`); precompute geometry once (not per draw); cull to `vp`. At small R there are several times more cells
  than in usaciv: cull and batch accordingly.
* `app.staticLayers()` lists the registered layers; `app.hitLayer(mx, my)` (screen css px) → `{layer: id, item} | null`.

**Hover and click.** The hover tooltip asks the layers (highest z first, only those drawn at the current zoom) after the
city banners: the first non-null `hit()` wins and its `tooltip(item)` is shown (the cell tooltip otherwise). The
`"hover"` event payload is `{cell, city, resource, x, y, layer, item}` (`layer` = id or null). A click builds
`ev = {cell, city, resource, region, x, y, pointerType, layer, item}` (`region` = the owner index, or null); outside a mode
the layer's `click(item, ev)` goes first (true consumes it), then the `"mapclick"` handlers, then the default (select
city/region). While a mode is active (City View, advisors) the `"mapclick"` handlers go first and the layer's `click`
only after them.

**Selection and panels.** `app.selectRegion(ref, opts)` (ref as for `state.selectedRegion`), `app.panels.region`,
the city panel's `onRegion` callback, and overlay highlights `{regions: Set<index>}`. Advisor `params.level` is one of
`regions`, `fuas`, `tas`. DOM attributes: `data-region`, `data-clear-region`, `data-ta`.

**Map toggles.** `app.ui.addMapToggle({id, label, icon, get() → bool, set(on), title?, default?, available?() → bool}) → remove()`: a switch
in the "Map" menu next to the Resources toggle in the lens dock (one button + a small menu, so it fits phones). `set` is
yours (flip the state your layer's `visible()` reads); main redraws. The hash key `layers` lists the switches that are on
(`#layers=roads,rail,defence`, `layers=none`) and is written only while some switch differs from its default; switches
added after load are set from it, and ids whose extension has not loaded yet stay in the URL. `available()` (optional,
default true) is false while the layer's data file is missing: the row is greyed out ("not yet available"), cannot be
switched and is not counted on the Map button; call `app.ui.refreshMapToggles()` when it may have changed.
`app.ui.mapToggles()` → `[{id, label, on, available}]`. `app.ui.setMapToggle(id, on) → bool` switches one from code
exactly as the menu would (redraw, hash), e.g. an advisor's "show roads, rail and defence sites" button; false if no
toggle has that id (yet).

**Banners.** `app.bannerHits()` → `[{id, name, x, y, w, h}]`: the city banners drawn in the last frame (screen css px),
for tests and screenshot checks. At the home view the five biggest FUAs (Auckland, Christchurch, Wellington, Hamilton,
Tauranga) must all be there, at 1440 × 900 and 390 × 844.

**URL.** Core keys: `lens`, `city`, `region`, `at`, plus extension keys (`view`, `advisor`, `layers`, ...).
* `#region=` accepts an ISO 3166-2:NZ abbr (`WGN`, `wgn`), a REGC code (`09`, `9`) or a region name, case- and
  macron-insensitive (`manawatu-whanganui` finds Manawatū-Whanganui; either half of a "/" dual name matches); a link
  keeps the form it was opened with. `#region=CIT` selects the Chathams.
* `#city=` accepts an FUA code (`1004`) or an FUA name, matched the same way (`#city=whangarei` finds Whangārei).
* `at=x,y,z`: `x`, `y` = the map-km point at the centre of the screen (rounded), and `z` = **log2(camera scale ÷
  home-fit scale)**, the zoom relative to the "whole country fits" view: `0` = home framing, `1` = twice as close,
  negative = zoomed out past it. It is relative so a link frames the same area on any screen size; it is *not* the
  absolute scale (css px per km) that `app.flyTo(x, y, scale)` and `camera.scale` use. Convert with
  `scale = fitScale × 2^z`. `at` is written only once the user (or an extension) has moved the camera.
* When the hash is written: during a fly-to the link names the **destination** right away (within one 350 ms debounce
  of the flight starting); after a pan or wheel zoom it catches up 350 ms after the camera settles; `app.setMode`
  writes it on the next task. Lens, selection and mode changes push a history entry (Back undoes them); camera moves
  replace the current one. `app.hash.flush()` writes immediately (Share calls it before copying).

**Optional state and debug handles** (not data contracts; don't rely on them from other extensions without asking):
* `state.cityBadges`: an optional `Map<city id, {label, color: "#rrggbb"}>` that `render/banners.js` reads to draw a
  city-type tab on banners that show their yield row. Filled by `ext/cityView` from districts.json; absent = no tabs.
* `app.cityView.model`: read-only getter on the City View's current model (debugging).
* `app.mapArt = {model, on, layers}`: added by `ext/layers` for debugging. `model` holds `installations`, `ports`,
  `airports`, `wonders`, each item `{data (the json row), cell, x, y}`. The layers' hit items have the shape
  `{kind: "fort"|"port"|"airport"|"wonder"|"route", data}` (`fort` = a defence.json installation; route items:
  `data.route` with `a`/`b`); the advisors rely on that shape for map-to-dashboard links, so keep it. (`range` is unused
  in v3: there is no ranges list.)

**Who reads which fields.** The advisors read every tas.json column after `cell`, defence.json `regions` and
`national`, districts.json `cities` and `tas`, and citizens.json `cities`; the City View reads citizens.json,
districts.json, defence.json `cities`, trade.json zones and infrastructure.json `fua`. Update `web/js/ext/advisors` and
`web/js/ext/cityView` when renaming a field in those files.

**Lenses.** Legend ticks print numbers only (plus short units: %, $, /km²); a longer `unit` is printed once under the
ticks, so keep `unit` a plain phrase ("NZD per week", "head per km² of pasture"), not part of the number. `lens.note` is
shown in the legend (every lens has one); `format: "category"` lenses get a swatch legend (see lenses.json). A
`maori_data` lens shows its caveat in full wherever it is shown (`maori_caveat`). Null land hexes are drawn hatched
grey with a "no data" legend swatch; a browser-built advisor lens defined only on urban areas sets `nulls: "outside"`,
and its other hexes are plain grey (out of scope, not missing).

## Changes from v2 (usaciv), in brief

| v2 | v3 |
|---|---|
| world.json `version: 2`, `radius: 25`, `margin: 200`, no `projection` | `version: 3`, `radius: 5` (gate D2, D2a), `margin: 100`, `projection` with `insets` (required) |
| `states` `[{fips, abbr, name}]`, `owner` → states, -2 foreign land | `regions` `[{code, abbr, name, full, ranked}]`, `owner` → regions, -2 unused (check asserts none) |
| `county` / `counties` `[{geoid, name}]` | `ta` / `tas` `[{code, name}]` |
| `_world.county_samples` | `_world.ta_samples`, `unit_samples` (+ `unit`, `units`), `sa2_samples` (+ `sa2s`) |
| `tables.cover[].nlcd`, NLCD | `tables.cover[].lcdb`, LCDB v6.0; `pct.indigenous` |
| cities `id` CBSA, `states`, `metro`, `counties` | `id` FUA2026, `regions`, `fua_class` (+ `fua_class_name`), `tas` |
| cities USD, monthly rent, PEP growth 2021→end | NZD, weekly rent (+ `median_basis`), census growth 2018→2023 (+ `growth_note`), `population_note`, `gdp_basis`, `gdp_estimated` always set |
| states.json, `ranks 1..49` | regions.json, `ranks 1..16` (Chathams null), `gdp_parts`, `gdp_estimated` |
| counties.json (`geoid`, `state`, `cbsa`) | tas.json (`code`, `region`, `regions`, `fua`) |
| lens formats `usd`, `minutes`; `note` optional | `nzd`, no `minutes`; `note` required; `unit_level`, `maori_data`; file-level `unit` |
| item fields `state`, `cbsa`, `county`; `_musd`; short tons | `region`, `fua`, `ta`; `_mnzd`; tonnes |
| military.json | defence.json (no spending, no ranges) |
| `#state=`, `selectedState`, `selectState`, `panels.state`, `ev.state`, `{states}`, `onState`, `loadCounties`, levels `states/metros/counties`, layer `military` | `#region=`, `selectedRegion`, `selectRegion`, `panels.region`, `ev.region`, `{regions}`, `onRegion`, `loadTAs`, levels `regions/fuas/tas`, layer `defence` |
