// Culture advisor ("Keeper of Wonders"): wonders by published rule (wonders.json: national parks, Great Walks,
// universities, heritage places), faith and wellbeing (the religion lenses and tas.json columns, with their caveats in
// full), and hazards (disasters.json: GeoNet earthquakes and volcanoes, ICNZ insured losses with attribution, NEMA
// declared states of emergency).
// Every file here is optional: a section whose file is not built yet says so.
import { esc, fin, el as mk, colorScale } from "../core/util.js";
import { int, pct, money, count3 } from "../core/fmt.js";
import { barList, shareBar } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, segmented, mapPicker, sourcesHtml } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { frameBox, focusPoint, rpxScale } from "../core/frame.js";
import { maoriCaveatHtml, noteWithoutCaveat } from "../../../ui/lenses.js";

const KIND = {
  natural: { label: "Nature", color: "#6aa84f" },
  recreation: { label: "Great Walks", color: "#3f9c82" },
  university: { label: "Universities", color: "#4a86d6" },
  landmark: { label: "Heritage", color: "#e0b54c" },
};
const RULE_TITLE = { national_park: "National parks", great_walk: "Great Walks", university: "Universities", heritage: "Heritage places" };
const ALERT_COLOR = ["#6aa84f", "#e0b54c", "#e8774a", "#cf4a3a", "#9e1f2b", "#5e0f18"]; // volcanic alert levels 0..5

