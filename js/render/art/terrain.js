// Land-tile art: a painterly texture over the flat tile colours, then per-cell "stamps" for land cover (native bush
// and pine plantation, farmland patchwork, pasture, tussock and meadow grass, mānuka scrub, marsh, suburbs, barren
// rock, ice) and relief (rolling hills, mountain ranges, snowy peaks and glaciers, volcanic cones, fiord walls),
// combined sensibly (bush-clad hills, plantation ridges, scree ranges...), with farm hints (vines, kiwifruit, dairy).
//
// Interface (used by render/map.js and web/dev/gallery.js):
//
//   drawTerrainGlyphs(ctx, cells, w, {Rpx, s, lod, bridges})
//     ctx    2D context in WORLD transform (1 unit = 1 km; s css px per km already applied, dpr included)
//     cells  iterable of cell indices to decorate (water cells are skipped; pass every visible cell)
//     w      prepared world (world.js prepareWorld) or anything with the same fields:
//              grid {R, cols, rows, size, cx(i), cy(i), corners, neighbour(i, d)}, cover[], relief[], water[],
//              pct? {forest[], ...}, raw.elev[], raw.owner[], raw.margin, raw.projection?, cityByCell: Map<cell, city>,
//              coverRGB? [id] → [r, g, b]
//     Rpx    hex radius in css px (grid.R * s)
//     s      css px per km
//     lod    "far" | "mid" | "near" | "close" (render/art/lod.js lodFor(Rpx)); optional
//     bridges  join relief across neighbouring hexes (default: on, except when `cells` is a single cell)
//
//   Cells under a full city tile are skipped (render/art/city.js draws them); a city drawn as a dot keeps its
//   relief. Foreign land (owner -2) is painted at 40% opacity ("fog of war").
//
// How it is drawn (fast enough to re-render the static layer on every zoom settle):
//   1. Texture: one world-anchored repeating pattern per texture family (grass strokes, canopy dapples, sand
//      ripples, rock speckle, marsh streaks, snow), filled through one Path2D of hexes per family.
//   2. Fields: cropland is one world-anchored patchwork pattern (big fields, furrows, windbreaks), so fields run on
//      across neighbouring hexes. Field sizes scale with R; each block of 56 R gets its own irregular direction
//      (usaciv squared the western US fields to the township-and-range survey; that rule is gone).
//   3. Stamps: every piece of art is a sprite (render/art/sprites.js) painted once per (kind, variant, zoom
//      bucket) in "R units" (1 unit = the hex radius) and blitted with drawImage. Ground-level stamps (pastures,
//      marsh pools, centre pivots) go first; upright stamps (trees, hills, mountains, houses) are then sorted by
//      their base line so nearer things overlap farther ones, also across cells.
//   Relief is composed per cell, not stamped once: 1–3 jittered, rescaled massifs or mounds, plus "bridge"
//   stamps on the edges shared with neighbours of the same relief so ranges run on across hexes. Wooded hills
//   are earthy mounds strung along the local ridge direction (the SW–NE axial ranges) with single trees on their
//   crests and flanks (bush with podocarps and tree ferns, beech up high, or even rows of pine); bare eastern ranges
//   are grey scree with tussock; snow follows the highest sample (elev_max) and the main divide south of 42.6° S
//   carries glacier tongues. Taranaki, Ruapehu, Ngauruhoe and Putauaki are each one big cone over their flank hexes;
//   Fiordland's ranges are sheer bush-clad walls with waterfalls. See "New Zealand art rules" below.
//   Sprites are never mirrored: the light always comes from the upper left, so variety comes from variants,
//   jitter, scale and composition instead.
//   LOD: far = texture, fields, mountains, hills and one clump per forest; mid = + marsh, suburbs, sparse scrub;
//   near = full composition, meadows; close = denser clusters, farmsteads, flowers. Sprite detail (furrows,
//   windows, cattails) also scales with the sprite's pixel size.
//   Everything is deterministic per cell (hash01(cell, salt)), so tiles never shimmer between renders.
//
// Geography: lon/lat come from world.json `projection` (web/js/geo.js, insets included). Worlds without one (the dev
// gallery) fall back to hash-based choices.
import { hash01 } from "../../hex.js";
import { COVER, SNOW_LINE_M } from "../../terrain.js";
import { FOREIGN } from "../../world.js";
import { makeProjection } from "../../geo.js";
import { css, mix, shade, parseHex } from "../../color.js";
import { cityIsDot, urbanSpill, SUBURB_ART } from "./city.js";
import { lodFor, atLeast } from "./lod.js";
import { bucketPx, deviceScale, getSprite, drawSprite, makePattern, wrapDraw, rng, spriteStats } from "./sprites.js";

/** Below this hex radius (css px) no terrain art is drawn at all (map.js checks it too). */
export const GLYPHS_MIN_RPX = 7;

/** Sprite cache counters, for profiling ({count, pixels, hits, misses, painted ms}). */
export const terrainArtStats = spriteStats;

const TAU = Math.PI * 2;
const FOREIGN_ALPHA = 0.4;
const C = parseHex;
const WARM = [255, 241, 196], COOL = [38, 52, 86];

// --- entry point -------------------------------------------------------------------------------------------------

export function drawTerrainGlyphs(ctx, cells, w, { Rpx, s, lod, bridges } = {}) {
  const R = w.grid.R;
  s = s ?? Rpx / R;
  Rpx = Rpx ?? R * s;
  lod = lod ?? lodFor(Rpx);
  const dev = deviceScale(ctx); // device px per km
  const dpr = dev / s || 1;
  const upx = bucketPx(R * dev, { min: 6, max: 256 });
  ctx.save();
  drawTextures(ctx, cells, w, s, dpr, lod, Rpx);
  drawFields(ctx, cells, w, s, dpr, lod, Rpx);
  const ground = [], upright = [];
  // Bridges join relief across neighbouring hexes; a lone specimen hex (the dev gallery) is drawn without them.
  bridges = bridges ?? !(Array.isArray(cells) && cells.length === 1);
  const env = { w, R, Rpx, lod, upx, bridges, ground: null, upright: null, memo: new Map() };
  const plans = planCache(w, `${lod}|${upx}|${Rpx}|${bridges}`);
  for (const i of cells) {
    let pl = plans.get(i);
    if (!pl) {
      env.ground = [];
      env.upright = [];
      planCell(env, i);
      pl = { g: env.ground.length ? env.ground : NONE, u: env.upright.length ? env.upright : NONE };
      plans.set(i, pl);
    }
    for (const st of pl.g) ground.push(st);
    for (const st of pl.u) upright.push(st);
  }
  upright.sort((a, b) => a.z - b.z);
  // Stamps wholly outside the canvas are skipped (the visible range includes a margin of cells).
  const vis = visibleBounds(ctx);
  let alpha = -1;
  for (const list of [ground, upright]) {
    for (const st of list) {
      const spr = st.spr, x0 = st.x + spr.x0 * st.k, y0 = st.y + spr.y0 * st.k;
      if (vis && (x0 > vis.x1 || y0 > vis.y1 || x0 + spr.w * st.k < vis.x0 || y0 + spr.h * st.k < vis.y0)) continue;
      if (st.a !== alpha) ctx.globalAlpha = alpha = st.a;
      drawSprite(ctx, spr, st.x, st.y, st.k);
    }
  }
  ctx.restore();
}

// Per-cell stamp plans depend only on the world, the cell and the zoom (lod, sprite bucket, Rpx for city tiles),
// so while the map pans at one zoom the static layer re-renders without re-planning the cells it has seen. A few
// zooms are kept (main.js warms sprites for the next zoom steps in idle time, which plans those too), least
// recently used first out, each capped at PLAN_CACHE_CELLS cells. Plans hold their sprites, so a palette change
// that clears the sprite cache (sprites.js clearSprites, unused today) would also need to clear this one.
const NONE = [];
const PLAN_CACHE_ZOOMS = 3, PLAN_CACHE_CELLS = 40000;
const planCaches = new WeakMap(); // world → Map<zoom key, Map<cell, {g, u}>> (Map order = recency)
function planCache(w, key) {
  let byKey = planCaches.get(w);
  if (!byKey) planCaches.set(w, (byKey = new Map()));
  let map = byKey.get(key);
  if (map) byKey.delete(key);
  if (!map || map.size > PLAN_CACHE_CELLS) map = new Map();
  byKey.set(key, map);
  while (byKey.size > PLAN_CACHE_ZOOMS) byKey.delete(byKey.keys().next().value);
  return map;
}

/** The canvas rectangle in ctx user units ({x0, y0, x1, y1}), or null when it cannot be worked out. */
function visibleBounds(ctx) {
  const cv = ctx.canvas;
  if (!cv || !(cv.width > 0) || !(cv.height > 0)) return null;
  const m = ctx.getTransform();
  if (!m.is2D || m.b || m.c) return null; // only plain scale + translate (the world transform)
  const inv = m.inverse();
  if (!Number.isFinite(inv.a) || !Number.isFinite(inv.d)) return null;
  const p = inv.transformPoint({ x: 0, y: 0 }), q = inv.transformPoint({ x: cv.width, y: cv.height });
  return { x0: Math.min(p.x, q.x), y0: Math.min(p.y, q.y), x1: Math.max(p.x, q.x), y1: Math.max(p.y, q.y) };
}

// --- 1. textures ---------------------------------------------------------------------------------------------------

const TEX_SIZE = 200; // css px per pattern tile
const TEX_ALPHA = { far: 0.55, mid: 0.8, near: 1, close: 1 };

function texFamily(w, i) {
  const cv = w.cover[i], rel = w.relief[i];
  if (cv === COVER.ICE) return "snow";
  const emax = w.raw.elev_max ? w.raw.elev_max[i] : w.raw.elev[i];
  if (rel >= 2) return rel === 3 || emax >= SNOW_LINE_M ? "snowrock" : "rock";
  switch (cv) {
    case COVER.DECIDUOUS: return "canopy";
    case COVER.EVERGREEN: case COVER.MIXED: return isBush(w, i) ? "bush" : "pine";
    case COVER.GRASS: return tussockLand(w, i) ? "tussock" : "grass";
    case COVER.SCRUB: return "sand";
    case COVER.WETLAND: return "marsh";
    case COVER.URBAN: return "grass";
    case COVER.BARREN: return "rock";
    case COVER.NONE: return w.raw.elev[i] > 1500 ? "rock" : "grass";
    default: return "grass";
  }
}

function drawTextures(ctx, cells, w, s, dpr, lod, Rpx) {
  const owner = w.raw.owner;
  const groups = new Map(); // family key → cells
  for (const i of cells) {
    if (w.water[i] || isFieldCell(w, i, Rpx)) continue; // fields are opaque: no texture under them
    const key = texFamily(w, i) + (owner[i] === FOREIGN ? "|f" : "");
    let list = groups.get(key);
    if (!list) groups.set(key, (list = []));
    list.push(i);
  }
  // Pattern pixels are device pixels at the nearest power-of-two zoom, so brush strokes keep roughly the same
  // screen size at every zoom while staying anchored to the ground.
  const sb = 2 ** Math.round(Math.log2(s));
  const m = new DOMMatrix([1 / (sb * dpr), 0, 0, 1 / (sb * dpr), 0, 0]);
  const base = TEX_ALPHA[lod] ?? 1;
  for (const [key, list] of groups) {
    const [fam, f] = key.split("|");
    // The LOD opacity is baked into the tile (see bakedAlpha), so the common case fills at globalAlpha 1.
    const pat = makePattern(ctx, `terrain-tex:${fam}@${base}`, TEX_SIZE, dpr, bakedAlpha(base, (g, size) => TEXTURES[fam](g, size)));
    pat.setTransform(m);
    ctx.globalAlpha = f ? FOREIGN_ALPHA : 1;
    ctx.fillStyle = pat;
    ctx.fill(hexRunsPath(w.grid, list));
  }
  ctx.globalAlpha = 1;
}

// Perf helpers for the big pattern fills (textures and fields), which dominate the static-layer cost at mid zoom.
// Both keep the output the same (within ±2 levels of 8-bit rounding):
//  - hexRunsPath outlines each horizontal run of neighbouring cells as one polygon instead of one hexagon per cell
//    (same union, a third fewer edges and far fewer contours for the rasterizer);
//  - bakedAlpha multiplies the tile's alpha by the LOD opacity once, since filling a complex path with a pattern at
//    globalAlpha < 1 is markedly slower in Chrome than at 1.

/** Path2D covering the hexes of `list`; consecutive same-row neighbours (i, i + 1, ...) become one polygon. */
function hexRunsPath(grid, list) {
  const K = grid.corners, cols = grid.cols, p = new Path2D();
  // Corners (pointy-top, y down): 0 upper right, 1 lower right, 2 bottom, 3 lower left, 4 upper left, 5 top.
  for (let a = 0; a < list.length; ) {
    let b = a;
    while (b + 1 < list.length && list[b + 1] === list[b] + 1 && list[b] % cols !== cols - 1) b++;
    let i = list[a];
    p.moveTo(grid.cx(i) + K[4][0], grid.cy(i) + K[4][1]);
    for (let k = a; k <= b; k++) {
      i = list[k];
      const x = grid.cx(i), y = grid.cy(i);
      p.lineTo(x + K[5][0], y + K[5][1]);
      p.lineTo(x + K[0][0], y + K[0][1]);
    }
    p.lineTo(grid.cx(i) + K[1][0], grid.cy(i) + K[1][1]);
    for (let k = b; k >= a; k--) {
      i = list[k];
      const x = grid.cx(i), y = grid.cy(i);
      p.lineTo(x + K[2][0], y + K[2][1]);
      p.lineTo(x + K[3][0], y + K[3][1]);
    }
    p.closePath();
    a = b + 1;
  }
  return p;
}

/** Wrap a pattern painter so the finished tile's alpha is multiplied by `a` (no-op for a = 1). */
function bakedAlpha(a, paint) {
  if (a >= 1) return paint;
  return (g, size) => {
    g.save();
    paint(g, size);
    g.restore();
    g.save();
    g.globalCompositeOperation = "destination-in";
    g.globalAlpha = 1;
    g.fillStyle = `rgba(0,0,0,${a})`;
    g.fillRect(-1, -1, size + 2, size + 2);
    g.restore();
  };
}

const TEXTURES = {
  grass(g, S) {
    const r = rng(11);
    blotches(g, S, r, 26, 10, 26, "rgba(255,250,210,.05)", "rgba(20,40,0,.05)");
    for (let k = 0; k < 260; k++) {
      const x = r() * S, y = r() * S, len = 3 + r() * 4, a = -1.1 + (r() - 0.5) * 0.7;
      g.strokeStyle = k % 2 ? "rgba(255,252,200,.13)" : "rgba(25,45,5,.13)";
      g.lineWidth = 0.9 + r() * 0.5;
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        g.moveTo(x + dx, y + dy);
        g.lineTo(x + dx + Math.cos(a) * len, y + dy + Math.sin(a) * len);
        g.stroke();
      });
    }
  },
  canopy(g, S) {
    const r = rng(23);
    blotches(g, S, r, 30, 8, 22, "rgba(200,230,120,.05)", "rgba(0,20,0,.07)");
    for (let k = 0; k < 170; k++) {
      const x = r() * S, y = r() * S, rr = 2 + r() * 3.5;
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        g.arc(x + dx, y + dy, rr, 0, TAU);
        g.fillStyle = "rgba(5,25,5,.13)";
        g.fill();
        g.beginPath();
        g.arc(x + dx - rr * 0.3, y + dy - rr * 0.35, rr * 0.55, 0, TAU);
        g.fillStyle = "rgba(220,240,150,.09)";
        g.fill();
      });
    }
  },
  // Native bush: a dense, uneven dapple of crowns of different sizes and greens, the odd fern star.
  bush(g, S) {
    const r = rng(29);
    blotches(g, S, r, 34, 8, 26, "rgba(190,220,120,.05)", "rgba(0,18,4,.09)");
    for (let k = 0; k < 210; k++) {
      const x = r() * S, y = r() * S, rr = 1.6 + r() * r() * 5;
      const lit = r() < 0.5;
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        g.arc(x + dx, y + dy, rr, 0, TAU);
        g.fillStyle = "rgba(4,22,6,.15)";
        g.fill();
        g.beginPath();
        g.arc(x + dx - rr * 0.3, y + dy - rr * 0.35, rr * 0.55, 0, TAU);
        g.fillStyle = lit ? "rgba(214,232,140,.1)" : "rgba(160,190,110,.06)";
        g.fill();
      });
    }
    for (let k = 0; k < 18; k++) {
      const x = r() * S, y = r() * S, rr = 2.5 + r() * 1.5;
      g.strokeStyle = "rgba(170,210,110,.18)";
      g.lineWidth = 0.8;
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        for (let a = 0; a < 6; a++) {
          g.moveTo(x + dx, y + dy);
          g.lineTo(x + dx + Math.cos(a * 1.05) * rr, y + dy + Math.sin(a * 1.05) * rr * 0.7);
        }
        g.stroke();
      });
    }
  },
  // Pine plantation: even rows of small dark crowns on a diagonal, the regular grain of a planted block.
  pine(g, S) {
    const r = rng(31);
    blotches(g, S, r, 14, 14, 30, "rgba(180,210,170,.035)", "rgba(0,16,12,.06)");
    const step = 6.25; // S / 32: the rows tile seamlessly
    for (let row = 0; row < S / step; row++) {
      for (let k = 0; k < S / step; k++) {
        const x = k * step + (row % 2) * step * 0.5 + (r() - 0.5) * 0.6, y = row * step + (r() - 0.5) * 0.6;
        wrapDraw(S, (dx, dy) => {
          g.beginPath();
          g.arc(x + dx, y + dy, 2.1, 0, TAU);
          g.fillStyle = "rgba(2,20,16,.16)";
          g.fill();
          g.beginPath();
          g.arc(x + dx - 0.6, y + dy - 0.7, 1, 0, TAU);
          g.fillStyle = "rgba(170,210,190,.09)";
          g.fill();
        });
      }
    }
  },
  // Tussock: long flowing golden strokes in loose bunches over the grass colour.
  tussock(g, S) {
    const r = rng(47);
    blotches(g, S, r, 24, 10, 28, "rgba(240,214,140,.09)", "rgba(70,60,20,.06)");
    for (let k = 0; k < 150; k++) {
      const x = r() * S, y = r() * S;
      for (let q = 0; q < 4; q++) {
        const a = -Math.PI / 2 + (q - 1.5) * 0.45 + (r() - 0.5) * 0.3, len = 3.5 + r() * 3;
        g.strokeStyle = q % 2 ? "rgba(236,208,128,.2)" : "rgba(120,100,40,.14)";
        g.lineWidth = 0.9;
        wrapDraw(S, (dx, dy) => {
          g.beginPath();
          g.moveTo(x + dx, y + dy);
          g.quadraticCurveTo(x + dx + Math.cos(a) * len * 0.6, y + dy + Math.sin(a) * len * 0.8, x + dx + Math.cos(a) * len, y + dy + Math.sin(a) * len * 0.5);
          g.stroke();
        });
      }
    }
  },
  sand(g, S) {
    const r = rng(37);
    blotches(g, S, r, 22, 12, 30, "rgba(255,240,200,.06)", "rgba(90,60,20,.05)");
    for (let k = 0; k < 70; k++) {
      const x = r() * S, y = r() * S, len = 9 + r() * 12;
      wrapDraw(S, (dx, dy) => {
        const X = x + dx, Y = y + dy;
        g.beginPath();
        g.moveTo(X - len, Y);
        g.quadraticCurveTo(X, Y - 4, X + len, Y);
        g.strokeStyle = "rgba(255,244,210,.16)";
        g.lineWidth = 1.1;
        g.stroke();
        g.beginPath();
        g.moveTo(X - len * 0.8, Y + 1.6);
        g.quadraticCurveTo(X, Y - 2.2, X + len * 0.8, Y + 1.6);
        g.strokeStyle = "rgba(110,70,25,.12)";
        g.lineWidth = 0.9;
        g.stroke();
      });
    }
    speckle(g, S, r, 220, "rgba(90,60,25,.16)", "rgba(255,245,215,.16)");
  },
  rock(g, S) {
    const r = rng(41);
    blotches(g, S, r, 26, 8, 24, "rgba(255,250,235,.05)", "rgba(30,20,10,.06)");
    speckle(g, S, r, 320, "rgba(40,30,20,.17)", "rgba(255,250,235,.15)");
    for (let k = 0; k < 16; k++) {
      let x = r() * S, y = r() * S;
      const pts = [[x, y]];
      for (let n = 0; n < 4; n++) pts.push([(x += (r() - 0.3) * 9), (y += (r() - 0.5) * 7)]);
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        pts.forEach(([px, py], n) => (n ? g.lineTo(px + dx, py + dy) : g.moveTo(px + dx, py + dy)));
        g.strokeStyle = "rgba(35,25,15,.12)";
        g.lineWidth = 0.8;
        g.stroke();
      });
    }
  },
  snowrock(g, S) {
    TEXTURES.rock(g, S);
    const r = rng(43);
    blotches(g, S, r, 18, 10, 24, "rgba(255,255,255,.08)", "rgba(80,100,140,.05)");
  },
  marsh(g, S) {
    const r = rng(53);
    blotches(g, S, r, 30, 8, 22, "rgba(170,210,200,.06)", "rgba(10,35,20,.08)");
    for (let k = 0; k < 120; k++) {
      const x = r() * S, y = r() * S, len = 4 + r() * 9;
      g.strokeStyle = k % 3 ? "rgba(185,225,230,.12)" : "rgba(15,40,25,.14)";
      g.lineWidth = 1;
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        g.moveTo(x + dx, y + dy);
        g.lineTo(x + dx + len, y + dy);
        g.stroke();
      });
    }
  },
  snow(g, S) {
    const r = rng(61);
    blotches(g, S, r, 24, 10, 28, "rgba(255,255,255,.12)", "rgba(110,140,190,.07)");
    for (let k = 0; k < 60; k++) {
      const x = r() * S, y = r() * S, len = 8 + r() * 14;
      wrapDraw(S, (dx, dy) => {
        g.beginPath();
        g.moveTo(x + dx - len, y + dy);
        g.quadraticCurveTo(x + dx, y + dy - 3, x + dx + len, y + dy);
        g.strokeStyle = "rgba(120,150,195,.12)";
        g.lineWidth = 1.2;
        g.stroke();
      });
    }
  },
};

