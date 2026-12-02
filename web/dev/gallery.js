// Art gallery: every piece of tile art side by side, drawn by the REAL art modules (render/art/*, icons.js,
// banners.js), so an artist's change shows up on reload. Open http://127.0.0.1:8765/dev/art.html.
//
// Sections: NZ places (the real world.json, cities.json and resources.json drawn by map.js drawStatic at named places:
// Taranaki, the Central Plateau, Aoraki and the main divide, Fiordland, the Canterbury Plains' braided rivers,
// Marlborough's vines, Bay of Plenty kiwifruit, Kaingaroa's pines beside Te Urewera's bush, Wellington and its
// Parliament buildings), terrain specimens (cover × relief at the zoom tiers), a synthetic landscape, city tiles by
// population, water pieces, the static map layers on the landscape, every site glyph, citizen figures, every icon,
// banners.
// The NZ places and the banners use the real data; the rest is synthetic, on the NZ hex radius (5 km, world.json
// grid.radius) with world.json v3 field names (regions, ta, tas, pct.indigenous); zoom tiers are hex radii in css px,
// so they read the same at any radius (the NZ home view is about Rpx 2–4). The synthetic worlds have no projection,
// so the lon/lat art rules (volcanic cones, fiord walls, glaciers' latitude) show only in the NZ places.
import { prepareWorld, applyLens, terrainColors } from "../js/world.js";
import { resolveTables, COVER } from "../js/terrain.js";
import { REGION_PALETTE } from "../js/color.js";
import { drawStatic } from "../js/render/map.js";
import { drawTerrainGlyphs, GLYPHS_MIN_RPX, terrainArtStats } from "../js/render/art/terrain.js";
import { drawCityTile, cityTileVisible, cityIsDot, cityClass } from "../js/render/art/city.js";
import { drawOceanTexture, drawWaterGlyphs, drawRivers } from "../js/render/art/water.js";
import { lodFor } from "../js/render/art/lod.js";
import { drawIcon, ICON_IDS, ALIASES } from "../js/icons.js";
import { drawBanners } from "../js/render/banners.js";
import { drawPort, drawAirport, drawTradeMarker, MODE_STYLE, airportTier } from "../js/render/art/improvements.js";
import { drawFort, drawWonder, drawPlaque, fortKind, WONDER_MOTIFS, MOTIF_LABELS } from "../js/render/art/sites.js";
import { drawCitizen, citizenSVG, CITIZEN_KINDS, CITIZEN_ROWS } from "../js/render/art/people.js";
import { createModel, SITE_RULES } from "../js/ext/layers/model.js";
import { makeLayers } from "../js/ext/layers/layers.js";

const R = 5; // km, as in world.json (NZ grid.radius)
const TIERS = [3, 8, 14, 28, 60]; // hex radius in css px: home view, far, mid, near, close
const DPR = Math.min(2, window.devicePixelRatio || 1);
const opts = { outline: false, lodLabels: true };
const LABEL = "600 11px -apple-system, system-ui, sans-serif";
const SERIF = '12px "Palatino Linotype", Palatino, Georgia, serif';
const inkColor = () => getComputedStyle(document.body).getPropertyValue("--ink").trim() || "#efe4c6";
const dimColor = () => getComputedStyle(document.body).getPropertyValue("--ink-dim").trim() || "#b9ab88";

// --- helpers -----------------------------------------------------------------------------------------------------

function makeCanvas(host, cssW, cssH) {
  const cv = document.createElement("canvas");
  cv.width = Math.ceil(cssW * DPR);
  cv.height = Math.ceil(cssH * DPR);
  cv.style.width = `${cssW}px`;
  cv.style.height = `${cssH}px`;
  const wrap = document.createElement("div");
  wrap.className = "scroll";
  wrap.appendChild(cv);
  host.appendChild(wrap);
  const ctx = cv.getContext("2d");
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  return ctx;
}

function section(id, title, text) {
  const s = document.createElement("section");
  s.id = id;
  s.innerHTML = `<h2>${title}</h2>${text ? `<p>${text}</p>` : ""}`;
  document.getElementById("gallery").appendChild(s);
  return s;
}

function tierBlock(host, title, note = "") {
  const d = document.createElement("div");
  d.className = "tier";
  d.innerHTML = `<h3>${title}${note ? `<span class="muted">${note}</span>` : ""}</h3>`;
  host.appendChild(d);
  return d;
}

const tierName = (Rpx) => `${lodFor(Rpx)} · R ${Rpx}px`;

function text(ctx, str, x, y, { font = LABEL, color = inkColor(), align = "center", base = "middle" } = {}) {
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  ctx.font = font;
  ctx.fillStyle = color;
  ctx.textAlign = align;
  ctx.textBaseline = base;
  ctx.fillText(str, x, y);
}

/** Put world point (wx, wy) at css (px, py) with `s` css px per km. */
function worldAt(ctx, px, py, wx, wy, s) {
  ctx.setTransform(DPR * s, 0, 0, DPR * s, DPR * (px - wx * s), DPR * (py - wy * s));
}

function hexPathAt(ctx, grid, i, f = 1) {
  const x = grid.cx(i), y = grid.cy(i);
  ctx.beginPath();
  ctx.moveTo(x + grid.corners[0][0] * f, y + grid.corners[0][1] * f);
  for (let k = 1; k < 6; k++) ctx.lineTo(x + grid.corners[k][0] * f, y + grid.corners[k][1] * f);
  ctx.closePath();
}

// A world.json-shaped object (v3) for prepareWorld(). cell(c, r) → {owner, water, relief, cover, elev, pct: {..}}.
// No projection: the terrain art keeps its hash-based choices on a world without one.
function synthWorld(cols, rows, cell, { rivers = [], regions = 2 } = {}) {
  const n = cols * rows;
  const W = Math.sqrt(3) * R, H = 1.5 * R;
  const keys = ["forest", "crop", "pasture", "grass", "shrub", "wetland", "developed", "indigenous"];
  const world = {
    version: 3, grid: { radius: R, cols, rows }, width: cols * W + W / 2, height: (rows - 1) * H + 2 * R, margin: 0,
    owner: new Array(n), ta: new Array(n).fill(-1), elev: new Array(n), water: new Array(n), relief: new Array(n),
    cover: new Array(n), pct: Object.fromEntries(keys.map((k) => [k, new Array(n).fill(0)])),
    tables: resolveTables(null),
    regions: [{ code: "90", abbr: "ALP", name: "Alpha", full: "Alpha Region", ranked: true },
      { code: "91", abbr: "BET", name: "Beta", full: "Beta Region", ranked: true }].slice(0, regions),
    tas: [], rivers,
  };
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const i = r * cols + c;
      const d = cell(c, r);
      world.owner[i] = d.owner ?? 0;
      world.water[i] = d.water ?? 0;
      world.relief[i] = d.water ? 0 : d.relief ?? 0;
      world.cover[i] = d.water ? 0 : d.cover ?? 0;
      world.elev[i] = d.elev ?? 200;
      for (const [k, v] of Object.entries(d.pct || {})) world.pct[k][i] = v;
    }
  }
  return world;
}

