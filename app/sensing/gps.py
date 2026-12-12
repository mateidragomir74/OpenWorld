"""Live zone headcounts from festival-app location fixes. Source-agnostic: fixes can come from a simulator run
(sim/tools/headless.mjs gps.csv) or from phones; each is (time, device, lat/lon or site x/y, reported accuracy).

How the estimate works:
  1. Each device keeps its latest usable fix (reported accuracy <= max_accuracy_m). A device whose latest fix is older
     than window_s is no longer counted (left, phone asleep, app closed).
  2. Each active device is placed in a zone: "point" uses the fix itself; "soft" spreads it over the zones by the share of
     a Gaussian of the reported accuracy that falls in each (fixed sample pattern, deterministic). A device outside every
     zone counts for `other_zone`.
  3. Phones are expanded to people. expansion "site_total": people = phones x (people on site / active phones), where
     the people on site come from the gate counters (scanned in minus scanned out), which the caller passes in.
     expansion "share": people = phones / assumed_share (a fixed guess of the share of visitors whose app reports).
The estimator never sees the simulator's true app share: that is the point of measuring it.
"""
from __future__ import annotations

import math

from app.sensing.geo import LocalFrame, point_in_poly, poly_area

# 24 fixed offsets in units of the per-axis standard deviation (two rings of a 2D standard normal, plus the centre),
# so "soft" assignment is deterministic and cheap.
_RINGS = [(0.0, 1)] + [(0.75, 8), (1.5, 15)]
_OFFSETS = [(0.0, 0.0)] + [(r * math.cos(2 * math.pi * (k + 0.5 * i) / n), r * math.sin(2 * math.pi * (k + 0.5 * i) / n))
                           for i, (r, n) in enumerate(_RINGS[1:]) for k in range(n)]
_WEIGHTS = [math.exp(-0.5 * (dx * dx + dy * dy)) for dx, dy in _OFFSETS]
_WSUM = sum(_WEIGHTS)


class GpsZoneEstimator:
    def __init__(self, zones: dict, frame: LocalFrame | dict | None = None, *, window_s: float = 60.0,
                 max_accuracy_m: float = 40.0, assign: str = "point", other_zone: str = "side",
                 expansion: str = "site_total", assumed_share: float = 0.2):
        if assign not in ("point", "soft"):
            raise ValueError(f"assign must be point or soft, not {assign!r}")
        if expansion not in ("site_total", "share"):
            raise ValueError(f"expansion must be site_total or share, not {expansion!r}")
        if expansion == "share" and not 0 < assumed_share <= 1:
            raise ValueError("assumed_share must be in (0, 1]")
        self.zones = {k: [tuple(map(float, p)) for p in (v["polygon_m"] if isinstance(v, dict) else v)] for k, v in zones.items()}
        self.area = {k: poly_area(p) for k, p in self.zones.items()}
        self.frame = LocalFrame.from_dict(frame) if isinstance(frame, dict) else frame
        self.window_s, self.max_accuracy_m = float(window_s), float(max_accuracy_m)
        self.assign, self.other_zone = assign, other_zone
        self.expansion, self.assumed_share = expansion, float(assumed_share)
        self._last: dict[str, tuple[float, float, float, float]] = {}   # device -> (t, x, y, accuracy)
        self.fixes_used = 0
        self.fixes_ignored = 0

    def reset(self) -> None:
        self._last.clear()
        self.fixes_used = self.fixes_ignored = 0

    def add(self, t: float, device_id: str, *, lat: float | None = None, lon: float | None = None,
            x: float | None = None, y: float | None = None, accuracy_m: float = 10.0) -> bool:
        """One fix. Returns False if it was ignored (too inaccurate, older than the device's latest, no position)."""
        if x is None or y is None:
            if lat is None or lon is None or self.frame is None:
                self.fixes_ignored += 1
                return False
            x, y = self.frame.to_xy(float(lat), float(lon))
        acc = float(accuracy_m)
        if not (acc <= self.max_accuracy_m) or not (math.isfinite(x) and math.isfinite(y)):
            self.fixes_ignored += 1
            return False
        prev = self._last.get(device_id)
        if prev is not None and prev[0] > t:
            self.fixes_ignored += 1
            return False
        self._last[device_id] = (float(t), float(x), float(y), acc)
        self.fixes_used += 1
        return True

    def _zone_of(self, x: float, y: float) -> str:
        for k, p in self.zones.items():
            if point_in_poly(x, y, p):
                return k
        return self.other_zone

    def _shares(self, x: float, y: float, acc: float) -> dict[str, float]:
        if self.assign == "point":
            return {self._zone_of(x, y): 1.0}
        sd = acc / 1.51           # the reported accuracy is a 68% radius; per-axis sd of a 2D Gaussian
        out: dict[str, float] = {}
        for (dx, dy), w in zip(_OFFSETS, _WEIGHTS):
            z = self._zone_of(x + dx * sd, y + dy * sd)
            out[z] = out.get(z, 0.0) + w / _WSUM
        return out

    def active(self, t: float) -> list[tuple[str, float, float, float]]:
        lo = t - self.window_s
        return [(d, x, y, a) for d, (tf, x, y, a) in self._last.items() if lo <= tf <= t + 1e-9]

    def estimate(self, t: float, site_total: float | None = None) -> dict:
        """{"people": {zone: float}, "phones": {zone: float}, "active_phones": int, "factor": people per phone}.
        Zones are every polygon plus other_zone. site_total is needed for expansion "site_total"."""
        act = self.active(t)
        phones = {k: 0.0 for k in self.zones}
        phones[self.other_zone] = 0.0
        for _d, x, y, a in act:
            for z, s in self._shares(x, y, a).items():
                phones[z] = phones.get(z, 0.0) + s
        n = len(act)
        if self.expansion == "site_total":
            if site_total is None:
                raise ValueError("expansion site_total needs site_total (people on site from the gate counters)")
            factor = float(site_total) / n if n else 0.0
        else:
            factor = 1.0 / self.assumed_share
        return {"people": {z: v * factor for z, v in phones.items()}, "phones": phones, "active_phones": n,
                "factor": factor}
