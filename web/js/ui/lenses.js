// Lens dock: a quick row (Terrain + the 3 most recent lenses), a grouped lens picker, and a rich legend with a
// histogram of hex values whose ramp can be hovered or dragged to highlight a band of values on the map.
import { compact, esc } from "../format.js";
import { lensScale, NO_DATA_CSS } from "../world.js";
import { rampColor, parseHex } from "../color.js";
import { icon, glyph } from "./icon.js";

export { glyph };

// Whole numbers read as integers, but a real fractional value under 10 keeps 1–2 significant digits so a sparse
// cell (0.34 people/km²) never shows as "0".
const intish = (v) =>
  Number.isInteger(v) || Math.abs(v) >= 10 ? compact(v) : Math.abs(v) < 1 ? String(+v.toPrecision(1)) : v.toFixed(1);

// Short unit suffixes read from lens.unit (docs/DATA_CONTRACTS.md: `unit` is a plain phrase, printed once on the
// legend): weekly money is "/wk", any "per km²" unit is " /km²", an NZDep unit is a decile. A long unit that is
// none of these is left to the legend's unit line, so a tooltip reads "Earthquakes: 3", not the whole phrase.
const unitOf = (lens) => String(lens?.unit || "");
const isWeekly = (lens) => /\b(per week|weekly)\b/i.test(unitOf(lens));
const isDecile = (lens) => /\bdecile\b/i.test(unitOf(lens));
const perKm2 = (lens) => /(\/|per) ?km²/.test(unitOf(lens));
const isApprox = (lens) => unitOf(lens).trim().startsWith("≈");
const shortUnit = (lens) => {
  const u = unitOf(lens).trim();
  if (perKm2(lens)) return " /km²";
  return u && u.length <= 12 ? " " + u : "";
};

export function formatLensValue(lens, v) {
  if (v == null || !Number.isFinite(v)) return "no data";
  const ap = isApprox(lens) ? "≈" : "";
  switch (lens.format) {
    case "category": return lens.categories?.[Math.round(v)]?.name ?? "no data";
    // NZD: weekly money (rent) carries "/wk"; annual money is the default and its "per year" is on the unit line.
    case "nzd": return ap + "$" + compact(v) + (isWeekly(lens) ? "/wk" : "");
    case "pct": return ap + (v * 100).toFixed(v < 0.1 ? 1 : 0) + "%";
    case "int":
      if (isDecile(lens)) return "decile " + Math.round(v);
      return ap + intish(v) + shortUnit(lens);
    case "years": return v.toFixed(1) + " yrs";
    case "float": return ap + (v < 10 ? v.toFixed(1) : compact(v)) + shortUnit(lens);
  }
  if (lens.unit?.includes("$") || /\bNZD\b/.test(lens.unit || "")) return "$" + compact(v);
  return (v < 10 ? v.toFixed(1) : compact(v)) + (perKm2(lens) ? " /km²" : "");
}

// A legend tick: the number alone (a long unit such as "adherents per 100 residents" is printed once on the legend's
// unit line instead, so five ticks never overprint), "0" rather than "≤ 0.0" when the scale starts at zero, and
// ≤ / ≥ on the ends because the ramp clamps values beyond its domain (not on a decile scale, whose ends are 1 and 10).
export function formatLensTick(lens, t, k = -1) {
  const raw = lensValueAt(lens, t);
  // A count never reads "4.5", but a log scale's floor (density 0.2 /km²) keeps its decimals rather than reading "0".
  const keepFrac = lens.scale === "log" && Math.abs(raw) < 1;
  const v = (lens.format === "int" || isDecile(lens)) && Number.isFinite(raw) && !keepFrac ? Math.round(raw) : raw;
  let s;
  if (isDecile(lens)) s = String(v);
  else if (lens.format === "pct" && Math.abs(lens.domain[1] - lens.domain[0]) < 0.1) {
    // A narrow share domain (under 10 points, e.g. distress 12–19%) keeps one decimal so ticks look evenly spaced.
    s = (isApprox(lens) && k < 0 ? "≈" : "") + (v * 100).toFixed(1) + "%";
  }
  else {
    // Ticks drop the ≈ (the unit line carries it) and the long unit; "/km²" and "/wk" go on the last tick only, so
    // five ticks fit side by side.
    const last = k === 4 || k < 0;
    const short = { ...lens, unit: !last ? null : perKm2(lens) ? "/km²" : isWeekly(lens) ? "per week" : null };
    s = formatLensValue(short, v);
  }
  const zero = Number.isFinite(v) && Math.abs(v) < 1e-9;
  if (zero) s = s.replace(/^(\$?)0\.0+(?!\d)/, (_, d) => d + "0");
  if (isDecile(lens)) return s;
  if (k === 0 && !zero) s = "≤ " + s;
  else if (k === 4) s = "≥ " + s;
  return s;
}

