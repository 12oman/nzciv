// Shared building blocks for the city and region panels (both render into #city-panel).
import { approx, compact, dollars, esc, int, money, pct, yieldValue } from "../format.js";
import { icon, glyph } from "./icon.js";

// Industry → a "district" glyph: SVG icons i-<key> from icons.js; these emoji are only the fallback.
export const DISTRICT_ICON = {
  agriculture: "🌾", mining: "⛏️", construction: "🏗️", manufacturing: "🏭", wholesale: "📦", retail: "🛍️",
  transportation: "🚢", utilities: "⚡", information: "📡", finance: "🏦", real_estate: "🏘️", professional: "🔬",
  management: "🏢", admin: "🗂️", education: "🎓", health: "🏥", arts: "🎭", accommodation: "🍽️", other: "🔧",
  public_admin: "🏛️",
};

const panelEl = () => document.getElementById("city-panel");

// Yield tiles; `ranks` (optional) adds "#3 of 16" under each. `est` marks Gold (GDP) as an estimate (≈): every
// city's GDP is apportioned (cities.json gdp_estimated), and so are Tasman's and Nelson's (regions.json).
export function yieldGrid(nation, yields, ranks = null, rankOf = 0, { est = false, rankTitle = "" } = {}) {
  return nation.yields
    .map((y) => {
      const v = yields?.[y.key];
      const r = ranks?.[y.key];
      const label = y.key === "gold" ? "GDP" : y.label;
      const val = approx(est && y.unit === "nzd", yieldValue(y, v));
      return `<div class="yield-tile" title="${esc(y.label)}${y.key === "gold" ? " (GDP)" : ""}: ${esc(y.description || "")}">
        <div class="ico" style="color:${esc(y.color)}">${glyph(y, 20)}</div>
        <div class="val" style="color:${esc(y.color)}">${val}</div>
        <div class="lbl">${esc(label)}</div>
        ${r ? `<div class="rank" title="${esc(rankTitle || `Rank among ${rankOf} (1 = largest)`)}">#${r} of ${rankOf}</div>` : ""}</div>`;
    })
    .join("");
}

/** True when an apportioned GDP (city, or Tasman / Nelson) should be shown with ≈. */
export const gdpEstimated = (o) => Array.isArray(o?.gdp_estimated) && o.gdp_estimated.length > 0;

// One "value ▲ NZ value" row. higherIsGood: true / false / null (neutral). `tip` (optional) is the row's tooltip.
export function statRow(ic, fallback, label, v, nv, fmt, higherIsGood, tip = "") {
  let cmp = "";
  if (v != null && nv != null && nv !== 0) {
    const ratio = v / nv;
    const cls = Math.abs(ratio - 1) < 0.03 || higherIsGood == null ? "" : (higherIsGood ? ratio >= 1 : ratio <= 1) ? "good" : "bad";
    // Within 3% of the NZ value reads as level: no arrow, no colour (the colour uses the same band).
    const arrow = Math.abs(ratio - 1) < 0.03 ? "≈" : ratio > 1 ? "▲" : "▼";
    cmp = `<span class="cmp ${cls}">${arrow} NZ ${fmt(nv)}</span>`;
  }
  return `<div class="stat-row"${tip ? ` title="${esc(tip)}"` : ""}><span class="sl">${icon(ic, fallback, { size: 14 })}${esc(label)}</span><span><b>${fmt(v)}</b>${cmp}</span></div>`;
}

// Medians are Stats NZ's published values only (DECISIONS D5.9): for a city, its principal urban area's
// (median_basis "urban core …"); null means "not published for this area", never zero. Rent is weekly. Rows with
// no value here and none nationally (home value and rent ÷ income: no open NZ source in v1) are left out.
export function amenities(o, n) {
  const basis = o.median_basis ? `Stats NZ 2023 Census, published median for ${o.median_basis}` : "Stats NZ 2023 Census";
  const noMedian = "Not published at this level: no Stats NZ median covers most of this area (medians are never averaged or recomputed)";
  // Below the 60% rule a city shows its main urban area's own median, labelled as that urban area's (median_core).
  const core = o.median_income == null && o.median_rent == null ? o.median_core || null : null;
  const lbl = (t) => (core ? `${t} (${core.area} urban area)` : t);
  const rows = [
    statRow("unemployment", "😐", "Unemployment", o.unemployment, n.unemployment, (x) => pct(x), false,
      "Unemployed ÷ labour force, 2023 Census (usual residents aged 15+)"),
    statRow("l-income", "💵", lbl("Median household income"), core ? core.median_income : o.median_income, n.median_income, dollars, true,
      core ? core.note : o.median_income == null ? noMedian : basis),
    statRow("l-homeownership", "🔑", lbl("Median weekly rent"), core ? core.median_rent : o.median_rent, n.median_rent, dollars, false,
      core ? `${core.note} Rent per week.` : o.median_rent == null ? noMedian : `${basis}; rent per week`),
  ];
  if (o.home_value != null || n.home_value != null) rows.push(statRow("l-home", "🏠", "Median home value", o.home_value, n.home_value, dollars, null));
  if (o.rent_burden != null || n.rent_burden != null) rows.push(statRow(null, "⚖️", "Rent ÷ income", o.rent_burden, n.rent_burden, (x) => pct(x), false));
  return rows.join("");
}

