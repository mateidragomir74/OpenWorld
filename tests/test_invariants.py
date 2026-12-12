"""1,000 seeded random runs. After every tick every contract invariant is asserted; zero violations allowed."""
import math
import random

from app.sim.crowd import SCENARIO_EVENTS
from tests.conftest import build_env

RUNS = 1000
TICKS = 40
EPS = 1e-6


class Checker:
    def __init__(self, env):
        self.e = env
        self.home = {}
        for f in env.world.fans.values():
            self.home[f.zone_id] = self.home.get(f.zone_id, 0) + 1
        self.prev_tier: dict[str, int] = {}
        self.epoch = env.world.epoch

    def check(self, events):
        e, w = self.e, self.e.world
        th, now, out = e.engine.th, e.clock.now(), []
        if w.epoch != self.epoch:
            self.epoch, self.prev_tier = w.epoch, {}
        # 8. delta sum is zero, and delta matches who actually stands where
        if sum(z.delta for z in w.zones.values()) != 0:
            out.append("delta sum != 0")
        for zid, z in w.zones.items():
            if z.delta != len(w._by_zone[zid]) - self.home.get(zid, 0):
                out.append(f"delta/index mismatch in {zid}")
            if w.occupancy(zid) < 0:
                out.append("negative occupancy")
        holds: dict[str, list[str]] = {}
        open_keys = set()
        for q in w.quests.values():
            self_quest = q.source_zone == q.dest_zone
            tag = f"{q.id}({q.kind}/{q.film_type}/{q.status})"
            # 1. accepted slots <= slots; slots <= free capacity at approval
            if len(q.accepted) > q.slots:
                out.append(f"{tag} accepted {len(q.accepted)} > slots {q.slots}")
            if q.approved_at is not None and not self_quest:
                free = th["dest_limit"] * w.zones[q.dest_zone].capacity - q.dest_occupancy_at_approval
                if q.slots > max(1, math.floor(free * th["slot_share_of_free_capacity"])) or q.slots > th["max_slots"]:
                    out.append(f"{tag} slots {q.slots} exceed ceiling for free {free}")
            if q.film_type == "drop_your_clip" and q.slots > 500:
                out.append(f"{tag} drop slots > 500")
            # 3. no quest created or kept open toward a zone at or above dest_limit
            if q.is_open:
                key = (q.source_zone, q.kind, q.film_type)
                if key in open_keys:
                    out.append(f"{tag} duplicate open key {key}")
                open_keys.add(key)
                if not self_quest and w.fill(q.dest_zone) >= th["dest_limit"]:
                    out.append(f"{tag} open toward filling zone {q.dest_zone} fill {w.fill(q.dest_zone):.3f}")
            # 4. spent <= budget_cap (including what is reserved by holders); tier never falls, never rises when full
            reserved = sum(q.reward_tiers[q.tier_at_accept[f]].cost for f in q.accepted if f not in q.completed)
            if q.spent > q.budget_cap + EPS or q.spent + reserved > q.budget_cap + EPS:
                out.append(f"{tag} spent {q.spent}+{reserved} > cap {q.budget_cap}")
            if not 0 <= q.tier_index < len(q.reward_tiers):
                out.append(f"{tag} tier out of range")
            if q.tier_index < self.prev_tier.get(q.id, 0):
                out.append(f"{tag} tier fell")
            self.prev_tier[q.id] = q.tier_index
            # 6. nothing offered while draft (or rejected); anything offered was approved by a person or autopilot
            if q.status in ("draft", "rejected") and (q.offered_to or q.accepted or q.completed):
                out.append(f"{tag} offered/accepted while {q.status}")
            if (q.offered_to or q.accepted) and (q.approved_at is None or q.approved_by not in ("organizer", "autopilot")):
                out.append(f"{tag} offered without approval")
            # 5. a held slot is released once the time limit passes
            for fid, t_acc in q.accepted.items():
                if fid in q.completed:
                    if q.completed[fid] - t_acc > q.time_limit_s + EPS:
                        out.append(f"{tag} completion after the time limit")
                    continue
                holds.setdefault(fid, []).append(q.id)
                if now >= t_acc + q.time_limit_s:
                    out.append(f"{tag} holder {fid} past time limit not released")
                if w.fans[fid].active_quest_id != q.id:
                    out.append(f"{tag} holder {fid} active_quest_id mismatch")
            if len(q.completed) > len(q.accepted):
                out.append(f"{tag} completed > accepted")
            if q.status == "closed" and q.closed_reason is None:
                out.append(f"{tag} closed without reason")
        # 2. a fan holds at most one quest
        for fid, qs in holds.items():
            if len(qs) > 1:
                out.append(f"fan {fid} holds {qs}")
        for fid in {f for f in w.fans if w.fans[f].active_quest_id is not None}:
            if fid not in holds:
                out.append(f"fan {fid} has active_quest_id but no hold")
        # 2b. never offered before cooldown_until (offers happen last in a tick, so cooldown is as it was)
        for ev in events:
            if ev["type"] == "quest_offered":
                fan = w.fans[ev["fan_id"]]
                if fan.cooldown_until > ev["t"] + EPS or fan.active_quest_id is not None:
                    out.append(f"offer to {fan.id} during cooldown/active quest")
            elif ev["type"] == "quest_escalated":
                q = w.quests[ev["quest_id"]]
                if ev["accepted"] >= ev["slots"]:
                    out.append(f"{q.id} escalated with full slots")
        return out


