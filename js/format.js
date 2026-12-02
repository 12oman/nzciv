// Number formatting shared by the whole app (one locale, one set of suffixes). Money is NZD everywhere
// (docs/DATA_CONTRACTS.md "Global rules"): "$" in context, "NZ$" where a figure can be read out of context
// (share images, tooltips). Compact suffixes follow NZ Government / Stats NZ style: k, m, bn, tn.
export const LOCALE = "en-NZ";

export function compact(n) {
  if (n == null || Number.isNaN(n)) return "–";
  const a = Math.abs(n);
  // A value that rounds up to 1000 of a unit is written in the next one ("1.0m", not "1000k").
  if (a >= 999.5e9) return (n / 1e12).toFixed(a >= 1e13 ? 1 : 2) + "tn";
  if (a >= 999.5e6) return (n / 1e9).toFixed(a >= 1e11 ? 0 : 1) + "bn";
  if (a >= 999.5e3) return (n / 1e6).toFixed(a >= 1e8 ? 0 : 1) + "m";
  if (a >= 999.5) return (n / 1e3).toFixed(a >= 1e5 ? 0 : 1).replace(/\.0$/, "") + "k";
  return String(Math.round(n));
}

/** NZD, compact ("$157bn"). */
export const money = (n) => (n == null ? "–" : "$" + compact(n));
/** NZD, compact, with the currency spelt out ("NZ$157bn") for text read out of context. */
export const moneyNZ = (n) => (n == null ? "–" : "NZ$" + compact(n));
/** NZD, whole dollars with grouping ("$97,000"). */
export const dollars = (n) => (n == null ? "–" : "$" + Math.round(n).toLocaleString(LOCALE));
export const int = (n) => (n == null ? "–" : Math.round(n).toLocaleString(LOCALE));
export const pct = (x, d = 1) => (x == null ? "–" : (x * 100).toFixed(d) + "%");
/** Prefix "≈" to an estimated value (apportioned GDP, sums of randomly rounded counts); "–" stays bare. */
export const approx = (on, s) => (on && s !== "–" ? `≈${s}` : s);

// nation.json yields[].unit: "workers" or "nzd".
export function yieldValue(y, v) {
  return y.unit === "nzd" ? money(v) : compact(v);
}

export function popShort(n) {
  if (n >= 1e7) return Math.round(n / 1e6) + "m";
  if (n >= 1e6) return (n / 1e6).toFixed(1) + "m";
  if (n < 1e4) return (n / 1e3).toFixed(1).replace(/\.0$/, "") + "k"; // NZ towns: "6.7k", not "7K"
  return Math.round(n / 1e3) + "k";
}

export const esc = (s) =>
  String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
