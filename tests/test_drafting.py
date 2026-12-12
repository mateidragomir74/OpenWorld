"""The background drafter: instant template, late model rewrite, clamping, and failure handling."""
import json
import random
import threading

from app.core.clock import SimClock
from app.core.world import World
from app.quests.drafting import BODY_MAX, TITLE_MAX, ClaudeCliDrafter, build_prompt, extract_json
from app.quests.engine import QuestEngine
from app.sim.crowd import Scenario
from app.sim.taps import TapFeed

CONFIG = "app/config/festival.json"


def make(runner):
    rng = random.Random(7)
    clock = SimClock()
    world = World.from_config(CONFIG, rng, n_sim_fans=300)
    taps = TapFeed(world, clock, rng)
    drafter = ClaudeCliDrafter(runner=runner)
    engine = QuestEngine(world, clock, rng, drafter, taps)
    return world, clock, engine, drafter, Scenario(world, clock, rng)


def first_draft(world, clock, engine, scenario):
    scenario.apply("surge_main")
    for _ in range(20):
        clock.advance(30)
        engine.tick()
        drafts = [q for q in world.quests.values() if q.status == "draft"]
        if drafts:
            return drafts[0]
    raise AssertionError("no draft appeared after a surge")


def wait_idle(drafter, quest_id, timeout=10):
    done = threading.Event()

    def poll():
        while drafter.is_pending(quest_id):
            done.wait(0.01)
        done.set()

    t = threading.Thread(target=poll)
    t.start()
    t.join(timeout)
    assert not drafter.is_pending(quest_id)


def test_extract_json_tolerates_fences_and_prose():
    assert extract_json('```json\n{"title": "A {b}", "n": 1}\n```') == {"title": "A {b}", "n": 1}
    assert extract_json('Sure. {"a": {"b": "}"}} trailing') == {"a": {"b": "}"}}


def test_prompt_holds_only_the_situation():
    world, clock, engine, drafter, scenario = make(lambda prompt: "{}")
    seen = []
    drafter.runner = lambda prompt: seen.append(prompt) or "{}"
    q = first_draft(world, clock, engine, scenario)
    wait_idle(drafter, q.id)
    assert seen and world.zones[q.dest_zone].name in seen[0]
    assert "Fan " not in seen[0] and "@" not in seen[0]


def test_template_is_instant_and_model_rewrite_lands_later():
    reply = {"title": "Bar Nord has room, and a reward", "body": "Three minutes away. Tap your wristband at the bar to claim it.",
             "variants": {"trap": {"title": "Trap heads: Bar Nord is open", "body": "Three minutes. Tap in, drink up."},
                          "polka": {"title": "x", "body": "y"}},
             "slots": 99999, "tier_index": 99}
    world, clock, engine, drafter, scenario = make(lambda prompt: "Here you go:\n" + json.dumps(reply))
    q = first_draft(world, clock, engine, scenario)
    assert q.title  # usable at once, before the model has answered
    ceiling = q.slots if q.slots > 0 else 1
    wait_idle(drafter, q.id)
    clock.advance(1)
    events = engine.tick()
    assert q.drafted_by == "llm"
    assert q.title == reply["title"]
    assert "polka" not in q.variants and "trap" in q.variants
    assert 1 <= q.slots <= max(ceiling, engine._ceiling(q.dest_zone, q.film_type))
    assert 0 <= q.tier_index < len(q.reward_tiers)
    assert len(q.title) <= TITLE_MAX and len(q.body) <= BODY_MAX
    assert any(e["type"] == "quest_drafted" and e.get("revised") for e in events)


def test_model_failure_keeps_the_template():
    def boom(prompt):
        raise RuntimeError("no network")

    world, clock, engine, drafter, scenario = make(boom)
    q = first_draft(world, clock, engine, scenario)
    before = (q.title, q.body)
    wait_idle(drafter, q.id)
    clock.advance(1)
    engine.tick()
    assert (q.title, q.body) == before and q.drafted_by == "template"
    assert drafter.failures


def test_rewrite_is_dropped_once_the_quest_is_approved():
    gate = threading.Event()

    def slow(prompt):
        gate.wait(5)
        return json.dumps({"title": "Late copy", "body": "Too late to matter."})

    world, clock, engine, drafter, scenario = make(slow)
    q = first_draft(world, clock, engine, scenario)
    assert engine.approve(q.id)["ok"]
    title = q.title
    gate.set()
    wait_idle(drafter, q.id)
    clock.advance(1)
    engine.tick()
    assert q.title == title and q.status == "active"


def test_autopilot_waits_for_a_pending_rewrite():
    gate = threading.Event()

    def slow(prompt):
        gate.wait(5)
        return json.dumps({"title": "Model copy", "body": "Go now, it is close."})

    world, clock, engine, drafter, scenario = make(slow)
    engine.autopilot = True
    q = first_draft(world, clock, engine, scenario)
    clock.advance(1)
    engine.tick()
    assert q.status == "draft"
    gate.set()
    wait_idle(drafter, q.id)
    for _ in range(3):
        clock.advance(1)
        engine.tick()
    assert q.status == "active" and q.title == "Model copy"
