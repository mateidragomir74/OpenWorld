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
