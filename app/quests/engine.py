"""Quest lifecycle and guardrails. See docs/CONTRACT.md.

Action methods (approve, reject, accept, complete) return a dict with `ok`, `reason` and `events`;
tick() returns its own events. Nothing is buffered, so the caller broadcasts what it is handed.
"""
from __future__ import annotations

import math
import re

from app.core.models import Quest, Reward, quest_public
from app.quests.drafting import BODY_MAX, REASON_MAX, TITLE_MAX, TemplateDrafter, fit

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f  ]")


def _clean_text(value, limit: int) -> str:
    """Organizer text: strings only, control characters and newlines become spaces, trimmed to `limit`."""
    if not isinstance(value, str):
        return ""
    return fit(_CONTROL.sub(" ", value), limit)

LOW_FILL = 0.25            # a sponsor / quiet zone at or below this fill counts as idle for "film the festival"
CREW_LOOKAHEAD_S = 900.0   # first_set_crew fires when an emerging set starts within 15 simulated minutes
CREW_SLOTS = 30
DROP_WINDOW_S = 600.0      # drop_your_clip fires for a set that ended in the last 10 simulated minutes
DROP_SLOTS = 500
OFFER_FACTOR = {"narrow": 2, "wide": 3}  # never offer to more than slots x factor fans
KEY_GAP_S = 60.0           # pause before the same trigger can draft again after a close
REJECT_BLOCK_S = 300.0     # pause before the same trigger can draft again after an organizer reject
MIN_SPONSOR_SLOTS = 5      # a sponsor funds a quest only if its budget covers at least this many visitors
GO_KINDS = ("bar", "food", "sponsor")  # destinations that have a wristband terminal
REVOKING_REASONS = ("dest_filling",)   # closes that also cancel accepted-but-not-arrived fans
SUGGEST_AT = 0.5           # organizer button: a zone at or above this share of its own crowded line is "disperse", else "attract"
MANUAL_MIN_SLOTS = 10      # a hand-asked "disperse" of a not-yet-crowded zone moves 10% of the people there, at least this many
ATTRACT_MIN_SLOTS = 5      # a hand-asked "attract" invites 10% of the source's people, at least this many
ATTRACT_MIN_PEOPLE = 5     # ... and only from a zone that has at least this many people
MANUAL_BUSY = "A quest for this area is already waiting or running."


