import sys, cv2, numpy as np, pickle
sys.path.insert(0, "spikes/1-counting")
import lib
cap = cv2.VideoCapture("data/footage/pexels-35386384.mp4"); fps = cap.get(5); N = int(cap.get(7))
out = {}
for mn in ("yolo11n", "yolo11s"):
    m = lib.load(mn); rows = []
    for k in range(0, N, int(fps / 2)):
        cap.set(cv2.CAP_PROP_POS_FRAMES, k); ok, f = cap.read()
        if not ok: break
        b, s = lib.detect_sliced(m, f, 960, 640, 0.2); rows.append((k / fps, b / np.array([3840, 2160, 3840, 2160])))
    out[mn] = rows; print(mn, len(rows), flush=True)
pickle.dump(out, open("data/work/f1_series.pkl", "wb"))
