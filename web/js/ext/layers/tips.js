// Hover tooltips for the map-art layers (HTML strings; every data value is escaped). Each says where the number comes
// from and the caveat that matters for it (port tonnage and airport passengers are seeded from annual reports and
// marked ≈ where estimated; defence sites have no published headcount; the trade arc is a drawing aid; heritage
// landmarks are an editorial pick). Field names follow docs/DATA_CONTRACTS.md v3 (infrastructure, defence, wonders,
// trade); every value may be null.
import { esc, compact, int, pct } from "../../format.js";
import { FORT_KINDS, fortKind, WONDER_KINDS } from "../../render/art/sites.js";
import { MODE_STYLE } from "../../render/art/improvements.js";

const muted = (s) => `<span class="muted">${s}</span>`;
const ok = (n) => n != null && Number.isFinite(n);
const num = (n) => (ok(n) ? compact(n) : "–");
const sign = (x) => (x > 0 ? "+" : x < 0 ? "−" : "±");
const approx = (flag) => (flag ? "≈" : "");

/** NZ dollars in words (tooltips are read out of context, so "NZ$"). */
function nzd(n) {
  if (!ok(n)) return "–";
  const a = Math.abs(n);
  if (a >= 1e9) return `NZ$${(n / 1e9).toFixed(a >= 1e10 ? 1 : 2)} billion`;
  if (a >= 1e6) return `NZ$${(n / 1e6).toFixed(1)} million`;
  return `NZ$${int(n)}`;
}

/** Thousand tonnes → "1.2 million tonnes" / "350,000 tonnes". */
function tonnesK(k) {
  if (!ok(k)) return "–";
  const t = k * 1e3;
  return t >= 1e6 ? `${(t / 1e6).toFixed(1)} million tonnes` : `${int(Math.round(t / 1e3) * 1e3)} tonnes`;
}

const HUB_NAME = { international: "International airport", regional: "Regional airport" };
const PORT_TYPE = { coastal: "Port" };