function blotches(g, S, r, n, r0, r1, light, dark) {
  for (let k = 0; k < n; k++) {
    const x = r() * S, y = r() * S, rr = r0 + r() * (r1 - r0);
    g.fillStyle = k % 2 ? light : dark;
    wrapDraw(S, (dx, dy) => {
      g.beginPath();
      g.ellipse(x + dx, y + dy, rr, rr * 0.7, 0, 0, TAU);
      g.fill();
    });
  }
}

function speckle(g, S, r, n, dark, light) {
  for (let k = 0; k < n; k++) {
    const x = r() * S, y = r() * S, rr = 0.5 + r() * 0.9;
    g.fillStyle = k % 2 ? dark : light;
    g.fillRect(x, y, rr, rr);
  }
}

// --- geography (lon/lat of a cell) ---------------------------------------------------------------------------------

// lon/lat come from world.json `projection` (web/js/geo.js, a mirror of pipeline/core/geo.py MapProjection, insets
// and the antimeridian included). There is no built-in projection: a world without one (the dev gallery's synthetic
// worlds) gets null, and the rules below fall back to hash-based choices there.
const RAD = Math.PI / 180;
const geoTables = new WeakMap();

function geoTable(w) {
  let t = geoTables.get(w);
  if (t === undefined) {
    const p = makeProjection(w.raw?.projection);
    t = p ? { p, lon: new Float32Array(w.grid.size).fill(NaN), lat: new Float32Array(w.grid.size) } : null;
    geoTables.set(w, t);
  }
  return t;
}

/** The geo table with cell i's lon/lat filled in, or null when the world has no projection. */
function geo(w, i) {
  const t = geoTable(w);
  if (t && Number.isNaN(t.lon[i])) {
    const [lon, lat] = t.p.inverse(w.grid.cx(i), w.grid.cy(i));
    t.lon[i] = lon;
    t.lat[i] = lat;
  }
  return t;
}

// New Zealand art rules. usaciv's lon/lat rules (Colorado Plateau mesas, Great Basin basin-and-range, High Plains
// centre pivots, township-and-range fields, cacti and dunes) are gone, art and all. The rules below read world.json
// fields first (cover, pct.indigenous, elev, elev_max, region abbr) and lon/lat only where no field says it (the named
// volcanoes, the fiord coast). A world without a projection (the dev gallery's synthetic worlds) gets the
// field-based rules and none of the lon/lat ones.

/** ISO abbr of the cell's region (world.json regions[].abbr), or null. */
function regionAbbr(w, i) {
  const o = w.raw.owner[i];
  return o >= 0 ? w.raw.regions?.[o]?.abbr ?? null : null;
}

/** Share of the cell's forest that is native (pct.indigenous / pct.forest), 0..1. Without the pct arrays: native
 *  forest cover (LCDB 54, 69) is all native, plantation (71) none, anything else half. */
function nativeShare(w, i) {
  const f = w.pct?.forest?.[i], ind = w.pct?.indigenous?.[i];
  if (f > 0 && ind != null) return Math.max(0, Math.min(1, ind / f));
  const cv = w.cover[i];
  return cv === COVER.EVERGREEN ? 1 : cv === COVER.MIXED ? 0 : 0.5;
}

/** Native bush (true) or pine plantation (false) for a forest cell or its trees. */
const isBush = (w, i) => (w.cover[i] === COVER.MIXED ? nativeShare(w, i) >= 0.6 : nativeShare(w, i) >= 0.4);

/** Tussock high country: LCDB's grassland group is tall tussock, depleted and alpine grassland (plus urban parkland,
 *  which sits low), so grassland above 300 m is drawn as tussock; low grassland stays a meadow. */
const tussockLand = (w, i) => w.cover[i] === COVER.GRASS && w.raw.elev[i] >= 300;

/** Centre-pivot irrigation: the Canterbury Plains and North Otago (cropland below 450 m in CAN and OTA). */
function pivotCountry(w, i) {
  if (!geoTable(w)) return w.raw.elev[i] < 450;
  const a = regionAbbr(w, i);
  return (a === "CAN" || a === "OTA") && w.raw.elev[i] < 450;
}

/** Fiordland's coast (and the Sounds' steep walls): land south-west of about 168.1° E and 44.4° S. */
function fiordCoast(w, i) {
  const t = geo(w, i);
  return !!t && t.lon[i] < 168.1 && t.lat[i] < -44.4 && t.lat[i] > -46.4;
}

/** The South Island's glaciated main divide (south of 42.6° S): peaks there carry a glacier tongue. */
function glacierCountry(w, i) {
  const t = geo(w, i);
  return t ? t.lat[i] < -42.6 && t.lon[i] < 171.6 : true;
}

// The volcanic cones the hex grid flattens: each is drawn as one big cone at its summit, and the hexes of its flanks
// lose their own mountain and hill stamps so the cone stands alone (their cover art stays: Te Papa-Kura-o-Taranaki's
// ring of bush, the Desert Road's tussock). r = flank radius (km); f = cone scale (R units); snow = snow-cap share.
const VOLCANOES = [
  { id: "taranaki", lon: 174.064, lat: -39.296, r: 12, f: 1.6, snow: 0.3, bush: true },
  { id: "ruapehu", lon: 175.567, lat: -39.281, r: 10, f: 1.55, snow: 0.38, broad: true, lake: true },
  { id: "ngauruhoe", lon: 175.632, lat: -39.157, r: 5, f: 0.95, snow: 0.16, scoria: true },
  { id: "putauaki", lon: 176.73, lat: -38.09, r: 4, f: 0.7, snow: 0, bush: true },
];
const volcanoTables = new WeakMap();
/** Map<cell, {v, summit: bool, x, y}> for the world's volcanoes (empty without a projection). */
function volcanoCells(w) {
  let m = volcanoTables.get(w);
  if (m) return m;
  m = new Map();
  const p = geoTable(w)?.p;
  if (p) {
    const { grid } = w;
    for (const v of VOLCANOES) {
      const [x, y] = p.forward(v.lon, v.lat);
      const c = grid.cellAt(x, y);
      if (c < 0 || w.water[c]) continue;
      const k = Math.ceil(v.r / grid.R) + 1;
      const r0 = Math.floor(c / grid.cols), c0 = c % grid.cols;
      for (let r = r0 - k; r <= r0 + k; r++) {
        for (let q = c0 - k; q <= c0 + k; q++) {
          if (r < 0 || q < 0 || r >= grid.rows || q >= grid.cols) continue;
          const j = r * grid.cols + q;
          if (w.water[j] || Math.hypot(grid.cx(j) - x, grid.cy(j) - y) > v.r) continue;
          if (j !== c && m.get(j)?.summit) continue;
          m.set(j, { v, summit: j === c, x, y });
        }
      }
    }
  }
  volcanoTables.set(w, m);
  return m;
}

/** Farm resources (resources.json agri types) on a cell that the terrain art hints at: vines, kiwifruit, dairy. */
const AGRI_ART = ["vineyard", "kiwifruit", "dairy"];
function agriAt(w, i) {
  const list = w.resources?.byCell?.get(i);
  if (!list) return null;
  for (const it of list) if (AGRI_ART.includes(it.type)) return it.type;
  return null;
}

// --- 2. cropland patchwork ----------------------------------------------------------------------------------------

const FIELD_T = 256; // pattern-tile units per tile (about six hexes across, so the repeat is hard to spot)
// Fields scale with the hex: one tile unit is R / FIELD_R0 km (usaciv drew them at R = 25 km, 1 unit = 1 km).
const FIELD_R0 = 25;
const fieldK = (w) => w.grid.R / FIELD_R0;
const FIELD_TILE_MAX_PX = 2048;
const FIELD_ALPHA = { far: 0.6, mid: 0.9, near: 1, close: 1 };

/** Cells that get the field patchwork: cropland on flat or hilly ground, not under a full city tile. */
function isFieldCell(w, i, Rpx) {
  if (w.cover[i] !== COVER.CROP || w.relief[i] > 1 || w.water[i]) return false;
  const city = w.cityByCell.get(i);
  return !city || cityIsDot(city, Rpx);
}

/** Field orientation region of a cell: {key, ang (rad), ox, oy (km pattern offset)}. */
function fieldRegion(w, i) {
  // An irregular direction per ~280 km block (usaciv squared the fields to the meridians west of 82.5°W, the US
  // township-and-range survey; NZ has no such grid). The block is 56 R, so it scales with the hex size.
  const B = 56 * w.grid.R;
  const bx = Math.floor(w.grid.cx(i) / B), by = Math.floor(w.grid.cy(i) / B);
  const id = bx * 7919 + by * 104729;
  const ang = [-0.42, -0.2, 0.12, 0.3, 0.52, -0.08][Math.floor(hash01(id, 5) * 6)];
  const T = FIELD_T * fieldK(w);
  return { key: `e${bx},${by}`, ang, ox: hash01(id, 6) * T, oy: hash01(id, 7) * T };
}

function drawFields(ctx, cells, w, s, dpr, lod, Rpx) {
  const groups = new Map();
  for (const i of cells) {
    if (!isFieldCell(w, i, Rpx)) continue;
    const reg = fieldRegion(w, i);
    const key = reg.key + (w.raw.owner[i] === FOREIGN ? "|f" : "");
    let gr = groups.get(key);
    if (!gr) groups.set(key, (gr = { reg, foreign: key.endsWith("|f"), cells: [] }));
    gr.cells.push(i);
  }
  if (!groups.size) return;
  // Pattern pixels per tile unit: the power-of-two bucket of the zoom, capped so the tile canvas stays small.
  const K = fieldK(w);
  let sb = 2 ** Math.round(Math.log2(s * K));
  while (FIELD_T * sb * dpr > FIELD_TILE_MAX_PX && sb > 1 / 64) sb /= 2;
  const dpx = sb * dpr;
  const base = FIELD_ALPHA[lod] ?? 1;
  const pat = makePattern(ctx, `terrain-fields@${base}`, FIELD_T * sb, dpr, bakedAlpha(base, (g, size) => {
    g.scale(size / FIELD_T, size / FIELD_T);
    paintFieldTile(g, dpx);
  }));
  for (const { reg, foreign, cells: list } of groups.values()) {
    pat.setTransform(new DOMMatrix().translateSelf(reg.ox, reg.oy).rotateSelf(reg.ang / RAD).scaleSelf(K / dpx));
    ctx.globalAlpha = foreign ? FOREIGN_ALPHA : 1;
    ctx.fillStyle = pat;
    ctx.fill(hexRunsPath(w.grid, list));
  }
  ctx.globalAlpha = 1;
}

// Crop colours (green feed and pasture seed, barley, wheat, stubble, ploughed earth, hay) and their weights.
const CROPS = [
  ["#7f9f3c", 3], ["#94b04a", 2.5], ["#6c8c36", 2], ["#d8b84f", 2.5], ["#e2c86c", 1.5], ["#c9a446", 1.2],
  ["#d9cc98", 1], ["#a97f50", 1], ["#8d6a45", 0.8], ["#b4bf62", 1.2],
].map(([c, wgt]) => [C(c), wgt]);
const CROP_W = CROPS.map((c) => c[1]);

/** One seamless tile of fields, painted in tile units (dpx = device px per unit): lanes between fields, furrows, windbreaks. */
function paintFieldTile(g, dpx) {
  const r = rng(4021);
  const T = FIELD_T, px = 1 / dpx;
  g.fillStyle = "#a18f5d"; // lanes and field margins
  g.fillRect(0, 0, T, T);
  const lane = Math.max(0.35, px * 0.9);
  const furrows = dpx >= 1.6;
  const breaks = [];
  for (let x = 0; x < T; ) {
    let cw = 13 + r() * 15;
    if (T - x - cw < 9) cw = T - x;
    for (let y = 0; y < T; ) {
      let rh = 9 + r() * 19;
      if (T - y - rh < 8) rh = T - y;
      // Some fields are split into two strips along their long side.
      const split = r() < 0.28 ? 2 : 1;
      for (let k = 0; k < split; k++) {
        const vert = cw > rh;
        const fx = vert ? x + (cw / split) * k : x, fy = vert ? y : y + (rh / split) * k;
        const fw = vert ? cw / split : cw, fh = vert ? rh : rh / split;
        paintField(g, r, fx + lane / 2, fy + lane / 2, fw - lane, fh - lane, px, furrows);
      }
      if (r() < 0.07) breaks.push([x, y + rh, cw, true]);
      y += rh;
    }
    if (r() < 0.2) breaks.push([x + cw, r() * T * 0.6, 30 + r() * 60, false]);
    x += cw;
  }
  // Windbreaks: soft continuous tree lines along a few lanes (never across the tile edge).
  if (dpx >= 1.2) {
    for (const [x0, y0, len, horiz] of breaks) {
      const pts = [];
      for (let t = 0; t <= len; t += 0.5) {
        const p = horiz ? [x0 + t, y0] : [x0, y0 + t];
        if (p[0] > 1 && p[0] < T - 1 && p[1] > 1 && p[1] < T - 1) pts.push(p);
      }
      if (pts.length > 3) treeLine(g, pts, 0.42, px, rng(Math.floor(x0 * 31 + y0 * 17)));
    }
  }
}

function paintField(g, r, x, y, fw, fh, px, furrows) {
  const c = CROPS[pickWeighted(r, CROP_W)][0];
  g.fillStyle = css(c);
  g.fillRect(x, y, fw, fh);
  // A soft within-field variation (wetter / drier ground), lit from the upper left.
  const gr = g.createLinearGradient(x, y, x + fw, y + fh);
  gr.addColorStop(0, "rgba(255,248,215,.16)");
  gr.addColorStop(0.6, "rgba(255,248,215,0)");
  gr.addColorStop(1, "rgba(40,30,0,.12)");
  g.fillStyle = gr;
  g.fillRect(x, y, fw, fh);
  if (furrows) {
    const step = Math.max(0.7, px * 3.2);
    const alongX = fw > fh ? r() < 0.8 : r() < 0.2;
    g.strokeStyle = css(shade(c, -0.28), 0.38);
    g.lineWidth = Math.max(px * 0.9, step * 0.28);
    g.beginPath();
    if (alongX) for (let yy = y + step / 2; yy < y + fh; yy += step) { g.moveTo(x + 0.2, yy); g.lineTo(x + fw - 0.2, yy); }
    else for (let xx = x + step / 2; xx < x + fw; xx += step) { g.moveTo(xx, y + 0.2); g.lineTo(xx, y + fh - 0.2); }
    g.stroke();
  }
  g.lineWidth = Math.max(px, 0.15);
  g.strokeStyle = "rgba(255,246,210,.3)";
  g.beginPath();
  g.moveTo(x, y + fh); g.lineTo(x, y); g.lineTo(x + fw, y);
  g.stroke();
  g.strokeStyle = "rgba(70,50,20,.3)";
  g.beginPath();
  g.moveTo(x + fw, y); g.lineTo(x + fw, y + fh); g.lineTo(x, y + fh);
  g.stroke();
}

/**
 * A soft, continuous line of tree crowns along a polyline (hedgerow / windbreak), lit from the upper left.
 * cr = crown radius (in the caller's units); the line casts a shadow down-right.
 */
function treeLine(g, pts, cr, px, r) {
  const stroke = (dx, dy, col, lw) => {
    g.beginPath();
    pts.forEach(([x, y], k) => (k ? g.lineTo(x + dx, y + dy) : g.moveTo(x + dx, y + dy)));
    g.strokeStyle = col;
    g.lineWidth = lw;
    g.stroke();
  };
  stroke(cr * 0.9, cr * 0.6, "rgba(20,30,10,.25)", cr * 2.4);
  stroke(0, -cr * 0.5, "#2b4520", cr * 1.9);
  // Overlapping crowns (spacing < radius) so the line reads as one soft mass with a bumpy top.
  const crowns = [];
  let acc = 0;
  for (let k = 1; k < pts.length; k++) {
    const [x0, y0] = pts[k - 1], [x1, y1] = pts[k];
    const d = Math.hypot(x1 - x0, y1 - y0);
    for (; acc < d; acc += cr * (0.55 + r() * 0.35)) {
      const t = acc / d;
      crowns.push([x0 + (x1 - x0) * t + (r() - 0.5) * cr * 0.3, y0 + (y1 - y0) * t + (r() - 0.5) * cr * 0.3, cr * (0.8 + r() * 0.4)]);
    }
    acc -= d;
  }
  crowns.sort((p, q) => p[1] - q[1]);
  for (const [x, y, rr] of crowns) {
    g.fillStyle = "#3a5e27";
    g.beginPath();
    g.arc(x, y - rr * 0.7, rr, 0, TAU);
    g.fill();
  }
  if (cr / px < 1.5) return;
  for (const [x, y, rr] of crowns) {
    g.fillStyle = "#6a9440";
    g.beginPath();
    g.arc(x - rr * 0.28, y - rr * 1.0, rr * 0.6, 0, TAU);
    g.fill();
  }
  if (cr / px < 3) return;
  g.fillStyle = "rgba(176,206,112,.7)";
  for (const [x, y, rr] of crowns) {
    g.beginPath();
    g.arc(x - rr * 0.42, y - rr * 1.15, rr * 0.26, 0, TAU);
    g.fill();
  }
}

