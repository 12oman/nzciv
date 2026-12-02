// Sites on hexes: NZ Defence Force camps and bases (on an octagonal parade ground, never a round plinth), restricted ground (a training area, when a boundary
// exists), wonder tiles (national parks, Great Walks, universities, heritage landmarks), protected land (the national
// parks' hexes), and wonder plaques.
// All original art drawn in code; painted once per (kind, size bucket) into sprites (render/art/sprites.js) and
// stamped into the CACHED static map by ext/layers/ (never per frame).
//
//   FORT_KINDS, fortKind(component) → "army" | "navy" | "air" | "joint" | "other"   (defence.json components)
//   drawFort(ctx, kind, x, y, size, {tier, joint, muted, coastal, airfield})   size = glyph width in ctx user units
//   drawRestricted(ctx, hatch, vp, o)                            hatched hexes + dashed boundary (see prepareCellSet)
//   prepareCellSet(w, cells) → {path: Path2D, edges: Path2D, bbox}   hex area and its outer boundary, world km
//   drawProtected(ctx, set, vp, o)                               protected land: soft green wash + dotted boundary
//   WONDER_KINDS, WONDER_MOTIFS, MOTIF_LABELS, drawWonder(ctx, kind, x, y, size, {rank, motif, variant})
//   drawPlaque(ctx, text, x, y, {kind, sub, scale})              screen-space name plate (css px)
import { bucketPx, deviceScale, getSprite, drawSprite, makePattern } from "./sprites.js";

const TAU = Math.PI * 2;

function stamp(ctx, key, x, y, size, box, paint) {
  const k = size / 2;
  const upx = bucketPx(deviceScale(ctx) * k, { min: 3, max: 220 });
  const spr = getSprite(key, upx, box, paint);
  drawSprite(ctx, spr, x, y, k);
}

function ink(g, upx, wPx = 1.1, col = "rgba(28,20,10,.92)") {
  g.lineWidth = wPx / upx;
  g.strokeStyle = col;
  g.stroke();
}

function groundShadow(g, y = 0.72, rx = 0.95, ry = 0.24, a = 0.3) {
  g.fillStyle = `rgba(18,12,4,${a})`;
  g.beginPath();
  g.ellipse(0, y, rx, ry, 0, 0, TAU);
  g.fill();
}

function star(g, x, y, r, n = 5, inner = 0.45, rot = -Math.PI / 2) {
  for (let k = 0; k < n * 2; k++) {
    const a = rot + (k * Math.PI) / n;
    const rr = k % 2 ? r * inner : r;
    k ? g.lineTo(x + rr * Math.cos(a), y + rr * Math.sin(a)) : g.moveTo(x + rr * Math.cos(a), y + rr * Math.sin(a));
  }
  g.closePath();
}

function flag(g, upx, x, y, h, col) {
  g.strokeStyle = "#3a2c1c";
  g.lineWidth = Math.max(1 / upx, 0.05);
  g.beginPath();
  g.moveTo(x, y); g.lineTo(x, y - h);
  g.stroke();
  g.fillStyle = col;
  g.beginPath();
  g.moveTo(x, y - h); g.quadraticCurveTo(x + 0.22, y - h - 0.05, x + 0.4, y - h + 0.05);
  g.lineTo(x + 0.4, y - h + 0.25); g.quadraticCurveTo(x + 0.22, y - h + 0.18, x, y - h + 0.22);
  g.closePath();
  g.fill();
  ink(g, upx, 0.8);
}

// --- forts ----------------------------------------------------------------------------------------------------------

/** Component palettes (defence.json components): walls, roof / accent, flag. */
export const FORT_KINDS = {
  army: { name: "Army", wall: "#a8966a", accent: "#5f6b3a", flag: "#e0b44a", pad: "rgba(96,108,58,.72)" },
  navy: { name: "Navy", wall: "#98a4b2", accent: "#22406a", flag: "#e8e2d0", pad: "rgba(34,64,106,.62)" },
  air: { name: "Air Force", wall: "#b2bac4", accent: "#3a6aa8", flag: "#9cc4ec", pad: "rgba(58,106,168,.55)" },
  joint: { name: "Joint headquarters", wall: "#c4bca8", accent: "#3e4656", flag: "#e6c46a", pad: "rgba(70,76,92,.55)" },
  other: { name: "Defence site", wall: "#a2a2a2", accent: "#4a4a5a", flag: "#d0d0d0", pad: "rgba(74,74,90,.5)" },
};

/** defence.json component id (army, navy, air_force, joint) → a fort kind above. */
export function fortKind(component) {
  switch (component) {
    case "army": return "army";
    case "navy": return "navy";
    case "air_force": return "air";
    case "joint": return "joint";
    default: return "other";
  }
}

/**
 * A fort glyph by component: Army = a camp of barracks huts round a parade ground; Navy = a sea wall and quay with an anchor; Air Force =
 * a hangar and airstrip with a winged roundel and a red kiwi (the RNZAF roundel); Joint = a headquarters block with the
 * three Services' flags; other = a small blockhouse. tier "major" adds a keep and a flag, "site" is a small outpost.
 * joint = a gold ring at the base. Presence and capability, never conquest.
 */
export function drawFort(ctx, kind, x, y, size, { tier = "base", joint = false, muted = false, coastal = true, airfield = false } = {}) {
  // a Navy air station would be an airfield with an anchor roundel, not a quay (none in NZ today)
  const air = airfield && kind === "navy" ? 1 : 0;
  const sea = kind === "navy" && coastal && !air ? 1 : 0;
  const key = `site:fort:${kind}:${tier}:${joint ? 1 : 0}:${muted ? 1 : 0}:${sea}:${air}`;
  stamp(ctx, key, x, y, size, { x0: -1.25, y0: -1.35, x1: 1.25, y1: 1.15 }, (g, upx) => paintFort(g, upx, kind, tier, joint, muted, !!sea, !!air));
}

/** True when a defence.json installation name is an air base or airfield (RNZAF Base …, … Airfield, … Aerodrome). */
export function isAirfieldName(name) {
  return /\bRNZAF\b|\bAir Base\b|\bAirfield\b|\bAerodrome\b/i.test(name || "");
}

function paintFort(g, upx, kind, tier, joint, muted, sea, air = false) {
  const pal = FORT_KINDS[kind] || FORT_KINDS.other;
  const small = tier === "site";
  const k = small ? 0.72 : 1;
  if (muted) g.globalAlpha = 0.85;
  groundShadow(g, 0.62, 1.0 * k, 0.26 * k);
  // A component-tinted parade ground: a chamfered square seen at an angle (an octagon), so a defence site never
  // reads as a wonder's round plinth; a hairline in the component colour runs round it.
  const oct = (sc) => {
    const rx = 1.06 * k * sc, ry = 0.42 * k * sc, cy = 0.42, c = 0.42;
    g.beginPath();
    g.moveTo(-rx * (1 - c), cy - ry); g.lineTo(rx * (1 - c), cy - ry); g.lineTo(rx, cy - ry * (1 - c));
    g.lineTo(rx, cy + ry * (1 - c)); g.lineTo(rx * (1 - c), cy + ry); g.lineTo(-rx * (1 - c), cy + ry);
    g.lineTo(-rx, cy + ry * (1 - c)); g.lineTo(-rx, cy - ry * (1 - c));
    g.closePath();
  };
  oct(1);
  g.fillStyle = pal.pad;
  g.fill();
  ink(g, upx, 0.9, "rgba(30,20,10,.6)");
  oct(0.86);
  g.lineWidth = Math.max(1 / upx, 0.04);
  g.strokeStyle = pal.flag;
  g.globalAlpha *= 0.7;
  g.stroke();
  g.globalAlpha = muted ? 0.85 : 1;
  if (joint) {
    oct(1.07);
    g.lineWidth = Math.max(1.6 / upx, 0.1);
    g.strokeStyle = "#e6c46a";
    g.stroke();
    ink(g, upx, 0.7, "rgba(80,56,10,.8)");
  }
  g.save();
  g.scale(k, k);
  if (air) paintAirBase(g, upx / k, pal, tier, "anchor");
  else if (kind === "army") paintArmyCamp(g, upx / k, pal, tier);
  else if (kind === "navy") paintNavalFort(g, upx / k, pal, tier, sea);
  else if (kind === "air") paintAirBase(g, upx / k, pal, tier, "kiwi");
  else if (kind === "joint") paintHeadquarters(g, upx / k, pal, tier);
  else paintPalisade(g, upx / k, pal, tier, false);
  g.restore();
  g.globalAlpha = 1;
}

