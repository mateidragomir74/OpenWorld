"""Media tests. Everything is generated inside the test (no dependency on data/)."""
import json
import subprocess

import cv2
import numpy as np
import pytest
import soundfile as sf

from app.media import audio_match, autoedit, rank

SR = 44100


def _tone(f, n, decay=8.0):
    t = np.arange(n) / SR
    return np.sin(2 * np.pi * f * t) * np.exp(-t * decay)


def make_track(path, bpm=120, seconds=40, seed=1):
    """Kick on every beat, snare on 2 and 4, hats on 8ths, a bass note and a random melody that change every bar."""
    rng = np.random.default_rng(seed)
    y = np.zeros(int(seconds * SR) + SR)
    beat = 60.0 / bpm
    for k in range(int(seconds / beat)):
        t = int(k * beat * SR)
        kick = _tone(55, int(0.25 * SR), 14) * 1.0
        y[t:t + len(kick)] += kick
        if k % 4 in (1, 3):
            sn = (rng.standard_normal(int(0.15 * SR)) * np.exp(-np.arange(int(0.15 * SR)) / SR * 30)) * 0.5
            y[t:t + len(sn)] += sn
        for h in (0, 0.5):
            th = int((k + h) * beat * SR)
            hat = rng.standard_normal(int(0.04 * SR)) * np.exp(-np.arange(int(0.04 * SR)) / SR * 90) * 0.2
            y[th:th + len(hat)] += hat
        if k % 4 == 0:
            y[t:t + int(4 * beat * SR)] += _tone(rng.choice([55, 62, 73, 82]) * 2, int(4 * beat * SR), 1.5) * 0.4
        mel = _tone(float(rng.choice([220, 247, 277, 330, 392, 440, 523, 587])), int(0.4 * SR), 4) * 0.35
        y[t:t + len(mel)] += mel
    y = y[: int(seconds * SR)]
    y /= np.abs(y).max() / 0.85
    sf.write(path, y.astype(np.float32), SR)
    return y


def degrade(y, snr_db=8, seed=0):
    rng = np.random.default_rng(seed)
    from scipy.signal import butter, sosfilt
    noise = sosfilt(butter(2, [200, 3000], btype="band", fs=SR, output="sos"), rng.standard_normal(len(y)))
    noise *= y.std() / noise.std() / 10 ** (snr_db / 20)
    z = np.tanh(2 * (y + noise))
    return sosfilt(butter(4, [150, 6000], btype="band", fs=SR, output="sos"), z).astype(np.float32)


