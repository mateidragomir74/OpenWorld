"""Candidates B, C, D (+ detector later) on the festival series: rank correlation, separation, calibrated error."""
import json, sys
from common import *
from calib import *
S = SETUPS["festival"]; areas, aj = build_areas(S); rm, sok = setup_masks(S, areas)
T = load_truth(S["truth"])
def read(path):
    rows = list(csv.DictReader(open(path))); fr = np.array([int(r["frame"]) for r in rows])
    return fr, {k: np.array([float(r[k]) for r in rows]) for k in rows[0] if k != "frame"}
fr, F = read(HERE / "series/festival_base_e5.csv")
emp = cv2.imread(str(S["empty"])); E = D.measure_frame(emp, areas, rm, sok)
cal4 = [f for _, f in S["cal4"]]; cal3 = [f for _, f in S["cal3"]]
idx = {f: i for i, f in enumerate(fr)}
ph = np.array([phase_of(f / 15) for f in fr])
res = {}
for ar in ("front", "back"):
    tr = T[f"{ar}_count"][fr]
    for m in ("cov", "cov_log", "blobs", "edge_share", "grad_mean", "nonground_m2"):
        x = F[f"{ar}_{m}"]; e0 = E[ar][m] if m in E[ar] else 0.0
        r15 = (fr % 15 == 0)
        for cname, cal in (("cal4", cal4), ("cal3", cal3)):
            judged = r15 & ~np.isin(fr, cal)
            g = fit_map([e0] + [x[idx[f]] for f in cal], [0] + [tr[idx[f]] for f in cal])
            est = g(x)
            res[f"{ar}/{m}/{cname}"] = dict(
                rho=round(float(spearmanr(tr[judged], x[judged])[0]), 3),
                raw_mean={p: round(float(x[(ph == p) & judged].mean()), 3) for p in ("calm", "hold", "dispersal")},
                est_mean={p: round(float(est[(ph == p) & judged].mean()), 1) for p in ("calm", "hold", "dispersal")},
                true_mean={p: round(float(tr[(ph == p) & judged].mean()), 1) for p in ("calm", "hold", "dispersal")},
                mape={p: round(mape(est[(ph == p) & judged], tr[(ph == p) & judged]), 1) for p in ("calm", "surge", "hold", "dispersal")})
for k, v in res.items():
    if k.endswith("cal4"): print(k, "rho", v["rho"], "est", v["est_mean"], "true", v["true_mean"], "mape", v["mape"])
