// Tile improvements: roads, railroads, the Cook Strait ferry, state highway shields, ports, airports and freight
// "trade routes", drawn in code as strategy-map art.
//
// Everything here is drawn into the CACHED static map (see ext/layers/, which registers the layers), never per frame:
//   * Roads and rail come from infrastructure.json as links between neighbouring hex centres. prepareNetwork() turns
//     them into Path2D pieces once (bucketed into ~300 km tiles so a draw only strokes what is on screen). Inside a hex
//     a road with exactly two links of its class is a smooth quadratic curve through the centre, so a run of links
//     reads as one winding road rather than a zigzag; junctions and dead ends are straight spokes. Rail sharing a link
//     with a road is shifted to one side so the two read as parallel lines.
//   * The Cook Strait ferry (road class 2 and rail tier 2, the same chain of water hexes) is a dashed sea lane with a
//     pale wake, shown from FERRY_MIN_RPX, well before roads, so the two islands read as joined.
//   * State highway shields (red shields, white numbers, as on NZ road signs) stand on road links, spaced along each
//     route; which links carry one depends only on the zoom (shieldsAt), so hit tests agree with what was drawn.
//   * Ports and airports are small painted glyphs (sprites, sized in css px by zoom and by rank / hub class).
//   * Trade routes are dashed caravan arcs between the two anchor cities (the ends of trade.json `path`), weighted by
//     tonnes and coloured by the dominant mode, with a cart / train / boat marker along them. Static: no animation.
//
// Exports
//   prepareNetwork(w, infra) → net                     once per data load
//   drawRoads(ctx, net, vp, o) / drawRail(ctx, net, vp, o)   world transform (km), o = the static-layer options
//   drawFerry(ctx, net, vp, o)                          the dashed ferry lane (drawn by the roads and rail layers)
//   shieldsAt(net, grid, Rpx) / drawShields(ctx, list, vp, o) / hitShield(list, x, y, Rpx, grid) / hitFerry(net, cell)
//   ROAD_MIN_RPX, MAJOR_MIN_RPX, RAIL2_MIN_RPX, FERRY_MIN_RPX, SHIELD_MIN_RPX   zoom thresholds (hex radius in css px)
//   portTier(port), drawPort(ctx, x, y, sizeKm, opts), drawAirport(ctx, x, y, sizeKm, opts)   (any transform)
//   prepareRoutes(w, trade) → routes; drawTradeRoutes(ctx, routes, vp, o); hitRoute(routes, x, y, Rpx, s)
//   MODE_STYLE                                          per trade.json top_mode: colour, dash, marker kind, label
//   routeArc(grid, cellA, cellB, bow) → arc               the trade-route arc geometry (for advisors drawing the same)
//   drawTradeMarker(ctx, kind, x, y, sizePx)              the medallion marker (screen units)
import { bucketPx, deviceScale, getSprite, drawSprite } from "./sprites.js";

const H = Math.sqrt(3) / 2; // edge-midpoint distance in hex radii
const TILE_KM = 60; // path-cache tile: 12 hex radii at R = 5 km (PORT_PLAN §8.2)
const DIR_COS = [0, 1, 2, 3, 4, 5].map((d) => Math.cos((d * Math.PI) / 3));
const DIR_SIN = [0, 1, 2, 3, 4, 5].map((d) => Math.sin((d * Math.PI) / 3));

export const ROAD_MIN_RPX = 10; // motorways and main-line rail from the region view ("mid") in
// State highways and secondary rail a step later (usaciv: 18). NZ has only 17 motorway links, so at 18 the Roads switch
// showed almost nothing between the region view and the close-up; at 12 a hex is ~24 css px wide, enough to read them.
export const MAJOR_MIN_RPX = 12;
export const RAIL2_MIN_RPX = 12;
export const FERRY_MIN_RPX = 3; // the Cook Strait crossing shows from just above the home view (NZ home ≈ Rpx 2–3)
export const SHIELD_MIN_RPX = 18; // state highway numbers once state highways themselves are drawn
const DETAIL_RPX = 30; // cobbles, centre dashes, sleepers

// --- network geometry ----------------------------------------------------------------------------------------------

/** Direction 0..5 from cell a to its neighbour b, or -1. */
function dirTo(grid, a, b) {
  for (let d = 0; d < 6; d++) if (grid.neighbour(a, d) === b) return d;
  return -1;
}

/**
 * Build Path2D pieces for a list of links ([a, b, cls, ...]).
 * classes: the class values in drawing order; each tile gets one Path2D per class.
 * offsetOf(a, b) → km to shift the link sideways (0 = on the centre line). The shift goes to one fixed physical side
 * of the line (below it, leaning right), so it is the same seen from either end and a run of links never swaps sides.
 */
function buildPieces(w, links, classes, offsetOf = null) {
  const { grid } = w;
  const R = grid.R;
  const byCell = new Map(); // cell → [{d, cls, vx, vy}]
  const add = (i, d, cls, vx, vy) => {
    let l = byCell.get(i);
    if (!l) byCell.set(i, (l = []));
    l.push({ d, cls, vx, vy });
  };
  for (const [a, b, cls] of links) {
    if (!classes.includes(cls)) continue;
    const d = dirTo(grid, a, b);
    if (d < 0) continue;
    const off = offsetOf ? offsetOf(a, b, cls) : 0;
    let px = -DIR_SIN[d], py = DIR_COS[d];
    if (py + 0.3 * px < 0) { px = -px; py = -py; }
    add(a, d, cls, off * px, off * py);
    add(b, (d + 3) % 6, cls, off * px, off * py);
  }
  const tiles = new Map(); // "tx,ty" → {x0, y0, x1, y1, paths: {cls: Path2D}}
  for (const [i, list] of byCell) {
    const cx = grid.cx(i), cy = grid.cy(i);
    const key = `${Math.floor(cx / TILE_KM)},${Math.floor(cy / TILE_KM)}`;
    let t = tiles.get(key);
    if (!t) tiles.set(key, (t = { x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity, paths: {} }));
    t.x0 = Math.min(t.x0, cx - R); t.y0 = Math.min(t.y0, cy - R);
    t.x1 = Math.max(t.x1, cx + R); t.y1 = Math.max(t.y1, cy + R);
    for (const cls of classes) {
      const mine = list.filter((p) => p.cls === cls);
      if (!mine.length) continue;
      const p = t.paths[cls] || (t.paths[cls] = new Path2D());
      // end of a piece: the shared edge midpoint (+ the link's sideways shift); hub: the centre + the mean shift
      const ends = mine.map((q) => [cx + R * H * DIR_COS[q.d] + q.vx, cy + R * H * DIR_SIN[q.d] + q.vy]);
      let hx = 0, hy = 0;
      for (const q of mine) { hx += q.vx; hy += q.vy; }
      hx = cx + hx / mine.length; hy = cy + hy / mine.length;
      if (mine.length === 2) {
        // a through road: one smooth curve, tangent to both links where it crosses the hex edges
        p.moveTo(ends[0][0], ends[0][1]);
        p.quadraticCurveTo(hx, hy, ends[1][0], ends[1][1]);
      } else {
        for (const e of ends) { p.moveTo(hx, hy); p.lineTo(e[0], e[1]); }
      }
    }
  }
  return [...tiles.values()];
}

