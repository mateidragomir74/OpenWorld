"""The app side of the festival feed (docs/FEED.md): app/feed.py, its routes, occupancy rule and density inputs. Offline, seeded."""
from __future__ import annotations

import json
import random
import time

import pytest
from fastapi.testclient import TestClient

from app import server
from app.core.clock import SimClock
from app.core.world import World
from app.feed import FeedTapFeed, FestivalFeed
from app.quests.drafting import TemplateDrafter
from app.quests.engine import QuestEngine
from app.sim.crowd import CrowdSim, Scenario
from app.sim.taps import TapFeed
from app.ui_state import load_config
from tests.conftest import BP_CONFIG_PATH

JOIN, ORG = "join-token-test", "org-token-test-1234"
FRONT = [[0.37, 0.43], [0.63, 0.43], [0.6, 0.27], [0.4, 0.27]]


class Env:
    """World + engine + feed on the Beach, Please! site, with injectable simulated and real time."""

    def __init__(self, seed=5, n_fans=300, spy=None):
        self.cfg = load_config(BP_CONFIG_PATH)
        rng = random.Random(seed)
        self.clock, self.mono_t = SimClock(), [1000.0]
        self.world = World.from_config(self.cfg, random.Random(rng.random()), n_sim_fans=n_fans)
        fc = self.cfg["feed"]
        bars = {z for z in fc["zone_map"].values() if self.world.zones[z].kind == "bar"}
        self.taps = FeedTapFeed(self.world, self.clock, random.Random(rng.random()), bars)
        self.drafter = spy or TemplateDrafter()
        self.engine = QuestEngine(self.world, self.clock, random.Random(rng.random()), self.drafter, self.taps)
        self.feed = FestivalFeed(self.world, self.engine, self.taps, self.clock, random.Random(rng.random()), fc, mono=lambda: self.mono_t[0])
        self.taps.feed = self.feed
        self.crowd = CrowdSim(self.world, self.engine, self.clock, random.Random(rng.random()))
        self.scenario = Scenario(self.world, self.clock, random.Random(rng.random()))
        self.seq = 0
        self.session = "s1"

    def step(self, dt=15.0, real=1.5, keep=True):
        self.clock.advance(dt)
        self.mono_t[0] += real
        if keep and self.feed._last_tick is not None:      # the simulator keeps ticking: the feed stays live
            self.feed._last_tick = self.mono_t[0]
        self.feed.update()
        self.scenario.tick()
        self.taps.tick()
        self.crowd.tick()
        self.engine.tick()
        self.sum_delta_ok()

    def sum_delta_ok(self):
        assert sum(z.delta for z in self.world.zones.values()) == 0

    def tick(self, **body):
        self.seq += 1
        status, reply = self.feed.handle_tick({"session": self.session, "seq": self.seq, "simulated": True, **body})
        assert status == 200, reply
        return reply

    def crowd_front(self, n=300, receiver="R_front"):
        """n people in parties of 1..5 (party id = 100 + index); returns {pid: party}."""
        party, pid, size, k = {}, 1, 1, 0
        while pid <= n:
            k += 1
            for _ in range(size):
                if pid <= n:
                    party[pid] = 100 + k
                    pid += 1
            size = size % 5 + 1
        self.tick(beacons=[[p, receiver, -60, q] for p, q in party.items()])
        return party

    def draft_and_approve(self, slots=None):
        self.scenario.apply("surge_main")
        for _ in range(4):
            self.step()
        q = next(q for q in self.world.quests.values() if q.status == "draft" and q.kind == "go")
        assert self.engine.approve(q.id, {"slots": slots} if slots else None)["ok"]
        return q


# ------------------------------------------------------------- tick validation
def test_tick_validation_caps_and_junk_rows():
    e = Env()
    assert e.feed.handle_tick([1, 2])[0] == 400
    assert e.feed.handle_tick({"session": "x", "beacons": [[1, "R_front"]] * 2001})[0] == 413
    assert e.feed.handle_tick({"session": "x", "payments": [{}] * 201})[0] == 413
    assert e.feed.handle_tick({"session": "x", "accept": [{}] * 501})[0] == 413
    junk = [[True, "R_front"], [1, "R_nowhere"], "x", [2], [3, 7], [-1, "R_front"], [4, "R_front", -60, "a"], [5, "R_field", -80, 9]]
    reply = e.tick(beacons=junk, payments=[{"terminal": "ZZ", "amount": 5}, "x", {"terminal": "B1-1", "amount": "no"}],
                   accept=["x", {"quest": 5}, {"quest": "q9", "pids": [1]}], arrived=[{"quest": "q9", "pid": 1}, 3], gone=[None])
    assert reply["ok"] and reply["offers"] == [] and reply["closed"] == []
    assert sorted(e.world.fans[f].party for f in e.world.fans if f.startswith("b") and e.world.fans[f].party) == [9]
    assert {f for f in e.world.fans if f.startswith("b")} == {"b4", "b5"}
    assert e.world.fans["b5"].zone_id == "" and e.world.fans["b4"].zone_id == "main_front"   # R_field: on the field, no zone
    e.sum_delta_ok()


