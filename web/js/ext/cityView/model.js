// City View data model: everything the city screen and its map layer show, derived from cities.json,
// nation.json, regions.json, lenses.json, world.json and resources.json. Pure functions over app.data / app.w (no DOM).
// A "city" is a Stats NZ functional urban area (FUA 2026); its footprint is the FUA's hexes.
import { SIZE } from "../../sizes.js";

// Industry → short label, district colour (the medallion behind its icon) and icon id (icons.js i-<key>). Keys are
// nation.json `industries` (ANZSIC06 divisions, the `jobs` keys) and `gdp_industries` (Stats NZ regional GDP lines;
// most share a division key, the rest have their own below).
export const INDUSTRY = {
  agriculture: { short: "Agriculture", color: "#4f7a2a" },
  farming: { short: "Farming", color: "#4f7a2a" },
  forestry_mining_utilities: { short: "Primary & utilities", color: "#6a5038" },
  information_arts_other: { short: "Media & other", color: "#25557e" },
  owner_occupied: { short: "Owner-occupied homes", color: "#6b4a2f" },
  taxes: { short: "Taxes", color: "#4a5260" },
  mining: { short: "Mining", color: "#6a5038" },
  construction: { short: "Construction", color: "#8a5426" },
  manufacturing: { short: "Manufacturing", color: "#9a5a22" },
  wholesale: { short: "Wholesale", color: "#7a6420" },
  retail: { short: "Retail", color: "#8a6a1e" },
  transportation: { short: "Logistics", color: "#3d5f73" },
  utilities: { short: "Utilities", color: "#2a5f86" },
  information: { short: "Information", color: "#25557e" },
  finance: { short: "Finance", color: "#7a6420" },
  real_estate: { short: "Real estate", color: "#6b4a2f" },
  professional: { short: "Professional", color: "#2b4f8a" },
  admin: { short: "Admin services", color: "#4b5a68" },
  education: { short: "Education", color: "#2a3f7a" },
  health: { short: "Health care", color: "#7a2f2f" },
  arts: { short: "Arts", color: "#5b3a7e" },
  accommodation: { short: "Hospitality", color: "#6e3a5e" },
  other: { short: "Other services", color: "#4b4b4b" },
  public_admin: { short: "Government", color: "#3a5a4a" },
};
// GDP lines without an ANZSIC06 division of their own borrow the nearest industry glyph.
const ICON_OF = {
  farming: "agriculture", forestry_mining_utilities: "mining", information_arts_other: "information",
  owner_occupied: "real_estate", taxes: "public_admin",
};
export const industryIcon = (k) => `i-${ICON_OF[k] || k}`;

// Land-use groups shown as a hex's "tile yield" (world.json pct keys → group). Cover ids (world.json tables.cover,
// LCDB groups) give the map colour: 9 urban, 6 pasture (most NZ farmland), 2 evergreen forest, 4 scrub.
export const LAND = [
  { key: "built", label: "Built-up", icon: "l-developed", cover: 9, keys: ["developed"] },
  { key: "farm", label: "Farmland", icon: "l-farmland", cover: 6, keys: ["crop", "pasture"] },
  { key: "forest", label: "Forest", icon: "l-forest", cover: 2, keys: ["forest"] },
  { key: "open", label: "Open land", icon: null, cover: 4, keys: ["grass", "shrub", "wetland"] },
];

const sum = (o) => Object.values(o || {}).reduce((a, v) => a + (Number.isFinite(v) ? v : 0), 0);
const HEX_AREA = (R) => (3 * Math.sqrt(3) / 2) * R * R; // km² of one hex

