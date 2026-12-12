"""Fake backend for `--fake`: a tiny self-contained simulation that emits the same UI payloads as the
real engine, so the screens can be judged without app/core. Not used in real mode."""
from __future__ import annotations

import random
import re
import time

from app.quests.drafting import BODY_MAX, TITLE_MAX
from app.core.world import DEFAULT_ROLES
from app.ui_state import clock_label, load_config, parse_edits

CAMERA_NOTE = "fake"

# Canned sponsors for the fake screens only (same values as app/config/festival.json after the quest-choice change).
FAKE_SPONSORS = [
    {"id": "heineken", "name": "Heineken", "zone_id": None, "funds_kinds": ["bar"], "fee_per_visitor": 3.0,
     "reward": {"kind": "perk", "label": "A Heineken at the bar, ID checked", "cost": 12.0}},
    {"id": "cocacola", "name": "Coca-Cola", "zone_id": "sponsor_wall", "funds_kinds": ["food"], "fee_per_visitor": 4.0,
     "reward": {"kind": "merch", "label": "A free Coca-Cola", "cost": 2.5}},
    {"id": "lumo", "name": "Lumo Mobile", "zone_id": None, "funds_kinds": ["bar", "food"], "fee_per_visitor": 2.0,
     "reward": {"kind": "perk", "label": "A free soft drink, courtesy of Lumo", "cost": 6.0}},
]


