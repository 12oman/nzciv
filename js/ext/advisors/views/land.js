// Land advisor: national land cover (LCDB), where each cover dominates, the regions' make-up, who works the land, and
// the farm and forest resources on the map (resources.json agri types: APS totals of the leading districts).
import { esc, fin, ratio } from "../core/util.js";
import { pct, int, count3 } from "../core/fmt.js";
import { shareBar, barList, donut, smallMultiples } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, segmented, lensButton, sourcesHtml, topBy, frameBtn } from "../core/view.js";
import { LAND_KEYS, LAND_LABEL, LAND_COLOR, rowsHighlight } from "../core/data.js";
import { URBAN_MIN, sizeLabel } from "../core/size.js";

const LENS_OF = { forest: "forest", crop: "farmland", pasture: "farmland", developed: "developed" };
const NATIVE_COLOR = "#2f5a3a";

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const w = app.w;
  const P = w.raw.pct;
  const owner = w.raw.owner;
  const { regions } = data.levels;
  if (!P) {
    el.innerHTML = `<p class="adv-empty pad">world.json has no land-cover shares.</p>`;
    return {};
  }

  // --- national shares and dominant cover per hex ---------------------------------------------------------------
  const sums = Object.fromEntries(LAND_KEYS.map((k) => [k, 0]));
  const dominant = new Map(LAND_KEYS.map((k) => [k, []]));
  let cells = 0, native = 0;
  for (let i = 0; i < w.grid.size; i++) {
    if (!(owner[i] >= 0)) continue;
    let tot = 0, best = null, bv = 0;
    for (const k of LAND_KEYS) {
      const v = P[k]?.[i] || 0;
      tot += v;
      if (v > bv) { bv = v; best = k; }
    }
    if (tot <= 0) continue; // no land-cover samples
    cells++;
    for (const k of LAND_KEYS) sums[k] += P[k]?.[i] || 0;
    native += P.indigenous?.[i] || 0;
    dominant.get(best).push(i);
  }
  const share = Object.fromEntries(LAND_KEYS.map((k) => [k, cells ? sums[k] / (cells * 100) : 0]));
  const nativeShare = P.indigenous && cells ? native / (cells * 100) : null;
  const other = Math.max(0, 1 - LAND_KEYS.reduce((a, k) => a + share[k], 0));

  el.insertAdjacentHTML("beforeend", tiles([
    { label: "Forest", value: pct(share.forest, 0), sub: nativeShare != null ? `of the land; native forest ${pct(nativeShare, 0)}` : "of the land", color: LAND_COLOR.forest },
    { label: "Farmland", value: pct(share.crop + share.pasture, 0), sub: "pasture + crops & orchards", color: LAND_COLOR.pasture },
    { label: "Built-up", value: pct(share.developed, 1), sub: "towns, cities and roads", color: LAND_COLOR.developed },
  ]));

  // --- composition ----------------------------------------------------------------------------------------------
  const cBody = section(el, { title: "What covers the country", kicker: "Aotearoa New Zealand", note: "Share of the land in each cover type (LCDB v6.0, averaged over every land hex, the Chatham Islands included). Hover a type to light up the hexes where it is the largest cover; click to keep them lit." });
  let pinned = null;
  const parts = [...LAND_KEYS.map((k) => ({ key: k, label: LAND_LABEL[k], value: share[k], color: LAND_COLOR[k], text: pct(share[k]) })), { key: "other", label: "Other (rock, gravel, sand, snow and ice)", value: other, color: "#6c6358", text: pct(other) }].sort((a, b) => (a.key === "other") - (b.key === "other") || b.value - a.value);
  const domHighlight = (k, dim = true) => (dominant.has(k) ? { cells: new Set(dominant.get(k)), dimOthers: dim, color: LAND_COLOR[k] } : null);
  const sb = shareBar(cBody, {
    parts,
    onHover: (p) => link.hover(p && p.key !== "other" ? { ...domHighlight(p.key), color: "#fff3c4" } : null),
    onClick: (p) => pin(p.key === "other" || pinned === p.key ? null : p.key),
  });
  const pinInfo = document.createElement("div");
  pinInfo.className = "adv-brushinfo";
  cBody.appendChild(pinInfo);
  const lensRow = document.createElement("div");
  lensRow.className = "adv-row";
  for (const [id, label] of [["forest", "Forest lens"], ["indigenous_forest", "Native forest lens"], ["farmland", "Farmland lens"], ["developed", "Built-up lens"]]) {
    const b = lensButton(app, id, label);
    if (b) lensRow.appendChild(b);
  }
  cBody.appendChild(lensRow);
  function pin(k) {
    pinned = k;
    sb.setSelected(k);
    link.base(k ? domHighlight(k) : null, { frame: true });
    if (!k) { pinInfo.innerHTML = ""; return; }
    const n = dominant.get(k).length;
    const lens = LENS_OF[k] && app.lensById.get(LENS_OF[k]);
    pinInfo.innerHTML = `<b>${esc(LAND_LABEL[k])}</b> is the largest cover on <b>${int(n)}</b> hexes (${pct(n / cells, 0)} of the land hexes) and covers ${pct(share[k])} of all land.
      ${lens ? `<button type="button" class="adv-mini" data-lens="${lens.id}">Show the ${esc(lens.name)} lens</button>` : ""}${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>`;
  }
  pinInfo.addEventListener("click", (e) => {
    if (e.target.closest("[data-clear]")) pin(null);
    const l = e.target.closest("[data-lens]")?.dataset.lens;
    if (l) app.setLens(l);
  });

  // --- per region -----------------------------------------------------------------------------------------------
  const sBody = section(el, { title: "The regions' make-up", note: "Each region's land by cover type. Sort by any cover; hover a region to outline it, click to open it." });
  const stRows = regions.rows.filter((r) => LAND_KEYS.some((k) => fin(r.v[`land_${k}`])));
  const comp = (r) => `<span class="adv-minibar">${LAND_KEYS.map((k) => {
    const v = r.v[`land_${k}`];
    return fin(v) && v > 0 ? `<i style="width:${(v * 100).toFixed(2)}%;background:${LAND_COLOR[k]}" title="${esc(`${LAND_LABEL[k]} ${pct(v)}`)}"></i>` : "";
  }).join("")}</span>`;
  const domOf = (r) => LAND_KEYS.reduce((b, k) => ((r.v[`land_${k}`] ?? -1) > (r.v[`land_${b}`] ?? -1) ? k : b), LAND_KEYS[0]);
  let sortKey = "forest";
  const colsFor = (k) => [
    { key: "name", label: "Region", align: "l", width: "minmax(0,1.6fr)", value: (r) => r.name, text: (r) => r.name },
    { key: "comp", label: "Land", align: "l", width: "minmax(0,1.1fr)", value: (r) => r.v[`land_${k}`], html: comp, title: `Sort by ${LAND_LABEL[k].toLowerCase()}` },
    { key: "share", label: LAND_LABEL[k], value: (r) => r.v[`land_${k}`], html: (r) => `<span class="dot" style="background:${LAND_COLOR[k]}"></span>${pct(r.v[`land_${k}`], 0)}` },
    { key: "dom", label: "Largest", align: "l", width: "minmax(0,.9fr)", value: (r) => LAND_LABEL[domOf(r)], text: (r) => LAND_LABEL[domOf(r)] },
    { key: "native", label: "Native forest", short: "Native", width: "minmax(0,.6fr)", hideBelow: 400, value: (r) => r.v.land_indigenous, html: (r) => `<span class="dot" style="background:${NATIVE_COLOR}"></span>${pct(r.v.land_indigenous, 0)}`, title: "Indigenous forest (LCDB 54 and 69), part of Forest" },
  ];
  const sortSeg = document.createElement("div");
  sortSeg.className = "adv-row";
  sBody.appendChild(sortSeg);
  segmented(sortSeg, {
    label: "Sort by", value: sortKey,
    options: LAND_KEYS.map((k) => ({ value: k, label: LAND_LABEL[k].replace(" & orchards", "").replace("Tussock & grassland", "Tussock") })),
    onChange: (k) => { sortKey = k; table.setColumns(colsFor(k), { key: "share", dir: "desc" }); drawShape(); },
  });
  let shape = "table";
  segmented(sortSeg, { label: "Show as", value: shape, options: [{ value: "table", label: "Table" }, { value: "grid", label: "Grid" }], onChange: (v) => { shape = v; drawShape(); } });
  const tableHost = document.createElement("div");
  const gridHost = document.createElement("div");
  sBody.append(tableHost, gridHost);
  const table = createTable(tableHost, {
    caption: "Land cover by region", rank: true, maxHeight: 320, rows: stRows, columns: colsFor(sortKey), sort: { key: "share", dir: "desc" },
    onHover: (r) => link.hover(r ? rowsHighlight(regions, [r]) : null),
    onClick: (r) => regions.focus(r),
  });
  // Small multiples: one donut per region, sorted by the chosen cover.
  let grid = null;
  function drawShape() {
    tableHost.hidden = shape !== "table";
    gridHost.hidden = shape !== "grid";
    if (shape !== "grid") return;
    gridHost.innerHTML = "";
    const sorted = [...stRows].sort((a, b) => (b.v[`land_${sortKey}`] ?? -1) - (a.v[`land_${sortKey}`] ?? -1));
    grid = smallMultiples(gridHost, {
      min: 92,
      items: sorted.map((r) => ({ key: r.key, label: r.v.abbr || r.key, sub: pct(r.v[`land_${sortKey}`], 0), row: r })),
      render: (cell, it) => donut(cell, {
        interactive: false, size: 62, thickness: 12,
        parts: LAND_KEYS.map((k) => ({ key: k, label: LAND_LABEL[k], value: it.row.v[`land_${k}`], color: LAND_COLOR[k] })),
        center: { big: pct(it.row.v[`land_${sortKey}`], 0), small: "" },
        ariaLabel: `${it.row.name}: ${LAND_KEYS.map((k) => `${LAND_LABEL[k]} ${pct(it.row.v[`land_${k}`], 0)}`).join(", ")}`,
      }),
      onHover: (it) => link.hover(it ? rowsHighlight(regions, [it.row]) : null),
      onClick: (it) => regions.focus(it.row),
    });
  }
  drawShape();

  // --- who works the land ---------------------------------------------------------------------------------------
  const food = app.data.nation.yields?.find((y) => y.key === "food");
  const fBody = section(el, { title: "Who works the land", note: `${esc(food?.description || "Workers in agriculture, forestry and fishing.")} Ranked by share of the employed.` });
  const fHost = document.createElement("div");
  let fLevel = "regions";
  segmented(fBody, { label: "Areas", value: fLevel, options: [{ value: "regions", label: "Regions" }, { value: "fuas", label: "Urban areas" }], onChange: (v) => { fLevel = v; drawFood(); } });
  fBody.appendChild(fHost);
  function drawFood() {
    fHost.innerHTML = "";
    const lv = data.levels[fLevel];
    const list = topBy(lv.rows.filter((r) => r.ranked !== false), (r) => ratio(r.v.y_food, r.v.employed), { n: 10, min: fLevel === "fuas" ? URBAN_MIN : 0 });
    barList(fHost, {
      rank: true, ariaLabel: "Farm, forestry and fishing workers",
      rows: list.map((x) => ({ key: x.r.key, label: x.r.name, sub: `${count3(x.r.v.y_food)} workers`, value: x.v, text: pct(x.v), color: food?.color, row: x.r })),
      onHover: (r) => link.hover(r ? rowsHighlight(lv, [r.row]) : null),
      onClick: (r) => lv.focus(r.row),
    });
    if (fLevel === "fuas") fHost.insertAdjacentHTML("beforeend", `<p class="adv-note">Urban areas of ${sizeLabel(URBAN_MIN)}+ people.</p>`);
  }
  drawFood();

  // --- farms and forests on the map (resources.json, agri) -------------------------------------------------------
  const res = app.data.resources;
  const agriTypes = (res?.types || []).filter((t) => t.category === "agri");
  const agriSources = [...new Set(agriTypes.map((t) => t.source).filter(Boolean))];
  if (agriTypes.length) {
    const tasLv = data.levels.tas;
    const aBody = section(el, { title: "Farms and forests on the map", kicker: "Agricultural Production Statistics", note: "The districts and cities that lead for each farm or forest type, with their published totals. The map draws icons on each one's hexes holding the most (≈: a district's total spread over its pasture, orchards or plantations), not on real farms. Click a district to show only that type on the map." });
    // A TA's published total is quoted in each icon's detail line ("… total of 319,870 head …"); null when absent.
    const totalOf = (it) => {
      const m = /total of ([\d,.]+)/.exec(it.detail || "");
      const v = m ? Number(m[1].replace(/,/g, "")) : NaN;
      return Number.isFinite(v) ? v : null;
    };
    const rowsFor = (t) => {
      const m = new Map();
      for (const it of res.items || []) {
        if (it.type !== t.id || !it.ta) continue;
        const r = m.get(it.ta) || { key: it.ta, total: totalOf(it), hexes: 0 };
        r.hexes++;
        m.set(it.ta, r);
      }
      return [...m.values()].sort((a, b) => (b.total ?? -1) - (a.total ?? -1));
    };
    let cur = agriTypes[0].id;
    segmented(aBody, { label: "Type", value: cur, options: agriTypes.map((t) => ({ value: t.id, label: t.name })), onChange: (v) => { cur = v; drawAgri(); } });
    const aHost = document.createElement("div");
    aBody.appendChild(aHost);
    const agriFilterOn = () => { ctx.setShowResources(true); ctx.setResourceFilter({ types: new Set([cur]) }); };
    function drawAgri() {
      aHost.innerHTML = "";
      const t = agriTypes.find((x) => x.id === cur);
      const rows = rowsFor(t);
      const unit = t.unit || "";
      barList(aHost, {
        rank: true, compact: true, ariaLabel: `${t.name}: leading districts and cities`,
        rows: rows.map((r) => {
          const row = tasLv?.byKey.get(r.key);
          return { key: r.key, label: row?.name || r.key, sub: row?.sub || "", value: r.total, text: fin(r.total) ? `≈${count3(r.total)} ${unit}` : "–", color: t.color, row };
        }),
        onHover: (r) => link.hover(r?.row ? rowsHighlight(tasLv, [r.row], { dim: true }) : null),
        onClick: (r) => { agriFilterOn(); if (r.row) tasLv.focus(r.row); },
      });
      aHost.insertAdjacentHTML("beforeend", `<p class="adv-note">${esc(t.description || "")}</p><button type="button" class="adv-mini" data-agri-map>Show only ${esc(t.name.toLowerCase())} on the map</button>`);
      aHost.querySelector("[data-agri-map]").addEventListener("click", agriFilterOn);
    }
    drawAgri();
  }

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["lcdb", "census23", "place_summaries", ...agriSources], [
    "Land cover is the Land Cover Database (LCDB v6.0, Manaaki Whenua) sampled on a fine lattice inside each hex, so features smaller than a hex (a river flat's farms, a small town) blend into their surroundings.",
    "Forest includes exotic plantation forest as well as native bush; native forest (LCDB indigenous forest and broadleaved hardwoods) is shown separately in the tiles and the region table. Harvested plantation land counts as scrub until it regrows.",
    "Tussock & grassland includes alpine grassland and urban parks and open space; built-up counts built-up areas and transport infrastructure.",
    "Farm workers are counted where they live (2023 Census) and include forestry and fishing.",
    ...(agriTypes.length ? ["Farm and forest totals are Stats NZ Agricultural Production Statistics by territorial authority (perturbed for confidentiality, ≈); only the leading districts for each type are mapped, so they are not national totals."] : []),
    "The Chatham Islands are not ranked among the regions.",
  ]));

  return {
    onMapHover(h) {
      const r = h.cell >= 0 ? regions.rowAtCell(h.cell) : null;
      table.setHot(r ? r.key : null);
      if (shape === "grid") grid?.setHot(r ? r.key : null);
      if (h.cell >= 0 && owner[h.cell] >= 0) {
        let best = null, bv = 0;
        for (const k of LAND_KEYS) { const v = P[k]?.[h.cell] || 0; if (v > bv) { bv = v; best = k; } }
        sb.setHot(best);
      } else sb.setHot(null);
    },
    onEscape() {
      if (pinned) { pin(null); return true; }
      return false;
    },
  };
}