/** Industries by workers (2023 Census, ANZSIC06 division, counted where they live) with location quotients vs NZ. */
export function jobIndustries(city, nation) {
  const n = nation.nation;
  const total = city.employed || sum(city.jobs) || 1;
  const nTotal = n.employed || sum(n.jobs) || 1;
  return Object.entries(city.jobs || {})
    .filter(([, v]) => Number.isFinite(v) && v > 0)
    .map(([key, jobs]) => {
      const share = jobs / total;
      const natShare = (n.jobs?.[key] || 0) / nTotal;
      return {
        key, jobs, share, natShare, lq: natShare > 0 ? share / natShare : null,
        label: nation.industries?.[key] || key, short: INDUSTRY[key]?.short || key,
        color: INDUSTRY[key]?.color || "#3a4a5e", icon: industryIcon(key),
      };
    })
    .sort((a, b) => b.jobs - a.jobs);
}

/**
 * GDP by industry (Stats NZ regional GDP lines, apportioned to the FUA: DECISIONS D7) with shares and location
 * quotients vs NZ GDP shares. Every apportioned line is listed in city.gdp_estimated and shown with ≈.
 */
export function gdpIndustries(city, nation) {
  const g = city.gdp_by_industry;
  const ng = nation.nation.gdp_by_industry || {};
  if (!g) return [];
  // Shares of the urban area's whole GDP (not of the published lines only), so a missing line cannot inflate the
  // others.
  const total = Number.isFinite(city.gdp) && city.gdp > 0 ? city.gdp : sum(g) || 1;
  const nTotal = Number.isFinite(nation.nation.gdp) && nation.nation.gdp > 0 ? nation.nation.gdp : sum(ng) || 1;
  const est = new Set(city.gdp_estimated || []);
  const rows = Object.entries(g)
    .filter(([, v]) => Number.isFinite(v) && v > 0)
    .map(([key, value]) => {
      const share = value / total, natShare = (ng[key] || 0) / nTotal;
      return {
        key, value, share, natShare, lq: natShare > 0 ? share / natShare : null, estimated: est.has(key),
        label: nation.gdp_industries?.[key] || nation.industries?.[key] || key,
        short: INDUSTRY[key]?.short || key, color: INDUSTRY[key]?.color || "#3a4a5e", icon: industryIcon(key),
      };
    })
    .sort((a, b) => b.value - a.value);
  // GDP left without an industry (confidential lines that could not be recovered), as its own grey row. Null in v1:
  // every regional GDP line is published.
  const und = Number.isFinite(city.gdp_undisclosed) ? city.gdp_undisclosed
    : Object.values(g).some((v) => v == null) && Number.isFinite(city.gdp) ? Math.max(0, city.gdp - sum(g)) : 0;
  if (und > 0) {
    const missing = Object.entries(g).filter(([, v]) => v == null).map(([k]) => k);
    rows.push({
      key: "undisclosed", value: und, share: und / total, natShare: 0, lq: null, undisclosed: true, missing,
      label: "Not published (confidential)", short: "Not published", color: "#4a5260", icon: "lock",
    });
  }
  return rows;
}

function landOf(w, cell) {
  if (!w.pct) return null;
  // A hex at least SIZE.spillDevPct % built over counts as built-up even when farmland or forest covers more of it
  // (the same hexes the map draws as city tiles: render/art/city.js urbanSpill).
  const dev = w.pct.developed?.[cell] || 0;
  if (dev >= SIZE.spillDevPct) return { ...LAND[0], share: dev / 100 };
  let best = null, tot = 0;
  for (const g of LAND) {
    const v = g.keys.reduce((a, k) => a + (w.pct[k]?.[cell] || 0), 0);
    tot += v;
    if (!best || v > best.share) best = { ...g, share: v };
  }
  if (!best || tot <= 0) return null;
  return { ...best, share: best.share / 100 };
}

/**
 * Everything the City View shows for one city.
 * Per footprint hex: estimated residents (lens "density" value × hex area: an estimate, not a count) and the
 * dominant land-use group with its share of the hex's land.
 */
const CORE_SHARE = 0.8, CORE_MAX = 12;

