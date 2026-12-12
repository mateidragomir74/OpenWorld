"""Section A: the existing detector (copy of app/sensing/counter.py _Detector logic) with other settings.
The app's detect() returns no scores and has fixed NMS values, so the tiling/NMS is re-implemented here (same
_tile_origins, same 16-tile chunks, same cross-tile NMS 0.5 by default) and first checked against the old counter's cache.
One GPU run per (model, tile, imgsz, in-tile iou) at conf 0.04 with scores kept; conf, max_det and cross-tile NMS are
applied afterwards (greedy NMS and a confidence cut commute, so this equals running at that conf).
usage: detsweep.py festival [--every 15]"""
import argparse, time, pickle
import torch
from torchvision.ops import nms
from ultralytics import YOLO
from common import *
from app.sensing.counter import _tile_origins, count_in_areas, MODELS_DIR

class Det:
    def __init__(self, model, tile, imgsz, iou):
        self.m = YOLO(str(MODELS_DIR / f"{model}.pt")); self.m.to("cuda"); self.tile, self.imgsz, self.iou = tile, imgsz, iou
    def raw(self, frame):
        h, w = frame.shape[:2]; pos = _tile_origins(w, h, self.tile, 0.2); B, S, T = [], [], []
        for i in range(0, len(pos), 16):
            ch = pos[i:i + 16]
            res = self.m.predict([frame[y:y + self.tile, x:x + self.tile] for x, y in ch], imgsz=self.imgsz, classes=[0], conf=0.04,
                                 iou=self.iou, max_det=3000, verbose=False, half=True, device="cuda")
            for j, ((x, y), r) in enumerate(zip(ch, res)):
                b = r.boxes.xyxy.cpu().numpy()
                if len(b):
                    b[:, [0, 2]] += x; b[:, [1, 3]] += y
                    B.append(b); S.append(r.boxes.conf.cpu().numpy()); T.append(np.full(len(b), i + j))
        if not B: return np.zeros((0, 4)), np.zeros(0), np.zeros(0)
        return np.concatenate(B), np.concatenate(S), np.concatenate(T)

def finalize(B, S, T, conf, max_det=300, xiou=0.5):
    """conf cut, per-tile max_det (top by score), cross-tile NMS."""
    k = S >= conf; B, S, T = B[k], S[k], T[k]
    if max_det is not None and len(B):
        keep = []
        for t in np.unique(T):
            ix = np.nonzero(T == t)[0]
            keep.extend(ix[np.argsort(-S[ix])[:max_det]])
        keep = np.array(keep); B, S = B[keep], S[keep]
    if not len(B): return B
    return B[nms(torch.from_numpy(B).float(), torch.from_numpy(S).float(), xiou).numpy()]

RUNS = {"n_t640_s960_iou0.7": ("yolo11n", 640, 960, 0.7), "n_t640_s1280_iou0.7": ("yolo11n", 640, 1280, 0.7),
        "n_t480_s960_iou0.7": ("yolo11n", 480, 960, 0.7), "n_t480_s1280_iou0.7": ("yolo11n", 480, 1280, 0.7),
        "n_t320_s960_iou0.7": ("yolo11n", 320, 960, 0.7), "n_t320_s1280_iou0.7": ("yolo11n", 320, 1280, 0.7),
        "n_t640_s960_iou0.85": ("yolo11n", 640, 960, 0.85), "s_t640_s960_iou0.7": ("yolo11s", 640, 960, 0.7)}

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("setup"); ap.add_argument("--every", type=int, default=15)
    ap.add_argument("--runs", default=",".join(RUNS)); a = ap.parse_args()
    S_ = SETUPS[a.setup]; emp = cv2.imread(str(S_["empty"]))
    idx = list(range(0, 1200, a.every)); frames = {}
    cap = cv2.VideoCapture(str(S_["video"])); f = 0
    while f < 1200:
        if not cap.grab(): break
        if f % a.every == 0: frames[f] = cap.retrieve()[1]
        f += 1
    assert f == 1200
    for name in a.runs.split(","):
        out = HERE / "series" / (f"det_{a.setup}_{name}.pkl" if a.every == 15 else f"det_{a.setup}_{name}_e{a.every}.pkl")
        if out.exists(): continue
        m, tile, imgsz, iou = RUNS[name]; d = Det(m, tile, imgsz, iou)
        d.raw(frames[0]); torch.cuda.synchronize(); torch.cuda.reset_peak_memory_stats()
        res = {}; t0 = time.time()
        for i in idx: res[i] = d.raw(frames[i])
        torch.cuda.synchronize(); dt = (time.time() - t0) / len(idx)
        res["empty"] = d.raw(emp)
        pickle.dump({"dets": res, "sec_per_frame": dt, "peak_mb": torch.cuda.max_memory_allocated() / 2**20}, open(out, "wb"))
        print(name, "s/frame", round(dt, 2), "peak MB", round(torch.cuda.max_memory_allocated() / 2**20), flush=True)
        del d; torch.cuda.empty_cache()
