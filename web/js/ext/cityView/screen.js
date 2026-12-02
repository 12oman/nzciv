// The city screen: a docked dashboard (a bottom sheet on phones) with the header (and its city-type badge),
// Citizens (figure rows from citizens.json), Districts (districts.json + defence.json), Economy, Workforce,
// Resources, Connections (infrastructure.json + trade.json) and Compare. Plain HTML strings + inline SVG charts;
// render(el, model, handlers) fills `el`. The citizens, districts and tas files load on demand (h.loadData /
// h.loadTAs), the infrastructure, defence and trade files are already loading eagerly; each fills its section when it
// arrives, and each may be null (failed to load), which every section says instead of breaking.
import { dollars, esc, int, pct } from "../../format.js";
import { approx, compact, money, popShort, yieldValue } from "./fmt.js";
import { icon, glyph } from "../../ui/icon.js";
import { css } from "../../color.js";
import { isCapital } from "../../world.js";
import { sparkline, meter, bar } from "./charts.js";
import { popSeries, rankCount, resourceValue, LAND } from "./model.js";
import { citizensHtml, mountCitizens } from "./citizens.js";
import { badgeHtml, cityDistricts, districtsHtml } from "./districts.js";
import { cityHubs, connectionsHtml } from "./connections.js";
import { roughCount } from "../../ui/infoPanel.js";

const TABS = [
  ["citizens", "Citizens", "pop"],
  ["districts", "Districts", "l-developed"],
  ["economy", "Economy", "y-gold"],
  ["workforce", "Workforce", "y-production"],
  ["resources", "Resources", "resources"],
  ["connections", "Connections", "t-trade"],
  ["compare", "Compare", "layers"],
];

const signed = (g, d = 1) => (g == null ? "–" : `${g >= 0 ? "+" : "−"}${Math.abs(g * 100).toFixed(d)}%`);
const rankCache = new WeakMap();
function countOf(cities, key) {
  let m = rankCache.get(cities);
  if (!m) rankCache.set(cities, (m = new Map()));
  if (!m.has(key)) m.set(key, rankCount(cities, key));
  return m.get(key);
}

// Every apportioned GDP value is an estimate (cities.json gdp_estimated is always set, DECISIONS D7).
const gdpEstimated = (c) => Array.isArray(c.gdp_estimated) && c.gdp_estimated.length > 0;

// Medal tiers relative to the number ranked (55 urban areas in v1: gold = top 6, silver = top 19).
function rankBadge(rank, of, label, tip) {
  if (rank == null) return "";
  const tier = rank <= Math.max(3, Math.round(of * 0.1)) ? "gold" : rank <= Math.max(5, Math.round(of * 0.35)) ? "silver" : "bronze";
  return `<div class="cv-rank ${tier}" title="${esc(tip || `${label}: #${rank} of ${of} urban areas (1 = highest)`)}">
    <span class="cv-medal">#${rank}</span><span class="cv-rank-l">${esc(label)}</span></div>`;
}

function lqBadge(lq) {
  if (lq == null) return "";
  const tip = `Location quotient: this share is ${lq.toFixed(2)}× the NZ share`;
  const cls = lq >= 1.25 ? "hi" : lq <= 0.75 ? "lo" : "mid";
  return `<span class="cv-lq ${cls}" title="${esc(tip)}">×${lq.toFixed(1)}</span>`;
}

function medallion(id, fallback, bg, size = 18) {
  return `<span class="cv-med" style="--bg:${esc(bg)}">${icon(id, fallback, { size })}</span>`;
}

