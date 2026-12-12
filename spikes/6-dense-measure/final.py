"""Calibrate, estimate, judge. Festival (cal4 and cal3), light drift, clean-video transfer. Writes results.json."""
import json, pickle, sys
from scipy.stats import spearmanr
from common import *
from calib import *
from bars import judge, smooth_series
from detsweep import finalize

def read(path):
    rows = list(csv.DictReader(open(path))); return np.array([int(r["frame"]) for r in rows]), {k: np.array([float(r[k]) for r in rows]) for k in rows[0] if k != "frame"}

def det_counts(pkl, areas_body, wh, frames, conf=0.04):
    d = pickle.load(open(pkl, "rb"))["dets"]; out = {k: [] for k in areas_body}
    from app.sensing.counter import count_in_areas
    def cnt(B, S, T):
        b = finalize(B, S, T, conf, 300, 0.5); pts = np.column_stack([(b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2]) if len(b) else np.zeros((0, 2))
        return count_in_areas(pts, areas_body, *wh)
    for f in frames:
        c = cnt(*d[f]); [out[k].append(c[k]) for k in out]
    e = cnt(*d["empty"])
    return {k: np.array(v, float) for k, v in out.items()}, e

def estimators(F, fr, T, cal_frames, zero, feats, areas=("front", "back")):
    """feats: names in F (prefix area_). zero: {(area,feat): measure of the empty site or None}. Returns {estimator: {area: est}}."""
    idx = {f: i for i, f in enumerate(fr)}; out = {}
    maps = {}
    for ar in areas:
        tr = T[f"{ar}_count"][fr]
        for m in feats:
            x = F[f"{ar}_{m}"]; ms = ([zero[(ar, m)]] if zero.get((ar, m)) is not None else []) + [x[idx[f]] for f in cal_frames]
            ns = ([0.0] if zero.get((ar, m)) is not None else []) + [tr[idx[f]] for f in cal_frames]
            maps[(ar, m)] = fit_map(ms, ns)
    ind = {m: {ar: maps[(ar, m)](F[f"{ar}_{m}"]) for ar in areas} for m in feats}
    return ind, maps

def summarize(fr, est, T, cal_frames, name):
    ph = np.array([phase_of(f / 15) for f in fr]); r15 = (fr % 15 == 0) & ~np.isin(fr, list(cal_frames))
    o = {}
    for ar in est:
        tr = T[f"{ar}_count"][fr]
        o[ar] = {"spearman_judged_every15": round(float(spearmanr(tr[r15], est[ar][r15])[0]), 3),
                 "mean_est": {p: round(float(est[ar][(ph == p) & r15].mean()), 1) for p in ("calm", "hold", "dispersal")},
                 "mean_true": {p: round(float(tr[(ph == p) & r15].mean()), 1) for p in ("calm", "hold", "dispersal")}}
    return o

if __name__ == "__main__":
    R = {}
    S = SETUPS["festival"]; areas, aj = build_areas(S); rm, sok = setup_masks(S, areas); T = load_truth(S["truth"])
    m2 = {k: a.area_m2 for k, a in areas.items()}
    fr, F = read(HERE / "series/festival_base_e5.csv")
    emp = D.measure_frame(cv2.imread(str(S["empty"])), areas, rm, sok)
    body = {k: v["body"] for k, v in aj.items()}
    dc, dempty = det_counts(HERE / "series/det_festival_n_t640_s1280_iou0.7_e5.pkl", body, S["wh"], fr)
    for ar in ("front", "back"): F[f"{ar}_det"] = dc[ar]
    zero = {(ar, m): emp[ar][m] for ar in ("front", "back") for m in ("cov", "blobs", "nonground_m2", "grad_mean", "edge_share", "cov_log")}
    zero.update({(ar, "det"): dempty[ar] for ar in ("front", "back")})
    R["empty_frame_measures"] = {ar: {m: round(float(emp[ar][m]), 3) for m in ("cov", "blobs", "edge_share", "grad_mean")} | {"det": dempty[ar]} for ar in ("front", "back")}
    feats = ["cov", "cov_log", "blobs", "edge_share", "grad_mean", "det"]
    for cname in ("cal4", "cal3"):
        cal = [f for _, f in S[cname]]
        ind, maps = estimators(F, fr, T, cal, zero, feats)
        cands = {f"B_{m}": ind[m] for m in feats}
        cands["E0_blobs"] = ind["blobs"]
        cands["E1_mean(blobs,cov)"] = {ar: (ind["blobs"][ar] + ind["cov"][ar]) / 2 for ar in ("front", "back")}
        cands["E2_mean(blobs,cov,det)"] = {ar: (ind["blobs"][ar] + ind["cov"][ar] + ind["det"][ar]) / 3 for ar in ("front", "back")}
        R[cname] = {"cal_frames": {n: f for n, f in S[cname]} | {"empty": "festival_empty.png"}, "candidates": {}}
        for nm, est in cands.items():
            bars, sm = judge(fr, est, T, m2, cal)
            R[cname]["candidates"][nm] = {"summary": summarize(fr, est, T, cal, nm), "bars": bars}
    # raw rank correlations with no calibration at all (judged = every 15th, minus cal4)
    json.dump(R, open(HERE / "results_festival_stage1.json", "w"), indent=1)
    for cname in ("cal4", "cal3"):
        print("=====", cname)
        for nm, v in R[cname]["candidates"].items():
            s, b = v["summary"], v["bars"]
            print(f"{nm:26s} rho F{s['front']['spearman_judged_every15']} B{s['back']['spearman_judged_every15']} | front est {s['front']['mean_est']} true {s['front']['mean_true']['calm']},{s['front']['mean_true']['hold']},{s['front']['mean_true']['dispersal']}")
            print(f"{'':26s} rank cnt {b['ranking_count']} dens {b['ranking_density']['all']} | lag {b['crowded']['lag_s']} flick {b['hold']['crossings_raw']}/{b['hold']['crossings_smoothed']} | disp drop {b['dispersal']['est_drop']} end {b['dispersal']['est_end_mean_75_80']} | mape F {b['mape_smoothed']['front']} B {b['mape_smoothed']['back']['all']}")
