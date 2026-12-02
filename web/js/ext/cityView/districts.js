// City View "Districts": the urban area's real industry specialisation (districts.json, Stats NZ Business
// Demography employee counts) as strategy-game districts, plus the defence-presence tier from defence.json (curated NZDF
// sites + Defence employees). Either file can fail to load (null): every path below handles that.
//
//   cityDistricts(ddata, def, id) → [district]   the urban area's districts, strongest first, each with what the dock
//                                                and the map plaques need ({id, name, short, color, icon, lq, emp, …})
//   badgeOf(ddata, id) → {label, text, color, icon, district} | null | undefined   the city-type badge
//   districtsHtml(m, ddata, def) → HTML          the section body
//   badgeHtml(m, ddata) → HTML                   the header badge
import { esc, int, pct } from "../../format.js";
import { compact } from "./fmt.js";
import { icon } from "../../ui/icon.js";
import { hasIcon } from "../../icons.js";

// The district catalog names its icon (d-*, drawn in icons.js). Should one be missing, a near icon from the set stands
// in, and anything without an icon gets the emoji.
const FALLBACK = {
  campus: ["y-science", "🎓"], commercial_hub: ["i-finance", "💰"], industrial_zone: ["i-manufacturing", "🏭"],
  harbor: ["i-transportation", "⚓"], theater_square: ["i-arts", "🎭"], entertainment_complex: ["i-accommodation", "🎡"],
  aerodrome: ["i-transportation", "✈️"], government_plaza: ["i-public_admin", "🏛"], encampment: [null, "⛺"],
  aqueduct: ["i-utilities", "💧"],
};
// Map-plaque labels (the district ids stay as in usaciv because the art keys on them; the words are NZ English).
const SHORT = {
  campus: "Campus", commercial_hub: "Commerce", industrial_zone: "Industry", harbor: "Harbour", theater_square: "Theatre",
  entertainment_complex: "Leisure", aerodrome: "Aerodrome", government_plaza: "Gov. plaza", encampment: "Defence base",
  aqueduct: "Aqueduct",
};
// defence.json cities tier ids → labels (presence framing; the file also carries them as city_tiers).
const TIER = { defence_town: "Defence town", presence: "Defence presence" };
// defence.json installation tiers and Services (component ids → the icon of the Service).
const SITE_TIER = { major: "major site", base: "base", site: "site" };
const COMPONENT_ICON = { army: ["m-army", "⛺"], navy: ["m-navy", "⚓"], air_force: ["m-air-force", "✈️"], joint: ["d-encampment", "★"] };

const catCache = new WeakMap();
function catalog(ddata) {
  if (!ddata) return new Map();
  let m = catCache.get(ddata);
  if (!m) catCache.set(ddata, (m = new Map((ddata?.catalog || []).map((c) => [c.id, c]))));
  return m;
}

export function iconFor(id, cat) {
  if (cat?.icon && hasIcon(cat.icon)) return cat.icon;
  const f = FALLBACK[id]?.[0];
  return f && hasIcon(f) ? f : null;
}

const instCache = new WeakMap();
function installationsById(def) {
  if (!def) return new Map();
  let m = instCache.get(def);
  if (!m) instCache.set(def, (m = new Map((def.installations || []).map((i) => [i.id, i]))));
  return m;
}

/**
 * The urban area's districts: districts.json entries (strongest first), with defence.json's defence presence merged in
 * (its tier label; added at the end when only defence.json has one).
 */
