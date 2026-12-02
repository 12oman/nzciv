// Hover tooltips for the map-art layers (HTML strings; every data value is escaped), in NZ English with their units
// (tonnes, passengers, km², bednights, students). Each says where the number comes from and the caveat that matters
// for it: port tonnage and domestic passengers have no open source (blank, never 0), the airport counts are
// international arrivals only, defence sites have no published headcount, the trade arc is a drawing aid and its
// tonnes are modelled (≈), heritage landmarks are an editorial pick. Field names follow docs/DATA_CONTRACTS.md v3
// (infrastructure, defence, wonders, trade); every value may be null.
import { esc, compact, int, pct } from "../../format.js";
import { FORT_KINDS, fortKind, WONDER_KINDS } from "../../render/art/sites.js";
import { MODE_STYLE } from "../../render/art/improvements.js";

const muted = (s) => `<span class="muted">${s}</span>`;
const ok = (n) => n != null && Number.isFinite(n);
const sign = (x) => (x > 0 ? "+" : x < 0 ? "−" : "±");
const approx = (flag) => (flag ? "≈ " : "");

/** "4.8 million" / "574,489": whole numbers up to a million, then one decimal in words. */
function big(n) {
  if (!ok(n)) return "–";
  return Math.abs(n) >= 1e6 ? `${(n / 1e6).toFixed(1)} million` : int(n);
}

/** NZ dollars in words (tooltips are read out of context, so "NZ$"). */
function nzd(n) {
  if (!ok(n)) return "–";
  const a = Math.abs(n);
  if (a >= 1e9) return `NZ$${(n / 1e9).toFixed(a >= 1e10 ? 1 : 2)} billion`;
  if (a >= 1e6) return `NZ$${(n / 1e6).toFixed(1)} million`;
  return `NZ$${int(n)}`;
}

/** Thousand tonnes → "7.8 million tonnes" / "350,000 tonnes". */
function tonnesK(k) {
  if (!ok(k)) return "–";
  const t = k * 1e3;
  return t >= 1e6 ? `${(t / 1e6).toFixed(1)} million tonnes` : `${int(Math.round(t / 1e3) * 1e3)} tonnes`;
}

