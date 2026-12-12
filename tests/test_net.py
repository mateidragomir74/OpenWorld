"""Network robustness: idempotent actions, safety message, heartbeats, service worker, clip store reload,
deferred full-quality upload. Fake backend; ffprobe is replaced where a test needs a "valid video"."""
from __future__ import annotations

import base64
import json

import pytest
from fastapi.testclient import TestClient

from app import server
from app.hd_upload import clean_meta, deadline_from
from app.net_routes import IdemCache, load_clips, settle_accept
from tests.test_server import JOIN, ORG, approved_quest, film_setup, join, make, org, tick

JPEG = b"\xff\xd8\xff\xe0" + b"\0" * 300


def ok_probe(monkeypatch, duration=12.0):
    monkeypatch.setattr(server, "probe_video", lambda p: {"ok": True, "duration": duration})


# ---------------------------------------------------------------- idempotency
def test_accept_with_the_same_key_twice_runs_once_and_answers_the_same(tmp_path):
    app, c = make(tmp_path)
    qid = approved_quest(app, c)
    sid = join(c)
    tick(app, 1)
    h = {"Idempotency-Key": "abcDEF123456"}
    a = c.post(f"/api/fan/{sid}/accept/{qid}", headers=h)
    b = c.post(f"/api/fan/{sid}/accept/{qid}", headers=h)
    assert a.status_code == b.status_code == 200 and a.json() == b.json()
    snap = c.get("/api/snapshot").json()
    assert sum(1 for q in snap["quests"]["active"] if q["id"] == qid) == 1
    assert c.get(f"/api/fan/{sid}/state").json()["active"]["quest_id"] == qid


def test_accept_resend_without_key_reports_done_not_error(tmp_path):
    app, c = make(tmp_path)
    qid = approved_quest(app, c)
    sid = join(c)
    tick(app, 1)
    assert c.post(f"/api/fan/{sid}/accept/{qid}").status_code == 200
    r = c.post(f"/api/fan/{sid}/accept/{qid}")
    assert r.status_code == 200 and r.json().get("duplicate") is True


def test_complete_with_the_same_key_twice_gives_one_reward(tmp_path):
    app, c = make(tmp_path)
    qid = approved_quest(app, c)
    sid = join(c)
    tick(app, 1)
    c.post(f"/api/fan/{sid}/accept/{qid}")
    h = {"Idempotency-Key": "tapTAP000111"}
    a = c.post(f"/api/fan/{sid}/complete/{qid}", headers=h)
    b = c.post(f"/api/fan/{sid}/complete/{qid}", headers=h)
    assert a.status_code == b.status_code == 200
    assert c.get(f"/api/fan/{sid}/state").json()["fan"]["completed_count"] == 1
    # a different key is a new action: the backend refuses it as before
    assert c.post(f"/api/fan/{sid}/complete/{qid}", headers={"Idempotency-Key": "tapTAP000222"}).status_code == 409


def test_idem_cache_ignores_bad_keys_and_is_bounded():
    box, calls = IdemCache(per_sid=3), []
    f = lambda: calls.append(1) or {"ok": True, "n": len(calls)}  # noqa: E731
    assert box.run("s", "short", f) is not box.run("s", "short", f)          # too short: not a key, runs each time
    assert box.run("s", "bad key!!!!", f)["n"] == 3
    first = box.run("s", "aaaaaaaa1", f)
    for k in ("bbbbbbbb1", "cccccccc1", "dddddddd1"):
        box.run("s", k, f)
    assert box.run("s", "aaaaaaaa1", f) is not first                          # pushed out by newer keys
    assert settle_accept({"ok": False, "reason": "busy"}, {"active": {"quest_id": "q1"}}, "q1")["ok"] is True
    assert settle_accept({"ok": False, "reason": "busy"}, {"active": {"quest_id": "q2"}}, "q1")["ok"] is False


# ---------------------------------------------------------------- safety, priorities, heartbeats
def test_safety_message_needs_the_organizer_and_reaches_every_phone_first(tmp_path):
    app, c = make(tmp_path)
    sid = join(c)
    assert c.post("/api/safety", json={"on": True, "text": "x"}).status_code == 401
    org(c)
    assert c.post("/api/safety", json={"on": True, "text": "  "}).status_code == 400
    assert c.post("/api/safety", json={"on": "yes"}).status_code == 400
    with c.websocket_connect(f"/ws/fan/{sid}") as ws:
        first = ws.receive_json()
        assert first["prio"] == "quest" and first["safety"]["on"] is False
        r = c.post("/api/safety", json={"on": True, "text": "Main stage front closed.\nUse the left exits."})
        assert r.status_code == 200 and r.json()["on"] is True
        msg = ws.receive_json()
        assert msg == {**msg, "type": "safety", "prio": "safety", "on": True, "text": "Main stage front closed. Use the left exits."}
    st = c.get(f"/api/fan/{sid}/state").json()
    assert st["prio"] == "safety" and st["safety"]["on"] is True
    assert c.get("/api/snapshot").json()["safety"]["on"] is True
    c.post("/api/safety", json={"on": False})
    assert c.get(f"/api/fan/{sid}/state").json()["safety"] == {"on": False, "text": ""}


