"""Where does a noisy phone clip sit inside a clean track?

Method: both signals are decoded to mono 16 kHz, turned into a log-mel spectrogram stacked with a 12-bin chroma block
(40 mel bands, 80 Hz-7.5 kHz, 32 ms window, 10 ms hop, each frame mean-centred across bands), and the clip is slid over the track with a
normalised cross-correlation computed per band with FFTs and summed over bands. The best lag is
refined by parabolic interpolation (sub-frame), then, for clips of 9 s or more, by a drift fit:
the clip is cut into three segments, each is re-located in a narrow window, and a line through
(segment time, position) gives the position at t=0 (handles a +-0.3 % phone clock/speed drift).

The best lag comes from the mel block only; confidence is the normalised correlation of the stacked
mel+chroma features at that lag (0..1). runner_up_ratio is measured on the mel curve.
runner_up_ratio  = best correlation at least 1.0 s away from the best lag / best correlation.
                   Near 1.0 means another place in the track looks just as good (repeated section).
"""
from __future__ import annotations

import hashlib
import subprocess
import uuid
from pathlib import Path

import numpy as np
from scipy.signal import fftconvolve

from . import ROOT, TMP_DIR

SR = 16000
N_FFT = 512
HOP = 160
N_MEL = 40
FPS = SR / HOP  # 100 frames per second
MAX_CLIP_S = 60.0
MATCH_THRESHOLD = 0.12  # see spikes/2-audio-edit/NOTES.md (wrong-song separation)
CACHE_DIR = ROOT / "data" / "cache"

_feat_cache: dict = {}
_mel_fb = None


def decode_mono(path, sr=SR, max_s=None) -> np.ndarray:
    """Decode any audio/video file ffmpeg can read to float32 mono at sr (raw pipe, no temp file)."""
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr)]
    if max_s:
        cmd += ["-t", str(max_s)]
    cmd += ["-f", "f32le", "-"]
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg could not decode {path}: {p.stderr.decode(errors='ignore')[:200]}")
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


def _mel_matrix():
    global _mel_fb
    if _mel_fb is None:
        def hz2mel(f): return 2595 * np.log10(1 + f / 700)
        def mel2hz(m): return 700 * (10 ** (m / 2595) - 1)
        pts = mel2hz(np.linspace(hz2mel(80), hz2mel(7500), N_MEL + 2))
        bins = np.fft.rfftfreq(N_FFT, 1 / SR)
        fb = np.zeros((N_MEL, len(bins)))
        for i in range(N_MEL):
            lo, c, hi = pts[i], pts[i + 1], pts[i + 2]
            up = (bins - lo) / (c - lo)
            dn = (hi - bins) / (hi - c)
            fb[i] = np.clip(np.minimum(up, dn), 0, None)
        _mel_fb = fb
    return _mel_fb


