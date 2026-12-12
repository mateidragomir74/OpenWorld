"""Simulated fans reacting to offers, and the scenario driver that moves the background crowd.

Everything here is simulated. Fans are fictitious; a quest's `accept` / `complete` go through the engine
so every guardrail applies to them exactly as to a phone fan.
"""
from __future__ import annotations

import random

NO_SHOW_SHARE = 0.10          # share of accepting sim fans who never arrive (slot release is exercised)
DECIDE_MEAN_S = 90.0          # mean delay between seeing an offer and deciding
MAX_ACCEPT_P = 0.95
FULL_COST = 18.0              # reward cost that counts as "fully attractive"

SCENARIO_EVENTS = ("reset", "surge_main", "bar_nord_idle", "set_ends", "small_set_soon")


class CrowdSim:
    def __init__(self, world, engine, clock, rng: random.Random, no_show: float = NO_SHOW_SHARE,
                 decide_mean_s: float = DECIDE_MEAN_S):
        self.world, self.engine, self.clock, self.rng = world, engine, clock, rng
        self.no_show, self.decide_mean_s = no_show, decide_mean_s
        self._epoch = world.epoch
        self._plans: dict[tuple[str, str], dict] = {}
        self._seen: dict[str, int] = {}     # quest id -> how many of offer_order are already planned
        self._trait: dict[str, dict[str, float]] = {}

    # -------------------------------------------------------------- behaviour
    def _propensity(self, fan_id: str, reward_kind: str) -> float:
        """A fan's hidden taste for a reward kind, fixed per fan so learning has something to find."""
        t = self._trait.setdefault(fan_id, {})
        if reward_kind not in t:
            t[reward_kind] = self.rng.uniform(0.7, 1.3)
        return t[reward_kind]

    @staticmethod
    def attractiveness(quest) -> float:
        r = quest.reward
        if r.cost > 0:
            return 0.2 + 0.8 * min(1.0, r.cost / FULL_COST)
        return 0.55 + 0.2 * quest.tier_index  # status / access rewards cost nothing: rank by tier

    def accept_probability(self, fan, quest) -> float:
        r = quest.reward
        a, i = fan.reward_pref.get(r.kind, [1.0, 1.0])
        pref = 0.5 + a / (a + i)                           # 1.0 when the fan has no history, up to 1.5
        if quest.taste_filter:
            taste = 1.0 if set(quest.taste_filter) & set(fan.tastes) else 0.6
        else:
            taste = 1.0 if set(quest.variants) & set(fan.tastes) else 0.75
        walk = max(0.3, 1.0 - self.world.walk_minutes(fan.zone_id, quest.dest_zone) / 10.0)
        p = self.attractiveness(quest) * taste * pref * walk * self._propensity(fan.id, r.kind)
        return max(0.0, min(MAX_ACCEPT_P, p))

    # ------------------------------------------------------------------- tick
    def tick(self) -> list[dict]:
        if self._epoch != self.world.epoch:
            self._epoch = self.world.epoch
            self._plans.clear()
            self._seen.clear()
            self._trait.clear()
        now, w, rng = self.clock.now(), self.world, self.rng
        events: list[dict] = []
        quests = w.quests
        # new offers to sim fans -> schedule a decision
        for q in quests.values():
            if q.status != "active":
                continue
            done = self._seen.get(q.id, 0)
            for fid in q.offer_order[done:]:
                if w.fans[fid].kind == "sim" and not w.feed_live:    # while the festival feed is live its people answer
                    self._plans[(fid, q.id)] = {"state": "pending", "at": now + rng.expovariate(1.0 / self.decide_mean_s),
                                                "tier": q.tier_index}
            self._seen[q.id] = len(q.offer_order)
        for key in list(self._plans):
            fid, qid = key
            plan, q = self._plans[key], quests.get(key[1])
            if q is None or q.status == "rejected":
                del self._plans[key]
                continue
            fan = w.fans[fid]
            state = plan["state"]
            if state == "pending" and now >= plan["at"]:
                if q.status != "active" or fan.active_quest_id is not None or fid in q.accepted or w.feed_live:
                    del self._plans[key]
                    continue
                plan["tier"] = q.tier_index
                if rng.random() < self.accept_probability(fan, q):
                    res = self.engine.accept(fid, qid)
                    events.extend(res["events"])
                    if not res["ok"]:
                        del self._plans[key]
                        continue
                    walk_s = w.walk_minutes(fan.zone_id, q.dest_zone) * 60.0
                    if q.proof == "clip":
                        walk_s += rng.uniform(20.0, 90.0)  # time to film and upload
                    plan.update(state="walking", at=now + walk_s, noshow=rng.random() < self.no_show)
                else:
                    plan["state"] = "declined"
            elif state == "declined":
                if q.status != "active":
                    del self._plans[key]
                elif q.tier_index > plan["tier"]:  # reward went up: think again
                    plan.update(state="pending", at=now + rng.uniform(5.0, 90.0))
            elif state == "walking":
                if plan["noshow"]:
                    if fid not in q.accepted:
                        del self._plans[key]  # the engine released the slot on timeout
                elif now >= plan["at"]:
                    res = self.engine.complete(fid, qid, self._proof(q, now))
                    events.extend(res["events"])
                    del self._plans[key]
        return events

    def _proof(self, q, now: float) -> dict:
        if q.proof == "tap":
            return {"type": "tap", "terminal_id": self.rng.choice(self.world.zones[q.dest_zone].terminals)}
        return {"type": "clip", "zone_id": q.dest_zone, "at": now, "clip_id": f"sim_clip_{q.id}_{self.rng.randrange(10**6)}"}


