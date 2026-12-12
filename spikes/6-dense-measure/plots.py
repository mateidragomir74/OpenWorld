import json, matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from final import *
from bars import judge
S = SETUPS["festival"]; areas, aj = build_areas(S); rm, sok = setup_masks(S, areas); T = load_truth(S["truth"])
fr, F = read(HERE / "series/festival_base_e5.csv"); t = fr / FPS
body = {k: v["body"] for k, v in aj.items()}
dc, _ = det_counts(HERE / "series/det_festival_n_t640_s1280_iou0.7_e5.pkl", body, S["wh"], fr)
for ar in dc: F[f"{ar}_det"] = dc[ar]
# old counter (app config) from the cached boxes, scaled by the calm fit as in spike 5
from app.sensing.counter import count_in_areas, Smoother
z = np.load(REPO / "data/synthetic/festival/boxes_cache_festival.npz", allow_pickle=True); oi = list(z["idx"]); W, H = S["wh"]
old = {k: [] for k in body}
for i in fr:
    b = z["boxes"][oi.index(i)] * np.array([W, H, W, H]); pts = np.column_stack([(b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2]); c = count_in_areas(pts, body, W, H)
    for k in body: old[k].append(c[k])
old = {k: np.array(v, float) for k, v in old.items()}
calm = t < 15; oscale = {k: T[f"{k}_count"][fr][calm].sum() / old[k][calm].sum() for k in old}
emp = D.measure_frame(cv2.imread(str(S["empty"])), areas, rm, sok)
cal = [f for _, f in S["cal4"]]
zero = {(ar, "blobs"): emp[ar]["blobs"] for ar in ("front", "back")}
ind, maps = estimators(F, fr, T, cal, zero, ["blobs"])
est = ind["blobs"]; m2 = {k: a.area_m2 for k, a in areas.items()}
bars, sm = judge(fr, est, T, m2, cal)
cross = 0.85 * 560; cleared = 0.75 * 560
fig, ax = plt.subplots(2, 1, figsize=(12, 7.6), sharex=True)
cols = {"calm": "#e6efe6", "surge": "#f5ecd8", "hold": "#e6e6f5", "dispersal": "#f2e3e3"}
for a_, ar, ttl in zip(ax, ("front", "back"), ("Front pen: truth, old counter (scaled by calm fit), head-blob estimate (4 calibration frames)", "Back area")):
    for p, lo, hi in PHASES: a_.axvspan(lo, hi, color=cols[p], alpha=.9); a_.text((lo + hi) / 2, 1.01, p, transform=a_.get_xaxis_transform(), ha="center", fontsize=9)
    a_.plot(np.arange(1200) / FPS, T[f"{ar}_count"], "k", lw=2, label="truth")
    a_.plot(t, old[ar] * oscale[ar], color="#d99a4a", lw=1, label="old counter x scale (raw)")
    a_.plot(t, est[ar], color="#7fb2e5", lw=1, label="new estimate (raw)")
    a_.plot(t, sm[ar], color="#0b5fc4", lw=2, label="new estimate (smoothed, Smoother)")
    a_.plot(fr[np.isin(fr, cal)] / FPS, T[f"{ar}_count"][fr][np.isin(fr, cal)], "r^", ms=8, label="calibration frames")
    if ar == "front":
        a_.axhline(cross, color="r", ls="--", lw=1, label="crowded line 476"); a_.axhline(cleared, color="g", ls="--", lw=1, label="cleared line 420")
    a_.set_title(ttl, fontsize=10, pad=18); a_.set_ylabel("people"); a_.grid(alpha=.3); a_.legend(ncol=3, fontsize=8, loc="lower left" if ar == "front" else "upper right")
ax[1].set_xlabel("time (s)"); plt.tight_layout(); plt.savefig(HERE / "evidence/series_best.png", dpi=110); plt.close()
# scatter of the raw measures vs truth, front pen
ms = [("old detector count (app config)", old["front"]), ("detector t640->1280 conf .04", F["front_det"]), ("B coverage (cov)", F["front_cov"]), ("B -ln(1-cov)", F["front_cov_log"]),
      ("C head blobs", F["front_blobs"]), ("D edge share", F["front_edge_share"]), ("D mean gradient", F["front_grad_mean"])]
fig, axs = plt.subplots(2, 4, figsize=(16, 7.5)); tr = T["front_count"][fr]; ph = np.array([phase_of(x) for x in t])
pc = {"calm": "#2a9d4a", "surge": "#e0a020", "hold": "#3050c0", "dispersal": "#c03030"}
from scipy.stats import spearmanr
for a_, (nm, x) in zip(axs.ravel(), ms):
    for p in pc: a_.scatter(tr[ph == p], x[ph == p], s=12, c=pc[p], label=p)
    a_.set_title(f"{nm}\nSpearman {spearmanr(tr, x)[0]:.2f}", fontsize=9); a_.set_xlabel("true people in front pen"); a_.grid(alpha=.3)
axs.ravel()[0].legend(fontsize=8); axs.ravel()[-1].axis("off"); plt.tight_layout(); plt.savefig(HERE / "evidence/measures_vs_truth.png", dpi=100); plt.close()
json.dump({"bars_E0_cal4_smoothed": bars}, open(HERE / "results_E0_bars.json", "w"), indent=1)
print(json.dumps(bars, indent=1)[:3000])
