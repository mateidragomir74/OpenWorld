import pickle, json
from scipy.stats import spearmanr
from common import *
from detsweep import finalize, RUNS
from app.sensing.counter import count_in_areas
S = SETUPS["festival"]; T = load_truth(S["truth"]); aj = json.load(open(S["areas"])); W, H = S["wh"]
body = {k: v["body"] for k, v in aj.items()}
idx = list(range(0, 1200, 15)); ph = np.array([phase_of(i / 15) for i in idx])
tr = {k: T[f"{k}_count"][idx] for k in body}
def counts(dets, conf, md, xiou):
    out = {k: [] for k in body}
    for i in idx:
        B, Sc, Tl = dets[i]; b = finalize(B, Sc, Tl, conf, md, xiou)
        pts = np.column_stack([(b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2]) if len(b) else np.zeros((0, 2))
        c = count_in_areas(pts, body, W, H)
        for k in body: out[k].append(c[k])
    B, Sc, Tl = dets["empty"]; b = finalize(B, Sc, Tl, conf, md, xiou)
    pts = np.column_stack([(b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2]) if len(b) else np.zeros((0, 2))
    return {k: np.array(v, float) for k, v in out.items()}, count_in_areas(pts, body, W, H)
# reproduce the old counter
z = np.load(REPO / "data/synthetic/festival/boxes_cache_festival.npz", allow_pickle=True)
oi = list(z["idx"]); old = {k: [] for k in body}
for i in idx:
    b = z["boxes"][oi.index(i)] * np.array([W, H, W, H]); pts = np.column_stack([(b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2])
    c = count_in_areas(pts, body, W, H)
    for k in body: old[k].append(c[k])
old = {k: np.array(v, float) for k, v in old.items()}
rows = []
def add(name, c, emp, sec, mb):
    rows.append(dict(setting=name, rho_front=round(float(spearmanr(tr["front"], c["front"])[0]), 3), rho_back=round(float(spearmanr(tr["back"], c["back"])[0]), 3),
        front_calm=round(float(c["front"][ph == "calm"].mean()), 1), front_hold=round(float(c["front"][ph == "hold"].mean()), 1),
        front_disp=round(float(c["front"][ph == "dispersal"].mean()), 1), back_calm=round(float(c["back"][ph == "calm"].mean()), 1), back_hold=round(float(c["back"][ph == "hold"].mean()), 1),
        empty_front=emp["front"], empty_back=emp["back"], sec_per_frame=None if sec is None else round(sec, 2), peak_mb=None if mb is None else round(mb)))
add("OLD cache (app config, conf .25)", old, {"front": None, "back": None}, None, None)
for run in RUNS:
    p = HERE / "series" / f"det_festival_{run}.pkl"
    if not p.exists(): continue
    d = pickle.load(open(p, "rb"))
    for conf in (0.25, 0.15, 0.08, 0.04):
        c, e = counts(d["dets"], conf, 300, 0.5); add(f"{run} conf{conf}", c, e, d["sec_per_frame"], d["peak_mb"])
    if run == "n_t640_s960_iou0.7":
        for conf in (0.25, 0.08):
            c, e = counts(d["dets"], conf, 3000, 0.5); add(f"{run} conf{conf} max_det3000", c, e, d["sec_per_frame"], d["peak_mb"])
            c, e = counts(d["dets"], conf, 300, 0.7); add(f"{run} conf{conf} cross-tile NMS0.7", c, e, d["sec_per_frame"], d["peak_mb"])
json.dump(rows, open(HERE / "results_detector_sweep.json", "w"), indent=1)
for r in rows: print(r["setting"], r["rho_front"], r["rho_back"], "front c/h/d", r["front_calm"], r["front_hold"], r["front_disp"], "back c/h", r["back_calm"], r["back_hold"], "empty", r["empty_front"], r["empty_back"], r["sec_per_frame"])
