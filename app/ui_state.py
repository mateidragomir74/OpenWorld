"""Shared helpers for building UI payloads, and the real (World + QuestEngine) backend.

Backend interface used by app/server.py (FakeBackend in fake_state.py implements the same):
    mode, config, speed
    tick() -> None                      advance one real second (server holds the lock)
    organizer_payload() -> dict         see docs/CONTRACT.md "UI payload"
    add_fan(tastes) -> fan_id
    fan_payload(fan_id) -> dict
    approve(qid) / reject(qid) / set_autopilot(on) / scenario(name)
    accept(fan_id, qid) / complete_tap(fan_id, qid) / complete_clip(fan_id, qid, clip_id)
    apply_camera(counts)                counts: {camera_key: people}
"""
from __future__ import annotations

import json
from pathlib import Path

CONFIG_PATH = Path(__file__).parent / "config" / "festival.json"
SITES = {"default": CONFIG_PATH, "beachplease": Path(__file__).parent / "config" / "festival.beachplease.json"}
NIGHT_START_S = 21 * 3600 + 30 * 60  # the simulated night starts at 21:30


def load_config(path: Path = CONFIG_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def resolve_site(name: str | None) -> tuple[str, Path]:
    """Site name (flag --site or env SITE; empty means "default") -> (canonical name, config path). ValueError if unknown."""
    key = (name or "").strip().lower() or "default"
    if key not in SITES:
        raise ValueError(f"unknown site {name!r}; expected one of: {', '.join(SITES)}")
    return key, SITES[key]


def clock_label(t: float) -> str:
    s = int(NIGHT_START_S + t) % 86400
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}"


def reward_dict(tiers: list[dict], idx: int) -> dict:
    idx = max(0, min(idx, len(tiers) - 1))
    r = tiers[idx]
    return {"label": r["label"], "kind": r["kind"], "tier": idx, "tiers": len(tiers)}


def parse_edits(body) -> dict | None:
    """Organizer edit body -> clean edits dict, or None if any known key has the wrong type. Unknown keys are dropped."""
    if not isinstance(body, dict):
        return None
    out = {}
    for key in ("slots", "tier_index"):
        if key in body:
            v = body[key]
            if isinstance(v, bool) or not isinstance(v, int):
                return None
            out[key] = v
    for key in ("title", "body"):
        if key in body:
            if not isinstance(body[key], str):
                return None
            out[key] = body[key]
    return out