/**
 * infrastructure.json → {roads, rail, ferry: tiles; roadLinks: Map; ferryCells: Set; shields: candidates; counts}.
 * Road classes (infrastructure.json v3): 0 motorway, 1 state highway, 2 ferry. Rail tiers: 0 main, 1 secondary, 2 rail
 * ferry. The road and rail ferry chains are one crossing, so their links are merged into one dashed lane.
 */
export function prepareNetwork(w, infra) {
  const { grid } = w;
  const roads = Array.isArray(infra?.roads) ? infra.roads : [];
  const rail = Array.isArray(infra?.rail) ? infra.rail : [];
  const key = (a, b) => (a < b ? `${a},${b}` : `${b},${a}`);
  const roadLinks = new Map(); // "a,b" → class
  for (const [a, b, cls] of roads) roadLinks.set(key(a, b), cls);
  const R = grid.R;
  // Rail on a road link runs alongside it (a fifth of a hex to the side); elsewhere on the centre line. The ferry lane
  // is shared, so it is never shifted.
  const railOff = (a, b, cls) => (cls !== 2 && roadLinks.has(key(a, b)) ? 0.2 * R : 0);
  // ferry: the union of both chains, each link once
  const ferryMap = new Map();
  for (const l of [...roads, ...rail]) if (l[2] === 2) ferryMap.set(key(l[0], l[1]), [Math.min(l[0], l[1]), Math.max(l[0], l[1]), 2]);
  const ferryLinks = [...ferryMap.values()];
  const ferryCells = new Set(ferryLinks.flatMap(([a, b]) => [a, b]));
  // State highway shield candidates: the midpoint of every named motorway / state highway link, away from city tiles
  // (banners stand there). Ordered by route number, then along the grid, so the greedy spacing in shieldsAt is stable.
  const shields = [];
  for (const [a, b, cls, name] of roads) {
    if (cls === 2 || !name || !/^SH\d+[A-Z]?$/.test(name)) continue;
    if (w.cityByCell?.has(a) || w.cityByCell?.has(b)) continue;
    shields.push({ name, cls, a, b, x: (grid.cx(a) + grid.cx(b)) / 2, y: (grid.cy(a) + grid.cy(b)) / 2, num: parseInt(name.slice(2), 10) });
  }
  shields.sort((p, q) => p.num - q.num || p.name.localeCompare(q.name) || p.a - q.a);
  return {
    roads: buildPieces(w, roads, [1, 0]),
    rail: buildPieces(w, rail, [1, 0], railOff),
    ferry: buildPieces(w, ferryLinks, [2]),
    ferryLinks, ferryCells, roadLinks, shields, _shieldCache: new Map(),
    counts: { roads: roads.length, rail: rail.length, ferry: ferryLinks.length },
  };
}

/**
 * The ferry lane (world transform): a soft pale wake under navy dashes, so it reads on the dark sea at any zoom.
 * Drawn by both the roads and the rail layer (identical strokes, so one lane shows when both are on).
 */
export function drawFerry(ctx, net, vp, o) {
  if (!net?.ferry?.length || o.Rpx < FERRY_MIN_RPX) return;
  const s = vp.s, Rpx = o.Rpx;
  const tiles = visibleTiles(net.ferry, vp, 2 * (Rpx / s));
  if (!tiles.length) return;
  const wpx = clamp(1 + Rpx * 0.05, 1.3, 3.4);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.strokeStyle = "rgba(226,238,246,.55)";
  ctx.lineWidth = (wpx + 2.6) / s;
  strokeAll(ctx, tiles, 2);
  ctx.lineCap = "butt";
  ctx.strokeStyle = "#163a5c";
  ctx.lineWidth = wpx / s;
  ctx.setLineDash([(wpx * 3.2) / s, (wpx * 2.2) / s]);
  strokeAll(ctx, tiles, 2);
  ctx.setLineDash([]);
  ctx.lineCap = "round";
}

/** The ferry hex under the pointer's cell, or false (for the tooltip). */
export const hitFerry = (net, cell) => !!net?.ferryCells?.has(cell);

// --- state highway shields -------------------------------------------------------------------------------------------

const SHIELD_FONT = "700 {px}px -apple-system, system-ui, 'Segoe UI', sans-serif";
const SAME_ROUTE_PX = 260; // one shield per route per this much screen distance
const ANY_PX = 44; // no two shields closer than this

/** Shield height in css px at a zoom. */
export const shieldSize = (Rpx) => clamp(10 + Rpx * 0.12, 13, 19);

/**
 * The shields drawn at this zoom: greedy over the candidates (route number order), keeping one only when it is at least
 * SAME_ROUTE_PX from a kept shield of its route and ANY_PX from any kept shield. Viewport-independent (cached per 1 px
 * bucket), so a pan never moves a shield and hit tests agree with the drawing.
 */
export function shieldsAt(net, grid, Rpx) {
  if (!net?.shields?.length || Rpx < SHIELD_MIN_RPX) return [];
  const b = Math.round(Rpx);
  let out = net._shieldCache.get(b);
  if (out) return out;
  const s = b / grid.R; // css px per km
  const same = (SAME_ROUTE_PX / s) ** 2, any = (ANY_PX / s) ** 2;
  out = [];
  const byName = new Map();
  for (const c of net.shields) {
    let ok = true;
    for (const k of out) if ((k.x - c.x) ** 2 + (k.y - c.y) ** 2 < any) { ok = false; break; }
    if (!ok) continue;
    const mine = byName.get(c.name) || [];
    if (mine.some((k) => (k.x - c.x) ** 2 + (k.y - c.y) ** 2 < same)) continue;
    mine.push(c);
    byName.set(c.name, mine);
    out.push(c);
  }
  if (net._shieldCache.size > 60) net._shieldCache.clear();
  net._shieldCache.set(b, out);
  return out;
}

