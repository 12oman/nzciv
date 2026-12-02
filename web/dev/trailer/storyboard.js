// The trailer's storyboard: shots, camera moves and the words on screen. Every number shown comes from web/data at
// render time (see `gatherFacts` and each shot); the only fixed words are place names. Optional files that are not
// built (infrastructure, defence, wonders, trade, districts, citizens, lenses) are left out of their shot, which
// falls back to what cities.json, regions.json and nation.json say.
//
// nzciv is a port of usaciv by Andrej Karpathy (MIT). To re-render with another name or URL, edit CONFIG and press
// Render again.
export const SITE_URL = "https://12oman.github.io/nzciv/";
export const CONFIG = {
  title: "nzciv",
  upper: false, // keep the brand in lower case on the title and end cards
  subtitle: "Aotearoa New Zealand as a strategy game — built from real public data",
  url: SITE_URL.replace(/^https?:\/\//, "").replace(/\/$/, ""), // shown big on the end card ("" shows the cta line instead)
  cta: "Open source · link below", // shown on the end card instead while url is empty ("" hides the line)
};

import {
  titleCard, endCard, caption, chip, lensLegend, cityPanel, caravans, routeGlow, pulseRing, vignette, darken,
  win, smooth, easeInOut, lerp, clamp01,
} from "./overlays.js";
import { badgeOf, cityDistricts } from "../../js/ext/cityView/districts.js";
import { LOCALE } from "../../js/format.js";

export const FPS = 30;
export const W = 1920, H = 1080;
const FADE = 0.45; // crossfade between shots, s

// --- number formatting (NZ English, NZD; "≈" marks apportioned values) -------------------------------------------
const money = (v) => {
  if (v >= 1e9) return `NZ$${(v / 1e9).toFixed(1)} billion`;
  return `NZ$${(v / 1e6).toFixed(0)} million`;
};
const moneyShort = (v) => (v >= 1e9 ? `$${(v / 1e9).toFixed(v >= 1e11 ? 0 : 1)}bn` : `$${(v / 1e6).toFixed(0)}m`);
const people = (v) => (v >= 1e6 ? `${(v / 1e6).toFixed(2)} million` : int(v));
const peopleShort = (v) => (v >= 1e6 ? `${(v / 1e6).toFixed(2)}m` : `${Math.round(v / 1e3)}k`);
const int = (v) => Math.round(v).toLocaleString(LOCALE);
/** cities.json gdp_estimated lists the apportioned industries: any → the total is an estimate. */
const isEst = (c) => (Array.isArray(c?.gdp_estimated) ? c.gdp_estimated.length > 0 : !!c?.gdp_estimated);
const approx = (on, s) => (on ? `≈${s}` : s);
function oneIn(share) {
  if (!(share > 0)) return "none";
  if (share >= 0.3) return `${Math.round(share * 10)} in 10`;
  return `1 in ${Math.round(1 / share)}`;
}
const stripParen = (s) => String(s || "").replace(/\s*\(.*?\)\s*/g, " ").replace(/\s+/g, " ").replace(/ ([,;.])/g, "$1").trim();
/** A file's vintage: a string, or {part: string}. */
const vintageOf = (v, part) => (v && typeof v === "object" ? v[part] || "" : v || "");
// Short on-screen names for a few sources (the full titles are in sources.json and the app's Almanac); the year,
// when the title has one, is read from the title.
const SHORT = { etopo: "NOAA ETOPO", lcdb: "LCDB v6.0", census23: "Stats NZ 2023 Census", statsnz_regional_gdp: "Stats NZ regional GDP" };
function srcLabel(s) {
  if (!s) return "";
  if (!SHORT[s.id]) return stripParen(s.title);
  const y = /\b(19|20)\d\d\b/.exec(s.title) || /\b(19|20)\d\d\b/.exec(s.vintage || "");
  return SHORT[s.id] + (y && !SHORT[s.id].includes(y[0]) ? ` ${y[0]}` : "");
}

// --- camera -----------------------------------------------------------------------------------------------------
/** Interpolate two camera keys: position linearly, zoom geometrically (so a zoom feels even). */
function camAt(a, b, k) {
  return { x: lerp(a.x, b.x, k), y: lerp(a.y, b.y, k), rpx: Math.exp(lerp(Math.log(a.rpx), Math.log(b.rpx), k)) };
}
/** A zoom between two keys that keeps the ground under the moving point steady (no swing): the position follows
 *  1/zoom, not time. */
function camZoom(a, b, k) {
  const rpx = Math.exp(lerp(Math.log(a.rpx), Math.log(b.rpx), k));
  const u = Math.abs(1 / b.rpx - 1 / a.rpx) < 1e-9 ? k : (1 / rpx - 1 / a.rpx) / (1 / b.rpx - 1 / a.rpx);
  return { x: lerp(a.x, b.x, u), y: lerp(a.y, b.y, u), rpx };
}
/** A flight between two far-apart keys: it rises (zooms out by up to 1 + h) mid-way, so the ground never streaks. */
function camFly(a, b, k, h = 4) {
  const c = camAt(a, b, k);
  return { ...c, rpx: c.rpx / (1 + h * Math.sin(Math.PI * k)) };
}
/** Quintic smootherstep: an even softer start and stop than smooth(). */
const smoother = (k) => { k = clamp01(k); return k * k * k * (k * (6 * k - 15) + 10); };
/** Slow-in, mostly constant speed, slow-out: for drifts that should never look parked. */
const glide = (k) => 0.35 * clamp01(k) + 0.65 * smooth(k);
/** Gentle start, peak speed early, then a long settle to rest (quartic ease-out of k^1.3). */
const easeOutQ = (k) => 1 - (1 - clamp01(k) ** 1.3) ** 4;

/** Everything the storyboard reads from the data, gathered once (so the words are checkable in one place). */
function gatherFacts(stage) {
  const { data, w } = stage;
  const g = w.grid;
  // elev_max carries the published summit height on the hexes under the named summits (DATA_CONTRACTS world.json)
  const elevTop = w.raw.elev_max || w.raw.elev;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (let i = 0; i < g.size; i++) {
    if (w.raw.owner[i] < 0) continue;
    const x = g.cx(i), y = g.cy(i);
    x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
  }
  /** The highest land hex passing `keep(x, y)`: {x, y, m} (m = metres), or null. */
  const highest = (keep = () => true) => {
    let best = -1;
    for (let i = 0; i < g.size; i++) {
      if (w.raw.owner[i] < 0 || !keep(g.cx(i), g.cy(i))) continue;
      if (best < 0 || elevTop[i] > elevTop[best]) best = i;
    }
    return best < 0 ? null : { x: g.cx(best), y: g.cy(best), m: elevTop[best] };
  };
  const land = { x0, y0, x1, y1, cx: (x0 + x1) / 2, cy: (y0 + y1) / 2 };
  // whole-map zoom: the land fills the 1280×720 css frame with a little margin (NZ is tall: the height decides)
  const css = { w: W / stage.dpr, h: H / stage.dpr };
  const homeRpx = Math.min((css.w * 0.94) / (x1 - x0 + 2 * g.R), (css.h * 0.9) / (y1 - y0 + 2 * g.R)) * g.R;
  const src = new Map(data.sources.map((s) => [s.id, s]));
  const byPop = [...data.cities].sort((a, b) => b.population - a.population);
  // by name, else the n-th largest urban area (so a renamed FUA never breaks the render)
  const city = (name, n = 0) => data.cities.find((c) => c.name === name) || byPop[n];
  const capital = data.cities.find((c) => c.capital) || city("Wellington", 2);
  const wonders = data.wonders?.wonders || [];
  const wonder = (name) => wonders.find((x) => x.name === name || x.short === name) || null;
  // The highest hex on the map (Aoraki / Mount Cook), and the highest north of the capital: the volcanic plateau
  // (Ruapehu), not Taranaki Maunga. Fallbacks keep the shots on land when a file is missing.
  const peak = highest() || { x: land.cx, y: land.cy, m: null };
  const plateau = highest((x, y) => y < capital.y - 60) || { x: capital.x, y: capital.y - 230, m: null };
  const fiord = wonder("Fiordland National Park") || { x: land.x0 + 60, y: land.y1 - 200 };
  return { land, homeRpx, src, city, capital, byPop, css, peak, plateau, fiord, wonders };
}

/** Squared distance in km² (for "nearest"). */
const d2 = (a, b) => (a.x - b.x) ** 2 + (a.y - b.y) ** 2;
const nearest = (list, p) => (list || []).filter((o) => o && o.x != null).sort((a, b) => d2(a, p) - d2(b, p))[0] || null;

/**
 * A camera route through a list of stops: each stop is {a, b, tIn, tOut} (the camera arrives at view `a` at tIn,
 * drifts to `b` by tOut); between stops it flies, rising mid-way by up to 1 + (the arriving stop's h, else h).
 * Returns cam(t).
 */
function tour(stops, h = 3) {
  return (t) => {
    for (let i = 0; i < stops.length; i++) {
      const s = stops[i], next = stops[i + 1];
      if (t < s.tIn && i === 0) return s.a;
      if (t <= s.tOut || !next) return s.tOut > s.tIn ? camAt(s.a, s.b, glide((t - s.tIn) / (s.tOut - s.tIn))) : s.b;
      if (t < next.tIn) return camFly(s.b, next.a, smoother((t - s.tOut) / (next.tIn - s.tOut)), next.h ?? h);
    }
    return stops[stops.length - 1].b;
  };
}

/**
 * Build the shot list. Each shot: {id, t0, t1, render(sec) → [{view, alpha}] (map layers to blend, in order),
 * overlay(ctx, sec, frame)} where sec is the shot's local time and frame = {toScreen(x, y) → output px}.
 *
 * The NZ storyboard, north to south and back: home (the whole map, title card) → Auckland → the Central Plateau
 * volcanoes → Wellington → the Southern Alps and Aoraki / Mount Cook → Fiordland → Christchurch → a lens over the
 * whole map → Wellington's City View → the freight routes pulling out → the end card (title and URL).
 *
 * Shot ids are fixed because score.js hangs the music on them (title, terrain, cities, lenses, improvements, city,
 * trade, end); here they name musical sections rather than what is on screen:
 *   title = home · terrain = Auckland · cities = plateau + Wellington (the big hit) · lenses = Southern Alps,
 *   Fiordland, Christchurch (the horn; cues = each new place) · improvements = the lens (bells; cues = each lens)
 *   · city = City View (quiet) · trade = freight routes · end = end card.
 */
export function buildStoryboard(stage, cfg = CONFIG) {
  const { data } = stage;
  const F = gatherFacts(stage);
  const { land, homeRpx, src } = F;
  const shots = [];
  const shot = (s) => { shots.push(s); return s; };
  const WIDE = { banners: false, resources: false, labels: false }; // whole-map look: no banners or region names
  const etopo = src.get("etopo"), lcdb = src.get("lcdb"), census = src.get("census23");
  const gdpSrc = src.get("statsnz_regional_gdp");
  const censusLabel = data.nation?.vintage || (census ? srcLabel(census) : "Stats NZ 2023 Census");
  const metres = (m) => `${int(m)} m`;

  // Transitions (`trans` on the incoming shot): "dip" = through dark (only out of the title), "punch" = a quick
  // zoom-through cut between places far apart, "cut" = the camera carries on from the previous shot's last frame
  // (one continuous move across the shot boundary). Times are absolute seconds.
  const T_AKL = 3.0, T_PLAT = 6.0, T_SOUTH = 11.4, T_LENS = 19.2, T_CITY = 23.8, T_TRADE = 28.4, T_END = 30.6, T_OUT = 33.6;

  // 1. Home: the title over the whole map, slow push-in. The map is already half lit on frame 0. ------------------
  shot({
    id: "title", t0: 0, t1: T_AKL + 0.2,
    render: (t) => [{ view: { ...camAt({ x: land.cx, y: land.cy, rpx: homeRpx * 0.98 }, { x: land.cx + 6, y: land.cy - 10, rpx: homeRpx * 1.1 }, t / 3.2), ...WIDE } }],
    overlay(ctx, t) {
      darken(ctx, W, H, 0.42);
      vignette(ctx, W, H, 0.85);
      titleCard(ctx, W, H, cfg, win(t, -0.5, T_AKL + 0.15, 0.9, 0.4), clamp01((t + 0.4) / 1.6));
    },
  });

  // 2. Auckland: down from Northland into Tāmaki Makaurau, which ends on the right third. ----------------------------
  const akl = F.city("Auckland", 0);
  const AKL_T = T_PLAT - T_AKL;
  const aklEnd = { x: akl.x - 19, y: akl.y + 1.5, rpx: 40 };
  const aklCam = (t) => { const c = camAt({ x: akl.x - 60, y: akl.y - 110, rpx: 15 }, aklEnd, smooth(t / AKL_T)); return { ...c, x: c.x - 7 * (t - AKL_T) }; };
  shot({
    id: "terrain", t0: T_AKL, trans: "dip", t1: T_PLAT,
    render: (t) => [{ view: aklCam(t) }],
    overlay(ctx, t, frame) {
      const a = win(t, 0.9, AKL_T + 0.1, 0.5, 0.3);
      const [sx, sy] = frame.toScreen(akl.x, akl.y);
      pulseRing(ctx, sx, sy, frame.cam.scale * stage.R * 1.5 * 2.2, a, t);
      caption(ctx, W, H, {
        kicker: "Cities",
        title: akl.name,
        sub: [`${people(akl.population)} people`, akl.gdp != null ? `${approx(isEst(akl), money(akl.gdp))} GDP` : ""].filter(Boolean).join(" · "),
        source: `Population: ${censusLabel} · GDP: ${gdpSrc ? srcLabel(gdpSrc) : "Stats NZ regional GDP"}, YE March ${akl.gdp_year ?? ""} (apportioned)`,
      }, a, clamp01((t - 0.9) / 0.6));
    },
  });

  // 3. The Central Plateau volcanoes (a slow push past Ruapehu from Taupō's side), then south down the island to
  // Wellington. -----------------------------------------------------------------------------------------------------
  const pl = F.plateau, wlg = F.capital;
  const PLAT_T = T_SOUTH - T_PLAT;
  const wlgView = (dx, dy, rpx) => ({ x: wlg.x - 34 + dx, y: wlg.y - 4 + dy, rpx }); // the city on the right of centre
  const platCam = tour([
    { a: { x: pl.x + 34, y: pl.y - 40, rpx: 16 }, b: { x: pl.x + 6, y: pl.y - 6, rpx: 21 }, tIn: 0, tOut: 2.6 },
    { a: wlgView(0, -10, 22), b: wlgView(-4, 0, 26), tIn: 3.6, tOut: PLAT_T + 0.3, h: 1.6 },
  ]);
  shot({
    id: "cities", t0: T_PLAT, trans: "punch", t1: T_SOUTH,
    render: (t) => [{ view: platCam(t) }],
    overlay(ctx, t, frame) {
      caption(ctx, W, H, {
        kicker: "Terrain",
        title: "The Central Plateau",
        sub: pl.m != null ? `Ruapehu, Ngāuruhoe and Tongariro · ${metres(pl.m)} at the top` : "Ruapehu, Ngāuruhoe and Tongariro",
        source: [etopo, lcdb].filter(Boolean).map(srcLabel).join(" · ") || "Elevation and land cover",
      }, win(t, 0.45, 2.85, 0.45, 0.3), clamp01((t - 0.45) / 0.6));
      const a = win(t, 3.5, PLAT_T + 0.1, 0.45, 0.3);
      const [sx, sy] = frame.toScreen(wlg.x, wlg.y);
      pulseRing(ctx, sx, sy, frame.cam.scale * stage.R * 1.5 * 2.2, a, t);
      caption(ctx, W, H, {
        kicker: "The capital",
        title: wlg.name,
        sub: `Te Whanganui-a-Tara · ${people(wlg.population)} people`,
        source: `Population: ${censusLabel}`,
      }, a, clamp01((t - 3.5) / 0.6));
    },
  });

  // 4. South: over Cook Strait to the Southern Alps and Aoraki / Mount Cook, down to Fiordland, then across to
  // Christchurch, where the roads, rail, ports and airports come in. ---------------------------------------------------
  const pk = F.peak, fd = F.fiord;
  const chc = F.city("Christchurch", 1);
  const SOUTH_T = T_LENS - T_SOUTH;
  const infra = data.infrastructure, won = data.wonders;
  const chcPort = nearest(infra?.ports, chc), chcAir = nearest(infra?.airports, chc);
  const chcLayers = infra ? { roads: true, rail: true, hubs: true } : {};
  const ST = { alps: [1.1, 2.6], fiord: [3.4, 4.9], chc: [5.8, SOUTH_T + 0.4] };
  const chcView = (dx, dy, rpx) => ({ x: chc.x - 30 + dx, y: chc.y + 2 + dy, rpx });
  const southCam = tour([
    { a: wlgView(-4, 0, 26), b: wlgView(-4, 0, 26), tIn: 0, tOut: 0 },
    { a: { x: pk.x + 30, y: pk.y - 22, rpx: 19 }, b: { x: pk.x + 6, y: pk.y - 2, rpx: 22 }, tIn: ST.alps[0], tOut: ST.alps[1] },
    // Fiordland left of centre and above the caption, its coast and Lake Te Anau in frame (not Queenstown)
    { a: { x: fd.x + 16, y: fd.y + 4, rpx: 18 }, b: { x: fd.x + 4, y: fd.y + 16, rpx: 20 }, tIn: ST.fiord[0], tOut: ST.fiord[1] },
    { a: chcView(16, -10, 26), b: chcView(0, 0, 32), tIn: ST.chc[0], tOut: ST.chc[1] },
  ], 2.5);
  // Fiordland's park (area from the DOC layer, "≈" when estimated) and the Great Walks starting inside its reach
  const park = F.wonders.find((x) => x.name === "Fiordland National Park") || null;
  const walks = F.wonders.filter((x) => x.kind === "recreation" && d2(x, fd) < 140 ** 2).map((x) => x.name.replace(/ Track$/, ""));
  const fiordSub = [
    park?.metrics?.area_km2 != null ? `${approx(!!park.metrics.area_estimated, int(Math.round(park.metrics.area_km2 / 10) * 10))} km² of national park` : "National park",
    walks.length ? `${walks.slice(0, 3).join(", ")} tracks` : "",
  ].filter(Boolean).join(" · ");
  const vin = (part) => stripParen(vintageOf(infra?.vintage, part));
  shot({
    id: "lenses", t0: T_SOUTH, trans: "cut", t1: T_LENS,
    // musical cues (shot-local seconds, read by score.js): arriving at the Alps, Fiordland, Christchurch
    cues: [0.1, ST.fiord[0] - 0.2, ST.chc[0] - 0.2],
    render(t) {
      const cam = southCam(t);
      const out = [{ view: { ...cam } }];
      const on = smooth((t - ST.chc[0] - 0.2) / 0.6);
      if (on > 0 && infra) out.push({ view: { ...cam, layers: chcLayers }, alpha: on });
      return out;
    },
    overlay(ctx, t) {
      caption(ctx, W, H, {
        kicker: "Southern Alps",
        title: "Aoraki / Mount Cook",
        sub: pk.m != null ? `${metres(pk.m)}, the highest hex on the map` : "The highest hex on the map",
        source: etopo ? srcLabel(etopo) : "Elevation",
      }, win(t, ST.alps[0] - 0.2, ST.alps[1] + 0.15, 0.4, 0.3), clamp01((t - ST.alps[0] + 0.2) / 0.6));
      caption(ctx, W, H, {
        kicker: "Wonders",
        title: "Fiordland",
        sub: fiordSub,
        source: won ? stripParen(vintageOf(won.vintage, "parks")) : "Department of Conservation",
      }, win(t, ST.fiord[0] - 0.2, ST.fiord[1] + 0.15, 0.4, 0.3), clamp01((t - ST.fiord[0] + 0.2) / 0.6));
      caption(ctx, W, H, {
        kicker: infra ? "Tile improvements" : "Cities",
        title: chc.name,
        sub: infra && (chcPort || chcAir)
          ? ["State highways and rail", chcPort ? `${chcPort.name} port` : "", chcAir ? chcAir.name.replace(/ International Airport$/, " Airport") : ""].filter(Boolean).join(" · ")
          : `${people(chc.population)} people`,
        source: infra ? [vin("roads"), vin("rail")].filter(Boolean).join(" · ") : `Population: ${censusLabel}`,
      }, win(t, ST.chc[0] - 0.1, SOUTH_T + 0.1, 0.4, 0.3), clamp01((t - ST.chc[0] + 0.1) / 0.6));
    },
  });

  // 5. A lens: pull out of Christchurch to the whole map as the first lens washes in, then two more while the camera
  // drifts north to south. Without lenses the shot shows the regions instead. ----------------------------------------
  const lensList = data.lenses?.lenses || [];
  const PREFER = ["income", "indigenous_forest", "degree", "density"];
  const LENSES = [...PREFER.map((id) => stage.lensById.get(id)).filter(Boolean), ...lensList]
    .filter((l, i, arr) => arr.indexOf(l) === i).slice(0, 3);
  const nLens = lensList.length;
  const regions = (w) => (w.raw.regions || []).filter((r) => r.ranked !== false);
  const nRegions = regions(stage.w).length;
  const lensFmt = stage.formatLensTick;
  const legendOf = (l) => ({ name: l.name, unit: l.unit, icon: l.icon, ramp: l.ramp, lo: lensFmt(l, 0, 0), hi: lensFmt(l, 1, 4) });
  const LENS_T = T_CITY - T_LENS, ZO = 1.1, LD = (LENS_T - ZO) / Math.max(1, LENSES.length), LK = 0.4;
  const lensA = { x: land.cx + 8, y: land.cy - 30, rpx: homeRpx * 1.04 };
  const lensB = { x: land.cx - 8, y: land.cy + 30, rpx: homeRpx * 1.12 };
  const chcEnd = southCam(SOUTH_T);
  const lensCam = (t) => (t >= ZO ? camAt(lensA, lensB, clamp01((t - ZO) / (LENS_T - ZO))) : camZoom(chcEnd, lensA, smooth(t / ZO)));
  // which lens is up at shot time t, and how far the change to the next one has got (0..1)
  const lensAt = (t) => {
    const u = Math.max(0, t - ZO);
    const i = Math.min(LENSES.length - 1, Math.floor(u / LD));
    const k = i < LENSES.length - 1 ? smooth((u - (i + 1) * LD + LK) / LK) : 0;
    return { i, k };
  };
  const lastLens = LENSES.length ? LENSES[LENSES.length - 1].id : null;
  // bells (score.js): the first lens settling, each change, and one last ring before the dive (kept before
  // t1 - 0.6, where score.js changes chord)
  const lensCues = LENSES.length
    ? [ZO - 0.1, ...LENSES.slice(1).map((_, i) => ZO + (i + 1) * LD - LK / 2), LENS_T - 0.9].slice(0, 4)
    : [0.4, 1.2, 2.0, 2.8];
  shot({
    id: "improvements", t0: T_LENS, trans: "cut", t1: T_CITY,
    cues: lensCues,
    render(t) {
      const cam = lensCam(t);
      const lay = smooth(1 - t / (ZO * 0.7)); // Christchurch's layers fade as the camera pulls out
      const base = [{ view: { ...cam } }];
      if (lay > 0 && infra) base.push({ view: { ...cam, layers: chcLayers }, alpha: lay });
      if (!LENSES.length) {
        // regions: the plain map with the region names coming up as the camera settles
        return [...base, { view: { ...cam, banners: false, labels: false }, alpha: 1 - smooth((t - 0.2) / ZO) }];
      }
      if (t < ZO) return [...base, { view: { ...cam, lens: LENSES[0].id, ...WIDE }, alpha: smooth((t - 0.1) / (ZO - 0.2)) }];
      const { i, k } = lensAt(t);
      const out = [{ view: { ...cam, lens: LENSES[i].id, ...WIDE } }];
      if (k > 0) out.push({ view: { ...cam, lens: LENSES[i + 1].id, ...WIDE }, alpha: k });
      return out;
    },
    overlay(ctx, t) {
      vignette(ctx, W, H, 0.5 * smooth(t / ZO));
      const whole = win(t, 0.6, LENS_T - 0.05, 0.4, 0.3);
      if (!LENSES.length) {
        const bnd = src.get("statsnz_boundaries");
        caption(ctx, W, H, {
          kicker: "Regions",
          title: `${nRegions} regions`,
          sub: "From Northland to Southland, with the Chatham Islands in an inset",
          source: bnd ? srcLabel(bnd) : "Stats NZ regional council boundaries",
        }, whole, clamp01((t - 0.6) / 0.6));
        return;
      }
      const { i, k } = lensAt(t);
      lensLegend(ctx, W, H, legendOf(LENSES[i]), whole, k > 0 ? legendOf(LENSES[i + 1]) : null, k);
      const cur = LENSES[k > 0.5 ? i + 1 : i];
      const s = src.get(cur.source);
      caption(ctx, W, H, {
        kicker: "Lenses",
        title: `${nLens} lenses`,
        sub: "Colour the map by income, rent, degrees, native forest…",
        source: `${cur.name}: ${s ? srcLabel(s) : cur.source}`,
      }, whole, clamp01((t - 0.6) / 0.6));
    },
  });

  // 6. A city screen: dive from the whole map into Wellington and open its City View. ------------------------------
  const cv = stage.cityView(wlg.id);
  const bb = cv.model.bbox;
  const citz = data.citizens;
  const cit = citz?.cities?.[wlg.id] || null;
  const natW = citz?.national?.workforce || null;
  const groups = citz?.groups?.workforce || [];
  const figs = (fig) => groups.flatMap((g) => Array(fig?.[g.key] || 0).fill(g.key));
  const spec = (cit?.specialists || []).find((s) => s.row === "workforce" && s.ratio > 1) || null;
  const specLabel = spec ? groups.find((g) => g.key === spec.key)?.label : null;
  const badge = badgeOf(data.districts, wlg.id);
  const dists = cityDistricts(data.districts, data.defence, wlg.id).slice(0, 2);
  // The district's own location quotient: the same number its map plaque shows (≥ when suppressed cells make it a
  // lower bound), and the leading industry inside it by name.
  const lqLine = (d) => {
    if (d.lq == null) return d.subName || "";
    const lead = d.subName ? ` · led by ${d.subName.charAt(0).toLowerCase()}${d.subName.slice(1)}` : "";
    return `${d.lower_bound ? "≥" : ""}${d.lq.toFixed(1)}× the NZ share of jobs${lead}`;
  };
  const rows = cit && natW ? [
    { label: wlg.name, figs: figs(cit.workforce?.figures), hi: spec?.key, ratio: spec ? `${oneIn(spec.share)} workers` : "" },
    { label: "New Zealand", figs: figs(natW.figures), hi: spec?.key, ratio: spec ? `${oneIn(spec.national)} workers` : "" },
  ] : [];
  const stats = [[peopleShort(wlg.population), "people"]];
  if (wlg.gdp != null) stats.push([approx(isEst(wlg), moneyShort(wlg.gdp)), `GDP ${wlg.gdp_year ?? ""}`.trim()]);
  if (wlg.median_income != null) stats.push([`$${int(wlg.median_income)}`, "household income"]);
  else if (wlg.median_rent != null) stats.push([`$${int(wlg.median_rent)}`, "median weekly rent"]);
  const panel = {
    name: wlg.name,
    full: wlg.full || wlg.name,
    badge: badge && badge.district ? { label: badge.label, color: badge.color, icon: badge.icon } : null,
    stats,
    highlight: spec && specLabel ? `Glowing: ${specLabel.toLowerCase()}` : "",
    rows,
    districts: dists.map((d) => ({ icon: d.icon, name: d.name, line: lqLine(d) })),
    source: ["Stats NZ 2023 Census", "Stats NZ regional GDP (≈ apportioned)", citz?.vintage, data.districts?.vintage].filter(Boolean).join(" · "),
  };
  const CITY_T = T_TRADE - T_CITY, FLY = 1.7, CITY_IN = 0.6;
  // frame: the urban area in the left part of the frame (the panel covers the right 45%)
  const mapW = (W - 820 - 56) / stage.dpr; // css px of open map on the left
  const fitRpx = Math.min((mapW * 0.8) / (bb.x1 - bb.x0), (F.css.h * 0.7) / (bb.y1 - bb.y0)) * stage.R;
  const cityCam = (rpx) => {
    const s = rpx / stage.R;
    const cx = (bb.x0 + bb.x1) / 2, cy = (bb.y0 + bb.y1) / 2;
    return { x: cx + (F.css.w / 2 - mapW / 2) / s, y: cy + 10 / s, rpx };
  };
  const wlgA = cityCam(fitRpx * 0.95), wlgB = cityCam(fitRpx * 1.07);
  const lensEnd = lensCam(LENS_T);
  shot({
    id: "city", t0: T_CITY, trans: "cut", t1: T_TRADE,
    cues: [FLY - CITY_IN, 1.3], // the city screen opening, the panel coming up
    render(t) {
      // after the dive the camera keeps pushing in, gathering speed into the cut
      const cam = t < FLY ? camZoom(lensEnd, wlgA, smoother(t / FLY)) : camAt(wlgA, wlgB, ((u) => 0.5 * u + 0.5 * u * u)(clamp01((t - FLY) / (CITY_T - FLY))));
      const on = smooth((t - (FLY - CITY_IN)) / CITY_IN);
      const cityAnimMs = Math.max(0, t - (FLY - CITY_IN)) * 1000;
      if (on >= 1) return [{ view: { ...cam, city: wlg.id, cityAnimMs } }];
      // the lens fades out over the first part of the dive; region names stay off (at mid-height they fill the frame)
      const out = [{ view: { ...cam, labels: false } }];
      const lensOn = lastLens ? 1 - smooth((t - 0.1) / 0.7) : 0;
      if (lensOn > 0) out.push({ view: { ...cam, lens: lastLens, ...WIDE }, alpha: lensOn });
      if (on > 0) out.push({ view: { ...cam, city: wlg.id, cityAnimMs }, alpha: on });
      return out;
    },
    overlay(ctx, t) {
      cityPanel(ctx, W, H, panel, win(t, 1.3, CITY_T + 0.3, 0.3, 0.4), clamp01((t - 1.3) / 0.7), t - 0.8);
    },
  });

  // 7. Trade routes: start on the #1 flow between regions, pull out to all of them. Without trade.json (built only
  // when the freight study seed exists) the shot pulls out over the regional economy instead. ------------------------
  const trade = data.trade;
  const TRADE_T = T_END - T_TRADE;
  const top = trade?.routes?.[0] || null;
  const topRt = top ? stage.model.routes.find((r) => r.route === top) : null;
  const zone = new Map((trade?.zones || []).map((z) => [z.id, z]));
  const za = top ? zone.get(top.a) : null, zb = top ? zone.get(top.b) : null;
  const topMid = topRt ? { x: (topRt.pts[0] + topRt.pts[topRt.pts.length - 2]) / 2, y: (topRt.pts[1] + topRt.pts[topRt.pts.length - 1]) / 2 } : { x: wlg.x, y: wlg.y };
  const trA = { x: topMid.x - 10, y: topMid.y + 6, rpx: 14 };
  const endB = { x: land.cx + 3, y: land.cy + 2, rpx: homeRpx * 0.98 };
  const routes = trade ? stage.model.routes : [];
  // regional economy, for the fallback caption: the published regional series (sum of regions) and the top region
  const regRows = Array.isArray(data.regions) ? data.regions.filter((r) => r.ranked !== false && r.gdp != null) : [];
  const regGdp = regRows.reduce((a, r) => a + r.gdp, 0);
  const topReg = [...regRows].sort((a, b) => b.gdp - a.gdp)[0];
  // one pull-out from the #1 route to the whole map, decelerating all the way through the end card (no stop at the cut)
  const tradeCam = (t) => {
    const k = easeOutQ(t / (T_OUT - T_TRADE)), z = camZoom(trA, endB, k), l = camAt(trA, endB, k);
    return { x: (z.x + l.x) / 2, y: (z.y + l.y) / 2, rpx: z.rpx }; // half anchored on the route, half straight to the centre
  };
  const tk = (k) => (k >= 1e3 ? `${(k / 1e3).toFixed(1)} million tonnes` : `${int(k * 1e3)} tonnes`);
  shot({
    id: "trade", t0: T_TRADE, trans: "punch", t1: T_END,
    render(t) {
      const cam = tradeCam(t);
      if (!trade) return [{ view: { ...cam, resources: false } }, { view: { ...cam, ...WIDE }, alpha: smooth((t - 0.6) / 0.45) }];
      return [
        { view: { ...cam, resources: false } },
        { view: { ...cam, resources: false, layers: { trade: true } }, alpha: smooth((t - 0.1) / 0.4) },
        { view: { ...cam, ...WIDE, layers: { trade: true } }, alpha: smooth((t - 0.6) / 0.45) },
      ];
    },
    overlay(ctx, t, frame) {
      const a = win(t, 0.4, TRADE_T - 0.05, 0.4, 0.3), p = clamp01((t - 0.4) / 0.6);
      if (!trade || !top) {
        caption(ctx, W, H, {
          kicker: "Economy",
          title: regGdp > 0 ? `${money(regGdp)} a year` : "Regional economies",
          sub: topReg ? `${topReg.name} ${Math.round((topReg.gdp / regGdp) * 100)}% · ${regRows.length} regions, GDP by industry` : "GDP by region and industry",
          source: `${gdpSrc ? srcLabel(gdpSrc) : "Stats NZ regional GDP"}, YE March ${data.nation?.gdp_year ?? ""}`,
        }, a, p);
        return;
      }
      caravans(ctx, routes, frame.toScreen, t, smooth((t - 0.4) / 0.5), 1.3);
      routeGlow(ctx, topRt, frame.toScreen, t, win(t, 0.25, TRADE_T, 0.4, 0.4), 7);
      caption(ctx, W, H, {
        kicker: "Freight",
        title: `${trade.routes.length} largest freight flows between regions`,
        sub: `#1: ${za?.short || za?.name || top.a} ↔ ${zb?.short || zb?.name || top.b}${top.dist_km != null ? ` (${int(top.dist_km)} km)` : ""}, ${top.approx ? "≈" : ""}${tk(top.tonnes_k)} a year`,
        source: `Both directions summed · ${stripParen(trade.vintage) || "National Freight Demand Study"}`,
      }, a, p);
    },
  });

  // 8. End card: the camera keeps settling on the whole map as the freight arcs fade and the title comes up. ------
  shot({
    id: "end", t0: T_END, trans: "cut", t1: T_OUT,
    render(t) {
      const cam = tradeCam(TRADE_T + t);
      const out = [{ view: { ...cam, ...WIDE } }];
      // the routes stay faintly lit under the card
      if (trade) out.push({ view: { ...cam, ...WIDE, layers: { trade: true } }, alpha: 1 - 0.6 * smooth(t / 0.9) });
      return out;
    },
    overlay(ctx, t, frame) {
      caravans(ctx, routes, frame.toScreen, t + TRADE_T, 1 - 0.7 * smooth(t / 0.7), 1.3);
      darken(ctx, W, H, 0.55 * smooth(t / 0.5));
      vignette(ctx, W, H, 0.9 * smooth(t / 0.5));
      endCard(ctx, W, H, cfg, { facts: `${data.sources.length} public data sources · every number traceable`, fallback: cfg.cta },
        smooth((t - 0.1) / 0.5), clamp01((t - 0.15) / 0.6));
    },
  });

  const duration = T_OUT;
  return { shots, duration, fps: FPS, frames: Math.round(duration * FPS), fade: FADE, cfg, facts: F, panel };
}


/** Shots visible at absolute time T, each with its transition progress `alpha` (0..1 over the incoming shot's fade).
 * A shot stays on screen until the next one is fully in (whatever its own t1 says), and everything under a fully
 * opaque shot is dropped. Transitions (`trans` on the incoming shot): undefined = crossfade (FADE s); "dip" = through
 * dark (DIP s); "punch" = zoom-through cut (PUNCH s; main.js draws it); "cut" = none (the camera carries on). */
const DIP = 0.6, PUNCH = 0.4;
export const fadeOf = (sb, s) => s.fade ?? ({ dip: DIP, punch: PUNCH, cut: 0 }[s.trans] ?? sb.fade);
export function activeShots(sb, T) {
  const out = [];
  sb.shots.forEach((s, i) => {
    const next = sb.shots[i + 1];
    const end = next ? Math.max(s.t1, next.t0 + fadeOf(sb, next)) : s.t1;
    if (T < s.t0 || T >= end) return;
    const f = fadeOf(sb, s);
    const alpha = i === 0 || f <= 0 ? 1 : clamp01((T - s.t0) / f);
    out.push({ shot: s, alpha: s.trans ? alpha : smooth(alpha), sec: T - s.t0 });
  });
  let k = out.length - 1;
  while (k > 0 && out[k].alpha < 1) k--;
  return out.slice(k);
}
