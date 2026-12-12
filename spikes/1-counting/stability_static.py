"""Spike 1c: stability of the real ZoneCounter on a clip, raw vs smoothed readings.

Default (no arguments) = the original made-up static dense scene, writes evidence/stability_static_dense.{json,csv}:
  ffmpeg -ss 6 -i data/footage/pexels-35386384-6to18s-4k.mp4 -frames:v 1 data/work/static_dense_frame.png
  ffmpeg -loop 1 -framerate 15 -i data/work/static_dense_frame.png -vf "noise=alls=8:allf=t" -t 34 -c:v h264_nvenc -b:v 30M data/footage/static-dense-35386384-34s.mp4
  .venv/Scripts/python.exe spikes/1-counting/stability_static.py

Generalised (real clips):  stability_static.py --source data/footage/X.mp4 --areas-file spikes/1-counting/areas_fixed.json
    --areas-key X --tag X [--seconds 30] [--line-pct 4]
  The run is capped at the clip length minus 1 s (the counter loops files; the wrap must not enter the series).
  "Crowded" line per area = median of its smoothed readings * (1 + line-pct/100) (a deliberately tight line);
  crossings = times the series goes from one side of the line to the other. Reversals = a change undone by the next change.
  Detector settings come from app/config/camera.json (the real config) unless overridden (--model --imgsz --sliced 0/1).
  Output: evidence/stability_<tag>.{json,csv}, includes peak GPU memory (torch, this process).
"""
import argparse, csv, json, sys, time
from pathlib import Path
import cv2, numpy as np
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app.sensing.counter import ZoneCounter

ap = argparse.ArgumentParser()
ap.add_argument("positional", nargs="*")  # old usage: [source] [busy]
ap.add_argument("--source"); ap.add_argument("--areas-file"); ap.add_argument("--areas-key"); ap.add_argument("--tag")
ap.add_argument("--seconds", type=float, default=30.0); ap.add_argument("--line-pct", type=float, default=None)
ap.add_argument("--model"); ap.add_argument("--imgsz", type=int); ap.add_argument("--sliced", type=int)
a = ap.parse_args()
cfg = json.loads((ROOT / "app/config/camera.json").read_text(encoding="utf-8"))
generic = a.source is not None
SRC = a.source or (a.positional[0] if a.positional else "data/footage/static-dense-35386384-34s.mp4")
areas = cfg["areas"]
if a.areas_file:
    areas = json.loads(Path(a.areas_file).read_text())[a.areas_key]
model = a.model or cfg["model"]; imgsz = a.imgsz or cfg["imgsz"]; sliced = bool(cfg["sliced"] if a.sliced is None else a.sliced)
tag = a.tag or "static_dense"
if generic:
    cap = cv2.VideoCapture(str(ROOT / SRC) if not Path(SRC).is_absolute() else SRC)
    dur = cap.get(cv2.CAP_PROP_FRAME_COUNT) / (cap.get(cv2.CAP_PROP_FPS) or 25); res = f"{int(cap.get(3))}x{int(cap.get(4))}"; cap.release()
    seconds = min(a.seconds, dur - 1.0)
else:
    seconds, dur, res = a.seconds, None, None
    fest = json.loads((ROOT / "app/config/festival.json").read_text(encoding="utf-8"))
    CAP = {"front": 4000, "back": 5000}
    BUSY = float(a.positional[1]) if len(a.positional) > 1 else 0.60; CROWDED = fest["thresholds"]["crowded"]
import torch
torch.cuda.reset_peak_memory_stats()
zc = ZoneCounter(SRC, areas, imgsz=imgsz, model=model, sliced=sliced, max_side=cfg["max_side"])
zc.start(); rows = []; last_t = -1; t0 = None; fps_seen = []
while t0 is None or time.time() - t0 < seconds:
    L = zc.latest()
    if L["counts"] and t0 is None:
        t0 = time.time()
    if L["counts"] and L["t"] != last_t:
        last_t = L["t"]; rows.append((round(time.time() - t0, 2), dict(zc.raw_counts), dict(L["counts"]))); fps_seen.append(L["fps"])
    time.sleep(0.01)
zc.stop()
peak_mb = round(torch.cuda.max_memory_allocated() / 2**20)


def changes(x):
    return int((np.diff(x) != 0).sum())


def reversals(x):  # a change that is undone by the very next change (A -> B -> A)
    x = list(x); seq = [x[0]] + [b for p, b in zip(x, x[1:]) if b != p]
    return sum(1 for i in range(len(seq) - 2) if seq[i] == seq[i + 2])


def crossings(x, line):
    s = np.asarray(x) >= line
    return int((s[1:] != s[:-1]).sum())


out = {"source": SRC, "model": model, "imgsz": imgsz, "sliced": sliced, "clip_seconds": dur, "resolution": res, "seconds": rows[-1][0],
       "updates": len(rows), "updates_per_s": round(len(rows) / rows[-1][0], 2), "peak_gpu_mb_torch": peak_mb, "areas": {}}
if not generic:
    out.update(busy_threshold=BUSY, crowded_threshold=CROWDED)
else:
    out["line_rule"] = f"median smoothed reading + {a.line_pct if a.line_pct is not None else 4}%"
pct = 4.0 if a.line_pct is None else a.line_pct
for k in areas:
    raw = np.array([r[k] for _, r, _ in rows], float); sm = np.array([s[k] for _, _, s in rows], float)
    d = {"raw_min": raw.min(), "raw_max": raw.max(), "smooth_min": sm.min(), "smooth_max": sm.max(),
         "raw_value_changes": changes(raw), "smooth_value_changes": changes(sm),
         "raw_value_reversals": reversals(raw), "smooth_value_reversals": reversals(sm)}
    if generic:
        line = float(np.median(sm)) * (1 + pct / 100); line = max(line, float(np.median(sm)) + 0.5)  # at least half a head above the median
        d.update(line=round(line, 2), median_smooth=float(np.median(sm)), raw_crossings=crossings(raw, line), smooth_crossings=crossings(sm, line))
    else:
        def level(heads):
            f = heads * cfg["scale"][k] / CAP[k]
            return 2 if f >= CROWDED else 1 if f >= BUSY else 0
        lr = [level(v) for v in raw]; ls = [level(v) for v in sm]
        d.update(raw_level_changes=changes(np.array(lr)), smooth_level_changes=changes(np.array(ls)),
                 raw_level_reversals=reversals(lr), smooth_level_reversals=reversals(ls),
                 fill_pct_smooth=[round(sm.min() * cfg["scale"][k] / CAP[k] * 100, 1), round(sm.max() * cfg["scale"][k] / CAP[k] * 100, 1)])
    out["areas"][k] = d
ev = ROOT / "spikes/1-counting/evidence"
with open(ev / f"stability_{tag}.csv", "w", newline="") as f:
    w = csv.writer(f); keys = list(areas); w.writerow(["t"] + [f"raw_{k}" for k in keys] + [f"smooth_{k}" for k in keys])
    for t, r, s in rows:
        w.writerow([t] + [r[k] for k in keys] + [s[k] for k in keys])
(ev / f"stability_{tag}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print(json.dumps(out, indent=1))