export function cityDistricts(ddata, def, id) {
  const cat = catalog(ddata);
  const row = ddata?.cities?.[id] || null;
  const mc = def?.cities?.[id] || null;
  const out = [];
  for (const d of row?.districts || []) {
    const c = cat.get(d.id) || {};
    const spec = d.via === "specialty" && d.sub;
    out.push({
      ...d, name: c.name || d.id, color: c.color || "#5a6a7a", icon: iconFor(d.id, c), emoji: FALLBACK[d.id]?.[1] || "◆",
      cat: c, subName: d.sub ? c.sub?.[d.sub] || ddata.industries?.[d.sub]?.title || d.sub : null,
      // The map plaque: a speciality-qualified district is labelled by that speciality (its own LQ is the reason).
      short: spec ? c.sub?.[d.sub] || SHORT[d.id] : SHORT[d.id] || c.name || d.id,
      mapLq: spec ? d.sub_lq : d.lq,
      defence: d.id === "encampment" ? mc : null,
    });
  }
  if (mc && !out.some((d) => d.id === "encampment")) {
    const c = cat.get("encampment") || {};
    out.push({
      id: "encampment", name: c.name || "Defence base", color: c.color || "#8a4a3a", icon: iconFor("encampment", c), emoji: "⛺",
      cat: c, lq: null, emp: null, short: def?.city_tiers?.[mc.tier] || TIER[mc.tier] || "Defence base", mapLq: null, defence: mc, defenceOnly: true,
    });
  }
  for (const d of out) {
    if (d.defence) d.tierLabel = def?.city_tiers?.[d.defence.tier] || TIER[d.defence.tier] || d.defence.tier;
  }
  return out;
}

/** The city-type badge; undefined while districts.json is loading, null when there is none. */
export function badgeOf(ddata, id) {
  if (!ddata) return ddata; // undefined (loading) or null (missing)
  const row = ddata.cities?.[id];
  if (!row) return null;
  if (!row.badge) return { label: "Diversified", text: "No district passes the rule: no industry group stands out.", color: "#6a7484", icon: null, district: null };
  const c = catalog(ddata).get(row.badge.district) || {};
  return { ...row.badge, color: c.color || "#6a7484", icon: iconFor(row.badge.district, c), emoji: FALLBACK[row.badge.district]?.[1] };
}

export function badgeHtml(m, ddata) {
  const b = badgeOf(ddata, m.city.id);
  if (!b) return "";
  return `<span class="cv-type${b.district ? "" : " plain"}" style="--tc:${esc(b.color)}" title="City type: ${esc(b.text || b.label)} (Stats NZ Business Demography ${esc(String(ddata.year || ""))})">
    <span class="cv-type-ic">${icon(b.icon, b.emoji || "◆", { size: 13 })}</span>${esc(b.label)}</span>`;
}

const ge = (lb) => (lb ? "≥" : "");
const signed = (x) => (x == null ? "–" : `${x >= 0 ? "+" : "−"}${Math.abs(x * 100).toFixed(1)}%`);

function lqTag(lq, lb, tip) {
  if (lq == null) return "";
  const cls = lq >= 1.25 ? "hi" : lq <= 0.75 ? "lo" : "mid";
  return `<span class="cv-lq ${cls}" title="${esc(tip || `Location quotient: ${lq.toFixed(2)}× the national share of jobs`)}">×${ge(lb)}${lq.toFixed(1)}</span>`;
}

