// Economy advisor: GDP by industry, urban-area GDP on the map (apportioned, ≈), leaders, specialisation and growth
// vs output.
import { esc, fin, ratio, colorScale, robustDomain, RAMPS } from "../core/util.js";
import { money, moneyApprox, dollars, pct, signedPct, count3, fmtShort } from "../core/fmt.js";
import { barList, rampLegend, sizeLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, segmented, selectBox, sourcesHtml, frameBtn } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { icon } from "../../../ui/icon.js";
import { hasIcon } from "../../../icons.js";
import { URBAN_MIN, sizeLabel } from "../core/size.js";
import { industryShort } from "../../../industries.js";

// Stats NZ regional GDP lines (nation.json gdp_industries) → the census industry (jobs key) a click ranks by. Lines that
// are a division share its key; the combined lines go to their largest part; owner-occupied property and taxes have none.
const GDP_TO_JOBS = { farming: "agriculture", forestry_mining_utilities: "utilities", information_arts_other: "information" };
const jobsKeyOf = (k, jobInd) => GDP_TO_JOBS[k] || (jobInd.includes(k) ? k : null);
const indIcon = (k) => {
  const id = hasIcon(`i-${k}`) ? `i-${k}` : hasIcon(`i-${GDP_TO_JOBS[k]}`) ? `i-${GDP_TO_JOBS[k]}` : null;
  return id ? icon(id, "•", { size: 14 }) : "";
};

