import json
import random

import pytest

from app.core.clock import RealClock, SimClock
from app.core.world import World


def make(config_path, n=500, seed=1):
    return World.from_config(config_path, random.Random(seed), n_sim_fans=n)


def test_zones_and_bases_come_from_config(config_path):
    w = make(config_path)
    assert set(w.zones) == {"main_front", "main_back", "side_deck", "bar_nord", "bar_sud", "food_court",
                            "small_stage", "sponsor_wall", "gate"}
    assert w.zones["main_front"].base == 3700.0
    assert w.occupancy("main_front") == 3700
    assert w.fill("main_front") == pytest.approx(0.925)
    assert w.zones["bar_nord"].terminals == ["N1", "N2", "N3", "N4", "N5", "N6"]


def test_sim_fans_proportional_to_start(config_path):
    w = make(config_path, n=3000)
    assert len(w.fans) == 3000
    total = sum(z.start for z in w.zones.values())
    for zid, z in w.zones.items():
        expected = 3000 * z.start / total
        assert abs(len(w.fans_in(zid)) - expected) <= 1
    for f in list(w.fans.values())[:200]:
        assert f.kind == "sim" and 1 <= len(f.tastes) <= 2
        assert set(f.tastes) <= set(w.config["tastes"])
        assert f.reward_pref == {"perk": [1, 1], "status": [1, 1], "access": [1, 1], "merch": [1, 1]}


def test_sim_fans_are_deterministic_for_a_seed(config_path):
    a, b = make(config_path, seed=7), make(config_path, seed=7)
    assert [(f.id, f.name, f.zone_id, f.tastes) for f in a.fans.values()] == \
           [(f.id, f.name, f.zone_id, f.tastes) for f in b.fans.values()]


def test_walk_minutes_symmetric_and_zero_to_self(config_path):
    w = make(config_path)
    assert w.walk_minutes("main_front", "bar_nord") == 3
    assert w.walk_minutes("bar_nord", "main_front") == 3
    assert w.walk_minutes("gate", "sponsor_wall") == w.walk_minutes("sponsor_wall", "gate") == 4
    assert w.walk_minutes("bar_sud", "bar_sud") == 0
    for a in w.zones:
        for b in w.zones:
            assert w.walk_minutes(a, b) == w.walk_minutes(b, a)


def test_move_updates_fan_and_both_deltas_and_sum_stays_zero(config_path):
    w = make(config_path)
    fid = w.fans_in("main_front")[0]
    w.move(fid, "bar_nord")
    assert w.fans[fid].zone_id == "bar_nord"
    assert w.zones["main_front"].delta == -1 and w.zones["bar_nord"].delta == 1
    assert fid in w.fans_in("bar_nord") and fid not in w.fans_in("main_front")
    assert w.occupancy("main_front") == 3699 and w.occupancy("bar_nord") == 61
    w.move(fid, "bar_nord")  # no-op
    assert sum(z.delta for z in w.zones.values()) == 0


def test_set_base_and_occupancy_never_negative(config_path):
    w = make(config_path)
    w.set_base("bar_nord", 120)
    assert w.occupancy("bar_nord") == 120 and w.fill("bar_nord") == pytest.approx(0.24)
    w.set_base("bar_nord", 0)
    w.zones["bar_nord"].delta = -5
    assert w.occupancy("bar_nord") == 0


def test_add_phone_fan(config_path):
    w = make(config_path, n=50)
    before = w.occupancy("main_front")
    f = w.add_phone_fan("Test Phone", ["trap"], "main_front")
    assert f.kind == "phone" and f.id in w.fans and f.id in w.fans_in("main_front")
    assert w.occupancy("main_front") == before  # inside the existing base crowd
    with pytest.raises(KeyError):
        w.add_phone_fan("x", [], "nowhere")


def test_snapshot_is_json_ready_and_flagged_simulated(config_path):
    w = make(config_path, n=50)
    snap = w.snapshot()
    json.dumps(snap)
    assert snap["simulated"] is True and snap["delta_sum"] == 0
    assert all(z["simulated"] for z in snap["zones"])
    w.camera_driven.add("main_front")
    assert not next(z for z in w.snapshot()["zones"] if z["id"] == "main_front")["simulated"]


def test_reset_restores_everything(config_path):
    w = make(config_path, n=100)
    fid = w.fans_in("main_front")[0]
    w.move(fid, "bar_nord")
    w.set_base("bar_nord", 400)
    w.set_ended["set_nova"] = 5.0
    epoch = w.epoch
    w.reset(origin=100.0)
    assert w.epoch == epoch + 1 and w.fans[fid].zone_id == "main_front"
    assert all(z.delta == 0 and z.base == z.start for z in w.zones.values())
    assert w.timeline_origin == 100.0 and w.set_window(w.timetable[0])[0] == 100.0


def test_set_window_honours_overrides(config_path):
    w = make(config_path, n=10)
    miru = w.timetable[1]
    assert w.set_window(miru) == (1500.0, 3300.0)
    w.set_start_override["set_miru"] = 600.0
    assert w.set_window(miru) == (600.0, 2400.0)


def test_clocks():
    c = SimClock(5)
    c.advance(2.5)
    assert c.now() == 7.5
    with pytest.raises(ValueError):
        c.advance(-1)
    r = RealClock(speed=30.0)
    a = r.now()
    assert r.now() >= a
