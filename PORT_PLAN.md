# nzciv port plan: usaciv to Aotearoa New Zealand

This is the working document for the port. It is written for a long autonomous run, so it says what to do, in what
order, how to know a step is finished, and where the evidence is.

Inputs (all under `out/`, which is gitignored):

| Input | What it gives |
|---|---|
| `out/research/pipeline_inventory.md` | Every Python source, builder, check and test, with US assumptions at file:line |
| `out/research/js_inventory.md` | 2,922 browser hits by file and line (categories a–f), the rename map (§8) |
| `out/research/nz_geography.md` | Verified NZ boundary, terrain, land-cover, coastline, lake, river, road and rail sources |
| `out/research/nz_statistics.md` | Verified census, population, GDP, business demography, NZDep, health and rent sources |
| `out/research/nz_layers.md` | Verified electricity, minerals, ports, airports, DOC, heritage, defence, hazard and farm sources |
| `out/research/samples/` | Saved samples of every source above |
| `out/baseline/` | 51 parity screenshots of the US build, `INDEX.md` checklist, `shots.json`, `console.json` (0 errors) |

The architecture, art engine, UI and honesty rules stay the same as usaciv:

- Missing values are `null`, never 0.
- Estimates are marked ≈.
- Every lens states a caveat.
- Selections follow published rules, quoted in the files.
- Provenance manifests feed the Almanac.

`docs/DATA_CONTRACTS.md` remains the spec. It is changed **first** at each milestone, then the pipeline and the JS
together.

Conventions for every phase:

- Run Python with `PATH="$HOME/.local/bin:$PATH" uv run --frozen ...`. A plain `uv run` rewrites the tracked `uv.lock`.
- Tests: `uv run --frozen python -m unittest discover -s tests` (176 tests pass today).
- Serve: `uv run --frozen python -m pipeline serve --port 8765`.
- Parity shots: `~/.nzciv-tools/pw/bin/python ~/.nzciv-tools/baseline_shots.py --base http://127.0.0.1:8765/ --out out/nz/<milestone>`.
- Never put an API key in a tracked file, a manifest, a log line or a URL saved to disk.
- Use NZ English: region, centre, colour, defence, labour, metres, tonnes, kilometres. Use macrons (Māori, Taupō,
  Whangārei, Manawatū). Official names are displayed as published, even where Stats NZ drops a macron
  (e.g. "Whangarei District").
- Keep the upstream MIT copyright notice. Credit nzciv as "a port of usaciv by Andrej Karpathy" in Help and the Almanac.

---

## 1. Summary and order of work

### 1.1 Key decisions (recommendations; items marked **gate** are decided by measurement in the named milestone)

| # | Decision | Choice |
|---|---|---|
| D1 | Projection | Spherical Albers equal-area. Standard parallels 36°S and 46°S, latitude of origin 41°S, central meridian 173°E. Fix `Albers.inverse` for n < 0 and wrap λ − λ0 into (−180°, 180°]. Parameters are written into `world.json.projection`, and the browser reads them. |
| D2 | Hex radius (**gate, M2**) | Build R = 5, 6 and 8 km (optionally 5.5). Pick the smallest R whose payloads stay within budget and whose land-hex count is 3,000–4,500. **Expected: R = 5 km** (≈ 4,100 land hexes, grid ≈ 127 × 221 = 28k cells). R = 6 gives ≈ 2,900, just under the target. R = 8 gives ≈ 1,600 and is a performance fallback only. |
| D3 | Extent | North Island, South Island and Stewart Island in the main frame, plus small islands inside the frame (Great Barrier, Waiheke, D'Urville, Kāpiti, Rakiura's outliers). The Chatham Islands are drawn as an **inset**: the same projection, translated into empty ocean inside the frame (south-east quadrant), with a drawn frame. Kermadecs, the sub-Antarctic islands, Tokelau and Ross Dependency are left out, and the Almanac says so. |
| D4 | Foreign land | None. `owner = -2` stays in the code path and contract but is unused, and `check` asserts that no cell has it. Copy that names Canada or Mexico is reworded. |
| D5 | Bathymetry | ETOPO 2022 15″ (0–360 longitude variant), so water cells keep depth shading, coast class and shelf. |
| D6 | Unit mapping | **state → region**: the 16 regional councils (REGC 2025), with the Chatham Islands as a 17th, unranked map entry (`code "99"`, `abbr "CIT"`). **county → territorial authority (TA)**: 67 TAs, Auckland being one. This is the Explorer table and `tas.json`. **Lens spreading unit (gate, M4)**: SA3 (929) is the default to test against TA and SA2. **CBSA → Stats NZ functional urban area (FUA 2026)**: 55 FUAs in four classes. **Capital → Wellington** (FUA 1004). |
| D7 | Gold (GDP) | **Recommended: apportion regional GDP to FUAs by employee counts, with ≈ marks.** For each region r and industry i, the FUA's share of the regional figure is `GDP(r,i) × EC(FUA∩r, i) / EC(r, i)`, using Business Demography (Feb) employee counts by ANZSIC06 at SA2. The non-FUA part of the region becomes `rest`. Every apportioned value carries `gdp_estimated` and is shown with ≈. **`check` asserts that, for every region and industry, the FUA parts plus `rest` equal the published regional total** (tolerance 0.5 NZD m). Tasman and Nelson, which Stats NZ publishes combined, are split the same way and flagged. Rejected alternative: region-only Gold (null on every city banner), because it hollows out the yield system that banners, ranks, the yield report and advisors are built on. |
| D8 | Keys | The primary path is keyless (the same promise as usaciv). Optional keys come from environment variables or a gitignored `.env` file, through a stdlib loader. `NEEDS.md` lists keys and manual seeds. See §11. |
| D9 | Confidentiality | Fixed random rounding to base 3 (FRR3) is documented in each caveat. `-999`, `-997`, `C`, `..`, `S`, `NULL` and blank all become `null`. Sums of rounded small areas are marked ≈. Medians are never aggregated: a median exists only where it is published for that geography, otherwise it is `null`. |
| D10 | Māori data | Follow Te Kāhui Raraunga's Māori Data Governance model and the Te Mana Raraunga principles. Show only aggregated Stats NZ Māori data (te reo speakers, Māori descent) with a sovereignty caveat and no deficit framing. **Never map** iwi rohe, marae, wāhi tapu, wāhi tūpuna, Treaty settlement areas or iwi affiliation. There is no conquest framing anywhere: regions are administrative colours, not civilisations, and no copy says "claim", "conquer" or "territory taken". |
| D11 | Money and units | NZD (`"nzd"`), metric, tonnes, tonne-km, km, km², `toLocaleString("en-NZ")`. Rent is **weekly**. |
| D12 | Naming | usaciv → nzciv everywhere (package name, User-Agent, storage keys, share URL, help zip, titles, OG tags). The host URL is an open question (§10). |
| D13 | Search | Macron-insensitive and case-insensitive: NFD-normalise, strip U+0304, fold "/" dual-name separators. The same rule applies to `#region=` and `#city=` name lookups. |

### 1.2 Milestones

The order is **world.json first, then cities and yields, then lenses, then optional layers**. Each milestone ends with
`check` green, the tests green, a clean browser console and a commit (only when the user asks for commits).

| M | Title | Work | Exit criteria |
|---|---|---|---|
| M0 | Baseline | Done: 51 US shots, 0 console messages, 176 tests green, inventories written. | Done |
| M1 | Core, contracts, scaffolding | `core/geo.py`: inverse fix, antimeridian wrap, parameterised `MapProjection`, an `inset` transform, a `TransverseMercator` (NZTM2000) class. `core/env.py` (`.env` loader) and `.env` added to `.gitignore`. `NEEDS.md`. Write DATA_CONTRACTS v3 (§6). Port the synthetic fixture in `tests/test_check.py` to NZ codes, and update the id regexes and units in `check.py`. Rename package/UA/zip to nzciv. Move `Locator` and the land-snap helpers into `core/`. | Round-trip tests: Cape Reinga, Bluff, East Cape, Chatham (183.5° and −176.5°) within 1 m, both through `Albers` and `MapProjection`. NZTM forward/inverse matches published control points (e.g. Wairakei NSP 1870348/5720182) to < 0.5 m. All tests green on the NZ fixture. `check` runs on the fixture with no US regex left. |
| M2 | world.json | New sources: `statsnz_boundaries`, `linz_coastline`, `linz_lakes`, `natural_earth` (rivers only, NZ subset), `etopo` (ETOPO 2022), `lcdb`. Rewrite the `world` builder: NZ projection, inset, regions/TAs, LCDB cover table, retuned relief and urban rules, rivers. Radius trial at 5/6/8 km (**gate D2**). Browser: terrain.js reads `projection` and the inset; US lon/lat art rules are disabled; zoom caps become Rpx-relative; the minimap fits a portrait country. Rename state → region in `world.js`, `render/map.js` and `main.js` so the map renders with region colours and labels. | `check` world section green. Land hexes 3,000–4,500. `world.json` within the budget agreed at the gate (target ≤ 1.5 MB raw, ≤ 350 kB gzip). Every region has ≥ 1 hex and a label anchor. The Chathams inset renders inside its frame. No `owner == -2`. Shots 01, 02 and 50 render with 0 console errors (cities and lenses may be empty, and the app must cope with absent files). |
| M3 | Cities, nation, regions, yields | Sources: `statsnz_concordance`, `statsnz_fua`, `census23` (SA2/SA1 ArcGIS), `place_summaries`, `statsnz_spe`, `statsnz_regional_gdp`, `statsnz_business_demography`, `linz_gazetteer`. Builders `cities`, `regions` (was states), `yields`, `growth`. Browser: full rename map (§7) for the hash, app API, panels, yield report, search, share, info/city/region panels; banner population floors and city classes retuned; NZD formatting. | `check` green, including the GDP apportionment sum check (D7). 55 FUA cities, with Wellington the single `capital`. Ranks are a permutation over FUAs. Region ranks are 1..16, with Chathams null. Banners show Auckland, Wellington, Christchurch, Hamilton and Tauranga at the home view. Shots 20, 21, 22, 43, 44 and 48 equivalents render with 0 errors. |
| M4 | Lenses and the TA table | Sources: `census23` topics, `nzdep2023`, `nzhs_regional` (optional), `geonet_quakes`. Builders `lenses`, `tas` (was counties). Lens spreading-unit trial: TA vs SA3 vs SA2 (**gate D6**). Browser: lens formats (`nzd`, weekly rent), the Explorer level `regions/fuas/tas`. | Every lens has a `note` caveat and a source id. The density conservation check passes against the census total (≤ 0.5%). Null share < 5% except where documented. Lens shots for every NZ lens render. |
| M5 | Optional layers | resources (EMI + NZP&M + APS agri), infrastructure (KiwiRail, roads, ports, airports), districts (Business Demography), citizens (census), wonders (DOC, Heritage NZ via Wikidata, universities), defence (was military), disasters (GeoNet, ICNZ), trade (only if the freight seed exists). Each is optional, and the app works without it. | Each builder's `check()` is green. Each file is under 300 kB (eager) or 600 kB (lazy). Every rule is quoted in the file. Advisors render with 0 errors. |
| M6 | Copy, art, branding, Almanac | Rewrite all category-b copy, NZ art (§7.3), wonder motifs, defence emblems, the trailer storyboard, `og-image.png`, the Almanac pages (About, Yields, Regions, Terrain, Lenses, Resources, Sources), Māori data caveats, and the attribution. | A grep for the US vocabulary list (js_inventory §1 search terms) returns only allow-listed hits. A full parity run of all 51 shot equivalents, with 0 console errors. Manual checks (tooltips, legend drag, focus, share image, light theme) are done. |
| M7 | Hardening | Re-tune thresholds from real data (§8), review payload sizes, run `--offline` rebuild reproducibility, `package` → `nzciv.zip`, README rewrite. | `pipeline all --offline` reproduces byte-identical `web/data`. The README and DATA_CONTRACTS match the build. The open questions in §10 are resolved or written into NEEDS.md. |

---

## 2. Geography decisions to test

### 2.1 Projection (M1)

`Albers(lat1=-36, lat2=-46, lat0=-41, lon0=173)` gives n = −0.6536 and ρ0 = −7,329 km. Forward projection was
verified in research: Cape Reinga → (−29, +732), Bluff → (−357, −634), East Cape → (+487, +354). North stays +y, so
`MapProjection`'s y-flip works unchanged. The mainland spans about x −400…+490 and y −715…+732 (≈ 900 × 1,450 km).

Changes:

1. **Inverse longitude bug** (`pipeline/core/geo.py` l.35-41). Use `ρ = sign(n)·hypot(x, ρ0 − y)` and
   `θ = atan2(sign(n)·x, sign(n)·(ρ0 − y))`. Today Cape Reinga round-trips to 448.09°.
2. **Antimeridian.** Normalise `λ − λ0` into (−180°, 180°] in the forward projection, and the output longitude into
   (−180°, 180°] in the inverse. Without this, the Chathams at −176.5° project to (5,240, −11,978) instead of (837, −374).
3. **`MapProjection`** (l.78-98) takes the Albers parameters as constructor arguments. `to_dict()` writes
   `{kind: "albers", lat1, lat2, lat0, lon0, R, min_x, max_y, margin, insets: [...]}`.
4. **`TransverseMercator`**: a new class for NZTM2000 (EPSG:2193: GRS80, λ0 173°, k0 0.9996, FE 1,600,000 m,
   FN 10,000,000 m), forward and inverse. It is used for LCDB rasterisation and for EMI NSP coordinates. It replaces
   `AlbersEllipsoid` (EPSG:5070), which is deleted along with NLCD.
