// City View "Connections": the urban area's tile improvements and trade, from infrastructure.json (ports, airports,
// state highway and rail links on the footprint) and trade.json (the National Freight Demand Study zone the urban
// area belongs to, its partner zones and the trade routes that start or end there). Both files load eagerly and are
// optional: undefined while loading, null when missing; every path below handles both.
//
//   cityHubs(m, inf) → [{kind: "airport"|"port", item}]   ports and scheduled airports whose cell is in the urban area
//   connectionsHtml(m, inf, trade, hubs) → HTML            the section body (hub rows carry data-hub="<index>")
import { esc, int } from "../../format.js";
import { compact } from "./fmt.js";
import { icon } from "../../ui/icon.js";

const SIZE_LABEL = { large: "Large harbour", medium: "Medium harbour", small: "Small harbour", "very small": "Very small harbour" };
const MODE_ICON = { road: ["t-road", "🛣"], rail: ["t-rail", "🚆"], coastal: ["t-port", "⚓"] };

/** Million tonnes from the file's thousand tonnes, as the study prints them (one decimal, ≈). */
const mt = (k) => (k == null ? "–" : `≈${(k / 1000).toFixed(1)}m t`);
const sentence = (t) => (t ? (/[.!?]$/.test(t.trim()) ? t.trim() : `${t.trim()}.`) : "");
const sameId = (a, b) => a != null && b != null && String(a) === String(b);

/** The urban area's ports and airports: airports first (passengers, then name), then ports (tonnes, then name). */
export function cityHubs(m, inf) {
  if (!inf) return [];
  const id = m.city.id;
  const airports = (inf.airports || []).filter((a) => sameId(a.fua, id))
    .sort((a, b) => (b.passengers ?? -1) - (a.passengers ?? -1) || String(a.name).localeCompare(b.name));
  const ports = (inf.ports || []).filter((p) => sameId(p.fua, id))
    .sort((a, b) => (b.tonnes ?? -1) - (a.tonnes ?? -1) || String(a.name).localeCompare(b.name));
  return [...airports.map((item) => ({ kind: "airport", item })), ...ports.map((item) => ({ kind: "port", item }))];
}

function hubRow(h, k, inf) {
  const it = h.item;
  let sub, val = "", tip;
  if (h.kind === "airport") {
    sub = inf.hubs?.[it.hub] || (it.hub === "international" ? "International airport" : "Regional airport");
    if (it.passengers != null) {
      const ch = it.passengers_prev ? it.passengers / it.passengers_prev - 1 : null;
      val = `${it.approx ? "≈" : ""}${compact(it.passengers)}`;
      tip = `${it.name}: ${it.approx ? "≈" : ""}${int(it.passengers)} passengers${ch != null ? ` (${ch >= 0 ? "+" : "−"}${Math.abs(ch * 100).toFixed(1)}% on the year before)` : ""}. ${sentence(it.passengers_basis)}`;
    } else {
      tip = `${it.name}: no passenger count (domestic passengers have no open official source).`;
    }
    if (it.id) sub += ` · ${it.id}`;
  } else {
    sub = SIZE_LABEL[it.harbour_size] || "Port";
    if (it.tonnes != null) {
      val = `${compact(it.tonnes)} t`;
      tip = `${it.name}: ${int(it.tonnes)} tonnes of cargo${it.year ? ` (${it.year})` : ""}${it.rank != null ? `, #${it.rank} by tonnes` : ""}. ${sentence(it.basis)}`;
    } else {
      tip = `${it.name}: no sourced cargo tonnage (there is no open port tonnage series).`;
    }
  }
  const [ic, fb] = h.kind === "airport" ? ["t-airport", "✈️"] : ["t-port", "⚓"];
  return `<button type="button" class="cv-site cv-hub" data-hub="${k}" title="${esc(tip)} Click to fly there.">
    <span class="cv-med" style="--bg:${h.kind === "airport" ? "#3a5f86" : "#2f6a6a"}">${icon(ic, fb, { size: 16 })}</span>
    <span class="cv-site-t"><b>${esc(it.name)}</b><small>${esc(sub)}</small>${
      h.kind === "airport" && it.passengers != null ? `<small class="cv-site-d">${it.hub === "international" ? "International arrivals" : "Passengers"}${(() => { const m = /year ended (\w{3})\w* (\d{4})/i.exec(it.passengers_basis || ""); return m ? `, year to ${esc(m[1])} ${esc(m[2])}` : it.year ? `, ${esc(String(it.year))}` : ""; })()}</small>` : ""}</span>
    <span class="cv-site-v">${esc(val)}<i aria-hidden="true">›</i></span>
  </button>`;
}

