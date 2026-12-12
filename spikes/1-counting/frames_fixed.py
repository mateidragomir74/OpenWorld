"""frames_fixed.py clip tag [n=10] : n frames evenly spread over the clip (not looped), full resolution PNG into data/work/fixed/<tag>_<i>.png"""
import sys, cv2
clip, tag = sys.argv[1], sys.argv[2]; n = int(sys.argv[3]) if len(sys.argv) > 3 else 10
cap = cv2.VideoCapture(clip); N = int(cap.get(7))
for i in range(n):
    f = int((i + 0.5) / n * N); cap.set(1, f); ok, im = cap.read()
    cv2.imwrite(f"data/work/fixed/{tag}_{i}.png", im); print(tag, i, f)
