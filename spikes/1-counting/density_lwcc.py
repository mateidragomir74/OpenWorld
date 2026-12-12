"""Stretch: DM-Count density map (lwcc) per area vs the detector ranking. Weights are loaded from data/models/lwcc
(lwcc's own downloader writes to C:/.lwcc, which is broken on this machine, so weights_check is patched)."""
import sys, json, time
sys.path.insert(0, "spikes/1-counting")
import cv2, numpy as np, torch
import lwcc.util.functions as F
import lwcc.models.DMCount as DM
def wc(name, w): return f"D:/hackstage/data/models/lwcc/{name}_{w}.pth"
F.weights_check = wc; DM.weights_check = wc
from lwcc import LWCC
import areas as A, eye
res = {}
for w in ("QNRF", "SHA"):
    m = LWCC.load_model(model_name="DM-Count", model_weights=w)
    for clip in ("R", "B", "C"):
        rows = []; t0 = time.time()
        for i in range(10):
            cnt, dens = LWCC.get_count(f"data/work/frames/{clip}_{i}.png", model_name="DM-Count", model_weights=w, model=m, return_density=True)
            dens = np.asarray(dens, dtype=np.float32); h, wd = dens.shape
            out = {}
            for k, poly in A.AREAS[clip].items():
                mask = np.zeros((h, wd), np.uint8)
                cv2.fillPoly(mask, [(np.array(poly) * [wd, h]).astype(np.int32)], 1)
                out[k] = round(float((dens * mask).sum()), 1)
            rows.append(dict(total=round(float(cnt), 1), areas=out))
        dt = (time.time() - t0) / 10
        if clip == "R":
            sc = sum(abs(r["areas"][k] - eye.R_COUNTS[i][k]) for i, r in enumerate(rows) for k in r["areas"]) / 30
            ok = sum(max(r["areas"], key=r["areas"].get) == "mid" for r in rows)
            summ = dict(mae=round(sc, 2), busiest_ok=f"{ok}/10")
        else:
            rk = eye.B_RANK if clip == "B" else eye.C_RANK
            ex = sum(sorted(r["areas"], key=lambda k: -r["areas"][k]) == rk[i] for i, r in enumerate(rows))
            tiers = sum(sorted(r["areas"], key=lambda k: -r["areas"][k])[2:] == rk[i][2:] and set(sorted(r["areas"], key=lambda k: -r["areas"][k])[:2]) == set(rk[i][:2]) for i, r in enumerate(rows))
            summ = dict(exact_order=f"{ex}/10", tiers_ok=f"{tiers}/10")
        res[f"{w}_{clip}"] = dict(sec_per_frame=round(dt, 2), vram_mb=round(torch.cuda.max_memory_allocated() / 2**20), **summ, rows=rows)
        print(w, clip, {k: v for k, v in res[f"{w}_{clip}"].items() if k != "rows"}, "first frames:", rows[0], rows[5], flush=True)
json.dump(res, open("spikes/1-counting/evidence/density_lwcc.json", "w"), indent=1)
