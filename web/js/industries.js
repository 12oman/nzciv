// Short, sentence-case industry labels for tight UI (cards, bars, pickers). Keys are nation.json `industries`
// (ANZSIC06 divisions, the `jobs` keys) and `gdp_industries` (Stats NZ regional GDP lines). The full ANZSIC06 / Stats NZ
// names stay in nation.json and go in tooltips. ext/cityView/model.js INDUSTRY uses the same wording.
export const INDUSTRY_SHORT = Object.freeze({
  agriculture: "Agriculture", farming: "Farming", forestry_mining_utilities: "Primary & utilities",
  information_arts_other: "Media & other services", owner_occupied: "Owner-occupied homes", taxes: "Taxes",
  mining: "Mining", construction: "Construction", manufacturing: "Manufacturing", wholesale: "Wholesale",
  retail: "Retail", transportation: "Transport & logistics", utilities: "Utilities", information: "Information & media",
  finance: "Finance", real_estate: "Real estate", professional: "Professional services", admin: "Admin services",
  education: "Education", health: "Health care", arts: "Arts & recreation", accommodation: "Hospitality",
  other: "Other services", public_admin: "Government",
});

/** The short label of an industry key, else `fallback` (a full name) without any trailing "(…)". */
export const industryShort = (key, fallback = key) =>
  INDUSTRY_SHORT[key] || String(fallback || "").replace(/\s*\(.*\)\s*$/, "");