const PCT_KEY = { 1: "forest", 2: "forest", 3: "forest", 4: "shrub", 5: "grass", 6: "pasture", 7: "crop", 8: "wetland", 9: "developed" };
const RELIEF_ELEV = [250, 650, 1900, 3200];

// --- 0. NZ places (the real data) ------------------------------------------------------------------------------

// [title, lon, lat, Rpx, note]: each is drawn by map.js drawStatic from the built web/data files, centred on the point.
const PLACES = [
  ["Te Papa-Kura-o-Taranaki", 174.064, -39.296, 40, "the cone over its flank hexes, its ring of bush, the ring plain's dairy farms"],
  ["Central Plateau", 175.6, -39.22, 22, "Ruapehu (crater lake) and Ngauruhoe as cones; tussock on the Desert Road"],
  ["Aoraki / Mount Cook and the main divide", 170.142, -43.595, 40, "snow from elev_max, glacier tongues, beech and bush to the west"],
  ["Fiordland", 167.4, -45.3, 22, "sheer bush-clad fiord walls with waterfalls, dark fiord water"],
  ["Canterbury Plains", 171.9, -43.75, 30, "braided rivers on shingle beds, centre pivots, woolsheds"],
  ["Mackenzie Basin", 170.3, -44.1, 30, "tussock high country, scree ranges, the braided Tekapo and Pukaki"],
  ["Marlborough (Wairau Plain)", 173.85, -41.52, 44, "vine rows where resources.json places vineyards"],
  ["Bay of Plenty (Te Puke)", 176.32, -37.78, 44, "kiwifruit blocks behind shelterbelts"],
  ["Waikato", 175.45, -37.9, 44, "dairy sheds and herds on pasture"],
  ["Kaingaroa and Te Urewera", 176.75, -38.55, 30, "even rows of plantation pine beside native bush with podocarps and tree ferns"],
  ["Northland (Waipoua)", 173.6, -35.62, 44, "native bush close up: broadleaf crowns, emergent podocarps, tree ferns"],
  ["Wellington", 174.776, -41.28, 60, "the capital's tile: Parliament House and the Beehive-like round wing"],
];

async function renderPlaces() {
  const sec = section("places", "NZ places",
    "The real map: <code>web/data</code> world.json, cities.json and resources.json, prepared by <code>world.js prepareWorld</code> " +
    "and drawn by <code>render/map.js drawStatic()</code> (terrain view, no map layers, no edge fog), centred on named places. " +
    "Hex radius in css px is given per place.");
  let world, cities, resources;
  try {
    [world, cities, resources] = await Promise.all(["world", "cities", "resources"].map((n) => fetch(`../data/${n}.json`).then((r) => {
      if (!r.ok) throw new Error(`data/${n}.json: HTTP ${r.status}`);
      return r.json();
    })));
  } catch (err) {
    sec.insertAdjacentHTML("beforeend", `<p class="err">Could not load the data for the NZ places (${err.message}).</p>`);
    return;
  }
  const w = prepareWorld(world, cities, { resources });
  applyLens(w, null);
  const R0 = w.grid.R;
  const cssW = 560, cssH = 340;
  const wrap = document.createElement("div");
  wrap.style.cssText = "display:flex;flex-wrap:wrap;gap:12px";
  sec.appendChild(wrap);
  for (const [title, lon, lat, Rpx, note] of PLACES) {
    const cell = document.createElement("div");
    cell.className = "tier";
    cell.style.margin = "0";
    cell.innerHTML = `<h3>${title}<span class="muted">${tierName(Rpx)}</span></h3>`;
    wrap.appendChild(cell);
    const ctx = makeCanvas(cell, cssW, cssH);
    const cap = document.createElement("p");
    cap.style.cssText = "margin:4px 0 0;max-width:560px;color:var(--ink-dim)";
    cap.textContent = note;
    cell.appendChild(cap);
    const [x, y] = w.projection.forward(lon, lat);
    const s = Rpx / R0;
    const vp = { x0: x - cssW / 2 / s, y0: y - cssH / 2 / s, x1: x + cssW / 2 / s, y1: y + cssH / 2 / s, s, dpr: DPR, cssW, cssH };
    drawStatic(ctx, vp, w, { lens: null, showResources: false, edgeFog: false, labels: false });
  }
}

// --- 1. terrain specimens --------------------------------------------------------------------------------------

