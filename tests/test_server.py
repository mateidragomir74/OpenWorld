"""Server tests. Fake backend always; real engine flow is skipped if app.quests.engine is missing."""
from __future__ import annotations

import json
import shutil
import subprocess
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import server

JOIN, ORG = "join-token-test", "org-token-test-1234"


def make(tmp_path, **kw):
    app = server.create_app(fake=kw.pop("fake", True), start_loop=False, use_camera=False, tokens=(JOIN, ORG),
                            upload_dir=tmp_path / "uploads", **kw)
    return app, TestClient(app)


def org(client):
    client.cookies.set(server.COOKIE, ORG)
    return client


def tick(app, n=3):
    for _ in range(n):
        app.state.tick_now()


def join(client, tastes=("trap",)):
    r = client.post("/api/fan/join", json={"token": JOIN, "tastes": list(tastes)})
    assert r.status_code == 200, r.text
    return r.json()["sid"]


def approved_quest(app, client, pick=lambda q: q["source"]["id"] == "main_front" and q["proof"] == "tap"):
    org(client)
    client.post("/api/scenario/surge_main")
    tick(app)
    drafts = client.get("/api/snapshot").json()["quests"]["drafts"]
    q = next(q for q in drafts if pick(q))
    assert client.post(f"/api/quests/{q['id']}/approve").status_code == 200
    return q["id"]


# ---------------------------------------------------------------- auth
def test_open_organizer_needs_no_token(tmp_path):
    _, c = make(tmp_path, open_org=True)
    assert c.get("/").status_code == 200
    assert c.get("/api/snapshot").json()["zones"]
    assert c.post("/api/autopilot", json={"on": True}).status_code == 200
    with c.websocket_connect("/ws/organizer") as ws:
        assert ws.receive_json()["type"] == "snapshot"


@pytest.mark.parametrize("method,path", [
    ("get", "/"), ("get", "/artist"), ("get", "/sponsor/kolabri"), ("get", "/camera.mjpg"), ("get", "/qr.png"),
    ("get", "/api/snapshot"), ("get", "/api/artist/pack"), ("get", "/api/sponsor/kolabri"),
    ("post", "/api/quests/q1/approve"), ("post", "/api/quests/q1/reject"), ("post", "/api/autopilot"),
    ("post", "/api/scenario/reset"),
])
def test_organizer_routes_refuse_without_token(tmp_path, method, path):
    _, c = make(tmp_path)
    assert getattr(c, method)(path).status_code == 401
    assert getattr(c, method)(path + "?k=wrong").status_code == 401


