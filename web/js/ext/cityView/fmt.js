// Number formatting for the City View: format.js's compact helpers with a roll-over fix, so a value that rounds up
// to the next unit reads "1.0m" rather than "1000k" (e.g. 999,600 people). format.js is shared with the rest of the
// app (it owns the locale and the suffixes); this wrapper keeps the same output for every other value, whatever
// suffixes format.js prints.
import { compact as baseCompact, popShort as basePopShort } from "../../format.js";

/** Rounds n up to the next unit when its compact form would print 1000 of the current one. */
function rollover(n, fmt) {
  if (n == null || Number.isNaN(n)) return fmt(n);
  const s = fmt(n);
  if (!/^-?1000(?:\.0+)?\s*[A-Za-z]+$/.test(s)) return s;
  // The printed unit is 10^(3j) for j = floor(log10(|n|) / 3); the next one up is 10^(3(j + 1)).
  const j = Math.floor(Math.log10(Math.abs(n)) / 3);
  return fmt(Math.sign(n) * 10 ** (3 * (j + 1)));
}

export const compact = (n) => rollover(n, baseCompact);
/** NZD, short ("$157.3bn"). The whole app is in NZD; "NZ$" is only for share images and out-of-context text. */
export const money = (n) => (n == null ? "–" : "$" + compact(n));
/** Prefix "≈" for an estimated value (apportioned GDP, sums of randomly rounded counts); "–" stays bare. */
export const approx = (on, s) => (on && s !== "–" ? `≈${s}` : s);
export const yieldValue = (y, v) => (y.unit === "nzd" ? money(v) : compact(v));
export const popShort = (n) => rollover(n, basePopShort);