def test_session_reset_drops_beacon_fans_but_not_the_world():
    e = Env()
    e.crowd_front(40)
    assert e.world.beacon_counts()["main_front"] == 40
    n_fans = len(e.world.fans)
    e.session = "s2"
    status, rep = e.feed.handle_tick({"session": "s2", "seq": 1, "beacons": [[1, "R_back", -50, 1]]})
    assert status == 409 and rep["error"] == "feed_busy"     # one festival at a time while the first page is live
    assert e.world.beacon_counts()["main_front"] == 40
    e.mono_t[0] += 7                                          # the first page went quiet: the new one takes over
    status, rep = e.feed.handle_tick({"session": "s2", "seq": 1, "beacons": [[1, "R_back", -50, 1]]})
    assert status == 200 and rep["commands"] and rep["commands"][0]["name"] == "calm"
    assert e.world.beacon_counts()["main_front"] == 0 and e.world.beacon_counts()["main_back"] == 1
    assert len(e.world.fans) == n_fans - 40 + 1
    assert e.world.zones["main_front"].base == 900          # the world itself was not reset


def test_beacons_place_without_delta_and_expire():
    e = Env()
    party = e.crowd_front(30)
    assert all(z.delta == 0 for z in e.world.zones.values())
    e.tick(beacons=[[1, "R_bar1", -60, party[1]], [2, "R_field", -70, party[2]]])
    assert e.world.fans["b1"].zone_id == "bar_vip" and e.world.fans["b2"].zone_id == ""
    assert e.world.beacon_counts()["bar_vip"] == 1 and e.world.fans_in("main_front").count("b1") == 0
    e.mono_t[0] += 61
    e.feed.update()
    assert not [f for f in e.world.fans if f.startswith("b")]            # nobody heard for 60 s: all removed
    e.sum_delta_ok()


# ------------------------------------------------------------- live vs stale
def test_live_switches_who_answers():
    e = Env()
    e.crowd_front(300)
    assert e.feed.live
    q = e.draft_and_approve()
    for _ in range(4):
        e.step()
    kinds = {e.world.fans[f].kind for f in q.offered_to}
    assert kinds == {"beacon"}                                            # live: only the feed's people are offered
    e.mono_t[0] += 30                                                     # stale
    e.step(keep=False)
    assert not e.feed.live and not e.world.feed_live
    q2 = e.world.quests[q.id]
    q2.offer_order.clear()
    q2.offered_to.clear()
    for _ in range(4):
        e.step(keep=False)
    assert {e.world.fans[f].kind for f in q2.offered_to} == {"sim"}      # stale: the app's own fans again


def test_whole_party_offers_and_all_or_nothing_accept_and_arrival_charges_reward():
    e = Env()
    party = e.crowd_front(300)
    q = e.draft_and_approve(slots=40)
    e.step()
    reply = e.tick()
    offers = [o for o in reply["offers"] if o["quest"] == q.id]
    assert len(offers) == 1 and offers[0]["from"] == "back" or offers[0]["from"] == "front"
    assert offers[0]["to"] in ("bar1", "bar2", "side") and offers[0]["pids"]
    offered = set(offers[0]["pids"])
    for pid in offered:                                                    # a party is offered whole
        assert {p for p, g in party.items() if g == party[pid]} <= offered
    assert e.tick()["offers"] == []                                        # never repeated
    by_party = {}
    for pid in offered:
        by_party.setdefault(party[pid], []).append(pid)
    q.slots = 6                                                            # 6 slots - 3 kept for phones = 3 usable
    big = next(p for p in by_party.values() if len(p) in (4, 5))
    small = next(p for p in by_party.values() if len(p) in (2, 3))
    r = e.tick(accept=[{"quest": q.id, "party": party[big[0]], "pids": big}])
    assert r["accepted"] == [] and r["refused"] == [{"quest": q.id, "pids": big, "reason": "full"}]
    assert not q.accepted
    r = e.tick(accept=[{"quest": q.id, "party": party[small[0]], "pids": small}])
    assert r["accepted"] == [{"quest": q.id, "pids": small}] and len(q.accepted) == 2
    again = e.tick(accept=[{"quest": q.id, "party": party[small[0]], "pids": small}])
    assert again["refused"][0]["reason"] in ("full", "already", "busy")
    spent0 = q.spent
    e.tick(arrived=[{"quest": q.id, "pid": small[0]}])
    fan = e.world.fans[f"b{small[0]}"]
    assert fan.zone_id == q.dest_zone and len(q.completed) == 1 and q.spent > spent0
    e.sum_delta_ok()
    e.tick(gone=[{"quest": q.id, "pid": small[1]}])                        # nothing to do, nothing breaks
    e.mono_t[0] += 1
    assert len(q.accepted) == 2


