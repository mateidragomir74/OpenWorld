"""Run the real counter logic (app/sensing/counter.py: _Detector, count_in_areas, Smoother) over the synthetic video
and compare it with truth.csv. Deterministic: every Nth frame (default 5 = 3 per second, the live counter's rate).

  .venv/Scripts/python.exe spikes/5-synthetic-crowd/evaluate.py [--every 5] [--config app/config/camera.synthetic.json]

Writes results.json, series.csv, evidence/series.png next to this file. Detector boxes are cached in
data/synthetic/boxes_cache.npz so re-running the analysis does not repeat the GPU work (use --redetect to force).
"""
import argparse
import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
from app.sensing.counter import Smoother, _Detector, count_in_areas  # noqa: E402

FPS = 15
PHASES = [("calm", 0, 15), ("surge", 15, 30), ("hold", 30, 60), ("dispersal", 60, 80)]
CROWDED, CLEARED = 0.85, 0.75


def phase_of(t):
    for n, a, b in PHASES:
        if a <= t < b:
            return n
    return "dispersal"


def detect_all(cfg, video, every, cache):
    if cache.exists():
        z = np.load(cache, allow_pickle=True)
        if int(z["every"]) == every and str(z["video"]) == str(video) and str(z["cfg"]) == json.dumps(
                {k: cfg.get(k) for k in ("model", "imgsz", "sliced", "max_side")}, sort_keys=True):
            return list(z["idx"]), list(z["boxes"]), tuple(z["wh"]), int(z["nframes"])
    det = _Detector(cfg.get("model", "yolo11n"), cfg.get("device", "cuda"), cfg.get("imgsz", 1280),
                    cfg.get("sliced", False), 640, 0.25)
    cap = cv2.VideoCapture(str(video))
    idx, boxes, f = [], [], 0
    wh = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if f % every == 0:
            if cfg.get("max_side"):
                sc = cfg["max_side"] / max(frame.shape[:2])
                if sc < 1:
                    frame = cv2.resize(frame, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
            h, w = frame.shape[:2]
            b = det.detect(frame)
            idx.append(f)
            boxes.append((b / np.array([w, h, w, h], dtype=np.float32)).astype(np.float32))
        f += 1
    cap.release()
    np.savez(cache, nframes=f, idx=np.array(idx), boxes=np.array(boxes, dtype=object), wh=np.array(wh), every=every,
             video=str(video), cfg=json.dumps({k: cfg.get(k) for k in ("model", "imgsz", "sliced", "max_side")}, sort_keys=True))
    return idx, boxes, wh, f


def count_series(boxes, wh, areas):
    w, h = wh
    raw = {k: [] for k in areas}
    sm = {k: Smoother(window=7) for k in areas}
    smooth = {k: [] for k in areas}
    for b in boxes:
        pts = (np.column_stack([(b[:, 0] + b[:, 2]) / 2 * w, (b[:, 1] + b[:, 3]) / 2 * h]) if len(b) else np.zeros((0, 2)))
        c = count_in_areas(pts, areas, w, h)
        for k in areas:
            raw[k].append(c[k])
            smooth[k].append(sm[k].update(c[k]))
    return {k: np.array(v, float) for k, v in raw.items()}, {k: np.array(v, float) for k, v in smooth.items()}


def crossings(x, line):
    s = np.sign(np.asarray(x) - line)
    s[s == 0] = 1
    return int(np.sum(s[1:] != s[:-1]))


def cross_time(t, x, line, direction, t_lo, t_hi=1e9):
    """time of the first real transition: previous sample on the other side of the line, this one on the far side.
    direction 'up': x[j-1] < line <= x[j];  'down': x[j-1] >= line > x[j]. None if there is no such transition."""
    for j in range(1, len(t)):
        if not (t_lo <= t[j] <= t_hi):
            continue
        if direction == "up" and x[j - 1] < line <= x[j]:
            return float(t[j])
        if direction == "down" and x[j - 1] >= line > x[j]:
            return float(t[j])
    return None


def analyse(raw, smooth, truth_rows, idx, label, notes=None):
    t = np.array([i / FPS for i in idx])
    tr = {"front": np.array([truth_rows[i]["front_count"] for i in idx], float),
          "back": np.array([truth_rows[i]["back_count"] for i in idx], float)}
    ph = np.array([phase_of(x) for x in t])
    out = {"label": label, "n_samples": len(idx), "sample_rate_hz": FPS / (idx[1] - idx[0])}
    # 1. detection rate per area and phase = sum(raw) / sum(true)
    out["detection_rate"] = {k: {p: round(float(raw[k][ph == p].sum() / tr[k][ph == p].sum()), 3) for p, _, _ in PHASES} for k in raw}
    # density dependence in the pen: raw/true by true-count bin (all sampled frames)
    bins = [(0, 150), (150, 225), (225, 280), (280, 400)]
    out["front_detection_rate_by_true_count"] = {
        f"{a}-{b}": {"frames": int(((tr['front'] >= a) & (tr['front'] < b)).sum()),
                     "rate": (round(float(raw['front'][(tr['front'] >= a) & (tr['front'] < b)].sum() /
                                          tr['front'][(tr['front'] >= a) & (tr['front'] < b)].sum()), 3)
                              if ((tr['front'] >= a) & (tr['front'] < b)).any() else None)} for a, b in bins}
    # detections vs true count, front pen, 8 equal-width bins of the true count (does the detector's count rise, flatten or fall?)
    lo, hi = tr["front"].min(), tr["front"].max() + 1e-9
    edges = np.linspace(lo, hi, 9)
    tab = []
    for a_, b_ in zip(edges[:-1], edges[1:]):
        m = (tr["front"] >= a_) & (tr["front"] < b_ + (1e-9 if b_ >= hi - 1e-6 else 0))
        if m.any():
            tab.append({"true_count_bin": f"{a_:.0f}-{b_:.0f}", "samples": int(m.sum()), "mean_true": round(float(tr["front"][m].mean()), 1),
                        "mean_raw_detections": round(float(raw["front"][m].mean()), 2),
                        "mean_smoothed_detections": round(float(smooth["front"][m].mean()), 2),
                        "detected_share": round(float(raw["front"][m].sum() / tr["front"][m].sum()), 4)})
    def rank(x):
        return np.argsort(np.argsort(x)).astype(float)
    rho = float(np.corrcoef(rank(tr["front"]), rank(raw["front"]))[0, 1])
    pk = max(tab, key=lambda r: r["mean_raw_detections"])
    out["front_detections_vs_true_count"] = {
        "table": tab, "spearman_true_vs_raw_detections": round(rho, 3),
        "peak_detections_in_bin": pk["true_count_bin"], "peak_mean_raw_detections": pk["mean_raw_detections"],
        "verdict": ("rises with the true count" if tab[-1]["mean_raw_detections"] >= 0.9 * pk["mean_raw_detections"] and rho > 0.5 else
                    "flattens or falls as the pen fills (peak is not in the fullest bin)")}
    # 2. calibration on the calm phase only
    calm = ph == "calm"
    scale = {k: float(tr[k][calm].sum() / raw[k][calm].sum()) for k in raw}
    out["scale_fitted_on_calm"] = {k: round(v, 3) for k, v in scale.items()}
    rawS = {k: raw[k] * scale[k] for k in raw}
    smS = {k: smooth[k] * scale[k] for k in raw}
    out["error_after_calm_calibration"] = {}
    for k in raw:
        out["error_after_calm_calibration"][k] = {}
        for p in ("surge", "hold", "dispersal"):
            m = ph == p
            for nm, ser in (("smoothed", smS[k]), ("raw", rawS[k])):
                e = ser[m] - tr[k][m]
                out["error_after_calm_calibration"][k].setdefault(p, {})[nm] = {
                    "mean_true": round(float(tr[k][m].mean()), 1), "mean_measured": round(float(ser[m].mean()), 1),
                    "bias_pct": round(float(100 * e.mean() / tr[k][m].mean()), 1),
                    "mae": round(float(np.abs(e).mean()), 1), "mape_pct": round(float(100 * np.mean(np.abs(e) / tr[k][m])), 1)}
    # 3. ranking
    def rank_share(f, b, mask):
        truth_front_fuller = tr["front"][mask] > tr["back"][mask]
        return round(float(np.mean((f[mask] > b[mask]) == truth_front_fuller)), 3)
    allm = np.ones(len(t), bool)
    out["ranking_share_correct"] = {
        nm: {"all": rank_share(f, b, allm), **{p: rank_share(f, b, ph == p) for p, _, _ in PHASES}}
        for nm, (f, b) in {"raw_counts": (raw["front"], raw["back"]),
                           "scaled_smoothed": (smS["front"], smS["back"])}.items()}
    out["truth_front_fuller_share"] = {p: round(float(np.mean(tr["front"][ph == p] > tr["back"][ph == p])), 3) for p, _, _ in PHASES}
    # 4. stability in the hold
    hold_true = float(np.median(tr["front"][ph == "hold"]))
    crowded, cleared = CROWDED * hold_true, CLEARED * hold_true
    out["lines"] = {"true_hold_front": hold_true, "crowded": crowded, "cleared": cleared}
    h = ph == "hold"
    out["hold_stability_front"] = {
        "true_range": [float(tr["front"][h].min()), float(tr["front"][h].max())],
        "raw_detected_range": [float(raw["front"][h].min()), float(raw["front"][h].max())],
        "smoothed_detected_range": [float(smooth["front"][h].min()), float(smooth["front"][h].max())],
        "raw_scaled_range": [round(float(rawS["front"][h].min()), 1), round(float(rawS["front"][h].max()), 1)],
        "smoothed_scaled_range": [round(float(smS["front"][h].min()), 1), round(float(smS["front"][h].max()), 1)],
        "crowded_line_crossings_raw": crossings(rawS["front"][h], crowded),
        "crowded_line_crossings_smoothed": crossings(smS["front"][h], crowded),
        "smoothed_level_changes": int(np.sum(np.diff(smooth["front"][h]) != 0)),
        "share_of_hold_samples_smoothed_above_crowded": round(float(np.mean(smS["front"][h] >= crowded)), 3),
        "share_of_hold_samples_raw_above_crowded": round(float(np.mean(rawS["front"][h] >= crowded)), 3)}
    # 5. lag (true series at full frame rate)
    tt = np.arange(len(truth_rows)) / FPS
    tf = np.array([r["front_count"] for r in truth_rows], float)
    true_up = cross_time(tt, tf, crowded, "up", 15, 45)
    meas_up = cross_time(t, smS["front"], crowded, "up", 15, 60)
    meas_up_raw = cross_time(t, rawS["front"], crowded, "up", 15, 60)
    # stable crossing: first sample after which the smoothed reading stays above the line to the end of the hold
    stable = None
    for j in range(len(t)):
        if t[j] >= 15 and np.all(smS["front"][(t >= t[j]) & (t < 60)] >= crowded):
            stable = float(t[j]); break
    true_dn = cross_time(tt, tf, cleared, "down", 60)
    meas_dn = cross_time(t, smS["front"], cleared, "down", 60)
    meas_dn_first_after_true = cross_time(t, smS["front"], cleared, "down", true_dn) if true_dn else None
    out["lag"] = {
        "crowded_true_cross_s": true_up, "crowded_smoothed_scaled_cross_s": meas_up, "crowded_raw_scaled_cross_s": meas_up_raw,
        "crowded_smoothed_stays_above_from_s": stable,
        "crowded_lag_s": None if (true_up is None or meas_up is None) else round(meas_up - true_up, 2),
        "crowded_lag_until_it_stays_above_s": None if (true_up is None or stable is None) else round(stable - true_up, 2),
        "cleared_true_cross_s": true_dn, "cleared_smoothed_scaled_cross_s": meas_dn,
        "cleared_lag_s": None if (true_dn is None or meas_dn is None) else round(meas_dn - true_dn, 2),
        "cleared_smoothed_first_below_after_true_cross_s": meas_dn_first_after_true,
        "reading_note": {"crowded": "no up-crossing of the line by the smoothed scaled reading" if meas_up is None else "ok",
                         "cleared": "no down-crossing of the line by the smoothed scaled reading after t=60 s" if meas_dn is None else "ok"},
        "smoothed_scaled_max_in_hold": round(float(smS["front"][(ph == "hold")].max()), 1),
        "smoothed_scaled_min_in_dispersal_tail": round(float(smS["front"][(t >= 77)].min()), 1)}
    # 6. dispersal
    def mean_in(x, a, b):
        m = (t >= a) & (t < b)
        return float(x[m].mean())
    out["dispersal"] = {
        "true_front_before_55_60s": mean_in(tr["front"], 55, 60), "true_front_after_77_80s": mean_in(tr["front"], 77, 80),
        "true_drop": mean_in(tr["front"], 55, 60) - mean_in(tr["front"], 77, 80),
        "measured_smoothed_scaled_before": round(mean_in(smS["front"], 55, 60), 1),
        "measured_smoothed_scaled_after": round(mean_in(smS["front"], 77, 80), 1),
        "measured_drop": round(mean_in(smS["front"], 55, 60) - mean_in(smS["front"], 77, 80), 1),
        "measured_raw_detected_before": round(mean_in(raw["front"], 55, 60), 1),
        "measured_raw_detected_after": round(mean_in(raw["front"], 77, 80), 1)}
    out["_series"] = dict(t=t, true=tr, raw=raw, smooth=smooth, rawS=rawS, smS=smS, crowded=crowded, cleared=cleared)
    return out


def plot(res, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    s = res["_series"]
    fig, axs = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
    for ax, k, title in ((axs[0], "front", "Front pen (truth vs counter, scaled by the calm-phase fit)"),
                         (axs[1], "back", "Back area")):
        for p, a, b in PHASES:
            ax.axvspan(a, b, color={"calm": "#e8f0e8", "surge": "#f6ecd6", "hold": "#e6e8f6", "dispersal": "#f3e0e0"}[p], alpha=.8, lw=0)
            ax.text((a + b) / 2, 1.01, p, transform=ax.get_xaxis_transform(), ha="center", fontsize=9)
        ax.plot(s["t"], s["true"][k], color="black", lw=2, label="truth")
        ax.plot(s["t"], s["rawS"][k], color="#d08030", lw=0.9, alpha=.8, label="raw x scale")
        ax.plot(s["t"], s["smS"][k], color="#1060c0", lw=1.8, label="smoothed x scale")
        if k == "front":
            ax.axhline(s["crowded"], color="red", ls="--", lw=1, label=f"crowded line ({s['crowded']:.0f})")
            ax.axhline(s["cleared"], color="green", ls="--", lw=1, label=f"cleared line ({s['cleared']:.0f})")
        ax.set_title(title, fontsize=10, pad=14)
        ax.set_ylabel("people")
        ax.grid(alpha=.3)
        ax.legend(loc="upper left", fontsize=8, ncol=3)
    axs[1].set_xlabel("time (s)")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--every", type=int, default=5)
    ap.add_argument("--config", default=str(REPO / "app" / "config" / "camera.synthetic.json"))
    ap.add_argument("--truth", default=None)
    ap.add_argument("--redetect", action="store_true")
    ap.add_argument("--tag", default="", help="suffix for outputs (e.g. clean -> results_clean.json, series_clean.png)")
    ap.add_argument("--synthetic-dir", default=str(REPO / "data" / "synthetic"), help="folder with truth.csv and areas.json")
    a = ap.parse_args()
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    src = Path(cfg["source"])
    video = src if src.is_absolute() else REPO / src
    sd = Path(a.synthetic_dir)
    a.truth = a.truth or str(sd / "truth.csv")
    sfx = f"_{a.tag}" if a.tag else ""
    cache = sd / f"boxes_cache{sfx}.npz"
    if a.redetect and cache.exists():
        cache.unlink()
    idx, boxes, wh, nframes = detect_all(cfg, video, a.every, cache)
    truth_rows = [{"frame": int(r["frame"]), "front_count": int(r["front_count"]), "back_count": int(r["back_count"]),
                   "total_visible": int(r["total_visible"])} for r in csv.DictReader(open(a.truth))]
    assert nframes == len(truth_rows) == 1200, f"video has {nframes} frames, truth.csv {len(truth_rows)} rows"
    areas_json = json.loads((sd / "areas.json").read_text())
    for k in ("front", "back"):  # the config must use exactly the projected areas
        assert np.allclose(cfg["areas"][k], areas_json[k]["body"], atol=1e-4), f"config area {k} differs from areas.json"
    res = {}
    # primary: the areas in the camera config (projected at mid-body height, where a detector box centre lies)
    raw, smooth = count_series(boxes, wh, cfg["areas"])
    main_res = analyse(raw, smooth, truth_rows, idx, "config areas (ground polygons lifted to 0.9 m, where box centres lie)")
    # sensitivity: polygons exactly on the ground
    g_areas = {"front": areas_json["front"]["ground"], "back": areas_json["back"]["ground"]}
    raw_g, smooth_g = count_series(boxes, wh, g_areas)
    ground_res = analyse(raw_g, smooth_g, truth_rows, idx, "ground polygons as projected (box centres tested against them)")
    # all-people reference: total boxes vs total visible
    tot = np.array([len(b) for b in boxes], float)
    vis = np.array([truth_rows[i]["total_visible"] for i in idx], float)
    ser = main_res["_series"]
    plot(main_res, HERE / "evidence" / f"series{sfx}.png")
    with open(HERE / f"series{sfx}.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "time_s", "phase", "true_front", "true_back", "raw_front", "raw_back", "smooth_front", "smooth_back",
                    "raw_front_scaled", "raw_back_scaled", "smooth_front_scaled", "smooth_back_scaled", "boxes_total", "visible_total"])
        for j, i in enumerate(idx):
            w.writerow([i, round(i / FPS, 3), phase_of(i / FPS), ser["true"]["front"][j], ser["true"]["back"][j],
                        ser["raw"]["front"][j], ser["raw"]["back"][j], ser["smooth"]["front"][j], ser["smooth"]["back"][j],
                        round(ser["rawS"]["front"][j], 1), round(ser["rawS"]["back"][j], 1), round(ser["smS"]["front"][j], 1),
                        round(ser["smS"]["back"][j], 1), tot[j], vis[j]])
    # what the map would show: smoothed detections x config scale / zone capacity
    fest = json.loads((REPO / "app" / "config" / "festival.json").read_text(encoding="utf-8"))
    cap = {z["camera_key"]: z["capacity"] for z in fest["zones"] if z.get("camera_key")}
    ph_arr = np.array([phase_of(x) for x in ser["t"]])
    zone = {}
    for k in ("front", "back"):
        zone[k] = {"scale": cfg["scale"][k], "capacity": cap[k]}
        for p, _, _ in PHASES:
            v = ser["smooth"][k][ph_arr == p] * cfg["scale"][k] / cap[k]
            zone[k][p] = {"min": round(float(v.min()), 3), "mean": round(float(v.mean()), 3), "max": round(float(v.max()), 3)}
    zone["hold_over_calm_ratio_front_smoothed"] = round(float(ser["smooth"]["front"][ph_arr == "hold"].mean() /
                                                              ser["smooth"]["front"][ph_arr == "calm"].mean()), 3)
    zone["mean_smoothed_detections_calm"] = {k: round(float(ser["smooth"][k][ph_arr == "calm"].mean()), 2) for k in ("front", "back")}
    for r in (main_res, ground_res):
        r.pop("_series")
    res = {"video": str(video), "detector": {k: cfg.get(k) for k in ("model", "imgsz", "sliced", "max_side")},
           "sampled_every_n_frames": a.every, "frame_size": list(wh),
           "total_detections_vs_visible_people": {"mean_detections": round(float(tot.mean()), 1), "mean_visible": round(float(vis.mean()), 1)},
           "map_zone_fill_with_config_scale": zone, "primary": main_res, "sensitivity_ground_polygons": ground_res}
    (HERE / f"results{sfx}.json").write_text(json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    print(json.dumps({k: main_res[k] for k in ("detection_rate", "scale_fitted_on_calm", "ranking_share_correct", "hold_stability_front", "lag", "dispersal")}, indent=1))


if __name__ == "__main__":
    main()
