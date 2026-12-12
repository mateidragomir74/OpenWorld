"""Sanity on real footage (no truth). Uncalibrated raw measures + overlay showing ground/not-ground (red tint) and head blobs (green).
Homography is a by-eye guess (sizes below are guesses, only the absolute scale depends on them)."""
import json, sys
from common import *
W, H = 3840, 2160
cfg = json.load(open(REPO / "app/config/camera.json"))["areas"]
KAPPA_REAL = 0.75
P = dict(k=8.0)   # real sand varies more across the frame than the render: tolerance widened by eye (synthetic: 4)
areas = {"front": D.Area("front", np.array(cfg["front"]) * [W, H], (36, 32), (W, H), kappa=KAPPA_REAL),
         "back": D.Area("back", np.array([[0.50, 1.0], [1.0, 1.0], [1.0, 0.62], [0.68, 0.62]]) * [W, H], (37, 23), (W, H), kappa=KAPPA_REAL),
         "empty_sand": D.Area("empty_sand", np.array([[0.40, 0.95], [0.45, 0.95], [0.45, 0.84], [0.40, 0.84]]) * [W, H], (2.2, 4.0), (W, H), kappa=KAPPA_REAL)}
def refmask(box):
    m = np.zeros((H, W), bool); m[int(box[1] * H):int(box[3] * H), int(box[0] * W):int(box[2] * W)] = True; return m
REF_LOW = refmask((0.333, 0.75, 0.375, 0.817))      # bare pale sand between tent and pen, left of the empty patch (by eye)
REF_GOLD = REF_LOW
clips = {"beach": ("data/footage/pexels-35386384-6to18s-4k.mp4", 15), "static": ("data/footage/static-dense-35386384-34s.mp4", 15)}
out = {}
for name, (path, every) in clips.items():
    cap = cv2.VideoCapture(str(REPO / path)); f = 0; rows = []; keep = None
    nf = int(cap.get(7))
    while True:
        if not cap.grab(): break
        if f % every == 0:
            fr = cap.retrieve()[1]
            r1 = D.measure_frame(fr, {k: areas[k] for k in ("front", "back")}, REF_LOW, None, with_texture=False, params=P)
            r2 = D.measure_frame(fr, {"empty_sand": areas["empty_sand"]}, REF_GOLD, None, with_texture=False, params=P)
            rows.append({"frame": f, **{f"{k}_{m}": r1[k][m] for k in ("front", "back") for m in ("cov", "blobs", "blob_per_m2")},
                         "empty_sand_cov": r2["empty_sand"]["cov"], "empty_sand_blobs": r2["empty_sand"]["blobs"], "empty_sand_blob_per_m2": r2["empty_sand"]["blob_per_m2"]})
            if f >= nf // 2 and keep is None:
                keep = fr.copy(); r1m = D.measure_frame(fr, {k: areas[k] for k in ("front", "back")}, REF_LOW, None, want_maps=True, with_texture=False, params=P)
                r2m = D.measure_frame(fr, {"empty_sand": areas["empty_sand"]}, REF_GOLD, None, want_maps=True, with_texture=False, params=P)
        f += 1
    series = {k: np.array([r[k] for r in rows]) for k in rows[0]}
    stat = {k: {"mean": round(float(v.mean()), 3), "cv_pct": round(float(100 * v.std() / max(v.mean(), 1e-9)), 2), "min": round(float(v.min()), 3), "max": round(float(v.max()), 3)} for k, v in series.items() if k != "frame"}
    out[name] = {"samples": len(rows), "stats": stat}
    w = csv.DictWriter(open(HERE / f"series/real_{name}.csv", "w", newline=""), fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    # overlay
    allm = {**r1m, **r2m}; img = keep.copy()
    for k, a in areas.items():
        m = allm[k]["_maps"]; ub = m["ub"]
        sub = img[ub[1]:ub[3], ub[0]:ub[2]]; ng = ~m["gm"]
        sub[ng] = (0.55 * sub[ng] + 0.45 * np.array([0, 0, 255])).astype(np.uint8)
    for k, a in areas.items():
        m = allm[k]["_maps"]; hb = m["head_bbox"]
        for x, y, _ in m["pts"]: cv2.circle(img, (int(x + hb[0]), int(y + hb[1])), 5, (0, 255, 0), -1)
        for reg, col in ((a.ground, (255, 255, 0)), (a.head, (255, 0, 255))): cv2.polylines(img, [np.round(reg.poly).astype(np.int32)], True, col, 4)
    rm_ = REF_LOW | REF_GOLD; cnt, _ = cv2.findContours(rm_.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE); cv2.drawContours(img, cnt, -1, (255, 255, 255), 4)
    cv2.imwrite(str(HERE / f"evidence/real_{name}_overlay.jpg"), cv2.resize(img, (1920, 1080), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(name, json.dumps(stat, indent=0)[:1500])
json.dump(out, open(HERE / "results_real.json", "w"), indent=1)
