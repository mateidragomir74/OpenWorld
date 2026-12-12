import statistics

import pytest

from tests.conftest import build_env


def steady_env(seed=3):
    e = build_env(seed, n_fans=50)
    for zid in ("bar_nord", "bar_sud", "food_court", "sponsor_wall"):
        e.world.set_base(zid, e.world.zones[zid].capacity * 0.5)
    e.taps._init_state()
    e.scenario.frozen = True
    return e


def test_steady_feed_flags_no_bar_idle():
    e = steady_env()
    for _ in range(120):
        e.step(15, use_crowd=False)
        assert not any(e.taps.is_idle(z) for z in ("bar_nord", "bar_sud", "food_court"))


def test_bar_nord_idle_is_flagged_within_ten_minutes():
    e = steady_env()
    e.step(15, n=40, use_crowd=False)
    assert not e.taps.is_idle("bar_nord")
    t0 = e.clock.now()
    e.scenario.apply("bar_nord_idle")
    flagged_at, idle_events = None, []
    while e.clock.now() - t0 <= 600 and flagged_at is None:
        idle_events += [x for x in e.step(15, use_crowd=False) if x["type"] == "bar_idle"]
        if e.taps.is_idle("bar_nord"):
            flagged_at = e.clock.now()
    assert flagged_at is not None and flagged_at - t0 <= 600
    assert any(x["zone_id"] == "bar_nord" for x in idle_events)
    assert not e.taps.is_idle("bar_sud")  # others unaffected


def test_rate_tracks_occupancy_times_spend():
    e = steady_env()
    e.step(15, n=80, use_crowd=False)
    expected = 250 * 0.035
    assert e.taps.rate("bar_nord") == pytest.approx(expected, rel=0.35)
    assert e.taps.rate("main_front") == 0.0 and not e.taps.is_idle("main_front")  # no terminals


def test_tap_events_are_flagged_simulated_and_spread_over_terminals():
    e = steady_env()
    taps = [x for x in e.step(15, n=40, use_crowd=False) if x["type"] == "tap"]
    assert taps and all(x["simulated"] and x["terminal_id"] and x["zone_id"] for x in taps)
    nord = [x for x in taps if x["zone_id"] == "bar_nord"]
    assert len({x["terminal_id"] for x in nord}) >= 4
    assert 10 < statistics.mean(x["amount"] for x in nord) < 35  # around avg_drink 22
    food = [x["amount"] for x in taps if x["zone_id"] == "food_court"]
    assert 25 < statistics.mean(food) < 55  # around avg_food 38


def test_record_logs_redemption_and_extra_purchase_probability():
    e = steady_env()
    n, extras = 600, 0
    for i in range(n):
        ev = e.taps.record("N1", 0.0, f"f{i}")
        assert ev["amount"] == 0.0 and ev["redemption"] and ev["simulated"]
        extras += ev["extra_amount"] > 0
    assert 0.38 < extras / n < 0.52
    assert 10 < e.taps.extra_revenue / extras < 35
    queued = [x for x in e.taps.tick() if x.get("extra_purchase")]
    assert queued == [] or all(x["amount"] > 0 for x in queued)
    with pytest.raises(KeyError):
        e.taps.record("nope", 0.0)
