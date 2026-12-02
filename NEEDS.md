# nzciv: what the build still needs

The primary build is keyless: every file in `web/data` is built from sources fetched without a key. This page lists
what optional keys and manual files would add, and which fields stay `null` (never 0) until they exist. Keys are read
from environment variables or a gitignored `.env` file at the repo root (`KEY=value`), through `pipeline/core/env.py`.
Never put a key in code, manifests, logs or commits.

## Optional keys

| Env var | Service (where to register) | Unlocks | Without it (current state) |
|---|---|---|---|
| `STATSNZ_ADE_KEY` | Aotearoa Data Explorer SDMX API, `Ocp-Apim-Subscription-Key` header (free at https://portal.apis.stats.govt.nz) | FUA population estimates, dataflow `POPES_SUB_010` (30 June, 2023 base, 2026 FUA boundaries) → cities.json `pop_series` | **cities.json `pop_series` is `null` for all 55 cities.** The ADE source module is not built yet, so even with the key set the field stays null (the cities build says so). City `growth` does not need the key: it is census 2023 ÷ 2018 on 2023 SA2 boundaries (DECISIONS D5.10). Region `pop_series` are keyless (`statsnz_spe`). |
| `LRIS_API_KEY` | Manaaki Whenua LRIS (layers 123148, 123145) | Official LCDB v6.0 download | The keyless mirror is used for land cover. |
| `STATSNZ_DATAFINDER_KEY` | Stats NZ Datafinder (Koordinates) | Clipped boundaries, Geographic Areas Table | The keyless ArcGIS Online services are used. |
| `LINZ_LDS_KEY` | LINZ Data Service | Topo50 extras (vineyards, road centrelines) | Not needed in v1. |
| `MFE_API_KEY` | MfE data service | Livestock tables (cross-check only) | Not needed in v1. |

## Manual seeds

None are needed for a full keyless build (M3–M5). Files from bot-walled government sites are fetched from the publisher
first and, if that fails, from a pinned Internet Archive copy of the same official file, with both URLs in the
manifest (DECISIONS D5.5). In M5 that fallback was used for the NFDS freight study (`mot_freight`, snapshot
20210224185745), the Education Counts provider tables (`universities`, snapshot 20261102044111) and the NZDF Annual
Report 2026 (`nzdf_personnel`, snapshot 20261023075959; the publisher answered HTTP 502).

Seeds already in the repo (hand-transcribed, each with source URL, retrieval date and transcriber in its header):
`pipeline/seeds/ea_poc_pins.csv` (6 grid connection points without coordinates and 19 stations more than ≈ 5 km from
their connection point, from Wikidata; M5-fix),
`petroleum_fields.csv` (11 fields), `nzpam_sites.csv` (mine positions) and `nzdf_sites.csv` (10 defence sites).

Optional seeds that would fill fields that are `null` today (DECISIONS D9):

| Seed (columns) | Where the figures are | Why manual | Feeds | Without it |
|---|---|---|---|---|
| `pipeline/seeds/port_tonnage.csv` (`wpi_index,tonnes,year,basis,source_url,retrieved,transcriber`) — wanted for at least the top 8 ports (Tauranga, Auckland, Northport/Whangārei, Lyttelton, Port Chalmers/Otago, Napier, Port Taranaki, Timaru), total cargo from each port company's annual report with URL and year (M5 review) | Port company annual reports; Ministry of Transport freight data (https://www.transport.govt.nz/statistics-and-insights/freight-and-logistics/) | No keyless official series by port: the archived MoT FIGS port tables stop at March 2016, transport.govt.nz blocks scripts, and Stats NZ cargo-by-port data is not a keyless file | `nga_ports` → infrastructure.json `ports[].tonnes`, `rank` | `tonnes` and `rank` null for all 22 ports (the published rule says so) |
| `pipeline/seeds/airport_pax.csv` (`iata,year,domestic_passengers,basis,source_url,retrieved,transcriber`) | Airport company annual reports | No keyless official domestic passenger series by airport | `ourairports` → infrastructure.json `airports[].passengers` | Only AKL, CHC, ZQN and WLG have counts (Stats NZ international travel, Table 8); the other 26 are null |

Data with no open source at all (not seedable without a licence question): ironsand production (withheld by NZP&M,
resources `ironsand` value null), fisheries landings by port (no `fisheries` resource type), the Waiouru Military
Training Area polygon (not drawn), and NFDS freight by commodity, tonne-km and value by region pair (trade.json
`top_commodity`, `commodities`, `tkm_m`, `value_mnzd` null: the commodity tables did not parse reliably, the rest is
not published by pair).

## Open questions for the owner

Most of PORT_PLAN §10.2 is settled in DECISIONS D5 and D8. Still open:

- **Council seats list** (§5.10, districts, M5): verified by the districts builder on the councils' own sites
  (2026-12-02, URLs in the builder); owner sign-off welcome.
- **Waitangi Treaty Grounds** (wonders): closed in M5-fix: dropped (its entry contains a recognised wāhi tapu and
  overlaps a recognised wāhi tūpuna), replaced by List 4 Pompallier (DECISIONS D9a).
- **Urban-area medians below 60%** (D5.9, M5-fix): Wellington, Nelson, Hastings, Warkworth and Kaitāia show their main
  urban area's median, labelled; keep the 60% rule, lower it (Hastings is 59.6%), or show the labelled value
  everywhere (DECISIONS D9a).
- **Wānaka scheduled service** (infrastructure): OurAirports flags it; no current timetable was checked.
- **Lens spreading unit** (gate D6, M4): decided by measurement; sign-off welcome.

## Keys

- `LRIS_API_KEY` (optional, M5-fix review): with it, `lcdb` reads the official Manaaki Whenua LRIS layers (CC BY 4.0)
  instead of the Eagle Technology ArcGIS mirror, whose web-service terms are a licence grey area. Not set on this
  machine; the mirror is still the route used.
