import sys, cv2, json
sys.path.insert(0, "spikes/1-counting")
import lib, areas as A, eye
E = "spikes/1-counting/evidence"
rows = {}
for clip, mn, mode, sz, key in [("R", "yolo11n", "full", 1280, "R"), ("B", "yolo11n", "sliced", 960, "B"), ("C", "yolo11s", "full", 1920, "C")]:
    m = lib.load(mn); rows[clip] = []
    for i in range(10):
        f = cv2.imread(f"data/work/frames/{clip}_{i}.png")
        b, s = lib.detect(m, f, sz) if mode == "full" else lib.detect_sliced(m, f, sz, 640, 0.2)
        c = lib.zone_counts(b, A.AREAS[key], f.shape[1], f.shape[0]); rows[clip].append(c)
        lab = f"{clip} frame {i} {mn} {mode}{sz}"
        if clip == "R": lab += "  by-eye: " + str(eye.R_COUNTS[i])
        cv2.imwrite(f"{E}/{clip}_{i}.jpg", lib.draw(f, A.AREAS[key], c, b, maxw=1280, label=lab), [cv2.IMWRITE_JPEG_QUALITY, 85])
json.dump(rows, open(f"{E}/chosen_counts.json", "w"), indent=1)
for k, v in rows.items(): print(k, v)