// --- header --------------------------------------------------------------------------------------------------------
function header(m) {
  const c = m.city, n = m.nation.nation;
  const cities = m.cityList;
  const col = css(m.regionRGB);
  const chips = m.regions.map((r) => (r.index >= 0
    ? `<button class="chip" data-region="${r.index}" title="Open ${esc(r.name)}">${esc(r.abbr)}</button>`
    : `<span class="chip">${esc(r.abbr)}</span>`)).join("");
  const g = Number.isFinite(c.growth) ? c.growth : null;
  const yrs = Array.isArray(c.growth_years) ? c.growth_years : null;
  const growth = g == null
    ? (c.growth_note ? `<span class="cv-growth" title="${esc(c.growth_note)}">growth n/a</span>` : "")
    : `<span class="cv-growth ${g >= 0 ? "good" : "bad"}" title="Population change ${yrs ? `${yrs[0]}–${yrs[1]}` : ""}: census usually resident population on the same 2023 boundaries in both years. NZ: ${signed(n.growth)}">${g >= 0 ? "▲" : "▼"} ${c.population_note ? "≈" : ""}${Math.abs(g * 100).toFixed(1)}%${yrs ? ` <small>since ${yrs[0]}</small>` : ""}</span>`;
  const est = gdpEstimated(c);
  const perCap = c.gdp != null && c.population ? c.gdp / c.population : null;
  const r = c.ranks || {};
  const N = (k) => countOf(cities, k);
  return `
  <div class="sheet-grip cv-grip" aria-hidden="true"></div>
  <header class="cv-head" style="--sc:${col}">
    <div class="cv-ribbon" aria-hidden="true"></div>
    <button class="icon-btn cv-close" data-close aria-label="Close the City View (Esc)" title="Back to the map (Esc)">${icon("close", "✕", { size: 13 })}</button>
    <div class="cv-kind">City View · ${esc(c.fua_class_name || "Urban area")}</div>
    <div class="cv-title">
      <div class="cv-crest" aria-hidden="true"><span>${esc(popShort(c.population))}</span></div>
      <div class="cv-tt">
        <h2 class="cv-name" tabindex="-1">${isCapital(c) ? `<span class="cv-cap" title="National capital">★</span> ` : ""}${esc(c.name)}</h2>
        <div class="cv-full">Functional urban area</div>
        <div class="cv-typeslot" data-ctype></div>
        ${chips ? `<div class="chips">${chips}</div>` : ""}
      </div>
    </div>
    <div class="cv-headline">
      <div class="cv-big"><span class="lbl">${icon("pop", "👥", { size: 13 })} Population</span><b title="${esc(c.population_note ? `${int(c.population)}: ${c.population_note}` : "")}">${c.population_note ? approx(true, roughCount(c.population)) : int(c.population)}</b>${growth}</div>
      <div class="cv-big"><span class="lbl">${icon("y-gold", "💰", { size: 13 })} GDP${c.gdp_year ? ` <small>YE Mar ${c.gdp_year}</small>` : ""}</span><b title="${esc(c.gdp_basis || "")}">${approx(est, money(c.gdp))}</b>${
        perCap != null ? `<span class="cv-sub">${approx(est, money(perCap))} per person</span>` : ""}</div>
    </div>
    <div class="cv-ranks" aria-label="Ranks among ${cities.length} urban areas">
      ${rankBadge(r.population, N("population"), "Population")}
      ${rankBadge(r.gdp, N("gdp"), "GDP")}
      ${rankBadge(r.gdp_per_capita, N("gdp_per_capita"), "GDP / person")}
      ${rankBadge(r.growth, N("growth"), "Growth", r.growth != null ? `Growth: #${r.growth} of ${N("growth")} (1 = fastest growing)` : "")}
    </div>
  </header>
  <nav class="cv-tabs" aria-label="City View sections">
    ${TABS.map(([id, label, ic]) => `<button type="button" data-tab="${id}">${icon(ic, "•", { size: 14 })}<span>${label}</span></button>`).join("")}
  </nav>`;
}

// --- citizens ------------------------------------------------------------------------------------------------------
function citizens(m) {
  const c = m.city, nat = m.nation, n = nat.nation;
  const series = popSeries(c);
  const ch = series.length >= 2 ? series.at(-1).value / series[0].value - 1 : null;
  const per = nat.rent_period || "week";
  // sub: the small line beside the value; by default the NZ value, left out when there is none.
  const row = (ic, fb, label, v, nz, fmt, better, max, sub = nz != null ? `NZ ${fmt(nz)}` : "", tick = nz) => `
    <div class="cv-stat">
      <div class="cv-stat-top"><span class="sl">${icon(ic, fb, { size: 14 })}${esc(label)}</span>
        <span class="sv"><b>${v == null ? "–" : fmt(v)}</b>${sub ? `<small>${sub}</small>` : ""}</span></div>
      ${meter(v, tick, max ?? Math.max(v || 0, nz || 0) * 1.35, better)}
    </div>`;
  // Optional rows (home value, rent burden): no open NZ source in v1, so both are null and the row is left out.
  const optRow = (v, nz, ...a) => (v == null && nz == null ? "" : row(a[0], a[1], a[2], v, nz, ...a.slice(3)));
  // Employed residents: no NZ figure to set beside a count, so the share of residents (and the NZ share).
  const empShare = c.employed != null && c.population > 0 ? c.employed / c.population : null;
  const nzEmpShare = n.employed != null && n.population > 0 ? n.employed / n.population : null;
  const empSub = empShare == null ? ""
    : `${pct(empShare)} of residents${nzEmpShare != null ? ` · NZ ${pct(nzEmpShare)}` : ""}`;
  const multi = m.tiles.length > 1;
  const hasRes = m.tiles.some((t) => t.residents != null);
  const tilesNote = multi
    ? `On the map each hex of the urban area shows ${hasRes ? `<b>≈ residents</b> (population density × hex area, an estimate) and ` : ""}its
       <b>main land use</b> (share of the hex's land)${hasRes && m.residentsSum > 0
        ? `. Together the ${m.tiles.length} hexes hold about ${compact(m.residentsSum)} people by that estimate` : ""}.`
    : `This urban area fits inside one map hex (about ${compact(m.hexArea)} km²), shown with its centre.`;
  // Below the 60% rule (D5.9) the FUA has no median; the main urban area's own published median is shown instead,
  // labelled as that urban area's (cities.json median_core), never as the FUA's.
  const core = c.median_income == null && c.median_rent == null ? c.median_core || null : null;
  const coreLbl = core ? ` (${core.area} urban area)` : "";
  const coreSub = (nz, fmt) => (core ? `${pct(core.share)} of the people · NZ ${fmt(nz)}` : undefined);
  const medNote = c.median_basis
    ? `Medians are Stats NZ's published 2023 Census values for the ${esc(c.median_basis)} (never averaged or recomputed); rent is per ${esc(per)}.`
    : core
      ? `Stats NZ publishes medians for urban areas, not for functional urban areas. ${esc(core.note)} Income and rent above are that urban area's, labelled as such (never averaged or recomputed).`
      : `Stats NZ publishes medians for urban areas, not for functional urban areas, and this one's main urban area holds under 60% of its people, so income and rent are not published at this level (never averaged or recomputed).`;
  const popCard = series.length >= 2 ? `
    <div class="cv-card">
      <div class="cv-card-h"><span>Population ${series[0].year}–${series.at(-1).year}</span>${
        ch != null ? `<span class="${ch >= 0 ? "good" : "bad"}">${signed(ch)}</span>` : ""}</div>
      ${sparkline(series, { fmt: (v) => popShort(v), title: `Population of ${c.name} by year` })}
      <p class="cv-note">Stats NZ subnational population estimates (30 June, 2023 base, 2026 urban-area boundaries). They differ slightly from the census count above.</p>
    </div>`
    : `<p class="muted cv-note">Yearly population estimates are not available for this urban area yet; the figures here are from the 2023 Census.</p>`;
  return `
  <section class="cv-sec" id="cv-citizens" data-sec="citizens" aria-labelledby="cv-h-citizens">
    <h3 id="cv-h-citizens">${icon("pop", "👥", { size: 15 })}Citizens</h3>
    <div class="cv-citizens" data-citizens>${citizensHtml(m, undefined)}</div>
    <h4 class="cv-h4">Population</h4>
    ${popCard}
    <div class="cv-stats">
      ${row("pop", "👥", "Employed residents", c.employed, null, (x) => approx(true, int(x)), null, c.population, empSub, nzEmpShare != null ? nzEmpShare * c.population : null)}
      ${row("unemployment", "😐", "Unemployment", c.unemployment, n.unemployment, (x) => pct(x), "low")}
      ${row("l-income", "💵", `Median household income${coreLbl}`, core ? core.median_income : c.median_income, n.median_income, dollars, "high", undefined, coreSub(n.median_income, dollars))}
      ${row("l-homeownership", "🔑", `${per === "week" ? "Median weekly rent" : `Median rent / ${per}`}${coreLbl}`, core ? core.median_rent : c.median_rent, n.median_rent, dollars, null, undefined, coreSub(n.median_rent, dollars))}
      ${optRow(c.home_value, n.home_value, "l-home", "🏠", "Median home value", dollars, null)}
      ${optRow(c.rent_burden, n.rent_burden, null, "⚖️", "Rent burden (rent ÷ income)", (x) => pct(x), "low")}
    </div>
    <p class="cv-note">${medNote} Census counts are randomly rounded to base 3, so sums of them are ≈.</p>
    <div class="cv-legend-tiles">${tileLegend(m)}<p>${tilesNote}</p></div>
    <h4 class="cv-h4">Territorial authorities <span class="muted">(${m.tas.length})</span></h4>
    <div class="cv-tas" data-tas>${tasTable(m, undefined)}</div>
  </section>`;
}

