"""SensorReplay / ReplayTapFeed on a tiny hand-made run folder. Everything replayed is simulated."""
from __future__ import annotations

import json
import math
import random

import pytest
from fastapi.testclient import TestClient

from app import server
from app.core.clock import SimClock
from app.core.world import World
from app.sensing.geo import EARTH_R
from app.sim.replay import ReplayTapFeed, SensorReplay
from tests.conftest import CONFIG_PATH

JOIN, ORG = "join-token-test", "org-token-test-1234"
LAT0, LON0 = 44.0, 26.0
DURATION = 100


def latlon(x, y):
    """Site metres -> lat/lon for bearing 0 (x east, y north); the inverse of LocalFrame.to_xy."""
    return LAT0 + y / (EARTH_R * math.pi / 180), LON0 + x / (EARTH_R * math.cos(math.radians(LAT0)) * math.pi / 180)


def write_run(root, *, with_bar2_tail=False):
    run = root / "run"
    run.mkdir()
    # bar1 pays every 5 s; bar2 pays at 2 and 4 s, then nothing (a long gap)
    pays = [(t, "B1-1", 10) for t in range(5, 100, 5)] + [(2, "B2-1", 20), (4, "B2-2", 20)]
    rows = ["t,payment_id,wristband_id,terminal_id,bar,amount,currency"]
    for i, (t, term, amt) in enumerate(sorted(pays)):
        rows.append(f"{t},P{i},WB{i},{term},{'bar1' if term.startswith('B1') else 'bar2'},{amt},RON")
    (run / "payments.csv").write_text("\n".join(rows) + "\n")
    # 3 phones in the front zone and 2 in bar1, one fix each at t=1 and t=2
    fixes = ["t,device_id,lat,lon,accuracy_m"]
    for i, (x, y, t) in enumerate([(0, -5, 1), (2, -5, 1), (-3, -5, 1), (25, -7, 2), (26, -7, 2)]):
        la, lo = latlon(x, y)
        fixes.append(f"{t},D{i},{la:.7f},{lo:.7f},5")
    (run / "gps.csv").write_text("\n".join(fixes) + "\n")
    (run / "truth_zones.csv").write_text("t,visitors\n" + "\n".join(f"{t},100" for t in range(DURATION)) + "\n")
    (run / "zones_m.json").write_text(json.dumps({
        "origin": {"lat": LAT0, "lon": LON0, "bearing_deg": 0},
        "zones": {"front": {"polygon_m": [[-10, -10], [10, -10], [10, -1], [-10, -1]]},
                  "bar1": {"polygon_m": [[20, -10], [30, -10], [30, -4], [20, -4]]},
                  "bar2": {"polygon_m": [[40, -10], [50, -10], [50, -4], [40, -4]]}}}))
    (run / "scenario_resolved.json").write_text(json.dumps({
        "duration_s": DURATION,
        "sensors": {"payments": {"bars": {"bar1": {"terminals": ["B1-1"]}, "bar2": {"terminals": ["B2-1", "B2-2"]}}}}}))
    return run


def make_cfg(run, **over):
    cfg = {"run": str(run), "zone_map": {"front": "main_front", "bar1": "bar_sud", "bar2": "bar_nord"},
           "terminal_map": {"B1-1": "S1", "B2-1": "N1", "B2-2": "N2"}, "people_scale": 2.0,
           "estimators": {"gps": {"window_s": 60, "max_accuracy_m": 40, "assign": "point", "expansion": "site_total"},
                          "payments": {"rule": "gap", "idle_gap_s": 45, "window_s": 120}}, "note": "test"}
    cfg.update(over)
    return cfg


@pytest.fixture
def rig(tmp_path):
    clock = SimClock()
    world = World.from_config(CONFIG_PATH, random.Random(0), n_sim_fans=60)
    replay = SensorReplay(make_cfg(write_run(tmp_path)), world, clock, root=tmp_path)
    assert replay.available, replay.reason
    feed = ReplayTapFeed(world, clock, random.Random(1), replay)
    return clock, world, replay, feed


def step(clock, feed, seconds):
    clock.advance(seconds)
    return feed.tick()


def test_idle_flips_after_gap_and_event_once(rig):
    clock, _w, replay, feed = rig
    events, idle_at = [], None
    for _ in range(DURATION - 1):
        events += step(clock, feed, 1)
        if idle_at is None and feed.is_idle("bar_nord"):
            idle_at = replay.t_run
        assert not feed.is_idle("bar_sud")                 # pays every 5 s
    assert idle_at == 49                                   # last payment at 4 s + idle_gap_s 45
    idles = [e for e in events if e["type"] == "bar_idle" and e["zone_id"] in ("bar_nord", "bar_sud")]
    assert [(e["zone_id"], e["source"], e["simulated"]) for e in idles] == [("bar_nord", "replay", True)]
    taps = [e for e in events if e["type"] == "tap" and e.get("source") == "replay"]
    assert {e["terminal_id"] for e in taps if e["zone_id"] == "bar_nord"} == {"N1", "N2"}
    assert {e["terminal_id"] for e in taps if e["zone_id"] == "bar_sud"} == {"S1"}
    assert all(e["simulated"] and e["amount"] > 0 for e in taps)


def test_rate_counts_payments(rig):
    clock, _w, _r, feed = rig
    step(clock, feed, 20)
    assert feed.rate("bar_nord") == pytest.approx(60 * 2 / 20)     # 2 payments in the first 20 s
    assert feed.rate("bar_sud") == pytest.approx(60 * 4 / 20)      # 5, 10, 15, 20