def make_video(path, audio=None, seconds=10, shaky=False, blurred=False, w=640, h=360):
    rng = np.random.default_rng(2)
    base = cv2.GaussianBlur((rng.random((h + 120, w + 120)) * 255).astype(np.uint8), (0, 0), 2.0)
    base = cv2.normalize(base, None, 0, 255, cv2.NORM_MINMAX)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", "30", "-i", "-"]
    cmd += (["-i", str(audio)] if audio else ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono"])
    cmd += ["-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "64k", str(path)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    x = y = 60.0
    for i in range(int(seconds * 30)):
        x += 0.5
        dx, dy = (rng.normal(0, 7), rng.normal(0, 7)) if shaky else (0, 0)
        f = cv2.warpAffine(base, np.float32([[1, 0, -(x + dx)], [0, 1, -(y + dy)]]), (w, h))
        if blurred:
            f = cv2.GaussianBlur(f, (0, 0), 3.0)
        p.stdin.write(cv2.cvtColor(f, cv2.COLOR_GRAY2BGR).tobytes())
    p.stdin.close()
    p.wait()


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    d = tmp_path_factory.mktemp("media")
    mp = pytest.MonkeyPatch()
    mp.setattr(audio_match, "CACHE_DIR", d / "cache")  # keep data/cache clean
    audio_match._feat_cache.clear()
    track = d / "track.wav"
    other = d / "other.wav"
    y = make_track(track, 120, 40, seed=1)
    make_track(other, 100, 40, seed=9)
    off, dur = 12.37, 10.0
    wav = d / "clip.wav"
    sf.write(wav, degrade(y[int(off * SR): int((off + dur) * SR)]), SR)
    clip = d / "clip.mp4"
    make_video(clip, wav, dur)
    yield dict(dir=d, track=track, other=other, clip=clip, offset=off, y=y)
    mp.undo()
    audio_match._feat_cache.clear()


def test_offset_recovered_within_50ms(world):
    r = audio_match.find_offset(world["clip"], world["track"])
    assert abs(r["offset_s"] - world["offset"]) <= 0.05
    assert r["confidence"] > audio_match.MATCH_THRESHOLD


def test_wrong_track_has_lower_confidence(world):
    right = audio_match.find_offset(world["clip"], world["track"])
    wrong = audio_match.find_offset(world["clip"], world["other"])
    assert wrong["confidence"] < right["confidence"]
    m = audio_match.match_track(world["clip"], [world["other"], world["track"]])
    assert m["track"] == world["track"]


def test_make_edit(world):
    out = world["dir"] / "edit.mp4"
    cap = {"artist": "Test Artist", "song": "Test Song", "festival": "Fest", "day": "Day 1", "hook": "hook"}
    r = autoedit.make_edit([world["clip"]], world["track"], out, cap)
    assert (r["width"], r["height"]) == (1080, 1920)
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(out)],
                                  capture_output=True, text=True).stdout)
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    a = next(s for s in j["streams"] if s["codec_type"] == "audio")
    assert (v["codec_name"], a["codec_name"]) == ("h264", "aac")
    assert (v["width"], v["height"]) == (1080, 1920)
    num, den = v["avg_frame_rate"].split("/")
    assert abs(int(num) / int(den) - 30) < 0.01
    assert abs(float(j["format"]["duration"]) - 15.0) <= 0.2
    # faststart: moov atom before mdat
    head = out.read_bytes()[:200000]
    assert head.find(b"moov") != -1 and head.find(b"moov") < (head.find(b"mdat") if head.find(b"mdat") != -1 else 10 ** 9)
    # cuts sit on beats: track time = audio_start + cut; beats are every 0.5 s in the test track
    assert len(r["cuts"]) >= 3
    for c in r["cuts"]:
        tt = r["audio_start_s"] + c
        assert abs(tt / 0.5 - round(tt / 0.5)) * 0.5 <= 0.05, (c, tt)
    # clean audio is laid at audio_start_s: correlate the edit's audio with the track slice
    wav = world["dir"] / "edit.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-vn", "-ac", "1", "-ar", "16000", str(wav)], check=True)
    e, _ = sf.read(wav, dtype="float32")
    ref = audio_match.decode_mono(world["track"], 16000)
    s0 = int(r["audio_start_s"] * 16000)
    seg = ref[s0: s0 + len(e)]
    n = min(len(seg), len(e))
    assert np.corrcoef(seg[1600:n - 1600], e[1600:n - 1600])[0, 1] > 0.95
    assert r["render_s"] < 30


def test_make_edit_without_track_keeps_own_audio(world):
    out = world["dir"] / "edit_notrack.mp4"
    r = autoedit.make_edit([world["clip"]], None, out, {"artist": "X"})
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(out)],
                                  capture_output=True, text=True).stdout)
    assert abs(float(j["format"]["duration"]) - 15.0) <= 0.2
    assert (r["width"], r["height"]) == (1080, 1920)