function shieldPath(ctx, x, y, w, h) {
  // a road-sign shield: flat top with rounded shoulders, sides tapering to a point
  const l = x - w / 2, r = x + w / 2, t = y - h / 2, bt = y + h / 2;
  ctx.beginPath();
  ctx.moveTo(l + h * 0.12, t);
  ctx.lineTo(r - h * 0.12, t);
  ctx.quadraticCurveTo(r, t, r, t + h * 0.14);
  ctx.lineTo(r, y + h * 0.08);
  ctx.quadraticCurveTo(r, y + h * 0.36, x, bt);
  ctx.quadraticCurveTo(l, y + h * 0.36, l, y + h * 0.08);
  ctx.lineTo(l, t + h * 0.14);
  ctx.quadraticCurveTo(l, t, l + h * 0.12, t);
  ctx.closePath();
}

/** Width (css px) of a shield of height h for a route name ("SH1" → "1"). */
function shieldWidth(ctx, label, h) {
  ctx.font = SHIELD_FONT.replace("{px}", (h * 0.6).toFixed(1));
  return Math.max(h * 0.95, ctx.measureText(label).width + h * 0.5);
}

/** Draw the shields of a list (from shieldsAt) in the viewport, in screen space (switches the transform and back). */
export function drawShields(ctx, list, vp, o) {
  if (!list?.length) return;
  const h = shieldSize(o.Rpx);
  const pad = 30 / vp.s;
  o.screen();
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (const c of list) {
    if (c.x < vp.x0 - pad || c.x > vp.x1 + pad || c.y < vp.y0 - pad || c.y > vp.y1 + pad) continue;
    const [sx, sy] = o.toScreen(c.x, c.y);
    const label = c.name.slice(2);
    const w = shieldWidth(ctx, label, h);
    shieldPath(ctx, sx, sy + 0.8, w + 2, h + 2);
    ctx.fillStyle = "rgba(20,12,6,.45)";
    ctx.fill();
    shieldPath(ctx, sx, sy, w, h);
    ctx.fillStyle = c.cls === 0 ? "#1f6a3a" : "#c3242c"; // motorway sections green, as on NZ motorway signs
    ctx.fill();
    ctx.lineWidth = Math.max(1, h * 0.09);
    ctx.strokeStyle = "#f8f4ea";
    ctx.stroke();
    ctx.fillStyle = "#fffdf6";
    ctx.fillText(label, sx, sy - h * 0.04);
  }
  o.world();
}

/** The shield under (x, y) km at this zoom, or null. */
export function hitShield(list, x, y, Rpx, grid) {
  const s = Rpx / grid.R;
  const r = (shieldSize(Rpx) * 0.7) / s;
  for (let k = list.length - 1; k >= 0; k--) {
    const c = list[k];
    if ((c.x - x) ** 2 + (c.y - y) ** 2 <= r * r) return c;
  }
  return null;
}

function visibleTiles(tiles, vp, pad) {
  const out = [];
  for (const t of tiles) {
    if (t.x1 < vp.x0 - pad || t.x0 > vp.x1 + pad || t.y1 < vp.y0 - pad || t.y0 > vp.y1 + pad) continue;
    out.push(t);
  }
  return out;
}

function strokeAll(ctx, tiles, cls) {
  for (const t of tiles) if (t.paths[cls]) ctx.stroke(t.paths[cls]);
}

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

/** Road widths in css px at a zoom (exported for the legend / gallery). */
export function roadWidths(Rpx) {
  return { inter: clamp(Rpx * 0.095, 1.7, 9), major: clamp(Rpx * 0.06, 1.1, 5.5) };
}

/** Paved motorways (stone kerbs, pale paving, cobble joints when close) and packed-earth state highways, plus the ferry. */
export function drawRoads(ctx, net, vp, o) {
  if (!net) return;
  drawFerry(ctx, net, vp, o);
  if (o.Rpx < ROAD_MIN_RPX) return;
  const s = vp.s, Rpx = o.Rpx;
  const tiles = visibleTiles(net.roads, vp, 2 * (o.Rpx / s));
  if (!tiles.length) return;
  const { inter, major } = roadWidths(Rpx);
  const fade = clamp((Rpx - ROAD_MIN_RPX) / 4, 0.55, 1); // softer while just switched on
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  const a0 = ctx.globalAlpha;
  ctx.globalAlpha = a0 * fade;
  // State highways: a packed-earth track with a darker rut edge.
  if (Rpx >= MAJOR_MIN_RPX) {
    ctx.strokeStyle = "rgba(74,56,34,.55)";
    ctx.lineWidth = (major + 1.4) / s;
    strokeAll(ctx, tiles, 1);
    ctx.strokeStyle = "#c9ab78";
    ctx.lineWidth = major / s;
    strokeAll(ctx, tiles, 1);
    if (Rpx >= DETAIL_RPX) {
      ctx.strokeStyle = "rgba(120,92,56,.45)";
      ctx.lineWidth = Math.max(0.6, major * 0.18) / s;
      ctx.setLineDash([major * 0.9 / s, major * 1.6 / s]);
      strokeAll(ctx, tiles, 1);
      ctx.setLineDash([]);
    }
  }
  // Motorways: dark stone kerb, pale paving, then (close) a cobble rhythm and a faint crown line.
  ctx.strokeStyle = "rgba(52,40,26,.8)";
  ctx.lineWidth = (inter + 2.2) / s;
  strokeAll(ctx, tiles, 0);
  ctx.strokeStyle = "#a98f63";
  ctx.lineWidth = (inter + 0.8) / s;
  strokeAll(ctx, tiles, 0);
  ctx.strokeStyle = "#e6d6ad";
  ctx.lineWidth = inter / s;
  strokeAll(ctx, tiles, 0);
  if (Rpx >= DETAIL_RPX) {
    ctx.lineCap = "butt";
    ctx.strokeStyle = "rgba(138,112,72,.5)";
    ctx.lineWidth = inter * 0.92 / s;
    ctx.setLineDash([0.7 / s, inter * 0.75 / s]);
    strokeAll(ctx, tiles, 0);
    ctx.setLineDash([]);
    ctx.lineCap = "round";
    ctx.strokeStyle = "rgba(255,250,232,.55)";
    ctx.lineWidth = Math.max(0.6, inter * 0.16) / s;
    strokeAll(ctx, tiles, 0);
  }
  ctx.globalAlpha = a0;
}

/** Railways: a ballast bed, sleepers (near), a steel line with a bright edge. Secondary lines thinner, nearer. Plus
 * the rail ferry (the same lane as the road ferry). */
