import cv2
for n, p in [("F1","data/footage/pexels-35386384.mp4"),("F2","data/footage/pexels-17222825.mp4")]:
    cap = cv2.VideoCapture(p); N = int(cap.get(7))
    for i in range(10):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int((i + 0.5) * (N - 1) / 10)); ok, f = cap.read()
        cv2.imwrite(f"data/work/frames/{n}_{i}.png", f)
    print(n, N, f.shape)
