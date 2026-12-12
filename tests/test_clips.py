"""Clip pipeline, artist pack, sponsor receipt and offer ordering through the real server.
Media is generated inside the tests (no dependency on data/)."""
from __future__ import annotations

import json
import shutil
import subprocess
import time

import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app import clips as clips_mod
from app import server
from app.media import audio_match
from tests.test_media import SR, degrade, make_track, make_video

JOIN, ORG = "join-token-test", "org-token-test-1234"
needs_ffmpeg = pytest.mark.skipif(not server.find_ffprobe() or not shutil.which("ffmpeg"), reason="ffmpeg/ffprobe not installed")


def tick(app, n=1):
    for _ in range(n):
        app.state.tick_now()


def real_app(tmp_path, tracks_dir=None):
    app = server.create_app(fake=False, start_loop=False, use_camera=False, tokens=(JOIN, ORG),
                            upload_dir=tmp_path / "uploads", tracks_dir=tracks_dir)
    return app


def drafts(c):
    return {(q["film_type"] or q["kind"]): q for q in c.get("/api/snapshot").json()["quests"]["drafts"]}


def open_quests(app, c):
    """After a set ends, approve the tap quest, the sponsor clip quest and the after-set clip quest."""
    c.cookies.set(server.COOKIE, ORG)
    c.post("/api/scenario/set_ends")
    tick(app)
    d = drafts(c)
    for key in ("go", "film_the_festival", "drop_your_clip"):
        assert c.post(f"/api/quests/{d[key]['id']}/approve").status_code == 200, key
    return {k: d[k]["id"] for k in ("go", "film_the_festival", "drop_your_clip")}


def join(c, tastes=("trap",)):
    r = c.post("/api/fan/join", json={"token": JOIN, "tastes": list(tastes)})
    assert r.status_code == 200, r.text
    return r.json()["sid"]


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                        "-of", "json", str(path)], capture_output=True, text=True, check=True)
    j = json.loads(r.stdout)
    return j["streams"][0]["width"], j["streams"][0]["height"], float(j["format"]["duration"])


# ------------------------------------------------------------------ pure pack logic
def rec(cid, set_id, score, status="ready", fan="f1", amb=False):
    return {"clip_id": cid, "fan_id": fan, "fan_name": "Fan " + fan, "set_id": set_id, "status": status, "film_type": "drop_your_clip",
            "edit_path": "x.mp4" if status == "ready" else None, "poster_path": "x.jpg", "position_ambiguous": amb, "matched": True,
            "scores": {"steadiness": .5, "sharpness": .5, "audio_energy": .5, "motion": .5, "score": score}, "created": 1.0}


def test_build_pack_groups_by_set_and_ranks_by_score():
    sets = [{"id": "a", "artist": "A", "song": "SA", "stage": "S1", "time": "21:30"}, {"id": "b", "artist": "B", "song": "SB", "stage": "S2", "time": "21:55"}]
    rows = [rec("c1", "a", .4), rec("c2", "a", .9), rec("c3", "a", .6, fan="f2"), rec("c4", "a", .7), rec("c5", "b", .3),
            rec("c6", "a", .99, status="failed"), rec("c7", "moments", .5, amb=True), rec("c8", "a", .1, status="editing")]
    p = clips_mod.build_pack(rows, sets, "Demo Festival")
    by = {s["set_id"]: s for s in p["sets"]}
    assert [c["clip_id"] for c in by["a"]["clips"]] == ["c2", "c4", "c3", "c1"]       # failed and still-editing clips are not shown
    assert by["a"]["featured"] == ["c2", "c4", "c3"] and by["a"]["received"] == 6 and by["a"]["ready"] == 4
    assert by["moments"]["artist"] == "Festival moments" and by["moments"]["clips"][0]["position_ambiguous"] is True
    assert p["totals"] == {"clips_received": 8, "edits_ready": 6, "fans_filmed": 2, "edits_failed": 1, "edits_pending": 1}
    assert clips_mod.build_pack([], sets, "F")["sets"][0]["clips"] == []                # empty state still lists the sets