def test_closed_is_reported_once():
    e = Env()
    e.crowd_front(300)
    q = e.draft_and_approve()
    e.step()
    assert e.tick()["offers"]
    assert e.tick()["closed"] == []
    e.clock.advance(q.offer_window_s + 10)
    e.engine.tick()
    assert q.status == "closed"
    assert e.tick()["closed"] == [q.id]
    assert e.tick()["closed"] == []


# ------------------------------------------------------------------ payments
def test_feed_taps_rate_and_idle():
    e = Env()
    e.tick()
    events = []
    for _ in range(12):
        e.tick(payments=[{"terminal": "B1-2", "bar": "bar1", "amount": 24, "pid": 1}] * 3)
        e.clock.advance(10)
        events += e.taps.tick()
    taps = [x for x in events if x["type"] == "tap" and x.get("source") == "feed"]
    assert taps and all(x["zone_id"] == "bar_vip" and x["terminal_id"] == "V2" and x["simulated"] for x in taps)
    assert e.taps.source("bar_vip") == "feed" and e.taps.source("arena") == "simulated"
    assert 10 < e.taps.rate("bar_vip") < 80
    assert not e.taps.is_idle("bar_vip")
    e.clock.advance(e.taps.idle_gap_s + 1)
    assert e.taps.is_idle("bar_12") and e.taps.is_idle("bar_vip")
    e.mono_t[0] += 30                                                      # stale: plain TapFeed again
    assert e.taps.source("bar_vip") == "simulated"
    assert e.taps.is_idle("bar_vip") == TapFeed.is_idle(e.taps, "bar_vip")
    assert e.taps.rate("bar_vip") == TapFeed.rate(e.taps, "bar_vip")


# --------------------------------------------------------------- occupancy
def test_measured_zone_ignores_quest_moves_while_live_and_reverts_when_stale():
    e = Env()
    e.crowd_front(300)
    q = e.draft_and_approve()
    e.step()
    pids = [o for o in e.tick()["offers"] if o["quest"] == q.id][0]["pids"]
    party = e.world.fans[f"b{pids[0]}"].party
    mates = [int(f[1:]) for f, fan in e.world.fans.items() if fan.kind == "beacon" and fan.party == party and f"b{pids[0]}" != f]
    members = [pids[0]] + [m for m in mates if m in pids]
    assert e.tick(accept=[{"quest": q.id, "party": party, "pids": members}])["accepted"]
    for p in members:
        e.tick(arrived=[{"quest": q.id, "pid": p}])
    assert e.world.zones["main_front"].delta == -len(members) or e.world.zones["main_front"].delta < 0
    cam = {"main_front": 1700.0, "main_back": 900.0}
    e.feed.enforce(cam, {"main_front", "main_back"}, e.scenario)
    assert e.world.occupancy("main_front") == 1700 and e.world.occupancy("main_back") == 900
    assert e.world.occupancy("bar_12") == e.world.beacon_counts()["bar_12"]      # bars: the wristband count
    e.sum_delta_ok()
    e.mono_t[0] += 30
    e.feed.enforce(cam, set(), e.scenario)
    assert e.world.zones["main_front"].base == pytest.approx(e.scenario.value("main_front"))