export async function mount(ctx) {
  const { app, data, el, link } = ctx;
  const disastersP = app.loadData("disasters").catch(() => null); // lazy: only this advisor needs it
  const won = await app.loadData("wonders").catch(() => null);
  const { regions: rgLevel, tas } = data.levels;
  const lensRel = app.lensById?.get("religion"), lensLargest = app.lensById?.get("largest_religion");
  const lensWell = app.lensById?.get("wellbeing"), lensQuakes = app.lensById?.get("quakes");

  // --- headline -------------------------------------------------------------------------------------------------
  const wonders = (won?.wonders || []).map((w) => ({ ...w, key: w.id }));
  const byRule = (id) => wonders.filter((w) => w.rule === id).length;
  let religious = null;
  if (tas) {
    let a = 0, p = 0;
    for (const r of tas.rows) if (fin(r.v.religion) && fin(r.v.population)) { a += r.v.religion * r.v.population; p += r.v.population; }
    religious = p ? a / p : null;
  }
  const tileEl = mk("div");
  el.appendChild(tileEl);
  const drawTiles = (dis) => {
    const nq = dis?.quakes?.by_year?.reduce((a, y) => a + (y.count || 0), 0);
    tileEl.innerHTML = tiles([
      { label: "Wonders", value: won ? int(wonders.length) : "–", sub: won ? `${byRule("national_park")} parks · ${byRule("great_walk")} Great Walks · ${byRule("university")} universities · ${byRule("heritage")} heritage` : "coming in a later update" },
      { label: "National parks", value: fin(won?.national?.park_area_km2) ? `${count3(won.national.park_area_km2)} km²` : "–", sub: fin(won?.national?.national_parks) ? `${int(won.national.national_parks)} parks` : "" },
      fin(nq)
        ? { label: "Earthquakes M5+", value: int(nq), sub: `since ${esc((dis.quakes.window || [])[0]?.slice(0, 4) || "2000")} (GeoNet)` }
        : { label: "With a religion ≈", value: fin(religious) ? pct(religious, 0) : "–", sub: "of people who answered (2023 Census)" },
    ]);
  };
  drawTiles(null);

  // --- map colour -----------------------------------------------------------------------------------------------
  const mapRow = mk("div", "adv-sec adv-mapsec");
  el.appendChild(mapRow);
  const picker = mapPicker(ctx, mapRow, {
    value: "terrain",
    options: [
      { value: "terrain", label: "Terrain", lens: () => null },
      ...(lensRel ? [{ value: "religion", label: "Religion", lens: () => "religion" }] : []),
      ...(lensLargest ? [{ value: "largest", label: lensLargest.name, lens: () => "largest_religion" }] : []),
      ...(lensWell ? [{ value: "well", label: lensWell.name, lens: () => "wellbeing" }] : []),
      ...(lensQuakes ? [{ value: "quakes", label: "Earthquakes", lens: () => "quakes" }] : []),
    ],
  });

  // --- wonders --------------------------------------------------------------------------------------------------
  let wonderBars = [];
  const bubbles = ctx.bubbles("wonders", {
    rMax: 9, minR: 9, alpha: 0.28,
    tip: (b) => `<b>${esc(b.it.name)}</b><br>${esc(RULE_TITLE[b.it.rule] || b.it.kind)}${b.it.curated ? "" : ` #${b.it.rank}`} · ${esc(metricText(b.it))}${b.it.curated ? `<br><span class="sub">hand-picked, listed alphabetically, not ranked</span>` : ""}`,
    onHover: (b) => { for (const w of wonderBars) w.setHot(b ? b.key : null); },
    onClick: (b) => flyTo(b.it),
  });
  if (won && wonders.length) {
    const wBody = section(el, { title: "Wonders", kicker: "Each chosen by a published rule", note: "Hover a wonder to find it on the map; click to fly there. National parks are ranked by area, Great Walks by bednights, universities by enrolment; heritage places are a hand-picked list." });
    let kind = "all";
    segmented(wBody, {
      label: "Kind", value: kind,
      options: [{ value: "all", label: "All" }, ...Object.entries(KIND).filter(([k]) => wonders.some((w) => w.kind === k)).map(([k, v]) => ({ value: k, label: v.label }))],
      onChange: (v) => { kind = v; drawWonders(); },
    });
    const wHost = mk("div");
    wBody.appendChild(wHost);
    function drawWonders() {
      wHost.innerHTML = "";
      wonderBars = [];
      const vis = wonders.filter((w) => kind === "all" || w.kind === kind);
      for (const rule of won.rules || []) {
        const list = vis.filter((w) => w.rule === rule.id);
        if (!list.length) continue;
        wHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${esc(RULE_TITLE[rule.id] || rule.id)}</h4><p class="adv-note adv-rule">${esc(rule.text)}</p>`);
        const host = mk("div");
        wHost.appendChild(host);
        wonderBars.push(barList(host, {
          rank: !rule.curated, compact: true, ariaLabel: RULE_TITLE[rule.id] || rule.id,
          rows: list.map((w) => ({ key: w.key, label: w.short || w.name, full: w.name, sub: w.region, value: metricValue(w), text: metricText(w), color: KIND[w.kind]?.color })),
          onHover: (r) => {
            const w = r ? wonders.find((x) => x.key === r.key) : null;
            link.hover(w ? { cells: new Set(w.cells && w.cells.length ? w.cells : w.cell != null ? [w.cell] : []), label: w.short || w.name } : null);
            bubbles.setHot(w ? w.key : null);
          },
          onClick: (r) => flyTo(wonders.find((x) => x.key === r.key)),
        }));
      }
      bubbles.set(vis.filter((w) => fin(w.x) && fin(w.y)).map((w) => ({ key: w.key, x: w.x, y: w.y, value: 1, color: KIND[w.kind]?.color || "#ccc", it: w })), { vMax: 1 });
    }
    drawWonders();
    wBody.insertAdjacentHTML("beforeend", `<p class="adv-note">Map markers: ${Object.values(KIND).map((k) => `<i class="dot" style="background:${k.color}"></i>${esc(k.label.toLowerCase())}`).join(" · ")}.</p>`);
  } else el.insertAdjacentHTML("beforeend", `<p class="adv-empty pad">National parks, Great Walks, universities and heritage places come to the map in a later update.</p>`);
  function flyTo(w) {
    if (!w) return;
    if (w.cells && w.cells.length > 2) {
      const b = app.highlightBounds({ cells: new Set(w.cells) });
      if (b) return frameBox(app, b, { pad: 60, maxScale: rpxScale(app, 75) });
    }
    focusPoint(app, w.x, w.y, Math.min(app.cam.maxScale, rpxScale(app, 75), Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3.2)));
  }

  // --- faith ----------------------------------------------------------------------------------------------------
  let faithRegions = null;
  // The two religion lenses' notes without the Māori data caveat (shown on its own), each sentence once: both end
  // with the same random-rounding caveat.
  const faithNote = (() => {
    const seen = new Set(), out = [];
    for (const n of [noteWithoutCaveat(lensLargest), noteWithoutCaveat(lensRel)]) {
      for (const sent of n.match(/[^.]+(?:\.(?=\s|$)|$)/g) || []) {
        const t = sent.trim();
        if (t && !seen.has(t)) { seen.add(t); out.push(t); }
      }
    }
    return out.join(" ");
  })();
  const relCats = lensLargest?.categories || [];
  if (tas && (lensRel || lensLargest)) {
    const fBody = section(el, { title: "Faith", kicker: "2023 Census" });
    // The largest-faith lens carries the Māori data caveat (Māori religions are one of its categories): shown in full,
    // in its own box; the rest of the two lenses' notes are merged into one, each sentence once.
    fBody.insertAdjacentHTML("beforeend", maoriCaveatHtml(lensLargest, "adv-callout adv-caveat adv-maori")
      + (faithNote ? `<p class="adv-callout adv-caveat">${esc(faithNote)}</p>` : ""));
    if (relCats.length) {
      const catByName = new Map(relCats.map((c) => [c.name, c]));
      const popBy = new Map();
      for (const r of tas.rows) {
        const c = catByName.get(r.v.largest_religion);
        if (c && fin(r.v.population)) popBy.set(c.id, (popBy.get(c.id) || 0) + r.v.population);
      }
      fBody.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Residents of districts and cities by their largest non-Christian faith</h4>`);
      const catRows = (id) => tas.rows.filter((r) => catByName.get(r.v.largest_religion)?.id === id);
      shareBar(fBody, {
        parts: relCats.map((c) => ({ key: c.id, label: c.name, value: popBy.get(c.id) || 0, color: c.color, text: `${count3(popBy.get(c.id) || 0)} people` })),
        onHover: (p) => link.hover(p ? rowsHighlight(tas, catRows(p.key), { dim: true, label: p.label }) : null),
        onClick: () => { if (lensLargest) picker.set("largest"); },
      });
      fBody.insertAdjacentHTML("beforeend", `<p class="adv-note">Christian is the largest affiliation in every district and city, so this shows the next one, often well under 1% of residents. Click to colour the map by it.</p>`);
    }
    const relRows = rgLevel.rows.filter((r) => r.ranked && fin(r.v.religion));
    if (relRows.length) {
      let order = "most";
      const sRow = mk("div", "adv-row");
      fBody.appendChild(sRow);
      sRow.insertAdjacentHTML("beforeend", `<span class="adv-note" style="margin:0">Regions by share with a religion ≈</span>`);
      segmented(sRow, { label: "Order", value: order, options: [{ value: "most", label: "Most" }, { value: "fewest", label: "Fewest" }], onChange: (v) => { order = v; drawFaith(); } });
      const sHost = mk("div");
      fBody.appendChild(sHost);
      const fColor = colorScale({ type: "seq", domain: [0.2, 0.7], ramp: lensRel?.ramp });
      function drawFaith() {
        sHost.innerHTML = "";
        const list = [...relRows].sort((a, b) => (order === "most" ? b.v.religion - a.v.religion : a.v.religion - b.v.religion)).slice(0, 8);
        faithRegions = barList(sHost, {
          rank: true, compact: true, max: 1, ariaLabel: "Regions by share with a religion",
          rows: list.map((r) => ({ key: r.key, label: r.name, value: r.v.religion, text: pct(r.v.religion, 0), color: fColor(r.v.religion) })),
          onHover: (x) => link.hover(x ? rowsHighlight(rgLevel, [rgLevel.byKey.get(x.key)], { dim: true }) : null),
          onClick: (x) => { if (lensRel) picker.set("religion"); rgLevel.focus(rgLevel.byKey.get(x.key)); },
        });
      }
      drawFaith();
      fBody.insertAdjacentHTML("beforeend", `<p class="adv-note">Region figures are population-weighted means of their districts' and cities' shares (≈), of people who answered the religion question.</p>`);
    }
  }

  // --- wellbeing (a regional survey lens, if built) -------------------------------------------------------------
  let wellBars = null;
  if (lensWell) {
    const wb = section(el, { title: "Wellbeing", kicker: "NZ Health Survey" });
    wb.insertAdjacentHTML("beforeend", `<p class="adv-callout adv-caveat">${esc(lensWell.note || "")}</p><p class="adv-note">${esc(lensWell.description || "")}</p>`);
    const cells = data.regionCells;
    const valOf = (r) => { const c = cells.get(r.ref)?.[0]; return c != null ? lensWell.values?.[c] ?? null : null; };
    const list = rgLevel.rows.filter((r) => r.ranked && fin(valOf(r))).sort((a, b) => valOf(b) - valOf(a));
    if (list.length) {
      const max = Math.max(...list.map(valOf));
      wellBars = barList(wb, {
        compact: true, max, ariaLabel: `Regions by ${lensWell.name}`,
        rows: list.map((r) => ({ key: r.key, label: r.name, value: valOf(r), text: lensWell.format === "pct" ? pct(valOf(r)) : valOf(r).toFixed(1) })),
        onHover: (x) => link.hover(x ? rowsHighlight(rgLevel, [rgLevel.byKey.get(x.key)], { dim: true }) : null),
        onClick: (x) => { picker.set("well"); rgLevel.focus(rgLevel.byKey.get(x.key)); },
      });
    }
  }

  // --- hazards (lazy) -------------------------------------------------------------------------------------------
  const dSec = section(el, { title: "Earthquakes and volcanoes", kicker: "GeoNet" });
  dSec.innerHTML = `<p class="adv-loading">Reading the hazard records…</p>`;
  const srcEl = mk("div");
  el.appendChild(srcEl);
  const drawSources = (dis) => {
    srcEl.innerHTML = sourcesHtml(data, [...(won?.sources || []), "census23", ...(dis?.sources || [])], [
      ...(lensLargest?.maori_caveat ? [`Faith: ${esc(lensLargest.maori_caveat)}`] : []),
      ...(faithNote ? [`Faith: ${esc(faithNote)}`] : []),
      ...(lensWell?.note ? [`Wellbeing: ${esc(lensWell.note)}`] : []),
      "Census religion is what residents told the census about their own affiliation, not attendance or belief.",
      "Earthquakes are GeoNet events of magnitude 5 or more: epicentres, not damage or shaking. Offshore epicentres beyond the regions' coastal waters count nationally only.",
      ...(dis?.events ? ["Insurance Council of New Zealand costs are insured losses for the whole country, not total economic losses, and are never split by region. Event names and places are as ICNZ and NEMA publish them, so some lack macrons (Whakatane, Taupo)."] : []),
      ...(dis?.emergencies?.length ? ["States of emergency are declarations under the Civil Defence Emergency Management Act 2002 as NEMA lists them: a count of declarations, not of damage. One event can bring several local declarations."] : []),
      "National parks are ranked by area, Great Walks by bednights (bednights are not walkers), universities by enrolment where it is published. Heritage places are an editorial choice and never include wāhi tapu.",
    ]);
  };
  drawSources(null);
  let dRegion = null, dTa = null, dEm = null;
  // The hazard records arrive after the rest of the dashboard is up (the view may be gone by then).
  disastersP.then((dis) => {
    if (!active()) return;
    if (!dis) dSec.innerHTML = `<p class="adv-empty">Earthquakes and volcanoes (GeoNet) come to the map in a later update.</p>`;
    else drawHazards(dis);
    drawTiles(dis);
    drawSources(dis);
  });

  function drawHazards(D) {
    dSec.innerHTML = "";
    const q = D.quakes || {};
    if (q.rule) dSec.insertAdjacentHTML("beforeend", `<p class="adv-note adv-rule">${esc(q.rule)}</p>`);
    // By year.
    const years = (q.by_year || []).map((y) => ({ year: y.year, events: y.count || 0 }));
    if (years.length) {
      dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Magnitude ${esc(String(q.min_magnitude ?? 5))}+ earthquakes per year, ${years[0].year}–${years[years.length - 1].year}</h4>`);
      dSec.appendChild(columnChart(years, (y) => y.events, (y) => `${y.year}: ${y.events} earthquakes`));
    }
    // The largest.
    const largest = q.largest || [];
    const hist = q.historic?.largest || [];
    if (largest.length) {
      dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">The largest</h4>`);
      const lNote = mk("p", "adv-note adv-rule");
      let lTable = null;
      if (hist.length) {
        segmented(dSec, {
          label: "Since", value: "recent",
          options: [{ value: "recent", label: `Since ${String((q.window || [])[0] || "2000").slice(0, 4)}` }, { value: "historic", label: `Since ${String(q.historic.start || "1900").slice(0, 4)}` }],
          onChange: (v) => { lTable.setRows(v === "historic" ? hist : largest); lNote.textContent = v === "historic" ? q.historic.rule || "" : q.largest_rule || ""; },
        });
      }
      lNote.textContent = q.largest_rule || "";
      dSec.appendChild(lNote);
      lTable = createTable(dSec, {
        caption: "Largest earthquakes", maxHeight: 220, rowKey: (r) => r.id, rows: largest,
        columns: [
          { key: "date", label: "Date", align: "l", width: "78px", value: (r) => r.date, text: (r) => r.date || "–" },
          { key: "magnitude", label: "M", width: "40px", value: (r) => r.magnitude, text: (r) => (fin(r.magnitude) ? r.magnitude.toFixed(1) : "–"), tip: (r) => (r.mag_type ? `Magnitude type ${r.mag_type}` : "") },
          { key: "name", label: "Where", align: "l", width: "minmax(0,1.8fr)", value: (r) => r.name, text: (r) => r.name || "–" },
          { key: "depth", label: "Depth", hideBelow: 380, value: (r) => r.depth_km, text: (r) => (fin(r.depth_km) ? `${int(r.depth_km)} km` : "–") },
        ],
        sort: { key: "magnitude", dir: "desc" },
        onHover: (r) => {
          if (!r) return link.hover(null);
          const i = r.region ? rgLevel.byKey.get(r.region)?.ref : null;
          link.hover(i != null ? { regions: new Set([i]), dimOthers: true, label: r.name || r.date } : null);
        },
        onClick: (r) => { if (fin(r.x) && fin(r.y)) focusPoint(app, r.x, r.y, Math.min(app.cam.maxScale, rpxScale(app, 30))); },
      });
    }
    // By region.
    const regs = Object.entries(q.regions || {}).map(([abbr, x]) => ({ key: abbr, row: rgLevel.byKey.get(abbr), name: rgLevel.byKey.get(abbr)?.name || abbr, count: x.count ?? null, max: x.max_magnitude ?? null }));
    if (regs.length) {
      dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">By region</h4>`);
      dRegion = createTable(dSec, {
        caption: "Earthquakes by region", rank: true, maxHeight: 240, search: "Search regions", rows: regs,
        columns: [
          { key: "name", label: "Region", align: "l", width: "minmax(0,1.4fr)", value: (r) => r.name, text: (r) => r.name },
          { key: "count", label: "M5+", value: (r) => r.count, text: (r) => (fin(r.count) ? int(r.count) : "–"), bar: { max: Math.max(...regs.map((r) => r.count || 0), 1), color: "rgba(207,106,74,.3)" } },
          { key: "max", label: "Largest", value: (r) => r.max, text: (r) => (fin(r.max) ? `M${r.max.toFixed(1)}` : "–") },
        ],
        sort: { key: "count", dir: "desc" },
        onHover: (r) => link.hover(r?.row ? rowsHighlight(rgLevel, [r.row], { dim: true }) : null),
        onClick: (r) => { if (r.row) rgLevel.focus(r.row); },
      });
    }
    // By territorial authority.
    const tcols = q.tas?.columns || [];
    const ti = Object.fromEntries(tcols.map((k, j) => [k, j]));
    if (tas && q.tas?.rows?.length) {
      const rows = q.tas.rows.map((x) => ({ ...tas.byKey.get(x[ti.code]), dx: x })).filter((r) => r.key && fin(r.dx[ti.count]) && r.dx[ti.count] > 0);
      if (rows.length) {
        dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Districts and cities with the most</h4>`);
        dTa = createTable(dSec, {
          caption: "Earthquakes by territorial authority", rank: true, maxHeight: 240, search: "Search districts and cities", rows,
          columns: [
            { key: "name", label: "District or city", align: "l", width: "minmax(0,1.6fr)", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
            { key: "count", label: "M5+", value: (r) => r.dx[ti.count], text: (r) => int(r.dx[ti.count]), bar: { max: Math.max(...rows.map((r) => r.dx[ti.count] || 0), 1), color: "rgba(207,106,74,.3)" } },
            { key: "last", label: "Last", align: "l", width: "78px", value: (r) => r.dx[ti.last_date], text: (r) => r.dx[ti.last_date] || "–" },
          ],
          sort: { key: "count", dir: "desc" },
          onHover: (r) => link.hover(r ? rowsHighlight(tas, [tas.byKey.get(r.key)]) : null),
          onClick: (r) => tas.focus(tas.byKey.get(r.key)),
        });
      }
    }
    // Volcanoes.
    const vol = D.volcanoes || [];
    if (vol.length) {
      dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Volcanic alert levels${D.vintage?.volcanoes ? ` <span class="sub">${esc(D.vintage.volcanoes)}</span>` : ""}</h4>`);
      barList(dSec, {
        compact: true, max: 5, ariaLabel: "Volcanic alert levels",
        rows: [...vol].sort((a, b) => (b.level ?? -1) - (a.level ?? -1)).map((v) => ({ key: v.id, label: v.name, value: Math.max(0.15, v.level ?? 0), text: `Level ${v.level ?? "–"}`, sub: v.activity || "", color: ALERT_COLOR[v.level] || "#9a9aa8" })),
        onHover: (r) => { const v = r ? vol.find((x) => x.id === r.key) : null; link.hover(v && v.cell != null ? { cells: new Set([v.cell]), label: v.name } : null); },
        onClick: (r) => { const v = vol.find((x) => x.id === r.key); if (v && fin(v.x)) focusPoint(app, v.x, v.y, Math.min(app.cam.maxScale, rpxScale(app, 40))); },
      });
    }
    // ICNZ insured losses (national only, never split by region; attribution as the licence asks).
    const ev = D.events;
    if (ev?.national) {
      const cpi = fin(ev.national.cost_nzd_cpi);
      dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Insured losses from natural disasters, ${esc((ev.years || []).join("–"))}</h4>
        <p class="adv-note">${int(ev.national.events)} events · ${money(cpi ? ev.national.cost_nzd_cpi : ev.national.cost_nzd)} of insured losses${cpi ? " in today's dollars (adjusted for inflation by ICNZ)" : ""}. Data: <a href="${esc(ev.url || "#")}" target="_blank" rel="noopener">${esc(ev.attribution || "Insurance Council of New Zealand")}</a>${ev.as_of ? `, as of ${esc(ev.as_of)}` : ""}.</p>
        ${(ev.national.costliest || []).length ? `<h4 class="adv-h4">The costliest <span class="sub">insured losses${cpi ? ", inflation-adjusted" : ""}</span></h4><ol class="adv-olist">${ev.national.costliest.map((e) => `<li><b>${esc(e.name)}</b> <span class="sub">${esc(e.when || e.date || "")} · ${money(e.cost_nzd_cpi ?? e.cost_nzd)}</span></li>`).join("")}</ol>` : ""}`);
      const by = (ev.by_year || []).filter((y) => fin(y.year));
      if (by.length > 4) {
        dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Insured losses per year${cpi ? " (inflation-adjusted)" : ""}, ${by[0].year}–${by[by.length - 1].year}</h4>`);
        dSec.appendChild(columnChart(by, (y) => (cpi ? y.cost_nzd_cpi : y.cost_nzd) || 0, (y) => `${y.year}: ${money((cpi ? y.cost_nzd_cpi : y.cost_nzd) || 0)}, ${int(y.events || 0)} events`, { fill: "#c9a43a", maxText: (m) => `${money(m)} max` }));
      }
    }
    // Declared states of emergency (NEMA).
    const em = D.emergencies || [];
    const es = D.emergency_summary || {};
    if (em.length) {
      const regName = (a) => rgLevel.byKey.get(a)?.name || a;
      dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Declared states of emergency${es.years ? `, ${esc(es.years.join("–"))}` : ""}</h4>${es.rule ? `<p class="adv-note adv-rule">${esc(es.rule)}</p>` : ""}`);
      const types = es.types || [];
      if (types.length) {
        const palette = ["#4f9ad6", "#3f9c82", "#cf6a4a", "#e0b54c", "#e8774a", "#9a7bc9", "#c25b9a", "#8796ab", "#6e9a3c", "#9a9aa8"];
        shareBar(dSec, { parts: types.map((t, i) => ({ key: t.id, label: t.name, value: t.count || 0, color: palette[i % palette.length], text: `${int(t.count || 0)}` })) });
      }
      const er = Object.entries(es.regions || {}).map(([abbr, x]) => ({ key: abbr, row: rgLevel.byKey.get(abbr), name: regName(abbr), count: x.count ?? null, last: x.last_date || null })).filter((r) => fin(r.count));
      if (er.length) {
        dEm = createTable(dSec, {
          caption: "Declared emergencies by region", rank: true, maxHeight: 220, search: "Search regions", rows: er,
          columns: [
            { key: "name", label: "Region", align: "l", width: "minmax(0,1.4fr)", value: (r) => r.name, text: (r) => r.name },
            { key: "count", label: "Declared", value: (r) => r.count, text: (r) => int(r.count), bar: { max: Math.max(...er.map((r) => r.count || 0), 1), color: "rgba(79,154,214,.3)" }, title: "Declarations that cover the region or a district in it" },
            { key: "last", label: "Last", align: "l", width: "78px", value: (r) => r.last, text: (r) => r.last || "–" },
          ],
          sort: { key: "count", dir: "desc" },
          onHover: (r) => link.hover(r?.row ? rowsHighlight(rgLevel, [r.row], { dim: true }) : null),
          onClick: (r) => { if (r.row) rgLevel.focus(r.row); },
        });
      }
      const recent = [...em].sort((a, b) => String(b.date).localeCompare(String(a.date))).slice(0, 8);
      dSec.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">The latest</h4><ol class="adv-olist">${recent.map((e) => `<li><b>${esc(e.title)}</b> <span class="sub">${esc(e.date || "")}${e.national ? " · national" : (e.regions || []).length ? ` · ${esc(e.regions.map(regName).join(", "))}` : ""}</span></li>`).join("")}</ol>
        <p class="adv-note">${fin(es.count) ? `${int(es.count)} declarations` : ""}${fin(es.national) ? `, ${int(es.national)} of them national` : ""}. Data: <a href="${esc(es.url || "#")}" target="_blank" rel="noopener">${esc(es.attribution || "National Emergency Management Agency")}</a>.</p>`);
    }
    if (!years.length && !largest.length && !regs.length && !vol.length && !ev && !em.length) dSec.insertAdjacentHTML("beforeend", `<p class="adv-empty">No hazard records yet.</p>`);
  }

  const api = {
    onMapHover(h) {
      const owner = h.cell >= 0 ? app.w.raw.owner[h.cell] : -1;
      const rr = owner >= 0 ? rgLevel.rows[owner] : null;
      faithRegions?.setHot(rr ? rr.key : null);
      wellBars?.setHot(rr ? rr.key : null);
      dRegion?.setHot(rr ? rr.key : null, false);
      dEm?.setHot(rr ? rr.key : null, false);
      const c = h.cell >= 0 && tas ? tas.rowAtCell(h.cell) : null;
      dTa?.setHot(c ? c.key : null, false);
      if (h.item?.kind === "wonder") for (const w of wonderBars) w.setHot(h.item.data?.id ?? null);
    },
    onMapClick(ev) {
      if (ev.item?.kind !== "wonder") return false;
      flyTo(wonders.find((w) => w.id === ev.item.data?.id));
      return true;
    },
  };
  return api;

  function active() { return el.isConnected; }
}

