import json
from final import *
S = SETUPS["festival"]; areas, aj = build_areas(S); T = load_truth(S["truth"])
fr, F = read(HERE / "series/festival_base_e5.csv"); t = fr / FPS
body = {k: v["body"] for k, v in aj.items()}
dc, _ = det_counts(HERE / "series/det_festival_n_t640_s1280_iou0.7_e5.pkl", body, S["wh"], fr)
for ar in dc: F[f"{ar}_det"] = dc[ar]
cal = [f for _, f in S["cal4"]]; j = (fr % 15 == 0) & ~np.isin(fr, cal)
rows = {}
for m in ("cov", "cov_log", "blobs", "edge_share", "grad_mean", "det"):
    rec = {}
    for ar in ("front", "back"):
        x = F[f"{ar}_{m}"]; tr = T[f"{ar}_count"][fr]
        rec[ar] = {"rho_judged": round(float(spearmanr(tr[j], x[j])[0]), 3), "mean_calm_0_15s": round(float(x[j & (t < 15)].mean()), 3), "mean_hold_30_60s": round(float(x[j & (t >= 30) & (t < 60)].mean()), 3), "mean_end_75_80s": round(float(x[(t >= 75)].mean()), 3),
                   "true_calm": float(tr[j & (t < 15)].mean()), "true_hold": float(tr[j & (t >= 30) & (t < 60)].mean()), "true_end": float(tr[t >= 75].mean())}
    rows[m] = rec
    print(m, {a: (r["rho_judged"], r["mean_calm_0_15s"], r["mean_hold_30_60s"], r["mean_end_75_80s"]) for a, r in rec.items()})
json.dump(rows, open(HERE / "results_raw_measures.json", "w"), indent=1)
