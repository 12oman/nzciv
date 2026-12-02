// Population thresholds the advisors rank urban areas by, from the app's one SIZE table (web/js/sizes.js), so the
// advisors, the yield report and the map agree:
//   URBAN_MIN      the smallest functional urban area listed in per-person, growth and specialisation rankings
//                  (the 17 metropolitan and large regional centres), where small towns with one big employer swing
//   BIG_URBAN_MIN  the metropolitan areas (Auckland … Dunedin)
import { SIZE } from "../../../sizes.js";

export const URBAN_MIN = SIZE.urbanMin;
export const BIG_URBAN_MIN = SIZE.bigUrbanMin;
/** "40k", "100k", "1.5m": a round population threshold for notes and buttons (count3 would say "40.0k"). */
export const sizeLabel = (n) => (n >= 1e6 ? `${+(n / 1e6).toFixed(1)}m` : n >= 1e3 ? `${+(n / 1e3).toFixed(1)}k` : String(n));