def test_organizer_token_sets_cookie_and_hides_token(tmp_path):
    _, c = make(tmp_path)
    r = c.get(f"/?k={ORG}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert "HttpOnly" in r.headers["set-cookie"]
    assert c.get("/").status_code == 200            # cookie now present


def test_join_refuses_bad_token_and_fan_routes_need_session(tmp_path):
    _, c = make(tmp_path)
    assert c.post("/api/fan/join", json={"token": "nope", "tastes": ["pop"]}).status_code == 403
    assert c.get("/fan?j=nope").status_code == 403
    assert c.get(f"/fan?j={JOIN}").status_code == 200
    assert c.get("/api/fan/config?j=nope").status_code == 403
    for path in ("/api/fan/bogus/state",):
        assert c.get(path).status_code == 401
    assert c.post("/api/fan/bogus/accept/q1").status_code == 401
    assert c.post("/api/fan/bogus/complete/q1").status_code == 401
    assert c.post("/api/fan/bogus/clip/q1", files={"file": ("a.mp4", b"x", "video/mp4")}).status_code == 401
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/ws/fan/bogus") as ws:
            ws.receive_text()


def test_assets_have_no_traversal_or_listing(tmp_path):
    _, c = make(tmp_path)
    assert c.get("/assets/").status_code in (404, 405)
    assert c.get("/assets/..%2fserver.py").status_code == 404
    assert c.get("/assets/common.js").status_code == 200


def test_sim_view_is_organizer_only_and_allow_listed(tmp_path):
    _, c = make(tmp_path)
    assert c.get("/sim/").status_code == 401
    org(c)
    r = c.get("/sim/")
    assert r.status_code == 200 and "Festival crowd simulator" in r.text
    assert c.get("/sim/src/applink.js").headers["content-type"].startswith("text/javascript")
    assert c.get("/sim/vendor/three.module.js").status_code == 200
    for bad in ("/sim/serve.py", "/sim/README.md", "/sim/bench/results_all.json", "/sim/src/../serve.py",
                "/sim/src/..%2fserve.py", "/sim/vendor/../../app/server.py", "/sim/tools/headless.mjs"):
        assert c.get(bad).status_code == 404, bad


# ---------------------------------------------------------------- websockets
def test_organizer_websocket_sends_snapshot_on_connect(tmp_path):
    _, c = make(tmp_path)
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/ws/organizer") as ws:
            ws.receive_text()
    with c.websocket_connect(f"/ws/organizer?k={ORG}") as ws:
        snap = ws.receive_json()
    assert snap["type"] == "snapshot" and snap["zones"] and "join_url" in snap and snap["join_url"].endswith(f"j={JOIN}")
    assert snap["camera"]["available"] is False


def test_fan_websocket_sends_state_on_connect(tmp_path):
    _, c = make(tmp_path)
    sid = join(c)
    with c.websocket_connect(f"/ws/fan/{sid}") as ws:
        msg = ws.receive_json()
    assert msg["type"] == "fan" and msg["fan"]["name"].startswith("Fan ")


# ---------------------------------------------------------------- fan flow
def test_full_fan_flow_fake(tmp_path):
    app, c = make(tmp_path)
    qid = approved_quest(app, c)
    sid = join(c, ["trap", "pop"])
    tick(app, 1)
    st = c.get(f"/api/fan/{sid}/state").json()
    assert [o["id"] for o in st["offers"]] == [qid]
    assert c.post(f"/api/fan/{sid}/accept/{qid}").status_code == 200
    st = c.get(f"/api/fan/{sid}/state").json()
    assert st["active"]["quest_id"] == qid and not st["offers"]
    assert c.post(f"/api/fan/{sid}/complete/{qid}").status_code == 200
    st = c.get(f"/api/fan/{sid}/state").json()
    assert st["last_result"]["reward_label"] and st["active"] is None and st["fan"]["completed_count"] == 1
    snap = c.get("/api/snapshot").json()
    assert snap["stats"]["people_moved"]["value"] >= 1 and snap["stats"]["people_moved"]["simulated"] is True


def test_join_reattaches_with_session_id_and_caps_tastes(tmp_path):
    _, c = make(tmp_path)
    r = c.post("/api/fan/join", json={"token": JOIN, "tastes": ["trap", "pop", "house", "bogus"]}).json()
    assert r["state"]["fan"]["tastes"] == ["trap", "pop"]
    again = c.post("/api/fan/join", json={"token": "ignored", "sid": r["sid"]}).json()
    assert again["sid"] == r["sid"] and again["state"]["fan"]["id"] == r["state"]["fan"]["id"]


def test_bad_token_rate_limit_but_reattach_is_free(tmp_path):
    _, c = make(tmp_path)
    sid = join(c)
    codes = [c.post("/api/fan/join", json={"token": "bad"}).status_code for _ in range(server.BAD_TOKEN_PER_MIN + 3)]
    assert codes[0] == 403 and codes[-1] == 429
    for _ in range(server.BAD_TOKEN_PER_MIN + 10):          # reloads of a joined phone are never limited
        assert c.post("/api/fan/join", json={"token": JOIN, "sid": sid}).status_code == 200


def test_fake_reset_keeps_joined_phones(tmp_path):
    app, c = make(tmp_path)
    org(c)
    qid = approved_quest(app, c)
    sid = join(c)
    tick(app, 1)
    assert c.post(f"/api/fan/{sid}/accept/{qid}").status_code == 200
    assert c.post("/api/scenario/reset").status_code == 200
    st = c.get(f"/api/fan/{sid}/state")
    assert st.status_code == 200 and st.json()["active"] is None and st.json()["fan"]["level"] == 1
    assert c.get("/api/snapshot").status_code == 200


def test_real_engine_flow(tmp_path):
    pytest.importorskip("app.quests.engine")
    pytest.importorskip("app.sim.crowd")
    app, c = make(tmp_path, fake=False)
    org(c)
    c.post("/api/scenario/surge_main")
    qid = None
    for _ in range(40):
        tick(app, 1)
        drafts = [q for q in c.get("/api/snapshot").json()["quests"]["drafts"] if q["source"]["id"] == "main_front" and q["proof"] == "tap"]
        if drafts:
            qid = drafts[0]["id"]
            break
        time.sleep(0.05)
    assert qid, "no draft after a surge"
    assert c.post(f"/api/quests/{qid}/approve").status_code == 200
    sid = join(c)
    tick(app, 2)
    offers = c.get(f"/api/fan/{sid}/state").json()["offers"]
    assert qid in [o["id"] for o in offers]
    assert c.post(f"/api/fan/{sid}/accept/{qid}").status_code == 200
    assert c.post(f"/api/fan/{sid}/complete/{qid}").status_code == 200
    assert c.get(f"/api/fan/{sid}/state").json()["last_result"]["reward_label"]


def real_draft(app, c):
    org(c)
    c.post("/api/scenario/surge_main")
    for _ in range(40):
        tick(app, 1)
        drafts = [q for q in c.get("/api/snapshot").json()["quests"]["drafts"] if q["source"]["id"] == "main_front" and q["proof"] == "tap"]
        if drafts:
            return drafts[0]["id"]
        time.sleep(0.05)
    raise AssertionError("no draft after a surge")


def test_real_engine_approve_with_edits(tmp_path):
    pytest.importorskip("app.quests.engine")
    app, c = make(tmp_path, fake=False)
    qid = real_draft(app, c)
    sid = join(c)
    r = c.post(f"/api/quests/{qid}/approve", json={"title": "Side deck, fewer people", "slots": 3, "tier_index": 0, "junk": 1})
    assert r.status_code == 200 and r.json()["ok"]
    tick(app, 2)
    snap = c.get("/api/snapshot").json()["quests"]
    q = next(x for x in snap["active"] if x["id"] == qid)
    assert q["title"] == "Side deck, fewer people" and q["slots"] <= 3
    assert not any(x["id"] == qid for x in snap["drafts"])
    offers = c.get(f"/api/fan/{sid}/state").json()["offers"]
    assert [o["title"] for o in offers if o["id"] == qid] == ["Side deck, fewer people"]
    with c.websocket_connect(f"/ws/fan/{sid}") as ws:
        msg = ws.receive_json()
    assert [o["title"] for o in msg["offers"] if o["id"] == qid] == ["Side deck, fewer people"]


@pytest.mark.parametrize("bad", [{"slots": "3"}, {"title": 5}, {"tier_index": 1.5}, {"body": ["x"]}, {"slots": True}, ["x"]])
def test_real_engine_approve_with_bad_edit_keeps_draft(tmp_path, bad):
    pytest.importorskip("app.quests.engine")
    app, c = make(tmp_path, fake=False)
    qid = real_draft(app, c)
    r = c.post(f"/api/quests/{qid}/approve", json=bad)
    assert r.status_code == 409 and r.json()["reason"] == "bad_edit"
    assert any(x["id"] == qid for x in c.get("/api/snapshot").json()["quests"]["drafts"])


def test_fake_backend_approve_with_edits(tmp_path):
    app, c = make(tmp_path)
    org(c)
    c.post("/api/scenario/surge_main")
    tick(app)
    qid = c.get("/api/snapshot").json()["quests"]["drafts"][0]["id"]
    assert c.post(f"/api/quests/{qid}/approve", json={"title": "New words"}).status_code == 200
    assert next(x for x in c.get("/api/snapshot").json()["quests"]["active"] if x["id"] == qid)["title"] == "New words"


# ---------------------------------------------------------------- uploads
def film_setup(tmp_path, **kw):
    app, c = make(tmp_path, **kw)
    org(c)
    c.post("/api/scenario/set_ends")
    tick(app)
    film = next(q for q in c.get("/api/snapshot").json()["quests"]["drafts"] if q["proof"] == "clip")
    assert c.post(f"/api/quests/{film['id']}/approve").status_code == 200
    sid = join(c)
    tick(app, 1)
    assert c.post(f"/api/fan/{sid}/accept/{film['id']}").status_code == 200
    return app, c, sid, film["id"]


def test_upload_refuses_non_video(tmp_path):
    _, c, sid, qid = film_setup(tmp_path)
    r = c.post(f"/api/fan/{sid}/clip/{qid}?consent=1", files={"file": ("a.txt", b"hello", "text/plain")})
    assert r.status_code == 415 and r.json()["error"] == "not_video"
    assert not list((tmp_path / "uploads").glob("*.part"))


def test_upload_refuses_oversize(tmp_path):
    _, c, sid, qid = film_setup(tmp_path, max_upload=1024)
    r = c.post(f"/api/fan/{sid}/clip/{qid}?consent=1", files={"file": ("a.mp4", b"\0" * 5000, "video/mp4")})
    assert r.status_code == 413 and r.json()["error"] == "too_large"
    r = c.post(f"/api/fan/{sid}/clip/{qid}?consent=1", content=b"\0" * 5000, headers={"content-type": "video/mp4"})
    assert r.status_code == 413
    assert not list((tmp_path / "uploads").glob("*.part"))


def test_upload_refuses_fake_video_and_needs_active_quest(tmp_path):
    app, c, sid, qid = film_setup(tmp_path)
    r = c.post(f"/api/fan/{sid}/clip/{qid}?consent=1", files={"file": ("a.mp4", b"not really a video" * 50, "video/mp4")})
    assert r.status_code == 422 and r.json()["error"] == "bad_video"
    r = c.post(f"/api/fan/{sid}/clip/nope", files={"file": ("a.mp4", b"x", "video/mp4")})
    assert r.status_code == 409 and r.json()["error"] == "no_active_quest"
    assert c.get(f"/api/fan/{sid}/state").json()["last_result"] is None   # nothing was completed


@pytest.mark.skipif(not server.find_ffprobe() or not shutil.which("ffmpeg"), reason="ffmpeg/ffprobe not installed")
def test_upload_accepts_real_video_and_completes(tmp_path):
    app, c, sid, qid = film_setup(tmp_path)
    clip = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=1:size=160x120:rate=10",
                    "-pix_fmt", "yuv420p", str(clip)], check=True)
    r = c.post(f"/api/fan/{sid}/clip/{qid}?consent=1", files={"file": ("c.mp4", clip.read_bytes(), "video/mp4")})
    assert r.status_code == 200, r.text
    clip_id = r.json()["clip_id"]
    st = c.get(f"/api/fan/{sid}/state").json()
    assert st["last_result"] and st["clip"]["clip_id"] == clip_id
    assert (tmp_path / "uploads" / "clips.json").exists()
    assert c.get("/api/snapshot").json()["stats"]["clips_received"]["value"] == 1
    # uploads are never served by raw path, and another session cannot fetch the edit
    assert c.get(f"/uploads/{clip_id}.mp4").status_code == 404
    other = join(c)
    assert c.get(f"/api/fan/{other}/edit/{clip_id}").status_code == 404