// --- 3. stamp planning ---------------------------------------------------------------------------------------------

// Candidate spots for small stamps (R units): centre, an inner ring and an outer ring.
const SPOTS = [[0, 0.05]]
  .concat([0, 1, 2, 3, 4, 5].map((k) => [Math.cos(k * (Math.PI / 3) + Math.PI / 6) * 0.38, Math.sin(k * (Math.PI / 3) + Math.PI / 6) * 0.34 + 0.08]))
  .concat([0, 1, 2, 3, 4, 5].map((k) => [Math.cos(k * (Math.PI / 3)) * 0.6, Math.sin(k * (Math.PI / 3)) * 0.46 + 0.1]));

// Forest clump layouts by count (R units, clump base points).
const CLUMPS = [
  [],
  [[0, 0.22]],
  [[-0.3, -0.02], [0.3, 0.32]],
  [[-0.32, -0.18], [0.34, -0.08], [0, 0.44]],
  [[-0.36, -0.28], [0.34, -0.26], [-0.3, 0.32], [0.36, 0.4]],
  [[-0.38, -0.3], [0.3, -0.38], [0.02, 0.08], [-0.38, 0.44], [0.42, 0.4]],
];

// Midpoints of the edges shared with the E, SE and SW neighbours (R units): where "bridge" stamps go, so a range
// runs on across hexes. Each pair of cells is bridged once (by the cell to the west / north).
const BRIDGE = [[Math.sqrt(3) / 2, 0], [Math.sqrt(3) / 4, 0.75], [-Math.sqrt(3) / 4, 0.75]];
const NV_MTN = 12, NV_HILL = 12, NV_RIDGE = 4;

// Ridge directions on screen (rad; 0 = east, negative = rising to the north-east), already foreshortened.
const RIDGE_ANG = [-0.9, -0.72, -0.54, -0.37, -0.2, -0.04, 0.12];
const RIDGE_BIAS = -0.45; // SW–NE: the trend of NZ's axial ranges, used where the terrain gives no clear direction

function planCell(env, i) {
  const { w, R, lod } = env;
  if (w.water[i]) return;
  const city = w.cityByCell.get(i);
  const spill = urbanSpill(w).get(i);
  const tiled = (city && !cityIsDot(city, env.Rpx)) || (spill && !cityIsDot(spill, env.Rpx) && !cityIsDot(spill.of, env.Rpx));
  const x = w.grid.cx(i), y = w.grid.cy(i);
  const a = w.raw.owner[i] === FOREIGN ? FOREIGN_ALPHA : 1;
  const cv = w.cover[i];
  const elev = w.raw.elev[i];
  const h = (salt) => hash01(i, salt);
  const vary = (salt, n) => Math.floor(h(salt) * n) % n;
  const put = (list, name, arg, v, px, py, f = 1, z = py) =>
    list.push({ spr: sprite(env, name, arg, v), x: x + px * R, y: y + py * R, k: R * f, a, z: y + z * R });
  const up = (name, arg, v, px, py, f, z) => put(env.upright, name, arg, v, px, py, f, z);
  const flat = (name, arg, v, px = 0, py = 0, f = 1) => put(env.ground, name, arg, v, px, py, f);
  if (tiled) {
    // A full city tile covers the middle of the cell; its feathered edge fades into suburban lawn and streets.
    if (cv === COVER.URBAN && atLeast(lod, "mid")) flat("suburbGround", "", vary(130, 8));
    return;
  }

  const isForest = cv === COVER.DECIDUOUS || cv === COVER.EVERGREEN || cv === COVER.MIXED;
  const forestPct = w.pct?.forest ? w.pct.forest[i] || 0 : isForest ? 70 : 0;
  const desert = cv === COVER.SCRUB || cv === COVER.BARREN;
  // Snow from absolute height: the highest sample in the hex (world.json elev_max) reaching the snow line, so ranges
  // whose mean is held down by their valleys still carry snow. Bare rock and scree (barren, scrub) above the snow
  // line is alpine, not desert, in New Zealand, so it is snowy too.
  const emax = w.raw.elev_max ? w.raw.elev_max[i] : elev;
  const snowy = cv === COVER.ICE || w.relief[i] === 3 || emax >= SNOW_LINE_M;
  const alpine = w.relief[i] === 3 || (w.relief[i] === 2 && emax > 3500); // the tallest summits get the big snow-capped peak
  const near = atLeast(lod, "near"), mid = atLeast(lod, "mid"), close = lod === "close";
  const bush = isBush(w, i);
  // A volcano's summit hex carries its cone; its flank hexes keep only their cover art (relief read as flat).
  const vol = volcanoCells(w).get(i);
  if (vol?.summit && !city) {
    up("cone", vol.v.id, 0, (vol.x - x) / R, (vol.y - y) / R + 0.35, vol.v.f, (vol.y - y) / R + 0.9);
    return;
  }
  const rel = vol ? 0 : w.relief[i];
  const fiord = rel >= 2 && fiordCoast(w, i);
  const c = { w, i, h, vary, up, flat, rel, cv, elev, emax, alpine, isForest, forestPct, desert, snowy, near, lod, city, bridges: env.bridges, bush, fiord };

  if (rel >= 2) return planMountains(c);
  // tops: spots on the hills where small stamps can sit ([x, y, z, spread]); null on flat ground.
  const tops = rel === 1 ? planHills(c) : null;
  if (city || tops?.ridge) return; // a city dot keeps only its relief; forest ridges carry their own trees
  const onHill = !!tops;
  const hillSpot = (k, salt) => {
    const t = tops[k % tops.length];
    return [t[0] + (h(salt + k) - 0.5) * t[3], t[1] + (h(salt + 20 + k) - 0.5) * 0.05, t[2] + 0.001 * (k + 1)];
  };
  const onTops = (n, salt, fn) => {
    if (tops?.length) for (let k = 0; k < n; k++) fn(...hillSpot(k, salt), k);
  };

  const spots = (n, salt, start = 0) => {
    const idx = SPOTS.map((_, k) => k).slice(start);
    idx.sort((p, q) => hash01(i, salt + p) - hash01(i, salt + q));
    return idx.slice(0, n).map((k, j) => [SPOTS[k][0] + (hash01(i, salt + 40 + j) - 0.5) * 0.1, SPOTS[k][1] + (hash01(i, salt + 60 + j) - 0.5) * 0.08]);
  };

  // Forests on flat ground: native bush (a rounded broadleaf canopy with podocarps standing out of it and tree
  // ferns at its edge) or pine plantation (even rows of one tree), from the hex's native share (pct.indigenous).
  if (isForest && forestPct >= 20 && !onHill) {
    const d = forestPct / 100;
    const n = lod === "far" ? (d >= 0.45 ? 1 : 0) : lod === "mid" ? (d >= 0.6 ? 3 : 2) : lod === "near" ? (d >= 0.6 ? 4 : d >= 0.4 ? 3 : 2) : d >= 0.6 ? 5 : 3;
    const share = nativeShare(w, i);
    const kindOf = (k) => {
      if (cv === COVER.DECIDUOUS) return "decid";
      // a mixed hex alternates bush and pine clumps in proportion to its native share
      const b = share >= 0.85 || (share > 0.15 && h(500 + k) < share) ? true : share <= 0.15 ? false : bush;
      return b ? (elev > 900 ? "beech" : "bush") : "pine";
    };
    const L = CLUMPS[n] || [];
    const f = lod === "far" ? 1.3 : 1;
    L.forEach(([px, py], k) => up("clump", kindOf(k), vary(20 + k, 8), px + (h(30 + k) - 0.5) * 0.1, py + (h(40 + k) - 0.5) * 0.06, f * (0.88 + h(50 + k) * 0.22)));
    if (close) {
      spots(3, 300, 7).forEach(([px, py], k) => {
        const kd = kindOf(k + 10);
        up("tree", kd === "pine" ? "pine" : kd === "decid" ? "decid" : k === 0 ? "podo" : "fern", vary(60 + k, 6), px, py, 0.8 + h(70 + k) * 0.2);
      });
    }
    return;
  }

  if (!mid) return; // far: texture, fields, relief and forests only

  // Ground cover.
  switch (cv) {
    case COVER.CROP: {
      // The fields themselves are the world-anchored patchwork (drawFields); here: pivots and a woolshed.
      if (!onHill && pivotCountry(w, i) && h(105) < (elev > 250 ? 0.45 : 0.3)) {
        const two = h(106) < 0.35;
        const P = two ? [[-0.3, -0.16], [0.3, 0.24]] : [[0, 0.04]];
        P.forEach(([px, py], k) => flat("pivot", "", vary(107 + k, 6), px + (h(109 + k) - 0.5) * 0.3, py + (h(111 + k) - 0.5) * 0.24, 0.85 + h(113 + k) * 0.3));
      }
      if (near && h(101) < 0.3) {
        if (onHill) onTops(1, 115, (px, py, z) => up("barn", "", vary(102, 4), px, py, 0.8, z));
        else up("barn", "", vary(102, 4), (h(103) - 0.5) * 0.7, 0.1 + (h(104) - 0.5) * 0.5, 1);
      }
      break;
    }
    case COVER.PASTURE:
      if (onHill) break;
      flat("pasture", "", vary(110, 8));
      if (near && h(111) < 0.22) up("barn", "", vary(112, 4), (h(113) - 0.5) * 0.7, 0.1 + (h(114) - 0.5) * 0.5, 0.9);
      break;
    case COVER.WETLAND:
      if (!onHill) flat("marsh", "", vary(120, 8));
      break;
    case COVER.URBAN:
      // Suburbs (render/art/city.js SUBURB_ART): lawn, winding roads and cul-de-sacs, houses and tree clumps.
      if (!onHill) {
        flat("suburbGround", "", vary(130, 8));
        up("suburbBuild", "", vary(130, 8), 0, 0, 1, 0);
      } else if (near) onTops(1, 132, (px, py, z) => up("suburbBuild", "small", vary(130, 8), px, py + 0.1, 0.7, z));
      break;
    case COVER.ICE:
      if (!onHill) flat("ice", "", vary(140, 6));
      break;
    case COVER.BARREN:
      if (!onHill) {
        flat("cracks", "", vary(150, 6));
        spots(near ? (close ? 4 : 3) : 1, 160).forEach(([px, py], k) => up("rocks", "", vary(170 + k, 6), px, py, 0.9 + h(180 + k) * 0.3));
      } else onTops(near ? 2 : 1, 160, (px, py, z, k) => up("rocks", "", vary(170 + k, 6), px, py, 0.8 + h(180 + k) * 0.3, z));
      break;
    case COVER.SCRUB: {
      // Shrubland: mānuka and kānuka (white-flowered), matagouri on the dry eastern flats, a boulder here and there.
      if (onHill) {
        if (near) onTops(close ? 3 : 2, 200, (px, py, z, k) => up(h(220 + k) < 0.75 ? "manuka" : "rocks", "", vary(240 + k, 6), px, py, 0.8 + h(260 + k) * 0.3, z));
        break;
      }
      const n = lod === "mid" ? 3 : lod === "near" ? 5 : 8;
      spots(n, 200).forEach(([px, py], k) => {
        const t = h(220 + k);
        up(t < 0.84 ? "manuka" : "rocks", "", vary(240 + k, 6), px, py, 0.85 + h(260 + k) * 0.3);
      });
      break;
    }
    case COVER.GRASS: {
      if (tussockLand(w, i)) {
        // Tussock high country: big golden bunches, fewer and larger than meadow tufts.
        if (onHill) {
          onTops(near ? (close ? 3 : 2) : 1, 280, (px, py, z, k) => up("tussock", "", vary(290 + k, 6), px, py, 0.8 + h(300 + k) * 0.25, z));
          break;
        }
        spots(lod === "mid" ? 3 : lod === "near" ? 5 : 8, 280).forEach(([px, py], k) => up("tussock", "", vary(290 + k, 6), px, py, 0.85 + h(300 + k) * 0.3));
        break;
      }
      if (onHill) {
        if (near) onTops(close ? 3 : 2, 280, (px, py, z, k) => up("tuft", close && k === 0 ? "flowers" : "", vary(290 + k, 6), px, py, 0.85 + h(300 + k) * 0.2, z));
        break;
      }
      // A meadow underlay (grass strokes, wildflower patches, a few stones), then tufts in little groups.
      if (near) flat("meadow", close ? "c" : "n", vary(270, 6));
      const groups = lod === "mid" ? 2 : lod === "near" ? 3 : 5;
      spots(groups, 280).forEach(([px, py], k) => {
        const m = lod === "mid" ? 1 : 1 + (h(310 + k) < 0.6) + (close && h(312 + k) < 0.5);
        for (let q = 0; q < m; q++) {
          const ox = q ? (h(320 + k * 3 + q) - 0.5) * 0.2 : 0, oy = q ? (h(340 + k * 3 + q) - 0.3) * 0.1 : 0;
          up("tuft", close && (k + q) % 3 === 0 ? "flowers" : "", vary(290 + k * 3 + q, 6), px + ox, py + oy, (q ? 0.72 : 0.92) + h(300 + k) * 0.2);
        }
      });
      break;
    }
    default:
      break;
  }

  // Farm hints where resources.json places a farm type on the hex: vine rows, kiwifruit blocks behind shelterbelts,
  // a dairy shed with its herd.
  const ag = !onHill ? agriAt(w, i) : null;
  if (ag === "vineyard") {
    flat("vines", "", vary(600, 6), (h(601) - 0.5) * 0.3, -0.1 + (h(602) - 0.5) * 0.2, 0.95);
    if (near) flat("vines", "", vary(603, 6), 0.32 + (h(604) - 0.5) * 0.1, 0.42, 0.7);
  } else if (ag === "kiwifruit") {
    flat("kiwi", "", vary(610, 6), (h(611) - 0.5) * 0.3, (h(612) - 0.5) * 0.2, 0.95);
  } else if (ag === "dairy") {
    up("dairy", "", vary(620, 6), (h(621) - 0.5) * 0.5, 0.2 + (h(622) - 0.5) * 0.3, 1);
  }

  // Scattered trees in non-forest cells: bush remnants, or pine and macrocarpa shelterbelts on farms.
  if (forestPct >= 20) {
    const kind = bush ? "bush" : "pine";
    if (onHill) {
      onTops(near && forestPct >= 30 ? 2 : 1, 410, (px, py, z, k) => up("clump", kind, vary(410 + k, 8), px, py + 0.04, 0.55 + h(430 + k) * 0.12, z));
    } else {
      const n = near ? Math.min(3, Math.round(forestPct / 18)) : 1;
      spots(n, 400, 7).forEach(([px, py], k) => up("tree", kind, vary(420 + k, 6), px, py, 0.8 + h(440 + k) * 0.25));
    }
  }
}

/** Mountains and peaks: 1–3 massifs per cell (jittered, rescaled), bridges toward mountain neighbours, foothills,
 *  and on the glaciated main divide a glacier tongue running out from under the peaks. */
function planMountains(c) {
  const { w, i, h, vary, up, cv, elev, emax, desert, isForest, snowy, near, city, lod, bridges, bush, fiord } = c;
  const hf = Math.min(1.14, Math.max(0.82, 0.8 + (elev - 1200) / 6000)) * (fiord ? 1.12 : 1); // higher ground, taller peaks
  const style = mtnStyle(c);
  const jx = (h(1) - 0.5) * 0.5, jy = (h(2) - 0.5) * 0.22;
  up("mtn", style, vary(4, NV_MTN), jx, 0.26 + jy, (0.8 + h(5) * 0.3) * hf);
  const extra = lod === "far" ? 0 : h(8) < 0.3 ? 0 : h(8) < 0.78 ? 1 : 2;
  const side = h(9) < 0.5 ? -1 : 1;
  for (let k = 0; k < extra; k++) {
    const sd = k ? -side : side;
    const ex = jx * 0.4 + sd * (0.45 + h(10 + k) * 0.2);
    const ey = k ? 0.5 + (h(12 + k) - 0.5) * 0.1 : 0.02 + (h(12 + k) - 0.5) * 0.14;
    up("mtn", style, vary(16 + k, NV_MTN), ex, ey, (0.5 + h(14 + k) * 0.22) * hf);
  }
  for (let d = 0; d < (bridges ? 3 : 0); d++) {
    const j = w.grid.neighbour(i, d);
    if (j < 0 || w.water[j] || w.relief[j] < 2 || volcanoCells(w).has(j) || h(20 + d) > 0.8) continue;
    const [bx, by] = BRIDGE[d];
    up("mtn", style, vary(24 + d, NV_MTN), bx + (h(27 + d) - 0.5) * 0.2, by + 0.2 + (h(30 + d) - 0.5) * 0.1, (0.55 + h(33 + d) * 0.2) * hf);
  }
  // Glacier: on the high main divide (snowy peaks, or LCDB ice), a tongue of ice in front of the massif.
  if (snowy && (cv === COVER.ICE || emax >= 2300) && glacierCountry(w, i) && h(36) < (cv === COVER.ICE ? 1 : 0.4)) {
    up("glacier", "", vary(37, 6), jx * 0.6 + (h(38) - 0.5) * 0.2, 0.7 + (h(39) - 0.5) * 0.08, 0.85 + h(40) * 0.25, 0.72);
  }
  if (!near || city) return;
  // Foothills: a stand of bush or pines, or scrub and boulders, at the foot of the range.
  const foot = (k) => [(h(40 + k) - 0.5) * 1.2, 0.6 + h(42 + k) * 0.14];
  if (isForest) {
    const kind = snowy ? "conifsnow" : cv === COVER.DECIDUOUS ? "decid" : bush ? (elev > 900 ? "beech" : "bush") : "pine";
    for (let k = 0, n = 1 + (h(44) < 0.5); k < n; k++) up("clump", kind, vary(45 + k, 8), ...foot(k), 0.5 + h(47 + k) * 0.15);
  } else if (desert) {
    up("manuka", "", vary(45, 6), ...foot(0), 0.9);
    if (h(46) < 0.6) up("rocks", "", vary(47, 6), ...foot(1), 0.85);
  } else if (tussockLand(w, i)) {
    up("tussock", "", vary(45, 6), ...foot(0), 0.9);
  }
}

function mtnStyle({ alpine, cv, desert, snowy, isForest, fiord }) {
  if (fiord) return snowy ? "fiordsnow" : "fiord";
  if (alpine) return snowy ? "peak" : "scree";
  if (desert) return snowy ? "rocksnow" : "scree";
  if (isForest || cv === COVER.GRASS || cv === COVER.PASTURE || cv === COVER.CROP || cv === COVER.WETLAND) return snowy ? "greensnow" : "green";
  return snowy ? "rocksnow" : "rock";
}

