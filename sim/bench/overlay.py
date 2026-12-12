"""Draw truth onto a captured frame: feet (yellow), head (red; blue when the head is hidden), zone ground polygons (cyan) and the same lifted to 0.9 m (magenta).
  python sim/bench/overlay.py <run> <frame> <out.jpg> [--crop x0,y0,x1,y1]"""
import argparse, json, sys
from pathlib import Path
import cv2, numpy as np
DATA = Path(__file__).resolve().parents[2] / "data" / "sim"
ap = argparse.ArgumentParser(); ap.add_argument("run"); ap.add_argument("frame", type=int); ap.add_argument("out"); ap.add_argument("--crop", default=""); ap.add_argument("--max-kb", type=int, default=480)
a = ap.parse_args()
im = cv2.imread(str(DATA / a.run / "frames" / f"{a.frame:05d}.jpg")); h, w = im.shape[:2]
areas = json.loads((DATA / a.run / "areas.json").read_text())
people = None
for line in open(DATA / a.run / "people.jsonl"):
    d = json.loads(line)
    if d["frame"] == a.frame: people = d["people"]; break
r = max(1, w // 960)
for z, c in (("front", (255, 255, 0)), ("back", (255, 255, 0)), ("bar1", (200, 200, 0)), ("bar2", (200, 200, 0))):
    for key, col in (("ground", c), ("body", (255, 0, 255))):
        pts = np.array([[u * w, v * h] for u, v in areas[z][key]], np.int32); cv2.polylines(im, [pts], True, col, max(2, r), cv2.LINE_AA)
n = 0
for p in people:
    if not p["in_frame"]: continue
    fx, fy = int(p["feet"][0] * w), int(p["feet"][1] * h); hx, hy = int(p["head"][0] * w), int(p["head"][1] * h)
    cv2.circle(im, (fx, fy), r + 1, (0, 230, 255), -1); cv2.circle(im, (hx, hy), r, (40, 40, 255) if p["head_visible"] else (255, 120, 0), -1); n += 1
if a.crop:
    x0, y0, x1, y1 = [int(v) for v in a.crop.split(",")]; im = im[y0:y1, x0:x1]
for q in (92, 86, 80, 74, 68, 60):
    ok, buf = cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, q])
    if len(buf) <= a.max_kb * 1024: break
Path(a.out).write_bytes(buf.tobytes()); print("people drawn", n, "kb", len(buf) // 1024, a.out)