// Road and rail links with at least one end in the footprint: state highway numbers, motorway, rail lines, ferry.
function linkSummary(m, inf) {
  const mask = m.mask;
  const roads = { motorway: 0, highway: 0, ferry: false, names: new Map() };
  const rail = { main: 0, secondary: 0, ferry: false, names: new Map() };
  const roadId = (inf.road_classes || []).map((c) => c.id);
  const railId = (inf.rail_tiers || []).map((c) => c.id);
  for (const [a, b, cls, name] of inf.roads || []) {
    if (!mask.has(a) && !mask.has(b)) continue;
    const id = roadId[cls];
    if (id === "ferry") roads.ferry = true;
    else if (id === "motorway") roads.motorway++;
    else roads.highway++;
    if (name && id !== "ferry") roads.names.set(name, (roads.names.get(name) || 0) + 1);
  }
  for (const [a, b, tier, name] of inf.rail || []) {
    if (!mask.has(a) && !mask.has(b)) continue;
    const id = railId[tier];
    if (id === "ferry") rail.ferry = true;
    else if (id === "main") rail.main++;
    else rail.secondary++;
    if (name && id !== "ferry") rail.names.set(name, (rail.names.get(name) || 0) + 1);
  }
  return { roads, rail };
}

const shNum = (s) => {
  const r = /^SH(\d+)([A-Z]?)$/.exec(s);
  return r ? +r[1] * 100 + (r[2] ? r[2].charCodeAt(0) - 64 : 0) : 1e9;
};

function linksHtml(m, inf) {
  const { roads, rail } = linkSummary(m, inf);
  const sh = [...roads.names.keys()].sort((a, b) => shNum(a) - shNum(b) || a.localeCompare(b));
  const lines = [...rail.names.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([n]) => n);
  const nRoad = roads.motorway + roads.highway, nRail = rail.main + rail.secondary;
  const roadTxt = nRoad
    ? `${roads.motorway ? `motorway on ${roads.motorway} link${roads.motorway === 1 ? "" : "s"}; ` : ""}${sh.length ? sh.map((s) => `<span class="chip">${esc(s)}</span>`).join(" ") : "state highways"}`
    : `no state highway drawn`;
  const railTxt = nRail
    ? `${lines.slice(0, 4).map((n) => `<span class="chip">${esc(n)}</span>`).join(" ")}${lines.length > 4 ? ` <small>+${lines.length - 4} more</small>` : ""}${
      !lines.length ? "rail" : ""}${rail.main ? "" : " <small>(secondary lines only)</small>"}`
    : `no open rail line drawn`;
  return `<div class="cv-links">
    <div class="cv-link-r"><span class="cv-med" style="--bg:#6a5a3a">${icon("t-road", "🛣", { size: 15 })}</span>
      <div><b>Roads</b> <small>${nRoad} hex link${nRoad === 1 ? "" : "s"}</small><p>${roadTxt}${roads.ferry ? ` · <span class="chip">Cook Strait ferry</span>` : ""}</p></div></div>
    <div class="cv-link-r"><span class="cv-med" style="--bg:#4a4a5e">${icon("t-rail", "🚆", { size: 15 })}</span>
      <div><b>Rail</b> <small>${nRail} hex link${nRail === 1 ? "" : "s"}</small><p>${railTxt}${rail.ferry ? ` · <span class="chip">Interislander rail ferry</span>` : ""}</p></div></div>
  </div>`;
}

