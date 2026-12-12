"""Robustness (light drift) and transfer to the clean video, for the chosen estimator E0 (head-blob count -> people) and its parts."""
import json
from final import *
R = json.load(open(HERE / "results_festival_stage1.json"))
S = SETUPS["festival"]; areas, aj = build_areas(S); rm, sok = setup_masks(S, areas); T = load_truth(S["truth"])
fr, F = read(HERE / "series/festival_base_e5.csv")
emp = D.measure_frame(cv2.imread(str(S["empty"])), areas, rm, sok)
zero = {(ar, m): emp[ar][m] for ar in ("front", "back") for m in ("cov", "blobs")}
out = {"drift": {}, "clean": {}}
for cname in ("cal4", "cal3"):
    cal = [f for _, f in S[cname]]
    ind, maps = estimators(F, fr, T, cal, zero, ["cov", "blobs"])
    i15 = np.nonzero(fr % 15 == 0)[0]; fr15 = fr[i15]; judged = ~np.isin(fr15, cal)
    for dn in ("dark", "bright", "warm", "cool"):
        fd, Fd = read(HERE / f"series/festival_{dn}_e15.csv"); assert (fd == fr15).all()
        rec = {}
        for m in ("blobs", "cov"):
            for ar in ("front", "back"):
                e0 = ind[m][ar][i15]; e1 = maps[(ar, m)](Fd[f"{ar}_{m}"]); tr = T[f"{ar}_count"][fr15]
                rec[f"{m}/{ar}"] = {"mean_signed_change_pct": round(float(100 * np.mean((e1 - e0)[judged] / e0[judged])), 1),
                                    "mean_abs_change_pct": round(float(100 * np.mean(np.abs(e1 - e0)[judged] / e0[judged])), 1),
                                    "mape_vs_truth_pct": round(float(100 * np.mean(np.abs(e1 - tr)[judged] / tr[judged])), 1),
                                    "mape_undrifted_pct": round(float(100 * np.mean(np.abs(e0 - tr)[judged] / tr[judged])), 1)}
        out["drift"].setdefault(cname, {})[dn] = rec
# clean transfer
C = SETUPS["clean"]; careas, caj = build_areas(C); CT = load_truth(C["truth"]); m2c = {k: a.area_m2 for k, a in careas.items()}
cfr, CF = read(HERE / "series/clean_base_e5.csv")
for k in ("front", "back"): print("clean sizes", k, careas[k].size_m)
ccal = [75, 345, 675, 1125]
print("clean cal truth", [(f, CT["front_count"][f], CT["back_count"][f]) for f in ccal])
ind, maps = estimators(CF, cfr, CT, ccal, {}, ["cov", "blobs", "nonground_m2", "edge_share", "grad_mean"])
cands = {"B_cov": ind["cov"], "B_blobs": ind["blobs"], "E1_mean(blobs,cov)": {ar: (ind["blobs"][ar] + ind["cov"][ar]) / 2 for ar in ("front", "back")}}
cands["E0_blobs"] = ind["blobs"]
out["clean"] = {"cal_frames": ccal, "no_empty_anchor": True, "candidates": {}}
for nm, est in cands.items():
    bars, sm = judge(cfr, est, CT, m2c, ccal)
    out["clean"]["candidates"][nm] = {"summary": summarize(cfr, est, CT, ccal, nm), "bars": bars}
    s, b = out["clean"]["candidates"][nm]["summary"], bars
    print(nm, "rho", s["front"]["spearman_judged_every15"], s["back"]["spearman_judged_every15"], s["front"]["mean_est"], s["front"]["mean_true"], "rank", b["ranking_count"]["all"], b["ranking_density"]["all"], "mape", b["mape_smoothed"]["front"]["all"], b["mape_smoothed"]["back"]["all"])
json.dump(out, open(HERE / "results_stage2.json", "w"), indent=1)
for cn in out["drift"]:
    for dn, rec in out["drift"][cn].items(): print(cn, dn, {k: (v["mean_signed_change_pct"], v["mape_vs_truth_pct"], v["mape_undrifted_pct"]) for k, v in rec.items() if k.startswith("blobs")})