def log_mel(y: np.ndarray) -> np.ndarray:
    """(N_MEL, frames) log-mel; frame k covers samples [k*HOP, k*HOP+N_FFT). No centering."""
    if len(y) < N_FFT + HOP:
        y = np.pad(y, (0, N_FFT + HOP - len(y)))
    n = 1 + (len(y) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    win = np.hanning(N_FFT).astype(np.float32)
    spec = np.abs(np.fft.rfft(y[idx] * win, axis=1)) ** 2
    mel = _mel_matrix() @ spec.T
    f = np.log(mel + 1e-6 * mel.max() + 1e-10)
    return (f - f.mean(axis=0, keepdims=True)).astype(np.float32)  # per-frame centring: loudness/gain invariant


_chroma_fb = None
CHROMA_W = float(np.sqrt(N_MEL / 12))  # weight so chroma carries as much as the mel block


def chroma(y: np.ndarray) -> np.ndarray:
    """(12, frames) log pitch-class energy, 2048-sample window, same 10 ms hop. Pitch content tells songs apart
    when drums (which all songs share) dominate the mel bands."""
    global _chroma_fb
    nf = 2048
    if len(y) < nf + HOP:
        y = np.pad(y, (0, nf + HOP - len(y)))
    n = 1 + (len(y) - nf) // HOP
    idx = np.arange(nf)[None, :] + HOP * np.arange(n)[:, None]
    spec = np.abs(np.fft.rfft(y[idx] * np.hanning(nf).astype(np.float32), axis=1))
    if _chroma_fb is None:
        fr = np.fft.rfftfreq(nf, 1 / SR)
        fb = np.zeros((12, len(fr)), np.float32)
        for i, f in enumerate(fr):
            if 60 < f < 2000:
                fb[int(round(12 * np.log2(f / 440) + 69)) % 12, i] = 1
        _chroma_fb = fb
    c = _chroma_fb @ np.log1p(spec.T * 20)
    return (c - c.mean(axis=0, keepdims=True)).astype(np.float32)


def features(y: np.ndarray) -> np.ndarray:
    """(N_MEL + 12, frames): mel block stacked on the weighted chroma block."""
    m, c = log_mel(y), chroma(y)
    n = min(m.shape[1], c.shape[1])
    return np.concatenate([m[:, :n], CHROMA_W * c[:, :n]], axis=0)


def track_features(track_path) -> np.ndarray:
    p = Path(track_path)
    key = (str(p.resolve()), p.stat().st_mtime_ns, p.stat().st_size)
    if key in _feat_cache:
        return _feat_cache[key]
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    disk = CACHE_DIR / (hashlib.sha1(repr(key).encode()).hexdigest()[:16] + ".v2.npy")
    if disk.exists():
        f = np.load(disk)
    else:
        f = features(decode_mono(p))
        np.save(disk, f)
    _feat_cache[key] = f
    return f


def _ncc(clip: np.ndarray, trk: np.ndarray) -> np.ndarray:
    """Normalised cross-correlation of clip (F,T) against every lag of trk (F,N) -> (N-T+1,)."""
    F, T = clip.shape
    x = clip - clip.mean(axis=1, keepdims=True)
    xn = np.sqrt((x ** 2).sum())
    if xn < 1e-9 or trk.shape[1] < T:
        return np.zeros(max(trk.shape[1] - T + 1, 1))
    num = np.zeros(trk.shape[1] - T + 1)
    for f in range(F):
        num += fftconvolve(trk[f], x[f][::-1], mode="valid")
    c = np.concatenate([np.zeros((F, 1)), np.cumsum(trk, axis=1, dtype=np.float64)], axis=1)
    c2 = np.concatenate([np.zeros((F, 1)), np.cumsum(trk.astype(np.float64) ** 2, axis=1)], axis=1)
    s = c[:, T:] - c[:, :-T]
    s2 = c2[:, T:] - c2[:, :-T]
    var = (s2 - s ** 2 / T).sum(axis=0)
    return num / (xn * np.sqrt(np.maximum(var, 1e-9)))


def _parabolic(c: np.ndarray, k: int) -> float:
    if 0 < k < len(c) - 1:
        a, b, d = c[k - 1], c[k], c[k + 1]
        den = a - 2 * b + d
        if abs(den) > 1e-12:
            return k + 0.5 * (a - d) / den
    return float(k)


def _local_peak(clip_seg, trk, center, radius):
    lo = max(0, center - radius)
    hi = min(trk.shape[1], center + radius + clip_seg.shape[1])
    if hi - lo < clip_seg.shape[1]:
        return None
    c = _ncc(clip_seg, trk[:, lo:hi])
    k = int(np.argmax(c))
    return lo + _parabolic(c, k), float(c[k])


def match_features(clip_f: np.ndarray, trk_f: np.ndarray, drift_fit=True) -> dict:
    T = clip_f.shape[1]
    # Position and runner-up come from the mel block alone (sharp, robust to drift); the confidence
    # is the stacked mel+chroma correlation AT that position (pitch content separates songs).
    c = _ncc(clip_f[:N_MEL], trk_f[:N_MEL])
    k = int(np.argmax(c))
    pos = _parabolic(c, k)
    full = _ncc(clip_f, trk_f[:, k:k + clip_f.shape[1]])
    conf = float(full[0]) if len(full) else 0.0
    peak = float(c[k])
    excl = int(1.0 * FPS)
    m = c.copy()
    m[max(0, k - excl):k + excl + 1] = -1
    ru = float(m.max()) if len(m) > 2 * excl else 0.0
    ratio = float(np.clip(ru / peak, 0, 1.5)) if peak > 1e-6 else 1.0
    if drift_fit and T >= 9 * FPS and conf > MATCH_THRESHOLD:
        seg = T // 3
        starts, tpos = [], []
        for i in range(3):
            s0 = i * seg
            r = _local_peak(clip_f[:N_MEL, s0:s0 + seg], trk_f[:N_MEL], int(round(pos)) + s0, 30)
            if r is not None and r[1] > 0.5 * peak:
                starts.append(s0)
                tpos.append(r[0])
        if len(starts) == 3:
            b, a = np.polyfit(starts, tpos, 1)  # track_pos = a + b * clip_start
            if abs(b - 1.0) < 0.01 and abs(a - pos) < 0.1 * FPS:
                pos = a
    return {"offset_s": float(pos / FPS), "confidence": float(np.clip(conf, 0, 1)), "runner_up_ratio": ratio}


def find_offset(clip_path, track_path) -> dict:
    """{"offset_s", "confidence", "runner_up_ratio"}; offset_s is where the clip's first audio sample sits in the track."""
    y = decode_mono(clip_path, max_s=MAX_CLIP_S)
    if len(y) < SR * 2:
        return {"offset_s": 0.0, "confidence": 0.0, "runner_up_ratio": 1.0}
    return match_features(features(y), track_features(track_path))


def match_track(clip_path, track_paths: list) -> dict:
    """Best of several tracks, or track=None when no track clears MATCH_THRESHOLD."""
    y = decode_mono(clip_path, max_s=MAX_CLIP_S)
    cf = features(y) if len(y) >= SR * 2 else None
    best = {"track": None, "offset_s": 0.0, "confidence": 0.0, "runner_up_ratio": 1.0}
    if cf is None:
        return best
    top = -1.0
    for tp in track_paths:
        r = match_features(cf, track_features(tp))
        if r["confidence"] > top:
            top, best = r["confidence"], {"track": tp, **r}
    if top < MATCH_THRESHOLD:
        best = {**best, "track": None}
    return best
