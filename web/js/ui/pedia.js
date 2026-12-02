// The Almanac: what every number means and exactly where it comes from.
import { resolveTables } from "../terrain.js";
import { esc, LOCALE } from "../format.js";
import { parseHex, luminance } from "../color.js";
import { icon, glyph } from "./icon.js";

const COVER_ICON = { forest_deciduous: "l-forest", forest_evergreen: "l-forest", forest_mixed: "l-forest", cropland: "l-farmland", pasture: "l-farmland", urban: "l-developed" };
// Glyph colour that reads on a resource medallion (dark on light faces such as nuclear yellow or silver).
const inkOn = (hex) => {
  try { return /^#[0-9a-f]{6}$/i.test(hex || "") && luminance(parseHex(hex)) > 0.4 ? "#1c1710" : "#f8f0d8"; } catch { return "#f8f0d8"; }
};
const CATEGORY = { energy: "Energy", mineral: "Minerals", agri: "Agriculture" };

// One row per paged query: ArcGIS sources fetch "...&resultOffset=0", "=2000", ... as separate files; the Almanac lists
// the query once (without the offset) with its page count and total size.
function pagedFiles(files) {
  const out = new Map();
  for (const f of files) {
    const base = String(f.url || "").replace(/([?&])resultOffset=\d+&?/, "$1").replace(/[?&]$/, "");
    const g = out.get(base);
    if (!g) out.set(base, { ...f, url: base, pages: 1 });
    else {
      g.pages++;
      g.bytes = (g.bytes || 0) + (f.bytes || 0);
      if ((f.retrieved || "") > (g.retrieved || "")) g.retrieved = f.retrieved;
    }
  }
  return [...out.values()];
}

// "CC BY 4.0 (Stats NZ, Tatauranga Aotearoa)" → "CC BY 4.0" when the publisher already names Stats NZ.
function licenceShort(s) {
  const m = /^(.*?)\s*\(([^)]*)\)\s*$/.exec(s.license || "");
  if (!m) return s.license || "";
  const who = m[2].split(",")[0].trim();
  return who && String(s.publisher || "").includes(who) ? m[1] : s.license;
}