// Workforce by industry with location quotients vs. the nation ("specialisation"). limit = max rows (0 = all).
export function industries(o, nation, limit = 0) {
  const n = nation.nation;
  const total = o.employed || 1;
  const nTotal = n.employed || 1;
  let rows = Object.entries(o.jobs || {})
    .filter(([, v]) => v > 0)
    .sort((a, b) => b[1] - a[1]);
  if (limit) rows = rows.slice(0, limit);
  if (!rows.length) return `<p class="muted">No industry data.</p>`;
  const maxShare = rows[0][1] / total;
  return rows
    .map(([k, v]) => {
      const share = v / total;
      const nShare = (n.jobs?.[k] || 0) / nTotal;
      const lq = nShare > 0 ? share / nShare : 1;
      const tip = `Share of jobs is ${lq.toFixed(1)}× the national share`;
      const badge = lq >= 1.3 ? `<span class="lq hi" title="${tip}">×${lq.toFixed(1)}</span>`
        : lq <= 0.6 ? `<span class="lq lo" title="${tip}">×${lq.toFixed(1)}</span>` : "";
      return `<div class="ind"><span aria-hidden="true">${icon(`i-${k}`, DISTRICT_ICON[k] || "•")}</span>
        <span>${esc(nation.industries?.[k] || k)}${badge}</span><span class="n">${compact(v)} · ${pct(share, 0)}</span>
        <div class="bar"><i style="width:${(share / maxShare) * 100}%;background:${lq >= 1.3 ? "#9fd76a" : "#c9a45c"}"></i></div></div>`;
    })
    .join("");
}

// GDP, NZD, year ended March `gdp_year`; ≈ when apportioned (gdp_basis says how).
export const gdpRow = (o) => {
  if (o.gdp == null) return "";
  const est = gdpEstimated(o);
  const tip = [o.gdp_year ? `Year ended March ${o.gdp_year}, NZ$, current prices` : "", est ? (o.gdp_basis || "Estimated") : ""]
    .filter(Boolean).join(". ");
  return `<div class="stat-row"${tip ? ` title="${esc(tip)}"` : ""}><span class="sl">${icon("y-gold", "💰", { size: 14 })}GDP${
    o.gdp_year ? ` (YE Mar ${o.gdp_year})` : ""}</span><span><b>${approx(est, money(o.gdp))}</b>${
    o.population ? `<span class="cmp">${approx(est, money(o.gdp / o.population))} per person</span>` : ""}</span></div>`;
};

// " · ▲ 5.6% since 2018" from growth / growth_years (cities and regions), compared with NZ in the tooltip. When
// growth is null (never zero for "not measured") it shows nothing, or a muted "change n/a" with the growth_note.
export function growthSpan(o, n = null) {
  if (!Number.isFinite(o?.growth)) {
    return o?.growth_note ? ` · <span class="growth muted" title="${esc(o.growth_note)}">change n/a</span>` : "";
  }
  const yrs = Array.isArray(o.growth_years) && o.growth_years.length === 2 ? o.growth_years : null;
  const p = (g) => `${g >= 0 ? "+" : "−"}${Math.abs(g * 100).toFixed(1)}%`;
  const period = yrs ? `${yrs[0]}–${yrs[1]}` : "between the last two censuses";
  const nz = Number.isFinite(n?.growth) ? ` (NZ ${p(n.growth)})` : "";
  // A city's growth is built from the same rounded counts as its population, so it is ≈ too.
  const est = !!o.population_note;
  const tip = `Population change ${period}, census usually resident counts on the same boundaries: ${p(o.growth)}${nz}${
    est ? ". Built from sums of randomly rounded counts, so ≈ (within about 0.3 points)" : ""}`;
  const cls = o.growth >= 0 ? "good" : "bad";
  return ` · <span class="growth ${cls}" title="${esc(tip)}">${o.growth >= 0 ? "▲" : "▼"} ${est ? "≈" : ""}${Math.abs(o.growth * 100).toFixed(1)}%${
    yrs ? ` <span class="since">since ${yrs[0]}</span>` : ""}</span>`;
}

