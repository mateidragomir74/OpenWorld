"""Focused tests: one per contract invariant, then triggers, drafting, stats and escalation."""
import math

import pytest

from app.core.models import quest_public
from app.quests.drafting import ClaudeCliDrafter, TemplateDrafter
from tests.conftest import build_env


def calm(seed=1, n=300, autopilot=False, **kw):
    e = build_env(seed, n_fans=n, autopilot=autopilot, **kw)
    e.scenario.frozen = True
    e.engine.th["phone_reserve_slots"] = 0  # these tests fill quests with simulated fans; the reserve has its own test
    return e


def draft(e, kind="go", film_type=None):
    e.step(15, use_crowd=False)
    return next(q for q in e.world.quests.values() if q.kind == kind and q.film_type == film_type and q.status == "draft")


def active_go(e, **edits):
    q = draft(e)
    assert e.engine.approve(q.id, edits or None)["ok"]
    e.step(15, use_crowd=False)  # offers go out
    return q


def offered(e, q, n=1):
    return [f for f in q.offer_order if e.world.fans[f].active_quest_id is None][:n]


def tap_proof(e, q):
    return {"type": "tap", "terminal_id": e.world.zones[q.dest_zone].terminals[0]}


def no_bar_sponsors(e):
    """Force venue reward tiers for bars: no sponsor that funds bars has budget left."""
    for sid in ("heineken", "lumo"):
        e.world.sponsors[sid]["budget"] = 0


def test_sponsor_funding_rule():
    e = calm()
    funds = {sid: {z for z in e.world.zones if e.engine._funds(s, z)} for sid, s in e.world.sponsors.items()}
    assert funds["heineken"] == {"bar_nord", "bar_sud"}
    assert funds["cocacola"] == {"sponsor_wall", "food_court"}
    assert funds["lumo"] == {"bar_nord", "bar_sud", "food_court"}
    assert e.world.zones["sponsor_wall"].name == "Coca-Cola Wall"


def menu_env():
    """A known menu: main_front crowded, bar_nord/bar_sud 20%, food_court 30%, sponsor_wall 10%."""
    e = calm()
    for zid, n in (("main_front", 3800), ("bar_nord", 100), ("bar_sud", 100), ("food_court", 360), ("sponsor_wall", 30)):
        e.world.set_base(zid, n)
    return e


def drafted_go_quest(e):
    return draft(e)


def test_go_menu_lists_every_funding_option():
    e = menu_env()
    ids = {o["option_id"] for o in e.engine._go_menu("main_front")}
    assert {"bar_nord:heineken", "bar_nord:lumo", "bar_nord:venue", "bar_sud:heineken",
            "food_court:cocacola", "food_court:lumo", "food_court:venue", "sponsor_wall:cocacola"} <= ids
    assert not any(i.startswith(("main_back:", "side_deck:", "gate:")) for i in ids)


def test_go_menu_skips_full_destination():
    e = menu_env()
    e.world.set_base("bar_sud", 450)  # 90%, above dest_limit 0.85
    assert not any(o["zone_id"] == "bar_sud" for o in e.engine._go_menu("main_front"))


def test_template_picks_closest_and_first_sponsor_with_reason():
    e = menu_env()
    q = drafted_go_quest(e)
    assert q.option_id == "bar_nord:heineken" and q.sponsor_id == "heineken"
    assert q.reason == "Closest place with room: 3 min, 20% full. Heineken pays."
    assert quest_public(q)["reason"] == q.reason and quest_public(q)["option_id"] == "bar_nord:heineken"


def test_go_menu_drops_exhausted_sponsor():
    e = menu_env()
    e.world.sponsors["heineken"]["budget"] = 0
    assert "bar_nord:heineken" not in {o["option_id"] for o in e.engine._go_menu("main_front")}
    assert drafted_go_quest(e).option_id == "bar_nord:lumo"


def test_film_quests_have_a_reason():
    e = calm()
    e.step(15, use_crowd=False)
    films = [q for q in e.world.quests.values() if q.kind == "film"]
    assert films and all(0 < len(q.reason) <= 120 and q.option_id for q in films)


# ------------------------------------------------------------------ triggers
def test_go_quest_drafted_for_crowded_source_with_heineken_funded_bar():
    e = calm()
    q = draft(e)
    assert q.source_zone == "main_front" and q.dest_zone == "bar_nord" and q.proof == "tap"
    assert q.sponsor_id == "heineken" and q.fee_per_visitor == 3.0 and [t.cost for t in q.reward_tiers] == [12.0]
    assert q.status == "draft" and q.drafted_by == "template" and q.created_at > 0
    assert len(q.title) <= 40 and len(q.body) <= 140 and q.variants
    assert all(len(v["title"]) <= 40 and len(v["body"]) <= 140 for v in q.variants.values())


def test_no_go_quest_when_nothing_is_crowded():
    e = calm()
    e.world.set_base("main_front", 2000)
    e.world.set_base("bar_sud", 200)
    e.step(15, use_crowd=False)
    assert not [q for q in e.world.quests.values() if q.kind == "go"]
    assert not [q for q in e.world.quests.values() if q.film_type == "dispersal_angle"]