function paintArmyCamp(g, upx, pal, tier) {
  // an army camp (Linton, Burnham, Waiouru): a gravel parade ground seen at an angle, ringed by rows of long
  // barracks huts with pitched roofs, and a flagpole on the parade ground
  g.beginPath();
  g.moveTo(-1.0, 0.2); g.lineTo(0.2, -0.36); g.lineTo(1.0, 0.1); g.lineTo(-0.2, 0.7); g.closePath();
  g.fillStyle = "#6f6248";
  g.fill();
  g.beginPath();
  g.moveTo(-0.9, 0.14); g.lineTo(0.2, -0.28); g.lineTo(0.9, 0.08); g.lineTo(-0.2, 0.6); g.closePath();
  g.fillStyle = "#b9a878";
  g.fill();
  ink(g, upx, 0.9);
  const hut = (x, y) => {
    g.fillStyle = pal.wall;
    g.beginPath(); g.rect(x - 0.2, y - 0.1, 0.4, 0.14); g.fill(); ink(g, upx, 0.7);
    g.fillStyle = pal.accent;
    g.beginPath(); g.moveTo(x - 0.22, y - 0.1); g.lineTo(x - 0.16, y - 0.2); g.lineTo(x + 0.16, y - 0.2); g.lineTo(x + 0.22, y - 0.1); g.closePath(); g.fill(); ink(g, upx, 0.7);
  };
  const huts = tier === "site" ? [[-0.42, -0.02], [0.32, 0.34]] : [[-0.5, -0.06], [-0.04, -0.28], [0.5, 0.04], [0.32, 0.4], [-0.26, 0.44]];
  for (const [x, y] of huts.sort((a, b) => a[1] - b[1])) hut(x, y);
  if (tier === "major") {
    // a two-storey headquarters block
    g.fillStyle = pal.wall;
    g.beginPath(); g.rect(-0.2, -0.52, 0.4, 0.3); g.fill(); ink(g, upx, 1);
    g.fillStyle = "#3a3020";
    for (let c = 0; c < 3; c++) g.fillRect(-0.14 + c * 0.11, -0.44, 0.06, 0.07);
    flag(g, upx, 0.06, 0.16, 0.78, pal.flag);
  } else {
    flag(g, upx, 0.05, 0.16, 0.62, pal.flag);
  }
}

function paintNavalFort(g, upx, pal, tier, sea) {
  // water in front (inland sites: a paved yard), a stone quay wall, a slipway shed and an anchor emblem
  g.fillStyle = sea ? "#3f7fa6" : "#8a8a86";
  g.beginPath();
  g.moveTo(-1.1, 0.5); g.lineTo(1.1, 0.5); g.lineTo(1.0, 0.95); g.lineTo(-1.0, 0.95); g.closePath();
  g.fill();
  g.fillStyle = pal.wall;
  g.beginPath();
  g.moveTo(-1.0, 0.52); g.lineTo(-0.9, 0.12); g.lineTo(0.9, 0.12); g.lineTo(1.0, 0.52); g.closePath();
  g.fill();
  ink(g, upx, 1);
  g.strokeStyle = "rgba(40,40,50,.45)";
  g.lineWidth = 0.8 / upx;
  g.beginPath();
  g.moveTo(-0.95, 0.32); g.lineTo(0.95, 0.32);
  for (let x = -0.7; x < 0.9; x += 0.3) { g.moveTo(x, 0.12); g.lineTo(x, 0.32); g.moveTo(x + 0.15, 0.32); g.lineTo(x + 0.15, 0.52); }
  g.stroke();
  // shed with a pitched roof
  g.fillStyle = "#d8d2c4";
  g.beginPath();
  g.rect(-0.8, -0.28, 0.7, 0.4);
  g.fill();
  ink(g, upx, 1);
  g.fillStyle = pal.accent;
  g.beginPath();
  g.moveTo(-0.86, -0.26); g.lineTo(-0.45, -0.56); g.lineTo(-0.04, -0.26); g.closePath();
  g.fill();
  ink(g, upx, 1);
  // anchor medallion
  g.beginPath();
  g.arc(0.42, -0.18, 0.34, 0, TAU);
  g.fillStyle = pal.accent;
  g.fill();
  ink(g, upx, 1);
  g.strokeStyle = "#f2ead6";
  g.lineWidth = Math.max(1.2 / upx, 0.06);
  g.beginPath();
  g.moveTo(0.42, -0.4); g.lineTo(0.42, 0.04);
  g.moveTo(0.3, -0.3); g.lineTo(0.54, -0.3);
  g.moveTo(0.24, -0.08); g.quadraticCurveTo(0.42, 0.12, 0.6, -0.08);
  g.stroke();
  g.beginPath();
  g.arc(0.42, -0.44, 0.05, 0, TAU);
  g.stroke();
  if (tier === "major" && sea) {
    // a grey warship at the quay
    g.fillStyle = "#6a7480";
    g.beginPath();
    g.moveTo(-0.95, 0.6); g.lineTo(0.75, 0.6); g.lineTo(0.95, 0.56); g.lineTo(0.7, 0.8); g.lineTo(-0.85, 0.8); g.closePath();
    g.fill();
    ink(g, upx, 0.9);
    g.fillStyle = "#8a949e";
    g.beginPath();
    g.rect(-0.35, 0.46, 0.4, 0.14); g.rect(-0.2, 0.36, 0.14, 0.1);
    g.fill();
    ink(g, upx, 0.8);
    flag(g, upx, 0.86, 0.12, 0.6, pal.flag);
  }
}

function paintAirBase(g, upx, pal, tier, emblem = "kiwi") {
  // airstrip, an arched hangar and a winged roundel
  g.save();
  g.translate(0, 0.42);
  g.rotate(-0.12);
  g.fillStyle = "#55585c";
  g.beginPath();
  g.rect(-1.05, -0.11, 2.1, 0.22);
  g.fill();
  ink(g, upx, 0.9);
  g.strokeStyle = "#f2efe4";
  g.lineWidth = 0.9 / upx;
  g.setLineDash([0.14, 0.1]);
  g.beginPath();
  g.moveTo(-0.85, 0); g.lineTo(0.85, 0);
  g.stroke();
  g.setLineDash([]);
  g.restore();
  // hangar
  g.fillStyle = pal.wall;
  g.beginPath();
  g.moveTo(-0.95, 0.2); g.lineTo(-0.95, -0.05); g.bezierCurveTo(-0.9, -0.52, -0.1, -0.52, -0.05, -0.05); g.lineTo(-0.05, 0.2);
  g.closePath();
  g.fill();
  ink(g, upx, 1);
  g.fillStyle = "#3a3c40";
  g.beginPath();
  g.rect(-0.72, -0.04, 0.44, 0.24);
  g.fill();
  // winged roundel
  g.fillStyle = pal.accent;
  g.beginPath();
  g.moveTo(0.05, -0.3); g.lineTo(0.98, -0.42); g.lineTo(0.9, -0.28); g.lineTo(0.55, -0.16); g.lineTo(0.05, -0.16); g.closePath();
  g.fill();
  ink(g, upx, 0.9);
  g.beginPath();
  g.arc(0.42, -0.24, 0.24, 0, TAU);
  g.fillStyle = "#f2ead6";
  g.fill();
  ink(g, upx, 0.9);
  if (emblem === "anchor") {
    // a small anchor in the roundel (Navy / Marine Corps aviation)
    g.strokeStyle = pal.accent;
    g.lineWidth = Math.max(1.2 / upx, 0.045);
    g.lineCap = "round";
    g.beginPath();
    g.moveTo(0.42, -0.38); g.lineTo(0.42, -0.1);
    g.moveTo(0.34, -0.31); g.lineTo(0.5, -0.31);
    g.moveTo(0.3, -0.18); g.quadraticCurveTo(0.42, -0.04, 0.54, -0.18);
    g.stroke();
    g.lineCap = "butt";
  } else if (emblem === "kiwi") {
    // the RNZAF roundel's red kiwi: a round body, a small head and a long beak, facing left
    g.fillStyle = "#c8202e";
    g.beginPath(); g.ellipse(0.46, -0.22, 0.11, 0.085, 0, 0, TAU); g.fill();
    g.beginPath(); g.arc(0.35, -0.27, 0.045, 0, TAU); g.fill();
    g.strokeStyle = "#c8202e";
    g.lineCap = "round";
    g.lineWidth = Math.max(1 / upx, 0.025);
    g.beginPath();
    g.moveTo(0.33, -0.26); g.quadraticCurveTo(0.27, -0.2, 0.23, -0.12);
    g.moveTo(0.43, -0.14); g.lineTo(0.42, -0.08); g.moveTo(0.5, -0.14); g.lineTo(0.51, -0.08);
    g.stroke();
    g.lineCap = "butt";
  } else {
    g.beginPath();
    star(g, 0.42, -0.24, 0.17, 5, 0.42);
    g.fillStyle = pal.accent;
    g.fill();
  }
  if (tier === "major") {
    // a parked jet
    g.save();
    g.translate(0.55, 0.18);
    g.rotate(-0.2);
    g.fillStyle = "#c8ccd2";
    g.beginPath();
    g.moveTo(0.38, 0); g.lineTo(-0.3, -0.05); g.lineTo(-0.1, -0.3); g.lineTo(-0.2, -0.3); g.lineTo(-0.42, -0.05);
    g.lineTo(-0.5, -0.14); g.lineTo(-0.56, -0.14); g.lineTo(-0.5, 0); g.lineTo(-0.56, 0.14); g.lineTo(-0.5, 0.14);
    g.lineTo(-0.42, 0.05); g.lineTo(-0.2, 0.3); g.lineTo(-0.1, 0.3); g.lineTo(-0.3, 0.05); g.closePath();
    g.fill();
    ink(g, upx, 0.8);
    g.restore();
  }
}

