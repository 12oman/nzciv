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

export function initPedia(data) {
  const modal = document.getElementById("pedia");
  const card = modal.querySelector(".modal-card");
  const nav = document.getElementById("pedia-nav");
  const body = document.getElementById("pedia-body");
  const srcName = (id) => data.sources?.find((s) => s.id === id)?.title || id || "";
  let restoreFocus = null;

  const h2 = (ic, fb, text) => `<h2>${icon(ic, fb, { size: 24 })}<span>${esc(text)}</span></h2>`;

  // Numbers the pages quote, read from the data so the text cannot drift from the build.
  const fmtN = (x, d = 0) => (x == null || !Number.isFinite(+x) ? "–" : (+x).toLocaleString(LOCALE, { maximumFractionDigits: d }));
  const lat = (v) => `${fmtN(Math.abs(v), 1)}° ${v < 0 ? "S" : "N"}`;
  const lon = (v) => `${fmtN(Math.abs(v), 1)}° ${v < 0 ? "W" : "E"}`;
  const hexR = () => data.world.grid?.radius ?? null;
  const hexArea = () => (hexR() == null ? null : (3 * Math.sqrt(3) / 2) * hexR() ** 2);
  const landHexes = () => (Array.isArray(data.world.owner) ? data.world.owner.reduce((n, o) => n + (o >= 0 ? 1 : 0), 0) : null);
  const nRankedRegions = () => (data.regions || data.world.regions || []).filter((r) => r && r.ranked !== false).length || 16;
  const chathams = () => (data.world.projection?.insets || []).find((x) => x.id === "chathams") || null;
  // D7 sum check, recomputed in the browser: Σ urban-area parts + the rest of the region = the published total.
  const gdpCheck = () => {
    let n = 0, worst = 0;
    for (const r of data.regions || []) {
      const p = r?.gdp_parts;
      if (!p || r.gdp == null) continue;
      const sum = Object.values(p.fuas || {}).reduce((a, b) => a + (b || 0), 0) + (p.rest || 0);
      worst = Math.max(worst, Math.abs(sum - r.gdp));
      n++;
    }
    return n ? { n, worst } : null;
  };
  const growthYears = () => {
    const y = data.nation.growth_years;
    return Array.isArray(y) && y.length === 2 ? y : [2018, 2023];
  };
  const MAORI_CAVEAT = () => data.lenses?.lenses?.find((l) => l.maori_caveat)?.maori_caveat
    || "Māori data: aggregate counts published by Stats NZ from the 2023 Census. Māori data sovereignty applies; see Te Kāhui Raraunga's Māori Data Governance model. Shown as a description of places, not of people or iwi.";
  const UPSTREAM = `nzciv is a port of <a href="https://karpathy.ai/usaciv" target="_blank" rel="noopener">usaciv</a> by Andrej Karpathy (MIT)`;

  const pages = {
    "About this map": () => {
      const g = data.world.grid;
      const p = data.world.projection || {};
      const nCities = data.cities?.length;
      const ins = chathams();
      const land = landHexes();
      return `
      ${h2("pedia", "📖", "About this map")}
      <p>This is Aotearoa New Zealand, drawn like a strategy game. Nothing is invented: every tile, town and number comes
      from public data, listed under <i>Sources</i>. Where a number is an estimate it is marked ≈; where a figure is not
      published it is blank (–), never zero.</p>
      <h4>The map and its hexes</h4>
      <p>The country is projected onto a flat map with an <b>Albers equal-area</b> projection${p.lat1 != null
        ? ` (standard parallels ${lat(p.lat1)} and ${lat(p.lat2)}, origin ${lat(p.lat0)}, central meridian ${lon(p.lon0)})` : ""},
      so every hex covers the same area of real ground wherever it sits, from Northland to Rakiura / Stewart Island. (NZTM, the usual
      New Zealand map grid, keeps shapes rather than areas, so it is not used for the grid.)</p>
      <p>The map is cut into ${g.cols}×${g.rows} pointy-topped hexes with a <b>radius of ${fmtN(hexR(), 1)} km</b>
      (${fmtN(hexR() * 2, 1)} km corner to corner), so each hex is <b>about ${fmtN(hexArea())} km²</b>${land ? `; ${fmtN(land)} of them are land` : ""}.
      That size was chosen by building the map at 5, 6 and 8 km and measuring: 5 km is the only one that gives a country of
      3,000–4,500 land hexes while keeping Nelson (the smallest region) at six hexes, the long lakes such as Wakatipu and
      Te Anau with their shape, Banks Peninsula as a peninsula and the Marlborough Sounds as a broken coast, and the data
      files stay small enough to load quickly. Anything narrower than a hex (Lyttelton Harbour, most rivers) does not show
      as its own tile.</p>
      <p>Each hex belongs to the region and the territorial authority (district or city council) that most of its sample
      points fall in. Terrain comes from elevation and land-cover samples inside each hex (see <i>Terrain</i>).</p>
      <h4>The Chatham Islands inset</h4>
      <p>The <b>Chatham Islands / Rēkohu</b> lie about 800 km east of Christchurch. They are drawn in a framed inset
      ${ins ? `moved ${fmtN(Math.abs(ins.dx))} km ${ins.dx < 0 ? "west" : "east"} ` : ""}into empty ocean, at the same scale and
      in the same projection, so they are not shown in their true position. Their hexes are sampled at the islands' real place,
      and nothing on the map (a road, a route, a distance) crosses the frame.</p>
      <h4>Towns, cities and regions</h4>
      <p><b>Cities</b> are Stats NZ's ${nCities ? `${nCities} ` : ""}functional urban areas (FUA 2026): a town or city and
      the surrounding area whose residents commute into it, from Auckland down to towns of a few thousand people. Their
      numbers cover the whole urban area, not just the town itself. Stats NZ sorts them into metropolitan areas and
      large, medium and small regional centres. The capital is Wellington.</p>
      <p><b>Regions</b> are the ${nRankedRegions()} regional council regions. The Chatham Islands are not part of any region (Stats NZ
      files them as "Area Outside Region"): they are shown, but never ranked against the regions.</p>
      <h4>What is deliberately not on the map</h4>
      <p>Iwi rohe, iwi affiliation, marae, wāhi tapu and wāhi tūpuna, urupā, Treaty settlement areas and iwi Māori
      partnership board areas are <b>deliberately not mapped</b>: they are not game assets, and none of that data is
      collected, stored or drawn. A build check fails if a source, or a feature or class field in the data, names any of them. Heritage
      places are chosen to leave out wāhi tapu, wāhi tūpuna, pā, marae and burial grounds; Māori data shown in lenses follows the
      rules under <i>Lenses</i>.</p>
      <p>There are <b>no conquest mechanics</b>. Regions are administrative colours, not rival civilisations: nothing can
      be claimed, captured or conquered, and defence sites are shown as where the New Zealand Defence Force works, not as
      forces. The game look is a way of reading real statistics.</p>
      <h4>Controls</h4>
      <p>Drag or arrow keys / WASD to pan · scroll, +/– or double-click to zoom · click a town or a region to open it ·
      / or Ctrl K (⌘K on a Mac) to search · L to cycle lenses · R to show or hide resources · ? for all shortcuts · Esc to close.</p>
      <p>The address bar always holds a link to what you're looking at (lens, selection and view); use <i>Share</i> to copy it
      or to download a picture.</p>
      <h4>Credits</h4>
      <p>${UPSTREAM}. Data © the publishers listed under <i>Sources</i>, used under their licences (mostly Creative Commons
      Attribution 4.0). More under <i>Credits</i>.</p>`;
    },
    Yields: () => {
      const gy = data.nation.gdp_year;
      const [y0, y1] = growthYears();
      const chk = gdpCheck();
      return `
      ${h2("y-production", "⚙️", "Yields")}
      <p>Civilization's yields mapped onto real measures. Job-based yields count <i>residents</i> employed in an industry
      (the 2023 Census records where workers live, not where they work). <b>Gold is GDP</b>: output per year in New
      Zealand dollars (NZ$, current prices), for the year ended March ${esc(gy ?? "")}.</p>
      <table>${data.nation.yields.map((y) => `<tr><td class="ic" style="color:${esc(y.color)}">${glyph(y, 26)}</td><td><b style="color:${esc(y.color)}">${esc(y.label)}${y.key === "gold" ? " (GDP)" : ""}</b><br>${esc(y.description)}</td></tr>`).join("")}</table>
      <h4>Gold for towns and cities (≈)</h4>
      <p>Stats NZ publishes GDP by industry for regions, not for towns. So each region's GDP is <b>apportioned</b> to the
      functional urban areas inside it, industry by industry, by the number of <b>employees</b> working there (Stats NZ
      Business Demography, February ${esc(gy ?? "")}, inside the GDP year):</p>
      <p style="text-align:center"><i>urban area's share of industry i</i> = GDP(region, i) × employees(urban area, i) ÷ employees(region, i)</p>
      <p>Whatever is not in an urban area is the rest of the region. Owner-occupied housing (which has no employees) is
      shared by population, and product taxes by each area's share of the region's industry total. Tasman and Nelson,
      which Stats NZ publishes as one series, are split the same way. Every urban-area GDP is therefore an estimate and is
      shown with ≈. The Chatham Islands have no published GDP, so theirs is blank.</p>
      <p><b>Sum check.</b> The parts are rounded so that the urban areas plus the rest add back exactly to each published
      regional figure.${chk ? ` Recomputed here from the loaded data: ${chk.n} regions, ${chk.worst < 0.5
        ? "every one adds back exactly" : `largest gap NZ$${fmtN(chk.worst / 1e6, 1)} million`}.` : ""}</p>
      <p class="muted">GDP is counted where people work and population where they live, so GDP per person runs high in job
      centres (Queenstown, Wellington) and low in commuter towns. Employee counts are randomly rounded, so a small
      industry line can show ≈ 0.</p>
      <h4>Growth</h4>
      <p>Population change is the 2023 Census count ÷ the ${y0} Census count − 1, usually resident people, on the same
      2023 boundaries (Stats NZ publishes both censuses on them), for towns, regions and the country alike, so every growth
      figure uses one method over the same ${y1 - y0} years. An urban area's growth is built from sums of rounded counts,
      so it is ≈ (within about 0.3 percentage points).</p>
      <h4>Counts and confidentiality</h4>
      <p>To protect privacy, Stats NZ applies <b>fixed random rounding to base 3</b> to census and business counts: every
      count is rounded up or down to a multiple of 3, the same way each time it appears, and large totals may be rounded
      further. Very small counts and some medians are <b>suppressed</b> (confidential). An urban area's counts are sums of
      rounded counts for the small areas inside it, so they are shown with ≈ and can be slightly low. Suppressed values come
      through as <b>no data</b>: they are left out of sums, never replaced by a guess or by zero, and show as “–” (or as
      hatched grey on a lens).</p>
      <h4>Amenities &amp; housing</h4>
      <p>Unemployment = unemployed ÷ labour force (usual residents aged 15 and over). Median household income and median
      <b>weekly</b> rent are Stats NZ's published medians; an urban area shows the median of its main urban core, labelled
      with that area's name. Medians are never averaged or recomputed, so where Stats NZ publishes none the value is blank.</p>`;
    },
    Regions: () => {
      const nRanked = nRankedRegions();
      const nTAs = data.world.tas?.length;
      return `
      ${h2("terrain", "🗺️", "Regions")}
      <p>Click any land hex without a town to open its region. A region's numbers are Stats NZ's published regional
      figures from the same sources as the towns (${esc(data.nation.vintage)}${data.nation.gdp_vintage ? `; GDP from ${esc(data.nation.gdp_vintage)}` : ""}),
      not the sum of its towns, so rural areas count too.</p>
      <p><b>Ranks</b> ("#3 of ${nRanked}") compare the ${nRanked} regions; 1 is the largest. The Chatham Islands are shown in their
      inset but are not ranked.</p>
      <p>Hovering a hex also names its <b>territorial authority</b>${nTAs ? ` (one of ${nTAs})` : ""}: the district or city
      council. Some territorial authorities and urban areas straddle a regional boundary (Taupō, Rangitīkei, Waitomo,
      Tararua, Waitaki and others): an urban area is listed under every region it touches, with its whole numbers.</p>
      <p>Regions are colours on a map, not rival nations. Region names drop the word "Region" so they fit on the map;
      Stats NZ's official name is shown in the panel.</p>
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
      <p>Each ${fmtN(hexArea())} km² hex summarises the ETOPO 2022 elevation samples inside it (NOAA's global relief model,
      15 arc-seconds). Relief comes from the mean elevation and roughness (standard deviation) of those samples; the named
      summits (Aoraki / Mount Cook, Mount Aspiring / Tititea, Tapuae-o-Uenuku, Ruapehu, Taranaki Maunga) keep their
      published heights, because a ${fmtN(hexR(), 1)} km average would flatten a lone cone. Shading comes from elevation
      differences with neighbouring hexes, lit from the north-west. Land cover is from the Land Cover Database (LCDB v6.0,
      2023 classes, Manaaki Whenua – Landcare Research).</p>${notes.relief ? `<p class="muted">${esc(notes.relief)}</p>` : ""}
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
      <p class="muted">Lakes, fiords and the Marlborough Sounds are drawn a little wider than the real water so that they
      survive at this hex size.</p>
      <h4>Beyond the coast</h4>
      <p class="muted">No other country's land lies inside the map frame; everything beyond the coast is ocean. The Chatham
      Islands are framed in an inset (not to position; see <i>About this map</i>).</p>`;
    },
    Lenses: () => `
      ${h2("layers", "▤", "Lenses")}
      <p>Lenses recolour the map by one measure. Most are built from Stats NZ small-area data (${esc(data.lenses.vintage)}${
        data.lenses.unit ? `, by ${esc(String(data.lenses.unit).toUpperCase())}` : ""}). The exceptions: earthquakes come
      from GeoNet; forest, native forest, farmland and built-up land from the Land Cover Database (LCDB), per
      hex; psychological distress from the New Zealand Health Survey, by region; and dairy cattle and sheep from Stats NZ's
      Agricultural Production Statistics, by territorial authority. For the census lenses, each hex is sampled at 7 points; an
      area covering some of them is assumed to cover that share of the hex, and a small area that no sample hits is added
      to the hex containing its centre. Medians are Stats NZ's published values for the area, never averaged.${
        data.lenses.unit_rule ? ` ${esc(data.lenses.unit_rule)}` : ""}</p>
      <p>Census counts behind the lenses are randomly rounded and some are suppressed (see <i>Yields</i>); a hex with no
      published value is hatched grey, never coloured as zero. Every lens gives its own caveat in the legend.</p>
      <h4>Māori data and Māori data sovereignty</h4>
      <p>Three lenses show <b>Māori data</b>: Māori descent, te reo Māori speakers, and Māori religions within the
      non-Christian faith lens. They use only aggregate figures Stats NZ publishes from the 2023 Census, nothing about any
      person, whānau, hapū or iwi. <b>Māori data sovereignty</b> applies: Māori have rights and interests in data about
      Māori, and its use should follow Māori governance. nzciv follows the principles of
      <a href="https://www.kahuiraraunga.io/" target="_blank" rel="noopener">Te Kāhui Raraunga</a>'s Māori Data Governance
      model as far as a public map can: these lenses describe places, not people or iwi; they have their own colour ramps
      (no skin tones); they are never used for deficit framing, ranked, or offered as a sort order in tables; and the caveat travels with them in the
      legend, the tooltip and every table that shows them:</p>
      <p class="muted">${esc(MAORI_CAVEAT())}</p>
      ${data.lenses.lenses?.length ? "" : `<p class="muted">This data build has no lenses yet.</p>`}
      <p>The legend shows how many hexes fall at each value. Hover or drag on it to show only that range on the map.</p>
      ${(data.lenses.groups || [{ id: null, name: "" }]).map((g) => {
        const ls = (data.lenses.lenses || []).filter((l) => !g.id || l.group === g.id);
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
      Only meaningful sites are shown: each type's threshold is in its description. Units are metric: MW, tonnes a year,
      hectares and head of stock. When zoomed out, a hex shows its highest-ranked resource; zoom in to see more. Press <b>R</b>
      to show or hide them.</p>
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
      <p>Every data set the map reads, with its publisher, licence, vintage and the exact files fetched (date and size).
      Most are Crown copyright or other publishers' data released under Creative Commons Attribution 4.0; each licence is
      quoted in the publisher's own words. Where a government site refuses scripted downloads, the official file was read from
      a pinned Internet Archive copy, and the original address is given beside it.</p>
      ${data.sources.length ? "" : `<p class="muted">This data build has no sources.json.</p>`}
      ${data.sources.map((s) => {
        const files = pagedFiles(s.files || []);
        const archived = files.some((f) => f.snapshot || f.original_url || /web\.archive\.org/.test(f.url || ""));
        return `
        <h4>${esc(s.title)}</h4>
        <p>${esc(s.description)}<br>
        <span class="muted">${esc(s.publisher)}${s.vintage && !s.title.includes(s.vintage) ? " · " + esc(s.vintage) : ""} ·
        <a href="${esc(s.homepage)}" target="_blank" rel="noopener">homepage</a>${archived ? " · archived copy" : ""}</span><br>
        <span class="muted"><b>Licence:</b> ${esc(s.license || "not stated")}</span>${
          Array.isArray(s.used_for) && s.used_for.length ? `<br><span class="muted"><b>Used for:</b> ${esc(s.used_for.join("; "))}</span>` : ""}</p>
        <table>${files.map((f) => `<tr><td><code>${esc(f.url)}</code>${f.pages > 1 ? ` <span class="muted">(${f.pages} pages)</span>` : ""}${
          f.original_url && f.original_url !== f.url ? `<br><span class="muted">original: <code>${esc(f.original_url)}</code></span>` : ""}</td><td class="muted" style="white-space:nowrap">${esc((f.retrieved || "").slice(0, 10))}<br>${((f.bytes || 0) / 1e6).toLocaleString(LOCALE, { minimumFractionDigits: 1, maximumFractionDigits: 1 })} MB</td></tr>`).join("")}</table>`;
      }).join("")}`,
    Credits: () => {
      // One name per publisher: the text before any bracket or comma, and "Stats NZ – Tatauranga Aotearoa" folds into
      // "Stats NZ". The project's own curated lists are not a publisher.
      const raw = [...new Set((data.sources || []).map((s) => String(s.publisher || "").split(/[,;(]/)[0].trim()))]
        .filter((p) => p && p !== "nzciv");
      const pubs = raw.filter((p) => !raw.some((q) => q !== p && p.startsWith(q + " ")));
      return `
      ${h2("pedia", "📖", "Credits")}
      <h4>Code</h4>
      <p>${UPSTREAM}. The architecture, the hand-drawn art engine, the interface and the rules for being honest about data
      are Karpathy's; the port replaces the geography, the sources and the assumptions with New Zealand ones.</p>
      <p>MIT licence. Copyright (c) 2026 Andrej Karpathy. Copyright (c) 2026 Roman Mitch.
      The full source, with the data pipeline that rebuilds every file from the publishers' downloads, is
      <a href="nzciv-source.zip" download>nzciv-source.zip</a> (see its README).</p>
      <h4>Data</h4>
      <p>Data © the publishers below, used under the licences given for each under <i>Sources</i>. Most are Creative
      Commons Attribution 4.0; Natural Earth, OurAirports and the World Port Index are public domain, and Wikidata is CC0.
      Insurance Council of New Zealand disaster costs are facts quoted with attribution (no text is copied).</p>
      <p class="muted">${pubs.map(esc).join(" · ")}</p>
      <h4>Names</h4>
      <p>Place names are the official names from the New Zealand Gazetteer (New Zealand Geographic Board Ngā Pou Taunaha o
      Aotearoa), with macrons and dual names such as Aoraki / Mount Cook; Stats NZ area names are shown as Stats NZ
      publishes them.</p>
      <h4>Art</h4>
      <p>Every tile, banner, icon and figure is drawn in code. There are no image files apart from the social-card picture,
      which is a render of this map.</p>`;
    },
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
