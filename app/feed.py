"""The festival feed (docs/FEED.md): the 3D simulator plays the festival and the app answers like it would at a real site.

Pure logic, no I/O: time comes from the injected clock (simulation seconds) and `mono` (real seconds, for "is the feed alive"),
randomness from the injected rng. server.py only wires the two routes to `FestivalFeed.handle_tick` and the camera.

Everything that arrives here is SIMULATED (the simulator says so in every payload). Nothing in this module calls the global
`random` or `time`.
"""
from __future__ import annotations

import time
from collections import deque
from typing import Any, Callable

from app.core.world import FIRST_NAMES
from app.sim.taps import TapFeed

MAX_BEACONS, MAX_PAYMENTS, MAX_QUEST_ROWS = 2000, 200, 500   # caps of one tick (docs/FEED.md)
MAX_BODY = 1_000_000                                         # bytes of one tick body
BEACON_TTL_S = 60.0                                          # real seconds a beacon fan may stay unseen
RATE_WINDOW_S = 300.0                                        # payments per minute are counted over this many simulated seconds
DEFAULT_IDLE_GAP_S = 120.0                                   # simulated seconds without a payment = idle (12 real s at speed 10)
MAX_PID = 10 ** 9


def _int(v) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < MAX_PID else None


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1e6 else None


class FeedTapFeed(TapFeed):
    """TapFeed whose feed bars take their taps from the payments the festival feed delivers while it is live.
    Other zones, and every zone while the feed is not live, behave exactly like TapFeed."""

    def __init__(self, world, clock, rng, bars: set[str], idle_gap_s: float = DEFAULT_IDLE_GAP_S):
        self.bars = set(bars)
        self.idle_gap_s = float(idle_gap_s)
        self.feed = None                       # FestivalFeed, set after construction
        self._pending: list[dict] = []         # payments received, delivered with the next tick()
        self._pays: dict[str, deque] = {z: deque() for z in self.bars}
        self._last_pay: dict[str, float] = {}
        self._live_since: float | None = None
        self._was_live = False
        super().__init__(world, clock, rng)

    @property
    def live(self) -> bool:
        return bool(self.feed is not None and self.feed.live)

    def _init_state(self) -> None:
        super()._init_state()
        for d in getattr(self, "_pays", {}).values():
            d.clear()
        self._pending = []
        self._last_pay = {}
        self._live_since = None

    def receive(self, zone_id: str, terminal_id: str, amount: float) -> None:
        if zone_id in self.bars:
            self._pending.append({"zone": zone_id, "terminal": terminal_id, "amount": amount})

    def tick(self) -> list[dict]:
        live, now = self.live, self.clock.now()
        if live and not self._was_live:
            self._live_since = now
            self._last_pay = {}
        self._was_live = live
        events = super().tick()
        if not live:
            self._pending.clear()
            return events
        # the Poisson taps of the feed bars are replaced by the received payments (redemptions and extras stay)
        events = [e for e in events if e.get("zone_id") not in self.bars or e.get("redemption") or e.get("extra_purchase")]
        pend, self._pending = self._pending, []
        for p in pend:
            z = p["zone"]
            self._pays[z].append(now)
            self._last_pay[z] = now
            events.append({"type": "tap", "t": now, "terminal_id": p["terminal"], "zone_id": z, "amount": p["amount"],
                           "simulated": True, "source": "feed"})
        for z, d in self._pays.items():
            while d and d[0] < now - RATE_WINDOW_S:
                d.popleft()
        return events

    def _feed_zone(self, zone_id: str) -> bool:
        return zone_id in self.bars and self.live

    def rate(self, zone_id: str) -> float:
        """Payments per simulated minute over the last RATE_WINDOW_S (at least 60 s of observation)."""
        if not self._feed_zone(zone_id):
            return super().rate(zone_id)
        now = self.clock.now()
        seen = max(60.0, min(RATE_WINDOW_S, now - (self._live_since if self._live_since is not None else now)))
        n = sum(1 for t in self._pays[zone_id] if t >= now - seen)
        return n / (seen / 60.0)

    def is_idle(self, zone_id: str) -> bool:
        if not self._feed_zone(zone_id):
            return super().is_idle(zone_id)
        since = self._last_pay.get(zone_id, self._live_since if self._live_since is not None else self.clock.now())
        return self.clock.now() - since > self.idle_gap_s

    def source(self, zone_id: str) -> str:
        return "feed" if self._feed_zone(zone_id) else "simulated"


