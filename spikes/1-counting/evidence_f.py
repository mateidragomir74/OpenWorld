import sys, cv2, json
sys.path.insert(0, "spikes/1-counting")
import lib, areas as A
E = "spikes/1-counting/evidence"; res = {}
def run(clip, key, mn, mode, sz, tag, save=False):
    m = lib.load(mn); rows = []
    for i in range(10):
        f = cv2.imread(f"data/work/frames/{clip}_{i}.png")
        b, s = lib.detect(m, f, sz) if mode == "full" else lib.detect_sliced(m, f, sz, 640, 0.2)
        c = lib.zone_counts(b, A.AREAS[key], f.shape[1], f.shape[0]); rows.append(c)
        if save: cv2.imwrite(f"{E}/{clip}_{i}.jpg", lib.draw(f, A.AREAS[key], c, b, maxw=1280, label=f"{clip} frame {i} {mn} {mode}{sz}"), [cv2.IMWRITE_JPEG_QUALITY, 85])
    ok = sum(r["front"] > r["back"] for r in rows); res[tag] = dict(ok=f"{ok}/10", front=[r["front"] for r in rows], back=[r["back"] for r in rows]); print(tag, res[tag], flush=True)
run("F1", "F1", "yolo11n", "sliced", 960, "F1 n sliced960 (back=bottom right)", save=True)
run("F1", "F1", "yolo11n", "sliced", 640, "F1 n sliced640 (back=bottom right)")
run("F1", "F1", "yolo11s", "sliced", 960, "F1 s sliced960 (back=bottom right)")
run("F1", "F1", "yolo11n", "full", 1920, "F1 n full1920 (back=bottom right)")
run("F2", "F2", "yolo11n", "full", 1920, "F2 n full1920", save=True)
json.dump(res, open(f"{E}/festival_chosen.json", "w"), indent=1)