export function initPedia(data) {
  const modal = document.getElementById("pedia");
  const card = modal.querySelector(".modal-card");
  const nav = document.getElementById("pedia-nav");
  const body = document.getElementById("pedia-body");
  const srcName = (id) => data.sources?.find((s) => s.id === id)?.title || id || "";
  let restoreFocus = null;

  const h2 = (ic, fb, text) => `<h2>${icon(ic, fb, { size: 24 })}<span>${esc(text)}</span></h2>`;

  const pages = {
    "About this map": () => {
      const g = data.world.grid;
      const nRegions = (data.regions || data.world.regions || []).filter((r) => r && r.ranked !== false).length || 16;
      const nCities = data.cities?.length;
      return `
      ${h2("pedia", "📖", "About this map")}
      <p>This is Aotearoa New Zealand, drawn like a strategy game. Nothing is invented: every tile, town and number comes
      from public data, listed under <i>Sources</i>.</p>
      <h4>How it's built</h4>
      <p>The country is projected onto a flat map (Albers equal-area, standard parallels 36° S and 46° S, so areas are
      true) and cut into ${g.cols}×${g.rows} hexes, each ${(g.radius * 2).toLocaleString(LOCALE)} km corner to corner. Each hex
      belongs to the region and the territorial authority (district or city council) under its centre. Terrain comes from
      elevation samples inside each hex.</p>
      <p>The <b>Chatham Islands</b> (Rēkohu) lie about 800 km east of Christchurch. They are drawn in a framed inset closer
      to the mainland, not to position: the inset's hexes are sampled at the islands' true place, and nothing on the map
      (a road, a route, a distance) crosses the frame.</p>
      <p><b>Cities</b> are Stats NZ's ${nCities ? `${nCities} ` : ""}functional urban areas (FUA 2026): a town or city and
      the surrounding area whose residents commute into it, from Auckland down to towns of about 5,000 people. Their
      numbers cover the whole urban area, not just the town itself. Stats NZ sorts them into metropolitan areas and
      large, medium and small regional centres.</p>
      <p><b>Regions</b> are the ${nRegions} regional council regions. The Chatham Islands are not part of any region (Stats NZ
      files them as "Area Outside Region"): they are shown, but never ranked against the regions.</p>
      <h4>Controls</h4>
      <p>Drag or arrow keys / WASD to pan · scroll, +/– or double-click to zoom · click a town or a region to open it ·
      / or ⌘K to search · L to cycle lenses · R to show or hide resources · ? for all shortcuts · Esc to close.</p>
      <p>The address bar always holds a link to what you're looking at (lens, selection and view); use <i>Share</i> to copy it
      or to download a picture.</p>
      <h4>Credits</h4>
      <p>nzciv is a port of usaciv by Andrej Karpathy (MIT licence). Data © the publishers listed under <i>Sources</i>, used
      under their licences (mostly Creative Commons Attribution 4.0).</p>`;
    },
    Yields: () => `
      ${h2("y-production", "⚙️", "Yields")}
      <p>Civilization's yields mapped onto real measures. Job-based yields count <i>residents</i> employed in an industry
      (the 2023 Census records where workers live, not where they work). <b>Gold is GDP</b>: output per year in NZ dollars,
      for the year ended March ${esc(data.nation.gdp_year ?? "")}.</p>
      <table>${data.nation.yields.map((y) => `<tr><td class="ic" style="color:${esc(y.color)}">${glyph(y, 26)}</td><td><b style="color:${esc(y.color)}">${esc(y.label)}${y.key === "gold" ? " (GDP)" : ""}</b><br>${esc(y.description)}</td></tr>`).join("")}</table>
      <h4>Gold for towns and cities (≈)</h4>
      <p>Stats NZ publishes GDP by industry for regions, not for towns. Each region's GDP is shared out industry by industry
      in proportion to the employees working in each urban area (Stats NZ Business Demography); what is left is the rest of
      the region. The parts add back exactly to the published regional figures. Every urban-area GDP is therefore an
      estimate and is shown with ≈. Tasman and Nelson, which Stats NZ publishes as one series, are split the same way (≈).
      Owner-occupied housing (no employees) is shared by population. The Chatham Islands have no published GDP.</p>
      <h4>Counts and confidentiality</h4>
      <p>Stats NZ randomly rounds census counts to base 3 to protect privacy, and suppresses very small ones. An urban area's
      counts are sums of rounded counts for the small areas inside it, so they are shown with ≈ and can be slightly low;
      suppressed values are left out, never replaced by a guess. Missing data is shown as “–”, never as zero.</p>
      <h4>Amenities &amp; housing</h4>
      <p>Unemployment = unemployed ÷ labour force (usual residents aged 15 and over). Median household income and median
      <b>weekly</b> rent are Stats NZ's published medians; an urban area shows the median of its main urban core. Medians
      are never averaged or recomputed, so where Stats NZ publishes none the value is blank.</p>`,
    Regions: () => {
      const nRanked = (data.regions || []).filter((r) => r && r.ranked !== false).length || 16;
      return `
      ${h2("terrain", "🗺️", "Regions")}
      <p>Click any land hex without a town to open its region. A region's numbers are Stats NZ's published regional
      figures from the same sources as the towns (${esc(data.nation.vintage)}${data.nation.gdp_vintage ? `; GDP from ${esc(data.nation.gdp_vintage)}` : ""}),
      not the sum of its towns, so rural areas count too.</p>
      <p><b>Ranks</b> ("#3 of ${nRanked}") compare the ${nRanked} regions; 1 is the largest. The Chatham Islands are shown in their
      inset but are not ranked.</p>
      <p>Regions are colours on a map, not rival nations. A few urban areas and territorial authorities straddle a regional
      boundary (Taupō, Rangitīkei, Waitomo, Tararua, Waitaki and others): an urban area is listed under every region it
      touches, with its whole numbers.</p>
      ${data.regions ? "" : `<p class="muted">This data build has no regions.json, so region panels show names and towns only.</p>`}`;
    },
    Terrain: () => {
      const t = data.w?.tables || resolveTables(data.world.tables);
      const hasCover = Array.isArray(data.world.cover);
      const notes = data.world.tables?.notes || {};
      const row = (x) => `<tr><td class="nm">${x.color ? `<span class="swatch" style="background:${esc(x.color)}"></span>` : ""}${
        COVER_ICON[x.key] ? icon(COVER_ICON[x.key], "", { size: 15 }) + " " : ""}<b>${esc(x.name)}</b></td><td>${esc(x.rule || "")}</td></tr>`;
      return `
      ${h2("terrain", "🗺️", "Terrain")}
      <p>Each hex averages the ETOPO 2022 elevation samples inside it. Relief comes from the mean elevation and roughness
      (standard deviation) of those samples; shading comes from elevation differences with neighbouring hexes, lit from the
      north-west. Land cover is from the Land Cover Database (LCDB v6.0, 2023 classes, Manaaki Whenua – Landcare
      Research).</p>${notes.relief ? `<p class="muted">${esc(notes.relief)}</p>` : ""}
      <h4>${icon("l-forest", "🌲", { size: 16 })} Land cover</h4>
      ${hasCover
        ? `<p>The base colour of each hex is its dominant land-cover group: the largest group among the land samples inside it.
           Small symbols show the mix: trees scale with the forest share, and fields, reeds, shrubs and grass tufts mark farmland,
           wetland, scrub and grassland.</p>
           <table>${t.cover.filter((x) => x.id > 0).map(row).join("")}</table>${notes.cover ? `<p class="muted">${esc(notes.cover)}</p>` : ""}`
        : `<p class="muted">This data build has no land-cover layer yet; land is coloured by elevation.</p>`}
      <h4>Relief</h4>
      <table>${t.relief.map(row).join("")}</table>
      <h4>${icon("r-hydro", "💧", { size: 16 })} Water</h4>
      <table>${t.water.filter((x) => x.id > 0).map(row).join("")}</table>${notes.water ? `<p class="muted">${esc(notes.water)}</p>` : ""}
      <h4>Beyond the coast</h4>
      <p class="muted">No other country's land lies inside the map frame; everything beyond the coast is ocean. The Chatham
      Islands are framed in an inset (not to position).</p>`;
    },
    Lenses: () => `
      ${h2("layers", "▤", "Lenses")}
      <p>Lenses recolour the map by one measure, built from Stats NZ small-area data (${esc(data.lenses.vintage)}${
        data.lenses.unit ? `, by ${esc(String(data.lenses.unit).toUpperCase())}` : ""}). Each hex is sampled at 7 points; an
      area covering some of them is assumed to cover that share of the hex, and a small area that no sample hits is added
      to the hex containing its centre. Medians are Stats NZ's published values for the area, never averaged.${
        data.lenses.unit_rule ? ` ${esc(data.lenses.unit_rule)}` : ""}</p>
      <p>Lenses that show Māori data (Māori descent, te reo Māori, Māori religions) use only aggregate counts Stats NZ
      publishes; Māori data sovereignty applies (see Te Kāhui Raraunga's Māori Data Governance model). They describe
      places, not people or iwi. Every lens states its own caveat in the legend.</p>
      ${data.lenses.lenses?.length ? "" : `<p class="muted">This data build has no lenses yet.</p>`}
      <p>The legend shows how many hexes fall at each value. Hover or drag on it to show only that range on the map.</p>
      ${(data.lenses.groups || [{ id: null, name: "" }]).map((g) => {
        const ls = data.lenses.lenses.filter((l) => !g.id || l.group === g.id);
        if (!ls.length) return "";
        return `${g.name ? `<h3 class="grp">${icon(`g-${g.id}`, "", { size: 16 })} ${esc(g.name)}</h3>` : ""}${ls.map((l) => `
          <div class="lens-entry"><div class="le-ic">${glyph(l, 26)}</div><div>
          <h4>${esc(l.name)}</h4><p>${esc(l.description)}${l.note ? `<br><span class="muted">${esc(l.note)}</span>` : ""}<br>
          <i class="le-ramp" style="background:linear-gradient(90deg, ${(l.ramp || []).map(esc).join(",")})"></i>
          <span class="muted">Scale: ${esc(l.scale)}, ${l.domain[0].toLocaleString(LOCALE)}–${l.domain[1].toLocaleString(LOCALE)} ${esc(l.unit || "")}${
            l.higher_is === "good" ? " · higher is better" : l.higher_is === "bad" ? " · higher is worse" : ""}${l.source ? " · " + esc(srcName(l.source)) : ""}</span></p></div></div>`).join("")}`;
      }).join("")}`,
    Resources: () => {
      const r = data.resources;
      if (!r?.types?.length) {
        return `${h2("resources", "⛏️", "Resources")}<p class="muted">${esc(r?.summary?.note || "This data build has no resources layer.")}</p>`;
      }
      const count = new Map();
      for (const it of r.items || []) count.set(it.type, (count.get(it.type) || 0) + 1);
      const cats = [...new Set(r.types.map((t) => t.category || "other"))];
      return `
      ${h2("resources", "⛏️", "Resources")}
      <p>Resources mark the country's biggest power stations, mines, oil &amp; gas fields and farming on the tiles where they are.
      Only meaningful sites are shown: each type's threshold is in its description. When zoomed out, a hex shows its
      highest-ranked resource; zoom in to see more. Press <b>R</b> to show or hide them.</p>
      ${cats.map((c) => `<h4>${esc(CATEGORY[c] || c)}</h4><table class="res-table">
        <tr><th></th><th>Type</th><th>What counts</th><th>Sites</th></tr>
        ${r.types.filter((t) => (t.category || "other") === c).map((t) => `<tr>
          <td class="ic"><span class="res-ic" style="background:${esc(t.color || "#24384f")};color:${inkOn(t.color)}">${glyph(t, 20)}</span></td>
          <td class="nm"><b>${esc(t.name)}</b>${t.unit ? `<br><span class="muted">value in ${esc(t.unit)}</span>` : ""}</td>
          <td>${esc(t.description || "")}<br><span class="muted">Source: ${esc(srcName(t.source))}</span></td>
          <td class="num">${count.get(t.id) || 0}</td></tr>`).join("")}</table>`).join("")}`;
    },
    Sources: () => `
      ${h2("pedia", "📖", "Sources")}
      ${data.sources.map((s) => `
        <h4>${esc(s.title)}</h4>
        <p>${esc(s.description)}<br>
        <span class="muted">${esc(s.publisher)} · ${esc(licenceShort(s))}${s.vintage && !s.title.includes(s.vintage) ? " · " + esc(s.vintage) : ""} ·
        <a href="${esc(s.homepage)}" target="_blank" rel="noopener">homepage</a></span></p>
        <table>${pagedFiles(s.files || []).map((f) => `<tr><td><code>${esc(f.url)}</code>${f.pages > 1 ? ` <span class="muted">(${f.pages} pages)</span>` : ""}</td><td class="muted" style="white-space:nowrap">${esc((f.retrieved || "").slice(0, 10))}<br>${((f.bytes || 0) / 1e6).toFixed(1)} MB</td></tr>`).join("")}</table>`).join("")}`,
  };

  const show = (name) => {
    if (!pages[name]) name = "About this map";
    body.innerHTML = pages[name]();
    body.scrollTop = 0;
    nav.querySelectorAll("button").forEach((b) => {
      const on = b.dataset.page === name;
      b.classList.toggle("active", on);
      b.setAttribute("aria-current", on ? "page" : "false");
    });
  };
  nav.innerHTML = `<div class="hd">Almanac</div>` + Object.keys(pages).map((p) => `<button data-page="${esc(p)}">${esc(p)}</button>`).join("");
  nav.onclick = (e) => {
    const b = e.target.closest("button[data-page]");
    if (b) show(b.dataset.page);
  };
  const close = () => {
    if (modal.hidden) return;
    modal.hidden = true;
    if (restoreFocus && document.contains(restoreFocus)) restoreFocus.focus();
    restoreFocus = null;
  };
  modal.onclick = (e) => {
    if (e.target === modal || e.target.closest("[data-close]")) close();
  };
  // Keep Tab inside the dialog.
  modal.addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const f = [...card.querySelectorAll("button, a[href], [tabindex]:not([tabindex='-1'])")].filter((x) => x.offsetParent);
    if (!f.length) return;
    const first = f[0], last = f[f.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  });

  return {
    open(page = "About this map") {
      if (modal.hidden) restoreFocus = document.activeElement;
      show(page);
      modal.hidden = false;
      (nav.querySelector("button.active") || card.querySelector("[data-close]"))?.focus();
    },
    close,
    get isOpen() {
      return !modal.hidden;
    },
  };
}
