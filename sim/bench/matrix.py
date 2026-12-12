"""The benchmark matrix: capture + evaluate every condition with the standard 45 s timeline, then write RESULTS.md and the heat map.

  python sim/bench/matrix.py [--res 1080p|4k] [--width W --height H] [--out-prefix P] [--fps N] [--only name,name] [--resume] [--cleanup] [--report-only]

11 conditions (data/sim/<prefix><name>/): w_<weather> (mast camera, 2.7 people/m2), c_low, c_drone (clear), d_1.5, d_4.0 (clear, mast). clear/mast/2.7 is w_clear.
Two sets: 1080p (prefix "", 10 fps capture) and 4K (prefix "4k_", 6 fps capture, the app's real resolution; its clear/mast/2.7 run is the earlier data/sim/res_4k, captured at 10 fps).
Frames are deleted after a run is evaluated (one hold frame is kept as hold_frame.jpg). Outputs: sim/bench/RESULTS.md (4K first), results_all.json, evidence/*.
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
    RUNS[f"w_{w}"] = dict(weather=w, camera="mast", density=2.7, packed=560, label=f"{w} / mast / 2.7")
RUNS["c_low"] = dict(weather="clear", camera="low", density=2.7, packed=560, label="clear / low 8 m / 2.7")
RUNS["c_drone"] = dict(weather="clear", camera="drone", density=2.7, packed=560, label="clear / drone 40 m / 2.7")
RUNS["d_1.5"] = dict(weather="clear", camera="mast", density=1.5, packed=packed_for(1.5), label="clear / mast / 1.5")
RUNS["d_4.0"] = dict(weather="clear", camera="mast", density=4.0, packed=packed_for(4.0), label="clear / mast / 4.0")
ORDER = ["w_clear", "w_overcast", "w_haze", "w_fog", "w_rain", "w_dusk", "w_night", "c_low", "c_drone", "d_1.5", "d_4.0"]
SETS = {"1080p": dict(prefix="", size=(1920, 1080), fps=10, title="1080p (secondary)", ev=""),
        "4k": dict(prefix="4k_", size=(3840, 2160), fps=6, title="4K (3840x2160, the app's real camera resolution)", ev="4k_")}
ALIAS = {("4k", "w_clear"): "res_4k"}      # the earlier 4K clear/mast/2.7 run is reused (captured at 10 fps)


def dirname(sname: str, n: str, prefix=None) -> str:
    if (sname, n) in ALIAS and prefix is None:
        return ALIAS[(sname, n)]
    return (SETS[sname]["prefix"] if prefix is None else prefix) + n


def evname(sname: str, n: str) -> str:
    return SETS[sname]["ev"] + n


def finish(d: str, ev: str, keep=False):
    """Evidence frame (t = 28 s, hold) -> sim/bench/evidence, full-size hold_frame.jpg kept in the run folder, then frames/ deleted."""
    fr = DATA / d / "frames"
    if not fr.exists():
        return
    fps = json.loads((DATA / d / "scenario.json").read_text()).get("capture_fps", 10)
    src = fr / f"{int(28 * fps):05d}.jpg"
    shutil.copy(src, DATA / d / "hold_frame.jpg")
    thumb(src, EV / f"frame_{ev}.jpg")
    if not keep:
        shutil.rmtree(fr)


def thumb(src: Path, out: Path, max_kb=380):
    import cv2
    im = cv2.imread(str(src))
    if im.shape[1] > 1920:
        im = cv2.resize(im, (1920, 1080), interpolation=cv2.INTER_AREA)
    for q in (90, 84, 78, 72, 66, 60, 54):
        ok, buf = cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, q])
        if len(buf) <= max_kb * 1024:
            break
    out.write_bytes(buf.tobytes())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--res", default="1080p", choices=list(SETS))
    ap.add_argument("--width", type=int)
    ap.add_argument("--height", type=int)
    ap.add_argument("--out-prefix", default=None, help="run folder prefix (default: '' for 1080p, '4k_' for 4k)")
    ap.add_argument("--only", default="")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--fps", type=int, default=None, help="capture rate (default 10 at 1080p, 6 at 4K)")
    ap.add_argument("--keep-frames", action="store_true")
    ap.add_argument("--cleanup", action="store_true", help="also finish (evidence frame + delete frames/) every existing run of both sets")
    ap.add_argument("--report-only", action="store_true")
    a = ap.parse_args()
    S = SETS[a.res]
    size = (a.width or S["size"][0], a.height or S["size"][1])
    fps = a.fps or S["fps"]
    names = [n for n in ORDER if not a.only or n in a.only.split(",")]
    EV.mkdir(parents=True, exist_ok=True)
    timing = json.loads((HERE / "timing.json").read_text()) if (HERE / "timing.json").exists() else {}
    if not a.report_only:
        with Session(*size) as s:
            for n in names:
                d = dirname(a.res, n, a.out_prefix)
                if a.resume and (DATA / d / "results.json").exists():
                    continue
                r = RUNS[n]
                scn = standard_scenario(r["packed"], r["weather"], r["camera"], fps)
                print(f"== {d}: {r['label']}  (packed {r['packed']}, {size[0]}x{size[1]}, {fps} fps)", flush=True)
                t0 = time.time()
                for attempt in range(3):          # a capture that dies on a dropped connection is restarted from the beginning (seen twice at 4K)
                    try:
                        info = s.play(scn, d, label=d)
                        break
                    except Exception as e:  # noqa: BLE001
                        print(f"   capture attempt {attempt + 1} failed: {str(e)[:120]}", flush=True)
                        if attempt == 2:
                            raise
                        s.__exit__(None, None, None)
                        time.sleep(3)
                        s.errors.clear()
                        s.__enter__()
                t_cap = time.time() - t0
                if info["errors"]:
                    print("   console errors:", info["errors"][:3])
                t0 = time.time()
                evaluate(d)
                timing[d] = {"capture_s": round(t_cap, 1), "frames": info["frames"], "frames_per_s": round(info["frames_per_s"], 2), "encode_s": round(info.get("encode_s", 0), 1),
                             "evaluate_s": round(time.time() - t0, 1), "gpu": info["gpu"], "size": list(size), "capture_fps": fps}
                (HERE / "timing.json").write_text(json.dumps(timing, indent=1))
                print(f"   capture {t_cap:.0f}s ({info['frames_per_s']:.1f} fps written), evaluate {time.time() - t0:.0f}s", flush=True)
                finish(d, SETS[a.res]["ev"] + n, a.keep_frames)
    if a.cleanup:
        for sname in SETS:
            for n in ORDER:
                finish(dirname(sname, n), evname(sname, n), a.keep_frames)
    report(timing)


# ------------------------------------------------------------------ report
def fmt(x, nd=2, pct=False):
    if x is None:
        return "n/a"
    return f"{x:.{nd}f}" + ("%" if pct else "")


def load_set(sname):
    R = {}
    for n in ORDER:
        p = DATA / dirname(sname, n) / "results.json"
        if p.exists():
            R[n] = json.loads(p.read_text())
    return R


def meaningful(R, n, est):
    """The detector's verdicts mean something only when it finds at least 5% of the pen when calm."""
    return est != "detector" or R[n]["estimators"]["detector"]["detection_share_by_phase"]["front"]["calm"] >= 0.05


