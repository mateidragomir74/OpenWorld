"""Dense-crowd measures for one fixed camera: per-area readings that should RISE with the number of people.

Moved here from spikes/6-dense-measure/dense.py (identical functions; `fit_map` from that folder's calib.py, without scipy).
The live counter (`counter.py`, method "headblob") and the simulator benchmark (`sim/bench/evaluate.py`) both use this copy.

All functions take a BGR frame (uint8, full resolution), an `Area` (polygon + homography) and, where needed, the
sand reference of that frame. Nothing here loads weights. The study scripts in this folder call it; the live counter
could call `measure_frame` the same way.

Geometry
  Area(name, ground_px, size_m, frame_wh)   ground_px = 4 image corners, ordered near-left, near-right, far-right,
  far-left; size_m = (width, depth) of the ground rectangle in metres. From these: a homography image -> ground metres,
  the polygon lifted to body height (0.9 m) and head height (1.65 m) (vertical foreshortening `kappa`), and a per-pixel
  weight = ground metres squared represented by one pixel (so sums over pixels are perspective-correct).
  Fallback for a clip with no known size: pass any plausible size_m (the measures then come out in "units of that
  guess", only the scale of the calibration changes) and a `kappa` that suits the camera tilt (0.9 for a 25-35 deg
  view as in the synthetic footage, 0.75 used by eye for the steeper beach clip). The corners must be ground points.

Measures (each returns a plain float per area)
  B coverage      share of the area's ground (m2-weighted) that is not sand-like, and -ln(1 - coverage)
  C head blobs    count of difference-of-Gaussians maxima at the head size expected for that image row
  D texture       m2-weighted share of the body region that carries strong edges, and mean gradient
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

HEAD_M = 0.22
HEAD_H = 1.65
BODY_H = 0.9
KAPPA = 0.9          # vertical metre / horizontal metre in pixels (measured 0.86-0.94 on the synthetic camera)


# ------------------------------------------------------------------ geometry
def order_quad(pts: np.ndarray) -> np.ndarray:
    """Any 4 points -> near-left, near-right, far-right, far-left (near = larger y)."""
    pts = np.asarray(pts, float)
    idx = np.argsort(pts[:, 1])
    far, near = pts[idx[:2]], pts[idx[2:]]
    near = near[np.argsort(near[:, 0])]
    far = far[np.argsort(far[:, 0])]
    return np.array([near[0], near[1], far[1], far[0]])


def _hppm(H: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Horizontal pixels per metre at pixel (xs, ys): the image step of one px along x, measured on the ground."""
    def mp(x):
        W = H[2, 0] * x + H[2, 1] * ys + H[2, 2]
        return (H[0, 0] * x + H[0, 1] * ys + H[0, 2]) / W, (H[1, 0] * x + H[1, 1] * ys + H[1, 2]) / W
    (xa, ya), (xb, yb) = mp(xs + 0.5), mp(xs - 0.5)
    return 1.0 / np.hypot(xa - xb, ya - yb)