function paintHeadquarters(g, upx, pal, tier) {
  // a headquarters block: a stone-faced office building with a window grid and three flagpoles (Army, Navy, Air Force)
  const h = tier === "major" ? 1.02 : 0.8;
  g.beginPath(); g.rect(-0.78, 0.36 - h, 0.98, h);
  g.fillStyle = pal.wall;
  g.fill();
  ink(g, upx, 1);
  g.fillStyle = "rgba(0,0,0,.14)";
  g.fillRect(-0.06, 0.36 - h, 0.26, h);
  g.fillStyle = "#4a5a6e";
  for (let r = 0; r < Math.floor((h - 0.2) / 0.17); r++) for (let c = 0; c < 4; c++) g.fillRect(-0.7 + c * 0.22, 0.36 - h + 0.1 + r * 0.17, 0.12, 0.09);
  g.fillStyle = pal.accent;
  g.fillRect(-0.82, 0.36 - h - 0.05, 1.06, 0.06);
  g.fillStyle = "#2e2618";
  g.fillRect(-0.38, 0.14, 0.16, 0.22);
  const flags = ["#5f6b3a", "#22406a", "#3a6aa8"];
  flags.forEach((col, i) => flag(g, upx, 0.42 + i * 0.2, 0.36, 0.86 - i * 0.04, col));
}

function paintPalisade(g, upx, pal, tier, chevron) {
  // a timber palisade ring around a blockhouse (an unclassified defence site; `chevron` adds a banner)
  g.save();
  g.translate(0, 0.25);
  g.scale(1, 0.5);
  g.beginPath();
  g.arc(0, 0, 0.92, 0, TAU);
  g.fillStyle = "#8a7656";
  g.fill();
  ink(g, upx / 0.5 * 0.7, 1);
  g.beginPath();
  g.arc(0, -0.1, 0.72, 0, TAU);
  g.fillStyle = "#b7a47a";
  g.fill();
  g.restore();
  // stakes along the front arc
  g.fillStyle = "#6a4e2e";
  for (let a = 0.15; a < Math.PI - 0.1; a += 0.22) {
    const sx = Math.cos(a) * 0.92, sy = 0.25 + Math.sin(a) * 0.46;
    g.beginPath();
    g.moveTo(sx - 0.05, sy); g.lineTo(sx - 0.05, sy - 0.2); g.lineTo(sx, sy - 0.27); g.lineTo(sx + 0.05, sy - 0.2); g.lineTo(sx + 0.05, sy);
    g.closePath();
    g.fill();
  }
  // blockhouse
  g.fillStyle = pal.wall;
  g.beginPath();
  g.rect(-0.32, -0.25, 0.64, 0.42);
  g.fill();
  ink(g, upx, 1);
  g.fillStyle = pal.accent;
  g.beginPath();
  g.moveTo(-0.4, -0.22); g.lineTo(0, -0.52); g.lineTo(0.4, -0.22); g.closePath();
  g.fill();
  ink(g, upx, 1);
  g.fillStyle = "#2e2618";
  g.fillRect(-0.07, -0.05, 0.14, 0.22);
  if (chevron) {
    // banner with a chevron
    g.strokeStyle = "#3a2c1c";
    g.lineWidth = Math.max(1 / upx, 0.05);
    g.beginPath(); g.moveTo(0.6, 0.2); g.lineTo(0.6, -0.75); g.stroke();
    g.fillStyle = pal.accent;
    g.beginPath();
    g.moveTo(0.6, -0.75); g.lineTo(1.02, -0.75); g.lineTo(1.02, -0.28); g.lineTo(0.81, -0.4); g.lineTo(0.6, -0.28); g.closePath();
    g.fill();
    ink(g, upx, 0.8);
    g.strokeStyle = pal.flag;
    g.lineWidth = Math.max(1.2 / upx, 0.06);
    g.beginPath(); g.moveTo(0.66, -0.62); g.lineTo(0.81, -0.52); g.lineTo(0.96, -0.62); g.stroke();
  } else {
    flag(g, upx, 0.55, 0.15, tier === "major" ? 0.85 : 0.65, pal.flag);
  }
}

// --- restricted ground and protected land ------------------------------------------------------------------------

/** A set of hexes as a fill path and its outer boundary (edges whose neighbour is outside the set), world km. */
export function prepareCellSet(w, cells) {
  const { grid } = w;
  const set = new Set(cells);
  const path = new Path2D(), edges = new Path2D();
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const C = grid.corners;
  for (const i of set) {
    const x = grid.cx(i), y = grid.cy(i);
    path.moveTo(x + C[0][0], y + C[0][1]);
    for (let k = 1; k < 6; k++) path.lineTo(x + C[k][0], y + C[k][1]);
    path.closePath();
    for (let d = 0; d < 6; d++) {
      const j = grid.neighbour(i, d);
      if (j >= 0 && set.has(j)) continue;
      // edge d runs from corner d to corner d+1
      edges.moveTo(x + C[d][0], y + C[d][1]);
      edges.lineTo(x + C[(d + 1) % 6][0], y + C[(d + 1) % 6][1]);
    }
    x0 = Math.min(x0, x - grid.R); y0 = Math.min(y0, y - grid.R);
    x1 = Math.max(x1, x + grid.R); y1 = Math.max(y1, y + grid.R);
  }
  return { path, edges, bbox: [x0, y0, x1, y1], cells: set };
}

const inView = (b, vp, pad) => !(b[2] < vp.x0 - pad || b[0] > vp.x1 + pad || b[3] < vp.y0 - pad || b[1] > vp.y1 + pad);

function hatchPattern(ctx, dpr, s) {
  const p = makePattern(ctx, "site:hatch", 10, dpr, (g, n) => {
    g.strokeStyle = "rgba(120,30,20,.55)";
    g.lineWidth = 1.6;
    g.lineCap = "butt";
    for (const o of [-n, 0, n]) {
      g.beginPath();
      g.moveTo(o, n); g.lineTo(o + n, 0);
      g.stroke();
    }
  });
  // the tile is in css px; the context is in km: scale the pattern so the hatching stays 10 css px apart
  try { p.setTransform(new DOMMatrix().scale(1 / s)); } catch { /* old browsers: hatching scales with the map */ }
  return p;
}

/**
 * Restricted ground: diagonal red-brown hatching over the hexes of each range, a faint wash and a dashed boundary
 * (world transform). sets: from prepareCellSet.
 */
export function drawRestricted(ctx, sets, vp, o) {
  const s = vp.s;
  const pad = 2 * (o.Rpx / s);
  const vis = sets.filter((st) => inView(st.bbox, vp, pad));
  if (!vis.length) return;
  ctx.fillStyle = "rgba(150,60,40,.12)";
  for (const st of vis) ctx.fill(st.path);
  if (o.Rpx >= 5) {
    ctx.fillStyle = hatchPattern(ctx, vp.dpr, s);
    for (const st of vis) ctx.fill(st.path);
  }
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.strokeStyle = "rgba(40,10,6,.45)";
  ctx.lineWidth = Math.max(1.6, Math.min(3.4, o.Rpx * 0.1)) / s;
  for (const st of vis) ctx.stroke(st.edges);
  ctx.strokeStyle = "rgba(214,92,62,.9)";
  ctx.lineWidth = Math.max(1, Math.min(2.2, o.Rpx * 0.06)) / s;
  ctx.setLineDash([5 / s, 3.5 / s]);
  for (const st of vis) ctx.stroke(st.edges);
  ctx.setLineDash([]);
}

/** Protected land (big national parks): a soft green wash and a dotted pale-green boundary. */
export function drawProtected(ctx, sets, vp, o) {
  const s = vp.s;
  const pad = 2 * (o.Rpx / s);
  const vis = sets.filter((st) => inView(st.bbox, vp, pad));
  if (!vis.length) return;
  ctx.fillStyle = "rgba(90,170,90,.14)";
  for (const st of vis) ctx.fill(st.path);
  ctx.lineCap = "round";
  ctx.strokeStyle = "rgba(10,40,10,.35)";
  ctx.lineWidth = Math.max(1.4, Math.min(3, o.Rpx * 0.09)) / s;
  for (const st of vis) ctx.stroke(st.edges);
  ctx.strokeStyle = "rgba(170,230,150,.9)";
  ctx.lineWidth = Math.max(1, Math.min(2.2, o.Rpx * 0.06)) / s;
  ctx.setLineDash([0.1 / s, 4 / s]);
  ctx.lineWidth = Math.max(1.8, Math.min(3.2, o.Rpx * 0.08)) / s;
  for (const st of vis) ctx.stroke(st.edges);
  ctx.setLineDash([]);
}

// --- wonders --------------------------------------------------------------------------------------------------------

export const WONDER_KINDS = {
  natural: { name: "National park", ring: "#8fd07a", base: "#3f6a34", icon: "w-park" },
  recreation: { name: "Great Walk", ring: "#f0a860", base: "#5a4424", icon: "w-walk" },
  university: { name: "University", ring: "#8fb8ec", base: "#2c4a78", icon: "w-university" },
  landmark: { name: "Heritage landmark", ring: "#ecc46a", base: "#6a4a1c", icon: "w-landmark" },
};

/**
 * Wonder motifs: what stands on the plinth. Each wonder gets the motif that says what the site is (ext/layers/model.js
 * maps wonder ids to motifs); `variant` only picks a fallback for an id it does not know.
 */