export function buildModel(app, city) {
  const { w } = app;
  const { nation, cities, resources, lenses } = app.data;
  const grid = w.grid;
  const N = cities.length;
  const owner = w.raw.owner;
  const regionIdx = city.cell != null ? owner[city.cell] : -1;
  const regionRGB = w.regionColor?.[regionIdx] || [201, 164, 92];

  const footprint = (Array.isArray(city.footprint) && city.footprint.length ? city.footprint : [city.cell])
    .filter((c) => c != null && c >= 0);
  const mask = new Set(footprint);

  // Resource sites of the urban area (resources.json items whose `fua` is this city), biggest first per type.
  const items = resources?.items || [];
  const typeById = new Map((resources?.types || []).map((t) => [t.id, t]));
  const sites = [];
  items.forEach((it, index) => {
    if (it.fua != null && String(it.fua) === String(city.id)) {
      const ri = (w.raw.regions || []).findIndex((r) => r.abbr === it.region);
      const regionName = ri >= 0 ? (app.data.regions?.[ri]?.name || w.raw.regions[ri].name) : it.region || null;
      sites.push({ item: it, index, type: typeById.get(it.type) || null, regionName });
    }
  });
  const catRank = { energy: 0, mineral: 1, agri: 2 };
  sites.sort((a, b) => (catRank[a.type?.category] ?? 3) - (catRank[b.type?.category] ?? 3)
    || (b.item.value ?? 0) - (a.item.value ?? 0));
  const siteCells = new Map(); // cell -> [site]
  for (const s of sites) {
    if (s.item.cell == null) continue;
    if (!siteCells.has(s.item.cell)) siteCells.set(s.item.cell, []);
    siteCells.get(s.item.cell).push(s);
  }

  // Per-hex tile yields.
  const density = lenses?.lenses?.find((l) => l.id === "density");
  const area = HEX_AREA(grid.R);
  const tiles = footprint.map((cell) => {
    const d = density?.values?.[cell];
    return {
      cell, x: grid.cx(cell), y: grid.cy(cell),
      residents: Number.isFinite(d) ? d * area : null,
      land: landOf(w, cell),
      isCity: cell === city.cell,
    };
  });

  // Industries (census) and GDP by industry (apportioned regional GDP). The map's districts are the real ones from
  // districts.json (Stats NZ Business Demography), placed by placeDistricts() once that file arrives; until then
  // (or if it fails to load) there are none.
  const inds = jobIndustries(city, nation);
  const gdpInds = gdpIndustries(city, nation);
  // District plaques go on footprint hexes near the centre that have no resource site and no other city; the rest
  // (small towns) sit in a row inside the city's own hex.
  const cx = grid.cx(city.cell), cy = grid.cy(city.cell);
  // The city's banner stands over the hexes just north of it, so those come after the other near hexes.
  const R = grid.R;
  const cost = (c) => {
    const dx = grid.cx(c) - cx, dy = grid.cy(c) - cy;
    return Math.hypot(dx, dy) + (dy < -0.5 * R && dy > -3.2 * R && Math.abs(dx) < 3 * R ? 3 * R : 0);
  };
  const free = footprint
    .filter((c) => c !== city.cell && !siteCells.has(c) && !w.cityByCell.has(c))
    .sort((a, b) => cost(a) - cost(b) || a - b);

  // Bounding box of the footprint (km).
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const c of footprint) {
    const x = grid.cx(c), y = grid.cy(c);
    x0 = Math.min(x0, x - grid.R); x1 = Math.max(x1, x + grid.R);
    y0 = Math.min(y0, y - grid.R); y1 = Math.max(y1, y + grid.R);
  }

  // Urban core (what City View frames first): the most populous footprint hexes holding CORE_SHARE of the estimated
  // residents (at most CORE_MAX hexes), plus the city's own hex. A big FUA's commuter belt (Auckland's 51 hexes) then
  // runs off the screen instead of shrinking every hex; panning shows the rest.
  const coreCells = new Set(city.cell != null ? [city.cell] : []);
  const total = tiles.reduce((a, t) => a + (t.residents || 0), 0);
  if (total > 0) {
    let acc = 0;
    for (const t of [...tiles].sort((a, b) => (b.residents || 0) - (a.residents || 0) || a.cell - b.cell)) {
      if (acc >= CORE_SHARE * total || coreCells.size >= CORE_MAX) break;
      coreCells.add(t.cell);
      acc += t.residents || 0;
    }
  }
  let k0 = Infinity, l0 = Infinity, k1 = -Infinity, l1 = -Infinity;
  for (const c of coreCells) {
    const x = grid.cx(c), y = grid.cy(c);
    k0 = Math.min(k0, x - grid.R); k1 = Math.max(k1, x + grid.R);
    l0 = Math.min(l0, y - grid.R); l1 = Math.max(l1, y + grid.R);
  }

  const peers = (city.peers || []).map((id) => app.cityById.get(id)).filter(Boolean);
  const rawRegions = w.raw.regions || [];
  const regions = (city.regions || []).map((abbr) => {
    const i = rawRegions.findIndex((r) => r.abbr === abbr);
    return { abbr, index: i, name: i >= 0 ? (app.data.regions?.[i]?.name || rawRegions[i].name) : abbr };
  });
  // The territorial authorities the FUA overlaps (cities.json `tas`, largest population share first), named from
  // world.json `tas`; tas.json adds their figures when it is loaded.
  const taName = new Map((w.raw.tas || []).map((t) => [t.code, t.name]));
  const tas = (city.tas || []).map((code) => ({ code, name: taName.get(code) || code }));
  const residentsSum = tiles.reduce((a, t) => a + (t.residents || 0), 0);

  return {
    city, N, nation, regionIdx, hexArea: area, regionRGB, regions, tas, footprint, mask, tiles, residentsSum,
    sites, siteCells, inds, gdpInds, free, districts: [], placed: [], inCity: [],
    bbox: Number.isFinite(x0) ? { x0, y0, x1, y1 } : null,
    coreBox: Number.isFinite(k0) ? { x0: k0, y0: l0, x1: k1, y1: l1 } : null,
    peers,
  };
}

