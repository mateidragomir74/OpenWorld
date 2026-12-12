"""montage.py out.jpg clip... : first/middle/last frame of each clip, one row per clip."""
import sys, cv2, numpy as np
from pathlib import Path
out, clips = sys.argv[1], sys.argv[2:]
rows = []
for c in clips:
    cap = cv2.VideoCapture(c); n = int(cap.get(7)); fr = []
    for f in (2, n // 2, n - 3):
        cap.set(1, f); ok, im = cap.read()
        im = cv2.resize(im, (480, 270)); cv2.putText(im, Path(c).stem[-22:], (5, 18), 0, 0.55, (0, 255, 255), 2); fr.append(im)
    rows.append(np.hstack(fr))
cv2.imwrite(out, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 80])
