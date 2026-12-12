import pytest

from tests.conftest import build_env


def hold_env(seed=5, n=400, autopilot=True):
    e = build_env(seed, n_fans=n, autopilot=autopilot)
    e.scenario.frozen = True  # bases held fixed
    return e


def total(world):
    return sum(z.base + z.delta for z in world.zones.values())


def test_surge_then_approved_quest_empties_source_without_overfilling_destination():
    e = hold_env()
    e.scenario.apply("surge_main")
    assert e.world.fill("main_front") == pytest.approx(0.97, abs=0.001)
    start_occ, start_total = e.world.occupancy("main_front"), total(e.world)
    w, th = e.world, e.engine.th
    dests = set()
    for _ in range(160):  # 40 simulated minutes
        e.step(15)
        for q in w.quests.values():
            if q.source_zone != q.dest_zone:
                dests.add(q.dest_zone)
        for zid in dests:
            assert w.fill(zid) < th["dest_limit"], zid
        assert all(w.occupancy(z) <= w.zones[z].capacity for z in w.zones)
        assert total(w) == pytest.approx(start_total)
        assert sum(z.delta for z in w.zones.values()) == 0
    assert e.engine.people_moved > 0
    assert w.occupancy("main_front") < start_occ
    assert e.engine.stats()["by_source"]["main_front"]["after"] < e.engine.stats()["by_source"]["main_front"]["before"]


def test_manual_approval_flow_moves_people():
    e = hold_env(autopilot=False)
    e.scenario.apply("surge_main")
    e.step(15, use_crowd=False)
    go = next(q for q in e.world.quests.values() if q.kind == "go" and q.status == "draft")
    assert e.engine.approve(go.id)["ok"]
    before = e.world.occupancy(go.source_zone)
    e.step(15, n=80)
    assert go.completed and e.world.occupancy(go.source_zone) < before
    assert e.world.occupancy(go.dest_zone) > 0


def test_acceptances_are_spread_over_time_and_some_never_arrive():
    e = hold_env(n=600)
    e.scenario.apply("surge_main")
    times, released = [], []
    for _ in range(200):
        for x in e.step(15):
            if x["type"] == "quest_accepted":
                times.append(x["t"])
            if x["type"] == "quest_slot_released" and x["reason"] == "timeout":
                released.append(x)
    assert len(times) > 30
    first = min(times)
    in_first_tick = sum(1 for t in times if t - first < 15)
    assert in_first_tick / len(times) < 0.5 and max(times) - first > 120
    assert released, "no-show fans should hit the time limit and free their slots"
    share = len(released) / len(times)
    assert 0.02 < share < 0.30


def no_bar_sponsors(e):
    for sid in ("hopcrest", "lumo"):
        e.world.sponsors[sid]["budget"] = 0


def test_higher_reward_raises_acceptance_probability():
    e = hold_env(autopilot=False)
    no_bar_sponsors(e)  # no sponsor -> three venue tiers
    e.step(15, use_crowd=False)
    q = next(q for q in e.world.quests.values() if q.kind == "go" and len(q.reward_tiers) == 3)
    fan = e.world.fans[e.world.fans_in(q.source_zone)[0]]
    ps = []
    for i in range(3):
        q.tier_index = i
        ps.append(e.crowd.accept_probability(fan, q))
    assert ps[0] < ps[1] < ps[2]
    assert all(0 <= p <= 0.95 for p in ps)
    fan.reward_pref["perk"] = [1.0, 9.0]
    assert e.crowd.accept_probability(fan, q) < ps[2]  # learned dislike lowers it


def test_scenario_random_walk_is_bounded_and_camera_zones_hold():
    e = build_env(2, n_fans=50)
    seen = {z: set() for z in e.world.zones}
    for _ in range(600):
        e.clock.advance(30)
        e.scenario.tick()
        for zid, z in e.world.zones.items():
            seen[zid].add(round(z.base, 3))
    for zid, z in e.world.zones.items():
        lo, hi = min(seen[zid]), max(seen[zid])
        if z.camera_key:
            assert lo == hi == z.start
        else:
            amp = max(2.0, 0.06 * z.start)
            assert z.start - amp - 1e-6 <= lo and hi <= z.start + amp + 1e-6
            assert hi > lo  # it does move


def test_named_events():
    e = build_env(4, n_fans=100)
    w = e.world
    e.scenario.apply("bar_nord_idle")
    assert w.fill("bar_nord") < 0.08
    with pytest.raises(ValueError):
        e.scenario.apply("nope")
    # small_set_soon: the emerging set (Miru) starts 10 simulated minutes from now
    e.clock.advance(100)
    out = e.scenario.apply("small_set_soon")
    assert out[0]["set_id"] == "set_miru" and w.set_window(w.timetable[1])[0] == pytest.approx(e.clock.now() + 600)
    # set_ends: current main set (NOVA K) ends now
    out = e.scenario.apply("set_ends")
    assert out[0]["set_id"] == "set_nova" and w.set_ended["set_nova"] == e.clock.now()
    # reset undoes it all
    e.scenario.apply("reset")
    assert w.fill("bar_nord") == pytest.approx(60 / 500) and not w.set_ended and not w.set_start_override


def test_set_ends_and_small_set_soon_fire_film_quests():
    e = build_env(6, n_fans=300)
    e.step(15, use_crowd=False)
    e.scenario.apply("set_ends")
    e.scenario.apply("small_set_soon")
    e.step(15, use_crowd=False)
    drop = next(q for q in e.world.quests.values() if q.film_type == "drop_your_clip")
    crew = next(q for q in e.world.quests.values() if q.film_type == "first_set_crew")
    assert drop.source_zone == drop.dest_zone == "main_front" and drop.slots <= 500 and drop.proof == "clip"
    assert crew.dest_zone == "small_stage" and crew.slots == 30 and crew.proof == "clip"


def test_sim_fans_complete_clip_quests_with_valid_proof():
    e = build_env(8, n_fans=400, autopilot=True)
    e.step(15, use_crowd=False)
    e.scenario.apply("set_ends")
    ev = e.step(15, n=60)
    clips = [x for x in ev if x["type"] == "clip_received"]
    assert clips and e.engine.stats()["clips_received"] >= len(clips)
    assert any(c["film_type"] == "drop_your_clip" for c in clips)
