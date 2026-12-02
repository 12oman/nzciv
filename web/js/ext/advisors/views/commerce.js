// Commerce advisor ("Master of Trade"): freight routes between the regions (trade.json, National Freight Demand Study
// 2017/18; optional), the ports and airports and the road and rail network (infrastructure.json). Freight is in
// tonnes; the study has no values, so there are no dollars here. Port tonnage and domestic airport passengers have no
// open source: ports and regional airports are drawn as plain dots, and only the counts a row carries are shown.
import { esc, fin, el as mk, withAlpha } from "../core/util.js";
import { int, pct, count3 } from "../core/fmt.js";
import { barList, shareBar, swatchLegend, sizeLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, segmented, sourcesHtml } from "../core/view.js";
import { frameBox, focusPoint, rpxScale } from "../core/frame.js";

// Route colours by mode (original palette: ochre road, iron rail, blue coastal shipping; spares for other modes).
const MODE_COLOR = { road: "#d9a457", rail: "#a3acb8", coastal: "#4f9ad6", air: "#c9a0e0", multiple: "#8fcbb8", pipeline: "#b0703e", other: "#9a9aa8" };
const PORT_COLOR = "#4f9ad6", AIR_COLOR = "#e6cf86";
const KT = 1000; // trade.json weights are thousand tonnes
const tonnes = (t) => (Number.isFinite(t) ? `${count3(t)} t` : "–");
const HARBOUR_ORDER = { large: 0, medium: 1, small: 2, "very small": 3 };

// "year ended September 2026" in passengers_basis → "year to Sep 2026" (the period, so a current year never reads as
// a finished calendar year).
const periodOf = (a) => {
  const m = /year ended (\w{3})\w* (\d{4})/i.exec(a?.passengers_basis || "");
  return m ? `year to ${m[1]} ${m[2]}` : null;
};