function metricValue(w) {
  const m = w.metrics || {};
  if (w.rule === "national_park") return m.area_km2 ?? null;
  if (w.rule === "great_walk") return m.bednights ?? null;
  if (w.rule === "university") return m.enrolment ?? null;
  return null;
}

function metricText(w) {
  const m = w.metrics || {};
  if (w.rule === "national_park") return fin(m.area_km2) ? `${m.area_estimated ? "≈" : ""}${count3(m.area_km2)} km²` : "–";
  if (w.rule === "great_walk") return fin(m.bednights) ? `${count3(m.bednights)} bednights${m.season ? ` (${m.season})` : ""}` : "–";
  if (w.rule === "university") return fin(m.enrolment) ? `${count3(m.enrolment)} students` : "university";
  if (w.unesco) return `World Heritage: ${w.unesco}`;
  return w.rule === "heritage" ? "Category 1 heritage place" : "–";
}

/** A small SVG column chart (one column per item). */
function columnChart(items, val, label, { fill = "#cf6a4a", maxText = (m) => `${m} max` } = {}) {
  const W = 400, H = 110, m = { l: 4, r: 4, t: 6, b: 18 };
  const max = Math.max(1, ...items.map(val));
  const bw = (W - m.l - m.r) / items.length;
  const div = document.createElement("div");
  div.className = "adv-hist adv-cols-chart";
  const first = items[0]?.year, last = items[items.length - 1]?.year;
  div.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" preserveAspectRatio="none" role="img" aria-label="Events per year">
    ${items.map((it, i) => { const h = (val(it) / max) * (H - m.t - m.b); return `<g class="bin"><rect class="hit" x="${(m.l + i * bw).toFixed(2)}" y="${m.t}" width="${bw.toFixed(2)}" height="${H - m.t - m.b}"/><rect class="bar" x="${(m.l + i * bw + 0.4).toFixed(2)}" y="${(H - m.b - h).toFixed(2)}" width="${Math.max(0.5, bw - 0.8).toFixed(2)}" height="${h.toFixed(2)}" fill="${fill}"/><title>${esc(label(it))}</title></g>`; }).join("")}
    <line x1="${m.l}" x2="${W - m.r}" y1="${H - m.b + 0.5}" y2="${H - m.b + 0.5}" class="axis"/>
    <text x="${m.l}" y="${H - 5}" class="tick">${first ?? ""}</text><text x="${W - m.r}" y="${H - 5}" text-anchor="end" class="tick">${last ?? ""}</text>
    <text x="${m.l + 2}" y="${m.t + 9}" class="tick">${esc(maxText(max))}</text>
  </svg>`;
  return div;
}
