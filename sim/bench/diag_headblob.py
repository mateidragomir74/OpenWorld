"""Why does the head-blob measure fail in haze / fog / rain? Is the picture hard, or does the sand reference break?

  python sim/bench/diag_headblob.py <run> [<run> ...] --out sim/evidence/headblob_mask_<x>.jpg

For each run's kept hold frame: (1) the sand reference fitted from the outside-areas patch and how much of that patch it calls sand,
(2) the ground / not-ground mask over the front pen, (3) head blobs counted with the ground gate and with no gate at all (a diagnostic, not a fix),
(4) the strength of the head-blob response (DoG) compared with the threshold. Writes a side-by-side overlay image (green = called sand, red = not sand).
"""
import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from evaluate import Ctx, HeadBlob, DATA  # noqa: E402


def analyse(run):
    ctx = Ctx(run, 3)
    hb = HeadBlob(); hb.prepare(ctx)
    D = hb.D
    frame = cv2.imread(str(DATA / run / "hold_frame.jpg"))
    ref = D.fit_sand(frame, hb.ref_mask)
    r = D.measure_frame(frame, hb.areas, hb.ref_mask, None, with_texture=False, want_maps=True)
    a = hb.areas["front"]
    m = r["front"]["_maps"]
    ub = m["ub"]
    crop = frame[ub[1]:ub[3], ub[0]:ub[2]]
    gm = m["gm"]
    # how much of the reference patch is called sand (should be most of it if the reference is sound)
    full_gm = D.ground_mask(frame, ref)
    ref_sand = float(full_gm[hb.ref_mask].mean())
    # front-pen ground polygon: share called sand
    gpoly = np.zeros(frame.shape[:2], np.uint8)
    cv2.fillPoly(gpoly, [np.round(a.ground.poly).astype(np.int32)], 1)
    pen_sand = float(full_gm[gpoly.astype(bool)].mean())
    # blobs: gated (default) and ungated; and the response strength
    ng_head = ~D._sub(gm, ub, a.head.bbox)
    crop_h = D._sub(crop, ub, a.head.bbox)
    gated = len(D.blob_points(crop_h, ref, a.head, ng_head))
    ungated = len(D.blob_points(crop_h, ref, a.head, None))
    pts = D.blob_points(crop_h, ref, a.head, None, thr=0.0)
    resp = pts[:, 2] if len(pts) else np.zeros(1)
    ctx_true = float(ctx.truth["front_count"][int(28 * ctx.fps)])
    info = dict(run=run, true_front_at_28s=ctx_true, ref_mu=[round(float(x), 3) for x in ref.mu], ref_sigma=[round(float(x), 4) for x in ref.sigma], ref_ybar=round(ref.ybar, 1),
                share_of_reference_patch_called_sand=round(ref_sand, 3), share_of_front_pen_called_sand=round(pen_sand, 3),
                blobs_gated=gated, blobs_ungated=ungated, response_p50=round(float(np.percentile(resp, 50)), 3), response_p90=round(float(np.percentile(resp, 90)), 3),
                threshold=D.DEFAULTS["thr"], image_contrast_std=round(float(frame[gpoly.astype(bool)].std()), 1))
    vis = frame.copy()
    tint = np.zeros_like(vis); tint[full_gm] = (0, 160, 0); tint[~full_gm] = (0, 0, 200)
    vis = cv2.addWeighted(vis, 0.55, tint, 0.45, 0)
    cv2.polylines(vis, [np.round(a.ground.poly).astype(np.int32)], True, (255, 255, 0), max(2, frame.shape[1] // 900))
    cv2.polylines(vis, [np.round(hb.areas["back"].ground.poly).astype(np.int32)], True, (255, 255, 0), max(2, frame.shape[1] // 900))
    refv = np.zeros(frame.shape[:2], np.uint8); refv[hb.ref_mask] = 1
    cnt, _ = cv2.findContours(refv, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(vis, cnt, -1, (255, 0, 255), max(2, frame.shape[1] // 900))
    return info, frame, vis


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    tiles, infos = [], []
    for run in a.runs:
        info, fr, vis = analyse(run)
        infos.append(info)
        s = 960 / fr.shape[1]
        tile = np.vstack([cv2.resize(fr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), cv2.resize(vis, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)])
        cv2.putText(tile, run, (12, 34), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 3)
        tiles.append(tile)
    img = np.hstack(tiles)
    cv2.imwrite(a.out, img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    print(json.dumps(infos, indent=1))