class FestivalFeed:
    """State of the festival feed: session, beacon fans, queued offers, and the answers to a tick."""

    def __init__(self, world, engine, taps, clock, rng, cfg: dict, mono: Callable[[], float] = time.monotonic):
        self.world, self.engine, self.taps, self.clock, self.rng, self.mono = world, engine, taps, clock, rng, mono
        self.cfg = cfg
        self.zone_map: dict[str, str] = {k: v for k, v in (cfg.get("zone_map") or {}).items() if v in world.zones}
        self.receivers: dict[str, str | None] = {k: (v if v in world.zones else None) for k, v in (cfg.get("receivers") or {}).items()}
        self.terminal_map: dict[str, str] = dict(cfg.get("terminal_map") or {})
        self.stale_s = float(cfg.get("stale_s", 6))
        self.inverse: dict[str, str] = {app: sim for sim, app in self.zone_map.items()}
        self.zones: list[str] = list(dict.fromkeys(self.zone_map.values()))     # app zones the feed measures
        self.bars: set[str] = {z for z in self.zones if world.zones[z].kind == "bar"}
        self.session: str | None = None
        self.seq = 0
        self._commands: list[dict] = []             # crowd settings for the simulator, sent once in the next reply
        self._last_tick: float | None = None
        self._epoch = world.epoch
        self._was_live = False
        self._pid_fan: dict[int, str] = {}
        self._fan_pid: dict[str, int] = {}
        self._seen: dict[str, float] = {}           # fan id -> real time last heard
        self._told: set[tuple[str, str]] = set()    # (quest id, fan id) already reported as an offer
        self._sent: set[str] = set()                # quests the simulator was told about, not yet reported closed

    # ------------------------------------------------------------------ state
    @property
    def live(self) -> bool:
        return self._last_tick is not None and self.mono() - self._last_tick <= self.stale_s

    @property
    def age_s(self) -> float | None:
        return None if self._last_tick is None else round(self.mono() - self._last_tick, 1)

    def update(self) -> None:
        """Once per server tick: notice a scenario reset, flip the world's feed flag, forget beacon fans nobody hears."""
        w = self.world
        if w.epoch != self._epoch:
            self._epoch = w.epoch
            self._forget(drop_fans=False)           # World.reset already removed the beacon fans
        live = self.live
        if live != w.feed_live:
            w.set_feed_live(live)
        now = self.mono()
        for fid, seen in list(self._seen.items()):
            if now - seen > BEACON_TTL_S and fid not in w.fans:
                self._drop(fid)
            elif now - seen > BEACON_TTL_S and w.remove_fan(fid):
                self._drop(fid)

    def _drop(self, fid: str) -> None:
        self._seen.pop(fid, None)
        pid = self._fan_pid.pop(fid, None)
        if pid is not None and self._pid_fan.get(pid) == fid:
            del self._pid_fan[pid]

    def _forget(self, drop_fans: bool = True) -> None:
        """New session (or reset): drop what we know about the old people. Fans holding a slot stay in the world, retired
        under their old id (the engine releases the slot at the time limit); the pid is free for a new person."""
        if drop_fans:
            for fid in list(self._fan_pid):
                self.world.remove_fan(fid)
                fan = self.world.fans.get(fid)
                if fan is not None:                 # holds a slot: keep it, nowhere, never offered again
                    self.world.place(fid, None)
                    fan.kind = "retired"
        self._pid_fan.clear()
        self._fan_pid.clear()
        self._seen.clear()
        self._told.clear()
        self._sent.clear()

    # ------------------------------------------------------------------- tick
    def handle_tick(self, body: Any) -> tuple[int, dict]:
        """(http status, reply). Never raises on a bad body: unknown or malformed rows are ignored."""
        if not isinstance(body, dict):
            return 400, {"error": "bad_body", "detail": "expected a JSON object"}
        beacons, payments = body.get("beacons"), body.get("payments")
        beacons = beacons if isinstance(beacons, list) else []
        payments = payments if isinstance(payments, list) else []
        rows = {k: (body.get(k) if isinstance(body.get(k), list) else []) for k in ("accept", "arrived", "gone")}
        if len(beacons) > MAX_BEACONS or len(payments) > MAX_PAYMENTS or sum(map(len, rows.values())) > MAX_QUEST_ROWS:
            return 413, {"error": "too_large", "detail": f"at most {MAX_BEACONS} beacons, {MAX_PAYMENTS} payments, {MAX_QUEST_ROWS} quest rows"}
        session = body.get("session")
        session = session[:64] if isinstance(session, str) and session else "none"
        if session != self.session:
            if self.session is not None and self.live:      # one festival at a time: a second page waits until the first goes quiet
                return 409, {"error": "feed_busy", "detail": "another simulator page is feeding; close it or wait a few seconds"}
            self._forget()
            self.session = session
            self._commands = []
            self.command("calm")
        seq = _int(body.get("seq"))
        self.seq = seq if seq is not None else self.seq + 1
        self._last_tick = self.mono()
        self.update()
        for row in beacons:
            self._beacon(row)
        for row in payments:
            self._payment(row)
        accepted, refused = [], []
        for row in rows["accept"]:
            self._accept(row, accepted, refused)
        for row in rows["arrived"]:
            self._arrived(row)
        return 200, {"ok": True, "seq": self.seq, "offers": self._collect_offers(), "accepted": accepted,
                     "refused": refused, "closed": self._collect_closed(), "commands": self._take_commands()}

    # --------------------------------------------------------------- commands
    COMMAND_KEYS = ("front", "back", "total", "rush", "transferTime")

    def command(self, name: str) -> bool:
        """Queue one of the config's named crowd settings (`feed.calm`, `feed.surge`) for the simulator. False if unknown."""
        cfg = self.cfg.get(name)
        if not isinstance(cfg, dict):
            return False
        setv = {k: float(v) for k, v in cfg.items() if k in self.COMMAND_KEYS and isinstance(v, (int, float))}
        if setv:
            self._commands.append({"name": name, "set": setv})
        return bool(setv)

    def _take_commands(self) -> list[dict]:
        out, self._commands = self._commands, []
        return out

    # ---------------------------------------------------------------- beacons
    def _fan_for(self, pid: int, party: int | None):
        w = self.world
        fid = self._pid_fan.get(pid)
        if fid is not None and fid in w.fans:
            return w.fans[fid]
        fid, n = f"b{pid}", 1
        while fid in w.fans:
            n += 1
            fid = f"b{pid}.{n}"
        tastes = w.config.get("tastes", ["pop"])
        fan = w.add_beacon_fan(fid, f"{self.rng.choice(FIRST_NAMES)} {pid}",
                               self.rng.sample(tastes, min(len(tastes), self.rng.choice([1, 2]))), None, party)
        self._pid_fan[pid], self._fan_pid[fan.id] = fan.id, pid
        return fan

    def _beacon(self, row) -> None:
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            return
        pid, receiver = _int(row[0]), row[1]
        if pid is None or not isinstance(receiver, str) or receiver not in self.receivers:
            return
        party = _int(row[3]) if len(row) > 3 else None
        fan = self._fan_for(pid, party)
        if party is not None:
            fan.party = party
        self._seen[fan.id] = self.mono()
        self.world.place(fan.id, self.receivers[receiver])

    # --------------------------------------------------------------- payments
    def _payment(self, row) -> None:
        if not isinstance(row, dict) or not isinstance(row.get("terminal"), str):
            return
        term, amount = self.terminal_map.get(row["terminal"]), _num(row.get("amount"))
        if term is None or amount is None:
            return
        zone = next((z.id for z in self.world.zones.values() if term in z.terminals), None)
        if zone is not None and hasattr(self.taps, "receive"):
            self.taps.receive(zone, term, amount)

    # ----------------------------------------------------------------- quests
    def _fan(self, pid) -> Any:
        pid = _int(pid)
        fid = self._pid_fan.get(pid) if pid is not None else None
        return self.world.fans.get(fid) if fid else None

    def _accept(self, row, accepted: list, refused: list) -> None:
        """All or nothing per party: check every precondition first, then accept; one failure midway is reported alone."""
        if not isinstance(row, dict) or not isinstance(row.get("quest"), str) or not isinstance(row.get("pids"), list):
            return
        qid, w, eng = row["quest"], self.world, self.engine
        pids = [p for p in dict.fromkeys(row["pids"]) if _int(p) is not None][:50]
        if not pids:
            return
        q, now, why = w.quests.get(qid), self.clock.now(), None
        fans = [self._fan(p) for p in pids]
        if q is None:
            why = "unknown_quest"
        elif q.status != "active":
            why = "not_active"
        elif any(f is None for f in fans):
            why = "unknown_fan"
        else:
            reserve = min(int(eng.th.get("phone_reserve_slots", 0)), q.slots // 2)
            if q.slots - reserve - len(q.accepted) < len(pids):
                why = "full"
            else:
                for f in fans:
                    if f.id not in q.offered_to:
                        why = "not_offered"
                    elif f.id in q.accepted or f.id in q.released:
                        why = "already"
                    elif f.active_quest_id is not None:
                        why = "busy"
                    elif f.cooldown_until > now:
                        why = "cooldown"
                    if why:
                        break
        if why:
            refused.append({"quest": qid, "pids": pids, "reason": why})
            return
        ok_pids, bad = [], []
        for pid, f in zip(pids, fans):
            r = eng.accept(f.id, qid)
            if r["ok"]:
                ok_pids.append(pid)
            else:
                bad.append((pid, r.get("reason") or "refused"))
        if ok_pids:
            accepted.append({"quest": qid, "pids": ok_pids})
        for pid, reason in bad:
            refused.append({"quest": qid, "pids": [pid], "reason": reason})

    def _arrived(self, row) -> None:
        if not isinstance(row, dict) or not isinstance(row.get("quest"), str):
            return
        f, q = self._fan(row.get("pid")), self.world.quests.get(row["quest"])
        if f is None or q is None:
            return
        if q.proof == "tap":
            terms = self.world.zones[q.dest_zone].terminals
            if not terms:
                return
            proof = {"type": "tap", "terminal_id": self.rng.choice(terms)}
        else:
            proof = {"type": "clip", "zone_id": q.dest_zone, "at": self.clock.now(),
                     "clip_id": f"sim_clip_{q.id}_{self.rng.randrange(10 ** 6)}"}
        if f.zone_id == "" and q.source_zone in self.world.zones:
            self.world.place(f.id, q.source_zone)   # heard on the open field while walking: the move is still source -> destination
        self.engine.complete(f.id, q.id, proof)    # events are not broadcast (the loop drops CrowdSim's too)

    def _collect_offers(self) -> list[dict]:
        out = []
        for q in self.world.quests.values():
            if q.status != "active" or q.kind not in ("go", "film") or q.source_zone not in self.inverse:
                continue
            pids = []
            for fid in q.offer_order:
                pid = self._fan_pid.get(fid)
                if pid is not None and (q.id, fid) not in self._told:
                    self._told.add((q.id, fid))
                    pids.append(pid)
            if pids:
                self._sent.add(q.id)
                out.append({"quest": q.id, "from": self.inverse[q.source_zone], "to": self.inverse.get(q.dest_zone, "side"),
                            "title": q.title, "pids": pids})
        return out

    def _collect_closed(self) -> list[str]:
        out = [qid for qid in sorted(self._sent) if (q := self.world.quests.get(qid)) is None or q.status in ("closed", "rejected")]
        self._sent.difference_update(out)
        return out

    # ---------------------------------------------------------- measurements
    def beacon_counts(self) -> dict[str, int]:
        """Wristbands heard per measured zone (only zones in the feed's zone_map, only while live)."""
        if not self.live:
            return {}
        bc = self.world.beacon_counts()
        return {z: bc.get(z, 0) for z in self.zones}

    def enforce(self, camera_base: dict[str, float], camera_driven: set[str], scenario) -> None:
        """While the feed is live a measured zone reads exactly what is measured: `base = measured - delta`, so quest moves are
        not added on top (the camera or the wristbands already see them leave and arrive) while the delta bookkeeping, and
        its sum of zero, stays intact. Measured = the camera count where a camera drives the zone, else the wristband count.
        When the feed goes stale the bases return to the scenario's values."""
        w = self.world
        if self.live:
            self._was_live = True
            beacons = w.beacon_counts()
            for zid in self.zones:
                z = w.zones[zid]
                measured = camera_base[zid] if zid in camera_driven and zid in camera_base else beacons.get(zid, 0)
                z.base = float(measured) - z.delta
        elif self._was_live:
            self._was_live = False
            for zid in self.zones:
                if zid not in camera_driven:
                    w.zones[zid].base = float(scenario.value(zid))

    def inputs(self, camera_counts: dict[str, int], camera_driven: set[str]) -> dict[str, dict]:
        """Per-zone extras for the drafter's `inputs` block (only while live)."""
        if not self.live:
            return {}
        beacons, out = self.world.beacon_counts(), {}
        for zid in self.zones:
            d = {"beacon": beacons.get(zid, 0), "camera": camera_counts.get(zid) if zid in camera_driven else None,
                 "source": "camera" if zid in camera_driven else ("feed" if zid in self.bars else "beacon")}
            if zid in self.bars:
                d["taps_per_min"] = round(float(self.taps.rate(zid)), 2)
            out[zid] = d
        return out

    def snapshot(self, camera_counts: dict[str, int], camera_driven: set[str]) -> dict:
        w, live = self.world, self.live
        beacons = w.beacon_counts() if live else {}
        areas = [{"zone_id": zid, "name": w.zones[zid].name,
                  "camera": camera_counts.get(zid) if zid in camera_driven else None,
                  "beacon": beacons.get(zid) if live else None, "per_m2": w.per_m2(zid),
                  "crowded": w.fill(zid) >= w.crowded_at(zid)} for zid in self.zones]
        bars = [{"zone_id": zid, "name": w.zones[zid].name, "taps_per_min": round(float(self.taps.rate(zid)), 2),
                 "idle": bool(self.taps.is_idle(zid)), "source": "feed" if live else "simulated"}
                for zid in self.zones if zid in self.bars]
        return {"available": True, "live": live, "simulated": True, "session": self.session, "age_s": self.age_s,
                "people": sum(1 for f in w.fans.values() if f.kind == "beacon") if live else 0, "areas": areas, "bars": bars}
