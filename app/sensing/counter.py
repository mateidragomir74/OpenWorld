"""Video -> people per drawn area of the frame (the camera part of the demo).

Two threads: the display thread decodes and paces the video at its own speed (up to DISPLAY_FPS) and draws the
latest counts and detections on every frame; the inference thread works on the most recent frame and never
blocks the display. Detector: Ultralytics YOLO (class "person"). Optional sliced inference for small, dense heads.
Counts are raw detected people per area (the detector undercounts dense crowds; the config's
`scale` converts them to a zone headcount, that is not done here). Readings are smoothed so a
static scene does not flicker: rolling median of the last raw readings, then a dead band.

Weights are loaded from data/models/<name>.pt (no network at run time). Licence: Ultralytics is AGPL-3.0.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger(__name__)
REPO = Path(__file__).resolve().parents[2]
MODELS_DIR = REPO / "data" / "models"
JPEG_MAX_W = 960
DISPLAY_FPS = 15.0


# ---------------------------------------------------------------- pure logic (no model, no video)
def count_in_areas(points: np.ndarray, areas: dict, w: int, h: int) -> dict:
    """points: (n,2) pixel coordinates. areas: key -> polygon in 0..1. Returns {key: int}."""
    out = {}
    for key, poly in areas.items():
        p = (np.asarray(poly, dtype=np.float32) * np.array([w, h], dtype=np.float32)).reshape(-1, 1, 2)
        out[key] = int(sum(cv2.pointPolygonTest(p, (float(x), float(y)), False) >= 0 for x, y in points))
    return out


class Smoother:
    """Rolling median of the last `window` raw readings, then a dead band: the published integer only
    moves when the median is at least `band_abs + band_rel * published` away from it."""

    def __init__(self, window: int = 7, band_abs: float = 0.9, band_rel: float = 0.04):
        self.window, self.band_abs, self.band_rel = window, band_abs, band_rel
        self._raw: deque = deque(maxlen=window)
        self.value: int | None = None

    def update(self, raw: float) -> int:
        self._raw.append(raw)
        med = float(np.median(self._raw))
        if self.value is None:
            self.value = int(round(med))
        elif abs(med - self.value) >= self.band_abs + self.band_rel * self.value:
            self.value = int(round(med))
        return self.value


# ---------------------------------------------------------------- detector
def _tile_origins(w: int, h: int, tile: int, overlap: float):
    step = max(1, int(tile * (1 - overlap)))
    xs = list(range(0, max(w - tile, 0) + 1, step))
    ys = list(range(0, max(h - tile, 0) + 1, step))
    if xs[-1] + tile < w:
        xs.append(max(w - tile, 0))
    if ys[-1] + tile < h:
        ys.append(max(h - tile, 0))
    return [(x, y) for y in ys for x in xs]


class _Detector:
    def __init__(self, model: str, device: str, imgsz: int, sliced: bool, tile: int, conf: float):
        import torch
        from ultralytics import YOLO

        self.torch = torch
        self.device = "cuda" if device.startswith("cuda") and torch.cuda.is_available() else "cpu"
        if self.device != device.split(":")[0]:
            log.warning("CUDA not available, counting on CPU (slow)")
        path = MODELS_DIR / f"{model}.pt"
        if not path.exists():
            raise FileNotFoundError(f"weights not found: {path} (no network at run time; place the file there)")
        self.model = YOLO(str(path))
        self.model.to(self.device)
        self.imgsz, self.sliced, self.tile, self.conf = imgsz, sliced, tile, conf
        self.half = self.device == "cuda"

    def _predict(self, imgs, imgsz):
        return self.model.predict(imgs, imgsz=imgsz, classes=[0], conf=self.conf, verbose=False, half=self.half,
                                  device=self.device)

    def detect(self, frame: np.ndarray) -> np.ndarray:
        """Returns (n,4) xyxy boxes in frame pixels."""
        if not self.sliced:
            r = self._predict(frame, self.imgsz)[0]
            return r.boxes.xyxy.cpu().numpy()
        from torchvision.ops import nms

        h, w = frame.shape[:2]
        pos = _tile_origins(w, h, self.tile, 0.2)
        boxes, scores = [], []
        for i in range(0, len(pos), 16):
            chunk = pos[i:i + 16]
            res = self._predict([frame[y:y + self.tile, x:x + self.tile] for x, y in chunk], self.imgsz)
            for (x, y), r in zip(chunk, res):
                b = r.boxes.xyxy.cpu().numpy()
                if len(b):
                    b[:, [0, 2]] += x
                    b[:, [1, 3]] += y
                    boxes.append(b)
                    scores.append(r.boxes.conf.cpu().numpy())
        if not boxes:
            return np.zeros((0, 4), dtype=np.float32)
        b, s = np.concatenate(boxes), np.concatenate(scores)
        keep = nms(self.torch.from_numpy(b), self.torch.from_numpy(s), 0.5).numpy()
        return b[keep]


# ---------------------------------------------------------------- ZoneCounter
class ZoneCounter:
    def __init__(self, source, areas: dict[str, list[list[float]]], imgsz=1280, device="cuda", *,
                 model: str = "yolo11n", sliced: bool = False, tile: int = 640, conf: float = 0.25,
                 max_side: int = 0, smooth_window: int = 7, overlay: str = "dots"):
        """source: file path or camera index. areas: polygons in 0..1 frame coordinates.
        max_side: if > 0 the long side of each frame is shrunk to this many pixels before detection.
        overlay: what the streamed picture shows per detection: "dots" (centre points), "boxes" or "none"."""
        if isinstance(source, str) and source.isdigit():
            source = int(source)
        if isinstance(source, (str, os.PathLike)) and not Path(source).is_absolute():
            source = str(REPO / source) if (REPO / source).exists() else str(source)
        self.source = source
        self.areas = {k: [list(map(float, p)) for p in v] for k, v in areas.items()}
        self.imgsz, self.device, self.overlay = imgsz, device, overlay
        self._cfg = dict(model=model, sliced=sliced, tile=tile, conf=conf)
        self.max_side = max_side
        self._smoothers = {k: Smoother(window=smooth_window) for k in self.areas}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None        # display thread
        self._infer_thread: threading.Thread | None = None  # inference thread
        self._frame_ready = threading.Event()
        self._infer_frame: np.ndarray | None = None
        self._infer_busy = False
        self._ready = threading.Event()  # detector loaded and warmed up (or failed)
        self._latest = {"counts": {}, "total": 0, "fps": 0.0, "t": 0.0, "display_fps": 0.0}
        self._jpeg = b""
        self._boxes = np.zeros((0, 4), dtype=np.float32)    # last detections, normalised 0..1 (x1,y1,x2,y2)
        self.last_error: str | None = None
        self.raw_counts: dict = {}
        self._t_start = 0.0

    # -- public
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._frame_ready.clear()
        self._ready.clear()
        self._t_start = time.monotonic()
        self._infer_thread = threading.Thread(target=self._infer_loop, name="ZoneCounter-infer", daemon=True)
        self._thread = threading.Thread(target=self._display_loop, name="ZoneCounter-display", daemon=True)
        self._infer_thread.start()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._frame_ready.set()
        for name in ("_thread", "_infer_thread"):
            t = getattr(self, name)
            if t:
                t.join(timeout=15)
                setattr(self, name, None)

    def latest(self) -> dict:
        """{"counts": {key: int}, "total": int, "fps": float, "t": float, "display_fps": float}.
        `counts` is empty until the first real inference result exists; `fps` is inference updates per second,
        `t` is seconds since start() at the last inference update; `display_fps` is the streamed picture rate."""
        with self._lock:
            d = self._latest
            return {"counts": dict(d["counts"]), "total": d["total"], "fps": d["fps"], "t": d["t"],
                    "display_fps": d["display_fps"]}

    def jpeg(self) -> bytes:
        """Latest annotated frame (<= 960 px wide). Changes at the display rate, not the inference rate."""
        with self._lock:
            return self._jpeg

    # -- inference thread: latest frame in, counts out, never blocks the display
    def _infer_loop(self) -> None:
        try:
            det = _Detector(device=self.device, imgsz=self.imgsz, **self._cfg)
            try:  # warm-up so the first real update is not slowed by lazy CUDA init
                det.detect(np.zeros((self.imgsz, self.imgsz, 3), np.uint8))
            except Exception as e:
                log.warning("warm-up failed: %s", e)
        except Exception as e:  # missing weights or broken install: report, do not raise in the thread
            self.last_error = f"detector init failed: {e}"
            log.error(self.last_error)
            self._ready.set()
            return
        self._ready.set()
        fps_ema, last_done = 0.0, None
        while not self._stop.is_set():
            self._frame_ready.wait(0.5)
            if self._stop.is_set():
                break
            with self._lock:
                frame, self._infer_frame = self._infer_frame, None
                self._frame_ready.clear()
                self._infer_busy = frame is not None
            if frame is None:
                continue
            try:
                if self.max_side:
                    h, w = frame.shape[:2]
                    sc = self.max_side / max(h, w)
                    if sc < 1:
                        frame = cv2.resize(frame, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA)
                h, w = frame.shape[:2]
                boxes = det.detect(frame)
                pts = (np.stack([(boxes[:, 0] + boxes[:, 2]) / 2, (boxes[:, 1] + boxes[:, 3]) / 2], 1)
                       if len(boxes) else np.zeros((0, 2)))
                raw = count_in_areas(pts, self.areas, w, h)
                counts = {k: self._smoothers[k].update(v) for k, v in raw.items()}
                now = time.monotonic()
                if last_done is not None:
                    inst = 1.0 / max(now - last_done, 1e-3)
                    fps_ema = inst if fps_ema == 0 else 0.7 * fps_ema + 0.3 * inst
                last_done = now
                with self._lock:
                    self.raw_counts = raw
                    self._boxes = (boxes / np.array([w, h, w, h], dtype=np.float32)).astype(np.float32)
                    self._latest.update(counts=counts, total=int(sum(counts.values())),
                                        fps=round(fps_ema, 2), t=round(now - self._t_start, 2))
            except Exception as e:  # a bad frame must not kill the thread
                self.last_error = repr(e)
                log.warning("frame skipped: %s", e)
            finally:
                self._infer_busy = False

    # -- display thread: decode, pace, draw on every frame
    def _open(self):
        if isinstance(self.source, int) and os.name == "nt":
            cap = cv2.VideoCapture(self.source, cv2.CAP_DSHOW)  # MSMF is slow to open and flaky by index
        else:
            cap = cv2.VideoCapture(self.source)
        if not cap.isOpened():
            raise RuntimeError(f"cannot open video source {self.source!r}")
        return cap

    def _display_loop(self) -> None:
        # model loading is CPU/GIL heavy; decoding 4K at the same time slows it 4x, so start the picture once it is loaded
        self._ready.wait(30)
        is_file = not isinstance(self.source, int)
        cap = None
        vfps, t0, idx, shown = 30.0, 0.0, 0, 0
        shown_t0, disp_ema, last_show = time.monotonic(), 0.0, None
        interval = 1.0 / DISPLAY_FPS
        while not self._stop.is_set():
            try:
                if cap is None:
                    cap = self._open()
                    vfps = cap.get(cv2.CAP_PROP_FPS) or 30.0
                    if vfps > 120 or vfps < 1:
                        vfps = 30.0
                    t0, idx, shown = time.monotonic(), 0, 0
                if is_file:
                    # the next picture is due at t0 + shown*step, where step is the video's own pace thinned to DISPLAY_FPS
                    step = max(interval, 1.0 / vfps)
                    due = t0 + shown * step
                    wait = due - time.monotonic()
                    if wait > 0:
                        self._stop.wait(min(wait, 0.5))
                        continue
                    want = int((time.monotonic() - t0) * vfps)  # frame that is on screen now
                    ok = True
                    while idx < want and ok:  # skip (decode only) what we are behind on
                        ok = cap.grab()
                        idx += 1
                    ok = ok and cap.grab()
                    idx += 1
                    shown += 1
                    ok, frame = cap.retrieve() if ok else (False, None)
                else:
                    ok, frame = cap.read()
                if not ok or frame is None:
                    cap.release()
                    cap = None  # end of file: loop forever; camera: reopen
                    if not is_file:
                        self._stop.wait(0.5)
                    continue
                with self._lock:  # offer the frame to the inference thread if it is free (it keeps only the newest)
                    if not self._infer_busy:
                        self._infer_frame = frame
                        self._frame_ready.set()
                jpg = self._annotate(frame)
                now = time.monotonic()
                if last_show is not None:
                    inst = 1.0 / max(now - last_show, 1e-3)
                    disp_ema = inst if disp_ema == 0 else 0.9 * disp_ema + 0.1 * inst
                last_show = now
                with self._lock:
                    self._jpeg = jpg
                    self._latest["display_fps"] = round(disp_ema, 1)
            except Exception as e:  # a bad frame must not kill the thread
                self.last_error = repr(e)
                log.warning("frame skipped: %s", e)
                self._stop.wait(0.05)
        if cap is not None:
            cap.release()

    def _annotate(self, frame: np.ndarray) -> bytes:
        h, w = frame.shape[:2]
        s = min(1.0, JPEG_MAX_W / w)
        img = cv2.resize(frame, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else frame.copy()
        ih, iw = img.shape[:2]
        with self._lock:
            counts = dict(self._latest["counts"])
            raw = dict(self.raw_counts)
            boxes = self._boxes
        if self.overlay != "none":
            for x1, y1, x2, y2 in boxes:
                if self.overlay == "boxes":
                    cv2.rectangle(img, (int(x1 * iw), int(y1 * ih)), (int(x2 * iw), int(y2 * ih)), (0, 255, 255), 1)
                else:
                    cv2.circle(img, (int((x1 + x2) / 2 * iw), int((y1 + y2) / 2 * ih)), 2, (0, 255, 255), -1)
        cols = [(60, 60, 255), (60, 200, 60), (255, 140, 40), (255, 60, 255)]
        fs = max(0.5, iw / 1100)
        for i, (k, poly) in enumerate(self.areas.items()):
            p = (np.array(poly) * [iw, ih]).astype(np.int32)
            cv2.polylines(img, [p], True, cols[i % 4], 2)
            if k in counts:  # the head count shown is the smoothed raw count, never the scaled zone headcount
                cx, cy = p.mean(0).astype(int)
                txt = f"{k}: {counts[k]}"
                (tw, _), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, fs, 2)
                org = (int(np.clip(cx - tw // 2, 4, max(4, iw - tw - 4))), int(cy))
                cv2.putText(img, txt, org, cv2.FONT_HERSHEY_SIMPLEX, fs, (0, 0, 0), 5, cv2.LINE_AA)
                cv2.putText(img, txt, org, cv2.FONT_HERSHEY_SIMPLEX, fs, cols[i % 4], 2, cv2.LINE_AA)
        tag = "AI count, live"
        cv2.putText(img, tag, (8, ih - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(img, tag, (8, ih - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return buf.tobytes() if ok else b""