export const WONDER_MOTIFS = {
  natural: ["peak", "fiord", "volcano", "river", "forest", "coast", "geyser", "obelisk"],
  recreation: ["track"],
  university: ["hall", "redhall", "spire"],
  landmark: ["portico", "chapel", "cottage", "castle", "hull", "incline", "bridge", "brickhall", "rotunda", "memorial", "dam", "obelisk"],
};
export const MOTIF_LABELS = {
  peak: "Snow peak", fiord: "Fiord", volcano: "Volcano", river: "River & lake", forest: "Forest", geyser: "Hot springs & geysers",
  coast: "Coast & lighthouse", track: "Great Walk track & hut", bridge: "Gorge suspension bridge", dam: "Dam", obelisk: "Obelisk",
  hall: "Domed hall", redhall: "Domed hall (red)", spire: "Clock tower", brickhall: "Brick hall", rotunda: "Rotunda",
  memorial: "Memorial arch", portico: "Neoclassical front", chapel: "Gothic church", cottage: "Colonial house",
  castle: "Castle", hull: "Ship's hull", incline: "Coal incline",
};
const FALLBACK = { natural: ["peak", "forest", "river"], recreation: ["track", "track", "track"], university: ["hall", "redhall", "spire"], landmark: ["obelisk", "memorial", "rotunda"] };

/**
 * A wonder tile: a raised round plinth with a gold rim (the wonder "seal"), and the wonder itself on top, drawn from
 * its `motif` (see WONDER_MOTIFS). Without a motif, `variant` picks one of three generic ones for the kind.
 */
export function drawWonder(ctx, kind, x, y, size, { variant = 0, rank = null, motif = null } = {}) {
  const fb = FALLBACK[kind] || FALLBACK.landmark;
  const mo = motif && MOTIF_LABELS[motif] ? motif : fb[((variant % 3) + 3) % 3];
  const top = rank != null && rank <= 3 ? 1 : 0;
  stamp(ctx, `site:wonder:${kind}:${mo}:${top}`, x, y, size, { x0: -1.2, y0: -1.45, x1: 1.2, y1: 1.1 }, (g, upx) => paintWonder(g, upx, kind, mo, top));
}

function plinth(g, upx, pal, top) {
  groundShadow(g, 0.66, 1.05, 0.3, 0.35);
  // drum
  g.fillStyle = "#5a4a32";
  g.beginPath();
  g.ellipse(0, 0.5, 0.98, 0.34, 0, 0, Math.PI);
  g.lineTo(-0.98, 0.36);
  g.ellipse(0, 0.36, 0.98, 0.34, 0, Math.PI, 0, true);
  g.closePath();
  g.fill();
  ink(g, upx, 1);
  g.beginPath();
  g.ellipse(0, 0.36, 0.98, 0.34, 0, 0, TAU);
  g.fillStyle = pal.base;
  g.fill();
  g.lineWidth = Math.max(1.6 / upx, top ? 0.09 : 0.06);
  g.strokeStyle = top ? "#f2d27a" : "#c9a45c";
  g.stroke();
  ink(g, upx, 0.7, "rgba(40,26,6,.8)");
}

function paintWonder(g, upx, kind, motif, top) {
  const pal = WONDER_KINDS[kind] || WONDER_KINDS.landmark;
  plinth(g, upx, pal, top);
  (MOTIF_PAINT[motif] || MOTIF_PAINT.obelisk)(g, upx);
  if (top) {
    // a small gold star for the top three of a rule
    g.beginPath();
    star(g, 0.82, -1.18, 0.2, 5, 0.45);
    g.fillStyle = "#f2d27a";
    g.fill();
    ink(g, upx, 0.8, "rgba(60,40,6,.9)");
  }
}

function pine(g, upx, x, y, h, col = "#2f5a32") {
  g.fillStyle = col;
  g.beginPath();
  g.moveTo(x, y - h); g.lineTo(x + h * 0.32, y - h * 0.35); g.lineTo(x + h * 0.18, y - h * 0.35); g.lineTo(x + h * 0.38, y);
  g.lineTo(x - h * 0.38, y); g.lineTo(x - h * 0.18, y - h * 0.35); g.lineTo(x - h * 0.32, y - h * 0.35); g.closePath();
  g.fill();
  ink(g, upx, 0.8);
}

function paintPeak(g, upx) {
  // mountain
  g.fillStyle = "#7a8494";
  g.beginPath();
  g.moveTo(-0.92, 0.36); g.lineTo(-0.3, -0.85); g.lineTo(-0.05, -0.45); g.lineTo(0.2, -1.05); g.lineTo(0.92, 0.36); g.closePath();
  g.fill();
  ink(g, upx, 1.1);
  // shaded flank
  g.fillStyle = "rgba(0,0,0,.18)";
  g.beginPath();
  g.moveTo(0.2, -1.05); g.lineTo(0.92, 0.36); g.lineTo(0.3, 0.36); g.lineTo(0.35, -0.4); g.closePath();
  g.fill();
  // snow caps
  g.fillStyle = "#f4f6fa";
  g.beginPath();
  g.moveTo(0.2, -1.05); g.lineTo(0.42, -0.62); g.lineTo(0.3, -0.68); g.lineTo(0.18, -0.58); g.lineTo(0.06, -0.7); g.closePath();
  g.moveTo(-0.3, -0.85); g.lineTo(-0.16, -0.58); g.lineTo(-0.28, -0.63); g.lineTo(-0.4, -0.62); g.closePath();
  g.fill();
  // waterfall
  g.fillStyle = "#cfe8f6";
  g.beginPath();
  g.moveTo(-0.08, -0.35); g.lineTo(0.06, -0.35); g.lineTo(0.12, 0.3); g.lineTo(-0.12, 0.3); g.closePath();
  g.fill();
  g.fillStyle = "#5fa8d8";
  g.beginPath();
  g.ellipse(0, 0.36, 0.32, 0.1, 0, 0, TAU);
  g.fill();
  // pines
  pine(g, upx, -0.62, 0.42, 0.52);
  pine(g, upx, -0.38, 0.48, 0.4, "#3a6a3a");
  pine(g, upx, 0.6, 0.44, 0.5);
}

function paintUniversity(g, upx, v) {
  const stone = "#e8dcc2", shade = "#c8b894", roof = v === 1 ? "#8a3a2a" : v === 2 ? "#4a7650" : "#3e6a8a";
  // main hall
  g.fillStyle = stone;
  g.beginPath();
  g.rect(-0.82, -0.2, 1.3, 0.56);
  g.fill();
  ink(g, upx, 1);
  // portico columns
  g.fillStyle = shade;
  for (let c = 0; c < 5; c++) g.fillRect(-0.68 + c * 0.24, -0.08, 0.08, 0.42);
  // pediment
  g.fillStyle = stone;
  g.beginPath();
  g.moveTo(-0.9, -0.18); g.lineTo(-0.17, -0.52); g.lineTo(0.56, -0.18); g.closePath();
  g.fill();
  ink(g, upx, 1);
  // dome
  g.fillStyle = roof;
  g.beginPath();
  g.moveTo(-0.48, -0.42); g.bezierCurveTo(-0.46, -0.95, 0.12, -0.95, 0.14, -0.42); g.closePath();
  g.fill();
  ink(g, upx, 1);
  g.fillStyle = "#f2d27a";
  g.beginPath(); g.arc(-0.17, -0.86, 0.06, 0, TAU); g.fill();
  // bell tower
  g.fillStyle = stone;
  g.beginPath();
  g.rect(0.52, -0.82, 0.3, 1.18);
  g.fill();
  ink(g, upx, 1);
  g.fillStyle = roof;
  g.beginPath();
  g.moveTo(0.48, -0.8); g.lineTo(0.67, -1.22); g.lineTo(0.86, -0.8); g.closePath();
  g.fill();
  ink(g, upx, 1);
  g.beginPath(); g.arc(0.67, -0.6, 0.09, 0, TAU);
  g.fillStyle = "#fbf4e0"; g.fill(); ink(g, upx, 0.8);
  g.fillStyle = "#3a2e20";
  g.fillRect(0.62, -0.38, 0.1, 0.16);
  // steps
  g.fillStyle = "#d4c6a6";
  g.fillRect(-0.86, 0.32, 1.38, 0.08);
}

function paintLandmark(g, upx, v) {
  const stone = "#ece2cc";
  if (v === 1) {
    // a tall memorial arch
    g.fillStyle = stone;
    g.beginPath();
    g.moveTo(-0.7, 0.36); g.lineTo(-0.7, -0.72); g.lineTo(0.7, -0.72); g.lineTo(0.7, 0.36);
    g.lineTo(0.3, 0.36); g.lineTo(0.3, -0.1); g.bezierCurveTo(0.3, -0.46, -0.3, -0.46, -0.3, -0.1); g.lineTo(-0.3, 0.36);
    g.closePath();
    g.fill();
    ink(g, upx, 1.1);
    g.fillStyle = "#d6c8a8";
    g.fillRect(-0.76, -0.86, 1.52, 0.16);
    g.strokeStyle = "rgba(28,20,10,.9)";
    g.lineWidth = 1 / upx;
    g.strokeRect(-0.76, -0.86, 1.52, 0.16);
  } else if (v === 2) {
    // a domed rotunda memorial
    g.fillStyle = stone;
    g.beginPath();
    g.rect(-0.72, -0.25, 1.44, 0.6);
    g.fill();
    ink(g, upx, 1);
    g.fillStyle = "#cfc0a0";
    for (let c = 0; c < 6; c++) g.fillRect(-0.62 + c * 0.24, -0.18, 0.08, 0.5);
    g.fillStyle = "#e2d6bc";
    g.beginPath();
    g.moveTo(-0.62, -0.25); g.bezierCurveTo(-0.6, -1.0, 0.6, -1.0, 0.62, -0.25); g.closePath();
    g.fill();
    ink(g, upx, 1);
  } else {
    // an obelisk in front of a low colonnade
    g.fillStyle = "#d8ccb0";
    g.beginPath();
    g.rect(-0.85, -0.05, 1.7, 0.4);
    g.fill();
    ink(g, upx, 0.9);
    g.fillStyle = "#c4b694";
    for (let c = 0; c < 7; c++) g.fillRect(-0.78 + c * 0.24, 0.02, 0.07, 0.3);
    g.fillStyle = stone;
    g.beginPath();
    g.moveTo(-0.14, 0.36); g.lineTo(-0.09, -0.98); g.lineTo(0, -1.12); g.lineTo(0.09, -0.98); g.lineTo(0.14, 0.36); g.closePath();
    g.fill();
    ink(g, upx, 1.1);
    g.fillStyle = "rgba(0,0,0,.14)";
    g.beginPath();
    g.moveTo(0, -1.12); g.lineTo(0.09, -0.98); g.lineTo(0.14, 0.36); g.lineTo(0.02, 0.36); g.closePath();
    g.fill();
  }
}

