"""Simulated wristband taps and idle-bar detection. Every number here is simulated."""
from __future__ import annotations

import math
import random

SMOOTH_TAU_S = 180.0  # time constant of the exponential smoothing of the tap rate


def poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    if lam > 40:
        return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


class TapFeed:
    def __init__(self, world, clock, rng: random.Random):
        self.world, self.clock, self.rng = world, clock, rng
        self.spend = world.config["spend"]
        self.idle_ratio = world.config["thresholds"]["idle_tap_ratio"]
        self.dest_available = world.config["thresholds"]["dest_available"]
        self.extra_revenue = 0.0  # simulated spend caused by quest completions
        self._queue: list[dict] = []  # events from record(), delivered with the next tick()
        self._epoch = world.epoch
        self._init_state()

    def _init_state(self) -> None:
        self._last_t = self.clock.now()
        self._rate = {z.id: self._expected(z.id) for z in self.world.zones.values() if z.terminals}
        self._idle = {zid: False for zid in self._rate}

    # ------------------------------------------------------------------ model
    def _expected(self, zone_id: str) -> float:
        """Taps per simulated minute the zone's current occupancy would produce."""
        return self.world.occupancy(zone_id) * self.spend["taps_per_person_minute"]

    def _idle_threshold(self, zone_id: str) -> float:
        z = self.world.zones[zone_id]
        return self.idle_ratio * z.capacity * self.dest_available * self.spend["taps_per_person_minute"]

    def _amount(self, zone) -> float:
        base = {"bar": self.spend["avg_drink"], "food": self.spend["avg_food"]}.get(zone.kind, 0.0)
        return round(base * self.rng.uniform(0.6, 1.4), 2) if base else 0.0

    # ------------------------------------------------------------------- feed
    def tick(self) -> list[dict]:
        if self._epoch != self.world.epoch:
            self._epoch = self.world.epoch
            self.extra_revenue = 0.0
            self._queue.clear()
            self._init_state()
        now = self.clock.now()
        dt = now - self._last_t
        events, self._queue = self._queue, []
        if dt <= 0:
            return events
        self._last_t = now
        alpha = 1.0 - math.exp(-dt / SMOOTH_TAU_S)
        for zid in self._rate:
            z = self.world.zones[zid]
            n = poisson(self.rng, self._expected(zid) * dt / 60.0)
            for _ in range(n):
                events.append({
                    "type": "tap", "t": now - self.rng.random() * dt, "terminal_id": self.rng.choice(z.terminals),
                    "zone_id": zid, "amount": self._amount(z), "simulated": True,
                })
            self._rate[zid] += alpha * (n / (dt / 60.0) - self._rate[zid])
            idle = self._rate[zid] < self._idle_threshold(zid)
            if idle and not self._idle[zid]:
                events.append({"type": "bar_idle", "t": now, "zone_id": zid, "rate": round(self._rate[zid], 2),
                               "simulated": True})
            self._idle[zid] = idle
        return events

    def rate(self, zone_id: str) -> float:
        """Smoothed taps per simulated minute (0 for zones without terminals)."""
        return self._rate.get(zone_id, 0.0)

    def is_idle(self, zone_id: str) -> bool:
        return zone_id in self._rate and self._rate[zone_id] < self._idle_threshold(zone_id)

    def record(self, terminal_id: str, amount: float, fan_id: str | None = None) -> dict:
        """A tap caused by a quest completion: the reward redemption, plus maybe an extra paid purchase."""
        zone = next((z for z in self.world.zones.values() if terminal_id in z.terminals), None)
        if zone is None:
            raise KeyError(terminal_id)
        now = self.clock.now()
        ev = {"type": "tap", "t": now, "terminal_id": terminal_id, "zone_id": zone.id, "amount": float(amount),
              "fan_id": fan_id, "redemption": True, "extra_amount": 0.0, "simulated": True}
        base = {"bar": self.spend["avg_drink"], "food": self.spend["avg_food"]}.get(zone.kind)
        if base and self.rng.random() < self.spend["extra_purchase_probability"]:
            extra = round(base * self.rng.uniform(0.8, 1.2), 2)
            self.extra_revenue += extra
            ev["extra_amount"] = extra
            self._queue.append({"type": "tap", "t": now, "terminal_id": terminal_id, "zone_id": zone.id,
                                "amount": extra, "fan_id": fan_id, "extra_purchase": True, "simulated": True})
        return ev
