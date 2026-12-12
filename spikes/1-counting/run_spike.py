"""Spike 1: accuracy (10 frames per clip) and speed (end to end on consecutive video frames) per configuration."""
import sys, json, time, itertools
import cv2, numpy as np, torch
sys.path.insert(0, "spikes/1-counting")
import lib, areas as A, eye

CLIPS = {  # name: (frames prefix, video for timing, downscale-to-1080 variant flag)
    "R": "data/work/R-1080.mp4", "B": "data/work/B8-4k.mp4", "C": "data/work/C-native.mp4"}
SRC_W = {"R": 1920, "B": 3840, "C": 1440}


def infer(model, frame, cfg):
    if cfg["mode"] == "full":
        return lib.detect(model, frame, cfg["imgsz"], cfg.get("conf", 0.25))
    return lib.detect_sliced(model, frame, cfg["imgsz"], 640, 0.2, cfg.get("conf", 0.25))


def shrink(f, long_side):
    h, w = f.shape[:2]; s = long_side / max(h, w)
    return f if s >= 1 else cv2.resize(f, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)


def acc_frames(clip, cfg, model, long_side):
    res = []
    for i in range(10):
        f = shrink(cv2.imread(f"data/work/frames/{clip}_{i}.png"), long_side)
        b, s = infer(model, f, cfg)
        res.append(lib.zone_counts(b, A.AREAS[clip], f.shape[1], f.shape[0]))
    return res


def speed(clip, cfg, model, long_side, n=24):
    cap = cv2.VideoCapture(CLIPS[clip]); ts = []
    torch.cuda.reset_peak_memory_stats()
    for i in range(n + 3):
        t0 = time.perf_counter()
        ok, f = cap.read()
        if not ok:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0); ok, f = cap.read()
        f = shrink(f, long_side)
        b, s = infer(model, f, cfg)
        lib.zone_counts(b, A.AREAS[clip], f.shape[1], f.shape[0])
        if i >= 3: ts.append(time.perf_counter() - t0)
    cap.release()
    return n / sum(ts), torch.cuda.max_memory_allocated() / 2**20


def score(clip, counts):
    if clip == "R":
        errs = []; busiest = 0; within = 0; tot = 0
        for i, c in enumerate(counts):
            gt = eye.R_COUNTS[i]
            for k in gt:
                e = abs(c[k] - gt[k]); errs.append(e); tot += 1
                within += (e <= 2 or e <= 0.15 * gt[k])
            busiest += max(c, key=c.get) == max(gt, key=gt.get) and sorted(c.values())[-1] > sorted(c.values())[-2]
        return {"mae": float(np.mean(errs)), "within_bar_cells": f"{within}/{tot}", "busiest_ok": f"{busiest}/10",
                "total_per_frame": [sum(c.values()) for c in counts]}
    rk = eye.B_RANK if clip == "B" else eye.C_RANK
    exact = top = bottom = 0
    for i, c in enumerate(counts):
        order = sorted(c, key=lambda k: -c[k]); gt = rk[i]
        vals = [c[k] for k in order]
        strict = all(vals[j] > vals[j + 1] for j in range(3))
        exact += (order == gt and strict)
        if clip == "B":
            top += order[0] == gt[0] and vals[0] > vals[1]
        else:  # C: top tier = the two rings, bottom tier = far_edge > arena
            top += set(order[:2]) == {"ring_left", "ring_right"}
        bottom += order[-1] == gt[-1] and vals[-1] < vals[-2]
    out = {"exact_order": f"{exact}/10", "top_ok": f"{top}/10", "emptiest_ok": f"{bottom}/10"}
    if clip == "C":  # exact order but ignoring the toss-up ring_left/ring_right swap
        ok = 0
        for i, c in enumerate(counts):
            order = sorted(c, key=lambda k: -c[k])
            ok += order[2:] == ["far_edge", "arena"] and set(order[:2]) == {"ring_left", "ring_right"}
        out["tiers_ok(rings>far_edge>arena)"] = f"{ok}/10"
    out["counts"] = counts
    return out


if __name__ == "__main__":
    import os
    RES = "spikes/1-counting/evidence/spike_results.json"
    out = json.load(open(RES)) if os.path.exists(RES) else []
    done = {(r["clip"], r["long_side"], r["model"], r["mode"], r["imgsz"], r.get("conf", 0.25)) for r in out}
    dense_cfgs = []
    for mn in ("yolo11n", "yolo11s", "yolo11m"):
        for sz in (640, 1280, 1920):
            dense_cfgs.append(dict(model=mn, mode="full", imgsz=sz))
        for sz in (640, 960):
            dense_cfgs.append(dict(model=mn, mode="sliced", imgsz=sz))
    dense_cfgs.append(dict(model="yolo11m", mode="sliced", imgsz=960, conf=0.15))
    plan = [("R", 1920, dense_cfgs), ("B", 3840, dense_cfgs), ("B", 1920, dense_cfgs), ("C", 2560, dense_cfgs), ("C", 1920, dense_cfgs)]
    for clip, ls, cfgs in plan:
        for cfg in cfgs:
            if (clip, ls, cfg["model"], cfg["mode"], cfg["imgsz"], cfg.get("conf", 0.25)) in done:
                continue
            if ls >= 3840 and cfg["model"] == "yolo11m" and cfg["mode"] == "sliced" and cfg["imgsz"] == 960:
                continue  # 4K + medium + 960 tiles is under 1 update/s; not run
            m = lib.load(cfg["model"])
            infer(m, shrink(cv2.imread(f"data/work/frames/{clip}_0.png"), ls), cfg)  # warm-up
            fps, vram = speed(clip, cfg, m, ls)
            sc = score(clip, acc_frames(clip, cfg, m, ls))
            row = dict(clip=clip, long_side=ls, **cfg, fps=round(fps, 2), vram_mb=round(vram), **sc)
            out.append(row)
            print(clip, ls, cfg["model"], cfg["mode"], cfg["imgsz"], cfg.get("conf", .25), "fps=%.2f vram=%d" % (fps, vram),
                  {k: v for k, v in sc.items() if k not in ("counts", "total_per_frame")}, flush=True)
            json.dump(out, open(RES, "w"), indent=1)