// --- wonder motifs (all in plinth units: ground at y ≈ 0.36, the top of the box at y = -1.45) -----------------------

function poly(g, pts) {
  g.beginPath();
  for (let k = 0; k < pts.length; k += 2) (k ? g.lineTo : g.moveTo).call(g, pts[k], pts[k + 1]);
  g.closePath();
}
function fillInk(g, upx, fill, w = 1) {
  g.fillStyle = fill;
  g.fill();
  ink(g, upx, w);
}
function roundTree(g, upx, x, y, r, col = "#4f7a3a") {
  g.fillStyle = "#5a3e24";
  g.fillRect(x - r * 0.12, y - r * 0.9, r * 0.24, r * 0.9);
  g.beginPath();
  g.arc(x, y - r * 1.2, r * 0.7, 0, TAU);
  fillInk(g, upx, col, 0.8);
}
function water(g, upx, y0 = 0.2) {
  g.beginPath();
  g.ellipse(0, 0.36, 0.96, 0.33, 0, 0, TAU);
  g.save();
  g.clip();
  g.fillStyle = "#4f9ccc";
  g.fillRect(-1, y0, 2, 1);
  g.strokeStyle = "rgba(230,245,255,.75)";
  g.lineWidth = 0.9 / upx;
  g.beginPath();
  for (const [x, y] of [[-0.6, y0 + 0.14], [0.1, y0 + 0.24], [0.5, y0 + 0.12], [-0.25, y0 + 0.32]]) {
    g.moveTo(x - 0.14, y); g.quadraticCurveTo(x - 0.07, y - 0.05, x, y); g.quadraticCurveTo(x + 0.07, y + 0.05, x + 0.14, y);
  }
  g.stroke();
  g.restore();
}

function paintForest(g, upx) {
  // a blue-green ridge in the haze, then a valley of pines and broadleaf trees
  g.beginPath();
  g.moveTo(-0.95, 0.3); g.bezierCurveTo(-0.7, -0.6, -0.35, -0.75, -0.05, -0.45); g.bezierCurveTo(0.2, -0.85, 0.65, -0.7, 0.95, 0.1);
  g.lineTo(0.95, 0.36); g.lineTo(-0.95, 0.36); g.closePath();
  fillInk(g, upx, "#5d7f86", 1);
  g.fillStyle = "rgba(236,242,246,.55)";
  g.beginPath(); g.ellipse(0, -0.12, 0.92, 0.13, 0, 0, TAU); g.fill();
  g.beginPath();
  g.moveTo(-0.95, 0.36); g.bezierCurveTo(-0.6, -0.05, -0.2, 0.0, 0.1, 0.08); g.bezierCurveTo(0.45, -0.08, 0.75, -0.02, 0.95, 0.2); g.lineTo(0.95, 0.4); g.lineTo(-0.95, 0.4);
  g.closePath();
  fillInk(g, upx, "#4d7a3c", 0.9);
  roundTree(g, upx, -0.2, 0.36, 0.34, "#c8742e");
  pine(g, upx, -0.66, 0.44, 0.62);
  pine(g, upx, -0.44, 0.48, 0.5, "#3a6a3a");
  roundTree(g, upx, 0.3, 0.42, 0.3, "#5f8f3e");
  pine(g, upx, 0.64, 0.42, 0.66);
  pine(g, upx, 0.06, 0.5, 0.42, "#2a5230");
}

function paintGeyser(g, upx) {
  // a pale sinter mound, a rainbow hot pool and a steam plume
  g.beginPath();
  g.moveTo(-0.92, 0.36); g.bezierCurveTo(-0.6, 0.0, 0.6, 0.0, 0.92, 0.36); g.closePath();
  fillInk(g, upx, "#d8ccb4", 0.9);
  g.beginPath(); g.ellipse(-0.42, 0.24, 0.36, 0.1, 0, 0, TAU);
  g.fillStyle = "#e08a3a"; g.fill();
  g.beginPath(); g.ellipse(-0.42, 0.24, 0.27, 0.07, 0, 0, TAU);
  g.fillStyle = "#e8d65a"; g.fill();
  g.beginPath(); g.ellipse(-0.42, 0.24, 0.17, 0.045, 0, 0, TAU);
  g.fillStyle = "#2fa8c4"; g.fill();
  // plume
  const puffs = [[0.3, 0.06, 0.14], [0.28, -0.18, 0.18], [0.34, -0.46, 0.22], [0.24, -0.76, 0.26], [0.36, -1.06, 0.24], [0.16, -1.2, 0.18]];
  g.beginPath();
  for (const [px, py, r] of puffs) { g.moveTo(px + r, py); g.arc(px, py, r, 0, TAU); }
  g.fillStyle = "#f6f8fa";
  g.fill();
  g.lineWidth = 0.9 / upx;
  g.strokeStyle = "rgba(90,100,110,.55)";
  g.stroke();
  g.fillStyle = "rgba(150,165,180,.35)";
  g.beginPath(); g.arc(0.42, -0.5, 0.12, 0, TAU); g.arc(0.32, -0.8, 0.12, 0, TAU); g.fill();
  pine(g, upx, -0.78, 0.42, 0.46);
  pine(g, upx, 0.78, 0.44, 0.5);
}

function paintCoast(g, upx) {
  water(g, upx, 0.24);
  // dune with sea grass
  g.beginPath();
  g.moveTo(-0.95, 0.32); g.bezierCurveTo(-0.6, 0.02, 0.1, 0.0, 0.55, 0.3); g.closePath();
  fillInk(g, upx, "#e2cc96", 0.9);
  g.strokeStyle = "#7a8a3a";
  g.lineWidth = Math.max(0.9 / upx, 0.04);
  g.beginPath();
  for (const x of [-0.7, -0.62, 0.26, 0.34]) { g.moveTo(x, 0.22); g.lineTo(x - 0.05, 0.06); g.moveTo(x, 0.22); g.lineTo(x + 0.05, 0.08); }
  g.stroke();
  // lighthouse
  poly(g, [-0.36, 0.14, -0.28, -0.82, -0.04, -0.82, 0.04, 0.14]);
  g.fillStyle = "#f4f1ea";
  g.fill();
  g.save();
  g.clip();
  g.fillStyle = "#b8402e";
  g.fillRect(-0.4, -0.58, 0.5, 0.16);
  g.fillRect(-0.4, -0.22, 0.5, 0.16);
  g.restore();
  poly(g, [-0.36, 0.14, -0.28, -0.82, -0.04, -0.82, 0.04, 0.14]);
  ink(g, upx, 1);
  g.beginPath(); g.rect(-0.3, -1.02, 0.28, 0.2);
  fillInk(g, upx, "#f2d27a", 0.9);
  poly(g, [-0.36, -1.02, -0.16, -1.22, 0.04, -1.02]);
  fillInk(g, upx, "#3a3430", 0.9);
  // light beams
  g.fillStyle = "rgba(255,236,160,.45)";
  poly(g, [-0.02, -0.96, 0.7, -1.18, 0.7, -0.82]);
  g.fill();
}

