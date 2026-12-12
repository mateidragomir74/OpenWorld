"""Generate three clean synthetic demo tracks (44.1 kHz WAV) with numpy.

Each track is built from sections: intro, verse, chorus, verse2, chorus2, bridge, drop, outro.
The chorus is rendered ONCE and pasted twice (like a DAW copy-paste), so chorus and chorus2 are
sample-identical apart from the tail of whatever precedes them. This is the worst case for audio
matching and is used on purpose to measure ambiguity (see NOTES.md).

Usage: .venv/Scripts/python.exe spikes/2-audio-edit/make_tracks.py [outdir]
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 44100

SPECS = {
    "nova_k_demo": dict(bpm=140, root=57, scale="minor", seed=1,
                        bars=dict(intro=8, verse=16, chorus=16, bridge=8, drop=8, outro=8),
                        prog=[0, 5, 3, 4]),
    "miru_demo": dict(bpm=124, root=62, scale="major", seed=2,
                      bars=dict(intro=4, verse=12, chorus=16, bridge=8, drop=8, outro=8),
                      prog=[0, 4, 5, 3]),
    "ilea_demo": dict(bpm=100, root=55, scale="minor", seed=3,
                      bars=dict(intro=4, verse=8, chorus=12, bridge=8, drop=8, outro=8),
                      prog=[0, 3, 4, 0]),
}
ORDER = ["intro", "verse", "chorus", "verse", "chorus", "bridge", "drop", "outro"]
SCALES = {"minor": [0, 2, 3, 5, 7, 8, 10], "major": [0, 2, 4, 5, 7, 9, 11]}


def mtof(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def deg_note(root, scale, deg):
    s = SCALES[scale]
    return root + s[deg % 7] + 12 * (deg // 7)


def env(n, a=0.005, d=0.1, s=0.6, r=0.05):
    a_n, d_n, r_n = int(a * SR), int(d * SR), int(r * SR)
    e = np.full(n, s)
    a_n = min(a_n, n)
    e[:a_n] = np.linspace(0, 1, a_n, endpoint=False)
    d_end = min(a_n + d_n, n)
    e[a_n:d_end] = np.linspace(1, s, d_end - a_n)
    r_n = min(r_n, n)
    e[n - r_n:] *= np.linspace(1, 0, r_n)
    return e


def kick(n=int(0.35 * SR)):
    t = np.arange(n) / SR
    f = 45 + 110 * np.exp(-t * 30)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * np.exp(-t * 9) * 1.0 + np.random.default_rng(0).standard_normal(n) * np.exp(-t * 300) * 0.15


def snare(rng, n=int(0.25 * SR)):
    t = np.arange(n) / SR
    noise = rng.standard_normal(n)
    noise = noise - np.convolve(noise, np.ones(8) / 8, mode="same")  # crude highpass
    return (noise * np.exp(-t * 22) * 0.6 + np.sin(2 * np.pi * 190 * t) * np.exp(-t * 28) * 0.4)


def hat(rng, open_=False):
    n = int((0.25 if open_ else 0.06) * SR)
    t = np.arange(n) / SR
    noise = rng.standard_normal(n)
    noise = noise - np.convolve(noise, np.ones(4) / 4, mode="same")
    return noise * np.exp(-t * (14 if open_ else 70)) * 0.25


def poly_saw(freq, n, vib=0.0):
    t = np.arange(n) / SR
    f = freq * (1 + vib * np.sin(2 * np.pi * 5.5 * t))
    ph = np.cumsum(f) / SR
    out = np.zeros(n)
    for h, a in ((1, 1), (2, .5), (3, .33), (4, .25), (5, .2), (6, .16)):
        out += a * np.sin(2 * np.pi * h * ph)
    return out / 2.2


def place(buf, sig, start):
    start = int(start)
    if start >= len(buf):
        return
    end = min(len(buf), start + len(sig))
    buf[start:end] += sig[:end - start]


def render_section(kind, bars, spec, rng, melodies, mkey=None):
    bpm, root, scale, prog = spec["bpm"], spec["root"], spec["scale"], spec["prog"]
    beat = 60.0 / bpm * SR
    step = beat / 4  # 16th
    n = int(round(bars * 4 * beat))
    drums = np.zeros(n + SR)
    bass = np.zeros(n + SR)
    lead = np.zeros(n + SR)
    pad = np.zeros(n + SR)
    K, S = kick(), snare(rng)
    H, HO = hat(rng), hat(rng, True)
    has_kick = kind in ("verse", "chorus", "drop")
    has_snare = kind in ("verse", "chorus", "drop", "outro")
    has_hat = kind != "bridge"
    for bar in range(bars):
        b0 = bar * 16
        for s in range(16):
            t0 = (b0 + s) * step
            if has_kick and (s % 4 == 0 or (kind == "drop" and s in (6, 14)) or (kind == "chorus" and s == 10)):
                place(drums, K * (1.0 if s % 4 == 0 else 0.7), t0)
            if has_snare and s in (4, 12):
                place(drums, S, t0)
            if has_hat:
                if kind == "intro" and s % 4 != 2:
                    continue
                if s % 2 == 0 or kind in ("chorus", "drop"):
                    place(drums, (HO if s == 14 else H) * (0.6 + 0.4 * ((s % 4) == 2)), t0)
        # chords + bass
        deg = prog[bar % len(prog)]
        chord = [deg_note(root - 12, scale, deg + d) for d in (0, 2, 4)]
        bar_n = int(16 * step)
        if kind in ("intro", "bridge", "chorus", "outro", "verse"):
            for m in chord:
                pad_note = poly_saw(mtof(m + 12), bar_n) * env(bar_n, 0.15, 0.3, 0.7, 0.2) * 0.07
                place(pad, pad_note, b0 * step)
        if kind in ("verse", "chorus", "drop"):
            pat = [0, 0, 7, 0, 0, 0, 12, 0, 0, 0, 7, 0, 0, 5, 7, 0] if kind != "drop" else [0] * 16
            for s in range(16):
                if kind == "drop" or pat[s] or s % 4 == 0:
                    f = mtof(deg_note(root - 24, scale, deg) + (pat[s] if kind != "drop" else 0))
                    ln = int(step * (2 if kind == "drop" else 1.8))
                    tt = np.arange(ln) / SR
                    note = (np.sin(2 * np.pi * f * tt) + 0.4 * np.sin(4 * np.pi * f * tt)) * env(ln, 0.003, 0.05, 0.8, 0.02)
                    place(bass, note * (0.5 if kind != "drop" else 0.65), (b0 + s) * step)
        mel = melodies.get(mkey or kind)
        if mel is not None:
            for (s16, ln16, dg) in mel[bar % len(mel_bars(mel))]:
                f = mtof(deg_note(root + 12, scale, dg))
                ln = int(ln16 * step)
                note = poly_saw(f, ln, vib=0.004) * env(ln, 0.01, 0.08, 0.6, 0.04)
                place(lead, note * (0.22 if kind == "chorus" else 0.17), (b0 + s16) * step)
    mix = drums * 0.9 + bass + lead + pad
    if kind == "intro":
        mix[:n] *= np.linspace(0.3, 1, n)
    if kind == "outro":
        mix[:n] *= np.linspace(1, 0.05, n)
    return mix[:n]  # no tail carry-over: sections cut cleanly


def mel_bars(mel):
    return mel


def make_melody(rng, nbars_unit, density):
    """A phrase of nbars_unit bars: list per bar of (step16, len16, scale degree)."""
    bars = []
    deg = int(rng.integers(2, 6))
    for _ in range(nbars_unit):
        notes, s = [], 0
        while s < 16:
            ln = int(rng.choice([2, 2, 4, 4, 6, 8][: 4 + density]))
            ln = min(ln, 16 - s)
            if rng.random() < 0.85:
                deg = int(np.clip(deg + rng.integers(-2, 3), 0, 9))
                notes.append((s, ln, deg))
            s += ln
        bars.append(notes)
    return bars


def build(name, spec):
    rng = np.random.default_rng(spec["seed"] * 1000)
    # verse, verse2, bridge and drop melodies run the whole section without looping; the chorus
    # melody is an 8-bar phrase that repeats inside the chorus (as real choruses do).
    melodies = {
        "verse": make_melody(rng, spec["bars"]["verse"], 0),
        "verse2": make_melody(rng, spec["bars"]["verse"], 1),
        "chorus": make_melody(rng, 8, 2),
        "bridge": make_melody(rng, spec["bars"]["bridge"], 1),
        "drop": make_melody(rng, spec["bars"]["drop"], 2),
        "outro": None, "intro": None,
    }
    cache, parts, marks, t = {}, [], [], 0.0
    for i_sec, kind in enumerate(ORDER):
        mkey = "verse2" if (kind == "verse" and i_sec > 2) else kind
        bars = spec["bars"][kind]
        if kind == "chorus" and kind in cache:
            seg = cache[kind]  # exact copy
        else:
            seg = render_section(kind, bars, spec, np.random.default_rng(spec["seed"] * 7 + len(parts)), melodies, mkey)
            if kind == "chorus":
                cache[kind] = seg
        parts.append(seg)
        marks.append((kind, round(t, 3), round(t + len(seg) / SR, 3)))
        t += len(seg) / SR
    y = np.concatenate(parts)
    y = np.tanh(1.3 * y) / np.tanh(1.3)
    y = y / np.max(np.abs(y)) * 0.89
    return y.astype(np.float32), marks


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "data" / "tracks"
    out.mkdir(parents=True, exist_ok=True)
    meta = {}
    for name, spec in SPECS.items():
        y, marks = build(name, spec)
        sf.write(out / f"{name}.wav", y, SR, subtype="PCM_16")
        meta[name] = {"bpm": spec["bpm"], "duration_s": round(len(y) / SR, 2), "sections": marks}
        print(name, meta[name]["duration_s"], "s", marks)
    (out / "tracks_meta.json").write_text(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