export async function mount(ctx) {
  const { app, el, link, data } = ctx;
  const [trade, infra] = await Promise.all([app.loadData("trade"), app.loadData("infrastructure")]);
  if (!trade && !infra) {
    el.innerHTML = `<p class="adv-empty pad">Roads, rail, ports, airports and freight come to the map in a later update, so the Master of Trade has nothing to report yet.</p>`;
    return {};
  }
  const grid = app.w.grid;
  const fuas = data.levels.fuas;
  const api = { hotRoute: null };

  // --- headline -------------------------------------------------------------------------------------------------
  const nt = trade?.national_tonnes_k || {};
  const ap = trade?.approx ? "≈" : "";
  const topPort = [...(infra?.ports || [])].filter((p) => fin(p.tonnes)).sort((a, b) => b.tonnes - a.tonnes)[0];
  const topAir = [...(infra?.airports || [])].filter((a) => fin(a.passengers)).sort((a, b) => b.passengers - a.passengers)[0];
  const intlOnly = (a) => /international/i.test(a?.passengers_basis || "") && !/domestic passengers included/i.test(a?.passengers_basis || "");
  el.insertAdjacentHTML("beforeend", tiles([
    { label: "Freight between regions", value: fin(nt.inter_regional) ? `${ap}${tonnes(nt.inter_regional * KT)}` : "–", sub: trade ? `${trade.period || trade.year || "a year"}${fin(nt.total) ? ` · ${ap}${tonnes(nt.total * KT)} in all` : ""}` : "coming in a later update" },
    topPort
      ? { label: "Busiest port", value: tonnes(topPort.tonnes), sub: `${topPort.name}${topPort.year ? `, ${topPort.year}` : ""}` }
      : { label: "Ports", value: infra ? int((infra.ports || []).length) : "–", sub: "mapped; no open tonnage by port" },
    { label: topAir && intlOnly(topAir) ? "International arrivals" : "Busiest airport", value: topAir ? `${topAir.approx ? "≈" : ""}${count3(topAir.passengers)}` : "–", sub: topAir ? `${topAir.name}${periodOf(topAir) ? `, ${periodOf(topAir)}` : topAir.year ? `, ${topAir.year}` : ""}` : "no passenger counts yet" },
  ]) + (trade ? `<p class="adv-callout">Freight is from the National Freight Demand Study, in tonnes moved between regions in a year (modelled estimates, ≈): what moves between places, not what each place produces. The study has no values in dollars and no tonne-km by region pair.</p>` : ""));

  // --- trade routes ---------------------------------------------------------------------------------------------
  let routes = [], zoneById = new Map(), routeCells = new Map(), overlayOff = null;
  const zoneOfRegion = new Map();
  const st = { mode: null, zone: null, route: null };
  let routeBars = null, zTable = null;
  const rDetail = mk("div", "adv-detail");
  if (trade) {
    zoneById = new Map((trade.zones || []).map((z) => [z.id, z]));
    for (const z of trade.zones || []) for (const a of z.regions?.length ? z.regions : [z.id]) zoneOfRegion.set(a, z.id);
    const modeName = new Map((trade.modes || []).map((m) => [m.id, m.name]));
    const comm = trade.commodities || {};
    const zName = (id) => zoneById.get(id)?.short || zoneById.get(id)?.name || id;
    routes = (trade.routes || []).map((r) => {
      const pts = (r.path || []).filter((c) => c >= 0 && c < grid.size).map((c) => [grid.cx(c), grid.cy(c)]);
      return { ...r, key: `${r.a}-${r.b}`, label: `${zName(r.a)} ⇄ ${zName(r.b)}`, pts, path2d: smoothPath(pts) };
    });
    routes.forEach((r) => { for (const c of r.path || []) { if (!routeCells.has(c)) routeCells.set(c, []); routeCells.get(c).push(r); } });
    for (const list of routeCells.values()) list.sort((a, b) => (b.tonnes_k || 0) - (a.tonnes_k || 0));
    const vMax = Math.max(1, ...routes.map((r) => r.tonnes_k || 0));

    const rBody = section(el, { title: "Trade routes", kicker: esc(trade.vintage || ""), note: `${esc(trade.rule || "")}` });
    // Mode mix of the routes, tonnage-weighted.
    const modeTot = {};
    for (const r of routes) for (const [m, s] of Object.entries(r.modes || {})) modeTot[m] = (modeTot[m] || 0) + (s || 0) * (r.tonnes_k || 0);
    const modeParts = (trade.modes || []).map((m) => ({ key: m.id, label: m.name, value: modeTot[m.id] || 0, color: MODE_COLOR[m.id] || "#999", text: tonnes((modeTot[m.id] || 0) * KT) })).filter((p) => p.value > 0);
    rBody.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">How the ${routes.length} routes' freight moves (by tonnes)</h4>`);
    const modeBar = shareBar(rBody, {
      parts: modeParts,
      onHover: (p) => { api.modeHot = p ? p.key : null; redraw(); },
      onClick: (p) => setMode(st.mode === p.key ? null : p.key),
    });
    const fRow = mk("div", "adv-row adv-filterbar");
    rBody.appendChild(fRow);
    fRow.addEventListener("click", (e) => {
      if (e.target.closest("[data-clear-mode]")) setMode(null);
      if (e.target.closest("[data-clear-zone]")) setZone(null);
    });
    const rHost = mk("div");
    rBody.appendChild(rHost);
    rBody.appendChild(rDetail);
    rBody.insertAdjacentHTML("beforeend", `<p class="adv-note">${esc(trade.path_note || "")} Line width follows tonnes; colour, the main mode (coastal shipping dashed).</p>${swatchLegend((trade.modes || []).filter((m) => modeTot[m.id] > 0).map((m) => ({ label: m.name, color: MODE_COLOR[m.id] })))}`);

    const routeHighlight = (r) => {
      const za = zoneById.get(r.a), zb = zoneById.get(r.b);
      const cells = new Set();
      const cities = new Set();
      for (const z of [za, zb]) {
        if (z?.anchor?.city) cities.add(z.anchor.city);
        for (const id of z?.cities || []) for (const c of fuas.byKey.get(id)?.ref.footprint || []) cells.add(c);
      }
      return { cells, cities, label: r.label };
    };
    const visibleRoutes = () => routes.filter((r) => (!st.mode || r.top_mode === st.mode) && (!st.zone || r.a === st.zone || r.b === st.zone));
    const drawRoutes = () => {
      const vis = visibleRoutes();
      rHost.innerHTML = "";
      routeBars = barList(rHost, {
        rank: !st.mode && !st.zone, ariaLabel: "Largest freight routes", max: vMax,
        rows: vis.map((r) => ({
          key: r.key, label: r.label, value: r.tonnes_k, text: `${r.approx ? "≈" : ""}${tonnes(r.tonnes_k * KT)}`, color: MODE_COLOR[r.top_mode],
          sub: [modeName.get(r.top_mode) || r.top_mode, r.top_commodity ? comm[r.top_commodity] || r.top_commodity : null].filter(Boolean).join(" · "), full: `#${r.rank} ${zoneById.get(r.a)?.name || r.a} ⇄ ${zoneById.get(r.b)?.name || r.b}`,
        })),
        selected: st.route?.key,
        onHover: (row) => {
          const r = row ? routes.find((x) => x.key === row.key) : null;
          setHotRoute(r);
          link.hover(r ? routeHighlight(r) : null);
        },
        onClick: (row) => selectRoute(routes.find((x) => x.key === row.key)),
      });
      fRow.innerHTML = (st.mode ? `<span class="adv-fchip">Mode: <b>${esc(modeName.get(st.mode) || st.mode)}</b><button type="button" data-clear-mode aria-label="Clear the mode filter">✕</button></span>` : "")
        + (st.zone ? `<span class="adv-fchip">Region: <b>${esc(zName(st.zone))}</b> · ${vis.length} routes<button type="button" data-clear-zone aria-label="Clear the region filter">✕</button></span>` : "");
      if (!vis.length) rHost.innerHTML = `<p class="adv-empty">None of the ${routes.length} largest routes${st.zone ? " touches this region" : ""}${st.mode ? " goes mainly by this mode" : ""}.</p>`;
      modeBar.setSelected(st.mode);
      redraw();
    };
    function setMode(m) { st.mode = m; drawRoutes(); }
    function setZone(id) {
      st.zone = id;
      drawRoutes();
      zTable?.setSelected(id ? new Set([id]) : null);
      const z = id ? zoneById.get(id) : null;
      if (z) {
        const h = zoneHighlight(z);
        link.base({ ...h, dimOthers: true }, { frame: true });
      } else link.base(null);
      drawZoneDetail();
    }
    function selectRoute(r) {
      st.route = st.route === r ? null : r;
      routeBars?.setSelected(st.route?.key ?? null);
      drawRouteDetail();
      redraw();
      if (st.route) frameRoute(st.route);
    }
    function frameRoute(r) {
      if (!r.pts.length) return;
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (const [x, y] of r.pts) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
      const R = Math.max(grid.R * 3, 15); // km
      frameBox(app, { x0: x0 - R, y0: y0 - R, x1: x1 + R, y1: y1 + R }, { pad: 40, maxScale: rpxScale(app, 65) });
    }
    function drawRouteDetail() {
      const r = st.route;
      if (!r) { rDetail.innerHTML = ""; return; }
      const parts = Object.entries(r.modes || {}).filter(([, s]) => s > 0).sort((a, b) => b[1] - a[1]);
      rDetail.innerHTML = `<div class="adv-card-detail">
        <h4 class="adv-h4">#${r.rank} ${esc(zoneById.get(r.a)?.name || r.a)} ⇄ ${esc(zoneById.get(r.b)?.name || r.b)}</h4>
        ${tiles([
          { label: "Freight", value: `${r.approx ? "≈" : ""}${tonnes(r.tonnes_k * KT)}`, sub: "a year, both directions" },
          { label: "Freight work", value: fin(r.tkm_m) ? `${count3(r.tkm_m * 1e6)} tkm` : "–", sub: "tonne-km" },
          { label: "Distance", value: fin(r.dist_km) ? `${int(r.dist_km)} km` : "–", sub: "between the anchor cities" },
        ])}
        <p class="adv-note"><b>By mode:</b> ${parts.map(([m, s]) => `${esc(modeName.get(m) || m)} ${pct(s)}`).join(" · ")}.${r.top_commodity ? ` <b>Largest commodity:</b> ${esc(comm[r.top_commodity] || r.top_commodity)}.` : ""}</p>
        <button type="button" class="adv-mini" data-unpin>Close</button></div>`;
      rDetail.querySelector("[data-unpin]").addEventListener("click", () => selectRoute(st.route));
    }

    // Zones table.
    const zBody = section(el, {
      title: "Freight by region",
      note: "Tonnes of freight that stay inside each region, and that move to and from the other regions, in a year. Hover to outline a region's urban areas; click to see its routes and partners.",
    });
    const zoneHighlight = (z) => {
      const cells = new Set();
      for (const id of z.cities || []) for (const c of fuas.byKey.get(id)?.ref.footprint || []) cells.add(c);
      if (!cells.size && z.anchor?.cell != null) cells.add(z.anchor.cell);
      return { cells, cities: z.anchor?.city ? new Set([z.anchor.city]) : undefined, label: z.name };
    };
    const zones = (trade.zones || []).map((z) => ({ ...z, key: z.id }));
    zTable = createTable(zBody, {
      caption: "Freight by region", rank: true, maxHeight: 260, search: "Search regions",
      searchText: (z) => `${z.name} ${z.id}`,
      columns: [
        { key: "name", label: "Region", align: "l", width: "minmax(0,1.9fr)", value: (z) => z.short || z.name, html: (z) => `${esc(z.short || z.name)} <span class="sub">${esc(z.id)}</span>`, tip: (z) => z.name },
        { key: "within", label: "Within", value: (z) => z.totals_tonnes_k?.within, text: (z) => (fin(z.totals_tonnes_k?.within) ? `${ap}${tonnes(z.totals_tonnes_k.within * KT)}` : "–"), title: "Freight that starts and ends inside the region" },
        { key: "other", label: "To & from regions", short: "To & from other regions", value: (z) => z.totals_tonnes_k?.other_zones, text: (z) => (fin(z.totals_tonnes_k?.other_zones) ? `${ap}${tonnes(z.totals_tonnes_k.other_zones * KT)}` : "–"), bar: { max: Math.max(...zones.map((z) => z.totals_tonnes_k?.other_zones || 0), 1), color: "rgba(47,164,184,.3)" } },
      ],
      rows: zones, sort: { key: "other", dir: "desc" },
      onHover: (z) => link.hover(z ? zoneHighlight(z) : null),
      onClick: (z) => setZone(st.zone === z.id ? null : z.id),
    });
    const zDetail = mk("div", "adv-detail");
    zBody.appendChild(zDetail);
    function drawZoneDetail() {
      const z = st.zone ? zoneById.get(st.zone) : null;
      if (!z) { zDetail.innerHTML = ""; return; }
      zDetail.innerHTML = `<div class="adv-card-detail"><h4 class="adv-h4">${esc(z.name)}</h4>
        <p class="adv-note">${(z.regions || []).length > 1 ? `One zone in the study: ${esc(z.regions.map((a) => app.data.regions?.find((x) => x.abbr === a)?.name || a).join(", "))} · ` : ""}${fin(z.tas) ? `${int(z.tas)} territorial authorities · ` : ""}urban areas: ${(z.cities || []).slice(0, 6).map((id) => esc(fuas.byKey.get(id)?.name || id)).join(", ") || "none"}${(z.cities || []).length > 6 ? "…" : ""}</p>
        <h4 class="adv-h4">Top partner regions</h4><div class="adv-zp"></div></div>`;
      barList(zDetail.querySelector(".adv-zp"), {
        compact: true, ariaLabel: "Top partner zones",
        rows: (z.partners || []).map(([id, v, m]) => ({ key: id, label: zoneById.get(id)?.name || id, value: v, text: `${ap}${tonnes(v * KT)}`, sub: modeName.get(m) || m, color: MODE_COLOR[m] })),
        onHover: (row) => { const pz = row ? zoneById.get(row.key) : null; link.hover(pz ? zoneHighlight(pz) : null); },
        onClick: (row) => { if (zoneById.has(row.key)) setZone(row.key); },
      });
    }

    // The routes overlay: all visible routes (unless the map-art layer already draws them), the hovered one on top.
    const tradeLayerOn = () => {
      try { return (app.staticLayers?.() || []).some((l) => /trade/i.test(l.id) && (typeof l.visible !== "function" || l.visible())); } catch { return false; }
    };
    const overlay = {
      id: "adv-commerce-routes", z: 18, space: "world",
      draw(ctx2, cam) {
        const s = cam.scale;
        ctx2.save();
        ctx2.lineCap = "round";
        ctx2.lineJoin = "round";
        const vis = visibleRoutes();
        const hot = api.hotRoute || st.route;
        if (!tradeLayerOn()) {
          for (const r of vis) {
            if (r === hot) continue;
            const wpx = 1.2 + 4.5 * Math.sqrt((r.tonnes_k || 0) / vMax);
            const faded = api.modeHot && r.top_mode !== api.modeHot;
            ctx2.setLineDash(r.top_mode === "coastal" ? [6 / s, 4 / s] : []);
            ctx2.strokeStyle = "rgba(10,8,4,.55)";
            ctx2.lineWidth = (wpx + 2) / s;
            if (!faded) ctx2.stroke(r.path2d);
            ctx2.strokeStyle = withAlpha(MODE_COLOR[r.top_mode] || "#999", faded ? 0.18 : 0.85);
            ctx2.lineWidth = wpx / s;
            ctx2.stroke(r.path2d);
          }
        }
        if (hot) {
          ctx2.setLineDash([]);
          const wpx = 2.5 + 5 * Math.sqrt((hot.tonnes_k || 0) / vMax);
          ctx2.strokeStyle = "rgba(10,8,4,.9)";
          ctx2.lineWidth = (wpx + 4) / s;
          ctx2.stroke(hot.path2d);
          ctx2.strokeStyle = "#ffd36a";
          ctx2.lineWidth = wpx / s;
          ctx2.stroke(hot.path2d);
          for (const p of [hot.pts[0], hot.pts[hot.pts.length - 1]]) {
            if (!p) continue;
            ctx2.beginPath();
            ctx2.arc(p[0], p[1], 5 / s, 0, Math.PI * 2);
            ctx2.fillStyle = "#fff3c4";
            ctx2.fill();
            ctx2.strokeStyle = "rgba(10,8,4,.9)";
            ctx2.lineWidth = 1.5 / s;
            ctx2.stroke();
          }
        }
        ctx2.restore();
      },
    };
    overlayOff = app.registerOverlay(overlay);
    ctx.cleanup(() => overlayOff?.());
    function setHotRoute(r) {
      if (api.hotRoute === r) return;
      api.hotRoute = r || null;
      redraw();
    }
    api.setHotRoute = setHotRoute;
    api.selectRoute = selectRoute;
    api.drawRoutes = drawRoutes;
    drawRoutes();
  }
  function redraw() { app.requestDraw(); }

  // --- ports and airports -----------------------------------------------------------------------------------------
  let portBars = null, airBars = null, portBubbles = null, airBubbles = null;
  if (infra) {
    const v = infra.vintage || {};
    const pBody = section(el, { title: "Ports", kicker: esc(v.ports || ""), note: esc(infra.rules?.ports || "Total cargo through each port, in tonnes a year.") });
    const ports = (infra.ports || []).map((p) => ({ ...p, key: `p${p.id}` }));
    const portHover = (p) => {
      link.hover(p ? { cells: new Set(p.cell != null ? [p.cell] : []), label: p.name } : null);
      portBubbles?.setHot(p ? p.key : null);
    };
    const pList = ports.filter((p) => fin(p.tonnes)).sort((a, b) => b.tonnes - a.tonnes).slice(0, 15);
    if (pList.length) {
      portBars = barList(pBody, {
        rank: true, ariaLabel: "Busiest ports by tonnage",
        rows: pList.map((p) => ({ key: p.key, label: p.name, value: p.tonnes, text: tonnes(p.tonnes), sub: [p.region, p.year].filter(Boolean).join(" · "), color: PORT_COLOR })),
        onHover: (r) => portHover(r ? ports.find((p) => p.key === r.key) : null),
        onClick: (r) => flyTo(ports.find((p) => p.key === r.key)),
      });
      pBody.insertAdjacentHTML("beforeend", `<p class="adv-note">Top ${pList.length} of ${int(ports.length)} ports, by total cargo (tonnes)${pList[0]?.basis ? `: ${esc(pList[0].basis)}` : ""}.</p>`);
    } else {
      // No tonnage in this build: list the ports by harbour size (World Port Index), not ranked by cargo.
      const pl = [...ports].sort((a, b) => (HARBOUR_ORDER[a.harbour_size] ?? 9) - (HARBOUR_ORDER[b.harbour_size] ?? 9) || a.name.localeCompare(b.name));
      portBars = barList(pBody, {
        compact: true, ariaLabel: "Ports by harbour size",
        rows: pl.map((p) => ({ key: p.key, label: p.name, value: 4 - (HARBOUR_ORDER[p.harbour_size] ?? 3.5), text: p.harbour_size ? `${p.harbour_size} harbour` : "–", sub: [p.region, p.type].filter(Boolean).join(" · "), color: PORT_COLOR })),
        max: 4,
        onHover: (r) => portHover(r ? ports.find((p) => p.key === r.key) : null),
        onClick: (r) => flyTo(ports.find((p) => p.key === r.key)),
      });
      pBody.insertAdjacentHTML("beforeend", `<p class="adv-note">${int(ports.length)} ports, by the World Port Index's harbour size (a physical class, not traffic); no cargo tonnage by port has an open source, so they are not ranked.</p>`);
    }

    const aBody = section(el, { title: "Airports", kicker: esc(v.airports || ""), note: esc(infra.rules?.airports || "") });
    const airports = (infra.airports || []).map((a) => ({ ...a, key: `a${a.id}` }));
    const aHost = mk("div");
    aBody.appendChild(aHost);
    const airHover = (a) => {
      link.hover(a ? { cells: new Set(a.cell != null ? [a.cell] : []), label: `${a.id} · ${a.name}` } : null);
      airBubbles?.setHot(a ? a.key : null);
    };
    const aList = airports.filter((a) => fin(a.passengers)).sort((a, b) => b.passengers - a.passengers).slice(0, 15);
    if (aList.length) {
      airBars = barList(aHost, {
        rank: true, ariaLabel: "Busiest airports by passengers",
        rows: aList.map((a) => ({
          key: a.key, label: `${a.id} ${a.city || a.name}`, full: a.name, value: a.passengers,
          text: `${a.approx ? "≈" : ""}${count3(a.passengers)}`, sub: infra.hubs?.[a.hub] || "", color: AIR_COLOR,
        })),
        onHover: (r) => airHover(airports.find((a) => a.key === r?.key) || null),
        onClick: (r) => flyTo(airports.find((a) => a.key === r.key)),
      });
      aHost.insertAdjacentHTML("beforeend", `<p class="adv-note">Passengers in the year${aList[0]?.passengers_basis ? `: ${esc(aList[0].passengers_basis)}` : ""}. There is no airport cargo series.</p>`);
    } else aHost.insertAdjacentHTML("beforeend", `<p class="adv-empty">${int(airports.length)} airports with scheduled flights are mapped, but no passenger counts are published with them yet.</p>`);
    const noPax = airports.filter((a) => !fin(a.passengers)).sort((a, b) => a.name.localeCompare(b.name));
    if (noPax.length) {
      aHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${int(noPax.length)} more airports with scheduled flights <span class="sub">no open passenger count</span></h4>`);
      const extra = mk("div", "adv-chiplist");
      extra.innerHTML = noPax.map((a) => `<button type="button" class="adv-mini" data-air="${esc(a.key)}" title="${esc(`${a.name}${a.city ? `, ${a.city}` : ""}`)}">${esc(a.city || a.name)} <span class="sub">${esc(a.id)}</span></button>`).join(" ");
      aHost.appendChild(extra);
      const find = (e) => airports.find((a) => a.key === e.target.closest("[data-air]")?.dataset.air) || null;
      extra.addEventListener("pointerover", (e) => airHover(find(e)));
      extra.addEventListener("pointerleave", () => airHover(null));
      extra.addEventListener("click", (e) => { const a = find(e); if (a) flyTo(a); });
    }

    // On the map: circles for ports (tonnes) and airports (passengers).
    const mBody = section(el, { title: "On the map" });
    let show = "both";
    segmented(mBody, {
      label: "Show", value: show,
      options: [{ value: "both", label: "Ports & airports" }, { value: "ports", label: "Ports" }, { value: "air", label: "Airports" }, { value: "none", label: "Routes only" }],
      onChange: (x) => { show = x; drawSites(); },
    });
    const sizeBox = mk("div");
    mBody.appendChild(sizeBox);
    portBubbles = ctx.bubbles("ports", {
      rMax: 20, alpha: 0.5,
      tip: (b) => `<b>${esc(b.it.name)}</b><br>Port${fin(b.it.tonnes) ? ` · <b>${tonnes(b.it.tonnes)}</b>${b.it.year ? ` (${b.it.year})` : ""}${b.it.rank ? ` · rank ${b.it.rank}` : ""}` : `${b.it.harbour_size ? ` · ${esc(b.it.harbour_size)} harbour` : ""} · no tonnage`}`,
      onHover: (b) => portBars?.setHot(b ? b.key : null),
      onClick: (b) => { portBars?.setHot(b.key); flyTo(b.it); },
    });
    airBubbles = ctx.bubbles("airports", {
      rMax: 16, alpha: 0.5,
      tip: (b) => `<b>${esc(b.it.id)} · ${esc(b.it.name)}</b><br>${esc(infra.hubs?.[b.it.hub] || "Airport")}${fin(b.it.passengers) ? ` · <b>${b.it.approx ? "≈" : ""}${count3(b.it.passengers)}</b> ${intlOnly(b.it) ? "international arrivals" : "passengers"}` : " · no passenger count"}`,
      onHover: (b) => airBars?.setHot(b ? b.key : null),
      onClick: (b) => { airBars?.setHot(b.key); flyTo(b.it); },
    });
    function drawSites() {
      const pMax = Math.max(1, ...ports.map((p) => p.tonnes || 0)), aMax = Math.max(1, ...airports.map((a) => a.passengers || 0));
      // Sites without a figure are small fixed dots (a share of the largest circle), never sized as 0.
      const anyT = ports.some((p) => fin(p.tonnes)), anyP = airports.some((a) => fin(a.passengers));
      portBubbles.set(show === "both" || show === "ports" ? ports.map((p) => ({ key: p.key, x: p.x, y: p.y, value: fin(p.tonnes) ? p.tonnes : pMax * 0.02, color: PORT_COLOR, it: p })) : [], { vMax: pMax });
      airBubbles.set(show === "both" || show === "air" ? airports.map((a) => ({ key: a.key, x: a.x, y: a.y, value: fin(a.passengers) ? a.passengers : aMax * 0.02, color: AIR_COLOR, it: a })) : [], { vMax: aMax });
      const paxLabel = airports.some((a) => fin(a.passengers) && !intlOnly(a)) ? "passengers" : "international arrivals";
      sizeBox.innerHTML = (show === "both" || show === "ports" ? (anyT ? sizeLegend([1e6, 1e7].filter((x) => x <= pMax * 1.2), (x) => 20 * Math.sqrt(x / pMax), (x) => tonnes(x), "Ports (blue): tonnes") : `<p class="adv-note">Ports (blue dots): no tonnage, so all are drawn the same size.</p>`) : "")
        + (show === "both" || show === "air" ? (anyP ? sizeLegend([1e5, 1e6].filter((x) => x <= aMax * 1.2), (x) => 16 * Math.sqrt(x / aMax), (x) => count3(x), `Airports (gold): ${paxLabel}; small dots: no count`) : "") : "");
    }
    drawSites();

    // Roads and rail: the counts and rules (the map-art layers draw them; switches live in the Map menu).
    const nBody = section(el, { title: "Roads, rail and the ferry", open: false });
    const nRoad = [], nRail = [];
    for (const r of infra.roads || []) nRoad[r[2]] = (nRoad[r[2]] || 0) + 1;
    for (const r of infra.rail || []) nRail[r[2]] = (nRail[r[2]] || 0) + 1;
    const toggles = (() => { try { return app.ui.mapToggles?.() || []; } catch { return []; } })();
    nBody.innerHTML = `<p class="adv-note">${(infra.road_classes || []).map((c, i) => `<b>${esc(c.name)}</b>: ${int(nRoad[i] || 0)} hex links`).join(" · ")}<br>${(infra.rail_tiers || []).map((c, i) => `<b>${esc(c.name)}</b>: ${int(nRail[i] || 0)} hex links`).join(" · ")}</p>
      <p class="adv-note">${esc(infra.rules?.roads || "")}</p><p class="adv-note">${esc(infra.rules?.rail || "")}</p><p class="adv-note">${esc(infra.rules?.ferry || "")}</p>
      ${toggles.length ? `<p class="adv-note">Switch the road, rail and site art on or off from the <b>Map</b> menu beside Resources.</p>` : ""}`;
  }
  function flyTo(p) {
    if (!p) return;
    focusPoint(app, p.x, p.y, Math.min(app.cam.maxScale, rpxScale(app, 75), Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3)));
  }

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, [...(trade?.sources || []), ...(infra?.sources || [])], [
    ...(trade ? [
      `Freight is from the ${esc(trade.vintage || "National Freight Demand Study")}, for ${esc(trade.period || String(trade.year || ""))}: modelled tonnes (≈), printed in the study to 0.1 million tonnes, of what moves between regions, not what each region produces.`,
      "The study gives a flow's origin and destination regions, not its route: the drawn line follows mapped roads, rail and the Cook Strait ferry as a drawing aid. A region's flows are drawn from its largest urban area.",
      "Routes count only flows between different zones, both directions together. Tasman, Nelson and Marlborough are one zone in the study. The Chatham Islands are off the network.",
    ] : ["Freight between regions is not shown yet: it needs the Ministry of Transport freight study."]),
    ...(infra ? [
      "Airport counts are what each row's basis says: in this build, Stats NZ short-term international arrivals for the four airports Stats NZ lists (visitors and returning residents, by the airport where they cleared Customs). Domestic passengers have no open official source, so the regional airports show no count.",
      "Ports carry cargo tonnage only where a sourced figure exists; there is no open, keyless port tonnage series, so ports are listed by harbour size and not ranked.",
      "Roads and rail are map art, not statistics: simplified alignments snapped to hexes.",
    ] : ["Roads, rail, ports and airports come to the map in a later update."]),
  ]));

  return {
    onMapHover(h) {
      if (h.item?.kind === "port") portBars?.setHot(`p${h.item.data?.id}`);
      if (h.item?.kind === "airport") airBars?.setHot(`a${h.item.data?.id}`);
      if (!routes.length) return;
      const list = h.cell >= 0 ? (routeCells.get(h.cell) || []).filter((r) => (!st.mode || r.top_mode === st.mode) && (!st.zone || r.a === st.zone || r.b === st.zone)) : [];
      const fromLayer = h.item?.kind === "route" ? routes.find((x) => x.a === h.item.data?.route?.a && x.b === h.item.data?.route?.b) : null;
      const r = fromLayer || list[0] || null;
      routeBars?.setHot(r ? r.key : null);
      // Only light the route up from the map when no circle is under the pointer (those have their own hover).
      api.setHotRoute?.(r);
      const z = h.cell >= 0 ? zoneOfCell(h.cell) : null;
      zTable?.setHot(z, false);
    },
    onMapClick(ev) {
      if (ev.item?.kind === "port" || ev.item?.kind === "airport") { flyTo(ev.item.data); return true; }
      const list = ev.item?.kind === "route" ? routes.filter((x) => x.a === ev.item.data?.route?.a && x.b === ev.item.data?.route?.b) : ev.cell >= 0 ? routeCells.get(ev.cell) || [] : [];
      const r = list.find((x) => (!st.mode || x.top_mode === st.mode) && (!st.zone || x.a === st.zone || x.b === st.zone));
      if (r && !ev.city) { api.selectRoute(r); return true; }
      return false;
    },
    onEscape() {
      if (st.route) { api.selectRoute(st.route); return true; }
      if (st.zone || st.mode) { st.zone = null; st.mode = null; link.base(null); api.drawRoutes?.(); zTable?.setSelected(null); return true; }
      return false;
    },
  };

  // Zones are regions or groups of regions (Tasman, Nelson and Marlborough are one zone): a hex belongs to the zone
  // that lists its owner region (the Chathams are in none).
  function zoneOfCell(cell) {
    const o = app.w.raw.owner[cell];
    const abbr = o >= 0 ? app.data.regions?.[o]?.abbr : null;
    return abbr ? zoneOfRegion.get(abbr) ?? null : null;
  }
}

/** A smooth Path2D through hex-centre points (quadratic curves through the midpoints), in km. */
function smoothPath(pts) {
  const p = new Path2D();
  if (!pts.length) return p;
  p.moveTo(pts[0][0], pts[0][1]);
  if (pts.length === 2) { p.lineTo(pts[1][0], pts[1][1]); return p; }
  for (let i = 1; i < pts.length - 1; i++) {
    const mx = (pts[i][0] + pts[i + 1][0]) / 2, my = (pts[i][1] + pts[i + 1][1]) / 2;
    p.quadraticCurveTo(pts[i][0], pts[i][1], mx, my);
  }
  const l = pts[pts.length - 1];
  p.lineTo(l[0], l[1]);
  return p;
}
