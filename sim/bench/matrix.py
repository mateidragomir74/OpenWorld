"""The benchmark matrix: capture + evaluate every condition with the standard 45 s timeline, then write RESULTS.md and the heat map.

  python sim/bench/matrix.py [--only name,name] [--resume] [--fps 10] [--no-4k]

Runs (data/sim/<name>/):  w_<weather> (mast camera, 2.7 people/m2), c_low, c_drone (clear), d_1.5, d_4.0 (clear, mast), res_4k (clear, mast, 2.7, 3840x2160).
clear/mast/2.7 is w_clear. Outputs: sim/bench/RESULTS.md, sim/bench/results_all.json, sim/bench/evidence/*.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from capture import DATA, Session  # noqa: E402
from evaluate import ZONES, evaluate  # noqa: E402
from scen import PHASES, standard_scenario  # noqa: E402

PEN_M2 = 16 * 13
EV = HERE / "evidence"


def packed_for(density: float) -> int:
    return int(round(density * PEN_M2))


RUNS = {}
for w in ("clear", "overcast", "haze", "fog", "rain", "dusk", "night"):
    RUNS[f"w_{w}"] = dict(weather=w, camera="mast", density=2.7, packed=560, size=(1920, 1080), label=f"{w} / mast / 2.7")
RUNS["c_low"] = dict(weather="clear", camera="low", density=2.7, packed=560, size=(1920, 1080), label="clear / low 8 m / 2.7")
RUNS["c_drone"] = dict(weather="clear", camera="drone", density=2.7, packed=560, size=(1920, 1080), label="clear / drone 40 m / 2.7")
RUNS["d_1.5"] = dict(weather="clear", camera="mast", density=1.5, packed=packed_for(1.5), size=(1920, 1080), label="clear / mast / 1.5")
RUNS["d_4.0"] = dict(weather="clear", camera="mast", density=4.0, packed=packed_for(4.0), size=(1920, 1080), label="clear / mast / 4.0")
RUNS["res_4k"] = dict(weather="clear", camera="mast", density=2.7, packed=560, size=(3840, 2160), label="clear / mast / 2.7 at 4K")
ORDER = ["w_clear", "w_overcast", "w_haze", "w_fog", "w_rain", "w_dusk", "w_night", "c_low", "c_drone", "d_1.5", "d_4.0", "res_4k"]


def thumb(run: str, t_s: float, out: Path, max_kb=380):
    import cv2
    fr = DATA / run / "frames" / f"{int(t_s * 10):05d}.jpg"
    im = cv2.imread(str(fr))
    for q in (90, 84, 78, 72, 66, 60, 54):
        ok, buf = cv2.imencode(".jpg", im if im.shape[1] <= 1920 else cv2.resize(im, (1920, 1080), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, q])
        if len(buf) <= max_kb * 1024:
            break
    out.write_bytes(buf.tobytes())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--fps", type=int, default=10)
    ap.add_argument("--no-4k", action="store_true")
    a = ap.parse_args()
    names = [n for n in ORDER if (not a.only or n in a.only.split(",")) and not (a.no_4k and n == "res_4k")]
    EV.mkdir(parents=True, exist_ok=True)
    timing = json.loads((HERE / "timing.json").read_text()) if (HERE / "timing.json").exists() else {}
    t_all = time.time()
    for size in ((1920, 1080), (3840, 2160)):
        todo = [n for n in names if RUNS[n]["size"] == size]
        todo_run = [n for n in todo if not (a.resume and (DATA / n / "results.json").exists())]
        if not todo_run:
            continue
        with Session(*size) as s:
            for n in todo_run:
                r = RUNS[n]
                scn = standard_scenario(r["packed"], r["weather"], r["camera"], a.fps)
                print(f"== {n}: {r['label']}  (packed {r['packed']})", flush=True)
                t0 = time.time()
                info = s.play(scn, n, label=n)
                t_cap = time.time() - t0
                if info["errors"]:
                    print("   console errors:", info["errors"][:3])
                t0 = time.time()
                evaluate(n)
                timing[n] = {"capture_s": round(t_cap, 1), "frames": info["frames"], "frames_per_s": round(info["frames_per_s"], 2), "encode_s": round(info.get("encode_s", 0), 1),
                             "evaluate_s": round(time.time() - t0, 1), "gpu": info["gpu"]}
                (HERE / "timing.json").write_text(json.dumps(timing, indent=1))
                print(f"   capture {t_cap:.0f}s ({info['frames_per_s']:.1f} fps written), evaluate {time.time() - t0:.0f}s", flush=True)
    if any(k != "_matrix_wall_s" for k in timing):
        timing["_matrix_wall_s"] = round(sum(v["capture_s"] + v["evaluate_s"] for k, v in timing.items() if k != "_matrix_wall_s"), 1)
    (HERE / "timing.json").write_text(json.dumps(timing, indent=1))
    report([n for n in ORDER if (DATA / n / "results.json").exists()], timing)


# ------------------------------------------------------------------ report
def fmt(x, nd=2, pct=False):
    if x is None:
        return "n/a"
    return f"{x:.{nd}f}" + ("%" if pct else "")


def rows_for(est: str, names, R):
    rows = []
    for n in names:
        e = R[n]["estimators"][est]
        v = e["verdict"]
        rows.append(dict(run=n, label=RUNS[n]["label"], rho=e["spearman_raw_vs_true"]["front"], rho_est=e["spearman_estimate_vs_true"]["front"],
                         hold_mape=e["mape_pct"]["front"]["hold"], hold_bias=e["bias_pct"]["front"]["hold"], lag=e["crowded"]["lag_s"],
                         rank=e["ranking_share_correct"]["smoothed_estimate"]["all"], cross=e["crowded"]["hold_crossings_of_line"],
                         above=e["crowded"]["hold_share_above_line"], v_rank=v["ranking_8_of_10"]["pass"], v_lag=v["crowded_within_3s"]["pass"], v_flick=v["no_flicker_in_hold"]["pass"],
                         ups=e["updates_per_s"], share=e["detection_share_by_phase"]["front"], disp=e["dispersal_front"]))
    return rows


def md_table(rows, est):
    h = "| run | Spearman raw vs true (front) | error in the hold (front, MAPE / bias) | crowded lag | ranking right | crossings of the crowded line in the hold (share of hold above it) | ranking >=8/10 | crowded <=3 s | no flicker | level right in the hold (bias within 50%) |\n|---|---|---|---|---|---|---|---|---|---|\n"
    P = lambda b: "pass" if b else "FAIL"
    for r in rows:
        lag = "never" if r["lag"] is None else f"{r['lag']:+.1f} s"
        h += (f"| {r['label']} | {fmt(r['rho'])} | {r['hold_mape']:.0f}% / {r['hold_bias']:+.0f}% | {lag} | {100 * r['rank']:.0f}% | {r['cross']} ({100 * r['above']:.0f}%) | {P(r['v_rank'])} | {P(r['v_lag'])} | {P(r['v_flick'])} | {P(abs(r['hold_bias']) <= 50)} |\n")
    return h


def heatmap(R, names, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cols = []
    for est in ("detector", "headblob"):
        cols += [(est, "rho", "Spearman\nraw vs true"), (est, "mape", "hold error\n(MAPE %)"), (est, "rank", "ranking\nright"), (est, "lag", "crowded\nlag (s)")]
    M = np.full((len(names), len(cols)), np.nan)
    txt = [["" for _ in cols] for _ in names]
    good = np.zeros_like(M)
    for i, n in enumerate(names):
        for j, (est, k, _) in enumerate(cols):
            e = R[n]["estimators"][est]
            if k == "rho":
                v = e["spearman_raw_vs_true"]["front"]; g = (v or 0); txt[i][j] = "n/a" if v is None else f"{v:.2f}"; good[i, j] = np.clip((g + 0.5) / 1.5, 0, 1)
            elif k == "mape":
                v = e["mape_pct"]["front"]["hold"]; txt[i][j] = f"{v:.0f}"; good[i, j] = np.clip(1 - v / 60, 0, 1)
            elif k == "rank":
                v = e["ranking_share_correct"]["smoothed_estimate"]["all"]; txt[i][j] = f"{100 * v:.0f}%"; good[i, j] = np.clip((v - 0.4) / 0.5, 0, 1)
            else:
                v = e["crowded"]["lag_s"]; txt[i][j] = "never" if v is None else f"{v:+.1f}"; good[i, j] = 0.0 if v is None else float(np.clip(1 - max(0, abs(v) - 1) / 5, 0, 1))
    fig, ax = plt.subplots(figsize=(13, 0.55 * len(names) + 2.2))
    ax.imshow(good, cmap="RdYlGn", vmin=0, vmax=1, aspect="auto")
    for i in range(len(names)):
        for j in range(len(cols)):
            ax.text(j, i, txt[i][j], ha="center", va="center", fontsize=9)
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels([c[2] for c in cols], fontsize=8)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels([RUNS[n]["label"] for n in names], fontsize=9)
    ax.axvline(3.5, color="black", lw=2)
    ax.text(1.5, -1.15, "detector (the app's counter)", ha="center", fontsize=10, weight="bold")
    ax.text(5.5, -1.15, "head blobs (spike 6)", ha="center", fontsize=10, weight="bold")
    ax.xaxis.tick_top()
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def blender_table(run="w_clear"):
    """Detections against true count (8 equal bins), like spike 5."""
    import csv
    rows = list(csv.DictReader(open(DATA / run / "series_detector.csv")))
    tf = np.array([float(r["true_front"]) for r in rows]); raw = np.array([float(r["raw_front"]) for r in rows])
    edges = np.linspace(tf.min(), tf.max() + 1e-9, 9)
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        m = (tf >= a) & (tf < b)
        if m.any():
            out.append((f"{a:.0f}-{b:.0f}", int(m.sum()), float(tf[m].mean()), float(raw[m].mean()), float(raw[m].sum() / tf[m].sum())))
    from scipy.stats import spearmanr
    return out, float(spearmanr(tf, raw)[0])


def report(names, timing):
    R = {n: json.loads((DATA / n / "results.json").read_text()) for n in names}
    (HERE / "results_all.json").write_text(json.dumps(R, indent=1))
    # evidence: per-run plots and one frame
    for n in names:
        for est in ("detector", "headblob"):
            shutil.copy(DATA / n / f"series_{est}.png", EV / f"series_{n}_{est}.png")
        thumb(n, 28.0, EV / f"frame_{n}.jpg")
    for est in ("detector", "headblob"):
        if "w_clear" in names:
            shutil.copy(DATA / "w_clear" / f"series_{est}.png", EV / f"series_clear_mast_2.7_{est}.png")
    heatmap(R, names, EV / "matrix.png")
    L = ["# Benchmark results: the app's camera counter against exact truth in the simulator", "",
         "Everything below is measured on COMPUTER-GENERATED footage (`sim/`), 45 s per run: 10 s calm (front pen at 40% of its packed count, back area 606), "
         "10 s surge, 15 s packed hold (back area 270: the pen fills from the back area, people walk at 1.6x speed), 10 s dispersal of a quarter of the pen. Frames at 10 per second, estimators sampled about 3 per second "
         "(every 3rd frame). Truth is exact: a person counts for a zone when their feet are inside its ground polygon (`count`), `visible` counts the ones whose head "
         "shows in the id pass. Both estimators are scored against `count`.", "",
         "Settings: detector = the app's real `_Detector` + `count_in_areas` + `Smoother(7)` with the settings of `app/config/camera.json` (yolo11n, 640 px tiles upscaled to 960, "
         "conf 0.25, tile and conf from `ZoneCounter` defaults), box centres tested against the zone polygon lifted to 0.9 m, scale (people per detection) fitted on the calm phase only. "
         "Head blobs = `spikes/6-dense-measure/dense.py` defaults, piecewise-linear map through 4 labelled frames of the same run (t = 5, 15, 27 and 43 s, true counts from truth.csv, no empty-site frame), then `Smoother(7)`. "
         "Neither estimator was changed or tuned for the simulator.", "",
         "Bars: ranking right in 8 of 10 samples (fuller zone by truth is fuller by estimate); crowded line (85% of the packed count) crossed within 3 s of the truth; no crossings of that line during the hold. "
         "'no flicker' is marked FAIL when the estimate never gets near the line (0 crossings because it is always far below).", ""]
    for est, title in (("detector", "Estimator 1: the app's detector (`_Detector` + `count_in_areas`)"), ("headblob", "Estimator 2: head blobs (spike 6 `dense.py`)")):
        L += [f"## {title}", "", md_table(rows_for(est, names, R), est)]
    # detection shares
    L += ["## Detector: share of the true front-pen count that is detected, by phase (raw detections / true people)", "",
          "| run | calm | surge | hold | dispersal | back area calm / hold | seconds per update | updates per s |", "|---|---|---|---|---|---|---|---|"]
    for n in names:
        e = R[n]["estimators"]["detector"]
        s = e["detection_share_by_phase"]
        L.append(f"| {RUNS[n]['label']} | {100 * s['front']['calm']:.1f}% | {100 * s['front']['surge']:.1f}% | {100 * s['front']['hold']:.1f}% | {100 * s['front']['dispersal']:.1f}% | "
                 f"{100 * s['back']['calm']:.0f}% / {100 * s['back']['hold']:.0f}% | {e['seconds_per_update']:.2f} | {e['updates_per_s']:.1f} |")
    L.append("")
    for run, title in (("w_clear", "1080p"), ("res_4k", "4K (the resolution of the Blender render)")):
        if run in names:
            tab, rho = blender_table(run)
            L += [f"## Cross-check against the Blender render (spike 5): detections against the true front-pen count, clear / mast / 2.7 at {title}", "",
                  "| true count bin | samples | mean true | mean raw detections | detected share |", "|---|---|---|---|---|"]
            for b_ in tab:
                L.append(f"| {b_[0]} | {b_[1]} | {b_[2]:.0f} | {b_[3]:.1f} | {100 * b_[4]:.1f}% |")
            L += ["", f"Spearman true vs raw detections in the front pen: **{rho:.2f}** (Blender festival render at 4K: -0.66; clean render: -0.26).", ""]
    # timings
    L += ["## Timings", "", "| run | capture (s) | frames written per s | encode (s) | evaluate (s) |", "|---|---|---|---|---|"]
    for n in names:
        t = timing.get(n)
        if t:
            L.append(f"| {RUNS[n]['label']} | {t['capture_s']:.0f} | {t['frames_per_s']:.1f} | {t['encode_s']:.0f} | {t['evaluate_s']:.0f} |")
    L += ["", f"Whole matrix, wall clock: {timing.get('_matrix_wall_s', 0) / 60:.1f} min. GPU: {next((t['gpu'] for t in timing.values() if isinstance(t, dict) and 'gpu' in t), '')}", "",
          "## Files", "", "Per run `data/sim/<run>/` (git-ignored): frames, `video.mp4`, `truth.csv`, `people.jsonl`, `areas.json`, `scenario.json`, `results.json`, `series_<estimator>.csv/png`. "
          "Here `sim/bench/evidence/`: `matrix.png`, `series_*` plots, `frame_<run>.jpg` (hold phase, t = 28 s)."]
    (HERE / "RESULTS.md").write_text("\n".join(L), encoding="utf-8")
    print("wrote", HERE / "RESULTS.md")


if __name__ == "__main__":
    main()