/** Hills: forest ridges, or 1–3 cover-tinted mounds plus bridges. Returns the spots on top. */
function planHills(c) {
  const { w, i, h, vary, up, cv, isForest, forestPct, lod, bridges } = c;
  const tops = [];
  if (isForest ? forestPct >= 20 : forestPct >= 40) {
    planWoodedHills(c);
    tops.ridge = true;
    return tops;
  }
  const tone = hillTone(w, cv);
  const mound = (v, px, py, f) => {
    up("hill", tone, v, px, py, f, py);
    tops.push([px - 0.04 * f, py - 0.17 * f, py, 0.34 * f]);
  };
  const jx = (h(1) - 0.5) * 0.5, jy = (h(2) - 0.5) * 0.22;
  mound(vary(4, NV_HILL), jx, 0.22 + jy, 0.85 + h(5) * 0.3);
  const extra = lod === "far" ? 0 : h(8) < 0.35 ? 0 : h(8) < 0.8 ? 1 : 2;
  const side = h(9) < 0.5 ? -1 : 1;
  for (let k = 0; k < extra; k++) {
    const sd = k ? -side : side;
    mound(vary(16 + k, NV_HILL), jx * 0.4 + sd * (0.46 + h(10 + k) * 0.16), k ? 0.5 + (h(12 + k) - 0.5) * 0.1 : -0.06 + (h(12 + k) - 0.5) * 0.12, 0.55 + h(14 + k) * 0.25);
  }
  for (let d = 0; d < (bridges ? 3 : 0); d++) {
    const j = w.grid.neighbour(i, d);
    if (j < 0 || w.water[j] || w.relief[j] < 1 || volcanoCells(w).has(j) || h(20 + d) > 0.65) continue;
    const [bx, by] = BRIDGE[d];
    const py = by + 0.15 + (h(30 + d) - 0.5) * 0.1;
    up("hill", tone, vary(24 + d, NV_HILL), bx + (h(27 + d) - 0.5) * 0.2, py, 0.5 + h(33 + d) * 0.2, py);
  }
  return tops;
}

/**
 * Wooded hills: 1–3 earthy hill mounds strung along the local ridge direction (so the axial ranges run SW–NE), then
 * individual trees scattered over their crests and flanks, depth-sorted with them: native bush (broadleaf crowns,
 * podocarps, tree ferns in the gullies; beech higher up) or pine plantation in even rows. Each cell varies the
 * count, size, spacing and tilt, so ranges never look stamped.
 */
function planWoodedHills(c) {
  const { w, i, h, vary, up, cv, elev, isForest, forestPct, lod, bridges, bush } = c;
  const native = cv === COVER.DECIDUOUS ? false : isForest ? bush : nativeShare(w, i) >= 0.5;
  const pine = cv !== COVER.DECIDUOUS && !native;
  const beech = native && elev > 900;
  const base = (w.coverRGB && w.coverRGB[cv]) || [96, 120, 64];
  const tone = `${cv}.${mix(base, [134, 124, 78], 0.5).map((q) => q | 0).join(".")}`;
  const ang = RIDGE_ANG[ridgeAngle(w, i)] + (h(7) - 0.5) * 0.35; // ±10° of tilt per cell
  const ux = Math.cos(ang), uy = Math.sin(ang);
  const n = lod === "far" ? 1 : h(8) < 0.28 ? 1 : h(8) < 0.8 ? 2 : 3;
  const spread = 0.62 + h(9) * 0.3;
  const mounds = [];
  for (let k = 0; k < n; k++) {
    const t = n === 1 ? (h(11) - 0.5) * 0.2 : (k / (n - 1) - 0.5) * spread + (h(11 + k) - 0.5) * 0.12;
    const f = (n === 1 ? 1.15 : k === 1 || (n === 2 && k === 0) ? 1.0 : 0.8) + h(14 + k) * 0.22;
    const px = ux * t + (h(17 + k) - 0.5) * 0.1, py = 0.16 + uy * t * 0.7 + (h(20 + k) - 0.5) * 0.1;
    up("hill", tone, vary(24 + k, NV_HILL), px, py, f, py);
    mounds.push([px, py, f]);
  }
  for (let d = 0; d < (bridges && lod !== "far" ? 3 : 0); d++) {
    const j = w.grid.neighbour(i, d);
    if (j < 0 || w.water[j] || w.relief[j] !== 1 || volcanoCells(w).has(j) || h(30 + d) > 0.55) continue;
    const [bx, by] = BRIDGE[d];
    const py = by + 0.15 + (h(33 + d) - 0.5) * 0.1, f = 0.48 + h(36 + d) * 0.18;
    up("hill", tone, vary(39 + d, NV_HILL), bx + (h(42 + d) - 0.5) * 0.2, py, f, py);
    mounds.push([bx, py, f]);
  }
  // Trees: more where the forest is denser and the zoom closer; each stands on a mound's profile. Plantation pines
  // stand at even spacing across the mound; bush is irregular, with an emergent podocarp or a tree fern now and then.
  const dens = Math.max(0.45, Math.min(1, forestPct / 75));
  const total = Math.round((lod === "far" ? 4 : lod === "mid" ? 8 : lod === "near" ? 11 : 15) * dens);
  const nm = Math.min(mounds.length, n + 1);
  for (let k = 0; k < total; k++) {
    const [mx, my, f] = mounds[k % nm];
    const slot = Math.floor(k / nm), per = Math.ceil(total / nm);
    const u = pine ? ((slot + 0.5) / per - 0.5) * 1.7 : (h(100 + k) - 0.5) * 1.8; // -0.9 … 0.9 across the mound
    const hh = 0.26 * f * Math.max(0, 1 - u * u * 0.95);
    const tx = mx + u * 0.46 * f - 0.03 * f, ty = my - hh * (pine ? 0.55 : 0.2 + h(120 + k) * 0.75);
    const t = h(140 + k);
    const kind = cv === COVER.DECIDUOUS ? "decid" : pine ? "pine" : beech ? "beech" : t < 0.14 ? "podo" : t < 0.19 ? "fern" : "bush";
    const ts = (pine ? 0.5 : (0.46 + h(160 + k) * 0.16)) * (0.7 + 0.3 * f) * (kind === "podo" ? 1.15 : 1);
    up("tree", kind, vary(180 + k, 6), tx, ty, ts, my + 0.001 + (ty - my + 0.3) * 0.01);
  }
  // A few trees on the flat around the foot, so the hill stands in woods rather than on a lawn.
  if (lod !== "far") {
    for (let k = 0, m = lod === "mid" ? 2 : 4; k < m; k++) {
      const tx = (h(200 + k) - 0.5) * 1.3, ty = 0.42 + h(210 + k) * 0.22;
      const kind = cv === COVER.DECIDUOUS ? "decid" : pine ? "pine" : beech ? "beech" : h(220 + k) < 0.12 ? "fern" : "bush";
      up("tree", kind, vary(230 + k, 6), tx, ty, 0.6 + h(240 + k) * 0.2);
    }
  }
}

/** Ridge direction bucket: across the local elevation gradient, pulled toward SW–NE where the slope is gentle. */
function ridgeAngle(w, i) {
  const { grid } = w, e = w.raw.elev;
  // Elevation gradient (m per km, x east / y south) at a cell; smoothed over the cell and its ring so one noisy
  // neighbour cannot swing the direction and neighbouring ridges stay parallel.
  const grad = (c) => {
    const z = e[c];
    const E = (d) => {
      const j = grid.neighbour(c, d);
      return j < 0 || w.water[j] ? z : e[j];
    };
    return [(E(0) - E(3)) / (2 * grid.W), (E(1) + E(2) - E(4) - E(5)) / (6 * grid.R)]; // rows are 1.5 R apart
  };
  let [gx, gy] = grad(i);
  for (let d = 0; d < 6; d++) {
    const j = grid.neighbour(i, d);
    if (j < 0 || w.water[j]) continue;
    const [jx, jy] = grad(j);
    gx += jx * 0.5;
    gy += jy * 0.5;
  }
  gx /= 4;
  gy /= 4;
  const bx = Math.cos(RIDGE_BIAS), by = Math.sin(RIDGE_BIAS);
  let ax = -gy, ay = gx * 0.62; // across the gradient, foreshortened like the art
  const m = Math.hypot(ax, ay);
  let vx = bx, vy = by;
  if (m > 1e-6) {
    if (ax * bx + ay * by < 0) (ax = -ax), (ay = -ay);
    const wgt = Math.min(0.65, Math.hypot(gx, gy) / 8);
    vx = bx * (1 - wgt) + (ax / m) * wgt;
    vy = by * (1 - wgt) + (ay / m) * wgt;
  }
  const ang = Math.atan2(vy, vx) + (hash01(i, 77) - 0.5) * 0.1;
  let best = 0;
  for (let k = 1; k < RIDGE_ANG.length; k++) if (Math.abs(RIDGE_ANG[k] - ang) < Math.abs(RIDGE_ANG[best] - ang)) best = k;
  return best;
}

/** Hill tint key: the cover's own colour, so hills sit naturally on their tile. */
function hillTone(w, cv) {
  const c = (w.coverRGB && w.coverRGB[cv]) || (cv === COVER.NONE ? [138, 136, 110] : [150, 160, 100]);
  return `${cv}.${c.map((v) => v | 0).join(".")}`;
}

// --- sprite registry ----------------------------------------------------------------------------------------------

// Boxes are in R units around the stamp's anchor (base point for upright art, hex centre for ground art).
const HEX_BOX = { x0: -0.92, y0: -1.02, x1: 0.92, y1: 1.02 };
const SPRITES = {
  clump: { box: { x0: -0.6, y0: -0.8, x1: 0.74, y1: 0.2 }, paint: paintClump },
  tree: { box: { x0: -0.32, y0: -0.74, x1: 0.38, y1: 0.1 }, paint: paintTree },
  mtn: { box: { x0: -1.0, y0: -1.46, x1: 1.12, y1: 0.26 }, paint: paintMountain },
  cone: { box: { x0: -1.75, y0: -1.72, x1: 1.9, y1: 0.36 }, paint: paintCone },
  glacier: { box: { x0: -0.5, y0: -0.42, x1: 0.62, y1: 0.36 }, paint: paintGlacier },
  hill: { box: { x0: -0.76, y0: -0.5, x1: 0.94, y1: 0.2 }, paint: paintHill },
  ridge: { box: { x0: -1.2, y0: -1.02, x1: 1.3, y1: 1.16 }, paint: paintRidge },
  tuft: { box: { x0: -0.17, y0: -0.26, x1: 0.2, y1: 0.06 }, paint: paintTuft },
  tussock: { box: { x0: -0.24, y0: -0.27, x1: 0.28, y1: 0.07 }, paint: paintTussock },
  manuka: { box: { x0: -0.18, y0: -0.24, x1: 0.26, y1: 0.07 }, paint: paintManuka },
  rocks: { box: { x0: -0.22, y0: -0.2, x1: 0.32, y1: 0.07 }, paint: paintRocks },
  barn: { box: { x0: -0.32, y0: -0.36, x1: 0.42, y1: 0.09 }, paint: paintBarn },
  dairy: { box: { x0: -0.42, y0: -0.26, x1: 0.5, y1: 0.16 }, paint: paintDairy },
  pivot: { box: { x0: -0.38, y0: -0.38, x1: 0.42, y1: 0.4 }, paint: paintPivot },
  vines: { box: { x0: -0.52, y0: -0.36, x1: 0.56, y1: 0.4 }, paint: paintVines },
  kiwi: { box: { x0: -0.56, y0: -0.44, x1: 0.6, y1: 0.42 }, paint: paintKiwi },
  pasture: { box: HEX_BOX, paint: paintPasture },
  meadow: { box: HEX_BOX, paint: paintMeadow },
  marsh: { box: HEX_BOX, paint: paintMarsh },
  suburbGround: SUBURB_ART.ground,
  suburbBuild: SUBURB_ART.build,
  ice: { box: HEX_BOX, paint: paintIce },
  cracks: { box: HEX_BOX, paint: paintCracks },
};

function sprite(env, name, arg, v) {
  const key = `terrain:${name}:${arg}:${v}`;
  let spr = env.memo.get(key);
  if (!spr) {
    const def = SPRITES[name];
    spr = getSprite(key, env.upx, def.box, (g, upx) => def.paint(g, upx, v, arg));
    env.memo.set(key, spr);
  }
  return spr;
}

// --- painting helpers (all in R units; px = one device pixel) -------------------------------------------------------


function softShadow(g, x, y, rx, ry, a) {
  g.save();
  g.translate(x, y);
  g.scale(1, ry / rx);
  const gr = g.createRadialGradient(0, 0, 0, 0, 0, rx);
  gr.addColorStop(0, `rgba(12,16,6,${a})`);
  gr.addColorStop(0.55, `rgba(12,16,6,${a * 0.55})`);
  gr.addColorStop(1, "rgba(12,16,6,0)");
  g.fillStyle = gr;
  g.beginPath();
  g.arc(0, 0, rx, 0, TAU);
  g.fill();
  g.restore();
}

function hexClip(g, f) {
  g.beginPath();
  for (let k = 0; k < 6; k++) {
    const a = ((60 * k - 30) * Math.PI) / 180;
    k ? g.lineTo(Math.cos(a) * f, Math.sin(a) * f) : g.moveTo(Math.cos(a) * f, Math.sin(a) * f);
  }
  g.closePath();
  g.clip();
}