// Where a lens value comes from (lens.unit_level, docs/DATA_CONTRACTS.md): the file's lens unit ("by SA3"), TAs,
// regional councils or the hex itself. Returns {label, title} or null.
const LEVEL_NAMES = {
  SA3: "statistical area 3 (SA3)", SA2: "statistical area 2 (SA2)", TA: "territorial authority (district or city)",
};
export function lensLevel(lens, lensFile) {
  const lv = lens?.unit_level;
  if (!lv) return null;
  if (lv === "unit") {
    const u = lensFile?.unit || "area";
    return { label: `by ${u}`, title: `Values come from Stats NZ's published figures for each ${LEVEL_NAMES[u] || u}. ${lensFile?.unit_rule || ""}`.trim() };
  }
  if (lv === "TA") return { label: "by TA", title: "One figure per territorial authority (district or city), spread over its hexes as the description says." };
  if (lv === "RC") return { label: "by region", title: "One figure per region: every hex in a region shows the region's value." };
  if (lv === "hex") return { label: "per hex", title: "Computed for each hex from its own area." };
  return { label: `by ${lv}`, title: "" };
}

// Value at position t (0..1) along the lens ramp: the inverse of world.js lensScale().
export function lensValueAt(lens, t) {
  const [d0, d1] = lens.domain;
  if (lens.scale === "log") return Math.exp(Math.log(d0) + t * (Math.log(d1) - Math.log(d0)));
  if (lens.scale === "sqrt") {
    const s0 = Math.sqrt(Math.max(d0, 0)), s1 = Math.sqrt(Math.max(d1, 0));
    return (s0 + t * (s1 - s0)) ** 2;
  }
  return d0 + t * (d1 - d0);
}

// Māori data caveat (lens.maori_caveat or a tas.json field's maori_caveat; DATA_CONTRACTS Global rules), in full.
export function maoriCaveatHtml(l, cls = "lg-maori") {
  const cav = l?.maori_caveat;
  if (!cav) return "";
  return `<div class="${cls}" role="note" aria-label="Māori data caveat"><b>Māori data · data sovereignty</b>
        <span>${esc(cav.replace(/^Māori data:\s*/, "").replace(/^./, (c) => c.toUpperCase()))}</span></div>`;
}
// The note without the Māori data caveat it contains (removed by exact text: the caveat is shown on its own).
export function noteWithoutCaveat(l) {
  const note = l?.note || "";
  return (l?.maori_caveat ? note.split(l.maori_caveat).join(" ") : note).replace(/\s+/g, " ").trim();
}

// Land hexes with no value under a lens (cached on the lens object).
function nullLandCount(l, owner) {
  if (l._nulls != null) return l._nulls;
  let n = 0;
  for (let i = 0; i < l.values.length; i++) if (owner[i] >= 0 && l.values[i] == null) n++;
  Object.defineProperty(l, "_nulls", { value: n, enumerable: false });
  return n;
}

const TERRAIN = { id: null, icon: "terrain", emoji: "🗺️", name: "Terrain" };
const RECENT_KEY = "nzciv.recentLenses";
const DEFAULT_RECENT = ["density", "income", "degree"]; // lenses.json ids (docs/DATA_CONTRACTS.md, the NZ lens set)
const BINS = 40;
const HOVER_HALF = 0.08; // half-width of the hover band, in ramp units
const QUANT = 80; // band edges snap to 1/80 of the ramp so tiny mouse moves don't re-render the map