def test_idle_bar_is_a_destination_even_when_not_empty():
    e = calm()
    e.world.set_base("bar_nord", 280)  # 56%: available anyway; push it above dest_available
    e.world.set_base("bar_nord", 330)  # 66% > 0.60
    e.world.set_base("food_court", 1100)
    e.world.set_base("sponsor_wall", 290)
    e.taps._init_state()
    e.step(15, use_crowd=False)
    assert not [q for q in e.world.quests.values() if q.kind == "go" and q.dest_zone == "bar_nord"]
    e.taps._rate["bar_nord"] = 0.1  # smoothed tap rate collapsed: flagged idle
    e.world.quests.clear()
    e.clock.advance(120)
    e.engine.tick()
    assert any(q.kind == "go" and q.dest_zone == "bar_nord" for q in e.world.quests.values())


def test_only_one_open_quest_per_source_kind_and_film_type():
    e = calm()
    for _ in range(40):
        e.step(15, use_crowd=False)
        keys = [(q.source_zone, q.kind, q.film_type) for q in e.world.quests.values() if q.is_open]
        assert len(keys) == len(set(keys))


def test_film_triggers():
    e = calm()
    e.step(15, use_crowd=False)
    by = {q.film_type: q for q in e.world.quests.values() if q.kind == "film"}
    assert by["dispersal_angle"].source_zone == "main_front" and by["dispersal_angle"].dest_zone == "side_deck"
    assert by["film_the_festival"].dest_zone == "sponsor_wall" and by["film_the_festival"].sponsor_id == "cocacola"
    assert by["film_the_festival"].fee_per_clip == 6.0 and by["film_the_festival"].proof == "clip"
    assert "first_set_crew" not in by and "drop_your_clip" not in by  # Miru is 25 min away; nothing ended
    e.scenario.apply("small_set_soon")
    e.scenario.apply("set_ends")
    e.step(15, use_crowd=False)
    crew = next(q for q in e.world.quests.values() if q.film_type == "first_set_crew")
    drop = next(q for q in e.world.quests.values() if q.film_type == "drop_your_clip")
    assert crew.slots == 30 and crew.dest_zone == "small_stage" and set(crew.taste_filter) == {"house", "pop"}
    assert drop.slots == 500 and drop.source_zone == drop.dest_zone == "main_front" and drop.set_id == "set_nova"


def test_drop_your_clip_only_inside_ten_minute_window():
    e = calm()
    e.scenario.apply("set_ends")
    e.step(15, use_crowd=False)
    assert any(q.film_type == "drop_your_clip" for q in e.world.quests.values())
    e2 = calm()
    e2.step(15, use_crowd=False)
    e2.clock.advance(2400 + 700)  # NOVA ends at 40 min; 11+ minutes later nothing fires
    e2.engine.tick()
    assert not any(q.film_type == "drop_your_clip" for q in e2.world.quests.values())


# ------------------------------------------------------------ drafter clamping
class RogueDrafter:
    def draft(self, options):
        return {"dest_zone": "gate", "slots": 10 ** 6, "tier_index": 99, "title": "T" * 200, "body": "B" * 500,
                "variants": {"trap": {"title": "x" * 99, "body": "y" * 999}, "klezmer": {"title": "?", "body": "?"}},
                "drafted_by": "llm"}


class SloppyDrafter(RogueDrafter):
    def draft(self, options):
        d = TemplateDrafter().draft(options)
        d.update(slots=10 ** 6, tier_index=99, title="T" * 200, body="B" * 500,
                 variants={"trap": {"title": "x" * 99, "body": "y" * 999}, "klezmer": {"title": "?", "body": "?"}},
                 drafted_by="llm")
        return d


class BrokenDrafter:
    def draft(self, options):
        raise RuntimeError("boom")


def test_engine_clamps_whatever_the_drafter_returns():
    e = calm(drafter=SloppyDrafter())
    q = draft(e)
    ceiling = math.floor((0.85 * 500 - 60) * 0.5)
    assert q.slots == ceiling <= 250 and q.tier_index == len(q.reward_tiers) - 1
    assert len(q.title) <= 40 and len(q.body) <= 140 and q.drafted_by == "llm"
    assert set(q.variants) <= {"trap"} and all(len(v["title"]) <= 40 and len(v["body"]) <= 140 for v in q.variants.values())


def test_disallowed_destination_or_crash_falls_back_to_template():
    for d in (RogueDrafter(), BrokenDrafter()):
        e = calm(drafter=d)
        q = draft(e)
        assert q.dest_zone == "bar_nord" and q.drafted_by == "template"


def test_claude_cli_stub_delegates_to_template():
    e = calm(drafter=ClaudeCliDrafter())
    assert draft(e).drafted_by == "template"


# -------------------------------------------------- invariant: slots <= ceiling
def test_invariant_slots_never_exceed_free_capacity_at_approval():
    e = calm()
    q = draft(e)
    free = 0.85 * 500 - e.world.occupancy("bar_nord")
    assert e.engine.approve(q.id, {"slots": 10 ** 6})["ok"]
    assert q.slots == min(250, math.floor(free * 0.5)) and q.slots <= free
    assert q.slot_ceiling == q.slots and q.dest_occupancy_at_approval == 60


