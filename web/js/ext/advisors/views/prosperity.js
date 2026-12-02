// Prosperity & Housing advisor: income against rent, deprivation, the rent share of income and unemployment.
// Medians are the values Stats NZ publishes for each area; none is averaged or recomputed (DECISIONS D5.9).
import { esc, fin, colorScale, RAMPS } from "../core/util.js";
import { money, dollars, pct, int, count3, fmtShort } from "../core/fmt.js";
import { barList, histogram, rampLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, segmented, lensButton, sourcesHtml, topBy, frameBtn } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { URBAN_MIN, sizeLabel } from "../core/size.js";

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const n = data.nat;
  const { regions, fuas, tas } = data.levels;
  const share = (rent, inc) => (fin(rent) && fin(inc) && inc > 0 ? (rent * 52) / inc : null);

  el.insertAdjacentHTML("beforeend", tiles([
    { label: "Median income", value: dollars(n.median_income), sub: "per household, per year" },
    { label: "Median rent", value: fin(n.median_rent) ? `${dollars(n.median_rent)}/wk` : "–", sub: fin(share(n.median_rent, n.median_income)) ? `${pct(share(n.median_rent, n.median_income), 0)} of the median income` : "per week" },
    { label: "Unemployment", value: pct(n.unemployment), sub: data.vintage },
  ]));

  // --- income vs rent -------------------------------------------------------------------------------------------
  const aBody = section(el, { title: "What rent costs", note: "Median weekly rent against median household income. The dashed lines mark a year's rent at 20%, 30% and 40% of the income: above them, rent takes more of a typical household's income. Drag a rectangle to select places; hover the map to find one here." });
  const aCtl = document.createElement("div");
  aCtl.className = "adv-row";
  aBody.appendChild(aCtl);
  let level = tas ? "tas" : "fuas";
  segmented(aCtl, {
    label: "Places", value: level,
    options: [...(tas ? [{ value: "tas", label: "Districts & cities" }] : []), { value: "fuas", label: "Urban areas" }, { value: "regions", label: "Regions" }],
    onChange: (v) => { level = v; drawAfford(); },
  });
  for (const [id, label] of [["income", "Income lens"], ["rent", "Rent lens"]]) {
    const b = lensButton(app, id, label);
    if (b) aCtl.appendChild(b);
  }
  const ratioDomain = [0.15, 0.4];
  const ratioColor = colorScale({ type: "seq", domain: ratioDomain, ramp: RAMPS.heat });
  const lv = () => data.levels[level];
  const inc = (r) => (level === "tas" ? r.v.income : r.v.median_income);
  const rent = (r) => (level === "tas" ? r.v.rent : r.v.median_rent);
  const ratioOf = (r) => share(rent(r), inc(r));
  const scatter = createScatter(aBody, {
    height: 310, points: [],
    x: { label: "Median household income (per year)", fmt: money, log: true },
    y: { label: "Median rent (per week)", fmt: (v) => dollars(v), log: true },
    size: { label: "Population", fmt: count3, max: 14, min: 1.4 },
    refLines: [{ k: 0.2 / 52, label: "20%" }, { k: 0.3 / 52, label: "30%" }, { k: 0.4 / 52, label: "40%" }],
    color: (c) => ratioColor(c), colorLabel: "Rent ÷ income", colorFmt: (v) => pct(+v, 0),
    onHover: (p) => { link.hover(p ? rowsHighlight(lv(), [p.row]) : null); affTable.setHot(p ? p.key : null, false); },
    onClick: (p) => lv().focus(p.row),
    onBrush: (set) => {
      const sel = set ? lv().rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(lv(), sel, { dim: true }) : null, { frame: sel.length > 1 });
      affTable.setSelected(set);
      selInfo.innerHTML = sel.length ? `<b>${int(sel.length)}</b> ${esc(lv().label.toLowerCase())} selected · ${count3(sel.reduce((a, r) => a + (r.v.population || 0), 0))} people ${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>` : "";
    },
  });
  aBody.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.heat, domain: ratioDomain, fmt: (v) => pct(v, 0), label: "Rent × 52 ÷ income" }));
  const selInfo = document.createElement("div");
  selInfo.className = "adv-brushinfo";
  aBody.appendChild(selInfo);
  const clearSel = () => { scatter.setSelected(null); affTable.setSelected(null); link.base(null); selInfo.innerHTML = ""; };
  selInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) clearSel(); });
  aBody.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Rent and income table</h4>`);
  const affTable = createTable(aBody, {
    caption: "Rent and income", rank: true, maxHeight: 260, rows: [], search: "Search places",
    columns: [
      { key: "name", label: "Place", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
      { key: "inc", label: "Income", value: inc, text: (r) => money(inc(r)) },
      { key: "rent", label: "Rent /wk", value: rent, text: (r) => dollars(rent(r)) },
      { key: "ratio", label: "Share", value: (r) => ratioOf(r), html: (r) => fin(ratioOf(r)) ? `<span class="dot" style="background:${ratioColor(ratioOf(r))}"></span>${pct(ratioOf(r), 0)}` : "–", title: "Median rent × 52 ÷ median household income" },
    ],
    sort: { key: "ratio", dir: "desc" },
    onHover: (r) => { link.hover(r ? rowsHighlight(lv(), [r]) : null); scatter.setHot(r ? r.key : null); },
    onClick: (r) => lv().focus(r),
  });
  function drawAfford() {
    clearSel();
    const rows = lv().rows.filter((r) => fin(ratioOf(r)));
    scatter.update({
      points: rows.map((r) => ({ key: r.key, x: inc(r), y: rent(r), s: r.v.population, c: ratioOf(r), label: r.name, sub: r.sub, row: r })),
      labels: topBy(rows, (r) => r.v.population, { n: 6 }).map((x) => x.r.key),
    });
    affTable.setRows(rows);
  }
  drawAfford();

  // --- deprivation (NZDep, by TA; only once tas.json carries it) --------------------------------------------------
  let depHist = null;
  const depRows = tas ? tas.rows.filter((r) => fin(r.v.deprivation)) : [];
  if (depRows.length) {
    const depField = tas.field("deprivation");
    const depLens = app.lensById?.get("deprivation");
    const pBody = section(el, { title: "Deprivation", note: `Territorial authorities by the NZDep2023 decile of their middle resident (University of Otago; ${esc(depField?.unit || "10 = most deprived")}). NZDep describes areas, not the people who live in them, and a decile is a rank, not an amount. Hover a bar to outline those districts and cities; the table lists them all, alphabetically.` });
    if (depLens?.note) pBody.insertAdjacentHTML("beforeend", `<p class="adv-callout adv-caveat">${esc(depLens.note)}</p>`);
    const pCtl = document.createElement("div");
    pCtl.className = "adv-row";
    pBody.appendChild(pCtl);
    const lb = lensButton(app, "deprivation", "Deprivation lens");
    if (lb) pCtl.appendChild(lb);
    const vals = depRows.map((r) => r.v.deprivation);
    const lo = Math.min(...vals), hi = Math.max(...vals);
    depHist = histogram(pBody, {
      values: depRows.map((r) => ({ key: r.key, v: r.v.deprivation, w: r.v.population })), bins: 10, domain: [Math.min(0.5, lo - 0.5), Math.max(10.5, hi + 0.5)], height: 120,
      fmt: (v) => String(Math.round(v)), unitLabel: "districts & cities", label: "Histogram of territorial authority NZDep2023 deciles",
      colorOf: (_, t) => colorScale({ type: "seq", domain: [0, 1], ramp: RAMPS.heat })(t),
      onHover: (bin) => link.hover(bin ? rowsHighlight(tas, bin.keys.map((k) => tas.byKey.get(k)), { dim: true }) : null),
    });
    const depTable = createTable(pBody, {
      caption: "Deprivation by territorial authority", rank: false, maxHeight: 240, rows: depRows, search: "Search districts and cities",
      columns: [
        { key: "name", label: "District or city", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
        { key: "population", label: "People", value: (r) => r.v.population, text: (r) => count3(r.v.population) },
        { key: "deprivation", label: "NZDep decile", value: (r) => r.v.deprivation, text: (r) => String(Math.round(r.v.deprivation)), bar: { max: 10, color: "rgba(232,119,74,.4)" } },
        { key: "income", label: "Income", value: (r) => r.v.income, text: (r) => money(r.v.income) },
      ],
      sort: { key: "name", dir: "asc" }, // alphabetical by default: not a league table of deprived places
      onHover: (r) => link.hover(r ? rowsHighlight(tas, [r]) : null),
      onClick: (r) => tas.focus(r),
    });
    ctx.cleanup(() => depTable.destroy());
  }

  // --- rent share -----------------------------------------------------------------------------------------------
  const rBody = section(el, { title: "Rent and income by urban area", note: `Median weekly rent × 52 ÷ median household income, for urban areas of ${sizeLabel(URBAN_MIN)}+ people. A ratio of two medians: renters usually earn less than the median household, so their real share is higher.` });
  const rentRows = (list) => list.map((x) => ({ key: x.r.key, label: x.r.name, sub: `${dollars(x.r.v.median_rent)}/wk`, value: x.v, text: pct(x.v), row: x.r }));
  const rOpts = { onHover: (r) => link.hover(r ? rowsHighlight(fuas, [r.row]) : null), onClick: (r) => fuas.focus(r.row) };
  const hi = topBy(fuas.rows, (r) => r.v.rent_share, { n: 8, min: URBAN_MIN });
  const lo = topBy(fuas.rows, (r) => r.v.rent_share, { n: 5, min: URBAN_MIN, asc: true });
  if (hi.length) {
    const rmax = Math.max(...hi.map((x) => x.v));
    rBody.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Heaviest</h4>`);
    barList(rBody, { ...rOpts, rows: rentRows(hi), max: rmax, ariaLabel: "Highest rent share of income" });
    rBody.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Lightest</h4>`);
    barList(rBody, { ...rOpts, rows: rentRows(lo), max: rmax, ariaLabel: "Lowest rent share of income" });
  } else rBody.insertAdjacentHTML("beforeend", `<p class="adv-empty">No urban area has both medians published.</p>`);

  // --- unemployment ---------------------------------------------------------------------------------------------
  const uBody = section(el, { title: "Unemployment", note: `Unemployed ÷ labour force, census usual residents 15+ (${esc(data.vintage)}). Urban areas of ${sizeLabel(URBAN_MIN)}+ people; the Chatham Islands are not ranked among the regions.` });
  const uHost = document.createElement("div");
  let uLevel = "regions";
  segmented(uBody, { label: "Areas", value: uLevel, options: [{ value: "regions", label: "Regions" }, { value: "fuas", label: "Urban areas" }], onChange: (v) => { uLevel = v; drawU(); } });
  uBody.appendChild(uHost);
  function drawU() {
    uHost.innerHTML = "";
    const lvU = uLevel === "regions" ? regions : fuas;
    const rows = lvU.rows.filter((r) => r.ranked !== false);
    const min = uLevel === "regions" ? 0 : URBAN_MIN;
    const k = uLevel === "regions" ? 5 : 8;
    const high = topBy(rows, (r) => r.v.unemployment, { n: k, min });
    const low = topBy(rows, (r) => r.v.unemployment, { n: k, min, asc: true });
    const max = Math.max(...high.map((x) => x.v));
    const mk = (list) => list.map((x) => ({ key: x.r.key, label: x.r.name, sub: uLevel === "fuas" ? x.r.sub : "", value: x.v, text: pct(x.v), tone: x.v > n.unemployment * 1.03 ? "bad" : x.v < n.unemployment * 0.97 ? "good" : null, row: x.r }));
    const o = { max, onHover: (r) => link.hover(r ? rowsHighlight(lvU, [r.row]) : null), onClick: (r) => lvU.focus(r.row) };
    uHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Highest</h4>`);
    barList(uHost, { ...o, rows: mk(high) });
    uHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Lowest</h4>`);
    barList(uHost, { ...o, rows: mk(low) });
  }
  drawU();

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["place_summaries", "census23"], [
    `Incomes and rents are the medians Stats NZ publishes for each area (${esc(data.vintage)}): an urban area's are those of its main urban core. Where none is published the value is blank; medians are never averaged or recomputed.`,
    "Rents are what renting households told the census they pay each week, not the market rents of new tenancies (MBIE bond data).",
    "Rent ÷ income compares two medians from different households; it is a rough guide, not the share of renters under pressure.",
    "Census counts are randomly rounded to base 3, so small areas' rates are noisy.",
    "Home values have no open source at this level in this version, so they are not shown.",
    ...(depRows.length ? ["NZDep is an area index (University of Otago): it ranks areas, not people."] : []),
    ...(data.tasOffMap ? [`${int(data.tasOffMap)} territorial authorities are smaller than one hex, so selecting them outlines nothing on the map.`] : []),
  ]));

  return {
    onMapHover(h) {
      const l = lv();
      const r = h.cell >= 0 ? l.rowAtCell(h.cell) : null;
      scatter.setHot(r ? r.key : null);
      affTable.setHot(r ? r.key : null);
      if (depHist && tas) {
        const c = h.cell >= 0 ? tas.rowAtCell(h.cell) : null;
        depHist.setHot(c && fin(c.v.deprivation) ? depHist.binOf(c.v.deprivation)?.i ?? null : null);
      }
    },
    onEscape() {
      if (scatter.selected) { clearSel(); return true; }
      return false;
    },
  };
}
