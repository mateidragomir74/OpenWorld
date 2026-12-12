"""Clip quality score for the morning pack. Sampled frames only, no network.

All four parts are 0..1:
  steadiness   1 when consecutive sampled frames differ only by a smooth drift; falls with frame-to-frame
               jitter (change of the global translation found by phase correlation, in px at 256 px wide)
  sharpness    variance of the Laplacian of sampled frames, v / (v + 120)
  audio_energy loudness of the clip's own audio, (dBFS RMS + 45) / 35 clipped, blended with how much it varies
  motion       mean absolute difference of consecutive sampled frames, tanh(d / 14) (crowd energy proxy)
score = 0.30 steadiness + 0.25 sharpness + 0.25 audio_energy + 0.20 motion
"""
from __future__ import annotations

import subprocess

import cv2
import numpy as np

SIZE = 256
SAMPLE_FPS = 8.0
MAX_S = 45.0
WEIGHTS = {"steadiness": 0.30, "sharpness": 0.25, "audio_energy": 0.25, "motion": 0.20}


def sample_gray(path, fps=SAMPLE_FPS, max_s=MAX_S, size=SIZE) -> np.ndarray:
    """(n, size, size) uint8 gray frames at `fps`, auto-rotated, any codec ffmpeg reads (squashed to a square)."""
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-t", str(max_s), "-i", str(path), "-an",
           "-vf", f"fps={fps},scale={size}:{size},format=gray", "-f", "rawvideo", "-"]
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg could not read video {path}: {p.stderr.decode(errors='ignore')[:200]}")
    a = np.frombuffer(p.stdout, dtype=np.uint8)
    return a[: len(a) // (size * size) * size * size].reshape(-1, size, size)


def frame_metrics(frames: np.ndarray) -> dict:
    """Per-frame arrays: sharp (0..1), jitter (px), motion (0..1)."""
    n = len(frames)
    sharp = np.array([cv2.Laplacian(f, cv2.CV_32F).var() for f in frames])
    sharp = sharp / (sharp + 120.0)
    win = cv2.createHanningWindow((frames.shape[2], frames.shape[1]), cv2.CV_32F)
    shifts = np.zeros((n, 2))
    motion = np.zeros(n)
    for i in range(1, n):
        a, b = frames[i - 1].astype(np.float32), frames[i].astype(np.float32)
        (dx, dy), _ = cv2.phaseCorrelate(a, b, win)
        shifts[i] = (dx, dy)
        motion[i] = np.abs(b - a).mean()
    jitter = np.zeros(n)
    if n > 2:
        jitter[2:] = np.linalg.norm(shifts[2:] - shifts[1:-1], axis=1)
        jitter[:2] = jitter[2]
    if n > 1:
        motion[0] = motion[1]
    return {"sharp": sharp, "jitter": jitter, "motion": np.tanh(motion / 14.0)}


def audio_energy(path, max_s: float = MAX_S) -> float:
    """Loudness of the clip's own audio over its first `max_s` seconds, 0..1."""
    from .audio_match import decode_mono
    try:
        y = decode_mono(path, sr=16000, max_s=max_s)
    except RuntimeError:
        return 0.0
    if len(y) < 1600:
        return 0.0
    rms_db = 20 * np.log10(np.sqrt(np.mean(y ** 2)) + 1e-9)
    loud = np.clip((rms_db + 45) / 35, 0, 1)
    blocks = y[: len(y) // 1600 * 1600].reshape(-1, 1600)
    bdb = 20 * np.log10(np.sqrt((blocks ** 2).mean(axis=1)) + 1e-9)
    var = np.clip(np.std(bdb) / 8.0, 0, 1)
    return float(0.8 * loud + 0.2 * var)


_audio_energy = audio_energy


def score_clip(path) -> dict:
    frames = sample_gray(path)
    if len(frames) < 3:
        return {"steadiness": 0.0, "sharpness": 0.0, "audio_energy": 0.0, "motion": 0.0, "score": 0.0}
    m = frame_metrics(frames)
    out = {
        "steadiness": float(np.exp(-np.mean(m["jitter"]) / 4.0)),
        "sharpness": float(np.mean(m["sharp"])),
        "audio_energy": _audio_energy(path),
        "motion": float(np.mean(m["motion"])),
    }
    out = {k: float(np.clip(v, 0, 1)) for k, v in out.items()}
    out["score"] = float(sum(WEIGHTS[k] * out[k] for k in WEIGHTS))
    return out