// A city's counts are sums of randomly rounded census counts (population_note): shown with ≈.
// A sum of randomly rounded counts (≈) is shown to three significant figures ("≈1.64m", "≈176,000"); the exact sum
// is in the tooltip. Published counts are shown in full.
export const roughCount = (n) => (n == null ? "–" : n >= 1e6 ? `${(n / 1e6).toFixed(2)}m` : int(Number((+n).toPrecision(3))));

export const popLine = (o, extra = "") => {
  const est = !!o.population_note;
  const tip = est ? ` title="${esc(`${int(o.population)} people, ${int(o.employed)} employed. ${o.population_note}`)}"` : "";
  const f = est ? (n) => approx(true, roughCount(n)) : int;
  return `<div class="cp-pop"${tip}>${icon("pop", "👥", { size: 16 })} <b>${f(o.population)}</b> people · ${
    f(o.employed)} employed${extra}</div>`;
};

/**
 * Fill and show the panel.
 * spec: {kind: "city"|"region", kindLabel?, stripe, title, sub, headExtra, sections: [{title, html}], foot, onClose,
 *        onPedia, wire(panel)}. kindLabel defaults to "Region" / "Urban area".
 */
export function showPanel(spec) {
  const panel = panelEl();
  panel.dataset.kind = spec.kind;
  const kindLabel = spec.kindLabel || (spec.kind === "region" ? "Region" : "Urban area");
  panel.setAttribute("aria-label", `${kindLabel}: ${spec.title}`);
  panel.innerHTML = `
    <div class="sheet-grip" aria-hidden="true"></div>
    <div class="cp-head">
      <div class="stripe" style="background:${spec.stripe}"></div>
      <button class="icon-btn cp-close" aria-label="Close panel (Esc)" title="Close (Esc)">${icon("close", "✕", { size: 13 })}</button>
      <div class="cp-kind">${esc(kindLabel)}</div>
      <h2 class="cp-name">${spec.titleHtml ?? esc(spec.title)}</h2>
      ${spec.sub ? `<div class="cp-full">${spec.sub}</div>` : ""}
      ${spec.headExtra || ""}
    </div>
    ${spec.sections.filter(Boolean).map((s) => `<section class="cp-section"><h3>${s.title}</h3>${s.html}</section>`).join("")}
    <div class="cp-foot">${spec.foot || ""} <a href="#" data-pedia>Almanac ›</a></div>`;
  panel.hidden = false;
  panel.scrollTop = 0;
  panel.classList.remove("dragging-sheet");
  panel.style.transform = "";
  document.body.classList.add("panel-open");
  panel.querySelector(".cp-close").onclick = spec.onClose;
  panel.querySelector("[data-pedia]").onclick = (e) => {
    e.preventDefault();
    spec.onPedia?.();
  };
  spec.wire?.(panel);
}

export function hidePanel() {
  const panel = panelEl();
  panel.hidden = true;
  panel.innerHTML = "";
  delete panel.dataset.kind;
  document.body.classList.remove("panel-open");
}

// Bottom-sheet swipe-down to close (mobile). Installed once.
export function installSheetSwipe(onClose) {
  const panel = panelEl();
  let start = null;
  panel.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "mouse" || !matchMedia("(max-width: 700px)").matches) return;
    // Only from the grip/head, or anywhere while the sheet is scrolled to the top.
    const fromHead = e.target.closest(".sheet-grip, .cp-head");
    if (!fromHead && panel.scrollTop > 0) return;
    if (e.target.closest("button, a, input")) return;
    start = { y: e.clientY, id: e.pointerId, dy: 0, head: !!fromHead };
  });
  panel.addEventListener("pointermove", (e) => {
    if (!start || e.pointerId !== start.id) return;
    start.dy = Math.max(0, e.clientY - start.y);
    if (start.dy > 6 && (start.head || panel.scrollTop <= 0)) {
      panel.classList.add("dragging-sheet");
      panel.style.transform = `translateY(${start.dy}px)`;
    }
  });
  const end = (e) => {
    if (!start || e.pointerId !== start.id) return;
    const dy = start.dy;
    start = null;
    panel.classList.remove("dragging-sheet");
    panel.style.transform = "";
    if (dy > 80) onClose();
  };
  panel.addEventListener("pointerup", end);
  panel.addEventListener("pointercancel", end);
}