class RealBackend:
    """Maps World / QuestEngine / TapFeed / CrowdSim / Scenario onto the UI payload."""

    mode = "real"

    def __init__(self, world, clock, engine, taps, crowd, scenario, speed: float, replay=None, feed=None):
        self.feed = feed                              # FestivalFeed (docs/FEED.md) on a feed site, else None
        self.camera_base: dict[str, float] = {}       # zone_id -> latest camera headcount, before quest moves
        if feed is not None:
            engine.sensor_hook = lambda: feed.inputs(self.camera_counts, self.world.camera_driven)
        self.replay = replay                          # SensorReplay (simulated payments + app GPS) or None
        self.world, self.clock, self.engine = world, clock, engine
        self.taps, self.crowd, self.scenario = taps, crowd, scenario
        self.config = world.config
        self.speed = speed
        self.camera_info: dict = {"available": False}
        self.camera_counts: dict[str, int] = {}       # zone_id -> latest camera headcount (after scale)
        self.tap_hist: dict[str, list[float]] = {}
        self.results: dict[str, dict] = {}            # fan_id -> last_result
        self.result_seq = 0
        self.fans_n = 0
        self._epoch = world.epoch

    # ---- ticking -------------------------------------------------------
    def tick(self) -> None:
        if self.feed is not None:
            self.feed.update()
        self.scenario.tick()
        if self.replay is not None:
            self.replay.tick()
        self.taps.tick()
        self.engine.tick()
        self.crowd.tick()
        self._offer_to_phones()
        if self._epoch != self.world.epoch:           # scenario "reset": phone fans keep their sessions
            self._epoch = self.world.epoch
            self.results.clear()
        for zid, z in self.world.zones.items():
            if z.terminals:
                h = self.tap_hist.setdefault(zid, [])
                h.append(round(float(self.taps.rate(zid)), 2))
                del h[:-40]

    def _offer_to_phones(self) -> None:
        """The engine samples offers at random from thousands of simulated fans, so a juror's phone would
        almost never be picked. Every phone fan in a quest's source zone is offered it, whatever their taste
        (they see the copy variant for their taste when one exists). Same eligibility rules otherwise."""
        now, w = self.clock.now(), self.world
        phones = [f for f in w.fans.values() if f.kind == "phone"]
        if not phones:
            return
        for q in w.quests.values():
            if q.status != "active" or len(q.accepted) >= q.slots or now >= q.approved_at + q.offer_window_s:
                continue
            for f in phones:
                if f.zone_id != q.source_zone or f.id in q.offered_to or f.active_quest_id is not None or f.cooldown_until > now:
                    continue
                q.offered_to.add(f.id)
                q.offer_order.append(f.id)

    def apply_camera(self, counts: dict, info: dict | None = None, raw: dict | None = None) -> None:
        """counts: zone headcount estimate (camera count x scale) that drives the map; raw: what the AI counted."""
        for z in self.world.zones.values():
            if z.camera_key and z.camera_key in counts:
                self.world.set_base(z.id, counts[z.camera_key])
                self.world.camera_driven.add(z.id)
                self.camera_counts[z.id] = int(round((raw or counts)[z.camera_key]))
                self.camera_base[z.id] = float(counts[z.camera_key])
        if info is not None:
            self.camera_info = info

    def camera_lost(self) -> None:
        """The camera has no fresh frames (a feed site): its zones go back to the scenario's headcounts."""
        for zid in list(self.world.camera_driven):
            self.world.camera_driven.discard(zid)
            self.world.zones[zid].base = float(self.scenario.value(zid))
        self.camera_counts.clear()
        self.camera_base.clear()
        self.camera_info = {"available": False}

    def post_tick(self) -> None:
        """After the camera was applied: the feed's measured zones read what is measured."""
        if self.feed is not None:
            self.feed.enforce(self.camera_base, self.world.camera_driven, self.scenario)

    def fills(self) -> dict:
        return {zid: round(self.world.fill(zid), 3) for zid in self.world.zones}

    # ---- helpers -------------------------------------------------------
    def _real_s(self, sim_s: float) -> float:
        return max(0.0, sim_s / self.speed)

    def _funder_name(self, f: str) -> str:
        if f.startswith("sponsor:"):
            sp = self.world.sponsors.get(f.split(":", 1)[1])
            return sp["name"] if sp else f
        if f.startswith("venue:"):
            z = self.world.zones.get(f.split(":", 1)[1])
            return z.name if z else f
        return "Organizer"

    def _quest(self, q) -> dict:
        now, w = self.clock.now(), self.world
        tiers = [{"label": r.label, "kind": r.kind, "cost": r.cost, "funded_by_name": self._funder_name(r.funded_by)}
                 for r in q.reward_tiers]
        sponsor = None
        if q.sponsor_id:
            sp = w.sponsors.get(q.sponsor_id)
            sponsor = sp["name"] if sp else q.sponsor_id
        cur = tiers[min(q.tier_index, len(tiers) - 1)]
        left = None
        if q.status == "active" and q.approved_at is not None:
            left = self._real_s(q.approved_at + q.offer_window_s - now)
        fee = q.fee_per_clip if q.proof == "clip" else q.fee_per_visitor
        return {
            "id": q.id, "status": q.status, "title": q.title, "body": q.body,
            "kind": q.kind, "film_type": q.film_type, "proof": q.proof,
            "source": {"id": q.source_zone, "name": w.zones[q.source_zone].name},
            "dest": {"id": q.dest_zone, "name": w.zones[q.dest_zone].name},
            "walk_min": w.walk_minutes(q.source_zone, q.dest_zone),
            "tiers": tiers, "tier_index": q.tier_index,
            "slots": q.slots, "accepted": len(q.accepted), "completed": len(q.completed),
            "seconds_left": left, "funded_by": sponsor or cur["funded_by_name"],
            "sponsor": sponsor, "fee_per_visitor": fee,
            "drafted_by": q.drafted_by, "reason": getattr(q, "reason", "") or "", "option_id": getattr(q, "option_id", None),
            "social_id": getattr(q, "social_id", None),
            "closed_reason": q.closed_reason,
            "source_fill_at_approval": q.source_fill_at_approval,
            "approved_ago_s": None if q.approved_at is None else self._real_s(now - q.approved_at),
            "simulated": any(w.fans[f].kind != "phone" for f in q.accepted if f in w.fans),
        }

    # ---- organizer payload ----------------------------------------------
    def organizer_payload(self) -> dict:
        w, cfg = self.world, self.config
        now = self.clock.now()
        zones = []
        beacons = self.feed.beacon_counts() if self.feed is not None else {}
        for z in w.zones.values():
            cam = z.id in w.camera_driven
            fill = w.fill(z.id)
            zones.append({
                "id": z.id, "name": z.name, "kind": z.kind, "capacity": z.capacity,
                "occupancy": w.occupancy(z.id), "fill": round(fill, 3),
                "crowded": fill >= w.crowded_at(z.id), "suggest": self.engine.suggest_mode(z.id), "shape": z.shape, "per_m2": w.per_m2(z.id),
                "source": "camera" if cam else "simulated", "simulated": not cam,
                "camera_key": z.camera_key,
                "idle": bool(z.terminals) and bool(self.taps.is_idle(z.id)),
                "tap_rate": round(float(self.taps.rate(z.id)), 2) if z.terminals else None,
                "terminals": len(z.terminals),
                "gps_estimate": self.replay.gps_people(z.id) if self.replay is not None else None,
                "beacon_estimate": beacons.get(z.id) if z.id in beacons else None,
            })
        areas = [{"key": z.camera_key, "zone_id": z.id, "name": z.name, "count": self.camera_counts[z.id]}
                 for z in w.zones.values() if z.id in w.camera_driven and z.id in self.camera_counts]
        camera = {"available": bool(self.camera_info.get("available")) and bool(areas),
                  "fps": self.camera_info.get("fps"), "total": self.camera_info.get("total"), "areas": areas}
        taps = [{"zone_id": z.id, "name": z.name, "rate": round(float(self.taps.rate(z.id)), 2),
                 "idle": bool(self.taps.is_idle(z.id)), "history": self.tap_hist.get(z.id, []), "simulated": True,
                 "source": ("replay" if self.replay is not None and z.id in self.replay.mapped_zones
                              else self.taps.source(z.id) if hasattr(self.taps, "source") else "simulated")}
                for z in w.zones.values() if z.terminals]
        qs = [self._quest(q) for q in w.quests.values()]
        closed = [q for q in qs if q["status"] in ("closed", "rejected")][::-1][:12]
        drafts = [q for q in qs if q["status"] == "draft"]
        manual = self.engine._manual   # the one the organizer just asked for goes first (newest request on top), the automatic ones after
        drafts = [q for q in drafts[::-1] if q["id"] in manual] + [q for q in drafts if q["id"] not in manual]
        quests = {"drafts": drafts,
                  "active": [q for q in qs if q["status"] == "active"], "closed": closed}
        return {
            "type": "snapshot", "mode": "real", "festival": cfg["festival"], "t": now,
            "clock": clock_label(now), "speed": self.speed, "map": cfg["map"], "roles": w.roles(),
            "zones": zones, "camera": camera, "taps": taps,
            "gps": (self.replay.gps_state() if self.replay is not None
                    else {"available": False, "simulated": True, "reason": "sensor replay not enabled (--sensors)"}),
            "quests": quests,
            "movers": self._movers(), "stats": self._stats(), "autopilot": self._autopilot(),
            "timetable": self._timetable(now),
            "feed": (self.feed.snapshot(self.camera_counts, w.camera_driven) if self.feed is not None
                     else {"available": False, "simulated": True}),
        }

    def _movers(self) -> list[dict]:
        out, now, w = [], self.clock.now(), self.world
        for q in w.quests.values():
            if q.status not in ("active", "closed") or q.source_zone == q.dest_zone:
                continue
            walk = max(30.0, w.walk_minutes(q.source_zone, q.dest_zone) * 60)
            for fid, t0 in q.accepted.items():
                if fid in q.completed:
                    continue
                p = (now - t0) / walk
                if 0 <= p < 1:
                    out.append({"quest_id": q.id, "from": q.source_zone, "to": q.dest_zone, "progress": round(p, 3)})
        if len(out) > 150:
            step = len(out) / 150
            out = [out[int(i * step)] for i in range(150)]
        return out

    def _stats(self) -> dict:
        w = self.world
        st = self.engine.stats()
        by = st.get("by_source", {})
        main = w.role("main")
        src = main if main in by else (next(iter(by)) if by else max(w.zones, key=w.fill))
        info = by.get(src)
        phone_clips = sum(1 for c in self.engine.clips if not str(c.get("clip_id", "")).startswith("sim_clip_"))
        return {
            "people_moved": {"value": st["people_moved"], "simulated": True},
            "extra_revenue": {"value": round(st["extra_revenue"]), "simulated": True},
            "reward_cost": {"value": round(st["reward_cost"]), "simulated": True},
            "sponsor_fees": {"value": round(st["sponsor_fee_total"]), "simulated": True},
            "clips_received": {"value": phone_clips, "simulated": False},
            "source": {"zone_id": src, "name": w.zones[src].name, "simulated": src not in w.camera_driven,
                       "fill_at_approval": info["before"] if info else None, "fill_now": round(w.fill(src), 3),
                       # same instant, with the quest moves taken out: what the zone would read had nobody left on a quest.
                       # The gap between this and fill_now is the simulated effect, free of the camera's own swing.
                       "fill_without_quests": round(max(0.0, w.zones[src].base) / w.zones[src].capacity, 3),
                       "moved_out": -int(w.zones[src].delta)},
        }

    def _autopilot(self) -> dict:
        st = self.engine.stats()
        return {"on": bool(self.engine.autopilot), "budget_total": float(self.engine.nightly_budget),
                "budget_left": round(st["nightly_remaining"]), "simulated": True}

    def _timetable(self, now: float) -> list[dict]:
        out = []
        for s in self.world.timetable:
            a, b = self.world.set_window(s)
            state = "live" if a <= now < b else "next" if now < a else "done"
            out.append({"artist": s["artist"], "zone_id": s["zone_id"], "zone_name": self.world.zones[s["zone_id"]].name,
                        "start": clock_label(a), "end": clock_label(b), "state": state})
        return out

    # ---- organizer actions --------------------------------------------------
    def approve(self, qid):
        r = self.engine.approve(qid)
        return {"ok": r["ok"], "reason": r.get("reason")}

    def approve_with(self, qid, body):
        edits = parse_edits(body)
        if edits is None:
            return {"ok": False, "reason": "bad_edit"}
        r = self.engine.approve(qid, edits)
        return {"ok": r["ok"], "reason": r.get("reason")}

    def reject(self, qid):
        r = self.engine.reject(qid)
        return {"ok": r["ok"], "reason": r.get("reason")}

    def draft_for(self, zone_id, mode=None):
        """The organizer clicked an area: a quest that moves people out of it or brings people to it (QuestEngine.draft_for)."""
        r = self.engine.draft_for(zone_id, mode)
        return {k: r[k] for k in ("ok", "quest_id", "mode", "reason") if k in r}

    def set_autopilot(self, on: bool):
        self.engine.autopilot = bool(on)
        return {"ok": True}

    def scenario_apply(self, name: str):
        if self.feed is not None and self.feed.live and name == "surge_main" and self.feed.command("surge"):
            return {"ok": True, "reason": None}        # the simulator is the festival: ITS crowd surges, the camera reports it
        try:
            evs = self.scenario.apply(name)
        except ValueError as e:
            return {"ok": False, "reason": str(e)}
        if self.feed is not None and self.feed.live and name == "reset":
            self.feed.command("calm")
        ok = all(e.get("ok", True) for e in evs)
        return {"ok": ok, "reason": None if ok else "nothing to do right now (is a set running?)"}

    # ---- fans ----------------------------------------------------------------
    def add_fan(self, tastes: list[str]) -> str:
        self.fans_n += 1
        fan = self.world.add_phone_fan(f"Fan {26 + self.fans_n}", tastes, self.world.role("join"))
        return fan.id

    def zone_list(self) -> list[dict]:
        return [{"id": zid, "name": z.name, "kind": z.kind} for zid, z in self.world.zones.items()]

    def place_fan(self, fan_id: str, zone_id: str) -> bool:
        """Organizer-only test phone: stand this phone fan in another area (it leaves one zone, joins the other)."""
        if zone_id not in self.world.zones or fan_id not in self.world.fans:
            return False
        self.world.move(fan_id, zone_id)
        return True

    def _reward_dict(self, q, tier_idx: int) -> dict:
        r = q.reward_tiers[min(tier_idx, len(q.reward_tiers) - 1)]
        return {"label": r.label, "kind": r.kind, "tier": tier_idx, "tiers": len(q.reward_tiers)}

    def fan_payload(self, fan_id: str) -> dict:
        w = self.world
        fan = w.fans[fan_id]
        offers, active = [], None
        for o in self.engine.offers_for(fan_id):
            q = w.quests[o["quest_id"]]
            left = self._real_s(o["seconds_left"])
            if o["state"] == "accepted":
                active = {"quest_id": q.id, "title": o["title"], "body": o["body"], "dest_id": q.dest_zone,
                          "dest_name": o["dest_name"], "walk_min": o["walk_min"], "proof": q.proof, "film_type": q.film_type,
                          "seconds_left": left, "reward": self._reward_dict(q, q.tier_at_accept.get(fan_id, q.tier_index))}
            else:
                offers.append({"id": q.id, "title": o["title"], "body": o["body"], "kind": q.kind, "proof": q.proof,
                               "film_type": q.film_type, "source_name": w.zones[q.source_zone].name, "dest_id": q.dest_zone,
                               "dest_name": o["dest_name"], "walk_min": o["walk_min"],
                               "reward": self._reward_dict(q, q.tier_index), "slots_left": o["slots_left"], "seconds_left": left})
        pref = self.engine.preferred_reward_kind(fan)
        tasty = {o["quest_id"] for o in self.engine.offers_for(fan_id) if o["state"] == "offered" and o.get("taste")}
        offers.sort(key=lambda o: (0 if o["id"] in tasty else 1, 0 if o["reward"]["kind"] == pref else 1, o["walk_min"]))
        done = sum(1 for q in w.quests.values() if fan_id in q.completed)
        return {
            "type": "fan",
            "fan": {"id": fan.id, "name": fan.name, "level": fan.level, "zone_id": fan.zone_id,
                    "zone_name": w.zones[fan.zone_id].name, "tastes": fan.tastes, "completed_count": done},
            "offers": offers, "active": active, "last_result": self.results.get(fan_id),
            "clip": None, "tastes_available": self.config["tastes"],
        }

    def accept(self, fan_id, qid):
        r = self.engine.accept(fan_id, qid)
        return {"ok": r["ok"], "reason": r.get("reason")}

    def _complete(self, fan_id, qid, proof):
        fan = self.world.fans[fan_id]
        before = fan.level
        res = self.engine.complete(fan_id, qid, proof)
        if res.get("ok"):
            self.result_seq += 1
            self.results[fan_id] = {"id": self.result_seq, "quest_title": self.world.quests[qid].title,
                                    "reward_label": res.get("reward", ""), "level": fan.level, "level_up": fan.level > before}
        return {"ok": res["ok"], "reason": res.get("reason")}

    def complete_tap(self, fan_id, qid):
        q = self.world.quests.get(qid)
        if q is None:
            return {"ok": False, "reason": "unknown_quest"}
        terms = self.world.zones[q.dest_zone].terminals
        if not terms:
            return {"ok": False, "reason": "no_terminal"}
        return self._complete(fan_id, qid, {"type": "tap", "terminal_id": terms[0]})

    def complete_clip(self, fan_id, qid, clip_id):
        q = self.world.quests.get(qid)
        if q is None:
            return {"ok": False, "reason": "unknown_quest"}
        return self._complete(fan_id, qid, {"type": "clip", "zone_id": q.dest_zone, "at": self.clock.now(), "clip_id": clip_id})

    # ---- clips and sponsors -----------------------------------------------------
    def clip_context(self, qid: str) -> dict:
        q = self.world.quests.get(qid)
        return {"set_id": q.set_id, "zone_id": q.dest_zone} if q else {}

    def sponsor_receipt(self, sid: str) -> dict | None:
        """Statement for one sponsor. Every number comes from the engine ledger and quests (all simulated)."""
        w = self.world
        sp = w.sponsors.get(sid)
        if sp is None:
            return None
        led = self.engine.stats()["sponsors"][sid]
        quests = [q for q in w.quests.values() if q.sponsor_id == sid and q.status != "rejected"]
        visit_cost = sum(q.spent + q.fee_earned for q in quests if q.proof == "tap")
        used = round(led["fee_total"] + led["reward_cost"], 2)
        rows = [{"id": q.id, "title": q.title, "destination": w.zones[q.dest_zone].name, "proof": q.proof, "slots": q.slots,
                 "accepted": len(q.accepted), "completed": len(q.completed), "status": q.status, "closed_reason": q.closed_reason,
                 "fees": round(q.fee_earned, 2), "reward_cost": round(q.spent, 2)} for q in quests]
        return {
            "sponsor": {"id": sid, "name": sp["name"]}, "festival": self.config["festival"], "day": "Day 1", "simulated": True,
            "visitors": led["visitors"], "clips": led["clips"],
            "fee_per_visitor": sp["fee_per_visitor"], "fee_per_clip": sp["fee_per_clip"],
            "fees_total": led["fee_total"], "reward_cost": led["reward_cost"],
            "budget": sp["budget"], "budget_used": used, "budget_left": round(sp["budget"] - used, 2),
            "cost_per_visit": round(visit_cost / led["visitors"], 2) if led["visitors"] else None,
            "quests": rows,
        }
