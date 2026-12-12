"""Measure camera motion per clip. Usage: camera_motion.py [clip ...]   (default: every mp4 in data/footage/)
Samples ~2 frames/s, downscales to 960 px wide, tracks ORB/good features between consecutive samples,
fits a similarity transform (cv2.estimateAffinePartial2D, RANSAC) and accumulates translation, scale, rotation.
Verdict "fixed": median and max translation < 1.5 px/s (at 960 px width) and total scale change < 1%.
Writes evidence/camera_motion.json (merged by clip name, so partial reruns keep earlier rows)."""
import json, sys, math
from pathlib import Path
import cv2, numpy as np
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "spikes/1-counting/evidence/camera_motion.json"
W = 960


def measure(path, fps_s=2.0):
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25; n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w0, h0 = int(cap.get(3)), int(cap.get(4)); dur = n / fps
    step = max(1, round(fps / fps_s)); dt = step / fps
    orb = cv2.ORB_create(1500); bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    prev = None; tr = []; sc = []; rot = []; inl = []; i = 0
    while True:
        ok = cap.grab()
        if not ok: break
        if i % step == 0:
            ok, fr = cap.retrieve()
            if not ok: break
            g = cv2.cvtColor(cv2.resize(fr, (W, int(h0 * W / w0)), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            k, d = orb.detectAndCompute(g, None)
            if prev is not None and d is not None and prev[1] is not None and len(k) > 20 and len(prev[0]) > 20:
                m = bf.match(prev[1], d)
                if len(m) >= 12:
                    a = np.float32([prev[0][x.queryIdx].pt for x in m]); b = np.float32([k[x.trainIdx].pt for x in m])
                    M, mask = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=2.0)
                    if M is not None:
                        s = math.hypot(M[0, 0], M[1, 0]); r = math.degrees(math.atan2(M[1, 0], M[0, 0]))
                        # translation of the image centre (so zoom/rotation about the centre do not leak into it)
                        c = np.array([W / 2, g.shape[0] / 2]); t = M[:, :2] @ c + M[:, 2] - c
                        tr.append(float(np.hypot(*t) / dt)); sc.append(math.log(s)); rot.append(r); inl.append(int(mask.sum()))
            prev = (k, d)
        i += 1
    cap.release()
    tr = np.array(tr) if tr else np.array([np.nan])
    tot_scale = (math.exp(sum(sc)) - 1) * 100 if sc else float("nan")
    r = dict(duration_s=round(dur, 1), res=f"{w0}x{h0}", pairs=len(tr), median_px_s=round(float(np.median(tr)), 2),
             p95_px_s=round(float(np.percentile(tr, 95)), 2), max_px_s=round(float(np.max(tr)), 2),
             total_scale_change_pct=round(tot_scale, 2), total_rotation_deg=round(float(sum(rot)), 2),
             median_inliers=int(np.median(inl)) if inl else 0)
    r["fixed"] = bool(r["median_px_s"] < 1.5 and r["max_px_s"] < 1.5 and abs(tot_scale) < 1.0)
    return r


if __name__ == "__main__":
    clips = [Path(a) for a in sys.argv[1:]] or sorted((ROOT / "data/footage").glob("*.mp4"))
    res = json.loads(OUT.read_text()) if OUT.exists() else {}
    for p in clips:
        r = measure(p); res[p.name] = r
        print(f"{p.name:42s} {r['duration_s']:6.1f}s {r['res']:10s} med {r['median_px_s']:6.2f} p95 {r['p95_px_s']:6.2f} max {r['max_px_s']:7.2f} px/s  scale {r['total_scale_change_pct']:7.2f}%  rot {r['total_rotation_deg']:7.2f}  inl {r['median_inliers']:4d}  {'FIXED' if r['fixed'] else ''}", flush=True)
        OUT.write_text(json.dumps(res, indent=1))


def net_drift(path, boxes=None):
    """Direct first-to-last (and first-to-middle) transform, to tell crowd motion from camera motion: a camera that
    really drifts shows the drift add up, a static camera over a moving crowd gives about zero net shift.
    boxes: optional list of (x0,y0,x1,y1) in 0..1 limiting features to static parts of the picture (union)."""
    cap = cv2.VideoCapture(str(path)); n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); w0, h0 = int(cap.get(3)), int(cap.get(4))
    def get(i):
        cap.set(cv2.CAP_PROP_POS_FRAMES, i); ok, f = cap.read()
        return cv2.cvtColor(cv2.resize(f, (W, int(h0 * W / w0)), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    g = {k: get(i) for k, i in (("first", 1), ("mid", n // 2), ("last", n - 3))}
    mask = None
    if boxes:
        mask = np.zeros_like(g["first"])
        for x0, y0, x1, y1 in boxes:
            mask[int(y0 * mask.shape[0]):int(y1 * mask.shape[0]), int(x0 * W):int(x1 * W)] = 255
    orb = cv2.ORB_create(3000); bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True); out = {}
    kd = {k: orb.detectAndCompute(v, mask) for k, v in g.items()}
    for k in ("mid", "last"):
        m = bf.match(kd["first"][1], kd[k][1]); a = np.float32([kd["first"][0][x.queryIdx].pt for x in m]); b = np.float32([kd[k][0][x.trainIdx].pt for x in m])
        M, mk = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=2.0)
        s = math.hypot(M[0, 0], M[1, 0]); c = np.array([W / 2, g["first"].shape[0] / 2]); t = M[:, :2] @ c + M[:, 2] - c
        out[f"first_to_{k}"] = dict(shift_px=round(float(np.hypot(*t)), 2), scale_pct=round((s - 1) * 100, 2), rot_deg=round(math.degrees(math.atan2(M[1, 0], M[0, 0])), 2), inliers=int(mk.sum()), matches=len(m))
    return out
