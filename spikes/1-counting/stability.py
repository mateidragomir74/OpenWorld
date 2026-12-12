"""Spike 1c: run the real ZoneCounter for ~30 s and log raw vs smoothed readings per update.
usage: stability.py <name> <source> <areas-key> <seconds> [model sliced imgsz max_side]"""
import sys, csv, time, json
sys.path.insert(0, "D:/hackstage"); sys.path.insert(0, "D:/hackstage/spikes/1-counting")
import numpy as np
from app.sensing.counter import ZoneCounter
import areas as A

name, src, key, secs = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
model = sys.argv[5] if len(sys.argv) > 5 else "yolo11m"
sliced = (sys.argv[6] == "1") if len(sys.argv) > 6 else False
imgsz = int(sys.argv[7]) if len(sys.argv) > 7 else 1280
max_side = int(sys.argv[8]) if len(sys.argv) > 8 else 0
zc = ZoneCounter(src, A.AREAS[key], imgsz=imgsz, model=model, sliced=sliced, max_side=max_side)
zc.start(); rows = []; last_t = -1; t0 = None
while t0 is None or time.time() - t0 < secs:
    L = zc.latest()
    if L["counts"] and t0 is None: t0 = time.time()  # the clock starts at the first real update (model load excluded)
    if L["counts"] and L["t"] != last_t:
        last_t = L["t"]; rows.append((L["t"], dict(zc.raw_counts), dict(L["counts"]), L["fps"]))
    time.sleep(0.01)
zc.stop()
keys = list(A.AREAS[key])
with open(f"spikes/1-counting/evidence/stability_{name}.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["t"] + [f"raw_{k}" for k in keys] + [f"smooth_{k}" for k in keys])
    for t, r, s, _ in rows: w.writerow([t] + [r[k] for k in keys] + [s[k] for k in keys])
res = {"n_updates": len(rows), "duration_s": round(rows[-1][0] - rows[0][0], 1), "fps_mean": round(len(rows) / (rows[-1][0] - rows[0][0]), 2), "areas": {}}
for k in keys:
    raw = np.array([r[k] for _, r, _, _ in rows], float); sm = np.array([s[k] for _, _, s, _ in rows], float)
    def maxstep(x):
        d = np.abs(np.diff(x)); den = np.maximum(np.maximum(x[1:], x[:-1]), 1)
        return float((d / den).max() * 100), float(d.max())
    def flips(x):  # up-down reversals of exactly 1 level within consecutive updates
        d = np.diff(x); return int(sum(1 for i in range(len(d) - 1) if d[i] != 0 and d[i + 1] == -d[i] and abs(d[i]) == 1))
    res["areas"][k] = {"raw_mean": round(raw.mean(), 1), "raw_maxstep_pct": round(maxstep(raw)[0], 1), "raw_maxstep_abs": maxstep(raw)[1], "raw_flips": flips(raw),
                       "smooth_maxstep_pct": round(maxstep(sm)[0], 1), "smooth_maxstep_abs": maxstep(sm)[1], "smooth_flips": flips(sm)}
json.dump(res, open(f"spikes/1-counting/evidence/stability_{name}.json", "w"), indent=1)
print(name, json.dumps(res))
try:
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(len(keys), 1, figsize=(9, 2 * len(keys)), sharex=True)
    for a, k in zip(np.atleast_1d(ax), keys):
        a.plot([t for t, *_ in rows], [r[k] for _, r, _, _ in rows], lw=.8, c="#bbb", label="raw")
        a.plot([t for t, *_ in rows], [s[k] for _, _, s, _ in rows], lw=1.6, c="#d33", label="smoothed"); a.set_ylabel(k)
    np.atleast_1d(ax)[0].legend(); np.atleast_1d(ax)[-1].set_xlabel("seconds"); fig.suptitle(name); fig.tight_layout()
    fig.savefig(f"spikes/1-counting/evidence/stability_{name}.png", dpi=90)
except Exception as e:
    print("no plot:", e)