class QuestEngine:
    def __init__(self, world, clock, rng, drafter, taps=None):
        self.world, self.clock, self.rng, self.drafter, self.taps = world, clock, rng, drafter, taps
        self.th = world.config["thresholds"]
        org = world.config.get("organizer", {})
        self.autopilot: bool = bool(org.get("autopilot", False))
        self.nightly_budget: float = float(org.get("nightly_budget", 0.0))
        self._template = TemplateDrafter()
        self.social_quests: list[dict] = []      # the social team's filming quests (app/config/social.json), set by the server
        self.sensor_hook = None   # optional callable -> {zone_id: {camera, beacon, taps_per_min, source}} (see _inputs)
        self._seq = 0
        self._reset_state()

    def _reset_state(self) -> None:
        self._epoch = self.world.epoch
        self._key_block: dict[tuple, float] = {}
        self._used_sets: set[tuple] = set()      # (film_type, set_id) already drafted; ("social", quest id) too
        self._ledger: dict[str, dict] = {}
        self._clips: list[dict] = []
        self._first_approval: dict[str, float] = {}
        self._manual: set[str] = set()           # quest ids the organizer asked for by hand (draft_for)
        self._pinned: dict[str, str] = {}        # manual "attract" quest id -> its destination (a late rewrite may not move it)
        self._moved: dict[str, int] = {}
        self._completions: dict[str, int] = {}
        self._last_occ: dict[str, int] = {}
        self.people_moved = 0

    # ------------------------------------------------------------ small helpers
    def _holders(self, q: Quest) -> list[str]:
        return [f for f in q.accepted if f not in q.completed]

    def _reserved(self, q: Quest) -> float:
        return sum(q.reward_tiers[q.tier_at_accept[f]].cost for f in self._holders(q))

    def _headroom(self, q: Quest) -> float:
        return q.budget_cap - q.spent - self._reserved(q)

    @staticmethod
    def _is_crowd_quest(q: Quest) -> bool:
        return q.film_type in (None, "dispersal_angle")

    @staticmethod
    def _is_self_quest(q: Quest) -> bool:
        return q.source_zone == q.dest_zone

    @staticmethod
    def _key(source: str, kind: str, film_type: str | None) -> tuple:
        return (source, kind, film_type)

    def _open_keys(self) -> set:
        return {self._key(q.source_zone, q.kind, q.film_type) for q in self.world.quests.values() if q.is_open}

    def _limit_cap(self, zone_id: str) -> float:
        return self.th["dest_limit"] * self.world.zones[zone_id].capacity

    def _committed_in(self, dest: str, exclude: Quest | None = None) -> int:
        """Arrivals still possible from quests already approved toward `dest`."""
        n = 0
        for q in self.world.quests.values():
            if q is exclude or q.dest_zone != dest or q.source_zone == dest:
                continue
            if q.status == "active":
                n += q.slots - len(q.completed)
            elif q.status == "closed":
                n += len(self._holders(q))
        return n

    def _ceiling(self, dest: str, film_type: str | None, exclude: Quest | None = None) -> int:
        """Slot ceiling: min(max_slots, floor(free capacity below dest_limit x share)), 0 if nothing fits."""
        if film_type == "drop_your_clip":
            return DROP_SLOTS
        free = self._limit_cap(dest) - self.world.occupancy(dest) - self._committed_in(dest, exclude)
        if free < 1:
            return 0
        return min(int(self.th["max_slots"]), max(1, int(math.floor(free * self.th["slot_share_of_free_capacity"]))))

    # ------------------------------------------------------------- budgets
    def _nightly_remaining(self, exclude: Quest | None = None) -> float:
        used = 0.0
        for q in self.world.quests.values():
            if q is exclude or q.sponsor_id or q.status in ("draft", "rejected"):
                continue
            used += q.budget_cap if q.status == "active" else q.spent + self._reserved(q)
        return max(0.0, self.nightly_budget - used)

    def _sponsor_committed(self, sid: str, exclude: Quest | None = None) -> float:
        used = 0.0
        for q in self.world.quests.values():
            if q is exclude or q.sponsor_id != sid or q.status in ("draft", "rejected"):
                continue
            fee = q.fee_per_clip if q.proof == "clip" else q.fee_per_visitor
            unit = max(t.cost for t in q.reward_tiers) + fee
            pending = (q.slots - len(q.completed)) if q.status == "active" else len(self._holders(q))
            used += q.spent + q.fee_earned + pending * unit
        return used

    def _sponsor_slots(self, s: dict, unit_fee: float, reward_cost: float, exclude: Quest | None = None) -> int:
        unit = reward_cost + unit_fee
        remaining = s["budget"] - self._sponsor_committed(s["id"], exclude)
        return 10 ** 6 if unit <= 0 else max(0, int(remaining // unit))

    # ------------------------------------------------------------- rewards
    @staticmethod
    def _reward(d: dict, funded_by: str) -> Reward:
        return Reward(kind=d["kind"], label=d["label"], cost=float(d["cost"]), funded_by=funded_by)

    def _funds(self, s: dict, dest_id: str) -> bool:
        """A sponsor funds a place when it is the sponsor's own zone or the place is a kind it funds."""
        return s.get("zone_id") == dest_id or self.world.zones[dest_id].kind in s.get("funds_kinds", [])

    def _sponsor_for(self, dest_id: str, proof: str) -> dict | None:
        for s in self.world.sponsors.values():
            if not self._funds(s, dest_id):
                continue
            fee = s["fee_per_clip"] if proof == "clip" else s["fee_per_visitor"]
            if self._sponsor_slots(s, fee, s["reward"]["cost"]) >= MIN_SPONSOR_SLOTS:
                return s
        return None

    def _tiers(self, dest_id: str, film_type: str | None, proof: str) -> tuple[list[Reward], dict | None]:
        z = self.world.zones[dest_id]
        venue = self.world.config["venue_rewards"]
        if film_type in (None, "film_the_festival"):
            s = self._sponsor_for(dest_id, proof)
            if s:
                return [self._reward(s["reward"], f"sponsor:{s['id']}")], s
            return [self._reward(d, f"venue:{dest_id}") for d in venue.get(z.kind, [])], None
        if film_type == "dispersal_angle":
            return [self._reward(d, f"venue:{dest_id}") for d in venue.get("viewpoint", [])], None
        if film_type == "first_set_crew":
            return [self._reward(d, f"venue:{dest_id}") for d in venue.get("stage", [])], None
        status = [d for d in venue.get("viewpoint", []) if d["kind"] == "status"][:1]
        return [self._reward(d, "organizer") for d in status], None

    def _dest_option(self, dest_id: str, source_id: str, film_type: str | None, proof: str,
                     funding: str = "auto", exclude: Quest | None = None) -> dict | None:
        """One way to send people to `dest_id`. `funding`: "auto" (first funding sponsor, else venue),
        "venue", or a sponsor id (None if that sponsor does not fund the place or cannot afford it)."""
        z = self.world.zones[dest_id]
        if funding == "auto":
            tiers, sponsor = self._tiers(dest_id, film_type, proof)
        elif funding == "venue":
            tiers, sponsor = [self._reward(d, f"venue:{dest_id}") for d in self.world.config["venue_rewards"].get(z.kind, [])], None
        else:
            sponsor = self.world.sponsors.get(funding)
            if sponsor is None or not self._funds(sponsor, dest_id):
                return None
            tiers = [self._reward(sponsor["reward"], f"sponsor:{sponsor['id']}")]
        if not tiers:
            return None
        ceiling = self._ceiling(dest_id, film_type, exclude)
        fee, left = 0.0, None
        if sponsor:
            fee = sponsor["fee_per_clip"] if proof == "clip" else sponsor["fee_per_visitor"]
            affordable = self._sponsor_slots(sponsor, fee, max(t.cost for t in tiers), exclude)
            if funding not in ("auto", "venue") and affordable < MIN_SPONSOR_SLOTS:
                return None
            ceiling = min(ceiling, affordable)
            left = round(sponsor["budget"] - self._sponsor_committed(sponsor["id"], exclude), 2)
        if ceiling < 1:
            return None
        return {
            "option_id": f"{dest_id}:{sponsor['id'] if sponsor else 'venue'}",
            "zone_id": dest_id, "name": z.name, "kind": z.kind, "fill": round(self.world.fill(dest_id), 4),
            "walk_min": self.world.walk_minutes(source_id, dest_id), "slot_ceiling": ceiling,
            "tiers": [{"kind": t.kind, "label": t.label, "cost": t.cost, "funded_by": t.funded_by} for t in tiers],
            "sponsor_id": sponsor["id"] if sponsor else None,
            "sponsor_name": sponsor["name"] if sponsor else None,
            "fee_per_visitor": fee, "sponsor_budget_left": left,
        }

    def _go_menu(self, source_id: str, exclude: Quest | None = None) -> list[dict]:
        """Every allowed (destination x funding) option for a go quest out of `source_id`."""
        w, th = self.world, self.th
        menu = []
        for dest, dz in w.zones.items():
            if dest == source_id or dz.kind not in GO_KINDS or not dz.terminals:
                continue
            if w.walk_minutes(source_id, dest) > th["max_walk_min"]:
                continue
            df = w.fill(dest)
            if df >= th["dest_limit"] or not (df <= th["dest_available"] or self._bar_idle(dest)):
                continue
            menu.extend(self._funding_options(dest, source_id, exclude))
        return menu

    def _funding_options(self, dest: str, source_id: str, exclude: Quest | None = None) -> list[dict]:
        """Every funding option (each funding sponsor, then the venue) for a go quest to `dest`."""
        w = self.world
        out = []
        for funding in [sid for sid, s in w.sponsors.items() if self._funds(s, dest)] + ["venue"]:
            o = self._dest_option(dest, source_id, None, "tap", funding, exclude)
            if o:
                out.append(o)
        return out

    def tick(self) -> list[dict]:
        now = self.clock.now()
        if self._epoch != self.world.epoch:
            self._reset_state()
        ev: list[dict] = []
        self._apply_revisions(ev)
        self._expire_holders(now, ev)
        self._maintain(now, ev)
        self._escalate(now, ev)
        self._triggers(now, ev)
        if self.autopilot:
            pending = getattr(self.drafter, "is_pending", lambda _qid: False)
            for q in [q for q in self.world.quests.values() if q.status == "draft"]:
                if not pending(q.id):  # give a background drafter its chance before auto-approving
                    ev.extend(self.approve(q.id, by="autopilot")["events"])
        self._offers(now, ev)
        self._zone_updates(now, ev)
        return ev

    def _zone_updates(self, now: float, ev: list[dict]) -> None:
        for zid, z in self.world.zones.items():
            occ = self.world.occupancy(zid)
            if self._last_occ.get(zid) != occ:
                self._last_occ[zid] = occ
                ev.append({"type": "zone_update", "t": now, "zone_id": zid, "occupancy": occ,
                           "fill": round(occ / z.capacity, 4), "simulated": zid not in self.world.camera_driven})

    # --------------------------------------------------------- holders / close
    def _release(self, q: Quest, fan_id: str, reason: str, ev: list[dict], cooldown: bool = True) -> None:
        now = self.clock.now()
        q.accepted.pop(fan_id, None)
        q.tier_at_accept.pop(fan_id, None)
        q.released.add(fan_id)
        fan = self.world.fans[fan_id]
        if fan.active_quest_id == q.id:
            fan.active_quest_id = None
        if cooldown:
            fan.cooldown_until = max(fan.cooldown_until, now + self.th["cooldown_s"])
        ev.append({"type": "quest_slot_released", "t": now, "quest_id": q.id, "fan_id": fan_id, "reason": reason,
                   "simulated": fan.kind != "phone"})

    def _expire_holders(self, now: float, ev: list[dict]) -> None:
        for q in self.world.quests.values():
            if q.status not in ("active", "closed") or len(q.accepted) == len(q.completed):
                continue
            for fid in self._holders(q):
                if now >= q.accepted[fid] + q.time_limit_s:
                    self._release(q, fid, "timeout", ev)

    def _close(self, q: Quest, reason: str, ev: list[dict]) -> None:
        now = self.clock.now()
        q.status, q.closed_reason = "closed", reason
        self._key_block[self._key(q.source_zone, q.kind, q.film_type)] = now + KEY_GAP_S
        kind = q.reward.kind  # fans who never took the offer count as ignoring this reward kind
        for fid in q.offered_to:
            if fid not in q.accepted and fid not in q.released:
                self.world.fans[fid].reward_pref.setdefault(kind, [1.0, 1.0])[1] += 1
        if reason in REVOKING_REASONS:
            for fid in self._holders(q):
                self._release(q, fid, reason, ev, cooldown=False)
        ev.append({"type": "quest_closed", "t": now, "quest_id": q.id, "reason": reason, "status": "closed",
                   "completed": len(q.completed), "simulated": True})

    def _reject_draft(self, q: Quest, reason: str | None, ev: list[dict], block: float = KEY_GAP_S) -> None:
        now = self.clock.now()
        q.status, q.closed_reason = "rejected", reason
        self._key_block[self._key(q.source_zone, q.kind, q.film_type)] = now + block
        ev.append({"type": "quest_closed", "t": now, "quest_id": q.id, "reason": reason, "status": "rejected",
                   "simulated": True})

    def _stale_set_draft(self, q: Quest, now: float) -> bool:
        s = next((s for s in self.world.timetable if s["id"] == q.set_id), None)
        if s is None:
            return False
        start, end = self.world.set_window(s)
        if q.social_id and q.created_at <= end:
            return now >= end          # a social quest drafted during the set and never approved gives way to the after-set quest
        if q.film_type == "drop_your_clip":
            return now > end + DROP_WINDOW_S
        return q.film_type == "first_set_crew" and now >= start

    def _cleared_source(self, q: Quest) -> bool:
        """A crowd quest whose source has calmed down is closed, except one the organizer asked for by hand: that area
        may never have been crowded (a "bring a crowd here" quest, or thinning out a busy-but-not-crowded zone)."""
        return (self._is_crowd_quest(q) and q.id not in self._manual
                and self.world.fill(q.source_zone) <= self.world.cleared_at(q.source_zone))

    def _maintain(self, now: float, ev: list[dict]) -> None:
        w, th = self.world, self.th
        for q in list(w.quests.values()):
            if q.status == "draft":
                if not self._is_self_quest(q) and w.fill(q.dest_zone) >= th["dest_limit"]:
                    self._reject_draft(q, "dest_filling", ev)
                elif self._cleared_source(q):
                    self._reject_draft(q, "source_cleared", ev)
                elif q.set_id and self._stale_set_draft(q, now):
                    self._reject_draft(q, "expired", ev, block=0.0 if q.social_id else KEY_GAP_S)
            elif q.status == "active":
                reason = None
                if not self._is_self_quest(q) and w.fill(q.dest_zone) >= th["dest_limit"]:
                    reason = "dest_filling"
                elif now >= q.approved_at + q.offer_window_s:
                    reason = "expired"
                elif self._cleared_source(q):
                    reason = "source_cleared"
                elif q.reward.cost > 0 and self._headroom(q) < q.reward.cost:
                    reason = "budget"
                if reason:
                    self._close(q, reason, ev)

    # ---------------------------------------------------------- escalation
    def _escalate(self, now: float, ev: list[dict]) -> None:
        th = self.th
        for q in self.world.quests.values():
            if q.status != "active" or q.next_escalation_at is None or now < q.next_escalation_at:
                continue
            q.next_escalation_at = now + th["escalate_every_s"]
            n = len(q.accepted)
            if n >= q.slots or not q.offered_to or n / q.slots >= th["escalate_below"]:
                continue
            nxt = q.tier_index + 1
            need = max(1, math.ceil(q.slots * th["escalate_below"]) - n)
            if nxt < len(q.reward_tiers) and self._headroom(q) >= need * q.reward_tiers[nxt].cost:
                q.tier_index = nxt
                q.escalations += 1
                ev.append({"type": "quest_escalated", "t": now, "quest_id": q.id, "action": "raise",
                           "tier_index": nxt, "reward": q.reward.label, "accepted": n, "slots": q.slots,
                           "simulated": True})
            elif q.audience == "narrow" and q.variants and not q.taste_filter:
                q.audience = "wide"
                q.escalations += 1
                ev.append({"type": "quest_escalated", "t": now, "quest_id": q.id, "action": "widen",
                           "tier_index": q.tier_index, "accepted": n, "slots": q.slots, "simulated": True})

    # ------------------------------------------------------------ triggers
    def _busiest_near(self, dest: str) -> str | None:
        best, best_occ = None, 0
        for zid, z in self.world.zones.items():
            if zid == dest or z.kind == "gate" or not self.world._by_zone[zid]:
                continue
            if self.world.walk_minutes(zid, dest) > self.th["max_walk_min"]:
                continue
            occ = self.world.occupancy(zid)
            if occ > best_occ:
                best, best_occ = zid, occ
        return best

    def _bar_idle(self, zid: str) -> bool:
        return self.taps is not None and self.world.zones[zid].kind == "bar" and self.taps.is_idle(zid)

    def _triggers(self, now: float, ev: list[dict]) -> None:
        w, th = self.world, self.th
        open_keys = self._open_keys()

        def free(key: tuple) -> bool:
            return key not in open_keys and self._key_block.get(key, 0.0) <= now

        def draft(kind, film_type, proof, source, opts, default_slots, trigger, **kw) -> None:
            if self._draft(now, ev, kind, film_type, proof, source, opts, default_slots, trigger, **kw):
                open_keys.add(self._key(source, kind, film_type))

        # go quests and the dispersal angle: a crowded source
        for src, z in w.zones.items():
            f = w.fill(src)
            if f < w.crowded_at(src):
                continue
            excess = max(1, w.occupancy(src) - int(w.cleared_at(src) * z.capacity))
            trig = {"type": "crowded", "source_fill": round(f, 3)}
            if free(self._key(src, "go", None)):
                opts = self._go_menu(src)
                if opts:
                    draft("go", None, "tap", src, opts, excess, trig)
            deck = w.role("deck")
            if src == w.role("main") and deck in w.zones and free(self._key(src, "film", "dispersal_angle")) \
                    and w.fill(deck) <= th["dest_available"] and w.walk_minutes(src, deck) <= th["max_walk_min"]:
                o = self._dest_option(deck, src, "dispersal_angle", "clip")
                if o:
                    draft("film", "dispersal_angle", "clip", src, [o], excess, trig)

        # film the festival: a sponsor or quiet viewpoint is idle / low
        cands = []
        for dest, dz in w.zones.items():
            if dz.kind not in ("sponsor", "viewpoint"):
                continue
            idle = bool(dz.terminals) and self.taps is not None and self.taps.is_idle(dest)
            if w.fill(dest) <= LOW_FILL or idle:
                cands.append((0 if dz.kind == "sponsor" else 1, w.fill(dest), dest))
        for _, _, dest in sorted(cands):
            if w.fill(dest) >= th["dest_limit"]:
                continue
            src = self._busiest_near(dest)
            if src is None or not free(self._key(src, "film", "film_the_festival")):
                continue
            o = self._dest_option(dest, src, "film_the_festival", "clip")
            if o:
                draft("film", "film_the_festival", "clip", src, [o], int(th["max_slots"]),
                      {"type": "idle_zone", "dest_fill": o["fill"]})
                break  # one new film-the-festival draft per tick

        # timetable: first-set crew and drop your clip
        for s in w.timetable:
            start, end = w.set_window(s)
            if s.get("emerging") and 0 < start - now <= CREW_LOOKAHEAD_S and ("first_set_crew", s["id"]) not in self._used_sets \
                    and w.fill(s["zone_id"]) <= th["dest_available"]:
                src = self._busiest_near(s["zone_id"])
                if src and free(self._key(src, "film", "first_set_crew")):
                    o = self._dest_option(s["zone_id"], src, "first_set_crew", "clip")
                    if o:
                        self._used_sets.add(("first_set_crew", s["id"]))
                        draft("film", "first_set_crew", "clip", src, [o], CREW_SLOTS,
                              {"type": "set_soon", "set_id": s["id"], "starts_in_s": start - now},
                              set_=s, taste_filter=list(s.get("tastes", [])))
            if end <= now <= end + DROP_WINDOW_S and ("drop_your_clip", s["id"]) not in self._used_sets:
                zid = s["zone_id"]
                if free(self._key(zid, "film", "drop_your_clip")):
                    o = self._dest_option(zid, zid, "drop_your_clip", "clip")
                    if o:
                        self._used_sets.add(("drop_your_clip", s["id"]))
                        draft("film", "drop_your_clip", "clip", zid, [o], DROP_SLOTS,
                              {"type": "set_ended", "set_id": s["id"], "ended_s_ago": now - end}, set_=s)

        # the social team's filming quests: during their set (or, zone only, from the first tick); their words, no drafter
        sets = {s["id"]: s for s in w.timetable}
        for sq in self.social_quests:
            if ("social", sq["id"]) in self._used_sets:
                continue
            s = sets.get(sq.get("set_id") or "")
            if sq.get("set_id"):
                if s is None:
                    continue
                start, end = w.set_window(s)
                if not (start <= now <= end + DROP_WINDOW_S):
                    continue
                zid = s["zone_id"]
            else:
                zid = sq.get("zone_id")
                if zid not in w.zones:
                    continue
            if free(self._key(zid, "film", "drop_your_clip")):
                o = self._dest_option(zid, zid, "drop_your_clip", "clip")
                if o:
                    self._used_sets.add(("social", sq["id"]))
                    draft("film", "drop_your_clip", "clip", zid, [o], DROP_SLOTS,
                          {"type": "social", "social_id": sq["id"], "set_id": sq.get("set_id")}, set_=s, social=sq)

    # ------------------------------------------------- organizer asks for a quest
    def suggest_mode(self, zone_id: str) -> str:
        """"disperse" when the zone is at or above half of its own crowded line, else "attract"."""
        w = self.world
        if zone_id not in w.zones:
            return "attract"
        return "disperse" if w.fill(zone_id) >= SUGGEST_AT * w.crowded_at(zone_id) else "attract"

    def draft_for(self, zone_id: str, mode: str | None = None) -> dict:
        """The organizer clicked an area: draft a quest that moves people out of it ("disperse") or brings people to it
        ("attract"). The draft is made by the same drafter as an automatic one, waits for approval like any draft, and
        its `quest_drafted` event comes back in `events`. A manual request ignores the automatic KEY_GAP_S / reject
        cool-down (the organizer asked), but never duplicates an open quest, never leaves the guardrails
        (destination room, slots, sponsor budget) and is not closed as `source_cleared` (see `_cleared_source`).
        Returns {"ok": True, "quest_id", "mode", "events"} or {"ok": False, "reason": <plain sentence>, "events": []}."""
        def no(text: str) -> dict:
            return {"ok": False, "reason": text, "events": []}

        w = self.world
        if self._epoch != w.epoch:
            self._reset_state()
        if not isinstance(zone_id, str) or zone_id not in w.zones:
            return no("That area is not on the map.")
        if mode is None:
            mode = self.suggest_mode(zone_id)
        if mode not in ("disperse", "attract"):
            return no("Ask either to disperse the crowd or to bring a crowd.")
        now, ev = self.clock.now(), []
        # a draft for this very request is already waiting (the engine drafted it on its own when the area got crowded):
        # hand that one back, so the organizer's click lands on it (it moves to the top of the list) instead of "already waiting"
        for q in w.quests.values():
            if q.status == "draft" and q.id not in self._manual and not self._is_self_quest(q) and (
                    (mode == "disperse" and q.source_zone == zone_id and self._is_crowd_quest(q))
                    or (mode == "attract" and q.dest_zone == zone_id)):
                self._manual.add(q.id)
                return {"ok": True, "quest_id": q.id, "mode": mode, "existing": True, "events": []}
        try:
            q, why = (self._draft_disperse if mode == "disperse" else self._draft_attract)(now, ev, zone_id)
        except Exception:  # noqa: BLE001  a drafter that breaks must not break the organizer's button
            q, why = None, "The drafter could not write a quest for this area. Try again in a moment."
        if q is None:
            return no(why)
        self._manual.add(q.id)
        if mode == "attract":
            self._pinned[q.id] = q.dest_zone
        return {"ok": True, "quest_id": q.id, "mode": mode, "events": ev}

    def _draft_disperse(self, now: float, ev: list[dict], src: str):
        w, th = self.world, self.th
        z, name = w.zones[src], w.zones[src].name
        occ, f = w.occupancy(src), w.fill(src)
        if any(q.is_open and q.source_zone == src and self._is_crowd_quest(q) and not self._is_self_quest(q)
               for q in w.quests.values()):
            return None, MANUAL_BUSY
        if occ < 1 or not w._by_zone[src]:     # the people offers can reach are the app's known fans
            return None, f"Nobody is in {name} right now, so there is nobody to move out."
        if f >= w.crowded_at(src):
            slots = max(1, occ - int(w.cleared_at(src) * z.capacity))      # same excess as the crowded trigger
        else:
            slots = min(occ, max(MANUAL_MIN_SLOTS, int(round(0.10 * occ))))
        trig = {"type": "organizer", "mode": "disperse", "source_fill": round(f, 3)}
        opts = self._go_menu(src)
        if opts:
            q = self._draft(now, ev, "go", None, "tap", src, opts, slots, trig)
        else:
            deck, q = w.role("deck"), None
            if src == w.role("main") and deck in w.zones and w.fill(deck) <= th["dest_available"] \
                    and w.walk_minutes(src, deck) <= th["max_walk_min"]:
                o = self._dest_option(deck, src, "dispersal_angle", "clip")
                if o:
                    q = self._draft(now, ev, "film", "dispersal_angle", "clip", src, [o], slots, trig)
        if q is None:
            return None, f"No quiet place near {name} has room for these people right now."
        return q, None

    def _draft_attract(self, now: float, ev: list[dict], dest: str):
        w, th = self.world, self.th
        dz, name = w.zones[dest], w.zones[dest].name
        if any(q.is_open and q.dest_zone == dest and not self._is_self_quest(q) for q in w.quests.values()):
            return None, MANUAL_BUSY
        if w.fill(dest) >= th["dest_limit"]:
            return None, f"{name} is already too full to bring more people in."
        go = dz.kind in GO_KINDS and bool(dz.terminals)
        open_keys = self._open_keys()
        cands = sorted(((w.fill(s), s) for s, sz in w.zones.items()
                        if s != dest and sz.kind != "gate" and w.occupancy(s) >= ATTRACT_MIN_PEOPLE
                        and len(w._by_zone[s]) >= ATTRACT_MIN_PEOPLE      # offers only reach people the app knows (as _busiest_near)
                        and w.walk_minutes(s, dest) <= th["max_walk_min"]), key=lambda c: (-c[0], c[1]))
        if not cands:
            return None, f"Nobody is within a {int(th['max_walk_min'])} minute walk of {name} to invite."
        for f, src in cands:        # the fullest first; one whose own open quest of this kind blocks the key is skipped
            kind, ft, proof = ("go", None, "tap") if go else ("film", "film_the_festival", "clip")
            if self._key(src, kind, ft) in open_keys:
                continue
            opts = self._funding_options(dest, src) if go else \
                [o for o in [self._dest_option(dest, src, ft, proof)] if o]
            if not opts:
                continue
            slots = max(ATTRACT_MIN_SLOTS, int(round(0.10 * w.occupancy(src))))   # _draft clamps to the room left
            trig = {"type": "organizer", "mode": "attract", "source_fill": round(f, 3), "dest_fill": round(w.fill(dest), 3)}
            q = self._draft(now, ev, kind, ft, proof, src, opts, slots, trig)
            if q is not None:
                return q, None
        return None, f"No busy place near {name} can send people there right now (no room, no reward to give, or a quest is already open)."

    def _inputs(self) -> list[dict]:
        """What each zone's numbers are, and where they come from, for the drafter (and its prompt). `sensor_hook` (set by the
        backend) adds the camera / beacon / feed readings it holds; without it zones read from the app's own simulation."""
        w = self.world
        extra = self.sensor_hook() if self.sensor_hook else {}
        out = []
        for zid, z in w.zones.items():
            rate = self.taps.rate(zid) if self.taps is not None and z.terminals else None
            d = {"zone_id": zid, "name": z.name, "per_m2": w.per_m2(zid), "fill": round(w.fill(zid), 3), "camera": None,
                 "beacon": None, "taps_per_min": round(float(rate), 2) if rate is not None else None,
                 "source": "camera" if zid in w.camera_driven else "simulated"}
            d.update(extra.get(zid, {}))
            out.append(d)
        return out

    def _taste_groups(self, source: str, only: list[str] | None) -> dict[str, int]:
        counts: dict[str, int] = {}
        for fid in self.world._by_zone[source]:
            for t in self.world.fans[fid].tastes:
                if only is None or t in only:
                    counts[t] = counts.get(t, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))

    def _draft(self, now, ev, kind, film_type, proof, source, dest_opts, default_slots, trigger,
               set_=None, taste_filter=None, social: dict | None = None) -> Quest | None:
        w = self.world
        taste_filter = taste_filter or []
        groups = self._taste_groups(source, taste_filter or None) if film_type != "drop_your_clip" else {}
        options = {
            "trigger": {**trigger, "kind": kind, "film_type": film_type, "source_zone": source},
            "source_zone": source, "source_name": w.zones[source].name,
            "destinations": dest_opts, "default_slots": default_slots,
            "taste_groups": groups,
            "sponsor_budgets": {s["id"]: round(s["budget"] - self._sponsor_committed(s["id"]), 2) for s in w.sponsors.values()},
            # a go quest has no set of its own: tell the model who is playing at the crowded place right now
            "artist": set_["artist"] if set_ else next((s["artist"] for s in w.timetable if s["zone_id"] == source
                                                        and w.set_window(s)[0] <= now < w.set_window(s)[1]), None),
            "thresholds": dict(self.th),
            "inputs": self._inputs(),
        }
        def pick(o: dict | None) -> dict | None:
            if not isinstance(o, dict):
                return None
            by_id = {d["option_id"]: d for d in dest_opts}
            return by_id.get(o.get("option_id")) or next((d for d in dest_opts if d["zone_id"] == o.get("dest_zone")), None)

        if social is not None:   # the social team's words, verbatim (clamped): no drafter, no taste variants
            out = {"option_id": dest_opts[0]["option_id"], "title": social["title"], "body": social["body"],
                   "reason": "Written by the social team", "slots": default_slots, "tier_index": 0}
            drafted_by, opt = "social", dest_opts[0]
        else:
            try:
                out = self.drafter.draft(options)
                drafted_by = str(out.get("drafted_by", "llm"))
                opt = pick(out)
            except Exception:
                out, opt = None, None
        if opt is None:  # drafter failed or chose something not allowed: use the template
            out = self._template.draft(options)
            drafted_by = "template"
            opt = pick(out)
        tiers = [self._reward(t, t["funded_by"]) for t in opt["tiers"]]
        slots = max(1, min(int(out.get("slots") or default_slots), opt["slot_ceiling"]))
        tier_index = max(0, min(int(out.get("tier_index") or 0), len(tiers) - 1))
        variants = {}
        for taste, v in (out.get("variants") or {}).items():
            if taste in w.config.get("tastes", []) and isinstance(v, dict):
                variants[taste] = {"title": fit(v.get("title", ""), TITLE_MAX), "body": fit(v.get("body", ""), BODY_MAX)}
        sponsor = w.sponsors.get(opt["sponsor_id"]) if opt["sponsor_id"] else None
        self._seq += 1
        q = Quest(
            id=f"q{self._seq}", kind=kind, film_type=film_type, proof=proof, source_zone=source,
            dest_zone=opt["zone_id"], title=fit(out.get("title", ""), TITLE_MAX) or "Quest",
            body=fit(out.get("body", ""), BODY_MAX), variants=variants, reward_tiers=tiers, tier_index=tier_index,
            slots=slots, time_limit_s=float(self.th["time_limit_s"]),
            offer_window_s=DROP_WINDOW_S if film_type == "drop_your_clip" else float(self.th["offer_window_s"]),
            sponsor_id=sponsor["id"] if sponsor else None,
            fee_per_visitor=sponsor["fee_per_visitor"] if sponsor and proof == "tap" else 0.0,
            fee_per_clip=sponsor["fee_per_clip"] if sponsor and proof == "clip" else 0.0,
            budget_cap=0.0, spent=0.0, status="draft", closed_reason=None, created_at=now, approved_at=None,
            offered_to=set(), accepted={}, completed={}, drafted_by=drafted_by,
            set_id=set_["id"] if set_ else None, taste_filter=taste_filter,
            reason=fit(out.get("reason", ""), REASON_MAX), option_id=opt["option_id"],
            audience="wide" if film_type == "drop_your_clip" or taste_filter else "narrow",
            social_id=social["id"] if social is not None else None,
        )
        w.quests[q.id] = q
        ev.append({"type": "quest_drafted", "t": now, "quest": quest_public(q), "simulated": True})
        hook = getattr(self.drafter, "on_drafted", None) if social is None else None
        if hook:  # a slow drafter (the language model) rewrites the draft in the background
            try:
                hook(q.id, {**options, "chosen": opt, "template": out, "slots": slots, "tier_index": tier_index})
            except Exception:
                pass
        return q

    @staticmethod
    def _rules_reason(o: dict) -> str:
        return f"{o['name']}: {int(round(o['walk_min']))} min, {int(round(o['fill'] * 100))}% full. {o.get('sponsor_name') or 'The festival'} pays."

    def revise_draft(self, quest_id: str, out: dict) -> dict:
        """Apply a late drafter result to a quest that is still a draft. Copy, slots and starting tier are
        clamped exactly as in `_draft`. A go quest may also switch to another option of a fresh menu
        (destination, sponsor, reward); a reply naming an option that is not on the menu changes nothing."""
        q = self.world.quests.get(quest_id)
        if q is None:
            return self._refuse("unknown_quest")
        if q.status != "draft":
            return self._refuse("not_draft")
        if not isinstance(out, dict):
            return self._refuse("bad_revision")
        opt = None
        if q.kind == "go" and "option_id" in out:
            oid = out["option_id"]
            pin = self._pinned.get(q.id)   # a hand-asked "attract" quest keeps its destination; only the funding may change
            menu = self._funding_options(pin, q.source_zone, exclude=q) if pin else self._go_menu(q.source_zone, exclude=q)
            opt = next((o for o in menu if isinstance(oid, str) and o["option_id"] == oid.strip()), None)
            if opt is None:
                return self._refuse("off_menu")
        title, body = fit(out.get("title", ""), TITLE_MAX), fit(out.get("body", ""), BODY_MAX)
        if not title or not body:
            return self._refuse("bad_revision")
        q.title, q.body = title, body
        variants = {}
        for taste, v in (out.get("variants") or {}).items():
            if taste in self.world.config.get("tastes", []) and isinstance(v, dict) and v.get("title") and v.get("body"):
                variants[taste] = {"title": fit(v["title"], TITLE_MAX), "body": fit(v["body"], BODY_MAX)}
        if variants:
            q.variants = variants
        if opt is not None:
            sponsor = self.world.sponsors.get(opt["sponsor_id"]) if opt["sponsor_id"] else None
            q.dest_zone, q.option_id, q.sponsor_id = opt["zone_id"], opt["option_id"], opt["sponsor_id"]
            q.fee_per_visitor = sponsor["fee_per_visitor"] if sponsor else 0.0
            q.fee_per_clip = 0.0
            q.reward_tiers = [self._reward(t, t["funded_by"]) for t in opt["tiers"]]
            q.tier_index = 0
            reason = out.get("reason")
            q.reason = fit(reason, REASON_MAX) if isinstance(reason, str) and reason.strip() else self._rules_reason(opt)
            ceiling = opt["slot_ceiling"]
            q.slots = max(1, min(q.slots, ceiling))
        else:
            ceiling = max(1, self._ceiling(q.dest_zone, q.film_type))
        try:
            if out.get("slots") is not None:
                q.slots = max(1, min(int(out["slots"]), ceiling, q.slots if self._is_self_quest(q) else ceiling))
            if out.get("tier_index") is not None:
                q.tier_index = max(0, min(int(out["tier_index"]), len(q.reward_tiers) - 1))
        except (TypeError, ValueError):
            pass
        q.drafted_by = str(out.get("drafted_by", "llm"))
        ev = [{"type": "quest_drafted", "t": self.clock.now(), "quest": quest_public(q), "revised": True, "simulated": True}]
        return {"ok": True, "reason": None, "events": ev}

    def _apply_revisions(self, ev: list[dict]) -> None:
        ready = getattr(self.drafter, "ready", None)
        if not ready:
            return
        for quest_id, out in ready():
            ev.extend(self.revise_draft(quest_id, out).get("events", []))

    # ------------------------------------------------------------ approval
    def approve(self, quest_id: str, edits: dict | None = None, by: str = "organizer") -> dict:
        now, w, th = self.clock.now(), self.world, self.th
        q = w.quests.get(quest_id)
        if q is None:
            return self._refuse("unknown_quest")
        if q.status != "draft":
            return self._refuse("not_draft")
        ev: list[dict] = []
        if not self._is_self_quest(q) and w.fill(q.dest_zone) >= th["dest_limit"]:
            self._reject_draft(q, "dest_filling", ev)
            return {"ok": False, "reason": "dest_filling", "events": ev}
        if self._cleared_source(q):
            self._reject_draft(q, "source_cleared", ev)
            return {"ok": False, "reason": "source_cleared", "events": ev}
        ceiling = self._ceiling(q.dest_zone, q.film_type)
        if q.sponsor_id:
            fee = q.fee_per_clip if q.proof == "clip" else q.fee_per_visitor
            ceiling = min(ceiling, self._sponsor_slots(w.sponsors[q.sponsor_id], fee, max(t.cost for t in q.reward_tiers)))
        if ceiling < 1:
            self._reject_draft(q, "dest_filling", ev)
            return {"ok": False, "reason": "no_capacity", "events": ev}
        edits = edits or {}
        old = {"slots": q.slots, "tier_index": q.tier_index}
        slots = max(1, min(int(edits.get("slots", q.slots)), ceiling))
        tier_index = q.tier_index
        if "tier_index" in edits:
            tier_index = max(0, min(int(edits["tier_index"]), len(q.reward_tiers) - 1))
        max_cost = max(t.cost for t in q.reward_tiers)
        cap = slots * max_cost
        remaining = None
        if not q.sponsor_id:
            remaining = self._nightly_remaining(exclude=q)
            cap = min(cap, remaining)
        if max_cost > 0 and cap < q.reward_tiers[tier_index].cost:
            return self._refuse("budget")
        if by == "autopilot" and remaining is not None and remaining < slots * q.reward_tiers[0].cost:
            return self._refuse("budget")
        q.slots, q.tier_index, q.budget_cap = slots, tier_index, cap
        edited = slots != old["slots"] or tier_index != old["tier_index"]
        new_title = _clean_text(edits.get("title"), TITLE_MAX)
        new_body = _clean_text(edits.get("body"), BODY_MAX)
        if (new_title and new_title != q.title) or (new_body and new_body != q.body):
            # the organizer's wording replaces every taste variant; keep the audience as it was
            if q.audience == "narrow" and q.variants and not q.taste_filter:
                q.taste_filter = list(q.variants)
            q.variants = {}
            edited = True
        if new_title:
            q.title = new_title
        if new_body:
            q.body = new_body
        if "time_limit_s" in edits:
            q.time_limit_s = max(30.0, float(edits["time_limit_s"]))
        if "offer_window_s" in edits:
            q.offer_window_s = max(30.0, float(edits["offer_window_s"]))
        q.status, q.approved_at, q.approved_by = "active", now, by
        q.slot_ceiling = ceiling
        q.source_fill_at_approval = round(w.fill(q.source_zone), 4)
        q.dest_fill_at_approval = round(w.fill(q.dest_zone), 4)
        q.dest_occupancy_at_approval = w.occupancy(q.dest_zone)
        q.next_escalation_at = now + th["escalate_every_s"]
        if self._is_crowd_quest(q):
            self._first_approval.setdefault(q.source_zone, q.source_fill_at_approval)
        ev.append({"type": "quest_approved", "t": now, "quest_id": q.id, "by": by, "slots": q.slots,
                   "slot_ceiling": ceiling, "budget_cap": cap, "edited": edited,
                   "quest": quest_public(q), "simulated": True})
        return {"ok": True, "reason": None, "events": ev}

    def reject(self, quest_id: str) -> dict:
        q = self.world.quests.get(quest_id)
        if q is None:
            return self._refuse("unknown_quest")
        if q.status != "draft":
            return self._refuse("not_draft")
        ev: list[dict] = []
        self._reject_draft(q, None, ev, block=REJECT_BLOCK_S)
        return {"ok": True, "reason": None, "events": ev}

    # -------------------------------------------------------------- offers
    def _offers(self, now: float, ev: list[dict]) -> None:
        w, th = self.world, self.th
        for q in w.quests.values():
            if q.status != "active":
                continue
            room = q.slots * OFFER_FACTOR[q.audience] - len(q.offered_to)
            if len(q.accepted) >= q.slots:
                continue
            allowed = set(q.taste_filter) if q.taste_filter else (set(q.variants) if q.audience == "narrow" and q.variants else None)
            pool, phones = [], []
            for fid in w._by_zone[q.source_zone]:
                if fid in q.offered_to:
                    continue
                f = w.fans[fid]
                if f.kind == ("sim" if w.feed_live else "beacon"):   # the feed's people answer while it is live, the app's own otherwise
                    continue
                if f.active_quest_id is not None or f.cooldown_until > now:
                    continue
                if f.kind == "phone" and (allowed is None or q.id in self._manual or allowed.intersection(f.tastes)):
                    phones.append(fid)          # a real phone in the area is always offered first (an organizer request skips the taste filter)
                    continue
                if allowed is not None and not allowed.intersection(f.tastes):
                    continue
                pool.append(fid)
            if not pool and not phones:
                continue
            budget = min(int(th["offer_batch"]), room)       # simulated people stop at slots x factor; a phone that joins late is still offered
            chosen = phones[:int(th["offer_batch"])]
            budget = max(0, budget - len(chosen))
            if not pool or budget <= 0:
                pass
            elif w.feed_live:
                chosen += self._pick_parties(q, pool, budget)
            else:
                chosen += self.rng.sample(pool, min(budget, len(pool)))
            for fid in chosen:
                q.offered_to.add(fid)
                q.offer_order.append(fid)
                ev.append({"type": "quest_offered", "t": now, "quest_id": q.id, "fan_id": fid,
                           "simulated": w.fans[fid].kind != "phone"})

    def _pick_parties(self, q: Quest, pool: list[str], budget: int) -> list[str]:
        """Feed fans are offered a quest party by party: a party is offered whole or not at all, a party bigger than the
        remaining budget is skipped. Parties are visited in the usual random order of their first member."""
        w = self.world
        eligible = set(pool)
        parties: dict = {}
        for fid in pool:
            f = w.fans[fid]
            parties.setdefault(f.party if f.party is not None else ("solo", fid), []).append(fid)
        leaders = [m[0] for m in parties.values()]
        blocked = {w.fans[g].party for g in w._by_zone[q.source_zone]
                   if w.fans[g].kind == "beacon" and w.fans[g].party is not None and g not in eligible and g not in q.offered_to}
        out: list[str] = []
        for lead in self.rng.sample(leaders, len(leaders)):
            f = w.fans[lead]
            members = parties[f.party if f.party is not None else ("solo", lead)]
            # a party member of the same party in this zone who cannot be offered (busy, on cooldown) keeps the party out
            if f.party in blocked:
                continue
            if len(members) > budget - len(out):
                continue
            out.extend(members)
        return out

    def offers_for(self, fan_id: str) -> list[dict]:
        """Open offers (and the quest the fan is currently on) for one fan, with taste-matched copy."""
        now, w = self.clock.now(), self.world
        fan = w.fans.get(fan_id)
        if fan is None:
            return []
        out = []
        for q in w.quests.values():
            held = fan_id in q.accepted and fan_id not in q.completed
            offered = (q.status == "active" and fan_id in q.offered_to and fan_id not in q.accepted
                       and len(q.accepted) < q.slots and now < q.approved_at + q.offer_window_s)
            if not (held or offered):
                continue
            taste = next((t for t in fan.tastes if t in q.variants), None)
            v = q.variants.get(taste, {"title": q.title, "body": q.body})
            tier = q.reward_tiers[q.tier_at_accept[fan_id]] if held else q.reward
            sponsor = w.sponsors.get(q.sponsor_id) if q.sponsor_id else None
            out.append({
                "quest_id": q.id, "state": "accepted" if held else "offered", "kind": q.kind,
                "film_type": q.film_type, "proof": q.proof, "title": v["title"], "body": v["body"], "taste": taste,
                "source_zone": q.source_zone, "dest_zone": q.dest_zone, "dest_name": w.zones[q.dest_zone].name,
                "walk_min": w.walk_minutes(q.source_zone, q.dest_zone),
                "reward": {"kind": tier.kind, "label": tier.label}, "reward_label": tier.label,
                "slots_left": max(0, q.slots - len(q.accepted)),
                "seconds_left": max(0.0, (q.accepted[fan_id] + q.time_limit_s - now) if held
                                    else (q.approved_at + q.offer_window_s - now)),
                "time_limit_s": q.time_limit_s, "sponsor": sponsor["name"] if sponsor else None,
                "terminals": list(w.zones[q.dest_zone].terminals) if q.proof == "tap" else [],
                "simulated": True,
            })
        return out

    # ------------------------------------------------------------- accept
    @staticmethod
    def _refuse(reason: str) -> dict:
        return {"ok": False, "reason": reason, "events": []}

    def accept(self, fan_id: str, quest_id: str) -> dict:
        now, w, th = self.clock.now(), self.world, self.th
        fan, q = w.fans.get(fan_id), w.quests.get(quest_id)
        if fan is None:
            return self._refuse("unknown_fan")
        if q is None:
            return self._refuse("unknown_quest")
        if q.status != "active":
            return self._refuse("not_active")
        if fan_id not in q.offered_to:
            return self._refuse("not_offered")
        if now >= q.approved_at + q.offer_window_s:
            return self._refuse("window_closed")
        if fan_id in q.accepted or fan_id in q.released:
            return self._refuse("already")
        if fan.active_quest_id is not None:
            return self._refuse("busy")
        if fan.cooldown_until > now:
            return self._refuse("cooldown")
        if len(q.accepted) >= q.slots:
            return self._refuse("full")
        # keep the last few slots for real phones, so a person who joins late still finds room
        reserve = min(int(th.get("phone_reserve_slots", 0)), q.slots // 2)
        if fan.kind != "phone" and reserve and len(q.accepted) >= q.slots - reserve:
            return self._refuse("held_for_phones")
        if not self._is_self_quest(q) and w.fill(q.dest_zone) >= th["dest_limit"]:
            return self._refuse("dest_filling")
        cost = q.reward.cost
        if cost > 0 and self._headroom(q) < cost:
            return self._refuse("budget")
        q.accepted[fan_id] = now
        q.tier_at_accept[fan_id] = q.tier_index
        fan.active_quest_id = q.id
        fan.reward_pref.setdefault(q.reward.kind, [1.0, 1.0])[0] += 1
        ev = [{"type": "quest_accepted", "t": now, "quest_id": q.id, "fan_id": fan_id, "slots_taken": len(q.accepted),
               "slots": q.slots, "simulated": fan.kind != "phone"}]
        if len(q.accepted) >= q.slots:
            self._close(q, "filled", ev)
        return {"ok": True, "reason": None, "deadline": now + q.time_limit_s, "reward": q.reward.label, "events": ev}

    # ----------------------------------------------------------- complete
    def _proof_ok(self, q: Quest, proof, now: float) -> bool:
        if not isinstance(proof, dict) or proof.get("type") != q.proof:
            return False
        if q.proof == "tap":
            return proof.get("terminal_id") in self.world.zones[q.dest_zone].terminals
        at = proof.get("at")
        return (proof.get("zone_id") == q.dest_zone and isinstance(proof.get("clip_id"), str) and bool(proof["clip_id"])
                and isinstance(at, (int, float)) and not isinstance(at, bool) and at <= now + 1e-6)

    def complete(self, fan_id: str, quest_id: str, proof: dict) -> dict:
        now, w, th = self.clock.now(), self.world, self.th
        fan, q = w.fans.get(fan_id), w.quests.get(quest_id)
        if fan is None:
            return self._refuse("unknown_fan")
        if q is None:
            return self._refuse("unknown_quest")
        if fan_id not in q.accepted or fan_id in q.completed:
            return self._refuse("no_slot")
        ev: list[dict] = []
        if now >= q.accepted[fan_id] + q.time_limit_s:
            self._release(q, fan_id, "timeout", ev)
            return {"ok": False, "reason": "timeout", "events": ev}
        if not self._proof_ok(q, proof, now):
            return self._refuse("bad_proof")
        if not self._is_self_quest(q) and w.fill(q.dest_zone) >= th["dest_limit"]:
            self._release(q, fan_id, "dest_filling", ev, cooldown=False)
            return {"ok": False, "reason": "dest_full", "events": ev}
        tier = q.reward_tiers[q.tier_at_accept[fan_id]]
        if q.spent + tier.cost > q.budget_cap + 1e-9:
            return self._refuse("budget")
        q.completed[fan_id] = now
        q.spent += tier.cost
        if q.sponsor_id:
            led = self._ledger.setdefault(q.sponsor_id, {"visitors": 0, "clips": 0, "fee_total": 0.0, "reward_cost": 0.0})
            fee = q.fee_per_clip if q.proof == "clip" else q.fee_per_visitor
            q.fee_earned += fee
            led["fee_total"] += fee
            led["reward_cost"] += tier.cost
            led["clips" if q.proof == "clip" else "visitors"] += 1
        fan.active_quest_id = None
        fan.cooldown_until = now + th["cooldown_s"]
        walked = fan.zone_id != q.dest_zone
        if walked:
            w.move(fan_id, q.dest_zone)
        # a wristband-beacon fan may already be placed at the destination by its receiver before the arrival is reported
        if walked or (fan.kind in ("beacon", "phone") and q.source_zone != q.dest_zone):   # a test phone is walked by its area picker before it taps
            self.people_moved += 1
            self._moved[q.source_zone] = self._moved.get(q.source_zone, 0) + 1
        self._completions[fan_id] = self._completions.get(fan_id, 0) + 1
        fan.level = 1 + self._completions[fan_id] // 2
        sim = fan.kind != "phone"
        ev.append({"type": "quest_completed", "t": now, "quest_id": q.id, "fan_id": fan_id, "reward": tier.label,
                   "cost": tier.cost, "simulated": sim})
        if q.proof == "tap" and self.taps is not None:
            ev.append(self.taps.record(proof["terminal_id"], 0.0, fan_id))
        if q.proof == "clip":
            clip = {"clip_id": proof["clip_id"], "fan_id": fan_id, "quest_id": q.id, "film_type": q.film_type,
                    "zone_id": q.dest_zone, "set_id": q.set_id, "at": proof["at"], "received_t": now}
            self._clips.append(clip)
            ev.append({"type": "clip_received", "t": now, **clip, "simulated": sim})
        return {"ok": True, "reason": None, "reward": tier.label, "events": ev}

    # --------------------------------------------------------------- stats
    @staticmethod
    def preferred_reward_kind(fan) -> str:
        best, best_score = "perk", -1.0
        for kind, (a, i) in fan.reward_pref.items():
            score = a / (a + i)
            if score > best_score + 1e-12:
                best, best_score = kind, score
        return best

    def stats(self) -> dict:
        w = self.world
        by_status = {"draft": 0, "active": 0, "closed": 0, "rejected": 0}
        reward_cost = 0.0
        for q in w.quests.values():
            by_status[q.status] += 1
            reward_cost += q.spent
        sponsors = {}
        for sid, s in w.sponsors.items():
            led = self._ledger.get(sid, {"visitors": 0, "clips": 0, "fee_total": 0.0, "reward_cost": 0.0})
            sponsors[sid] = {"name": s["name"], "visitors": led["visitors"], "clips": led["clips"],
                             "fee_total": round(led["fee_total"], 2), "reward_cost": round(led["reward_cost"], 2),
                             "budget": s["budget"], "simulated": True}
        by_source = {}
        for src, before in self._first_approval.items():
            by_source[src] = {"name": w.zones[src].name, "before": before, "after": round(w.fill(src), 4),
                              "moved": self._moved.get(src, 0), "simulated": True}
        return {
            "t": self.clock.now(), "simulated": True,
            "people_moved": self.people_moved,
            "quests": {**by_status, "total": len(w.quests)},
            "by_source": by_source,
            "reward_cost": round(reward_cost, 2),
            "sponsors": sponsors,
            "sponsor_fee_total": round(sum(s["fee_total"] for s in sponsors.values()), 2),
            "extra_revenue": round(self.taps.extra_revenue, 2) if self.taps is not None else 0.0,
            "extra_revenue_simulated": True,
            "clips_received": len(self._clips),
            "autopilot": self.autopilot, "nightly_budget": self.nightly_budget,
            "nightly_remaining": round(self._nightly_remaining(), 2),
        }

    @property
    def clips(self) -> list[dict]:
        return list(self._clips)