function tileLegend(m) {
  const counts = new Map();
  for (const t of m.tiles) if (t.land) counts.set(t.land.key, (counts.get(t.land.key) || 0) + 1);
  return `<div class="cv-tl">${LAND.filter((g) => counts.has(g.key)).map((g) =>
    `<span class="cv-tl-i"><i style="background:${esc(m.landColor(g.key))}"></i>${esc(g.label)} <small>${counts.get(g.key)}</small></span>`).join("")}</div>`;
}

/**
 * The territorial authorities (districts and cities) the urban area overlaps. data = tas.json (column-oriented;
 * undefined while loading, null when missing): without it the TA names (world.json) are listed on their own.
 */
export function tasTable(m, data) {
  const names = m.tas;
  if (!names.length) return `<p class="muted cv-note">No territorial authority listed for this urban area.</p>`;
  const plain = (note) => `<p class="cv-tas-l">${names.map((t) => `<span class="chip">${esc(t.name)}</span>`).join(" ")}</p>${
    note ? `<p class="muted cv-note">${note}</p>` : ""}`;
  if (data === undefined) return plain("Loading the district and city figures…");
  if (!data || !Array.isArray(data.rows) || !Array.isArray(data.columns)) return plain("");
  const col = Object.fromEntries(data.columns.map((k, j) => [k, j]));
  const want = new Set(names.map((t) => t.code));
  const v = (r, k) => (col[k] != null ? r[col[k]] : null);
  const rows = data.rows.filter((r) => want.has(v(r, "code"))).sort((a, b) => (v(b, "population") || 0) - (v(a, "population") || 0));
  if (!rows.length) return plain("");
  const maxPop = v(rows[0], "population") || 1;
  const show = rows.slice(0, 8);
  const vint = data.vintage ? ` (${esc(data.vintage)})` : "";
  return `<div class="cv-ctable" role="table" aria-label="Territorial authorities">
    <div class="cv-cr cv-cr-h" role="row"><span role="columnheader">District / city</span><span role="columnheader">People</span><span role="columnheader">/km²</span><span role="columnheader">Income</span></div>
    ${show.map((r) => `<div class="cv-cr" role="row">
      <span role="cell" class="cv-cn">${esc(v(r, "name"))} <small>${esc(v(r, "region") || "")}</small>${bar((v(r, "population") || 0) / maxPop, "var(--sc, #c9a45c)")}</span>
      <span role="cell">${compact(v(r, "population"))}</span><span role="cell">${v(r, "density") != null ? int(v(r, "density")) : "–"}</span>
      <span role="cell">${money(v(r, "income"))}</span></div>`).join("")}
    ${rows.length > show.length ? `<p class="muted cv-note">and ${rows.length - show.length} more.</p>` : ""}
    <p class="cv-note">Whole-TA figures${vint}: a TA can reach well beyond the urban area. Income is the published median household income.</p>
  </div>`;
}