def test_ceiling_rechecked_at_approval_when_destination_filled_meanwhile():
    e = calm()
    q = draft(e)
    assert q.slots == 182
    e.world.set_base("bar_nord", 400)  # 80%: still below the limit, much less room
    assert e.engine.approve(q.id)["ok"]
    assert q.slots == math.floor((425 - 400) * 0.5) == 12


def test_ceiling_counts_arrivals_already_promised_by_other_quests():
    e = calm()
    e.world.set_base("main_back", 4400)  # also crowded: its quest also wants bar_nord
    e.step(15, use_crowd=False)
    qs = [q for q in e.world.quests.values() if q.kind == "go" and q.dest_zone == "bar_nord"]
    assert len(qs) == 2
    for q in qs:
        assert e.engine.approve(q.id)["ok"]
    assert sum(q.slots for q in qs) <= (0.85 * 500 - 60) * 0.75 + 1  # 1/2 then 1/2 of the remaining half


# ------------------------------------------ invariant: one quest, cooldown
def test_invariant_fan_holds_at_most_one_active_quest():
    e = calm()
    q1 = draft(e)
    e.engine.approve(q1.id)
    e.engine.approve(next(q for q in e.world.quests.values() if q.film_type == "dispersal_angle").id)
    e.step(15, use_crowd=False)
    q2 = next(q for q in e.world.quests.values() if q.film_type == "dispersal_angle" and q.status == "active")
    fan = next(f for f in q1.offered_to & q2.offered_to) if q1.offered_to & q2.offered_to else None
    if fan is None:  # force the overlap
        fan = offered(e, q1)[0]
        q2.offered_to.add(fan)
    assert e.engine.accept(fan, q1.id)["ok"]
    r = e.engine.accept(fan, q2.id)
    assert not r["ok"] and r["reason"] == "busy"


def test_invariant_no_offer_or_accept_before_cooldown_until():
    e = calm()
    q = active_go(e)
    fan_id = offered(e, q)[0]
    fan = e.world.fans[fan_id]
    fan.cooldown_until = e.clock.now() + 100
    r = e.engine.accept(fan_id, q.id)
    assert not r["ok"] and r["reason"] == "cooldown"
    # and a fan in cooldown is never offered a new quest
    on_cooldown = [f for f in e.world.fans_in("main_front")[:150]]
    for f in on_cooldown:
        e.world.fans[f].cooldown_until = 1e9
    other = next(q for q in e.world.quests.values() if q.film_type == "dispersal_angle")
    e.engine.approve(other.id)
    e.step(15, use_crowd=False)
    assert not (set(on_cooldown) & other.offered_to)


def test_completion_sets_cooldown_and_blocks_reoffer():
    e = calm()
    q = active_go(e)
    fan_id = offered(e, q)[0]
    assert e.engine.accept(fan_id, q.id)["ok"]
    assert e.engine.complete(fan_id, q.id, tap_proof(e, q))["ok"]
    assert e.world.fans[fan_id].cooldown_until == pytest.approx(e.clock.now() + 600)
    assert e.world.fans[fan_id].zone_id == q.dest_zone and e.world.fans[fan_id].active_quest_id is None


# --------------------------------------------- invariant: dest_limit
def test_invariant_draft_toward_a_filling_zone_is_dropped():
    e = calm()
    q = draft(e)
    for z in ("bar_nord", "bar_sud", "food_court", "sponsor_wall"):
        e.world.set_base(z, e.world.zones[z].capacity * 0.9)
    e.engine.tick()
    assert q.status == "rejected" and q.closed_reason == "dest_filling"
    e.step(15, n=5, use_crowd=False)
    assert not [q for q in e.world.quests.values() if q.kind == "go" and q.is_open]


def test_invariant_active_quest_closes_when_destination_reaches_limit_and_holders_are_freed():
    e = calm()
    q = active_go(e)
    fan_id = offered(e, q)[0]
    assert e.engine.accept(fan_id, q.id)["ok"]
    e.world.set_base("bar_nord", 0.86 * 500)
    ev = e.engine.tick()
    assert q.status == "closed" and q.closed_reason == "dest_filling"
    assert e.world.fans[fan_id].active_quest_id is None and fan_id not in q.accepted
    assert any(x["type"] == "quest_slot_released" and x["reason"] == "dest_filling" for x in ev)
    assert not e.engine.accept(offered(e, q)[0], q.id)["ok"]


def test_approve_refused_for_zone_at_limit():
    e = calm()
    q = draft(e)
    e.world.set_base("bar_nord", 0.9 * 500)
    r = e.engine.approve(q.id)
    assert not r["ok"] and r["reason"] == "dest_filling" and q.status == "rejected"


def test_arrival_is_refused_if_destination_filled_by_the_background_crowd():
    e = calm()
    q = active_go(e)
    fan_id = offered(e, q)[0]
    assert e.engine.accept(fan_id, q.id)["ok"]
    e.world.set_base("bar_nord", 0.86 * 500)
    r = e.engine.complete(fan_id, q.id, tap_proof(e, q))
    assert not r["ok"] and r["reason"] == "dest_full" and e.world.fans[fan_id].zone_id == "main_front"