@pytest.mark.skipif(not server.find_ffprobe() or not shutil.which("ffmpeg"), reason="ffmpeg/ffprobe not installed")
def test_edit_hook_result_marks_clip_ready_and_is_served_only_to_owner(tmp_path):
    app, c, sid, qid = film_setup(tmp_path)
    edit = tmp_path / "edit.mp4"
    edit.write_bytes(b"fake-edit-bytes")
    app.state.process_clip = lambda clip_id, path, quest, fan: {"edit_path": str(edit), "message": "ok"}
    clip = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=1:size=160x120:rate=10",
                    "-pix_fmt", "yuv420p", str(clip)], check=True)
    with TestClient(app) as tc:                                   # runs the lifespan so background tasks live
        tc.cookies.set(server.COOKIE, ORG)
        r = tc.post(f"/api/fan/{sid}/clip/{qid}?consent=1", files={"file": ("c.mp4", clip.read_bytes(), "video/mp4")})
        assert r.status_code == 200
        for _ in range(40):
            st = tc.get(f"/api/fan/{sid}/state").json()
            if st["clip"]["status"] == "ready":
                break
            time.sleep(0.05)
        assert st["clip"]["status"] == "ready" and st["clip"]["edit_url"]
        assert tc.get(st["clip"]["edit_url"]).content == b"fake-edit-bytes"