/** The first sentence of a published rule (the whole rule is in the file and the Almanac). */
function firstSentence(text) {
  const s = String(text || "");
  const m = s.match(/^.*?[.!?](?=\s+[A-Z‘'"(]|$)/);
  return m ? m[0] : s;
}

/** A region's name from its ISO abbr (world.json regions), else the abbr. */
function regionName(m, abbr) {
  if (!abbr) return "";
  const list = m?.w?.raw?.regions || m?.w?.regions || [];
  return list.find?.((r) => r.abbr === abbr)?.name || abbr;
}

const HUB_NAME = { international: "International airport", regional: "Regional airport" };
const HARBOUR = { large: "large", medium: "medium", small: "small", "very small": "very small" };

export const tips = {
  port(p, m) {
    const lines = [`<b>${esc(p.name)}</b> ${muted(esc(["Port", regionName(m, p.region)].filter(Boolean).join(", ")))}`];
    if (p.wpi_name && p.wpi_name !== p.name) lines.push(muted(`World Port Index: ${esc(p.wpi_name)}`));
    if (ok(p.tonnes)) {
      lines.push(`${p.rank != null ? `#${esc(p.rank)} by cargo · ` : ""}<b>${big(p.tonnes)}</b> tonnes of cargo${p.year ? ` (${esc(p.year)})` : ""}`);
      if (p.basis) lines.push(muted(esc(p.basis)));
    } else {
      lines.push(muted("Cargo tonnes: not available (no open port tonnage series)."));
    }
    if (HARBOUR[p.harbour_size]) lines.push(muted(`Harbour size (World Port Index): ${HARBOUR[p.harbour_size]}`));
    return lines.join("<br>");
  },
  airport(a, m) {
    const hubs = m?.data?.infrastructure?.hubs || HUB_NAME;
    const where = [a.city, regionName(m, a.region)].filter(Boolean).filter((v, i, arr) => arr.indexOf(v) === i).join(", ");
    const lines = [`<b>${esc(a.name)}</b> ${muted(`${esc(a.id)}${where ? ` · ${esc(where)}` : ""}`)}`];
    lines.push(a.hub ? esc(hubs[a.hub] || HUB_NAME[a.hub] || a.hub) : "Airport with scheduled flights");
    if (ok(a.passengers)) {
      let ch = "";
      if (a.passengers_prev > 0) {
        const r = a.passengers / a.passengers_prev - 1;
        ch = ` (${sign(r)}${Math.abs(r * 100).toFixed(1)}% on the year before)`;
      }
      // without the domestic seed the count is Stats NZ international arrivals only: say so in the headline
      const what = /arrivals only/i.test(a.passengers_basis || "") ? "international arrivals" : "passengers";
      lines.push(`<b>${approx(a.approx)}${big(a.passengers)}</b> ${what}${ch}`);
      if (a.passengers_basis) lines.push(muted(esc(a.passengers_basis)));
    } else {
      lines.push(muted("Passengers: not available (no open source of domestic passenger numbers)."));
    }
    lines.push(muted("Scheduled service: OurAirports."));
    return lines.join("<br>");
  },
  fort(f, m, { ground = false } = {}) {
    const d = m?.data?.defence;
    const comp = d?.components?.find((c) => c.id === f.component);
    const name = comp?.full || comp?.name || FORT_KINDS[fortKind(f.component)]?.name || "Defence site";
    const tier = { major: "Major camp or base", base: "Camp or base", site: "Smaller site" }[f.tier] || "";
    const lines = [
      `<b>${esc(f.name)}</b> ${muted(esc(regionName(m, f.region)))}`,
      [ground ? "Training ground" : "", esc(name)].filter(Boolean).join(" · "),
    ];
    if (tier) lines.push(esc(tier));
    if (f.note) lines.push(muted(esc(f.note)));
    if (ok(f.area_km2)) lines.push(`Boundary ${int(f.area_km2)} km²`);
    lines.push(muted("Size is from Stats NZ Defence employees in the surrounding area (≈): NZDF publishes no headcount by base."));
    return lines.join("<br>");
  },
  wonder(x, m) {
    const k = WONDER_KINDS[x.kind]?.name || "Wonder";
    const w = m?.data?.wonders;
    const rules = w?.rules;
    const rule = Array.isArray(rules) ? rules.find((r) => r.id === x.rule) : null;
    const nat = w?.national || {};
    const mt = x.metrics || {};
    const lines = [`<b>${esc(x.name)}</b> ${muted(esc(regionName(m, x.region)))}`];
    if (x.rule === "national_park") {
      lines.push(`${esc(k)} · #${esc(x.rank)} by area${ok(nat.national_parks) ? ` of ${esc(nat.national_parks)}` : ""}`);
      if (ok(mt.area_km2)) lines.push(`<b>${approx(mt.area_estimated)}${int(mt.area_km2)} km²</b>${mt.area_estimated ? muted(" (measured from DOC's outline)") : ""}`);
      if (x.formerly) lines.push(muted(`Formerly ${esc(x.formerly)}`));
    } else if (x.rule === "great_walk") {
      lines.push(`${esc(k)} · #${esc(x.rank)} by bednights`);
      if (ok(mt.bednights)) lines.push(`<b>${int(mt.bednights)}</b> bednights in huts and campsites${mt.season ? ` (${esc(mt.season)})` : ""}`);
      if (ok(mt.bednights_nz) && ok(mt.bednights) && mt.bednights > 0) lines.push(`${pct(mt.bednights_nz / mt.bednights, 0)} by New Zealanders`);
      if (x.position_from) lines.push(muted(`Placed at ${esc(x.position_from)}`));
    } else if (x.rule === "university") {
      lines.push(`${esc(k)} · #${esc(x.rank)} by students`);
      if (ok(mt.enrolment)) lines.push(`<b>${int(mt.enrolment)}</b> students${mt.enrolment_year ? ` enrolled in ${esc(mt.enrolment_year)}` : ""}`);
    } else if (x.rule === "heritage" || x.curated) {
      lines.push(`${esc(k)} · hand-picked (not ranked by data)`);
      if (mt.listno != null) lines.push(`Heritage New Zealand List no. ${esc(mt.listno)}${mt.category ? `, Category ${esc(mt.category)} historic place` : ""}`);
      if (mt.theme) lines.push(muted(`Theme: ${esc(mt.theme)}`));
    } else {
      lines.push(esc(k));
    }
    if (x.unesco) lines.push(`UNESCO World Heritage: ${esc(x.unesco)}`);
    if (rule?.text) lines.push(muted(esc(firstSentence(rule.text))));
    return lines.join("<br>");
  },
  road(c, m) {
    const infra = m?.data?.infrastructure;
    const cls = infra?.road_classes?.[c.cls]?.name || (c.cls === 0 ? "Motorway" : "State highway");
    const num = String(c.name || "").replace(/^SH/, "");
    return [
      `<b>State Highway ${esc(num)}</b> ${muted(esc(cls))}`,
      muted("Natural Earth road line work, drawn as map art: not the full state highway network, and no traffic data."),
    ].join("<br>");
  },
  ferry(m) {
    const rule = m?.data?.infrastructure?.rules?.ferry;
    return [
      "<b>Cook Strait ferry</b> " + muted("Wellington ⇄ Picton"),
      "Carries road vehicles and rail wagons between the islands",
      muted(esc(firstSentence(rule || "Natural Earth ferry route."))),
    ].join("<br>");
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
      `<b>${esc(a)} ⇄ ${esc(b)}</b> ${muted(`freight route #${esc(r.rank)}`)}`,
      `<b>${approx(r.approx ?? t.approx)}${tonnesK(r.tonnes_k)}</b> a year, both directions${ok(r.tkm_m) ? `, ${compact(r.tkm_m)} million tonne-km` : ""}`,
      muted(esc(`${t.period || t.year || ""}; ${t.vintage || "National Freight Demand Study"}`.replace(/^; /, ""))),
    ];
    if (ok(r.value_mnzd)) lines.push(`Worth ${nzd(r.value_mnzd * 1e6)}`);
    if (modes) lines.push(modes);
    if (com) lines.push(`Top commodity: ${esc(com)}`);
    lines.push(muted("Modelled estimates. Drawn as an arc between each zone's anchor city: the study records where freight starts and ends, not its route."));
    return lines.join("<br>");
  },
};