# --------------------------------------------------- invariant: budget
def test_invariant_spent_never_exceeds_budget_cap_and_quest_closes_on_budget():
    e = calm()
    no_bar_sponsors(e)  # venue tiers: tier 0 costs 2 lei
    e.engine.nightly_budget = 100.0
    q = draft(e)
    assert e.engine.approve(q.id)["ok"] and q.budget_cap == 100.0
    e.step(15, use_crowd=False)
    taken = 0
    for fan_id in list(q.offer_order):
        r = e.engine.accept(fan_id, q.id)
        if r["ok"]:
            taken += 1
        else:
            assert r["reason"] in ("budget", "full")
            break
    assert taken == 50  # 100 lei / 2 lei, reserved up front
    for fan_id in list(q.accepted):
        assert e.engine.complete(fan_id, q.id, tap_proof(e, q))["ok"]
    assert q.spent == 100.0 <= q.budget_cap
    e.engine.tick()
    assert q.status == "closed" and q.closed_reason == "budget"


def test_autopilot_respects_nightly_budget():
    e = calm(autopilot=True)
    no_bar_sponsors(e)
    e.engine.nightly_budget = 100.0  # cannot cover 182 slots x 2 lei at tier 0
    e.step(15, n=3, use_crowd=False)
    go = [q for q in e.world.quests.values() if q.kind == "go" and q.source_zone == "main_front"]
    assert go and all(q.status == "draft" for q in go)
    e.engine.nightly_budget = 6000.0
    e.step(15, use_crowd=False)
    assert all(q.status == "active" for q in go)


# ----------------------------------------------------- escalation
def test_escalation_rises_on_schedule_then_widens_then_stops():
    e = calm()
    no_bar_sponsors(e)  # three venue tiers
    q = draft(e)
    assert e.engine.approve(q.id)["ok"] and len(q.reward_tiers) == 3 and q.audience == "narrow"
    t0 = q.approved_at
    seen = []
    for _ in range(60):
        for x in e.step(15, use_crowd=False):
            if x["type"] == "quest_escalated" and x["quest_id"] == q.id:
                seen.append((x["t"] - t0, x["action"], x["tier_index"]))
    assert [(a, ti) for _, a, ti in seen] == [("raise", 1), ("raise", 2), ("widen", 2)]
    assert [t for t, _, _ in seen] == pytest.approx([120, 240, 360], abs=15)
    assert q.tier_index == 2 and q.audience == "wide"


def test_escalation_never_goes_past_what_the_budget_can_pay():
    e = calm()
    no_bar_sponsors(e)
    e.engine.nightly_budget = 300.0  # tier 1 would need ~91 slots x 10 lei
    q = draft(e)
    assert e.engine.approve(q.id)["ok"]
    e.step(15, n=20, use_crowd=False)
    assert q.tier_index == 0 and q.spent <= q.budget_cap


def test_tier_does_not_rise_once_slots_are_full():
    e = calm()
    no_bar_sponsors(e)
    q = draft(e)
    assert e.engine.approve(q.id, {"slots": 4})["ok"]
    e.step(15, use_crowd=False)
    for f in offered(e, q, 4):
        assert e.engine.accept(f, q.id)["ok"]
    assert q.status == "closed" and q.closed_reason == "filled" and len(q.accepted) == q.slots
    ev = e.step(15, n=60, use_crowd=False)
    assert q.tier_index == 0 and not [x for x in ev if x["type"] == "quest_escalated" and x["quest_id"] == q.id]


def test_no_escalation_when_enough_have_accepted():
    e = calm()
    no_bar_sponsors(e)
    q = draft(e)
    assert e.engine.approve(q.id, {"slots": 10})["ok"]
    e.step(15, use_crowd=False)
    for f in offered(e, q, 6):
        assert e.engine.accept(f, q.id)["ok"]
    e.step(15, n=10, use_crowd=False)
    assert q.tier_index == 0


# --------------------------------------------------- invariant: release
def test_invariant_slot_released_when_time_limit_passes():
    e = calm()
    q = active_go(e)
    fan_id = offered(e, q)[0]
    assert e.engine.accept(fan_id, q.id)["ok"]
    e.clock.advance(599)
    assert not [x for x in e.engine.tick() if x["type"] == "quest_slot_released"]
    assert fan_id in q.accepted
    e.clock.advance(2)
    ev = e.engine.tick()
    assert [x for x in ev if x["type"] == "quest_slot_released" and x["fan_id"] == fan_id and x["reason"] == "timeout"]
    assert fan_id not in q.accepted and e.world.fans[fan_id].active_quest_id is None
    assert e.world.fans[fan_id].cooldown_until > e.clock.now()


def test_late_completion_is_refused_and_releases_the_slot():
    e = calm()
    q = active_go(e)
    fan_id = offered(e, q)[0]
    e.engine.accept(fan_id, q.id)
    e.clock.advance(601)
    r = e.engine.complete(fan_id, q.id, tap_proof(e, q))
    assert not r["ok"] and r["reason"] == "timeout" and fan_id not in q.accepted and q.spent == 0