def test_score_clip_ranks_steady_sharp_above_shaky_blurred(world):
    good = world["dir"] / "good.mp4"
    bad = world["dir"] / "bad.mp4"
    make_video(good, None, 4)
    make_video(bad, None, 4, shaky=True, blurred=True)
    g, b = rank.score_clip(good), rank.score_clip(bad)
    for d in (g, b):
        assert set(d) == {"steadiness", "sharpness", "audio_energy", "motion", "score"}
        assert all(0.0 <= v <= 1.0 for v in d.values())
    assert g["score"] > b["score"]
    assert g["steadiness"] > b["steadiness"] and g["sharpness"] > b["sharpness"]


def _tag_coverage(video, t, tmp):
    """Share of the tag's solid white pixels (outline and letters) that are near-white in the frame at time t."""
    from PIL import Image
    ov = tmp / "overlay_ref.png"
    autoedit.render_overlay(ov, {})  # no caption: the picture holds only the tag
    ref = np.asarray(Image.open(ov).convert("RGBA")).astype(int)
    solid_white = (ref[..., 3] == 255) & (ref[..., :3].min(axis=2) >= 250)
    ys, xs = np.nonzero(solid_white)
    assert len(ys) > 800 and ys.min() >= 140 and ys.max() <= 240 and xs.max() < 540  # the tag, top left
    png = tmp / f"frame_{t:.1f}.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t}", "-i", str(video), "-frames:v", "1", str(png)], check=True)
    frame = np.asarray(Image.open(png).convert("RGB")).astype(int)
    assert frame.shape[:2] == ref.shape[:2]
    # erode by one pixel: video compression softens the very edge of thin strokes
    core = solid_white.copy()
    core[1:-1, 1:-1] &= solid_white[:-2, 1:-1] & solid_white[2:, 1:-1] & solid_white[1:-1, :-2] & solid_white[1:-1, 2:]
    return float((frame[core].min(axis=1) >= 170).mean()), int(core.sum())


def test_every_edit_carries_the_ai_edited_tag_from_first_frame_to_last(world):
    with_track = world["dir"] / "tag_track.mp4"
    autoedit.make_edit([world["clip"]], world["track"], with_track, {"artist": "Test Artist", "song": "Test Song", "hook": "hook"})
    no_track = world["dir"] / "tag_notrack.mp4"
    autoedit.make_edit([world["clip"]], None, no_track, {})
    for video in (with_track, no_track):
        for t in (0.0, 7.5, 14.5):
            share, n = _tag_coverage(video, t, world["dir"])
            assert n > 400 and share >= 0.9, (video.name, t, share, n)


def test_tag_check_fails_on_a_video_without_the_tag(world):
    plain = world["dir"] / "plain.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x202838:s=1080x1920:r=30:d=1",
                    "-pix_fmt", "yuv420p", str(plain)], check=True)
    share, _ = _tag_coverage(plain, 0.5, world["dir"])
    assert share < 0.1


# ------------------------------------------------------------------ templates (UGC social quests)
T = lambda **kw: {**autoedit.TEMPLATE_DEFAULTS, **kw}


def test_template_none_equals_defaults(world):
    a = autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "d0.mp4", {"artist": "A"})
    b = autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "d1.mp4", {"artist": "A"}, template=T())
    assert a["cuts"] == b["cuts"] and a["audio_start_s"] == b["audio_start_s"] and b["audio"] == "clean"


@pytest.mark.parametrize("dur", [7, 15])
def test_template_duration(world, dur):
    out = world["dir"] / f"dur{dur}.mp4"
    autoedit.make_edit([world["clip"]], world["track"], out, {}, template=T(duration_s=dur))
    assert abs(autoedit.probe(out)["duration"] - dur) <= 0.2


def test_template_beats_and_punch(world):
    r2 = autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "b2.mp4", {}, template=T(beats_per_shot=2, punch_in=1.3))
    r8 = autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "b8.mp4", {}, template=T(beats_per_shot=8, punch_in=1.0))
    assert len(r2["cuts"]) > len(r8["cuts"])                       # test track is 120 bpm: 1.0 s shots vs 4.0 s
    assert {s["zoom"] for s in r2["shots"]} == {1.0, 1.3} and {s["zoom"] for s in r8["shots"]} == {1.0}


