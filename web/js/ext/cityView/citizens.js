// City View "Citizens" rows: the urban area's people as rows of small figures (citizens.json, 2023 Census).
//
//   citizensHtml(m, data) → HTML      the rows (placeholders for the figure canvases)
//   mountCitizens(host, m, data)       paints the figures and wires the hover / focus read-out
//
// Each row: N figures (workforce 20, ages 10, commute 10 from the file; education and origins 10, rounded here with
// the same largest-remainder method), a caption ("each figure ≈ 72k workers"), a read-out line that a hovered or
// focused figure fills ("1 in 4 workers in Wellington is a professional (NZ: 1 in 4)"), and a thin NZ bar for
// comparison. A row Stats NZ left out (confidential) is said so, never drawn as zeros. citizens.json is optional
// (not built yet: data is null) and every path below handles that.
import { esc, int, pct } from "../../format.js";
import { compact } from "./fmt.js";
import { CATEGORY_COLOR, figureCanvas, loadPainter } from "./figures.js";

const ROWS = [
  { id: "workforce", title: "Workforce", sub: "by occupation", noun: ["worker", "workers"], n: null },
  { id: "age", title: "Generations", sub: "by age", noun: ["resident", "residents"], n: null },
  { id: "commute", title: "Commute", sub: "main way to work", noun: ["worker", "workers"], n: null },
  { id: "education", title: "Education", sub: "people 15 and over", noun: ["person", "people 15+"], n: 10 },
  { id: "nativity", title: "Origins", sub: "where residents were born", noun: ["resident", "residents"], n: 10 },
];

// [singular verb phrase, plural verb phrase] per category, for "1 in 7 workers in X is …" / "7 in 10 … are …".
// Keys and groups: citizens.json (DATA_CONTRACTS v3): ANZSCO major groups, census age bands, main means of travel to
// work, highest qualification and birthplace.
const PHRASE = {
  workforce: {
    executive: ["is a manager", "are managers"],
    professional: ["is a professional", "are professionals"],
    technician: ["is a technician or trades worker", "are technicians or trades workers"],
    healer: ["is a community or personal service worker", "are community or personal service workers"],
    clerk: ["is a clerical or administrative worker", "are clerical or administrative workers"],
    service: ["is a sales worker", "are sales workers"],
    maker: ["is a machinery operator or driver", "are machinery operators or drivers"],
    labourer: ["is a labourer", "are labourers"],
  },
  age: {
    child: ["is a child (under 15)", "are children (under 15)"],
    young: ["is a young adult (15–34)", "are young adults (15–34)"],
    midlife: ["is middle-aged (35–64)", "are middle-aged (35–64)"],
    elder: ["is 65 or older", "are 65 or older"],
  },
  commute: {
    drove: ["drives to work", "drive to work"],
    passenger: ["gets to work as a passenger", "get to work as passengers"],
    transit: ["takes a bus, train or ferry to work", "take a bus, train or ferry to work"],
    walk_cycle: ["walks, jogs or cycles to work", "walk, jog or cycle to work"],
    home: ["works from home", "work from home"],
    other: ["gets to work some other way", "get to work some other way"],
  },
  education: {
    none: ["has no qualification", "have no qualification"],
    school: ["has a school qualification (and no higher)", "have a school qualification (and no higher)"],
    post_school: ["has a certificate or diploma (levels 1–6)", "have a certificate or diploma (levels 1–6)"],
    bachelors: ["has a bachelor's degree or level 7 qualification", "have a bachelor's degree or level 7 qualification"],
    postgraduate: ["has a postgraduate, honours, master's or doctoral degree", "have a postgraduate, honours, master's or doctoral degree"],
  },
  nativity: {
    nz_born: ["was born in New Zealand", "were born in New Zealand"],
    pacific: ["was born in the Pacific Islands", "were born in the Pacific Islands"],
    asia: ["was born in Asia", "were born in Asia"],
    uk_ireland: ["was born in the UK or Ireland", "were born in the UK or Ireland"],
    other_overseas: ["was born elsewhere overseas", "were born elsewhere overseas"],
  },
};

