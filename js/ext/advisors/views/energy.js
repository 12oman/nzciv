// Energy & Resources advisor: the mapped power stations, mines, oil and gas fields, and farm and forest resources
// (resources.json). Until resources.json lists any types, the view says the file is not built yet.
import { esc, fin } from "../core/util.js";
import { fmtValue, mw, int, count3, pct } from "../core/fmt.js";
import { barList, shareBar, stackedBars, sizeLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, chips, sourcesHtml } from "../core/view.js";
import { frameBox, focusPoint, rpxScale } from "../core/frame.js";
import { glyph } from "../../../ui/icon.js";

const GROUPS = [
  { id: "water", label: "Hydro", types: ["hydro"] },
  { id: "thermal", label: "Geothermal & thermal", types: ["geothermal", "gas_plant", "coal_plant", "diesel"] },
  { id: "renew", label: "Wind, solar & batteries", types: ["wind", "solar", "battery"] },
  { id: "mines", label: "Mines", types: ["coal_mine", "gold", "ironsand"] },
  { id: "fields", label: "Oil & gas fields", types: ["oil", "gas"] },
  { id: "agri", label: "Farms & forests", types: ["dairy", "sheep", "beef", "deer", "kiwifruit", "vineyard", "plantation"] },
];

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const res = app.data.resources;
  if (!res || !res.types?.length) {
    el.innerHTML = `<p class="adv-empty pad">The Minister of Power has nothing to report yet: power stations, mines and farm resources come to the map in a later update.</p>`;
    return {};
  }
  const types = res.types;
  const typeById = new Map(types.map((t) => [t.id, t]));
  const items = (res.items || []).map((it, i) => ({ ...it, idx: i, key: String(i) }));
  const nat = res.summary?.national || {};
  const isMW = (t) => typeById.get(t)?.unit === "MW";
  const mwTypes = types.filter((t) => t.unit === "MW");
  // Grid batteries store power rather than make it: they are mapped and listed, but left out of the generation mix.
  const STORAGE = new Set(["battery"]);
  const RENEWABLE = new Set(["hydro", "geothermal", "wind", "solar"]);
  const genTypes = mwTypes.filter((t) => !STORAGE.has(t.id));
  const plural = (n, one, many = `${one}s`) => `${int(n)} ${n === 1 ? one : many}`;
  const regions = app.data.regions || [];
  const regionIdx = new Map(regions.map((s, i) => [s.abbr, i]));
  // Draw groups in GROUPS order, plus any type the groups do not list.
  const listed = new Set(GROUPS.flatMap((g) => g.types));
  const groups = GROUPS.map((g) => ({ ...g, types: g.types.filter((t) => typeById.has(t)) })).filter((g) => g.types.length);
  const extra = types.filter((t) => !listed.has(t.id)).map((t) => t.id);
  if (extra.length) groups.push({ id: "other", label: "Other", types: extra });

  const st = { on: new Set(types.map((t) => t.id)), min: 0, region: null };
  ctx.setShowResources(true);

  // --- headline -------------------------------------------------------------------------------------------------
  const genMW = genTypes.reduce((a, t) => a + (nat[t.id]?.value || 0), 0);
  const genSites = genTypes.reduce((a, t) => a + (nat[t.id]?.count || 0), 0);
  const renewMW = genTypes.filter((t) => RENEWABLE.has(t.id)).reduce((a, t) => a + (nat[t.id]?.value || 0), 0);
  const storeMW = mwTypes.filter((t) => STORAGE.has(t.id)).reduce((a, t) => a + (nat[t.id]?.value || 0), 0);
  const top = el.appendChild(document.createElement("div"));
  top.innerHTML = tiles([
    { label: "Mapped generation", value: mw(genMW), sub: `${plural(genSites, "station")}${storeMW ? ` · plus ${mw(storeMW)} of grid batteries` : ""}` },
    { label: "Renewable", value: genMW ? pct(renewMW / genMW, 0) : "–", sub: "of mapped capacity: hydro, geothermal, wind, solar" },
    { label: "Mines", value: int(groups.find((g) => g.id === "mines")?.types.reduce((a, t) => a + (nat[t]?.count || 0), 0) || 0), sub: "above size thresholds" },
    { label: "Oil & gas fields", value: int((nat.oil?.count || 0) + (nat.gas?.count || 0)), sub: "Taranaki and offshore" },
  ]) + `<p class="adv-callout">${esc(res.summary?.note || "Totals of the mapped sites only.")}</p>`;

  // --- national mix ---------------------------------------------------------------------------------------------
  const mixBody = section(el, { title: "The national power mix", kicker: "Mapped stations above thresholds", note: "Generating capacity of the power stations on the map, by fuel. Small stations are not mapped, so this is <b>not</b> the country's total generating capacity: it shows where the large stations are and what they run on. Grid batteries are listed below the bar but are not part of the mix: they store power, they do not make it." });
  const mixParts = genTypes.map((t) => ({ key: t.id, label: t.name, value: nat[t.id]?.value || 0, color: t.color, text: mw(nat[t.id]?.value), icon: glyph(t, 14) })).sort((a, b) => b.value - a.value);
  const mixHover = (p) => {
    if (!p) { link.hover(null); bubbles.setSelected(null); return; }
    const set = new Set(visible().filter((it) => it.type === p.key).map((it) => it.idx));
    link.hover({ resources: set, dimOthers: true });
    bubbles.setSelected(new Set(visible().filter((it) => it.type === p.key).map((it) => it.key)));
  };
  const solo = (typeId) => {
    const only = st.on.size === 1 && st.on.has(typeId);
    st.on = only ? new Set(types.map((t) => t.id)) : new Set([typeId]);
    typeChips.set(st.on);
    apply();
  };
  shareBar(mixBody, { parts: mixParts, legend: false, onHover: mixHover, onClick: (p) => solo(p.key) });
  const storeParts = mwTypes.filter((t) => STORAGE.has(t.id)).map((t) => ({ key: t.id, label: `${t.name} (storage)`, value: nat[t.id]?.value || 0, color: t.color, text: mw(nat[t.id]?.value), icon: glyph(t, 14) }));
  const mixBars = barList(mixBody, {
    rows: [...mixParts, ...storeParts].map((p) => ({ ...p, sub: plural(nat[p.key]?.count || 0, p.key === "battery" ? "site" : "station") })),
    onHover: mixHover, onClick: (p) => solo(p.key), ariaLabel: "Mapped capacity by type",
  });

  // --- filters --------------------------------------------------------------------------------------------------
  const fBody = section(el, { title: "Filter the map", note: "Toggle types (Alt-click to show only one). The map dims the terrain and draws each power station as a circle sized by its capacity." });
  const typeChips = chips(fBody, {
    label: "Resource types",
    items: groups.flatMap((g) => g.types.map((t) => {
      const ty = typeById.get(t);
      return { key: t, label: ty.name, color: ty.color, icon: glyph(ty, 13), count: nat[t]?.count ?? null };
    })),
    onChange: (on) => { st.on = on; apply(); },
  });
  const quick = document.createElement("div");
  quick.className = "adv-row";
  quick.innerHTML = groups.map((g) => `<button type="button" class="adv-mini" data-g="${g.id}">${esc(g.label)}</button>`).join("") +
    `<button type="button" class="adv-mini" data-g="all">All</button><button type="button" class="adv-mini" data-g="none">None</button>`;
  fBody.appendChild(quick);
  quick.addEventListener("click", (e) => {
    const g = e.target.closest("[data-g]")?.dataset.g;
    if (!g) return;
    st.on = g === "all" ? new Set(types.map((t) => t.id)) : g === "none" ? new Set() : new Set(groups.find((x) => x.id === g).types);
    typeChips.set(st.on);
    apply();
  });
  const slider = document.createElement("div");
  slider.className = "adv-slider";
  slider.innerHTML = `<label><span>Minimum size</span><input type="range" min="0" max="800" step="25" value="0" aria-label="Minimum power-station capacity in MW"><b>Any size</b></label>
    <p class="adv-note adv-min-note" hidden>Mines, oil and gas fields and farm resources are hidden while a minimum is set: they are not measured in MW.</p>`;
  fBody.appendChild(slider);
  const range = slider.querySelector("input");
  range.addEventListener("input", () => {
    st.min = +range.value;
    slider.querySelector("b").textContent = st.min ? `≥ ${int(st.min)} MW` : "Any size";
    slider.querySelector(".adv-min-note").hidden = !st.min;
    apply();
  });
  const regionChip = document.createElement("div");
  regionChip.className = "adv-row adv-filterbar";
  fBody.appendChild(regionChip);
  regionChip.addEventListener("click", (e) => { if (e.target.closest("[data-clear-region]")) setRegion(null); });
  const legendBox = document.createElement("div");
  fBody.appendChild(legendBox);

  // --- top sites ------------------------------------------------------------------------------------------------
  const tBody = section(el, { title: "Sites", note: "Every mapped site that passes the filters. Hover to find it on the map; click to fly there. Farm and forest icons stand for a territorial authority's total spread over its land (≈)." });
  const sizeSort = (r) => (isMW(r.type) && fin(r.value) ? r.value : null);
  const table = createTable(tBody, {
    caption: "Mapped resource sites",
    search: "Search sites, regions, operators",
    searchText: (r) => `${r.name} ${r.region || ""} ${regions[regionIdx.get(r.region)]?.name || ""} ${r.detail || ""} ${typeById.get(r.type)?.name || ""}`,
    rank: true,
    columns: [
      { key: "name", label: "Site", align: "l", width: "minmax(0,1.7fr)", value: (r) => r.name, html: (r) => `<span class="ic">${glyph(typeById.get(r.type), 13)}</span>${esc(r.name)}` },
      { key: "type", label: "Type", align: "l", width: "minmax(0,1fr)", value: (r) => typeById.get(r.type)?.name, text: (r) => typeById.get(r.type)?.name || r.type },
      { key: "region", label: "Region", align: "l", width: "46px", value: (r) => r.region, text: (r) => r.region || "–", tip: (r) => regions[regionIdx.get(r.region)]?.name || r.region || "" },
      { key: "value", label: "Size", width: "minmax(0,.95fr)", value: sizeSort, text: (r) => sizeText(r), title: "Sort by capacity (MW; other units sort last)" },
    ],
    rows: [],
    sort: { key: "value", dir: "desc" },
    maxHeight: 300,
    onHover: (r) => {
      link.hover(r ? { resources: new Set([r.idx]), dimOthers: true, label: r.name } : null);
      bubbles.setHot(r ? r.key : null);
    },
    onClick: (r) => flyTo(r),
  });
  function sizeText(r) {
    const t = typeById.get(r.type);
    if (!fin(r.value)) return "–";
    const u = t?.unit || "";
    const ap = r.approx ? "≈" : "";
    if (u === "MW") return mw(r.value);
    if (/^tonnes/.test(u)) return `${ap}${count3(r.value)} t/yr`;
    if (/^kg/.test(u)) return `${ap}${count3(r.value)} kg/yr`;
    if (/km/.test(u)) return `${count3(r.value)} km²`;
    if (/^head/.test(u)) return `${ap}${count3(r.value)} head`;
    if (/^ha/.test(u)) return `${ap}${count3(r.value)} ha`;
    return `${ap}${fmtValue("float", r.value)}`;
  }
  function flyTo(r) {
    focusPoint(app, r.x, r.y, Math.min(app.cam.maxScale, rpxScale(app, 75), Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3.2)));
  }

  // --- per region -----------------------------------------------------------------------------------------------
  const sBody = section(el, { title: "Power by region", note: "Mapped capacity per region, by type. Click a region to filter everything to it; click it again to clear." });
  const regionRows = regions
    .map((s, i) => ({ key: s.abbr, label: s.name, idx: i, parts: s.energy?.by_type || {}, total: s.energy?.total || 0, text: mw(s.energy?.total) }))
    .filter((r) => r.total > 0)
    .sort((a, b) => b.total - a.total);
  const stacks = stackedBars(sBody, {
    rows: regionRows, keys: mwTypes.map((t) => ({ key: t.id, label: t.name, color: t.color })), fmt: (v) => mw(v),
    ariaLabel: "Mapped power capacity by region",
    onHover: (x) => {
      if (!x) return link.hover(null);
      const rIdx = x.row.idx;
      const set = x.part ? new Set(items.filter((it) => it.region === x.row.key && it.type === x.part).map((it) => it.idx)) : undefined;
      link.hover({ regions: new Set([rIdx]), resources: set, dimOthers: true, label: x.part ? `${x.row.label}: ${typeById.get(x.part)?.name || x.part}` : x.row.label });
    },
    onClick: (x) => setRegion(st.region === x.row.key ? null : x.row.key, true),
  });
  const noPower = regions.filter((s) => !(s.energy?.total > 0)).map((s) => s.name);
  if (noPower.length) sBody.insertAdjacentHTML("beforeend", `<p class="adv-note">No mapped power station: ${esc(noPower.join(", "))}.</p>`);

  // --- explainer ------------------------------------------------------------------------------------------------
  const eBody = section(el, { title: "What the symbols mean", note: "Each resource type, the threshold a site must pass to be mapped, and where the data comes from." });
  eBody.innerHTML = groups.map((g) => `<h4 class="adv-h4">${esc(g.label)}</h4>${g.types.map((t) => {
    const ty = typeById.get(t);
    const s = nat[t] || {};
    const src = data.source(ty.source);
    const total = fin(s.value) ? (ty.unit === "MW" ? mw(s.value) : `${ty.category === "agri" ? "≈" : ""}${count3(s.value)} ${ty.unit}`) : /km²/.test(ty.unit || "") ? "areas not additive" : "";
    return `<div class="adv-explain" style="--cc:${esc(ty.color)}"><span class="ic">${glyph(ty, 22)}</span><div>
      <b>${esc(ty.name)}</b> <span class="sub">${int(s.count || 0)} mapped${total ? ` · ${esc(total)}` : ""} · measured in ${esc(ty.unit)}</span>
      <p>${esc(ty.description)}</p><span class="src">Source: ${esc(src ? `${src.title} (${src.vintage || src.publisher})` : ty.source)}</span></div></div>`;
  }).join("")}`).join("");

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, [...new Set(types.map((t) => t.source).filter(Boolean))], [
    "Only sites above each type's threshold are mapped (each type's description says which), so totals are <b>not</b> regional or national capacity.",
    "Capacity is installed capacity (MW), not how much electricity a station produces: a 100 MW wind farm generates far less in a year than a 100 MW geothermal station. The renewable share is of mapped capacity, not of electricity generated.",
    "Power stations are placed at the grid connection point they feed, which can be some kilometres from the station itself.",
    "Mines are sized by their reported output; oil and gas fields by area. These units cannot be added to MW.",
    "Farm and forest icons spread a territorial authority's Agricultural Production Statistics total over its pasture, orchard or plantation hexes, so their numbers are ≈ and are not counts of real farms.",
    "A site counts in the region that owns its hex; offshore fields are drawn on the nearest land hex.",
  ]));

  // --- map ------------------------------------------------------------------------------------------------------
  const bubbles = ctx.bubbles("sites", {
    rMax: 24,
    tip: (b) => {
      const it = b.it, t = typeById.get(it.type);
      return `<b>${esc(it.name)}</b><br>${esc(t.name)} · <b>${esc(mw(it.value))}</b>${it.region ? ` · ${esc(regions[regionIdx.get(it.region)]?.name || it.region)}` : ""}${it.detail ? `<br><span class="sub">${esc(it.detail)}</span>` : ""}`;
    },
    onHover: (b) => table.setHot(b ? b.key : null),
    onClick: (b) => { table.setHot(b.key); flyTo(b.it); },
  });

  function visible() {
    return items.filter((it) => st.on.has(it.type) && (!st.min || (isMW(it.type) && fin(it.value) && it.value >= st.min)) && (!st.region || it.region === st.region));
  }

  function setRegion(abbr, fly = false) {
    st.region = abbr;
    stacks.setSelected(abbr);
    apply();
    if (abbr && fly) {
      const b = app.highlightBounds({ regions: new Set([regionIdx.get(abbr)]) });
      if (b) frameBox(app, b, { pad: 30, maxScale: rpxScale(app, 65) });
    }
  }

  function apply() {
    const typesOn = st.min ? new Set([...st.on].filter(isMW)) : st.on;
    const all = typesOn.size === types.length && !st.min;
    ctx.setResourceFilter(all ? null : { types: new Set(typesOn), minValue: st.min || undefined });
    const vis = visible();
    table.setRows(vis);
    const mwVis = vis.filter((it) => isMW(it.type) && fin(it.value));
    const vMax = Math.max(1, ...items.filter((it) => isMW(it.type) && fin(it.value)).map((it) => it.value));
    bubbles.set(mwVis.map((it) => ({ key: it.key, x: it.x, y: it.y, value: it.value, color: typeById.get(it.type).color, it })), { vMax });
    const rIdx = st.region ? regionIdx.get(st.region) : null;
    link.base({ dimOthers: true, regions: rIdx != null ? new Set([rIdx]) : undefined });
    regionChip.innerHTML = st.region
      ? `<span class="adv-fchip">Region: <b>${esc(regions[rIdx]?.name || st.region)}</b> · ${int(vis.length)} sites<button type="button" data-clear-region aria-label="Clear the region filter">✕</button></span>`
      : "";
    const r = (v) => 24 * Math.sqrt(v / vMax);
    legendBox.innerHTML = sizeLegend([50, 200, 800].filter((v) => v <= vMax * 1.2), r, (v) => `${int(v)} MW`, "Circle area = capacity");
    mixBars.setSelected(st.on.size === 1 ? [...st.on][0] : null);
  }
  apply();

  return {
    onMapHover(h) {
      if (h.resource) {
        const it = items[res.items.indexOf(h.resource)];
        if (it) table.setHot(it.key);
      }
    },
    onEscape() {
      if (st.region) { setRegion(null); return true; }
      return false;
    },
    destroy() {},
  };
}
