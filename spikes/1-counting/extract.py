import sys, cv2
sys.path.insert(0, "spikes/1-counting")
import lib
for n, p, dur in [("B","data/work/B8-4k.mp4",8),("C","data/work/C-native.mp4",26),("R","data/work/R-1080.mp4",15)]:
    cap = cv2.VideoCapture(p); fps = cap.get(5); N = int(cap.get(7))
    for i in range(10):
        idx = int((i + 0.5) * (N - 1) / 10)
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx); ok, f = cap.read()
        cv2.imwrite(f"data/work/frames/{n}_{i}.png", f)
    print(n, N, fps, f.shape)