# ------------------------------------------------------------------ the pipeline end to end
@pytest.fixture(scope="module")
def night(tmp_path_factory):
    d = tmp_path_factory.mktemp("night")
    mp = pytest.MonkeyPatch()
    mp.setattr(audio_match, "CACHE_DIR", d / "cache")
    audio_match._feat_cache.clear()
    tracks = d / "tracks"
    tracks.mkdir()
    y = make_track(tracks / "nova_k_demo.wav", bpm=120, seconds=40, seed=3)        # the only track on disk: NOVA K
    cut = degrade(y[int(8 * SR):int(20 * SR)], snr_db=10)
    sf.write(d / "cut.wav", cut, SR)
    make_video(d / "fan_match.mp4", audio=d / "cut.wav", seconds=12)
    import numpy as np
    rng = np.random.default_rng(9)
    sf.write(d / "noise.wav", (rng.standard_normal(SR * 10) * 0.2).astype("float32"), SR)
    make_video(d / "fan_noise.mp4", audio=d / "noise.wav", seconds=10, shaky=True)
    app = real_app(d, tracks)
    with TestClient(app) as c:
        c.cookies.set(server.COOKIE, ORG)
        qs = open_quests(app, c)
        tick(app)
        a, b = join(c), join(c)
        tick(app)
        assert c.post(f"/api/fan/{a}/accept/{qs['drop_your_clip']}").status_code == 200
        assert c.post(f"/api/fan/{b}/accept/{qs['film_the_festival']}").status_code == 200
        t0 = time.time()
        ids = {}
        for sid, qid, f in ((a, qs["drop_your_clip"], "fan_match.mp4"), (b, qs["film_the_festival"], "fan_noise.mp4")):
            r = c.post(f"/api/fan/{sid}/clip/{qid}", files={"file": (f, (d / f).read_bytes(), "video/mp4")})
            assert r.status_code == 200, r.text
            ids[sid] = r.json()["clip_id"]
        saw = set()
        for _ in range(240):
            st = [c.get(f"/api/fan/{s}/state").json()["clip"] for s in ids]
            saw |= {x["status"] for x in st}
            if all(x["status"] in ("ready", "failed") for x in st):
                break
            time.sleep(0.5)
        yield {"app": app, "c": c, "a": a, "b": b, "ids": ids, "dir": d, "qs": qs, "saw": saw, "secs": time.time() - t0}
    mp.undo()
    audio_match._feat_cache.clear()


@needs_ffmpeg
def test_matched_clip_becomes_a_ready_edit(night):
    app, c, a = night["app"], night["c"], night["a"]
    rec_ = app.state.clips[night["ids"][a]]
    assert rec_["status"] == "ready", rec_.get("error")
    assert rec_["artist"] == "NOVA K" and rec_["song"] == "Neon Tide" and rec_["set_id"] == "set_nova" and rec_["matched"] is True
    assert rec_["confidence"] >= audio_match.MATCH_THRESHOLD and isinstance(rec_["position_ambiguous"], bool)
    assert rec_["fan_name"].startswith("Fan ") and rec_["film_type"] == "drop_your_clip" and rec_["zone_id"] == "main_front"
    assert set(rec_["scores"]) >= {"steadiness", "sharpness", "audio_energy", "motion", "score"} and rec_["render_s"] > 0
    w, h, dur = probe(rec_["edit_path"])
    assert (w, h) == (1080, 1920) and abs(dur - 15.0) < 0.5
    assert rec_["poster_path"] and (night["dir"] / "uploads" / "edits" / f"{rec_['clip_id']}.jpg").is_file()
    st = c.get(f"/api/fan/{a}/state").json()["clip"]
    assert st["status"] == "ready" and st["edit_url"] == f"/api/fan/{a}/edit/{rec_['clip_id']}"
    saved = {r["clip_id"]: r for r in json.loads((night["dir"] / "uploads" / "clips.json").read_text())}
    assert saved[rec_["clip_id"]]["status"] == "ready" and "sid" not in saved[rec_["clip_id"]]
    assert {"checking", "ready"} <= night["saw"] and night["secs"] < 80


@needs_ffmpeg
def test_unmatched_clip_is_still_edited_and_filed_under_festival_moments(night):
    rec_ = night["app"].state.clips[night["ids"][night["b"]]]
    assert rec_["status"] == "ready", rec_.get("error")
    assert rec_["matched"] is False and rec_["set_id"] == "moments" and rec_["artist"] == "Festival moments" and rec_["song"] == ""
    assert probe(rec_["edit_path"])[:2] == (1080, 1920)


