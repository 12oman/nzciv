// One table of the population thresholds the browser uses (PORT_PLAN §8.2, §7.3). usaciv spread these over several
// files, tuned for US metros of 50 k – 20 m people; nzciv's 55 functional urban areas (cities.json, FUA 2026) run
// from Auckland (≈ 1.64 m, 2023 Census) down to Waihī (≈ 5.7 k), so every number here is re-tuned for them.
// Zoom thresholds are hex radii in css px (Rpx = grid.R × camera scale), so they do not depend on R.
//
// Stats NZ's own size classes are in cities.json `fua_class` (metropolitan 6, large_regional 11, medium_regional 15,
// small_regional 23); the classes were set on earlier counts, so a few FUAs sit outside their class's population band
// (Timaru 39.8 k is "medium", Warkworth 14.5 k "small"). Code that means a Stats NZ class should read `fua_class`;
// the numbers below are for drawing and for "big enough to list" cut-offs.
//
// Population counts from cities.json (2023 Census, usual residents) at the time of tuning (M3):
//   Auckland 1,638,534 · Christchurch 523,833 · Wellington 418,455 · Hamilton 219,882 · Tauranga 175,755 ·
//   Dunedin 129,591 · Palmerston North 98,049 · … · Gisborne 43,809 (17th) · Timaru 39,750 (18th) · … ·
//   Waihī 5,682 (55th).

export const SIZE = Object.freeze({
  // Leaderboards and "urban areas" lists (yield report, advisors): an FUA must have at least this many people.
  // 40,000 picks exactly the 17 FUAs Stats NZ classes metropolitan or large regional (Gisborne 43.8 k is the
  // smallest of them; Timaru 39.8 k, a medium regional centre, is the next). usaciv: METRO_MIN 250,000.
  urbanMin: 40000,
  // "Big" urban areas (usaciv BIG_METRO_MIN 500,000): the 6 metropolitan FUAs, Auckland … Dunedin (129.6 k);
  // Palmerston North (98.0 k) is the largest that misses.
  bigUrbanMin: 100000,

  // City banners (render/banners.js popFloor): the smallest population that gets a banner, by zoom. At the home
  // view (Rpx ≈ 2–4 on a laptop or a phone) the six metropolitan FUAs show: Auckland, Christchurch, Wellington,
  // Hamilton, Tauranga and Dunedin (129.6 k, so the southern South Island has a label; Palmerston North, 98.0 k, is
  // the next). render/banners.js slides, lifts or hangs a crowded plate instead of dropping it, so all six fit at
  // 1440 × 900 and 390 × 844; zooming in adds the large regional centres, then from 14 Rpx towns of 8 k (most of
  // the 23 small regional centres), then every town. [maxRpx (exclusive), pop].
  bannerFloor: Object.freeze([[5, 100000], [8, 80000], [14, 40000], [24, 8000], [40, 5000], [Infinity, 0]]),
  // On a wide screen (≥ 1000 css px) the national view has room to spare (half the frame is ocean), so below 14 Rpx
  // the floor is this instead: every urban area of 40 k or more, Palmerston North to Gisborne (17 banners).
  bannerFloorWide: 40000,

  // Map layers' own banner floor (ext/layers/layers.js; usaciv `Rpx < 40 ? 1e5 : Rpx < 70 ? 4e4 : 0`) and the
  // population above which a city's banner is assumed to cover its sites (ext/layers/model.js BANNER_POP, usaciv
  // 2.5e5). For the ext/layers port; render/* does not read them.
  layerBannerFloor: Object.freeze([[40, 15000], [70, 5000], [Infinity, 0]]),
  layerBannerPop: 50000,

  // City tiles (render/art/city.js).
  // cityIsDot: a dot instead of a tile below 9 Rpx; below 18 Rpx under dotPop18; below 26 Rpx under dotPop26.
  dotPop18: 50000,
  dotPop26: 15000,
  // cityTileVisible: below 9 Rpx a city shows only from tilePop9 people (from tilePop6 below 6 Rpx).
  tilePop6: 300000,
  tilePop9: 50000,
  // Tile size classes (usaciv town 150 k / city 400 k / metropolis 1.5 m / megalopolis 5 m). Auckland alone is a
  // megalopolis; Christchurch and Wellington are metropolises; Hamilton … Gisborne are cities; 10 k+ towns are towns.
  classTown: 10000,
  classCity: 50000,
  classMetropolis: 300000,
  classMegalopolis: 1500000,
  // Urban spill (render/art/city.js urbanSpill): the built-up hexes of an FUA's footprint (at least spillDevPct % of
  // the hex's land developed, LCDB) drawn as extra city tiles, for FUAs of spillPop people and up (14 FUAs). usaciv
  // spilled one or two neighbour hexes from 1.5 m / 5 m people; at R = 5 km a city is many hexes that are each a
  // fifth to a half built over, so the footprint decides. At M3: Auckland 8 extra tiles, Christchurch 4, Wellington 4,
  // Tauranga 2, Hamilton 1, Nelson 1. The City View counts the same hexes as "Built-up".
  spillPop: 50000,
  spillDevPct: 20,
});

/** First matching step of a [[maxRpx, value], ...] table (maxRpx exclusive). */
export function stepAt(steps, Rpx) {
  for (const [max, v] of steps) if (Rpx < max) return v;
  return steps.length ? steps[steps.length - 1][1] : 0;
}