/**
 * Put the urban area's districts on the map (schematic positions): the first ones on the free footprint hexes nearest
 * the city, the rest in a row inside the city's own hex. list = [{id, short, mapLq, color, icon, …}] (districts.js
 * cityDistricts). Sets m.districts, m.placed and m.inCity; the map layer reads them on its next frame.
 */
export function placeDistricts(m, list) {
  const ds = (list || []).map((d) => ({ ...d, lq: d.mapLq ?? null }));
  m.districts = ds;
  m.placed = [];
  m.inCity = [];
  ds.forEach((d, k) => {
    if (k < m.free.length) m.placed.push({ ...d, cell: m.free[k] });
    else m.inCity.push(d);
  });
}

/** Population series [{year, value}] from pop_series (null years dropped; pop_series itself may be null). */
export function popSeries(city) {
  const s = city.pop_series;
  if (!s || typeof s !== "object") return [];
  return Object.entries(s)
    .filter(([, v]) => Number.isFinite(v))
    .map(([y, v]) => ({ year: +y, value: v }))
    .sort((a, b) => a.year - b.year);
}

/** How many cities have a non-null rank for this key (the "of N"). */
export function rankCount(cities, key) {
  let n = 0;
  for (const c of cities) if (c.ranks?.[key] != null) n++;
  return n;
}

/** A resource value with its unit, short ("3.9 GW", "250k t/yr", "≈12k head"). Units: resources.json types. */
export function resourceValue(item, type, compact) {
  const v = item.value;
  if (!Number.isFinite(v)) return "";
  const u = type?.unit || "";
  if (u === "MW") return v >= 1000 ? `${(v / 1000).toFixed(v >= 10000 ? 0 : 1)} GW` : `${Math.round(v)} MW`;
  if (u === "employees") return `${compact(v)} workers`;
  const ap = item.approx ? "≈" : "";
  if (/^tonnes/.test(u)) return `${ap}${compact(v)} t/yr`;
  if (/^kg/.test(u)) return `${ap}${compact(v)} kg/yr`;
  if (/km²/.test(u)) return `${compact(v)} km² permit`;
  return `${ap}${compact(v)} ${u}`.trim();
}
