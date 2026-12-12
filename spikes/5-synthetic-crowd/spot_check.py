"""Evidence without Blender. python spot_check.py <synthetic_dir> <video.mp4> <tag> [overlay_frame=100]
(1) feet of every person projected onto a frame with the ground polygons drawn, counted inside and compared with truth.csv;
(2) first vs last frame difference (fixed camera); (3) the 4 phase stills cut from the mp4 (1920 wide, < 500 KB)."""
import csv, json, sys
from pathlib import Path
import cv2, numpy as np
S, video, tag = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
fi = int(sys.argv[4]) if len(sys.argv) > 4 else 100
EV = Path(__file__).resolve().parent / "evidence"; EV.mkdir(exist_ok=True)
STILLS = {"calm": 105, "surge": 330, "hold": 675, "dispersal": 1125}
want = {fi, 0, 1199, *STILLS.values()}
cap = cv2.VideoCapture(video); frames = {}; f = 0
while True:
    ok, im = cap.read()
    if not ok: break
    if f in want: frames[f] = im
    f += 1
print("decoded frames", f)
H, W = frames[fi].shape[:2]
areas = json.load(open(S / "areas.json")); feet = np.load(S / "feet.npy")
Hm, _ = cv2.findHomography(np.array(areas["back"]["ground_poly_world_m"], np.float32), np.array(areas["back"]["ground"], np.float32) * [W, H])
pts = cv2.perspectiveTransform(feet[fi].reshape(-1, 1, 2).astype(np.float32), Hm).reshape(-1, 2)
im = frames[fi].copy(); res = {}
for key, col in (("front", (0, 0, 255)), ("back", (0, 200, 0))):
    poly = (np.array(areas[key]["ground"]) * [W, H]).astype(np.int32)
    cv2.polylines(im, [poly], True, col, max(2, W // 640))
    res[key] = int(sum(cv2.pointPolygonTest(poly.astype(np.float32).reshape(-1, 1, 2), (float(x), float(y)), False) >= 0 for x, y in pts))
for x, y in pts:
    cv2.circle(im, (int(x), int(y)), max(3, W // 480), (0, 255, 255), -1)
row = list(csv.DictReader(open(S / "truth.csv")))[fi]
txt = f"frame {fi}: feet in front {res['front']} (truth.csv {row['front_count']}), back {res['back']} (truth.csv {row['back_count']})"
print(txt)
im = cv2.resize(im, (1920, int(H * 1920 / W)), interpolation=cv2.INTER_AREA)
cv2.putText(im, txt, (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 5); cv2.putText(im, txt, (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
cv2.imwrite(str(EV / f"truth_overlay_{tag}_f{fi:04d}.jpg"), im, [cv2.IMWRITE_JPEG_QUALITY, 80])
a, b = frames[0].astype(int), frames[1199].astype(int)
sx = lambda v: int(v * W / 1920); sy = lambda v: int(v * H / 1080)
reg = (slice(0, sy(120)), slice(sx(1500), W))  # far trees / sky region, no people expected
print("first vs last frame: mean abs diff top-right background", round(float(np.abs(a[reg] - b[reg]).mean()), 3),
      "| stage roof strip", round(float(np.abs(a[sy(0):sy(60), sx(600):sx(1300)] - b[sy(0):sy(60), sx(600):sx(1300)]).mean()), 3))
for n, fr in STILLS.items():
    p = EV / f"still_{tag}_{n}_f{fr:04d}.jpg"
    img = cv2.resize(frames[fr], (1920, int(H * 1920 / W)), interpolation=cv2.INTER_AREA); q = 88
    while True:
        cv2.imwrite(str(p), img, [cv2.IMWRITE_JPEG_QUALITY, q])
        if p.stat().st_size < 480_000 or q <= 40: break
        q -= 4
    print(p.name, p.stat().st_size // 1024, "KB q", q)
