// People advisor: population, growth between the censuses, density, age and birthplace.
import { esc, fin, colorScale, robustDomain, RAMPS } from "../core/util.js";
import { pct, int, signedPct, count3, fmtShort, fmtValue } from "../core/fmt.js";
import { barList, histogram, rampLegend } from "../core/charts.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, segmented, mapPicker, frameBtn, sourcesHtml, topBy } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { growthLens } from "../core/lenses.js";
import { URBAN_MIN, sizeLabel } from "../core/size.js";

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const n = data.nat;
  const { regions, fuas, tas } = data.levels;
  const yrs = n.growth_years || data.nation.growth_years || [];

  el.insertAdjacentHTML("beforeend", tiles([
    { label: "Residents", value: count3(n.population), sub: data.vintage },
    { label: `Growth ${yrs.join("–")}`, value: signedPct(n.growth, 2), sub: "between the censuses" },
    { label: "Urban areas", value: int(fuas.rows.length), sub: tas ? `${int(tas.rows.length)} territorial authorities` : `${int(regions.rows.filter((r) => r.ranked).length)} regions` },
  ]));

  // --- the map: growth by default, so the map tells the same story as the first chart ---------------------------
  let gLevel = "fuas";
  const mapRow = document.createElement("div");
  mapRow.className = "adv-sec adv-mapsec";
  el.appendChild(mapRow);
  const lensOpt = (value, label, id) => (app.lensById?.get(id) ? [{ value, label, lens: () => id }] : []);
  const picker = mapPicker(ctx, mapRow, {
    value: "growth",
    options: [
      { value: "growth", label: "Growth", lens: () => growthLens(data, gLevel) },
      ...lensOpt("density", "Density", "density"), ...lensOpt("age", "Age", "age"), ...lensOpt("overseas_born", "Born overseas", "overseas_born"),
      { value: "terrain", label: "Terrain", lens: () => null },
    ],
  });

  // --- growth ---------------------------------------------------------------------------------------------------
  const gBody = section(el, { title: "Who is growing, who is shrinking", note: `Change in the census usually resident population ${esc(yrs.join("–"))}, both censuses counted on the same 2023 boundaries. Urban areas of ${sizeLabel(URBAN_MIN)}+ people; the Chatham Islands are not ranked among the regions.` });
  const gHost = document.createElement("div");
  segmented(gBody, { label: "Areas", value: gLevel, options: [{ value: "fuas", label: "Urban areas" }, { value: "regions", label: "Regions" }], onChange: (v) => { gLevel = v; drawGrowth(); if (picker.value === "growth") picker.refresh(); } });
  gBody.appendChild(gHost);
  function drawGrowth() {
    gHost.innerHTML = "";
    const lv = gLevel === "fuas" ? fuas : regions;
    const rows = lv.rows.filter((r) => r.ranked !== false);
    const min = gLevel === "fuas" ? URBAN_MIN : 0;
    const nTop = gLevel === "fuas" ? 8 : 5;
    const fast = topBy(rows, (r) => r.v.growth, { n: nTop, min });
    const slow = topBy(rows, (r) => r.v.growth, { n: nTop, min, asc: true });
    const max = Math.max(...[...fast, ...slow].map((x) => Math.abs(x.v)));
    const mk = (list) => list.map((x) => ({ key: x.r.key, label: x.r.name, sub: gLevel === "fuas" ? x.r.sub : "", value: x.v, text: signedPct(x.v), tone: x.v >= 0 ? "good" : "bad", row: x.r }));
    const opts = {
      diverging: true, max,
      onHover: (r) => link.hover(r ? rowsHighlight(lv, [r.row]) : null),
      onClick: (r) => lv.focus(r.row),
    };
    gHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Fastest growing</h4>`);
    barList(gHost, { ...opts, rows: mk(fast), ariaLabel: "Fastest growing" });
    gHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${slow.every((x) => x.v < 0) ? "Shrinking" : "Slowest growing"}</h4>`);
    barList(gHost, { ...opts, rows: mk(slow), ariaLabel: "Slowest growing" });
  }
  drawGrowth();

  const baseCaveats = [
    "The growth map colours functional urban areas by their own change; grey hexes are outside them. Switch the chart to Regions to colour every hex by its region.",
    `Growth compares the 2018 and 2023 census counts on the same boundaries (${esc(data.growthVintage)}), so no area is gained or lost between the years. Population estimates for later years are a different series.`,
    "Census counts are randomly rounded to base 3; an urban area's count is a sum of rounded counts (≈).",
  ];
  if (!tas) {
    el.insertAdjacentHTML("beforeend", `<p class="adv-empty pad">The density, age and birthplace charts need territorial-authority data, which comes in a later update.</p>`);
    el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["census23", "place_summaries", "statsnz_fua"], baseCaveats));
    return {};
  }

  // --- density --------------------------------------------------------------------------------------------------
  const dBody = section(el, { title: "How crowded", note: "Territorial authorities by residents per km² of land (log scale). Switch to <i>people</i> to weight each one by its population: most New Zealanders live in the dense tail. Hover a bar to see those districts and cities; click to keep them outlined." });
  const dCtl = document.createElement("div");
  dCtl.className = "adv-row";
  dBody.appendChild(dCtl);
  let weighted = false, pinnedBin = null;
  segmented(dCtl, { label: "Count", value: "tas", options: [{ value: "tas", label: "Districts & cities" }, { value: "people", label: "People" }], onChange: (v) => { weighted = v === "people"; drawHist(); } });
  if (app.lensById?.get("density")) {
    const dLens = document.createElement("button");
    dLens.type = "button";
    dLens.className = "adv-mini";
    dLens.textContent = "Colour the map by density";
    dLens.addEventListener("click", () => picker.set("density"));
    dCtl.appendChild(dLens);
  }
  const histHost = document.createElement("div");
  dBody.appendChild(histHost);
  const binInfo = document.createElement("div");
  binInfo.className = "adv-brushinfo";
  dBody.appendChild(binInfo);
  let hist = null;
  const landSum = tas.rows.reduce((a, r) => a + (r.v.land_km2 || 0), 0);
  const nzDensity = landSum > 0 ? tas.rows.reduce((a, r) => a + (r.v.population || 0), 0) / landSum : null;
  const tByKey = tas.byKey;
  const densRamp = RAMPS.heat;
  function drawHist() {
    histHost.innerHTML = "";
    const vals = tas.rows.map((r) => ({ key: r.key, v: r.v.density, w: r.v.population }));
    const dom = [0.3, 3000];
    hist = histogram(histHost, {
      values: vals, log: true, bins: 24, domain: dom, weighted, height: 130,
      fmt: (v) => fmtShort("float", v), unitLabel: "districts & cities", weightFmt: (w) => `${count3(w)} people`,
      label: "Histogram of territorial authority population density",
      colorOf: (_, t) => colorScale({ type: "seq", domain: [0, 1], ramp: densRamp })(t),
      markers: fin(nzDensity) ? [{ v: nzDensity, label: "New Zealand" }] : [],
      onHover: (bin) => link.hover(bin ? rowsHighlight(tas, bin.keys.map((k) => tByKey.get(k)), { dim: true }) : null),
      onClick: (bin) => {
        pinnedBin = pinnedBin === bin.i ? null : bin.i;
        const rows = pinnedBin != null ? bin.keys.map((k) => tByKey.get(k)) : [];
        link.base(rows.length ? rowsHighlight(tas, rows, { dim: true }) : null, { frame: rows.length > 1 });
        binInfo.innerHTML = rows.length ? `<b>${int(rows.length)}</b> districts and cities of ${fmtShort("float", bin.x0)}–${fmtShort("float", bin.x1)} people/km² · ${count3(rows.reduce((a, r) => a + (r.v.population || 0), 0))} people ${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>` : "";
      },
    });
  }
  binInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) { pinnedBin = null; link.base(null); binInfo.innerHTML = ""; } });
  drawHist();

  // --- age and birthplace ---------------------------------------------------------------------------------------
  const aBody = section(el, { title: "Age and birthplace", note: "Each dot is a territorial authority: median age across, share born overseas up, size = population, colour = density. Drag a rectangle to select some; they light up on the map. Hover the map to find one here." });
  const aCtl = document.createElement("div");
  aCtl.className = "adv-row";
  aBody.appendChild(aCtl);
  const mapBtns = [["age", "median age"], ["overseas_born", "born overseas"]].filter(([id]) => app.lensById?.get(id));
  if (mapBtns.length) aCtl.innerHTML = `<span class="adv-note">Colour the map by</span>${mapBtns.map(([id, label]) => `<button type="button" class="adv-mini" data-map="${id}">${label}</button>`).join("")}`;
  aCtl.addEventListener("click", (e) => { const v = e.target.closest("[data-map]")?.dataset.map; if (v) picker.set(v); });
  const dDom = robustDomain(tas.rows.map((r) => r.v.density), 0.02, true) || [1, 1000];
  const dColor = colorScale({ type: "seq", domain: dDom, log: true, ramp: RAMPS.heat });
  const big = topBy(tas.rows, (r) => r.v.population, { n: 6 }).map((x) => x.r.key);
  const medAge = medianOf(tas.rows, "median_age");
  const scatter = createScatter(aBody, {
    height: 310,
    points: tas.rows.map((r) => ({ key: r.key, x: r.v.median_age, y: r.v.overseas_born, s: r.v.population, c: r.v.density, label: r.name, sub: r.sub, row: r })),
    x: { label: "Median age", fmt: (v) => String(+v.toFixed(0)) },
    y: { label: "Born overseas", fmt: (v) => fmtShort("pct", v) },
    size: { label: "Population", fmt: count3, max: 14, min: 1.4 },
    color: (c) => dColor(c), colorLabel: "Density", colorFmt: (v) => `${fmtValue("float", v)} /km²`,
    labels: big,
    refX: fin(medAge) ? [{ v: medAge, label: "middle district" }] : [],
    onHover: (p) => link.hover(p ? rowsHighlight(tas, [p.row]) : null),
    onClick: (p) => tas.focus(p.row),
    onBrush: (set) => {
      const sel = set ? tas.rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(tas, sel, { dim: true }) : null, { frame: sel.length > 1 });
      selInfo.innerHTML = sel.length ? selSummary(sel) : "";
    },
  });
  aBody.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.heat, domain: dDom, log: true, fmt: (v) => fmtShort("float", v), label: "People per km²" }));
  const selInfo = document.createElement("div");
  selInfo.className = "adv-brushinfo";
  aBody.appendChild(selInfo);
  function selSummary(sel) {
    const pop = sel.reduce((a, r) => a + (r.v.population || 0), 0);
    const top = [...sel].sort((a, b) => (b.v.population || 0) - (a.v.population || 0)).slice(0, 5);
    return `<b>${int(sel.length)}</b> districts and cities · ${count3(pop)} people (${pct(pop / n.population)} of New Zealand)<br><span class="sub">Largest: ${top.map((r) => `${esc(r.name)}, ${esc(r.sub)}`).join(" · ")}</span> ${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>`;
  }
  selInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) { scatter.setSelected(null); link.base(null); selInfo.innerHTML = ""; } });

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["census23", "place_summaries", "statsnz_fua", "statsnz_boundaries"], [
    ...baseCaveats,
    `Territorial authority figures are the values Stats NZ publishes for each district and city (${esc(data.taVintage)}). Auckland is one TA.`,
    "A dot shows the TA's own published median age; the median of a group of TAs is not the average of their medians.",
    "Born overseas is a share of the people who stated a birthplace.",
    ...(data.tasOffMap ? [`${int(data.tasOffMap)} territorial authorities are smaller than one hex, so selecting them outlines nothing on the map.`] : []),
  ]));

  return {
    onMapHover(h) {
      const r = h.cell >= 0 ? tas.rowAtCell(h.cell) : null;
      scatter.setHot(r ? r.key : null);
      hist?.setHot(r ? hist.binOf(r.v.density)?.i ?? null : null);
    },
    onEscape() {
      if (scatter.selected || pinnedBin != null) {
        scatter.setSelected(null); pinnedBin = null; link.base(null); selInfo.innerHTML = ""; binInfo.innerHTML = "";
        return true;
      }
      return false;
    },
  };
}

function medianOf(rows, k) {
  const s = rows.map((r) => r.v[k]).filter(fin).sort((a, b) => a - b);
  return s.length ? s[Math.floor(s.length / 2)] : null;
}