export function drawRail(ctx, net, vp, o) {
  if (!net) return;
  drawFerry(ctx, net, vp, o);
  if (o.Rpx < ROAD_MIN_RPX) return;
  const s = vp.s, Rpx = o.Rpx;
  const tiles = visibleTiles(net.rail, vp, 2 * (Rpx / s));
  if (!tiles.length) return;
  const fade = clamp((Rpx - ROAD_MIN_RPX) / 4, 0.55, 1);
  const a0 = ctx.globalAlpha;
  ctx.globalAlpha = a0 * fade;
  ctx.lineJoin = "round";
  const tiers = Rpx >= RAIL2_MIN_RPX ? [1, 0] : [0];
  for (const tier of tiers) {
    const k = tier === 0 ? 1 : 0.72;
    const tie = clamp(Rpx * 0.11, 2.6, 9) * k; // sleeper length (css px)
    const steel = clamp(Rpx * 0.022, 0.9, 2.4) * k;
    // ballast bed: a pale casing, so the line reads on dark forest as well as on pale plains
    ctx.lineCap = "round";
    ctx.strokeStyle = Rpx >= 16 ? "rgba(168,154,132,.55)" : "rgba(226,214,190,.5)";
    ctx.lineWidth = (Rpx >= 16 ? tie + 1 : steel + 2.6) / s;
    strokeAll(ctx, tiles, tier);
    if (Rpx >= 16) {
      // sleepers: a dashed line as wide as a sleeper is long
      ctx.lineCap = "butt";
      ctx.strokeStyle = tier === 0 ? "#4a3424" : "rgba(74,52,36,.85)";
      ctx.lineWidth = tie / s;
      const gap = clamp(Rpx * 0.06, 2.2, 6);
      ctx.setLineDash([Math.max(0.9, gap * 0.45) / s, gap / s]);
      strokeAll(ctx, tiles, tier);
      ctx.setLineDash([]);
    }
    ctx.lineCap = "round";
    ctx.strokeStyle = "#2a2522";
    ctx.lineWidth = (steel + (Rpx >= 16 ? 0 : 0.5)) / s;
    strokeAll(ctx, tiles, tier);
    if (Rpx >= DETAIL_RPX) {
      ctx.strokeStyle = "rgba(210,214,222,.7)";
      ctx.lineWidth = Math.max(0.5, steel * 0.35) / s;
      strokeAll(ctx, tiles, tier);
    }
  }
  ctx.globalAlpha = a0;
}

// --- shared sprite helpers -------------------------------------------------------------------------------------------

/** Stamp a sprite of an art box (art units: 1 = half the glyph's size) at (x, y), sizeU user units across. */
function stamp(ctx, key, x, y, size, box, paint) {
  const k = size / 2; // user units per art unit
  const upx = bucketPx(deviceScale(ctx) * k, { min: 3, max: 200 });
  const spr = getSprite(key, upx, box, paint);
  drawSprite(ctx, spr, x, y, k);
}

const BOX = { x0: -1.25, y0: -1.25, x1: 1.25, y1: 1.25 };

function shadow(g, y = 0.78, rx = 0.9, ry = 0.22, a = 0.32) {
  g.fillStyle = `rgba(20,14,6,${a})`;
  g.beginPath();
  g.ellipse(0, y, rx, ry, 0, 0, Math.PI * 2);
  g.fill();
}

function inkStroke(g, upx, wPx = 1.1, col = "rgba(28,20,10,.9)") {
  g.lineWidth = wPx / upx;
  g.strokeStyle = col;
  g.stroke();
}

// --- ports ----------------------------------------------------------------------------------------------------------

/** 0: 15M+ tonnes of total cargo, 1: 5–15M, 2: under 5M or unknown (infrastructure.json ports `tonnes`, null without the
 * optional port_tonnage seed, so every port is tier 2 until it exists; PORT_PLAN §8.2). */
export function portTier(p) {
  const t = p?.tonnes;
  return t == null ? 2 : t >= 1.5e7 ? 0 : t >= 5e6 ? 1 : 2;
}

/**
 * A harbour: timber quay on the water line, a gantry crane (big ports) or a derrick (small ones), and containers
 * (every NZ port is `coastal`; a non-coastal type would get a barge). Painted upright; size = glyph width (user units).
 */
export function drawPort(ctx, x, y, size, { tier = 1, type = "coastal" } = {}) {
  const river = type !== "coastal" && type != null;
  stamp(ctx, `imp:port:${tier}:${river ? "r" : "c"}`, x, y, size, BOX, (g, upx) => paintPort(g, upx, tier, river));
}

