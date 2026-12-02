# nzciv: Aotearoa New Zealand as a strategy-game map, built from real data

nzciv is a port of [usaciv](https://karpathy.ai/usaciv) by Andrej Karpathy (MIT). The engine, the art, the UI and the
honesty rules are his. The port swaps the geography, the data sources and the assumptions for New Zealand ones.

**Live: [12oman.github.io/nzciv](https://12oman.github.io/nzciv/)** · Source code:
[nzciv-source.zip](https://12oman.github.io/nzciv/nzciv-source.zip) (also linked from the in-app help, `?`)

![The North Island and the top of the South Island drawn as a 4X strategy map: painted hex terrain, rivers, region names and city banners from Auckland to Wellington](docs/images/hero.jpg)

nzciv is a visualiser, not a game. It draws the **real** New Zealand like a turn-based strategy map. Hex terrain comes
from elevation and land-cover data. Cities have yield banners built from GDP and job counts. Resources are real power
stations, mines, oil and gas fields and farms. State highways, railways, ports, airports, defence camps and wonders
sit on the tiles. You get lenses, a City View with citizens and districts, and a council of Advisors for slicing the
data. Every number traces back to a public source in the in-app **Almanac**.

It is a static site: plain ES modules and Canvas 2D, with no framework, no npm and no build step. The data is built
by a small Python pipeline that uses only the standard library. Its inputs are public downloads, and none needs an
API key.

<table>
  <tr>
    <td><img src="docs/images/auckland.jpg" alt="Auckland and the Waikato up close: the city's hexes on the isthmus between two harbours, state highways and railways heading south, and the Hauraki Gulf islands"></td>
    <td><img src="docs/images/southern-alps.jpg" alt="The Southern Alps: snowy peaks along the main divide between the West Coast and Canterbury, the long southern lakes, and the Canterbury Plains out to Christchurch"></td>
  </tr>
  <tr>
    <td><img src="docs/images/central-plateau.jpg" alt="The Central Plateau: Lake Taupō, the snow-capped cone of Ruapehu in Tongariro National Park, pine forest and pasture around them, and the cities from Rotorua to Napier and Hastings"></td>
    <td><img src="docs/images/lens-income.jpg" alt="The income lens: every area coloured by its published median household income"></td>
  </tr>
</table>

## What's in it

- **The map.** Painted hex terrain: native bush, pine plantations, pasture, tussock, wetlands, snowy ranges, glaciers
  and the volcanic cones. Coasts and lakes are smoothed, the fiords and Marlborough Sounds are channels, and the
  rivers carry their official names with macrons. Region colours follow the 16 regional council areas. The Chatham
  Islands / Rēkohu are drawn in an inset. Cities grow from towns into skylines across several hexes. All art is drawn
  in code.
- **Yields.** The top bar and the city banners show Food, Production, Gold, Science and Culture. Gold is GDP from
  Stats NZ regional GDP, shared out to cities by employee counts and marked ≈. The others are 2023 Census job counts
  by industry. Click a yield for a report with leaderboards.
- **Tile improvements.** State highways, KiwiRail lines, the Cook Strait ferry, 22 ports and 30 airports with
  scheduled flights. Turn them on and off from the **Map** menu.
- **Defence.** The New Zealand Defence Force's main camps and bases (Army, Navy, Air Force) are drawn as forts, one
  glyph per service. The Defence advisor has personnel by service. They are there because they are part of the
  country. There are no conquest mechanics: regions are administrative colours, not civilisations, and nothing on the
  map can be claimed or taken.
- **Wonders.** 38 wonders, each chosen by a published rule: the 13 national parks, the five busiest Great Walks (by
  bednights), the eight universities (by enrolments), and twelve Heritage New Zealand Category 1 historic places.
- **Trade routes.** The 15 largest freight flows between regions (the National Freight Demand Study 2017/18) are drawn
  as caravan routes along the roads, rail and ferry.
- **Resources.** About 80 power stations (hydro, geothermal, wind, solar, batteries, gas, Huntly, diesel), coal and
  gold mines, ironsand, the Taranaki oil and gas fields, and farms: dairy, sheep, beef, deer, kiwifruit, vineyards and
  plantation forest.
- **Lenses.** Colour every area by population, age, born overseas, Māori descent, te reo Māori, income, rent,
  deprivation, homeownership, degrees, internet, cars, commuting, distress, religion, earthquakes, forest, farmland,
  native forest, dairy cattle, sheep and more: 23 in all. The legend is a histogram you can brush, and it states the
  caveats.
- **City View.** Click a city (one of Stats NZ's 55 functional urban areas):
  - Its **citizens** appear as rows of little figures by occupation, age, commute, education and birthplace, so
    Wellington's row looks different from Ashburton's.
  - Its **districts** come from real industry specialisation (Business Demography location quotients): Campus,
    Commercial hub, Industrial zone, Harbour, Theatre square, Aerodrome, Defence base and others. It gets a
    city-type badge such as "Port town", "Dairy town" or "Wine country".
  - It also shows GDP by industry, the workforce, resource sites, peer cities and the city's hexes on the map.
- **Advisors.** Docked dashboards for Energy & Resources, Economy, People, Prosperity & Housing, Knowledge, Land,
  Defence, Commerce and Culture, each linked both ways with the map. The **Explorer** turns any column of the
  regions, the 55 urban areas or the 67 territorial authorities into a table and a scatter plot, and highlights your
  selection on the map.
- **Disasters.** GeoNet earthquakes and volcanic alert levels, declared states of emergency (NEMA) and the insured cost
  of natural disasters (ICNZ).
- **Sharing and navigation.**
  - Every view has a link (the URL hash holds it), and share images are rendered off-screen.
  - Search with `/`. It ignores macrons and case, so "taupo" finds Taupō. Press `?` for keyboard help.
  - Works on phones.
- **Art gallery** at `web/dev/art.html` (local only: served by `pipeline serve`, left out of the deploy package):
  every terrain, city, water, icon, banner and map-layer specimen at four zoom levels, for working on the art.
- **Trailer maker** at `web/dev/trailer.html` (local only, like the gallery): renders a 34-second 1080p MP4 trailer of the map frame by frame, entirely
  in the browser (WebCodecs H.264 and AAC, and a small hand-written MP4 writer, with no tools to install). Its
  soundtrack is synthesised in code with the Web Audio API and timed to the cuts (`web/dev/trailer/score.js`). The
  shots, captions, title and URL are in `web/dev/trailer/storyboard.js`.

## Quick start

You need [uv](https://docs.astral.sh/uv/), which fetches a suitable Python for you (3.11+). Nothing else needs
installing.

```bash
uv run --frozen python -m pipeline serve        # http://127.0.0.1:8765
```

The built data (`web/data/`, about 2.6 MB) is included, so that is all it takes to run it. `web/` is a self-contained
static site that you can upload to any static host (GitHub Pages, Netlify, S3…).

To make a deploy package:

```bash
uv run --frozen python -m pipeline package      # → nzciv.zip: one file to upload
```

`nzciv.zip` unzips to a `nzciv/` folder: `web/` without the dev pages, plus `nzciv-source.zip`, which the in-app help
links to. The source zip is this whole project minus downloads, caches, build output and local settings. The same folder,
unzipped, is in `dist/nzciv/`. If you publish your own copy, change the address `12oman.github.io/nzciv` in
`web/index.html` (the social-card tags), in `SITE_URL` in `web/js/app/share.js` (printed on share images) and in
`web/dev/trailer/storyboard.js`.

To rebuild the data from the original publishers:

```bash
uv run --frozen python -m pipeline all          # download (cached) → process → build web/data/*.json → check
```

The first full run downloads about 470 MB into `data/raw/` (not included in the source zip). Later runs reuse the
cache.

## How it works

```
pipeline/
  core/       shared plumbing: cached downloads with a provenance manifest (fetch.py), the Source base class,
              projection (geo.py, NZ Albers with the Chathams inset), hex grid (hexgrid.py), atomic JSON IO
              (store.py), optional keys (env.py)
  sources/    one module per data source: fetch() raw files, process() → data/interim/<id>.json
  build/      builders that put the sources onto the hex map → web/data/*.json
  seeds/      small hand-transcribed tables, each with its source URL, date and transcriber
  check.py    validates web/data against docs/DATA_CONTRACTS.md and prints a data-quality report
tests/        unittest suite (standard library only)
web/
  js/         main.js (app shell), camera, hex grid (mirrors pipeline/core/hexgrid.py),
              render/ (map layers, banners, off-screen snapshots) and render/art/ (all the tile art),
              ui/ (panels, lenses, Almanac, minimap), app/ (app API, search, sharing, URL state),
              ext/ (extensions: City View, Advisors, map layers)
  data/       the generated JSON the browser loads
  dev/        the art gallery and the trailer maker
docs/         DATA_CONTRACTS.md: the shape of every web/data file, shared by pipeline and browser
```

The flow is always **source → interim → builder → web/data**:

- **Sources** know nothing about hexes or the UI. Each one turns a publisher's files into tidy JSON. Any `Source`
  subclass with a `SourceInfo` is discovered automatically.
- **Builders** put that data onto the shared 5 km hex grid (an Albers equal-area projection centred on New Zealand,
  with the Chatham Islands moved into an inset). They declare `REQUIRES` and `PRODUCES`, run in dependency order and
  are skipped when they are up to date. A builder may define `check(web_dir)` to add its own lines to the
  data-quality report.
- **`catalog`** writes `sources.json` from the source registry and the download manifests (URL, sha256, size and date
  of every file, and the publisher's own URL when a file came from an Internet Archive copy). That is the Almanac's
  bibliography, so provenance stays accurate automatically.
- **`check`** is the gate: every line is PASS, NOTE, WARN or FAIL, and any FAIL exits 1.

The browser side has a small app API (`web/js/app/api.js`, documented in `docs/DATA_CONTRACTS.md`). The City View,
the Advisors and the map layers are all **extensions** built on it, and so can anything you add:
- `registerStaticLayer` draws into the cached map.
- `registerOverlay` draws per frame.
- `registerMode` and `ui.dock` give you a docked screen.
- `addMapToggle` adds a switch to the Map menu.
- `loadData` lazy-loads a data file.
- `setHighlight` links a view to the map.

### Commands

```bash
uv run --frozen python -m pipeline list                        # sources and builders (in build order)
uv run --frozen python -m pipeline fetch [source …]            # download raw files (cached; --force re-downloads)
uv run --frozen python -m pipeline process [source …]          # raw → data/interim/<source>.json
uv run --frozen python -m pipeline build [builder …]           # interim → web/data; up-to-date builders are skipped
uv run --frozen python -m pipeline build cities --deps         # …also run the builders `cities` depends on
uv run --frozen python -m pipeline build --force               # rebuild everything
uv run --frozen python -m pipeline check                       # validate web/data + data-quality report (exit 1 on FAIL)
uv run --frozen python -m pipeline all [--offline]             # fetch + process + build + check
uv run --frozen python -m pipeline serve [--port 8765]         # serve web/
uv run --frozen python -m pipeline package                     # nzciv.zip: the site to upload, with the source inside
uv run --frozen python -m unittest discover -s tests           # tests
```

`--offline` never touches the network: it uses the newest complete cached release of each source.

`--frozen` stops uv from rewriting `uv.lock`; keep it on every command.

An `--offline` rebuild from the same cache reproduces `web/data` byte for byte. An online rebuild does not, and is not
meant to: `sources.json` records each file's retrieval time, size and checksum, and publishers re-serve files whose
bytes change while their content does not (page timestamps, row order). When a publisher refuses scripts that day and
the pinned Internet Archive copy is used instead, the file's `sources.json` entry carries `original_url` and `snapshot`.

### Adding a data source

1. Create `pipeline/sources/<name>.py` with a `Source` subclass. Give it a `SourceInfo` (title, publisher,
   licence, description, what it's used for), a `fetch()` that calls `self.download(url, filename)`, and a
   `process()` that returns a dict.
2. Use it from a builder: extend an existing one or add a module to `pipeline/build/` with `REQUIRES`, `PRODUCES`
   and `build()`. A new lens is just another entry in `lenses.json`. Document any new file shape in
   `docs/DATA_CONTRACTS.md` first.
3. Run `uv run --frozen python -m pipeline fetch <name> && uv run --frozen python -m pipeline process <name> && uv run --frozen python -m pipeline build --deps <builder> && uv run --frozen python -m pipeline check`.

## Data sources

All are public: 37 sources in all, and none needs an API key. The Almanac (open it from the top bar) lists the exact
files, URLs, checksums and caveats. This table is generated from `web/data/sources.json`. Licences are shortened
here; the full terms are in that file and in the Almanac.

<!-- sources table: generated from web/data/sources.json -->
| Source | Publisher | Licence | Used for |
|---|---|---|---|
| DOC walking and tramping experiences, huts and the Whanganui Journey (points) | Department of Conservation Te Papa Atawhai | CC BY 4.0 (Department of Conservation) | Wonders: the map position of each Great Walk |
| Great Walks booking numbers (bookings and bednights by walk) | Department of Conservation Te Papa Atawhai | CC BY 4.0 (Department of Conservation) | Wonders: the five Great Walks with the most bednights in the latest season |
| Public Conservation Land: national parks (NaPALIS) | Department of Conservation Te Papa Atawhai | CC BY 4.0 (Department of Conservation) | Wonders: the 13 national parks, their area, position and the hexes they cover |
| Electricity Authority EMI: dispatched generating plant and network supply points | Electricity Authority Te Mana Hiko | CC BY 4.0; pins from Wikidata (CC0) | Energy resources: hydro, geothermal, wind, solar, battery, gas, coal/gas and diesel stations; Region energy totals (regions.json energy) |
| GeoNet earthquakes: magnitude 4+ since 2000, 6+ since 1900 | GeoNet | CC BY 4.0 (GeoNet) | Quakes lens and the TA table's quakes column; Disasters: earthquakes by year, largest events, per-region counts |
| GeoNet volcanic alert levels | GeoNet | CC BY 4.0 (GeoNet) | Disasters: volcanoes and their alert levels; Volcano sites on the map |
| ICNZ cost of natural disasters, 1968 onward | Insurance Council of New Zealand | © ICNZ, no open licence: facts only, attributed | Disasters: insured losses from natural disasters (national, attributed facts) |
| KiwiRail NZ rail network and freight line status | KiwiRail | CC BY 4.0 (KiwiRail) | Railways on the map; Rail status (open / mothballed) |
| LCDB v6.0 — New Zealand Land Cover Database (2023 classes) | Manaaki Whenua – Landcare Research | CC BY 4.0 (Manaaki Whenua); keyless route via an Eagle Technology mirror | Hex land cover (biomes); Forest / pasture / cropland / developed shares; Indigenous vs exotic forest |
| New Zealand Health Survey: regional data release (adult, age-standardised) | Ministry of Health Manatū Hauora | CC BY 4.0 (Ministry of Health) | Wellbeing lens (K10 high/very high distress, by region); Region panel health indicators |
| National Freight Demand Study 2017/18: freight between regions by mode | Ministry of Transport Te Manatū Waka | CC BY 4.0 (Crown copyright, Ministry of Transport) | Trade routes layer (freight between regions); Commerce advisor: freight by region |
| ETOPO 2022 global relief model (15 arc-second) | NOAA NCEI | Free use and redistribution (NOAA NCEI) | Relief (hills, mountains); Hill-shading; Ocean depth |
| NZP&M coal production by operating mine | NZ Petroleum and Minerals (MBIE) | CC BY 4.0 (Crown copyright, NZP&M / MBIE) | Coal mine resources (tonnes per year) |
| NZP&M mining production statistics: gold by mine and ironsand | NZ Petroleum and Minerals (MBIE) | CC BY 4.0 (Crown copyright, NZP&M / MBIE) | Gold mine resources (kg per year); Ironsand mine resources (production withheld: null) |
| NZP&M minerals and petroleum permits (NIWA ArcGIS mirror, May 2025 snapshot) | NZ Petroleum and Minerals (MBIE), via a NIWA mirror | CC BY 4.0 (Crown copyright, NZP&M / MBIE) | Positions of coal and gold mines (permit centroids); Oil and gas field resources (permit area) |
| NEMA declared states of emergency, 2002 onward | National Emergency Management Agency | CC BY 4.0 (NEMA) | Disasters: declared states of emergency, by region and TA |
| Natural Earth 1:10m rivers (New Zealand) | Natural Earth | Public domain | Rivers on the map |
| Natural Earth 1:10m roads (New Zealand state highways) | Natural Earth | Public domain | State highways on the map; Cook Strait ferry link |
| NZDF personnel by Service (NZDF Annual Report 2026) | New Zealand Defence Force | CC BY 4.0 (Crown copyright, NZDF) | Defence advisor: national personnel by Service |
| OurAirports: New Zealand airports | OurAirports (community) | Public domain | Airports on the map (scheduled-service airports); RNZAF base positions (defence layer) |
| 2023 Census place summaries (all areas) | Stats NZ Tatauranga Aotearoa | CC BY 4.0 (Stats NZ, Tatauranga Aotearoa) | Published medians (income, rent, age) for regions, TAs and urban areas; Region, TA and national economic fields; TA table |
| 2023 Census totals by topic (SA2, SA1) | Stats NZ Tatauranga Aotearoa | CC BY 4.0 (Stats NZ, Tatauranga Aotearoa) | City and region population, employment and worker yields; Growth 2018 to 2023 (2023 SA2s); Lenses; Citizens |
| Agricultural production statistics: 2022 final results by region and territorial authority; 2025 livestock by region | Stats NZ Tatauranga Aotearoa | CC BY 4.0 (Stats NZ, Tatauranga Aotearoa) | Agricultural resources (dairy, sheep, beef, deer, kiwifruit, vineyard, plantation), spread from TA totals (≈); Dairy and sheep density lenses; Farm totals in the land advisor and region panels |
| Functional urban areas 2026 | Stats NZ Tatauranga Aotearoa | CC BY 4.0 (Stats NZ, Tatauranga Aotearoa) | Cities: one city per FUA; City class; City footprints |
| Meshblock higher geographies 2026 (SA1/SA2 concordance) | Stats NZ Tatauranga Aotearoa | CC BY 4.0 (Stats NZ, Tatauranga Aotearoa) | SA2 → FUA for city footprints and populations; SA2 → TA, region for lenses |
| New Zealand business demography statistics: at February 2026 (geographic units and employee counts by industry and statistical area) | Stats NZ Tatauranga Aotearoa | CC BY 4.0 (Stats NZ, Tatauranga Aotearoa) | GDP apportionment to FUAs by industry (employee counts by SA2 × industry, February 2024); districts: location quotients by subdivision and group (FUA = sum of SA2s; TA as published) |
| Regional councils 2025, territorial authorities 2025, SA3 and SA2 2026 | Stats NZ Tatauranga Aotearoa | CC BY 4.0 (Stats NZ, Tatauranga Aotearoa) | Region and territorial authority of every hex; Region borders and labels; SA2 samples for city footprints and lens spreading |
| Regional gross domestic product, year ended March 2025 | Stats NZ Tatauranga Aotearoa | CC BY 4.0 (Stats NZ, Tatauranga Aotearoa) | Gold yield (GDP); GDP by industry in city and region panels; City GDP apportioned by employee counts (≈). Release for YE March 2025; city GDP uses the YE March 2024 industry detail |
| Stats NZ International travel: arrivals by New Zealand airport | Stats NZ Tatauranga Aotearoa | CC BY 4.0 (Stats NZ) | Airport passengers (international arrivals) |
| Subnational population estimates at 30 June (2025 and 2026 releases) | Stats NZ Tatauranga Aotearoa | CC BY 4.0 (Stats NZ, Tatauranga Aotearoa) | Region and TA population series (pop_series); Population growth context |
| New Zealand Gazetteer of place names | Toitū Te Whenua LINZ / NZ Geographic Board | CC BY 4.0 (Toitū Te Whenua LINZ / New Zealand Geographic Board) | City and town positions; Official names with macrons (rivers, lakes, peaks); Defence camp positions |
| NZ Coastline - Mean High Water Springs polygons | Toitū Te Whenua Land Information New Zealand (LINZ) | CC BY 4.0 (Toitū Te Whenua LINZ) | Land and sea on the map (land mask) |
| NZ Lake Polygons (Topo, 1:50k) | Toitū Te Whenua Land Information New Zealand (LINZ) | CC BY 4.0 (Toitū Te Whenua LINZ) | Lakes on the map; Lake names |
| World Port Index: New Zealand ports | US National Geospatial-Intelligence Agency | Public domain (US Government work) | Ports on the map; Commerce advisor: ports |
| Heritage New Zealand List Category 1 historic places (via Wikidata) and List entries | Wikidata; Heritage New Zealand Pouhere Taonga | Wikidata CC0; List facts with attribution | Wonders: a curated list of Heritage New Zealand Category 1 historic places |
| New Zealand's eight universities: main campuses (Wikidata) and enrolments (Education Counts) | Wikidata; Ministry of Education (Education Counts) | Wikidata CC0; Education Counts CC BY 4.0 | Wonders: the eight universities, positioned at their main campus and ranked by enrolments |
| NZDF camps and bases (curated seed) | nzciv (curated); LINZ, OurAirports, Wikidata | Own selection; positions LINZ CC BY 4.0, OurAirports public domain, Wikidata CC0 | Defence layer (camps and bases on the map); Encampment rule for cities |
<!-- end of sources table -->

Files from government sites that refuse scripts are fetched from the publisher first and, if that fails, from a
pinned Internet Archive copy of the same official file. The Almanac shows both URLs.

### Reading the map honestly

The map is drawn to be fun, but the numbers are real, so it is worth knowing where the game metaphor stops:

- **Yields are names given to real figures.** Gold is GDP. Food, Production, Science and Culture are 2023 Census job
  counts by industry, counted where people live.
- **City GDP is an estimate (≈).** Stats NZ publishes GDP by region, not by city. Each region's GDP is shared out to
  its cities by Business Demography employee counts, industry by industry, and the parts always add back to the
  published regional total. GDP is counted where people work and population where they live, so GDP per person is
  high in job centres and low in commuter towns.
- **Positions are schematic.** Each hex has a 5 km radius (centre to corner), so it covers about 65 km², and it
  shows the place it covers. District plaques show what a city specialises in, not where in the city those jobs are. Roads and rail are
  generalised line work. The Chathams inset is not to position.
- **Missing data stays missing:** it is null, never 0. Census counts are randomly rounded to base 3 and small counts
  are suppressed, so sums of small areas are marked ≈. Medians are never averaged or worked out from bands: a median
  appears only where Stats NZ publishes one for that area.
- **Selections are rules, not opinions.** Wonders, power stations, mines, farms, defence sites, ports and trade routes
  are picked by rules that are published inside the data files and shown in the app.
- **Every lens states its caveat.** For example, the religion lens counts self-reported affiliation (people may give
  several), and the distress lens is a regional survey figure, not a measure of each area.
- **Māori data.** Only aggregate Stats NZ census figures are used (Māori descent, te reo Māori speakers, and Māori religions within the Top non-Christian faith lens; the Explorer's
  territorial authority columns use the same three). Each
  carries a Māori data sovereignty caveat pointing to Te Kāhui Raraunga's Māori Data Governance model, and describes
  places, not people or iwi. There is no deficit framing.
- **Deliberately not mapped.** Iwi rohe, iwi affiliation, marae, wāhi tapu, wāhi tūpuna, urupā, Treaty settlement
  areas and iwi Māori partnership board areas are not drawn, used as game assets or ingested at all. A heritage place
  whose List entry mentions a wāhi tapu or wāhi tūpuna is left off the wonders list, and pā are excluded from wonders.
- **No conquest mechanics.** Regions are administrative colours, not civilisations. Nothing can be claimed,
  conquered or taken, and no text in the app suggests otherwise.
- **Not on the map:** the Kermadec Islands, the sub-Antarctic islands, Tokelau and the Ross Dependency.

## Keys

None are required. Every file in `web/data` is built from sources fetched without a key. Some optional keys add data
(for example `STATSNZ_ADE_KEY`, for yearly city population estimates) or use an official route instead of a mirror
(`LRIS_API_KEY`, for land cover). Set them as environment variables or in a `.env` file at the repository root
(`KEY=value`; it is git-ignored). [NEEDS.md](NEEDS.md) lists every key, what it unlocks, which fields stay `null`
without it, and the optional hand-transcribed seeds. Never put a key in code, manifests, logs or commits.

## Deploy to GitHub Pages

The site is static, so GitHub Pages can serve it from a branch without any Actions. Build the package, then publish
`dist/nzciv/` (which is `web/` without the dev pages, plus `nzciv-source.zip`) on a `gh-pages` branch:

```bash
uv run --frozen python -m pipeline package                      # → dist/nzciv/ and nzciv.zip
git worktree add --orphan -b gh-pages ../nzciv-pages   # first time only (git 2.42+);
                                                       # later: git worktree add ../nzciv-pages gh-pages
rsync -a --delete --exclude .git dist/nzciv/ ../nzciv-pages/
touch ../nzciv-pages/.nojekyll                         # serve the files as they are
git -C ../nzciv-pages add -A
git -C ../nzciv-pages commit -m "Publish the site"
git -C ../nzciv-pages push origin gh-pages
git worktree remove ../nzciv-pages
```

Then, in the repository's **Settings → Pages**, choose **Deploy from a branch**, branch `gh-pages`, folder `/ (root)`.
The site appears at `https://<user>.github.io/<repo>/`. Every asset path is relative, so it works under any path.
If you only want the site as it is in `web/` (dev pages included, no source zip), `git subtree push --prefix web
origin gh-pages` does the same in one line.

## Credits and terms

nzciv is a port of usaciv by Andrej Karpathy (MIT). The code is MIT-licensed (see [LICENSE](LICENSE)): Copyright (c)
2026 Andrej Karpathy, Copyright (c) 2026 Roman Mitch. That licence covers the code only, not the data.

The data keeps its own terms:

- **CC BY 4.0**, with attribution: Stats NZ Tatauranga Aotearoa, Toitū Te Whenua Land Information New Zealand (LINZ)
  and the New Zealand Geographic Board, the Department of Conservation Te Papa Atawhai, GeoNet, KiwiRail, the
  Electricity Authority, New Zealand Petroleum and Minerals (MBIE), the Ministry of Transport, the National Emergency
  Management Agency, the New Zealand Defence Force, the Ministry of Health and the Ministry of Education (Education
  Counts). Most of it is Crown copyright. For example: "This work is based on Stats NZ's data, which are licensed by
  Stats NZ for re-use under the Creative Commons Attribution 4.0 International licence."
- **Land cover:** LCDB v6.0 © Manaaki Whenua – Landcare Research, CC BY 4.0. Without `LRIS_API_KEY` the build reads it
  from Eagle Technology's ArcGIS Online mirror, whose web-service terms are a grey area; with the key it uses the
  official LRIS layers.
- **Relief:** ETOPO 2022, NOAA National Centers for Environmental Information (doi:10.25921/fd45-gt74), free to use
  and redistribute.
- **Public domain:** Natural Earth (rivers, state highways), OurAirports, and the US National Geospatial-Intelligence
  Agency's World Port Index.
- **CC0:** Wikidata (university campuses, heritage places, a few station positions).
- **Facts with attribution, no text copied:** the Insurance Council of New Zealand's cost of natural disasters
  (event, year, date and insured cost; © ICNZ, no open licence), and Heritage New Zealand Pouhere Taonga List entries
  (List number, name, type, status). Please keep these credits if you reuse them.

nzciv is not an official product of any of these agencies, and none of them endorses it. The look is inspired by
turn-based 4X strategy games, but every glyph, icon and texture here is original and drawn in code. This project is
not affiliated with or endorsed by any game publisher.

## Ideas

- Yearly population for every city (Stats NZ's Aotearoa Data Explorer, with `STATSNZ_ADE_KEY`) and a time slider.
- Port tonnage and domestic airport passengers from port and airport company reports (seeds listed in NEEDS.md).
- A general-election lens by electorate.
- Fisheries by port, once there is an open source for landings.
- A Kermadecs and sub-Antarctic inset, so the whole country is on the map.
- A territorial authority "Specialisation" lens from `districts.json`.

Forks and experiments are welcome.