def test_stale_organizer_cookie_does_not_block_a_fresh_link(tmp_path):
    _app, c = make(tmp_path)
    c.cookies.set(server.COOKIE, "left-over-from-an-earlier-run")
    assert c.get("/api/snapshot").status_code == 401
    assert c.get("/api/snapshot", params={"k": ORG}).status_code == 200


def test_headline_fill_compares_with_and_without_quest_moves(tmp_path):
    app, c = make(tmp_path, fake=False)
    org(c)
    src = c.get("/api/snapshot").json()["stats"]["source"]
    assert src["zone_id"] == "main_front" and src["moved_out"] == 0 and src["fill_without_quests"] == src["fill_now"]
    w = app.state.backend.world
    with app.state.lock:  # 200 people leave the front for the bar, as completed quests would move them
        w.zones["main_front"].delta -= 200
        w.zones["bar_nord"].delta += 200
    src = c.get("/api/snapshot").json()["stats"]["source"]
    assert src["moved_out"] == 200
    assert abs((src["fill_without_quests"] - src["fill_now"]) - 200 / w.zones["main_front"].capacity) <= 0.0011  # 5 points
    base = w.zones["main_front"].base
    with app.state.lock:  # the camera reading moves: both numbers move together, the gap stays
        w.zones["main_front"].base = base - 300
    again = c.get("/api/snapshot").json()["stats"]["source"]
    assert again["fill_without_quests"] < src["fill_without_quests"] and again["fill_now"] < src["fill_now"]
    assert abs((again["fill_without_quests"] - again["fill_now"]) - 0.05) <= 0.0011


