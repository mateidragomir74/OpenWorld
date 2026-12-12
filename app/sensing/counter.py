"""Video -> people per drawn area of the frame (the camera part of the demo).

Two threads: the display thread decodes and paces the video at its own speed (up to DISPLAY_FPS) and draws the
latest counts on every frame; the inference thread works on the most recent frame and never blocks the display.
Readings are smoothed so a static scene does not flicker: rolling median of the last raw readings, then a dead band.

Counting: head blobs (`dense.py`), a difference-of-Gaussians count of head-sized blobs on non-ground pixels inside
each area's ground quad, mapped to PEOPLE through per-area calibration anchors (blobs, people), then smoothed. Needs
per area: a ground quad (the area polygon, 4 points), its size in metres, a sand reference (patch outside the areas,
or one box) and anchors. CPU only, no model weights, our own code. It rises with the crowd on the simulator benchmark
(sim/bench/RESULTS.md), where the YOLO person detector the app used before 12 Dec fell as the pen filled; that
detector is now only the benchmark's baseline (sim/bench/detector_baseline.py) and is not part of the app.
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
JPEG_MAX_W = 960
DISPLAY_FPS = 15.0


# ---------------------------------------------------------------- pure logic (no video)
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


# ---------------------------------------------------------------- head blobs
class _HeadBlobs:
    """Frame -> (blob points normalised 0..1, raw blobs per area, people per area). Each area can be counted at its own
    resolution (`max_side` for all, `area_max_side` per area: the long side in px the frame is shrunk to; 0 = as is), e.g.
    a far, dense pen at full 4K and a big near area at 1920 px. Geometry is built per resolution on the first frame."""

    def __init__(self, areas: dict, cfg: dict, only: list | None = None):
        from app.sensing import dense
        self.D = dense
        self.only = list(only) if only else None     # count only these areas (the others still shape the sand reference mask)
        # `per_area`: {area: {ref, ref_top, params, grounds, max_side, ...}} overrides the settings above for that area alone
        # (e.g. a pen over mixed ground and a back block over grass). Absent (the default): every area uses the same settings.
        self.children: dict = {}
        for k, over in (cfg.get("per_area") or {}).items():
            if k in areas:
                sub = {kk: vv for kk, vv in cfg.items() if kk != "per_area"}
                sub.update(over)
                self.children[k] = _HeadBlobs(areas, sub, only=[k])
        self.polys = areas
        self.size_m = {k: tuple(map(float, v)) for k, v in (cfg.get("size_m") or {}).items()}
        missing = [k for k in areas if k not in self.size_m]
        if missing:
            raise ValueError(f"headblob.size_m missing for {missing}")
        bad = [k for k, v in areas.items() if len(v) != 4]
        if bad:
            raise ValueError(f"headblob needs 4-point ground polygons, not {bad}")
        self.kappa = float(cfg.get("kappa", dense.KAPPA))
        self.ref = cfg.get("ref", "outside")
        self.ref_top = float(cfg.get("ref_top", 0.30))
        self.params = dict(cfg.get("params") or {})
        per_area = cfg.get("area_max_side") or {}
        self.side = {k: int(per_area.get(k, cfg.get("max_side") or 0) or 0) for k in areas}
        self.empty_path = cfg.get("empty_frame")     # optional picture of the empty site: static mask (barriers, bars, tents)
        # `grounds`: for a site with SEVERAL kinds of ground (grass AND paving): one bare box (x0, y0, x1, y1 in 0..1) per kind.
        # Each kind is counted against its own colour reference, only on the pixels the empty site shows as that kind
        # (needs `empty_frame`); the blobs of all kinds are added. Absent (the default): one reference, as before.
        self.grounds = cfg.get("grounds") or None
        if self.grounds and not self.empty_path:
            raise ValueError("headblob.grounds needs headblob.empty_frame (it says which pixels are which ground)")
        anchors = cfg.get("anchors") or {}
        self.maps = {k: (dense.fit_map([a[0] for a in anchors[k]], [a[1] for a in anchors[k]]) if anchors.get(k) else None)
                     for k in areas}
        self._groups: dict = {}                      # (w, h) of the counted frame -> geometry
        self._empty_full = None

    def _load_empty(self, wh):
        p = Path(self.empty_path)
        emp = cv2.imread(str(p if p.is_absolute() else REPO / p))
        if emp is None:
            raise FileNotFoundError(f"empty_frame not readable: {self.empty_path}")
        if (emp.shape[1], emp.shape[0]) != wh:
            emp = cv2.resize(emp, wh, interpolation=cv2.INTER_AREA)
        return emp

    def _group(self, wh):
        if wh in self._groups:
            return self._groups[wh]
        D = self.D
        areas = {k: D.Area.from_norm(k, p, self.size_m[k], wh, kappa=self.kappa) for k, p in self.polys.items()}
        emp = None
        if self.empty_path:
            emp = cv2.resize(self._empty_full, wh, interpolation=cv2.INTER_AREA) if self._empty_full.shape[1] != wh[0] else self._empty_full
        k = {kk: self.params[kk] for kk in ("k", "ymin") if kk in self.params}
        variants = []                                # (sand reference mask, static mask) per ground kind
        if self.grounds:
            for box in self.grounds:
                rm = D.ref_mask_box(box, wh)
                variants.append((rm, D.static_valid(emp, D.fit_sand(emp, rm), **k)))
        else:
            ref_mask = D.ref_mask_outside(areas, wh, self.ref_top) if self.ref == "outside" else D.ref_mask_box(self.ref, wh)
            static_ok = None
            if self.empty_path:                 # as spike 6: static non-sand pixels of the empty site are never judged
                static_ok = D.static_valid(emp, D.fit_sand(emp, ref_mask), **k)
                ref_mask = ref_mask & static_ok
            variants.append((ref_mask, static_ok))
        g = self._groups[wh] = (areas, variants)
        return g

    def measure(self, frame: np.ndarray):
        H, W = frame.shape[:2]
        if self.empty_path and self._empty_full is None:
            self._empty_full = self.empty_frame = self._load_empty((W, H))
        by_side: dict = {}
        for k, s in self.side.items():
            if k in self.children or (self.only and k not in self.only):
                continue
            by_side.setdefault(s if 0 < s < max(H, W) else 0, []).append(k)
        pts, raw, people = [], {}, {}
        for s, keys in by_side.items():
            f = frame if s == 0 else cv2.resize(frame, None, fx=s / max(H, W), fy=s / max(H, W), interpolation=cv2.INTER_AREA)
            h, w = f.shape[:2]
            areas, variants = self._group((w, h))
            blobs = {k: 0 for k in keys}
            for ref_mask, static_ok in variants:
                r = self.D.measure_frame(f, {k: areas[k] for k in keys}, ref_mask, static_ok, params=self.params,
                                         want_maps=True, with_texture=False)
                for k in keys:
                    m = r[k]["_maps"]
                    hb = m["head_bbox"]
                    if len(m["pts"]):
                        pts.append((m["pts"][:, :2] + [hb[0], hb[1]]) / [w, h])
                    blobs[k] += int(r[k]["blobs"])
            for k in keys:
                raw[k] = blobs[k]
                people[k] = float(self.maps[k](raw[k])) if self.maps[k] is not None else float(raw[k])
        for ch in self.children.values():
            cp, craw, cpeople = ch.measure(frame)
            if len(cp):
                pts.append(cp)
            raw.update(craw)
            people.update(cpeople)
        p = np.concatenate(pts) if pts else np.zeros((0, 2))
        return p.astype(np.float32), raw, people


# ---------------------------------------------------------------- ZoneCounter
class ZoneCounter:
    def __init__(self, source, areas: dict[str, list[list[float]]], *, smooth_window: int = 7, overlay: str = "dots",
                 method: str = "headblob", headblob: dict | None = None, loop_start_s: float = 0.0):
        """source: file path or camera index, or "push": no video is opened, frames arrive as JPEG bytes through push(). areas: 4-point ground polygons in 0..1 frame coordinates.
        headblob: the head-blob settings (size_m, anchors, max_side, area_max_side, ...; see _HeadBlobs).
        overlay: what the streamed picture shows per counted head: "dots", "boxes" or "none".
        loop_start_s: for a video file, every loop starts this many seconds in (skips an opening the areas were not drawn for).
        method: only "headblob" (the YOLO detector was removed on 12 Dec)."""
        if method != "headblob":
            raise ValueError(f"unknown counting method {method!r}: the app counts with head blobs only"
                             + (" (the YOLO detector was removed; see sim/bench/detector_baseline.py)" if method == "detector" else ""))
        self.method = method
        self._hb_cfg = dict(headblob or {})
        _HeadBlobs(areas, self._hb_cfg)          # validate the config now, not in the thread
        self.is_push = source == "push"
        if isinstance(source, str) and source.isdigit():
            source = int(source)
        if not self.is_push and isinstance(source, (str, os.PathLike)) and not Path(source).is_absolute():
            source = str(REPO / source) if (REPO / source).exists() else str(source)
        self.source = source
        self.areas = {k: [list(map(float, p)) for p in v] for k, v in areas.items()}
        self.overlay = overlay
        self.loop_start_s = float(loop_start_s)
        self._smoothers = {k: Smoother(window=smooth_window) for k in self.areas}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None        # display thread
        self._infer_thread: threading.Thread | None = None  # inference thread
        self._frame_ready = threading.Event()
        self._infer_frame: np.ndarray | None = None
        self._infer_frame_idx = -1                          # video frame number of the frame offered for counting (files only)
        self._infer_busy = False
        self._ready = threading.Event()  # counter set up (or failed)
        self._latest = {"counts": {}, "total": 0, "fps": 0.0, "t": 0.0, "display_fps": 0.0, "frame": -1, "raw": {}}
        self._jpeg = b""
        self._boxes = np.zeros((0, 4), dtype=np.float32)    # last counted heads, normalised 0..1 (x1,y1,x2,y2; a point per head)
        self._push_frame: np.ndarray | None = None          # push source: the latest accepted frame (for the annotated picture)
        self._push_wh: tuple | None = None                  # size of the first accepted frame
        self._push_t: float | None = None                   # monotonic time of the last accepted frame
        self.last_error: str | None = None
        self.raw_counts: dict = {}
        self._t_start = 0.0

    # -- public
    def start(self) -> None:
        if (self._thread or self._infer_thread) and (self._infer_thread and self._infer_thread.is_alive()):
            return
        self._stop.clear()
        self._frame_ready.clear()
        self._ready.clear()
        self._t_start = time.monotonic()
        self._infer_thread = threading.Thread(target=self._infer_loop, name="ZoneCounter-infer", daemon=True)
        self._infer_thread.start()
        if not self.is_push:                      # a push source has no display loop: push() annotates as frames arrive
            self._thread = threading.Thread(target=self._display_loop, name="ZoneCounter-display", daemon=True)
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
        `t` is seconds since start() at the last inference update; `display_fps` is the streamed picture rate;
        `frame` is the video frame number the last update counted (video files; -1 for cameras); `raw` the unsmoothed
        reading per area (head blobs)."""
        with self._lock:
            d = self._latest
            return {"counts": dict(d["counts"]), "total": d["total"], "fps": d["fps"], "t": d["t"],
                    "display_fps": d["display_fps"], "frame": d["frame"], "raw": dict(d["raw"]),
                    "age_s": None if self._push_t is None else round(time.monotonic() - self._push_t, 2)}

    def push(self, jpeg_bytes: bytes) -> bool:
        """Push source: decode one JPEG and offer it to the counting thread (newest wins) and to the annotated picture.
        Returns False (frame dropped, nothing changes) for a non-JPEG, a decode failure, or a frame whose size differs
        from the first accepted frame. Safe to call from any thread, also before start()."""
        if not self.is_push:
            raise RuntimeError("push() needs source='push'")
        if not isinstance(jpeg_bytes, (bytes, bytearray, memoryview)) or bytes(jpeg_bytes[:3]) != b"\xff\xd8\xff":
            return False
        try:
            frame = cv2.imdecode(np.frombuffer(jpeg_bytes, np.uint8), cv2.IMREAD_COLOR)
        except cv2.error:
            return False
        if frame is None or frame.size == 0:
            return False
        wh = (frame.shape[1], frame.shape[0])
        with self._lock:
            if self._push_wh is not None and wh != self._push_wh:
                return False
            self._push_wh = wh
            self._push_frame = frame
            self._push_t = time.monotonic()
            self._infer_frame = frame
            self._infer_frame_idx = -1
            self._frame_ready.set()
        jpg = self._annotate(frame)
        with self._lock:
            if self._push_frame is frame:
                self._jpeg = jpg
        return True

    def jpeg(self) -> bytes:
        """Latest annotated frame (<= 960 px wide). Changes at the display rate, not the inference rate."""
        with self._lock:
            return self._jpeg

    # -- inference thread: latest frame in, counts out, never blocks the display
    def _infer_loop(self) -> None:
        try:
            hb = _HeadBlobs(self.areas, self._hb_cfg)
        except Exception as e:  # noqa: BLE001
            self.last_error = f"head-blob init failed: {e}"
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
                fidx = self._infer_frame_idx
                self._frame_ready.clear()
                self._infer_busy = frame is not None
            if frame is None:
                continue
            try:
                pts, raw, people = hb.measure(frame)
                counts = {k: self._smoothers[k].update(v) for k, v in people.items()}
                now = time.monotonic()
                if last_done is not None:
                    inst = 1.0 / max(now - last_done, 1e-3)
                    fps_ema = inst if fps_ema == 0 else 0.7 * fps_ema + 0.3 * inst
                last_done = now
                with self._lock:
                    self.raw_counts = raw
                    self._boxes = np.column_stack([pts, pts]) if len(pts) else np.zeros((0, 4), np.float32)
                    self._latest.update(counts=counts, total=int(sum(counts.values())),
                                        fps=round(fps_ema, 2), t=round(now - self._t_start, 2), frame=fidx, raw=dict(raw))
            except Exception as e:  # a bad frame must not kill the thread
                self.last_error = repr(e)
                log.warning("frame skipped: %s", e)
                if self.is_push:                    # show the new counts on the latest picture
                    with self._lock:
                        latest = self._push_frame
                    if latest is not None:
                        jpg = self._annotate(latest)
                        with self._lock:
                            self._jpeg = jpg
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
        # start the picture once the counter is set up, so decoding 4K does not compete with the set-up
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
                    if is_file and self.loop_start_s > 0:
                        idx = int(self.loop_start_s * vfps)
                        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                    first = idx
                if is_file:
                    # the next picture is due at t0 + shown*step, where step is the video's own pace thinned to DISPLAY_FPS
                    step = max(interval, 1.0 / vfps)
                    due = t0 + shown * step
                    wait = due - time.monotonic()
                    if wait > 0:
                        self._stop.wait(min(wait, 0.5))
                        continue
                    want = first + int((time.monotonic() - t0) * vfps)  # frame that is on screen now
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
                        self._infer_frame_idx = idx - 1 if is_file else -1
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
            if k in counts:  # people estimate per area (smoothed)
                cx, cy = p.mean(0).astype(int)
                txt = f"{k}: {counts[k]}"
                (tw, _), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, fs, 2)
                org = (int(np.clip(cx - tw // 2, 4, max(4, iw - tw - 4))), int(cy))
                cv2.putText(img, txt, org, cv2.FONT_HERSHEY_SIMPLEX, fs, (0, 0, 0), 5, cv2.LINE_AA)
                cv2.putText(img, txt, org, cv2.FONT_HERSHEY_SIMPLEX, fs, cols[i % 4], 2, cv2.LINE_AA)
        tag = "Camera estimate (head blobs), live" if self.method == "headblob" else "AI count, live"
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1), (0, 2), (2, 0)):  # outline as offset copies: a thicker stroke is wider in this OpenCV
            cv2.putText(img, tag, (8 + dx, ih - 10 + dy), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
        cv2.putText(img, tag, (8, ih - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return buf.tobytes() if ok else b""