function districtCard(d, row, ddata, def) {
  const c = d.cat || {};
  const lb = !!d.lower_bound;
  const supTip = lb ? " Part of this count is confidential, so it is a lower bound." : "";
  const facts = [];
  if (d.emp != null) {
    facts.push(`<div><span>Jobs</span><b>${ge(lb)}≈${compact(d.emp)}</b><small>${d.share != null ? `${pct(d.share, 1)} of the urban area` : ""}</small></div>`);
  }
  if (d.strength != null) {
    facts.push(`<div title="Jobs above the national norm: jobs − jobs ÷ LQ (how districts are ranked)"><span>Above norm</span><b>${ge(lb)}≈${compact(Math.max(0, d.strength))}</b><small>jobs</small></div>`);
  }
  let spec = "";
  if (d.sub && d.subName) {
    const slb = !!d.sub_lower_bound;
    spec = `<p class="cv-dc-sub">${d.via === "specialty" ? "Qualifies through" : "Strongest speciality"}: <b>${esc(d.subName)}</b> ${lqTag(d.sub_lq, slb, slb ? `Location quotient: at least ${d.sub_lq.toFixed(2)}× the national share (part of it is confidential, so it is a lower bound)` : undefined)}${
      d.sub_emp != null ? ` <small>${ge(slb)}≈${compact(d.sub_emp)} jobs</small>` : ""}${
      d.via === "specialty" && d.lq != null ? `<br><small>The district's industries as a whole are ${d.lq.toFixed(2)}× the national share; this speciality alone passes the rule.</small>` : ""}</p>`;
  }
  let defHtml = "";
  if (d.defence) {
    const mc = d.defence;
    const inst = installationsById(def);
    const comp = new Map((def?.components || []).map((c) => [c.id, c]));
    const sites = (mc.installations || []).map((i) => inst.get(i)).filter(Boolean);
    const emp = mc.defence_emp != null
      ? `: ≈${int(mc.defence_emp)} Defence employees${mc.share != null ? `, ${pct(mc.share, mc.share < 0.01 ? 2 : 1)} of the urban area's jobs` : ""}`
      : "";
    const siteChip = (s) => {
      const c = comp.get(s.component);
      const [ic, fb] = COMPONENT_ICON[s.component] || [null, "•"];
      const tip = `${s.name}: ${c?.full || c?.name || s.component}${s.tier ? `, ${SITE_TIER[s.tier] || s.tier}` : ""}${s.note ? `. ${s.note}` : ""}`;
      return `<span title="${esc(tip)}">${icon(ic, fb, { size: 11 })}${esc(s.name)}</span>`;
    };
    defHtml = `<div class="cv-dc-mil">
      <p><b>${esc(d.tierLabel)}</b>${mc.naval ? " (naval)" : ""}${emp}.</p>
      ${sites.length ? `<p class="cv-dc-inst">${sites.slice(0, 5).map(siteChip).join("")}${
        mc.installation_count > Math.min(5, sites.length) ? `<small>+${mc.installation_count - Math.min(5, sites.length)} more</small>` : ""}</p>` : ""}
    </div>`;
  }
  const caveat = c.caveat ? `<p class="cv-dc-cav">${esc(c.caveat)}</p>` : "";
  const title = d.defence ? `${esc(d.name)} · ${esc(d.tierLabel)}` : esc(d.name);
  return `<div class="cv-dc" style="--dc:${esc(d.color)}" title="${esc(c.description || "")}${esc(supTip)}">
    <div class="cv-dc-h"><span class="cv-dc-hex">${icon(d.icon, d.emoji, { size: 18 })}</span>
      <div class="cv-dc-t"><b>${title}</b><small>${esc(c.description || "")}</small></div>
      ${d.lq != null ? lqTag(d.lq, lb, `Location quotient: the urban area's share of jobs in these industries is ${d.lq.toFixed(2)}× the national share.${supTip}`) : ""}</div>
    ${facts.length ? `<div class="cv-dc-f">${facts.join("")}</div>` : ""}
    ${spec}${defHtml}${caveat}
  </div>`;
}

function topTable(row, ddata) {
  const top = row?.top || [];
  if (!top.length) return "";
  const max = Math.max(...top.map((t) => t.lq || 0), 1);
  return `<h4 class="cv-h4">Most specialised industries <span class="muted">by location quotient</span></h4>
  <div class="cv-top" role="table" aria-label="Most specialised industries">
    <div class="cv-top-r cv-top-hd" role="row"><span role="columnheader">Industry</span><span role="columnheader">Jobs</span><span role="columnheader">×NZ</span><span role="columnheader">1 yr</span></div>
    ${top.map((t) => {
      const title = ddata.industries?.[t.anzsic]?.title || `ANZSIC06 ${t.anzsic}`;
      const lb = !!t.lower_bound;
      return `<div class="cv-top-r" role="row" title="${esc(title)} (ANZSIC06 ${esc(t.anzsic)})${lb ? ". Lower bound: part of it is confidential." : ""}">
        <span role="cell" class="cv-top-n">${esc(title)}<i style="width:${((Math.log(1 + (t.lq || 0)) / Math.log(1 + max)) * 100).toFixed(1)}%"></i></span>
        <span role="cell">${ge(lb)}≈${compact(t.emp)}</span>
        <span role="cell"><b>${t.lq != null ? `${ge(lb)}${t.lq.toFixed(1)}` : "–"}</b></span>
        <span role="cell" class="${t.oty_pct == null ? "" : t.oty_pct >= 0 ? "good" : "bad"}">${signed(t.oty_pct)}</span></div>`;
    }).join("")}
  </div>`;
}

/**
 * The Districts section body. ddata: districts.json (undefined while loading, null when missing); def: defence.json
 * (or null).
 */
export function districtsHtml(m, ddata, def) {
  if (ddata === undefined) return `<p class="muted cv-note">Loading districts…</p>`;
  if (!ddata) return `<p class="muted cv-note">The industry districts (clusters of jobs counted at the workplace, from Stats NZ Business Demography) could not be loaded. The industries the urban area's residents work in are under Workforce.</p>`;
  const id = m.city.id;
  const row = ddata.cities?.[id] || null;
  const list = cityDistricts(ddata, def, id);
  const b = badgeOf(ddata, id);
  let lead;
  if (!row) {
    lead = `<p class="cv-lead">Stats NZ publishes no employee counts for ${esc(m.city.name)}'s areas (they are confidential), so it has no industry districts.</p>`;
  } else {
    const nTa = Array.isArray(row.tas) ? row.tas.length : 0;
    const where = nTa ? ` in an urban area spanning ${nTa} territorial authorit${nTa === 1 ? "y" : "ies"}` : "";
    lead = `<p class="cv-lead">${b?.district ? `<b class="cv-type-l" style="--tc:${esc(b.color)}">${esc(b.label)}</b> · ${esc(b.text || "")}. ` : ""}≈${
      int(row.emp)} jobs counted at workplaces${esc(where)}.</p>`;
  }
  const cards = list.length
    ? `<div class="cv-dcs">${list.map((d) => districtCard(d, row, ddata, def)).join("")}</div>`
    : row ? `<p class="muted cv-note">No district passes the rule here: the urban area's jobs are spread like the nation's.</p>` : "";
  const defRule = def?.rule && list.some((d) => d.defence)
    ? `<p><b>Defence presence</b> (defence sites): ${esc(def.rule)}</p>${def.caveats ? `<p>${esc(String(def.caveats).replace(/`/g, ""))}</p>` : ""}` : "";
  const defVint = def && list.some((d) => d.defence)
    ? ` Defence presence: ${esc(typeof def.vintage === "object" && def.vintage ? Object.values(def.vintage).filter(Boolean).join("; ") : def.vintage || "")}.` : "";
  const taNote = ddata.rule?.ta_note ? `<p>${esc(ddata.rule.ta_note)}</p>` : "";
  return `${lead}
    ${cards}
    ${topTable(row, ddata)}
    <div class="cv-schematic">
      <p><b>◆ On the map</b> each district stands as a plaque on a hex of the urban area near its centre. The positions are schematic: they show what the urban area specialises in, not where the jobs are.</p>
    </div>
    <details class="cv-more cv-rule"><summary>How districts are chosen</summary>
      <p>${esc(ddata.rule?.text || "")}</p>${defRule}${taNote}
      <p>Business Demography counts employees (salary and wage earners, from tax data) where the business is, not where they live, each February; it leaves out the self-employed without employees. Stats NZ warns that fine area-by-industry figures are less reliable.</p>
    </details>
    <p class="cv-note">${esc(ddata.vintage || "Stats NZ Business Demography")}. Employee counts are randomly rounded, so sums are ≈. ×N = location quotient (the urban area's share of jobs ÷ the NZ share).${defVint}</p>`;
}
