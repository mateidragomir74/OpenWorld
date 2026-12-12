"""The drop-a-clip process: OpusClip score of the raw clip, song, cover, Play count edit. Every service is mocked."""
import json

import httpx
import pytest

from app.media import cover, recognize
from app.social import opusclip
from scripts import process_clip


# ---------------------------------------------------------------- OpusClip client
def _opus_transport(calls, stages=("QUEUED", "COMPLETE")):
    st = list(stages)

    def handler(req):
        calls.append((req.method, req.url.path))
        if req.url.path == "/api/upload-links-v2":
            assert req.headers["authorization"] == "Bearer k"
            return httpx.Response(201, json={"url": "https://up.example/u", "uploadId": "UP1", "requiredHeaders": {"x-goog-resumable": "start"}})
        if req.url.host == "up.example" and req.method == "POST":
            return httpx.Response(201, headers={"location": "https://up.example/put"})
        if req.url.host == "up.example" and req.method == "PUT":
            return httpx.Response(200)
        if req.url.path == "/api/clip-projects" and req.method == "POST":
            body = json.loads(req.content)
            assert body["videoUrl"] == "UP1"
            return httpx.Response(201, json={"id": "P1", "stage": "QUEUED"})
        if req.url.path == "/api/clip-projects/P1":
            return httpx.Response(200, json={"id": "P1", "stage": st.pop(0) if len(st) > 1 else st[0]})
        if req.url.path == "/api/exportable-clips":
            return httpx.Response(200, json={"data": [
                {"title": "Second", "score": 60, "rank": 2, "judgeResult": {"hookScore": 5}},
                {"title": "A performer", "score": 92, "rank": 1, "description": "smoke",
                 "judgeResult": {"hookScore": 9, "coherenceScore": 7, "connectionScore": 8, "trendScore": 3,
                                 "hookComment": "striking", "trendComment": "limited"}}]})
        return httpx.Response(404)
    return httpx.MockTransport(handler)


def test_opusclip_scores_a_clip(tmp_path):
    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"video")
    calls = []
    c = httpx.Client(transport=_opus_transport(calls))
    res = opusclip.score_clip(clip, "k", client=c, sleep=lambda s: None)
    assert res == {"project_id": "P1", "score": 92, "hook": 9, "coherence": 7, "connection": 8, "trend": 3,
                   "title": "A performer", "description": "smoke",
                   "comments": {"hook": "striking", "trend": "limited"}}
    assert ("PUT", "/put") in calls


def test_opusclip_failed_project_raises(tmp_path):
    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"video")
    c = httpx.Client(transport=_opus_transport([], stages=("QUEUED", "FAILED")))
    with pytest.raises(opusclip.OpusClipError):
        opusclip.score_clip(clip, "k", client=c, sleep=lambda s: None)


# ---------------------------------------------------------------- song recognition
def test_recognize_reads_audd_and_handles_no_match(tmp_path):
    audio = tmp_path / "a.mp3"
    audio.write_bytes(b"mp3")
    hit = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={
        "status": "success", "result": {"artist": "Playboi Carti", "title": "Stop Breathing"}})))
    assert recognize.recognize_file(audio, token=None, client=hit) == {"artist": "Playboi Carti", "title": "Stop Breathing"}
    miss = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"status": "success", "result": None})))
    assert recognize.recognize_file(audio, token="t", client=miss) is None
    err = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert recognize.recognize_file(audio, token="t", client=err) is None


def test_song_from_name():
    assert recognize.song_from_text("Playboi Carti - Stop Breathing") == {"artist": "Playboi Carti", "title": "Stop Breathing"}
    assert recognize.song_from_text("WhatsApp Video 2026-12-12 at 18.15.22") is None