function paintPort(g, upx, tier, river) {
  // water strip under the quay
  g.fillStyle = "#3f7fa6";
  g.beginPath();
  g.moveTo(-1.05, 0.45); g.lineTo(1.05, 0.45); g.lineTo(0.95, 0.95); g.lineTo(-0.95, 0.95); g.closePath();
  g.fill();
  g.strokeStyle = "rgba(220,240,255,.75)";
  g.lineWidth = 1 / upx;
  g.beginPath();
  g.moveTo(-0.8, 0.72); g.quadraticCurveTo(-0.65, 0.64, -0.5, 0.72);
  g.moveTo(0.1, 0.84); g.quadraticCurveTo(0.25, 0.76, 0.4, 0.84);
  g.stroke();
  // timber quay
  g.fillStyle = "#8a6238";
  g.beginPath();
  g.rect(-1.0, 0.28, 2.0, 0.2);
  g.fill();
  inkStroke(g, upx, 1);
  g.strokeStyle = "rgba(40,24,10,.6)";
  g.lineWidth = 0.8 / upx;
  g.beginPath();
  for (let k = -0.8; k <= 0.85; k += 0.27) { g.moveTo(k, 0.48); g.lineTo(k, 0.6); }
  g.stroke();
  if (river) {
    // barge with coal heaps on the water
    g.fillStyle = "#5a4a3a";
    g.beginPath();
    g.moveTo(-0.95, 0.56); g.lineTo(0.15, 0.56); g.lineTo(0.05, 0.78); g.lineTo(-0.85, 0.78); g.closePath();
    g.fill();
    inkStroke(g, upx, 1);
    g.fillStyle = "#24211f";
    g.beginPath();
    g.ellipse(-0.6, 0.57, 0.18, 0.12, 0, Math.PI, 0); g.ellipse(-0.22, 0.57, 0.18, 0.12, 0, Math.PI, 0);
    g.fill();
  } else {
    // stacked containers on the quay
    const box = (bx, by, c) => {
      g.fillStyle = c;
      g.beginPath();
      g.rect(bx, by, 0.36, 0.2);
      g.fill();
      inkStroke(g, upx, 0.9);
    };
    box(-0.95, 0.08, "#c2553a"); box(-0.57, 0.08, "#3a78a8");
    if (tier <= 1) { box(-0.76, -0.12, "#d8a23a"); box(-0.19, 0.08, "#4a8a4a"); }
    if (tier === 0) box(-0.38, -0.12, "#c2553a");
  }
  // crane
  const col = "#d86a2a";
  g.strokeStyle = col;
  g.lineCap = "butt";
  if (tier <= 1) {
    // gantry: two legs, a girder, a boom out over the water
    const h = tier === 0 ? -0.95 : -0.72;
    g.lineWidth = Math.max(1.6 / upx, 0.09);
    g.beginPath();
    g.moveTo(0.25, 0.3); g.lineTo(0.3, h); g.moveTo(0.75, 0.3); g.lineTo(0.7, h);
    g.stroke();
    g.fillStyle = col;
    g.beginPath();
    g.rect(0.12, h - 0.08, 1.0, 0.14);
    g.fill();
    inkStroke(g, upx, 0.9);
    g.strokeStyle = "rgba(30,20,10,.8)";
    g.lineWidth = 0.9 / upx;
    g.beginPath();
    g.moveTo(1.0, h + 0.06); g.lineTo(1.0, 0.1);
    g.stroke();
    g.fillStyle = "#3a3a3a";
    g.fillRect(0.93, 0.08, 0.14, 0.08);
    // cross bracing
    g.strokeStyle = "rgba(150,60,20,.9)";
    g.lineWidth = 0.9 / upx;
    g.beginPath();
    g.moveTo(0.27, -0.1); g.lineTo(0.73, h + 0.2); g.moveTo(0.73, -0.1); g.lineTo(0.27, h + 0.2);
    g.stroke();
  } else {
    // derrick: mast, jib and a hook
    g.lineWidth = Math.max(1.4 / upx, 0.08);
    g.beginPath();
    g.moveTo(0.45, 0.3); g.lineTo(0.45, -0.55); g.lineTo(0.95, -0.2);
    g.stroke();
    g.strokeStyle = "rgba(30,20,10,.8)";
    g.lineWidth = 0.9 / upx;
    g.beginPath();
    g.moveTo(0.95, -0.2); g.lineTo(0.95, 0.2);
    g.stroke();
  }
  // bollards
  g.fillStyle = "#2a2520";
  for (const bx of [-0.2, 0.55]) { g.beginPath(); g.arc(bx, 0.3, 0.05, 0, Math.PI * 2); g.fill(); }
}

// --- airports -------------------------------------------------------------------------------------------------------

/** Passengers a year from which an international airport is drawn as the big gateway (only Auckland, ≈ 4.8 m). */
export const GATEWAY_PAX = 2e6;
/**
 * infrastructure.json `hub` → glyph tier: 0 the main international gateway (passengers ≥ GATEWAY_PAX), 1 the other
 * international airports, 2 regional airports with scheduled flights, 4 anything else (no hub class).
 */
export function airportTier(a) {
  if (a?.hub === "international") return a.passengers >= GATEWAY_PAX ? 0 : 1;
  if (a?.hub === "regional") return 2;
  return 4;
}

/**
 * An airfield: a diagonal runway with threshold bars and centre dashes, a terminal and tower for international and
 * regional airports, a hangar for other fields, a parked plane for the international airports.
 */
export function drawAirport(ctx, x, y, size, { tier = 2 } = {}) {
  stamp(ctx, `imp:air:${tier}`, x, y, size, BOX, (g, upx) => paintAirport(g, upx, tier));
}

function plane(g, upx, x, y, k, rot, col = "#f4f1ea") {
  g.save();
  g.translate(x, y);
  g.rotate(rot);
  g.scale(k, k);
  g.beginPath();
  g.moveTo(0, -1); g.quadraticCurveTo(0.12, -0.9, 0.12, -0.55);
  g.lineTo(0.12, -0.2); g.lineTo(0.95, 0.15); g.lineTo(0.95, 0.32); g.lineTo(0.12, 0.12);
  g.lineTo(0.1, 0.62); g.lineTo(0.38, 0.8); g.lineTo(0.38, 0.92); g.lineTo(0, 0.84);
  g.lineTo(-0.38, 0.92); g.lineTo(-0.38, 0.8); g.lineTo(-0.1, 0.62); g.lineTo(-0.12, 0.12);
  g.lineTo(-0.95, 0.32); g.lineTo(-0.95, 0.15); g.lineTo(-0.12, -0.2); g.lineTo(-0.12, -0.55);
  g.quadraticCurveTo(-0.12, -0.9, 0, -1);
  g.closePath();
  g.fillStyle = col;
  g.fill();
  g.lineWidth = 0.9 / upx / k;
  g.strokeStyle = "rgba(28,24,30,.9)";
  g.stroke();
  g.restore();
}