# ------------------------------------------ invariant: drafts are not offered
def test_invariant_nothing_offered_while_draft_unless_autopilot_approved():
    e = calm()
    e.step(15, n=10, use_crowd=False)
    drafts = [q for q in e.world.quests.values() if q.status == "draft"]
    assert drafts and all(not q.offered_to for q in drafts)
    a = calm(autopilot=True)
    a.step(15, use_crowd=False)
    go = next(q for q in a.world.quests.values() if q.kind == "go")
    assert go.status == "active" and go.approved_by == "autopilot" and go.offered_to


def test_reject_closes_draft_and_blocks_immediate_redraft():
    e = calm()
    q = draft(e)
    assert e.engine.reject(q.id)["ok"] and q.status == "rejected" and not q.offered_to
    e.step(15, n=10, use_crowd=False)
    assert not [x for x in e.world.quests.values() if x.kind == "go" and x.id != q.id and x.source_zone == "main_front"]
    assert not e.engine.reject(q.id)["ok"]
    assert not e.engine.approve(q.id)["ok"]


# ------------------------------------------------ invariant: valid proof
def test_invariant_completion_refused_without_valid_proof():
    e = calm()
    q = active_go(e)
    fan_id = offered(e, q)[0]
    assert not e.engine.complete(fan_id, q.id, tap_proof(e, q))["ok"]  # never accepted
    assert e.engine.accept(fan_id, q.id)["ok"]
    bad = [
        None, {}, {"type": "clip", "zone_id": q.dest_zone, "at": 1, "clip_id": "c"},
        {"type": "tap"}, {"type": "tap", "terminal_id": "S1"},  # a terminal of another zone
        {"type": "tap", "terminal_id": "nope"},
    ]
    for proof in bad:
        r = e.engine.complete(fan_id, q.id, proof)
        assert not r["ok"] and r["reason"] == "bad_proof", proof
    assert q.spent == 0 and not q.completed and e.world.fans[fan_id].zone_id == "main_front"
    assert e.engine.complete(fan_id, q.id, tap_proof(e, q))["ok"]
    assert not e.engine.complete(fan_id, q.id, tap_proof(e, q))["ok"]  # no double claim


def test_clip_proof_must_match_destination_and_not_be_from_the_future():
    e = calm()
    e.step(15, use_crowd=False)
    q = next(q for q in e.world.quests.values() if q.film_type == "dispersal_angle")
    e.engine.approve(q.id)
    e.step(15, use_crowd=False)
    fan_id = offered(e, q)[0]
    assert e.engine.accept(fan_id, q.id)["ok"]
    now = e.clock.now()
    for proof in (
        {"type": "clip", "zone_id": "main_front", "at": now, "clip_id": "c1"},
        {"type": "clip", "zone_id": q.dest_zone, "at": now + 500, "clip_id": "c1"},
        {"type": "clip", "zone_id": q.dest_zone, "at": now},
        {"type": "clip", "zone_id": q.dest_zone, "at": now, "clip_id": ""},
        {"type": "tap", "terminal_id": "N1"},
    ):
        assert not e.engine.complete(fan_id, q.id, proof)["ok"], proof
    r = e.engine.complete(fan_id, q.id, {"type": "clip", "zone_id": q.dest_zone, "at": now - 5, "clip_id": "c1"})
    assert r["ok"] and any(x["type"] == "clip_received" for x in r["events"])
    assert e.engine.stats()["clips_received"] == 1 and e.engine.clips[0]["clip_id"] == "c1"


# ------------------------------------------------- invariant: delta sum
def test_invariant_delta_sum_is_zero_after_completions():
    e = calm()
    q = active_go(e)
    for f in offered(e, q, 20):
        e.engine.accept(f, q.id)
        e.engine.complete(f, q.id, tap_proof(e, q))
    assert len(q.completed) == 20
    assert sum(z.delta for z in e.world.zones.values()) == 0
    assert e.world.zones["main_front"].delta == -20 and e.world.zones["bar_nord"].delta == 20


# ------------------------------------------------------- sponsors, stats
def test_sponsor_fee_and_stats_after_completions():
    e = calm()
    q = active_go(e)
    for f in offered(e, q, 10):
        e.engine.accept(f, q.id)
        e.engine.complete(f, q.id, tap_proof(e, q))
    s = e.engine.stats()
    assert s["simulated"] is True and s["people_moved"] == 10
    assert s["sponsors"]["heineken"]["visitors"] == 10 and s["sponsors"]["heineken"]["fee_total"] == 30.0
    assert s["sponsors"]["heineken"]["reward_cost"] == 120.0 and s["reward_cost"] == 120.0
    assert s["sponsors"]["cocacola"]["visitors"] == 0 and s["sponsor_fee_total"] == 30.0
    assert s["quests"]["active"] >= 1 and s["quests"]["total"] == len(e.world.quests)
    src = s["by_source"]["main_front"]
    assert src["before"] == pytest.approx(0.925) and src["after"] < src["before"] and src["moved"] == 10
    assert s["extra_revenue"] >= 0 and s["extra_revenue_simulated"] is True
    assert q.fee_earned == 30.0


