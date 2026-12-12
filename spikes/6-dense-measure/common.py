"""Shared setup for the study scripts: both synthetic videos, areas, truth, sampling, calibration frames."""
import csv, json, sys
from pathlib import Path
import cv2, numpy as np
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(REPO))
import dense as D

FPS = 15
PHASES = [("calm", 0, 15), ("surge", 15, 30), ("hold", 30, 60), ("dispersal", 60, 80)]
SETUPS = {
    "festival": dict(video=REPO / "data/synthetic/crowd_festival_80s.mp4", truth=REPO / "data/synthetic/festival/truth.csv",
                     areas=REPO / "data/synthetic/festival/areas.json", empty=REPO / "data/synthetic/festival_empty.png",
                     size={"front": (16, 13), "back": (32, 20)}, wh=(3840, 2160), ref_top=0.30,
                     cal4=[("calm", 75), ("surge", 345), ("packed", 675)], cal3=[("calm", 75), ("packed", 675)]),
    "clean": dict(video=REPO / "data/synthetic/crowd_clean_80s.mp4", truth=REPO / "data/synthetic/truth.csv",
                  areas=REPO / "data/synthetic/areas.json", empty=None, size=None, wh=(1920, 1080), ref_top=0.30,
                  cal4=None, cal3=None),
}

def load_truth(path):
    rows = list(csv.DictReader(open(path)))
    return {k: np.array([float(r[k]) for r in rows]) for k in rows[0]}

def phase_of(t):
    for n, a, b in PHASES:
        if a <= t < b:
            return n
    return "dispersal"

def build_areas(setup, key="ground"):
    aj = json.load(open(setup["areas"]))
    size = {}
    for k, v in aj.items():   # the rectangle sizes an operator would type in: taken from the world polygon extents
        w = np.array(v["ground_poly_world_m"]); size[k] = (float(np.ptp(w[:, 0])), float(np.ptp(w[:, 1])))
    return {k: D.Area.from_norm(k, v[key], size[k], setup["wh"]) for k, v in aj.items()}, aj

def setup_masks(setup, areas):
    """(ref_mask, static_ok): sand reference pixels and (if an empty frame exists) pixels that are static non-sand."""
    rm0 = ref_mask_outside(areas, setup["wh"], setup["ref_top"])
    if setup["empty"] is None:
        return rm0, None
    emp = cv2.imread(str(setup["empty"]))
    ref0 = D.fit_sand(emp, rm0); ok = D.static_valid(emp, ref0)
    return rm0 & ok, ok

DRIFTS = {"base": (1, 1, 1), "dark": (0.75,) * 3, "bright": (1.25,) * 3, "warm": (0.9, 1.0, 1.1), "cool": (1.1, 1.0, 0.9)}  # BGR gains

def apply_drift(fr, name):
    g = DRIFTS[name]
    if name == "base":
        return fr
    return np.clip(fr.astype(np.float32) * np.array(g, np.float32), 0, 255).astype(np.uint8)

def ref_mask_outside(areas, wh, top=0.30):
    W, H = wh
    m = np.ones((H, W), np.uint8)
    m[: int(top * H)] = 0
    for a in areas.values():
        for r in (a.ground, a.body, a.head):
            cv2.fillPoly(m, [np.round(r.poly).astype(np.int32)], 0)
    return cv2.erode(m, np.ones((41, 41), np.uint8)).astype(bool)
