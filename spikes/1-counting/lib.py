"""Shared helpers for the counting spike: detection (full frame / sliced) and zone assignment."""
import time
import cv2
import numpy as np
import torch
from ultralytics import YOLO
from torchvision.ops import nms

MODELS = "D:/hackstage/data/models"
_cache = {}


def load(name, device="cuda"):
    if name not in _cache:
        m = YOLO(f"{MODELS}/{name}.pt")
        m.to(device)
        _cache[name] = m
    return _cache[name]


def detect(model, frame, imgsz, conf=0.25, half=True):
    r = model.predict(frame, imgsz=imgsz, classes=[0], conf=conf, verbose=False, half=half)[0]
    b = r.boxes
    return b.xyxy.cpu().numpy(), b.conf.cpu().numpy()


def tiles(w, h, tile, overlap):
    step = int(tile * (1 - overlap))
    xs = list(range(0, max(w - tile, 0) + 1, step))
    ys = list(range(0, max(h - tile, 0) + 1, step))
    if xs[-1] + tile < w: xs.append(w - tile)
    if ys[-1] + tile < h: ys.append(h - tile)
    return [(x, y) for y in ys for x in xs]


def detect_sliced(model, frame, imgsz=640, tile=640, overlap=0.2, conf=0.25, iou=0.5, half=True, batch=True):
    h, w = frame.shape[:2]
    pos = tiles(w, h, tile, overlap)
    crops = [frame[y:y + tile, x:x + tile] for x, y in pos]
    boxes, scores = [], []
    for i in range(0, len(crops), 16 if batch else 1):
        res = model.predict(crops[i:i + 16], imgsz=imgsz, classes=[0], conf=conf, verbose=False, half=half)
        for j, r in enumerate(res):
            x, y = pos[i + j]
            b = r.boxes.xyxy.cpu().numpy()
            if len(b):
                b[:, [0, 2]] += x; b[:, [1, 3]] += y
                boxes.append(b); scores.append(r.boxes.conf.cpu().numpy())
    if not boxes:
        return np.zeros((0, 4)), np.zeros(0)
    b = np.concatenate(boxes); s = np.concatenate(scores)
    keep = nms(torch.from_numpy(b), torch.from_numpy(s), iou).numpy()
    return b[keep], s[keep]


def zone_counts(boxes, areas, w, h):
    """Count box foot/centre points inside polygons (areas in 0..1)."""
    out = {}
    pts = np.stack([(boxes[:, 0] + boxes[:, 2]) / 2, (boxes[:, 1] + boxes[:, 3]) / 2], 1) if len(boxes) else np.zeros((0, 2))
    for k, poly in areas.items():
        p = (np.array(poly) * [w, h]).astype(np.float32).reshape(-1, 1, 2)
        out[k] = int(sum(cv2.pointPolygonTest(p, (float(x), float(y)), False) >= 0 for x, y in pts))
    return out


def draw(frame, areas, counts, boxes=None, maxw=1280, label=""):
    f = frame.copy(); h, w = f.shape[:2]
    if boxes is not None:
        for x1, y1, x2, y2 in boxes.astype(int):
            cv2.rectangle(f, (x1, y1), (x2, y2), (0, 255, 255), max(1, w // 1000))
    cols = [(0, 0, 255), (0, 200, 0), (255, 120, 0), (255, 0, 255)]
    th = max(2, w // 500)
    for i, (k, poly) in enumerate(areas.items()):
        p = (np.array(poly) * [w, h]).astype(np.int32)
        cv2.polylines(f, [p], True, cols[i % 4], th * 2)
        cx, cy = p.mean(0).astype(int)
        cv2.putText(f, f"{k}: {counts[k]}", (cx - w // 25, cy), cv2.FONT_HERSHEY_SIMPLEX, w / 900, (0, 0, 0), th * 4)
        cv2.putText(f, f"{k}: {counts[k]}", (cx - w // 25, cy), cv2.FONT_HERSHEY_SIMPLEX, w / 900, cols[i % 4], th * 2)
    if label:
        cv2.putText(f, label, (20, 50), cv2.FONT_HERSHEY_SIMPLEX, w / 1400, (255, 255, 255), th * 2)
    if w > maxw:
        f = cv2.resize(f, (maxw, int(h * maxw / w)), interpolation=cv2.INTER_AREA)
    return f


def grab(path, t):
    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    ok, f = cap.read(); cap.release()
    return f