def test_extra_revenue_comes_from_tap_proofs_only():
    e = calm()
    q = active_go(e)
    for f in offered(e, q, 60):
        e.engine.accept(f, q.id)
        e.engine.complete(f, q.id, tap_proof(e, q))
    assert e.taps.extra_revenue > 100
    assert e.engine.stats()["extra_revenue"] == pytest.approx(e.taps.extra_revenue, abs=0.01)


def test_cocacola_sponsor_funds_visits_to_its_own_wall():
    e = calm()
    e.world.set_base("bar_nord", 0.9 * 500)
    e.world.set_base("food_court", 0.9 * 1200)  # leave only the wall as a go destination
    q = draft(e)
    assert q.dest_zone == "sponsor_wall" and q.sponsor_id == "cocacola" and q.fee_per_visitor == 4.0
    assert q.reward_tiers[0].funded_by == "sponsor:cocacola"


# --------------------------------------------------- offers_for, learning
def test_offers_for_uses_taste_variant_and_live_reward():
    e = calm()
    no_bar_sponsors(e)
    q = active_go(e)
    fan = next(e.world.fans[f] for f in q.offer_order if any(t in q.variants for t in e.world.fans[f].tastes))
    offers = e.engine.offers_for(fan.id)
    assert len(offers) == 1
    o = offers[0]
    taste = next(t for t in fan.tastes if t in q.variants)
    assert o["quest_id"] == q.id and o["title"] == q.variants[taste]["title"] and o["taste"] == taste
    assert o["reward_label"] == "10% off your next drink" and o["state"] == "offered"
    assert o["slots_left"] == q.slots and 0 < o["seconds_left"] <= 900
    q.tier_index = 1
    assert e.engine.offers_for(fan.id)[0]["reward_label"] == "2-for-1 on any drink"
    q.tier_index = 0
    assert e.engine.accept(fan.id, q.id)["ok"]
    mine = e.engine.offers_for(fan.id)[0]
    assert mine["state"] == "accepted" and mine["seconds_left"] == pytest.approx(600) and mine["terminals"]
    stranger = next(f for f in e.world.fans_in("gate"))
    assert e.engine.offers_for(stranger) == [] and e.engine.offers_for("nobody") == []


def test_organizer_edits_title_and_body_clear_variants_and_show_to_fans():
    e = calm()
    q = draft(e)
    assert q.variants
    ceiling = e.engine._ceiling(q.dest_zone, q.film_type)
    r = e.engine.approve(q.id, {"title": "Move\nto the  side deck " + "x" * 80, "body": "Quiet\x00 here\r\nnow", "slots": 10 ** 6, "tier_index": 99})
    assert r["ok"]
    assert len(q.title) <= 40 and "\n" not in q.title and q.title.startswith("Move to the side deck")
    assert q.body == "Quiet here now"
    assert q.variants == {} and q.slots == min(10 ** 6, ceiling) and q.tier_index == len(q.reward_tiers) - 1
    ev = next(x for x in r["events"] if x["type"] == "quest_approved")
    assert ev["edited"] is True
    e.step(15, use_crowd=False)
    fan = next(e.world.fans[f] for f in q.offer_order)
    assert e.engine.offers_for(fan.id)[0]["title"] == q.title


def test_organizer_edit_ignores_empty_strings_and_reports_unedited():
    e = calm()
    q = draft(e)
    title, body = q.title, q.body
    r = e.engine.approve(q.id, {"title": "  \n ", "body": "", "slots": q.slots})
    assert r["ok"] and q.title == title and q.body == body and q.variants
    assert next(x for x in r["events"] if x["type"] == "quest_approved")["edited"] is False


def test_learning_accept_and_ignore_update_reward_pref():
    e = calm()
    q = active_go(e)  # heineken-funded: reward kind "perk"
    a, b = offered(e, q, 2)
    fa, fb = e.world.fans[a], e.world.fans[b]
    assert e.engine.accept(a, q.id)["ok"]
    assert fa.reward_pref["perk"] == [2.0, 1.0]
    assert e.engine.preferred_reward_kind(fa) == "perk"
    e.clock.advance(1000)
    e.engine.tick()  # offer window passes: quest closes, the other offered fans "ignored" it
    assert q.status == "closed" and q.closed_reason == "expired"
    assert fb.reward_pref["perk"] == [1.0, 2.0]
    assert fa.reward_pref["perk"][1] == 1.0  # accepted, so not an ignore
    fb.reward_pref["status"] = [5.0, 1.0]
    assert e.engine.preferred_reward_kind(fb) == "status"


def test_quest_source_cleared_closes_it():
    e = calm()
    q = active_go(e)
    e.world.set_base("main_front", 2900)  # 72.5% <= cleared 75%
    ev = e.engine.tick()
    assert q.status == "closed" and q.closed_reason == "source_cleared"
    assert any(x["type"] == "quest_closed" and x["reason"] == "source_cleared" for x in ev)


def test_offer_batches_and_taste_filter():
    e = calm(n=1500)
    q = draft(e)
    e.engine.approve(q.id)
    e.step(15, use_crowd=False)
    assert 0 < len(q.offered_to) <= 150  # first batch
    assert all(set(e.world.fans[f].tastes) & set(q.variants) for f in q.offered_to)
    e.step(15, use_crowd=False)
    assert len(q.offered_to) > 150 and len(q.offered_to) <= q.slots * 2
    assert all(e.world.fans[f].zone_id == "main_front" for f in q.offered_to)