def test_heartbeat_replaces_an_unchanged_state_and_a_change_goes_in_full(tmp_path):
    app, _ = make(tmp_path)
    with TestClient(app) as c:
        sid = join(c)
        with c.websocket_connect(f"/ws/fan/{sid}") as ws:
            assert ws.receive_json()["type"] == "fan"
            c.portal.call(app.state.broadcast)
            hb = ws.receive_json()
            assert hb["type"] == "hb" and hb["prio"] == "info"
            org(c)
            c.post("/api/scenario/surge_main")
            tick(app)
            d = next(q for q in c.get("/api/snapshot").json()["quests"]["drafts"] if q["source"]["id"] == "main_front")
            c.post(f"/api/quests/{d['id']}/approve")                       # broadcasts: the fan now has an offer
            msg = ws.receive_json()
            while msg["type"] != "fan":
                msg = ws.receive_json()
            assert [o["id"] for o in msg["offers"]] == [d["id"]]


def test_service_worker_is_served_at_the_root_and_has_a_kill_switch(tmp_path, monkeypatch):
    _, c = make(tmp_path)
    r = c.get("/sw.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert r.headers["service-worker-allowed"] == "/" and r.headers["cache-control"] == "no-store"
    assert "networkFirst" in r.text and "/api/" not in r.text.split("function keyOf")[1].split("}")[0]
    monkeypatch.setenv("SW_KILL", "1")
    assert "unregister" in c.get("/sw.js").text


# ---------------------------------------------------------------- clip store
def test_clips_json_is_read_back_at_start(tmp_path):
    up = tmp_path / "uploads"
    up.mkdir()
    rows = [{"clip_id": "a" * 32, "fan_id": "p1", "fan_name": "Fan 27", "quest_id": "q1", "set_id": None, "status": "ready",
             "edit_path": None, "created": 1.0},
            {"clip_id": "b" * 32, "fan_id": "p2", "fan_name": "Fan 28", "quest_id": "q1", "status": "editing", "created": 2.0}]
    (up / "clips.json").write_text(json.dumps(rows))
    app, c = make(tmp_path)
    assert set(app.state.clips) == {"a" * 32, "b" * 32}
    assert app.state.clips["b" * 32]["status"] == "failed" and app.state.clips["a" * 32]["sid"] is None
    assert org(c).get("/api/artist/pack").json()["totals"]["clips_received"] == 2
    assert load_clips(tmp_path / "missing.json") == {}


# ---------------------------------------------------------------- deferred full-quality upload
def proof_body(size=3000, **kw):
    return {"thumb": base64.b64encode(JPEG).decode(), "size": size, "duration": 12.3, "last_modified": 1765500000000,
            "name": "IMG_0042.MOV", "type": "video/quicktime", **kw}


def test_proof_registers_the_clip_without_completing_the_quest_by_default(tmp_path):
    app, c, sid, qid = film_setup(tmp_path)
    h = {"Idempotency-Key": "proof0000001"}
    r = c.post(f"/api/fan/{sid}/proof/{qid}", json=proof_body(), headers=h)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["quest_completed"] is False and p["upload_url"] == f"/up/{p['token']}"
    assert c.post(f"/api/fan/{sid}/proof/{qid}", json=proof_body(), headers=h).json() == p          # resend: same answer
    assert c.post(f"/api/fan/{sid}/proof/{qid}", json=proof_body()).json()["clip_id"] == p["clip_id"]   # same quest: same clip
    st = c.get(f"/api/fan/{sid}/state").json()
    assert st["active"]["quest_id"] == qid                                    # the quest rule is unchanged
    assert c.get(f"/up/{p['token']}").status_code == 200 and c.get("/up/" + "x" * 24).status_code == 404
    lst = c.get(f"/api/up/{p['token']}").json()["clips"]
    assert lst[0]["clip_id"] == p["clip_id"] and lst[0]["open"] and lst[0]["thumb_url"]
    assert c.get(lst[0]["thumb_url"]).content == JPEG


def test_proof_switch_completes_the_quest_with_the_existing_backend_call(tmp_path):
    app, c, sid, qid = film_setup(tmp_path, clip_proof_completes=True)
    p = c.post(f"/api/fan/{sid}/proof/{qid}", json=proof_body()).json()
    assert p["quest_completed"] is True
    st = c.get(f"/api/fan/{sid}/state").json()
    assert st["active"] is None and st["fan"]["completed_count"] == 1


@pytest.mark.parametrize("bad", [{"size": 0}, {"size": "3000"}, {"type": "text/plain"}, {"thumb": "bm90IGEganBlZw=="}])
def test_proof_refuses_bad_metadata(tmp_path, bad):
    _, c, sid, qid = film_setup(tmp_path)
    assert c.post(f"/api/fan/{sid}/proof/{qid}", json=proof_body(**bad)).status_code in (400, 415)


def test_proof_needs_the_active_film_quest(tmp_path):
    app, c = make(tmp_path)
    sid = join(c)
    assert c.post(f"/api/fan/{sid}/proof/q999", json=proof_body()).status_code == 409
    assert c.post("/api/fan/nosuchsession/proof/q1", json=proof_body()).status_code == 401


def test_chunked_upload_resumes_never_writes_twice_and_finishes_the_quest_like_today(tmp_path, monkeypatch):
    ok_probe(monkeypatch)
    app, c, sid, qid = film_setup(tmp_path)
    app.state.process_clip = lambda clip_id, path, quest, fan: {"edit_path": path, "message": "ok"}
    data = bytes(range(256)) * 40                                              # 10240 bytes
    p = c.post(f"/api/fan/{sid}/proof/{qid}", json=proof_body(size=len(data))).json()
    base = f"/api/up/{p['token']}/{p['clip_id']}"
    assert c.post(f"{base}/start", json={"size": len(data), "type": "text/plain"}).status_code == 415
    s = c.post(f"{base}/start", json={"size": len(data), "type": "video/quicktime"}).json()
    assert s["offset"] == 0
    assert c.put(f"{base}?offset=0", content=data[:4000]).json() == {"offset": 4000, "done": False}
    again = c.put(f"{base}?offset=0", content=data[:4000])                      # the answer was lost: resend
    assert again.status_code == 409 and again.json()["offset"] == 4000
    assert c.put(f"{base}?offset=4000", content=data[4000:] + b"extra").status_code == 400   # past the announced size
    assert c.post(f"{base}/start", json={"size": len(data), "type": "video/quicktime"}).json()["offset"] == 4000  # resume
    end = c.put(f"{base}?offset=4000", content=data[4000:]).json()
    assert end["done"] is True and end["quest_completed"] is True
    rec = app.state.clips[p["clip_id"]]
    assert rec["sid"] == sid and open(rec["path"], "rb").read() == data and rec["path"].endswith(".mov")
    st = c.get(f"/api/fan/{sid}/state").json()
    assert st["active"] is None and st["clip"]["clip_id"] == p["clip_id"]
    view = c.get(f"/api/up/{p['token']}").json()["clips"][0]
    assert view["status"] == "ready" and c.get(view["original_url"]).content == data and view["edit_url"]
    assert c.put(f"{base}?offset=0", content=b"x").json()["done"] is True       # after the end: nothing more is taken


def test_late_upload_after_a_restart_still_reaches_the_artist_pack(tmp_path, monkeypatch):
    ok_probe(monkeypatch)
    app, c, sid, qid = film_setup(tmp_path)
    p = c.post(f"/api/fan/{sid}/proof/{qid}", json=proof_body(size=500)).json()
    app2, c2 = make(tmp_path)                                                   # a deploy: sessions and the world are gone
    lst = c2.get(f"/api/up/{p['token']}").json()["clips"]
    assert lst[0]["clip_id"] == p["clip_id"]
    m = c2.post(f"/api/up/{p['token']}/match", json={"size": 500, "last_modified": 1765500000000, "duration": 12.0})
    assert m.json() == {"clip_id": p["clip_id"], "how": "exact"}
    assert c2.post(f"/api/up/{p['token']}/match", json={"size": 501, "duration": 40.0}).status_code == 404
    base = f"/api/up/{p['token']}/{p['clip_id']}"
    c2.post(f"{base}/start", json={"size": 500, "type": "video/mp4"})
    end = c2.put(f"{base}?offset=0", content=b"\1" * 500).json()
    assert end["done"] is True and end["quest_completed"] is False
    assert app2.state.clips[p["clip_id"]]["sid"] is None
    assert org(c2).get("/api/artist/pack").json()["totals"]["clips_received"] == 1


def test_upload_after_the_deadline_is_refused(tmp_path, monkeypatch):
    app, c, sid, qid = film_setup(tmp_path)
    p = c.post(f"/api/fan/{sid}/proof/{qid}", json=proof_body(size=500)).json()
    app.state.hd.recs[p["clip_id"]]["deadline"] = 1.0
    r = c.post(f"/api/up/{p['token']}/{p['clip_id']}/start", json={"size": 500, "type": "video/mp4"})
    assert r.status_code == 410


def test_deadline_rule_and_meta_whitelist():
    import datetime as dt
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Bucharest")
    for start, want_day in ((dt.datetime(2026, 12, 12, 23, 0, tzinfo=tz), 13), (dt.datetime(2026, 12, 13, 1, 0, tzinfo=tz), 13)):
        d = dt.datetime.fromtimestamp(deadline_from(start.timestamp(), "10:00", "Europe/Bucharest"), tz)
        assert (d.day, d.hour, d.minute) == (want_day, 10, 0)
    assert deadline_from(100.0, "3h", None) == 100.0 + 3 * 3600
    m = clean_meta({"size": 10, "duration": 9999, "name": "../a\x00b.mov", "type": "video/mp4; codecs=x", "junk": 1}, 100, 120)
    assert m == {"size": 10, "name": ".. a b.mov", "type": "video/mp4"}
    assert clean_meta({"size": True}, 100, 120) is None and clean_meta({"size": 101}, 100, 120) is None


# ---------------------------------------------------------------- signed arrival codes
def test_arrival_token_is_signed_and_time_boxed():
    from app.arrive import Arrivals
    a = Arrivals("org-token", window_min=60, clock=lambda: 10_000.0)
    tok, until = a.token("bar_nord")
    d = a.check(tok)
    assert d["z"] == "bar_nord" and d["a"] <= 10_000 <= d["b"] == until
    payload, sig = tok.split(".")
    assert a.check(payload + "." + sig[:-2] + ("AA" if sig[-2:] != "AA" else "BB")) is None       # tampered signature
    other = Arrivals("another-org-token", window_min=60, clock=lambda: 10_000.0)
    assert other.check(tok) is None                                                              # another key
    assert a.check(tok, now=until + 1) is None and a.check("junk") is None                      # after the window
    assert a.token("bar_nord", now=10_500.0)[0] == tok                                           # same code all window


def test_arrival_code_completes_the_active_tap_quest_once_through_the_existing_call(tmp_path):
    app, c = make(tmp_path)
    qid = approved_quest(app, c)
    sid = join(c)
    tick(app, 1)
    c.post(f"/api/fan/{sid}/accept/{qid}")
    dest = c.get(f"/api/fan/{sid}/state").json()["active"]["dest_id"]
    arr = app.state.arrivals
    wrong = next(z["id"] for z in app.state.backend.config["zones"] if z["id"] != dest)
    assert c.post(f"/api/fan/{sid}/arrive", json={"token": arr.token(wrong)[0]}).json()["error"] == "no_quest_here"
    assert c.post(f"/api/fan/{sid}/arrive", json={"token": "abc.def"}).status_code == 403
    tok = arr.token(dest)[0]
    h = {"Idempotency-Key": "arrive000001"}
    r = c.post(f"/api/fan/{sid}/arrive", json={"token": tok}, headers=h)
    assert r.status_code == 200 and r.json()["quest_id"] == qid
    assert c.post(f"/api/fan/{sid}/arrive", json={"token": tok}, headers=h).status_code == 200    # resend: same answer
    st = c.get(f"/api/fan/{sid}/state").json()
    assert st["active"] is None and st["fan"]["completed_count"] == 1
    assert (app.state.sessions[sid], qid) in arr.used
    assert c.post(f"/api/fan/{sid}/arrive", json={"token": tok}).status_code == 409               # the quest is done

    # a second quest to the same bar, same window, same printed code: works
    be, fid = app.state.backend, app.state.sessions[sid]
    be.fans[fid]["zone"] = "main_front"
    be._draft_go("main_front", dest, "test")
    q2 = max(be.quests, key=lambda k: int(k[1:]))
    assert q2 != qid and org(c).post(f"/api/quests/{q2}/approve").status_code == 200
    assert c.post(f"/api/fan/{sid}/accept/{q2}").status_code == 200
    r2 = c.post(f"/api/fan/{sid}/arrive", json={"token": tok})
    assert r2.status_code == 200 and r2.json()["quest_id"] == q2
    assert c.get(f"/api/fan/{sid}/state").json()["fan"]["completed_count"] == 2


def test_arrival_pages(tmp_path):
    _, c = make(tmp_path)
    assert c.get("/fan/arrive?t=x").status_code == 200
    assert c.get("/arrive-qr").status_code == 401 and c.get("/api/arrive/codes").status_code == 401
    org(c)
    codes = c.get("/api/arrive/codes").json()["zones"]
    assert codes and all("/fan/arrive?t=" in z["url"] for z in codes)
    png = c.get(codes[0]["png"])
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    assert c.get("/arrive-qr").status_code == 200