function poly(g, pts) {
  g.beginPath();
  pts.forEach(([x, y], k) => (k ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.closePath();
}

/** A smooth irregular closed blob (quadratic curves through edge midpoints). */
function blobPath(g, x, y, rx, ry, r, n = 9, wob = 0.3) {
  const pts = [];
  for (let k = 0; k < n; k++) {
    const a = (k / n) * TAU, f = 1 - wob / 2 + r() * wob;
    pts.push([x + Math.cos(a) * rx * f, y + Math.sin(a) * ry * f]);
  }
  g.beginPath();
  const mid = (p, q) => [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
  const m0 = mid(pts[n - 1], pts[0]);
  g.moveTo(m0[0], m0[1]);
  for (let k = 0; k < n; k++) {
    const p = pts[k], m = mid(p, pts[(k + 1) % n]);
    g.quadraticCurveTo(p[0], p[1], m[0], m[1]);
  }
  g.closePath();
}

// --- trees -------------------------------------------------------------------------------------------------------

const DECID = [
  { deep: "#203a17", dark: "#2f5220", mid: "#4f7d2e", light: "#80ab49", hi: "#bcd77d" },
  { deep: "#2a3f16", dark: "#3e5c22", mid: "#678c34", light: "#9bbd55", hi: "#d2e391" },
  { deep: "#1b3416", dark: "#2a4a1f", mid: "#3f6b2c", light: "#6b9a43", hi: "#a6c873" },
  { deep: "#3a3412", dark: "#5c5420", mid: "#8c8132", light: "#bfa54a", hi: "#e7cf82" },
  { deep: "#3c2410", dark: "#6a3c1a", mid: "#a35c2a", light: "#cf8a3e", hi: "#efc27a" },
];
const CONIF = [
  { deep: "#0d2318", dark: "#163423", mid: "#25523a", light: "#3e7650", hi: "#6e9e6e" },
  { deep: "#10281a", dark: "#1b3a26", mid: "#2f5f3a", light: "#4d8455", hi: "#82b078" },
  { deep: "#0c2420", dark: "#132e28", mid: "#1f4a3f", light: "#356c5a", hi: "#629682" },
];
// Native bush: the olive and bottle greens of a podocarp–broadleaf canopy (tawa, kāmahi, rewarewa), and a yellower one.
const NATIVE = [
  { deep: "#0f2414", dark: "#1a3820", mid: "#2a5130", light: "#41703f", hi: "#6f9561" },
  { deep: "#16230f", dark: "#25391c", mid: "#3a5629", light: "#55743b", hi: "#83a061" },
  { deep: "#0e211c", dark: "#173429", mid: "#264f3e", light: "#3d6c52", hi: "#6a9479" },
];
// Beech (tawhai): small dark crowns of the high and southern forest.
const BEECH = [
  { deep: "#16261a", dark: "#22382a", mid: "#36533a", light: "#557550", hi: "#89a37c" },
  { deep: "#1c2616", dark: "#2c3a22", mid: "#475a34", light: "#6a7d4c", hi: "#9fae7c" },
];
// Radiata pine: one even blue-green.
const PINE = [
  { deep: "#0c2220", dark: "#123129", mid: "#1d4a3c", light: "#2f6450", hi: "#5a8a76" },
  { deep: "#0e2420", dark: "#16352b", mid: "#225140", light: "#366c55", hi: "#64927a" },
];
const PODO = { deep: "#1c2410", dark: "#2b3618", mid: "#41512a", light: "#5b6d3a", hi: "#7f9058" };

const LOBES_DECID = [[-0.5, 0.18, 0.72], [0.52, 0.22, 0.7], [0.02, -0.42, 0.78], [-0.22, 0.4, 0.66], [0.28, 0.42, 0.64], [0, 0.02, 0.9]];
// A broad cauliflower dome: wider than tall, many small crowns.
const LOBES_BUSH = [[-0.78, 0.22, 0.5], [0.8, 0.24, 0.5], [-0.42, -0.16, 0.6], [0.44, -0.12, 0.6], [0.02, -0.4, 0.62], [-0.22, 0.36, 0.56], [0.34, 0.38, 0.54], [0, 0.06, 0.78]];

/** Broadleaf tree with its base at (x, y) and height h: trunk, a canopy of shaded lobes, highlight dabs. */
function decidTree(g, x, y, h, pal, px, shadow = true, lobes = LOBES_DECID, trunk = 0.42) {
  if (shadow) softShadow(g, x + h * 0.24, y - h * 0.01, h * 0.42, h * 0.13, 0.34);
  g.fillStyle = "#4a3622";
  g.fillRect(x - h * 0.035, y - h * trunk, h * 0.07, h * trunk);
  g.fillStyle = "#2a1e12";
  g.fillRect(x + h * 0.005, y - h * trunk, h * 0.03, h * trunk);
  const r = h * 0.3, cx = x, cy = y - h * (trunk + 0.22);
  const body = (grow) => {
    g.beginPath();
    for (const [dx, dy, f] of lobes) {
      g.moveTo(cx + dx * r + f * r + grow, cy + dy * r);
      g.arc(cx + dx * r, cy + dy * r, f * r + grow, 0, TAU);
    }
  };
  body(px * 1.1);
  g.fillStyle = "rgba(18,28,10,.8)";
  g.fill();
  body(0);
  g.fillStyle = pal.dark;
  g.fill();
  // Lobes back to front, each lit from the upper left; lobes on the lit side are brighter.
  for (const [dx, dy, f] of [...lobes].sort((p, q) => p[1] - q[1])) {
    const lx = cx + dx * r, ly = cy + dy * r, lr = f * r;
    const gr = g.createRadialGradient(lx - lr * 0.4, ly - lr * 0.45, lr * 0.05, lx, ly, lr * 1.05);
    const lit = dx + dy < -0.2;
    gr.addColorStop(0, lit ? pal.hi : pal.light);
    gr.addColorStop(0.45, lit ? pal.light : pal.mid);
    gr.addColorStop(1, pal.dark);
    g.fillStyle = gr;
    g.beginPath();
    g.arc(lx, ly, lr, 0, TAU);
    g.fill();
  }
  // Dark underside.
  g.save();
  body(0);
  g.clip();
  g.fillStyle = "rgba(10,25,5,.32)";
  g.beginPath();
  g.ellipse(cx + r * 0.25, cy + r * 1.05, r * 1.1, r * 0.55, 0, 0, TAU);
  g.fill();
  g.restore();
  if (h / px > 18) {
    g.fillStyle = pal.hi;
    g.globalAlpha = 0.7;
    for (const [dx, dy, f] of [[-0.45, -0.25, 0.14], [-0.1, -0.7, 0.12], [-0.6, 0.15, 0.1]]) {
      g.beginPath();
      g.arc(cx + dx * r, cy + dy * r, f * r, 0, TAU);
      g.fill();
    }
    g.globalAlpha = 1;
  }
}

/** Conifer with its base at (x, y) and height h: stacked two-tone tiers, optional snow on the tier tops. */
function conifTree(g, x, y, h, pal, px, shadow = true, snow = false) {
  if (shadow) softShadow(g, x + h * 0.26, y, h * 0.34, h * 0.1, 0.34);
  g.fillStyle = "#3a2a1a";
  g.fillRect(x - h * 0.025, y - h * 0.16, h * 0.05, h * 0.16);
  const tiers = 3;
  for (let t = 0; t < tiers; t++) {
    const yb = y - h * (0.1 + t * 0.24);
    const ya = t === tiers - 1 ? y - h : yb - h * (0.42 - t * 0.04);
    const wd = h * (0.25 - t * 0.055);
    const path = () => {
      g.beginPath();
      g.moveTo(x, ya);
      g.quadraticCurveTo(x - wd * 0.3, yb - (yb - ya) * 0.35, x - wd, yb);
      g.lineTo(x - wd * 0.45, yb - h * 0.025);
      g.lineTo(x, yb + h * 0.02);
      g.lineTo(x + wd * 0.45, yb - h * 0.025);
      g.lineTo(x + wd, yb);
      g.quadraticCurveTo(x + wd * 0.3, yb - (yb - ya) * 0.35, x, ya);
      g.closePath();
    };
    path();
    g.strokeStyle = pal.deep;
    g.lineWidth = px * 1.6;
    g.stroke();
    const gr = g.createLinearGradient(x - wd, 0, x + wd, 0);
    gr.addColorStop(0, pal.light);
    gr.addColorStop(0.46, pal.mid);
    gr.addColorStop(0.54, pal.dark);
    gr.addColorStop(1, pal.deep);
    g.fillStyle = gr;
    g.fill();
    if (snow) {
      g.fillStyle = "rgba(245,249,253,.92)";
      g.beginPath();
      g.moveTo(x, ya);
      g.quadraticCurveTo(x - wd * 0.2, ya + (yb - ya) * 0.3, x - wd * 0.55, ya + (yb - ya) * 0.62);
      g.lineTo(x - wd * 0.1, ya + (yb - ya) * 0.45);
      g.lineTo(x + wd * 0.2, ya + (yb - ya) * 0.35);
      g.closePath();
      g.fill();
    }
  }
  if (h / px > 20) {
    g.strokeStyle = pal.hi;
    g.globalAlpha = 0.55;
    g.lineWidth = px;
    g.beginPath();
    g.moveTo(x - h * 0.02, y - h * 0.95);
    g.lineTo(x - h * 0.09, y - h * 0.62);
    g.stroke();
    g.globalAlpha = 1;
  }
}

/** A native broadleaf crown (bush) or a beech: a broad, many-lobed dome on a short trunk. */
function bushTree(g, x, y, h, pal, px, shadow = true) {
  decidTree(g, x, y, h, pal, px, shadow, LOBES_BUSH, 0.3);
}

/** An emergent podocarp (rimu, kahikatea, tōtara): a tall bare trunk and a narrow crown of drooping bronze-olive
 *  tufts, standing above the canopy. */
function podoTree(g, x, y, h, px, shadow = true) {
  if (shadow) softShadow(g, x + h * 0.2, y, h * 0.3, h * 0.09, 0.32);
  g.fillStyle = "#4b3a26";
  g.fillRect(x - h * 0.03, y - h * 0.62, h * 0.06, h * 0.62);
  g.fillStyle = "#2b2014";
  g.fillRect(x + h * 0.004, y - h * 0.62, h * 0.026, h * 0.62);
  const pal = PODO;
  // tufts top → bottom, each a drooping dark ellipse with a lit cap
  const tufts = [[0, -0.98, 0.1], [-0.08, -0.86, 0.13], [0.09, -0.8, 0.12], [-0.05, -0.7, 0.15], [0.07, -0.62, 0.13]];
  for (const [dx, dy, rr] of tufts) {
    const tx = x + dx * h, ty = y + dy * h, r0 = rr * h;
    g.fillStyle = pal.deep;
    g.beginPath();
    g.ellipse(tx + px * 0.6, ty + r0 * 0.15, r0 * 1.12, r0 * 0.78, 0, 0, TAU);
    g.fill();
    const gr = g.createRadialGradient(tx - r0 * 0.4, ty - r0 * 0.35, r0 * 0.05, tx, ty, r0 * 1.1);
    gr.addColorStop(0, pal.hi);
    gr.addColorStop(0.45, pal.light);
    gr.addColorStop(1, pal.dark);
    g.fillStyle = gr;
    g.beginPath();
    g.ellipse(tx, ty, r0, r0 * 0.68, 0, 0, TAU);
    g.fill();
  }
}

/** A tree fern (ponga, mamaku): a slim dark trunk and a crown of long arching fronds. */
function fernTree(g, x, y, h, px, shadow = true) {
  if (shadow) softShadow(g, x + h * 0.25, y, h * 0.42, h * 0.1, 0.3);
  const tx = x + h * 0.03, ty = y - h * 0.42;
  g.strokeStyle = "#3a2a1c";
  g.lineWidth = Math.max(px * 1.2, h * 0.07);
  g.lineCap = "round";
  g.beginPath();
  g.moveTo(x, y);
  g.quadraticCurveTo(x + h * 0.01, y - h * 0.3, tx, ty);
  g.stroke();
  // fronds: back ones darker, front ones lit; each arches up and out, then droops
  const fr = [[-2.6, 0.46, 0], [-0.55, 0.46, 0], [-1.9, 0.42, 0], [-1.25, 0.4, 0], [-1.55, 0.34, 1], [-2.3, 0.5, 1], [-0.85, 0.5, 1],
    [-2.95, 0.42, 2], [-0.2, 0.42, 2], [-2.6, 0.36, 2], [-0.5, 0.36, 2], [-1.6, 0.28, 2]];
  for (const [ang, len, tier] of fr) {
    const L = len * h, ex = tx + Math.cos(ang) * L, ey = ty + Math.sin(ang) * L * 0.55 + L * 0.42;
    const mx = tx + Math.cos(ang) * L * 0.55, my = ty + Math.sin(ang) * L * 0.62 - L * 0.12;
    g.strokeStyle = tier === 0 ? "#1f3a1c" : tier === 1 ? "#3f6e2c" : "#5f8f3a";
    g.lineWidth = Math.max(px * 1.4, h * (tier === 2 ? 0.07 : 0.085));
    g.beginPath();
    g.moveTo(tx, ty);
    g.quadraticCurveTo(mx, my, ex, ey);
    g.stroke();
    if (h / px > 26 && tier) {
      g.strokeStyle = "rgba(190,220,130,.55)";
      g.lineWidth = Math.max(px * 0.8, h * 0.018);
      g.beginPath();
      g.moveTo(tx, ty);
      g.quadraticCurveTo(mx, my - h * 0.02, ex, ey - h * 0.015);
      g.stroke();
    }
  }
  g.lineCap = "butt";
  g.fillStyle = "#6f9a3e";
  g.beginPath();
  g.arc(tx, ty, Math.max(px, h * 0.04), 0, TAU);
  g.fill();
}

/** A radiata pine as planted: a straight trunk and an even, dark blue-green cone. */
function pineTree(g, x, y, h, pal, px, shadow = true) {
  conifTree(g, x, y, h, pal, px, shadow, false);
}

/**
 * A stand of trees. bush: native broadleaf crowns with an emergent podocarp behind and a tree fern at the edge;
 * beech: small dark beech crowns; pine: a plantation block, rows of identical pines at even spacing; decid: willows
 * and poplars; conif/conifsnow: conifers on snowy mountain feet.
 */
function paintClump(g, upx, v, kind) {
  const r = rng(v * 7919 + kind.length * 131 + 7);
  const px = 1 / upx;
  const trees = [];
  if (kind === "pine") {
    const rows = 3, per = 3 + (v % 2), dx = 0.19, dy = 0.085, skew = 0.07;
    for (let rr = 0; rr < rows; rr++) {
      for (let k = 0; k < per; k++) {
        trees.push({ x: (k - (per - 1) / 2) * dx + (rr - 1) * skew, y: (rr - 1) * dy, h: 0.5 + (r() - 0.5) * 0.03, t: "pine", pal: PINE[v % PINE.length] });
      }
    }
  } else {
    const n = 5 + Math.floor(r() * 3);
    for (let k = 0; k < n; k++) {
      const ang = (k / n) * TAU + r() * 0.6;
      const rad = k === 0 ? 0 : 0.6 + r() * 0.4;
      const x = Math.cos(ang) * 0.3 * rad, y = Math.sin(ang) * 0.1 * rad;
      if (kind === "bush") trees.push({ x, y, h: 0.34 + r() * 0.08, t: "bush", pal: NATIVE[Math.floor(r() * NATIVE.length)] });
      else if (kind === "beech") trees.push({ x: x * 0.85, y, h: 0.3 + r() * 0.08, t: "bush", pal: BEECH[Math.floor(r() * BEECH.length)] });
      else {
        const conif = kind.startsWith("conif") || (kind === "mixed" && r() < 0.5);
        trees.push({ x, y, conif, t: conif ? "conif" : "decid", h: conif ? 0.44 + r() * 0.14 : 0.36 + r() * 0.1,
          pal: conif ? CONIF[Math.floor(r() * CONIF.length)] : DECID[Math.floor(r() * 3)] });
      }
    }
    if (kind === "bush") {
      trees.push({ x: (r() - 0.5) * 0.3, y: -0.08, h: 0.6 + r() * 0.08, t: "podo" });
      if (v % 3 !== 2) trees.push({ x: (r() < 0.5 ? -1 : 1) * (0.3 + r() * 0.1), y: 0.1, h: 0.34 + r() * 0.06, t: "fern" });
    }
  }
  trees.sort((p, q) => p.y - q.y);
  softShadow(g, 0.14, 0.03, 0.5, 0.15, 0.3);
  for (const t of trees) softShadow(g, t.x + t.h * 0.24, t.y, t.h * 0.36, t.h * 0.1, 0.22);
  for (const t of trees) {
    if (t.t === "pine") pineTree(g, t.x, t.y, t.h, t.pal, px, false);
    else if (t.t === "conif") conifTree(g, t.x, t.y, t.h, t.pal, px, false, kind === "conifsnow");
    else if (t.t === "bush") bushTree(g, t.x, t.y, t.h, t.pal, px, false);
    else if (t.t === "podo") podoTree(g, t.x, t.y, t.h, px, false);
    else if (t.t === "fern") fernTree(g, t.x, t.y, t.h, px, false);
    else decidTree(g, t.x, t.y, t.h, t.pal, px, false);
  }
}

function paintTree(g, upx, v, kind) {
  const px = 1 / upx;
  switch (kind) {
    case "conif": return conifTree(g, 0, 0, 0.5, CONIF[v % CONIF.length], px);
    case "pine": return pineTree(g, 0, 0, 0.52, PINE[v % PINE.length], px);
    case "bush": return bushTree(g, 0, 0, 0.42, NATIVE[v % NATIVE.length], px);
    case "beech": return bushTree(g, 0, 0, 0.36, BEECH[v % BEECH.length], px);
    case "podo": return podoTree(g, 0, 0, 0.62, px);
    case "fern": return fernTree(g, 0, 0, 0.4, px);
    default: return decidTree(g, 0, 0, 0.44, DECID[v % 3], px);
  }
}

// --- mountains ---------------------------------------------------------------------------------------------------

// Rock palettes. Greywacke ranges are grey; scree = the bare eastern ranges (Mackenzie, Central Otago) with tussock
// dots on the lower slopes; green = bush- or tussock-clad ranges with beech on their feet; fiord = Fiordland's sheer
// bush-clad walls with a waterfall; peak = the big snow-capped summits of the main divide.
const MTN = {
  rock: { lit: "#b9a990", lit2: "#8d7d68", sh: "#5f5246", sh2: "#43392f", line: "#2a2119", snow: 0, h: 0.95 },
  rocksnow: { lit: "#aea89f", lit2: "#837c72", sh: "#5b5752", sh2: "#3d3a37", line: "#24211e", snow: 0.42, h: 1.02 },
  peak: { lit: "#b3aea7", lit2: "#8a847c", sh: "#5c5956", sh2: "#3e3c3a", line: "#211f1d", snow: 0.6, h: 1.24 },
  scree: { lit: "#beb5a4", lit2: "#958b7a", sh: "#635c52", sh2: "#46413a", line: "#28241f", snow: 0, h: 0.86, tussock: true },
  green: { lit: "#a59b85", lit2: "#6c7a4a", sh: "#4f5442", sh2: "#2e3a25", line: "#1d2317", snow: 0, h: 0.9, trees: true },
  greensnow: { lit: "#aaa49a", lit2: "#6f7b52", sh: "#55574d", sh2: "#30392a", line: "#1f2219", snow: 0.36, h: 1.02, trees: true },
  fiord: { lit: "#8f9888", lit2: "#566848", sh: "#3f4a3d", sh2: "#232d20", line: "#121810", snow: 0, h: 1.1, trees: true, falls: true },
  fiordsnow: { lit: "#a3a7a0", lit2: "#5b6c4d", sh: "#454d44", sh2: "#252f22", line: "#121810", snow: 0.3, h: 1.16, trees: true, falls: true },
};
const HAZE = [150, 170, 190];

/** One massif: a main peak, sometimes a hazy shoulder behind and a low spur in front. Base centre at (0, 0). */
function paintMountain(g, upx, v, style) {
  const S = MTN[style] || MTN.rock;
  const r = rng(v * 104729 + style.length * 977 + 3);
  const px = 1 / upx;
  const H = S.h * (0.9 + r() * 0.16);
  const lean = r() < 0.5 ? -1 : 1;
  const peaks = [];
  if (r() < 0.65) peaks.push({ x: lean * (0.36 + r() * 0.1), h: H * (0.5 + r() * 0.2), wl: 0.34 + r() * 0.06, wr: 0.36 + r() * 0.06, haze: 0.24, y: -0.04 });
  peaks.push({ x: (r() - 0.5) * 0.1, h: H, wl: 0.48 + r() * 0.14, wr: 0.46 + r() * 0.14, haze: 0, y: 0 });
  if (r() < 0.45) peaks.push({ x: -lean * (0.36 + r() * 0.1), h: H * (0.3 + r() * 0.12), wl: 0.26, wr: 0.3, haze: 0, y: 0.07, foot: true });
  softShadow(g, 0.28, 0.04, 0.82, 0.17, 0.38);
  for (const p of peaks) drawPeak(g, p, S, r, px);
  // Scree: darken the lower slopes into the ground.
  g.save();
  g.globalCompositeOperation = "source-atop";
  const gr = g.createLinearGradient(0, -0.3, 0, 0.1);
  gr.addColorStop(0, "rgba(30,22,14,0)");
  gr.addColorStop(1, "rgba(30,22,14,.35)");
  g.fillStyle = gr;
  g.fillRect(-1.3, -0.3, 2.6, 0.6);
  g.restore();
  if (S.tussock && upx > 24) {
    // Sparse tussock and matagouri dots on the lower slopes.
    for (let k = 0, n = 7 + Math.floor(r() * 6); k < n; k++) {
      const x = (r() - 0.5) * 1.05, y = -0.02 - r() * 0.16 * (1 - Math.abs(x));
      const br = Math.max(px * 1.4, 0.014 + r() * 0.01);
      g.fillStyle = "rgba(40,44,24,.55)";
      g.beginPath();
      g.arc(x + br * 0.4, y + br * 0.3, br, 0, TAU);
      g.fill();
      g.fillStyle = k % 3 ? "#b49a56" : "#6b7046";
      g.beginPath();
      g.arc(x, y, br, 0, TAU);
      g.fill();
    }
  }
  if (S.trees) {
    const n = 5 + Math.floor(r() * 3);
    const ts = [];
    for (let k = 0; k < n; k++) ts.push([(k / (n - 1) - 0.5) * 1.05 + (r() - 0.5) * 0.1, 0.03 + r() * 0.1, 0.17 + r() * 0.09]);
    ts.sort((p, q) => p[1] - q[1]);
    for (const [tx, ty, th] of ts) {
      if (S.snow > 0 && r() < 0.4) conifTree(g, tx, ty, th, CONIF[Math.floor(r() * CONIF.length)], px, true, true);
      else bushTree(g, tx, ty, th * 0.8, (S.falls ? NATIVE : BEECH)[Math.floor(r() * 2)], px, true);
    }
  }
  if (S.falls) {
    // A waterfall down the lit face of the main peak, with spray at its foot.
    const main = peaks.find((p) => !p.haze && !p.foot) || peaks[0];
    const fx = main.x - main.wl * 0.32, fy0 = -main.h * 0.52, fy1 = -0.05;
    g.strokeStyle = "rgba(240,248,255,.85)";
    g.lineWidth = Math.max(px * 1.2, 0.014);
    g.beginPath();
    g.moveTo(fx, fy0);
    g.bezierCurveTo(fx - 0.03, fy0 * 0.7, fx + 0.025, fy0 * 0.35, fx - 0.01, fy1);
    g.stroke();
    g.fillStyle = "rgba(235,245,250,.45)";
    g.beginPath();
    g.ellipse(fx - 0.01, fy1, 0.05, 0.018, 0, 0, TAU);
    g.fill();
  }
}

function drawPeak(g, p, S, r, px) {
  const by = p.y, sx = p.x, sy = by - p.h;
  const col = (c) => css(p.haze ? mix(C(c), HAZE, p.haze) : C(c));
  const L = [[sx - p.wl, by]], Rr = [];
  for (const t of [0.28, 0.52, 0.76]) {
    L.push([sx - p.wl * (1 - t) + (r() - 0.5) * 0.05, by - p.h * t + (r() - 0.5) * p.h * 0.1]);
    Rr.push([sx + p.wr * (1 - t) + (r() - 0.5) * 0.05, by - p.h * t + (r() - 0.5) * p.h * 0.1]);
  }
  Rr.reverse(); // summit → base
  const top = [sx, sy];
  const rEnd = sx + p.wr * (0.15 + r() * 0.15);
  const ridge = [top];
  for (const t of [0.22, 0.45, 0.7]) ridge.push([sx + (rEnd - sx) * t + (r() - 0.5) * 0.09, sy + p.h * t]);
  ridge.push([rEnd, by]);
  const lit = [...L, top, ...ridge.slice(1)];
  const shd = [top, ...Rr, [sx + p.wr, by], ...ridge.slice(1).reverse()];
  const sil = [...L, top, ...Rr, [sx + p.wr, by]];

  // Outline under the faces, then the lit and shaded faces.
  g.beginPath();
  sil.forEach(([x, y], k) => (k ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.strokeStyle = S.line;
  g.globalAlpha = p.haze ? 0.45 : 0.8;
  g.lineWidth = px * 2.2;
  g.stroke();
  g.globalAlpha = 1;
  let gr = g.createLinearGradient(sx - p.wl * 0.4, sy, sx - p.wl * 0.2, by);
  gr.addColorStop(0, col(S.lit));
  gr.addColorStop(1, col(S.lit2));
  poly(g, lit);
  g.fillStyle = gr;
  g.fill();
  gr = g.createLinearGradient(sx, sy, sx + p.wr * 0.4, by);
  gr.addColorStop(0, col(S.sh));
  gr.addColorStop(1, col(S.sh2));
  poly(g, shd);
  g.fillStyle = gr;
  g.fill();

  // Gullies on both faces.
  g.lineWidth = Math.max(px, 0.012);
  for (let k = 1; k < ridge.length - 1; k++) {
    const [rx, ry] = ridge[k];
    g.beginPath();
    g.moveTo(rx, ry);
    g.quadraticCurveTo(rx - 0.06, ry + 0.08, rx - 0.12 - r() * 0.1, ry + 0.16 + r() * 0.1);
    g.strokeStyle = col(S.sh);
    g.globalAlpha = 0.55;
    g.stroke();
    g.beginPath();
    g.moveTo(rx + 0.02, ry + 0.02);
    g.quadraticCurveTo(rx + 0.08, ry + 0.1, rx + 0.12 + r() * 0.08, ry + 0.18 + r() * 0.08);
    g.strokeStyle = "rgba(255,255,255,.5)";
    g.globalAlpha = 0.28;
    g.stroke();
    g.globalAlpha = 1;
  }

  // Snow cap: everything above a jagged snow line, white on the lit face and blue-grey in shade.
  const snowF = S.snow * (p.foot ? 0 : p.haze ? 0.85 : 1);
  if (snowF > 0) {
    const y0 = sy + p.h * snowF;
    const cap = new Path2D();
    cap.moveTo(sx - p.wl - 0.2, sy - 0.2);
    cap.lineTo(sx + p.wr + 0.2, sy - 0.2);
    cap.lineTo(sx + p.wr + 0.2, y0 - p.h * 0.08);
    const n = 9;
    for (let k = 0; k <= n; k++) {
      const xx = sx + p.wr + 0.1 - ((p.wl + p.wr + 0.2) * k) / n;
      const drip = k % 2 ? p.h * (0.05 + r() * 0.09) : -p.h * (0.02 + r() * 0.04);
      cap.lineTo(xx, y0 + drip - (xx - sx) * 0.12);
    }
    cap.lineTo(sx - p.wl - 0.2, y0);
    cap.closePath();
    for (const [face, color] of [[lit, "#f6f9fc"], [shd, "#aebfd4"]]) {
      g.save();
      poly(g, face);
      g.clip();
      g.fillStyle = p.haze ? css(mix(C(color), HAZE, p.haze * 0.6)) : color;
      g.fill(cap);
      g.restore();
    }
  }

  // Sunlit ridge highlight near the summit.
  g.beginPath();
  g.moveTo(L[2][0], L[2][1]);
  g.lineTo(L[3][0], L[3][1]);
  g.lineTo(top[0], top[1]);
  g.strokeStyle = snowF > 0 ? "rgba(255,255,255,.85)" : "rgba(255,240,210,.45)";
  g.lineWidth = Math.max(px * 1.2, 0.012);
  g.stroke();
}

function hillPalette(cv, c) {
  const dry = cv === COVER.SCRUB || cv === COVER.BARREN;
  const ice = cv === COVER.ICE;
  // Unknown / foreign land keeps its own (elevation-ramp) hue, only darkened.
  const pull = cv === COVER.NONE ? 0 : 0.38;
  const base = ice ? shade(c, -0.08) : shade(mix(c, dry ? [170, 128, 72] : [100, 116, 54], pull), -0.1);
  return {
    hi: mix(shade(base, 0.24), WARM, 0.22), light: mix(shade(base, 0.12), WARM, 0.12), base,
    dark: mix(shade(base, -0.3), COOL, 0.14), deep: mix(shade(base, -0.5), COOL, 0.2), dry, ice,
  };
}

/** One hill (base centre at 0, 0): a main mound, sometimes a shoulder behind and a knoll in front. */
function paintHill(g, upx, v, toneKey) {
  const [cvStr, ...rgb] = toneKey.split(".");
  const cv = +cvStr;
  const T = hillPalette(cv, rgb.map(Number));
  const r = rng(v * 613 + cv * 37 + 11);
  const px = 1 / upx;
  const mounds = [];
  if (v % 3 === 0) mounds.push({ x: 0.3 + r() * 0.1, w: 0.3 + r() * 0.06, h: 0.16 + r() * 0.05, y: -0.04 });
  mounds.push({ x: (r() - 0.5) * 0.08, w: 0.46 + r() * 0.1, h: 0.26 + r() * 0.08, y: 0 });
  if (v % 4 === 1) mounds.push({ x: -0.36 - r() * 0.05, w: 0.24, h: 0.11 + r() * 0.04, y: 0.05 });
  for (const m of mounds) softShadow(g, m.x + m.w * 0.35, m.y + 0.02, m.w * 0.95, 0.11, 0.34);
  for (const m of mounds) paintMound(g, m, T, r, px, upx);
}

function paintMound(g, { x, y, w, h }, T, r, px, upx) {
  const top = x - w * 0.12 + (r() - 0.5) * 0.08;
  const path = new Path2D();
  path.moveTo(x - w, y);
  path.bezierCurveTo(x - w * 0.62, y - h * 0.78, top - w * 0.28, y - h * 1.02, top, y - h);
  path.bezierCurveTo(top + w * 0.36, y - h * 0.98, x + w * 0.72, y - h * 0.45, x + w, y);
  path.quadraticCurveTo(x, y + h * 0.12, x - w, y);
  path.closePath();
  g.strokeStyle = css(T.deep, 0.6);
  g.lineWidth = px * 2;
  g.stroke(path);
  let gr = g.createLinearGradient(x - w, y - h, x + w * 0.6, y);
  gr.addColorStop(0, css(T.light));
  gr.addColorStop(0.45, css(T.base));
  gr.addColorStop(1, css(T.dark));
  g.fillStyle = gr;
  g.fill(path);
  g.save();
  g.clip(path);
  // Shadow side: right of a soft terminator through the summit.
  gr = g.createLinearGradient(top + w * 0.05, 0, x + w * 0.85, 0);
  gr.addColorStop(0, css(T.dark, 0));
  gr.addColorStop(0.35, css(T.dark, 0.55));
  gr.addColorStop(1, css(T.deep, 0.75));
  g.fillStyle = gr;
  g.fillRect(x - w, y - h * 1.2, w * 2.2, h * 1.4);
  // Sunlit upper-left slope, and the foot darkening into the ground.
  gr = g.createRadialGradient(top - w * 0.25, y - h * 0.85, 0, top - w * 0.2, y - h * 0.7, w * 0.55);
  gr.addColorStop(0, css(T.hi, 0.7));
  gr.addColorStop(1, css(T.hi, 0));
  g.fillStyle = gr;
  g.fillRect(x - w, y - h * 1.2, w * 2.2, h * 1.4);
  gr = g.createLinearGradient(0, y - h * 0.35, 0, y);
  gr.addColorStop(0, css(T.deep, 0));
  gr.addColorStop(1, css(T.deep, 0.35));
  g.fillStyle = gr;
  g.fillRect(x - w, y - h * 0.35, w * 2.2, h * 0.5);
  // Surface: scrub and tussock dots on dry hills, grass strokes on green ones.
  if (upx * w > 20 && !T.ice) {
    const prof = (t) => Math.sin(Math.PI * (0.12 + t * 0.76));
    if (T.dry) {
      for (let k = 0, n = 6 + Math.floor(r() * 6); k < n; k++) {
        const t = r(), gx = x - w * 0.8 + t * w * 1.6, gy = y - h * (0.15 + r() * 0.7) * prof(t);
        const br = Math.max(px * 1.3, 0.016 + r() * 0.012);
        g.fillStyle = css(T.deep, 0.5);
        g.beginPath();
        g.arc(gx + br * 0.5, gy + br * 0.35, br, 0, TAU);
        g.fill();
        g.fillStyle = k % 3 ? "#7a8352" : "#5d6942";
        g.beginPath();
        g.arc(gx, gy, br, 0, TAU);
        g.fill();
        if (br / px > 3) {
          g.fillStyle = "rgba(205,212,160,.6)";
          g.beginPath();
          g.arc(gx - br * 0.35, gy - br * 0.35, br * 0.35, 0, TAU);
          g.fill();
        }
      }
    } else {
      g.lineWidth = Math.max(px, 0.01);
      for (let k = 0; k < 16; k++) {
        const t = r(), gx = x - w * 0.8 + t * w * 1.6, gy = y - h * (0.1 + r() * 0.75) * prof(t);
        g.strokeStyle = k % 2 ? css(T.hi, 0.5) : css(T.deep, 0.35);
        g.beginPath();
        g.moveTo(gx, gy);
        g.lineTo(gx - 0.008, gy - 0.035);
        g.stroke();
      }
    }
  }
  g.restore();
  // Sunlit crest.
  g.beginPath();
  g.moveTo(x - w * 0.82, y - h * 0.3);
  g.bezierCurveTo(x - w * 0.6, y - h * 0.78, top - w * 0.28, y - h * 1.0, top + w * 0.1, y - h * 0.99);
  g.strokeStyle = css(T.hi, 0.8);
  g.lineWidth = Math.max(px * 1.4, 0.014);
  g.stroke();
}

// --- forested ridges ---------------------------------------------------------------------------------------------

/**
 * A long, low, tree-crowned ridge centred on its base line at (0, 0), running along RIDGE_ANG[ai] (R units, about
 * 1.7 R long). The face toward the viewer grades from a lit crest to a dark foot with a clear shadow line along the
 * base; crowns of trees stand along the crest. arg = "kind|angle index|density" (kind: decid / conif / mixed;
 * density: d dense, s sparse).
 */
function paintRidge(g, upx, v, arg) {
  const [kind, ais, dens] = arg.split("|");
  const ai = +ais, ang = RIDGE_ANG[ai];
  const r = rng(v * 4241 + ai * 71 + kind.length * 13 + (dens === "d" ? 5 : 0) + 1);
  const px = 1 / upx;
  const ux = Math.cos(ang), uy = Math.sin(ang), nx = -uy, ny = ux; // n: toward the viewer (down the screen)
  const L = 0.82 + r() * 0.1, H = 0.2 + r() * 0.07, wf = 0.17 + r() * 0.04;
  const k1 = 5 + r() * 4, p1 = r() * TAU, k2 = 11 + r() * 5, p2 = r() * TAU;
  const pal = kind === "conif" ? CONIF[v % 2] : DECID[v % 3];
  const N = 30, crest = [], foot = [], envs = [];
  for (let k = 0; k <= N; k++) {
    const t = -1 + (2 * k) / N, env = Math.pow(1 - t * t, 0.55);
    const prof = env * (1 + 0.13 * Math.sin(t * k1 + p1) + 0.06 * Math.sin(t * k2 + p2));
    const bx = ux * t * L, by = uy * t * L, fw = wf * (0.35 + 0.65 * env);
    crest.push([bx, by - H * prof]);
    foot.push([bx + nx * fw, by + ny * fw]);
    envs.push(env);
  }
  // Cast shadow down-right of the whole ridge.
  g.save();
  g.translate(nx * wf * 0.9 + 0.06, ny * wf * 0.9 + 0.02);
  g.rotate(ang);
  softShadow(g, 0, 0, L * 1.05, wf * 0.95, 0.42);
  g.restore();
  const face = new Path2D();
  crest.forEach(([x, y], k) => (k ? face.lineTo(x, y) : face.moveTo(x, y)));
  for (let k = N; k >= 0; k--) face.lineTo(foot[k][0], foot[k][1]);
  face.closePath();
  g.strokeStyle = css(C(pal.deep), 0.85);
  g.lineWidth = px * 2.2;
  g.stroke(face);
  let gr = g.createLinearGradient(0, -H, nx * wf, ny * wf);
  gr.addColorStop(0, pal.light);
  gr.addColorStop(0.35, pal.mid);
  gr.addColorStop(0.75, pal.dark);
  gr.addColorStop(1, pal.deep);
  g.fillStyle = gr;
  g.fill(face);
  g.save();
  g.clip(face);
  // Light from the upper left: the western end brighter, the eastern end cooler.
  gr = g.createLinearGradient(-ux * L, -uy * L, ux * L, uy * L);
  gr.addColorStop(0, "rgba(255,240,190,.2)");
  gr.addColorStop(0.5, "rgba(255,240,190,0)");
  gr.addColorStop(1, "rgba(10,20,40,.22)");
  g.fillStyle = gr;
  g.fillRect(-1.3, -1.1, 2.6, 2.3);
  // Canopy texture on the face: dark dabs with lit tops, plus a few gullies running down.
  const dabs = Math.round((dens === "d" ? 90 : 55) * Math.min(1, upx / 40));
  for (let k = 0; k < dabs; k++) {
    const q = Math.floor(r() * N), s = 0.12 + r() * 0.85;
    const cx = crest[q][0] + (foot[q][0] - crest[q][0]) * s, cy = crest[q][1] + (foot[q][1] - crest[q][1]) * s;
    const br = Math.max(px * 1.2, 0.02 + r() * 0.015);
    g.fillStyle = css(C(pal.deep), 0.45);
    g.beginPath();
    g.arc(cx + br * 0.3, cy + br * 0.3, br, 0, TAU);
    g.fill();
    g.fillStyle = css(C(pal.light), 0.4);
    g.beginPath();
    g.arc(cx - br * 0.3, cy - br * 0.35, br * 0.6, 0, TAU);
    g.fill();
  }
  g.strokeStyle = css(C(pal.deep), 0.35);
  g.lineWidth = Math.max(px, 0.01);
  for (let k = 0; k < 4; k++) {
    const q = 4 + Math.floor(r() * (N - 8));
    g.beginPath();
    g.moveTo(crest[q][0], crest[q][1] + 0.02);
    g.quadraticCurveTo(crest[q][0] + 0.03, (crest[q][1] + foot[q][1]) / 2, foot[q][0] + 0.02, foot[q][1]);
    g.stroke();
  }
  g.restore();
  // Lit crest line (upper-left edge) and the shadow line along the foot.
  g.beginPath();
  for (let k = 1; k <= Math.round(N * 0.75); k++) (k > 1 ? g.lineTo : g.moveTo).call(g, crest[k][0], crest[k][1]);
  g.strokeStyle = css(C(pal.hi), 0.85);
  g.lineWidth = Math.max(px * 1.5, 0.012);
  g.stroke();
  g.beginPath();
  foot.forEach(([x, y], k) => (k ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.strokeStyle = "rgba(12,20,8,.6)";
  g.lineWidth = Math.max(px * 1.5, 0.012);
  g.stroke();
  // Crowns along the crest, back to front.
  const step = dens === "d" ? 0.07 : 0.11;
  const crowns = [];
  for (let t = -0.94; t <= 0.94; t += step * (0.75 + r() * 0.5)) {
    const q = Math.round(((t + 1) / 2) * N), env = envs[q];
    if (env < 0.3 && r() < 0.5) continue;
    const conif = kind === "conif" || (kind === "mixed" && r() < 0.5);
    crowns.push({
      x: crest[q][0] + (r() - 0.5) * 0.02, y: crest[q][1] + 0.012 + r() * 0.025, s: (0.055 + r() * 0.028) * (0.6 + 0.4 * env), conif,
      pal: conif ? CONIF[Math.floor(r() * CONIF.length)] : DECID[Math.floor(r() * (kind === "mixed" ? 5 : 4))],
    });
  }
  crowns.sort((p, q) => p.y - q.y);
  for (const c of crowns) crown(g, c.x, c.y, c.s, c.pal, c.conif, px);
}

/** A small tree crown with its base at (x, y), height ~s: a two-tone spire or a round lit ball, outlined. */
function crown(g, x, y, s, pal, conif, px) {
  if (conif) {
    const w2 = s * 0.42, tip = y - s * 1.45;
    poly(g, [[x, tip], [x + w2, y], [x - w2, y]]);
    g.strokeStyle = pal.deep;
    g.lineWidth = px * 1.4;
    g.stroke();
    const gr = g.createLinearGradient(x - w2, 0, x + w2, 0);
    gr.addColorStop(0, pal.light);
    gr.addColorStop(0.48, pal.mid);
    gr.addColorStop(0.52, pal.dark);
    gr.addColorStop(1, pal.deep);
    g.fillStyle = gr;
    g.fill();
    return;
  }
  const cr = s * 0.62, cy = y - cr * 0.9;
  g.beginPath();
  g.arc(x, cy, cr + px * 1.1, 0, TAU);
  g.fillStyle = pal.deep;
  g.fill();
  const gr = g.createRadialGradient(x - cr * 0.4, cy - cr * 0.45, cr * 0.05, x, cy, cr);
  gr.addColorStop(0, pal.hi);
  gr.addColorStop(0.45, pal.mid);
  gr.addColorStop(1, pal.dark);
  g.fillStyle = gr;
  g.beginPath();
  g.arc(x, cy, cr, 0, TAU);
  g.fill();
}

// --- small cover stamps -----------------------------------------------------------------------------------------

function paintTuft(g, upx, v, kind) {
  const r = rng(v * 97 + kind.length * 13 + 3);
  const px = 1 / upx;
  softShadow(g, 0.05, 0.005, 0.13, 0.035, 0.26);
  const n = 11;
  const tips = [];
  for (let k = 0; k < n; k++) {
    const bx = (r() - 0.5) * 0.13, lean = bx * 0.9 + (r() - 0.5) * 0.1, hh = 0.11 + r() * 0.1;
    const wd = Math.max(0.011, px * 1.3);
    g.beginPath();
    g.moveTo(bx - wd, 0);
    g.quadraticCurveTo(bx + lean * 0.25, -hh * 0.6, bx + lean, -hh);
    g.quadraticCurveTo(bx + lean * 0.25 + wd * 0.6, -hh * 0.55, bx + wd, 0);
    g.closePath();
    g.fillStyle = k < n * 0.4 ? "#3f5a22" : k < n * 0.75 ? "#6f9238" : "#a8c660";
    g.fill();
    tips.push([bx + lean, -hh]);
  }
  if (kind === "flowers") {
    const cols = ["#f4dc5c", "#fbf6ea", "#c79ade", "#f0a04a"];
    for (let k = 0; k < 4; k++) {
      const [tx, ty] = tips[n - 1 - k];
      g.fillStyle = cols[(v + k) % cols.length];
      g.beginPath();
      g.arc(tx, ty, Math.max(0.014, px * 1.4), 0, TAU);
      g.fill();
    }
  }
}

/** Mānuka / kānuka scrub: a few tight, fine-leaved dark-olive shrubs, white-flowered up close. */
function paintManuka(g, upx, v) {
  const r = rng(v * 151 + 9);
  const px = 1 / upx;
  const blobs = [];
  const n = 3 + Math.floor(r() * 2);
  for (let k = 0; k < n; k++) blobs.push([(r() - 0.5) * 0.2, -(r() * 0.04), 0.04 + r() * 0.03, 1.2 + r() * 0.5]);
  blobs.sort((p, q) => p[1] - q[1]);
  for (const [bx, by, br] of blobs) softShadow(g, bx + br * 0.8, by + 0.005, br * 1.4, br * 0.45, 0.28);
  for (const [bx, by, br, tall] of blobs) {
    const cy = by - br * tall;
    g.beginPath();
    g.ellipse(bx, cy, br + px * 1.1, br * tall + px * 1.1, 0, 0, TAU);
    g.fillStyle = "rgba(24,34,16,.8)";
    g.fill();
    const gr = g.createRadialGradient(bx - br * 0.4, cy - br * 0.6, br * 0.05, bx, cy, br * tall);
    gr.addColorStop(0, "#9aa868");
    gr.addColorStop(0.45, "#5d6e3a");
    gr.addColorStop(1, "#33421f");
    g.fillStyle = gr;
    g.beginPath();
    g.ellipse(bx, cy, br, br * tall, 0, 0, TAU);
    g.fill();
    if (upx > 30) {
      g.fillStyle = "rgba(250,248,240,.9)";
      for (let k = 0; k < 5; k++) {
        g.beginPath();
        g.arc(bx + (r() - 0.5) * br * 1.4, cy + (r() - 0.6) * br * tall * 1.3, Math.max(px * 0.8, 0.006), 0, TAU);
        g.fill();
      }
    }
  }
}

/** A tall tussock (Chionochloa): a dome of fine, arching golden blades with an olive heart. */
function paintTussock(g, upx, v) {
  const r = rng(v * 263 + 41);
  const px = 1 / upx;
  softShadow(g, 0.06, 0.005, 0.2, 0.05, 0.28);
  const n = 26;
  const cols = ["#6b6a34", "#8d8344", "#b39c55", "#cdb56a", "#e2cf8c"];
  const lw = Math.max(px * 1.1, 0.01);
  for (let k = 0; k < n; k++) {
    const t = k / (n - 1); // back (dark) to front (light)
    const bx = (r() - 0.5) * 0.1;
    const ang = -Math.PI / 2 + (r() - 0.5) * 2.4; // fan of blades
    const len = 0.14 + r() * 0.08;
    const ex = bx + Math.cos(ang) * len * 1.25, ey = Math.sin(ang) * len * 0.95;
    const droop = Math.abs(Math.cos(ang)) * len * 0.5;
    g.strokeStyle = cols[Math.min(cols.length - 1, Math.floor(t * cols.length))];
    g.lineWidth = lw;
    g.beginPath();
    g.moveTo(bx, 0);
    g.quadraticCurveTo(bx + Math.cos(ang) * len * 0.5, ey * 1.1 - droop * 0.2, ex, ey + droop);
    g.stroke();
  }
}

/**
 * A volcanic cone (R units, base centre at 0, 0): concave flanks rising to a crater rim, gullies running down,
 * scoria and snow on top. id picks the volcano: taranaki (the near-perfect cone, a ring of bush round its foot),
 * ruapehu (broad, a ragged summit plateau and a crater lake), ngauruhoe (small, steep, dark scoria), putauaki (a
 * bush-clad cone).
 */
function paintCone(g, upx, v, id) {
  const V = VOLCANOES.find((q) => q.id === id) || VOLCANOES[0];
  const r = rng(id.length * 977 + 31);
  const px = 1 / upx;
  const H = V.broad ? 1.3 : 1.5, bw = V.broad ? 1.6 : 1.45, tw = V.broad ? 0.34 : V.scoria ? 0.08 : 0.11;
  softShadow(g, 0.35, 0.06, bw * 1.1, 0.26, 0.4);
  // silhouette: concave flanks (gentle at the foot, steep near the top); Ruapehu's top is a ragged plateau
  const top = -H;
  const sil = new Path2D();
  sil.moveTo(-bw, 0);
  sil.quadraticCurveTo(-tw - 0.42, -0.1, -tw, top + (V.broad ? 0.08 : 0));
  if (V.broad) {
    sil.lineTo(-tw * 0.55, top - 0.06);
    sil.lineTo(-tw * 0.15, top + 0.03);
    sil.lineTo(tw * 0.25, top - 0.09);
    sil.lineTo(tw * 0.62, top + 0.02);
  }
  sil.lineTo(tw, top + (V.broad ? 0.06 : 0));
  sil.quadraticCurveTo(tw + 0.42, -0.1, bw, 0);
  sil.quadraticCurveTo(0, 0.12, -bw, 0);
  sil.closePath();
  const rock = V.scoria ? ["#8b6f5c", "#5e4436", "#3a2a22"] : V.bush ? ["#7d8462", "#566044", "#343c2a"] : ["#a59d8c", "#77705f", "#4a463c"];
  g.strokeStyle = "rgba(20,16,10,.8)";
  g.lineWidth = px * 2.2;
  g.stroke(sil);
  let gr = g.createLinearGradient(-bw * 0.6, top, bw * 0.4, 0);
  gr.addColorStop(0, rock[0]);
  gr.addColorStop(0.55, rock[1]);
  gr.addColorStop(1, rock[2]);
  g.fillStyle = gr;
  g.fill(sil);
  g.save();
  g.clip(sil);
  // shade the right flank (light from the upper left)
  gr = g.createLinearGradient(tw * 0.2, 0, bw, 0);
  gr.addColorStop(0, "rgba(16,20,24,0)");
  gr.addColorStop(0.25, "rgba(16,20,24,.34)");
  gr.addColorStop(1, "rgba(16,20,24,.5)");
  g.fillStyle = gr;
  g.fillRect(0, top - 0.2, bw + 0.2, -top + 0.4);
  // the bush ring (Taranaki, Putauaki): a dark green skirt with a bumpy upper edge
  if (V.bush) {
    const bh = id === "putauaki" ? H * 0.8 : H * 0.36;
    const bp = new Path2D();
    bp.moveTo(-bw - 0.1, 0.2);
    for (let k = 0, n = 26; k <= n; k++) {
      const xx = -bw - 0.1 + ((2 * bw + 0.2) * k) / n;
      bp.lineTo(xx, -bh * (1 - Math.abs(xx) / (bw * 1.6)) + (k % 2 ? 0.03 : -0.02) * (0.5 + r()));
    }
    bp.lineTo(bw + 0.1, 0.2);
    bp.closePath();
    gr = g.createLinearGradient(-bw, -bh, bw * 0.6, 0);
    gr.addColorStop(0, "#5f8a45");
    gr.addColorStop(0.5, "#355f32");
    gr.addColorStop(1, "#1b3a20");
    g.fillStyle = gr;
    g.fill(bp);
    if (upx > 18) {
      for (let k = 0; k < 40; k++) {
        const xx = (r() - 0.5) * 2 * bw, yy = -r() * bh * (1 - Math.abs(xx) / (bw * 1.6));
        g.fillStyle = k % 2 ? "rgba(150,190,100,.35)" : "rgba(10,30,10,.3)";
        g.beginPath();
        g.arc(xx, yy, Math.max(px, 0.03), 0, TAU);
        g.fill();
      }
    }
  }
  // gullies radiating down from the rim
  g.lineWidth = Math.max(px, 0.012);
  for (let k = 0; k < 14; k++) {
    const t = (k + 0.5) / 14 - 0.5;
    const x0 = t * tw * 2, x1 = t * bw * 2.1;
    g.strokeStyle = t < 0 ? "rgba(255,255,255,.22)" : "rgba(20,16,12,.28)";
    g.beginPath();
    g.moveTo(x0, top + 0.04);
    g.quadraticCurveTo(x0 + (x1 - x0) * 0.25, top * 0.45, x1, -0.02);
    g.stroke();
  }
  // snow cap with drips, white on the lit flank and blue-grey in shade
  if (V.snow > 0) {
    const sy = top + H * V.snow;
    const cap = new Path2D();
    cap.moveTo(-bw, top - 0.3);
    cap.lineTo(bw, top - 0.3);
    cap.lineTo(bw, sy);
    const n = 15;
    for (let k = 0; k <= n; k++) {
      const xx = bw - (2 * bw * k) / n;
      cap.lineTo(xx, sy + (k % 2 ? H * (0.06 + r() * 0.1) : -H * (0.02 + r() * 0.03)) + Math.abs(xx) * 0.05);
    }
    cap.closePath();
    g.fillStyle = "#f4f8fc";
    g.fill(cap);
    g.save();
    g.clip(cap);
    gr = g.createLinearGradient(0, 0, bw * 0.8, 0);
    gr.addColorStop(0, "rgba(150,172,200,0)");
    gr.addColorStop(0.3, "rgba(150,172,200,.75)");
    gr.addColorStop(1, "rgba(120,145,180,.9)");
    g.fillStyle = gr;
    g.fillRect(0, top - 0.3, bw + 0.2, H);
    g.restore();
  }
  g.restore();
  // crater rim, and Ruapehu's crater lake
  g.fillStyle = V.scoria ? "#3a2620" : "rgba(60,56,52,.85)";
  g.beginPath();
  g.ellipse(V.broad ? 0.04 : 0, top + 0.02, tw * (V.broad ? 0.45 : 0.85), tw * 0.28, 0, 0, TAU);
  g.fill();
  if (V.lake) {
    g.fillStyle = "#7fc6c8";
    g.beginPath();
    g.ellipse(0.04, top + 0.025, tw * 0.3, tw * 0.15, 0, 0, TAU);
    g.fill();
  }
  // lit ridge line on the left flank
  g.beginPath();
  g.moveTo(-tw, top + 0.02);
  g.quadraticCurveTo(-tw - 0.2, top * 0.55, -tw - 0.38, top * 0.25);
  g.strokeStyle = V.snow > 0 ? "rgba(255,255,255,.8)" : "rgba(255,240,210,.45)";
  g.lineWidth = Math.max(px * 1.2, 0.014);
  g.stroke();
}

/** A valley glacier's tongue (R units, upright; top at the foot of the peaks): white ice narrowing to a grey-blue
 *  snout, crevasse bands, dark moraine stripes along its edges. */
function paintGlacier(g, upx, v) {
  const r = rng(v * 383 + 17);
  const px = 1 / upx;
  const bend = (r() - 0.5) * 0.2;
  // a ribbon of ice that keeps its width down the valley and ends in a rounded snout; its top fades into the snow
  const tongue = new Path2D();
  tongue.moveTo(-0.3, -0.4);
  tongue.bezierCurveTo(-0.16, -0.22, -0.2 + bend, -0.02, -0.12 + bend, 0.14);
  tongue.quadraticCurveTo(-0.06 + bend, 0.27, 0.06 + bend, 0.25);
  tongue.quadraticCurveTo(0.14 + bend, 0.22, 0.12 + bend, 0.1);
  tongue.bezierCurveTo(0.08 + bend, -0.06, 0.16, -0.22, 0.32, -0.4);
  tongue.closePath();
  // grey outwash gravel below the snout
  g.fillStyle = "rgba(150,146,136,.55)";
  g.beginPath();
  g.ellipse(0.02 + bend, 0.27, 0.16, 0.05, 0, 0, TAU);
  g.fill();
  g.strokeStyle = "rgba(70,72,76,.55)";
  g.lineWidth = Math.max(px * 2, 0.022); // lateral moraine
  g.stroke(tongue);
  const gr = g.createLinearGradient(0, -0.4, 0, 0.26);
  gr.addColorStop(0, "rgba(246,250,255,0)");
  gr.addColorStop(0.25, "rgba(240,246,252,.92)");
  gr.addColorStop(0.75, "rgba(206,222,236,.95)");
  gr.addColorStop(1, "rgba(150,172,190,.95)");
  g.fillStyle = gr;
  g.fill(tongue);
  g.save();
  g.clip(tongue);
  g.lineWidth = Math.max(px, 0.01);
  for (let k = 0; k < 7; k++) {
    const yy = -0.28 + k * 0.075;
    g.strokeStyle = "rgba(90,130,170,.45)";
    g.beginPath();
    g.moveTo(-0.4, yy);
    g.quadraticCurveTo(0.02 + bend * (k / 7), yy + 0.06, 0.45, yy);
    g.stroke();
  }
  // a medial moraine
  g.strokeStyle = "rgba(80,80,84,.5)";
  g.lineWidth = Math.max(px * 1.2, 0.012);
  g.beginPath();
  g.moveTo(0.03, -0.34);
  g.quadraticCurveTo(0.02 + bend, 0, 0.05 + bend, 0.24);
  g.stroke();
  g.restore();
}

/** Vine rows (Marlborough, Hawke's Bay, Central Otago): a block of pale ground with parallel rows of vines. */
function paintVines(g, upx, v) {
  const r = rng(v * 709 + 3);
  const px = 1 / upx;
  const ang = -0.35 + (v % 3) * 0.12;
  const blk = [[-0.42, -0.08], [0.06, -0.3], [0.5, 0.0], [0.02, 0.3]].map(([x, y]) => [x + (r() - 0.5) * 0.06, y + (r() - 0.5) * 0.04]);
  poly(g, blk);
  g.fillStyle = "rgba(196,178,128,.7)";
  g.fill();
  g.save();
  poly(g, blk);
  g.clip();
  const ux = Math.cos(ang), uy = Math.sin(ang) * 0.6, nx = -uy, ny = ux;
  const lw = Math.max(px * 1.3, 0.016);
  for (let k = -9; k <= 9; k++) {
    const ox = nx * k * 0.045, oy = ny * k * 0.045;
    g.strokeStyle = k % 2 ? "#4f7a2c" : "#5d8a34";
    g.lineWidth = lw;
    g.beginPath();
    g.moveTo(ox - ux * 0.7, oy - uy * 0.7);
    g.lineTo(ox + ux * 0.7, oy + uy * 0.7);
    g.stroke();
  }
  g.restore();
  g.strokeStyle = "rgba(70,56,30,.5)";
  g.lineWidth = Math.max(px, 0.008);
  poly(g, blk);
  g.stroke();
}

/** Kiwifruit orchards (Bay of Plenty): flat blocks of dense pergola canopy boxed in by tall dark shelterbelts. */
function paintKiwi(g, upx, v) {
  const r = rng(v * 829 + 11);
  const px = 1 / upx;
  const cells = [[-0.26, -0.14], [0.2, -0.24], [-0.08, 0.16], [0.36, 0.08]];
  for (const [cx, cy] of cells) {
    if (r() < 0.12) continue;
    const w = 0.2, hh = 0.13;
    const blk = [[cx - w, cy], [cx, cy - hh], [cx + w, cy], [cx, cy + hh]];
    poly(g, blk);
    const gr = g.createLinearGradient(cx - w, cy - hh, cx + w, cy + hh);
    gr.addColorStop(0, "#8fbd4e");
    gr.addColorStop(1, "#5d8f34");
    g.fillStyle = gr;
    g.fill();
    if (upx > 30) {
      g.strokeStyle = "rgba(40,70,20,.35)";
      g.lineWidth = Math.max(px, 0.006);
      g.beginPath();
      for (let k = 1; k < 4; k++) {
        const t = k / 4;
        g.moveTo(cx - w + w * t, cy - hh * t);
        g.lineTo(cx + w * t, cy + hh - hh * t);
      }
      g.stroke();
    }
    // shelterbelt along the two back edges, standing up
    const hb = 0.06;
    for (const [a, b] of [[blk[0], blk[1]], [blk[1], blk[2]]]) {
      poly(g, [a, b, [b[0], b[1] - hb], [a[0], a[1] - hb]]);
      g.fillStyle = a === blk[0] ? "#2f5230" : "#1f3a22";
      g.fill();
    }
  }
}

/** A dairy shed (a long low white shed, a round vat) with the herd out on the paddock. */
function paintDairy(g, upx, v) {
  const r = rng(v * 919 + 5);
  const px = 1 / upx;
  softShadow(g, 0.06, 0.01, 0.24, 0.06, 0.3);
  const line = Math.max(px * 1.3, 0.008);
  // shed: front face, side, roof
  const front = [[-0.2, 0], [0.04, 0], [0.04, -0.07], [-0.2, -0.07]];
  const side = [[0.04, 0], [0.16, -0.05], [0.16, -0.12], [0.04, -0.07]];
  const roof = [[-0.2, -0.07], [0.04, -0.07], [0.16, -0.12], [-0.08, -0.12]];
  for (const [pts, col] of [[side, "#b9b7ae"], [front, "#eeebe2"], [roof, "#6d747c"]]) {
    poly(g, pts);
    g.fillStyle = col;
    g.fill();
    g.strokeStyle = "rgba(30,30,30,.7)";
    g.lineWidth = line;
    g.stroke();
  }
  // milk vat
  g.fillStyle = "#d9dde0";
  g.fillRect(0.18, -0.09, 0.05, 0.08);
  g.strokeStyle = "rgba(30,30,30,.6)";
  g.strokeRect(0.18, -0.09, 0.05, 0.08);
  // cows: black-and-white Friesians and brown Jerseys
  for (let k = 0; k < 9; k++) {
    const cx = -0.36 + r() * 0.8, cy = 0.04 + r() * 0.1;
    const fr = r() < 0.7;
    const cw = Math.max(px * 2.2, 0.028), ch = cw * 0.55;
    g.fillStyle = "rgba(20,20,10,.3)";
    g.fillRect(cx + px, cy + ch * 0.6, cw, ch * 0.4);
    g.fillStyle = fr ? "#f4f2ec" : "#9a6a3a";
    g.fillRect(cx, cy - ch, cw, ch);
    if (fr) {
      g.fillStyle = "#1d1d1d";
      g.fillRect(cx + cw * 0.15, cy - ch, cw * 0.35, ch * 0.7);
    }
  }
}

function paintRocks(g, upx, v) {
  const r = rng(v * 199 + 31);
  const px = 1 / upx;
  const n = 2 + Math.floor(r() * 2);
  const rocks = [];
  for (let k = 0; k < n; k++) rocks.push([(r() - 0.5) * 0.2, -r() * 0.04, 0.04 + r() * 0.04]);
  rocks.sort((p, q) => p[1] - q[1]);
  for (const [bx, by, br] of rocks) softShadow(g, bx + br * 0.7, by + 0.005, br * 1.4, br * 0.4, 0.3);
  for (const [bx, by, br] of rocks) {
    const pts = [];
    for (let k = 0; k < 7; k++) {
      const a = Math.PI + (k / 6) * Math.PI;
      const f = 0.8 + r() * 0.35;
      pts.push([bx + Math.cos(a) * br * f, by + Math.min(0, Math.sin(a) * br * 1.1 * f)]);
    }
    poly(g, pts);
    g.strokeStyle = "rgba(35,28,22,.8)";
    g.lineWidth = px * 2;
    g.stroke();
    g.fillStyle = "#71675a";
    g.fill();
    g.save();
    g.clip();
    poly(g, [[bx - br * 1.2, by - br * 1.3], [bx + br * 0.25, by - br * 1.3], [bx - br * 0.1, by - br * 0.3], [bx - br * 1.2, by - br * 0.1]]);
    g.fillStyle = "#b9ad99";
    g.fill();
    g.restore();
  }
}

/** A woolshed or hay barn: weathered board walls under a corrugated-iron roof (red oxide or grey), a round
 *  corrugated water tank beside it and a macrocarpa behind. */
function paintBarn(g, upx, v) {
  const px = 1 / upx;
  const roofs = ["#8a3a26", "#6c7076", "#9a4a2c", "#5d6168"];
  const walls = ["#d9cdb0", "#b8ad98", "#cfc3a4", "#a89c86"];
  softShadow(g, 0.1, 0.01, 0.3, 0.07, 0.34);
  // macrocarpa shelter behind
  bushTree(g, -0.2, -0.03, 0.26, PINE[v % 2], px, false);
  // water tank
  const sx = 0.27, sw = 0.05, sh = 0.08;
  let gr = g.createLinearGradient(sx - sw, 0, sx + sw, 0);
  gr.addColorStop(0, "#e6e8e8");
  gr.addColorStop(0.5, "#b8bcbe");
  gr.addColorStop(1, "#7c8184");
  g.fillStyle = gr;
  g.fillRect(sx - sw, -sh, sw * 2, sh);
  g.beginPath();
  g.ellipse(sx, -sh, sw, sw * 0.4, 0, 0, TAU);
  g.fillStyle = "#9da3a6";
  g.fill();
  if (upx > 40) {
    g.strokeStyle = "rgba(60,64,66,.5)";
    g.lineWidth = px;
    for (let k = 1; k < 4; k++) {
      g.beginPath();
      g.moveTo(sx - sw, -sh * k / 4);
      g.lineTo(sx + sw, -sh * k / 4);
      g.stroke();
    }
  }
  // the shed: a long low gable, end facing the viewer (lit), side going back to the right (shade)
  const d = [0.17, -0.06];
  const A = [-0.14, 0], B = [0.04, 0], Cc = [0.04, -0.09], P = [-0.05, -0.16], D = [-0.14, -0.09];
  const add = (p) => [p[0] + d[0], p[1] + d[1]];
  const outline = (pts) => {
    poly(g, pts);
    g.strokeStyle = "rgba(30,24,16,.85)";
    g.lineWidth = px * 1.6;
    g.stroke();
  };
  outline([B, add(B), add(Cc), Cc]);
  g.fillStyle = css(shade(C(walls[v % walls.length]), -0.3));
  g.fill();
  outline([Cc, P, add(P), add(Cc)]);
  g.fillStyle = roofs[v % roofs.length];
  g.fill();
  outline([A, B, Cc, P, D]);
  g.fillStyle = walls[v % walls.length];
  g.fill();
  if (upx > 40) {
    // board lines and a sliding door
    g.strokeStyle = "rgba(80,66,46,.45)";
    g.lineWidth = Math.max(px, 0.006);
    g.beginPath();
    for (let k = 1; k < 6; k++) {
      const xx = A[0] + (B[0] - A[0]) * (k / 6);
      g.moveTo(xx, 0);
      g.lineTo(xx, -0.09);
    }
    g.stroke();
    g.fillStyle = "rgba(60,46,30,.75)";
    g.fillRect(-0.08, -0.065, 0.06, 0.065);
  }
}

// --- ground sprites (whole hex) -------------------------------------------------------------------------------------

function pickWeighted(r, weights) {
  let t = r() * weights.reduce((p, q) => p + q, 0);
  for (let k = 0; k < weights.length; k++) if ((t -= weights[k]) <= 0) return k;
  return weights.length - 1;
}

/** A centre-pivot circle (Canterbury and North Otago irrigation) laid over the field patchwork: a green or ripening disc with
 *  wheel tracks and the sprinkler arm, a soft dark rim where it meets the surrounding dry corners. */
function paintPivot(g, upx, v) {
  const r = rng(v * 557 + 19);
  const px = 1 / upx;
  const pr = 0.3;
  const ripe = v % 3 === 2;
  g.beginPath();
  g.arc(0.012, 0.012, pr + Math.max(px, 0.008), 0, TAU);
  g.fillStyle = "rgba(60,48,20,.35)";
  g.fill();
  const gr = g.createRadialGradient(-pr * 0.35, -pr * 0.35, pr * 0.05, 0, 0, pr);
  gr.addColorStop(0, ripe ? "#e6cd72" : "#a8cc5e");
  gr.addColorStop(1, ripe ? "#c19c45" : "#5f8f35");
  g.fillStyle = gr;
  g.beginPath();
  g.arc(0, 0, pr, 0, TAU);
  g.fill();
  if (upx * pr > 10) {
    g.strokeStyle = ripe ? "rgba(110,80,20,.3)" : "rgba(30,60,10,.3)";
    g.lineWidth = Math.max(px, 0.005);
    for (const f of [0.3, 0.52, 0.74, 0.92]) {
      g.beginPath();
      g.arc(0, 0, pr * f, 0, TAU);
      g.stroke();
    }
    const a = r() * TAU;
    g.strokeStyle = "rgba(245,245,235,.75)";
    g.lineWidth = Math.max(px * 1.2, 0.007);
    g.beginPath();
    g.moveTo(0, 0);
    g.lineTo(Math.cos(a) * pr, Math.sin(a) * pr);
    g.stroke();
  }
  g.strokeStyle = "rgba(255,250,215,.3)";
  g.lineWidth = Math.max(px, 0.006);
  g.beginPath();
  g.arc(0, 0, pr, Math.PI * 0.9, Math.PI * 1.6);
  g.stroke();
}

/** Meadow underlay for grassland up close: dense grass strokes in mixed greens and straw, wildflower patches
 *  ("c" = close zoom only) and a few stones. Hex-clipped; strokes are short so the clip edge never shows. */
function paintMeadow(g, upx, v, kind) {
  const r = rng(v * 811 + 23);
  const px = 1 / upx;
  hexClip(g, 0.97);
  for (let k = 0; k < 6; k++) {
    blobPath(g, (r() - 0.5) * 1.4, (r() - 0.5) * 1.5, 0.18 + r() * 0.16, 0.1 + r() * 0.08, r);
    g.fillStyle = k % 2 ? "rgba(214,206,120,.16)" : "rgba(60,90,30,.14)";
    g.fill();
  }
  const cols = ["rgba(60,92,30,.5)", "rgba(110,146,52,.5)", "rgba(176,196,96,.55)", "rgba(206,196,128,.5)"];
  g.lineWidth = Math.max(px * 1.1, 0.008);
  const n = Math.round(Math.min(420, upx * 2.2));
  for (let k = 0; k < n; k++) {
    const x = (r() - 0.5) * 1.8, y = (r() - 0.5) * 2, len = 0.025 + r() * 0.035, lean = (r() - 0.6) * 0.5;
    g.strokeStyle = cols[k % cols.length];
    g.beginPath();
    g.moveTo(x, y);
    g.lineTo(x + Math.sin(lean) * len, y - Math.cos(lean) * len);
    g.stroke();
  }
  if (kind === "c") {
    const flowers = ["#f4dc5c", "#fbf6ea", "#c79ade", "#f0a04a", "#e86a5a"];
    for (let p = 0; p < 3; p++) {
      const cx = (r() - 0.5) * 1.1, cy = (r() - 0.5) * 1.2, col = flowers[Math.floor(r() * flowers.length)];
      for (let k = 0; k < 9; k++) {
        const fx = cx + (r() - 0.5) * 0.2, fy = cy + (r() - 0.5) * 0.12;
        g.fillStyle = col;
        g.beginPath();
        g.arc(fx, fy, Math.max(px * 1.2, 0.01), 0, TAU);
        g.fill();
      }
    }
  }
  for (let k = 0, m = 1 + Math.floor(r() * 3); k < m; k++) {
    const x = (r() - 0.5) * 1.1, y = (r() - 0.5) * 1.2, br = 0.02 + r() * 0.015;
    softShadow(g, x + br * 0.6, y + br * 0.2, br * 1.5, br * 0.5, 0.3);
    g.fillStyle = "#8d877a";
    g.beginPath();
    g.ellipse(x, y - br * 0.3, br, br * 0.7, 0, 0, TAU);
    g.fill();
    g.fillStyle = "rgba(235,230,215,.7)";
    g.beginPath();
    g.ellipse(x - br * 0.3, y - br * 0.55, br * 0.45, br * 0.3, 0, 0, TAU);
    g.fill();
  }
}

function paintPasture(g, upx, v) {
  const r = rng(v * 389 + 17);
  const px = 1 / upx;
  hexClip(g, 0.94);
  const greens = ["rgba(176,204,104,.5)", "rgba(138,176,82,.5)", "rgba(196,210,120,.45)", "rgba(120,160,72,.45)"];
  g.fillStyle = greens[v % 4];
  g.fillRect(-1, -1.1, 2, 2.2);
  const lines = [];
  for (let k = 0; k < 2; k++) {
    const a = r() * Math.PI, ox = (r() - 0.5) * 0.5, oy = (r() - 0.5) * 0.5;
    lines.push({ a, ox, oy, dx: Math.cos(a), dy: Math.sin(a) });
  }
  // Half-plane patches in other greens, one of them mown in stripes.
  lines.forEach((L, k) => {
    const nx = -L.dy, ny = L.dx;
    poly(g, [[L.ox - L.dx * 3, L.oy - L.dy * 3], [L.ox + L.dx * 3, L.oy + L.dy * 3], [L.ox + L.dx * 3 + nx * 3, L.oy + L.dy * 3 + ny * 3], [L.ox - L.dx * 3 + nx * 3, L.oy - L.dy * 3 + ny * 3]]);
    g.fillStyle = greens[(v + k + 1) % 4];
    g.fill();
    if (k === 0) {
      g.save();
      g.clip();
      g.strokeStyle = "rgba(255,255,220,.1)";
      g.lineWidth = 0.05;
      for (let t = -1.4; t < 1.4; t += 0.1) {
        g.beginPath();
        g.moveTo(L.ox + nx * t - L.dx * 2, L.oy + ny * t - L.dy * 2);
        g.lineTo(L.ox + nx * t + L.dx * 2, L.oy + ny * t + L.dy * 2);
        g.stroke();
      }
      g.restore();
    }
  });
  // A hedgerow (a soft continuous tree line) along the first line, a fence along the second.
  const along = (L, step, fn) => {
    for (let t = -1.2; t <= 1.2; t += step) {
      const x = L.ox + L.dx * t, y = L.oy + L.dy * t;
      if (Math.hypot(x, y * 1.1) < 0.84) fn(x, y);
    }
  };
  const hedge = [];
  along(lines[0], 0.04, (x, y) => hedge.push([x, y]));
  if (hedge.length > 2) treeLine(g, hedge, 0.032, px, r);
  if (upx > 28) {
    const L = lines[1];
    g.strokeStyle = "rgba(110,80,45,.75)";
    g.lineWidth = Math.max(px, 0.007);
    g.beginPath();
    g.moveTo(L.ox - L.dx * 1.2, L.oy - L.dy * 1.2 - 0.025);
    g.lineTo(L.ox + L.dx * 1.2, L.oy + L.dy * 1.2 - 0.025);
    g.stroke();
    along(L, 0.08, (x, y) => {
      g.beginPath();
      g.moveTo(x, y);
      g.lineTo(x, y - 0.04);
      g.stroke();
    });
  }
  // Hay bales or a few grazing cattle.
  const pts = [];
  for (let k = 0; k < 4; k++) pts.push([(r() - 0.5) * 1.0, (r() - 0.5) * 0.9]);
  pts.sort((p, q) => p[1] - q[1]);
  for (const [x, y] of pts) {
    if (v % 2) {
      softShadow(g, x + 0.03, y + 0.005, 0.05, 0.015, 0.3);
      g.beginPath();
      g.arc(x, y - 0.025, 0.028, 0, TAU);
      g.fillStyle = "#d9c27c";
      g.fill();
      g.strokeStyle = "rgba(120,90,40,.7)";
      g.lineWidth = Math.max(px, 0.005);
      g.stroke();
      g.beginPath();
      g.arc(x, y - 0.025, 0.013, 0, TAU);
      g.stroke();
    } else if (upx > 36) {
      const c = ["#f2ede2", "#3b2f25", "#8a5a34", "#2a2420"][Math.floor(r() * 4)];
      softShadow(g, x + 0.02, y + 0.004, 0.04, 0.012, 0.3);
      g.fillStyle = c;
      g.beginPath();
      g.ellipse(x, y - 0.018, 0.03, 0.016, 0, 0, TAU);
      g.fill();
      g.beginPath();
      g.ellipse(x - 0.032, y - 0.026, 0.011, 0.009, 0, 0, TAU);
      g.fill();
      g.strokeStyle = "rgba(20,15,10,.6)";
      g.lineWidth = px * 0.8;
      g.stroke();
    }
  }
  // Feather the patch out toward the hex edge, so neighbouring pastures blend instead of showing the grid.
  g.globalCompositeOperation = "destination-in";
  const fe = g.createRadialGradient(0, 0, 0.5, 0, 0, 0.98);
  fe.addColorStop(0, "rgba(0,0,0,1)");
  fe.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = fe;
  g.fillRect(-1, -1.1, 2, 2.2);
  g.globalCompositeOperation = "source-over";
}

function paintMarsh(g, upx, v) {
  const r = rng(v * 211 + 41);
  const px = 1 / upx;
  hexClip(g, 0.94);
  // Boggy vegetation mottling.
  for (let k = 0; k < 7; k++) {
    blobPath(g, (r() - 0.5) * 1.3, (r() - 0.5) * 1.4, 0.16 + r() * 0.12, 0.1 + r() * 0.08, r);
    g.fillStyle = k % 2 ? "rgba(30,64,34,.28)" : "rgba(140,170,90,.22)";
    g.fill();
  }
  // Pools: dark water with a shallow rim and sky glints.
  const pools = [];
  const n = 3 + Math.floor(r() * 3);
  for (let k = 0; k < n; k++) pools.push([(r() - 0.5) * 1.05, (r() - 0.5) * 1.1, 0.1 + r() * 0.12, 0.05 + r() * 0.05]);
  for (const [x, y, rx, ry] of pools) {
    const seed = Math.floor(r() * 1e6);
    const shape = () => blobPath(g, x, y, rx, ry, rng(seed), 10, 0.35);
    shape();
    g.strokeStyle = "rgba(124,150,96,.55)";
    g.lineWidth = Math.max(px * 2.5, 0.025);
    g.stroke();
    const gr = g.createLinearGradient(0, y - ry, 0, y + ry);
    gr.addColorStop(0, "#2c6170");
    gr.addColorStop(1, "#4a8c98");
    g.fillStyle = gr;
    g.fill();
    g.strokeStyle = "rgba(25,45,28,.6)";
    g.lineWidth = Math.max(px, 0.008);
    g.stroke();
    g.strokeStyle = "rgba(235,250,255,.75)";
    g.lineWidth = Math.max(px * 1.1, 0.01);
    g.beginPath();
    g.moveTo(x - rx * 0.5, y - ry * 0.25);
    g.lineTo(x - rx * 0.15, y - ry * 0.25);
    g.moveTo(x + rx * 0.05, y + ry * 0.15);
    g.lineTo(x + rx * 0.25, y + ry * 0.15);
    g.stroke();
    if (upx > 40) {
      g.fillStyle = "#6f9a48";
      for (let k = 0; k < 3; k++) {
        g.beginPath();
        g.arc(x + (r() - 0.5) * rx, y + (r() - 0.3) * ry * 0.8, 0.014, 0.4, TAU);
        g.fill();
      }
    }
  }
  // Reed and cattail clumps along the pool edges.
  const clumps = pools.flatMap(([x, y, rx, ry]) => [[x - rx * 0.9, y + ry * 0.6], [x + rx * 0.8, y + ry * 0.9]]);
  clumps.sort((p, q) => p[1] - q[1]);
  for (const [cx, cy] of clumps) {
    const m = 6 + Math.floor(r() * 4);
    const lw = Math.max(px * 1.1, 0.009);
    for (let k = 0; k < m; k++) {
      const bx = cx + (r() - 0.5) * 0.08, hh = 0.09 + r() * 0.09, lean = (r() - 0.5) * 0.05;
      g.strokeStyle = k % 3 ? "#5c7a36" : "#3c5626";
      g.lineWidth = lw;
      g.beginPath();
      g.moveTo(bx, cy);
      g.quadraticCurveTo(bx + lean * 0.3, cy - hh * 0.6, bx + lean, cy - hh);
      g.stroke();
      if (upx > 34 && k % 3 === 0) {
        g.fillStyle = "#6b4528";
        g.beginPath();
        g.ellipse(bx + lean * 0.9, cy - hh * 0.92, lw * 1.2, Math.max(0.022, px * 2.5), 0, 0, TAU);
        g.fill();
      }
    }
  }
}

function paintIce(g, upx, v) {
  const r = rng(v * 541 + 3);
  const px = 1 / upx;
  hexClip(g, 0.94);
  for (let k = 0; k < 7; k++) {
    const x = (r() - 0.5) * 1.4, y = (r() - 0.5) * 1.6, w = 0.25 + r() * 0.25;
    g.beginPath();
    g.moveTo(x - w, y);
    g.quadraticCurveTo(x, y - 0.08, x + w, y);
    g.strokeStyle = "rgba(255,255,255,.75)";
    g.lineWidth = Math.max(px * 1.5, 0.014);
    g.stroke();
    g.beginPath();
    g.moveTo(x - w * 0.9, y + 0.02);
    g.quadraticCurveTo(x, y - 0.05, x + w * 0.9, y + 0.02);
    g.strokeStyle = "rgba(110,145,190,.35)";
    g.lineWidth = Math.max(px * 1.5, 0.016);
    g.stroke();
  }
  for (let k = 0; k < 3; k++) {
    let x = (r() - 0.5) * 1.2, y = (r() - 0.5) * 1.2;
    const pts = [[x, y]];
    for (let n = 0; n < 4; n++) pts.push([(x += 0.08 + r() * 0.06), (y += (r() - 0.5) * 0.1)]);
    for (const [col, off] of [["rgba(255,255,255,.8)", -px], ["rgba(60,95,140,.6)", 0]]) {
      g.beginPath();
      pts.forEach(([px2, py2], n) => (n ? g.lineTo(px2, py2 + off) : g.moveTo(px2, py2 + off)));
      g.strokeStyle = col;
      g.lineWidth = Math.max(px, 0.01);
      g.stroke();
    }
  }
  if (upx > 40) {
    g.fillStyle = "rgba(255,255,255,.95)";
    for (let k = 0; k < 6; k++) {
      const x = (r() - 0.5) * 1.3, y = (r() - 0.5) * 1.5, s = 0.02 + r() * 0.015;
      poly(g, [[x, y - s], [x + s * 0.25, y - s * 0.25], [x + s, y], [x + s * 0.25, y + s * 0.25], [x, y + s], [x - s * 0.25, y + s * 0.25], [x - s, y], [x - s * 0.25, y - s * 0.25]]);
      g.fill();
    }
  }
}

function paintCracks(g, upx, v) {
  const r = rng(v * 467 + 13);
  const px = 1 / upx;
  hexClip(g, 0.92);
  const gr = g.createRadialGradient(-0.2, -0.2, 0.05, 0, 0, 0.9);
  gr.addColorStop(0, "rgba(255,250,236,.22)");
  gr.addColorStop(1, "rgba(255,250,236,0)");
  g.fillStyle = gr;
  g.fillRect(-1, -1.1, 2, 2.2);
  const walk = (x, y, a, n, depth) => {
    const pts = [[x, y]];
    for (let k = 0; k < n; k++) {
      a += (r() - 0.5) * 1.1;
      pts.push([(x += Math.cos(a) * 0.09), (y += Math.sin(a) * 0.09)]);
      if (depth < 2 && r() < 0.25) walk(x, y, a + (r() < 0.5 ? 1.2 : -1.2), 3, depth + 1);
    }
    for (const [col, off] of [["rgba(255,250,235,.3)", px], ["rgba(80,64,48,.4)", 0]]) {
      g.beginPath();
      pts.forEach(([px2, py2], k) => (k ? g.lineTo(px2 + off, py2 + off) : g.moveTo(px2 + off, py2 + off)));
      g.strokeStyle = col;
      g.lineWidth = Math.max(px, 0.008);
      g.stroke();
    }
  };
  for (let k = 0; k < 5; k++) walk((r() - 0.5) * 1.4, (r() - 0.5) * 1.6, r() * TAU, 7, 0);
}