def test_epoch_reset_clears_engine_state():
    e = calm()
    q = active_go(e)
    e.scenario.apply("reset")
    e.step(15, use_crowd=False)
    assert q.id not in e.world.quests and e.engine.stats()["people_moved"] == 0
    assert any(x.kind == "go" for x in e.world.quests.values())


def test_last_slots_are_held_for_real_phones():
    e = calm()
    e.engine.th["phone_reserve_slots"] = 3
    q = draft(e)
    assert e.engine.approve(q.id, {"slots": 10})["ok"]
    e.step(15, use_crowd=False)
    sims = offered(e, q, 8)
    assert [e.engine.accept(f, q.id)["ok"] for f in sims[:7]] == [True] * 7
    r = e.engine.accept(sims[7], q.id)
    assert not r["ok"] and r["reason"] == "held_for_phones" and q.status == "active"
    phone = e.world.add_phone_fan("Fan 1", ["trap"], q.source_zone)
    q.offered_to.add(phone.id) if isinstance(q.offered_to, set) else q.offered_to.append(phone.id)
    assert e.engine.accept(phone.id, q.id)["ok"] and len(q.accepted) == 8 <= q.slots


# ------------------------------------------------------------------ late rewrite by the language model
LATE = {"title": "Bar Nord is empty. Drinks on Lumo", "body": "Three minutes from the front. Tap your wristband at Bar Nord.",
        "variants": {"trap": {"title": "Trap fans: bar's empty", "body": "Three minutes away, drink on Lumo."}}}


def test_late_rewrite_replaces_template_wording_only_while_draft():
    e = calm()
    q = draft(e)
    template_title = q.title
    assert e.engine.revise_draft(q.id, {"title": "", "body": "x"})["ok"] is False and q.title == template_title
    r = e.engine.revise_draft(q.id, {**LATE, "title": "T" * 200, "slots": 10 ** 6, "tier_index": 99})
    assert r["ok"] and len(q.title) <= 40 and q.drafted_by == "llm" and "trap" in q.variants
    assert q.slots <= e.engine._ceiling(q.dest_zone, q.film_type) and q.tier_index == len(q.reward_tiers) - 1
    assert e.engine.approve(q.id)["ok"]
    assert e.engine.revise_draft(q.id, LATE)["reason"] == "not_draft"


def test_editor_opened_before_the_rewrite_does_not_undo_it():
    """The organizer opens the editor on the template text, the model's wording lands, then they change only the spots.
    The screen sends only the changed field, so the model's wording and its per-taste variants survive."""
    e = calm()
    q = draft(e)
    assert e.engine.revise_draft(q.id, LATE)["ok"]
    assert e.engine.approve(q.id, {"slots": 5})["ok"]
    assert q.title == LATE["title"] and q.variants == LATE["variants"] and q.slots <= 5


def test_resending_the_current_wording_keeps_variants_but_new_wording_replaces_them():
    e = calm()
    q = draft(e)
    assert e.engine.revise_draft(q.id, LATE)["ok"]
    assert e.engine.approve(q.id, {"title": LATE["title"], "body": LATE["body"]})["ok"]
    assert q.variants == LATE["variants"]
    e2 = calm()
    q2 = draft(e2)
    assert e2.engine.revise_draft(q2.id, LATE)["ok"]
    assert e2.engine.approve(q2.id, {"title": "Organizer's own words"})["ok"]
    assert q2.title == "Organizer's own words" and q2.variants == {}


# ------------------------------------------------------------------ the model's pick (go quests)
PICK = {"option_id": "food_court:cocacola", "title": "Food Court, on Coca-Cola",
        "body": "Four minutes away and a third full. Tap your wristband at the Food Court.",
        "reason": "Food Court has the most room and Coca-Cola's fee beats the festival paying.", "slots": 99999, "tier_index": 7}


def test_model_pick_switches_option_while_draft():
    e = menu_env()
    q = drafted_go_quest(e)
    res = e.engine.revise_draft(q.id, dict(PICK))
    assert res["ok"] and q.dest_zone == "food_court" and q.sponsor_id == "cocacola" and q.fee_per_visitor == 4.0
    assert [t.label for t in q.reward_tiers] == ["A free Coca-Cola"] and q.tier_index == 0
    assert q.option_id == "food_court:cocacola" and q.drafted_by == "llm" and q.reason == PICK["reason"]
    opt = next(o for o in e.engine._go_menu("main_front", exclude=q) if o["option_id"] == "food_court:cocacola")
    assert 1 <= q.slots <= opt["slot_ceiling"]


def test_model_pick_off_menu_is_refused():
    e = menu_env()
    q = drafted_go_quest(e)
    before = (q.dest_zone, q.sponsor_id, q.title, q.reason)
    for bad in ("main_back:heineken", "nowhere:x", 42, None):
        assert e.engine.revise_draft(q.id, {**PICK, "option_id": bad})["reason"] == "off_menu"
    assert (q.dest_zone, q.sponsor_id, q.title, q.reason) == before
    assert e.engine.revise_draft(q.id, {**PICK, "option_id": " food_court:cocacola "})["ok"]


