"""Transverse Mercator on an ellipsoid, set up for NZTM2000 (EPSG:2193).

NZTM2000: GRS80 ellipsoid, central meridian 173°E, scale 0.9996, false easting 1,600,000 m,
false northing 10,000,000 m, latitude of origin 0 (so southern-hemisphere northings are
10,000,000 m minus the distance south of the equator). NZGD2000 lon/lat is treated as WGS84.

The forward and inverse use Krüger's series in n (the third flattening) to sixth order, as
written by Karney (2011, "Transverse Mercator with an accuracy of a few nanometers", eqs. 35
and 36). Truncated at n⁶ the series is accurate to well under a millimetre within 30° of the
central meridian, which covers the Chatham Islands (about 10.5° east of 173°E) as well as the
mainland. Only the map scale grows away from the meridian (≈ 1.0083 at the Chathams).

Usage:
    tm = TransverseMercator()            # NZTM2000 defaults
    e, n = tm(174.776, -41.2784)         # lon, lat in degrees → easting, northing in metres
    lon, lat = tm.inverse(e, n)
"""

from __future__ import annotations

import math

GRS80_A = 6378137.0
GRS80_INV_F = 298.257222101


def normalize_lon(lon: float) -> float:
    """Longitude in degrees folded into (-180, 180]."""
    lon = math.fmod(lon, 360.0)
    if lon <= -180.0:
        lon += 360.0
    elif lon > 180.0:
        lon -= 360.0
    return lon


class TransverseMercator:
    """Ellipsoidal transverse Mercator. The defaults are NZTM2000 (EPSG:2193)."""

    def __init__(self, lon0: float = 173.0, k0: float = 0.9996, fe: float = 1_600_000.0,
                 fn: float = 10_000_000.0, a: float = GRS80_A, inv_f: float = GRS80_INV_F, lat0: float = 0.0):
        self.lon0, self.k0, self.fe, self.fn = lon0, k0, fe, fn
        self.a, self.inv_f = a, inv_f
        f = 1.0 / inv_f
        self.e = math.sqrt(f * (2 - f))
        n = f / (2 - f)
        n2, n3, n4, n5, n6 = n * n, n ** 3, n ** 4, n ** 5, n ** 6
        # Rectifying radius.
        self.A = a / (1 + n) * (1 + n2 / 4 + n4 / 64 + n6 / 256)
        self.alpha = (
            n / 2 - 2 * n2 / 3 + 5 * n3 / 16 + 41 * n4 / 180 - 127 * n5 / 288 + 7891 * n6 / 37800,
            13 * n2 / 48 - 3 * n3 / 5 + 557 * n4 / 1440 + 281 * n5 / 630 - 1983433 * n6 / 1935360,
            61 * n3 / 240 - 103 * n4 / 140 + 15061 * n5 / 26880 + 167603 * n6 / 181440,
            49561 * n4 / 161280 - 179 * n5 / 168 + 6601661 * n6 / 7257600,
            34729 * n5 / 80640 - 3418889 * n6 / 1995840,
            212378941 * n6 / 319334400,
        )
        self.beta = (
            n / 2 - 2 * n2 / 3 + 37 * n3 / 96 - n4 / 360 - 81 * n5 / 512 + 96199 * n6 / 604800,
            n2 / 48 + n3 / 15 - 437 * n4 / 1440 + 46 * n5 / 105 - 1118711 * n6 / 3870720,
            17 * n3 / 480 - 37 * n4 / 840 - 209 * n5 / 4480 + 5569 * n6 / 90720,
            4397 * n4 / 161280 - 11 * n5 / 504 - 830251 * n6 / 7257600,
            4583 * n5 / 161280 - 108847 * n6 / 3991680,
            20648693 * n6 / 638668800,
        )
        # Northing of the latitude of origin (0 for NZTM).
        self._n0 = 0.0
        if lat0:
            _, self._n0 = self._xi_eta(math.radians(lat0), 0.0)
            self._n0 *= self.k0 * self.A

    def to_dict(self) -> dict:
        return {"kind": "transverse_mercator", "ellipsoid": {"a": self.a, "inv_f": self.inv_f},
                "lon0": self.lon0, "k0": self.k0, "fe": self.fe, "fn": self.fn}

    def _xi_eta(self, phi: float, dlam: float) -> tuple[float, float]:
        """(η, ξ) Gauss–Krüger coordinates on the unit rectifying sphere."""
        e = self.e
        s = math.sin(phi)
        t = math.sinh(math.atanh(s) - e * math.atanh(e * s))  # tan of the conformal latitude
        xi_p = math.atan2(t, math.cos(dlam))
        eta_p = math.atanh(math.sin(dlam) / math.sqrt(1 + t * t))
        xi, eta = xi_p, eta_p
        for j, al in enumerate(self.alpha, start=1):
            xi += al * math.sin(2 * j * xi_p) * math.cosh(2 * j * eta_p)
            eta += al * math.cos(2 * j * xi_p) * math.sinh(2 * j * eta_p)
        return eta, xi

    def __call__(self, lon: float, lat: float) -> tuple[float, float]:
        """lon, lat (degrees) → easting, northing (metres)."""
        dlam = math.radians(normalize_lon(lon - self.lon0))
        eta, xi = self._xi_eta(math.radians(lat), dlam)
        return self.fe + self.k0 * self.A * eta, self.fn + self.k0 * self.A * xi - self._n0

    forward = __call__

    def inverse(self, easting: float, northing: float) -> tuple[float, float]:
        """easting, northing (metres) → lon, lat (degrees), longitude in (-180, 180]."""
        xi = (northing - self.fn + self._n0) / (self.k0 * self.A)
        eta = (easting - self.fe) / (self.k0 * self.A)
        xi_p, eta_p = xi, eta
        for j, be in enumerate(self.beta, start=1):
            xi_p -= be * math.sin(2 * j * xi) * math.cosh(2 * j * eta)
            eta_p -= be * math.cos(2 * j * xi) * math.sinh(2 * j * eta)
        dlam = math.atan2(math.sinh(eta_p), math.cos(xi_p))
        tau_p = math.sin(xi_p) / math.hypot(math.sinh(eta_p), math.cos(xi_p))  # tan of the conformal latitude
        # Conformal → geodetic latitude: Newton's method on tau (Karney 2011, eqs. 19-21).
        e, e2 = self.e, self.e * self.e
        tau = tau_p
        for _ in range(8):
            sig = math.sinh(e * math.atanh(e * tau / math.sqrt(1 + tau * tau)))
            taui_p = tau * math.sqrt(1 + sig * sig) - sig * math.sqrt(1 + tau * tau)
            d = (tau_p - taui_p) / math.sqrt(1 + taui_p * taui_p) * (1 + (1 - e2) * tau * tau) / (
                (1 - e2) * math.sqrt(1 + tau * tau))
            tau += d
            if abs(d) < 1e-14:
                break
        lat = math.degrees(math.atan(tau))
        lon = normalize_lon(self.lon0 + math.degrees(dlam))
        return lon, lat


NZTM = TransverseMercator()
