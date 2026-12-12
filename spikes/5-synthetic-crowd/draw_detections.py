"""Every detection box coloured by the area it is assigned to (centre point test, config areas), both polygons, true feet as dots.
python draw_detections.py <synthetic_dir> <video> <boxes_cache.npz> <config.json> <tag>   -> evidence/det_<tag>_{calm,hold}[_crop].jpg + prints counts"""
import json, sys
from pathlib import Path
import cv2, numpy as np
S, video, cache, cfgp, tag = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
EV = Path(__file__).resolve().parent / "evidence"
cfg = json.load(open(cfgp)); areas = cfg["areas"]; aj = json.load(open(S / "areas.json")); feet = np.load(S / "feet.npy")
z = np.load(cache, allow_pickle=True); idx = list(z["idx"]); boxes = list(z["boxes"])
cap = cv2.VideoCapture(video); fr = {}; f = 0; want = {105, 675}
while f <= 675:
    ok, im = cap.read()
    if not ok: break
    if f in want: fr[f] = im
    f += 1
for name, fi in (("calm", 105), ("hold", 675)):
    im = fr[fi]; H, W = im.shape[:2]; b = boxes[idx.index(fi)] * [W, H, W, H]
    Hm, _ = cv2.findHomography(np.array(aj["back"]["ground_poly_world_m"], np.float32), np.array(aj["back"]["ground"], np.float32) * [W, H])
    fp = cv2.perspectiveTransform(feet[fi].reshape(-1, 1, 2).astype(np.float32), Hm).reshape(-1, 2)
    polys = {k: (np.array(v) * [W, H]).astype(np.float32).reshape(-1, 1, 2) for k, v in areas.items()}
    cols = {"front": (0, 0, 255), "back": (0, 200, 0), None: (160, 160, 160)}
    cnt = {"front": 0, "back": 0, None: 0}; wrong = 0
    t = max(1, W // 1280)
    for x1, y1, x2, y2 in b:
        c = ((x1 + x2) / 2, (y1 + y2) / 2)
        a = next((k for k, p in polys.items() if cv2.pointPolygonTest(p, c, False) >= 0), None)
        cnt[a] += 1
        cv2.rectangle(im, (int(x1), int(y1)), (int(x2), int(y2)), cols[a], t)
    for k, p in polys.items():
        cv2.polylines(im, [p.astype(np.int32)], True, cols[k], 2 * t)
    for x, y in fp: cv2.circle(im, (int(x), int(y)), max(2, t), (0, 255, 255), -1)
    print(tag, name, "boxes assigned:", {str(k): v for k, v in cnt.items()})
    s = 1920 / W; full = cv2.resize(im, (1920, int(H * s)), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(EV / f"det_{tag}_{name}.jpg"), full, [cv2.IMWRITE_JPEG_QUALITY, 80])
    pts = np.vstack([polys["front"].reshape(-1, 2)]); x0, y0 = pts.min(0).astype(int); x1, y1 = pts.max(0).astype(int)
    m = int(0.04 * W); crop = im[max(0, y0 - m):y1 + m, max(0, x0 - m):x1 + m]
    cv2.imwrite(str(EV / f"det_{tag}_{name}_pencrop.jpg"), crop[:, :], [cv2.IMWRITE_JPEG_QUALITY, 85])