def test_model_pick_respects_sponsor_budget():  # Coca-Cola can afford exactly 6 visitors (unit 6.5 lei)
    e = menu_env()
    e.world.sponsors["cocacola"]["budget"] = 6 * 6.5
    q = drafted_go_quest(e)
    assert e.engine.revise_draft(q.id, dict(PICK))["ok"] and q.slots <= 6
    e2 = menu_env()  # the sponsor's budget shrank below the minimum before the reply arrived
    e2.world.sponsors["cocacola"]["budget"] = 4 * 6.5
    q2 = drafted_go_quest(e2)
    assert e2.engine.revise_draft(q2.id, dict(PICK))["reason"] == "off_menu" and q2.dest_zone == "bar_nord"


def test_model_pick_refused_when_place_filled():
    e = menu_env()
    q = drafted_go_quest(e)
    e.world.set_base("food_court", 1100)  # 92%, above dest_limit
    assert e.engine.revise_draft(q.id, dict(PICK))["reason"] == "off_menu" and q.dest_zone == "bar_nord"


def test_model_pick_without_reason_gets_rules_reason():
    e = menu_env()
    q = drafted_go_quest(e)
    e.engine.revise_draft(q.id, {**PICK, "reason": ""})
    assert q.reason == "Food Court: 4 min, 30% full. Coca-Cola pays."


def test_model_pick_after_approval_changes_nothing():
    e = menu_env()
    q = drafted_go_quest(e)
    e.engine.approve(q.id)
    assert e.engine.revise_draft(q.id, dict(PICK))["reason"] == "not_draft" and q.dest_zone == "bar_nord"


def test_approve_with_edits_after_model_pick():
    e = menu_env()
    q = drafted_go_quest(e)
    e.engine.revise_draft(q.id, dict(PICK))
    e.engine.approve(q.id, edits={"title": "Typed by the organizer"})
    assert q.status == "active" and q.dest_zone == "food_court" and q.title == "Typed by the organizer"


# ------------------------------------------------------------ social team quests (UGC)
SQ1 = {"id": "sq1", "title": "Film the chorus at Main Stage", "body": "Fifteen seconds, upright.", "set_id": "set_nova", "zone_id": None}


def test_social_quest_is_drafted_during_its_set_with_the_teams_words():
    e = calm()
    e.engine.social_quests = [dict(SQ1)]
    e.step(15, use_crowd=False)                                         # set_nova runs from minute 0
    q = next(q for q in e.world.quests.values() if q.social_id == "sq1")
    assert (q.title, q.body, q.drafted_by, q.film_type, q.proof) == ("Film the chorus at Main Stage", "Fifteen seconds, upright.", "social", "drop_your_clip", "clip")
    assert q.set_id == "set_nova" and q.dest_zone == "main_front" and q.status == "draft"
    assert quest_public(q)["social_id"] == "sq1" and q.reason == "Written by the social team" and q.variants == {}
    for _ in range(5):
        e.step(15, use_crowd=False)
    assert sum(1 for q in e.world.quests.values() if q.social_id == "sq1") == 1          # once only


def test_unapproved_social_draft_gives_way_to_the_after_set_quest():
    e = calm()
    e.engine.social_quests = [dict(SQ1)]
    e.step(15, use_crowd=False)
    sq = next(q for q in e.world.quests.values() if q.social_id == "sq1")
    e.scenario.apply("set_ends")
    e.step(15, use_crowd=False)
    assert sq.status == "rejected" and sq.closed_reason == "expired"
    auto = [q for q in e.world.quests.values() if q.set_id == "set_nova" and q.film_type == "drop_your_clip" and q.social_id is None]
    assert len(auto) == 1 and auto[0].status == "draft" and auto[0].drafted_by != "social"


def test_approved_social_quest_runs_its_course_past_the_set_end():
    e = calm()
    e.engine.social_quests = [dict(SQ1)]
    e.step(15, use_crowd=False)
    sq = next(q for q in e.world.quests.values() if q.social_id == "sq1")
    assert e.engine.approve(sq.id)["ok"]
    e.scenario.apply("set_ends")
    e.step(15, use_crowd=False)
    assert sq.status == "active"


def test_zone_only_social_quest_and_no_social_quests():
    e = calm()
    e.engine.social_quests = [{"id": "sq2", "title": "Film the food court", "body": "b", "set_id": None, "zone_id": "food_court"}]
    e.step(15, use_crowd=False)
    q = next(q for q in e.world.quests.values() if q.social_id == "sq2")
    assert q.set_id is None and q.dest_zone == q.source_zone == "food_court" and q.drafted_by == "social"

    def run(social):
        env = calm(seed=3)
        env.engine.social_quests = social
        for _ in range(30):
            env.step(15, use_crowd=False)
        return [(q.kind, q.film_type, q.source_zone, q.dest_zone, q.status, q.title) for q in env.world.quests.values()]
    assert run([]) == run([])
    base = run([])
    social = [x for x in run([dict(SQ1)])]
    assert len(social) >= len(base)


def test_engine_has_no_social_quests_by_default():
    assert calm().engine.social_quests == []