function renderTerrain() {
  const sec = section("terrain", "Terrain: cover × relief",
    "Each hex: the tile colour from world.js, then <code>drawTerrainGlyphs()</code> from <code>render/art/terrain.js</code>. " +
    "Columns are the land-cover ids of world.json (LCDB classes grouped as in docs/DATA_CONTRACTS.md); rows are relief, " +
    "plus flat and hilly cells that are 35% forest (native bush where the cover is native forest or the forest is " +
    "mostly native, pine otherwise; tussock on grassland above 300 m). Hex shading is switched off so every specimen is lit the same.");
  const covers = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];
  const rowsSpec = [
    { name: "Flat", relief: 0 }, { name: "Hills", relief: 1 }, { name: "Mountains", relief: 2 }, { name: "Peaks", relief: 3 },
    { name: "Flat, 35% forest", relief: 0, forest: 35 }, { name: "Hills, 35% forest", relief: 1, forest: 35 },
  ];
  const tables = resolveTables(null);
  const coverName = (c) => tables.cover.find((t) => t.id === c)?.name ?? `cover ${c}`;
  const world = synthWorld(covers.length, rowsSpec.length, (c, r) => {
    const cv = covers[c], rs = rowsSpec[r];
    const pct = {};
    if (PCT_KEY[cv]) pct[PCT_KEY[cv]] = rs.forest ? 55 : 85;
    if (rs.forest && PCT_KEY[cv] !== "forest") pct.forest = rs.forest;
    if (rs.forest && PCT_KEY[cv] === "forest") pct.forest = 90;
    // native share of the forest (world.json pct.indigenous): native forest all native, plantation none, else half
    if (pct.forest) pct.indigenous = cv === COVER.EVERGREEN ? pct.forest : cv === COVER.MIXED ? 0 : Math.round(pct.forest / 2);
    return { owner: 0, cover: cv, relief: rs.relief, elev: RELIEF_ELEV[rs.relief], pct };
  });
  const w = prepareWorld(world, []);
  w.shadeK.fill(0); // even lighting for specimens
  w.terrainColors = terrainColors(w);
  applyLens(w, null);
  const { grid } = w;

  for (const Rpx of TIERS) {
    const s = Rpx / R;
    const colW = Math.max(Math.sqrt(3) * Rpx + 26, 92), rowH = Math.max(2 * Rpx + 26, 44);
    const left = 120, top = 40;
    const cssW = left + colW * covers.length + 10, cssH = top + rowH * rowsSpec.length + 8;
    const ctx = makeCanvas(tierBlock(sec, tierName(Rpx), Rpx <= GLYPHS_MIN_RPX ? "glyphs are off at this size (flat colour only)" : ""), cssW, cssH);
    covers.forEach((cv, c) => {
      const name = coverName(cv);
      const words = name.split(" ");
      const half = Math.ceil(words.length / 2);
      const lines = words.length > 1 && name.length > 12 ? [words.slice(0, half).join(" "), words.slice(half).join(" ")] : [name];
      lines.forEach((ln, k) => text(ctx, ln, left + colW * (c + 0.5), 12 + k * 13, { font: "600 11px -apple-system, system-ui, sans-serif" }));
    });
    rowsSpec.forEach((rs, r) => {
      text(ctx, rs.name, 8, top + rowH * (r + 0.5), { align: "left", color: dimColor() });
      covers.forEach((_, c) => {
        const i = r * grid.cols + c;
        const px = left + colW * (c + 0.5), py = top + rowH * (r + 0.5);
        worldAt(ctx, px, py, grid.cx(i), grid.cy(i), s);
        hexPathAt(ctx, grid, i);
        ctx.fillStyle = w.colors[i];
        ctx.fill();
        if (opts.outline || Rpx > 11) {
          ctx.strokeStyle = opts.outline ? "rgba(255,240,200,.5)" : "rgba(0,0,0,.14)";
          ctx.lineWidth = 1 / s;
          ctx.stroke();
        }
        if (Rpx > GLYPHS_MIN_RPX) drawTerrainGlyphs(ctx, [i], w, { Rpx, s, lod: lodFor(Rpx) });
      });
    });
  }
}

// --- 2. landscape scene (map.js drawStatic on a synthetic world) ----------------------------------------------------

function sceneWorld() {
  const cols = 26, rows = 16;
  // populations on NZ scale: an Auckland-sized city, a regional centre, the capital and a small town
  const cityCells = new Map([[11 * cols + 8, 1.6e6], [8 * cols + 14, 9e4], [12 * cols + 19, 4.2e5], [4 * cols + 9, 1.2e4]]);
  const lake = new Set([6 * cols + 10, 6 * cols + 11, 7 * cols + 10, 5 * cols + 11]);
  const urban = new Set([10 * cols + 8, 11 * cols + 7, 11 * cols + 9, 12 * cols + 8, 12 * cols + 7, 11 * cols + 19, 12 * cols + 20]);
  const world = synthWorld(cols, rows, (c, r) => {
    const i = r * cols + c;
    if (c <= 3) return { owner: -1, water: 1, elev: -3600 + c * 900 };
    if (c === 4 || (c === 5 && (r < 4 || r > 13))) return { owner: -1, water: 2, elev: -60 };
    if (r <= 1) return { owner: 1, cover: c > 20 ? COVER.SCRUB : COVER.PASTURE, pct: { pasture: 60 }, relief: c > 20 ? 2 : 0, elev: c > 20 ? 1800 : 300 };
    if (lake.has(i)) return { owner: 0, water: 3, elev: -20 };
    const owner = c < 16 ? 0 : 1;
    const base = { owner, relief: 0, elev: 200 + c * 40 };
    if (urban.has(i)) return { ...base, cover: COVER.URBAN, pct: { developed: 70, grass: 20 } };
    if (cityCells.has(i)) return { ...base, cover: COVER.URBAN, pct: { developed: 80 } };
    if (c <= 6) return { ...base, cover: COVER.WETLAND, pct: { wetland: 70, forest: 20 } };
    if (c <= 8) return { ...base, cover: COVER.CROP, pct: { crop: 80 } };
    if (c === 9) return { ...base, cover: COVER.PASTURE, pct: { pasture: 70, forest: 20 } };
    if (c <= 11) return { ...base, cover: r % 3 ? COVER.DECIDUOUS : COVER.MIXED, pct: { forest: 85 } };
    if (c <= 13) return { ...base, cover: COVER.GRASS, pct: { grass: 80 } };
    if (c <= 15) return { ...base, cover: COVER.SCRUB, pct: { shrub: 80 }, elev: 900 };
    if (c <= 17) return { ...base, cover: r % 4 ? COVER.SCRUB : COVER.BARREN, pct: { shrub: 50 }, relief: r % 2, elev: 1200 };
    if (c <= 21) return { ...base, cover: COVER.EVERGREEN, pct: { forest: 85 }, relief: c >= 20 ? 1 : 0, elev: 1400 + (c - 18) * 200 };
    if (c <= 23) return { ...base, cover: COVER.EVERGREEN, pct: { forest: 50 }, relief: 2, elev: 2300 };
    return { ...base, cover: r < 8 ? COVER.ICE : COVER.BARREN, relief: 3, elev: 3400 };
  });
  const g = { W: Math.sqrt(3) * R, H: 1.5 * R };
  const at = (c, r) => [g.W * (c + 0.5 * (r & 1)), g.H * r];
  world.rivers = [
    { name: "Big River", rank: 2, pts: [...at(22.6, 2), ...at(20, 4.2), ...at(17, 5.6), ...at(14, 6.4), ...at(11.5, 6.4)] },
    { name: "Outflow", rank: 3, pts: [...at(10, 7.4), ...at(8.4, 8.8), ...at(6.5, 9.4), ...at(4.6, 9.8)] },
    { name: "Creek", rank: 6, pts: [...at(16.4, 12.6), ...at(14, 11), ...at(13, 8.6)] },
  ];
  const cities = [...cityCells].map(([cell, population], k) => ({
    id: `900${k}`, name: ["Harbour City", "Midtown", "Capital", "Pinefield"][k], cell, population, capital: k === 2,
  }));
  const w = prepareWorld(world, cities);
  applyLens(w, null);
  return w;
}

