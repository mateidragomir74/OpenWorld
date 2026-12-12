"""The Beach, Please! 2026 site: config sanity, roles, per-zone thresholds, and the quest loop on this ground. Offline, seeded."""
from __future__ import annotations

import importlib.util
import json

import pytest
from fastapi.testclient import TestClient

from app import server
from app.core.world import World
from app.ui_state import SITES, load_config, resolve_site
from tests.conftest import BP_CONFIG_PATH, CONFIG_PATH, ROOT, build_env
from tests.test_invariants import Checker

JOIN, ORG = "join-token-test", "org-token-test-1234"


@pytest.fixture(scope="module")
def cfg():
    return load_config(BP_CONFIG_PATH)


def make(tmp_path, **kw):
    app = server.create_app(start_loop=False, use_camera=False, tokens=(JOIN, ORG), upload_dir=tmp_path / "uploads", **kw)
    c = TestClient(app)
    c.cookies.set(server.COOKIE, ORG)
    return app, c


# ------------------------------------------------------------------ config
def test_config_loads_and_is_consistent(cfg):
    ids = {z["id"] for z in cfg["zones"]}
    assert cfg["festival"] == "Beach, Please! 2026"
    assert 7 <= len(ids) <= 8
    for a in ids:
        for b in ids - {a}:
            m = World(cfg, None).walk_minutes(a, b)
            assert 1 <= m < 99, (a, b, m)
    assert set(cfg["roles"].values()) <= ids
    assert {s["zone_id"] for s in cfg["sponsors"]} - {None} <= ids
    assert {s["zone_id"] for s in cfg["timetable"]} <= ids
    for z in cfg["zones"]:
        if z["kind"] in ("bar", "food", "sponsor"):
            assert z["terminals"], z["id"]
        assert z["start"] / z["capacity"] < 0.85      # nothing starts crowded
    feed = cfg["feed"]
    assert set(feed["zone_map"].values()) <= ids
    assert {z for z in feed["receivers"].values() if z} <= ids
    terminals = {t for z in cfg["zones"] for t in z["terminals"]}
    assert set(feed["terminal_map"].values()) <= terminals
    assert any(s.get("emerging") and s["zone_id"] == "arena" for s in cfg["timetable"])


