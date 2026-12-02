import { css } from "../color.js";
import { approx, esc, popShort } from "../format.js";
import { isCapital } from "../world.js";
import { yieldGrid, amenities, industries, gdpRow, popLine, growthSpan, showPanel, gdpEstimated } from "./infoPanel.js";

/**
 * Opens the panel for region `idx` (index into world.json regions / regions.json, same order).
 * ctx: {w, nation, regions (regions.json or null), cities, onClose, onPedia, onCity(city)}
 * The 16 regions are ranked among themselves; the Chatham Islands (ranked: false) are on the map but never ranked.
 */
export function openRegionPanel(idx, ctx) {
  const { w, nation } = ctx;
  const n = nation.nation;
  const geo = w.raw.regions[idx] || {};
  // regions.json is in the same order as world.json regions; fall back to matching by REGC code.
  let rg = ctx.regions?.[idx];
  if (rg && geo.code && rg.code && rg.code !== geo.code) rg = ctx.regions.find((s) => s.code === geo.code);
  rg = rg || { ...geo };
  const name = rg.name || geo.name || "Region";
  const abbr = rg.abbr || geo.abbr || "";
  const ranked = (rg.ranked ?? geo.ranked) !== false;
  const nRanked = (ctx.regions || w.raw.regions).filter((r) => r && r.ranked !== false).length;

  const cities = (ctx.cities || []).filter((c) => (c.regions || []).includes(abbr)).slice(0, 8);
  const cityRows = cities.length
    ? `<div class="city-list">${cities
        .map((c) => {
          const multi = (c.regions || []).length > 1 ? `<span class="muted"> · ${esc(c.regions.join("–"))}</span>` : "";
          return `<button class="city-row" data-city="${esc(c.id)}" title="${esc(c.full || c.name)}">
            <span class="cr-name">${isCapital(c) ? "★ " : ""}${esc(c.name)}${multi}</span>
            <span class="cr-pop">${approx(!!c.population_note, popShort(c.population))}</span><span class="cr-go" aria-hidden="true">›</span></button>`;
        })
        .join("")}</div>`
    : `<p class="muted">No urban areas in this region's data.</p>`;

  const hasEcon = rg.population != null || rg.yields;
  const full = rg.full || geo.full;
  const yieldTitle = ranked ? `Yields · rank among the ${nRanked} regions` : "Yields · not ranked";
  const rankNote = ranked
    ? `Ranks are among the ${nRanked} regions (1 = largest); the Chatham Islands are not ranked.`
    : "The Chatham Islands are shown in an inset and are not ranked among the regions; Stats NZ publishes no GDP series for them.";
  const gdpNote = gdpEstimated(rg)
    ? " Tasman and Nelson GDP are published together; the split between them is estimated (≈)."
    : "";
  showPanel({
    kind: "region",
    stripe: css(w.regionColor[idx] || [190, 190, 190]),
    title: name,
    sub: `${esc(abbr)}${full && full !== name ? ` · ${esc(full)}` : ""}${geo.code ? ` · code ${esc(geo.code)}` : ""}`,
    headExtra: hasEcon ? popLine(rg, growthSpan(rg, n)) : "",
    sections: [
      rg.yields && { title: yieldTitle, html: `<div class="yield-grid">${yieldGrid(nation, rg.yields, ranked ? rg.ranks : null, nRanked,
        { est: gdpEstimated(rg), rankTitle: `Rank among the ${nRanked} regions (1 = largest)` })}</div>` },
      hasEcon && { title: "Amenities &amp; Housing", html: amenities(rg, n) + gdpRow(rg) },
      rg.jobs && { title: "Top industries of residents · census", html: industries(rg, nation, 8) },
      { title: "Biggest urban areas", html: cityRows },
      !hasEcon && { title: "Data", html: `<p class="muted">Region statistics are not in this data build (regions.json is missing).</p>` },
    ],
    foot: `Source: Stats NZ, ${esc(nation.vintage)}${nation.gdp_vintage ? `; GDP: ${esc(nation.gdp_vintage)}` : ""}. ${rankNote}${gdpNote}`,
    onClose: ctx.onClose,
    onPedia: ctx.onPedia,
    wire(panel) {
      panel.querySelectorAll("[data-city]").forEach((b) => {
        b.onclick = () => {
          const c = ctx.cities.find((x) => x.id === b.dataset.city);
          if (c) ctx.onCity(c);
        };
      });
    },
  });
}
