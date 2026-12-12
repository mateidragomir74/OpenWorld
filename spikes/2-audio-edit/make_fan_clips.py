"""Synthesise 'fan clips': stock video + a cut of a clean track degraded like a phone at a loud show.

CLI:  make_fan_clips.py VIDEO TRACK OFFSET_S DUR_S OUT.mp4 [--level mild|loud|brutal]
                        [--variant plain|rotated|hevc|vfr] [--drift 0.003] [--seed N]
Library: degrade_audio(), make_fan_clip().  SIMULATED phone audio: real phones were not available.
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, fftconvolve, resample_poly, sosfilt

LEVELS = {  # snr_db: music vs crowd noise, wet: reverb mix, drive: tanh preamp drive
    "mild": dict(snr_db=15, wet=0.20, drive=1.5, rt60=0.30),
    "loud": dict(snr_db=5, wet=0.35, drive=3.0, rt60=0.45),
    "brutal": dict(snr_db=-3, wet=0.50, drive=6.0, rt60=0.60),
}


def synth_ir(sr, rt60, rng):
    n = int(sr * rt60 * 1.2)
    t = np.arange(n) / sr
    ir = rng.standard_normal(n) * 10 ** (-3 * t / rt60)  # -60 dB at rt60
    for d, a in ((0.012, 0.8), (0.023, 0.6), (0.041, 0.5), (0.067, 0.4)):  # early reflections
        ir[int(d * sr)] += a * 3 * rng.choice([-1, 1])
    ir[0] = 1.0
    return ir / np.sqrt((ir ** 2).sum())


def crowd_noise(n, sr, rng):
    """Babble-ish: pink-ish noise, speech-band bursts with slow amplitude modulation, occasional whoops."""
    w = rng.standard_normal(n)
    pink = np.cumsum(w) * 0  # placeholder to keep dtype
    f = np.fft.rfft(w)
    freqs = np.fft.rfftfreq(n, 1 / sr)
    f[1:] /= np.sqrt(freqs[1:] + 30)
    pink = np.fft.irfft(f, n)
    sos = butter(2, [300, 3400], btype="band", fs=sr, output="sos")
    voice = sosfilt(sos, rng.standard_normal(n))
    mod = 0.6 + 0.4 * np.abs(sosfilt(butter(1, 6, fs=sr, output="sos"), rng.standard_normal(n))) * 12
    out = pink / pink.std() * 0.7 + voice / voice.std() * np.clip(mod, 0.2, 1.8) * 0.7
    return out / out.std()


def degrade_audio(y, sr, level="loud", drift=0.0, rng=None):
    rng = rng or np.random.default_rng(0)
    p = LEVELS[level]
    y = y.astype(np.float64)
    wet = fftconvolve(y, synth_ir(sr, p["rt60"], rng))[: len(y)]
    wet *= y.std() / (wet.std() + 1e-9)
    y = (1 - p["wet"]) * y + p["wet"] * wet
    noise = crowd_noise(len(y), sr, rng) * y.std() / 10 ** (p["snr_db"] / 20)
    y = y + noise
    y = np.tanh(p["drive"] * y / (np.abs(y).max() + 1e-9) * 1.0) / np.tanh(p["drive"])  # soft clip
    sos = butter(4, [120, 6500], btype="band", fs=sr, output="sos")
    y = sosfilt(sos, y)
    if drift:
        from fractions import Fraction
        r = Fraction(1 + drift).limit_denominator(2000)
        y = resample_poly(y, r.denominator, r.numerator)  # plays back at 'drift' speed ratio
    return (y / (np.abs(y).max() + 1e-9) * 0.8).astype(np.float32)


def _run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(p.stderr[-600:])


def make_fan_clip(video, track, offset_s, dur_s, out, level="loud", variant="plain", drift=0.0, seed=0, tmpdir=None):
    rng = np.random.default_rng(seed)
    y, sr = sf.read(track, dtype="float32")
    if y.ndim > 1:
        y = y.mean(axis=1)
    seg = y[int(offset_s * sr): int((offset_s + dur_s) * sr)]
    seg = degrade_audio(seg, sr, level, drift, rng)
    tmp = Path(tmpdir or tempfile.mkdtemp())
    tmp.mkdir(parents=True, exist_ok=True)
    wav = tmp / f"deg_{Path(out).stem}.wav"
    sf.write(wav, seg, sr)
    out = str(out)
    vf = "scale='if(gt(iw,ih),min(1920,iw),-2)':'if(gt(iw,ih),-2,min(1920,ih))'"
    vcodec = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p"]
    extra = []
    if variant == "hevc":
        vcodec = ["-c:v", "libx265", "-preset", "veryfast", "-crf", "26", "-tag:v", "hvc1", "-pix_fmt", "yuv420p"]
    elif variant == "vfr":
        vf += ",select='gte(mod(n*7\\,10)\\,3)'"  # drop ~30 % of frames irregularly
        extra = ["-fps_mode", "vfr"]
    elif variant == "rotated":
        vf += ",transpose=1"  # store pixels rotated; display matrix rotates them back
    stage = out if variant != "rotated" else str(tmp / "stage.mp4")
    base = ["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-i", str(video), "-i", str(wav),
            "-t", f"{len(seg) / sr:.3f}", "-map", "0:v:0", "-map", "1:a:0", "-vf", vf, *extra, *vcodec,
            "-c:a", "aac", "-b:a", "48k", "-ac", "1", "-metadata:s:v", "rotate=0", stage]
    _run(base)
    if variant == "rotated":
        _run(["ffmpeg", "-v", "error", "-y", "-display_rotation:v:0", "90", "-i", stage, "-c", "copy", out])
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video"); ap.add_argument("track"); ap.add_argument("offset", type=float)
    ap.add_argument("dur", type=float); ap.add_argument("out")
    ap.add_argument("--level", default="loud", choices=LEVELS)
    ap.add_argument("--variant", default="plain", choices=["plain", "rotated", "hevc", "vfr"])
    ap.add_argument("--drift", type=float, default=0.0)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    print(make_fan_clip(a.video, a.track, a.offset, a.dur, a.out, a.level, a.variant, a.drift, a.seed))