function paintBridge(g, upx) {
  // A Central Otago gorge bridge (Kawarau Gorge style): schist gorge walls, squat stone towers, one steel-cable span.
  water(g, upx, 0.12);
  poly(g, [-0.96, 0.36, -0.96, -0.34, -0.62, -0.38, -0.5, 0.36]);
  fillInk(g, upx, "#8a7a5c", 0.9);
  poly(g, [0.96, 0.36, 0.96, -0.3, 0.62, -0.36, 0.5, 0.36]);
  fillInk(g, upx, "#7d6e52", 0.9);
  const steel = "#4f5a63";
  // towers: schist piers with an arched opening
  for (const tx of [-0.66, 0.66]) {
    g.beginPath(); g.rect(tx - 0.12, -0.82, 0.24, 0.46);
    fillInk(g, upx, "#b9ab8c", 0.9);
    g.beginPath(); g.moveTo(tx - 0.06, -0.36); g.lineTo(tx - 0.06, -0.6); g.quadraticCurveTo(tx, -0.7, tx + 0.06, -0.6); g.lineTo(tx + 0.06, -0.36); g.closePath();
    g.fillStyle = "rgba(30,24,16,.55)"; g.fill();
  }
  // main cable sagging between the towers, anchored back into the rock, and its hangers
  g.strokeStyle = steel;
  g.lineWidth = Math.max(1.1 / upx, 0.045);
  g.beginPath();
  g.moveTo(-0.96, -0.36); g.lineTo(-0.66, -0.8); g.quadraticCurveTo(0, -0.02, 0.66, -0.8); g.lineTo(0.96, -0.36);
  g.stroke();
  g.lineWidth = Math.max(0.6 / upx, 0.022);
  g.beginPath();
  for (let k = -4; k <= 4; k++) {
    const x = k * 0.13, t = (x + 0.66) / 1.32, yc = (1 - t) * (1 - t) * -0.8 + 2 * (1 - t) * t * -0.02 + t * t * -0.8;
    g.moveTo(x, yc); g.lineTo(x, -0.38);
  }
  g.stroke();
  // timber deck with a steel truss edge
  g.beginPath(); g.rect(-0.78, -0.4, 1.56, 0.06);
  fillInk(g, upx, "#8a6a44", 0.9);
  g.beginPath(); g.rect(-0.78, -0.34, 1.56, 0.03);
  fillInk(g, upx, steel, 0.6);
}

function paintDam(g, upx) {
  // canyon walls, the reservoir behind, the curved wall and the river below
  poly(g, [-0.96, 0.36, -0.96, -0.74, -0.56, -0.8, -0.38, 0.36]);
  fillInk(g, upx, "#b8683e", 1);
  poly(g, [0.96, 0.36, 0.96, -0.74, 0.56, -0.8, 0.38, 0.36]);
  fillInk(g, upx, "#a85a34", 1);
  g.beginPath(); g.moveTo(-0.6, -0.62); g.quadraticCurveTo(0, -0.74, 0.6, -0.62); g.lineTo(0.6, -0.5); g.lineTo(-0.6, -0.5); g.closePath();
  g.fillStyle = "#3f8cc0"; g.fill();
  g.beginPath();
  g.moveTo(-0.6, -0.56); g.quadraticCurveTo(0, -0.36, 0.6, -0.56);
  g.lineTo(0.4, 0.3); g.quadraticCurveTo(0, 0.42, -0.4, 0.3); g.closePath();
  g.fillStyle = "#d8d0c0"; g.fill();
  g.save(); g.clip();
  g.fillStyle = "rgba(0,0,0,.12)";
  g.fillRect(0.1, -1, 0.6, 2);
  g.strokeStyle = "rgba(80,70,60,.4)";
  g.lineWidth = 0.8 / upx;
  g.beginPath();
  for (const y of [-0.3, -0.1, 0.1]) { g.moveTo(-0.6, y); g.quadraticCurveTo(0, y + 0.18, 0.6, y); }
  g.stroke();
  g.restore();
  g.beginPath();
  g.moveTo(-0.6, -0.56); g.quadraticCurveTo(0, -0.36, 0.6, -0.56); g.lineTo(0.4, 0.3); g.quadraticCurveTo(0, 0.42, -0.4, 0.3); g.closePath();
  ink(g, upx, 1.1);
  // intake towers
  for (const tx of [-0.48, 0.42]) { g.beginPath(); g.rect(tx, -0.86, 0.08, 0.32); fillInk(g, upx, "#ece4d2", 0.8); }
  g.beginPath(); g.ellipse(0, 0.38, 0.3, 0.07, 0, 0, TAU);
  g.fillStyle = "#5fa8d8"; g.fill();
}

function paintBrickHall(g, upx) {
  const brick = "#a5503a";
  g.beginPath(); g.rect(-0.9, -0.24, 1.8, 0.6);
  fillInk(g, upx, brick, 1);
  g.fillStyle = "#f4efe2";
  for (const x of [-0.78, -0.58, -0.38, 0.28, 0.48, 0.68]) { g.fillRect(x, -0.14, 0.1, 0.14); g.fillRect(x, 0.12, 0.1, 0.14); }
  // tower
  g.beginPath(); g.rect(-0.18, -0.62, 0.36, 0.98);
  fillInk(g, upx, brick, 1);
  g.beginPath(); g.moveTo(-0.08, 0.36); g.lineTo(-0.08, 0.14); g.arc(0, 0.14, 0.08, Math.PI, 0); g.lineTo(0.08, 0.36); g.closePath();
  g.fillStyle = "#3a2418"; g.fill();
  g.fillStyle = "#f4efe2";
  g.fillRect(-0.05, -0.44, 0.1, 0.18);
  // white belfry and spire
  g.beginPath(); g.rect(-0.14, -0.9, 0.28, 0.28);
  fillInk(g, upx, "#f4f1ea", 0.9);
  g.beginPath(); g.arc(0, -0.76, 0.06, 0, TAU); g.fillStyle = "#3a3430"; g.fill();
  g.beginPath(); g.rect(-0.1, -1.06, 0.2, 0.16);
  fillInk(g, upx, "#f4f1ea", 0.9);
  poly(g, [-0.08, -1.06, 0, -1.4, 0.08, -1.06]);
  fillInk(g, upx, "#f4f1ea", 0.9);
  // roof line
  g.fillStyle = "#5a3a2e";
  g.fillRect(-0.92, -0.3, 0.74, 0.07);
  g.fillRect(0.18, -0.3, 0.74, 0.07);
}

// --- NZ motifs (M5): fiord, volcano, river, Great Walk track, chapel, colonial house, ship hull, coal incline,
// castle, neoclassical portico. Plain scenery and buildings only: no carved meeting houses, marae or wāhi tapu.

function paintFiord(g, upx) {
  // a fiord: sheer bush-clad walls dropping into dark water, a spire peak with snow, a waterfall and low mist
  water(g, upx, 0.06);
  poly(g, [0.04, 0.3, 0.26, -0.36, 0.46, -1.32, 0.6, -0.62, 0.96, -0.34, 0.96, 0.28]);
  fillInk(g, upx, "#4f6e5c", 1.1);
  poly(g, [0.46, -1.32, 0.56, -0.98, 0.48, -1.04, 0.4, -0.96]);
  g.fillStyle = "#f4f6fa"; g.fill();
  g.fillStyle = "rgba(0,0,0,.18)";
  poly(g, [0.46, -1.32, 0.96, -0.34, 0.96, 0.28, 0.6, 0.28, 0.6, -0.62]); g.fill();
  poly(g, [-0.96, 0.3, -0.96, -0.86, -0.72, -1.02, -0.5, -0.62, -0.34, 0.06, -0.24, 0.3]);
  fillInk(g, upx, "#3d6449", 1.1);
  poly(g, [-0.72, -1.02, -0.62, -0.84, -0.78, -0.88]);
  g.fillStyle = "#f4f6fa"; g.fill();
  // waterfall down the left wall into a splash
  poly(g, [-0.56, -0.6, -0.48, -0.6, -0.36, 0.2, -0.46, 0.2]);
  g.fillStyle = "#e6f3fa"; g.fill();
  g.beginPath(); g.ellipse(-0.4, 0.22, 0.14, 0.04, 0, 0, TAU); g.fill();
  // mist band
  g.fillStyle = "rgba(238,244,248,.6)";
  g.beginPath(); g.ellipse(0.0, -0.22, 0.9, 0.08, -0.05, 0, TAU); g.fill();
}

function paintVolcano(g, upx) {
  // a cone volcano with a snow cap, a faint steam wisp, and tussock in front
  poly(g, [-0.96, 0.36, -0.28, -0.84, -0.12, -0.92, 0.12, -0.92, 0.28, -0.84, 0.96, 0.36]);
  fillInk(g, upx, "#7d6c62", 1.1);
  g.fillStyle = "rgba(0,0,0,.18)";
  poly(g, [0.12, -0.92, 0.28, -0.84, 0.96, 0.36, 0.2, 0.36]); g.fill();
  poly(g, [-0.28, -0.84, -0.12, -0.92, 0.12, -0.92, 0.28, -0.84, 0.42, -0.6, 0.26, -0.66, 0.14, -0.54, 0.0, -0.66, -0.14, -0.52, -0.26, -0.64, -0.42, -0.58]);
  fillInk(g, upx, "#f4f6fa", 0.8);
  g.beginPath(); g.ellipse(0, -0.91, 0.12, 0.03, 0, 0, TAU);
  g.fillStyle = "#4a3e38"; g.fill();
  g.fillStyle = "rgba(246,248,250,.85)";
  g.beginPath();
  for (const [px, py, r] of [[0.04, -1.04, 0.07], [0.12, -1.16, 0.09], [0.06, -1.3, 0.08]]) { g.moveTo(px + r, py); g.arc(px, py, r, 0, TAU); }
  g.fill();
  g.beginPath();
  g.moveTo(-0.96, 0.4); g.bezierCurveTo(-0.6, 0.12, -0.2, 0.2, 0.1, 0.18); g.bezierCurveTo(0.5, 0.14, 0.8, 0.2, 0.96, 0.4); g.closePath();
  fillInk(g, upx, "#b9a25a", 0.9);
  g.strokeStyle = "#8a7a3a";
  g.lineWidth = Math.max(0.8 / upx, 0.03);
  g.beginPath();
  for (const x of [-0.7, -0.5, -0.1, 0.3, 0.62]) { g.moveTo(x, 0.3); g.lineTo(x - 0.05, 0.16); g.moveTo(x, 0.3); g.lineTo(x + 0.05, 0.17); }
  g.stroke();
}