@needs_ffmpeg
def test_edit_urls_are_private_and_support_range(night):
    app, c, a, b = night["app"], night["c"], night["a"], night["b"]
    cid = night["ids"][a]
    url = f"/api/fan/{a}/edit/{cid}"
    full = c.get(url)
    assert full.status_code == 200 and full.headers["content-type"] == "video/mp4" and full.headers.get("accept-ranges") == "bytes"
    part = c.get(url, headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100 and part.headers["content-range"].startswith("bytes 0-99/")
    tail = c.get(url, headers={"Range": "bytes=-50"})
    assert tail.status_code == 206 and len(tail.content) == 50
    assert c.get(f"/api/fan/{b}/edit/{cid}").status_code == 404           # another fan's session
    assert c.get(f"/api/fan/nosuchsession/edit/{cid}").status_code in (401, 404)
    anon = TestClient(app)
    assert anon.get(f"/api/artist/edit/{cid}").status_code == 401           # organizer token needed
    assert anon.get(f"/api/artist/poster/{cid}").status_code == 401
    assert c.get(f"/api/artist/edit/{cid}", headers={"Range": "bytes=0-9"}).status_code == 206
    assert c.get(f"/api/artist/poster/{cid}").headers["content-type"] == "image/jpeg"
    assert c.get("/api/artist/edit/nope").status_code == 404


@needs_ffmpeg
def test_artist_pack_over_http(night):
    c = night["c"]
    p = c.get("/api/artist/pack").json()
    assert p["totals"]["clips_received"] == 2 and p["totals"]["edits_ready"] == 2 and p["totals"]["fans_filmed"] == 2
    by = {s["set_id"]: s for s in p["sets"]}
    assert by["set_nova"]["song"] == "Neon Tide" and by["set_nova"]["clips"][0]["clip_id"] == night["ids"][night["a"]]
    assert by["moments"]["ready"] == 1 and p["festival"] == "Demo Festival" and "other people" in p["rights_note"]
    assert TestClient(night["app"]).get("/api/artist/pack").status_code == 401
    assert c.get("/artist").status_code == 200


# ------------------------------------------------------------------ pipeline logic without rendering
def test_unmatched_clip_is_filed_under_its_quest_set_and_failures_are_recorded(tmp_path, monkeypatch):
    from app.media import autoedit, rank
    marks = {}
    from app.ui_state import load_config
    pipe = clips_mod.ClipPipeline(load_config(), tmp_path / "e", lambda cid, **kw: marks.update(kw), tracks_dir=tmp_path)
    monkeypatch.setattr(rank, "score_clip", lambda p: {"steadiness": .5, "sharpness": .5, "audio_energy": .5, "motion": .5, "score": .5})
    monkeypatch.setattr(autoedit, "make_edit", lambda *a, **k: (tmp_path / "e" / "z.mp4").write_bytes(b"x") and {"render_s": 0.1, "width": 1080, "height": 1920})
    out = pipe("z", str(tmp_path / "clip.mp4"), {"set_id": "set_miru"}, {"id": "f"})
    assert marks["set_id"] == "set_miru" and marks["artist"] == "Miru" and marks["song"] == "" and marks["matched"] is False
    assert out["edit_path"].endswith("z.mp4")

    def boom(*a, **k):
        raise RuntimeError("encoder exploded")
    monkeypatch.setattr(autoedit, "make_edit", boom)
    with pytest.raises(RuntimeError):
        pipe("y", str(tmp_path / "clip.mp4"), {}, {"id": "f"})


def test_failed_edit_marks_record_failed_and_server_survives(tmp_path):
    app = real_app(tmp_path, tmp_path)
    with TestClient(app) as c:
        c.cookies.set(server.COOKIE, ORG)
        qs = open_quests(app, c)
        tick(app)
        sid = join(c)
        tick(app)
        assert c.post(f"/api/fan/{sid}/accept/{qs['drop_your_clip']}").status_code == 200
        clip = tmp_path / "c.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=1:size=160x120:rate=10", "-pix_fmt", "yuv420p", str(clip)], check=True)

        def boom(*a, **k):
            raise RuntimeError("no encoder")
        app.state.process_clip = boom
        r = c.post(f"/api/fan/{sid}/clip/{qs['drop_your_clip']}", files={"file": ("c.mp4", clip.read_bytes(), "video/mp4")})
        assert r.status_code == 200
        for _ in range(40):
            st = c.get(f"/api/fan/{sid}/state").json()["clip"]
            if st["status"] == "failed":
                break
            time.sleep(0.1)
        assert st["status"] == "failed" and st["edit_url"] is None
        rec_ = app.state.clips[r.json()["clip_id"]]
        assert "no encoder" in rec_["error"]
        assert c.get("/api/snapshot").status_code == 200


