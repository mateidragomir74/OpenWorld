"""Festival look: heights in px, density, detection on a still vs truth, stack against the real reference.
python look_check.py <frame_index>   (uses data/synthetic/festival/{frames,truth.csv,areas.json,feet.npy})"""
import csv, json, subprocess, sys
from pathlib import Path
import cv2, numpy as np
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from app.sensing.counter import _Detector, count_in_areas
import os
F = REPO / "data" / "synthetic" / os.environ.get("FEST", "festival")
EV = Path(__file__).resolve().parent / "evidence"
fi = int(sys.argv[1]) if len(sys.argv) > 1 else 675
still = cv2.imread(sys.argv[2] if len(sys.argv) > 2 else str(F / "look_v2_raw_post.jpg"))
H, W = still.shape[:2]
areas = json.load(open(F / "areas.json"))
feet = np.load(F / "feet.npy")[fi]
Hm, _ = cv2.findHomography(np.array(areas["back"]["ground_poly_world_m"], np.float32), np.array(areas["back"]["ground"], np.float32) * [W, H])
fp = cv2.perspectiveTransform(feet.reshape(-1, 1, 2).astype(np.float32), Hm).reshape(-1, 2)
# pixel height of a 1.75 m person: project (x,y,0) vs (x,y,1.75) using a vertical offset estimated by the homography of z=0.9 polygon
Hb, _ = cv2.findHomography(np.array(areas["back"]["ground_poly_world_m"], np.float32), np.array(areas["back"]["body"], np.float32) * [W, H])
bp = cv2.perspectiveTransform(feet.reshape(-1, 1, 2).astype(np.float32), Hb).reshape(-1, 2)
h_px = (fp[:, 1] - bp[:, 1]) * (1.75 / 0.9)          # linear in z over this range
polyF = np.array(areas["front"]["ground_poly_world_m"]); polyB = np.array(areas["back"]["ground_poly_world_m"])
def inside(p, poly):
    x0, y0 = poly.min(0); x1, y1 = poly.max(0)
    return (p[:, 0] >= x0) & (p[:, 0] <= x1) & (p[:, 1] >= y0) & (p[:, 1] <= y1)
inF, inB = inside(feet, polyF), inside(feet, polyB)
yw = feet[:, 1]
print("pen people", int(inF.sum()), "pen area m2", float(np.ptp(polyF[:, 0]) * np.ptp(polyF[:, 1])), "-> per m2", round(inF.sum() / (np.ptp(polyF[:, 0]) * np.ptp(polyF[:, 1])), 2))
mid = inF & (yw > -9) & (yw < -5)
far = inF & (yw > -3)
near_back = inB & (yw < -28)
for nm, m in (("pen far edge (y>-3)", far), ("pen middle (y -9..-5)", mid), ("pen near edge", inF & (yw < -11)), ("back area far rows (y<-28)", near_back)):
    if m.any(): print(f"{nm}: n={int(m.sum())} person height px median {np.median(h_px[m]):.0f} (min {h_px[m].min():.0f}, max {h_px[m].max():.0f})")
# dense core density: people within 2 m radius of pen centre-front
c = np.array([0, -5.0]); core = np.hypot(feet[:, 0] - c[0], feet[:, 1] - c[1]) < 3.0
print("pen core (3 m radius) people per m2:", round(core.sum() / (3.14159 * 9), 2))
# detection
cfg = json.load(open(REPO / "app" / "config" / "camera.synthetic.json"))
truth = list(csv.DictReader(open(F / "truth.csv")))[fi]
for name, kw in (("live config: sliced 640->960", dict(sliced=True, imgsz=960)), ("full frame 1920", dict(sliced=False, imgsz=1920))):
    det = _Detector("yolo11n", "cuda", kw["imgsz"], kw["sliced"], 640, 0.25); det.detect(still); b = det.detect(still)
    pts = np.column_stack([(b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2]) if len(b) else np.zeros((0, 2))
    for lab, ar in (("body polygons", {k: areas[k]["body"] for k in ("front", "back")}),):
        c_ = count_in_areas(pts, ar, W, H)
        print(f"{name}: boxes {len(b)} | front {c_['front']}/{truth['front_count']} = {c_['front']/int(truth['front_count']):.2f}  back {c_['back']}/{truth['back_count']} = {c_['back']/int(truth['back_count']):.2f}")
