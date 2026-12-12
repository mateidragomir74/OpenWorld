"""Write head-blob calibration anchors (blobs -> people per area) into a camera config.

Two modes:
  --truth CSV --frames 75,345,675
      Labelled frames: blobs are counted on those frames of the config's video and paired with the true counts
      (columns <area>_count of the CSV, one row per video frame). This is the install-time calibration an operator
      does with a few counted frames; on the simulated feeds the counts are exact. If the config names an
      `empty_frame`, its blob count is added as the zero anchor.
  --demo front=3740,back=2350 [--every 15]
      DEMO calibration for footage with no counts: one anchor per area so that the area's MEAN blob count over the clip
      maps to the given number of people (over the stretch the app plays, from `loop_start_s`). It is a setting, not a measurement, and the config's note must say so.

  python scripts/calibrate_headblob.py app/config/camera.synthetic.json --truth data/synthetic/festival/truth.csv --frames 75,345,675
  python scripts/calibrate_headblob.py app/config/camera.json --demo front=3740,back=2350
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from app.sensing.counter import _HeadBlobs  # noqa: E402


def frames_at(video: Path, wanted: list[int]) -> dict[int, np.ndarray]:
    cap = cv2.VideoCapture(str(video))
    out, f = {}, 0
    while len(out) < len(wanted) and cap.grab():
        if f in wanted:
            out[f] = cap.retrieve()[1]
        f += 1
    cap.release()
    missing = sorted(set(wanted) - set(out))
    if missing:
        raise SystemExit(f"frames not in the video: {missing}")
    return out


def every_nth(video: Path, every: int, start_s: float = 0.0):
    cap = cv2.VideoCapture(str(video))
    f = int(start_s * (cap.get(cv2.CAP_PROP_FPS) or 30.0)) if start_s > 0 else 0
    if f:
        cap.set(cv2.CAP_PROP_POS_FRAMES, f)
    while cap.grab():
        if f % every == 0:
            yield f, cap.retrieve()[1]
        f += 1
    cap.release()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--truth")
    ap.add_argument("--frames")
    ap.add_argument("--demo")
    ap.add_argument("--every", type=int, default=15)
    a = ap.parse_args()
    cfg_path = Path(a.config)
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    hbc = dict(cfg["headblob"])
    hbc.pop("anchors", None)
    hb = _HeadBlobs(cfg["areas"], hbc)          # no anchors: measure() returns raw blobs as 'people'
    video = REPO / cfg["source"]
    anchors: dict[str, list] = {}
    if hbc.get("empty_frame"):          # the empty site is the zero anchor (as spike 6)
        first = next(every_nth(video, 10**9))[1]
        hb.measure(first)               # loads the empty frame at the video's size
        _, raw0, _ = hb.measure(hb.empty_frame)
        for k in cfg["areas"]:
            anchors.setdefault(k, []).append([raw0[k], 0.0])
        print(f"empty site: blobs {raw0} -> 0 people")
    if a.truth:
        rows = list(csv.DictReader(open(a.truth)))
        wanted = [int(x) for x in a.frames.split(",")]
        for f, fr in sorted(frames_at(video, wanted).items()):
            _, raw, _ = hb.measure(fr)
            for k in cfg["areas"]:
                anchors.setdefault(k, []).append([raw[k], float(rows[f][f"{k}_count"])])
            print(f"frame {f}: blobs {raw}, true {{{', '.join(f'{k}: {rows[f][k + '_count']}' for k in cfg['areas'])}}}")
    elif a.demo:
        target = {k: float(v) for k, v in (kv.split("=") for kv in a.demo.split(","))}
        sums: dict[str, list] = {k: [] for k in cfg["areas"]}
        for f, fr in every_nth(video, a.every, float(cfg.get("loop_start_s", 0.0))):   # only the stretch the app plays
            _, raw, _ = hb.measure(fr)
            for k in sums:
                sums[k].append(raw[k])
        for k, v in sums.items():
            m = float(np.mean(v))
            anchors[k] = [[round(m, 1), target[k]]]
            print(f"{k}: mean blobs {m:.1f} (min {min(v)}, max {max(v)}, {len(v)} frames) -> {target[k]:.0f} people")
    else:
        raise SystemExit("give --truth with --frames, or --demo")
    cfg["headblob"]["anchors"] = anchors
    cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    print("anchors written:", json.dumps(anchors))


if __name__ == "__main__":
    main()
