"""Bar activity from wristband payments. Source-agnostic: payments can come from a simulator run (payments.csv of
sim/tools/headless.mjs) or from a real terminal feed; each is (time, terminal id, amount).

Per bar (a bar owns a list of terminal ids):
  rate(bar, t)   payments per minute over the last window_s
  idle(bar, t)   rule "gap":  no payment for at least idle_gap_s (the default: it reacts in about idle_gap_s)
                 rule "rate": rate below idle_below_per_min (slower: the window has to empty first)
                 Before a bar has been watched for a full idle_gap_s / window_s it is never called idle (no data yet).
  revenue        sum of amounts so far
Payments measure spending, not headcount: a bar with a long queue and one slow till pays slowly. That is a known limit.
"""
from __future__ import annotations

from collections import deque


class BarActivity:
    def __init__(self, terminals: dict, *, window_s: float = 120.0, rule: str = "gap", idle_gap_s: float = 45.0,
                 idle_below_per_min: float = 1.0, start_t: float = 0.0):
        if rule not in ("gap", "rate"):
            raise ValueError(f"rule must be gap or rate, not {rule!r}")
        self.bar_of = {}
        for bar, terms in terminals.items():
            for term in (terms.get("terminals", []) if isinstance(terms, dict) else terms):
                self.bar_of[str(term)] = bar
        self.bars = list(terminals)
        self.window_s, self.rule = float(window_s), rule
        self.idle_gap_s, self.idle_below_per_min = float(idle_gap_s), float(idle_below_per_min)
        self.reset(start_t)

    def reset(self, start_t: float = 0.0) -> None:
        self.start_t = float(start_t)
        self._times: dict[str, deque] = {b: deque() for b in self.bars}
        self.last_payment = {b: None for b in self.bars}
        self.revenue = {b: 0.0 for b in self.bars}
        self.count = {b: 0 for b in self.bars}
        self.unknown_terminals = 0

    def add(self, t: float, terminal_id: str, amount: float = 0.0) -> str | None:
        bar = self.bar_of.get(str(terminal_id))
        if bar is None:
            self.unknown_terminals += 1
            return None
        self._times[bar].append(float(t))
        lp = self.last_payment[bar]
        self.last_payment[bar] = float(t) if lp is None else max(lp, float(t))
        self.revenue[bar] += float(amount)
        self.count[bar] += 1
        return bar

    def _trim(self, bar: str, t: float) -> deque:
        q = self._times[bar]
        while q and q[0] <= t - self.window_s:
            q.popleft()
        return q

    def rate(self, bar: str, t: float) -> float:
        q = self._trim(bar, t)
        span = min(self.window_s, max(1e-9, t - self.start_t))
        return 60.0 * sum(1 for x in q if x <= t) / span

    def idle(self, bar: str, t: float) -> bool:
        if self.rule == "gap":
            if t - self.start_t < self.idle_gap_s:
                return False
            lp = self.last_payment[bar]
            return (t - (lp if lp is not None else self.start_t)) >= self.idle_gap_s
        if t - self.start_t < self.window_s:
            return False
        return self.rate(bar, t) < self.idle_below_per_min

    def state(self, t: float) -> dict:
        return {b: {"rate_per_min": round(self.rate(b, t), 3), "idle": self.idle(b, t), "payments": self.count[b],
                    "revenue": round(self.revenue[b], 2),
                    "since_last_s": None if self.last_payment[b] is None else round(t - self.last_payment[b], 1)}
                for b in self.bars}
