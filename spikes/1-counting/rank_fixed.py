"""Row 1b + detection rate on the fixed-camera stock clips.
For each clip and detector config: run the app's own detector (app.sensing.counter._Detector, same slicing code as ZoneCounter)
on the 10 saved frames, count box centres per area (areas_fixed.json), compare with the by-eye judgement in eye_fixed.json
(written before this ran), and count box centres inside 3 crops (crops_fixed.json) to compare with the eye head counts.
Frames: frames_fixed.py. Output: evidence/rank_fixed.json, evidence/fixed_<clip>_crop_<id>_<cfg>.jpg, evidence/fixed_<clip>_areas_<cfg>.jpg"""
import json, sys, cv2, numpy as np
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from app.sensing.counter import _Detector, count_in_areas
H = ROOT / "spikes/1-counting"; EV = H / "evidence"
A = json.loads((H / "areas_fixed.json").read_text()); C = json.loads((H / "crops_fixed.json").read_text()); E = json.loads((H / "eye_fixed.json").read_text())
cam = json.loads((ROOT / "app/config/camera.json").read_text())
CFGS = {"camera_json_sliced960": dict(imgsz=cam["imgsz"], sliced=True), "full1280": dict(imgsz=1280, sliced=False), "full1920": dict(imgsz=1920, sliced=False)}
RUN = {"mixkit-4401": ["camera_json_sliced960", "full1920"], "pexels-7353408": ["camera_json_sliced960", "full1280"]}
cols = [(60, 60, 255), (60, 200, 60), (255, 140, 40)]
out = {}
for clip, cfgs in RUN.items():
    for cn in cfgs:
        c = CFGS[cn]; det = _Detector(cam["model"], "cuda", c["imgsz"], c["sliced"], 640, 0.25); det.detect(np.zeros((c["imgsz"],) * 2 + (3,), np.uint8))
        frames = [cv2.imread(str(ROOT / f"data/work/fixed/{clip}_{i}.png")) for i in range(10)]
        if frames[0].shape[1] > 3000 and False: pass
        boxes = [det.detect(f) for f in frames]
        ctr = [np.stack([(b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2], 1) if len(b) else np.zeros((0, 2)) for b in boxes]
        counts = [count_in_areas(p, A[clip], f.shape[1], f.shape[0]) for p, f in zip(ctr, frames)]
        r = {"config": cn, "counts_per_frame": counts}
        keys = list(A[clip])
        if clip == "mixkit-4401":
            far_first = sum(all(c_["far_crowd"] > c_[k] for k in keys if k != "far_crowd") for c_ in counts)
            sec = E[clip]["second_place_centre_vs_front_right"]; ok = n = 0
            for i, c_ in enumerate(counts):
                t = sec[str(i)]
                if t.startswith("tie"): continue
                n += 1; ok += (c_[t] > c_["crossing_centre" if t == "front_right" else "front_right"])
            r.update(far_crowd_first=f"{far_first}/10", second_place_correct=f"{ok}/{n} (ties excluded)")
            exact = sum(c_["far_crowd"] > c_["crossing_centre"] > c_["front_right"] if sec[str(i)] == "crossing_centre" else c_["far_crowd"] > c_["front_right"] > c_["crossing_centre"]
                        for i, c_ in enumerate(counts) if not sec[str(i)].startswith("tie"))
            r["exact_order_correct"] = f"{exact}/{n}"
        else:
            r["exact_order_left>top>right_edge"] = f"{sum(c_['left_block'] > c_['top_rows'] > c_['right_edge'] for c_ in counts)}/10"
            r["left>top"] = f"{sum(c_['left_block'] > c_['top_rows'] for c_ in counts)}/10"
            r["top>right_edge"] = f"{sum(c_['top_rows'] > c_['right_edge'] for c_ in counts)}/10"
        crops = []
        for cr in C[clip]:
            i = cr["frame"]; f = frames[i]; h, w = f.shape[:2]; x0, y0, x1, y1 = cr["box"]; p = ctr[i]
            ins = [(x, y) for x, y in p if x0 * w <= x <= x1 * w and y0 * h <= y <= y1 * h]
            eye = E[clip]["crop_head_counts"][cr["id"]]
            crops.append(dict(id=cr["id"], frame=i, eye=eye, detector=len(ins), rate=round(len(ins) / eye, 2)))
            im = f[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)].copy(); s = 1100 / im.shape[1]
            im = cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
            for x, y in ins:
                cv2.circle(im, (int((x - x0 * w) * s), int((y - y0 * h) * s)), 7, (0, 255, 255), 2)
            cv2.rectangle(im, (0, 0), (560, 40), (0, 0, 0), -1)
            cv2.putText(im, f"AI eye count {eye} | detector {len(ins)} ({cn})", (6, 28), 0, 0.7, (255, 255, 255), 2)
            cv2.imwrite(str(EV / f"fixed_{clip}_crop_{cr['id']}_{cn}.jpg"), im, [cv2.IMWRITE_JPEG_QUALITY, 80])
        r["crops"] = crops; r["detection_rate_over_crops"] = round(sum(c_["detector"] for c_ in crops) / sum(c_["eye"] for c_ in crops), 2)
        # overlay: areas + dots on 4 frames (0,3,5,6 or 0,2,5,9)
        pick = [0, 2, 4, 6] if clip == "mixkit-4401" else [0, 3, 6, 9]; tiles = []
        for i in pick:
            f = cv2.resize(frames[i], (960, 540)); sc = 960 / frames[i].shape[1]
            for x, y in ctr[i]: cv2.circle(f, (int(x * sc), int(y * sc)), 3, (0, 255, 255), -1)
            for j, (k, poly) in enumerate(A[clip].items()):
                q = (np.array(poly) * [960, 540]).astype(np.int32); cv2.polylines(f, [q], True, cols[j], 2)
                cv2.putText(f, f"{k}: {counts[i][k]}", tuple(q[0] + [6, 24]), 0, 0.7, (0, 0, 0), 4); cv2.putText(f, f"{k}: {counts[i][k]}", tuple(q[0] + [6, 24]), 0, 0.7, cols[j], 2)
            cv2.putText(f, f"frame {i}  ({cn})", (6, 530), 0, 0.6, (255, 255, 255), 2); tiles.append(f)
        cv2.imwrite(str(EV / f"fixed_{clip}_areas_{cn}.jpg"), np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])]), [cv2.IMWRITE_JPEG_QUALITY, 70])
        out[f"{clip}|{cn}"] = r; print(clip, cn, json.dumps({k: v for k, v in r.items() if k != "counts_per_frame"}), flush=True)
        for i, c_ in enumerate(counts): print("  ", i, c_)
(EV / "rank_fixed.json").write_text(json.dumps(out, indent=1))