function paintAirport(g, upx, tier) {
  shadow(g, 0.7, 1.0, 0.26, 0.22);
  // grass apron
  g.fillStyle = "rgba(120,140,80,.55)";
  g.beginPath();
  g.ellipse(0, 0.25, 1.08, 0.62, -0.42, 0, Math.PI * 2);
  g.fill();
  // runway
  const len = tier <= 1 ? 1.12 : tier <= 3 ? 0.95 : 0.88, wid = tier <= 1 ? 0.2 : 0.15;
  g.save();
  g.translate(0, 0.25);
  g.rotate(-0.42);
  g.fillStyle = "#4a4a4e";
  g.beginPath();
  g.rect(-len, -wid / 2, 2 * len, wid);
  g.fill();
  inkStroke(g, upx, 0.9, "rgba(20,20,24,.8)");
  g.strokeStyle = "#f2efe4";
  g.lineWidth = Math.max(0.8 / upx, wid * 0.12);
  g.setLineDash([0.12, 0.09]);
  g.beginPath();
  g.moveTo(-len + 0.22, 0); g.lineTo(len - 0.22, 0);
  g.stroke();
  g.setLineDash([]);
  g.lineWidth = 0.8 / upx;
  g.beginPath();
  for (const e of [-1, 1]) for (let k = -2; k <= 2; k++) {
    const yy = (k / 2.6) * (wid / 2);
    g.moveTo(e * (len - 0.04), yy); g.lineTo(e * (len - 0.15), yy);
  }
  g.stroke();
  // second runway for large hubs
  if (tier === 0) {
    g.fillStyle = "#55555a";
    g.beginPath();
    g.rect(-len * 0.7, -0.42, 1.4 * len, wid * 0.8);
    g.fill();
    inkStroke(g, upx, 0.8, "rgba(20,20,24,.7)");
  }
  g.restore();
  if (tier <= 2) {
    // terminal block with blue glazing and a control tower
    const tw = tier === 0 ? 0.95 : tier === 1 ? 0.75 : 0.5;
    g.fillStyle = "#e7e2d6";
    g.beginPath();
    g.rect(-0.95, -0.55, tw, 0.34);
    g.fill();
    inkStroke(g, upx, 1);
    g.fillStyle = "#4a86b8";
    g.fillRect(-0.9, -0.48, tw - 0.1, 0.1);
    g.fillStyle = "#d9d3c4";
    g.beginPath();
    g.rect(-0.95 + tw + 0.04, -0.95, 0.16, 0.74);
    g.fill();
    inkStroke(g, upx, 1);
    g.fillStyle = "#4a86b8";
    g.beginPath();
    g.moveTo(-0.95 + tw - 0.01, -1.02); g.lineTo(-0.95 + tw + 0.25, -1.02);
    g.lineTo(-0.95 + tw + 0.22, -0.88); g.lineTo(-0.95 + tw + 0.02, -0.88); g.closePath();
    g.fill();
    inkStroke(g, upx, 0.9);
  } else {
    // hangar: a curved roof shed (cargo fields get a crate beside it)
    g.fillStyle = tier === 4 ? "#8a8f96" : "#b9a888";
    g.beginPath();
    g.moveTo(-0.95, -0.2); g.lineTo(-0.95, -0.4); g.quadraticCurveTo(-0.65, -0.78, -0.35, -0.4); g.lineTo(-0.35, -0.2);
    g.closePath();
    g.fill();
    inkStroke(g, upx, 1);
    if (tier === 4) {
      g.fillStyle = "#b8874a";
      g.beginPath();
      g.rect(-0.28, -0.42, 0.24, 0.22);
      g.fill();
      inkStroke(g, upx, 0.9);
    }
  }
  if (tier <= 1 || tier === 4) plane(g, upx, 0.55, -0.35, tier === 0 ? 0.48 : 0.4, 0.55, tier === 4 ? "#d9dee6" : "#f4f1ea");
}

// --- trade routes ---------------------------------------------------------------------------------------------------

/** Per trade.json top_mode: line colour (saturated, to read on any terrain over a parchment halo), dash pattern (in line widths;
 * null = solid), marker kind and a label. */
export const MODE_STYLE = {
  road: { color: "#ee8a1e", dash: [2.4, 1.1], marker: "cart", label: "Road" },
  rail: { color: "#d2402f", dash: [3.2, 0.9], marker: "rail", label: "Rail" },
  coastal: { color: "#1f8ad2", dash: [2.4, 1.1], marker: "boat", label: "Coastal shipping" },
  other: { color: "#7d7466", dash: [1.6, 1.4], marker: "cart", label: "Other / unknown" },
};

export const TOP_ROUTES = 10; // drawn wider and fully opaque; the rest thinner and lighter

/**
 * The arc between two hexes as the map draws it (world km): a quadratic curve from the west end, bowing by `bow`
 * (a signed fraction of the chord; positive = north). Exported so an advisor can draw the same geometry.
 *   routeArc(grid, cellA, cellB, bow) → {pts: Float64Array [x,y,…], path: Path2D, ends: [ax, ay, bx, by], len, bbox}
 */
export function routeArc(grid, ca, cb, bow = 0.16) {
  let ax = grid.cx(ca), ay = grid.cy(ca), bx = grid.cx(cb), by = grid.cy(cb);
  if (bx < ax) [ax, ay, bx, by] = [bx, by, ax, ay];
  const dx = bx - ax, dy = by - ay, d = Math.hypot(dx, dy) || 1;
  const nx = dy / d, ny = -dx / d; // left of west→east: up on the map
  const qx = (ax + bx) / 2 + nx * bow * d, qy = (ay + by) / 2 + ny * bow * d;
  const N = 32;
  const pts = new Float64Array((N + 1) * 2);
  for (let k = 0; k <= N; k++) {
    const t = k / N, u = 1 - t;
    pts[2 * k] = u * u * ax + 2 * u * t * qx + t * t * bx;
    pts[2 * k + 1] = u * u * ay + 2 * u * t * qy + t * t * by;
  }
  let len = 0;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (let k = 0; k < pts.length; k += 2) {
    if (k) len += Math.hypot(pts[k] - pts[k - 2], pts[k + 1] - pts[k - 1]);
    x0 = Math.min(x0, pts[k]); x1 = Math.max(x1, pts[k]); y0 = Math.min(y0, pts[k + 1]); y1 = Math.max(y1, pts[k + 1]);
  }
  const path = new Path2D();
  path.moveTo(ax, ay);
  path.quadraticCurveTo(qx, qy, bx, by);
  return { pts, path, ends: [ax, ay, bx, by], len, bbox: [x0, y0, x1, y1] };
}

/**
 * A route along trade.json `path` (neighbouring cells along roads, rail and the Cook Strait ferry): the cell centres,
 * smoothed (Chaikin, 2 passes, ends kept), so it keeps to land and the ferry link and reads as a corridor. Routes
 * that share a corridor overlap and read as one bundle (the bigger flow is drawn on top and wider).
 */
export function routeAlongPath(grid, cells) {
  let p = [];
  for (const c of cells) p.push(grid.cx(c), grid.cy(c));
  for (let pass = 0; pass < 2 && p.length >= 6; pass++) {
    const q = [p[0], p[1]];
    for (let k = 0; k + 3 < p.length; k += 2) {
      const ax = p[k], ay = p[k + 1], bx = p[k + 2], by = p[k + 3];
      q.push(0.75 * ax + 0.25 * bx, 0.75 * ay + 0.25 * by, 0.25 * ax + 0.75 * bx, 0.25 * ay + 0.75 * by);
    }
    q.push(p[p.length - 2], p[p.length - 1]);
    p = q;
  }
  const pts = Float64Array.from(p);
  let len = 0;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const path = new Path2D();
  for (let k = 0; k < pts.length; k += 2) {
    if (k) len += Math.hypot(pts[k] - pts[k - 2], pts[k + 1] - pts[k - 1]);
    x0 = Math.min(x0, pts[k]); x1 = Math.max(x1, pts[k]); y0 = Math.min(y0, pts[k + 1]); y1 = Math.max(y1, pts[k + 1]);
    if (k) path.lineTo(pts[k], pts[k + 1]); else path.moveTo(pts[k], pts[k + 1]);
  }
  const n = pts.length;
  return { pts, path, ends: [pts[0], pts[1], pts[n - 2], pts[n - 1]], len, bbox: [x0, y0, x1, y1] };
}

