// Knowledge advisor: degrees, internet access, the Science yield and the universities (wonders.json, optional and
// loaded on demand: the section says so until it is built).
import { esc, fin, ratio, colorScale, robustDomain, RAMPS } from "../core/util.js";
import { money, pct, int, count3, fmtShort } from "../core/fmt.js";
import { barList, histogram, rampLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, segmented, mapPicker, frameBtn, sourcesHtml, topBy } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { scienceLens } from "../core/lenses.js";
import { URBAN_MIN, sizeLabel } from "../core/size.js";
import { focusPoint, rpxScale } from "../core/frame.js";

const UNI_COLOR = "#4a86d6";

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const n = data.nat;
  const nation = app.data.nation;
  const { fuas, tas } = data.levels;
  const sci = nation.yields?.find((y) => y.key === "science");
  const nzSci = n.yields?.science;
  const nzShare = ratio(nzSci, n.employed);
  // A population-weighted mean of the TAs' published shares (≈: each share has its own denominator).
  const wavg = (k) => {
    if (!tas) return null;
    let a = 0, w = 0;
    for (const r of tas.rows) if (fin(r.v[k]) && fin(r.v.population)) { a += r.v[k] * r.v.population; w += r.v.population; }
    return w ? a / w : null;
  };
  const approx = (v) => (fin(v) ? `≈${pct(v)}` : "–");

  el.insertAdjacentHTML("beforeend", tiles([
    { label: "Science workers", value: count3(nzSci), sub: `${pct(nzShare)} of the employed`, color: sci?.color },
    { label: "Degree holders", value: approx(wavg("degree")), sub: "people 15+, bachelor's or higher" },
    { label: "Internet", value: approx(wavg("internet")), sub: "of households have access" },
  ]));

  // --- the map: degrees by default (the scatter's x axis), or the Science yield's share by urban area ------------
  const mapRow = document.createElement("div");
  mapRow.className = "adv-sec adv-mapsec";
  el.appendChild(mapRow);
  const hasLens = (id) => !!app.lensById?.get(id);
  const picker = mapPicker(ctx, mapRow, {
    value: hasLens("degree") ? "degree" : "science",
    options: [
      ...(hasLens("degree") ? [{ value: "degree", label: "Degrees", lens: () => "degree" }] : []),
      { value: "science", label: "Science jobs", lens: () => scienceLens(data) },
      ...(hasLens("internet") ? [{ value: "internet", label: "Internet", lens: () => "internet" }] : []),
      { value: "terrain", label: "Terrain", lens: () => null },
    ],
  });

  // --- science yield --------------------------------------------------------------------------------------------
  const sBody = section(el, { title: "The Science yield", note: `${esc(sci?.description || "Workers in professional, scientific and technical services and in information media and telecommunications.")} Urban areas of ${sizeLabel(URBAN_MIN)}+ people for the share ranking.` });
  const sHost = document.createElement("div");
  let mode = "share";
  segmented(sBody, { label: "Rank by", value: mode, options: [{ value: "share", label: "Share of jobs" }, { value: "abs", label: "Most workers" }], onChange: (v) => { mode = v; drawSci(); } });
  const sMap = document.createElement("button");
  sMap.type = "button";
  sMap.className = "adv-mini";
  sMap.textContent = "Colour the map by science jobs";
  sMap.addEventListener("click", () => picker.set("science"));
  sBody.querySelector(".adv-seg")?.after(sMap);
  sBody.appendChild(sHost);
  const share = (r) => ratio(r.v.y_science, r.v.employed);
  function drawSci() {
    sHost.innerHTML = "";
    const list = mode === "abs" ? topBy(fuas.rows, (r) => r.v.y_science, { n: 12 }) : topBy(fuas.rows, share, { n: 12, min: URBAN_MIN });
    barList(sHost, {
      rank: true, ariaLabel: "Science leaders",
      rows: list.map((x) => ({ key: x.r.key, label: x.r.name, sub: mode === "abs" ? pct(share(x.r)) : `×${(share(x.r) / nzShare).toFixed(2)} NZ`, value: x.v, text: mode === "abs" ? count3(x.v) : pct(x.v), color: sci?.color, row: x.r })),
      onHover: (r) => link.hover(r ? rowsHighlight(fuas, [r.row]) : null),
      onClick: (r) => fuas.focus(r.row),
    });
  }
  drawSci();

  // --- universities (wonders.json, lazy) -------------------------------------------------------------------------
  const uBody = section(el, { title: "Universities", kicker: "Wonders of learning" });
  uBody.innerHTML = `<p class="adv-loading">Reading the enrolment tables…</p>`;
  let uniBars = null, uniSources = [];
  const uniBubbles = ctx.bubbles("universities", {
    rMax: 16, minR: 3, alpha: 0.55,
    tip: (b) => `<b>${esc(b.it.name)}</b><br>${fin(b.it.metrics?.enrolment) ? `<b>${count3(b.it.metrics.enrolment)}</b> students enrolled${b.it.metrics.enrolment_year ? ` in ${b.it.metrics.enrolment_year}` : ""}` : "enrolment not published"}`,
    onHover: (b) => uniBars?.setHot(b ? b.key : null),
    onClick: (b) => uniFly(b.it),
  });
  const uniFly = (u) => { if (u && fin(u.x)) focusPoint(app, u.x, u.y, Math.min(app.cam.maxScale, rpxScale(app, 75), Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3))); };
  const uniReady = app.loadData("wonders").catch(() => null).then((won) => {
    if (!el.isConnected) return;
    const unis = (won?.wonders || []).filter((w) => w.rule === "university").map((w) => ({ ...w, key: w.id }));
    if (!unis.length) { uBody.innerHTML = `<p class="adv-empty">The universities come to the map in a later update.</p>`; return; }
    uniSources = won.sources?.includes("universities") ? ["universities"] : [];
    const rule = (won.rules || []).find((r) => r.id === "university");
    unis.sort((a, b) => (b.metrics?.enrolment ?? -1) - (a.metrics?.enrolment ?? -1));
    const tot = unis.reduce((a, u) => a + (fin(u.metrics?.enrolment) ? u.metrics.enrolment : 0), 0);
    const yr = unis.find((u) => u.metrics?.enrolment_year)?.metrics.enrolment_year;
    uBody.innerHTML = `${rule ? `<p class="adv-note adv-rule">${esc(rule.text)}</p>` : ""}`;
    uniBars = barList(uBody, {
      rank: true, ariaLabel: "Universities by enrolment",
      rows: unis.map((u) => {
        const city = u.fua ? fuas.byKey.get(u.fua)?.name : null;
        return { key: u.key, label: u.short || u.name, full: u.name, sub: city || u.region || "", value: u.metrics?.enrolment ?? null, text: fin(u.metrics?.enrolment) ? count3(u.metrics.enrolment) : "–", color: UNI_COLOR };
      }),
      onHover: (r) => {
        const u = r ? unis.find((x) => x.key === r.key) : null;
        link.hover(u && u.cell != null ? { cells: new Set([u.cell]), label: u.short || u.name } : null);
        uniBubbles.setHot(u ? u.key : null);
      },
      onClick: (r) => uniFly(unis.find((x) => x.key === r.key)),
    });
    uBody.insertAdjacentHTML("beforeend", `<p class="adv-note">${int(unis.length)} universities${tot ? ` · ${count3(tot)} students enrolled${yr ? ` during ${yr}` : ""}, all campuses and distance students` : ""}. Circles on the map: enrolment, at the main campus.</p>`);
    const vMax = Math.max(1, ...unis.map((u) => u.metrics?.enrolment || 0));
    uniBubbles.set(unis.filter((u) => fin(u.x) && fin(u.y)).map((u) => ({ key: u.key, x: u.x, y: u.y, value: fin(u.metrics?.enrolment) ? u.metrics.enrolment : vMax * 0.02, color: UNI_COLOR, it: u })), { vMax });
  });

  const baseCaveats = [
    "Science workers are counted where they live (2023 Census), not where they work, and cover whole industries (a law firm's receptionist counts; a hospital's researcher does not).",
    "The Science jobs map colours functional urban areas only (grey hexes are outside them).",
    "Census counts are randomly rounded to base 3; urban-area sums are ≈.",
  ];
  const uniCaveat = "Universities are ranked by students enrolled during the year at all campuses (Education Counts, rounded to the nearest 5): a student is counted once whatever their load. There is no open research-spending series by university.";
  if (!tas) {
    el.insertAdjacentHTML("beforeend", `<p class="adv-empty pad">The degree and internet charts need territorial-authority data, which comes in a later update.</p>`);
    const srcEl = el.appendChild(document.createElement("div"));
    uniReady.then(() => { srcEl.innerHTML = sourcesHtml(data, ["census23", ...uniSources], [...baseCaveats, ...(uniSources.length ? [uniCaveat] : [])]); });
    return {};
  }

  // --- degrees vs income ----------------------------------------------------------------------------------------
  const dBody = section(el, { title: "Degrees and income", note: "Each dot is a territorial authority: the share of people 15+ with a bachelor's degree or higher against median household income; colour = households with internet access. Drag to select; hover the map to find a place." });
  const lv = tas;
  const inDom = robustDomain(tas.rows.map((r) => r.v.internet), 0.02) || [0.8, 0.97];
  const inColor = colorScale({ type: "seq", domain: inDom, ramp: RAMPS.seq });
  const scatter = createScatter(dBody, {
    height: 300, points: [],
    x: { label: "People with a degree", fmt: (v) => fmtShort("pct", v) },
    y: { label: "Median household income", fmt: money, log: true },
    size: { label: "Population", fmt: count3, max: 14, min: 1.4 },
    color: (c) => inColor(c), colorLabel: "Internet", colorFmt: (v) => pct(v),
    onHover: (p) => link.hover(p ? rowsHighlight(lv, [p.row]) : null),
    onClick: (p) => lv.focus(p.row),
    onBrush: (set) => {
      const sel = set ? lv.rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(lv, sel, { dim: true }) : null, { frame: sel.length > 1 });
      selInfo.innerHTML = sel.length ? `<b>${int(sel.length)}</b> districts and cities · ${count3(sel.reduce((a, r) => a + (r.v.population || 0), 0))} people ${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>` : "";
    },
  });
  dBody.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.seq, domain: inDom, fmt: (v) => fmtShort("pct", v), label: "Households with internet access" }));
  const selInfo = document.createElement("div");
  selInfo.className = "adv-brushinfo";
  dBody.appendChild(selInfo);
  const clearSel = () => { scatter.setSelected(null); link.base(null); selInfo.innerHTML = ""; };
  selInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) clearSel(); });
  scatter.update({
    points: lv.rows.map((r) => ({ key: r.key, x: r.v.degree, y: r.v.income, s: r.v.population, c: r.v.internet, label: r.name, sub: r.sub, row: r })),
    labels: topBy(lv.rows, (r) => r.v.population, { n: 6 }).map((x) => x.r.key),
  });

  // --- internet -------------------------------------------------------------------------------------------------
  const bBody = section(el, { title: "Who is offline", note: "Territorial authorities by the share of households with internet access of any kind at home (census). Hover a bar to outline those districts and cities." });
  const bHost = document.createElement("div");
  bBody.appendChild(bHost);
  const inHist = histogram(bHost, {
    values: tas.rows.map((r) => ({ key: r.key, v: r.v.internet })), bins: 24, domain: [0.6, 1], height: 120,
    fmt: (v) => fmtShort("pct", v), unitLabel: "districts & cities", label: "Histogram of territorial authority internet access",
    colorOf: (_, t) => colorScale({ type: "seq", domain: [0, 1], ramp: RAMPS.seq })(t),
    onHover: (bin) => link.hover(bin ? rowsHighlight(tas, bin.keys.map((k) => tas.byKey.get(k)), { dim: true }) : null),
  });
  createTable(bBody, {
    caption: "Internet access by territorial authority", rank: true, maxHeight: 240, search: "Search districts and cities",
    rows: tas.rows.filter((r) => fin(r.v.internet)),
    columns: [
      { key: "name", label: "District or city", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
      { key: "population", label: "People", value: (r) => r.v.population, text: (r) => count3(r.v.population) },
      { key: "internet", label: "Internet", value: (r) => r.v.internet, text: (r) => pct(r.v.internet), bar: { max: 1, color: "rgba(74,134,214,.4)" } },
      { key: "degree", label: "Degrees", value: (r) => r.v.degree, text: (r) => pct(r.v.degree) },
    ],
    sort: { key: "internet", dir: "asc" },
    onHover: (r) => link.hover(r ? rowsHighlight(tas, [r]) : null),
    onClick: (r) => tas.focus(r),
  });

  const srcEl = el.appendChild(document.createElement("div"));
  const caveats = [
    ...baseCaveats,
    `Degrees and internet access are the shares Stats NZ publishes for each territorial authority (${esc(data.taVintage)}); the national tiles are population-weighted means of them (≈).`,
    "Degrees are a share of people 15+ who stated a qualification; internet access is a share of households that answered, and measures access, not speed.",
    ...(data.tasOffMap ? [`${int(data.tasOffMap)} territorial authorities are smaller than one hex, so selecting them outlines nothing on the map.`] : []),
  ];
  srcEl.innerHTML = sourcesHtml(data, ["census23", "place_summaries"], caveats);
  uniReady.then(() => { if (uniSources.length && el.isConnected) srcEl.innerHTML = sourcesHtml(data, ["census23", "place_summaries", ...uniSources], [...caveats, uniCaveat]); });

  return {
    onMapHover(h) {
      const c = h.cell >= 0 ? tas.rowAtCell(h.cell) : null;
      scatter.setHot(c ? c.key : null);
      inHist.setHot(c && fin(c.v.internet) ? inHist.binOf(c.v.internet)?.i ?? null : null);
    },
    onEscape() {
      if (scatter.selected) { clearSel(); return true; }
      return false;
    },
  };
}
