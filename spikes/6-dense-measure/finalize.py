"""Extra checks and the merge: dispersal crossings, estimate CSV, matched clean calibration, estimate-vs-raw correlation, results.json."""
import json
from final import *
from bars import judge, crossings, smooth_series
S = SETUPS["festival"]; areas, aj = build_areas(S); rm, sok = setup_masks(S, areas); T = load_truth(S["truth"])
m2 = {k: a.area_m2 for k, a in areas.items()}
fr, F = read(HERE / "series/festival_base_e5.csv"); t = fr / FPS
emp = D.measure_frame(cv2.imread(str(S["empty"])), areas, rm, sok)
zero = {(ar, m): emp[ar][m] for ar in ("front", "back") for m in ("cov", "blobs")}
extra = {}
# blobs per true person
for ar in ("front", "back"):
    tr = T[f"{ar}_count"][fr]; x = F[f"{ar}_blobs"]
    extra.setdefault("blobs_per_person", {})[ar] = {p: round(float((x[(t >= a) & (t < b)] / tr[(t >= a) & (t < b)]).mean()), 2) for p, a, b in PHASES}
# crossings of the crowded line after 60 s, E0, both calibrations
for cname in ("cal4", "cal3"):
    cal = [f for _, f in S[cname]]
    ind, maps = estimators(F, fr, T, cal, zero, ["cov", "blobs"])
    est = ind["blobs"]; sm = {k: smooth_series(est[k]) for k in est}
    d = t >= 60
    extra.setdefault("dispersal_crowded_line_476", {})[cname] = {"crossings_raw_60_80s": crossings(est["front"][d], 476.0), "crossings_smoothed_60_80s": crossings(sm["front"][d], 476.0),
        "share_of_samples_smoothed_above_476_60_80s": round(float((sm["front"][d] >= 476).mean()), 3), "share_of_samples_smoothed_above_476_after_truth_is_420": round(float((sm["front"][t >= 73] >= 476).mean()), 3)}
    # estimate vs raw correlation for the E candidates
    j = (fr % 15 == 0) & ~np.isin(fr, cal)
    ca = {"E0_blobs": est, "E1": {a: (ind["blobs"][a] + ind["cov"][a]) / 2 for a in est}, "cov": ind["cov"]}
    extra.setdefault("estimate_spearman_judged_front_back", {})[cname] = {k: [round(float(spearmanr(T[f"{a}_count"][fr][j], v[a][j])[0]), 3) for a in ("front", "back")] for k, v in ca.items()}
    if cname == "cal4":
        with open(HERE / "series/estimate_E0_cal4.csv", "w", newline="") as fh:
            w = csv.writer(fh); w.writerow(["frame", "time_s", "front_true", "back_true", "front_est_raw", "front_est_smoothed", "back_est_raw", "back_est_smoothed", "is_calibration_frame"])
            for i, f in enumerate(fr): w.writerow([f, f / FPS, T["front_count"][f], T["back_count"][f], round(est["front"][i], 1), sm["front"][i], round(est["back"][i], 1), sm["back"][i], int(f in cal)])
# clean: headline 4-frame (75,345,675,1125) and matched 3-frame (75,345,675); raw vs estimate correlation
C = SETUPS["clean"]; careas, caj = build_areas(C); CT = load_truth(C["truth"]); m2c = {k: a.area_m2 for k, a in careas.items()}
cfr, CF = read(HERE / "series/clean_base_e5.csv")
extra["clean_matched_calibration"] = {}
for nm, cal in (("headline_75_345_675_1125", [75, 345, 675, 1125]), ("matched_75_345_675", [75, 345, 675])):
    ind, _ = estimators(CF, cfr, CT, cal, {}, ["cov", "blobs"])
    bars, _sm = judge(cfr, ind["blobs"], CT, m2c, cal); j = (cfr % 15 == 0) & ~np.isin(cfr, cal)
    extra["clean_matched_calibration"][nm] = {"ranking_count": bars["ranking_count"], "ranking_density": bars["ranking_density"], "crowded": bars["crowded"], "hold": bars["hold"],
        "dispersal": bars["dispersal"], "mape_smoothed": bars["mape_smoothed"], "estimate_spearman_front_back": [round(float(spearmanr(CT[f"{a}_count"][cfr][j], ind["blobs"][a][j])[0]), 3) for a in ("front", "back")],
        "raw_blobs_spearman_front_back": [round(float(spearmanr(CT[f"{a}_count"][cfr][j], CF[f"{a}_blobs"][j])[0]), 3) for a in ("front", "back")]}
json.dump(extra, open(HERE / "results_extra.json", "w"), indent=1)
print(json.dumps(extra, indent=1)[:6000])
names = [("festival_stage1", "results_festival_stage1.json"), ("robustness_and_clean", "results_stage2.json"), ("E0_bars", "results_E0_bars.json"), ("speed", "results_speed.json"),
         ("real_clips", "results_real.json"), ("detector_sweep", "results_detector_sweep.json"), ("raw_measures", "results_raw_measures.json"), ("extra", "results_extra.json")]
json.dump({k: json.load(open(HERE / f)) for k, f in names}, open(HERE / "results.json", "w"), indent=1)
print("settings rows", len(json.load(open(HERE / "results_detector_sweep.json"))))
