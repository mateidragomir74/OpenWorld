"""Runs spike 2a (3 levels), ambiguity, wrong-song and 2b. Writes results.json next to this file."""
import json, sys, time
from pathlib import Path
import numpy as np, soundfile as sf
sys.path.insert(0, str(Path(__file__).parent))
from spike_2a import *  # noqa
from make_fan_clips import make_fan_clip

AMB = 0.95  # clean-cut runner_up_ratio above this = the passage occurs elsewhere in the track

def clean_ratio(name, off, dur):
    """runner_up_ratio of the CLEAN cut against its own track: >0.85 means the cut sits in a repeated passage."""
    y = data[name][int(off * SR): int((off + dur) * SR)]
    p = tmp / "clean.wav"; sf.write(p, y, SR)
    r = am.find_offset(p, TR[name]); return r["runner_up_ratio"]

def equivalent(name, off_true, off_found, dur=8.0):
    """Is the passage at off_found a near-copy of the passage at off_true? (clean vs clean correlation)"""
    a = data[name][int(off_true * SR): int((off_true + dur) * SR)]
    b = data[name][int(off_found * SR): int((off_found + dur) * SR)]
    n = min(len(a), len(b))
    if n < SR: return False
    return float(np.corrcoef(a[:n], b[:n])[0, 1]) > 0.9

def draw(rng, name, unamb, tries=400):
    for _ in range(tries):
        dur = float(rng.uniform(10, 20)); off = float(rng.uniform(0, META[name]["duration_s"] - dur - 0.5))
        amb = clean_ratio(name, off, dur) > AMB
        if amb != unamb: return name, off, dur
    raise RuntimeError("no cut found")

out = {}
names = list(TR)
for t in TR.values(): am.track_features(t)

# ---- 2a: 20 unambiguous cuts per level, 20 random cuts per level
for kind, unamb in (("unambiguous", True), ("random", None)):
    for level in ("mild", "loud", "brutal"):
        rng = np.random.default_rng(11); rows = []
        for i in range(20):
            name = names[i % 3]
            if unamb is None:
                dur = float(rng.uniform(10, 20)); off = float(rng.uniform(0, META[name]["duration_s"] - dur - .5))
            else:
                name, off, dur = draw(rng, name, True)
            r = am.find_offset(cut(name, off, dur, level, 5000 + i, 0.0), TR[name])
            e = r["offset_s"] - off
            rows.append(dict(track=name, off=round(off, 3), dur=round(dur, 1), err_ms=round(e * 1000, 1), conf=round(r["confidence"], 3),
                             ratio=round(r["runner_up_ratio"], 3), within50=abs(e) <= 0.05,
                             on_repeat=(abs(e) > .05 and clean_ratio(name, off, dur) > AMB), clean_ratio=round(clean_ratio(name, off, dur), 2)))
        n_ok = sum(r["within50"] for r in rows); n_rep = sum(r["on_repeat"] for r in rows)
        out[f"2a_{kind}_{level}"] = dict(ok=n_ok, n=20, on_identical_repeat=n_rep, rows=rows)
        print(f"2a {kind:11s} {level:6s}: {n_ok}/20 within 50ms, {n_rep} wrong-but-identical-repeat, max err {max(abs(r['err_ms']) for r in rows):.0f} ms", flush=True); json.dump(out, open(Path(__file__).parent / "results.json", "w"), indent=1)

# ---- drift
rng = np.random.default_rng(12); rows = []
for i in range(20):
    name, off, dur = draw(rng, names[i % 3], True)
    d = [0.003, -0.003][i % 2]
    r = am.find_offset(cut(name, off, dur, "loud", 7000 + i, d), TR[name])
    rows.append(r["offset_s"] - off)
