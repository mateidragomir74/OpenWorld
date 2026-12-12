"""2b SIMULATED phone audio: 10 degraded + muxed fan clips (incl. rotated / HEVC / VFR / drift), offsets vs truth."""
import json, sys, time
from pathlib import Path
import numpy as np, soundfile as sf
sys.path.insert(0, str(Path(__file__).parent))
from spike_2a import *  # noqa
from make_fan_clips import make_fan_clip

FOOT = ROOT / "data/footage"; OUT = ROOT / "data/fan"; OUT.mkdir(exist_ok=True)
def clean_ratio(name, off, dur):
    p = tmp / "clean.wav"; sf.write(p, data[name][int(off * SR): int((off + dur) * SR)], SR)
    return am.find_offset(p, TR[name])["runner_up_ratio"]

SPEC = [  # video, track, level, variant, drift
    ("pexels-35340079", "nova_k_demo", "mild", "plain", 0.0),
    ("pexels-35340079", "miru_demo", "loud", "rotated", 0.0),
    ("pexels-12695733", "ilea_demo", "loud", "hevc", 0.0),
    ("pexels-34059094", "nova_k_demo", "loud", "vfr", 0.0),
    ("pexels-19679435", "miru_demo", "loud", "plain", 0.003),
    ("pexels-857173", "ilea_demo", "loud", "plain", 0.0),
    ("pexels-8087044", "nova_k_demo", "mild", "hevc", 0.0),
    ("pexels-35340079", "ilea_demo", "loud", "vfr", -0.003),
    ("pexels-12695733", "miru_demo", "loud", "rotated", 0.0),
    ("pexels-34059094", "ilea_demo", "brutal", "plain", 0.0),
]
rng = np.random.default_rng(77); rows = []
for i, (v, tn, lvl, var, dr) in enumerate(SPEC):
    vp = FOOT / f"{v}.mp4"
    vd = float(__import__("subprocess").run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(vp)], capture_output=True, text=True).stdout)
    dur = round(min(vd, 12.0), 2)
    while True:
        off = float(rng.uniform(0, META[tn]["duration_s"] - dur - 1))
        if clean_ratio(tn, off, dur) < 0.95: break
    out = OUT / f"fan{i + 1:02d}_{v}_{tn}_{lvl}_{var}.mp4"
    make_fan_clip(vp, TR[tn], off, dur, out, lvl, var, dr, seed=300 + i, tmpdir=tmp)
    t = time.time(); r = am.find_offset(out, TR[tn]); el = time.time() - t
    e = (r["offset_s"] - off) * 1000
    rows.append(dict(clip=out.name, level=lvl, variant=var, drift=dr, true=round(off, 3), found=round(r["offset_s"], 3), err_ms=round(e, 1),
                     conf=round(r["confidence"], 3), ratio=round(r["runner_up_ratio"], 3), ok=abs(e) <= 67, find_s=round(el, 2)))
    print(rows[-1], flush=True)
print("2b (SIMULATED):", sum(r["ok"] for r in rows), "/10 within 67 ms")
json.dump(rows, open(Path(__file__).parent / "results_2b.json", "w"), indent=1)