def test_generator_output_equals_committed_json():
    spec = importlib.util.spec_from_file_location("make_beachplease", ROOT / "app" / "config" / "make_beachplease.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    committed = BP_CONFIG_PATH.read_bytes().decode("utf-8").replace("\r\n", "\n")
    assert mod.render(mod.build()) == committed


def test_resolve_site():
    assert resolve_site(None) == ("default", SITES["default"]) == resolve_site("") == resolve_site("Default")
    assert resolve_site("beachplease")[1] == BP_CONFIG_PATH
    with pytest.raises(ValueError, match="unknown site"):
        resolve_site("nowhere")
    with pytest.raises(ValueError):
        server.create_app(site="nowhere", use_camera=False, start_loop=False)


# ------------------------------------------------------------ quests on this ground
def test_surge_main_drafts_a_go_quest_that_completes_and_invariants_hold():
    e = build_env(seed=3, n_fans=600, config=BP_CONFIG_PATH)
    chk, problems = Checker(e), []
    e.scenario.apply("surge_main")
    assert e.world.fill("main_front") > 0.9
    ev = []
    for _ in range(6):
        ev = e.step(15.0)
    draft = next((q for q in e.world.quests.values() if q.status == "draft" and q.kind == "go"), None)
    assert draft is not None and draft.source_zone == "main_front"
    assert e.world.zones[draft.dest_zone].kind == "bar" and draft.dest_zone != "arena"
    assert e.engine.approve(draft.id)["ok"]
    for _ in range(120):                                  # a simulated half hour
        ev = e.step(15.0)
        problems += chk.check(ev)
    assert not problems, problems[:5]
    q = e.world.quests[draft.id]
    assert len(q.completed) > 0 and len(q.accepted) + len(q.released) >= len(q.completed)
    assert len(q.accepted) <= q.slots
    assert sum(z.delta for z in e.world.zones.values()) == 0


def test_bar_nord_idle_event_idles_the_roles_bar():
    e = build_env(seed=1, n_fans=300, config=BP_CONFIG_PATH)
    assert "bar_nord" not in e.world.zones
    e.scenario.apply("bar_nord_idle")
    for _ in range(12):
        e.step(15.0)
    assert e.taps.is_idle("bar_12")
    assert e.world.zones["bar_12"].base < 10


def test_set_ends_uses_the_main_role_zone():
    e = build_env(seed=1, n_fans=100, config=BP_CONFIG_PATH)
    e.clock.advance(60)
    assert e.scenario._current_main_set()["zone_id"] == "main_front"
    assert e.scenario.apply("set_ends")[0]["ok"]


def test_zone_crowded_override_changes_the_trigger():
    def drafts_at(cfg_dict, fill):
        e = build_env(seed=2, n_fans=300, config=cfg_dict)
        e.scenario.frozen = True
        e.world.set_base("main_front", fill * e.world.zones["main_front"].capacity)
        for _ in range(3):
            e.step(15.0, drift=False, use_crowd=False)
        return [q for q in e.world.quests.values() if q.source_zone == "main_front" and q.kind == "go"]

    plain = load_config(CONFIG_PATH)                      # thresholds.crowded = 0.85
    assert drafts_at(plain, 0.90)
    high = load_config(CONFIG_PATH)
    next(z for z in high["zones"] if z["id"] == "main_front")["crowded"] = 0.97
    assert not drafts_at(high, 0.90)
    low = load_config(CONFIG_PATH)
    next(z for z in low["zones"] if z["id"] == "main_back")["crowded"] = 0.5     # main_back starts at 0.64
    w = World.from_config(low, __import__("random").Random(0), n_sim_fans=10)
    assert w.crowded_at("main_back") == 0.5 and w.crowded_at("main_front") == 0.85
    assert w.cleared_at("main_back") == 0.75


# ------------------------------------------------------------------ server
def test_phone_fan_joins_the_join_role_zone(tmp_path):
    app, c = make(tmp_path, site="beachplease")
    fid = app.state.backend.add_fan(["trap"])
    assert app.state.backend.world.fans[fid].zone_id == "main_back"


def test_beachplease_snapshot(tmp_path):
    app, c = make(tmp_path, site="beachplease")
    app.state.tick_now()
    s = c.get("/api/snapshot").json()
    assert s["festival"] == "Beach, Please! 2026"
    assert 7 <= len(s["zones"]) <= 8
    assert s["roles"] == {"main": "main_front", "deck": "ultra_vip", "idle_bar": "bar_12", "join": "main_back"}
    front = next(z for z in s["zones"] if z["id"] == "main_front")
    assert front["per_m2"] == round(front["occupancy"] / 1840, 2)
    assert next(z for z in s["zones"] if z["id"] == "arena")["per_m2"] is not None
    assert next(z for z in s["zones"] if z["id"] == "bar_12")["per_m2"] is not None
    assert len(s["map"]["backdrop"]) > 5 and s["map"]["width"] > 900
    assert {b["kind"] for b in s["map"]["backdrop"]} <= {"outline", "building", "stage", "bar", "path"}
    assert app.state.backend.site == "beachplease"


def test_default_site_is_unchanged(tmp_path):
    app, c = make(tmp_path)
    app.state.tick_now()
    s = c.get("/api/snapshot").json()
    assert "backdrop" not in s["map"]
    assert [z["id"] for z in s["zones"]] == [z["id"] for z in load_config(CONFIG_PATH)["zones"]]
    assert s["festival"] == "Demo Festival"
    assert s["roles"] == {"main": "main_front", "deck": "side_deck", "idle_bar": "bar_nord", "join": "main_front"}
    assert all(z["per_m2"] is None for z in s["zones"])
    assert app.state.backend.site == "default"
    fake_app, fc = make(tmp_path / "f", fake=True, site="beachplease")     # --fake ignores the site
    assert fc.get("/api/snapshot").json()["festival"] == "Demo Festival"