class Scenario:
    """Gently varies the background headcount and applies named demo events."""

    def __init__(self, world, clock, rng: random.Random):
        self.world, self.clock, self.rng = world, clock, rng
        self.frozen = False  # tests set this to hold bases fixed
        self._epoch = world.epoch
        self._center = {zid: z.start for zid, z in world.zones.items()}
        self._offset = {zid: 0.0 for zid in world.zones}
        self._last = clock.now()

    def tick(self) -> None:
        if self._epoch != self.world.epoch:
            self._epoch = self.world.epoch
            self._center = {zid: z.start for zid, z in self.world.zones.items()}
            self._offset = {zid: 0.0 for zid in self.world.zones}
        now = self.clock.now()
        dt, self._last = max(0.0, now - self._last), now
        if self.frozen or dt <= 0:
            return
        step = (dt / 30.0) ** 0.5
        for zid, z in self.world.zones.items():
            if z.camera_key is not None or zid in self.world.camera_driven:
                continue
            amp = max(2.0, 0.06 * self._center[zid])  # bounded: within +-6% of the centre
            off = self._offset[zid]
            off += -0.08 * off + self.rng.gauss(0.0, 0.012 * self._center[zid]) * step
            off = max(-amp, min(amp, off))
            self._offset[zid] = off
            self.world.set_base(zid, self._center[zid] + off)

    def value(self, zid: str) -> float:
        """The headcount the scenario currently gives a zone (its centre plus the slow drift)."""
        return self._center[zid] + self._offset[zid]

    def apply(self, name: str) -> list[dict]:
        w, now = self.world, self.clock.now()
        ev = {"type": "scenario", "name": name, "t": now, "ok": True, "simulated": True}
        if name == "reset":
            w.reset(origin=now)
            self._center = {zid: z.start for zid, z in w.zones.items()}
            self._offset = {zid: 0.0 for zid in w.zones}
            self._epoch = w.epoch
        elif name == "surge_main":
            main = w.role("main")
            self._set_center(main, 0.97 * w.zones[main].capacity)
        elif name == "bar_nord_idle":
            bar = w.role("idle_bar")
            self._set_center(bar, max(2.0, 0.04 * w.zones[bar].capacity))
        elif name == "set_ends":
            cur = self._current_main_set()
            if cur is None:
                ev["ok"] = False
            else:
                w.end_set(cur["id"], now)
                ev["set_id"] = cur["id"]
        elif name == "small_set_soon":
            s = next((s for s in w.timetable if s.get("emerging")), None)
            if s is None:
                ev["ok"] = False
            else:
                w.set_start_override[s["id"]] = now + 600.0
                w.set_ended.pop(s["id"], None)
                ev["set_id"] = s["id"]
        else:
            raise ValueError(f"unknown scenario event {name!r}; expected one of {SCENARIO_EVENTS}")
        return [ev]

    def _set_center(self, zid: str, headcount: float) -> None:
        self._center[zid] = headcount
        self._offset[zid] = 0.0
        self.world.set_base(zid, headcount)

    def _current_main_set(self) -> dict | None:
        now = self.clock.now()
        sets = [s for s in self.world.timetable if s["zone_id"] == self.world.role("main")]
        running = [s for s in sets if self.world.set_window(s)[0] <= now < self.world.set_window(s)[1]]
        if running:
            return running[0]
        started = [s for s in sets if self.world.set_window(s)[0] <= now and s["id"] not in self.world.set_ended]
        return max(started, key=lambda s: self.world.set_window(s)[0]) if started else None