export const tips = {
  port(p, m) {
    const lines = [`<b>${esc(p.name)}</b> ${muted(esc([PORT_TYPE[p.type] || "Port", p.region].filter(Boolean).join(", ")))}`];
    if (ok(p.tonnes)) {
      lines.push(`${p.rank != null ? `#${esc(p.rank)} by cargo · ` : ""}<b>${num(p.tonnes)}</b> tonnes${p.year ? ` (${esc(p.year)})` : ""}`);
      if (p.basis) lines.push(muted(esc(p.basis)));
    } else {
      lines.push(muted("Cargo tonnage not available for this port."));
    }
    lines.push(muted(esc(m?.data?.infrastructure?.rules?.ports || "NGA World Port Index; placed at the port's position.")));
    return lines.join("<br>");
  },
  airport(a, m) {
    const hubs = m?.data?.infrastructure?.hubs || HUB_NAME;
    const lines = [`<b>${esc(a.id)} · ${esc(a.name)}</b> ${muted(esc([a.city, a.region].filter(Boolean).join(", ")))}`];
    lines.push(a.hub ? esc(hubs[a.hub] || HUB_NAME[a.hub] || a.hub) : "Airport with scheduled flights");
    if (ok(a.passengers)) {
      let ch = "";
      if (a.passengers_prev > 0 && ok(a.year)) {
        const r = a.passengers / a.passengers_prev - 1;
        ch = ` (${sign(r)}${Math.abs(r * 100).toFixed(1)}% on ${a.year - 1})`;
      }
      lines.push(`<b>${approx(a.approx)}${num(a.passengers)}</b> passengers${a.year ? ` in ${esc(a.year)}` : ""}${ch}`);
      if (a.passengers_basis) lines.push(muted(esc(a.passengers_basis)));
    }
    lines.push(muted("OurAirports (airports with scheduled service)."));
    return lines.join("<br>");
  },
  fort(f, m, { ground = false } = {}) {
    const d = m?.data?.defence;
    const comp = d?.components?.find((c) => c.id === f.component);
    const name = comp?.name || FORT_KINDS[fortKind(f.component)]?.name || "Defence site";
    const tier = { major: "Major camp or base", base: "Base", site: "Site" }[f.tier] || "";
    const lines = [
      `<b>${esc(f.name)}</b> ${muted(esc(f.region || ""))}`,
      [ground ? "Training and restricted ground" : "", esc(name), f.joint ? "joint" : "", esc(tier)].filter(Boolean).join(" · "),
    ];
    if (ok(f.area_km2)) lines.push(`Boundary ${int(f.area_km2)} km²`);
    lines.push(muted(esc(d?.caveats || "NZDF sites, curated from public sources. No per-site headcount is published.")));
    return lines.join("<br>");
  },
  wonder(x, m) {
    const k = WONDER_KINDS[x.kind]?.name || { recreation: "Great Walk" }[x.kind] || "Wonder";
    const rules = m?.data?.wonders?.rules;
    const rule = Array.isArray(rules) ? rules.find((r) => r.id === x.rule) : null;
    const mt = x.metrics || {};
    const lines = [`<b>${esc(x.name)}</b> ${muted(esc(x.region || ""))}`];
    if (x.rule === "national_park") {
      lines.push(`${esc(k)} · #${esc(x.rank)} by area among the national parks`);
      if (ok(mt.area_km2)) lines.push(`${approx(mt.area_estimated)}${int(mt.area_km2)} km²`);
    } else if (x.rule === "great_walk") {
      lines.push(`Great Walk · #${esc(x.rank)} by bednights`);
      if (ok(mt.bednights)) lines.push(`<b>${num(mt.bednights)}</b> bednights${mt.season ? ` (${esc(mt.season)})` : ""}`);
      if (ok(mt.bednights_nz) && ok(mt.bednights) && mt.bednights > 0) lines.push(`${pct(mt.bednights_nz / mt.bednights, 0)} by New Zealanders`);
    } else if (x.kind === "university") {
      lines.push(esc(k));
      if (ok(mt.enrolment)) lines.push(`${int(mt.enrolment)} students${mt.enrolment_year ? ` (${esc(mt.enrolment_year)})` : ""}`);
    } else if (x.curated) {
      lines.push(`${esc(k)} · hand-picked (curated, not ranked by data)`);
      if (mt.listno != null) lines.push(`Heritage New Zealand List no. ${esc(mt.listno)}${mt.category ? `, Category ${esc(mt.category)}` : ""}`);
    } else {
      lines.push(esc(k));
    }
    if (x.unesco) lines.push(`UNESCO World Heritage: ${esc(x.unesco)}`);
    if (rule?.text) lines.push(muted(esc(rule.text)));
    return lines.join("<br>");
  },
  route(rt, m) {
    const r = rt.route;
    const t = m?.data?.trade || {};
    const a = rt.a?.short || rt.a?.name || r.a, b = rt.b?.short || rt.b?.name || r.b;
    const modeName = (id) => t.modes?.find?.((x) => x.id === id)?.name || MODE_STYLE[id]?.label || id;
    const modes = Object.entries(r.modes || {}).filter(([, v]) => v >= 0.05).sort((p, q) => q[1] - p[1])
      .map(([id, v]) => `${esc(modeName(id))} ${Math.round(v * 100)}%`).join(" · ");
    const com = t.commodities?.[r.top_commodity];
    const lines = [
      `<b>${esc(a)} ⇄ ${esc(b)}</b> ${muted(`trade route #${esc(r.rank)}`)}`,
      `<b>${tonnesK(r.tonnes_k)}</b> of freight a year${ok(r.tkm_m) ? `, ${num(r.tkm_m)} million tonne-km` : ""} (${esc(t.vintage || "freight study")})`,
    ];
    if (ok(r.value_mnzd)) lines.push(`Worth ${nzd(r.value_mnzd * 1e6)}`);
    if (modes) lines.push(modes);
    if (com) lines.push(`Top commodity: ${esc(com)}`);
    lines.push(muted(esc(t.path_note || "Both directions summed. Drawn as an arc between each region's largest city: the study records where freight starts and ends, not its route.")));
    return lines.join("<br>");
  },
};