const loadRecent = () => {
  try {
    const v = JSON.parse(localStorage.getItem(RECENT_KEY) || "null");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : null;
  } catch {
    return null;
  }
};
const saveRecent = (ids) => {
  try { localStorage.setItem(RECENT_KEY, JSON.stringify(ids)); } catch { /* private mode: fine */ }
};

/**
 * opts: {lenses (lenses.json), sources (sources.json list), w (prepared world), onPick(lens|null), onBand(band|null)}
 */
export function initLensDock(opts) {
  const { lenses: lensFile, w } = opts;
  const lenses = lensFile?.lenses || [];
  const sources = opts.sources || [];
  const byId = new Map(lenses.map((l) => [l.id, l]));
  const quick = document.getElementById("lens-quick");
  const moreBtn = document.getElementById("btn-lenses");
  const picker = document.getElementById("lens-picker");
  const legend = document.getElementById("legend");
  let active = null;
  let band = null;
  let recent = (loadRecent() || DEFAULT_RECENT).filter((id) => byId.has(id));
  for (const l of lenses) if (recent.length < 3 && !recent.includes(l.id)) recent.push(l.id);
  recent = recent.slice(0, 3);
  let restoreFocus = null;
  const histCache = new Map();

  // ---- quick row + picker -------------------------------------------------------------------------------------
  // CSS gradient stops: a smooth ramp, or hard-edged blocks for a categorical lens.
  const rampStops = (l) => (l.format === "category"
    ? l.ramp.map((c, k, a) => `${esc(c)} ${(k / a.length) * 100}% ${((k + 1) / a.length) * 100}%`).join(",")
    : l.ramp.map(esc).join(","));
  const isActive = (l) => (l.id ?? null) === (active?.id ?? null);
  const quickBtn = (l) =>
    `<button class="lens-btn ${isActive(l) ? "active" : ""}" data-id="${esc(l.id ?? "")}" aria-pressed="${isActive(l)}"
      title="${esc(l.name)}${l.id ? " lens" : " (no lens)"}">${glyph(l, 15)}<span>${esc(l.name)}</span></button>`;

  function renderQuick() {
    const row = [TERRAIN, ...recent.map((id) => byId.get(id)).filter(Boolean)];
    quick.innerHTML = row.map(quickBtn).join("");
    const inRow = !active || recent.includes(active.id);
    moreBtn.classList.toggle("active", !inRow);
    moreBtn.innerHTML = `${icon("layers", "▤", { size: 15 })}<span>${inRow ? "Lenses" : esc(active.name)}</span><span class="caret" aria-hidden="true">▾</span>`;
    moreBtn.title = inRow ? "All lenses (L cycles)" : `${active.name}: all lenses (L cycles)`;
    moreBtn.hidden = !lenses.length;
    fitQuick();
  }
  // Icons only for the inactive quick lenses when the row would overflow the dock (e.g. next to a long advisor lens
  // name on the Lenses button), so no label is clipped mid-word.
  function fitQuick() {
    quick.classList.remove("compact");
    if (quick.scrollWidth > quick.clientWidth + 1) quick.classList.add("compact");
  }
  window.addEventListener("resize", () => fitQuick());

  function renderPicker() {
    const groups = [...(lensFile?.groups || [])];
    const known = new Set(groups.map((g) => g.id));
    if (lenses.some((l) => !known.has(l.group))) groups.push({ id: "__other", name: "Other" });
    const tile = (l) => `<button class="lp-tile ${isActive(l) ? "active" : ""}" data-id="${esc(l.id ?? "")}" aria-pressed="${isActive(l)}"
        title="${esc(l.description || l.name)}">
        <span class="lp-ic">${glyph(l, 20)}</span><span class="lp-nm">${esc(l.name)}</span>
        ${l.ramp ? `<i class="lp-ramp" style="background:linear-gradient(90deg, ${rampStops(l)})"></i>` : `<i class="lp-ramp terrain"></i>`}
      </button>`;
    const sec = (g, items) => !items.length ? "" : `<section class="lp-group"><h4>${icon(g.icon || `g-${g.id}`, "", { size: 14 })}${esc(g.name)}</h4>
        <div class="lp-tiles">${items.map(tile).join("")}</div></section>`;
    picker.innerHTML = `<div class="lp-head"><span>Choose a lens</span><button class="icon-btn lp-close" aria-label="Close lens picker">${icon("close", "✕", { size: 12 })}</button></div>
      <div class="lp-body">
      ${sec({ id: "base", name: "Base map", icon: "terrain" }, [TERRAIN])}
      ${groups.map((g) => sec(g, lenses.filter((l) => (g.id === "__other" ? !known.has(l.group) : l.group === g.id)))).join("")}
      </div>`;
  }

  function pick(id, fromPicker) {
    const lens = id ? byId.get(id) || null : null;
    if (lens && fromPicker && !recent.includes(lens.id)) {
      recent = [lens.id, ...recent].slice(0, 3);
      saveRecent(recent);
    }
    opts.onPick(lens);
  }

  quick.onclick = (e) => {
    const b = e.target.closest("button[data-id]");
    if (b) pick(b.dataset.id, false);
  };
  picker.onclick = (e) => {
    if (e.target.closest(".lp-close")) return closePicker();
    const b = e.target.closest("button[data-id]");
    if (!b) return;
    pick(b.dataset.id, true);
    closePicker();
  };
  moreBtn.onclick = () => (picker.hidden ? openPicker() : closePicker());
  document.addEventListener("pointerdown", (e) => {
    if (!picker.hidden && !picker.contains(e.target) && !moreBtn.contains(e.target)) closePicker(false);
  });
  picker.addEventListener("keydown", (e) => {
    const tiles = [...picker.querySelectorAll(".lp-tile")];
    const i = tiles.indexOf(document.activeElement);
    if (i < 0) return;
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (step) {
      e.preventDefault();
      tiles[(i + step + tiles.length) % tiles.length].focus();
    }
  });

  function openPicker() {
    renderPicker();
    restoreFocus = document.activeElement;
    picker.hidden = false;
    legend.classList.add("behind");
    moreBtn.setAttribute("aria-expanded", "true");
    (picker.querySelector(".lp-tile.active") || picker.querySelector(".lp-tile"))?.focus();
  }
  function closePicker(restore = true) {
    if (picker.hidden) return;
    picker.hidden = true;
    legend.classList.remove("behind");
    moreBtn.setAttribute("aria-expanded", "false");
    if (restore && restoreFocus && document.contains(restoreFocus)) restoreFocus.focus();
    else if (restore) moreBtn.focus();
  }

  // ---- legend ---------------------------------------------------------------------------------------------------
  function histogram(lens) {
    if (histCache.has(lens.id)) return histCache.get(lens.id);
    const counts = new Array(BINS).fill(0);
    const t = lensScale(lens);
    const owner = w.raw.owner;
    let n = 0;
    for (let i = 0; i < lens.values.length; i++) {
      const v = lens.values[i];
      if (v == null || owner[i] < 0) continue;
      const tv = t(v);
      if (!Number.isFinite(tv)) continue;
      counts[Math.max(0, Math.min(BINS - 1, Math.floor(tv * BINS)))]++;
      n++;
    }
    const h = { counts, n, max: Math.max(1, ...counts) };
    histCache.set(lens.id, h);
    return h;
  }

  function sourceLine(lens) {
    const src = sources.find((s) => s.id === lens.source);
    // A long title gives way to the publisher, cut before its first qualifier ("GeoNet, Aotearoa …" → "GeoNet").
    const pub = src?.publisher ? src.publisher.split(/\s*[,;(]\s*/)[0] : "";
    const name = src ? (src.title.length > 44 && pub ? pub : src.title) : lens.source;
    // The lens's own vintage, a short source vintage (they are often long export notes), or the file's ("2023 Census"),
    // which belongs to the census lenses only.
    const sv = src?.vintage && src.vintage.length <= 32 ? src.vintage : "";
    const vintage = lens.vintage || sv || (lens.unit_level === "unit" || !lens.unit_level ? lensFile?.vintage || "" : "");
    if (vintage && name && String(name).includes(vintage)) return esc(name);
    return [name, vintage].filter(Boolean).map(esc).join(" · ");
  }

  // Categorical lenses (format "category"): values are indices into lens.categories, whose colours are the ramp
  // stops (domain [0, n-1], linear), so world.js colours them exactly. The legend is a row of swatches; clicking
  // one shows only that category (the same band mechanism as the histogram).
  const isCategorical = (l) => l?.format === "category" && Array.isArray(l.categories) && l.categories.length > 0;
  const catBand = (l, k) => {
    const n = l.categories.length;
    if (n < 2) return [-Infinity, Infinity];
    const h = 0.5 / (n - 1);
    return [k === 0 ? -Infinity : k / (n - 1) - h, k === n - 1 ? Infinity : k / (n - 1) + h];
  };
  const catCounts = (l) => {
    const key = `cat:${l.id}`;
    if (histCache.has(key)) return histCache.get(key);
    const counts = new Array(l.categories.length).fill(0);
    const owner = w.raw.owner;
    for (let i = 0; i < l.values.length; i++) {
      const v = l.values[i];
      if (v == null || owner[i] < 0) continue;
      const k = Math.round(v);
      if (k >= 0 && k < counts.length) counts[k]++;
    }
    histCache.set(key, counts);
    return counts;
  };
  // Every lens's caveat (lens.note). A Māori data lens (maori_data, DECISIONS D5.6) shows its caveat
  // (lens.maori_caveat, DATA_CONTRACTS Global rules) in full, set apart in its own labelled box above the rest of the
  // note, so it is never lost in the small print and stays visible on phones and beside a docked dashboard. The note
  // contains the same text, which is removed from it here (exact text, never parsed).
  function noteHtml(l) {
    if (!l.note) return "";
    if (!l.maori_data) return `<div class="lg-note">${esc(l.note)}</div>`;
    return maoriCaveatHtml(l) + (noteWithoutCaveat(l) ? `<div class="lg-note">${esc(noteWithoutCaveat(l))}</div>` : "");
  }
  // A "no data" swatch (hatched grey, as world.js / render/map.js draw it) whenever the lens has null land hexes.
  function noDataSwatch(l, cls) {
    const n = l.nulls === "outside" ? 0 : nullLandCount(l, w.raw.owner);
    if (!n) return "";
    return `<span class="${cls}" title="${n} land hexes have no value (suppressed, not published or not estimated): drawn hatched grey"><i class="lg-nodata-sw" style="background-color:${NO_DATA_CSS}"></i><span>no data</span></span>`;
  }
  // A "faded" swatch when the lens fades almost empty land (lenses.json sparse_rule; world.js applyLens).
  function sparseSwatch(l, cls) {
    if (!l.sparse || !l.sparseRule) return "";
    return `<span class="${cls}" title="${esc(l.sparseRule)}"><i class="lg-nodata-sw" style="background:linear-gradient(90deg,${esc(l.ramp.at(-1))} 0 50%,#5b5e52 50%)"></i><span>faded: &lt; 1 person/km²</span></span>`;
  }
  // "by SA3" / "by TA" / "by region" / "per hex" beside the lens name (lens.unit_level).
  function levelHtml(l) {
    const lv = lensLevel(l, lensFile);
    return lv ? `<span class="lg-level" title="${esc(lv.title)}">${esc(lv.label)}</span>` : "";
  }

  function renderCategoricalLegend(l) {
    const counts = catCounts(l);
    const sw = l.categories.map((c, k) => `<button type="button" class="lg-cat" data-k="${k}" aria-pressed="false"
        title="${esc(c.description || c.name)} (${counts[k]} hexes)"><i style="background:${esc(c.color || l.ramp[k] || "#888")}"></i><span>${esc(c.name)}</span></button>`).join("")
      + noDataSwatch(l, "lg-nodata lg-nodata-cat") + sparseSwatch(l, "lg-nodata lg-nodata-cat");
    legend.hidden = false;
    legend.innerHTML = `
      <div class="lg-head"><span class="lg-ic">${glyph(l, 18)}</span><span class="title">${esc(l.name)}</span>${levelHtml(l)}
        <button class="icon-btn lg-more" aria-expanded="${legendExpanded}" aria-label="Show the full legend" title="Details">${legendExpanded ? "−" : "+"}</button>
        <button class="icon-btn lg-close" aria-label="Turn the lens off (back to terrain)" title="Back to terrain">${icon("close", "✕", { size: 11 })}</button></div>
      <div class="desc">${esc(l.description || l.unit || "")}</div>
      ${noteHtml(l)}
      <div class="lg-cats" role="group" aria-label="${esc(l.name)} categories: click one to show only it">${sw}</div>
      <div class="lg-meta"><span class="src">${sourceLine(l)}</span></div>
      <div class="lg-hint" aria-live="polite">Click a category to show only it</div>`;
    legend.querySelector(".lg-close").onclick = () => opts.onPick(null);
    legend.classList.toggle("expanded", legendExpanded);
    legend.querySelector(".lg-more").onclick = () => {
      legendExpanded = !legendExpanded;
      renderLegend();
    };
    legend.querySelector(".lg-cats").onclick = (e) => {
      const b = e.target.closest(".lg-cat");
      if (!b) return;
      const nb = catBand(l, +b.dataset.k);
      setBand(same(nb, band) ? null : nb);
    };
  }

  function showCategoricalBand() {
    const l = active;
    const hint = legend.querySelector(".lg-hint");
    let picked = -1;
    legend.querySelectorAll(".lg-cat").forEach((b) => {
      const on = !!band && same(catBand(l, +b.dataset.k), band);
      if (on) picked = +b.dataset.k;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", String(on));
    });
    legend.querySelector(".lg-cats")?.classList.toggle("filtered", !!band);
    if (hint) {
      hint.textContent = picked >= 0 ? `Showing only ${l.categories[picked].name}` : "Click a category to show only it";
      hint.classList.toggle("on", picked >= 0);
    }
  }

  let legendExpanded = false;
  function renderLegend() {
    if (!active) {
      legend.hidden = true;
      legend.innerHTML = "";
      return;
    }
    const l = active;
    if (isCategorical(l)) return renderCategoricalLegend(l);
    const ticks = [0, 0.25, 0.5, 0.75, 1]
      .map((t, k) => `<span style="left:${t * 100}%;transform:translateX(-${t * 100}%)">${esc(formatLensTick(l, t, k))}</span>`)
      .join("");
    const hib = l.higher_is === "good" ? `<span class="hib good">▲ Higher is better</span>`
      : l.higher_is === "bad" ? `<span class="hib bad">▲ Higher is worse</span>` : "";
    legend.hidden = false;
    legend.innerHTML = `
      <div class="lg-head"><span class="lg-ic">${glyph(l, 18)}</span><span class="title">${esc(l.name)}</span>${levelHtml(l)}
        <button class="icon-btn lg-more" aria-expanded="${legendExpanded}" aria-label="Show the full legend" title="Details">${legendExpanded ? "−" : "+"}</button>
        <button class="icon-btn lg-close" aria-label="Turn the lens off (back to terrain)" title="Back to terrain">${icon("close", "✕", { size: 11 })}</button></div>
      <div class="desc">${esc(l.description || l.unit || "")}</div>
      ${noteHtml(l)}
      <div class="lg-scale" role="slider" tabindex="0" aria-label="Highlight a range of ${esc(l.name)} values. Hover or drag; arrow keys move the highlight, Escape clears it."
        aria-valuemin="0" aria-valuemax="100" aria-valuenow="50">
        <canvas class="lg-hist" aria-hidden="true"></canvas>
        <div class="ramp" style="background:linear-gradient(90deg, ${l.ramp.map(esc).join(",")})"><div class="band-mark" hidden></div></div>
      </div>
      <div class="ticks">${ticks}</div>
      ${l.unit ? `<div class="lg-unit">${esc(l.unit)}</div>` : ""}
      <div class="lg-meta">${hib}${noDataSwatch(l, "lg-nodata")}${sparseSwatch(l, "lg-nodata")}<span class="src">${l.unit ? esc(l.unit) + " · " : ""}${sourceLine(l)}</span></div>
      <div class="lg-hint" aria-live="polite">Hover or drag the scale to show only that range</div>`;
    legend.querySelector(".lg-close").onclick = () => opts.onPick(null);
    legend.classList.toggle("expanded", legendExpanded);
    legend.querySelector(".lg-more").onclick = () => {
      // Beside a docked dashboard the legend is a compact strip; this expands it (and remembers it for the session).
      legendExpanded = !legendExpanded;
      renderLegend();
    };
    wireScale(legend.querySelector(".lg-scale"));
    drawHist();
  }

  function drawHist() {
    const cv = legend.querySelector(".lg-hist");
    if (!cv || !active) return;
    const dpr = window.devicePixelRatio || 1;
    const cssW = cv.clientWidth || 256, cssH = cv.clientHeight || 38;
    if (cv.width !== Math.round(cssW * dpr)) cv.width = Math.round(cssW * dpr);
    if (cv.height !== Math.round(cssH * dpr)) cv.height = Math.round(cssH * dpr);
    const ctx = cv.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (!active.ramp) return;
    ctx.clearRect(0, 0, cssW, cssH);
    const h = histogram(active);
    const stops = active.ramp.map(parseHex);
    const bw = cssW / BINS;
    for (let b = 0; b < BINS; b++) {
      const c = h.counts[b];
      if (!c) continue;
      const tc = (b + 0.5) / BINS;
      const hh = Math.max(1.5, Math.sqrt(c / h.max) * (cssH - 2));
      const inBand = !band || (tc >= band[0] && tc <= band[1]);
      const [r, g, bl] = rampColor(stops, tc);
      ctx.fillStyle = `rgba(${r | 0},${g | 0},${bl | 0},${inBand ? 1 : 0.22})`;
      ctx.fillRect(b * bw + 0.5, cssH - hh, Math.max(1, bw - 1), hh);
      // A dark bar (the ramp's low end) still needs to read on the dark panel: a light outline.
      if (0.2126 * r + 0.7152 * g + 0.0722 * bl < 90) {
        ctx.strokeStyle = `rgba(226,220,200,${inBand ? 0.55 : 0.18})`;
        ctx.lineWidth = 1;
        ctx.strokeRect(b * bw + 1, cssH - hh + 0.5, Math.max(1, bw - 1) - 1, hh - 0.5);
      }
    }
    ctx.fillStyle = "rgba(201,164,92,.45)";
    ctx.fillRect(0, cssH - 1, cssW, 1);
  }

  function showBand() {
    if (isCategorical(active)) return showCategoricalBand();
    const mark = legend.querySelector(".band-mark");
    const hint = legend.querySelector(".lg-hint");
    const scale = legend.querySelector(".lg-scale");
    if (!mark || !active) return;
    if (!band) {
      mark.hidden = true;
      hint.textContent = "Hover or drag the scale to show only that range";
      hint.classList.remove("on");
    } else {
      const a = Math.max(0, band[0]), b = Math.min(1, band[1]);
      mark.hidden = false;
      mark.style.left = a * 100 + "%";
      mark.style.width = Math.max(0.5, (b - a) * 100) + "%";
      const lo = band[0] <= 0 ? "≤ " + formatLensValue(active, lensValueAt(active, b)) : null;
      const hi = band[1] >= 1 ? "≥ " + formatLensValue(active, lensValueAt(active, a)) : null;
      const txt = band[0] <= 0 && band[1] >= 1 ? "all values"
        : lo || hi || `${formatLensValue(active, lensValueAt(active, a))} – ${formatLensValue(active, lensValueAt(active, b))}`;
      hint.textContent = `Showing only ${txt}`;
      hint.classList.add("on");
      scale.setAttribute("aria-valuenow", String(Math.round(((a + b) / 2) * 100)));
    }
    drawHist();
  }

  // Normalise a raw [t0, t1] into a quantised band that reaches past the ends of the ramp when it touches them
  // (so "the top" includes values above the domain).
  function normBand(t0, t1) {
    let a = Math.min(t0, t1), b = Math.max(t0, t1);
    a = Math.round(a * QUANT) / QUANT;
    b = Math.round(b * QUANT) / QUANT;
    if (b - a < 1 / QUANT) b = a + 1 / QUANT;
    return [a <= 0 ? -Infinity : a, b >= 1 ? Infinity : b];
  }
  const same = (p, q) => (p === q) || (p && q && p[0] === q[0] && p[1] === q[1]);
  function setBand(b) {
    if (same(b, band)) return;
    band = b;
    showBand();
    opts.onBand(b);
  }

  function wireScale(el) {
    let dragFrom = null;
    let center = 0.5;
    const tAt = (e) => {
      const r = el.getBoundingClientRect();
      return Math.max(0, Math.min(1, (e.clientX - r.left) / Math.max(1, r.width)));
    };
    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      el.setPointerCapture(e.pointerId);
      dragFrom = tAt(e);
      setBand(normBand(dragFrom - HOVER_HALF / 2, dragFrom + HOVER_HALF / 2));
    });
    el.addEventListener("pointermove", (e) => {
      const t = tAt(e);
      center = t;
      if (dragFrom != null) {
        if (Math.abs(t - dragFrom) > 0.01) setBand(normBand(dragFrom, t));
      } else if (e.pointerType === "mouse") {
        // Near either end the band runs off the ramp, so "the top" includes values above the domain.
        let a = t - HOVER_HALF, b = t + HOVER_HALF;
        if (b > 0.96) b = 1;
        if (a < 0.04) a = 0;
        setBand(normBand(a, b));
      }
    });
    const end = (e) => {
      if (dragFrom == null) return;
      const wasTap = Math.abs(tAt(e) - dragFrom) <= 0.01;
      dragFrom = null;
      // Touch: a tap with no drag clears the highlight; a drag keeps it until the next tap.
      if (e.pointerType !== "mouse" && wasTap) setBand(null);
    };
    el.addEventListener("pointerup", end);
    el.addEventListener("pointercancel", () => (dragFrom = null));
    el.addEventListener("pointerleave", (e) => {
      if (e.pointerType === "mouse" && dragFrom == null) setBand(null);
    });
    el.addEventListener("keydown", (e) => {
      const step = { ArrowRight: 0.05, ArrowUp: 0.05, ArrowLeft: -0.05, ArrowDown: -0.05 }[e.key];
      if (step) {
        e.preventDefault();
        center = Math.max(0, Math.min(1, center + step));
        setBand(normBand(center - HOVER_HALF, center + HOVER_HALF));
      } else if (e.key === "Escape" && band) {
        e.stopPropagation();
        setBand(null);
      }
    });
    el.addEventListener("blur", () => band && dragFrom == null && setBand(null));
  }

  window.addEventListener("resize", () => drawHist());

  return {
    // Called by main whenever the lens changes (band is reset by main at the same time).
    render(lens, b = null) {
      active = lens;
      band = b;
      renderQuick();
      if (!picker.hidden) renderPicker();
      renderLegend();
      showBand();
    },
    remember(id) {
      if (!byId.has(id) || recent.includes(id)) return;
      recent = [id, ...recent].slice(0, 3);
      saveRecent(recent);
      renderQuick();
    },
    openPicker,
    closePicker,
    clearBand() { setBand(null); },
    get pickerOpen() { return !picker.hidden; },
    get band() { return band; },
  };
}