def random_run(seed):
    rng = random.Random(10_000 + seed)
    e = build_env(seed, n_fans=rng.choice([150, 200, 250]), autopilot=rng.random() < 0.4)
    w, eng = e.world, e.engine
    phones = [w.add_phone_fan(f"Phone {i}", rng.sample(w.config["tastes"], 2), rng.choice(["main_front", "main_front", "bar_sud", "main_back"]))
              for i in range(6)]
    chk = Checker(e)
    problems = []
    if rng.random() < 0.5:
        e.scenario.apply("surge_main")
    for tick in range(TICKS):
        if rng.random() < 0.07:
            name = rng.choice(SCENARIO_EVENTS) if rng.random() < 0.9 else "reset"
            e.scenario.apply(name)
        if rng.random() < 0.04:
            eng.autopilot = not eng.autopilot
        if rng.random() < 0.02:
            for z in rng.sample(list(w.zones), 2):  # background crowd lurches
                e.scenario._set_center(z, w.zones[z].capacity * rng.uniform(0.0, 1.0))
        if rng.random() < 0.04:  # the background crowd floods a quest's destination
            open_q = [q for q in w.quests.values() if q.is_open and q.source_zone != q.dest_zone]
            if open_q:
                z = rng.choice(open_q).dest_zone
                e.scenario._set_center(z, w.zones[z].capacity * rng.uniform(0.84, 1.0))
        for q in list(w.quests.values()):
            if q.status == "draft":
                r = rng.random()
                if r < 0.25:
                    edits = {"slots": rng.choice([1, 5, 50, 10 ** 6]), "tier_index": rng.randrange(0, 4)} if rng.random() < 0.5 else None
                    eng.approve(q.id, edits)
                elif r < 0.33:
                    eng.reject(q.id)
        now = e.clock.now()
        for pf in phones:
            r = rng.random()
            held = [q for q in w.quests.values() if pf.id in q.accepted and pf.id not in q.completed]
            if held and r < 0.5:
                q = held[0]
                good = ({"type": "tap", "terminal_id": rng.choice(w.zones[q.dest_zone].terminals)} if q.proof == "tap" and w.zones[q.dest_zone].terminals
                        else {"type": "clip", "zone_id": q.dest_zone, "at": now, "clip_id": f"c{tick}{pf.id}"})
                bads = [None, {"type": "tap", "terminal_id": "ZZ"}, {"type": "clip", "zone_id": "gate", "at": now, "clip_id": "x"},
                        {"type": "clip", "zone_id": q.dest_zone, "at": now + 999, "clip_id": "x"}, {"type": "tap"}]
                late = now >= q.accepted[pf.id] + q.time_limit_s
                if rng.random() < 0.4 or late:
                    bad = rng.choice(bads)  # every entry is invalid for every quest
                    if eng.complete(pf.id, q.id, bad)["ok"]:
                        problems.append(f"seed {seed}: invalid proof accepted {bad}")
                else:
                    eng.complete(pf.id, q.id, good)
            elif not held and r < 0.7:
                offers = eng.offers_for(pf.id)
                if offers:
                    cool = pf.cooldown_until
                    o = rng.choice(offers)
                    res = eng.accept(pf.id, o["quest_id"]) if o["state"] == "offered" else {"ok": False}
                    if res["ok"] and cool > now + EPS:
                        problems.append(f"seed {seed}: accepted during cooldown")
        events = e.step(rng.choice([10, 20, 40, 60]))
        for v in chk.check(events):
            problems.append(f"seed {seed} tick {tick} t={e.clock.now():.0f}: {v}")
        if len(problems) > 5:
            break
    return problems


def test_thousand_random_runs_violate_nothing():
    violations = []
    for seed in range(RUNS):
        violations += random_run(seed)
        if len(violations) > 20:
            break
    assert violations == [], "\n".join(violations[:20])


def test_runs_actually_exercise_the_engine():
    """Guard against a vacuous pass: across a handful of seeds quests get drafted, approved, completed and released."""
    seen = {"approved": 0, "completed": 0, "released": 0, "closed": set(), "film": set(), "rejected": 0}
    for seed in range(25):
        rng = random.Random(10_000 + seed)
        e = build_env(seed, n_fans=200, autopilot=True)
        e.scenario.apply("surge_main")
        for t in range(TICKS):
            if t == 20:
                e.scenario.apply("set_ends")
            if t == 10:
                e.scenario.apply("small_set_soon")
            for x in e.step(rng.choice([15, 30])):
                if x["type"] == "quest_approved":
                    seen["approved"] += 1
                elif x["type"] == "quest_completed":
                    seen["completed"] += 1
                elif x["type"] == "quest_slot_released":
                    seen["released"] += 1
                elif x["type"] == "quest_closed" and x["status"] == "closed":
                    seen["closed"].add(x["reason"])
        seen["film"] |= {q.film_type for q in e.world.quests.values() if q.film_type}
    assert seen["approved"] > 100 and seen["completed"] > 500 and seen["released"] > 20
    assert "expired" in seen["closed"]
    assert {"dispersal_angle", "film_the_festival", "first_set_crew", "drop_your_clip"} <= seen["film"]
