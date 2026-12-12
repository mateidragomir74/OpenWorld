import sys, time, cv2
sys.path.insert(0, "spikes/1-counting")
import lib
cands = {"A": "data/work/A-4k.mp4", "B": "data/work/B-4k.mp4", "R": "data/work/R-1080.mp4", "R2": "data/work/R2-1080.mp4",
         "night8087044": "data/footage/pexels-8087044.mp4", "night2361938": "data/footage/pexels-2361938.mp4"}
for n, p in cands.items():
    f = lib.grab(p, 5)
    for mn in ["yolo11m"]:
        m = lib.load(mn)
        for sz in (640, 1280, 1920):
            b, s = lib.detect(m, f, sz); print(n, f.shape[:2], mn, "full", sz, len(b))
        b, s = lib.detect_sliced(m, f, 640, 640, 0.2); print(n, mn, "sliced640", len(b))
        b, s = lib.detect_sliced(m, f, 960, 640, 0.2); print(n, mn, "sliced640->960", len(b))