# ---------------------------------------------------------------- phone test mode
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36"


def pm_events(path):
    f = path / "events.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


def wait_for(path, pred, secs=3.0):
    end = time.time() + secs
    while time.time() < end:
        hit = [e for e in pm_events(path) if pred(e)]
        if hit:
            return hit
        time.sleep(0.05)
    return []


def test_phone_test_join_logs_device_family_and_never_the_user_agent(tmp_path):
    pt = tmp_path / "pt"
    _, c = make(tmp_path, phone_test_dir=pt)
    for ua in (IPHONE, ANDROID):
        r = c.post("/api/fan/join", json={"token": JOIN, "tastes": ["pop"], "ready_ms": 850}, headers={"user-agent": ua})
        assert r.status_code == 200 and r.json()["pm"] is True
    joins = [e for e in pm_events(pt) if e["kind"] == "join"]
    assert sorted(e["device"] for e in joins) == ["android", "iphone"]
    assert all(e["server_ms"] >= 0 and e["ready_ms"] == 850 and len(e["sid"]) == 6 for e in joins)
    raw = (pt / "events.jsonl").read_text(encoding="utf-8")
    for needle in ("Mozilla", "AppleWebKit", "iPhone;", "Pixel", "127.0.0.1", "testclient"):
        assert needle not in raw
    sid_full = c.post("/api/fan/join", json={"token": JOIN, "tastes": ["pop"]}).json()["sid"]
    assert sid_full not in (pt / "events.jsonl").read_text(encoding="utf-8")


def test_phone_test_ack_of_a_probe_logs_push_latency_and_reconnects_are_counted(tmp_path):
    pt = tmp_path / "pt"
    app, _ = make(tmp_path, phone_test_dir=pt)
    with TestClient(app) as c:
        qid = approved_quest(app, c)
        sid = c.post("/api/fan/join", json={"token": JOIN, "tastes": ["trap", "pop"]}, headers={"user-agent": IPHONE}).json()["sid"]
        tick(app, 1)
        with c.websocket_connect(f"/ws/fan/{sid}", headers={"user-agent": IPHONE}) as ws:
            msg = ws.receive_json()
            assert [o["id"] for o in msg["offers"]] == [qid] and msg["probe"]
            ws.send_json({"type": "pm", "kind": "ack", "probe": msg["probe"], "shown": True})
            ws.send_json({"type": "pm", "kind": "visibility", "id": "a1", "state": "hidden", "ago_ms": 5, "junk": "x" * 50})
            ws.send_json({"type": "pm", "kind": "visibility", "id": "a1", "state": "hidden"})          # a resend: logged once
            pushes = wait_for(pt, lambda e: e["kind"] == "push")
            assert len(pushes) == 1 and pushes[0]["latency_ms"] >= 0 and pushes[0]["device"] == "iphone" and pushes[0]["shown"] is True
            ws.send_json({"type": "pm", "kind": "ack", "probe": msg["probe"], "shown": True})          # the same probe twice: ignored
            ws.send_json({"type": "pm", "kind": "bogus", "id": "z"})
        with c.websocket_connect(f"/ws/fan/{sid}") as ws:
            assert "probe" not in ws.receive_json()            # the offer was already pushed to this phone
        wait_for(pt, lambda e: e["kind"] == "ws_close" and e["n"] == 2)
    ev = pm_events(pt)
    assert [e["n"] for e in ev if e["kind"] == "ws_open"] == [1, 2]
    assert len([e for e in ev if e["kind"] == "ws_close"]) == 2
    assert len([e for e in ev if e["kind"] == "visibility"]) == 1 and "junk" not in json.dumps(ev)
    assert len([e for e in ev if e["kind"] == "push"]) == 1 and ev[0]["kind"] == "run_start"