def test_unmapped_zones_stay_poisson(rig):
    clock, _w, _r, feed = rig
    events = []
    for _ in range(30):
        events += step(clock, feed, 2)
    food = [e for e in events if e["zone_id"] == "food_court" and e["type"] == "tap"]
    assert food and all("source" not in e for e in food)
    assert feed.source("food_court") == "simulated" and feed.source("bar_nord") == "replay"
    assert feed.rate("food_court") > 0 and not feed.is_idle("main_front")


def test_gps_estimate_per_zone_uses_site_total(rig):
    clock, _w, replay, feed = rig
    step(clock, feed, 10)
    g = replay.gps_state()
    assert g["available"] and g["simulated"] and g["run"] == "run" and g["t_run"] == 10 and g["duration_s"] == DURATION
    by = {a["zone_id"]: a for a in g["areas"]}
    assert g["active_phones"] == 5
    # 5 active phones, 100 people on site -> 20 people per phone, then x people_scale 2
    assert by["main_front"]["people"] == 3 * 20 * 2 and by["main_front"]["phones"] == 3.0
    assert by["bar_sud"]["people"] == 2 * 20 * 2
    assert by["bar_nord"]["people"] == 0
    assert replay.gps_people("main_front") == 120 and replay.gps_people("food_court") is None


def test_loop_wrap_resets(rig):
    clock, _w, replay, feed = rig
    events = []
    for _ in range(2 * DURATION - 1):
        events += step(clock, feed, 1)
    # inside the 2nd cycle at t_run 99: idle was announced once per cycle
    assert [e["zone_id"] for e in events if e["type"] == "bar_idle" and e.get("source") == "replay"] == ["bar_nord"] * 2
    step(clock, feed, 6)                                   # clock 205 -> t_run 5
    assert replay.t_run == 5
    assert replay.bar_activity.count == {"bar1": 1, "bar2": 2}
    assert not feed.is_idle("bar_nord")


def test_epoch_change_resets(rig):
    clock, world, replay, feed = rig
    step(clock, feed, 60)
    assert feed.is_idle("bar_nord") and replay.t_run == 60
    world.epoch += 1
    step(clock, feed, 3)
    assert replay.t_run == 0                               # the replay restarts at the tick that sees the new epoch
    step(clock, feed, 3)
    assert replay.t_run == 3
    assert not feed.is_idle("bar_nord")
    step(clock, feed, 2)
    assert replay.bar_activity.count["bar2"] == 2 and replay.gps_state()["active_phones"] == 5


def test_missing_run_folder_is_unavailable(tmp_path):
    clock = SimClock()
    world = World.from_config(CONFIG_PATH, random.Random(0), n_sim_fans=20)
    replay = SensorReplay(make_cfg(tmp_path / "nope"), world, clock, root=tmp_path)
    assert not replay.available and "run folder missing" in replay.reason
    assert replay.gps_state()["available"] is False
    feed = ReplayTapFeed(world, clock, random.Random(1), replay)    # plain Poisson feed then
    clock.advance(5)
    assert all("source" not in e for e in feed.tick()) and feed.source("bar_nord") == "simulated"


def test_missing_run_without_node_explains(tmp_path, monkeypatch):
    scenario = tmp_path / "s.json"
    scenario.write_text("{}")
    monkeypatch.setattr("app.sim.replay.shutil.which", lambda _n: None)
    world = World.from_config(CONFIG_PATH, random.Random(0), n_sim_fans=20)
    replay = SensorReplay(make_cfg(tmp_path / "nope", scenario=str(scenario)), world, SimClock(), root=tmp_path)
    assert not replay.available and "node is not on PATH" in replay.reason


def _client(tmp_path, **kw):
    app = server.create_app(fake=False, start_loop=False, use_camera=False, tokens=(JOIN, ORG),
                            upload_dir=tmp_path / "uploads", **kw)
    c = TestClient(app)
    c.cookies.set(server.COOKIE, ORG)
    return app, c


def test_app_builds_without_run_folder(tmp_path):
    cfgp = tmp_path / "sensors.json"
    cfgp.write_text(json.dumps(make_cfg(tmp_path / "nope")))
    app, c = _client(tmp_path, sensors=str(cfgp))
    app.state.tick_now()
    p = c.get("/api/snapshot").json()
    assert p["gps"]["available"] is False and "run folder missing" in p["gps"]["reason"]
    assert all(t["source"] == "simulated" for t in p["taps"])


def test_app_with_sensors_config(tmp_path):
    cfgp = tmp_path / "sensors.json"
    cfgp.write_text(json.dumps(make_cfg(write_run(tmp_path))))
    app, c = _client(tmp_path, sensors=str(cfgp))
    app.state.tick_now()
    p = c.get("/api/snapshot").json()
    assert p["gps"]["available"] is True and p["gps"]["simulated"] is True
    zones = {z["id"]: z for z in p["zones"]}
    for zid in ("main_front", "bar_sud", "bar_nord"):
        assert isinstance(zones[zid]["gps_estimate"], int)
    assert zones["food_court"]["gps_estimate"] is None
    src = {t["zone_id"]: t["source"] for t in p["taps"]}
    assert src["bar_nord"] == "replay" and src["bar_sud"] == "replay" and src["food_court"] == "simulated"


def test_default_app_has_no_gps(tmp_path):
    app, c = _client(tmp_path)
    app.state.tick_now()
    p = c.get("/api/snapshot").json()
    assert p["gps"]["available"] is False
    assert all(z["gps_estimate"] is None for z in p["zones"])
    assert all(t["source"] == "simulated" for t in p["taps"])
