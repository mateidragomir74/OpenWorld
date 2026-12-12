"""Score the app's head-blob counter on the Beach, Please! feed-camera captures (data/sim/bp_feedcam*, from capture_feedcam.py).

  python sim/bench/feedcam_eval.py [--config app/config/camera.beachplease.json] [--runs bp_feedcam bp_feedcam_val]
                                   [--plot sim/bench/evidence/bp_feedcam_counter.png]

Frames are read as JPEG files, exactly what the feed pushes (about 2 per second). Anchor frames (the ones the calibration used,
`--anchors` in scripts/calibrate_feedcam.py, listed in the config's note) are excluded from every score. Scores use the app's own
smoothing (`smooth_window` of the config). Each run is scored twice: the captured JPEGs (quality 0.92) and re-encoded at quality 0.85 (the live feed).
Importable: raw_series(), apply_anchors(), score()."""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from app.sensing.counter import Smoother, _HeadBlobs  # noqa: E402

DATA = REPO / "data" / "sim"
ZONES = ("front", "back")
FPS = 2.0
PHASES = [("low", 0, 15), ("build", 15, 35), ("surge", 35, 70), ("hold", 70, 95), ("dispersal", 95, 130), ("low2", 130, 150)]
ANCHOR_FRAMES = (10, 90, 120, 160, 244)          # t = 5, 45, 60, 80, 122 s of bp_feedcam: pen 600/1103/1758/2290/922, back 573/897/724/722/1736


def load_truth(run: str) -> dict:
    rows = list(csv.DictReader(open(DATA / run / "truth.csv")))
    return {z: np.array([float(r[f"{z}_count"]) for r in rows]) for z in ZONES}


def base_config(run: str = "bp_feedcam") -> tuple[dict, dict]:
    """(areas, headblob size_m): ground quads from areas.json (the simulator projects its world polygons through the camera)."""
    a = json.loads((DATA / run / "areas.json").read_text())
    areas = {z: a[z]["ground"] for z in ZONES}
    size = {z: [float(np.ptp(np.array(a[z]["ground_poly_world_m"])[:, i])) for i in (0, 1)] for z in ZONES}
    return areas, size


def read_frame(run: str, n: int, quality: int | None = None) -> np.ndarray:
    img = cv2.imread(str(DATA / run / "frames" / f"{n:05d}.jpg"))
    if quality is not None:
        img = cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])[1], cv2.IMREAD_COLOR)
    return img


def raw_series(areas: dict, hb_cfg: dict, run: str, frames=None, quality: int | None = None):
    """Raw blobs per area for each frame (anchors NOT applied) and the mean measure() time in ms."""
    cfg = {k: v for k, v in hb_cfg.items() if k != "anchors"}
    hb = _HeadBlobs(areas, cfg)
    n = len(load_truth(run)["front"])
    frames = list(range(n)) if frames is None else list(frames)
    raw = {z: [] for z in ZONES}
    ms = []
    for f in frames:
        img = read_frame(run, f, quality)
        t0 = time.perf_counter()
        _, r, _ = hb.measure(img)
        ms.append((time.perf_counter() - t0) * 1000)
        for z in ZONES:
            raw[z].append(r[z])
    return {z: np.array(v, float) for z, v in raw.items()}, float(np.mean(ms))


def anchors_from(raw_at: dict, truth: dict, frames) -> dict:
    return {z: [[float(raw_at[z][i]), float(truth[z][f])] for i, f in enumerate(frames)] for z in ZONES}


def apply_anchors(raw: dict, anchors: dict, window: int = 3) -> dict:
    """The app's chain: blobs -> people (piecewise-linear through the anchors) -> rolling median + dead band."""
    from app.sensing import dense
    out = {}
    for z in ZONES:
        m = dense.fit_map([a[0] for a in anchors[z]], [a[1] for a in anchors[z]])
        sm = Smoother(window=window)
        out[z] = np.array([sm.update(float(m(x))) for x in raw[z]], float)
    return out


def score(est: dict, truth: dict, exclude=()) -> dict:
    keep = np.array([i not in set(exclude) for i in range(len(truth["front"]))])
    t = np.arange(len(keep)) / FPS
    res = {}
    for z in ZONES:
        e, tr = est[z], truth[z]
        per = {}
        for name, a, b in PHASES:
            m = keep & (t >= a) & (t < b)
            per[name] = round(float(np.mean(np.abs(e[m] - tr[m]) / tr[m]) * 100), 1)
        res[z] = {"mape_by_phase_pct": per, "mape_all_pct": round(float(np.mean(np.abs(e[keep] - tr[keep]) / tr[keep]) * 100), 1),
                  "bias_pct": round(float(np.mean((e[keep] - tr[keep]) / tr[keep]) * 100), 1),
                  "pearson": round(float(np.corrcoef(e[keep], tr[keep])[0, 1]), 3)}
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(REPO / "app/config/camera.beachplease.json"))
    ap.add_argument("--runs", nargs="+", default=["bp_feedcam", "bp_feedcam_val"])
    ap.add_argument("--plot", default=str(REPO / "sim/bench/evidence/bp_feedcam_counter.png"))
    a = ap.parse_args()
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    hb, areas, window = cfg["headblob"], cfg["areas"], cfg.get("smooth_window", 3)
    report, curves = {}, {}
    for run in a.runs:
        truth = load_truth(run)
        for label, q in (("q92_as_captured", None), ("q85_live_feed", 85)):
            raw, ms = raw_series(areas, hb, run, quality=q)
            est = apply_anchors(raw, hb["anchors"], window)
            ex = ANCHOR_FRAMES if run == "bp_feedcam" else ()
            report[f"{run}:{label}"] = {"score": score(est, truth, ex), "ms_per_frame": round(ms)}
            curves[f"{run}:{label}"] = (truth, est, raw)
    print(json.dumps(report, indent=1))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    keys = [k for k in curves if k.endswith("q85_live_feed")]
    fig, axs = plt.subplots(len(keys), 2, figsize=(13, 3.6 * len(keys)), squeeze=False)
    for r, k in enumerate(keys):
        truth, est, raw = curves[k]
        t = np.arange(len(truth["front"])) / FPS
        for c, z in enumerate(ZONES):
            ax = axs[r][c]
            for n, a_, b_ in PHASES:
                ax.axvspan(a_, b_, color="#eef" if PHASES.index((n, a_, b_)) % 2 else "#fee", alpha=.5, lw=0)
                ax.text((a_ + b_) / 2, 1.01, n, transform=ax.get_xaxis_transform(), ha="center", fontsize=7)
            ax.plot(t, truth[z], "k", lw=2, label="truth (simulator)")
            ax.plot(t, est[z], color="#1060c0", lw=1.3, label="app reading (JPEG q0.85, smoothed)")
            if r == 0 and a.runs[0] == "bp_feedcam":
                for f in ANCHOR_FRAMES:
                    ax.axvline(f / FPS, color="#999", ls=":", lw=.8)
            ax.set_title(f"{k.split(':')[0]}: {z}", fontsize=9, pad=14)
            ax.set_ylabel("people")
            ax.grid(alpha=.3)
            ax.legend(fontsize=7, loc="upper left")
        axs[r][0].set_xlabel("time (s)")
    fig.tight_layout()
    Path(a.plot).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(a.plot, dpi=90)


if __name__ == "__main__":
    main()