# ------------------------------------------------------------------ sponsor receipt
def test_sponsor_receipt_matches_engine_accounting(tmp_path):
    app = real_app(tmp_path)
    c = TestClient(app)
    qs = open_quests(app, c)
    tick(app)
    be = app.state.backend
    sids = [join(c) for _ in range(3)]
    tick(app)
    for sid in sids[:2]:                                                   # two wristband visits (bar quest, funded by Heineken)
        assert c.post(f"/api/fan/{sid}/accept/{qs['go']}").status_code == 200
        assert c.post(f"/api/fan/{sid}/complete/{qs['go']}").status_code == 200
    assert c.post(f"/api/fan/{sids[2]}/accept/{qs['film_the_festival']}").status_code == 200   # one clip for Coca-Cola
    assert be.complete_clip(be_fan(app, sids[2]), qs["film_the_festival"], "clipx")["ok"]
    stats = be.engine.stats()["sponsors"]
    anon = TestClient(app)
    assert anon.get("/api/sponsor/heineken").status_code == 401
    for sp in ("heineken", "cocacola"):
        r = c.get(f"/api/sponsor/{sp}").json()
        led = stats[sp]
        assert (r["visitors"], r["clips"], r["fees_total"], r["reward_cost"]) == (led["visitors"], led["clips"], led["fee_total"], led["reward_cost"])
        assert r["simulated"] is True and r["budget_used"] == round(led["fee_total"] + led["reward_cost"], 2)
        assert r["budget_left"] == round(led["budget"] - r["budget_used"], 2)
        assert sum(q["fees"] for q in r["quests"]) == pytest.approx(led["fee_total"])
        assert sum(q["reward_cost"] for q in r["quests"]) == pytest.approx(led["reward_cost"])
        assert all({"title", "destination", "slots", "accepted", "completed", "status"} <= set(q) for q in r["quests"])
    heineken, cocacola = c.get("/api/sponsor/heineken").json(), c.get("/api/sponsor/cocacola").json()
    assert heineken["visitors"] == 2 and heineken["fees_total"] == 6.0 and heineken["cost_per_visit"] == round((6.0 + heineken["reward_cost"]) / 2, 2)
    assert cocacola["clips"] == 1 and cocacola["fees_total"] == 6.0 and cocacola["cost_per_visit"] is None
    assert c.get("/api/sponsor/nobody").status_code == 404
    assert c.get("/sponsor/heineken").status_code == 200


def be_fan(app, sid):
    return app.state.sessions[sid]


# ------------------------------------------------------------------ different phones, different quests
def test_offers_are_ordered_by_taste_then_reward_kind_then_walk(tmp_path):
    app = real_app(tmp_path)
    c = TestClient(app)
    qs = open_quests(app, c)
    tick(app)
    be = app.state.backend
    trap, house = join(c, ["trap"]), join(c, ["house"])
    # only the bar quest has copy for trap; nothing has copy for house
    for qid, q in be.world.quests.items():
        q.variants = {"trap": {"title": "Trap copy", "body": "b"}} if qid == qs["go"] else {}
    tick(app)
    ft, fh = be_fan(app, trap), be_fan(app, house)
    for fid, kind in ((ft, "status"), (fh, "perk")):
        be.world.fans[fid].reward_pref = {kind: [30.0, 1.0]}
    o_trap = c.get(f"/api/fan/{trap}/state").json()["offers"]
    o_house = c.get(f"/api/fan/{house}/state").json()["offers"]
    assert {o["id"] for o in o_trap} == {o["id"] for o in o_house} and len(o_trap) >= 3
    assert o_trap[0]["id"] == qs["go"] and o_trap[0]["title"] == "Trap copy"          # taste match first, whatever the reward
    assert o_house[0]["reward"]["kind"] == "perk"                                       # no taste copy: preferred reward kind next
    rest = [o for o in o_trap[1:]]
    assert [o["reward"]["kind"] == "status" for o in rest] == sorted([o["reward"]["kind"] == "status" for o in rest], reverse=True)