function bushHill(g, upx, pts, col) {
  poly(g, pts);
  fillInk(g, upx, col, 1);
}

function paintRiver(g, upx) {
  // a bush-clad river gorge (or lake) with a canoe
  water(g, upx, -0.02);
  bushHill(g, upx, [-0.96, 0.32, -0.96, -0.62, -0.7, -0.86, -0.42, -0.6, -0.28, -0.1, -0.14, 0.32], "#3f6a3e");
  bushHill(g, upx, [0.96, 0.32, 0.96, -0.5, 0.7, -0.78, 0.44, -0.66, 0.24, -0.12, 0.12, 0.32], "#4a7744");
  for (const [x, y, r] of [[-0.72, -0.5, 0.14], [-0.5, -0.32, 0.12], [0.62, -0.42, 0.13], [0.4, -0.24, 0.1]]) {
    g.beginPath(); g.arc(x, y, r, 0, TAU); g.fillStyle = "#2f5832"; g.fill();
  }
  // canoe with a paddler
  poly(g, [-0.32, 0.2, 0.32, 0.2, 0.24, 0.27, -0.24, 0.27]);
  fillInk(g, upx, "#c8742e", 0.8);
  g.beginPath(); g.arc(0.02, 0.1, 0.05, 0, TAU); g.fillStyle = "#3a2a1e"; g.fill();
  g.strokeStyle = "#3a2a1e";
  g.lineWidth = Math.max(0.9 / upx, 0.03);
  g.beginPath(); g.moveTo(-0.12, 0.04); g.lineTo(0.16, 0.32); g.stroke();
}

function paintTrack(g, upx) {
  // a Great Walk: snowy range behind bush hills, a gravel track winding up to a back-country hut, an orange marker
  poly(g, [-0.5, -0.2, -0.1, -1.06, 0.2, -0.7, 0.42, -0.94, 0.9, -0.2]);
  fillInk(g, upx, "#8a96a4", 1);
  poly(g, [-0.1, -1.06, 0.02, -0.82, -0.08, -0.86, -0.2, -0.8]);
  g.fillStyle = "#f4f6fa"; g.fill();
  poly(g, [0.42, -0.94, 0.52, -0.76, 0.4, -0.8, 0.34, -0.78]);
  g.fill();
  g.beginPath();
  g.moveTo(-0.96, 0.36); g.lineTo(-0.96, -0.16); g.bezierCurveTo(-0.5, -0.5, 0.2, -0.36, 0.96, -0.2); g.lineTo(0.96, 0.36); g.closePath();
  fillInk(g, upx, "#5d8a4a", 1);
  for (const [x, y, r] of [[-0.78, -0.12, 0.14], [-0.56, -0.2, 0.12], [0.86, -0.02, 0.12]]) roundTree(g, upx, x, y + r * 1.2, r, "#3e6e3a");
  // the track
  g.strokeStyle = "#ead7a0";
  g.lineCap = "round";
  g.lineWidth = Math.max(1.6 / upx, 0.07);
  g.beginPath();
  g.moveTo(-0.6, 0.36); g.bezierCurveTo(-0.1, 0.24, -0.5, 0.02, 0.0, -0.06); g.quadraticCurveTo(0.2, -0.1, 0.3, -0.08);
  g.stroke();
  // hut: pale walls, red roof, a chimney
  g.beginPath(); g.rect(0.28, -0.22, 0.5, 0.3);
  fillInk(g, upx, "#e4dcc6", 1);
  poly(g, [0.2, -0.2, 0.53, -0.5, 0.86, -0.2]);
  fillInk(g, upx, "#b8402e", 1);
  g.beginPath(); g.rect(0.66, -0.5, 0.07, 0.16);
  fillInk(g, upx, "#6a6260", 0.8);
  g.fillStyle = "#3a2c1e";
  g.fillRect(0.47, -0.12, 0.1, 0.2);
  // orange track marker on its post
  g.fillStyle = "#4a3a2a";
  g.fillRect(-0.36, -0.1, 0.035, 0.46);
  poly(g, [-0.42, -0.1, -0.22, -0.1, -0.32, -0.28]);
  fillInk(g, upx, "#f07a1e", 0.8);
}

function paintChapel(g, upx) {
  // a small Gothic church: steep roof, lancet windows, a tower with a spire
  g.beginPath(); g.rect(-0.84, -0.22, 1.06, 0.58);
  fillInk(g, upx, "#ece4d0", 1);
  poly(g, [-0.92, -0.2, -0.31, -0.72, 0.3, -0.2]);
  fillInk(g, upx, "#4c5460", 1);
  g.fillStyle = "#3a3440";
  for (const x of [-0.66, -0.38, -0.1]) {
    g.beginPath(); g.moveTo(x - 0.06, 0.2); g.lineTo(x - 0.06, -0.04); g.lineTo(x, -0.14); g.lineTo(x + 0.06, -0.04); g.lineTo(x + 0.06, 0.2); g.closePath(); g.fill();
  }
  g.beginPath(); g.rect(0.22, -0.66, 0.4, 1.02);
  fillInk(g, upx, "#e2d8c0", 1);
  poly(g, [0.18, -0.66, 0.42, -1.36, 0.66, -0.66]);
  fillInk(g, upx, "#4c5460", 1);
  g.strokeStyle = "#2a2622";
  g.lineWidth = Math.max(1.1 / upx, 0.04);
  g.beginPath(); g.moveTo(0.42, -1.36); g.lineTo(0.42, -1.46); g.moveTo(0.37, -1.41); g.lineTo(0.47, -1.41); g.stroke();
  g.fillStyle = "#3a3440";
  g.beginPath(); g.moveTo(0.34, 0.36); g.lineTo(0.34, 0.08); g.lineTo(0.42, -0.04); g.lineTo(0.5, 0.08); g.lineTo(0.5, 0.36); g.closePath(); g.fill();
  g.beginPath(); g.arc(0.42, -0.4, 0.07, 0, TAU); g.fill();
  roundTree(g, upx, 0.82, 0.36, 0.2, "#4f7a3a");
}

function paintCottage(g, upx) {
  // a Georgian colonial house: weatherboards, a hipped roof, a verandah across the front
  g.beginPath(); g.rect(-0.74, -0.56, 1.48, 0.92);
  fillInk(g, upx, "#f2ede0", 1);
  g.strokeStyle = "rgba(120,110,90,.35)";
  g.lineWidth = 0.7 / upx;
  g.beginPath();
  for (let y = -0.46; y < 0.36; y += 0.1) { g.moveTo(-0.72, y); g.lineTo(0.72, y); }
  g.stroke();
  poly(g, [-0.84, -0.54, -0.5, -0.88, 0.5, -0.88, 0.84, -0.54]);
  fillInk(g, upx, "#5a6470", 1);
  for (const x of [-0.42, 0.42]) { g.beginPath(); g.rect(x - 0.04, -1.04, 0.08, 0.18); fillInk(g, upx, "#a8503a", 0.8); }
  g.fillStyle = "#3e5266";
  for (const x of [-0.56, -0.24, 0.12, 0.44]) g.fillRect(x, -0.46, 0.14, 0.18);
  // verandah roof, posts, door and ground-floor windows
  poly(g, [-0.86, -0.08, 0.86, -0.08, 0.78, 0.02, -0.78, 0.02]);
  fillInk(g, upx, "#6a7480", 0.9);
  g.fillStyle = "#f2ede0";
  for (const x of [-0.74, -0.37, 0.33, 0.7]) g.fillRect(x, 0.02, 0.04, 0.34);
  g.fillStyle = "#3e5266";
  for (const x of [-0.56, 0.42]) g.fillRect(x, 0.08, 0.14, 0.18);
  g.fillStyle = "#4a3420";
  g.fillRect(-0.08, 0.06, 0.16, 0.3);
}

function paintHull(g, upx) {
  // an old sailing ship's hull, dismasted, in its dry dock on timber props
  poly(g, [-0.92, 0.36, -0.84, 0.24, 0.84, 0.24, 0.92, 0.36]);
  fillInk(g, upx, "#9a9690", 0.9);
  g.beginPath();
  g.moveTo(-0.9, -0.42); g.lineTo(0.92, -0.5); g.quadraticCurveTo(0.84, -0.02, 0.48, 0.12); g.lineTo(-0.56, 0.12);
  g.quadraticCurveTo(-0.86, 0.02, -0.9, -0.42); g.closePath();
  fillInk(g, upx, "#6a4a2e", 1.1);
  g.save(); g.clip();
  g.strokeStyle = "rgba(30,18,8,.5)";
  g.lineWidth = 0.8 / upx;
  g.beginPath();
  for (const y of [-0.32, -0.2, -0.08, 0.04]) { g.moveTo(-1, y); g.lineTo(1, y - 0.04); }
  g.stroke();
  g.fillStyle = "rgba(0,0,0,.16)";
  g.fillRect(-1, -0.02, 2, 0.2);
  g.restore();
  // props and keel blocks
  g.fillStyle = "#4a3a2a";
  for (const x of [-0.5, 0.0, 0.5]) g.fillRect(x - 0.05, 0.12, 0.1, 0.12);
  g.strokeStyle = "#5a4430";
  g.lineWidth = Math.max(1.2 / upx, 0.04);
  g.beginPath();
  g.moveTo(-0.7, 0.24); g.lineTo(-0.5, -0.06); g.moveTo(0.72, 0.24); g.lineTo(0.56, -0.08);
  g.stroke();
  // windlass on the bow
  g.beginPath(); g.rect(0.6, -0.64, 0.18, 0.12);
  fillInk(g, upx, "#4a4a4e", 0.8);
}

