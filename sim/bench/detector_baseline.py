"""The YOLO person detector the app used before 12 Dec, kept ONLY as the benchmark's comparison baseline.

The app counts with head blobs (app/sensing/dense.py); this file is not imported by the app and its dependencies
(torch, torchvision, ultralytics: AGPL-3.0) are not in requirements.txt. To rerun the detector rows of RESULTS.md:
`pip install ultralytics` into the venv and put the weights at data/models/yolo11n.pt.
Settings that were in app/config/camera.json: yolo11n, imgsz 960, sliced (640 px tiles, overlap 0.2), conf 0.25.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)
MODELS_DIR = Path(__file__).resolve().parents[2] / "data" / "models"
SETTINGS = dict(model="yolo11n", imgsz=960, sliced=True, tile=640, conf=0.25)


def _tile_origins(w: int, h: int, tile: int, overlap: float):
    step = max(1, int(tile * (1 - overlap)))
    xs = list(range(0, max(w - tile, 0) + 1, step))
    ys = list(range(0, max(h - tile, 0) + 1, step))
    if xs[-1] + tile < w:
        xs.append(max(w - tile, 0))
    if ys[-1] + tile < h:
        ys.append(max(h - tile, 0))
    return [(x, y) for y in ys for x in xs]


class Detector:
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