# ---------------------------------------------------------------- metadata: duration drives the minutes
def test_lookup_gives_duration(tmp_path):
    import io
    from PIL import Image

    def handler(req):
        if req.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": [{"trackName": "Stop Breathing", "artistName": "Playboi Carti",
                                                          "trackTimeMillis": 218000, "artworkUrl100": "https://img.example/100x100bb.jpg"}]})
        b = io.BytesIO(); Image.new("RGB", (600, 600)).save(b, "JPEG")
        return httpx.Response(200, content=b.getvalue())
    meta = cover.lookup("Stop Breathing", "Playboi Carti", tmp_path, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert meta["duration_s"] == 218.0 and meta["cover"].is_file()
    assert meta["title"] == "Stop Breathing" and meta["artist"] == "Playboi Carti"


def test_minutes_follow_track_length():
    from app.media import autoedit
    assert autoedit.stats_numbers("E85", "Don Toliver", 179, track_s=145) == (179, 433)
    assert autoedit.stats_numbers("E85", "Don Toliver", 179) == (179, round(179 * autoedit.STATS_TRACK_MIN))


# ---------------------------------------------------------------- the whole process, with fakes
@pytest.fixture
def fakes(monkeypatch, tmp_path):
    seen = {"opus": 0, "edit": []}

    def fake_score(path, key, **kw):
        seen["opus"] += 1
        return {"project_id": "P1", "score": 92, "hook": 9, "coherence": 7, "connection": 8, "trend": 3, "title": "t", "description": "d", "comments": {}}

    def fake_edit(clips, track, out, caption, template=None, duration=15.0):
        seen["edit"].append((caption, template))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"mp4")
        return {"out_path": str(out), "render_s": 1.0}
    monkeypatch.setattr(process_clip.opusclip, "score_clip", fake_score)
    monkeypatch.setattr(process_clip.autoedit, "make_edit", fake_edit)
    monkeypatch.setattr(process_clip.recognize, "recognize_clip", lambda p, token=None: None)
    monkeypatch.setattr(process_clip.cover, "lookup", lambda s, a, d: {"title": s, "artist": a, "duration_s": 218.0, "cover": None})
    return seen


def test_process_one_clip_writes_edit_and_score(tmp_path, fakes):
    clip = tmp_path / "in" / "clip.mp4"
    clip.parent.mkdir()
    clip.write_bytes(b"x")
    out = tmp_path / "out"
    rep = process_clip.process(clip, out, song="Playboi Carti - Stop Breathing", key="k", seed=1)
    d = out / "clip"
    assert (d / "edit.mp4").is_file() and json.loads((d / "score.json").read_text(encoding="utf-8")) == rep
    assert rep["status"] == "done" and rep["opusclip"]["score"] == 92
    assert rep["song"] == {"artist": "Playboi Carti", "title": "Stop Breathing", "source": "manual"}
    assert 80 <= rep["numbers"]["plays"] <= 250 and rep["numbers"]["minutes"] == round(rep["numbers"]["plays"] * 218 / 60)
    caption, tpl = fakes["edit"][0]
    assert caption["song"] == "Stop Breathing" and caption["track_s"] == 218.0 and tpl["caption_style"] == "stats_card"
    # second run: the score is kept, OpusClip is not paid for twice
    process_clip.process(clip, out, song="Playboi Carti - Stop Breathing", key="k", seed=1)
    assert fakes["opus"] == 1


def test_no_song_still_scores(tmp_path, fakes):
    clip = tmp_path / "WhatsApp Video.mp4"
    clip.write_bytes(b"x")
    rep = process_clip.process(clip, tmp_path / "out", song=None, key="k")
    assert rep["status"] == "needs_manual_song" and rep["opusclip"]["score"] == 92 and fakes["edit"] == []


def test_no_key_still_edits(tmp_path, fakes):
    clip = tmp_path / "Playboi Carti - Stop Breathing.mp4"
    clip.write_bytes(b"x")
    rep = process_clip.process(clip, tmp_path / "out", song=None, key=None)
    assert rep["status"] == "done" and rep["opusclip"] is None and rep["song"]["source"] == "file name"
    assert fakes["opus"] == 0


def test_folder_mode_skips_done_clips(tmp_path, fakes):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    for n in ("Playboi Carti - Stop Breathing.mp4", "notes.txt"):
        (inbox / n).write_bytes(b"x")
    out = tmp_path / "outbox"
    assert [r["clip"] for r in process_clip.process_folder(inbox, out, key=None)] == ["Playboi Carti - Stop Breathing.mp4"]
    assert process_clip.process_folder(inbox, out, key=None) == []