function renderScene() {
  const sec = section("scene", "Landscape",
    "A synthetic map drawn by <code>render/map.js drawStatic()</code> exactly as the app draws the real one: ocean, coast, a lake, " +
    "rivers, two regions with their border bands, high country in the north, urban fringe and four cities on NZ scale " +
    "(1.6m, 420k (the capital), 90k and 12k people). " +
    "Edge fog is off.");
  const w = sceneWorld();
  const W = w.raw.width, H = w.raw.height;
  for (const Rpx of TIERS) {
    const s = Rpx / R;
    // The close tier shows the middle of the scene only.
    const crop = Rpx >= 44 ? { x0: W * 0.18, y0: H * 0.18, x1: W * 0.68, y1: H * 0.92 } : { x0: 0, y0: 0, x1: W, y1: H };
    const cssW = Math.ceil((crop.x1 - crop.x0) * s), cssH = Math.ceil((crop.y1 - crop.y0) * s);
    const ctx = makeCanvas(tierBlock(sec, tierName(Rpx), Rpx >= 44 ? "centre crop" : ""), cssW, cssH);
    drawStatic(ctx, { ...crop, s, dpr: DPR, cssW, cssH }, w, { lens: null, showResources: false, edgeFog: false, labels: true });
    if (opts.outline) {
      ctx.setTransform(DPR * s, 0, 0, DPR * s, -crop.x0 * DPR * s, -crop.y0 * DPR * s);
      ctx.beginPath();
      for (let i = 0; i < w.grid.size; i++) {
        const x = w.grid.cx(i), y = w.grid.cy(i);
        ctx.moveTo(x + w.grid.corners[0][0], y + w.grid.corners[0][1]);
        for (let k = 1; k < 6; k++) ctx.lineTo(x + w.grid.corners[k][0], y + w.grid.corners[k][1]);
        ctx.closePath();
      }
      ctx.strokeStyle = "rgba(255,240,200,.35)";
      ctx.lineWidth = 1 / s;
      ctx.stroke();
    }
  }
}

// --- 3. city tiles ------------------------------------------------------------------------------------------------

function renderCities() {
  const sec = section("cities", "City tiles",
    "<code>render/art/city.js drawCityTile()</code> on a grassland hex, by population (NZ urban areas run from about " +
    "5,700 to 1.6 million people), plus the capital. " +
    "At small zoom a city is a dot (<code>cityIsDot</code>) or hidden (<code>cityTileVisible</code>).");
  // One population per size class (render/art/city.js cityClass), labelled with the class.
  const pops = [6e3, 2.5e4, 1.2e5, 5e5, 1.6e6];
  const specs = pops.map((p, k) => ({ id: `c${k}`, name: `${p}`, population: p, capital: false, label: `${cityClass(p).id} · ${fmtPop(p)}` }));
  specs.push({ id: "cap", name: "Capital", population: 4.2e5, capital: true, label: `Capital (${fmtPop(4.2e5)})` });
  const grass = "rgb(150,170,92)";
  for (const Rpx of TIERS) {
    const s = Rpx / R;
    const colW = Math.max(Math.sqrt(3) * Rpx + 40, 110), rowH = Math.max(2 * Rpx + 34, 60);
    const cssW = colW * specs.length + 10, cssH = rowH + 26;
    const ctx = makeCanvas(tierBlock(sec, tierName(Rpx)), cssW, cssH);
    specs.forEach((city, k) => {
      const px = colW * (k + 0.5), py = 22 + rowH / 2;
      text(ctx, city.label, px, 10, { color: dimColor() });
      // A plain land hex under the city (world units around (0, 0)).
      worldAt(ctx, px, py, 0, 0, s);
      ctx.beginPath();
      for (let j = 0; j < 6; j++) {
        const a = ((60 * j - 30) * Math.PI) / 180;
        const x = R * Math.cos(a), y = R * Math.sin(a);
        j ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
      }
      ctx.closePath();
      ctx.fillStyle = grass;
      ctx.fill();
      ctx.strokeStyle = opts.outline ? "rgba(255,240,200,.5)" : "rgba(0,0,0,.2)";
      ctx.lineWidth = 1 / s;
      ctx.stroke();
      if (!cityTileVisible(city, Rpx)) {
        text(ctx, "hidden", px, py, { color: "rgba(30,20,10,.7)" });
        return;
      }
      worldAt(ctx, px, py, 0, 0, s);
      drawCityTile(ctx, city, 0, 0, R, { Rpx, s, lod: lodFor(Rpx), regionColor: REGION_PALETTE[k % REGION_PALETTE.length], seed: 1000 + k * 37 });
      if (opts.lodLabels) text(ctx, cityIsDot(city, Rpx) ? "dot" : "tile", px, py + rowH / 2 - 2, { color: dimColor(), font: "10px -apple-system, system-ui, sans-serif" });
    });
  }
}

const fmtPop = (p) => (p >= 1e6 ? `${p / 1e6}m` : `${p / 1e3}k`);

// --- 4. water ----------------------------------------------------------------------------------------------------