5. `mirta.polygon_area_km2` (mirta.py l.29) moves to `core/geo.py` and takes a projection. It is used for DOC land areas
   (Fiordland's `Recorded_Area` is null, so it is computed and marked ≈).
6. **Browser twin**: `web/js/render/art/terrain.js` l.373-406 has a copy of the Albers inverse with the same bug. It is
   rewritten to read `world.projection` (the `raw.projection` path the file already anticipates at l.46-47). The
   `SHIPPED_PROJ` fallback (l.382) is deleted, and a missing `projection` becomes an error in `check`.

### 2.2 Hex radius trial (M2, gate D2)

| R (km) | Hex area | NZ land hexes (≈) | Grid for a ≈ 1,090 × 1,650 km box | Per-cell payload vs US (10,530 cells) |
|---|---|---|---|---|
| 5 | 65 km² | 4,100 | 127 × 221 = 28.1k | ×2.7 |
| 5.5 | 79 km² | 3,400 | 115 × 201 = 23.1k | ×2.2 |
| 6 | 94 km² | 2,900 | 106 × 185 = 19.6k | ×1.9 |
| 8 | 166 km² | 1,600 | 80 × 139 = 11.1k | ×1.05 |

Procedure: add `HEX_RADIUS_KM` as an environment override (`NZCIV_HEX_R`) for the trial only, then fix it as a constant.
For each R, record:

- land-hex count, and `world.json` and `lenses.json` sizes (raw and gzip);
- relief class distribution (Peaks in the Southern Alps only? Hills in Northland?);
- the number of region labels that fit;
- the smallest region's hex count (Nelson ≈ 445 km²: 7 hexes at R 5, 2–3 at R 8);
- home-view Rpx on 1440 × 900 and 390 × 844;
- frame time of the home view and zoom 2 (Chromium, performance panel, or `performance.now()` around `draw`).

Choose the smallest R that keeps gzip payloads within budget and the home-view frame under 16 ms on the desktop.
Record the numbers in DATA_CONTRACTS ("Why R = 5 km").

`MARGIN_KM` drops from 200 to 100 km. That is enough sea for the coast class, shelf shading and the inset gap.

### 2.3 Chatham Islands inset (M2)

- The Chathams project to about (837, −374) km. The inset translates them by a fixed offset
  (proposal dx ≈ −450 km, dy ≈ 0, so x ≈ 390 km) into open ocean east of Banks Peninsula, inside the mainland box. The
  inset adds no cells.
- The offset must leave at least 3 hexes of ocean between the inset frame and any mainland coast or 200 m shelf cell.
  Verify this with a check.
- `world.json.projection.insets = [{"id": "chathams", "dx": …, "dy": …, "frame": [x0, y0, x1, y1]}]`. Every
  map-km ↔ lon/lat conversion (pipeline `MapProjection`, browser `geoTable`) applies the inset when a point falls in
  the frame (map → geo) or in the inset's lon/lat box (geo → map).
- Rendering: `render/map.js` draws the frame line and a small label "Chatham Islands / Rēkohu (inset; not to position)".
  Whether to show the Moriori name Rēkohu is an open question (§10). The minimap shows the inset too.
- Inset cells sample ETOPO, LCDB and boundaries at their true position (inverse with the offset). Ocean cells inside the
  frame but outside the Chathams' own ETOPO window are water with ETOPO depth.
- Trade and route search never crosses the frame: inset cells get no road links to the mainland, and `trade` treats the
  Chathams as off-network. Distances measured across the frame are not shown.
- `check`: every cell with `region == CIT` lies inside the inset frame; no mainland cell does.

### 2.4 Land, water and ownership (M2)

- **Land mask**: LINZ MHWS coastline polygons (`Shape__Area > 0.1 km²` for the mask). The 7-point majority rule
  (> 3.5 of 7 at 0.6 R) stays. The sliver fix stays, and its comment about the 49th parallel and the Rio Grande is reworded.
- **Owner**: point-in-polygon against the Stats NZ Regional Council 2025 polygons (not clipped: they extend 12 nmi to
  sea, so any land point falls in one). Region 99 maps to the Chathams entry. A land sample that hits no region (not
  expected) goes to the nearest region by hex distance, and is reported as a NOTE.
- **TA per hex**: the TA under the hex centre (most-samples rule when the centre is water). **TAs can span regions**
  (Taupō, Rangitīkei, Waitomo, Tararua, Waitaki and others), so the US rule "county must lie in its owner state"
  (world.py l.391-404) is dropped. Instead, `tas.json` records each TA's `regions` (all, by land area) and `region`
  (largest part).
- **Unit samples**: `county_samples` becomes `unit_samples`, with 7 lens-unit indices per land hex (SA3 by default; gate
  D6), plus `ta_samples` (7 TA indices) for TA tables and footprints.
- **Water classes**: Land, Ocean, Coast (next to land or shallower than 200 m; the NZ shelf is narrow, so keep −200 m)
  and Lake (LINZ Topo50 lakes > 5 km² for the per-hex lake test; at R = 5 that is about 61 lakes).
- **Small islands**: islands under half a hex disappear by the majority rule. Waiheke (92 km²) and Great Barrier
  (285 km²) survive at R 5. Kāpiti (20 km²) and the Three Kings may not. Write the rule in `tables.water` text.

### 2.5 Relief (M2)

At 5–6 km hexes, ETOPO1 every 5th sample gives about 1 sample per hex, so the standard deviation is meaningless.

- Fetch ETOPO 2022 15″ at **stride 4** (1′ ≈ 1.85 × 1.35 km) over the land window. That gives ≈ 26 samples per
  hex at R 5. Use **stride 12** for the open-ocean remainder.
- Request in latitude bands (ERDDAP took 25.6 s for the stride-12 window, so split stride 4 into roughly 8 bands of
  2°) and cache each band.
- The thresholds (Flat < 85 m std, Hills ≥ 85, Mountains ≥ 260 or mean ≥ 2,300, Peaks mean ≥ 2,700) are re-derived
  from the NZ distributions; see §8.
- `elev_max` under-reads peaks (Aoraki at stride 4 reads 3,149 m against a true 3,724 m). The art's snow line keys on
  `elev_max`, so the snow thresholds drop (§8).

### 2.6 Land cover (M2)

- **Data**: LCDB v6.0, Class_2023. The `lcdb` source pages the Eagle Technology FeatureServer (≈ 273 pages, ≈ 80 MB
  cached). It rasterises the polygons in `process()` to a 500 m NZTM grid, one char per pixel, which is the same interim
  shape as `nlcd` (`crs, x0, dx, y0, dy, cols, rows_n, legend, classes, rows`). There is a separate small grid for the
  Chathams.
- **Licence**: Eagle's service terms are a grey area. If `LRIS_API_KEY` is set, the official LRIS layers 123148 and
  123145 are used instead and the manifest records which route was used.
- **Lattice**: world.py's `NLCD_STEP_KM = 2` becomes `0.5 km`, about 260 points per hex at R 5, looked up through
  `TransverseMercator`.
- **Mapping to the fixed cover ids**, taken from nz_geography §4:
  - 1, 5 → 9 urban. Class 2 (urban parkland) → 5 grassland, mirroring NLCD 21; one rule, stated in the table text.
  - 6, 10, 12, 16 → 10 barren.
  - 14 → 11 ice.
  - 15, 43, 44 → 5 grassland.
  - 40, 41 → 6 pasture.
  - 30, 33 → 7 cropland.
  - 45, 46, 47, 70, 80 → 8 wetland.
  - 50, 51, 52, 55, 56, 58, 64, 81 → 4 scrub. Harvested forest (64) gets a caveat.
  - 68 → 1 deciduous.
  - 54, 69, 71 → 2 evergreen.
  - 20, 21, 22 → water, not land.
  - Cover id 3 (mixed) is unused; the table keeps it with a note.
- **`pct` keys**:
  - forest = 54, 64, 68, 69, 71
  - crop = 30, 33
  - pasture = 40, 41
  - grass = 2, 15, 43, 44
  - shrub = 50, 51, 52, 55, 56, 58, 81
  - wetland = 45, 46, 47, 70, 80
  - developed = 1, 5
  - **New key `indigenous`** = 54, 69 (+ 50, 52, 55 if the M4 lens review agrees). It feeds an `indigenous_forest`
    lens and lets the art tell native bush from pine.
- **Urban rule**: classes 1 + 5 ≥ 30% of land samples. Re-tune at the chosen R (§8).
- The `nlcd` key in `tables.cover` entries becomes `lcdb: [classes]`.

### 2.7 Rivers (M2)

Use Natural Earth 10m `rivers_lake_centerlines`, NZ subset: about 57 rivers, public domain. Names are macronised from
gazetteer `feat_type = Stream` names (Manawatū, Rangitīkei, Ōreti), with a pinned alias table for misses. Keep rivers
of any scalerank (all ≤ 10). The minimum length drops from 1 km to 0.5 km, and simplification from 4 km to 1 km.
NIWA REC2 is **not** used (CC BY-NC). LINZ River Name Lines is the fallback if a major river is missing.

### 2.8 Lens spreading unit (M4, gate D6)

The TA (67) is the "county" for the Explorer table. For lenses it is too coarse at R 5 (≈ 60 hexes per TA, and Auckland
is one TA of 1.7 M people). Test three spreading units with the same lens set:

| Unit | Count | Published medians | Suppression | Expected look |
|---|---|---|---|---|
| TA | 67 | yes (place summaries TALB) | little | blocky; Auckland is one colour |
| SA3 | 929 | yes (place summaries SA3) | moderate | **recommended default**: urban detail without SA2 noise |
| SA2 | 2,395 | yes (ArcGIS SA2, noise-protected) | more `-999` | fine detail; more nulls in small rural SA2s |

Measure the null share per lens, the density conservation error and visual noise (shots), then pick one. Record the
rule in DATA_CONTRACTS and in every lens's `description`.

---

## 3. Source mapping table (every US source module → NZ)

Legend: **V** = verified by an HTTP request from this machine on 2026-12-02. **U** = unverified. **S** = manual seed: a
human downloads a file once into `data/raw/<id>/`, or a small hand-transcribed table goes into `pipeline/seeds/<id>.csv`
with source URL, retrieval date and transcriber. Seeds are listed in NEEDS.md.

The usaciv code base has 31 source ids in 28 modules. The inventory headline said "26 in 24"; the count here was
re-checked with grep.

| US id (module) | NZ source id → source | URL (primary) | Licence | Keyless? | Geography | Status | Fallback |
|---|---|---|---|---|---|---|---|
| `census_boundaries` (census_boundaries.py) | `statsnz_boundaries` → Stats NZ Regional Council 2025 and Territorial Authority 2025 FeatureServers | `https://services2.arcgis.com/vKb0s8tBIA3bdocZ/arcgis/rest/services/Regional_Council_2025/FeatureServer/0/query?where=1%3D1&outFields=REGC2025_V1_00,REGC2025_V1_00_NAME,LAND_AREA_SQ_KM&outSR=4326&maxAllowableOffset=0.01&geometryPrecision=4&f=geojson` and `…/Territorial_Authority_2025/FeatureServer/0/query?…maxAllowableOffset=0.005…` | CC BY 4.0 (Stats NZ) | yes | 16 RC + 99; 67 TA + 999 | V (17 and 68 features) | datafinder 120945 / 120962 clipped (`STATSNZ_DATAFINDER_KEY`) |
| ″ (land mask part) | `linz_coastline` → LINZ NZ Coastline MHWS polygons | `https://services.arcgis.com/xdsHIIxuCWByZiCB/arcgis/rest/services/LINZ_NZ_Coastline/FeatureServer/0/query?where=Shape__Area%3E100000&outFields=id,Shape__Area&outSR=4326&geometryPrecision=4&maxAllowableOffset=0.003&f=geojson` (paged) | CC BY 4.0 (LINZ) | yes | polygons | V (> 10 km² query; the > 0.1 km² paging is U) | NIWA Topo50 mirror; NE 10m land |
| `census_gazetteer` (census_gazetteer.py) | `linz_gazetteer` → NZ Gazetteer bulk CSV (place points, macrons, dual names; defence camp positions) | `https://gazetteer.linz.govt.nz/gaz.csv` | CC BY 4.0 (LINZ / NZGB) | yes | point | V (21 MB, 54,752 rows, UTF-8 BOM) | LINZ_NZ_Place_Names FeatureServer (use geometry, not the truncated attrs) |
| ″ (relationship part) | `statsnz_concordance` → Meshblock Higher Geographies 2026 group-by (SA1/SA2/SA3/TA/REGC/FUA) | `https://services2.arcgis.com/vKb0s8tBIA3bdocZ/arcgis/rest/services/Meshblock_Higher_Geographies_2026/FeatureServer/0/query?where=1%3D1&groupByFieldsForStatistics=…&outStatistics=[…]&resultOffset=N&resultRecordCount=2000&f=json` (full URL in nz_geography §1) | CC BY 4.0 | yes | MB → SA1/SA2/SA3/TA/RC/FUA | V (2,590 SA2 rows; the SA1-level group-by is U) | datafinder table 123518 (keyed) |
| `natural_earth` (natural_earth.py, countries/lakes/rivers) | countries: **dropped** (no foreign land). Lakes: `linz_lakes` → LINZ NZ Lake Polygons Topo50. Rivers: `natural_earth` kept for `ne_10m_rivers_lake_centerlines` only, NZ bbox | `https://services.arcgis.com/xdsHIIxuCWByZiCB/arcgis/rest/services/NZ_Lake_Polygons_Topo_1_50k/FeatureServer/0/query?where=Shape__Area%3E5000000&…&f=geojson`; `https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_10m_rivers_lake_centerlines.geojson` | CC BY 4.0; public domain | yes | polygon; line | V (61 lakes; 60 river features) | NE 10m lakes; LINZ River Name Lines Pilot |
| `natural_earth_roads` (natural_earth.py) | Roads: `nzta_state_highways` → NZTA Arataki SH_Network **if the licence is confirmed**, else `natural_earth_roads` NZ subset (`ne_10m_roads`, `iso_a2 == NZ`). Rail: `kiwirail_rail` → KiwiRail NZ Rail Network | `https://services.arcgis.com/CXBb7LAjgIIdcsPt/arcgis/rest/services/SH_Network/FeatureServer/0/query?where=1%3D1&outFields=State_Highway,Name,ONRC_Classification&outSR=4326&geometryPrecision=4&maxAllowableOffset=0.002&f=geojson`; `https://services6.arcgis.com/eqX2HMCD3H8MUs6Q/arcgis/rest/services/NZ_Rail_Network/FeatureServer/0/query?where=1%3D1&outFields=*&outSR=4326&geometryPrecision=4&maxAllowableOffset=0.002&f=geojson` | NZTA: **unclear** (disclaimer only); NE: public domain; KiwiRail: CC BY 4.0 | yes | line | V (256 SH lines; 323 NE roads; 50 rail lines) | NE 10m roads/rail; OSM is **not** used (ODbL share-alike) |
| `etopo` (etopo.py) | `etopo` → ETOPO 2022 v1 15″, 0–360 longitudes | `https://coastwatch.pfeg.noaa.gov/erddap/griddap/ETOPO_2022_v1_15s_Lon0360.csv?z%5B(-48):12:(-33)%5D%5B(165):12:(185)%5D` (stride 12, verified); stride-4 land bands (U) | NOAA NCEI, free use; cite doi:10.25921/fd45-gt74 | yes | grid | V | `etopo360.csv?altitude[…]` (ETOPO1) |
| `nlcd` (nlcd.py) | `lcdb` → LCDB v6.0 Class_2023 via Eagle FeatureServer, rasterised to 500 m NZTM | `https://services.arcgis.com/XTtANUDT8Va4DLwI/arcgis/rest/services/New_Zealand_Land_Cover/FeatureServer/0/query?where=1%3D1&outFields=Class_2023&outSR=2193&geometryPrecision=0&resultOffset=N&resultRecordCount=2000&orderByFields=OBJECTID&f=geojson` | data CC BY 4.0 (MWLR); Eagle service terms (grey) | yes | polygon → raster | V (one page in 4326; outSR=2193 is U) | LRIS 123148/123145 (`LRIS_API_KEY`); ESA WorldCover 2021 COG (no pasture split) |
| `acs_1yr` (acs.py) | `census23` → 2023 Census totals by topic, SA1 and SA2 (individuals parts 1–2, households, dwellings) + `place_summaries` (published RC/TALB/SA3/SA2/UR values, medians) | `https://services2.arcgis.com/vKb0s8tBIA3bdocZ/arcgis/rest/services/2023_Census_totals_by_topic_for_individuals_by_SA2/FeatureServer/{1,3}/query?where=1%3D1&outFields=*&returnGeometry=false&orderByFields=SA22023_V1_00&resultOffset=N&resultRecordCount=2000&f=json`; `https://tools.summaries.stats.govt.nz/api/export-zip/5001/` | CC BY 4.0 | yes | SA1, SA2, SA3, TA(LB), RC, UR | V (SA2; place-summaries zip 50.8 MB); SA1 services U | ADE CEN23_TBT_005..012 (`STATSNZ_ADE_KEY`) |
| `acs_5yr` (acs.py) | same `census23` / `place_summaries` (there is no separate 5-year product; the census is the single vintage) | as above | CC BY 4.0 | yes | as above | V | as above |
| `pep_population` (pep.py) | `statsnz_spe` → Subnational population estimates at 30 June 2026 (+ 2025 release stitched) | `https://www.stats.govt.nz/assets/Uploads/Subnational-population-estimates/Subnational-population-estimates-At-30-June-2026/Download-data/subnational-population-estimates-at-30-june-2026-provisional-corrected-27-november-2026.xlsx`; `…/At-30-June-2025/…/subnational-population-estimates-at-30-june-2025-provisional.xlsx` | CC BY 4.0 | yes | RC, TA, Auckland LB | V | ADE POPES_SUB_004/006/010/011 (keyed; FUA series only there) |
| `cbsa_delineation` (cbsa_delineation.py) | `statsnz_fua` → Functional Urban Areas 2026 (dissolve components by FUA code) + `statsnz_concordance` | `https://services2.arcgis.com/vKb0s8tBIA3bdocZ/arcgis/rest/services/Functional_Urban_Areas_2026/FeatureServer/0/query?where=1%3D1&outFields=FUA2026_V1_00,FUA2026_V1_00_NAME,IFUA2026_V1_00,IFUA2026_V1_00_NAME,TFUA2026_V1_00,TFUA2026_V1_00_NAME,LAND_AREA_SQ_KM&outSR=4326&maxAllowableOffset=0.002&geometryPrecision=4&f=geojson` | CC BY 4.0 | yes | FUA (55) | V (146 polygons, 55 FUAs) | FUA 2023 (53 FUAs) |
| `bea_gdp` (bea_gdp.py) | `statsnz_regional_gdp` → Regional GDP YE March 2025 CSV | `https://www.stats.govt.nz/assets/Uploads/Regional-gross-domestic-product/Regional-gross-domestic-product-Year-ended-March-2025/Download-data/regional-gross-domestic-product-year-ended-march-2025.csv` | CC BY 4.0 | yes | 15 regions (Tasman+Nelson combined), NI/SI, NZ × ~24 industries | V (11,736 rows; 300 CONFIDENTIAL → null) | same path `.xlsx` |
| `bls_qcew` (bls_qcew.py) | `statsnz_business_demography` → geographic units and employee counts by ANZSIC06 × RC/TA/LB/SA2, Feb 2000–2026 | `https://www.stats.govt.nz/assets/Uploads/New-Zealand-business-demography-statistics/New-Zealand-business-demography-statistics-At-February-2026/Download-data/geographic-units-by-industry-and-statistical-area-2000-2026-descending-order.zip` | CC BY 4.0 | yes | RC, TA, LB, SA2 | V (29.9 MB zip, 159 MB CSV; stream it) | Feb 2025 zip; ADE BDS_BDS_002 (keyed) |
| `usrc_2020` (usrc_2020.py) | `census23` religious affiliation (`VAR_1_403..415`; place summaries "Religious affiliation") | as `census23` | CC BY 4.0 | yes | SA2/SA3/TA/RC | V | place summaries |
| `cdc_places` (cdc_places.py) | `nzdep2023` → NZDep2023 SA1/SA2 (Wayback mirror) **and** optional `nzhs_regional` → NZ Health Survey regional data release (Wayback mirror; regional-council level) | `https://web.archive.org/web/20261103052835id_/https://www.otago.ac.nz/__data/assets/excel_doc/0024/593142/NZDep2023_WgtAvSA2.xlsx`; `https://web.archive.org/web/20260416003548id_/https://www.health.govt.nz/system/files/2026-04/adult-age-standardised-statistics.zip` | CC BY 4.0 (Otago; MoH, to confirm in a browser) | yes (via Wayback; direct is Cloudflare 403) | SA1/SA2; RC (16) | V (both mirrors 200) | place summaries NZDep decile counts (keyless, direct) |
| `fema_declarations` (openfema.py) | `geonet_quakes` → GeoNet FDSN events, NZ box, M ≥ 5 since 2000 (+ `geonet_volcanoes` alert levels). States of emergency: `nema_emergencies` **S** (civildefence.govt.nz Cloudflare 403) | `https://service.geonet.org.nz/fdsnws/event/1/query?minmagnitude=5&starttime=2000-01-01&minlatitude=-48&maxlatitude=-34&minlongitude=165&maxlongitude=179.99&format=text` (add a second box 180–185 in 0–360 for the Chathams, U); `https://api.geonet.org.nz/volcano/val` | CC BY 4.0 (GeoNet) | yes | point | V (595 events; 12 volcanoes) | NEMA seed |
| `noaa_billions` (noaa_billion.py) | `icnz_disasters` → ICNZ cost of natural disasters (241 events 1968–2026, NZD and CPI-adjusted) | `https://www.icnz.org.nz/industry/cost-of-natural-disasters/` | **ICNZ copyright, no open licence**: facts only, with attribution (open question §10) | yes | national events (no location) | V (HTML) | drop the series |
| `eia_860m` (eia_860m.py) | `ea_generation` → EMI DispatchedGenerationPlant.csv joined to `ea_nsp` Network Supply Points (NZTM coordinates) | `https://www.emi.ea.govt.nz/Wholesale/Datasets/Generation/GenerationFleet/Existing/DispatchedGenerationPlant.csv`; `https://www.emi.ea.govt.nz/Wholesale/Datasets/MappingsAndGeospatial/NetworkSupplyPointsTable/` (index → latest `YYYYMMDD_NetworkSupplyPointsTable.csv`) | CC BY 4.0 (Electricity Authority) | yes (302 → blob) | point via POC | V (161 rows; 2,676 NSP rows; 8 current units lack coordinates → pinned seed `ea_poc_pins.csv` or null) | MBIE electricity.xlsx (Incapsula; S) |
| `eia_coal` (eia_coal.py) | `nzpam_coal` → NZP&M coal production by mine 2024 (HTML table) | `https://www.nzpam.govt.nz/nz-industry/nz-minerals/minerals-statistics/coal/operating-mines-3/2024-production-figures` | CC BY 4.0 (NZP&M/MBIE) | yes | mine (position from permit centroid or pinned seed) | V (18 mines; private mines blank → null) | earlier-year pages |
| `msha_mines` (msha_mines.py) | `nzpam_permits` → NZP&M mineral and petroleum permits, NIWA ArcGIS mirror (snapshot ≈ May 2025) + `nzpam_gold` (gold production 1993–2024 xlsx) | `https://services3.arcgis.com/fp1tibNcN9mbExhG/arcgis/rest/services/Petroleum_and_minerals/FeatureServer/30/query?where=1%3D1&outFields=*&f=geojson`; `https://www.nzpam.govt.nz/assets/Uploads/our-industry/statistics/2023-24-minerals-statistics/gold-production-1993-2024.xlsx` | NZP&M data CC BY 4.0; mirror item unlicensed (attribute NZP&M) | yes | permit polygon; national/mine series | V | official `data.nzpam.govt.nz` FeatureServer (TCP reset from here; may work from NZ IPs) |
| `eia_shale_plays` (eia_shale_plays.py) | `nzpam_permits` petroleum layers (23 active permits, 37 offshore platforms) + seed `petroleum_fields.csv` (PML/PMP → field name: Māui, Pohokura, Kupe, Kapuni, McKee/Mangahewa, Tui…) **S** | `…/Petroleum_and_minerals/FeatureServer/23/query?…`, `/37/query?…` | as above | yes | polygon/point | V (layers listed; 37 sampled) | MBIE oil/gas production by field (Incapsula; S) |
| `usace_ports` (transport_hubs.py) | `nga_ports` → NGA World Port Index NZ mirror (22 ports) + seed `port_tonnage.csv` (MoT FIGS / port company annual reports) **S** | `https://services.arcgis.com/XTtANUDT8Va4DLwI/arcgis/rest/services/New_Zealand_Ports_(Prototype)/FeatureServer/0/query?where=1%3D1&outFields=*&f=geojson` | public domain (US NGA) | yes | point | V | manual seed |
| `faa_airports` (transport_hubs.py) | `ourairports` (NZ subset; also RNZAF bases) + `statsnz_intl_travel` (international arrivals by NZ airport) + seed `airport_pax.csv` (domestic, from airport annual reports, ≈) **S** | `https://davidmegginson.github.io/ourairports-data/airports.csv`; `https://www.stats.govt.nz/assets/Uploads/International-travel/International-travel-September-2026/Download-data/international-travel-september-2026.xlsx` (discover the latest via the release page `DocumentLink`) | public domain; CC BY 4.0 | yes | point | V | — |
| `faf5` (faf5.py) | `mot_freight` → National Freight Demand Study 2017/18 region × region tonnes **S** (transport.govt.nz Incapsula) | (manual) | Crown copyright, CC BY 4.0 expected (confirm) | no (manual) | region × region | U | **drop `trade.json`** if the seed is absent; the layer is hidden |
| `ipeds` (ipeds.py) | seed `universities.csv` (8 universities, main campus positions from the gazetteer/Wikidata) + optional `educationcounts_enrolments` **S** (Cloudflare) | (manual) `https://www.educationcounts.govt.nz/statistics/tertiary-participation/provider-based-enrolments.xlsx` | CC BY 4.0 | no for enrolments | point | U | positions only; enrolment null |
| `herd` (nsf_herd.py) | **dropped** (no per-university R&D series that can be scripted; TEC PBRF is Incapsula). Optional seed `tec_research_income.csv` **S** | — | — | — | — | — | universities ranked by a published rule without R&D (§5.15) |
| `nps_boundaries` (nps.py) | `doc_conservation_land` → DOC Public Conservation Land (NaPALIS), `Type = 'NATIONAL_PARK'` (13 parks) | `https://services1.arcgis.com/3JjYDyG3oajxU6HO/arcgis/rest/services/DOC_Public_Conservation_Land_FHV/FeatureServer/0/query?where=Type%3D%27NATIONAL_PARK%27&outFields=Name,Recorded_Area&maxAllowableOffset=0.01&outSR=4326&f=geojson` | CC BY 4.0 (DOC) | yes | polygon | V | — |
| `nps_visits` (nps_visits.py) | `doc_great_walks` → Great Walks bookings and bednights (HTML tables) + `doc_walks` (DOC Walking Experiences points, for positions) | `https://www.doc.govt.nz/about-us/our-role/managing-conservation/recreation-management/great-walks-management/great-walks-visitor-numbers/`; `https://services1.arcgis.com/3JjYDyG3oajxU6HO/arcgis/rest/services/DOC_Walking_Experiences/FeatureServer/0/query?where=1%3D1&outFields=*&f=geojson` | CC BY 4.0 | yes | Great Walk | V | — |
| `nhl_landmarks` (nrhp_nhl.py) | `wikidata_hnzpt` → Heritage NZ List Category 1 via Wikidata SPARQL (P1435 = Q28822544), **excluding** Wāhi Tapu (Q76846355) and wāhi tūpuna | `https://query.wikidata.org/sparql` (POST the query; `Accept: text/csv`; generic User-Agent `nzciv-pipeline/0.1`) | CC0 (Wikidata) | yes | point | V (1,112 items) | manual export from heritage.org.nz |
| `mirta` (mirta.py) | seed `nzdf_sites.csv` (≈ 10 camps/bases), with positions cited from `linz_gazetteer` (Linton, Burnham, Papakura), `ourairports` (Ōhakea NZOH, Whenuapai NZWP, Woodbourne NZWB), Wikidata (Waiouru Q7960254, Devonport Q5267834), Trentham pinned | (derived) | CC BY 4.0 / public domain / CC0 | yes | point | V (positions); Trentham U | — |
| `dmdc_personnel` (dmdc.py) | seed `nzdf_personnel.csv` (national totals by service from the NZDF annual report) **S** (nzdf.mil.nz 502) | (manual) | Crown copyright (confirm) | no | national | U | omit personnel |
| `oldcc_spending` (oldcc.py) | **dropped** (no regional defence spending series) | — | — | — | — | — | — |

New NZ-only sources that replace nothing in the US set are in §4. Others used across builders:

| NZ source id | What | URL | Licence | Keyless | Status |
|---|---|---|---|---|---|
| `mbie_rents` (optional) | Tenancy Services rental bonds (TA monthly, SA2-2019 quarterly): market rents of new bonds, used as a cross-check and caveat | `https://www.tenancy.govt.nz/about-tenancy-services/data-and-statistics/rental-bond-data/` (scrape `detailed-*.csv`) | CC BY (MBIE credit) | yes | V |
| `geonet_volcanoes` | 12 volcano alert levels (points, wonders or hazards) | `https://api.geonet.org.nz/volcano/val` | CC BY 4.0 | yes | V |

Rules for every new source module:

- Subclass `Source` with a full `SourceInfo`: id, title, publisher, homepage, licence (exact words, including grey-area
  notes), description, used_for.
- Page ArcGIS queries with `resultOffset`/`resultRecordCount=2000` until `exceededTransferLimit` is false. Assert the
  final count against `returnCountOnly`.
- Normalise longitudes (`lon < 0 → lon + 360` before projecting, or rely on the wrap in D1).
- Record `vintage` and `last_updated_at_source` where given. For Wayback sources, record the snapshot timestamp in the
  URL.
- Map the sentinel values to `None` in `process()`: `-999`, `-997`, `C`, `..`, `S`, `NULL`, blank, `Suppress`.
- Read xlsx with `_resource_util.xlsx_rows` (stdlib zip+XML). Stream big zips (`zipfile.open`) row by row. The 1.68 GB
  place-summaries CSV and the 159 MB business demography CSV must never be read whole.

---

## 4. New NZ sources (resources the US set lacks)

| Resource | Source id → source | URL | Licence | Keyless | Geography | Status | How it appears |
|---|---|---|---|---|---|---|---|
| Dairy | `statsnz_aps` → Agricultural Production Statistics 2022 final, Table 2 by TA: lc7193 total dairy cattle | `https://www.stats.govt.nz/assets/Uploads/Agricultural-production-statistics/Agricultural-production-statistics-Year-to-June-2022-final/Download-data/agricultural-production-statistics-year-to-june-2022-final-results-by-regional-territorial-authority-and-farm-type-revised.xlsx` | CC BY 4.0 | yes | RC, TA | V | Resource type `dairy` (category `agri`, unit "cows"), placed by lattice rule (below). Lens `dairy_density` (cows per km² of pasture), TA level. Optional seed `lic_dairy_districts.csv` (LIC 2023-24 Table 3.3; LIC copyright, facts only) **S** as a cross-check |
| Sheep and beef | `statsnz_aps`: lc6731 total sheep, lc7077 total beef cattle, lc7699 total deer | as above | CC BY 4.0 | yes | RC, TA | V | Types `sheep`, `beef`, `deer`. Lens `sheep_density`. 2025 annual workbook by region (`…Year-to-June-2025…xlsx`) for the region panel. EHINZ layer is a cross-check only |
| Kiwifruit | `statsnz_aps`: lc8555 kiwifruit canopy ha | as above | CC BY 4.0 | yes | RC, TA | V | Type `kiwifruit` (ha) |
| Wine | `statsnz_aps`: lc8600 wine grapes planted ha; optional seed `nzw_vineyard_regions.csv` (NZ Winegrowers Annual Report 2026, producing ha by wine region; NZW copyright, facts only) **S** | as above; `https://www.nzwine.com/media/gzejco0t/nzw-annual-report_2026_final_v5_web.pdf` | CC BY 4.0; NZW copyright | yes / manual | TA; wine region | V | Type `vineyard` (ha). APS is the mapped value; NZW only in the Almanac |
| Forestry | `statsnz_aps`: lc6009 plantations of exotic trees intended for harvest (ha, farm-survey basis, **undercounts corporate forests**, mark ≈) + LCDB class 71 share from `world` | as above | CC BY 4.0 | yes | TA; hex | V | Type `plantation`, placed on hexes with LCDB class 71 ≥ 50%. NEFD (MPI, Incapsula) seed **S** optional |
| Fisheries | **Gap**: no open landings-by-port dataset (MPI blocked). Optional seed `fishing_ports.csv` (major fishing ports with WPI positions, no tonnage) **S** | — | — | — | point | U | Omitted unless seeded. The Almanac states the gap |
| Geothermal | `ea_generation` (FuelCode GEO; Wairakei, Ōhaaki, Kawerau, Ngāwhā, Ngā Awa Pūrua, Te Huka, Tauhara) | §3 | CC BY 4.0 | yes | point | V | Type `geothermal` (MW) |
| Hydro | `ea_generation` (HYD; Waikato, Waitaki, Clutha, Manapōuri schemes) | §3 | CC BY 4.0 | yes | point | V | Type `hydro` (MW) |
| Wind | `ea_generation` (WIN) | §3 | CC BY 4.0 | yes | point | V | Type `wind` (MW per site) |
| Solar, battery, gas, coal/gas, diesel | `ea_generation` (SOL, ELE, GAS, CLG, DSL) | §3 | CC BY 4.0 | yes | point | V | Types `solar`, `battery`, `gas_plant`, `coal_plant` (Huntly Rankines, CLG), `diesel` |
| Gold | `nzpam_gold` + `nzpam_permits` (Macraes 41064, Waihi 41808/60541) | §3 | CC BY 4.0 | yes | mine | V | Type `gold` (kg/yr) |
| Coal | `nzpam_coal` | §3 | CC BY 4.0 | yes | mine | V | Type `coal_mine` (tonnes/yr) |
| Ironsand | `nzpam_permits` (Taharoa, Waipipi) + `ironsands-production-2000-2024.xlsx` (same index page, U) | `https://www.nzpam.govt.nz/nz-industry/nz-minerals/minerals-statistics/industry-statistics` | CC BY 4.0 | yes | mine | U | Type `ironsand` |
| Oil and gas | `nzpam_permits` (PML/PMP, platforms) + seed `petroleum_fields.csv` **S** | §3 | CC BY 4.0 | yes / seed | field | V / S | Types `oil`, `gas` (field area, non-additive as today) |

**Agri placement rule** (published in `resources.json` type descriptions):

1. For each TA and each agri type, take the APS value (null if `S`).
2. Spread it over the TA's hexes in proportion to the hex's matching LCDB share: pasture for dairy, sheep, beef and
   deer; cropland class 33 for kiwifruit and vineyard; class 71 for plantation.
3. Place one icon on a hex when its share of that TA total is ≥ X and the TA ranks in the national top N for the type.
   X and N are re-tuned so each type draws 10–40 icons.
4. The icon value is "≈ <n> head in this hex (spread from the TA total)".

---

## 5. Builder-by-builder changes

The run order stays topological:

- `world` → `cities` → `resources`
- → `regions`, `tas`, `lenses`, `disasters`, `citizens`, `districts`, `infrastructure`
- → `trade`, `defence`
- → `wonders`
- → `catalog` (last)

Module renames: `states.py` → `regions.py`, `counties.py` → `tas.py`, `military.py` → `defence.py`. `Locator` moves to
`core/locate.py`.

### 5.1 `world.py` (M2)

- REQUIRES `statsnz_boundaries, linz_coastline, linz_lakes, natural_earth, etopo, lcdb`.
- `HEX_RADIUS_KM` = gate D2 (expected 5.0). `MARGIN_KM` 100.
- Delete `CONUS_EXCLUDE`. Add the Chathams inset (§2.3).
- Relief thresholds re-derived (§8). The valley-floor rule needs ≥ 6 samples, which stride-4 ETOPO satisfies.
- Cover table from LCDB (§2.6). `NLCD_STEP_KM` → `LCDB_STEP_KM = 0.5`. The lookup uses `TransverseMercator`.
- Rivers: rank filter removed, min 0.5 km, simplify 1 km, names macronised.
- `ShapeIndex` buckets go from 100/60/200/100 km to about 20 km.
- The TA no longer has to sit in its owner region. `unit_samples` (lens unit) and `ta_samples` are added.
- All text rewritten:
  - `WATER_TABLE` (l.32-36)
  - `WATER_NOTE` (l.38-45)
  - `RELIEF_NOTE` (l.55-58)
  - `COVER_NOTE` (l.75-80)
  - the sliver comment (l.357-372)
- `world.json` writes:
  - `regions: [{code, abbr, name}]` instead of `states`
  - `tas: [{code, name}]` and `ta: [int]` instead of `counties`/`county`
  - `projection` (always)
  - `version: 3`

### 5.2 `cities.py` (M3)

- REQUIRES `_world, linz_gazetteer, statsnz_concordance, statsnz_fua, census23, place_summaries, statsnz_regional_gdp, statsnz_business_demography, statsnz_spe`. `ADE` is optional.
- One city per FUA 2026 (55). The id is the 4-digit FUA code. `name` is the FUA name. `full` is "<name> functional
  urban area (<class>)". `fua_class` comes from TFUA (1 metropolitan, 2 large, 3 medium, 4 small).
- Position: the gazetteer point of the FUA's main urban core. Match the FUA name to `feat_type in {City, Town}`, Official
  status first, macron-insensitive. Fall back to the IFUA 101 core polygon's largest-UR centroid.
- `CAPITAL_FUA = "1004"` (Wellington). `capital: true` only there, and the browser fallback is removed.
- Delete `NON_CONUS`, `parse_cbsa_name`, `PLACE_SUFFIX`, `HYPHENATED` and `fips_of_usps`.
- `nearest_land(max_rings)` becomes R-relative: `ceil(40 km / (√3 R))` rings, so about 5 at R 5.
  `free_cell(max_rings=2)` stays at 2 rings, a 17 km spacing. With small hexes, banners declutter by zoom (JS), not by
  cell spacing.
- **Footprint**: a land cell belongs to an FUA when ≥ 4 of its 7 SA2 samples (via the concordance, largest land part)
  are in the FUA.
- **Population**: 2023 Census usually resident population summed over SA1s in the FUA (SA1 → FUA via the concordance).
  `population_note` says "sum of SA1 counts, each randomly rounded to base 3".
- **Employed**: full-time + part-time, summed the same way.
- **Medians** (`median_income` household, `median_rent` weekly) are published values only:
  - Use the place-summaries value for the FUA's principal **Urban Rural** area (e.g. UR "Hamilton"), with
    `median_basis: "urban core <UR name>"`.
  - Otherwise `null`. They are never averaged.
- `home_value`, `rent_burden` = `null` (no open source; the contract allows null).
- `unemployment` = unemployed ÷ (FT + PT + unemployed).
- **Gold**: GDP apportioned per D7, giving `gdp`, `gdp_year` (2025 = YE March), `gdp_by_industry`, and
  `gdp_estimated` (always set, listing the apportioned industries). The `regions` builder carries `gdp_parts`.
- **Growth**:
  - With `STATSNZ_ADE_KEY`: ADE POPES_SUB_010 (FUA ERP 2023 base).
  - Keyless: `null` with `growth_note` ("FUA population estimates need the Aotearoa Data Explorer").
  - It is never derived from census-vs-ERP differences.
- `pop_series`: from ADE when keyed, else `null`.
- National row: `place_summaries` code "NZ".
- `nation.json`:
  - `vintage`: "2023 Census"; `year`: 2023
  - `gdp_vintage`: "Stats NZ regional GDP, YE March 2025"
  - `growth_vintage`: "Stats NZ subnational population estimates, 30 June 2026 (provisional)"
  - `currency`: "NZD"; `rent_period`: "week"
  - `industries`: the ANZSIC06 divisions A–S

### 5.3 `yields.py` (helper, M3)

| Yield | Measure |
|---|---|
| `food` | workers in ANZSIC A (Agriculture, Forestry and Fishing), census by usual residence (`VAR_2_591`) |
| `production` | workers in B + C + E (mining, manufacturing, construction) |
| `gold` | GDP in NZD, unit `nzd` |
| `science` | workers in M (professional, scientific, technical) + J (information media and telecommunications) |
| `culture` | workers in R (arts and recreation services) |

Other changes:

- Descriptions name Stats NZ.
- `INDUSTRY_LINES` becomes a map from ANZSIC division to census `VAR_2_*` field.
- `FEMALE_OFFSET` is deleted.
- `GDP_LINES` becomes the regional-GDP `Series_title_3` names. GDP identities are rebuilt for NZ: CONFIDENTIAL cells are
  recovered as parent minus disclosed siblings where that is exact, otherwise left `null` with
  `gdp_undisclosed`.
- `bea_combos` and `sum_counties` are deleted.
- New helper `apportion_gdp(region_gdp, ec_by_area_industry, concordance) -> (fua_parts, rest)` with exact-sum rounding
  (largest remainder to 0.1 NZD m).

### 5.4 `growth.py` (helper, M3)

- The source becomes `statsnz_spe` (RC/TA, 30 June). `BASELINE_YEAR = 2023` (census year, 2023-base ERP).
- The window is `[2023, 2026]`, stitched from the 2025 and 2026 releases on the same base. Check that both are
  "2023-base".
- `MAX_GROWTH` stays at 0.25.
- `growth_years` end = latest ERP year, **decoupled** from `nation.year`. This is a contract change, §6.

### 5.5 `regions.py` (was `states.py`, M3)

- 17 entries in world order. Chathams has `ranked: false` and null ranks.
- `code`, `abbr`, `name`.
- Economy: place summaries RC rows for population and medians, regional GDP (Tasman/Nelson split ≈), and `gdp_parts`
  (`{fuas: {id: nzd}, rest: nzd}`).
- Growth from SPE.
- Label sizes: `MIN_LABEL_KM, MAX_LABEL_KM` become `max(2.5 R, 6) .. 60` km (proposal, §8).
- `ENERGY_NOTE` rewritten with NZ thresholds.
- Delete `"0400000US"`.

### 5.6 `tas.py` (was `counties.py`, M4)

- One row per TA (67, including the Chathams).
- Columns: `code, name, region, regions, population, land_km2, density, income, rent, deprivation, median_age, overseas_born, degree, internet, homeownership, te_reo, no_vehicle, forest, indigenous, crop, pasture, developed, fua, cell, religion, largest_religion, quakes`.
- Metrics are published TALB values from place summaries. **Auckland** is TA 076, and place summaries also give 21 local
  boards; the plan uses TA 076 only.
- `land_km2` from Stats NZ `LAND_AREA_SQ_KM`.
- `fua`: the FUA holding the largest share of the TA's population, or null.
- Delete the `"0500000US"` handling and the `geoid[:2]` state logic (l.123, 168, 192).

### 5.7 `lenses.py` (M4)

The spreading unit comes from gate D6. The proposed NZ lens set keeps an id where the meaning carries over and
renames it where it does not.

| id | group | format | Measure | Caveat (`note`) |
|---|---|---|---|---|
| `density` | people | int, people/km² | CURP 2023 ÷ land km² of hex | Usual residents on census night, randomly rounded |
| `age` | people | years | median age (published per unit) | noise-protected median; null under 6 people |
| `overseas_born` (was `foreign_born`) | people | pct | born overseas ÷ total stated | of people who stated a birthplace |
| `te_reo` | people | pct | speakers of te reo Māori ÷ total stated | Māori data sovereignty caveat (D10); self-reported ability to hold a conversation |
| `income` | prosperity | nzd | median household income (published per unit) | before tax, annual; noise-protected median |
| `rent` (replaces `home`) | prosperity | nzd, **per week** | median weekly rent (census) | census rents of all renting households, not market rents of new bonds (MBIE) |
| `deprivation` (replaces `poverty`) | prosperity | category / int 1–10 | NZDep2023 decile (SA2 population-weighted, or SA1 aggregated) | ordinal deciles, area-level not individual, 10 = most deprived; describes areas, never people or iwi |
| `homeownership` | prosperity | pct | owned + held in family trust ÷ total stated | household tenure |
| `degree` (was `bachelors`) | knowledge | pct | bachelor's degree or higher ÷ 15+ stated | |
| `internet` (was `broadband`) | knowledge | pct | households with internet access ÷ stated | access of any kind, not speed |
| `no_vehicle` (replaces `commute` minutes; the census has no travel time) | life | pct | households with no motor vehicle | |
| `active_travel` | life | pct | walk/jog + bicycle + bus + train + ferry ÷ commuters stated | census day; by usual residence |
| `wellbeing` (replaces `amenities`; optional) | life | float | NZHS K10 high/very high distress, age-standardised, **regional council level** | survey estimates with CIs (≈); one value per region |
| `religion` (was `faith`) | faith | pct | any religious affiliation ÷ total stated | residents' self-reported affiliation (unlike the US congregational count) |
| `largest_religion` (was `faith_tradition`) | faith | category: christian, hindu, buddhist, islam, maori_religions, other | the largest affiliation among the affiliated | Māori religions (Rātana, Ringatū…) are shown as Stats NZ classifies them; sovereignty caveat |
| `quakes` (replaces `disasters`) | hazards | int | GeoNet M ≥ 5 events with epicentre within 25 km of the hex centre since 2000 | epicentres, not damage or shaking |
| `forest`, `farmland`, `developed` | land | pct | LCDB shares (§2.6) | LCDB 2023 classes |
| `indigenous_forest` (new) | land | pct | LCDB 54 + 69 | native bush vs exotic plantation |
| `dairy_density`, `sheep_density` (new, M5) | land | float | APS 2022 head per km² of pasture, TA | 2022 values perturbed for confidentiality; spread over pasture hexes |

- Dropped: `uninsured`, `veterans` (no NZ census question).
- Ethnicity-share lenses are **not** in v1 (open question §10).
- `check()` expects the NZ community lens ids and sources (l.511-512).

### 5.8 `disasters.py` (M5)

- `geonet_quakes`: national series by year, the largest events list, and per-region counts.
- `geonet_volcanoes`: current alert levels.
- `icnz_disasters`: an events table with NZD cost and CPI-adjusted cost, national only, attributed. It is included only
  if the licence question resolves, otherwise left out.
- `nema_emergencies` seed if present.
- Delete the FEMA/NOAA types, the CT crosswalk and `"USD, CPI-adjusted"`. `RECENT_DAYS` stays at 365.

### 5.9 `citizens.py` (M5)

Rows per FUA, summed from SA1 or SA2 (≈ rounded):

| Row | Source fields | Categories |
|---|---|---|
| workforce | ANZSCO major group (`VAR_2_701..711`) | 8 groups → executive (Managers), engineer/scholar split (Professionals: one key, `professional`), technician, healer (community and personal service), clerk, service (sales), maker (machinery operators), labourer |
| age | 5-year groups → 4 bands | |
| commute | `VAR_2_773..786` | drove (private + company car), passenger, transit (bus + train + ferry), walk/cycle, home, other |
| education | `VAR_2_238..252` | none, school, post-school certificate/diploma, bachelor's, postgraduate |
| nativity | `VAR_1_95/96` + broad areas | `nz_born`, `overseas_born` (+ Pacific, Asia, UK/Ireland, other) |

- "Born in this state" has no NZ equivalent and is removed.
- `reliable`: false for small regional centres.
- FIGURES and thresholds are unchanged (they are generic).

### 5.10 `districts.py` (M5)

- Source `statsnz_business_demography` employee counts (EC) by ANZSIC06 group and subdivision. SA2 → FUA, and TA.
- Rule constants become shares, or absolute values scaled by about /10 (§8). Suppressed or zero cells: EC is randomly
  rounded, so very small cells are "lower bound"-like. Mark `rounded: true`.
- CATALOG mapped to ANZSIC06, for example:

| District | ANZSIC06 codes |
|---|---|
| campus | M69 professional, P81 tertiary, J54/J58 software and media, M70 computer systems design |
| financial | K62–K64 |
| industrial | C11 food product manufacturing; badge "Dairy town" for C113 |
| harbour | I52 transport support services; needs a wet footprint |
| commercial | G, H |
| entertainment | R |
| encampment | O760 Defence |
| government plaza | O751 central government vs O753 local government (the US `own` split is replaced by the subdivision) |
| aerodrome | I49 |
| power | D26 |

- Badges: "Dairy town", "Timber town" (A03, C14), "Wine country" (C1214), "Port town", "Tourism town"
  (H44 accommodation share), "Capital city" (Wellington only).
- `STATE_CAPITALS` becomes `COUNCIL_SEATS`, the regional council head-office towns. Verify each from council
  websites before shipping:
  - Whangārei, Auckland, Hamilton, Whakatāne (Toi Moana), Gisborne, Napier, Stratford, Palmerston North (Horizons)
  - Wellington, Greymouth, Christchurch, Dunedin, Invercargill, Richmond, Nelson, Blenheim, Waitangi (Chathams)
- The college-town fallback uses `universities.csv` (8), with no enrolment share unless that seed exists.
- River sampling: 4 km → `0.8 R`.

### 5.11 `resources.py` (M5)

- Types (§4):
  - energy: hydro, geothermal, wind, solar, battery, gas_plant, coal_plant, diesel
  - mineral: coal_mine, gold, ironsand, oil, gas
  - agri: dairy, sheep, beef, deer, kiwifruit, vineyard, plantation
  - `nuclear`, `pumped_storage` and shale plays are removed.
- Thresholds (§8): single-plant MW floors are lowered, and the per-hex cluster rule is replaced by a per-site rule
  (EMI rows are plants or units: group by `PlantName` minus the unit suffix).
- Coal in **tonnes**.
- `locate()` → `region` abbr + `fua` via `core/locate.py`.
- `summary.regions` replaces `summary.states`.
- Detail strings read "<Operator>, <TA name>".
- Positions: NSP NZTM → lon/lat via `TransverseMercator.inverse`. The 8 uncoordinated units are positioned from
  `ea_poc_pins.csv` (sourced from gazetteer/Wikidata) or dropped, with a NOTE.

### 5.12 `infrastructure.py` (M5)

- Roads: NZTA SH (if the licence is confirmed) or NE 10m.
  - Classes: `motorway` (ONRC "National High Volume" or named motorway/expressway) and `state_highway`.
  - Route names "SH1", "SH2"…; `_route_name` (l.161-169) is rewritten.
- Rail: KiwiRail, with tiers `main` (NIMT, MNL, MSL, ECMT, Midland) and `secondary`. Mothballed lines (e.g.
  Stratford–Okahukura) are excluded or tagged by the published rule.
- **Cook Strait**: add an explicit `ferry` link class (Wellington–Picton) for roads and rail ferries, drawn dashed over
  water.
- `SAMPLE_KM` 4 → `0.4 R` (2 km at R 5). `SITE_RINGS` 2 → `ceil(10 km / (√3 R))`.
- Ports: WPI 22 points, tonnage from the seed or null; `type: "coastal"` only.
- Airports: OurAirports `scheduled_service = yes` (≈ 30), with `hub` tiers:
  - international (AKL, CHC, WLG, ZQN)
  - regional (scheduled)
  - Passengers: international arrivals (Stats NZ) + domestic seed (≈).
- The 300 kB budget stays.

### 5.13 `trade.py` (M5, conditional)

- Built only when `mot_freight` (NFDS 2017/18) exists, otherwise skipped with a NOTE. The app hides the layer when
  the file is missing.
- Zones are the 16 regions. `kind: "region"`; `rest_of_region` is not needed.
- Units: tonnes (`tonnes_k`) and tonne-km (`tkm_m`). `value_mnzd` is null (NFDS has no value).
- `MIN_KM` 250 → 80. `TOP_N` 40 → 15.
- A* step costs gain the Cook Strait ferry edge.
- Inter-regional flows only. The Chathams are off-network.

### 5.14 `defence.py` (was `military.py`, M5)

- Curated `nzdf_sites.csv` (`curated: true`):
  - Army: Linton, Burnham, Waiouru, Papakura, Trentham
  - Navy: Devonport
  - Air Force: Ōhakea, Whenuapai, Woodbourne
  - plus the Waiouru training area polygon from DOC/LINZ if available, else a point
- Components: `army`, `navy`, `air_force`, `joint`/`reserve`.
- Personnel: the national seed, if present.
- No spending, no ranges list.
- Thresholds: `MAJOR_KM2` 100 → 5 and `BASE_KM2` 10 → 1. The text "a hex is about 1,600 km²" is rewritten from R.
- The `Locator` moves to core.
- Advisor and copy are titled **"Defence"**, framed as presence and capability, never conquest.

### 5.15 `wonders.py` (M5)

Rules, each published as text:

1. All 13 **national parks** (DOC NaPALIS `NATIONAL_PARK`, named parks), positioned at the polygon's pole of
   inaccessibility. Rank by area, which is published (Fiordland ≈ computed).
2. **Great Walks** (10): the top 5 by total bednights in the latest season. Bednights are not walkers, and the rule
   says so.
3. **Universities**: all 8 (seeded positions). There is no R&D rank.
4. **Heritage NZ Category 1**: a curated ≤ 12 list (`curated: true`) chosen from Category 1 places with List numbers,
   e.g.:
   - Treaty House, Waitangi
   - Parliament Buildings
   - Old St Paul's
   - Larnach Castle

   The final list is chosen from the Wikidata extract and each entry is verified against the List. Each links to `https://www.heritage.org.nz/list/<listno>`. Wāhi tapu and wāhi tūpuna are never included.
5. **UNESCO World Heritage**: Tongariro and Te Wāhipounamu, shown as a flag on the parks.

- Count expected 30–40. `check` WARN outside 20–45.
- `JITTER_KM` → `(0.2, 0.4, 0.8, 1.6) × R`. `rings=2` placement stays.
- Ids: `doc-<NaPALIS_ID>`, `gw-<slug>`, `uni-<slug>`, `hnz-<listno>`.

### 5.16 `catalog.py`

Unchanged. Every new source must populate `_files` and `vintage` so it appears in `sources.json`.

### 5.17 `pipeline/check.py` (M1, then each milestone)

| Lines | Change |
|---|---|
| 37, 997-998 | Remove `CONUS_EXCLUDE` |
| 44-49 | COVER_KEYS unchanged; PCT_KEYS + `indigenous` |
| 155 | version 3 |
| 170-173 | regions need `code` (`^\d{2}$`), `abbr` (ISO suffix `^[A-Z]{3}$`), `name`; tas need `code` (`^\d{3}$`), `name` |
| New | assert `projection` present and round-trips; no `owner == -2`; inset rules (§2.3) |
| 309-311 | city ids `^\d{4}$` (FUA) |
| 317-319 | exactly one capital, message "Wellington" |
| 330-331 | city `regions` ⊂ world abbrs |
| 357, 673 | TA codes `^\d{3}$` |
| 406-407 | rank range over ranked regions only (`ranked != false`): 1..16 |
| 472 | units `workers`/`nzd` |
| 554-594 | `region`, `fua` keys |
| 639-684 | tas.json columns |
| 719-727 | population from census23 |
| 768-792 | `published_city_yields` recomputes from census23 |
| 827-883 | unsampled TA placement from gazetteer/TA centroid |
| 1014 | label "regions (16 + Chatham Islands)" |
| New | **D7 GDP sum check**: for each region and industry, `Σ fua_parts + rest == published` within 0.5 NZD m, and Tasman + Nelson == the combined value |
| New | no lens or column has the value 0 where the source said confidential (sentinel audit: interim values never equal -999/-997) |
| New | macron audit: names in regions/tas/cities equal the source strings exactly |
| Budgets | world/lenses budgets set at gate D2; layer files 300 kB eager / 600 kB lazy unchanged |

---

## 6. Contract changes (docs/DATA_CONTRACTS.md v3, field by field)

The doc is edited at the start of M1 (renames and shapes) and amended at each gate (R, lens unit). The header line
changes to "Albers equal-area (NZ parameters, see `projection`)".

### 6.1 Global

| Was | Becomes |
|---|---|
| "US cells", "lower 48 + DC", "Canada, Mexico" | "NZ land cells", "16 regions + Chatham Islands", "no foreign land" |
| money in US dollars; `_musd` | NZD; `_mnzd` |
| short tons, ton-miles | tonnes, tonne-km |
| `state` (postal abbr) item field | `region` (ISO 3166-2:NZ suffix) |
| `cbsa` item field | `fua` (4-digit FUA code) |
| `county` item field (5-digit GEOID) | `ta` (3-digit TA code) |
| sources named ACS/BEA/… | NZ source ids from §3 |
| (new) | Confidentiality rule: FRR3 counts; sentinels → null; sums of rounded counts carry `approx: true` or are listed in an `estimated` field and shown with ≈ |
| (new) | Māori data rule (D10) as a contract section: which fields are Māori data, and the required caveat text |

### 6.2 world.json (version 3)

| Field | Was | Becomes |
|---|---|---|
| `version` | 2 | 3 |
| `grid.radius` | 25 | gate D2 (expected 5) |
| `margin` | 200 | 100 |
| `projection` | absent (only in `_world`) | `{kind: "albers", lat1: -36, lat2: -46, lat0: -41, lon0: 173, R: 6371.0088, min_x, max_y, margin, insets: [{id, dx, dy, frame}]}` (required) |
| `owner` | index into `states`; -2 foreign | index into `regions`; -2 reserved, unused |
| `county` | index into `counties` | `ta`: index into `tas` |
| `states` | `[{fips, abbr, name}]` | `regions: [{code: "01", abbr: "NTL", name: "Northland", ranked: true}]` (17; Chathams `{code: "99", abbr: "CIT", name: "Chatham Islands", ranked: false}`) |
| `counties` | `[{geoid, name}]` | `tas: [{code: "001", name: "Far North District"}]` |
| `pct` | 7 keys | + `indigenous` |
| `tables.cover[].nlcd` | NLCD codes | `lcdb` codes |
| `rivers[].name` | NE names | macronised names |
| `_world` interim | `county`, `county_samples`, `states`, `counties` | `ta`, `ta_samples`, `unit_samples` (+ `units` list), `regions`, `tas` |

Region names: use the place names without "Region" ("Northland", "Waikato", "Manawatū-Whanganui", "Hawke's Bay",
"Bay of Plenty"…), so labels fit. The official name ("Northland Region") goes in `full`.

### 6.3 cities.json

| Field | Becomes |
|---|---|
| `id` | 4-digit FUA 2026 code |
| `full` | "<name> functional urban area" |
| `states` | `regions` (ISO abbrs) |
| `metro` | `fua_class: "metropolitan"\|"large"\|"medium"\|"small"` |
| `capital` | Wellington only |
| `counties` | `tas` (TA codes the FUA overlaps, by population) |
| `footprint` | rule restated with SA2 samples |
| `median_rent` | weekly; + `median_basis` (string or null) |
| `home_value`, `rent_burden` | allowed null (always null in v1) |
| `gdp`, `gdp_by_industry` | NZD, apportioned; `gdp_estimated` always set (list); + `gdp_basis: "apportioned from regional GDP by employee counts"` |
| `growth`, `growth_years`, `pop_series` | null unless ADE keyed; + `growth_note` |
| `population_note` | new |
| `ranks` | unchanged; over 55 FUAs |

### 6.4 states.json → regions.json

Same order as world `regions`. `fips` → `code`. `abbr` is the ISO suffix. `ranks: 1..16` (null for the Chathams).
`label.size` is clamped to the new range (§8). There is a new `gdp_parts: {fuas: {id: nzd}, rest: nzd}` and a new
`gdp_estimated` (Tasman and Nelson). `energy.note` is rewritten. `land` is unchanged.

### 6.5 nation.json

| Field | Becomes |
|---|---|
| `vintage` | "2023 Census" |
| `year` | 2023 |
| `gdp_vintage` | "Stats NZ regional GDP, YE March 2025" |
| (new) | `growth_vintage`, `growth_years`, `currency: "NZD"`, `rent_period: "week"`, `locale: "en-NZ"` |
| `yields[].unit` | `workers\|nzd` |
| `industries` | ANZSIC06 divisions A–S |

The growth rule text changes: the window end is the latest ERP year, not `year`.

### 6.6 lenses.json

| Item | Change |
|---|---|
| `vintage` | "2023 Census" (per-lens `vintage` allowed) |
| `format` | `nzd` replaces `usd`; `minutes` removed; `category` kept |
| `source` | ids from §3 |
| `values` | "null on cells outside NZ land" |
| Required `note` | becomes required for **every** lens (honesty rule) |
| Community lens table | replaced by §5.7 |
| New field | `unit_level: "SA3"\|"SA2"\|"TA"\|"RC"` per lens |

### 6.7 resources.json

`types` per §4/§5.11. Items: `state` → `region`, `cbsa` → `fua`. `summary.states` → `summary.regions`. Units: MW,
tonnes, kg, head, ha, km² (field area).

### 6.8 counties.json → tas.json

Columns per §5.6. Formats: `text`, `km2`, `nzd`, `pct`, `int`, `float`, `category`. `geoid` → `code`, `state` →
`region` (+ `regions`), `cbsa` → `fua`. Same null rules.

### 6.9 Optional layer files

| File | Changes |
|---|---|
| citizens.json | `nativity` keys `nz_born, overseas_born` (+ areas); workforce keys per §5.9; `cities` keyed by FUA; `lines` text cites `VAR_*` fields |
| districts.json | `naics` → `anzsic`; `own` removed; `industries[].us_emp` → `nz_emp`; `cities[].counties` → `tas`; `rule.county_note` → `rule.ta_note`; `counties` → `tas`; `basis: "business_demography"`; + `rounded: true` |
| infrastructure.json | `road_classes: motorway, state_highway, ferry`; route names "SH1"; ports `type: "coastal"`, `tons` → `tonnes` (null if no seed); airports `hub: "international"\|"regional"\|null`, `enplanements` → `passengers` (+ `passengers_basis`), `cargo_lbs` removed; items `region`/`fua`/`ta` |
| trade.json | `units: {tonnes_k, tkm_m}`; `value_mnzd` null; zones `kind: "region"`; `national_*` by tonnes |
| military.json → defence.json | `components: army, navy, air_force, joint`; no `spending`; `regions` |
| wonders.json | ids per §5.15; `state` → `region`; `rd_usd` removed |
| disasters.json | `quakes`, `volcanoes`, `events` (ICNZ, `cost_nzd`, `cost_nzd_cpi`), `emergencies` (seed); per-region rows |

### 6.10 Browser extension API section

`#region=`, `selectRegion`, `panels.region`, `ev.region`, highlight `{regions}`, `loadTAs`/`data.tas`, advisor levels
`regions/fuas/tas`, per §7.1.

---

## 7. Browser changes by file

The exhaustive per-line list is `out/research/js_inventory.md` §10. Line refs below are its non-comment hits, condensed
into ranges. Category letters:

| Letter | Meaning |
|---|---|
| a | identifier or data key |
| b | copy |
| c | formatting or units |
| d | geometry, zoom or threshold |
| e | US art |
| f | branding |

Comment hits (a~, b~) are fixed in passing. The app-state `state` object is **not** renamed.

### 7.1 Cross-cutting renames (do in one pass per milestone, after DATA_CONTRACTS)

| Area | Was | Becomes |
|---|---|---|
| Hash | `#state=` (FIPS/postal/name) | `#region=` (REGC code / ISO abbr / name, case- and macron-insensitive) |
| Hash | `#city=` | unchanged key, FUA code |
| Hash | `view`, `advisor`, `layers`, `lens`, `at` | unchanged (layer id `military` → `defence`) |
| App API | `selectedState`, `selectState`, `panels.state`, `ev.state` | `selectedRegion`, `selectRegion`, `panels.region`, `ev.region` |
| App API | highlight `{states}` | `{regions}` |
| App API | `loadCounties`, `data.counties` | `loadTAs`, `data.tas` |
| App API | `onState` | `onRegion` |
| Advisor levels | `states/metros/counties` | `regions/fuas/tas` |
| Identifiers | `*State*`, `*County*`, `*Metro*` | `*Region*`, `*TA*`, `*Fua*`/`*Urban*` (js_inventory §8.3) |
| Constants | `METRO_MIN`/`BIG_METRO_MIN` in five files | one `SIZE` table in a new `web/js/sizes.js` (§8) |
| DOM | `data-state`, `data-clear-state`, `data-county` | `data-region`, `data-clear-region`, `data-ta` |
| DOM | `#yr-tab-states/metros` | `#yr-tab-regions/urban` |
| Storage | `civusa.recentLenses` | `nzciv.recentLenses` |
| Storage | `advisors.explorer.v1` | `nzciv.advisors.explorer.v2` |
| Storage | `cityview.legendOpen` | `nzciv.cityview.legendOpen` |
| Format | `"$"`, `"en-US"`, `"usd"` | `"$"` (with "NZ$" in share images and out-of-context tooltips), one `LOCALE = "en-NZ"`, `"nzd"` |
| Search | `norm()` | NFD + strip combining marks + lower case; dual-name "/" fold |
| Zoom | px/km caps | `k / grid.R` (Rpx), following `ext/cityView/index.js:175` |
| Projection | hard-coded Albers in terrain.js | read `world.projection` incl. insets |

### 7.2 Every file

| File | Change | Line refs |
|---|---|---|
| `web/index.html` | Copy and branding. `lang="en-NZ"`. Title "nzciv — Aotearoa New Zealand as a strategy game". Meta and OG text. Canonical/og/twitter URLs (host TBD). Brand "Aotearoa New Zealand" with a non-★ glyph (fern or koru). Search placeholder "Search towns, cities & regions". Canvas aria text. | b 6-7,15-16,21-26,31-32,36-37,48,68; f 6,10-26 |
| `web/og-image.png` | Regenerate from the NZ home view (M6) | — |
| `web/css/style.css` | Comment "city / region panel"; a `.cp-kind` text hook | a 221; b 9 |
| `web/css/cityview.css` | `--sc` comment → region colour | a 2 |
| `web/css/advisors.css` | none | — |
| `web/js/main.js` | `#region` parsing (`stateFromHash` → `regionFromHash`, accepts code/ISO/name, macron-insensitive); every `selectedState`/`selectState`/`panels.state`/`ev.state`; `HOME_M` from `world.margin`; `PORTRAIT_ZOOM` rethought for a portrait country (fit height on desktop); zoom clamps l.443/489 in Rpx; aria/announcement copy | a 2,9,53-55,64,99,246,281,533,538,543,553,561-564,571-573,585,589,602-603,606,614-615,630-631,635-636,672,730,745,780,803,1020,1040-1041,1097,1171-1173,1213,1242,1257; b 9,54,120-121,533,536-538,566,585,789; d 44,293,312,443,489,704-705 |
| `web/js/world.js` | `regions`/`tas` loading; `stateIndex` → `regionIndex` (code/abbr/name, macron-insensitive); `stateColor` → `regionColor`; region label fitting; delete the `isCapital` fallback `"47900"` (l.113) | a 40-41,52-55,58,101-102,108,216-218,239,245,258,291,305-306,309,402-408,412; b 315; d 113 |
| `web/js/camera.js` | `maxScale = 150 / grid.R`, `minScale` from fit; re-check `RHO` on a tall map | d 19-20,159 |
| `web/js/color.js` | `STATE_PALETTE` → `REGION_PALETTE` (comments only flagged; rename the export) | (a~ only) |
| `web/js/format.js` | `LOCALE = "en-NZ"`; `money`/`dollars`; compact suffixes k/m/bn decided once (proposal: "k", "m", "bn"; NZ Govt style) | b 12-13; c 11-13,17; d 7 |
| `web/js/hex.js` | none (generic; consider a JS test reading `tests/fixtures/hex_cases.json`, §9) | — |
| `web/js/icons.js` | Defence icons: `m-army`, `m-navy`, `m-air` (kiwi roundel); remove Marines/Guard | e 750,754,769,937-938 |
| `web/js/terrain.js` | Comment and copy for NZ cover classes | e 30 |
| `web/js/app/api.js` | `CORE_KEYS` lens/city/region/at; signature | a 54; b 94 |
| `web/js/app/urlstate.js` | `region` key read/write | a 9,19; b 19,24; c 20 (false positive `$`) |
| `web/js/app/search.js` | `kind: "region"`, placeholder, empty message, macron-insensitive `norm`, ISO abbr match | a 26-28,76,93; b 17,29,67 |
| `web/js/app/share.js` | `SITE_URL`, `SITE_FALLBACK = "nzciv"`; `CREDIT` "Data: Stats NZ, LINZ, Manaaki Whenua, NOAA, Electricity Authority, DOC, GeoNet"; "AOTEAROA NEW ZEALAND"; "REGION" | a 164; b 26-28,118,164; f 7-8,11,62 |
| `web/js/app/help.js` | "Open that region", "Search towns, cities and regions", `nzciv-source.zip`, upstream credit | b 17-18; f 43 |
| `web/js/render/map.js` | Region fills, outlines and labels; ISO-abbr short labels (3 chars) replace postal codes; `RESOURCE_OVERVIEW_PER_REGION`; Chathams inset frame; resource LOD thresholds re-checked | a 14,17,221,239-240,244,248-249,333,393-395,560,568,575,583,586,592,653-655,663-665; d 170,338,355-356,432-433 |
| `web/js/render/banners.js` | `popFloor()` retuned (§8: Auckland visible at home); region colours; `TIER_AREA` check | a 83-84,130,133,159,165,577,613,650; b 27; d 50,560-561,580-582; e 632 |
| `web/js/render/overlays.js` | highlight `{regions}` | a 32-33; b 24 |
| `web/js/render/snapshot.js` | selection kind region; branding via `SITE_URL` | a 26,68; d 34; f 1 |
| `web/js/render/art/terrain.js` | Projection from `world.projection` (sign-fixed inverse, insets; delete `SHIPPED_PROJ`); disable `onPlateau`/`inGreatBasin`/township rules; `pivotCountry` by region (CAN, OTA) + flat + crop/pasture; "arid" palette for Central Otago/Mackenzie (region + elevation + LCDB 43/16 rule); snow lines lowered; `FIELD_T`/field regions ∝ R; NZ scrub stamps (mānuka, matagouri, tussock); later: volcano cones, geothermal, braided rivers, fiords | a 52,654; d 57,373-375,382,418,426,432,437,451-452,459; e 2-3,27,31,35-38,411-416,421-422,429-430,452,648,674,678,681-685,689,732-733,736,739-740,747,770-771,779,819-820,823-826,829-831,851,856-857,862-864,869-871,878-879,906,981,1011,1015-1016,1019-1020,1251-1252,1257-1258,1286,1349,1419,1426-1427,1432,1440,1650,2002,2017,2060 |
| `web/js/render/art/city.js` | `CITY_CLASSES`, `cityIsDot`, `SPILL_MIN_POP`, `cityTileVisible` retuned (§8); capital art: Beehive + Parliament House instead of dome and obelisk; water towers → church spire or clock tower | a 57,97,1552-1556; d 50-51,54,71-73,81,94-98,478,1486,1490,1602-1603; e 18,26,37,382,390,411,612,662-664,700-701,715,729,817,850,963,1044,1628 |
| `web/js/render/art/improvements.js` | Road class 0 motorway / 1 state highway / ferry dashed; drop the coal barge and inland ports; `TILE_KM ∝ R`; port glyph tiers by tonnes (§8); unit text | c 11,258-260,491,694,727; d 25,29-32,205-208,220,653; e 97,265-266,269,297,325 |
| `web/js/render/art/sites.js` | `FORT_KINDS` → NZDF (army, navy, air force, joint); `WONDER_MOTIFS`/`MOTIF_LABELS` → peak, fiord, geyser, glacier, volcano, lighthouse, kauri, Treaty House, Beehive, Sky Tower, bridge, dam, observatory, stadium, university; **no wharenui/marae motif** (D10) | b 69-70,1271; d 431; e 6,64-70,78-84,90-92,95-97,109,131-134,141,288,321,344,480-482,485-491,528,657,714,765,793-794,889,1136,1227,1247,1256-1258,1264-1265 |
| `web/js/render/art/people.js` | Citizen figure labels "Born in Aotearoa" / "Born overseas" | b 291,295,304 |
| `web/js/render/art/water.js` | Rpx quieting thresholds re-checked at the NZ home Rpx | d 63,190,330,561 |
| `web/js/render/art/lod.js` | Tiers kept; comments; verify the home Rpx falls in "far" | d 18 |
| `web/js/render/art/sprites.js` | none | — |
| `web/js/ui/statePanel.js` → `ui/regionPanel.js` | Rename; "No urban areas in this region's data"; "ranks among the 16 regions" (Chathams: "not ranked"); GDP ≈ marks for Tasman/Nelson | a 10-16,20-22,26,36-39,44,48; b 18,26,32,39,42,46-48 |
| `web/js/ui/cityPanel.js` | `regions` chips, `data-region`, `onRegion`, FUA class label, ≈ Gold | a 10-13,16-19,30,35-38,42; b 19,29-30,33,37 |
| `web/js/ui/infoPanel.js` | "Within 3% of the NZ value"; kind "Region"; rent "per week"; NZ$; home value hidden when null | a 16-17,54-55,73,115; b 26,39,69,92-93,109,115; c 2,47-49 |
| `web/js/ui/tooltip.js` | Region and TA names | a 28; b 29,46 |
| `web/js/ui/topbar.js` | Region refs; national yields copy | a 6-7; b 23 |
| `web/js/ui/yieldReport.js` | Region/FUA tabs and leaderboards; remove `hasDC`/"States & DC"; `METRO_MIN` → `SIZE.urbanMin`; NZ$ | a 56-58,66,72,77,82-83,89-96,146-150,155,164-167,171,191-192,196,199,204,215,223-224,228,232,241,249,252,257,271,278,297,301,364,372,399-400,405,418-419,442,533; b 72,77,115,118-125,174,183,192,198,214,217,220,251,272,300; c 6,47,50,166,235,249,252,436; d 11-12 |
| `web/js/ui/lenses.js` | `nzd` ticks; weekly unit; storage key | c 19,26 (+ f at l.54 per js_inventory §6) |
| `web/js/ui/minimap.js` | `W = 230` fixed width → fit inside a max box (e.g. 170 × 260) for a portrait map; draw the Chathams inset | d 7 |
| `web/js/ui/pedia.js` (Almanac) | Rewrite About/Yields/Regions/Terrain/Lenses/Resources: projection, "#3 of 16 regions", FUAs, TAs spanning regions, Chathams inset, no foreign land, confidentiality, Māori data, attribution; `toLocaleString("en-NZ")` | a 27,30-36,44,48-57,85-88; b 30,49-57,80,87; c 97; d 30 |
| `web/js/ui/icon.js` | none | — |
| `web/js/ext/index.js` | none | — |
| `web/js/ext/advisors/index.js` | Advisor blurbs (Military → **Defence**: "defence sites", not "defense dollars by state"); level ids | a 68,251; b 18-19,23-24; c 23; e 22 |
| `web/js/ext/advisors/core/data.js` | Biggest file: field catalogue for regions/fuas/tas (labels, descriptions naming Stats NZ sources), level ids, `shortTA` ("Waimakariri District" → "Waimakariri"), `taVintage`, defence fields, NZ$ units, the `fitScale` cap (l.268) in Rpx | a 35,39,44,50-53,62-64,80-83,89,93,102-106,137-138,168,176-177,181-184,191-192,195,202-206,209-213,219,225-227,231,234-236,239-244,247-250,256,260-261,274-278,285-286,295,347,354-356,365-366,374,378,386,390,399,411-412,416-417,435,440,449,463; b 63-64,70-72,87-89,96-97,189-194,205,211-213,245-249,357-363,375-376,388,391-397,407,413-414,432,436,442-447,455; c 71-75,80,168,360-361,395; d 268; e 27,358 |
| `web/js/ext/advisors/core/lenses.js` | "Growth by region"/"by urban area"; source text (Stats NZ estimates) | a 31,38-39,44,47,50,66,70,82-84,105; b 47-52,70-71,83,90,102,110 |
| `web/js/ext/advisors/core/fmt.js` | `nzd` formats, k/m/bn, `mw()` | c 2-4,7,31,55,67,77; d 23,30-31,57 |
| `web/js/ext/advisors/core/frame.js` | `frameBox` `maxScale 2.4` → Rpx; "lower 48" comment | d 54 |
| `web/js/ext/advisors/core/link.js` | Padding in R → km floor | d 223 |
| `web/js/ext/advisors/core/scatter.js` | en-NZ; axis copy | b 59,96; c 59 |
| `web/js/ext/advisors/core/table.js` | en-NZ | b 71; c 71 |
| `web/js/ext/advisors/core/util.js` | Formatting false positive check | c 110 |
| `web/js/ext/advisors/core/emblems.js` | Defence emblem (kiwi roundel option); copy | b 37,65; e 36 |
| `web/js/ext/advisors/core/charts.js`, `core/view.js` | none | — |
| `web/js/ext/advisors/views/energy.js` | EMI sources; "mapped sites only, not the region's total capacity"; `data-clear-region`; NZ MW thresholds; frame caps in Rpx | a 28,31-32,39,110,125,152,162-167,194,201,205,209,223-225,242; b 53,119-120,125,151,158,182-186,194,226; c 142; d 147,210 |
| `web/js/ext/advisors/views/economy.js` | Regional GDP "counted where the work is done" → apportionment caveat with ≈; `SIZE` thresholds | a 18-23,30,34,37-39,44-45,58,88,97,117,140,144,182,204,212; b 35,51,72,80,86-87,93,109-111,122,132,139,156,170,190,197,204-207; c 3,28,176; d 12,52 |
| `web/js/ext/advisors/views/people.js` | Growth by region (SPE), FUA growth null note | a 15,21,25,34,42,46-47,51,64,76,89-90,94,98,102,106,121-123,126,132-137,157,162; b 20-21,40-42,65-66,71,76,99,107,115,132,148,152-157; d 10 |
| `web/js/ext/advisors/views/prosperity.js` | Income, weekly rent, NZDep (replace home value/rent burden); `SIZE` | a 16,29-30,38,88,99,103-104,107,110,118-119,127-129,139-140,144-145,149,163,172-173; b 30,89,104,110-112,125,137,140,158-160,163; c 3,19,126; d 10-11 |
| `web/js/ext/advisors/views/knowledge.js` | Qualifications, internet, universities (no HERD/IPEDS) | a 16-18,22-24,39-43,63,67-68,73,84-88,125-128,132,140-141,149,156; b 49,66,74-75,85,121,126,131,134,144-149; d 11 |
| `web/js/ext/advisors/views/land.js` | LCDB 2023, "The regions' make-up", indigenous vs exotic forest, APS farm totals | a 16,86,114-115,134-135,141,144-145,150,157,169; b 49,85,94,113,145,157,161-164; d 150; e 104 |
| `web/js/ext/advisors/views/military.js` → `defence.js` | Rewrite for curated NZDF sites; drop spending/ranges/DMDC/OLDCC/`STATE_NAMES`; `AREA_CAP` 3000 → ~700 km²; caps in Rpx; `data-ta` removed with spending | a 9,41,46-49,57,70,74,83,119,130,159,164,186-190,200-205,210-211,216-218,227-235,244,255-256,267,280,285,288,316,326,329,334-336,344-346,350,364,373-376,380; b 20,25,64-65,72,76,90-91,124-125,130,150-151,174,184,197,213,222-224,227,246,249-251,258,267,278,285,292,301-303,307-308,316,347,387; c 1,4,75,84,150,158,178,183,221,227; d 29,143-145,272,337; e 14-16,19-20,23-25,215,258 |
| `web/js/ext/advisors/views/commerce.js` | Ports (tonnes, seed), airports (passengers), freight (tonnes, tonne-km; hidden if no trade.json); size legends retuned | a 24,83,160,184-185,270,393; b 156,167-169,184,275,298,305,356-359; c 14,33-35,145-146,270,275,305,309,321,332-333,356; d 135,352 |
| `web/js/ext/advisors/views/culture.js` | Heritage NZ, DOC parks and Great Walks, religion (residents' affiliation caveat), GeoNet quakes/volcanoes, ICNZ events (if licensed); remove "$1B+ events" | a 23,31-33,41-43,94,118-119,125,130,133,148,161,164,168-170,182-183,204,216,219-227,230,235,238-239,247,258-261,270-271,281,289,296-298,301-302,309,313,324-326,329; b 16,41-43,120,129,140,149,156,162,168-169,173,176,179,185,189,197-198,217,226,230,241-243,246-249,255,259,262-264,283,289-291,298,311; c 2,43,189,198,248,311; d 112-114,303; e 17 |
| `web/js/ext/advisors/views/explorer.js` | Levels Regions / Urban areas / Districts & cities (TAs); storage key v2; filters | a 12-14,17-19,46,49,186,206,246,325,330-331,355,359,380; b 29-31,240,355-359; c 29,186; d 206 |
| `web/js/ext/cityView/index.js` | Region refs; storage key prefix; framing already R-relative | a 90,133,220-221,403; b 60,73,213; d 175,183,455 |
| `web/js/ext/cityView/model.js` | FUA footprint, TA fields, region colour | a 42-43,53,61-63,68,76,113,117-118,129,156-157,180-182,187; b 88; c 234 |
| `web/js/ext/cityView/screen.js` | Header (FUA class, regions), Economy tab (NZ$, ≈ Gold, weekly rent), `data-region`, `onRegion`, TA rows | a 36,53,56-57,70,99,113,116,129,140-141,152,156-157,163-165,169,184,206,219-223,227,247-249,260,302-304,318,328-330,374,431-433; b 42,61,70,74,85,103,119,154,158,162,200,206,218,226-229,237,260,271,277,434; c 5,134-136,227,291 |
| `web/js/ext/cityView/citizens.js` | ANZSCO rows, NZ-born/overseas copy, "(NZ: 1 in N)" | a 105,132,142,148,155,175,178,183,203,210,254; b 57-59,71,130,155,174,178-180,193,196-198,203 |
| `web/js/ext/cityView/districts.js` | ANZSIC names, Business Demography caveat (rounded EC), `ta_note` | a 106,110,116,119,127-128,160-164,186-188,198,202-204; b 96,113,122,130,148,162-164,184-186,192,204 |
| `web/js/ext/cityView/charts.js` | Copy | b 11,60,67 |
| `web/js/ext/cityView/figures.js` | Number formats | c 72,152-154,159,162 |
| `web/js/ext/cityView/fmt.js` | `nzd` | c 19-20 |
| `web/js/ext/cityView/mapLayer.js` | Verify Rpx thresholds frame an FUA of many small hexes; copy | b 11; d 174,226-229,234,254-255,279,282,289-290 |
| `web/js/ext/cityView/bannerFocus.js` | Region refs | a 47-48 |
| `web/js/ext/layers/index.js` | Toggle titles: "State highways (NZTA/Natural Earth)", "KiwiRail network", "Ports (World Port Index) and airports", "NZDF bases", "Freight between regions (NFDS)"; layer id `military` → `defence` | b 14-19; e 17 |
| `web/js/ext/layers/layers.js` | `minRpx` per layer and the banner pop floor (l.170) via `SIZE` | d 63,72,88,103,117,131,155,161,170,178 |
| `web/js/ext/layers/model.js` | `WONDER_MOTIF_BY_ID` for `doc-`/`gw-`/`uni-`/`hnz-` ids; `BANNER_POP` via `SIZE`; fort and port vocabulary | a 16,165; b 27-38; d 162,257; e 9,22,25-38,43 |
| `web/js/ext/layers/tips.js` | `PORT_TYPE` coastal only; tonnes; NZ$ million; NZ agencies | a 28; b 22,33,37,48,57,61,67-69,76,84-86; c 12,15-18,29,79,102; e 5,22,53 |
| `web/dev/art.html` | Title "Art gallery — Aotearoa New Zealand atlas (dev)"; check the light theme | b 6,12 |
| `web/dev/gallery.js` | Specimen sheet with NZ motifs and synthetic grids at NZ R; capital id 1004 | a 92,98,101-102,295,316,414-416,447,453,488,515; b 30,101,230,261,416,440,481,488,493,507,510,520,566,586,639-640; c 492-494,588,628; d 173,237-239,301,424,432,436,440,552-554; e 220,479-480,493,507-512,515,520-523,540,571-575,579-581,586,639 |
| `web/dev/trailer.html` | Title and branding | b 6,12; f 55-56 |
| `web/dev/trailer/storyboard.js` | New storyboard: Southern Alps flyover, Auckland, Wellington City View, Auckland ↔ Tauranga freight (or Cook Strait), end card URL | a 40,87,120,130,265; b 6,31,40,120,136,153,214,218-219,261,277,287,290,362; c 24-28,31,283; d 29-30; e 119,220,360; f 1,8,72 |
| `web/dev/trailer/score.js` | Storyboard references | f 2-3,13,34-36,40 |
| `web/dev/trailer/stage.js` | Region refs | a 33,62,130-131,134,139; b 33 |
| `web/dev/trailer/main.js` | Branding, en-NZ | b 383; c 267-269; f 13 |
| `web/dev/trailer/overlays.js` | Copy | b 7 |
| `web/dev/trailer/mp4.js`, `mp4.test.js` | none | — |

### 7.3 New browser pieces

- `web/js/sizes.js`: one `SIZE` table holding every population and threshold constant from §8.
- `web/js/geo.js` (or a section of `world.js`): the projection/inset maths shared by terrain art, the minimap and the
  inset frame.
- A Māori data caveat component, used by the `te_reo` and `largest_religion` lenses, citizens nativity, and the Almanac.

---

## 8. Thresholds to re-tune

R is the hex radius (expected 5 km). "Choose" means pick from the built data at the named milestone and record the
reason in the code comment and in DATA_CONTRACTS.

### 8.1 Pipeline

| Where | Old value | Why it was that | Proposed NZ value / how to choose |
|---|---|---|---|
| world.py l.19 `HEX_RADIUS_KM` | 25 | ~5,000 US land hexes | Gate D2; expected 5 |
| world.py l.20 `MARGIN_KM` | 200 | US coast/shelf | 100 |
| world.py l.49-54 relief std Flat/Hills | 85 / 260 m | ~20 ETOPO1 samples per 1,624 km² hex | Recompute on stride-4 ETOPO 2022: pick std cut-offs so Hills ≈ the hill-country share (Northland, East Coast, Taranaki ring plain stays Flat). Start with 60 / 200 m and inspect a histogram |
| world.py Mountains/Peaks mean | 2,300 / 2,700 m | Rockies | Mountains mean ≥ 900 m or std ≥ 200; Peaks mean ≥ 1,800 m (Southern Alps main divide, Ruapehu). Check that Peaks cover only Aoraki/Tasman, Ruapehu and the Kaikōura main peaks |
| world.py l.106-113 valley floor | lower 60% within 60 m, under 400 m, ≥ 6 samples | US | Keep; verify the Canterbury Plains and Waikato basin come out Flat |
| world.py l.60 `URBAN_MIN_PCT` | 30 | 1,624 km² hexes | Choose so Auckland's isthmus, Hamilton, Wellington and Christchurch read urban and towns under 10k don't: start at 35 at R 5 |
| world.py l.93 land-cover step | 2 km | ~400 pts/hex | 0.5 km |
| world.py l.278-281 ShapeIndex | 100/60/200/100 km | US polygons | 20 km |
| world.py l.480-493 rivers | rank ≤ 8, ≥ 1 km, simplify 4 km | NE 1:50m | all ranks (NE 10m NZ), ≥ 0.5 km, simplify 1 km |
| cities.py l.96 `nearest_land` | 8 rings | 350 km at R 25 | `ceil(40 / (√3 R))` (5 at R 5) |
| cities.py l.113 `free_cell` | 2 rings | | 2 (17 km at R 5); declutter in JS |
| cities.py l.126 footprint | 4 of 7 | | keep |
| growth.py `MAX_GROWTH` / baseline | 0.25 / 2021 | | 0.25 / 2023 |
| states.py l.29 label size | 14–110 km | US states | `max(2.5R, 6)` – 60 km (Nelson needs ≈ 6 km, Canterbury ≈ 60 km) |
| resources.py l.34 `PLANT_MIN` | hydro 250, coal 1000, gas 1500, pumped 1000 MW | US fleet | hydro 30, gas 100, coal/gas any (Huntly), diesel 50 MW. Target ≈ 40 hydro, 6 gas |
| resources.py l.35 `CLUSTER_MIN` | wind 500, solar 500, battery 400, geothermal 100 MW per hex | US clusters | **per site**: wind 20, solar 20, battery 20, geothermal 20 MW |
| resources.py l.36 coal | 2,000,000 short tons | US | 100,000 tonnes (≈ 6–8 mines) |
| resources.py l.37-39 metal mines | 100 employees | MSHA | all gold mining permits with reported production (Macraes, Waihi) + ironsand |
| resources.py l.40-41 | `OFFSHORE_RINGS 3`, `LATTICE 2` | | `ceil(15 km / (√3 R))`; petroleum by field (no lattice) |
| agri placement | — | new | 10–40 icons per type (§4) |
| infrastructure.py l.35 `SAMPLE_KM` | 4 | < hex width at R 25 | 0.4 R |
| infrastructure.py l.36-39 NE scalerank | 6/7/5 | US density | all NZ features (or SH layer) |
| infrastructure.py l.40 `SITE_RINGS` | 2 | | `ceil(10 / (√3 R))` |
| trade.py l.38-39 | `TOP_N 40`, `MIN_KM 250` | US distances | 15 / 80 km |
| districts.py l.39-50 | MIN_JOBS 1,000; SPECIALTY_JOBS 5,000; MIN_SHARE 1%; SPECIALTY_SHARE 0.5%; BADGE_LQ 6; BADGE_SHARE 3% | US metros 10–50× bigger | MIN_JOBS 150, SPECIALTY_JOBS 600; shares unchanged; then check that Auckland gets ≤ 5 districts and Gisborne ≥ 1 |
| districts.py l.326 river sampling | 4 km | | 0.8 R |
| defence.py l.55-57 | MAJOR 100, BASE 10, PARCEL 1 km² | US bases | 5 / 1 / 0.1 km² |
| defence.py l.127-128 ranges | 30 ranges ≥ 400 km² | US | Waiouru training area only |
| wonders.py l.26 counts | 15/5/20/2 | US | 13 parks / 5 Great Walks / 8 universities / ≤ 12 heritage |
| wonders.py l.126 jitter | 1,2,4,8 km | | × R/25 relative |
| wonders check | 30–60 | | 20–45 |
| nps.py `RINGS_MIN_KM2` | 100 | 1,600 km² hex | 5 km² (DOC park polygons kept when ≥ ~0.1 hex) |
| mirta.py `SIMPLIFY_DEG` | 0.004 | | 0.001 |
| check.py budgets | world/lenses 300/600 kB | US cell count | set at gate D2 (expect ~2.7× per-cell arrays) |
| check.py `CONSERVATION_TOLERANCE` | 0.005 | | keep (against the census CURP total) |
| check.py `LENS_NULL_WARN` | 0.05 | | keep; lens-specific exceptions documented (e.g. `wellbeing` is regional) |

### 8.2 Browser

| Where | Old | Why | Proposed |
|---|---|---|---|
| camera.js:19-20 | `maxScale 6` px/km | Rpx 150 at R 25 | `150 / R` |
| main.js:443, 489 | 0.8, 2.2 px/km | R 25 | `20 / R`, `55 / R` |
| main.js:293 `HOME_M` | 190 km | 200 km margin | `0.95 × world.margin` |
| main.js:312 `PORTRAIT_ZOOM` | 1.3 | landscape US | Re-derive: NZ is portrait, so fit height on landscape screens and width on phones; choose from shots 01/50 |
| advisors frame.js:54 | 2.4 px/km | R 25 | `60 / R` |
| military/culture/commerce/energy/data.js `maxScale 2.6/3`, `fitScale × 3/3.2` | px/km | R 25 | `65 / R`, `75 / R`; keep the fit multipliers |
| banners.js:561 `popFloor(Rpx)` | 2 M / 700 k / 250 k / 150 k / 100 k / 40 k | US metros | 300 k / 100 k / 40 k / 15 k / 5 k / 0. At the home view Auckland (1.8 M), Christchurch (≈ 0.43 M), Wellington (≈ 0.44 M), Hamilton (≈ 0.25 M) and Tauranga must show; tune so 4–6 banners show at home |
| city.js:94-99 `CITY_CLASSES` | town 150 k / city 400 k / metropolis 1.5 M / megalopolis 5 M | US | town 10 k / city 50 k / metropolis 300 k / megalopolis 1.5 M (Auckland only) |
| city.js:50-51 `cityIsDot` | Rpx < 9; < 18 under 250 k; < 26 under 100 k | | Rpx < 9; < 18 under 50 k; < 26 under 15 k |
| city.js:54-73 `SPILL_MIN_POP` | 1.5 M; 5 M for two hexes | big hexes | FUA footprints already span many small hexes: disable spill, or 1 M for one ring |
| city.js:81 `cityTileVisible` | 1 M / 250 k | | 300 k / 50 k |
| layers.js:170 banner floor | Rpx < 40 ? 1e5 : < 70 ? 4e4 : 0 | | 1.5e4 / 5e3 / 0 |
| layers/model.js:162 `BANNER_POP` | 2.5e5 | | 5e4 |
| yieldReport.js:11-12, economy, people, prosperity, knowledge, land:150, explorer:206 | METRO_MIN 250 k / BIG 500 k | US | `SIZE.urbanMin = 40,000` (set at M3, DECISIONS D8a: exactly the 17 metropolitan and large regional FUAs; 30,000 would add Timaru, Blenheim, Masterton and Taupō), `SIZE.bigUrbanMin = 100,000` (metropolitan = 6) |
| improvements.js:25 `TILE_KM` | 300 | 12 R | `12 × R` |
| improvements.js:261 port tiers | 1e8 / 2.5e7 short tons | USACE | 1.5e7 / 5e6 tonnes (Tauranga ≈ 2.5e7 total cargo is top tier) |
| commerce.js:335-336 legends | 10e6 / 100e6 t; 1e6 / 20e6 boardings | US | 1e6 / 1e7 t; 1e5 / 1e7 passengers |
| military.js:29 `AREA_CAP` | 3,000 km² | US ranges | 700 km² |
| terrain.js:28, 437, 457-460 | `FIELD_T 256` km, 280 km regions | 6 hexes | `10 R`, `11 R` |
| terrain.js:414, 678 | snow 2,400 / 3,000 m; mesa 1,400–2,400 | US climate | snow on `elev_max` ≥ 1,700 m (≥ 1,400 m south of 44°S); mesas off |
| water.js:189-190 | Rpx < 6 / < 10 | grid density | re-check at the NZ home Rpx |
| lod.js | 10 / 22 / 44 Rpx | | keep; verify the home Rpx is in "far" on both viewports |
| minimap.js:7 | W 230 | landscape | max box ≈ 170 × 260 |
| map.js:355-357 | `RESOURCE_MIN_RPX 11`, overview 2.5, 2 per state | | keep; 2 per region |

---

## 9. Tests to port

Run with `uv run --frozen python -m unittest discover -s tests`. Order: port the fixture first, because four test files
import it.

| File | Action | Milestone |
|---|---|---|
| `test_check.py` | **Port first.** The synthetic 3×2 world becomes regions `01 NTL Northland` and `02 AUK Auckland` + a Chathams entry (`99 CIT`, unranked), TAs `001`/`002`, FUAs `1001`/`2001` (capital `1004` added), NZD, `growth_years [2023, 2026]`, no foreign cell (assert none), and `projection` present. It drives every regex in check.py. | M1 |
| `test_builder_checks.py` | Follows the new fixture | M1 |
| `test_hexgrid.py` | l.14 production grid → the gate-D2 grid. Fixture unchanged (grid maths only) | M2 |
| `tests/make_hex_fixture.py`, `fixtures/hex_cases.json` | Keep. Optional: regenerate at R 5 (harmless). Add a **JS parity test** (`node --test` is not available without npm, so use a small `web/dev/hex.test.html` run by the Playwright tool) that reads `hex_cases.json` through `web/js/hex.js` | M2 |
| **New** `test_geo.py` | Albers NZ round trips (Cape Reinga, Bluff, East Cape, Chathams at 183.5 and −176.5); antimeridian wrap; `MapProjection.to_dict()` round trip incl. inset; NZTM forward/inverse vs control points; polygon area of a known DOC park within 1% | M1 |
| **New** `test_env.py` | `.env` parsing (quotes, comments, export prefix), env overrides `.env`, keys never echoed in errors | M1 |
| **New** `test_nz_sources.py` | Offline `process()` on saved samples from `out/research/samples/` (copied into `tests/fixtures/nz/`, small slices only): sentinel → null (-999, -997, C, .., S, NULL, Suppress), FRR3 sums flagged ≈, macron-preserving names, longitudes wrapped, ArcGIS paging loop stops on `exceededTransferLimit` | M2–M4 |
| `test_gdp_fill.py` | BEA identity tests dropped. Replace with `apportion_gdp` tests: exact-sum largest remainder, Tasman+Nelson split, CONFIDENTIAL → null + `gdp_undisclosed`. Valley-floor tests kept with re-tuned thresholds | M3 |
| `test_growth.py` | Port to SPE xlsx rows (two releases stitched, base check, cap); keep the offline-cache pattern; FUA growth null without a key | M3 |
| `test_city_view.py` | Mostly generic: ids → FUA codes, region abbrs, TA fields | M3 |
| `test_county_lenses.py` → `test_ta_lenses.py` | Replace: religion share and largest religion; NZDep decile ordinal handling; quakes count rule; NZHS regional wellbeing optional; contract test (skips if not built) | M4 |
| `test_citizens.py` | Port to census VAR fields: ANZSCO rows, NZ/overseas-born, largest remainder unchanged | M5 |
| `test_districts.py` | Port to ANZSIC06 catalogue and Business Demography EC; LQ and strength maths reused; council seats list | M5 |
| `test_infrastructure.py` | Keep the hex line walk/straighten tests; port road classes (motorway/SH, "SH1" names) and add a Cook Strait ferry link test | M5 |
| `test_trade.py` | Keep the road-preferring path test; zones become regions; ferry edge; skip when there's no seed | M5 |
| `test_military.py` → `test_defence.py` | Drop the MIRTA/DMDC/OLDCC tests; keep area/simplify helper tests using the NZ projection; curated sites load | M5 |
| `test_wonders.py` | Replace: national parks all included, Great Walks top-5 by bednights, universities all 8, heritage curated list excludes wāhi tapu, id formats | M5 |
| `test_fetch.py`, `test_store.py`, `test_builders.py` | Keep; update builder names (`regions`, `tas`, `defence`) in `RealRegistryTest` | M1/M3 |
| Browser parity | Re-run `baseline_shots.py` per milestone into `out/nz/<M>/`, comparing the NZ equivalents of all 51 shots; **0 console messages** is a hard gate | M2–M6 |

---

## 10. Risks and open questions

### 10.1 Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Payload size at R = 5 (28k cells, ×2.7) | Slow first paint, mobile memory | Gate D2 measures it. Gzip-friendly ints. Optionally drop `elev_max` for water. Fall back to R 5.5/6 |
| Albers inverse bug in two places (Python and terrain.js) | Art and raster lookups land in the wrong place | Tests in M1; a parity test of JS `geoTable` vs Python on 20 points (page test) |
| LCDB access: Eagle mirror terms grey; 80 MB paged download | Licence or availability | Record it in the manifest. `LRIS_API_KEY` route. ESA WorldCover fallback (no pasture split; the caveat must say so) |
| Undocumented place-summaries bulk endpoint (`export-zip/5001/`) | Could vanish | Cache it; record `last_updated_at_source`; fallback to the SA2 ArcGIS services + ADE key |
| Wayback dependence (NZDep, NZHS) | Snapshot removal | Pin timestamps; place-summaries NZDep decile counts as a keyless fallback; NZHS lens optional |
| Bot walls (MBIE, MoT, MPI, TEC, Education Counts, NEMA, NZDF) | Missing petroleum production, port tonnage, freight, forestry, enrolments, emergencies, personnel | Manual seeds listed in NEEDS.md; every dependent output is optional and null-safe; the Almanac says "downloaded manually" |
| FRR3 rounding and small-area suppression | Noisy small FUAs and SA2 lenses; sums ≠ totals | Use published values where they exist; mark sums ≈; lens unit gate D6 |
| GDP apportionment (D7) is a model, not an official figure | Users may read it as official | ≈ on every display; `gdp_basis` text; the sum check proves consistency with the official regional total; the region panel shows the official number |
| FUA growth needs a key | `growth` null for every city in a keyless build | Explicit `growth_note`; the region and nation growth stay keyless |
| TAs spanning regions | Region panels, tables and checks that assume nesting | `regions` list per TA; the check is relaxed; copy explains it |
| Southern hemisphere/antimeridian edge cases in every source | Garbage coordinates | Central wrap in `Albers`; source tests on Chathams samples |
| Māori data handling | Harm, mistrust | D10 rules, caveat component, review of every te reo / Māori-religion / descent use before M6 exit; no iwi, marae, rohe or wāhi tapu data ingested at all (enforced by a grep check on source ids and Wikidata classes) |
| Art credibility (mesas, Capitol dome, water towers) | Looks like the US | Disable US rules in M2; NZ art in M6 |
| Mobile portrait vs desktop landscape | Home view awkward on desktop | `PORTRAIT_ZOOM` re-derivation, minimap box |
| Chathams inset logic leaks (routes, distances, labels) | Wrong maths across the frame | Inset checks; no links across the frame |

### 10.2 Open questions (to decide or put in NEEDS.md)

1. **Host URL** for canonical/OG/`SITE_URL`, and the name in the brand (Aotearoa New Zealand / Aotearoa / nzciv).
2. **NZTA SH_Network licence**: confirm CC BY 4.0 with NZTA, or use Natural Earth roads.
3. **ICNZ disaster costs**: is attributed use of facts acceptable, or drop the series?
4. **Hand-transcribed copyright tables** (LIC dairy, NZ Winegrowers): include them as facts with attribution, or use APS
   only?
5. **Wayback copies of Incapsula-blocked files** (MBIE electricity.xlsx 20250825, Education Counts 20230325, MPI
   dmsdocument 55996 20260827). The research tool refused these downloads. This is the user's decision; until then they
   are manual seeds.
6. **Ethnicity lenses** (Māori, Pacific, Asian shares): include them with the sovereignty caveat, or leave them out of
   v1 (current plan: leave them out; te reo speakers only).
7. **Te reo names**: show region/place te reo names (e.g. Te Taitokerau, Rēkohu) from an authoritative source (gazetteer
   `maori_name`, council names) as secondary labels? Which source counts as authoritative?
8. **Chathams GDP and estimates**: Stats NZ regional GDP has no Chathams series. Is it inside Canterbury's figure? Until
   that is confirmed, the Chathams' GDP is null.
9. **FUA medians**: is the principal-UR published median acceptable as the city median (labelled), or null everywhere?
   *Settled (DECISIONS D5.9, D8a): the principal urban area's published median, labelled, where it holds ≥ 60% of the
   FUA's people; null otherwise.*
10. **Lens spreading unit** (gate D6) and **hex radius** (gate D2): decided by measurement, but sign-off is welcome.
11. **Region "abbr"**: the ISO 3166-2:NZ suffixes (AUK, BOP, CAN, CIT, GIS, HKB, MBH, MWT, NSN, NTL, OTA, STL, TAS,
    TKI, WGN, WKO, WTC). Confirm the current ISO list before freezing.
12. **Council seats** list (§5.10): verify each before shipping.
13. **Trentham Camp** position: pin from which source?
14. **Islands lost to the majority rule** (Kāpiti, Three Kings): accept, or add a small-island override (land if any
    sample hits an island > 10 km²)?

---

## 11. Keys needed

**None for the primary build.** Every primary source in §3–§4 was fetched without a key. Optional keys unlock better or
cleaner routes:

| Env var | Service | Unlocks | Without it |
|---|---|---|---|
| `STATSNZ_ADE_KEY` | Aotearoa Data Explorer SDMX API (`Ocp-Apim-Subscription-Key` header; free at https://portal.apis.stats.govt.nz) | FUA ERP series (POPES_SUB_010) → city `growth`/`pop_series`; SA2 ERP series; keyed census fallback | city growth null; keyless place summaries |
| `LRIS_API_KEY` | Manaaki Whenua LRIS (layers 123148, 123145) | Official LCDB v6.0 download (clean licence) | Eagle mirror (grey terms) |
| `STATSNZ_DATAFINDER_KEY` | Stats NZ datafinder (Koordinates) | Clipped boundaries, Geographic Areas Table | ArcGIS Online services (keyless) |
| `LINZ_LDS_KEY` | LINZ Data Service | Topo50 extras (vineyard polygons, road centrelines) | not needed |
| `MFE_API_KEY` | MfE data service | Livestock tables (cross-check) | not needed |

The research notes used other names for some of these; the names above are canonical:

| Name in the research notes | Canonical name |
|---|---|
| `STATSNZ_API_KEY` | `STATSNZ_ADE_KEY` |
| `LINZ_API_KEY` | `LINZ_LDS_KEY` |

Mechanics:

1. `pipeline/core/env.py` is a stdlib loader. It reads `os.environ` first, then a repo-root `.env` (`KEY=value`,
   `#` comments, optional `export `, optional quotes). It never prints values.
2. Add `.env` to `.gitignore`. Today it is **not** listed: `.claude/`, `out/`, `data/raw/` and others are.
3. Sources ask `env.get("STATSNZ_ADE_KEY")`. When it is absent they take the keyless route and record
   `route: "keyless"` in the manifest. Keys go in headers, never in query strings, so cached URLs and manifests stay
   clean. `fetch.py` must redact any header value from logs.
4. `NEEDS.md` (tracked, created in M1) lists:
   - each optional key: what it unlocks and where to register;
   - each manual seed: file name, original URL, why it is manual, which output it feeds, current status;
   - the open questions from §10.2 that need the user.
5. `pipeline list` shows each source's route (keyless / keyed / seed / missing).
