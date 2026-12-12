"""One pass over a synthetic video: every `--every`th frame -> dense measures per area -> series/<setup>_<drift>_e<N>.csv
usage: extract.py festival|clean --every 5 --drift base"""
import argparse, time
from common import *
ap = argparse.ArgumentParser(); ap.add_argument("setup"); ap.add_argument("--every", type=int, default=5); ap.add_argument("--drift", default="base")
a = ap.parse_args()
S = SETUPS[a.setup]; areas, aj = build_areas(S); ref_mask, static_ok = setup_masks(S, areas)
out = HERE / "series" / f"{a.setup}_{a.drift}_e{a.every}.csv"
cap = cv2.VideoCapture(str(S["video"])); f = 0; rows = []; tt = []
while True:
    if not cap.grab(): break
    if f % a.every == 0:
        _, fr = cap.retrieve()
        fr = apply_drift(fr, a.drift)
        t0 = time.time(); r = D.measure_frame(fr, areas, ref_mask, static_ok); tt.append(time.time() - t0)
        row = {"frame": f}
        for k in areas:
            for m, v in r[k].items(): row[f"{k}_{m}"] = v
        row["ref_mu0"], row["ref_mu1"], row["ref_ybar"] = float(r["_ref"].mu[0]), float(r["_ref"].mu[1]), r["_ref"].ybar
        rows.append(row)
    f += 1
assert f == 1200, f
w = csv.DictWriter(open(out, "w", newline=""), fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(out, len(rows), "mean s/frame", np.mean(tt))