out["2a_drift_loud"] = dict(ok=int((np.abs(rows) <= .05).sum()), n=20, errs_ms=[round(e * 1000, 1) for e in rows])
print("drift +-0.3% loud:", out["2a_drift_loud"]["ok"], "/20", out["2a_drift_loud"]["errs_ms"], flush=True); json.dump(out, open(Path(__file__).parent / "results.json", "w"), indent=1)
am_nodrift = []
rng = np.random.default_rng(12)
for i in range(20):
    name, off, dur = draw(rng, names[i % 3], True)
    d = [0.003, -0.003][i % 2]
    y = data[name][int(off * SR): int((off + dur) * SR)]
    p = cut(name, off, dur, "loud", 7000 + i, d)
    yy = am.decode_mono(p); r = am.match_features(am.features(yy), am.track_features(TR[name]), drift_fit=False)
    am_nodrift.append(r["offset_s"] - off)
out["2a_drift_loud_nofit"] = dict(ok=int((np.abs(am_nodrift) <= .05).sum()), errs_ms=[round(e * 1000, 1) for e in am_nodrift])
print("drift without drift-fit:", out["2a_drift_loud_nofit"]["ok"], "/20", out["2a_drift_loud_nofit"]["errs_ms"], flush=True); json.dump(out, open(Path(__file__).parent / "results.json", "w"), indent=1)

# ---- ambiguity: 12 s cuts fully inside chorus 1 or 2
for level in ("mild", "loud", "brutal"):
    rng = np.random.default_rng(21); rows = []
    for i in range(30):
        name = names[i % 3]
        secs = [s for s in META[name]["sections"] if s[0] == "chorus"]
        ci = i % 2 if i % 6 < 3 else (i + 1) % 2
        k, a, b = secs[ci]
        off = float(rng.uniform(a + .2, b - 12.2))
        r = am.find_offset(cut(name, off, 12.0, level, 9000 + i), TR[name]); e = r["offset_s"] - off
        other = secs[1 - ci]
        rows.append(dict(on_true=abs(e) <= .05, on_other=abs(e - (other[1] - a)) <= .05, conf=r["confidence"], ratio=r["runner_up_ratio"]))
    out[f"ambig_{level}"] = dict(n=30, on_true=sum(r["on_true"] for r in rows), on_other=sum(r["on_other"] for r in rows),
                                 ratio_mean=float(np.mean([r["ratio"] for r in rows])), ratio_min=float(np.min([r["ratio"] for r in rows])))
    print("ambig", level, out[f"ambig_{level}"], flush=True); json.dump(out, open(Path(__file__).parent / "results.json", "w"), indent=1)
ur = [r["ratio"] for r in out["2a_unambiguous_loud"]["rows"]]
out["unamb_loud_ratio"] = dict(mean=float(np.mean(ur)), max=float(np.max(ur)))
print("unambiguous loud ratio mean/max", out["unamb_loud_ratio"], flush=True); json.dump(out, open(Path(__file__).parent / "results.json", "w"), indent=1)

# ---- wrong song
for level in ("mild", "loud", "brutal"):
    right, wrong = [], []
    rng = np.random.default_rng(31)
    for i in range(24):
        name, off, dur = draw(rng, names[i % 3], True)
        c = cut(name, off, dur, level, 11000 + i)
        right.append(am.find_offset(c, TR[name])["confidence"])
        for other in names:
            if other != name: wrong.append(am.find_offset(c, TR[other])["confidence"])
    out[f"wrong_{level}"] = dict(right_min=min(right), right_p10=float(np.percentile(right, 10)), right_median=float(np.median(right)),
                                 wrong_max=max(wrong), wrong_p90=float(np.percentile(wrong, 90)), wrong_median=float(np.median(wrong)))
    print("wrong-song", level, {k: round(v, 3) for k, v in out[f"wrong_{level}"].items()}, flush=True); json.dump(out, open(Path(__file__).parent / "results.json", "w"), indent=1)

json.dump(out, open(Path(__file__).parent / "results.json", "w"), indent=1)
