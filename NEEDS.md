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

None are needed for M3 (cities, regions, nation, yields). Files from bot-walled government sites (MBIE electricity,
Education Counts, MPI) are fetched from the publisher first and, if that fails, from a pinned Internet Archive copy of
the same official file (DECISIONS D5.5). They feed M4 and M5 layers and are listed here as those builders land.

## Open questions for the owner

Most of PORT_PLAN §10.2 is settled in DECISIONS D5 and D8. Still open:

- **Council seats list** (§5.10, districts, M5): verify each seat before shipping.
- **Trentham Camp position** (defence, M5): which source to pin it from.
- **Lens spreading unit** (gate D6, M4): decided by measurement; sign-off welcome.