class FakeBackend:
    mode = "fake"

    def __init__(self, speed: float | None = None, seed: int = 7):
        self.config = cfg = load_config()
        self.speed = float(speed or cfg["time_speed"])
        self.rng = random.Random(seed)
        self.th = cfg["thresholds"]
        self.t = 0.0
        self.zones = {z["id"]: dict(z, occ=float(z["start"]), target=float(z["start"]), tapf=1.0) for z in cfg["zones"]}
        self.tap_hist = {zid: [] for zid, z in self.zones.items() if z["terminals"]}
        self.tap_now = {zid: 0.0 for zid in self.tap_hist}
        self.quests: dict[str, dict] = {}
        self.qn = 0
        self.fans: dict[str, dict] = {}
        self.fans_n = 0
        self.autopilot = bool(cfg["organizer"]["autopilot"])
        self.budget = float(cfg["organizer"]["nightly_budget"])
        self.moved = 0
        self.clips = 0
        self.spent = 0.0
        self.fees = 0.0
        self.revenue = 0.0
        self.result_seq = 0
        self.watch_zone = "main_front"
        self._drafted_once: set[str] = set()
        self._set_targets()
        self.zones["bar_nord"]["tapf"] = 0.3

    # ------------------------------------------------------------------ helpers
    def _fill(self, zid): return max(0, round(self.zones[zid]["occ"])) / self.zones[zid]["capacity"]
    def _walk(self, a, b):
        wm = self.config["walk_minutes"]
        return 0 if a == b else wm.get(a, {}).get(b) or wm.get(b, {}).get(a) or 5
    def _real(self, sim): return max(0.0, sim / self.speed)

    def _set_targets(self):
        for z in self.zones.values():
            z["target"] = float(z["start"])

    def apply_camera(self, counts, info=None, raw=None):
        pass

    # ------------------------------------------------------------------ scenarios
    def scenario_apply(self, name: str):
        z = self.zones
        if name == "reset":
            fans, n = self.fans, self.fans_n
            self.__init__(self.speed)
            for f in fans.values():
                f.update(zone="main_front", level=1, active=None, result=None, done=0, seen_done=set())
            self.fans, self.fans_n = fans, n
            return {"ok": True}
        if name == "surge_main":
            z["main_front"]["target"] = z["main_front"]["capacity"] * 0.95
        elif name == "bar_nord_idle":
            z["bar_nord"]["tapf"] = 0.25
        elif name == "set_ends":
            self._draft_film("drop_your_clip", "main_front", "main_front")
        elif name == "small_set_soon":
            self._draft_film("first_set_crew", "main_back", "small_stage")
        else:
            return {"ok": False, "reason": "unknown_scenario"}
        return {"ok": True}

    # ------------------------------------------------------------------ drafting
    def _sponsor_for(self, dest: str) -> dict | None:
        z = self.zones[dest]
        return next((sp for sp in FAKE_SPONSORS if sp["zone_id"] == dest or z["kind"] in sp["funds_kinds"]), None)

    def _tiers_for(self, dest: str) -> list[dict]:
        z = self.zones[dest]
        sp = self._sponsor_for(dest)
        if sp:
            r = sp["reward"]
            tiers = [{"label": r["label"], "kind": r["kind"], "cost": r["cost"], "funded_by": f"sponsor:{sp['id']}",
                      "funded_by_name": sp["name"]}]
            if sp["id"] == "cocacola":
                tiers.append({"label": "Two cans of Coca-Cola", "kind": "merch", "cost": 5.0, "funded_by": "sponsor:cocacola",
                              "funded_by_name": sp["name"]})
            return tiers
        rs = self.config["venue_rewards"].get(z["kind"], self.config["venue_rewards"]["bar"])
        return [dict(r, funded_by=f"venue:{dest}", funded_by_name=z["name"]) for r in rs]

    def _new_quest(self, **kw) -> dict:
        self.qn += 1
        q = {"id": f"q{self.qn}", "status": "draft", "tier_index": 0, "accepted": {}, "completed": {},
             "approved_at": None, "closed_reason": None, "src_fill": None, "last_escalate": None, "spent": 0.0,
             "drafted_by": "llm" if self.qn % 2 == 0 else "template", "kind": "go", "film_type": None, "proof": "tap",
             "sponsor": None, "fee": 0.0, "variants": {}}
        q.update(kw)
        self.quests[q["id"]] = q
        return q

    def _draft_go(self, src: str, dest: str, why: str, reason_text: str | None = None, slots: int | None = None, manual: bool = False):
        d = self.zones[dest]
        free = d["capacity"] * self.th["dest_available"] - d["occ"]
        slots = slots or int(max(10, min(self.th["max_slots"], free * self.th["slot_share_of_free_capacity"])))
        tiers = self._tiers_for(dest)
        sp = self._sponsor_for(dest)
        walk = self._walk(src, dest)
        pct = round(self._fill(dest) * 100)
        funder = sp["name"] if sp else "The festival"
        reason = reason_text or (f"Closest place with room: {walk} min, {pct}% full. {funder} pays." if (self.qn + 1) % 2 else
                                 f"{d['name']} has room ({pct}% full, {walk} min) and {funder} covers the reward.")
        reason = reason[:120]
        base = f"{d['name']} is {walk} min away and nearly empty."
        title = {"bar": f"A quieter round at {d['name']}", "food": f"Skip the line, eat at {d['name']}"}.get(d["kind"], f"Try {d['name']}")
        body = f"{base} Walk over and tap your wristband to claim: {tiers[0]['label']}."
        variants = {t: {"title": title[:40], "body": f"{t.capitalize()} fan? {body}"[:140]} for t in self.config["tastes"]}
        self._new_quest(kind="go", proof="tap", source=src, dest=dest, title=title[:40], body=body[:140],
                        tiers=tiers, slots=slots, sponsor=sp["name"] if sp else None, fee=sp["fee_per_visitor"] if sp else 0.0,
                        variants=variants, why=why, window=self.th["offer_window_s"],
                        reason=reason, option_id=f"{dest}:{sp['id'] if sp else 'venue'}", manual=manual)
        self._drafted_once.add(src)

    def _draft_film(self, film_type: str, src: str, dest: str):
        d = self.zones[dest]
        copy = {
            "drop_your_clip": ("Drop your clip from the set", "Film 15 seconds of the encore. We cut it to the real sound."),
            "first_set_crew": (f"First crowd at {d['name']}", f"A new set starts soon at {d['name']}. Film the first song, get the front rail."),
        }[film_type]
        tiers = [{"label": "Your clip on the main screen", "kind": "status", "cost": 0.0, "funded_by": "organizer", "funded_by_name": "Organizer"},
                 {"label": "Front rail, and meet the artist after", "kind": "access", "cost": 0.0, "funded_by": "organizer", "funded_by_name": "Organizer"}]
        self._new_quest(kind="film", film_type=film_type, proof="clip", source=src, dest=dest, title=copy[0], body=copy[1],
                        tiers=tiers, slots=40, variants={}, why="film", reason=f"Set ending at {d['name']}: a clip now fills the screen.", option_id=None, window=self.th["offer_window_s"])

    def _auto_draft(self):
        open_src = {q["source"] for q in self.quests.values() if q["status"] in ("draft", "active") and q["kind"] == "go"}
        for zid, z in self.zones.items():
            if zid in open_src or self._fill(zid) < self.th["crowded"]:
                continue
            cands = [(self._fill(d), d) for d in self.zones if d != zid and self._walk(zid, d) <= self.th["max_walk_min"]
                     and self._fill(d) <= self.th["dest_available"] and self.zones[d]["kind"] in ("bar", "food", "viewpoint", "sponsor")]
            # prefer a bar with idle taps
            cands.sort(key=lambda c: (not self._is_idle(c[1]), self.zones[c[1]]["kind"] != "bar", c[0]))
            if cands:
                self._draft_go(zid, cands[0][1], "crowded")

    def suggest_mode(self, zid: str) -> str:
        """"disperse" at or above half of the crowded line, else "attract" (same rule as QuestEngine.suggest_mode)."""
        return "disperse" if self._fill(zid) >= 0.5 * self.th["crowded"] else "attract"

    def draft_for(self, zone_id, mode=None):
        """Organizer asked for a quest at an area (same replies as RealBackend.draft_for), with this demo's canned data."""
        no = lambda text: {"ok": False, "reason": text}
        if zone_id not in self.zones:
            return no("That area is not on the map.")
        mode = mode or self.suggest_mode(zone_id)
        if mode not in ("disperse", "attract"):
            return no("Ask either to disperse the crowd or to bring a crowd.")
        z = self.zones[zone_id]
        open_ = [q for q in self.quests.values() if q["status"] in ("draft", "active")]
        if any((q["source"] if mode == "disperse" else q["dest"]) == zone_id and q["source"] != q["dest"] for q in open_):
            return no("A quest for this area is already waiting or running.")
        fill = f"{self._fill(zone_id):.2f}"
        before = set(self.quests)
        if mode == "disperse":
            cands = sorted((self._fill(d), d) for d in self.zones if d != zone_id and self._walk(zone_id, d) <= self.th["max_walk_min"]
                           and self._fill(d) < self.th["dest_limit"] and self.zones[d]["kind"] in ("bar", "food", "sponsor"))
            if not cands or z["occ"] < 1:
                return no(f"No quiet place near {z['name']} has room for these people right now.")
            dest = cands[0][1]
            occ = max(0, round(z["occ"]))
            self._draft_go(zone_id, dest, "organizer", f"You asked to thin out {z['name']} ({fill} full): {self.zones[dest]['name']} is {self._walk(zone_id, dest)} min away.",
                           slots=min(occ, max(10, round(0.10 * occ))), manual=True)
        else:
            if self._fill(zone_id) >= self.th["dest_limit"]:
                return no(f"{z['name']} is already too full to bring more people in.")
            srcs = sorted(((-self._fill(s), s) for s, sz in self.zones.items() if s != zone_id and sz["kind"] != "gate"
                           and sz["occ"] >= 5 and self._walk(s, zone_id) <= self.th["max_walk_min"]))
            if not srcs:
                return no(f"Nobody is within a {int(self.th['max_walk_min'])} minute walk of {z['name']} to invite.")
            src = srcs[0][1]
            slots = max(5, round(0.10 * max(0, round(self.zones[src]["occ"]))))
            why = f"You asked for a crowd at {z['name']} ({fill} full): {self.zones[src]['name']} is {self._walk(src, zone_id)} min away."
            if z["terminals"] and z["kind"] in ("bar", "food", "sponsor"):
                self._draft_go(src, zone_id, "organizer", why, slots=slots, manual=True)
            else:
                tiers = [{"label": "Your clip on the main screen", "kind": "status", "cost": 0.0, "funded_by": "organizer", "funded_by_name": "Organizer"}]
                self._new_quest(kind="film", film_type="film_the_festival", proof="clip", source=src, dest=zone_id,
                                title="Film the festival, not the stage",
                                body=f"{z['name']} is quiet right now. Walk {self._walk(src, zone_id)} min, film the vibe there and upload your clip.",
                                tiers=tiers, slots=slots, variants={}, why="organizer", reason=why[:120], option_id=None,
                                window=self.th["offer_window_s"], manual=True)
        qid = next(i for i in self.quests if i not in before)
        return {"ok": True, "quest_id": qid, "mode": mode}

    # ------------------------------------------------------------------ taps
    def _rate(self, zid):
        z = self.zones[zid]
        return z["occ"] * 0.035 * z["tapf"] * self.rng.uniform(0.9, 1.1)

    def _is_idle(self, zid):
        z = self.zones[zid]
        if not z["terminals"]:
            return False
        expected = z["capacity"] * 0.35 * 0.035
        return self.tap_now.get(zid, self._rate(zid)) < self.th["idle_tap_ratio"] * expected

    # ------------------------------------------------------------------ tick
    def tick(self):
        self.t += self.speed
        for zid, z in self.zones.items():
            z["occ"] += (z["target"] - z["occ"]) * 0.06 + self.rng.uniform(-1, 1) * z["capacity"] * 0.002
            z["occ"] = max(0.0, z["occ"])
        for zid in self.tap_hist:
            self.tap_now[zid] = self._rate(zid)
            h = self.tap_hist[zid]
            h.append(round(self.tap_now[zid], 2))
            del h[:-40]
        self._auto_draft()
        for q in list(self.quests.values()):
            if q["status"] == "draft" and self.autopilot and self._budget_left() > 0:
                self.approve(q["id"])
            if q["status"] == "active":
                self._tick_quest(q)

    def _budget_left(self):
        return max(0.0, self.budget - self.spent)

    def _tick_quest(self, q):
        tiers = q["tiers"]
        # sim fans accept; harder tiers get more takers
        if q["proof"] == "tap" or q["kind"] == "film":
            slots_free = q["slots"] - len(q["accepted"])
            p = [0.03, 0.08, 0.2][min(q["tier_index"], 2)]
            n = min(slots_free, int(q["slots"] * p * self.rng.uniform(0.5, 1.4)))
            for i in range(n):
                q["accepted"][f"s{len(q['accepted'])}"] = self.t
        walk = max(30.0, self._walk(q["source"], q["dest"]) * 60)
        for fid, t0 in list(q["accepted"].items()):
            if fid in q["completed"] or not fid.startswith("s"):
                continue
            if self.t - t0 >= walk:
                self._finish(q, fid)
        # escalate
        if self.t - q["last_escalate"] >= self.th["escalate_every_s"] and len(q["accepted"]) < self.th["escalate_below"] * q["slots"] \
                and q["tier_index"] < len(tiers) - 1:
            q["tier_index"] += 1
            q["last_escalate"] = self.t
        # close
        left = q["approved_at"] + q["window"] - self.t
        if len(q["completed"]) >= q["slots"]:
            self._close(q, "filled")
        elif left <= 0:
            self._close(q, "expired")
        elif q["kind"] == "go" and not q.get("manual") and self._fill(q["source"]) <= self.th["cleared"]:
            self._close(q, "source_cleared")
        elif q["kind"] == "go" and self._fill(q["dest"]) >= self.th["dest_limit"]:
            self._close(q, "dest_filling")

    def _finish(self, q, fid):
        q["completed"][fid] = self.t
        tier = q["tiers"][q["tier_index"]]
        q["spent"] += tier["cost"]
        self.spent += tier["cost"]
        self.fees += q["fee"]
        if q["source"] != q["dest"]:
            self.zones[q["source"]]["occ"] -= 1 * (1 if fid.startswith("s") else 1)
            self.zones[q["dest"]]["occ"] += 1
            self.zones[q["source"]]["target"] -= 1
            self.zones[q["dest"]]["target"] += 1
            self.moved += 1
        d = self.zones[q["dest"]]
        unit = 22.0 if d["kind"] == "bar" else 38.0 if d["kind"] == "food" else 0.0
        self.revenue += unit * 0.45

    def _close(self, q, reason):
        q["status"] = "closed"
        q["closed_reason"] = reason
        for fid in list(q["accepted"]):
            if fid not in q["completed"] and fid.startswith("s"):
                del q["accepted"][fid]

    # ------------------------------------------------------------------ organizer actions
    def approve(self, qid):
        q = self.quests.get(qid)
        if not q or q["status"] != "draft":
            return {"ok": False, "reason": "not_a_draft"}
        q["status"] = "active"
        q["approved_at"] = self.t
        q["last_escalate"] = self.t
        q["src_fill"] = self._fill(q["source"])
        if q["kind"] == "go":
            self.watch_zone = q["source"]
        return {"ok": True}

    def approve_with(self, qid, body):
        edits = parse_edits(body)
        if edits is None:
            return {"ok": False, "reason": "bad_edit"}
        q = self.quests.get(qid)
        if not q or q["status"] != "draft":
            return {"ok": False, "reason": "not_a_draft"}
        if "slots" in edits:
            q["slots"] = max(1, min(edits["slots"], q["slots"]))
        if "tier_index" in edits:
            q["tier_index"] = max(0, min(edits["tier_index"], len(q["tiers"]) - 1))
        for key in ("title", "body"):
            text = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", edits.get(key, "")).split())
            if text:
                q[key] = text[: TITLE_MAX if key == "title" else BODY_MAX]
        return self.approve(qid)

    def reject(self, qid):
        q = self.quests.get(qid)
        if not q or q["status"] != "draft":
            return {"ok": False, "reason": "not_a_draft"}
        q["status"] = "rejected"
        q["closed_reason"] = "rejected"
        return {"ok": True}

    def set_autopilot(self, on):
        self.autopilot = bool(on)
        return {"ok": True}

    # ------------------------------------------------------------------ payloads
    def _quest_out(self, q):
        s, d = self.zones[q["source"]], self.zones[q["dest"]]
        left = self._real(q["approved_at"] + q["window"] - self.t) if q["status"] == "active" else None
        return {
            "id": q["id"], "status": q["status"], "title": q["title"], "body": q["body"], "kind": q["kind"],
            "film_type": q["film_type"], "proof": q["proof"],
            "source": {"id": q["source"], "name": s["name"]}, "dest": {"id": q["dest"], "name": d["name"]},
            "walk_min": self._walk(q["source"], q["dest"]),
            "tiers": [{k: t[k] for k in ("label", "kind", "cost", "funded_by_name")} for t in q["tiers"]],
            "tier_index": q["tier_index"], "slots": q["slots"], "accepted": len(q["accepted"]), "completed": len(q["completed"]),
            "seconds_left": left, "funded_by": q["sponsor"] or q["tiers"][q["tier_index"]]["funded_by_name"],
            "sponsor": q["sponsor"], "fee_per_visitor": q["fee"], "drafted_by": q["drafted_by"],
            "reason": q.get("reason", ""), "option_id": q.get("option_id"),
            "closed_reason": q["closed_reason"], "source_fill_at_approval": q["src_fill"],
            "approved_ago_s": None if q["approved_at"] is None else self._real(self.t - q["approved_at"]),
            "simulated": any(f.startswith("s") for f in q["accepted"]),
        }

    def fills(self):
        return {zid: round(self._fill(zid), 3) for zid in self.zones}

    def organizer_payload(self):
        cfg, th = self.config, self.th
        zones = []
        for zid, z in self.zones.items():
            occ = max(0, round(z["occ"]))
            zones.append({
                "id": zid, "name": z["name"], "kind": z["kind"], "capacity": z["capacity"], "occupancy": occ,
                "fill": round(occ / z["capacity"], 3), "crowded": occ / z["capacity"] >= th["crowded"], "suggest": self.suggest_mode(zid), "shape": z["shape"],
                "source": "simulated", "simulated": True, "camera_key": z["camera_key"],
                "idle": self._is_idle(zid), "tap_rate": round(self.tap_now[zid], 2) if zid in self.tap_now else None,
                "terminals": len(z["terminals"]),
            })
        taps = [{"zone_id": zid, "name": self.zones[zid]["name"], "rate": round(self.tap_now.get(zid, 0), 2),
                 "idle": self._is_idle(zid), "history": h, "simulated": True, "source": "simulated"} for zid, h in self.tap_hist.items()]
        qs = [self._quest_out(q) for q in self.quests.values()]
        movers = []
        for q in self.quests.values():
            if q["source"] == q["dest"]:
                continue
            walk = max(30.0, self._walk(q["source"], q["dest"]) * 60)
            for fid, t0 in q["accepted"].items():
                p = (self.t - t0) / walk
                if fid not in q["completed"] and 0 <= p < 1:
                    movers.append({"quest_id": q["id"], "from": q["source"], "to": q["dest"], "progress": round(p, 3)})
        if len(movers) > 150:
            step = len(movers) / 150
            movers = [movers[int(i * step)] for i in range(150)]
        m = self.t / 60
        tt = [{"artist": s["artist"], "zone_id": s["zone_id"], "zone_name": self.zones[s["zone_id"]]["name"],
               "start": clock_label(s["start_min"] * 60), "end": clock_label(s["end_min"] * 60),
               "state": "live" if s["start_min"] <= m < s["end_min"] else "next" if m < s["start_min"] else "done"}
              for s in cfg["timetable"]]
        src = self.zones[self.watch_zone]
        started = [q for q in self.quests.values() if q["src_fill"] is not None and q["source"] == self.watch_zone]
        return {
            "type": "snapshot", "mode": "fake", "festival": cfg["festival"], "t": self.t, "clock": clock_label(self.t),
            "speed": self.speed, "map": cfg["map"], "roles": dict(DEFAULT_ROLES), "feed": {"available": False, "simulated": True}, "zones": zones,
            "camera": {"available": False, "fps": None, "total": None, "areas": []},
            "taps": taps, "gps": {"available": False},
            "quests": {"drafts": [q for q in qs if q["status"] == "draft"], "active": [q for q in qs if q["status"] == "active"],
                       "closed": [q for q in qs if q["status"] in ("closed", "rejected")][::-1][:12]},
            "movers": movers,
            "stats": {
                "people_moved": {"value": self.moved, "simulated": True},
                "extra_revenue": {"value": round(self.revenue), "simulated": True},
                "reward_cost": {"value": round(self.spent), "simulated": True},
                "sponsor_fees": {"value": round(self.fees), "simulated": True},
                "clips_received": {"value": self.clips, "simulated": False},
                "source": {"zone_id": self.watch_zone, "name": src["name"], "simulated": True,
                           "fill_at_approval": started[0]["src_fill"] if started else None,
                           "fill_now": round(self._fill(self.watch_zone), 3),
                           "fill_without_quests": started[0]["src_fill"] if started else round(self._fill(self.watch_zone), 3),
                           "moved_out": 0},
            },
            "autopilot": {"on": self.autopilot, "budget_total": self.budget, "budget_left": round(self._budget_left()), "simulated": True},
            "timetable": tt,
        }

    # ------------------------------------------------------------------ fans
    def add_fan(self, tastes):
        self.fans_n += 1
        fid = f"p{self.fans_n}"
        self.fans[fid] = {"id": fid, "name": f"Fan {26 + self.fans_n}", "tastes": tastes, "zone": "main_front",
                          "level": 1, "active": None, "result": None, "done": 0}
        return fid

    def zone_list(self):
        return [{"id": zid, "name": z["name"], "kind": z.get("kind")} for zid, z in self.zones.items()]

    def place_fan(self, fid, zone_id):
        if zone_id not in self.zones or fid not in self.fans:
            return False
        self.fans[fid]["zone"] = zone_id
        return True

    def _reward(self, q):
        t = q["tiers"][q["tier_index"]]
        return {"label": t["label"], "kind": t["kind"], "tier": q["tier_index"], "tiers": len(q["tiers"])}

    def _variant(self, q, fan):
        for t in fan["tastes"]:
            if t in q["variants"]:
                return q["variants"][t]
        return {"title": q["title"], "body": q["body"]}

    def fan_payload(self, fid):
        f = self.fans[fid]
        offers, active = [], None
        if f["active"]:
            q = self.quests[f["active"]]
            v = self._variant(q, f)
            active = {"quest_id": q["id"], "title": v["title"], "body": v["body"], "dest_id": q["dest"],
                      "dest_name": self.zones[q["dest"]]["name"], "walk_min": self._walk(q["source"], q["dest"]),
                      "proof": q["proof"], "film_type": q["film_type"],
                      "seconds_left": self._real(q["accepted"][fid] + self.th["time_limit_s"] - self.t), "reward": self._reward(q)}
        else:
            for q in self.quests.values():
                if q["status"] == "active" and q["source"] == f["zone"] and fid not in q["accepted"] \
                        and len(q["accepted"]) < q["slots"] and q["id"] not in f.get("seen_done", ()):
                    v = self._variant(q, f)
                    offers.append({"id": q["id"], "title": v["title"], "body": v["body"], "kind": q["kind"], "proof": q["proof"],
                                   "film_type": q["film_type"], "source_name": self.zones[q["source"]]["name"], "dest_id": q["dest"],
                                   "dest_name": self.zones[q["dest"]]["name"], "walk_min": self._walk(q["source"], q["dest"]),
                                   "reward": self._reward(q), "slots_left": q["slots"] - len(q["accepted"]),
                                   "seconds_left": self._real(q["approved_at"] + q["window"] - self.t)})
        return {"type": "fan",
                "fan": {"id": fid, "name": f["name"], "level": f["level"], "zone_id": f["zone"],
                        "zone_name": self.zones[f["zone"]]["name"], "tastes": f["tastes"], "completed_count": f["done"]},
                "offers": offers, "active": active, "last_result": f["result"], "clip": None,
                "tastes_available": self.config["tastes"]}

    def accept(self, fid, qid):
        f, q = self.fans[fid], self.quests.get(qid)
        if not q or q["status"] != "active":
            return {"ok": False, "reason": "not_active"}
        if f["active"]:
            return {"ok": False, "reason": "already_on_quest"}
        if len(q["accepted"]) >= q["slots"]:
            return {"ok": False, "reason": "full"}
        q["accepted"][fid] = self.t
        f["active"] = qid
        return {"ok": True, "reason": None}

    def _complete(self, fid, qid):
        f, q = self.fans[fid], self.quests.get(qid)
        if not q or f["active"] != qid:
            return {"ok": False, "reason": "not_accepted"}
        reward = self._reward(q)
        self._finish(q, fid)
        f["active"] = None
        f["zone"] = q["dest"]
        f["done"] += 1
        f["level"] += 1
        self.result_seq += 1
        f["result"] = {"id": self.result_seq, "quest_title": q["title"], "reward_label": reward["label"], "level": f["level"], "level_up": True}
        f.setdefault("seen_done", set()).add(qid)
        return {"ok": True, "reason": None}

    def complete_tap(self, fid, qid):
        return self._complete(fid, qid)

    def complete_clip(self, fid, qid, clip_id):
        self.clips += 1
        return self._complete(fid, qid)