# ------------------------------------------------------------------- drafting
def test_options_carry_inputs_and_the_reason_names_the_density():
    seen = []

    class Spy(TemplateDrafter):
        def draft(self, options):
            seen.append(options)
            return super().draft(options)

    e = Env(spy=Spy())
    e.engine.sensor_hook = lambda: e.feed.inputs({"main_front": 1700}, {"main_front"})
    e.crowd_front(300)
    e.tick(payments=[{"terminal": "B1-2", "amount": 24}])
    q = e.draft_and_approve()
    opts = next(o for o in seen if o["trigger"]["kind"] == "go")
    rows = {d["zone_id"]: d for d in opts["inputs"]}
    assert set(rows) == set(e.world.zones)
    assert rows["main_front"]["per_m2"] is not None and rows["main_front"]["source"] == "camera"
    assert rows["bar_12"]["source"] == "feed" and rows["bar_12"]["taps_per_min"] is not None and rows["bar_12"]["beacon"] == 0
    assert "people/m²" in q.reason and "taps/min" in q.reason and len(q.reason) <= 120
    assert e.world.zones[q.dest_zone].kind == "bar"


def test_default_site_options_keep_the_old_reason():
    from tests.conftest import build_env
    e = build_env(seed=1, n_fans=200)
    e.scenario.apply("surge_main")
    for _ in range(4):
        e.step(15.0)
    q = next(q for q in e.world.quests.values() if q.kind == "go")
    assert q.reason.startswith("Closest place with room")


# --------------------------------------------------------------------- routes
class FakeCounter:
    def __init__(self, source, areas, **kw):
        assert source == "push" and {"front", "back"} <= set(areas)
        self.t = None

    def start(self): pass
    def stop(self): pass

    def push(self, b):
        if not b.startswith(b"\xff\xd8"):
            return False
        self.t = time.monotonic()
        return True

    def latest(self):
        return {"counts": {"front": 1700, "back": 900}, "total": 2600, "fps": 2.0, "t": 0.0,
                "age_s": None if self.t is None else time.monotonic() - self.t}

    def jpeg(self):
        return b"\xff\xd8x"


def make(tmp_path, **kw):
    app = server.create_app(start_loop=False, use_camera=False, tokens=(JOIN, ORG), upload_dir=tmp_path / "uploads", **kw)
    c = TestClient(app)
    c.cookies.set(server.COOKIE, ORG)
    return app, c


def test_routes_on_the_feed_site(tmp_path, monkeypatch):
    import app.sensing.counter as counter_mod
    cam = tmp_path / "camera.json"
    cam.write_text(json.dumps({"source": "push", "areas": {"front": FRONT, "back": FRONT}}))
    monkeypatch.setenv("CAMERA_CONFIG", str(cam))
    monkeypatch.setattr(counter_mod, "ZoneCounter", FakeCounter)
    app, c = make(tmp_path, site="beachplease")
    jpg = b"\xff\xd8\xff" + b"0" * 100
    anon = TestClient(app)
    assert anon.post("/api/feed/frame", content=jpg, headers={"content-type": "image/jpeg"}).status_code == 401
    assert anon.post("/api/feed/tick", json={}).status_code == 401
    assert c.post("/api/feed/frame", content=jpg, headers={"content-type": "text/plain"}).status_code == 415
    assert c.post("/api/feed/frame", content=b"\xff\xd8" + b"0" * (2 * 1024 * 1024),
                  headers={"content-type": "image/jpeg"}).status_code == 413
    assert app.state.camera.counter is None                                 # nothing was started by the refused frames
    assert c.post("/api/feed/frame", content=b"not a jpeg", headers={"content-type": "image/jpeg"}).status_code == 422
    r = c.post("/api/feed/frame", content=jpg, headers={"content-type": "image/jpeg"})
    assert r.status_code == 200 and r.json() == {"ok": True} and app.state.camera.counter is not None
    assert c.post("/api/feed/tick", content=b"{nope").status_code == 400
    assert c.post("/api/feed/tick", json={"session": "a", "beacons": [[1, "R_front"]] * 2001}).status_code == 413
    body = {"session": "a", "seq": 1, "t": 1.0, "simulated": True,
            "beacons": [[i, "R_bar2", -60, 1] for i in range(1, 6)] + [[10, "R_front", -60, 2]],
            "payments": [{"terminal": "B1-1", "bar": "bar1", "amount": 24, "pid": 1}]}
    r = c.post("/api/feed/tick", json=body)
    assert r.status_code == 200 and r.json()["ok"] and r.json()["seq"] == 1
    app.state.tick_now()
    s = c.get("/api/snapshot").json()
    assert s["mode"] == "real" and s["feed"]["live"] is True and s["feed"]["available"] and s["feed"]["people"] == 6
    z = {z["id"]: z for z in s["zones"]}
    assert z["bar_12"]["beacon_estimate"] == 5 and z["bar_12"]["occupancy"] == 5 and z["arena"]["beacon_estimate"] is None
    assert z["main_front"]["occupancy"] == 1700 and z["main_front"]["source"] == "camera"      # the camera count, no quest moves
    assert s["camera"]["available"] and {a["key"] for a in s["camera"]["areas"]} == {"front", "back"}
    assert {a["zone_id"] for a in s["feed"]["areas"]} == {"main_front", "main_back", "bar_vip", "bar_12"}
    assert {b["zone_id"]: b["source"] for b in s["feed"]["bars"]} == {"bar_vip": "feed", "bar_12": "feed"}
    assert app.state.camera.counter.jpeg()                                   # what /camera.mjpg streams (an endless stream: not fetched here)


