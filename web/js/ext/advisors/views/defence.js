// Defence advisor ("Chief of Defence"): the curated New Zealand Defence Force camps and bases (defence.json), the
// regions they sit in, and the urban areas with a defence presence (defence.json cities). It describes presence and capability only:
// there is no spending, no regional personnel and no ranges list in defence.json (DATA_CONTRACTS), and no base
// headcount is ever invented: the only people figures are NZDF's national totals by Service. Until defence.json is
// built the view says so.
import { esc, fin, el as mk } from "../core/util.js";
import { int, pct, count3 } from "../core/fmt.js";
import { stackedBars, sizeLegend, swatchLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, chips, segmented, sourcesHtml } from "../core/view.js";
import { rowsHighlight, extendData } from "../core/data.js";
import { frameBox, focusPoint, rpxScale } from "../core/frame.js";

// Original colours per service (Army green, Navy blue, Air Force light blue, joint grey).
const COMP_COLOR = { army: "#7d9a46", navy: "#3f6fc2", air_force: "#6fb3e0", joint: "#b9a77a", reserve: "#d6b04a", other: "#9a9aa8" };
const TIER_LABEL = { major: "Major", base: "Base", site: "Site" };
// km²: circles stop growing here (only used if a site ever carries an open boundary; none does in this build).
const AREA_CAP = 700;
// Without boundaries, a site's circle shows its tier (the published rule), not its size.
const TIER_VALUE = { major: 1, base: 0.45, site: 0.15 };
const PERSONNEL_PARTS = [
  { key: "regular", label: "Regular Force", color: "#8fb3d9" },
  { key: "reserve", label: "Reserve Force", color: "#d6b04a" },
  { key: "civilian", label: "Civilian staff", color: "#6a6f7c" },
];
const SERVICE_NAME = { army: "Army", navy: "Navy", air_force: "Air Force", other: "NZDF-wide" };
// Builder prose names its JSON fields in `backticks`: shown as plain words here.
const plain = (t) => String(t || "").replace(/`([^`]*)`/g, "$1");

export async function mount(ctx) {
  const { app, data, el, link } = ctx;
  await extendData(data, ["defence"]);
  const def = app.data.defence;
  if (!def) {
    el.innerHTML = `<p class="adv-empty pad">New Zealand Defence Force sites come to the map in a later update, so the Chief of Defence has nothing to report yet.</p>`;
    return {};
  }
  const { regions: rgLevel, fuas } = data.levels;
  const comps = (def.components || []).map((c) => ({ ...c, color: COMP_COLOR[c.id] || COMP_COLOR.other }));
  const compById = new Map(comps.map((c) => [c.id, c]));
  const insts = (def.installations || []).map((it, i) => ({ ...it, key: it.id || String(i) }));
  const instByKey = new Map(insts.map((it) => [it.key, it]));
  const nat = def.national || {};
  const vint = def.vintage || {};
  const sitesV = typeof vint === "string" ? vint : vint.sites || "";
  const regionIdx = (abbr) => rgLevel.byKey.get(abbr)?.ref ?? null;
  const regionName = (abbr) => rgLevel.byKey.get(abbr)?.name || abbr;
  const instCells = (it) => (it.cells && it.cells.length ? it.cells : it.cell != null ? [it.cell] : []);
  // cell → the restricted ground covering it (largest first), for map → dashboard.
  const cellInst = new Map();
  for (const it of [...insts].sort((a, b) => (b.area_km2 || 0) - (a.area_km2 || 0))) for (const c of it.cells || []) if (!cellInst.has(c)) cellInst.set(c, it);

  const st = { comps: new Set(comps.map((c) => c.id)), tier: "all", region: null };
  // Circles follow boundary area when sites have one; otherwise (this build) they follow the tier.
  const byArea = insts.some((it) => fin(it.area_km2));

  // --- headline -------------------------------------------------------------------------------------------------
  const P = nat.personnel || null;
  const regionsWith = new Set(insts.map((it) => it.region).filter(Boolean));
  el.insertAdjacentHTML("beforeend", tiles([
    { label: "Camps & bases", value: int(insts.length), sub: `${int(insts.filter((it) => it.tier === "major").length)} major · in ${int(regionsWith.size)} regions`, color: "#a9c3d6" },
    P && fin(P.total)
      ? { label: "Personnel", value: count3(P.total), sub: `${fin(P.regular) ? `Regular ${count3(P.regular)}` : ""}${fin(P.reserve) ? ` · Reserve ${count3(P.reserve)}` : ""}${fin(P.civilian) ? ` · Civilian ${count3(P.civilian)}` : ""}${nat.personnel_year ? ` (at ${nat.personnel_year})` : ""}` }
      : { label: "Personnel", value: "–", sub: "no published totals in the data yet" },
    { label: "Defence towns & presence", value: int(Object.keys(def.cities || {}).length),
      sub: `urban areas with a major camp or base${Object.values(def.cities || {}).some((c) => c.tier === "defence_town") ? ` · ${int(Object.values(def.cities || {}).filter((c) => c.tier === "defence_town").length)} Defence town` : ""}`,
      tip: plain(def.rule || "") },
  ]) + `<p class="adv-callout">${esc(plain(def.caveats || "No headcount is published for individual camps and bases."))}</p>`);

  // --- installations --------------------------------------------------------------------------------------------
  // --- national personnel (NZDF's own totals; never split by region or base) ------------------------------------
  const byService = P?.by_service || null;
  if (byService && Object.keys(byService).length) {
    const pBody = section(el, {
      title: "People in the Defence Force", kicker: esc(vint.personnel || "NZDF Annual Report"),
      note: `National totals by Service, as NZDF publishes them. ${esc(nat.personnel_note || "")} No figure here is split by region or by camp.`,
    });
    const order = ["army", "navy", "air_force", "other"];
    const svcRows = Object.entries(byService)
      .map(([id, x]) => ({ key: id, label: compById.get(id)?.name || SERVICE_NAME[id] || id, parts: Object.fromEntries(PERSONNEL_PARTS.map((p) => [p.key, fin(x[p.key]) ? x[p.key] : 0])), total: fin(x.total) ? x.total : null, text: fin(x.total) ? count3(x.total) : "–" }))
      .filter((r) => fin(r.total))
      .sort((a, b) => order.indexOf(a.key) - order.indexOf(b.key));
    stackedBars(pBody, { rows: svcRows, keys: PERSONNEL_PARTS, fmt: (v) => count3(v), ariaLabel: "Personnel by Service" });
    pBody.insertAdjacentHTML("beforeend", swatchLegend(PERSONNEL_PARTS)
      + (fin(P.reserve) && fin(P.total) ? `<p class="adv-note">Reserve Force: ${pct(P.reserve / P.total, 0)} of all personnel; civilian staff ${fin(P.civilian) ? pct(P.civilian / P.total, 0) : "–"}. NZDF-wide civilian staff are not part of any one Service.</p>` : ""));
  }

  const iBody = section(el, {
    title: "Camps and bases", kicker: esc(sitesV || "NZDF"),
    note: byArea
      ? `Each site of the curated list: circle area follows the land inside its boundary (capped at ${int(AREA_CAP)} km²; sites without a boundary are dots). ${esc(plain(def.rules?.tier))}`
      : `Each site of the curated list. No open boundary of a camp was found, so circles show each site's tier, not its size. ${esc(plain(def.rules?.tier))}`,
  });
  const counts = new Map();
  for (const it of insts) counts.set(it.component, (counts.get(it.component) || 0) + 1);
  const compChips = chips(iBody, {
    label: "Services",
    items: comps.filter((c) => counts.get(c.id)).map((c) => ({ key: c.id, label: c.name, color: c.color, count: counts.get(c.id) })),
    onChange: (on) => { st.comps = on; apply(); },
  });
  const tRow = mk("div", "adv-row");
  iBody.appendChild(tRow);
  segmented(tRow, {
    label: "Size", value: st.tier,
    options: [{ value: "major", label: "Major" }, { value: "big", label: "Major & bases" }, { value: "all", label: "Every site" }],
    onChange: (v) => { st.tier = v; apply(); },
  });
  const allBtn = mk("button", "adv-mini");
  allBtn.type = "button";
  allBtn.textContent = "All services";
  tRow.appendChild(allBtn);
  allBtn.addEventListener("click", () => { st.comps = new Set(comps.map((c) => c.id)); compChips.set(st.comps); apply(); });
  const regionChip = mk("div", "adv-row adv-filterbar");
  iBody.appendChild(regionChip);
  regionChip.addEventListener("click", (e) => { if (e.target.closest("[data-clear-region]")) setRegion(null); });
  const legend = mk("div");
  legend.innerHTML = byArea
    ? sizeLegend([10, 100, AREA_CAP], (v) => 14 * Math.sqrt(v / AREA_CAP), (v) => `${int(v)} km²`, "Circle area = land inside the boundary")
    : sizeLegend([TIER_VALUE.base, TIER_VALUE.major], (v) => 14 * Math.sqrt(v), (v) => (v === TIER_VALUE.major ? "Major" : "Base"), "Circle = tier (Defence employees nearby), not size");
  iBody.appendChild(legend);
  const instTable = createTable(iBody, {
    caption: "NZDF camps and bases", search: "Search sites, regions", rank: true, maxHeight: 280,
    searchText: (r) => `${r.name} ${r.region || ""} ${regionName(r.region) || ""} ${compById.get(r.component)?.name || ""}`,
    columns: [
      { key: "name", label: "Site", align: "l", width: "minmax(0,1.9fr)", value: (r) => r.name, html: (r) => `<i class="dot" style="background:${esc(compById.get(r.component)?.color || "#999")}"></i>${esc(r.name)}${r.joint ? ` <span class="sub">joint</span>` : ""}`, tip: (r) => `${r.name} · ${compById.get(r.component)?.name || r.component}` },
      { key: "component", label: "Service", align: "l", width: "minmax(0,.9fr)", hideBelow: 400, value: (r) => compById.get(r.component)?.name, text: (r) => compById.get(r.component)?.name || r.component },
      { key: "tier", label: "Tier", align: "l", width: "46px", value: (r) => ({ major: 0, base: 1, site: 2 })[r.tier], text: (r) => TIER_LABEL[r.tier] || r.tier || "–" },
      { key: "region", label: "Region", align: "l", width: "44px", value: (r) => r.region, text: (r) => r.region || "–", tip: (r) => regionName(r.region) || "" },
      byArea
        ? { key: "area", label: "Area", width: "minmax(0,.8fr)", value: (r) => r.area_km2, text: (r) => (fin(r.area_km2) ? `${count3(r.area_km2)} km²` : "–"), title: "Land inside the boundary (blank: no boundary)" }
        : { key: "emp", label: "Nearby ≈", width: "minmax(0,.8fr)", value: (r) => r.defence_emp, text: (r) => (fin(r.defence_emp) ? `≈${count3(r.defence_emp)}` : "–"), title: "Defence employees (Business Demography, ANZSIC06 O760) in the SA2 that holds the site: the neighbourhood, not the site's own headcount" },
    ],
    rows: [], sort: { key: "tier", dir: "asc" },
    onHover: (r) => {
      link.hover(r ? { cells: new Set(instCells(r)), label: r.name } : null);
      bubbles.setHot(r ? r.key : null);
    },
    onClick: (r) => flyTo(r),
  });
  function flyTo(r) {
    if (r.cells && r.cells.length > 2) {
      const b = app.highlightBounds({ cells: new Set(r.cells) });
      if (b) return frameBox(app, b, { pad: 60, maxScale: rpxScale(app, 75) });
    }
    focusPoint(app, r.x, r.y, Math.min(app.cam.maxScale, rpxScale(app, 75), Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3)));
  }

  // --- by region ------------------------------------------------------------------------------------------------
  const sBody = section(el, { title: "Sites by region", note: "Camps and bases in each region, by service. Click a region to filter the sites to it; click it again to clear." });
  const sHost = mk("div");
  sBody.appendChild(sHost);
  const compKeys = comps.filter((c) => counts.get(c.id)).map((c) => ({ key: c.id, label: c.name, color: c.color }));
  const byRegion = new Map();
  for (const it of insts) {
    if (!it.region) continue;
    const m = byRegion.get(it.region) || {};
    m[it.component] = (m[it.component] || 0) + 1;
    byRegion.set(it.region, m);
  }
  const stacks = stackedBars(sHost, {
    rows: [...byRegion].map(([abbr, parts]) => ({ key: abbr, label: regionName(abbr), parts, total: Object.values(parts).reduce((a, v) => a + v, 0), text: int(Object.values(parts).reduce((a, v) => a + v, 0)) })).sort((a, b) => b.total - a.total),
    keys: compKeys, fmt: (v) => int(v), ariaLabel: "Defence sites by region",
    onHover: (x) => {
      if (!x) return link.hover(null);
      const i = regionIdx(x.row.key);
      link.hover(i != null ? { regions: new Set([i]), dimOthers: true, label: x.row.label } : null);
    },
    onClick: (x) => setRegion(st.region === x.row.key ? null : x.row.key, true),
  });
  if (compKeys.length > 1) sBody.insertAdjacentHTML("beforeend", swatchLegend(compKeys));

  // --- urban areas with a defence presence (data key: cities; tier ids defence_town / presence) -----------------
  const tierLabel = (t) => def.city_tiers?.[t] || (t === "defence_town" ? "Defence town" : "Defence presence");
  const gBody = section(el, { title: "Urban areas with a defence presence", note: esc(def.rule || "") });
  const camps = Object.entries(def.cities || {}).map(([id, c]) => ({ ...c, key: id, row: fuas.byKey.get(id) })).filter((g) => g.row);
  let gTable = null;
  if (camps.length) {
    gTable = createTable(gBody, {
      caption: "Urban areas with a defence presence", rank: true, maxHeight: 250, search: "Search urban areas",
      searchText: (g) => g.row.name,
      columns: [
        { key: "name", label: "Urban area", align: "l", width: "minmax(0,1.8fr)", value: (g) => g.row.name, html: (g) => `${esc(g.row.name)} <span class="sub">${esc(g.row.sub)}</span>`, tip: (g) => `${g.row.name}: ${(g.installations || []).map((id) => instByKey.get(id)?.name || id).join(", ")}` },
        { key: "tier", label: "Tier", align: "l", width: "minmax(0,.8fr)", value: (g) => (g.tier === "defence_town" ? 0 : 1), text: (g) => `${tierLabel(g.tier)}${g.naval ? " ⚓" : ""}` },
        { key: "emp", label: "Defence staff ≈", short: "Defence staff", value: (g) => g.defence_emp, text: (g) => (fin(g.defence_emp) ? `≈${count3(g.defence_emp)}` : "–"), title: "Business Demography employees in ANZSIC06 O760 Defence, at the workplace (randomly rounded)" },
        { key: "share", label: "Share", value: (g) => g.share, text: (g) => pct(g.share), title: "Share of the urban area's employees", bar: { max: Math.max(...camps.map((g) => g.share || 0), 0.01), color: "rgba(135,150,171,.35)" } },
      ],
      rows: camps, sort: { key: "share", dir: "desc" },
      onHover: (g) => link.hover(g ? rowsHighlight(fuas, [g.row]) : null),
      onClick: (g) => fuas.focus(g.row),
    });
    gBody.insertAdjacentHTML("beforeend", `<p class="adv-note">⚓ naval: the urban area's Navy sites count more Defence employees around them than its other sites. Defence staff are Business Demography employees in ANZSIC06 O760 Defence summed over the urban area's SA2s, where they work (randomly rounded, ≈).</p>`);
  } else gBody.insertAdjacentHTML("beforeend", `<p class="adv-empty">No urban area has a major camp or base in this data.</p>`);

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, def.sources || ["nzdf_sites"], [
    esc(plain(def.caveats || "")),
    "The site list is curated by this project from public sources; each position names its source. It describes where the Defence Force is, not what it does there.",
    "Tiers come from Stats NZ's count of Defence employees in the SA2 around each site, never from an NZDF headcount by base (none is published). Reservists who were not paid that month are not in that count.",
    "Personnel are NZDF's national totals by Service; they are not split by region or base. There are no spending figures in this layer.",
    ...(def.rules?.positions ? [esc(plain(def.rules.positions))] : []),
  ].filter(Boolean)));

  // --- map ------------------------------------------------------------------------------------------------------
  const bubbles = ctx.bubbles("bases", {
    rMax: 14, minR: 2.6, alpha: 0.6,
    tip: (b) => {
      const it = b.it, c = compById.get(it.component);
      return `<b>${esc(it.name)}</b><br>${esc(c?.name || it.component)} · ${esc(TIER_LABEL[it.tier] || it.tier || "")}${fin(it.area_km2) ? ` · ${count3(it.area_km2)} km²` : ""}${it.region ? ` · ${esc(regionName(it.region))}` : ""}${it.note ? `<br><span class="sub">${esc(it.note)}</span>` : ""}`;
    },
    onHover: (b) => {
      instTable.setHot(b ? b.key : null);
      link.hover(b && b.it.cells?.length ? { cells: new Set(b.it.cells), noBeacon: true } : null);
    },
    onClick: (b) => { instTable.setHot(b.key); flyTo(b.it); },
  });

  function visible() {
    return insts.filter((it) => st.comps.has(it.component) && (st.tier === "all" || it.tier === "major" || (st.tier === "big" && it.tier === "base")) && (!st.region || it.region === st.region));
  }
  function setRegion(abbr, fly = false) {
    st.region = abbr;
    stacks.setSelected(abbr || null);
    apply();
    const i = abbr ? regionIdx(abbr) : null;
    if (i != null && fly) {
      const b = app.highlightBounds({ regions: new Set([i]) });
      if (b) frameBox(app, b, { pad: 30, maxScale: rpxScale(app, 65) });
    }
  }
  function apply() {
    const vis = visible();
    instTable.setRows(vis);
    bubbles.set(vis.map((it) => ({ key: it.key, x: it.x, y: it.y, value: byArea ? (fin(it.area_km2) ? Math.min(AREA_CAP, it.area_km2) : 0) : TIER_VALUE[it.tier] ?? TIER_VALUE.site, color: compById.get(it.component)?.color || "#999", it })), { vMax: byArea ? AREA_CAP : 1 });
    const i = st.region ? regionIdx(st.region) : null;
    link.base(i != null ? { regions: new Set([i]), dimOthers: true } : null);
    regionChip.innerHTML = st.region
      ? `<span class="adv-fchip">Region: <b>${esc(regionName(st.region))}</b> · ${int(vis.length)} sites<button type="button" data-clear-region aria-label="Clear the region filter">✕</button></span>`
      : "";
  }
  apply();

  return {
    onMapHover(h) {
      const owner = h.cell >= 0 ? app.w.raw.owner[h.cell] : -1;
      const abbr = owner >= 0 ? rgLevel.rows[owner]?.key : null;
      stacks.setHot(abbr || null);
      // A site drawn by the map-art layer names its record; otherwise the restricted ground under the pointer.
      const inst = h.item?.kind === "fort" ? instByKey.get(h.item.data?.id) : h.cell >= 0 ? cellInst.get(h.cell) : null;
      if (inst) instTable.setHot(inst.key);
      const m = h.cell >= 0 ? fuas.rowAtCell(h.cell) : null;
      gTable?.setHot(m && def.cities?.[m.key] ? m.key : null, false);
    },
    onMapClick(ev) {
      const fort = ev.item?.kind === "fort" ? instByKey.get(ev.item.data?.id) : null;
      if (fort) { instTable.setHot(fort.key); flyTo(fort); return true; }
      // A click on a region (not a city) filters the sites to it; a second click clears it.
      if (ev.city || ev.region == null) return false;
      const abbr = rgLevel.rows[ev.region]?.key;
      if (!abbr) return false;
      setRegion(st.region === abbr ? null : abbr);
      return true;
    },
    onEscape() {
      if (st.region) { setRegion(null); return true; }
      return false;
    },
  };
}