def rows_for(est: str, R):
    rows = []
    for n, rr in R.items():
        e = rr["estimators"][est]
        v = e["verdict"]
        rows.append(dict(run=n, label=RUNS[n]["label"], ok=meaningful(R, n, est), calm_share=e["detection_share_by_phase"]["front"]["calm"],
                         rho=e["spearman_raw_vs_true"]["front"], hold_mape=e["mape_pct"]["front"]["hold"], hold_bias=e["bias_pct"]["front"]["hold"], lag=e["crowded"]["lag_s"],
                         rank=e["ranking_share_correct"]["smoothed_estimate"]["all"], cross=e["crowded"]["hold_crossings_of_line"],
                         above=e["crowded"]["hold_share_above_line"], v_rank=v["ranking_8_of_10"]["pass"], v_lag=v["crowded_within_3s"]["pass"], v_flick=v["no_flicker_in_hold"]["pass"]))
    return rows


def md_table(rows, est):
    det = est == "detector"
    h = ("| run | " + ("finds >= 5% of the pen when calm | " if det else "") + "Spearman raw vs true (front) | error in the hold (front, MAPE / bias) | crowded lag | ranking right | "
         "crossings of the crowded line in the hold (share of hold above it) | ranking >=8/10 | crowded <=3 s | no flicker | level right in the hold (bias within 50%) |\n"
         "|---|" + ("---|" if det else "") + "---|---|---|---|---|---|---|---|---|\n")
    for r in rows:
        P = (lambda b: "pass" if b else "FAIL") if r["ok"] else (lambda b: "n/m")
        lag = "never" if r["lag"] is None else f"{r['lag']:+.1f} s"
        h += (f"| {r['label']} | " + (f"{'yes' if r['ok'] else 'NO'} ({100 * r['calm_share']:.1f}%) | " if det else "") +
              f"{fmt(r['rho'])} | {r['hold_mape']:.0f}% / {r['hold_bias']:+.0f}% | {lag} | {100 * r['rank']:.0f}% | {r['cross']} ({100 * r['above']:.0f}%) | "
              f"{P(r['v_rank'])} | {P(r['v_lag'])} | {P(r['v_flick'])} | {P(abs(r['hold_bias']) <= 50)} |\n")
    return h