function tradeHtml(m, trade) {
  if (trade === undefined) return `<p class="muted cv-note">Loading the freight routes…</p>`;
  if (!trade || !Array.isArray(trade.zones)) return `<p class="muted cv-note">The freight routes (Ministry of Transport National Freight Demand Study) are not available.</p>`;
  const id = String(m.city.id);
  const zone = trade.zones.find((z) => (z.cities || []).some((c) => String(c) === id));
  if (!zone) {
    return `<p class="muted cv-note">${esc(m.city.name)} is in no freight zone of the National Freight Demand Study (the Chatham Islands are off the freight network).</p>`;
  }
  const zName = new Map(trade.zones.map((z) => [z.id, z.short || z.name]));
  const modeName = new Map((trade.modes || []).map((md) => [md.id, md.name]));
  const routes = (trade.routes || []).filter((r) => r.a === zone.id || r.b === zone.id);
  const anchor = zone.anchor?.city != null && String(zone.anchor.city) === id;
  const tot = zone.totals_tonnes_k || {};
  const partners = zone.partners || [];
  const maxP = Math.max(1, ...partners.map((p) => p[1] || 0));
  const modeChip = (md) => {
    if (!md) return "";
    const [ic, fb] = MODE_ICON[md] || [null, "•"];
    return `<span class="cv-tr-mode" title="Mostly by ${esc((modeName.get(md) || md).toLowerCase())}">${icon(ic, fb, { size: 12 })}</span>`;
  };
  const partnerRows = partners.map(([z, k, md]) => `<div class="cv-tr-p" title="${esc(zName.get(z) || z)}: ${mt(k)} between the two zones, both ways (2017/18); mostly by ${esc((modeName.get(md) || md || "–").toLowerCase())}">
      <span class="cv-tr-n">${modeChip(md)}${esc(zName.get(z) || z)}</span><span class="cv-tr-v">${mt(k)}</span>
      <span class="cv-tr-bar"><i style="width:${((k / maxP) * 100).toFixed(1)}%"></i></span></div>`).join("");
  const routeRows = routes.map((r) => {
    const other = r.a === zone.id ? r.b : r.a;
    const shares = r.modes ? Object.entries(r.modes).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1])
      .map(([md, v]) => `${modeName.get(md) || md} ${Math.round(v * 100)}%`).join(", ") : "";
    return `<li title="${esc(shares ? `By mode: ${shares}` : "")}"><span class="cv-tr-rk">#${r.rank}</span> ${esc(zName.get(zone.id) || zone.id)} – ${esc(zName.get(other) || other)}
      <b>${mt(r.tonnes_k)}</b>${r.dist_km != null ? ` <small>${int(r.dist_km)} km</small>` : ""}</li>`;
  }).join("");
  return `<p class="cv-lead">${esc(m.city.name)} is in the <b>${esc(zone.name)}</b> freight zone${anchor ? ", and is its anchor (where its trade routes start)" : ""}.
    ${tot.within != null ? ` ${mt(tot.within)} moved within the zone and ${mt(tot.other_zones)} to and from other zones in 2017/18.` : ""}</p>
    ${partners.length ? `<h4 class="cv-h4">Main freight partners <span class="muted">both ways, all modes</span></h4><div class="cv-tr-ps">${partnerRows}</div>` : ""}
    ${routes.length
      ? `<h4 class="cv-h4">Trade routes <span class="muted">${routes.length} of the ${(trade.routes || []).length} on the map</span></h4><ul class="cv-tr-rs">${routeRows}</ul>`
      : `<p class="muted cv-note">None of the ${(trade.routes || []).length} trade routes on the map starts or ends in this zone.</p>`}
    <details class="cv-more cv-rule"><summary>How trade routes are chosen</summary>
      <p>${esc(trade.rule || "")}</p>${trade.path_note ? `<p>${esc(trade.path_note)}</p>` : ""}
      <p>The zone's partners are its five largest flows to other zones, whatever the distance; trade routes also need the two anchor cities to be far enough apart.</p>
    </details>
    <p class="cv-note">${esc(trade.vintage || "National Freight Demand Study 2017/18")}. Tonnes are the study's modelled estimates (≈), printed in million tonnes to one decimal place.</p>`;
}

/**
 * The Connections section body. inf: infrastructure.json, trade: trade.json (each undefined while loading, null when
 * missing); hubs: cityHubs(m, inf).
 */
export function connectionsHtml(m, inf, trade, hubs = cityHubs(m, inf)) {
  let infra;
  if (inf === undefined) infra = `<p class="muted cv-note">Loading roads, rail, ports and airports…</p>`;
  else if (!inf) infra = `<p class="muted cv-note">Roads, rail, ports and airports are not available.</p>`;
  else {
    const list = hubs.map((h, k) => hubRow(h, k, inf)).join("");
    const nA = hubs.filter((h) => h.kind === "airport").length, nP = hubs.length - nA;
    const lead = hubs.length
      ? `<p class="cv-lead">${nA ? `${nA} airport${nA === 1 ? "" : "s"} with scheduled flights` : "No airport with scheduled flights"}${nP ? ` and ${nP} port${nP === 1 ? "" : "s"}` : ", no port"} in the urban area. Click one to fly there.</p>`
      : `<p class="muted cv-note">No port or airport with scheduled flights in the urban area's footprint.</p>`;
    const rules = [inf.rules?.airports && ["Airports", inf.rules.airports], inf.rules?.ports && ["Ports", inf.rules.ports],
      inf.rules?.roads && ["Roads", inf.rules.roads], inf.rules?.rail && ["Rail", inf.rules.rail], inf.rules?.ferry && ["Ferry", inf.rules.ferry]]
      .filter(Boolean).map(([k, t]) => `<p><b>${k}</b>: ${esc(t)}</p>`).join("");
    const v = inf.vintage;
    const vint = v && typeof v === "object" ? Object.values(v).filter(Boolean).join("; ") : v || "";
    infra = `${lead}
      ${list ? `<div class="cv-sites">${list}</div>` : ""}
      <h4 class="cv-h4">Roads and rail <span class="muted">links touching the urban area</span></h4>
      ${linksHtml(m, inf)}
      ${rules ? `<details class="cv-more cv-rule"><summary>What is drawn</summary>${rules}</details>` : ""}
      <p class="cv-note">${esc(vint)}. Sites whose hex lies in the urban area's footprint.</p>`;
  }
  return `${infra}
    <h4 class="cv-h4">${icon("t-trade", "⇄", { size: 14 })} Freight zone</h4>
    <div data-trade>${tradeHtml(m, trade)}</div>`;
}
