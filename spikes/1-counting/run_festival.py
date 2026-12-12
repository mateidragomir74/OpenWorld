import sys, json, cv2
sys.path.insert(0, "spikes/1-counting")
import lib, run_spike as R
R.CLIPS["F1"] = "data/footage/pexels-35386384.mp4"; R.CLIPS["F2"] = "data/footage/pexels-17222825.mp4"
out = []
for clip, ls in (("F1", 3840), ("F2", 1920)):
    cfgs = []
    for mn in ("yolo11n", "yolo11s", "yolo11m"):
        cfgs += [dict(model=mn, mode="full", imgsz=1280), dict(model=mn, mode="full", imgsz=1920),
                 dict(model=mn, mode="sliced", imgsz=640), dict(model=mn, mode="sliced", imgsz=960)]
    for cfg in cfgs:
        m = lib.load(cfg["model"]); R.infer(m, R.shrink(cv2.imread(f"data/work/frames/{clip}_0.png"), ls), cfg)
        fps, vram = R.speed(clip, cfg, m, ls, n=12)
        counts = R.acc_frames(clip, cfg, m, ls)
        ok = sum(c["front"] > c["back"] for c in counts)
        row = dict(clip=clip, long_side=ls, **cfg, fps=round(fps, 2), vram_mb=round(vram), front_gt_back=f"{ok}/10",
                   front=[c["front"] for c in counts], back=[c["back"] for c in counts])
        out.append(row); print(clip, cfg["model"], cfg["mode"], cfg["imgsz"], row["fps"], row["vram_mb"], row["front_gt_back"], "front", row["front"], "back", row["back"], flush=True)
        json.dump(out, open("spikes/1-counting/evidence/festival_results.json", "w"), indent=1)