def test_phone_test_off_writes_nothing_and_adds_no_messages(tmp_path):
    app, c = make(tmp_path)
    assert app.state.metrics.enabled is False
    qid = approved_quest(app, c)
    r = c.post("/api/fan/join", json={"token": JOIN, "tastes": ["trap", "pop"]}, headers={"user-agent": IPHONE})
    assert "pm" not in r.json()
    sid = r.json()["sid"]
    assert "pm" not in c.get(f"/api/fan/config?j={JOIN}").json()
    tick(app, 1)
    with c.websocket_connect(f"/ws/fan/{sid}") as ws:
        msg = ws.receive_json()
        assert msg["offers"] and "probe" not in msg
        ws.send_json({"type": "pm", "kind": "ack", "probe": "x"})
    assert not list(tmp_path.rglob("events.jsonl")) and not (tmp_path / "phone_test").exists()


def test_soundcheck_is_organizer_only_serves_ranges_and_logs_plays(tmp_path):
    pt, tracks = tmp_path / "pt", tmp_path / "tracks"
    tracks.mkdir()
    for n in ("nova_k_demo.wav", "miru_demo.wav", "ilea_demo.wav"):
        (tracks / n).write_bytes(b"RIFF" + bytes(range(256)) * 8)
    _, c = make(tmp_path, phone_test_dir=pt, tracks_dir=tracks)
    for method, path in (("get", "/soundcheck"), ("get", "/api/soundcheck/tracks"), ("get", "/api/soundcheck/audio/set_nova"),
                         ("post", "/api/soundcheck/event")):
        assert getattr(c, method)(path).status_code == 401
    org(c)
    assert c.get("/soundcheck").status_code == 200
    lst = c.get("/api/soundcheck/tracks").json()
    assert lst["enabled"] is True and [t["stem"] for t in lst["tracks"]] == ["nova_k_demo", "miru_demo", "ilea_demo"]
    assert all(t["available"] for t in lst["tracks"])
    r = c.get("/api/soundcheck/audio/set_nova", headers={"Range": "bytes=0-9"})
    assert r.status_code == 206 and len(r.content) == 10
    assert c.get("/api/soundcheck/audio/..%2Fserver.py").status_code == 404
    assert c.post("/api/soundcheck/event", json={"event": "play", "track": "../x"}).status_code == 400
    assert c.post("/api/soundcheck/event", json={"event": "play", "track": "nova_k_demo"}).json()["logged"] is True
    assert c.post("/api/soundcheck/event", json={"event": "stop", "track": "nova_k_demo"}).status_code == 200
    got = [(e["kind"], e["track"]) for e in pm_events(pt) if e["kind"].startswith("soundcheck")]
    assert got == [("soundcheck_play", "nova_k_demo"), ("soundcheck_stop", "nova_k_demo")]


@pytest.mark.skipif(not server.find_ffprobe() or not shutil.which("ffmpeg"), reason="ffmpeg/ffprobe not installed")
def test_phone_test_upload_and_edit_events(tmp_path):
    pt = tmp_path / "pt"
    app, c, sid, qid = film_setup(tmp_path, phone_test_dir=pt)
    app.state.process_clip = lambda clip_id, path, quest, fan: {"edit_path": path, "message": "ok"}
    clip = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=2:size=160x120:rate=10",
                    "-pix_fmt", "yuv420p", str(clip)], check=True)
    with TestClient(app) as tc:
        tc.cookies.set(server.COOKIE, ORG)
        assert tc.post("/api/soundcheck/event", json={"event": "play", "track": "nova_k_demo"}).status_code == 200
        r = tc.post(f"/api/fan/{sid}/clip/{qid}?consent=1", files={"file": ("c.mp4", clip.read_bytes(), "video/mp4")})
        assert r.status_code == 200, r.text
        up = wait_for(pt, lambda e: e["kind"] == "upload")[0]
        assert up["bytes"] == clip.stat().st_size and 1.5 < up["duration_s"] < 2.5 and up["server_ms"] >= 0 and up["soundcheck_track"] == "nova_k_demo"
        done = wait_for(pt, lambda e: e["kind"] == "edit_ready")[0]
        assert done["secs"] >= 0 and done["clip"] == up["clip"] and done["matched_track"] is None


