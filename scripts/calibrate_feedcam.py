"""Write app/config/camera.beachplease.json: the head-blob calibration of the simulated Beach, Please! feed camera.

  python scripts/calibrate_feedcam.py [--run bp_feedcam] [--empty bp_feedcam_empty] [--frames 10,90,120,160,244] [--out app/config/camera.beachplease.json]

Inputs are made by sim/bench/capture_feedcam.py (data/sim/<run>: frames/, truth.csv, areas.json; the empty-site run has no crowd).
Areas = the two ground quads from areas.json (simulator world polygons projected through the mast camera); sizes in metres from the
world polygons; the sand reference is `ref: outside` (all ground outside the areas: on this site a mix of grass and pale paving, whose
robust spread covers both) and the empty-site picture gives the static mask (barriers, stage, bars, runway). Anchors = blobs on the
labelled frames paired with the true counts. The ground here is grass AND paving, not sand: dense.py's single colour model copes
because the reference's spread is wide, which is why a mask of the empty site is used and per-kind grounds were not needed."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "sim" / "bench"))
import feedcam_eval as F  # noqa: E402

HEADBLOB = {"kappa": 0.9, "ref": "outside", "ref_top": 0.3, "params": {}, "max_side": 0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="bp_feedcam")
    ap.add_argument("--empty", default="bp_feedcam_empty")
    ap.add_argument("--frames", default=",".join(map(str, F.ANCHOR_FRAMES)))
    ap.add_argument("--out", default=str(REPO / "app/config/camera.beachplease.json"))
    ap.add_argument("--settings", default="", help="JSON overriding the head-blob settings (params, max_side, ...)")
    a = ap.parse_args()
    frames = [int(x) for x in a.frames.split(",")]
    areas, size = F.base_config(a.run)
    # the empty-site picture is copied next to the config: data/ is git-ignored, so it does not exist on the server
    import shutil
    kept = Path(a.out).with_suffix(".empty.jpg")
    shutil.copyfile(F.DATA / a.empty / "frames" / "00000.jpg", kept)
    empty = kept.resolve().relative_to(REPO).as_posix()
    hb = {"size_m": size, **HEADBLOB, "empty_frame": empty, **(json.loads(a.settings) if a.settings else {})}
    raw, ms = F.raw_series(areas, hb, a.run, frames)
    truth = F.load_truth(a.run)
    hb["anchors"] = F.anchors_from(raw, truth, frames)
    # Tidy the anchors: (0 blobs, 0 people) so a thin crowd reads proportionally instead of extrapolating to zero, and people
    # never falling as blobs rise (two frames with nearly the same blobs but different truths would give a zigzag).
    for k, pts in hb["anchors"].items():
        out, top = [[0.0, 0.0]], 0.0
        for m, n in sorted(pts):
            top = max(top, n)
            out.append([m, top])
        hb["anchors"][k] = out
    note = ("SIMULATED FEED CALIBRATION: made on data/sim/bp_feedcam (Beach, Please! simulator, site beachplease, camera preset mast, clear weather, "
            "1920x1080 JPEG frames at 2 per second, 150 s, seed 7; exact counts from the simulator's truth.csv). Method headblob on the two ground "
            "quads (front pen 40x46 m, back block 80x24 m) projected through the camera; sizes in metres from the simulator's world polygons; "
            "sand reference = ground outside the areas (grass and pale paving mixed, not sand); static mask from the empty-site frame "
            f"data/sim/bp_feedcam_empty; dense.py parameters {hb['params'] or 'default'}, max_side {hb['max_side'] or 'full'}. "
            f"Anchors = blobs on labelled frames {frames} (t = {', '.join(str(f / F.FPS).rstrip('0').rstrip('.') for f in frames)} s) paired with the true counts "
            "(pen 600..2290, back 573..1820): a reading is an estimate of PEOPLE in the area. Score: sim/bench/BP_FEEDCAM.md. "
            "Pushed frames only: POST /api/feed/frame -> ZoneCounter.push().")
    cfg = {"source": "push", "areas": areas, "overlay": "dots", "note": note, "method": "headblob", "smooth_window": 9, "headblob": hb}
    Path(a.out).write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    print("anchors:", json.dumps(hb["anchors"]), f"\nmeasure {ms:.0f} ms/frame; wrote {a.out}")


if __name__ == "__main__":
    main()