function renderWater() {
  const sec = section("water", "Water",
    "Water tiles (deep ocean, ocean, coast, lake) with the wave texture and <code>drawWaterGlyphs()</code> from " +
    "<code>render/art/water.js</code>, and rivers by rank (1 = biggest) over land. Coast foam is visible in the landscape above.");
  const kinds = [
    { name: "Deep ocean", water: 1, elev: -4000 }, { name: "Ocean", water: 1, elev: -900 },
    { name: "Coast", water: 2, elev: -60 }, { name: "Lake", water: 3, elev: -20 }, { name: "Land", water: 0, elev: 200 },
  ];
  const world = synthWorld(kinds.length, 1, (c) => {
    const k = kinds[c];
    return k.water ? { owner: -1, water: k.water, elev: k.elev } : { owner: 0, cover: COVER.GRASS, elev: k.elev, pct: { grass: 80 } };
  }, { regions: 1 });
  const w = prepareWorld(world, []);
  w.shadeK.fill(0);
  w.terrainColors = terrainColors(w);
  applyLens(w, null);
  const { grid } = w;
  for (const Rpx of TIERS) {
    const s = Rpx / R;
    const colW = Math.max(Math.sqrt(3) * Rpx + 30, 100), rowH = Math.max(2 * Rpx + 26, 50);
    const riverW = Math.max(240, 8 * Rpx);
    const cssW = colW * kinds.length + riverW + 30, cssH = rowH + 26;
    const ctx = makeCanvas(tierBlock(sec, tierName(Rpx)), cssW, cssH);
    kinds.forEach((k, c) => {
      const px = colW * (c + 0.5), py = 22 + rowH / 2;
      text(ctx, k.name, px, 10, { color: dimColor() });
      const i = c;
      worldAt(ctx, px, py, grid.cx(i), grid.cy(i), s);
      hexPathAt(ctx, grid, i);
      ctx.fillStyle = w.colors[i];
      ctx.fill();
      if (k.water) {
        ctx.save();
        ctx.clip();
        // The texture is screen-space: give it a viewport whose origin puts this hex where it is on the canvas.
        const vp = { x0: grid.cx(i) - px / s, y0: grid.cy(i) - py / s, s, dpr: DPR };
        drawOceanTexture(ctx, vp);
        ctx.restore();
        worldAt(ctx, px, py, grid.cx(i), grid.cy(i), s);
        drawWaterGlyphs(ctx, [i], w, { Rpx, s, lod: lodFor(Rpx) });
      }
      if (opts.outline) {
        worldAt(ctx, px, py, grid.cx(i), grid.cy(i), s);
        hexPathAt(ctx, grid, i);
        ctx.strokeStyle = "rgba(255,240,200,.5)";
        ctx.lineWidth = 1 / s;
        ctx.stroke();
      }
    });
    // Rivers by rank on a land strip.
    const x0 = colW * kinds.length + 20, y0 = 22, h = rowH;
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    ctx.fillStyle = w.colors[kinds.length - 1];
    ctx.fillRect(x0, y0, riverW, h);
    text(ctx, "Rivers, rank 1 · 3 · 5 · 8", x0 + riverW / 2, 10, { color: dimColor() });
    const ranks = [1, 3, 5, 8];
    const fake = {
      raw: {
        rivers: ranks.map((rank, k) => {
          const ry = (y0 + (h * (k + 0.6)) / (ranks.length + 0.2)) / s;
          const pts = [];
          for (let t = 0; t <= 12; t++) pts.push((x0 + 6 + (t / 12) * (riverW - 12)) / s, ry + Math.sin(t * 0.9 + k) * (h * 0.06) / s);
          return { name: `rank ${rank}`, rank, pts };
        }),
      },
    };
    ctx.setTransform(DPR * s, 0, 0, DPR * s, 0, 0);
    drawRivers(ctx, fake, { s, Rpx, lod: lodFor(Rpx), lens: false });
  }
}

// --- 5. icons ------------------------------------------------------------------------------------------------------

function renderIcons() {
  // Inherited icons nzciv's own data never asks for by these ids (l-poverty is drawn as its alias l-deprivation) stay
  // in icons.js but are left out of the gallery.
  const UNUSED = new Set(["l-veterans", "l-poverty"]);
  const ids = ICON_IDS.filter((id) => !(id in ALIASES) && !UNUSED.has(id)).sort();
  const sec = section("icons", `Icons (${ids.length})`,
    "Every icon in <code>icons.js</code> as drawn on the map by <code>drawIcon()</code>: medallions at 14, 20 and 32 px, then the bare glyph at 32 px. " +
    "Aliases are left out.");
  const cellW = 150, cellH = 64, perRow = Math.max(1, Math.floor((Math.min(window.innerWidth, 1800) - 60) / cellW));
  const rows = Math.ceil(ids.length / perRow);
  const ctx = makeCanvas(sec, cellW * perRow + 10, rows * cellH + 10);
  ids.forEach((id, k) => {
    const x = (k % perRow) * cellW + 8, y = Math.floor(k / perRow) * cellH + 6;
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    let cx = x + 10;
    for (const size of [14, 20, 32]) {
      drawIcon(ctx, id, cx, y + 22, size);
      cx += size + 8;
    }
    drawIcon(ctx, id, cx + 12, y + 22, 32, { medallion: false, color: "#f8f0d8" });
    text(ctx, id, x + cellW / 2 - 8, y + 50, { color: dimColor(), font: "10.5px ui-monospace, Menlo, monospace" });
  });
  // Resource medallions with the value-pip ring (map.js passes 1–5 pips from the site's size within its type).
  const pipIds = ["r-nuclear", "r-wind", "r-solar", "r-coal_mine", "r-oil"].filter((id) => ICON_IDS.includes(id));
  if (pipIds.length) {
    const c2 = makeCanvas(tierBlock(sec, "value pips (1–5) at 24 px"), 5 * 44 * pipIds.length / 2 + 40, 6 + 40 * Math.ceil(pipIds.length / 2));
    c2.setTransform(DPR, 0, 0, DPR, 0, 0);
    pipIds.forEach((id, k) => {
      for (let p = 1; p <= 5; p++) drawIcon(c2, id, 24 + ((k % 2) * 5 + p - 1) * 44, 24 + Math.floor(k / 2) * 40, 24, { pips: p });
    });
  }
}

// --- 6. banners ----------------------------------------------------------------------------------------------------