/**
 * trade.json → [{route, a, b, pts: Float64Array [x,y,…], path, ends, len, bbox, weight, top, bow, style}], biggest
 * first. Each route follows trade.json `path` (routeAlongPath: along mapped roads, rail and the Cook Strait ferry,
 * so no line crosses open sea), and routes on a shared corridor bundle into one line; a route without a path falls
 * back to a gentle arc between its anchors. Neither form is data: the freight study assigns no route.
 */
export function prepareRoutes(w, trade) {
  const { grid } = w;
  const zones = new Map((trade?.zones || []).map((z) => [z.id, z]));
  // trade.json v3 ranks routes by tonnes (thousand tonnes, `tonnes_k`); there is no dollar value
  const list = [...(trade?.routes || [])].sort((p, q) => (q.tonnes_k || 0) - (p.tonnes_k || 0) || (p.rank ?? 1e9) - (q.rank ?? 1e9));
  const vmax = Math.max(1, ...list.map((r) => r.tonnes_k || 0));
  const seen = new Map(); // anchor cell → routes so far
  const routes = [];
  for (const r of list) {
    const za = zones.get(r.a), zb = zones.get(r.b);
    const ca = Array.isArray(r.path) && r.path.length ? r.path[0] : za?.anchor?.cell;
    const cb = Array.isArray(r.path) && r.path.length ? r.path[r.path.length - 1] : zb?.anchor?.cell;
    if (ca == null || cb == null || ca === cb) continue;
    const ia = seen.get(ca) || 0, ib = seen.get(cb) || 0;
    seen.set(ca, ia + 1);
    seen.set(cb, ib + 1);
    const idx = Math.max(ia, ib);
    const bow = (idx % 2 ? -1 : 1) * Math.min(0.42, 0.12 + 0.08 * Math.ceil(idx / 2));
    const arc = Array.isArray(r.path) && r.path.length >= 2 ? routeAlongPath(grid, r.path) : routeArc(grid, ca, cb, bow);
    routes.push({
      route: r, a: za || null, b: zb || null, ...arc, bow,
      weight: Math.sqrt((r.tonnes_k || 0) / vmax), top: routes.length < TOP_ROUTES,
      style: MODE_STYLE[r.top_mode] || MODE_STYLE.other,
    });
  }
  return routes;
}

/** Route line width in css px at a zoom. */
export function routeWidth(rt, Rpx) {
  // Screen px, so the national view's routes (short at NZ's scale) still read as bold arcs: 2.4 px at the home view.
  const base = clamp(2.3 + Rpx * 0.04, 2.4, 3.8);
  return base * (rt.top ? 1.1 + 1.0 * rt.weight : 0.55 + 0.5 * rt.weight);
}

// Point at fraction t along the polyline.
function along(pts, len, t) {
  let goal = len * t;
  for (let k = 2; k < pts.length; k += 2) {
    const l = Math.hypot(pts[k] - pts[k - 2], pts[k + 1] - pts[k - 1]);
    if (goal <= l || k === pts.length - 2) {
      const f = l ? Math.min(1, goal / l) : 0;
      return [pts[k - 2] + (pts[k] - pts[k - 2]) * f, pts[k - 1] + (pts[k + 1] - pts[k - 1]) * f];
    }
    goal -= l;
  }
  return [pts[0], pts[1]];
}

const MARKER_EVERY_PX = 240; // one medallion per this much route on screen (up to 4)

/**
 * Draw the routes (world transform). Smallest first so the biggest flows sit on top. Each is a parchment halo (with a
 * faint dark edge) under dashes in the mode colour; the top routes are wider and opaque, the rest thinner and lighter.
 * Marker medallions every ~240 css px along a route (the top routes at any zoom, the rest from the region view in).
 * opts.highlight: a route object to emphasise (others fade).
 */
export function drawTradeRoutes(ctx, routes, vp, o, opts = {}) {
  if (!routes?.length) return;
  const s = vp.s, Rpx = o.Rpx;
  const pad = 40 / s;
  const shown = [];
  for (let k = routes.length - 1; k >= 0; k--) {
    const rt = routes[k];
    const [x0, y0, x1, y1] = rt.bbox;
    if (x1 < vp.x0 - pad || x0 > vp.x1 + pad || y1 < vp.y0 - pad || y0 > vp.y1 + pad) continue;
    shown.push(rt);
  }
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  const alphaOf = (rt) => (opts.highlight && opts.highlight !== rt ? 0.3 : rt.top || opts.highlight === rt ? 1 : 0.72);
  for (const rt of shown) {
    const wpx = routeWidth(rt, Rpx);
    const path = rt.path;
    ctx.globalAlpha = alphaOf(rt);
    const halo = wpx * 1.5 + 2;
    ctx.strokeStyle = "rgba(30,20,8,.35)";
    ctx.lineWidth = (halo + 1.4) / s;
    ctx.stroke(path);
    ctx.strokeStyle = "rgba(250,241,214,.9)";
    ctx.lineWidth = halo / s;
    ctx.stroke(path);
    const st = rt.style;
    ctx.strokeStyle = st.color;
    ctx.lineWidth = wpx / s;
    if (st.dash) {
      ctx.lineCap = "butt";
      ctx.setLineDash(st.dash.map((d) => (d * wpx) / s));
    }
    ctx.stroke(path);
    ctx.setLineDash([]);
    ctx.lineCap = "round";
    if (st.dots) {
      // pipeline: amber beads along a dark pipe
      ctx.strokeStyle = st.dots;
      ctx.lineWidth = (wpx * 0.55) / s;
      ctx.setLineDash([0.01 / s, (wpx * 2.4) / s]);
      ctx.stroke(path);
      ctx.setLineDash([]);
    }
  }
  ctx.globalAlpha = 1;
  // anchor studs where routes start and end
  ctx.fillStyle = "#f3e6c4";
  ctx.strokeStyle = "rgba(18,12,6,.8)";
  ctx.lineWidth = 1 / s;
  const studs = new Set();
  for (const rt of shown) for (const k of [0, 2]) {
    const key = `${rt.ends[k]},${rt.ends[k + 1]}`;
    if (studs.has(key)) continue;
    studs.add(key);
    ctx.beginPath();
    ctx.arc(rt.ends[k], rt.ends[k + 1], clamp(2 + Rpx * 0.06, 2.4, 4.5) / s, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }
  // markers in screen space, spaced along each route
  const sizeFor = (rt) => clamp(10 + Rpx * 0.22, 11, 19) * (rt.top ? 0.95 + 0.25 * rt.weight : 0.78);
  o.screen();
  for (const rt of shown) {
    rt._markers = [];
    if (Rpx < 8 && !rt.top) continue;
    const n = clamp(Math.round((rt.len * s) / MARKER_EVERY_PX), 1, 4);
    const size = sizeFor(rt);
    ctx.globalAlpha = alphaOf(rt);
    for (let i = 0; i < n; i++) {
      const [mx, my] = along(rt.pts, rt.len, (i + 0.5) / n);
      const [sx, sy] = o.toScreen(mx, my);
      drawTradeMarker(ctx, rt.style.marker, sx, sy, size, rt.style.color);
      rt._markers.push([mx, my, size / 2]);
    }
  }
  ctx.globalAlpha = 1;
  o.world();
}

/** The route nearest to (x, y) km within a few css px of its line or one of its markers, or null. */
export function hitRoute(routes, x, y, Rpx, s) {
  let best = null, bestD = Infinity;
  for (const rt of routes || []) {
    const tol = (routeWidth(rt, Rpx) * 0.75 + 4) / s;
    const [x0, y0, x1, y1] = rt.bbox;
    if (x < x0 - tol - 30 / s || x > x1 + tol + 30 / s || y < y0 - tol - 30 / s || y > y1 + tol + 30 / s) continue;
    for (const [mx, my, r] of rt._markers || []) {
      if (Math.hypot(x - mx, y - my) <= (r + 2) / s) return rt;
    }
    const p = rt.pts;
    for (let k = 2; k < p.length; k += 2) {
      const d = segDist(x, y, p[k - 2], p[k - 1], p[k], p[k + 1]);
      if (d < tol && d < bestD) { bestD = d; best = rt; }
    }
  }
  return best;
}

function segDist(px, py, ax, ay, bx, by) {
  const dx = bx - ax, dy = by - ay;
  const l2 = dx * dx + dy * dy;
  const t = l2 ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / l2)) : 0;
  return Math.hypot(px - ax - t * dx, py - ay - t * dy);
}