# ------------------------------------------------------------------ consent (UGC social quests)
@pytest.mark.skipif(not server.find_ffprobe() or not shutil.which("ffmpeg"), reason="ffmpeg/ffprobe not installed")
def test_upload_without_consent_is_refused(tmp_path):
    app, c, sid, qid = film_setup(tmp_path)
    clip = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=1:size=160x120:rate=10",
                    "-pix_fmt", "yuv420p", str(clip)], check=True)
    upload_dir = tmp_path / "uploads"
    for url in (f"/api/fan/{sid}/clip/{qid}", f"/api/fan/{sid}/clip/{qid}?consent=0", f"/api/fan/{sid}/clip/{qid}?consent=true"):
        r = c.post(url, files={"file": ("c.mp4", clip.read_bytes(), "video/mp4")})
        assert r.status_code == 400 and r.json()["error"] == "consent_required" and r.json()["detail"]
    assert app.state.clips == {} and list(upload_dir.glob("*.mp4")) == [] and list(upload_dir.glob("*.part")) == []
    assert c.get(f"/api/fan/{sid}/state").json()["active"]["quest_id"] == qid          # quest still open for the fan
    r = c.post(f"/api/fan/{sid}/clip/{qid}?consent=1", files={"file": ("c.mp4", clip.read_bytes(), "video/mp4")})
    assert r.status_code == 200
    rec = app.state.clips[r.json()["clip_id"]]
    assert rec["consent"] is True and rec["consent_at"] > 0


def test_consent_is_checked_after_session_and_quest(tmp_path):
    _, c, sid, qid = film_setup(tmp_path)
    assert c.post("/api/fan/bogus/clip/q1", files={"file": ("a.mp4", b"x", "video/mp4")}).status_code == 401
    r = c.post(f"/api/fan/{sid}/clip/nope", files={"file": ("a.mp4", b"x", "video/mp4")})
    assert r.status_code == 409 and r.json()["error"] == "no_active_quest"


def test_social_api_needs_the_organizer_token(tmp_path):
    _, c = make(tmp_path)
    for m, u in (("get", "/api/social/state"), ("post", "/api/social/views"), ("get", "/social"), ("post", "/api/social/template/classic"),
                 ("post", "/api/social/clip/x"), ("get", "/api/social/variant/x/classic")):
        assert getattr(c, m)(u).status_code == 401, u


def test_social_state_on_an_app_without_clips(tmp_path):
    _, c = make(tmp_path)
    s = org(c).get("/api/social/state").json()
    assert s["clips"] == [] and s["sim_active"] is False and s["scorer"] == "local" and len(s["templates"]) == 11


def test_simulate_on_an_app_without_clips(tmp_path):
    _, c = make(tmp_path)
    org(c)
    r = c.post("/api/social/simulate").json()
    assert r["ok"] is True and r["added"] == 0
    assert c.get("/api/social/state").json()["sim_active"] is False
    assert c.post("/api/social/clear_sim").json() == {"ok": True, "removed": 0}
    assert TestClient(c.app).post("/api/social/simulate").status_code == 401


def test_social_page_keeps_the_token_like_artist(tmp_path):
    _, c = make(tmp_path)
    r = c.get(f"/social?k={ORG}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/social" and server.COOKIE in r.headers.get("set-cookie", "")
    assert TestClient(c.app).get("/social").status_code == 401
    page = c.get("/social")
    assert page.status_code == 200 and "social.js" in page.text and page.headers["cache-control"] == "no-store"
    assert c.get("/assets/social.js").status_code == 200 and c.get("/assets/social.css").status_code == 200


def test_snapshot_counts_clips_selected_for_social(tmp_path):
    app, c = make(tmp_path)
    s = org(c).get("/api/snapshot").json()
    assert s["stats"]["clips_social"] == {"value": 0, "simulated": False}
    app.state.clips["x"] = {"clip_id": "x", "sid": "s", "consent": True, "social": {"eligible": True, "reason": None}, "status": "ready"}
    app.state.clips["y"] = {"clip_id": "y", "sid": "s", "consent": True, "social": {"eligible": False, "reason": "no_artist"}, "status": "ready"}
    assert c.get("/api/snapshot").json()["stats"]["clips_social"]["value"] == 1
    assert 'href="/social"' in (server.WEB / "organizer.html").read_text(encoding="utf-8")
