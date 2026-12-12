"""The app's own live counter on a simulator video, scored against the simulator's exact counts.

  python sim/bench/live_app.py <run> [<run> ...] [--loops 2] [--window 3] [--max-side 1920] [--tag _1920]

For each run (data/sim/<run>/: video.mp4, truth.csv, areas.json from sim/bench/capture.py):
  1. a head-blob camera config like the app's: the front pen and back area ground quads from areas.json, their sizes from
     the world polygons, sand reference outside the areas, dense.py defaults;
  2. calibration as the benchmark does it: blobs on the 4 labelled frames at 5, 15, 27 and 43 s paired with the true counts;
  3. `app.sensing.counter.ZoneCounter` started on the video exactly as the server starts it (real-time playback at the video's
     own frame rate, the counting thread takes the newest frame when it is free, `Smoother(window)`), for `--loops` loops;
  4. every published update is matched to the video frame it counted (`latest()["frame"]`) and timed at that frame's time
     plus the mean processing time per update (when the number shows up in the app), then scored per loop with the
     benchmark's `analyse` (same bars: ranking 8 of 10, crowded line within 3 s, no flicker in the hold).
Writes data/sim/<run>/live_app.json and live_app.png. Calibration frames come from the same video (as at install time).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
import evaluate as E  # noqa: E402
from app.sensing.counter import ZoneCounter, _HeadBlobs  # noqa: E402

CAL_TIMES = (5.0, 15.0, 27.0, 43.0)


def headblob_config(run_dir: Path) -> tuple[dict, dict]:
    a = json.loads((run_dir / "areas.json").read_text())
    areas, size = {}, {}
    for z in E.ZONES:
        areas[z] = a[z]["ground"]
        wp = np.array(a[z]["ground_poly_world_m"])
        size[z] = [float(np.ptp(wp[:, 0])), float(np.ptp(wp[:, 1]))]
    return areas, {"size_m": size, "kappa": 0.9, "ref": "outside", "ref_top": 0.30, "params": {}}


def calibrate(run_dir: Path, areas: dict, hb_cfg: dict, truth: dict, fps: float) -> dict:
    hb = _HeadBlobs(areas, hb_cfg)
    want = {int(round(t * fps)): t for t in CAL_TIMES}
    cap = cv2.VideoCapture(str(run_dir / "video.mp4"))
    anchors, f = {z: [] for z in E.ZONES}, 0
    while cap.grab() and f <= max(want):
        if f in want:
            _, raw, _ = hb.measure(cap.retrieve()[1])
            for z in E.ZONES:
                anchors[z].append([raw[z], float(truth[f"{z}_count"][f])])
        f += 1
    cap.release()
    return anchors


def record(run_dir: Path, areas: dict, hb_cfg: dict, window: int, seconds: float) -> list[dict]:
    zc = ZoneCounter(str(run_dir / "video.mp4"), areas, method="headblob", headblob=hb_cfg, smooth_window=window)
    zc.start()
    rows, last_t = [], None
    try:
        end = time.time() + seconds
        while time.time() < end:
            lt = zc.latest()
            if lt["counts"] and lt["t"] != last_t and lt["frame"] >= 0:
                last_t = lt["t"]
                rows.append({"wall": time.time(), "t_app": lt["t"], "frame": lt["frame"], "counts": lt["counts"], "raw": lt["raw"], "fps": lt["fps"]})
            time.sleep(0.02)
    finally:
        zc.stop()
    if zc.last_error:
        print("   counter error:", zc.last_error)
    return rows


def split_loops(rows):
    loops, cur = [], []
    for r in rows:
        if cur and r["frame"] < cur[-1]["frame"] - 5:       # the video wrapped around
            loops.append(cur)
            cur = []
        cur.append(r)
    if cur:
        loops.append(cur)
    return loops


def score(run: str, loop: list[dict], delay: float):
    ctx = E.Ctx(run, 3.0)
    fr = np.array([r["frame"] for r in loop])
    ctx.idx = list(fr)
    ctx.t = fr / ctx.fps + delay
    ctx.phase = np.array([E.phase_of(x) for x in ctx.t])
    ctx.true = {z: ctx.truth[f"{z}_count"][fr] for z in E.ZONES}
    ctx.vis = {z: ctx.truth[f"{z}_visible"][fr] for z in E.ZONES}
    raw = {z: np.array([float(r["raw"][z]) for r in loop]) for z in E.ZONES}
    est = {z: np.array([float(r["counts"][z]) for r in loop]) for z in E.ZONES}
    return E.analyse(ctx, raw, est, delay), ctx, raw, est


def flicker_after_flag(ctx, est, line):
    """Crossings of the crowded line in the hold (20-35 s) AFTER the reading first rose above it (from 10 s on): the
    benchmark's hold count also counts a late first arrival (truth crosses at about 19.3 s), this one does not."""
    t, x = ctx.t, est["front"]
    t_up = E.first_cross(t, x, line, True, 10, 45)
    if t_up is None:
        return None
    m = (t >= max(t_up, 20)) & (t <= 35)
    return E.crossings(x[m], line) if m.sum() > 1 else 0