def test_template_own_audio_and_skips(world):
    r = autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "own.mp4", {}, template=T(audio="own"))
    assert r["audio"] == "own" and r["audio_start_s"] is None
    with pytest.raises(autoedit.TemplateSkipped) as e:
        autoedit.make_edit([world["clip"]], None, world["dir"] / "x.mp4", {}, template=T(audio="clean"))
    assert e.value.reason == "no_track"
    with pytest.raises(autoedit.TemplateSkipped) as e:
        autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "y.mp4", {}, template=T(duration_s=30))
    assert e.value.reason == "clip_too_short"                      # the fixture clip is 10 s


def test_template_start_at_start(world):
    r = autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "st.mp4", {}, template=T(start_at="start", duration_s=7))
    assert 0 <= r["audio_start_s"] - r["offset_s"] < 0.6          # first beat at or after the matched offset


@pytest.mark.parametrize("style", ["bottom", "top_hook", "none", "stats_card"])
def test_tag_survives_every_caption_style(world, style):
    out = world["dir"] / f"cap_{style}.mp4"
    autoedit.make_edit([world["clip"]], world["track"], out, {"artist": "A", "hook": "h"},
                       template=T(caption_style=style, hook_text="Wait for the drop", duration_s=7))
    for t in (0.0, 3.5, 6.5):
        share, n = _tag_coverage(out, t, world["dir"])
        assert n > 400 and share >= 0.9, (style, t, share)


def test_audio_energy_window(world):
    assert 0.0 <= rank.audio_energy(world["clip"], max_s=2.0) <= 1.0


def test_stats_card_text_and_numbers():
    assert autoedit.stats_numbers("Neon Tide", "NOVA K", None) == autoedit.stats_numbers("Neon Tide", "NOVA K", None)   # same song, same number
    plays, minutes = autoedit.stats_numbers("Neon Tide", "NOVA K", 179)
    assert plays == 179 and minutes == round(179 * autoedit.STATS_TRACK_MIN)
    assert autoedit.stats_caption("E85", 179) == "Spotify told me u listened to E85 179 times but i remembered 180"
    p, _ = autoedit.stats_numbers("Other", "X", None)
    assert 100 <= p <= 250


def test_stats_card_is_compact_and_high(tmp_path):
    """Card right under the tag, the line right under the card, smaller than before, nothing in the middle of the frame."""
    from PIL import Image
    png = tmp_path / "card.png"
    autoedit.render_overlay(png, {"artist": "Don Toliver", "song": "E85"}, style="stats_card", plays=179)
    a = np.asarray(Image.open(png).convert("RGBA"))[..., 3]
    assert a[232:252].max() == 0                    # a clear gap between the tag (ends at y 226) and the card
    assert a[270:450, 150:930].mean() > 150         # the card
    rows = np.where(a[480:].max(axis=1) == 255)[0] + 480
    assert rows.min() < 560 and rows.max() < 760    # the line starts just under the card and ends well above the middle
    assert a[760:].max() < 255


def test_stats_card_uses_the_cover_image(tmp_path):
    from PIL import Image
    cover = tmp_path / "cover.jpg"
    Image.new("RGB", (600, 600), (0, 200, 0)).save(cover)
    png = tmp_path / "card.png"
    autoedit.render_overlay(png, {"artist": "Don Toliver", "song": "E85", "cover": str(cover)}, style="stats_card")
    px = np.asarray(Image.open(png).convert("RGBA"))[..., :3].reshape(-1, 3)
    assert ((px[:, 1] > 180) & (px[:, 0] < 40) & (px[:, 2] < 40)).sum() > 100 * 100     # the cover is pasted in
    autoedit.render_overlay(png, {"artist": "Don Toliver", "song": "E85", "cover": str(tmp_path / "missing.jpg")}, style="stats_card")