async function renderBanners() {
  const sec = section("banners", "City banners",
    "<code>render/banners.js drawBanners()</code> with real urban areas: short and long names, with and without a growth figure, " +
    "the capital and a selected city; first as seen zoomed out (name plate), then zoomed in (with the yield strip).");
  let cities, nation;
  try {
    [cities, nation] = await Promise.all(["cities", "nation"].map((n) => fetch(`../data/${n}.json`).then((r) => {
      if (!r.ok) throw new Error(`data/${n}.json: HTTP ${r.status}`);
      return r.json();
    })));
  } catch (err) {
    sec.insertAdjacentHTML("beforeend", `<p class="err">Could not load the data for the banners (${err.message}).</p>`);
    return;
  }
  const big = cities.filter((c) => c.population >= 1e5 && c.cell != null);
  if (!big.length) {
    sec.insertAdjacentHTML("beforeend", `<p class="err">No urban areas of 100,000+ people in this data build (data/cities.json).</p>`);
    return;
  }
  const byLen = [...big].sort((a, b) => a.name.length - b.name.length);
  const pick = [
    { c: byLen[0], note: "short name" },
    { c: byLen[byLen.length - 1], note: "long name" },
    { c: big.find((c) => Number.isFinite(c.growth) && c.growth > 0.05) || big[3], note: "fast growth" },
    { c: big.find((c) => Number.isFinite(c.growth) && c.growth < 0) || big[5], note: "shrinking" },
    { c: { ...big[1], id: `${big[1].id}-nogrowth`, growth: null }, note: "no growth data" },
    { c: cities.find((c) => c.capital), note: "capital" }, // Wellington (FUA 1004)
    { c: big[0], note: "selected", selected: true },
  ].filter((p) => p.c);
  for (const Rpx of [6, 16, 30]) {
    const colW = Rpx > 24 ? 300 : Rpx < 8 ? 200 : 250, rowH = Rpx > 24 ? 92 : 70;
    const perRow = Math.max(1, Math.floor((Math.min(window.innerWidth, 1800) - 60) / colW));
    const rows = Math.ceil(pick.length / perRow);
    const cssW = colW * Math.min(perRow, pick.length) + 10, cssH = rows * rowH + 10;
    const ctx = makeCanvas(tierBlock(sec, Rpx > 24 ? "zoomed in (R 30px)" : Rpx < 8 ? "zoomed out (R 6px, compact plates)" : "region view (R 16px)"), cssW, cssH);
    // A fake world/camera: city k sits at "cell" k, whose centre is where its banner should stand.
    const pos = pick.map((p, k) => [colW * ((k % perRow) + 0.5), Math.floor(k / perRow) * rowH + rowH - 18]);
    const list = pick.map((p, k) => ({ ...p.c, cell: k, population: Math.max(p.c.population, 1e5) }));
    const w = {
      grid: { R: Rpx, cx: (i) => pos[i][0], cy: (i) => pos[i][1] },
      raw: { owner: pick.map((_, k) => k % REGION_PALETTE.length) },
      regionColor: REGION_PALETTE, dim: null,
    };
    const cam = { scale: 1, w: cssW, h: cssH, toScreen: (x, y) => [x, y] };
    const selected = list.find((c, k) => pick[k].selected) || null;
    const order = [...list].sort((a, b) => b.population - a.population);
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    drawBanners(ctx, cam, w, { cities: order, selectedCity: selected }, nation.yields, nation);
    pick.forEach((p, k) => {
      text(ctx, p.note, pos[k][0], pos[k][1] + 6, { color: dimColor(), font: "10.5px -apple-system, system-ui, sans-serif" });
    });
  }
}

// --- 7. map layers (tile improvements, defence, wonders, trade) ------------------------------------------------------

// Synthetic map-layer data on the landscape scene (docs/DATA_CONTRACTS.md v3 shapes), drawn through the real layer
// factories (ext/layers/layers.js), so the gallery shows exactly what the app draws: a motorway and state highways,
// rail (shifted beside a road where they share links), a ferry over the water, ports, airports, defence sites with
// training ground, a national park with protected land, a Great Walk, a university, a heritage landmark and trade arcs.
function sceneLayerData(w) {
  const { grid } = w;
  const cols = grid.cols;
  const at = (r, c) => r * cols + c;
  const walk = (start, dirs) => {
    const cells = [start];
    for (const d of dirs) cells.push(grid.neighbour(cells[cells.length - 1], d));
    return cells.filter((c) => c >= 0);
  };
  const links = (cells, cls, name) => cells.slice(1).map((b, k) => {
    const a = cells[k];
    return a < b ? [a, b, cls, name] : [b, a, cls, name];
  });
  // road classes: 0 motorway, 1 state highway, 2 ferry; rail tiers: 0 main, 1 secondary, 2 ferry
  const ferry = walk(at(11, 5), [3, 3, 4, 3]); // from the harbour out over the coast and ocean hexes
  const roads = [
    ...links(walk(at(11, 5), Array(18).fill(0)), 0, "SH1"),
    ...links(walk(at(11, 8), [5, 5, 4, 5, 5, 4, 5]), 1, "SH2"),
    ...links(walk(at(14, 6), [0, 0, 5, 0, 0, 0, 1, 0, 0, 0, 0, 5, 0, 0]), 1, "SH3"),
    ...links(ferry, 2, null),
  ];
  const rail = [
    ...links(walk(at(9, 5), [0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 0, 5, 5, 0, 0]), 0, "NIMT"),
    ...links(walk(at(11, 12), [0, 0, 0, 0]), 0, "NIMT"),
    ...links(walk(at(8, 14), [1, 1, 0, 1, 1]), 1, null),
    ...links(ferry, 2, null),
  ];
  const site = (cell, o) => ({ cell, x: grid.cx(cell), y: grid.cy(cell), region: "ALP", ta: null, fua: null, ...o });
  const infrastructure = {
    road_classes: [{ id: "motorway", name: "Motorway" }, { id: "state_highway", name: "State highway" }, { id: "ferry", name: "Ferry" }],
    rail_tiers: [{ id: "main", name: "Main line" }, { id: "secondary", name: "Secondary line" }, { id: "ferry", name: "Rail ferry" }],
    hubs: { international: "International airport", regional: "Regional airport" },
    roads, rail,
    ports: [
      site(at(11, 5), { id: "p1", name: "Port of Harbour City", type: "coastal", rank: 1, tonnes: 2.5e7, year: 2024 }),
      site(at(8, 10), { id: "p2", name: "Lake Port", type: "coastal", rank: 6, tonnes: 3e6, year: 2024 }),
      site(at(6, 14), { id: "p3", name: "River Landing", type: "coastal", rank: null, tonnes: null, year: null }),
    ],
    airports: [
      site(at(12, 9), { id: "AAA", name: "Harbour City Airport", hub: "international", passengers: 1.8e7, approx: true, year: 2024 }),
      site(at(8, 15), { id: "BBB", name: "Midtown Airport", hub: "regional", passengers: 1.2e6, approx: true, year: 2024 }),
      site(at(4, 10), { id: "CCC", name: "Pinefield Aerodrome", hub: null, passengers: null, year: 2024 }),
    ],
  };
  const inst = (cell, id, component, tier, o = {}) => site(cell, { id, name: id, component, tier, joint: false, curated: true, area_km2: null, cells: null, ...o });
  const defence = {
    components: [{ id: "army", name: "Army" }, { id: "navy", name: "Navy" }, { id: "air_force", name: "Air Force" }, { id: "joint", name: "Joint" }],
    installations: [
      inst(at(5, 20), "Alpha Military Camp", "army", "major", { area_km2: 600,
        cells: [at(4, 20), at(4, 21), at(5, 20), at(5, 21), at(5, 22), at(6, 21), at(6, 22)] }),
      inst(at(10, 5), "Naval Base Harbour", "navy", "major"),
      inst(at(6, 18), "Air Force Base Beta", "air_force", "major"),
      inst(at(14, 9), "Gamma Camp", "army", "base"),
      inst(at(9, 20), "Joint Headquarters", "joint", "site", { joint: true }),
    ],
  };
  const wonders = {
    rules: [], wonders: [
      site(at(3, 23), { id: "doc-1", name: "Snowcap National Park", short: "Snowcap", kind: "natural", rule: "national_park", rank: 1,
        metrics: { area_km2: 1200 }, cells: [at(2, 23), at(3, 22), at(3, 23), at(4, 23), at(3, 24)] }),
      site(at(7, 22), { id: "gw-ridge", name: "Ridge Track", short: "Ridge Track", kind: "recreation", rule: "great_walk", rank: 1, metrics: { bednights: 9e4 } }),
      site(at(12, 19), { id: "uni-capital", name: "University of the Capital", short: "Capital U.", kind: "university", rule: "university", rank: 4, metrics: {} }),
      site(at(9, 12), { id: "hnz-1", name: "Old Memorial", short: "Old Memorial", kind: "landmark", rule: "heritage", rank: 2, metrics: { listno: 1, category: 1 }, curated: true }),
    ],
  };
  const trade = {
    zones: [], routes: [
      { a: "ALP", b: "BET", rank: 1, tonnes_k: 9000, value_mnzd: null, top_mode: "road", path: [at(11, 8), at(12, 19)] },
      { a: "GAM", b: "BET", rank: 2, tonnes_k: 4000, value_mnzd: null, top_mode: "rail", path: [at(4, 9), at(12, 19)] },
      { a: "DEL", b: "ALP", rank: 3, tonnes_k: 2500, value_mnzd: null, top_mode: "coastal", path: [at(8, 14), at(13, 6)] },
    ],
  };
  return { infrastructure, defence, wonders, trade };
}