// Short legend labels (the file's labels are long).
const SHORT = {
  workforce: { executive: "Managers", professional: "Professionals", technician: "Trades", healer: "Care & service",
    clerk: "Clerical", service: "Sales", maker: "Operators & drivers", labourer: "Labourers" },
  age: { child: "Under 15", young: "15–34", midlife: "35–64", elder: "65+" },
  commute: { drove: "Drive", passenger: "Passenger", transit: "Bus, train, ferry", walk_cycle: "Walk & cycle", home: "From home", other: "Other" },
  education: { none: "None", school: "School", post_school: "Cert. & diploma", bachelors: "Bachelor's", postgraduate: "Postgraduate" },
  nativity: { nz_born: "NZ-born", pacific: "Pacific", asia: "Asia", uk_ireland: "UK & Ireland", other_overseas: "Other overseas" },
};

/** Largest-remainder rounding of counts into n figures (the pipeline's method, for rows without figures). */
export function largestRemainder(counts, keys, n) {
  const tot = keys.reduce((a, k) => a + (counts[k] || 0), 0);
  if (!(tot > 0)) return null;
  const raw = keys.map((k) => ((counts[k] || 0) / tot) * n);
  const out = raw.map(Math.floor);
  let left = n - out.reduce((a, v) => a + v, 0);
  const order = raw.map((v, j) => [v - Math.floor(v), j]).sort((a, b) => b[0] - a[0] || a[1] - b[1]);
  for (let k = 0; k < left; k++) out[order[k][1]]++;
  return Object.fromEntries(keys.map((k, j) => [k, out[j]]));
}

/** "1 in 7", "3 in 10", "fewer than 1 in 1,000". */
export function oneIn(share) {
  if (share == null || !Number.isFinite(share)) return null;
  if (share <= 0) return { text: "none", plural: true };
  if (share < 0.001) return { text: "fewer than 1 in 1,000", plural: false };
  if (share >= 0.3) {
    const k = Math.round(share * 10);
    return k >= 10 ? { text: "nearly all", plural: true } : { text: `${k} in 10`, plural: k !== 1 };
  }
  const n = Math.round(1 / share);
  return { text: `1 in ${int(n)}`, plural: false };
}

function sentence(rowId, key, share, natShare, cityName, noun) {
  const a = oneIn(share);
  if (!a) return "";
  const ph = PHRASE[rowId]?.[key] || ["is in this group", "are in this group"];
  const nz = oneIn(natShare);
  const lead = a.text.charAt(0).toUpperCase() + a.text.slice(1);
  return `${lead} ${noun[1]} in ${cityName} ${a.plural ? ph[1] : ph[0]}${nz ? ` (NZ: ${nz.text})` : ""}`;
}

function rowModel(rowDef, row, nat, groups, figuresN) {
  const keys = (groups[rowDef.id] || []).map((g) => g.key);
  const n = figuresN[rowDef.id] ?? rowDef.n ?? 10;
  const figs = row.figures || largestRemainder(row.counts || {}, keys, n);
  const natFigs = nat?.figures || (nat ? largestRemainder(nat.counts || {}, keys, n) : null);
  return { keys, n, figs, natFigs };
}

// Specialists by row/key from the file (ratios from unrounded shares).
function specMap(city) {
  const m = new Map();
  for (const s of city?.specialists || []) m.set(`${s.row}|${s.key}`, s);
  return m;
}

