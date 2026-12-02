import { css } from "../color.js";
import { esc } from "../format.js";
import { isCapital } from "../world.js";
import { yieldGrid, amenities, industries, gdpRow, popLine, growthSpan, showPanel, hidePanel, gdpEstimated } from "./infoPanel.js";

/**
 * A city is a Stats NZ functional urban area (cities.json, FUA 2026).
 * ctx: {w, nation, onClose, onPedia, onRegion(regionIndex)}
 */
export function openCityPanel(city, ctx) {
  const { w, nation } = ctx;
  const n = nation.nation;
  const owner = city.cell != null ? w.raw.owner[city.cell] : -1;
  const col = css(w.regionColor[owner] || [190, 190, 190]);

  // The regions the urban area touches, as links to their region panels.
  const regions = (city.regions || [])
    .map((abbr) => ({ abbr, i: w.raw.regions.findIndex((s) => s.abbr === abbr) }))
    .map(({ abbr, i }) => (i >= 0 && ctx.onRegion
      ? `<button class="chip" data-region="${i}" title="Open ${esc(w.raw.regions[i].name)}">${esc(abbr)}</button>`
      : `<span class="chip">${esc(abbr)}</span>`))
    .join("");

  const growth = growthSpan(city, n);
  const est = gdpEstimated(city);

  showPanel({
    kind: "city",
    kindLabel: city.fua_class_name || "Urban area",
    stripe: col,
    title: city.name,
    titleHtml: `${isCapital(city) ? `<span class="cap" title="Capital city">★</span> ` : ""}${esc(city.name)}`,
    sub: `Functional urban area${regions ? `<div class="chips">${regions}</div>` : ""}`,
    headExtra: popLine(city, growth),
    sections: [
      { title: "Yields", html: `<div class="yield-grid">${yieldGrid(nation, city.yields, null, 0, { est })}</div>` },
      { title: "Amenities &amp; Housing", html: amenities(city, n) + gdpRow(city) },
      { title: "Industries of residents · census", html: industries(city, nation) },
    ],
    foot: `Source: Stats NZ, ${esc(nation.vintage)} (usual residents; counts are randomly rounded, so sums are ≈)${
      nation.gdp_vintage ? `; GDP: ${esc(nation.gdp_vintage)}, apportioned to the urban area by employee counts (≈)` : ""}.
      Green ×N = this industry's share of workers is N× the NZ share.`,
    onClose: ctx.onClose,
    onPedia: ctx.onPedia,
    wire(panel) {
      panel.querySelectorAll("[data-region]").forEach((b) => (b.onclick = () => ctx.onRegion(+b.dataset.region)));
    },
  });
}

export const closeCityPanel = hidePanel;
