"""Does YOLO11n (same _Detector as app/sensing/counter.py) see the rendered figures? Usage: python detect_check.py <test_frame.jpg> <boxes.json>"""
import json, sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.sensing.counter import _Detector

img = cv2.imread(sys.argv[1]); h, w = img.shape[:2]
truth = np.array(json.load(open(sys.argv[2]))) * [w, h, w, h]
for name, kw in (("sliced 640->960 (live config)", dict(sliced=True, imgsz=960)),
                 ("full frame imgsz 1280", dict(sliced=False, imgsz=1280)),
                 ("full frame imgsz 1920", dict(sliced=False, imgsz=1920))):
    det = _Detector("yolo11n", "cuda", kw["imgsz"], kw["sliced"], 640, 0.25)
    det.detect(img)
    b = det.detect(img)
    c = np.column_stack([(b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2]) if len(b) else np.zeros((0, 2))
    hit = sum(any(t[0] <= x <= t[2] and t[1] <= y <= t[3] for x, y in c) for t in truth)
    print(f"{name}: detections {len(b)}, true figures {len(truth)}, matched {hit} -> {hit / len(truth):.0%}")
