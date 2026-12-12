"""2a synthetic: 20 random cuts per difficulty level, recover offsets. Also ambiguity + wrong-song."""
import json, sys, tempfile, time
from pathlib import Path
import numpy as np, soundfile as sf
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
from app.media import audio_match as am
from make_fan_clips import degrade_audio

TR = {n: ROOT / "data" / "tracks" / f"{n}.wav" for n in ("nova_k_demo", "miru_demo", "ilea_demo")}
META = json.loads((ROOT / "data/tracks/tracks_meta.json").read_text())
tmp = Path(tempfile.mkdtemp(dir=ROOT / "data/tmp"))
data = {n: sf.read(p, dtype="float32")[0] for n, p in TR.items()}
SR = 44100

def cut(name, off, dur, level, seed, drift=0.0):
    y = data[name][int(off * SR): int((off + dur) * SR)]
    d = degrade_audio(y, SR, level, drift, np.random.default_rng(seed))
    p = tmp / f"c{seed}.wav"; sf.write(p, d, SR); return p

def run_levels(drift=0.0, n=20, seed0=0):
    res = {}
    for level in ("mild", "loud", "brutal"):
        rng = np.random.default_rng(100 + seed0); errs = []; confs = []; t0 = time.time()
        for i in range(n):
            name = list(TR)[i % 3]; dur = rng.uniform(10, 20)
            off = rng.uniform(0, META[name]["duration_s"] - dur - 0.5)
            r = am.find_offset(cut(name, off, dur, level, 1000 * seed0 + i, drift), TR[name])
            errs.append(r["offset_s"] - off); confs.append((r["confidence"], r["runner_up_ratio"]))
        errs = np.array(errs)
        ok = int((np.abs(errs) <= 0.05).sum())
        res[level] = dict(ok=ok, n=n, max_err_ms=float(np.abs(errs).max() * 1000), median_err_ms=float(np.median(np.abs(errs)) * 1000),
                          conf_min=min(c[0] for c in confs), ratio_max=max(c[1] for c in confs), s_per_call=(time.time() - t0) / n,
                          errs_ms=[round(float(e) * 1000, 1) for e in errs])
        print(level, {k: v for k, v in res[level].items()}, flush=True)
    return res

if __name__ == "__main__":
    drift = float(sys.argv[1]) if len(sys.argv) > 1 else 0.0
    for t in TR.values(): am.track_features(t)
    run_levels(drift)
