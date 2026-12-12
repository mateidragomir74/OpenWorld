"""2c auto-edit checks: ffprobe, beat alignment (independent librosa onsets on the OUTPUT audio), audio alignment, render time."""
import json, subprocess, sys, time, shutil
from pathlib import Path
import numpy as np, soundfile as sf
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from app.media import autoedit, audio_match as am
EV = Path(__file__).parent / "evidence"; EV.mkdir(exist_ok=True)
OUT = ROOT / "data/fan"; (ROOT / "data/work").mkdir(exist_ok=True)
CAP = dict(artist="NOVA K", song="Neon Tide", festival="Beach, Please!", day="Day 2", hook="the drop hit different")
CASES = {
    "portrait": ("fan01_pexels-35340079_nova_k_demo_mild_plain.mp4", "nova_k_demo"),
    "landscape_rotated_meta": ("fan09_pexels-12695733_miru_demo_loud_rotated.mp4", "miru_demo"),
    "landscape_hevc": ("fan03_pexels-12695733_ilea_demo_loud_hevc.mp4", "ilea_demo"),
}
def probe(p):
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(p)], capture_output=True, text=True).stdout)
    v = next(s for s in j["streams"] if s["codec_type"] == "video"); a = next(s for s in j["streams"] if s["codec_type"] == "audio")
    return dict(size=f"{v['width']}x{v['height']}", vcodec=v["codec_name"], acodec=a["codec_name"], fps=v["avg_frame_rate"], dur=float(j["format"]["duration"]), pix=v["pix_fmt"])
