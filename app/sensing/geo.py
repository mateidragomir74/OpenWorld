"""Latitude/longitude <-> site metres, and point-in-polygon. Standard library only.

The site frame is the crowd simulator's: x to the right of the camera, y towards the stage, metres, origin at the front
centre of the main pen. `bearing_deg` is the compass bearing of +y. Matches `toLatLon` in sim/src/sensors.js (a local
equirectangular projection: well under a centimetre of error across a few hundred metres).
"""
from __future__ import annotations

import math

EARTH_R = 6371008.8


class LocalFrame:
    def __init__(self, lat: float, lon: float, bearing_deg: float = 0.0):
        self.lat0, self.lon0, self.bearing = float(lat), float(lon), float(bearing_deg)
        b = math.radians(self.bearing)
        self._c, self._s = math.cos(b), math.sin(b)
        self._kx = EARTH_R * math.cos(math.radians(self.lat0)) * math.pi / 180.0   # metres per degree of longitude
        self._ky = EARTH_R * math.pi / 180.0                                         # metres per degree of latitude

    @classmethod
    def from_dict(cls, d: dict) -> "LocalFrame":
        return cls(d["lat"], d["lon"], d.get("bearing_deg", 0.0))

    def to_xy(self, lat: float, lon: float) -> tuple[float, float]:
        east = (lon - self.lon0) * self._kx
        north = (lat - self.lat0) * self._ky
        return self._c * east - self._s * north, self._s * east + self._c * north

    def to_latlon(self, x: float, y: float) -> tuple[float, float]:
        east = x * self._c + y * self._s
        north = -x * self._s + y * self._c
        return self.lat0 + north / self._ky, self.lon0 + east / self._kx


def point_in_poly(x: float, y: float, poly) -> bool:
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def poly_area(poly) -> float:
    s = 0.0
    j = len(poly) - 1
    for i in range(len(poly)):
        s += poly[j][0] * poly[i][1] - poly[i][0] * poly[j][1]
        j = i
    return abs(s) / 2.0
