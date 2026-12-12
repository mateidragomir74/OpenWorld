"""Clip(s) -> 15 s vertical edit (1080x1920, H.264 + AAC, 30 fps, faststart). No network.

How the edit is built
  1. Match: audio_match.find_offset() per clip (track given) -> where each clip sits in the clean track.
  2. Beat grid of the clean track (librosa beat tracking, then a straight-line fit so beats are regular).
  3. Strongest moments: every 0.5 s of a clip gets  0.5 * clean-track loudness at the matched position
     + 0.5 * picture quality (steadiness, sharpness, motion from rank.frame_metrics), smoothed over one shot.
  4. Timeline: the audio is ONE continuous slice of the clean track starting on a beat near the loudest
     moment of the first clip. Cuts fall on every 4th beat (8th if the tempo is so fast a shot would be
     under 1.4 s). Shots take turns between clips; with ONE clip the shots are different moments of
     that clip (best-scoring, non-overlapping first). Every shot's source start is shifted by whole bars so
     the picture's own beat phase equals the clean audio's beat phase.
     Odd shots get a static 1.15x punch-in so jump cuts inside one clip look intentional.
  5. Framing: centre-crop to fill 9:16 (portrait fills, landscape loses its sides).
  6. Overlay: caption + "AI-edited" tag drawn as one transparent PNG with Pillow (font file path explicit), overlaid.
  7. Encode: h264_nvenc if it works here, else libx264. Clips are conformed to 30 fps CFR, yuv420p, SDR (HDR tone-mapped),
     rotation applied by ffmpeg autorotate.
No track: the clip's own audio is kept; shots start on the clip's own audio onsets and their audio is cut with them.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import numpy as np

from . import ROOT, TMP_DIR
from . import audio_match as am
from . import rank

W, H, FPS = 1080, 1920, 30
FONT_BOLD = "C:/Windows/Fonts/arialbd.ttf"
FONT_REG = "C:/Windows/Fonts/arial.ttf"
MIN_SHOT_S = 1.4
_nvenc_ok = None


# ------------------------------------------------------------------ probing
def probe(path) -> dict:
    p = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
                       capture_output=True, text=True)
    j = json.loads(p.stdout or "{}")
    v = next((s for s in j.get("streams", []) if s.get("codec_type") == "video"), None)
    if v is None:
        raise ValueError(f"{path}: no video stream")
    hdr = v.get("color_transfer") in ("smpte2084", "arib-std-b67")
    dur = float(j.get("format", {}).get("duration") or v.get("duration") or 0)
    return {"duration": dur, "hdr": hdr, "has_audio": any(s.get("codec_type") == "audio" for s in j["streams"])}


# ------------------------------------------------------------------ beats
def beat_grid(track_path):
    """(t0, period_s) of a regular beat grid for the clean track. Cached on disk next to the feature cache."""
    p = Path(track_path)
    key = f"{p.stem}_{p.stat().st_size}_{p.stat().st_mtime_ns}.beats.json"
    f = am.CACHE_DIR / key
    if f.exists():
        d = json.loads(f.read_text())
        return d["t0"], d["period"]
    import librosa
    sr, hop = 22050, 256
    y = am.decode_mono(p, sr=sr)
    oenv = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    tempo, _ = librosa.beat.beat_track(onset_envelope=oenv, sr=sr, hop_length=hop)
    period = 60.0 / float(np.atleast_1d(tempo)[0])
    while period > 0.667:
        period /= 2
    while period < 0.375:
        period *= 2
    # refine: comb search for the period and phase that put the most onset energy on the grid
    fr = hop / sr
    n_end = len(oenv) * fr
    best = (-1.0, 0.0, period)
    for per in np.arange(period * 0.94, period * 1.06, period * 0.0004):
        k = np.arange(0, int(n_end / per))
        for ph in np.arange(0, per, 0.004):
            t = ph + k * per
            v = np.interp(t / fr, np.arange(len(oenv)), oenv).mean()
            if v > best[0]:
                best = (v, ph, per)
    _, a, b = best
    # onset-strength peaks lag the real attack (window length); re-centre the phase on the sample-level attack
    env = np.convolve(np.abs(y), np.ones(66) / 66, mode="same")  # 3 ms smoothing
    slope = np.zeros_like(env)
    slope[44:] = env[44:] - env[:-44]  # 2 ms rise
    offs = []
    for t in a + np.arange(0, int((len(y) / sr - 1) / b)) * b:
        lo, hi = int((t - 0.06) * sr), int((t + 0.06) * sr)
        if lo > 0 and hi < len(y):
            offs.append((lo + int(np.argmax(slope[lo:hi]))) / sr - t - 0.001)
    if offs:
        a += float(np.median(offs))
    am.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"t0": float(a), "period": float(b)}))
    return float(a), float(b)


# ------------------------------------------------------------------ moment scoring
def _norm(x):
    x = np.asarray(x, float)
    r = x.max() - x.min()
    return (x - x.min()) / r if r > 1e-9 else np.zeros_like(x)


def moment_scores(clip_path, dur, offset_s, track_f=None, step=0.5):
    """(times, score) for candidate shot starts in a clip. track_f: unused raw track rms per step if available."""
    frames = rank.sample_gray(clip_path, max_s=min(dur, 120))
    m = rank.frame_metrics(frames) if len(frames) > 3 else None
    n = int(max(dur, 1) / step)
    times = np.arange(n) * step
    if m is None:
        return times, np.zeros(n)
    vis_t = np.arange(len(frames)) / rank.SAMPLE_FPS
    q = 0.4 * np.exp(-m["jitter"] / 4.0) + 0.3 * m["motion"] + 0.3 * m["sharp"]
    vis = np.array([q[(vis_t >= t) & (vis_t < t + step)].mean() if ((vis_t >= t) & (vis_t < t + step)).any() else 0.0 for t in times])
    return times, vis


def track_loudness(track_path, step=0.5):
    """Loudness (linear RMS) of the clean track per `step` seconds."""
    y = am.decode_mono(track_path, sr=8000)
    n = int(step * 8000)
    k = len(y) // n
    return np.sqrt((y[: k * n].reshape(k, n) ** 2).mean(axis=1))


def _smooth(x, w):
    if w <= 1 or len(x) < w:
        return x
    return np.convolve(np.pad(x, (w // 2, w - 1 - w // 2), mode="edge"), np.ones(w) / w, mode="valid")


# ------------------------------------------------------------------ overlay
def _fit_font(draw, text, path, size, max_w):
    from PIL import ImageFont
    while size > 18:
        f = ImageFont.truetype(path, size)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 2
    return ImageFont.truetype(path, 18)


def render_overlay(png_path, caption: dict):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # AI-edited tag, top-left, below the usual status-bar / app UI band
    tag_font = _fit_font(d, "AI-edited", FONT_BOLD, 40, 400)
    tw = d.textlength("AI-edited", font=tag_font)
    x0, y0 = 48, 150
    d.rounded_rectangle([x0, y0, x0 + tw + 64, y0 + 76], radius=38, fill=(0, 0, 0, 170), outline=(255, 255, 255, 255), width=3)
    d.ellipse([x0 + 20, y0 + 28, x0 + 40, y0 + 48], fill=(255, 80, 120, 255))
    d.text((x0 + 52, y0 + 38), "AI-edited", font=tag_font, fill=(255, 255, 255, 255), anchor="lm")
    # caption block: bottom third, inside the safe area (clear of the bottom 300 px that apps cover)
    lines = []
    artist = (caption.get("artist") or "").strip()
    sub = " \u00b7 ".join(x.strip() for x in (caption.get("song"), caption.get("festival"), caption.get("day")) if x and x.strip())
    hook = (caption.get("hook") or "").strip()
    max_w = W - 2 * 56
    if artist:
        lines.append((artist.upper(), FONT_BOLD, 84, (255, 255, 255, 255)))
    if sub:
        lines.append((sub, FONT_REG, 44, (235, 235, 235, 255)))
    if hook:
        lines.append((hook, FONT_BOLD, 52, (255, 214, 64, 255)))
    if lines:
        fonts = [_fit_font(d, t, fp, sz, max_w) for t, fp, sz, _ in lines]
        heights = [f.size + 18 for f in fonts]
        total = sum(heights) + 40
        y = 1560 - total
        d.rounded_rectangle([32, y - 10, W - 32, y + total - 20], radius=28, fill=(0, 0, 0, 120))
        y += 14
        for (t, _, _, col), f, h in zip(lines, fonts, heights):
            d.text((56, y), t, font=f, fill=col)
            y += h
    img.save(png_path)


# ------------------------------------------------------------------ encoding
def _have_nvenc() -> bool:
    global _nvenc_ok
    if _nvenc_ok is None:
        r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2", "-c:v", "h264_nvenc",
                            "-f", "null", "-"], capture_output=True)
        _nvenc_ok = r.returncode == 0
    return _nvenc_ok


# The edit is the fan's preview over mobile data: about 4 MB for 15 s (EDIT_MAX_KBPS caps the video, default 2000 kbps,
# plus 160 kbps audio). The full-quality original stays on the server and is downloaded through the fan's upload link.
EDIT_MAX_KBPS = int(os.environ.get("EDIT_MAX_KBPS") or 2000)


def _vcodec(nvenc: bool):
    cap = ["-maxrate", f"{EDIT_MAX_KBPS}k", "-bufsize", f"{EDIT_MAX_KBPS * 2}k"]
    if nvenc:
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "24", "-b:v", f"{int(EDIT_MAX_KBPS * 0.85)}k", *cap]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", *cap]


def _shot_filter(zoom, hdr):
    f = []
    if hdr:
        f.append("zscale=t=linear:npl=100,format=gbrpf32le,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
    f.append(f"fps={FPS}")
    f.append(f"scale=w={int(np.ceil(W * zoom / 2) * 2)}:h={int(np.ceil(H * zoom / 2) * 2)}:force_original_aspect_ratio=increase")
    f.append(f"crop={W}:{H}")
    f.append("setsar=1,format=yuv420p,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=3")
    return ",".join(f)


# ------------------------------------------------------------------ main
def make_edit(clip_paths, track_path, out_path, caption: dict, duration=15.0) -> dict:
    t_start = time.time()
    clip_paths = [str(c) for c in clip_paths][:3]
    if not clip_paths:
        raise ValueError("need 1-3 clips")
    caption = caption or {}
    work = TMP_DIR / f"edit_{uuid.uuid4().hex[:8]}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        return _make_edit(clip_paths, track_path, Path(out_path), caption, float(duration), work, t_start)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _make_edit(clips, track_path, out_path, caption, duration, work, t_start):
    info = [probe(c) for c in clips]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    png = work / "overlay.png"
    render_overlay(png, caption)

    shots = []  # dicts: clip index, src start, length
    cuts = []
    audio_args = []
    offset_s = 0.0
    audio_start = None

    if track_path:
        matches = [am.find_offset(c, track_path) for c in clips]
        keep = [i for i, m in enumerate(matches) if m["confidence"] >= am.MATCH_THRESHOLD]
        if not keep:
            track_path = None  # nothing matched: fall back to the clip's own audio
    if track_path:
        t0, T = beat_grid(track_path)
        trk_len = am.track_features(track_path).shape[1] / am.FPS
        loud = track_loudness(track_path)
        step = 0.5
        shot_beats = 4 if 4 * T >= MIN_SHOT_S else 8
        shot_len = shot_beats * T
        bar = 4 * T
        offs = {i: matches[i]["offset_s"] for i in keep}
        offset_s = offs[keep[0]]
        # per-clip moment scores
        mom = {}
        for i in keep:
            times, vis = moment_scores(clips[i], info[i]["duration"], offs[i])
            li = np.clip(((offs[i] + times) / step).astype(int), 0, len(loud) - 1)
            aud = _norm(loud[li])
            sc = 0.5 * aud + 0.5 * _norm(vis) if vis.max() > 0 else aud
            mom[i] = (times, _smooth(sc, max(1, int(round(shot_len / step)))))
        # audio slice: a beat near the loudest moment of the first clip, clamped to the track
        c0 = keep[0]
        times0, sc0 = mom[c0]
        best_c = float(times0[int(np.argmax(sc0))])
        p = offs[c0] + best_c
        p = min(max(p, 0.0), max(trk_len - duration - 0.05, 0.0))
        k = round((p - t0) / T)
        P = t0 + k * T
        if P + duration > trk_len:
            P = t0 + (int((trk_len - duration - t0) / T)) * T
        if P < 0:
            P += T * int(np.ceil(-P / T))
        audio_start = float(P)
        n_shots = max(1, int(np.floor(duration / shot_len + 1e-6)))
        # beat times inside the slice where cuts fall; the last shot absorbs the remainder
        cut_t = [round((j * shot_len) * FPS) / FPS for j in range(n_shots)]  # shot starts in the edit (frame-snapped)
        used = {i: [] for i in keep}
        lens = [te - ts for ts, te in zip(cut_t, cut_t[1:] + [duration])]
        for j, ts in enumerate(cut_t):
            i = keep[j % len(keep)]
            times, sc = mom[i]
            clip_d = info[i]["duration"]
            A = P + ts  # track position at this shot's start
            max_c = max(clip_d - lens[j], 0.0)
            # candidate sources: the bar-lock lattice (clip times whose beat phase equals the audio's)
            base = A - offs[i]
            lo_n, hi_n = int(np.ceil((0 - base) / bar)), int(np.floor((max_c - base) / bar))
            cands = [base + n * bar for n in range(lo_n, hi_n + 1)] or [min(max(base % bar, 0.0), max_c)]
            def val(c):
                return float(np.interp(c, times, sc)) - 0.6 * sum(abs(c - u) < 0.5 * bar for u in used[i])
            c = float(max(cands, key=val))
            used[i].append(c)
            shots.append({"clip": i, "src": c, "len": 0.0, "zoom": 1.15 if j % 2 else 1.0})
        ends = cut_t[1:] + [duration]
        for s, ts, te in zip(shots, cut_t, ends):
            s["len"] = te - ts
        cuts = [float(x) for x in cut_t[1:]]
        audio_args = ["-ss", f"{P:.4f}", "-t", f"{duration:.3f}", "-i", str(track_path)]
    else:
        # own audio: shots start on the clip's own onsets
        import librosa
        i = 0
        y = am.decode_mono(clips[i], sr=22050)
        onsets = librosa.onset.onset_detect(y=y, sr=22050, units="time", backtrack=False) if len(y) > 22050 else np.array([])
        clip_d = info[i]["duration"]
        times, vis = moment_scores(clips[i], clip_d, 0.0)
        n_shots = max(1, min(6, int(duration // 2.5)))
        shot_len = duration / n_shots
        order = np.argsort(-vis)
        used = []
        t = 0.0
        for j in range(n_shots):
            pick = 0.0
            for idx in order:
                c = float(times[idx])
                if all(abs(c - u) >= shot_len for u in used) and c + shot_len <= clip_d + 1e-6:
                    pick = c
                    break
            if len(onsets):
                o = onsets[np.argmin(np.abs(onsets - pick))]
                if abs(o - pick) < shot_len / 2 and o + shot_len <= clip_d:
                    pick = float(o)
            used.append(pick)
            ts = round(j * shot_len * FPS) / FPS
            shots.append({"clip": i, "src": pick, "len": 0.0, "zoom": 1.15 if j % 2 else 1.0})
            cuts.append(ts)
        cuts = [c for c in cuts if c > 0]
        starts = [0.0] + cuts
        ends = cuts + [duration]
        for s, a, b in zip(shots, starts, ends):
            s["len"] = b - a

    # ---- ffmpeg graph
    inputs, fc = [], []
    for j, s in enumerate(shots):
        inputs += ["-ss", f"{s['src']:.4f}", "-i", clips[s["clip"]]]
        fc.append(f"[{j}:v]{_shot_filter(s['zoom'], info[s['clip']]['hdr'])},trim=duration={s['len']:.4f},setpts=PTS-STARTPTS[v{j}]")
    n = len(shots)
    fc.append("".join(f"[v{j}]" for j in range(n)) + f"concat=n={n}:v=1:a=0[cat]")
    inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(png)]
    ov = n
    fc.append(f"[cat][{ov}:v]overlay=0:0:format=auto,format=yuv420p[vout]")
    if track_path:
        inputs += audio_args
        ai = n + 1
        fc.append(f"[{ai}:a]aresample=44100,aformat=channel_layouts=stereo,afade=t=in:st=0:d=0.05,afade=t=out:st={duration - 0.6:.3f}:d=0.6[aout]")
    else:
        # concat each shot's own audio, cut together with the picture
        parts = []
        for j, s in enumerate(shots):
            src = f"[{j}:a]" if info[s["clip"]]["has_audio"] else "anullsrc=r=44100:cl=stereo,"
            fc.append(f"{src}aresample=44100,aformat=channel_layouts=stereo,atrim=duration={s['len']:.4f},asetpts=PTS-STARTPTS,"
                      f"afade=t=in:st=0:d=0.01[a{j}]")
            parts.append(f"[a{j}]")
        fc.append("".join(parts) + f"concat=n={n}:v=0:a=1[aout]")

    def run(nv):
        cmd = ["ffmpeg", "-v", "error", "-y", "-nostdin", *inputs, "-filter_complex", ";".join(fc), "-map", "[vout]", "-map", "[aout]",
               "-t", f"{duration:.3f}", "-r", str(FPS), *_vcodec(nv), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
               "-movflags", "+faststart", str(out_path)]
        return subprocess.run(cmd, capture_output=True, text=True)

    use_nv = _have_nvenc()
    r = run(use_nv)
    if r.returncode != 0 and use_nv:
        use_nv = False
        r = run(False)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + r.stderr[-800:])
    return {"out_path": str(out_path), "offset_s": float(offset_s), "cuts": cuts, "render_s": time.time() - t_start,
            "width": W, "height": H, "audio_start_s": audio_start, "encoder": "h264_nvenc" if use_nv else "libx264",
            "shots": shots}