def heatmap(R, path, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    names = list(R)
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
            if not meaningful(R, n, est):
                good[i, j] = np.nan
                txt[i][j] = "n/m"
    cm = plt.get_cmap("RdYlGn").copy()
    cm.set_bad("#cccccc")
    fig, ax = plt.subplots(figsize=(13, 0.55 * len(names) + 2.4))
    ax.imshow(np.ma.masked_invalid(good), cmap=cm, vmin=0, vmax=1, aspect="auto")
    for i in range(len(names)):
        for j in range(len(cols)):
            ax.text(j, i, txt[i][j], ha="center", va="center", fontsize=9, color="#555" if txt[i][j] == "n/m" else "black")
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels([c[2] for c in cols], fontsize=8)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels([RUNS[n]["label"] for n in names], fontsize=9)
    ax.axvline(3.5, color="black", lw=2)
    ax.text(1.5, -1.25, "detector (the app's counter)", ha="center", fontsize=10, weight="bold")
    ax.text(5.5, -1.25, "head blobs (spike 6)", ha="center", fontsize=10, weight="bold")
    ax.set_title(title + "   (grey n/m: the detector finds under 5% of the pen when calm, so its numbers are not meaningful)", fontsize=9, pad=40)
    ax.xaxis.tick_top()
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def blender_table(d):
    """Detections against true count (8 equal bins), like spike 5."""
    import csv
    rows = list(csv.DictReader(open(DATA / d / "series_detector.csv")))
    tf = np.array([float(r["true_front"]) for r in rows]); raw = np.array([float(r["raw_front"]) for r in rows])
    edges = np.linspace(tf.min(), tf.max() + 1e-9, 9)
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        m = (tf >= a) & (tf < b)
        if m.any():
            out.append((f"{a:.0f}-{b:.0f}", int(m.sum()), float(tf[m].mean()), float(raw[m].mean()), float(raw[m].sum() / tf[m].sum())))
    from scipy.stats import spearmanr
    return out, float(spearmanr(tf, raw)[0])


def set_section(sname, R, timing, L):
    S = SETS[sname]
    L += [f"# {S['title']}", ""]
    if sname == "1080p":
        L += ["Secondary: the app's real camera feed is 4K, and at 1080p the detector finds under 5% of the pen, so its verdicts there are marked n/m (not meaningful) and only the head-blob table carries information.", ""]
    for est, title in (("detector", "Estimator 1: the app's detector (`_Detector` + `count_in_areas`)"), ("headblob", "Estimator 2: head blobs (spike 6 `dense.py`)")):
        L += [f"## {title} ({sname})", "", md_table(rows_for(est, R), est)]
    L += [f"## Detector: share of the true front-pen count that is detected, by phase ({sname})", "",
          "| run | calm | surge | hold | dispersal | back area calm / hold | seconds per update | updates per s |", "|---|---|---|---|---|---|---|---|"]
    for n, rr in R.items():
        e = rr["estimators"]["detector"]
        s = e["detection_share_by_phase"]
        L.append(f"| {RUNS[n]['label']} | {100 * s['front']['calm']:.1f}% | {100 * s['front']['surge']:.1f}% | {100 * s['front']['hold']:.1f}% | {100 * s['front']['dispersal']:.1f}% | "
                 f"{100 * s['back']['calm']:.0f}% / {100 * s['back']['hold']:.0f}% | {e['seconds_per_update']:.2f} | {e['updates_per_s']:.1f} |")
    L.append("")
    if "w_clear" in R:
        tab, rho = blender_table(dirname(sname, "w_clear"))
        L += [f"## Cross-check against the Blender render (spike 5), clear / mast / 2.7 at {sname}: detections against the true front-pen count", "",
              "| true count bin | samples | mean true | mean raw detections | detected share |", "|---|---|---|---|---|"]
        for b_ in tab:
            L.append(f"| {b_[0]} | {b_[1]} | {b_[2]:.0f} | {b_[3]:.1f} | {100 * b_[4]:.1f}% |")
        L += ["", f"Spearman true vs raw detections in the front pen: **{rho:.2f}** (Blender festival render at 4K: -0.66; clean render: -0.26).", ""]
    L += [f"## Timings ({sname})", "", "| run | capture + encode (s) | frames written per s | encode (s) | evaluate (s) | capture rate (fps) |", "|---|---|---|---|---|---|"]
    tot = 0.0
    for n in R:
        t = timing.get(dirname(sname, n))
        if t:
            tot += t["capture_s"] + t["evaluate_s"]
            L.append(f"| {RUNS[n]['label']} | {t['capture_s']:.0f} | {t['frames_per_s']:.1f} | {t['encode_s']:.0f} | {t['evaluate_s']:.0f} | {t.get('capture_fps', 10)} |")
    L += ["", f"Set total (capture + encode + evaluate): {tot / 60:.1f} min.", ""]


def report(timing):
    sets = {sn: load_set(sn) for sn in SETS}
    allr = {sn: R for sn, R in sets.items()}
    (HERE / "results_all.json").write_text(json.dumps(allr, indent=1))
    for sn, R in sets.items():
        for n in R:
            for est in ("detector", "headblob"):
                shutil.copy(DATA / dirname(sn, n) / f"series_{est}.png", EV / f"series_{evname(sn, n)}_{est}.png")
        if sn == "4k" and R:
            heatmap(R, EV / "matrix_4k.png", "4K, standard 45 s timeline")
        if sn == "1080p" and R:
            heatmap(R, EV / "matrix_1080p.png", "1080p, standard 45 s timeline")
        if "w_clear" in R:
            for est in ("detector", "headblob"):
                shutil.copy(DATA / dirname(sn, "w_clear") / f"series_{est}.png", EV / f"series_clear_mast_2.7_{sn}_{est}.png")
    summ = (HERE / "summary_4k.txt")
    L = ["# Benchmark results: the app's camera counter against exact truth in the simulator", ""]
    if summ.exists():
        L += ["## Summary (4K, the app's real resolution)", ""] + summ.read_text(encoding="utf-8").strip().splitlines() + [""]
    L += ["Everything below is measured on COMPUTER-GENERATED footage (`sim/`), 45 s per run: 10 s calm (front pen at 40% of its packed count, back area 606), "
          "10 s surge, 15 s packed hold (back area 270: the pen fills from the back area, people walk at 1.6x speed), 10 s dispersal of a quarter of the pen. "
          "4K runs are captured at 6 frames per second (clear / mast / 2.7 at 4K is the earlier run at 10), 1080p runs at 10; estimators are sampled about 3 per second. "
          "Truth is exact: a person counts for a zone when their feet are inside its ground polygon (`count`), `visible` counts the ones whose head shows in the id pass. Both estimators are scored against `count`.", "",
          "Settings: detector = the app's real `_Detector` + `count_in_areas` + `Smoother(7)` with the settings of `app/config/camera.json` (yolo11n, 640 px tiles upscaled to 960, "
          "conf 0.25, tile and conf from `ZoneCounter` defaults), box centres tested against the zone polygon lifted to 0.9 m, scale (people per detection) fitted on the calm phase only. "
          "Head blobs = `spikes/6-dense-measure/dense.py` defaults, piecewise-linear map through 4 labelled frames of the same run (t = 5, 15, 27 and 43 s, true counts from truth.csv, no empty-site frame), then `Smoother(7)`. "
          "Neither estimator was changed or tuned for the simulator.", "",
          "Bars: ranking right in 8 of 10 samples (fuller zone by truth is fuller by estimate); crowded line (85% of the packed count) crossed within 3 s of the truth; no crossings of that line during the hold. "
          "'no flicker' is marked FAIL when the estimate never gets near the line (0 crossings because it is always far below). "
          "n/m = not meaningful: the detector's verdicts are only meaningful when it finds at least 5% of the front pen when calm, because its scale is fitted on that phase.", ""]
    for sn in ("4k", "1080p"):
        if sets[sn]:
            set_section(sn, sets[sn], timing, L)
    L += ["## Files", "", "Per run `data/sim/<run>/` (git-ignored): `video.mp4`, `truth.csv`, `people.jsonl`, `areas.json`, `scenario.json`, `results.json`, `series_<estimator>.csv/png`, `hold_frame.jpg` "
          "(the frames themselves are deleted after evaluation). Here `sim/bench/evidence/`: `matrix_4k.png`, `matrix_1080p.png`, `series_*` plots, `frame_<run>.jpg` (hold phase, t = 28 s)."]
    (HERE / "RESULTS.md").write_text("\n".join(L), encoding="utf-8")
    print("wrote", HERE / "RESULTS.md")


if __name__ == "__main__":
    main()