/** A round marker for a route: a bronze-rimmed disk with a cart, boat, train, plane or barrel. Screen units. */
export function drawTradeMarker(ctx, kind, x, y, size, ring = "#c9a45c") {
  stamp(ctx, `imp:mk:${kind}:${ring}`, x, y, size, { x0: -1.2, y0: -1.2, x1: 1.2, y1: 1.3 }, (g, upx) => paintMarker(g, upx, kind, ring));
}

function paintMarker(g, upx, kind, ring) {
  g.fillStyle = "rgba(10,6,2,.35)";
  g.beginPath(); g.arc(0, 0.1, 1.02, 0, Math.PI * 2); g.fill();
  g.fillStyle = "#2a2016";
  g.beginPath(); g.arc(0, 0, 0.98, 0, Math.PI * 2); g.fill();
  g.lineWidth = Math.max(1.4 / upx, 0.14);
  g.strokeStyle = ring;
  g.stroke();
  g.fillStyle = "#f3e6c4";
  g.strokeStyle = "#f3e6c4";
  g.lineWidth = Math.max(1 / upx, 0.09);
  g.beginPath();
  if (kind === "boat") {
    g.moveTo(-0.62, 0.05); g.lineTo(0.62, 0.05); g.lineTo(0.42, 0.38); g.lineTo(-0.45, 0.38); g.closePath();
    g.fill();
    g.beginPath(); g.rect(-0.38, -0.28, 0.3, 0.3); g.rect(-0.04, -0.28, 0.3, 0.3); g.fill();
    g.beginPath(); g.moveTo(-0.7, 0.55); g.quadraticCurveTo(-0.35, 0.45, 0, 0.55); g.quadraticCurveTo(0.35, 0.65, 0.7, 0.55); g.stroke();
  } else if (kind === "rail") {
    g.rect(-0.62, -0.38, 0.7, 0.62); g.rect(0.12, -0.18, 0.5, 0.42);
    g.fill();
    g.fillStyle = "#2a2016";
    g.beginPath(); g.rect(-0.5, -0.26, 0.24, 0.2); g.fill();
    g.fillStyle = "#f3e6c4";
    g.beginPath(); for (const cx of [-0.42, 0, 0.42]) { g.moveTo(cx + 0.14, 0.36); g.arc(cx, 0.36, 0.14, 0, Math.PI * 2); } g.fill();
  } else if (kind === "plane") {
    g.moveTo(0.7, 0); g.lineTo(-0.5, -0.12); g.lineTo(-0.2, -0.62); g.lineTo(-0.38, -0.62); g.lineTo(-0.72, -0.1);
    g.lineTo(-0.72, 0.1); g.lineTo(-0.38, 0.62); g.lineTo(-0.2, 0.62); g.lineTo(-0.5, 0.12); g.closePath();
    g.fill();
  } else if (kind === "barrel") {
    g.ellipse(0, -0.42, 0.4, 0.13, 0, 0, Math.PI * 2);
    g.moveTo(-0.4, -0.42); g.lineTo(-0.4, 0.42); g.ellipse(0, 0.42, 0.4, 0.13, 0, Math.PI, 0, true); g.lineTo(0.4, -0.42);
    g.fill();
    g.strokeStyle = "#2a2016";
    g.lineWidth = Math.max(0.9 / upx, 0.07);
    g.beginPath(); g.moveTo(-0.4, -0.12); g.lineTo(0.4, -0.12); g.moveTo(-0.4, 0.16); g.lineTo(0.4, 0.16); g.stroke();
  } else {
    // covered cart
    g.moveTo(-0.62, 0.15); g.lineTo(0.5, 0.15); g.lineTo(0.5, -0.1); g.quadraticCurveTo(-0.06, -0.75, -0.62, -0.1); g.closePath();
    g.fill();
    g.beginPath(); g.moveTo(0.5, 0.02); g.lineTo(0.78, -0.08); g.stroke();
    g.fillStyle = "#2a2016";
    g.beginPath(); g.moveTo(-0.38, -0.32); g.quadraticCurveTo(-0.06, -0.52, 0.26, -0.32); g.lineWidth = 0.8 / upx; g.strokeStyle = "#2a2016"; g.stroke();
    g.fillStyle = "#f3e6c4";
    g.beginPath(); for (const cx of [-0.38, 0.3]) { g.moveTo(cx + 0.2, 0.38); g.arc(cx, 0.38, 0.2, 0, Math.PI * 2); } g.fill();
    g.fillStyle = "#2a2016";
    g.beginPath(); for (const cx of [-0.38, 0.3]) { g.moveTo(cx + 0.06, 0.38); g.arc(cx, 0.38, 0.06, 0, Math.PI * 2); } g.fill();
  }
}