def picture_cuts(out, n):
    """Measure cuts IN THE PICTURE: decode 96x170 gray at 30 fps, take the n largest frame-to-frame differences."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-an", "-vf", "fps=30,scale=96:170,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 170, 96).astype(np.float32)
    d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))  # d[i] = change into frame i+1
    idx = sorted(int(i) + 1 for i in np.argsort(-d)[:n])
    return [round(i / 30, 3) for i in idx], float(np.sort(d)[-n]), float(np.sort(d)[-n - 1]), d
def verify(res, track):
    import librosa
    out = res["out_path"]
    y = am.decode_mono(out, 22050)
    on = librosa.onset.onset_detect(y=y, sr=22050, hop_length=128, units="time", backtrack=False)
    d = [float(np.min(np.abs(on - c))) * 1000 for c in res["cuts"]]
    per = 60.0 / BPM[Path(track).stem]  # ground truth: the generator puts beat k at k*60/bpm in track time
    db = []
    for c in res["cuts"]:
        r = ((res["audio_start_s"] + c) / per) % 1.0
        db.append(min(r, 1 - r) * per * 1000)
    # numeric audio alignment: cross-correlate the edit's audio with the track, find lag of best match
    e = am.decode_mono(out, 16000); ref = am.decode_mono(track, 16000)
    s0 = int(res["audio_start_s"] * 16000); seg = ref[s0 - 8000: s0 + len(e) + 8000]
    from scipy.signal import fftconvolve
    c = fftconvolve(seg, e[::-1], mode="valid"); lag = (np.argmax(c) - 8000) / 16.0  # ms
    corr = float(np.corrcoef(ref[s0 + 1600: s0 + len(e) - 1600], e[1600:len(e) - 1600][: len(ref[s0 + 1600: s0 + len(e) - 1600])])[0, 1])
    pc, dmin, dnext, d = picture_cuts(out, len(res['cuts']))
    at_cut = [round(float(d[int(round(c * 30)) - 1]) / float(np.median(d) + 1e-6), 1) for c in res['cuts']]
    pic = [round(abs(a - b) * 1000, 1) for a, b in zip(pc, res['cuts'])]
    return dict(diff_at_declared_cut_over_median=at_cut, picture_cuts=pc, picture_cut_err_ms=pic, pic_cut_diff_vs_next_largest=[round(dmin, 1), round(dnext, 1)], cut_to_true_beat_ms=[round(x, 1) for x in db], max_cut_to_true_beat_ms=round(max(db), 1), cut_to_onset_ms=[round(x, 1) for x in d], max_cut_to_onset_ms=round(max(d), 1), audio_lag_ms=round(lag, 2), audio_corr=round(corr, 4))
BPM = {'nova_k_demo': 140, 'miru_demo': 124, 'ilea_demo': 100}
results = {}
for name, (clip, tn) in CASES.items():
    track = ROOT / f"data/tracks/{tn}.wav"
    if name == "portrait":  # cold run: no beat cache
        for f in (ROOT / "data/cache").glob("*.beats.json"): f.unlink()
    out = ROOT / f"data/work/edit_{name}.mp4"
    res = autoedit.make_edit([OUT / clip], track, out, CAP)
    r = dict(probe=probe(out), render_s=round(res["render_s"], 1), encoder=res["encoder"], cuts=[round(c, 3) for c in res["cuts"]], audio_start_s=round(res["audio_start_s"], 3), offset_s=round(res["offset_s"], 3), **verify(res, track))
    t = time.time(); res2 = autoedit.make_edit([OUT / clip], track, out, CAP); r["render_warm_s"] = round(res2["render_s"], 1)
    results[name] = r; print(name, json.dumps(r, default=float), flush=True)
    for i, tt in enumerate((1.0, 7.5, 13.5)):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(tt), "-i", str(out), "-frames:v", "1", "-vf", "scale=720:-2", "-q:v", "4", str(EV / f"{name}_{i}.jpg")], check=True)
# 3 clips, mixed orientation
trio = [OUT / "fan01_pexels-35340079_nova_k_demo_mild_plain.mp4", OUT / "fan04_pexels-34059094_nova_k_demo_loud_vfr.mp4", OUT / "fan07_pexels-8087044_nova_k_demo_mild_hevc.mp4"]
for q in trio:
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,r_frame_rate,avg_frame_rate", "-show_entries", "packet=pts_time", "-of", "json", str(q)], capture_output=True, text=True).stdout)
    pt = np.array([float(x["pts_time"]) for x in j["packets"]]); dd = np.diff(np.sort(pt))
    print("probe", q.name[:30], j["streams"][0]["codec_name"], "frame intervals min/max ms", round(dd.min() * 1000, 1), round(dd.max() * 1000, 1))
res = autoedit.make_edit(trio, ROOT / "data/tracks/nova_k_demo.wav", ROOT / "data/work/edit_3clips.mp4", CAP)
results["three_clips_mixed"] = dict(render_s=round(res["render_s"], 1), shots=[s["clip"] for s in res["shots"]], probe=probe(ROOT / "data/work/edit_3clips.mp4"), **verify(res, ROOT / "data/tracks/nova_k_demo.wav"))
print("3 clips (plain, VFR, HEVC):", json.dumps(results["three_clips_mixed"], default=float))
# no track
res = autoedit.make_edit([OUT / CASES["landscape_hevc"][0]], None, ROOT / "data/work/edit_notrack.mp4", CAP)
results["notrack"] = dict(probe=probe(ROOT / "data/work/edit_notrack.mp4"), render_s=round(res["render_s"], 1), cuts=[round(c, 2) for c in res["cuts"]]); print("notrack", results["notrack"])
# encoder comparison on one case
import app.media.autoedit as ae
ae._nvenc_ok = False
res = ae.make_edit([OUT / CASES["portrait"][0]], ROOT / "data/tracks/nova_k_demo.wav", ROOT / "data/work/edit_x264.mp4", CAP)
results["libx264_portrait_warm_s"] = round(res["render_s"], 1); print("libx264 warm", results["libx264_portrait_warm_s"])
json.dump(results, open(Path(__file__).parent / "results_2c.json", "w"), indent=1, default=float)