def test_frame_without_calibration_or_push_support_is_a_clear_503(tmp_path, monkeypatch):
    monkeypatch.setenv("CAMERA_CONFIG", str(tmp_path / "missing.json"))
    app, c = make(tmp_path, site="beachplease")
    r = c.post("/api/feed/frame", content=b"\xff\xd8", headers={"content-type": "image/jpeg"})
    assert r.status_code == 503 and r.json()["detail"] == "calibration file missing"
    assert c.post("/api/feed/tick", json={"session": "a"}).status_code == 200     # ticks work without a camera
    app.state.tick_now()
    assert c.get("/api/snapshot").json()["camera"]["available"] is False


def test_default_site_answers_409_and_changes_nothing(tmp_path):
    app, c = make(tmp_path)
    for path, kw in (("/api/feed/frame", {"content": b"\xff\xd8", "headers": {"content-type": "image/jpeg"}}),
                     ("/api/feed/tick", {"json": {"session": "a"}})):
        r = c.post(path, **kw)
        assert r.status_code == 409 and r.json()["error"] == "no_feed"
    app.state.tick_now()
    s = c.get("/api/snapshot").json()
    assert s["feed"] == {"available": False, "simulated": True}
    assert all(z["beacon_estimate"] is None for z in s["zones"])
    assert app.state.backend.feed is None
    _, fc = make(tmp_path / "f", fake=True)
    assert fc.get("/api/snapshot").json()["feed"] == {"available": False, "simulated": True}


def test_stale_camera_frames_fall_back_to_the_app_simulation(tmp_path, monkeypatch):
    import app.sensing.counter as counter_mod
    cam = tmp_path / "camera.json"
    cam.write_text(json.dumps({"source": "push", "areas": {"front": FRONT, "back": FRONT}}))
    monkeypatch.setenv("CAMERA_CONFIG", str(cam))
    monkeypatch.setattr(counter_mod, "ZoneCounter", FakeCounter)
    app, c = make(tmp_path, site="beachplease")
    assert c.post("/api/feed/frame", content=b"\xff\xd8", headers={"content-type": "image/jpeg"}).status_code == 200
    app.state.tick_now()
    z = {z["id"]: z for z in c.get("/api/snapshot").json()["zones"]}
    assert z["main_front"]["occupancy"] == 1700 and z["main_front"]["source"] == "camera"
    app.state.camera.counter.t -= 60                                        # the last frame is a minute old
    app.state.tick_now()
    s = c.get("/api/snapshot").json()
    z = {z["id"]: z for z in s["zones"]}
    assert s["camera"]["available"] is False and z["main_front"]["source"] == "simulated"
    assert z["main_front"]["occupancy"] == 900 and s["feed"]["live"] is False


def test_commands_calm_on_connect_and_surge_once():
    e = Env()
    status, rep = e.feed.handle_tick({"session": "s1", "seq": 1})
    assert status == 200 and [c["name"] for c in rep["commands"]] == ["calm"]      # a new page gets the calm crowd
    assert e.feed.command("surge") and not e.feed.command("no_such_setting")
    status, rep = e.feed.handle_tick({"session": "s1", "seq": 2})
    assert [c["name"] for c in rep["commands"]] == ["surge"] and rep["commands"][0]["set"]["front"] == 1800
    status, rep = e.feed.handle_tick({"session": "s1", "seq": 3})
    assert rep["commands"] == []                                                     # sent once