// --- districts -----------------------------------------------------------------------------------------------------
function districts(m) {
  return `
  <section class="cv-sec" id="cv-districts" data-sec="districts" aria-labelledby="cv-h-districts">
    <h3 id="cv-h-districts">${icon("l-developed", "🏙", { size: 15 })}Districts</h3>
    <div data-districts>${districtsHtml(m, undefined, null)}</div>
  </section>`;
}

// --- economy -------------------------------------------------------------------------------------------------------
function economy(m) {
  const c = m.city, nat = m.nation, n = nat.nation;
  const r = c.ranks || {};
  const cities = m.cityList;
  const est = gdpEstimated(c);
  const perCap = c.gdp != null && c.population ? c.gdp / c.population : null;
  const nzPerCap = n.gdp && n.population ? n.gdp / n.population : null;
  const yields = nat.yields.map((y) => {
    const v = c.yields?.[y.key];
    const rk = r[y.key];
    const val = y.unit === "nzd" ? approx(est, yieldValue(y, v)) : yieldValue(y, v);
    return `<div class="cv-yield" style="--yc:${esc(y.color)}" title="${esc(y.label)}: ${esc(y.description || "")}">
      <div class="ico">${glyph(y, 20)}</div><div class="val">${val}</div>
      <div class="lbl">${esc(y.key === "gold" ? "GDP" : y.label)}</div>
      ${rk != null ? `<div class="rk">#${rk} <small>of ${countOf(cities, y.key)}</small></div>` : ""}</div>`;
  }).join("");
  const gi = m.gdpInds;
  const maxShare = gi.length ? Math.max(...gi.map((d) => Math.max(d.share, d.natShare))) : 1;
  const gdpRow = (d) => d.undisclosed
    ? `<div class="cv-ind und" title="Not published for confidentiality: ${esc(d.missing.map((k) => nat.gdp_industries?.[k] || k).join(", ") || "several industries")}. This is the urban area's GDP minus every published industry.">
      <span class="cv-ind-ic" style="--bg:${esc(d.color)}">${icon(d.icon, "?", { size: 13 })}</span>
      <span class="cv-ind-n">${esc(d.short)}</span>
      <span class="cv-ind-v">${money(d.value)} <small>${pct(d.share, 0)}</small></span>
      ${bar(d.share / maxShare, "#7c8494", 0)}
    </div>`
    : `<div class="cv-ind" title="${esc(d.label)}: ${approx(d.estimated, money(d.value))} (${pct(d.share)} of the urban area's GDP; NZ ${pct(d.natShare)})${d.estimated ? ". An estimate: the region's published figure shared out by employee counts." : ""}">
      <span class="cv-ind-ic" style="--bg:${esc(d.color)}">${icon(d.icon, "•", { size: 13 })}</span>
      <span class="cv-ind-n">${esc(d.short)}${lqBadge(d.lq)}</span>
      <span class="cv-ind-v">${approx(d.estimated, money(d.value))} <small>${pct(d.share, 0)}</small></span>
      ${bar(d.share / maxShare, d.lq != null && d.lq >= 1.25 ? "#9fd76a" : "#c9a45c", d.natShare / maxShare)}
    </div>`;
  return `
  <section class="cv-sec" id="cv-economy" data-sec="economy" aria-labelledby="cv-h-economy">
    <h3 id="cv-h-economy">${icon("y-gold", "💰", { size: 15 })}Economy</h3>
    <div class="cv-gdp">
      <div><span class="lbl">GDP${c.gdp_year ? ` (YE Mar ${c.gdp_year})` : ""}</span><b>${approx(est, money(c.gdp))}</b>${r.gdp != null ? `<small>#${r.gdp} of ${countOf(cities, "gdp")}</small>` : ""}</div>
      <div><span class="lbl">GDP per person</span><b>${approx(est, money(perCap))}</b>${
        nzPerCap && perCap != null ? `<small class="${perCap >= nzPerCap ? "good" : "bad"}">NZ ${money(nzPerCap)}</small>` : ""}</div>
      <div><span class="lbl">Share of NZ GDP</span><b>${c.gdp != null && n.gdp ? approx(est, pct(c.gdp / n.gdp, 2)) : "–"}</b><small>${pct(c.population / n.population, 2)} of people</small></div>
    </div>
    <h4 class="cv-h4">Yields <span class="muted">rank among urban areas</span></h4>
    <div class="cv-yields">${yields}</div>
    <h4 class="cv-h4">GDP by industry <span class="muted">tick = NZ share</span></h4>
    ${gi.length ? `<div class="cv-inds">${gi.slice(0, 8).map(gdpRow).join("")}</div>
      ${gi.length > 8 ? `<details class="cv-more"><summary>All ${gi.length} industries</summary><div class="cv-inds">${gi.slice(8).map(gdpRow).join("")}</div></details>` : ""}`
      : `<p class="muted cv-note">No industry breakdown for this urban area.</p>`}
    <p class="cv-note">${esc(nat.gdp_vintage || "Stats NZ regional GDP")}, NZD, current prices.${
      est ? ` ≈ Stats NZ publishes GDP for regions, not urban areas: ${esc(c.gdp_basis || "each region's industry figures are shared out by the employees working in the urban area")}, so every value here is an estimate.` : ""} Shares are of the urban area's total GDP. ×N = the industry's share of GDP compared with its share of NZ GDP.${
      gi.some((d) => d.undisclosed) ? " Not published = GDP that Stats NZ withholds for confidentiality." : ""}</p>
  </section>`;
}

// --- workforce -----------------------------------------------------------------------------------------------------
function workforce(m) {
  const cards = m.inds.map((d) => {
    const spec = d.lq != null && d.lq >= 1.25;
    return `<div class="cv-bld${spec ? " spec" : ""}" title="${esc(d.label)}: ≈${int(d.jobs)} residents work in it (${pct(d.share)}; NZ ${pct(d.natShare)})">
      ${medallion(d.icon, "•", d.color, 17)}
      <div class="cv-bld-t"><span class="cv-bld-n">${esc(d.short)}</span>
        <span class="cv-bld-v">${compact(d.jobs)} <small>${pct(d.share, 1)}</small></span></div>
      ${lqBadge(d.lq)}
    </div>`;
  }).join("");
  return `
  <section class="cv-sec" id="cv-workforce" data-sec="workforce" aria-labelledby="cv-h-workforce">
    <h3 id="cv-h-workforce">${icon("y-production", "⚙️", { size: 15 })}Workforce</h3>
    <p class="cv-lead">The industries the urban area's ≈${int(m.city.employed)} employed residents work in (ANZSIC06 divisions). <span class="cv-lq hi">×N</span> compares an industry's share of workers with its NZ share.</p>
    <div class="cv-blds">${cards || `<p class="muted cv-note">No industry data.</p>`}</div>
    <p class="cv-note">${esc(m.nation.vintage || "2023 Census")}, industry of employed people counted at their usual residence; counts are randomly rounded, so the sums are ≈. Districts count jobs at the workplace instead (Stats NZ Business Demography).</p>
  </section>`;
}

// --- resources -----------------------------------------------------------------------------------------------------
function resources(m) {
  const list = m.sites.map((s, k) => {
    const t = s.type;
    const val = resourceValue(s.item, t, compact);
    return `<button type="button" class="cv-site" data-site="${k}" title="Fly to ${esc(s.item.name)}">
      <span class="cv-med" style="--bg:${esc(t?.color || "#3a4a5e")}">${glyph(t, 16)}</span>
      <span class="cv-site-t"><b>${esc(s.item.name)}</b><small>${esc(t?.name || s.item.type)}${s.regionName ? ` · ${esc(s.regionName)}` : ""}</small>
        ${s.item.detail ? `<small class="cv-site-d">${esc(s.item.detail)}</small>` : ""}</span>
      <span class="cv-site-v">${esc(val)}<i aria-hidden="true">›</i></span>
    </button>`;
  }).join("");
  const mw = m.sites.filter((s) => s.type?.unit === "MW").reduce((a, s) => a + (s.item.value || 0), 0);
  const summary = m.sites.length
    ? `<p class="cv-lead">${m.sites.length} mapped site${m.sites.length === 1 ? "" : "s"}${
      mw ? ` · ${mw >= 1000 ? `${(mw / 1000).toFixed(1)} GW` : `${Math.round(mw)} MW`} of mapped generating capacity` : ""}. Click one to fly there.</p>`
    : `<p class="muted cv-note">No mapped resource sites in this urban area. Only large sites are mapped (each type has a size threshold).</p>`;
  return `
  <section class="cv-sec" id="cv-resources" data-sec="resources" aria-labelledby="cv-h-resources">
    <h3 id="cv-h-resources">${icon("resources", "⛏️", { size: 15 })}Resources</h3>
    ${summary}
    <div class="cv-sites">${list}</div>
    ${resourceRules(m)}
    ${m.sites.length ? `<p class="cv-note">Sites whose hex lies in the urban area's footprint. Mapped sites only, not the urban area's full capacity.${
      m.sites.some((s) => s.item.approx) ? " ≈ = an estimate (farm figures are spread from district totals)." : ""}</p>` : ""}
  </section>`;
}

// The selection rule of every resource type the urban area has (resources.json type descriptions, which carry the
// thresholds and the farm placement rule).
function resourceRules(m) {
  const types = [];
  for (const s of m.sites) if (s.type && !types.includes(s.type)) types.push(s.type);
  if (!types.length) return "";
  return `<details class="cv-more cv-rule"><summary>How sites are chosen</summary>
    ${types.map((t) => `<p><b>${esc(t.name)}</b>: ${esc(t.description || "")}</p>`).join("")}
  </details>`;
}

// --- connections ---------------------------------------------------------------------------------------------------
function connections(m) {
  return `
  <section class="cv-sec" id="cv-connections" data-sec="connections" aria-labelledby="cv-h-connections">
    <h3 id="cv-h-connections">${icon("t-trade", "⇄", { size: 15 })}Connections</h3>
    <div data-connections>${connectionsHtml(m, undefined, undefined, [])}</div>
  </section>`;
}

// --- compare -------------------------------------------------------------------------------------------------------
const COMPARE = {
  size: [
    ["Population", (c) => c.population, (v) => popShort(v)],
    ["GDP / person", (c) => (c.gdp != null && c.population ? c.gdp / c.population : null), (v) => approx(true, money(v))],
    ["Income", (c) => c.median_income, money],
    ["Growth", (c) => (Number.isFinite(c.growth) ? c.growth : null), (v) => signed(v)],
  ],
  housing: [
    ["Rent / wk", (c) => c.median_rent, (v) => (v == null ? "–" : "$" + int(v))],
    ["Employed", (c) => (c.employed != null && c.population > 0 ? c.employed / c.population : null), (v) => pct(v, 0)],
    ["Jobless", (c) => c.unemployment, (v) => pct(v)],
  ],
};

export function compareTable(m, set = "size") {
  const rows = [m.city, ...m.peers];
  const cols = COMPARE[set] || COMPARE.size;
  const max = cols.map(([, f]) => Math.max(...rows.map((c) => Math.abs(f(c) ?? 0))) || 1);
  return `<div class="cv-cmp" role="table" aria-label="${esc(m.city.name)} and its peers">
    <div class="cv-cmp-r cv-cmp-h" role="row"><span role="columnheader">Urban area</span>${cols.map(([l]) => `<span role="columnheader">${esc(l)}</span>`).join("")}</div>
    ${rows.map((c, k) => `<div class="cv-cmp-r${k === 0 ? " me" : ""}" role="row">
      <span role="cell">${k === 0 ? `<b class="cv-cmp-n">${esc(c.name)}</b>` : `<button type="button" class="cv-cmp-n" data-peer="${esc(c.id)}" title="Open ${esc(c.full || c.name)} in the City View">${esc(c.name)}</button>`}<small>${esc((c.regions || []).join("–"))}</small></span>
      ${cols.map(([, f, fmt], j) => {
        const v = f(c);
        const col = v != null && v < 0 ? "#f08a6a" : k === 0 ? "#ecd08e" : "#8fa6bd";
        return `<span role="cell"><em>${v == null ? "–" : esc(fmt(v))}</em>${bar(v == null ? 0 : Math.abs(v) / max[j], col)}</span>`;
      }).join("")}
    </div>`).join("")}
  </div>`;
}

function compare(m) {
  return `
  <section class="cv-sec" id="cv-compare" data-sec="compare" aria-labelledby="cv-h-compare">
    <h3 id="cv-h-compare">${icon("layers", "⚖️", { size: 15 })}Compare</h3>
    <p class="cv-lead">The ${m.peers.length} urban areas closest in population. Click one to open it.</p>
    <div class="cv-seg" role="group" aria-label="Metrics">
      <button type="button" data-set="size" aria-pressed="true">Size &amp; wealth</button>
      <button type="button" data-set="housing" aria-pressed="false">Housing &amp; jobs</button>
    </div>
    <div data-compare>${compareTable(m, "size")}</div>
  </section>`;
}

function footer(m) {
  const nat = m.nation;
  return `<div class="cv-foot">Sources: Stats NZ ${esc(nat.vintage || "2023 Census")}${nat.gdp_vintage ? `; GDP: ${esc(nat.gdp_vintage)}` : ""};
    Stats NZ Business Demography; NZDF; growth: ${esc(nat.growth_vintage || "2018 and 2023 Censuses")}; Electricity Authority,
    NZ Petroleum &amp; Minerals and the Agricultural Production Survey (resources); Natural Earth, KiwiRail, World Port
    Index, OurAirports and Stats NZ International travel (connections); Ministry of Transport National Freight Demand
    Study 2017/18 (freight). Ranks are among all ${m.cityList.length} urban areas
    (Stats NZ functional urban areas) on the map. ≈ = an estimate.
    <a href="#" data-pedia>Almanac ›</a></div>`;
}

/**
 * Fill the dock. handlers: {onClose, onRegion(idx), onPeer(id), onSite(site), onSiteHover(site|null), onPedia,
 * loadTAs() → Promise<tas.json|null>, loadData(name) → Promise<data|null>, onDistricts(list)} (the urban area's
 * districts once districts.json is in, for the map plaques).
 */
export function goToSection(el, id) {
  const sec = el?.querySelector(`[data-sec="${id}"]`);
  if (!sec) return false;
  const align = () => {
    const nav = el.querySelector(".cv-tabs");
    el.scrollTop = Math.max(0, sec.offsetTop - (nav?.offsetHeight || 0) - 4);
    el.onscroll?.(); // the tab spy (a scroll event is not always sent for a programmatic jump)
  };
  align();
  let ro = null;
  const stop = () => {
    ro?.disconnect();
    ro = null;
    for (const t of ["wheel", "touchstart", "keydown", "pointerdown"]) el.removeEventListener(t, stop);
  };
  for (const t of ["wheel", "touchstart", "keydown", "pointerdown"]) el.addEventListener(t, stop, { passive: true });
  if (typeof ResizeObserver === "function") {
    ro = new ResizeObserver(() => { if (sec.isConnected) align(); else stop(); });
    for (const c of el.children) ro.observe(c);
  }
  setTimeout(stop, 4000);
  return true;
}

export function render(el, m, h) {
  el.classList.add("cv-dock");
  el.style.setProperty("--sc", css(m.regionRGB));
  el.innerHTML = header(m) + citizens(m) + districts(m) + economy(m) + workforce(m) + resources(m) + connections(m) + compare(m) + footer(m);
  el.scrollTop = 0;

  el.querySelector("[data-close]").onclick = () => h.onClose();
  el.querySelectorAll("[data-region]").forEach((b) => (b.onclick = () => h.onRegion(+b.dataset.region)));
  el.querySelector("[data-pedia]").onclick = (e) => { e.preventDefault(); h.onPedia(); };

  // Sites: hover lights the hex on the map, click flies there.
  el.querySelectorAll("[data-site]").forEach((b) => {
    const s = m.sites[+b.dataset.site];
    b.onclick = () => h.onSite(s);
    b.onmouseenter = b.onfocus = () => h.onSiteHover(s);
    b.onmouseleave = b.onblur = () => h.onSiteHover(null);
  });

  // Compare: metric sets and peer links (delegated, the table is re-rendered).
  const cmp = el.querySelector("[data-compare]");
  el.querySelectorAll("[data-set]").forEach((b) => (b.onclick = () => {
    el.querySelectorAll("[data-set]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    cmp.innerHTML = compareTable(m, b.dataset.set);
  }));
  cmp.addEventListener("click", (e) => {
    const b = e.target.closest("[data-peer]");
    if (b) h.onPeer(b.dataset.peer);
  });

  // Tabs scroll to their section; the active tab follows the scroll position.
  const nav = el.querySelector(".cv-tabs");
  const tabs = [...el.querySelectorAll("[data-tab]")];
  const secs = tabs.map((t) => el.querySelector(`[data-sec="${t.dataset.tab}"]`));
  tabs.forEach((t, k) => (t.onclick = () => {
    const top = secs[k].offsetTop - nav.offsetHeight - 4;
    el.scrollTo({ top, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }));
  const spy = () => {
    const y = el.scrollTop + nav.offsetHeight + 24;
    let k = 0;
    secs.forEach((s, j) => { if (s.offsetTop <= y) k = j; });
    if (el.scrollTop + el.clientHeight >= el.scrollHeight - 4) k = secs.length - 1;
    tabs.forEach((t, j) => t.classList.toggle("on", j === k));
  };
  el.onscroll = spy;
  spy();

  // Citizens and districts arrive with their files (each loaded once, on demand).
  const czHost = el.querySelector("[data-citizens]");
  Promise.resolve(h.loadData?.("citizens")).then((data) => {
    if (!czHost.isConnected) return;
    czHost.innerHTML = citizensHtml(m, data ?? null);
    mountCitizens(czHost, m, data);
  }, () => { if (czHost.isConnected) czHost.innerHTML = citizensHtml(m, null); });
  const dHost = el.querySelector("[data-districts]");
  const typeSlot = el.querySelector("[data-ctype]");
  Promise.all([h.loadData?.("districts"), Promise.resolve(h.loadData?.("defence")).catch(() => null)]).then(([dd, def]) => {
    if (!dHost.isConnected) return;
    dHost.innerHTML = districtsHtml(m, dd ?? null, def ?? null);
    typeSlot.innerHTML = badgeHtml(m, dd ?? null);
    h.onDistricts?.(dd ? cityDistricts(dd, def ?? null, m.city.id) : []);
  }, () => { if (dHost.isConnected) dHost.innerHTML = districtsHtml(m, null, null); });

  // Connections: infrastructure.json and trade.json (eager files; the same promises the map layers wait on).
  const cnHost = el.querySelector("[data-connections]");
  const soft = (name) => Promise.resolve(h.loadData?.(name)).catch(() => null);
  Promise.all([soft("infrastructure"), soft("trade")]).then(([inf, trade]) => {
    if (!cnHost.isConnected) return;
    const hubs = cityHubs(m, inf ?? null);
    cnHost.innerHTML = connectionsHtml(m, inf ?? null, trade ?? null, hubs);
    // Ports and airports fly like resource sites (same hover light on the map).
    cnHost.querySelectorAll("[data-hub]").forEach((b) => {
      const s = { item: hubs[+b.dataset.hub].item };
      b.onclick = () => h.onSite(s);
      b.onmouseenter = b.onfocus = () => h.onSiteHover(s);
      b.onmouseleave = b.onblur = () => h.onSiteHover(null);
    });
  });

  // The TA figures arrive with tas.json (loaded once, on demand; null until it is built).
  const host = el.querySelector("[data-tas]");
  Promise.resolve(h.loadTAs?.()).then((data) => {
    if (host.isConnected) host.innerHTML = tasTable(m, data ?? null);
  }, () => { if (host.isConnected) host.innerHTML = tasTable(m, null); });
}
