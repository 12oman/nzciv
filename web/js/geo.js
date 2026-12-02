// Map projection of world.json (`projection`): a spherical Albers equal-area conic in map km (origin top-left,
// y down), with optional insets (the Chatham Islands). Mirrors pipeline/core/geo.py Albers + MapProjection; keep the
// two in sync. There is no built-in projection: a world without `projection` (the dev gallery's synthetic worlds)
// gets null from makeProjection(), and callers fall back to hash-based choices.
//
//   const p = makeProjection(world.projection);
//   p.inverse(x, y) → [lon, lat]   (map km → degrees; lon in (-180, 180]; undoes an inset's offset inside its frame)
//   p.forward(lon, lat) → [x, y]   (degrees → map km; applies an inset's offset inside its lon/lat box)
//   p.insets → [{id, dx, dy, frame: [x0, y0, x1, y1], label, ...}]
//   p.insetAt(x, y) → the inset whose frame holds map point (x, y), or null

const RAD = Math.PI / 180;
export const R_EARTH_KM = 6371.0088;

/** Longitude (or a longitude difference) in degrees, normalised into (-180, 180]. */
export function wrapLon(deg) {
  let d = (deg + 180) % 360;
  if (d < 0) d += 360;
  d -= 180;
  return d === -180 ? 180 : d;
}

// True if lon lies in [lonMin, lonMax] going east from lonMin (handles the antimeridian: 183.5 ≡ -176.5).
function inLonRange(lon, lonMin, lonMax) {
  const mod = (a) => ((a % 360) + 360) % 360;
  let span = mod(lonMax - lonMin);
  if (span === 0 && lonMax !== lonMin) span = 360;
  return mod(lon - lonMin) <= span + 1e-12;
}

/** Spherical Albers (Snyder 14-1..14-8), km, y north. Works for a southern cone (n < 0). */
export function albers(lat1, lat2, lat0, lon0, RE = R_EARTH_KM) {
  const p1 = lat1 * RAD, p2 = lat2 * RAD, p0 = lat0 * RAD;
  const n = (Math.sin(p1) + Math.sin(p2)) / 2;
  const c = Math.cos(p1) ** 2 + 2 * n * Math.sin(p1);
  const rho0 = (RE * Math.sqrt(c - 2 * n * Math.sin(p0))) / n;
  return {
    n, c, rho0, lon0, RE,
    forward(lon, lat) {
      const rho = (RE * Math.sqrt(c - 2 * n * Math.sin(lat * RAD))) / n;
      const theta = n * wrapLon(lon - lon0) * RAD;
      return [rho * Math.sin(theta), rho0 - rho * Math.cos(theta)];
    },
    inverse(x, y) {
      const sg = n >= 0 ? 1 : -1; // the sign fix: for n < 0 both rho and the atan2 arguments flip
      const dy = rho0 - y;
      const rho = sg * Math.hypot(x, dy);
      const theta = Math.atan2(sg * x, sg * dy);
      const q = (c - ((rho * n) / RE) ** 2) / (2 * n);
      return [wrapLon(lon0 + theta / n / RAD), Math.asin(Math.max(-1, Math.min(1, q))) / RAD];
    },
  };
}

/** A MapProjection from world.json `projection`, or null if it is missing or not an Albers projection. */
export function makeProjection(p) {
  if (!p || typeof p !== "object" || (p.kind != null && p.kind !== "albers")) return null;
  const nums = ["lat1", "lat2", "lat0", "lon0", "min_x", "max_y", "margin"];
  if (!nums.every((k) => Number.isFinite(p[k]))) return null;
  const a = albers(p.lat1, p.lat2, p.lat0, p.lon0, Number.isFinite(p.R) ? p.R : R_EARTH_KM);
  const insets = (Array.isArray(p.insets) ? p.insets : []).filter((i) => i && Array.isArray(i.frame) && i.frame.length === 4).map((i) => {
    const [x0, y0, x1, y1] = i.frame;
    const g = Array.isArray(i.geo) ? i.geo : [i.lon_min, i.lat_min, i.lon_max, i.lat_max];
    return {
      ...i, dx: +i.dx || 0, dy: +i.dy || 0,
      frame: [Math.min(x0, x1), Math.min(y0, y1), Math.max(x0, x1), Math.max(y0, y1)],
      lonMin: g[0], latMin: g[1], lonMax: g[2], latMax: g[3],
    };
  });
  const insetAt = (x, y) => insets.find((i) => x >= i.frame[0] && x <= i.frame[2] && y >= i.frame[1] && y <= i.frame[3]) || null;
  const insetFor = (lon, lat) => insets.find((i) => lat >= i.latMin && lat <= i.latMax && inLonRange(lon, i.lonMin, i.lonMax)) || null;
  return {
    params: p, insets, insetAt, n: a.n, lon0: p.lon0,
    forward(lon, lat) {
      const [ax, ay] = a.forward(lon, lat);
      const x = ax - p.min_x + p.margin, y = p.max_y - ay + p.margin;
      const i = insetFor(lon, lat);
      return i ? [x + i.dx, y + i.dy] : [x, y];
    },
    inverse(x, y) {
      const i = insetAt(x, y);
      if (i) { x -= i.dx; y -= i.dy; }
      return a.inverse(x + p.min_x - p.margin, p.max_y + p.margin - y);
    },
  };
}
