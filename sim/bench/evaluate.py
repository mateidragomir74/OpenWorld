"""Evaluate people-count estimators on a captured run (data/sim/<run>) against exact truth.

  python sim/bench/evaluate.py <run> [--estimators detector,headblob] [--samples-per-s 3] [--redetect]

Estimators are plug-ins with one interface:
    class Est:  name; smooth_first: bool
        def prepare(self, ctx)                       # once per run (load model, build areas)
        def measure(self, frame_bgr, ctx) -> {zone: float}        # raw measure per zone for one frame
        def calibrate(self, ctx, samples) -> None    # fit the measure -> people map (see each class for what it may use)
        def to_people(self, zone, x) -> float
The pipeline smooths with the app's real Smoother (window 7) either before the scale (detector, as the app and spike 5 do) or after the map
(headblob, as spike 6 did), and compares with truth.csv. Writes results.json, series.csv and series.png into the run folder.
Nothing about the estimators is tuned to the simulator: detector settings are those of app/config/camera.json, the head-blob code is
app/sensing/dense.py (moved there unchanged from spikes/6-dense-measure/dense.py) with its default parameters.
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
SIM = HERE.parent
REPO = SIM.parent
DATA = REPO / "data" / "sim"
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "spikes" / "6-dense-measure"))
sys.path.insert(0, str(HERE))
from scen import PHASES  # noqa: E402

ZONES = ("front", "back")


# ------------------------------------------------------------------ run context
class Ctx:
    def __init__(self, run: str, samples_per_s: float):
        self.run = run
        self.dir = DATA / run
        self.scn = json.loads((self.dir / "scenario.json").read_text())
        self.areas = json.loads((self.dir / "areas.json").read_text())
        self.fps = self.scn.get("capture_fps", 10)
        rows = list(csv.DictReader(open(self.dir / "truth.csv")))
        self.truth = {k: np.array([float(r[k]) for r in rows]) for k in rows[0]}
        self.nframes = len(rows)
        self.every = max(1, round(self.fps / samples_per_s))
        self.idx = list(range(0, self.nframes, self.every))
        self.t = np.array([i / self.fps for i in self.idx])
        im = cv2.imread(str(self.dir / "frames" / "00000.jpg"))
        if im is None:                      # frames deleted after evaluation: the kept hold frame has the same size
            im = cv2.imread(str(self.dir / "hold_frame.jpg"))
        self.h, self.w = im.shape[:2]
        self.true = {z: self.truth[f"{z}_count"][self.idx] for z in ZONES}
        self.vis = {z: self.truth[f"{z}_visible"][self.idx] for z in ZONES}
        self.phase = np.array([phase_of(x) for x in self.t])
        self.packed = float(np.median(self.truth["front_count"][[i for i in range(self.nframes) if 20 <= i / self.fps < 35]]))

    def frame(self, i):
        return cv2.imread(str(self.dir / "frames" / f"{i:05d}.jpg"))


def phase_of(t):
    for n, a, b in PHASES:
        if a <= t < b:
            return n
    return PHASES[-1][0]


# ------------------------------------------------------------------ estimator 1: the detector the app used before 12 Dec (baseline)
class Detector:
    name = "detector"
    smooth_first = True

    def prepare(self, ctx):
        from detector_baseline import SETTINGS, Detector as YoloDetector
        # the settings app/config/camera.json had while the app used the detector (it now counts with head blobs)
        c = SETTINGS
        self.det = YoloDetector(c["model"], "cuda", c["imgsz"], c["sliced"], c["tile"], c["conf"])
        self.polys = {z: ctx.areas[z]["body"] for z in ZONES}    # polygon at 0.9 m, where a detection box centre lies (as spike 5)
        self.max_side = 0

    def measure(self, frame, ctx):
        from app.sensing.counter import count_in_areas
        if self.max_side:
            sc = self.max_side / max(frame.shape[:2])
            if sc < 1:
                frame = cv2.resize(frame, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
        h, w = frame.shape[:2]
        b = self.det.detect(frame)
        self.last_boxes = len(b)
        pts = np.column_stack([(b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2]) if len(b) else np.zeros((0, 2))
        return {k: float(v) for k, v in count_in_areas(pts, self.polys, w, h).items()}

    def calibrate(self, ctx, samples):
        """Scale per zone = people per detection, fitted on the calm phase only (true count over detections, as spike 5)."""
        calm = ctx.phase == "calm"
        self.scale = {}
        for z in ZONES:
            raw = np.array([s[z] for s in samples])
            self.scale[z] = float(ctx.true[z][calm].sum() / max(raw[calm].sum(), 1.0))
        self.calibration = {"frames_used": "calm phase only (samples with t < 10 s: %d)" % int(calm.sum()), "scale_people_per_detection": self.scale}

    def to_people(self, z, x):
        return x * self.scale[z]


# ------------------------------------------------------------------ estimator 2: head blobs (spike 6, dense.py)
class HeadBlob:
    name = "headblob"
    smooth_first = False
    CAL_TIMES = (5.0, 15.0, 27.0, 43.0)     # the 4 labelled frames: calm, mid-surge, packed hold, late dispersal (no empty-site frame)

    def prepare(self, ctx):
        from app.sensing import dense as D          # the app's own copy, the one the live counter runs
        from app.sensing.dense import ref_mask_outside
        self.D = D
        self.areas = {}
        for z in ZONES:
            a = ctx.areas[z]
            wp = np.array(a["ground_poly_world_m"])
            size = (float(np.ptp(wp[:, 0])), float(np.ptp(wp[:, 1])))
            self.areas[z] = D.Area.from_norm(z, a["ground"], size, (ctx.w, ctx.h))
        self.ref_mask = ref_mask_outside(self.areas, (ctx.w, ctx.h), 0.30)

    def measure(self, frame, ctx):
        r = self.D.measure_frame(frame, self.areas, self.ref_mask, None, with_texture=False)
        return {z: float(r[z]["blobs"]) for z in ZONES}

    def calibrate(self, ctx, samples):
        from app.sensing.dense import fit_map
        pick = [int(np.argmin(np.abs(ctx.t - t))) for t in self.CAL_TIMES]
        self.cal_idx = pick
        self.maps = {z: fit_map([samples[j][z] for j in pick], [ctx.true[z][j] for j in pick]) for z in ZONES}
        self.calibration = {"labelled_frames": [{"t_s": float(ctx.t[j]), "true": {z: float(ctx.true[z][j]) for z in ZONES}} for j in pick],
                            "note": "piecewise-linear map blobs -> people per zone through these 4 labelled frames of the same run, no empty frame"}

    def to_people(self, z, x):
        return float(self.maps[z](x))


ESTIMATORS = {"detector": Detector, "headblob": HeadBlob}


# ------------------------------------------------------------------ analysis
def spearman(a, b):
    from scipy.stats import spearmanr
    if np.ptp(a) == 0 or np.ptp(b) == 0:
        return None
    return float(spearmanr(a, b)[0])


def crossings(x, line):
    s = np.sign(np.asarray(x) - line)
    s[s == 0] = 1
    return int(np.sum(s[1:] != s[:-1]))


def first_cross(t, x, line, up, lo, hi=1e9):
    for j in range(1, len(t)):
        if lo <= t[j] <= hi and ((up and x[j - 1] < line <= x[j]) or (not up and x[j - 1] >= line > x[j])):
            return float(t[j])
    return None


def analyse(ctx, raw, est, est_est_time):
    """raw / est: {zone: array over samples}. est is the smoothed people estimate."""
    from app.sensing.counter import Smoother  # noqa: F401  (documented dependency)
    t, ph = ctx.t, ctx.phase
    out = {"n_samples": len(t), "samples_per_s": round(1 / (t[1] - t[0]), 2)}
    out["detection_share_by_phase"] = {z: {p: round(float(raw[z][ph == p].sum() / max(ctx.true[z][ph == p].sum(), 1)), 4) for p, _, _ in PHASES} for z in ZONES}
    out["raw_measure_mean_by_phase"] = {z: {p: round(float(raw[z][ph == p].mean()), 2) for p, _, _ in PHASES} for z in ZONES}
    out["finds_5pct_of_pen_when_calm"] = bool(out["detection_share_by_phase"]["front"]["calm"] >= 0.05)   # detector only: below this its calm-fitted scale is not meaningful
    out["spearman_raw_vs_true"] = {z: spearman(raw[z], ctx.true[z]) for z in ZONES}
    out["spearman_raw_vs_true"]["both_zones_pooled"] = spearman(np.concatenate([raw[z] for z in ZONES]), np.concatenate([ctx.true[z] for z in ZONES]))
    out["spearman_estimate_vs_true"] = {z: spearman(est[z], ctx.true[z]) for z in ZONES}
    out["mape_pct"] = {z: {p: round(float(100 * np.mean(np.abs(est[z] - ctx.true[z])[ph == p] / np.maximum(ctx.true[z][ph == p], 1))), 1) for p, _, _ in PHASES} for z in ZONES}
    out["bias_pct"] = {z: {p: round(float(100 * np.mean((est[z] - ctx.true[z])[ph == p]) / max(np.mean(ctx.true[z][ph == p]), 1)), 1) for p, _, _ in PHASES} for z in ZONES}
    allm = {z: round(float(100 * np.mean(np.abs(est[z] - ctx.true[z]) / np.maximum(ctx.true[z], 1))), 1) for z in ZONES}
    out["mape_pct_all"] = allm
    # ranking: is the fuller zone (by true count) the fuller zone by estimate?
    truth_front = ctx.true["front"] > ctx.true["back"]
    ok = (est["front"] > est["back"]) == truth_front
    ok_raw = (raw["front"] > raw["back"]) == truth_front
    out["ranking_share_correct"] = {"smoothed_estimate": {"all": round(float(ok.mean()), 3), **{p: round(float(ok[ph == p].mean()), 3) for p, _, _ in PHASES}},
                                    "raw_measure_scaled": None}
    out["truth_front_fuller_share"] = {p: round(float(truth_front[ph == p].mean()), 3) for p, _, _ in PHASES}
    # crowded line: 85% of the packed (hold) true count; truth at the full capture rate
    line = 0.85 * ctx.packed
    tt = np.arange(ctx.nframes) / ctx.fps
    tf = ctx.truth["front_count"]
    t_true = first_cross(tt, tf, line, True, 10, 35)
    t_est = first_cross(t, est["front"], line, True, 10, 45)
    hold = ph == "hold"
    cr = crossings(est["front"][hold], line)
    above = float(np.mean(est["front"][hold] >= line))
    out["crowded"] = {"line_people": round(line, 1), "truth_cross_s": t_true, "estimate_cross_s": t_est,
                      "lag_s": None if (t_true is None or t_est is None) else round(t_est - t_true, 2),
                      "hold_crossings_of_line": cr, "hold_share_above_line": round(above, 3),
                      "estimate_max_in_hold": round(float(est["front"][hold].max()), 1)}
    # dispersal: true drop vs measured drop (front), mean of the last 3 s of the hold against the last 3 s of the run
    def mean_between(x, a, b):
        m = (t >= a) & (t < b)
        return float(x[m].mean())
    t_end = float(t[-1]) + 1 / out["samples_per_s"]
    a0, a1 = 32, 35
    out["dispersal_front"] = {"true_before": round(mean_between(ctx.true["front"], a0, a1), 1), "true_after": round(mean_between(ctx.true["front"], t_end - 3, t_end), 1),
                              "est_before": round(mean_between(est["front"], a0, a1), 1), "est_after": round(mean_between(est["front"], t_end - 3, t_end), 1)}
    d = out["dispersal_front"]
    d["true_drop"] = round(d["true_before"] - d["true_after"], 1)
    d["est_drop"] = round(d["est_before"] - d["est_after"], 1)
    out["updates_per_s"] = round(1 / est_est_time, 2) if est_est_time else None
    out["seconds_per_update"] = round(est_est_time, 3)
    # verdict against the team's bars
    v = {}
    r = out["ranking_share_correct"]["smoothed_estimate"]["all"]
    v["ranking_8_of_10"] = {"value": r, "pass": r >= 0.8}
    lag = out["crowded"]["lag_s"]
    v["crowded_within_3s"] = {"value": lag, "pass": lag is not None and lag <= 3.0}
    if cr == 0 and above < 0.5:
        v["no_flicker_in_hold"] = {"value": "0 crossings but never crowded", "pass": False}
    else:
        v["no_flicker_in_hold"] = {"value": cr, "pass": cr == 0 and above >= 0.9}
    out["verdict"] = v
    return out


def run_estimator(ctx, E, redetect=False):
    est = E()
    cache = ctx.dir / f"measure_cache_{est.name}.json"
    est.prepare(ctx)
    samples, per_update = None, None
    if cache.exists() and not redetect:
        c = json.loads(cache.read_text())
        if c["idx"] == ctx.idx:
            samples, per_update = c["samples"], c["seconds_per_update"]
    if samples is None:
        samples = []
        est.measure(ctx.frame(ctx.idx[0]), ctx)        # warm-up (model load, cudnn) not timed
        t0 = time.time()
        for n, i in enumerate(ctx.idx):
            samples.append(est.measure(ctx.frame(i), ctx))
            if n and n % 40 == 0:
                print(f"    {est.name}: {n}/{len(ctx.idx)} samples, {(time.time() - t0) / n:.2f} s each", flush=True)
        per_update = (time.time() - t0) / len(ctx.idx)
        cache.write_text(json.dumps({"idx": ctx.idx, "samples": samples, "seconds_per_update": per_update}))
    est.calibrate(ctx, samples)
    from app.sensing.counter import Smoother
    raw = {z: np.array([s[z] for s in samples]) for z in ZONES}
    sm = {z: Smoother(window=7) for z in ZONES}
    people = {}
    for z in ZONES:
        if est.smooth_first:
            people[z] = np.array([est.to_people(z, sm[z].update(float(x))) for x in raw[z]])
        else:
            people[z] = np.array([sm[z].update(est.to_people(z, float(x))) for x in raw[z]], float)
    unsm = {z: np.array([est.to_people(z, float(x)) for x in raw[z]]) for z in ZONES}
    res = analyse(ctx, raw, people, per_update)
    res["estimator"] = est.name
    res["calibration"] = est.calibration
    # raw (unsmoothed) ranking for reference
    tf = ctx.true["front"] > ctx.true["back"]
    res["ranking_share_correct"]["raw_measure_scaled"] = round(float(((unsm["front"] > unsm["back"]) == tf).mean()), 3)
    return res, dict(raw=raw, unsm=unsm, est=people)


def plot(ctx, series, res, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
    colors = {"calm": "#e8f0e8", "surge": "#f6ecd6", "hold": "#e6e8f6", "dispersal": "#f3e0e0"}
    for ax, z in zip(axs, ZONES):
        for p, a, b in PHASES:
            ax.axvspan(a, b, color=colors[p], alpha=.8, lw=0)
            ax.text((a + b) / 2, 1.01, p, transform=ax.get_xaxis_transform(), ha="center", fontsize=9)
        ax.plot(ctx.t, ctx.true[z], color="black", lw=2, label="truth (count)")
        ax.plot(ctx.t, ctx.vis[z], color="#888", lw=1, ls=":", label="truth (head visible)")
        ax.plot(ctx.t, series["unsm"][z], color="#d08030", lw=0.9, alpha=.8, label="raw measure, scaled")
        ax.plot(ctx.t, series["est"][z], color="#1060c0", lw=1.8, label="smoothed estimate")
        if z == "front":
            ax.axhline(res["crowded"]["line_people"], color="red", ls="--", lw=1, label=f"crowded line ({res['crowded']['line_people']:.0f})")
        ax.set_title(f"{ctx.run}: {res['estimator']}, {z} zone", fontsize=10, pad=14)
        ax.set_ylabel("people")
        ax.grid(alpha=.3)
        ax.legend(loc="upper left", fontsize=8, ncol=3)
    axs[1].set_xlabel("time (s)")
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)


def evaluate(run: str, names=("detector", "headblob"), samples_per_s=3.0, redetect=False) -> dict:
    ctx = Ctx(run, samples_per_s)
    all_res = {"run": run, "frame_size": [ctx.w, ctx.h], "scenario": ctx.scn.get("initial"), "packed_true_front": ctx.packed, "estimators": {}}
    for n in names:
        print(f"  [{run}] estimator {n}", flush=True)
        res, series = run_estimator(ctx, ESTIMATORS[n], redetect)
        all_res["estimators"][n] = res
        with open(ctx.dir / f"series_{n}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["frame", "time_s", "phase", "true_front", "true_back", "vis_front", "vis_back", "raw_front", "raw_back", "est_front", "est_back"])
            for j, i in enumerate(ctx.idx):
                w.writerow([i, round(ctx.t[j], 3), ctx.phase[j], ctx.true["front"][j], ctx.true["back"][j], ctx.vis["front"][j], ctx.vis["back"][j],
                            series["raw"]["front"][j], series["raw"]["back"][j], round(series["est"]["front"][j], 2), round(series["est"]["back"][j], 2)])
        plot(ctx, series, res, ctx.dir / f"series_{n}.png")
    (ctx.dir / "results.json").write_text(json.dumps(all_res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    return all_res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--estimators", default="detector,headblob")
    ap.add_argument("--samples-per-s", type=float, default=3.0)
    ap.add_argument("--redetect", action="store_true")
    a = ap.parse_args()
    r = evaluate(a.run, a.estimators.split(","), a.samples_per_s, a.redetect)
    for n, e in r["estimators"].items():
        print(n, json.dumps({k: e[k] for k in ("detection_share_by_phase", "spearman_raw_vs_true", "mape_pct", "ranking_share_correct", "crowded", "dispersal_front", "updates_per_s", "verdict")}, indent=1))
