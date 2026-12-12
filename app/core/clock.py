"""Clocks. All times in core/sim/quests are simulation seconds from scenario start."""
from __future__ import annotations

import time
from typing import Protocol


class Clock(Protocol):
    def now(self) -> float: ...


class SimClock:
    """Manually advanced clock, used by tests and offline runs."""

    def __init__(self, start: float = 0.0):
        self._t = float(start)

    def now(self) -> float:
        return self._t

    def advance(self, dt: float) -> None:
        if dt < 0:
            raise ValueError("cannot move the clock backwards")
        self._t += float(dt)


class RealClock:
    """Server clock: simulation seconds run `speed` times faster than real seconds."""

    def __init__(self, speed: float = 30.0, start: float = 0.0):
        self.speed = float(speed)
        self._start = float(start)
        self._t0 = time.monotonic()

    def now(self) -> float:
        return self._start + (time.monotonic() - self._t0) * self.speed
