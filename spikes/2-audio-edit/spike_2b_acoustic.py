"""Spike 2b through real air: play a track out of the laptop's speakers, record it with the laptop's own microphone,
and check that the matcher finds where the recording sits in the track.

This is a real acoustic path (speaker, room, microphone) but NOT a phone and NOT a noisy venue.

Each trial plays: a short sweep tone, half a second of silence, then 14 s of a track from a random position
(half the trials with crowd noise mixed in at the speaker). The sweep is found in the recording to the sample, which
gives the true position of everything after it without knowing the playback delay. A 9.3 s cut of the recording,
starting at a random point after the sweep, is then handed to the same matcher the app uses.

  .venv/Scripts/python.exe spikes/2-audio-edit/spike_2b_acoustic.py [trials] ["Microphone name"]
Writes spikes/2-audio-edit/results_2b_acoustic.json. Recordings stay in data/work/acoustic/ (not in git).
"""
import json, random, subprocess, sys, time
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.signal import chirp, fftconvolve

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
from app.media import audio_match as am  # noqa: E402
from make_fan_clips import crowd_noise  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 10
MIC = sys.argv[2] if len(sys.argv) > 2 else "Microphone Array (AMD Audio Device)"
SR = 44100
WORK = ROOT / "data/work/acoustic"; WORK.mkdir(parents=True, exist_ok=True)
TRACKS = sorted((ROOT / "data/tracks").glob("*.wav"))
rng = random.Random(7); nrng = np.random.default_rng(7)
t = np.arange(int(0.6 * SR)) / SR
SWEEP = (0.5 * chirp(t, 1000, 0.6, 6000) * np.hanning(len(t))).astype(np.float32)
rows = []
for i in range(N):
    track = TRACKS[i % len(TRACKS)]
    y, sr = sf.read(track, dtype="float32", always_2d=True); y = y.mean(axis=1)
    assert sr == SR, sr
    off = rng.uniform(5, len(y) / SR - 20)
    seg = y[int(off * SR): int(off * SR) + 14 * SR].copy()
    noisy = i % 2 == 1
    if noisy:
        n = crowd_noise(len(seg), SR, nrng).astype(np.float32)
        seg = seg + n * (np.sqrt((seg ** 2).mean()) / (np.sqrt((n ** 2).mean()) + 1e-9)) * 0.5  # noise 6 dB under the music
    seg = seg / max(1e-9, np.abs(seg).max()) * 0.8
    play = np.concatenate([np.zeros(int(0.3 * SR), np.float32), SWEEP, np.zeros(int(0.5 * SR), np.float32), seg, np.zeros(int(0.3 * SR), np.float32)])
    pw, rw = WORK / f"play_{i:02d}.wav", WORK / f"rec_{i:02d}.wav"
    sf.write(pw, play, SR)
    total = len(play) / SR
    rec = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "dshow", "-i", f"audio={MIC}", "-t", f"{total + 2.5:.2f}", "-ac", "1", "-ar", str(SR), str(rw)])
    time.sleep(1.0)
    subprocess.run(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(pw)])
    rec.wait(timeout=60)
    r, _ = sf.read(rw, dtype="float32", always_2d=True); r = r.mean(axis=1)
    corr = fftconvolve(r, SWEEP[::-1], mode="valid")
    k = int(np.argmax(np.abs(corr)))
    sweep_strength = float(np.abs(corr[k]) / (np.sqrt((SWEEP ** 2).sum()) * np.sqrt((r[k:k + len(SWEEP)] ** 2).sum()) + 1e-12))
    seg_start = k + len(SWEEP) + int(0.5 * SR)       # recording sample where the track segment begins
    extra = rng.uniform(0.5, 3.0)
    a = seg_start + int(extra * SR)
    cut = r[a: a + int(9.3 * SR)]
    cw = WORK / f"cut_{i:02d}.wav"; sf.write(cw, cut, SR)
    level_db = float(20 * np.log10(np.sqrt((cut ** 2).mean()) + 1e-12))
    m = am.match_track(cw, TRACKS)
    same = am.find_offset(cw, track)
    truth = off + extra
    err_ms = (same["offset_s"] - truth) * 1000
    row = {"trial": i, "track": track.stem, "crowd_noise_added": noisy, "true_offset_s": round(truth, 3), "found_offset_s": round(same["offset_s"], 3),
           "error_ms": round(err_ms, 1), "within_67ms": abs(err_ms) <= 67, "confidence": round(same["confidence"], 3),
           "runner_up_ratio": round(same["runner_up_ratio"], 3), "picked_track": Path(m["track"]).stem if m["track"] else None,
           "right_track": bool(m["track"]) and Path(m["track"]).stem == track.stem, "sweep_found_strength": round(sweep_strength, 3),
           "recording_level_db": round(level_db, 1)}
    rows.append(row); print(row, flush=True)
ok = [r for r in rows if r["sweep_found_strength"] >= 0.3]
out = {"microphone": MIC, "trials": N, "trials_where_the_sweep_was_heard": len(ok),
       "within_67ms": sum(r["within_67ms"] for r in ok), "right_track": sum(r["right_track"] for r in ok),
       "note": "laptop speakers to laptop microphone in a quiet room; not a phone, not a venue", "rows": rows}
(Path(__file__).parent / "results_2b_acoustic.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print(json.dumps({k: v for k, v in out.items() if k != "rows"}))