def plot(path, run, scored, truth, fps):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
    tt = np.arange(len(truth["front_count"])) / fps
    colors = {"calm": "#e8f0e8", "surge": "#f6ecd6", "hold": "#e6e8f6", "dispersal": "#f3e0e0"}
    for ax, z in zip(axs, E.ZONES):
        for p, a, b in E.PHASES:
            ax.axvspan(a, b, color=colors[p], alpha=.8, lw=0)
            ax.text((a + b) / 2, 1.01, p, transform=ax.get_xaxis_transform(), ha="center", fontsize=9)
        ax.plot(tt, truth[f"{z}_count"], color="black", lw=2, label="truth (simulator)")
        for i, (res, ctx, raw, est) in enumerate(scored):
            ax.step(ctx.t, est[z], where="post", lw=1.6, color=["#1060c0", "#d07020", "#2a9d4a"][i % 3], label=f"app reading, loop {i + 1}")
        if z == "front":
            ax.axhline(scored[0][0]["crowded"]["line_people"], color="red", ls="--", lw=1, label="crowded line")
        ax.set_title(f"{run}: the app's live head-blob reading, {z}", fontsize=10, pad=14)
        ax.set_ylabel("people")
        ax.grid(alpha=.3)
        ax.legend(loc="upper left", fontsize=8, ncol=4)
    axs[1].set_xlabel("video time (s)")
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--loops", type=int, default=2)
    ap.add_argument("--window", type=int, default=3)
    ap.add_argument("--max-side", type=int, default=0, help="count on frames shrunk to this long side (0: full 4K)")
    ap.add_argument("--area-max-side", default="", help="per area, e.g. back=1920 (front stays at --max-side)")
    ap.add_argument("--tag", default="", help="suffix for the output files (live_app<tag>.json/png)")
    ap.add_argument("--rescore", action="store_true", help="score the recorded updates of an earlier run again (no recording)")
    a = ap.parse_args()
    summary = {}
    for run in a.runs:
        d = E.DATA / run
        rows_t = list(csv.DictReader(open(d / "truth.csv")))
        truth = {k: np.array([float(r[k]) for r in rows_t]) for k in rows_t[0]}
        fps = cv2.VideoCapture(str(d / "video.mp4")).get(cv2.CAP_PROP_FPS)
        dur = len(rows_t) / fps
        areas, hb = headblob_config(d)
        if a.rescore:
            old = json.loads((d / f"live_app{a.tag}.json").read_text())
            hb["anchors"], a.window, a.max_side = old["anchors"], old["window"], old.get("max_side", 0)
            rows = json.load(open(d / f"live_app{a.tag}_updates.json"))
            print(f"== {run} (rescored): anchors {hb['anchors']}", flush=True)
        else:
            if a.max_side:
                hb["max_side"] = a.max_side
            if a.area_max_side:
                hb["area_max_side"] = {k: int(v) for k, v in (kv.split("=") for kv in a.area_max_side.split(","))}
            hb["anchors"] = calibrate(d, areas, hb, truth, fps)
            print(f"== {run}: {dur:.0f} s at {fps:.0f} fps, anchors {hb['anchors']}", flush=True)
            rows = record(d, areas, hb, a.window, dur * a.loops + 4)
        rising = {z: [q[1] for q in sorted(hb["anchors"][z][:3])] == sorted(q[1] for q in hb["anchors"][z][:3]) for z in E.ZONES}
        loops = [lp for lp in split_loops(rows) if len(lp) > 10]
        ups = float(np.median([r["fps"] for r in rows if r["fps"]]))
        delay = 1.0 / ups
        scored = [score(run, lp, delay) for lp in loops]
        out = {"run": run, "window": a.window, "max_side": a.max_side, "area_max_side": a.area_max_side, "anchors_in_order_calm_surge_packed": rising, "updates_per_s": round(ups, 2), "delay_s": round(delay, 2), "anchors": hb["anchors"], "loops": []}
        for i, (res, ctx, raw, est) in enumerate(scored):
            v = res["verdict"]
            cr = res["crowded"]
            first = float(ctx.t[0])
            L = {"loop": i + 1, "updates": len(ctx.t), "covers_s": [round(first, 1), round(float(ctx.t[-1]), 1)],
                 "front_mape_pct": res["mape_pct"]["front"], "back_mape_pct": res["mape_pct"]["back"], "front_bias_pct": res["bias_pct"]["front"],
                 "crowded": cr, "ranking": res["ranking_share_correct"]["smoothed_estimate"], "dispersal_front": res["dispersal_front"],
                 "verdict": {k: x["pass"] for k, x in v.items()}, "verdict_values": {k: x["value"] for k, x in v.items()},
                 "flicker_after_flag": flicker_after_flag(ctx, est, cr["line_people"])}
            out["loops"].append(L)
            print(f"   loop {i + 1}: {len(ctx.t)} updates from {first:.1f} s; front error calm/surge/hold/disp {list(res['mape_pct']['front'].values())}%, "
                  f"crowded lag {cr['lag_s']} s, hold crossings {cr['hold_crossings_of_line']} (after the flag: {L['flicker_after_flag']}), ranking {v['ranking_8_of_10']['value']}, "
                  f"pass {[k for k, x in v.items() if x['pass']]}, fail {[k for k, x in v.items() if not x['pass']]}", flush=True)
        (d / f"live_app{a.tag}.json").write_text(json.dumps(out, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
        if not a.rescore:
            json.dump(rows, open(d / f"live_app{a.tag}_updates.json", "w"))
        if not all(rising.values()):
            print(f"   WARNING anchors not in order (calm < surge < packed blobs): {rising}; this run scores a broken map", flush=True)
        plot(d / f"live_app{a.tag}.png", run, scored, truth, fps)
        summary[run] = out
    print(json.dumps({r: {"updates_per_s": s["updates_per_s"], "loops": [lp["verdict"] for lp in s["loops"]]} for r, s in summary.items()}, indent=1))


if __name__ == "__main__":
    main()