function renderLayers() {
  const sec = section("layers", "Map layers",
    "The static map layers (<code>ext/layers/layers.js</code> over <code>render/art/improvements.js</code> and " +
    "<code>render/art/sites.js</code>) on the synthetic landscape with made-up data: a motorway (SH1), state highways, " +
    "rail (main and secondary; beside the road where they share links), a road and rail ferry over the water, ports, " +
    "airports, defence sites by component with training ground (red hatching), a national park with protected land, " +
    "a Great Walk, a university and a heritage landmark with plaques, and three trade arcs (road, rail, coastal). " +
    "Each layer's zoom gate is in <code>ext/layers</code> (hex radius in css px).");
  const w = sceneWorld();
  const model = createModel(w);
  for (const [name, data] of Object.entries(sceneLayerData(w))) model.setData(name, data);
  const on = { roads: true, rail: true, hubs: true, defence: true, wonders: true, trade: true };
  const layers = makeLayers(model, on);
  const W = w.raw.width, H = w.raw.height;
  for (const Rpx of TIERS) {
    const s = Rpx / R;
    const crop = Rpx >= 44 ? { x0: W * 0.12, y0: H * 0.3, x1: W * 0.62, y1: H * 0.98 } : { x0: 0, y0: 0, x1: W, y1: H };
    const cssW = Math.ceil((crop.x1 - crop.x0) * s), cssH = Math.ceil((crop.y1 - crop.y0) * s);
    const ctx = makeCanvas(tierBlock(sec, tierName(Rpx), Rpx >= 44 ? "centre crop" : ""), cssW, cssH);
    const T = {};
    drawStatic(ctx, { ...crop, s, dpr: DPR, cssW, cssH }, w, { lens: null, showResources: false, edgeFog: false, labels: true, layers, timings: T });
    const ms = Object.entries(T).filter(([k]) => k.startsWith("layer:")).map(([k, v]) => `${k.slice(6)} ${v.toFixed(1)}`).join(" · ");
    ctx.canvas.title = `layer ms (first paint, includes sprite painting): ${ms}`;
  }
}

function renderSites() {
  const sec = section("sites", "Sites",
    "Every site glyph at the zoom tiers, at the size the map uses (<code>ext/layers/model.js SITE_RULES</code>): " +
    "defence sites by component and tier (<code>render/art/sites.js drawFort</code>; a gold ring = joint, greyed = not " +
    "active), wonders by kind and motif (each wonder's motif is set by its id or name; gold star = top three of its rule), " +
    "ports by tonnage tier, airports by hub class (international, regional, other), trade-route markers by mode, and plaques.");
  const grass = "rgb(150,170,92)";
  const fortItems = ["army", "navy", "air_force", "joint"].flatMap((c) => ["major", "base"].map((t) => ({ label: `${c.replace("_", " ")} ${t}`, kind: "fort", f: fortKind(c), tier: t })));
  const groups = [
    { name: "Defence sites", items: [
      ...fortItems,
      { label: "navy inland", kind: "fort", f: fortKind("navy"), tier: "base", coastal: false },
      { label: "army site", kind: "fort", f: fortKind("army"), tier: "site" },
      { label: "joint", kind: "fort", f: fortKind("army"), tier: "major", joint: true },
      { label: "not active", kind: "fort", f: fortKind("air_force"), tier: "base", muted: true },
    ] },
    { name: "Wonders", items: [
      // every motif once, under the kind that uses it on the map (ext/layers/model.js wonderMotif)
      ...Object.entries(WONDER_MOTIFS).flatMap(([k, motifs]) =>
        motifs.filter((mo) => k !== "natural" || !["obelisk"].includes(mo)).filter((mo) => k !== "landmark" || !["dam", "obelisk"].includes(mo))
          .map((mo, j) => ({ label: MOTIF_LABELS[mo] || mo, kind: "wonder", w: k, motif: mo, rank: j === 0 ? 1 : 9 }))),
    ] },
    { name: "Ports & airports", items: [
      ...[0, 1, 2].map((t) => ({ label: `port tier ${t}`, kind: "port", tier: t, type: "coastal" })),
      ...["international", "regional", null].map((h) => ({ label: `airport ${h || "other"}`, kind: "airport", tier: airportTier({ hub: h }) })),
      ...Object.entries(MODE_STYLE).map(([id, st]) => ({ label: `marker ${st.label || id}`, kind: "marker", mk: st.marker, color: st.color })),
    ] },
  ];
  for (const Rpx of TIERS) {
    const block = tierBlock(sec, tierName(Rpx));
    for (const grp of groups) {
      const colW = Math.max(Math.sqrt(3) * Rpx + 26, 124), rowH = Math.max(2.2 * Rpx + 30, 62);
      const perRow = Math.max(1, Math.floor((Math.min(window.innerWidth, 1800) - 60) / colW));
      const rows = Math.ceil(grp.items.length / perRow);
      const ctx = makeCanvas(block, colW * Math.min(perRow, grp.items.length) + 10, rows * rowH + 8);
      const s = Rpx / R;
      grp.items.forEach((it, k) => {
        const px = colW * ((k % perRow) + 0.5), py = Math.floor(k / perRow) * rowH + rowH / 2 + 2;
        worldAt(ctx, px, py, 0, 0, s);
        ctx.beginPath();
        for (let j = 0; j < 6; j++) {
          const a = ((60 * j - 30) * Math.PI) / 180;
          j ? ctx.lineTo(R * Math.cos(a), R * Math.sin(a)) : ctx.moveTo(R * Math.cos(a), R * Math.sin(a));
        }
        ctx.closePath();
        ctx.fillStyle = grass;
        ctx.fill();
        ctx.strokeStyle = "rgba(0,0,0,.2)";
        ctx.lineWidth = 1 / s;
        ctx.stroke();
        let px2 = 0;
        if (it.kind === "fort") {
          px2 = SITE_RULES.fort.size(it.tier, Rpx);
          drawFort(ctx, it.f, 0, 0, px2 / s, { tier: it.tier, joint: it.joint, muted: it.muted, coastal: it.coastal !== false, airfield: !!it.airfield });
        } else if (it.kind === "wonder") {
          px2 = SITE_RULES.wonder.size(it.rank, Rpx);
          drawWonder(ctx, it.w, 0, 0, px2 / s, { motif: it.motif, rank: it.rank });
        } else if (it.kind === "port") {
          px2 = SITE_RULES.port.size(it.tier, Rpx);
          drawPort(ctx, 0, 0, px2 / s, { tier: it.tier, type: it.type });
        } else if (it.kind === "airport") {
          px2 = SITE_RULES.airport.size(it.tier, Rpx);
          drawAirport(ctx, 0, 0, px2 / s, { tier: it.tier });
        } else {
          ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
          drawTradeMarker(ctx, it.mk, px, py, 16, it.color);
        }
        text(ctx, it.label, px, py + rowH / 2 - 7, { color: dimColor(), font: "10px -apple-system, system-ui, sans-serif" });
      });
    }
  }
  // plaques
  const ctx = makeCanvas(tierBlock(sec, "Plaques", "drawPlaque at scale 1 and 1.2"), 640, 60);
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  drawPlaque(ctx, "Fiordland", 90, 8, { kind: "natural" });
  drawPlaque(ctx, "University of Otago", 250, 8, { kind: "university", scale: 1.2 });
  drawPlaque(ctx, "Old St Paul's", 430, 8, { kind: "landmark" });
  drawPlaque(ctx, "Linton", 570, 8, { kind: "fort" });
}