export function mount(ctx) {
  const { app, data, el, link, params } = ctx;
  const nation = app.data.nation;
  const n = nation.nation || {};
  const fuas = data.levels.fuas;
  const rows = fuas.rows;
  const gdpInd = n.gdp_by_industry || {};
  const jobInd = Object.keys(nation.industries || {});

  // Urban-area GDP is apportioned (≈); a region's is published, except Tasman and Nelson's split (≈).
  const gdpText = (r, k = "gdp") => moneyApprox(r.v[k], r.level === "fuas" || r.v.gdp_approx);
  const gdpKeyOf = (k) => Object.keys(gdpInd).find((g) => jobsKeyOf(g, jobInd) === k) || null;

  // --- headline -------------------------------------------------------------------------------------------------
  // Taxes on production and owner-occupied housing are lines of the GDP table but not industries: they are listed
  // after the industries, never ranked among them.
  const NOT_INDUSTRY = new Set(["taxes", "owner_occupied"]);
  const topInd = Object.entries(gdpInd).filter(([k, v]) => fin(v) && !NOT_INDUSTRY.has(k)).sort((a, b) => b[1] - a[1])[0];
  const topShort = topInd ? industryShort(topInd[0], nation.gdp_industries?.[topInd[0]]) : "–";
  el.insertAdjacentHTML("beforeend", tiles([
    { label: `GDP, YE March ${n.gdp_year || nation.gdp_year || ""}`, value: money(n.gdp), sub: "NZ$, current prices" },
    { label: "Per person", value: money(ratio(n.gdp, n.population)), sub: "GDP ÷ census residents" },
    { label: "Top industry", value: topShort.replace(/^Professional services$/i, "Prof. services"), sub: topInd ? `${topShort}: ${pct(topInd[1] / n.gdp)} of GDP` : "" },
  ]));

  // --- GDP by industry ------------------------------------------------------------------------------------------
  const indBody = section(el, { title: "GDP by industry", kicker: "New Zealand", note: "Value added by each industry (Stats NZ regional GDP lines, which sum to the national total with taxes). Owner-occupied housing and taxes on production complete the total but are not industries, so they are listed last. Hover an industry to light up the regions where it is the biggest share of the economy; click it to rank the urban areas that specialise in it." });
  const indRow = ([k, v]) => ({
    key: k, label: industryShort(k, nation.gdp_industries?.[k]) + (NOT_INDUSTRY.has(k) ? " (not an industry)" : ""),
    full: nation.gdp_industries?.[k], value: v, text: money(v), sub: pct(v / n.gdp), icon: indIcon(k),
  });
  const byValue = (a, b) => b[1] - a[1];
  const indEntries = Object.entries(gdpInd).filter(([, v]) => fin(v));
  const indRows = [...indEntries.filter(([k]) => !NOT_INDUSTRY.has(k)).sort(byValue),
    ...indEntries.filter(([k]) => NOT_INDUSTRY.has(k)).sort(byValue)].map(indRow);
  const regions = app.data.regions || [];
  const indBars = barList(indBody, {
    rows: indRows, ariaLabel: "GDP by industry",
    onHover: (r) => {
      if (!r) return link.hover(null);
      const top = regions.map((s, i) => ({ i, v: ratio(s.gdp_by_industry?.[r.key], s.gdp) })).filter((x) => fin(x.v)).sort((a, b) => b.v - a.v).slice(0, 5);
      link.hover({ regions: new Set(top.map((x) => x.i)), dimOthers: true });
    },
    onClick: (r) => {
      const k = jobsKeyOf(r.key, jobInd);
      if (!k) return;
      setIndustry(k);
      specBody.scrollIntoView({ behavior: "smooth", block: "start" });
    },
  });

  // --- map: urban-area GDP circles-------------------------------------------------------------------------------
  const mapBody = section(el, { title: "Urban economies on the map", note: "Each circle is a functional urban area: its area is the urban area's GDP (≈, apportioned from its regions), its colour GDP per person. Hover a circle for numbers; click to open the urban area." });
  const ppDomain = robustDomain(rows.filter((r) => r.v.population >= URBAN_MIN).map((r) => r.v.gdp_pc), 0.03, true) || [50000, 110000];
  const ppColor = colorScale({ type: "seq", domain: ppDomain, ramp: RAMPS.gold });
  const gMax = Math.max(...rows.map((r) => r.v.gdp || 0));
  const bubbles = ctx.bubbles("gdp", {
    rMax: 30, minR: 1.5, alpha: 0.6,
    tip: (b) => `<b>${esc(b.row.name)}</b> <span class="sub">${esc(b.row.sub)}</span><br>GDP <b>${gdpText(b.row)}</b> NZ$ · per person <b>${gdpText(b.row, "gdp_pc")}</b><br>${count3(b.row.v.population)} people`,
    onHover: (b) => { table.setHot(b ? b.key : null); scatter.setHot(b ? b.key : null); link.hover(b ? rowsHighlight(fuas, [b.row]) : null); },
    onClick: (b) => app.selectCity(b.row.ref),
  });
  const bubbleItems = rows.filter((r) => fin(r.v.gdp)).map((r) => ({ key: r.key, x: app.w.grid.cx(r.ref.cell), y: app.w.grid.cy(r.ref.cell), value: r.v.gdp, color: ppColor(r.v.gdp_pc), row: r }));
  bubbles.set(bubbleItems, { vMax: gMax });
  const showBubbles = document.createElement("label");
  showBubbles.className = "adv-check";
  showBubbles.innerHTML = `<input type="checkbox" checked> Show GDP circles`;
  showBubbles.querySelector("input").addEventListener("change", (e) => bubbles.set(e.target.checked ? bubbleItems : [], { vMax: gMax }));
  mapBody.appendChild(showBubbles);
  mapBody.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.gold, domain: ppDomain, fmt: money, label: "GDP per person" })
    + sizeLegend([1e9, 1e10, 1e11].filter((v) => v <= gMax), (v) => 30 * Math.sqrt(v / gMax), money, "Circle area = GDP ≈ (at the home zoom)"));

  // --- leaders --------------------------------------------------------------------------------------------------
  const lBody = section(el, { title: "Leading urban areas", note: `GDP per person and growth rank only urban areas of ${sizeLabel(URBAN_MIN)}+ people (small towns with one big employer swing wildly). Every urban area's GDP is an estimate (≈), counted where people work and divided by the people who live there, so job centres rank high and commuter towns low.` });
  const big = rows.filter((r) => (r.v.population || 0) >= URBAN_MIN);
  segmented(lBody, {
    label: "Rank by", value: "gdp",
    options: [{ value: "gdp", label: "Largest GDP" }, { value: "gdp_pc", label: "GDP per person" }, { value: "growth", label: "Fastest growing" }],
    onChange: (v) => { table.setRows(v === "gdp" ? rows : big); table.setColumns(cols, { key: v, dir: "desc" }); },
  });
  const cols = [
    { key: "name", label: "Urban area", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
    { key: "gdp", label: "GDP ≈", value: (r) => r.v.gdp, text: (r) => gdpText(r), bar: { max: gMax, color: "rgba(224,181,76,.35)" } },
    { key: "gdp_pc", label: "Per person ≈", value: (r) => r.v.gdp_pc, text: (r) => gdpText(r, "gdp_pc") },
    { key: "growth", label: "Growth", value: (r) => r.v.growth, text: (r) => signedPct(r.v.growth) },
  ];
  const table = createTable(lBody, {
    caption: "Urban areas by GDP", columns: cols, rows, sort: { key: "gdp", dir: "desc" }, rank: true, maxHeight: 280,
    search: "Search urban areas",
    onHover: (r) => { link.hover(r ? rowsHighlight(fuas, [r]) : null); bubbles.setHot(r ? r.key : null); scatter.setHot(r ? r.key : null); },
    onClick: (r) => app.selectCity(r.ref),
  });

  // --- specialisation -------------------------------------------------------------------------------------------
  const specBody = section(el, { title: "Who specialises in what", note: `Location quotient: the share of an urban area's employed residents in the industry ÷ the New Zealand share. ×2 means twice as concentrated as the country. Urban areas of ${sizeLabel(URBAN_MIN)}+ people; the 10 most specialised are outlined on the map.` });
  let industry = params.industry && jobInd.includes(params.industry) ? params.industry : "manufacturing";
  const indSel = selectBox(specBody, {
    label: "Industry", value: industry,
    options: jobInd.map((k) => ({ value: k, label: industryShort(k, nation.industries[k]) })),
    onChange: (v) => setIndustry(v),
  });
  const specInfo = document.createElement("p");
  specInfo.className = "adv-note";
  specBody.appendChild(specInfo);
  const lq = (r, k = industry) => {
    const o = r.ref;
    const nz = ratio(n.jobs?.[k], n.employed);
    return nz ? ratio(ratio(o.jobs?.[k], o.employed), nz) : null;
  };
  const specTable = createTable(specBody, {
    caption: "Most specialised urban areas", rank: true, maxHeight: 260, rows: [],
    columns: [
      { key: "name", label: "Urban area", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
      { key: "share", label: "Share of jobs", value: (r) => ratio(r.ref.jobs?.[industry], r.ref.employed), text: (r) => pct(ratio(r.ref.jobs?.[industry], r.ref.employed)) },
      { key: "lq", label: "LQ", value: (r) => lq(r), text: (r) => (fin(lq(r)) ? `×${lq(r).toFixed(2)}` : "–"), bar: { max: 1, color: "rgba(74,134,214,.4)" } },
      { key: "workers", label: "Workers", value: (r) => r.ref.jobs?.[industry], text: (r) => count3(r.ref.jobs?.[industry]) },
    ],
    sort: { key: "lq", dir: "desc" },
    onHover: (r) => { link.hover(r ? rowsHighlight(fuas, [r]) : null); scatter.setHot(r ? r.key : null); bubbles.setHot(r ? r.key : null); },
    onClick: (r) => app.selectCity(r.ref),
  });

  // --- scatter --------------------------------------------------------------------------------------------------
  const scBody = section(el, { title: "Growth vs output", note: `Each dot is an urban area: GDP per person (≈) across, population growth ${esc((n.growth_years || []).join("–"))} up, size = population. Drag a rectangle to select urban areas and outline them on the map.` });
  const scCtl = document.createElement("div");
  scCtl.className = "adv-row";
  scBody.appendChild(scCtl);
  let colorBy = "lq", allFuas = false;
  selectBox(scCtl, {
    label: "Colour", value: colorBy,
    options: [{ value: "lq", label: "Specialisation (chosen industry)" }, { value: "unemployment", label: "Unemployment" }, { value: "median_income", label: "Income" }, { value: "none", label: "None" }],
    onChange: (v) => { colorBy = v; drawScatter(); },
  });
  segmented(scCtl, { label: "Urban areas", value: "big", options: [{ value: "big", label: `${sizeLabel(URBAN_MIN)}+` }, { value: "all", label: "All" }], onChange: (v) => { allFuas = v === "all"; drawScatter(); } });
  const legendEl = document.createElement("div");
  const scatter = createScatter(scBody, {
    points: [], height: 300,
    x: { label: "GDP per person ≈", fmt: (v) => money(v), log: true },
    y: { label: "Population growth", fmt: (v) => fmtShort("signed", v) },
    size: { label: "Population", fmt: count3, max: 15, min: 2 },
    refY: [{ v: n.growth ?? 0, label: `NZ ${signedPct(n.growth)}` }],
    onHover: (p) => { link.hover(p ? rowsHighlight(fuas, [p.row]) : null); bubbles.setHot(p ? p.key : null); table.setHot(p ? p.key : null, false); },
    onClick: (p) => app.selectCity(p.row.ref),
    onBrush: (set) => {
      const sel = set ? rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(fuas, sel, { dim: true }) : specHighlight(), { frame: sel.length > 1 });
      bubbles.setSelected(set);
      brushInfo.innerHTML = sel.length ? brushSummary(sel) : "";
    },
  });
  scBody.appendChild(legendEl);
  const brushInfo = document.createElement("div");
  brushInfo.className = "adv-brushinfo";
  scBody.appendChild(brushInfo);
  function brushSummary(sel) {
    const pop = sel.reduce((a, r) => a + (r.v.population || 0), 0);
    const gdp = sel.reduce((a, r) => a + (r.v.gdp || 0), 0);
    return `<b>${sel.length}</b> urban areas selected · ${count3(pop)} people · ${moneyApprox(gdp)} GDP (${pct(gdp / n.gdp)} of New Zealand's) ${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>`;
  }
  brushInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) { scatter.setSelected(null); link.base(specHighlight()); bubbles.setSelected(null); brushInfo.innerHTML = ""; } });

  function drawScatter() {
    const list = rows.filter((r) => allFuas || (r.v.population || 0) >= URBAN_MIN);
    const cv = (r) => (colorBy === "lq" ? lq(r) : colorBy === "none" ? null : r.v[colorBy]);
    let color = null, legend = "";
    if (colorBy !== "none") {
      const dom = robustDomain(list.map(cv), 0.03, colorBy === "lq") || [0, 1];
      const spec = colorBy === "lq" ? { type: "seq", domain: [Math.max(0.2, dom[0]), Math.max(1.5, dom[1])], log: true, ramp: RAMPS.seq } : { type: "seq", domain: dom, ramp: colorBy === "unemployment" ? RAMPS.heat : RAMPS.gold };
      const cs = colorScale(spec);
      color = (c) => cs(c);
      const f = colorBy === "lq" ? (v) => `×${v.toFixed(1)}` : colorBy === "unemployment" ? (v) => pct(v) : money;
      legend = rampLegend({ ramp: spec.ramp, domain: spec.domain, fmt: f, log: spec.log, label: colorBy === "lq" ? `Specialisation in ${industryShort(industry, nation.industries[industry]).toLowerCase()}` : colorBy === "unemployment" ? "Unemployment" : "Median household income" });
    }
    const labels = [...list].sort((a, b) => (b.v.population || 0) - (a.v.population || 0)).slice(0, 8).map((r) => r.key);
    scatter.update({
      points: list.filter((r) => fin(r.v.gdp_pc) && fin(r.v.growth)).map((r) => ({ key: r.key, x: r.v.gdp_pc, y: r.v.growth, s: r.v.population, c: cv(r), label: r.name, sub: r.sub, row: r })),
      color, labels, colorLabel: colorBy === "none" ? null : colorBy === "lq" ? "LQ" : colorBy === "unemployment" ? "Unemployment" : "Income",
      colorFmt: colorBy === "lq" ? (v) => `×${(+v).toFixed(2)}` : colorBy === "unemployment" ? pct : dollars,
    });
    legendEl.innerHTML = legend;
  }

  let specTop = [];
  const specHighlight = () => (specTop.length ? rowsHighlight(fuas, specTop, { ringMax: 15 }) : null);
  function setIndustry(k) {
    industry = k;
    indSel.set(k);
    const list = big.filter((r) => fin(lq(r))).sort((a, b) => lq(b) - lq(a));
    specTop = list.slice(0, 10);
    const maxLq = Math.max(1, ...list.slice(0, 40).map((r) => lq(r)));
    specTable.setColumns([
      { key: "name", label: "Urban area", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
      { key: "share", label: "Share of jobs", value: (r) => ratio(r.ref.jobs?.[industry], r.ref.employed), text: (r) => pct(ratio(r.ref.jobs?.[industry], r.ref.employed)) },
      { key: "lq", label: "LQ", value: (r) => lq(r), text: (r) => (fin(lq(r)) ? `×${lq(r).toFixed(2)}` : "–"), bar: { max: maxLq, color: "rgba(74,134,214,.45)" } },
      { key: "workers", label: "Workers", value: (r) => r.ref.jobs?.[industry], text: (r) => count3(r.ref.jobs?.[industry]) },
    ], { key: "lq", dir: "desc" });
    specTable.setRows(list);
    const nz = ratio(n.jobs?.[k], n.employed);
    specInfo.innerHTML = `New Zealand: <b>${pct(nz)}</b> of employed residents (${count3(n.jobs?.[k])} people) work in ${esc(industryShort(k, nation.industries[k]).toLowerCase())}.`;
    if (!scatter.selected) link.base(specHighlight());
    indBars.setSelected(gdpKeyOf(k));
    drawScatter();
  }
  setIndustry(industry);

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["statsnz_regional_gdp", "statsnz_business_demography", "census23", "place_summaries", "statsnz_fua", "statsnz_concordance"], [
    "Stats NZ publishes GDP for regions only. An urban area's GDP (≈) is its share of each region's GDP, industry by industry, in proportion to the employees working there (Business Demography); owner-occupied housing follows population and taxes follow the industry total. It is an estimate, not a published figure. GDP is counted where people work and population where they live, so GDP per person runs high in job centres and low in commuter towns.",
    `GDP is ${esc(data.gdpVintage)}; population is the ${esc(data.vintage)}: per-person figures divide numbers about a year apart.`,
    "Jobs and specialisation are census counts of where workers live, so a commuter town's workers count in their own urban area, while GDP follows where businesses employ people.",
    "Tasman and Nelson, which Stats NZ publishes as one series, are split by employee counts (≈). The Chatham Islands have no published GDP.",
    "Census counts are randomly rounded to base 3; an urban area's counts are sums of rounded counts (≈).",
  ]));

  return {
    onMapHover(h) {
      const r = h.cell >= 0 ? fuas.rowAtCell(h.cell) : null;
      scatter.setHot(r ? r.key : null);
      specTable.setHot(r ? r.key : null);
    },
    onEscape() {
      if (scatter.selected) { scatter.setSelected(null); link.base(specHighlight()); bubbles.setSelected(null); brushInfo.innerHTML = ""; return true; }
      return false;
    },
  };
}