def _det_weight(H: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """m2 per px2 at pixel (xs, ys) for a homography image -> metres."""
    W = H[2, 0] * xs + H[2, 1] * ys + H[2, 2]
    return abs(np.linalg.det(H)) / np.abs(W) ** 3


@dataclass
class Region:
    poly: np.ndarray                 # (4,2) px
    H: np.ndarray                    # image -> metres
    bbox: tuple                      # x0,y0,x1,y1 px (clipped to frame)
    mask: np.ndarray = field(repr=False)     # bool crop
    w: np.ndarray = field(repr=False)        # float32 crop, m2 per px
    ppm: np.ndarray = field(repr=False)      # float32 crop, pixels per metre (horizontal)


def _make_region(poly, world, frame_wh, pad=0):
    W, Hh = frame_wh
    H = cv2.getPerspectiveTransform(poly.astype(np.float32), world.astype(np.float32))
    x0 = int(max(0, np.floor(poly[:, 0].min()) - pad)); x1 = int(min(W, np.ceil(poly[:, 0].max()) + pad))
    y0 = int(max(0, np.floor(poly[:, 1].min()) - pad)); y1 = int(min(Hh, np.ceil(poly[:, 1].max()) + pad))
    m = np.zeros((y1 - y0, x1 - x0), np.uint8)
    cv2.fillPoly(m, [np.round(poly - [x0, y0]).astype(np.int32)], 1)
    ys, xs = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    w = _det_weight(H, xs, ys).astype(np.float32)
    return Region(poly, H, (x0, y0, x1, y1), m.astype(bool), w, _hppm(H, xs, ys).astype(np.float32))


class Area:
    def __init__(self, name: str, ground_px, size_m, frame_wh, kappa: float = KAPPA):
        self.name, self.frame_wh, self.size_m = name, frame_wh, tuple(size_m)
        g = order_quad(np.asarray(ground_px, float))
        Wm, Dm = size_m
        self.world = np.array([[0, 0], [Wm, 0], [Wm, Dm], [0, Dm]], float)
        self.ground = _make_region(g, self.world, frame_wh)
        self.body = _make_region(self._lift(g, self.ground, BODY_H, kappa), self.world, frame_wh)
        self.head = _make_region(self._lift(g, self.ground, HEAD_H, kappa), self.world, frame_wh, pad=40)
        self.area_m2 = float(Wm * Dm)

    @staticmethod
    def _lift(g, region, h, kappa):
        ppm = np.array([_hppm(region.H, np.float32(p[0]), np.float32(p[1])) for p in g])
        out = g.copy()
        out[:, 1] -= kappa * h * ppm
        return out

    @classmethod
    def from_norm(cls, name, poly01, size_m, frame_wh, **kw):
        p = np.asarray(poly01, float) * np.array(frame_wh, float)
        return cls(name, p, size_m, frame_wh, **kw)

    def weight_check(self):
        return float(self.ground.w[self.ground.mask].sum())


# ------------------------------------------------------------------ ground (sand) appearance model
def _chroma(bgr_f: np.ndarray) -> np.ndarray:
    """(log R/G, log B/G): a colour-channel gain (light colour, exposure) is an additive shift, brightness cancels."""
    b, g, r = bgr_f[..., 0] + 1.0, bgr_f[..., 1] + 1.0, bgr_f[..., 2] + 1.0
    return np.stack([np.log(r / g), np.log(b / g)], -1)


def _lum(bgr_f):
    return 0.114 * bgr_f[..., 0] + 0.587 * bgr_f[..., 1] + 0.299 * bgr_f[..., 2]


@dataclass
class SandRef:
    mu: np.ndarray       # (2,) median chroma of the reference sand
    sigma: np.ndarray    # (2,) robust spread
    ybar: float          # median luminance of the reference sand
    gains: np.ndarray    # (3,) BGR median of the reference sand (used to normalise colour and brightness)


def fit_sand(frame: np.ndarray, ref_mask: np.ndarray, stride: int = 4, sigma_floor: float = 0.012) -> SandRef:
    """Learn the sand colour from the live frame: robust median of the reference pixels (a mask of ground that is
    mostly bare). No empty frame needed; people inside the reference patch only matter if they are the majority."""
    small = cv2.resize(frame, None, fx=1 / stride, fy=1 / stride, interpolation=cv2.INTER_AREA)   # smoothed like ground_mask
    sub = small[cv2.resize(ref_mask.astype(np.uint8), (small.shape[1], small.shape[0]), interpolation=cv2.INTER_NEAREST).astype(bool)].astype(np.float32)
    c = _chroma(sub)
    mu = np.median(c, 0)
    mad = np.median(np.abs(c - mu), 0) * 1.4826
    return SandRef(mu, np.maximum(mad, sigma_floor), float(np.median(_lum(sub))), np.median(sub, 0))


def ground_mask(crop: np.ndarray, ref: SandRef, k: float = 4.0, ymin: float = 0.25, blur: float = 1.5) -> np.ndarray:
    """True where the crop looks like sand: chroma within k robust sigmas of the sand chroma and not nearly black.
    Works on the blurred crop so film grain does not matter."""
    f = cv2.GaussianBlur(crop, (0, 0), blur).astype(np.float32)
    d = (_chroma(f) - ref.mu) / ref.sigma
    dist = np.sqrt((d ** 2).sum(-1))
    y = _lum(f) / max(ref.ybar, 1.0)
    g = (dist < k) & (y > ymin)
    g = cv2.morphologyEx(g.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return g.astype(bool)


# ------------------------------------------------------------------ B. coverage
def coverage(crop_ground: np.ndarray, region: Region, valid: np.ndarray | None = None) -> dict:
    """crop_ground: ground_mask over the region's bbox. valid: bool crop of pixels that may be judged (static
    obstacles excluded). Weighted by m2 per pixel, so far pixels count as much ground as near ones."""
    m = region.mask if valid is None else (region.mask & valid)
    w = region.w * m
    tot = float(w.sum())
    ng = float((w * (~crop_ground)).sum())
    c = ng / max(tot, 1e-9)
    return {"cov": c, "cov_log": float(-np.log(max(1.0 - min(c, 0.999), 1e-3))), "valid_m2": tot}


# ------------------------------------------------------------------ C. head blobs
def blob_points(crop: np.ndarray, ref: SandRef, region: Region, nonground: np.ndarray | None,
                thr: float = 0.10, levels=(3.0, 4.2, 6.0, 8.5, 12.0), min_sep: float = 0.8):
    """Difference-of-Gaussians maxima at the head size of each image row.
    crop: BGR over region.bbox. Returns (n,3) array x, y (crop px), response. Reflectance = pixel / sand colour, so the
    threshold is in units of 'fraction of the sand brightness' and survives brightness and colour-temperature changes."""
    sig_row = 0.078 * region.ppm                      # LoG sigma of a disc of head diameter HEAD_M: r/sqrt2
    lv = np.asarray(levels, np.float32)
    lvl_idx = np.abs(np.log(np.clip(sig_row, lv[0], lv[-1])[..., None]) - np.log(lv)[None, None, :]).argmin(-1)
    gains = np.maximum(ref.gains, 1.0).astype(np.float32)
    pts = []
    for li, s in enumerate(lv):
        band = (lvl_idx == li) & region.mask
        rows = np.nonzero(band.any(1))[0]
        if not len(rows):
            continue
        pad = int(5 * s * 1.6) + 2                      # only the rows this scale is responsible for (plus blur margin)
        r0, r1 = max(rows[0] - pad, 0), min(rows[-1] + 1 + pad, band.shape[0])
        rel = crop[r0:r1].astype(np.float32) / gains
        g1 = cv2.GaussianBlur(rel, (0, 0), float(s)); g2 = cv2.GaussianBlur(rel, (0, 0), float(s) * 1.6)
        d = cv2.absdiff(g1, g2); bb, gg, rr = cv2.split(d)
        resp = cv2.max(cv2.max(bb, gg), rr)
        resp[~band[r0:r1]] = 0
        if nonground is not None:
            resp[~nonground[r0:r1]] = 0
        k = max(3, int(round(2 * s * 1.6 * min_sep)) | 1)
        mx = cv2.dilate(resp, np.ones((k, k), np.uint8))
        ys, xs = np.nonzero((resp >= mx) & (resp > thr))
        pts.append(np.column_stack([xs, ys + r0, resp[ys, xs]]))
    return np.concatenate(pts) if pts else np.zeros((0, 3))


# ------------------------------------------------------------------ D. texture / edges
def texture(crop: np.ndarray, ref: SandRef, region: Region, nonground: np.ndarray, edge_thr: float = 0.18,
            valid: np.ndarray | None = None) -> dict:
    rel = crop.astype(np.float32) / np.maximum(ref.gains, 1.0)[None, None, :]
    L = cv2.GaussianBlur(rel.mean(-1), (0, 0), 1.2)
    gx = cv2.Sobel(L, cv2.CV_32F, 1, 0, ksize=3) / 8.0
    gy = cv2.Sobel(L, cv2.CV_32F, 0, 1, ksize=3) / 8.0
    mag = np.sqrt(gx * gx + gy * gy)
    # edge strength per metre: reflectance change per px times px per m would be resolution free; keep per px and weight by m2
    m = region.mask & (nonground if valid is None else (nonground & valid))
    w = region.w * m
    tot = float(w.sum())
    return {"edge_share": float((w * (mag > edge_thr)).sum() / max(tot, 1e-9)),
            "grad_mean": float((w * mag).sum() / max(tot, 1e-9)), "nonground_m2": tot}


# ------------------------------------------------------------------ one call per frame
def _union_bbox(area: Area):
    bs = [area.ground.bbox, area.body.bbox, area.head.bbox]
    return (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))


def _sub(arr, outer, inner):
    ox, oy = outer[0], outer[1]
    return arr[inner[1] - oy:inner[3] - oy, inner[0] - ox:inner[2] - ox]


DEFAULTS = dict(k=4.0, ymin=0.25, thr=0.15, edge_thr=0.12)


def static_valid(empty_frame: np.ndarray, ref: SandRef, k=4.0, ymin=0.25, grow=5) -> np.ndarray:
    """Pixels the empty site shows as sand (True). Everything else (barriers, bars, tents) is static and is left out
    of the judged area. Optional: without an empty frame pass None and nothing is excluded."""
    g = ground_mask(empty_frame, ref, k, ymin)
    ng = cv2.dilate((~g).astype(np.uint8), np.ones((grow, grow), np.uint8)).astype(bool)
    return ~ng


def measure_frame(frame: np.ndarray, areas: dict, ref_mask: np.ndarray, static_ok: np.ndarray | None = None,
                  params: dict | None = None, want_maps: bool = False, ref: SandRef | None = None,
                  with_texture: bool = True) -> dict:
    """Returns {area: {cov, cov_log, blobs, blob_density, edge_share, grad_mean, ...}} plus '_ref'."""
    p = {**DEFAULTS, **(params or {})}
    ref = ref or fit_sand(frame, ref_mask)
    out = {"_ref": ref}
    for name, a in areas.items():
        ub = _union_bbox(a)
        crop = frame[ub[1]:ub[3], ub[0]:ub[2]]
        gm = ground_mask(crop, ref, p["k"], p["ymin"])
        ok = None if static_ok is None else static_ok[ub[1]:ub[3], ub[0]:ub[2]]
        r = coverage(_sub(gm, ub, a.ground.bbox), a.ground, None if ok is None else _sub(ok, ub, a.ground.bbox))
        ng_head = ~_sub(gm, ub, a.head.bbox)
        if ok is not None:
            ng_head = ng_head & _sub(ok, ub, a.head.bbox)
        pts = blob_points(_sub(crop, ub, a.head.bbox), ref, a.head, ng_head, thr=p["thr"])
        r["blobs"] = int(len(pts))
        r["blob_per_m2"] = len(pts) / max(a.area_m2, 1e-9)
        if with_texture:
            r.update(texture(_sub(crop, ub, a.body.bbox), ref, a.body, ~_sub(gm, ub, a.body.bbox), p["edge_thr"],
                             None if ok is None else _sub(ok, ub, a.body.bbox)))
        if want_maps:
            r["_maps"] = dict(gm=gm, ub=ub, pts=pts, head_bbox=a.head.bbox)
        out[name] = r
    return out


# ------------------------------------------------------------------ calibration: measure -> people
def fit_map(ms, ns):
    """Anchors (measure, people) -> callable. Monotone piecewise-linear through the anchors, sorted by measure; linear
    extrapolation with the nearest segment's slope (the upper slope floored at 0), estimate floored at 0. If two anchors
    have the same measure the later one is dropped. One anchor: a straight line through (0, 0) and that anchor."""
    o = np.argsort(ms); m = np.asarray(ms, float)[o]; n = np.asarray(ns, float)[o]
    keep = np.concatenate([[True], np.diff(m) > 1e-12]); m, n = m[keep], n[keep]
    if len(m) == 1 and m[0] > 0:
        m, n = np.array([0.0, m[0]]), np.array([0.0, n[0]])

    def f(x):
        x = np.asarray(x, float)
        y = np.interp(x, m, n)
        if len(m) >= 2:
            s0 = (n[1] - n[0]) / (m[1] - m[0]); s1 = (n[-1] - n[-2]) / (m[-1] - m[-2])
            y = np.where(x < m[0], n[0] + s0 * (x - m[0]), y); y = np.where(x > m[-1], n[-1] + max(s1, 0) * (x - m[-1]), y)
        return np.maximum(y, 0)
    return f


def ref_mask_outside(areas: dict, wh, top: float = 0.30) -> np.ndarray:
    """Sand reference = every pixel below the top `top` share of the frame that is outside all areas' ground, body and
    head polygons, eroded by 20 px (as the spike 6 study and the simulator benchmark use it)."""
    W, H = wh
    m = np.ones((H, W), np.uint8)
    m[: int(top * H)] = 0
    for a in areas.values():
        for r in (a.ground, a.body, a.head):
            cv2.fillPoly(m, [np.round(r.poly).astype(np.int32)], 0)
    return cv2.erode(m, np.ones((41, 41), np.uint8)).astype(bool)


def ref_mask_box(box01, wh) -> np.ndarray:
    """Sand reference = one rectangle (x0, y0, x1, y1 in 0..1), for footage where a bare patch is picked by eye."""
    W, H = wh
    m = np.zeros((H, W), bool)
    m[int(box01[1] * H):int(box01[3] * H), int(box01[0] * W):int(box01[2] * W)] = True
    return m