function renderCitizens() {
  const sec = section("citizens", "Citizens",
    "<code>render/art/people.js</code>: every citizen kind of citizens.json, by row, drawn by <code>drawCitizen()</code> on canvas at " +
    "16, 24, 40 and 64 px (one neutral skin tone for every figure), then five variants (hair colour and a slight clothing shade only), greyed (<code>dim</code>) and on a disk; the last line is the HTML " +
    "version (<code>citizenSVG()</code>) at 28 px.");
  for (const [row, kinds] of Object.entries(CITIZEN_ROWS)) {
    const block = tierBlock(sec, row);
    const sizes = [16, 24, 40, 64];
    const colW = 210, rowH = 86;
    const perRow = Math.max(1, Math.floor((Math.min(window.innerWidth, 1800) - 60) / colW));
    const rows = Math.ceil(kinds.length / perRow);
    const ctx = makeCanvas(block, colW * Math.min(perRow, kinds.length) + 10, rows * rowH + 6);
    kinds.forEach((kind, k) => {
      const x0 = (k % perRow) * colW + 8, y0 = Math.floor(k / perRow) * rowH + 4;
      ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
      let x = x0;
      for (const sz of sizes) {
        drawCitizen(ctx, kind, x + sz / 2, y0 + 66 - sz / 2, sz);
        x += sz + 4;
      }
      text(ctx, CITIZEN_KINDS[kind].label, x0, y0 + 76, { color: dimColor(), align: "left", font: "10.5px -apple-system, system-ui, sans-serif" });
    });
    // variants, dim and disk
    const c2 = makeCanvas(block, kinds.length * 7 * 30 + 20, 40);
    c2.setTransform(DPR, 0, 0, DPR, 0, 0);
    kinds.forEach((kind, k) => {
      const bx = 12 + k * 7 * 30;
      for (let v = 0; v < 5; v++) drawCitizen(c2, kind, bx + v * 26, 20, 26, { variant: v });
      drawCitizen(c2, kind, bx + 5 * 26 + 4, 20, 26, { variant: 1, dim: true });
      drawCitizen(c2, kind, bx + 6 * 26 + 8, 20, 26, { variant: 2, disk: "#2c3a4a" });
    });
    const html = document.createElement("div");
    html.className = "scroll";
    html.style.cssText = "display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:4px";
    html.innerHTML = kinds.map((kind, k) => citizenSVG(kind, { size: 28, title: CITIZEN_KINDS[kind].label })).join("");
    block.appendChild(html);
  }
}

// --- go ------------------------------------------------------------------------------------------------------------

async function renderAll() {
  const main = document.getElementById("gallery");
  main.innerHTML = '<p class="muted" id="status">Rendering…</p>';
  const t0 = performance.now();
  const steps = [renderPlaces, renderTerrain, renderScene, renderCities, renderWater, renderLayers, renderSites, renderCitizens, renderIcons, renderBanners];
  for (const step of steps) {
    try {
      await step();
    } catch (err) {
      console.error(err);
      main.insertAdjacentHTML("beforeend", `<p class="err">${step.name} failed: ${String(err.message || err)}</p>`);
    }
  }
  const st = document.getElementById("status");
  const ts = terrainArtStats();
  const mb = ((ts.pixels || 0) * 4) / 1e6;
  if (st) st.textContent = `Rendered in ${Math.round(performance.now() - t0)} ms · device pixel ratio ${DPR} · terrain sprites: ${ts.count ?? "?"} (${mb.toFixed(1)} MB, ${Math.round(ts.painted || 0)} ms painting). Edit render/art/*.js or icons.js and press Reload art.`;
}

const bind = (id, fn) => document.getElementById(id)?.addEventListener("change", (e) => fn(e.target.checked));
bind("opt-outline", (v) => { opts.outline = v; renderAll(); });
bind("opt-light", (v) => { document.body.classList.toggle("light", v); renderAll(); });
bind("opt-lod", (v) => { opts.lodLabels = v; renderAll(); });
document.getElementById("btn-reload")?.addEventListener("click", () => location.reload());
renderAll();
