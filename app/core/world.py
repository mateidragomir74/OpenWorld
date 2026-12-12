"""World: all mutable state, no I/O except reading the config file in from_config."""
from __future__ import annotations

import copy
import json
import math
import random
from pathlib import Path

from app.core.models import Fan, Quest, Zone, quest_public

REWARD_KINDS = ("perk", "status", "access", "merch")
# zone ids that play a part in the quest logic; a site may override them with a "roles" block in its config
DEFAULT_ROLES = {"main": "main_front", "deck": "side_deck", "idle_bar": "bar_nord", "join": "main_front"}
FIRST_NAMES = [
    "Mira", "Teo", "Ana", "Vlad", "Ilinca", "Radu", "Sorin", "Dana", "Luca", "Maia",
    "Ovi", "Nelu", "Cora", "Bruno", "Zoe", "Pavel", "Lia", "Dan", "Ema", "Toma",
    "Sara", "Iris", "Kai", "Noa", "Rares", "Alex", "Bia", "Cezar", "Dora", "Fabi",
]


class World:
    zones: dict[str, Zone]
    fans: dict[str, Fan]
    quests: dict[str, Quest]
    sponsors: dict[str, dict]
    config: dict

    def __init__(self, config: dict, rng: random.Random):
        self.config = config
        self.rng = rng
        self.zones = {}
        self.fans = {}
        self.quests = {}
        self.sponsors = {s["id"]: dict(s) for s in config.get("sponsors", [])}
        self.timetable: list[dict] = list(config.get("timetable", []))
        self.timeline_origin = 0.0  # simulation second at which timetable minute 0 falls
        self.set_start_override: dict[str, float] = {}
        self.set_ended: dict[str, float] = {}  # set id -> simulation second it ended (early or on time)
        self.camera_driven: set[str] = set()  # zone ids whose base currently comes from a real camera
        self.epoch = 0  # bumped by reset() so engine/sim know to drop their state
        self.feed_live = False  # festival feed (docs/FEED.md) is arriving: beacon fans answer, the app's own sim fans do not
        self._by_zone: dict[str, dict[str, None]] = {"": {}}  # ordered "sets" so iteration is deterministic; "" = nowhere
        self._home: dict[str, str] = {}
        self._phone_n = 0
        self._walk: dict[tuple[str, str], float] = {}
        self._zone_cfg: dict[str, dict] = {zc["id"]: zc for zc in config.get("zones", [])}
        for a, row in config.get("walk_minutes", {}).items():
            for b, m in row.items():
                self._walk[(a, b)] = float(m)
                self._walk[(b, a)] = float(m)

    # ------------------------------------------------------------------ build
    @classmethod
    def from_config(cls, path, rng: random.Random, n_sim_fans: int = 3000) -> "World":
        if isinstance(path, dict):
            cfg = copy.deepcopy(path)
        else:
            cfg = json.loads(Path(path).read_text(encoding="utf-8"))
        w = cls(cfg, rng)
        for zc in cfg["zones"]:
            w.zones[zc["id"]] = Zone(
                id=zc["id"], name=zc["name"], kind=zc["kind"], capacity=int(zc["capacity"]),
                terminals=list(zc.get("terminals", [])), camera_key=zc.get("camera_key"),
                base=float(zc["start"]), delta=0, start=float(zc["start"]), shape=zc.get("shape", []),
            )
            w._by_zone[zc["id"]] = {}
        # sim fans in proportion to each zone's start headcount (largest remainder)
        total = sum(z.start for z in w.zones.values()) or 1.0
        raw = {zid: n_sim_fans * z.start / total for zid, z in w.zones.items()}
        counts = {zid: int(math.floor(v)) for zid, v in raw.items()}
        short = n_sim_fans - sum(counts.values())
        for zid in sorted(raw, key=lambda k: (raw[k] - counts[k], k), reverse=True)[:short]:
            counts[zid] += 1
        tastes = cfg.get("tastes", ["pop"])
        n = 0
        for zid, c in counts.items():
            for _ in range(c):
                n += 1
                t = rng.sample(tastes, min(len(tastes), rng.choice([1, 2])))
                w._add_fan(Fan(
                    id=f"s{n:05d}", name=f"{rng.choice(FIRST_NAMES)} {n}", kind="sim", zone_id=zid,
                    tastes=t, reward_pref={k: [1.0, 1.0] for k in REWARD_KINDS},
                ))
        return w

    def _add_fan(self, fan: Fan) -> None:
        self.fans[fan.id] = fan
        self._by_zone[fan.zone_id][fan.id] = None
        self._home[fan.id] = fan.zone_id

    def add_phone_fan(self, name: str, tastes: list[str], zone_id: str) -> Fan:
        if zone_id not in self.zones:
            raise KeyError(zone_id)
        self._phone_n += 1
        fan = Fan(id=f"p{self._phone_n:04d}", name=name, kind="phone", zone_id=zone_id,
                  tastes=list(tastes), reward_pref={k: [1.0, 1.0] for k in REWARD_KINDS})
        self._add_fan(fan)  # a phone fan stands inside the zone's existing base headcount
        return fan

    # ------------------------------------------------------------------ roles
    def role(self, name: str) -> str:
        """Zone id playing a role ("main", "deck", "idle_bar", "join"): config "roles" over the built-in defaults."""
        return (self.config.get("roles") or {}).get(name) or DEFAULT_ROLES[name]

    def roles(self) -> dict:
        return {k: self.role(k) for k in DEFAULT_ROLES}

    # ------------------------------------------------------ per-zone thresholds
    def crowded_at(self, zone_id: str) -> float:
        """Fill at which the zone counts as crowded (as a quest source): the zone's own "crowded" or thresholds.crowded."""
        v = self._zone_cfg.get(zone_id, {}).get("crowded")
        return float(v) if v is not None else float(self.config["thresholds"]["crowded"])

    def cleared_at(self, zone_id: str) -> float:
        v = self._zone_cfg.get(zone_id, {}).get("cleared")
        return float(v) if v is not None else float(self.config["thresholds"]["cleared"])

    def per_m2(self, zone_id: str) -> float | None:
        a = self._zone_cfg.get(zone_id, {}).get("area_m2")
        return round(self.occupancy(zone_id) / float(a), 2) if a else None

    # ------------------------------------------------------------ beacon fans
    def set_feed_live(self, live: bool) -> None:
        self.feed_live = bool(live)

    def add_beacon_fan(self, fan_id: str, name: str, tastes: list[str], zone_id: str | None, party: int | None) -> Fan:
        """A person of the festival feed. Standing somewhere does not touch `delta` (the feed measures, it does not move)."""
        zone_id = zone_id or ""
        fan = Fan(id=fan_id, name=name, kind="beacon", zone_id=zone_id, tastes=list(tastes),
                  reward_pref={k: [1.0, 1.0] for k in REWARD_KINDS}, party=party)
        self.fans[fan_id] = fan
        self._by_zone[zone_id][fan_id] = None
        self._home[fan_id] = zone_id
        return fan

    def place(self, fan_id: str, zone_id: str | None) -> None:
        """Put a fan in a zone (None / "" = nowhere) WITHOUT touching `delta`: for people the feed locates, not quests."""
        fan, zone_id = self.fans[fan_id], zone_id or ""
        if fan.zone_id == zone_id:
            return
        self._by_zone[fan.zone_id].pop(fan_id, None)
        self._by_zone[zone_id][fan_id] = None
        fan.zone_id = zone_id

    def remove_fan(self, fan_id: str) -> bool:
        """Delete a beacon fan nobody holds a slot for (False if it is in a quest's accepted list or on a quest)."""
        fan = self.fans.get(fan_id)
        if fan is None or fan.active_quest_id is not None or any(fan_id in q.accepted for q in self.quests.values()):
            return False
        for q in self.quests.values():
            q.offered_to.discard(fan_id)
            q.released.discard(fan_id)
            if fan_id in q.offer_order:
                q.offer_order.remove(fan_id)
        self._by_zone[fan.zone_id].pop(fan_id, None)
        del self.fans[fan_id]
        self._home.pop(fan_id, None)
        return True

    def beacon_counts(self) -> dict[str, int]:
        return {zid: sum(1 for f in ids if self.fans[f].kind == "beacon") for zid, ids in self._by_zone.items() if zid}

    # ------------------------------------------------------------- headcounts
    def occupancy(self, zone_id: str) -> int:
        z = self.zones[zone_id]
        return max(0, int(round(z.base + z.delta)))

    def fill(self, zone_id: str) -> float:
        z = self.zones[zone_id]
        return self.occupancy(zone_id) / z.capacity

    def set_base(self, zone_id: str, headcount: float) -> None:
        self.zones[zone_id].base = max(0.0, float(headcount))

    def move(self, fan_id: str, to_zone: str) -> None:
        fan = self.fans[fan_id]
        if fan.zone_id == to_zone:
            return
        if fan.zone_id == "":                   # a beacon fan heard on the open field: it arrives, nobody leaves a zone
            self.place(fan_id, to_zone)
            return
        self.zones[fan.zone_id].delta -= 1
        self.zones[to_zone].delta += 1
        del self._by_zone[fan.zone_id][fan_id]
        self._by_zone[to_zone][fan_id] = None
        fan.zone_id = to_zone

    def fans_in(self, zone_id: str) -> list[str]:
        return list(self._by_zone[zone_id])

    def walk_minutes(self, a: str, b: str) -> float:
        if a == b:
            return 0.0
        return self._walk.get((a, b), 99.0)

    # -------------------------------------------------------------- timetable
    def set_window(self, s: dict) -> tuple[float, float]:
        """(start, end) of a timetable set in simulation seconds, honouring scenario overrides."""
        start = self.set_start_override.get(s["id"], self.timeline_origin + s["start_min"] * 60.0)
        end = self.set_ended.get(s["id"], start + (s["end_min"] - s["start_min"]) * 60.0)
        return start, end

    def end_set(self, set_id: str, t: float) -> None:
        self.set_ended[set_id] = t

    # ------------------------------------------------------------------ reset
    def reset(self, origin: float = 0.0) -> None:
        """Back to the starting scene. Quests are dropped; engine/sim notice via `epoch`."""
        for z in self.zones.values():
            z.base = z.start
            z.delta = 0
        for fid in [f for f, fan in self.fans.items() if fan.kind == "beacon"]:   # the feed re-sends who is where
            del self.fans[fid]
            self._home.pop(fid, None)
        for zid in self._by_zone:
            self._by_zone[zid] = {}
        for fid, fan in self.fans.items():
            fan.zone_id = self._home[fid]
            fan.active_quest_id = None
            fan.cooldown_until = 0.0
            fan.level = 1
            fan.reward_pref = {k: [1.0, 1.0] for k in REWARD_KINDS}
            self._by_zone[fan.zone_id][fid] = None
        self.quests.clear()
        self.set_start_override.clear()
        self.set_ended.clear()
        self.timeline_origin = float(origin)
        self.epoch += 1

    # --------------------------------------------------------------- snapshot
    def snapshot(self) -> dict:
        zones = []
        for z in self.zones.values():
            zones.append({
                "id": z.id, "name": z.name, "kind": z.kind, "capacity": z.capacity,
                "occupancy": self.occupancy(z.id), "fill": round(self.fill(z.id), 4),
                "base": round(z.base, 1), "delta": z.delta, "terminals": list(z.terminals),
                "camera_key": z.camera_key, "shape": z.shape,
                "simulated": z.id not in self.camera_driven, "per_m2": self.per_m2(z.id),
            })
        tt = []
        for s in self.timetable:
            a, b = self.set_window(s)
            tt.append({**s, "start_s": a, "end_s": b})
        return {
            "festival": self.config.get("festival", ""),
            "simulated": True,
            "zones": zones,
            "quests": [quest_public(q) for q in self.quests.values()],
            "sponsors": list(self.sponsors.values()),
            "fans": {"total": len(self.fans), "phone": sum(1 for f in self.fans.values() if f.kind == "phone")},
            "timetable": tt,
            "thresholds": self.config.get("thresholds", {}),
            "roles": self.roles(),
            "delta_sum": sum(z.delta for z in self.zones.values()),
        }
