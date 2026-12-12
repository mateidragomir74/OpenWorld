"""draw_areas.py tag clip_stem out.jpg i0 i1 ... : areas (areas_fixed.json) drawn on saved frames data/work/fixed/<stem>_<i>.png, 2 per row"""
import sys, json, cv2, numpy as np
from pathlib import Path
A = json.loads((Path(__file__).parent / "areas_fixed.json").read_text())
stem, out, idx = sys.argv[1], sys.argv[2], [int(i) for i in sys.argv[3:]]
cols = [(60, 60, 255), (60, 200, 60), (255, 140, 40), (255, 60, 255)]; ims = []
for i in idx:
    im = cv2.resize(cv2.imread(f"data/work/fixed/{stem}_{i}.png"), (960, 540)); h, w = im.shape[:2]
    for j, (k, p) in enumerate(A[stem].items()):
        q = (np.array(p) * [w, h]).astype(np.int32); cv2.polylines(im, [q], True, cols[j % 4], 2)
        cv2.putText(im, k, tuple(q[0] + [6, 22]), 0, 0.6, cols[j % 4], 2)
    cv2.putText(im, f"frame {i}", (6, h - 8), 0, 0.6, (255, 255, 255), 2); ims.append(im)
if len(ims) % 2: ims.append(np.zeros_like(ims[0]))
cv2.imwrite(out, np.vstack([np.hstack(ims[k:k + 2]) for k in range(0, len(ims), 2)]), [cv2.IMWRITE_JPEG_QUALITY, 85])