/** The Citizens rows. data = citizens.json (or null / undefined while loading). */
export function citizensHtml(m, data) {
  const c = m.city;
  if (data === undefined) return `<p class="muted cv-note">Loading the citizen mix…</p>`;
  if (!data || !data.cities) return `<p class="muted cv-note">The citizen mix is not available.</p>`;
  const row0 = data.cities[c.id];
  if (!row0) {
    return `<p class="muted cv-note">Stats NZ published none of the citizen tables for ${esc(c.name)} in the ${esc(data.vintage || "2023 Census")} (small counts are confidential), so there are no citizen figures here.</p>`;
  }
  const nat = data.national || {};
  const groups = data.groups || {};
  const specs = specMap(row0);
  const label = Object.fromEntries(Object.entries(groups).map(([r, gs]) => [r, Object.fromEntries(gs.map((g) => [g.key, g.label]))]));

  // Headline: median age (published values only), degrees, born overseas, and the "great person" call-out (the
  // strongest specialist).
  const med = row0.age?.median, nzMed = nat.age?.median;
  // Below the 60% rule (D5.9) the urban area has no median age; its main urban area's published one is shown,
  // labelled as that urban area's (citizens.json age.median_core). With neither, the chip says why it is blank.
  const medCore = med == null ? row0.age?.median_core || null : null;
  const ba = row0.education?.degree_plus, nzBa = nat.education?.degree_plus;
  const ob = row0.nativity?.overseas_born, nzOb = nat.nativity?.overseas_born;
  const chip = (v, nz, fmt, lbl, tip) => (v == null ? "" : `<div class="cv-cz-chip" title="${esc(tip)}"><b>${fmt(v)}</b><span>${esc(lbl)}</span>${nz != null ? `<small>NZ ${fmt(nz)}</small>` : ""}</div>`);
  const top = (row0.specialists || []).find((s) => s.ratio >= (data.rule?.specialist_high ?? 1.5));
  const topRow = ROWS.find((r) => r.id === top?.row);
  const great = top && topRow ? `<div class="cv-great" style="--fc:${esc(CATEGORY_COLOR[top.row]?.[top.key] || "#c9a45c")}">
      <span class="cv-great-fig" data-great="${esc(top.row)}|${esc(top.key)}" aria-hidden="true"></span>
      <div><small>Standout citizens</small><b>${esc(label[top.row]?.[top.key] || top.key)}</b>
      <span>${pct(top.share, 1)} of ${esc(topRow.noun[1])} here, ${pct(top.national, 1)} nationally: ${top.ratio.toFixed(1)}× the NZ share.</span></div></div>` : "";

  const rows = ROWS.map((rd) => {
    const row = row0[rd.id];
    const head = `<div class="cv-cz-h"><b>${esc(rd.title)}</b><span>${esc(rd.sub)}</span></div>`;
    if (!row) {
      return `<div class="cv-cz-row missing" data-row="${rd.id}">${head}
        <p class="muted cv-note">Stats NZ did not publish this table for ${esc(c.name)} in the ${esc(data.vintage || "2023 Census")} (confidential), so this row is left out.</p></div>`;
    }
    const { keys, n, figs, natFigs } = rowModel(rd, row, nat[rd.id], groups, data.figures || {});
    if (!figs) return `<div class="cv-cz-row missing" data-row="${rd.id}">${head}<p class="muted cv-note">No counts for this row.</p></div>`;
    const per = row.total / n;
    const cells = [];
    for (const k of keys) {
      for (let j = 0; j < (figs[k] || 0); j++) {
        const sp = specs.get(`${rd.id}|${k}`);
        const mark = sp ? (sp.ratio >= 1 ? "up" : "down") : "";
        // One tab stop per category (its first figure), not one per figure.
        cells.push(`<span class="cv-fig${mark ? ` ${mark}` : ""}" tabindex="${j ? -1 : 0}" role="img" data-k="${esc(k)}" aria-label="${esc(label[rd.id]?.[k] || k)}"></span>`);
      }
    }
    // Legend: every category, with its share, the NZ share and a chevron for specialists. Categories that
    // round to no figure are still listed (greyed), so nothing silently disappears.
    const legend = keys.map((k) => {
      const sh = row.shares?.[k], nz = nat[rd.id]?.shares?.[k];
      const sp = specs.get(`${rd.id}|${k}`);
      const chev = sp ? `<em class="${sp.ratio >= 1 ? "up" : "down"}" title="${sp.ratio.toFixed(1)}× the NZ share">${sp.ratio >= 1 ? "▲" : "▼"}</em>` : "";
      return `<span class="cv-cz-k${figs[k] ? "" : " zero"}" data-k="${esc(k)}" title="${esc(label[rd.id]?.[k] || k)}: ${sh != null ? pct(sh, 1) : "–"}${nz != null ? ` (NZ ${pct(nz, 1)})` : ""}${figs[k] ? "" : ". Rounds to no figure."}"><i style="background:${esc(CATEGORY_COLOR[rd.id]?.[k] || "#888")}"></i>${esc(SHORT[rd.id]?.[k] || k)} <small>${sh != null ? pct(sh, 0) : "–"}</small>${chev}</span>`;
    }).join("");
    // NZ comparison bar (shares), aligned with the figures' order.
    const nzBar = nat[rd.id]?.shares ? `<div class="cv-cz-nz" title="New Zealand mix, same order"><span>NZ</span><div>${keys.map((k) => {
      const s = nat[rd.id].shares[k] || 0;
      return s > 0 ? `<i style="flex:${s};background:${esc(CATEGORY_COLOR[rd.id]?.[k] || "#888")}" title="${esc(SHORT[rd.id]?.[k] || k)}: ${pct(s, 1)} in New Zealand"></i>` : "";
    }).join("")}</div></div>` : "";
    const cap = `Each figure ≈ ${compact(per)} ${rd.noun[1]} · ${compact(row.total)} in all${rd.n && !row.figures ? " · rounded here" : ""}`;
    const extra = rd.id === "age" && med != null ? ` · median age ${med.toFixed(1)}${nzMed != null ? ` (NZ ${nzMed.toFixed(1)})` : ""}`
      : rd.id === "age" && medCore ? ` · median age ${medCore.value.toFixed(1)} in the ${medCore.area} urban area${nzMed != null ? ` (NZ ${nzMed.toFixed(1)})` : ""}` : "";
    return `<div class="cv-cz-row" data-row="${rd.id}" style="--n:${n}">${head}
      <div class="cv-figs" role="group" aria-label="${esc(rd.title)}: ${keys.filter((k) => figs[k]).map((k) => `${figs[k]} of ${n} ${SHORT[rd.id]?.[k] || k}`).join(", ")}">${cells.join("")}</div>
      ${nzBar}
      <div class="cv-cz-out" aria-live="polite" data-default="${esc(cap + extra)}">${esc(cap + extra)}</div>
      <div class="cv-cz-legend">${legend}</div>
    </div>`;
  }).join("");

  const unreliable = row0.reliable === false
    ? `<p class="cv-warn">Small urban area: random rounding of the census counts is large next to counts this small, so read these figures as rough.</p>` : "";
  return `
    <div class="cv-cz-top">
      ${med != null ? chip(med, nzMed, (v) => v.toFixed(1), "median age", "Median age (published by Stats NZ, 2023 Census)")
        : medCore ? chip(medCore.value, nzMed, (v) => v.toFixed(1), `median age, ${medCore.area} urban area`,
          `Stats NZ's published 2023 Census median age for the ${medCore.area} urban area, which holds ${pct(medCore.share, 0)} of this urban area's people. Stats NZ publishes no median for the whole functional urban area, and medians are never averaged.`)
        : `<div class="cv-cz-chip na" title="Stats NZ publishes median age for urban areas, not for functional urban areas; this one's main urban area holds under 60% of its people, so no median is shown (medians are never averaged)."><b>–</b><span>median age not published at this level</span></div>`}
      ${chip(ba, nzBa, (v) => pct(v, 0), "have a degree", "People 15+ with a bachelor's degree or higher (2023 Census, highest qualification)")}
      ${chip(ob, nzOb, (v) => pct(v, 0), "born overseas", "Residents born outside New Zealand (2023 Census, birthplace)")}
    </div>
    ${great}
    ${unreliable}
    <div class="cv-cz${row0.reliable === false ? " unreliable" : ""}">${rows}</div>
    <p class="cv-note">Stats NZ ${esc(data.vintage || "2023 Census")}: occupation (ANZSCO), age, main means of travel to work, highest qualification and birthplace. Census counts are randomly rounded to base 3, so the counts are ≈. Figures are rounded (largest remainder) so each row adds up; hover or tap a figure for its share. ▲▼ = at least 1.5× or at most 0.67× the NZ share. Commute counts workers, not all residents.</p>`;
}

/** Paint the figure canvases and wire the read-outs. */
export function mountCitizens(host, m, data) {
  if (!host || !data?.cities?.[m.city.id]) return;
  const row0 = data.cities[m.city.id];
  const nat = data.national || {};
  const dpr = Math.min(3, Math.max(1, Math.round((devicePixelRatio || 1) * 2) / 2));
  const paintAll = () => {
    host.querySelectorAll(".cv-cz-row[data-row]").forEach((rowEl) => {
      const rid = rowEl.dataset.row;
      rowEl.querySelectorAll(".cv-fig").forEach((el) => {
        const src = figureCanvas(rid, el.dataset.k, 36, dpr);
        const cv = document.createElement("canvas");
        cv.width = src.width;
        cv.height = src.height;
        cv.getContext("2d").drawImage(src, 0, 0);
        el.replaceChildren(cv);
      });
    });
    const g = host.querySelector("[data-great]");
    if (g) {
      const [rid, k] = g.dataset.great.split("|");
      const src = figureCanvas(rid, k, 36, dpr);
      const cv = document.createElement("canvas");
      cv.width = src.width;
      cv.height = src.height;
      cv.getContext("2d").drawImage(src, 0, 0);
      g.replaceChildren(cv);
    }
  };
  paintAll();
  // Once the citizen painter (render/art/people.js) loads, repaint the figures.
  loadPainter().then(() => { if (host.isConnected) paintAll(); });

  host.querySelectorAll(".cv-cz-row[data-row]").forEach((rowEl) => {
    const rid = rowEl.dataset.row;
    const rd = ROWS.find((r) => r.id === rid);
    const row = row0[rid];
    const out = rowEl.querySelector(".cv-cz-out");
    if (!row || !out) return;
    const show = (k) => {
      rowEl.querySelectorAll("[data-k]").forEach((el) => el.classList.toggle("lit", el.dataset.k === k));
      rowEl.classList.toggle("focus", !!k);
      if (!k) {
        out.textContent = out.dataset.default;
        out.classList.remove("on");
        return;
      }
      const sh = row.shares?.[k], nz = nat[rid]?.shares?.[k];
      out.innerHTML = `${esc(sentence(rid, k, sh, nz, m.city.name, rd.noun))}<small>${sh != null ? pct(sh, 1) : "–"} here${nz != null ? ` · ${pct(nz, 1)} in New Zealand` : ""}${row.counts?.[k] != null ? ` · ≈${compact(row.counts[k])} people` : ""}</small>`;
      out.classList.add("on");
    };
    let pinned = null;
    rowEl.addEventListener("pointerover", (e) => {
      const el = e.target.closest("[data-k]");
      if (el && rowEl.contains(el)) show(el.dataset.k);
    });
    rowEl.addEventListener("pointerleave", () => show(pinned));
    rowEl.addEventListener("focusin", (e) => {
      const el = e.target.closest("[data-k]");
      if (el) show(el.dataset.k);
    });
    rowEl.addEventListener("focusout", () => show(pinned));
    // A tap pins the category (phones have no hover); another tap on it lets go.
    rowEl.addEventListener("click", (e) => {
      const el = e.target.closest("[data-k]");
      if (!el) return;
      pinned = pinned === el.dataset.k ? null : el.dataset.k;
      show(pinned);
    });
  });
}