function paintIncline(g, upx) {
  // a coal incline: a steep plateau edge, rails straight down it, a loaded wagon, a winding house at the top
  poly(g, [-0.96, 0.36, -0.96, 0.14, -0.4, -0.06, 0.3, -0.84, 0.96, -0.96, 0.96, 0.36]);
  fillInk(g, upx, "#6f7a5a", 1.1);
  g.fillStyle = "rgba(0,0,0,.16)";
  poly(g, [0.3, -0.84, 0.96, -0.96, 0.96, 0.36, 0.5, 0.36]); g.fill();
  g.strokeStyle = "#2e2a26";
  g.lineWidth = Math.max(1.1 / upx, 0.035);
  g.beginPath();
  g.moveTo(-0.62, 0.3); g.lineTo(0.36, -0.82); g.moveTo(-0.5, 0.34); g.lineTo(0.46, -0.78);
  g.stroke();
  g.save();
  g.translate(-0.06, -0.24);
  g.rotate(-0.85);
  g.beginPath(); g.rect(-0.16, -0.16, 0.32, 0.18);
  fillInk(g, upx, "#5a4632", 0.9);
  g.fillStyle = "#1c1a18";
  g.beginPath(); g.ellipse(0, -0.16, 0.15, 0.07, 0, Math.PI, 0); g.fill();
  g.restore();
  g.beginPath(); g.rect(0.36, -1.12, 0.32, 0.24);
  fillInk(g, upx, "#b8b0a0", 0.9);
  poly(g, [0.32, -1.1, 0.52, -1.24, 0.72, -1.1]);
  fillInk(g, upx, "#6a4a3a", 0.9);
  g.beginPath(); g.ellipse(-0.7, 0.3, 0.22, 0.1, 0, Math.PI, 0);
  g.fillStyle = "#24211f"; g.fill();
}

function paintCastle(g, upx) {
  // a stone castle-house: a crenellated tower, a battlemented wing, arched windows
  const stone = "#c2baa8";
  const crenels = (x0, x1, y) => {
    g.fillStyle = stone;
    for (let x = x0; x < x1 - 0.02; x += 0.14) { g.beginPath(); g.rect(x, y - 0.1, 0.08, 0.1); fillInk(g, upx, stone, 0.7); }
  };
  g.beginPath(); g.rect(-0.4, -0.46, 1.2, 0.82);
  fillInk(g, upx, stone, 1);
  crenels(-0.4, 0.8, -0.46);
  g.beginPath(); g.rect(-0.8, -0.96, 0.44, 1.32);
  fillInk(g, upx, "#b4ac98", 1);
  crenels(-0.8, -0.36, -0.96);
  g.fillStyle = "#3a3440";
  const arch = (x, y, w, h) => { g.beginPath(); g.moveTo(x - w, y + h); g.lineTo(x - w, y); g.arc(x, y, w, Math.PI, 0); g.lineTo(x + w, y + h); g.closePath(); g.fill(); };
  for (const x of [-0.14, 0.18, 0.5]) { arch(x, -0.22, 0.06, 0.16); arch(x, 0.08, 0.06, 0.16); }
  arch(-0.58, -0.66, 0.06, 0.16); arch(-0.58, -0.3, 0.06, 0.16);
  g.fillStyle = "#4a3420";
  arch(-0.58, 0.14, 0.09, 0.22);
  g.fillStyle = "#4f7a3a";
  g.beginPath(); g.ellipse(0.3, 0.36, 0.56, 0.06, 0, Math.PI, 0); g.fill();
}

function paintPortico(g, upx) {
  // a neoclassical front: wide steps, a row of columns under an entablature, wings either side
  const stone = "#e6e2d8", shade = "#c9c2b2";
  g.beginPath(); g.rect(-0.94, -0.36, 1.88, 0.62);
  fillInk(g, upx, shade, 1);
  g.fillStyle = "#4a5260";
  for (const x of [-0.84, -0.66, 0.54, 0.72]) { g.fillRect(x, -0.24, 0.1, 0.16); g.fillRect(x, 0.02, 0.1, 0.16); }
  g.beginPath(); g.rect(-0.44, -0.62, 0.88, 0.14);
  fillInk(g, upx, stone, 1);
  poly(g, [-0.48, -0.62, 0, -0.9, 0.48, -0.62]);
  fillInk(g, upx, stone, 1);
  g.fillStyle = stone;
  for (let c = 0; c < 6; c++) g.fillRect(-0.4 + c * 0.152, -0.48, 0.07, 0.66);
  g.strokeStyle = "rgba(60,50,40,.55)";
  g.lineWidth = 0.8 / upx;
  g.beginPath();
  for (let c = 0; c < 6; c++) { const x = -0.4 + c * 0.152; g.moveTo(x, -0.48); g.lineTo(x, 0.18); g.moveTo(x + 0.07, -0.48); g.lineTo(x + 0.07, 0.18); }
  g.stroke();
  g.fillStyle = "#d8d2c4";
  g.fillRect(-0.56, 0.18, 1.12, 0.06);
  g.fillRect(-0.66, 0.24, 1.32, 0.06);
  g.fillRect(-0.76, 0.3, 1.52, 0.06);
}

const MOTIF_PAINT = {
  peak: paintPeak, fiord: paintFiord, volcano: paintVolcano, river: paintRiver, forest: paintForest, geyser: paintGeyser,
  coast: paintCoast, bridge: paintBridge, dam: paintDam, track: paintTrack,
  obelisk: (g, upx) => paintLandmark(g, upx, 0),
  memorial: (g, upx) => paintLandmark(g, upx, 1),
  rotunda: (g, upx) => paintLandmark(g, upx, 2),
  hall: (g, upx) => paintUniversity(g, upx, 0),
  redhall: (g, upx) => paintUniversity(g, upx, 1),
  spire: (g, upx) => paintUniversity(g, upx, 2),
  brickhall: paintBrickHall, chapel: paintChapel, cottage: paintCottage, hull: paintHull, incline: paintIncline,
  castle: paintCastle, portico: paintPortico,
};

// --- plaques --------------------------------------------------------------------------------------------------------

const PLAQUE_FONT = '"Palatino Linotype", Palatino, "Book Antiqua", Georgia, serif';

/**
 * A name plate centred under (x, y) in screen css px (call with a screen transform): dark bronze plate, gold rim, the
 * name in small caps-ish serif and an optional second line (sub). `kind` tints the rim (wonder kinds or "fort").
 * Returns the plate's box [x0, y0, x1, y1] (css px) for decluttering.
 */
export function drawPlaque(ctx, text, x, y, { kind = "landmark", sub = "", scale = 1, measureOnly = false } = {}) {
  const fs = 10.5 * scale, fs2 = 9 * scale;
  ctx.font = `600 ${fs.toFixed(1)}px ${PLAQUE_FONT}`;
  const tw = ctx.measureText(text).width;
  let sw = 0;
  if (sub) {
    ctx.font = `${fs2.toFixed(1)}px -apple-system, system-ui, sans-serif`;
    sw = ctx.measureText(sub).width;
  }
  const w = Math.max(tw, sw) + 14 * scale, h = (sub ? 27 : 16) * scale;
  const x0 = x - w / 2, y0 = y;
  if (measureOnly) return [x0, y0, x0 + w, y0 + h];
  const rim = kind === "fort" ? "#c98a6a" : WONDER_KINDS[kind]?.ring || "#c9a45c";
  const r = 4 * scale;
  ctx.beginPath();
  ctx.moveTo(x0 + r, y0); ctx.lineTo(x0 + w - r, y0); ctx.quadraticCurveTo(x0 + w, y0, x0 + w, y0 + r);
  ctx.lineTo(x0 + w, y0 + h - r); ctx.quadraticCurveTo(x0 + w, y0 + h, x0 + w - r, y0 + h);
  ctx.lineTo(x0 + r, y0 + h); ctx.quadraticCurveTo(x0, y0 + h, x0, y0 + h - r);
  ctx.lineTo(x0, y0 + r); ctx.quadraticCurveTo(x0, y0, x0 + r, y0);
  ctx.closePath();
  const grad = ctx.createLinearGradient(0, y0, 0, y0 + h);
  grad.addColorStop(0, "rgba(46,34,20,.95)");
  grad.addColorStop(1, "rgba(22,16,8,.95)");
  ctx.fillStyle = grad;
  ctx.fill();
  ctx.lineWidth = 1.2;
  ctx.strokeStyle = rim;
  ctx.stroke();
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = `600 ${fs.toFixed(1)}px ${PLAQUE_FONT}`;
  ctx.fillStyle = "#f6e7bf";
  ctx.fillText(text, x, y0 + 8.4 * scale);
  if (sub) {
    ctx.font = `${fs2.toFixed(1)}px -apple-system, system-ui, sans-serif`;
    ctx.fillStyle = "#c9b98f";
    ctx.fillText(sub, x, y0 + 19.6 * scale);
  }
  return [x0, y0, x0 + w, y0 + h];
}
