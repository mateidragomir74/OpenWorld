"""Synthetic festival crowd from a fixed camera, with exact ground truth.  Run with Blender in background mode:

  blender -b -P spikes/5-synthetic-crowd/make_scene.py -- --out data/synthetic      (full 1200-frame render + encode)
  blender -b -P spikes/5-synthetic-crowd/make_scene.py -- --mode test --out data/synthetic   (one test frame in data/synthetic/test)
  blender -b -P spikes/5-synthetic-crowd/make_scene.py -- --out data/synthetic --encode-only (only ffmpeg, from existing frames)
Output: data/synthetic/{truth.csv, areas.json, feet.npy, crowd_fixed_80s.mp4, frames/NNNN.jpg}.

Everything is procedural and deterministic (seed 7): ground, stage, barriers, tents, a procedural low-poly human in
many colourings and poses, and a numpy crowd simulation. People are linked copies of ~120 shared meshes (instances).
No text or logos anywhere except the small label "Simulated crowd (computer-generated)", burned in by ffmpeg drawtext
at encode time.
"""
import argparse
import csv
import json
import math
import sys
import time
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

# ------------------------------------------------------------------ settings
FPS, DURATION = 15, 80
N_FRAMES = FPS * DURATION
SEED = 7
LABEL = "Simulated crowd (computer-generated)"

# areas on the ground (x right, y towards the stage, metres); a person is "in" when their FEET are inside
PEN = [(-9.0, -12.0), (9.0, -12.0), (9.0, -1.0), (-9.0, -1.0)]
BACK = [(-13.0, -26.0), (13.0, -26.0), (13.0, -12.0), (-13.0, -12.0)]
CAM_LOC = (0.0, -38.0, 15.0)
CAM_PITCH_DEG = 33.0      # looking down
CAM_LENS = 24.0

N_PEN_CALM, N_PEN_HOLD = 120, 300
N_BACK_CALM = 260
N_MOVE_BACK_TO_PEN, N_MOVE_SIDE_TO_PEN, N_MOVE_SIDE_TO_BACK = 100, 80, 30
N_SIDE = 130
N_DISPERSE_BAR, N_DISPERSE_BACK = 50, 30
GATE_Y = -10.0


def srgb(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in c) + (1.0,)


def in_poly(pts, poly):
    """pts (n,2) array, poly list of (x,y). ray casting"""
    x, y = pts[:, 0], pts[:, 1]
    inside = np.zeros(len(pts), bool)
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        cond = ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1)
        inside ^= cond
    return inside


# ================================================================== procedural human
SKINS = ["#f1c9a5", "#e0ac84", "#c68a5e", "#8d5a3b", "#5e3b26"]
HAIRS = ["#17110d", "#2c1b11", "#4a2f1a", "#8a6a3a", "#c9a45a", "#a8421f", "#9a9a98"]
SHIRTS = ["#d83a34", "#f0842c", "#f2cf3a", "#f4f4ee", "#1d1d20", "#243b7a", "#1f8f8a", "#3c9a45", "#e9769f", "#7b4aa8",
          "#8b8e93", "#6fb4e6", "#b5301f", "#2f6f3a"]
PANTS = ["#2f4f86", "#18181b", "#b09a6b", "#232c4a", "#8d8f93", "#5a6234", "#4b3a2b", "#3d6aa8"]
CAPS = ["#d83a34", "#1d1d20", "#f4f4ee", "#243b7a", "#e8c43a", "#3c9a45"]
N_COLOUR_VARIANTS = 24
POSES = ["stand", "armL", "armBoth", "walkA", "walkB", "sit"]


class Part:
    def __init__(self, bm):
        self.bm = bm
        self.layer = bm.loops.layers.float_color.get("Col") or bm.loops.layers.float_color.new("Col")
        self.zoff = 0.0   # lowers the upper body (sitting pose)

    def _paint(self, faces, col):
        for f in faces:
            f.smooth = True
            for l in f.loops:
                l[self.layer] = col

    def tube(self, p0, p1, rx0, ry0, rx1, ry1, col, sides=10):
        bm = self.bm
        p0, p1 = Vector(p0) + Vector((0, 0, self.zoff)), Vector(p1) + Vector((0, 0, self.zoff))
        a = (p1 - p0).normalized()
        ref = Vector((1, 0, 0)) if abs(a.x) < 0.9 else Vector((0, 1, 0))
        # keep local x as the body's x axis where possible
        u = ref - a * ref.dot(a)
        u.normalize()
        v = a.cross(u)
        rings = []
        for p, rx, ry in ((p0, rx0, ry0), (p1, rx1, ry1)):
            rings.append([bm.verts.new(p + u * math.cos(2 * math.pi * i / sides) * rx + v * math.sin(2 * math.pi * i / sides) * ry)
                          for i in range(sides)])
        faces = []
        for i in range(sides):
            j = (i + 1) % sides
            faces.append(bm.faces.new([rings[0][i], rings[0][j], rings[1][j], rings[1][i]]))
        faces.append(bm.faces.new(rings[0][::-1]))
        faces.append(bm.faces.new(rings[1]))
        bmesh.ops.recalc_face_normals(bm, faces=faces)
        self._paint(faces, col)

    def ellipsoid(self, c, rx, ry, rz, col, seg=8, rings=6):
        bm = self.bm
        before = set(bm.faces)
        m = Matrix.Translation(Vector(c) + Vector((0, 0, self.zoff))) @ Matrix.Diagonal((rx, ry, rz, 1.0))
        bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, radius=1.0, matrix=m)
        self._paint([f for f in bm.faces if f not in before], col)


def build_person_mesh(name, v, pose):
    """v: variant dict. Local frame: +y forward, +z up, feet at z=0, about 1.74 m tall."""
    bm = bmesh.new()
    P = Part(bm)
    skin, hair, shirt, pants = srgb(v["skin"]), srgb(v["hair"]), srgb(v["shirt"]), srgb(v["pants"])
    shoe = srgb(v["shoe"])
    w = v["width"]
    hip_z = 0.90
    walk = pose in ("walkA", "walkB")
    sgn = 1.0 if pose == "walkA" else -1.0
    swing = 0.26 if walk else 0.0
    sit = pose == "sit"
    hs = v.get("head", 1.0)
    for side in (-1, 1):
        s = side * sgn
        fwd = swing * s                      # this foot forward (+) or back (-)
        hip = (side * 0.095 * w, 0.0, hip_z)
        ankle = (side * 0.105 * w, fwd, 0.075 + (0.05 if (walk and fwd > 0) else 0.0) * 0)
        knee = (side * 0.10 * w, fwd * 0.55 + (0.07 if walk and fwd > 0 else 0.0), 0.50 + (0.03 if walk and fwd < 0 else 0))
        if sit:  # knees up, feet flat on the sand in front
            hip = (side * 0.095 * w, 0.0, 0.16)
            knee = (side * 0.11 * w, 0.40, 0.36)
            ankle = (side * 0.11 * w, 0.62, 0.075)
        short = v["shorts"]
        P.tube(hip, knee, 0.088 * w, 0.092 * w, 0.064 * w, 0.064 * w, pants)
        P.tube(knee, ankle, 0.062 * w, 0.062 * w, 0.045, 0.045, skin if short else pants, sides=8)
        P.tube((ankle[0], ankle[1] - 0.05, 0.045), (ankle[0], ankle[1] + 0.17, 0.04), 0.05, 0.04, 0.05, 0.034, shoe, sides=8)
    # pelvis and torso
    if sit:
        P.tube((0, 0, 0.08), (0, 0, 0.26), 0.17 * w, 0.11 * w, 0.165 * w, 0.105 * w, pants)
        P.zoff = -0.70
    P.tube((0, 0, 0.84) if not sit else (0, 0, 0.98), (0, 0, 1.0), 0.17 * w, 0.11 * w, 0.165 * w, 0.105 * w, pants)
    P.tube((0, 0, 0.98), (0, 0, 1.42), 0.165 * w, 0.105 * w, 0.215 * w, 0.115 * w, shirt)
    P.tube((0, 0, 1.40), (0, 0, 1.55), 0.056, 0.056, 0.05, 0.05, skin, sides=8)
    # head
    P.ellipsoid((0, 0.01, 1.64), 0.088 * hs, 0.102 * hs, 0.112 * hs, skin)
    if v["hair_style"] == "short":
        P.ellipsoid((0, -0.012, 1.655), 0.094, 0.106, 0.108, hair)
    elif v["hair_style"] == "long":
        P.ellipsoid((0, -0.012, 1.655), 0.095, 0.108, 0.109, hair)
        P.tube((0, -0.07, 1.70), (0, -0.075, 1.36), 0.09, 0.035, 0.10, 0.04, hair, sides=8)
    if v["cap"]:
        c = srgb(v["cap"])
        P.tube((0, 0.0, 1.72), (0, 0.0, 1.78), 0.098, 0.105, 0.085, 0.09, c, sides=10)
        P.tube((0, 0.07, 1.725), (0, 0.17, 1.725), 0.085, 0.012, 0.085, 0.012, c, sides=8)
    # arms
    for side in (-1, 1):
        sh = Vector((side * 0.225 * w, 0.0, 1.37))
        up = (pose == "armBoth") or (pose == "armL" and side == -1)
        if up:
            el = sh + Vector((side * 0.11, 0.04, 0.27))
            wr = el + Vector((side * 0.05, 0.03, 0.25))
        elif walk:
            sw = -sgn * side * 0.17
            el = sh + Vector((side * 0.05, sw * 0.5, -0.27))
            wr = el + Vector((side * 0.025, sw, -0.25))
        else:
            el = sh + Vector((side * 0.06, 0.01, -0.28))
            wr = el + Vector((side * 0.03, 0.06, -0.25))
        if sit:
            el = sh + Vector((side * 0.07, 0.13, -0.24))
            wr = el + Vector((side * 0.02, 0.2, -0.1))
        sleeve = shirt if v["sleeves"] else skin
        P.tube(sh, el, 0.058, 0.058, 0.046, 0.046, shirt if v["sleeves"] or True else skin, sides=8)
        P.tube(el, wr, 0.046, 0.046, 0.036, 0.036, sleeve if v["sleeves"] == 2 else skin, sides=8)
        P.ellipsoid(wr + (wr - el).normalized() * 0.04, 0.04, 0.04, 0.05, skin, seg=6, rings=4)
    if v["bag"]:
        P.tube((0, -0.12, 1.02), (0, -0.12, 1.38), 0.12, 0.05, 0.13, 0.055, srgb(v["bag"]), sides=8)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return me


def make_variants(rng):
    variants = []
    for i in range(N_COLOUR_VARIANTS):
        v = dict(
            skin=SKINS[rng.choice(len(SKINS), p=[.3, .3, .2, .12, .08])],
            hair=HAIRS[rng.integers(len(HAIRS))],
            shirt=SHIRTS[(i * 5 + rng.integers(3)) % len(SHIRTS)],
            pants=PANTS[rng.integers(len(PANTS))],
            shoe=["#1d1d20", "#f4f4ee", "#5a4636", "#2b3a55"][rng.integers(4)],
            shorts=bool(rng.random() < 0.3),
            hair_style=["short", "short", "long", "none"][rng.integers(4)],
            cap=CAPS[rng.integers(len(CAPS))] if rng.random() < 0.22 else None,
            bag=SHIRTS[rng.integers(len(SHIRTS))] if rng.random() < 0.18 else None,
            sleeves=int(rng.choice([0, 1, 2], p=[.45, .35, .2])),
            width=float(rng.uniform(0.93, 1.14)),
        )
        if v["cap"]:
            v["hair_style"] = "short" if v["hair_style"] == "none" else v["hair_style"]
        variants.append(v)
    return variants


# ================================================================== crowd simulation (numpy only)
def poisson_slots(n, rect, d, rng, existing=None):
    (x0, y0), (x1, y1) = rect
    pts = [] if existing is None else [tuple(p) for p in existing]
    out = []
    cand = np.column_stack([rng.uniform(x0, x1, 200000), rng.uniform(y0, y1, 200000)])
    arr = np.array(pts) if pts else np.zeros((0, 2))
    for c in cand:
        if len(arr) and np.min(np.hypot(arr[:, 0] - c[0], arr[:, 1] - c[1])) < d:
            continue
        arr = np.vstack([arr, c])
        out.append(c)
        if len(out) >= n:
            break
    assert len(out) == n, f"could only place {len(out)} of {n}"
    return np.array(out)


def simulate(rng):
    T = np.arange(N_FRAMES) / FPS
    pen_rect = ((-8.6, -11.7), (8.6, -1.9))
    back_rect = ((-12.6, -25.6), (12.6, -12.4))
    pen_slots = poisson_slots(N_PEN_HOLD, pen_rect, 0.55, rng)
    back_slots = poisson_slots(N_BACK_CALM + N_MOVE_SIDE_TO_BACK + N_DISPERSE_BACK, back_rect, 0.85, rng)

    # who is in the pen when calm: biased to the front rail (high y)
    order = np.argsort(-(pen_slots[:, 1] + rng.normal(0, 3.0, len(pen_slots))))
    calm_idx = order[:N_PEN_CALM]
    incoming_idx = order[N_PEN_CALM:]
    rng.shuffle(incoming_idx)

    agents = []  # dict: kind, pos0, knots [(t,x,y)], idle (amp, ...)

    def new(kind, p0, pen_member=False):
        agents.append(dict(kind=kind, p0=np.array(p0, float), knots=[(0.0, float(p0[0]), float(p0[1]))], pen=pen_member))
        return agents[-1]

    def move(a, pts, t0, t_end_max, vmin=1.2, vmax=1.6):
        """walk polyline pts from the agent's current end position, starting at t0, arriving before t_end_max."""
        cur = np.array(a["knots"][-1][1:])
        path = [cur] + [np.array(p, float) for p in pts]
        length = sum(np.hypot(*(path[i + 1] - path[i])) for i in range(len(path) - 1))
        speed = max(rng.uniform(vmin, vmax), length / max(t_end_max - t0, 0.5))
        a["knots"].append((t0, cur[0], cur[1]))
        t = t0
        for i in range(len(path) - 1):
            t += np.hypot(*(path[i + 1] - path[i])) / speed
            a["knots"].append((t, path[i + 1][0], path[i + 1][1]))
        return t

    def start_time(lo, hi, length):
        return lo + rng.uniform(0, max(0.2, (hi - lo) - length / 1.4))

    def dist(p, q):
        return float(np.hypot(*(np.array(p) - np.array(q))))

    pen_hold_agents = []
    # pen calm
    for k in calm_idx:
        pen_hold_agents.append(new("pen_calm", pen_slots[k], True))
    # back area calm (some move to the pen during the surge)
    back_idx = np.arange(N_BACK_CALM)
    movers = set(rng.choice(N_BACK_CALM, N_MOVE_BACK_TO_PEN, replace=False).tolist())
    inc = list(incoming_idx)
    for i in back_idx:
        a = new("back_calm", back_slots[i])
        if i in movers:
            slot = pen_slots[inc.pop()]
            L = dist(a["p0"], slot)
            move(a, [slot], start_time(15, 29, L), 29.5)
            a["pen"] = True
            pen_hold_agents.append(a)
    # side people
    spare_back = list(range(N_BACK_CALM, len(back_slots)))
    rng.shuffle(spare_back)
    n_side_pen = N_MOVE_SIDE_TO_PEN
    n_side_back = N_MOVE_SIDE_TO_BACK
    for i in range(N_SIDE):
        side = 1 if i % 2 == 0 else -1
        p0 = (side * rng.uniform(14.5, 20.5), rng.uniform(-23.0, -3.0))
        a = new("side", p0)
        if i < n_side_pen:
            slot = pen_slots[inc.pop()]
            gate_out, gate_in = (side * 10.5, GATE_Y + rng.uniform(-1.2, 1.2)), (side * 8.2, GATE_Y + rng.uniform(-1.2, 1.2))
            L = dist(p0, gate_out) + dist(gate_out, gate_in) + dist(gate_in, slot)
            move(a, [gate_out, gate_in, slot], start_time(15, 29, L), 29.5)
            a["pen"] = True
            pen_hold_agents.append(a)
        elif i < n_side_pen + n_side_back:
            slot = back_slots[spare_back.pop()]
            L = dist(p0, slot)
            move(a, [slot], start_time(20, 48, L), 55.0)
    assert not inc
    # dispersal: a quarter of the pen walks out
    chosen = rng.choice(len(pen_hold_agents), N_DISPERSE_BAR + N_DISPERSE_BACK, replace=False)
    for j, ci in enumerate(chosen):
        a = pen_hold_agents[ci]
        cur = np.array(a["knots"][-1][1:])
        a["pen"] = False
        if j < N_DISPERSE_BAR:
            gate_in, gate_out = (8.2, GATE_Y + rng.uniform(-1.2, 1.2)), (10.5, GATE_Y + rng.uniform(-1.2, 1.2))
            dest = (rng.uniform(18.5, 21.5), rng.uniform(-10.5, -5.0))
            L = dist(cur, gate_in) + dist(gate_in, gate_out) + dist(gate_out, dest)
            move(a, [gate_in, gate_out, dest], start_time(60.5, 78.5, L), 78.8)
        else:
            slot = back_slots[spare_back.pop()]
            L = dist(cur, slot)
            move(a, [slot], start_time(60.5, 78.5, L), 78.8)
    n = len(agents)
    pos = np.zeros((N_FRAMES, n, 2))
    moving = np.zeros((N_FRAMES, n), bool)
    heading = np.zeros((N_FRAMES, n))
    for i, a in enumerate(agents):
        kt, kx, ky = (np.array(c) for c in zip(*a["knots"]))
        pos[:, i, 0] = np.interp(T, kt, kx)
        pos[:, i, 1] = np.interp(T, kt, ky)
    vel = np.gradient(pos, 1 / FPS, axis=0)
    speed = np.hypot(vel[..., 0], vel[..., 1])
    moving = speed > 0.45
    heading = np.arctan2(-vel[..., 0], vel[..., 1])
    # idle yaw / sway
    idle_yaw = rng.normal(0, 0.28, n)
    for i, a in enumerate(agents):
        if a["kind"] != "pen_calm" and a["kind"] != "back_calm" and rng.random() < 0.3:
            idle_yaw[i] = rng.uniform(-math.pi, math.pi)
        if a["kind"] == "back_calm" and rng.random() < 0.25:
            idle_yaw[i] = rng.uniform(-math.pi, math.pi)
    amp = rng.uniform(0.04, 0.09, n)
    drift = rng.uniform(0.05, 0.14, n)
    f1, f2 = rng.uniform(0.25, 0.7, n), rng.uniform(0.05, 0.12, n)
    ph = rng.uniform(0, 2 * math.pi, (n, 4))
    sway = np.zeros_like(pos)
    for i in range(n):
        sway[:, i, 0] = amp[i] * np.sin(2 * math.pi * f1[i] * T + ph[i, 0]) + drift[i] * np.sin(2 * math.pi * f2[i] * T + ph[i, 1])
        sway[:, i, 1] = amp[i] * 0.8 * np.sin(2 * math.pi * f1[i] * 0.83 * T + ph[i, 2]) + drift[i] * 0.8 * np.sin(2 * math.pi * f2[i] * 1.3 * T + ph[i, 3])
    still = (~moving).astype(float)
    # fade the sway in/out around walking so there are no jumps
    k = np.ones(8) / 8
    still_s = np.stack([np.convolve(still[:, i], k, mode="same") for i in range(n)], 1)
    pos = pos + sway * still_s[..., None]
    yaw = np.zeros((N_FRAMES, n))
    cur = idle_yaw.copy()
    for f in range(N_FRAMES):
        target = np.where(moving[f], heading[f], idle_yaw + 0.12 * np.sin(2 * math.pi * 0.2 * T[f] + ph[:, 0]))
        d = (target - cur + math.pi) % (2 * math.pi) - math.pi
        cur = cur + np.clip(d, -0.15, 0.15)
        yaw[f] = cur
    z = np.zeros((N_FRAMES, n))
    bob = rng.uniform(0.0, 0.035, n)
    for i, a in enumerate(agents):
        if a["pen"] or a["kind"] == "pen_calm":
            z[:, i] = bob[i] * np.abs(np.sin(2 * math.pi * rng.uniform(0.9, 1.1) * 1.0 * T + ph[i, 0]))
    z = np.where(moving, 0.025 * np.abs(np.sin(2 * math.pi * 2.0 * T[:, None] + ph[None, :, 1])), z)
    # arm state: 0 down, 1 left up, 2 both up, only when standing; more in the pen during the surge/hold
    arms = np.zeros((N_FRAMES, n), int)
    for i, a in enumerate(agents):
        t = 0.0
        while t < DURATION:
            dur = rng.uniform(2.0, 6.0)
            in_show = a["pen"] and 20 < t < 70
            p = 0.35 if in_show else 0.07
            st = 0
            if rng.random() < p:
                st = 1 if rng.random() < 0.6 else 2
            f0, f1_ = int(t * FPS), int(min(DURATION, t + dur) * FPS)
            arms[f0:f1_, i] = st
            t += dur
    pose = np.where(moving, 3 + ((np.arange(N_FRAMES)[:, None] // 7 + (ph[None, :, 2] > 3.14).astype(int)) % 2), arms)
    var = rng.integers(0, N_COLOUR_VARIANTS, n)
    scl = rng.uniform(0.93, 1.07, n)
    scl_w = rng.uniform(0.95, 1.06, n)
    return dict(pos=pos, yaw=yaw, z=z, pose=pose, var=var, scl=scl, scl_w=scl_w, n=n)


# ================================================================== scene
class Box:
    """collects boxes/prisms into one mesh with one material"""

    def __init__(self, name, mat):
        self.bm, self.name, self.mat = bmesh.new(), name, mat

    def box(self, c, s, rz=0.0):
        m = Matrix.Translation(Vector(c)) @ Matrix.Rotation(rz, 4, "Z") @ Matrix.Diagonal((s[0] / 2, s[1] / 2, s[2] / 2, 1.0))
        bmesh.ops.create_cube(self.bm, size=2.0, matrix=m)

    def pyramid(self, c, sx, sy, h, top=0.0):
        """hip roof: base sx*sy at z=c.z, apex/ridge at c.z+h"""
        bm = self.bm
        hx, hy = sx / 2, sy / 2
        b = [bm.verts.new((c[0] + a * hx, c[1] + bb * hy, c[2])) for a, bb in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        t = [bm.verts.new((c[0] + a * top, c[1] + bb * top, c[2] + h)) for a, bb in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        bm.faces.new(b[::-1])
        for i in range(4):
            j = (i + 1) % 4
            bm.faces.new([b[i], b[j], t[j], t[i]])
        bm.faces.new(t)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))

    def cone(self, c, r, h, seg=8, r2=0.0):
        bmesh.ops.create_cone(self.bm, cap_ends=True, segments=seg, radius1=r, radius2=r2, depth=h,
                              matrix=Matrix.Translation(Vector((c[0], c[1], c[2] + h / 2))))

    def finish(self):
        me = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(me)
        self.bm.free()
        ob = bpy.data.objects.new(self.name, me)
        ob.data.materials.append(self.mat)
        bpy.context.scene.collection.objects.link(ob)
        return ob


def make_mat(name, col, rough=0.85, metal=0.0, emit=None, emit_strength=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = srgb(col) if isinstance(col, str) else col
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = srgb(emit)
        b.inputs["Emission Strength"].default_value = emit_strength
    return m


def build_world(scene):
    # ---- world: daylight sky
    w = bpy.data.worlds.new("Sky")
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    sky = nt.nodes.new("ShaderNodeTexSky")
    try:
        sky.sun_elevation = math.radians(48)
        sky.sun_rotation = math.radians(150)
    except Exception:
        pass
    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.26
    # ---- sun
    sun = bpy.data.lights.new("Sun", "SUN")
    sun.energy = 2.1
    sun.angle = math.radians(1.5)
    sun.color = (1.0, 0.96, 0.9)
    so = bpy.data.objects.new("Sun", sun)
    scene.collection.objects.link(so)
    d = Vector((0.55, 0.35, -0.75))
    so.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()

    # ---- ground (sand/grass mix by noise)
    gm = bpy.data.materials.new("Ground")
    gm.use_nodes = True
    n = gm.node_tree.nodes
    b = next(x for x in n if x.type == "BSDF_PRINCIPLED")
    noise = n.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.35
    noise.inputs["Detail"].default_value = 6
    noise2 = n.new("ShaderNodeTexNoise")
    noise2.inputs["Scale"].default_value = 6.0
    ramp = n.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = srgb("#a68c58")
    ramp.color_ramp.elements[1].color = srgb("#7a8a42")
    ramp.color_ramp.elements[0].position = 0.4
    ramp.color_ramp.elements[1].position = 0.62
    mix = n.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["Factor"].default_value = 0.12
    mix.inputs[7].default_value = (0.55, 0.45, 0.3, 1.0)  # dust speckle B
    gm.node_tree.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    gm.node_tree.links.new(ramp.outputs["Color"], mix.inputs[6])
    gm.node_tree.links.new(noise2.outputs["Fac"], mix.inputs["Factor"])
    mix.inputs["Factor"].default_value = 0.1
    gm.node_tree.links.new(mix.outputs[2], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.95
    bpy.ops.mesh.primitive_plane_add(size=400, location=(0, 0, 0))
    g = bpy.context.active_object
    g.name = "Ground"
    g.data.materials.append(gm)

    M = lambda name, col, **kw: make_mat(name, col, **kw)
    # trampled festival floor (darker sand) under both areas, plus painted lines
    floor = Box("Floor", M("Trampled", "#97804f", rough=1.0))
    floor.box((0, -13.5, 0.012), (36, 30, 0.02))
    floor.finish()
    line = Box("Lines", M("Paint", "#f2f2ec", rough=0.7))
    for (x0, y0), (x1, y1) in zip(BACK, BACK[1:] + BACK[:1]):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        line.box((cx, cy, 0.03), (abs(x1 - x0) + 0.12 if y0 == y1 else 0.12, abs(y1 - y0) + 0.12 if x0 == x1 else 0.12, 0.02))
    line.box((0, -12.0, 0.035), (18, 0.14, 0.02))
    line.finish()

    # ---- stage
    deck = Box("StageDeck", M("Deck", "#2d2e33", rough=0.7))
    deck.box((0, 4.5, 0.7), (24, 9, 1.4))
    deck.box((0, 8.8, 4.2), (24, 0.4, 5.6))          # back wall
    deck.finish()
    fas = Box("StageFascia", M("Fascia", "#14141a", rough=0.5))
    fas.box((0, 0.05, 0.7), (24.1, 0.15, 1.45))
    for sx in (-13.5, 13.5):                           # speaker stacks
        fas.box((sx, 2.0, 1.6), (2.6, 1.6, 3.2))
        fas.box((sx, 2.0, 4.3), (2.4, 1.4, 2.2))
    fas.finish()
    truss = Box("Truss", M("Truss", "#9a9da3", rough=0.45, metal=0.8))
    for sx in (-11.6, 11.6):
        for sy in (0.4, 8.4):
            truss.box((sx, sy, 3.9), (0.5, 0.5, 7.0))
    truss.box((0, 0.4, 7.0), (24, 0.6, 0.5))
    truss.box((0, 4.5, 7.0), (24, 0.6, 0.5))
    truss.box((0, 8.4, 7.0), (24, 0.6, 0.5))
    truss.box((0, 4.5, 7.6), (25, 10.4, 0.35))         # roof
    truss.finish()
    screen = Box("LedScreen", make_mat("Led", "#222233", rough=0.4, emit="#6a5cff", emit_strength=2.2))
    screen.box((0, 8.4, 4.4), (14, 0.2, 4.6))
    screen.finish()
    lights = Box("StageLights", make_mat("LightsA", "#fff4d8", emit="#fff1c8", emit_strength=25.0))
    for i in range(9):
        lights.box((-9 + i * 2.25, 0.2, 6.55), (0.45, 0.45, 0.45))
    lights.finish()
    lights2 = Box("StageLights2", make_mat("LightsB", "#ff5aa8", emit="#ff2a8a", emit_strength=18.0))
    for i in range(5):
        lights2.box((-8 + i * 4, 4.5, 6.55), (0.4, 0.4, 0.4))
    lights2.finish()

    # ---- barriers: pen front + sides (gates at the rear of the sides), silver panels
    bar = Box("Barriers", M("Barrier", "#b8bcc2", rough=0.4, metal=0.7))

    def barrier_run(p0, p1):
        p0, p1 = np.array(p0, float), np.array(p1, float)
        L = np.hypot(*(p1 - p0))
        n = max(1, int(round(L / 2.5)))
        ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
        for i in range(n):
            a = p0 + (p1 - p0) * (i + 0.5) / n
            ln = L / n
            for zz in (0.35, 0.62, 0.95):
                bar.box((a[0], a[1], zz), (ln, 0.05, 0.06), rz=ang)
            for e in (0, 1):
                q = p0 + (p1 - p0) * (i + e) / n
                bar.box((q[0], q[1], 0.55), (0.07, 0.07, 1.1))
                bar.box((q[0], q[1], 0.03), (0.2, 0.7, 0.05), rz=ang + math.pi / 2)

    barrier_run((-9.0, -0.8), (9.0, -0.8))
    barrier_run((-9.1, -0.8), (-9.1, -7.7))
    barrier_run((9.1, -0.8), (9.1, -7.7))
    barrier_run((-9.1, -12.3), (-9.1, -12.0))
    bar.finish()
    # photo pit / FOH tower
    # ---- tents and bars at the sides
    white = Box("TentWhite", M("TentWhite", "#efefea", rough=0.9))
    red = Box("TentRed", M("TentRed", "#c23b2e", rough=0.9))
    blue = Box("TentBlue", M("TentBlue", "#2d5fa8", rough=0.9))
    wood = Box("Wood", M("Wood", "#6b4a2e"))
    pole = Box("Poles", M("Pole", "#c9ccd1", metal=0.6, rough=0.4))
    def tent(builder, cx, cy, sx, sy, h=2.6):
        for dx in (-1, 1):
            for dy in (-1, 1):
                pole.box((cx + dx * sx / 2, cy + dy * sy / 2, h / 2), (0.12, 0.12, h))
        builder.pyramid((cx, cy, h), sx + 0.6, sy + 0.6, 1.5, top=0.25)
    tent(red, 26.5, -8.0, 7, 9)
    wood.box((22.4, -8.0, 0.55), (0.8, 8, 1.1))      # bar counter facing the field
    tent(white, 27.0, -19.0, 7, 7)
    tent(blue, -26.5, -9.0, 7, 9)
    tent(white, -27.0, -20.0, 7, 6)
    wood.box((-22.4, -9.0, 0.55), (0.8, 7, 1.1))
    tent(red, 30.0, 3.0, 6, 6)
    tent(blue, -30.0, 4.0, 6, 6)
    for b_ in (white, red, blue, wood, pole):
        b_.finish()
    # food trucks
    truck = Box("Trucks", M("TruckA", "#e6b93a"))
    truck.box((22.0, 6.0, 1.4), (6.5, 2.8, 2.8))
    truck.finish()
    truck2 = Box("Trucks2", M("TruckB", "#3a9d8f"))
    truck2.box((-22.0, 6.5, 1.4), (6.5, 2.8, 2.8))
    truck2.finish()
    # flags (plain coloured) on poles at the pen corners
    flag = Box("Flags", M("Flag", "#e84a5f", rough=0.7))
    fpole = Box("FlagPoles", M("FlagPole", "#d7d9dd", metal=0.5))
    for x in (-14, 14):
        fpole.box((x, 2.0, 3.5), (0.1, 0.1, 7.0))
        flag.box((x + 0.8, 2.0, 6.3), (1.6, 0.04, 0.9))
    flag.finish(); fpole.finish()
    # trees behind the stage and far sides
    rng = np.random.default_rng(3)
    trunk = Box("Trunks", M("Trunk", "#5a4028"))
    leaf = Box("Leaves", M("Leaf", "#4e7d3a", rough=0.9))
    for i in range(46):
        x = rng.uniform(-70, 70)
        y = rng.uniform(22, 45)
        if abs(x) < 14 and y < 24:
            continue
        h = rng.uniform(5, 9)
        trunk.cone((x, y, 0), 0.25, h * 0.45, seg=6, r2=0.18)
        leaf.cone((x, y, h * 0.3), rng.uniform(1.8, 2.8), h * 0.8, seg=7, r2=0.1)
    trunk.finish(); leaf.finish()


def build_camera(scene):
    cd = bpy.data.cameras.new("Cam")
    cd.lens = CAM_LENS
    cd.sensor_width = 36
    cd.clip_end = 400
    co = bpy.data.objects.new("Cam", cd)
    scene.collection.objects.link(co)
    co.location = CAM_LOC
    co.rotation_euler = (math.radians(90 - CAM_PITCH_DEG), 0, 0)
    scene.camera = co
    return co


def projector(scene, cam):
    """numpy function: world (n,3) -> (u,v in 0..1 with v down, depth)"""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    P = np.array(cam.calc_matrix_camera(depsgraph, x=scene.render.resolution_x, y=scene.render.resolution_y,
                                        scale_x=1.0, scale_y=1.0))
    V = np.array(cam.matrix_world.inverted())
    M = P @ V

    def proj(pts):
        pts = np.asarray(pts, float)
        h = np.column_stack([pts, np.ones(len(pts))]) @ M.T
        w = h[:, 3]
        u = (h[:, 0] / w) * 0.5 + 0.5
        v = 1.0 - ((h[:, 1] / w) * 0.5 + 0.5)
        return u, v, w
    return proj


def setup_render(scene, W, H):
    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, 100
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            r.engine = eng
            break
        except TypeError:
            continue
    e = scene.eevee
    for attr, val in (("taa_render_samples", 16), ("use_raytracing", False), ("use_shadows", True),
                      ("use_gtao", True), ("gtao_distance", 0.6), ("shadow_ray_count", 2), ("shadow_step_count", 6)):
        try:
            setattr(e, attr, val)
        except Exception:
            pass
    try:
        scene.view_settings.view_transform = "Standard"
        scene.view_settings.look = "None"
    except Exception:
        pass
    r.image_settings.file_format = "JPEG"
    r.image_settings.quality = 94
    r.use_stamp = False   # label is burned in by ffmpeg drawtext at encode time
    for a in ("use_stamp_date", "use_stamp_time", "use_stamp_render_time", "use_stamp_frame", "use_stamp_frame_range",
              "use_stamp_memory", "use_stamp_hostname", "use_stamp_camera", "use_stamp_lens", "use_stamp_scene",
              "use_stamp_marker", "use_stamp_filename", "use_stamp_sequencer_strip", "use_stamp_labels"):
        try:
            setattr(r, a, False)
        except Exception:
            pass
    r.stamp_font_size = max(14, int(H / 48))
    r.stamp_foreground = (1, 1, 1, 1)
    r.stamp_background = (0, 0, 0, 0.55)


FFMPEG_LABEL = (f"drawtext=fontfile='C\\:/Windows/Fonts/arial.ttf':text='{LABEL}':fontcolor=white:fontsize=h/20.5:box=1:"
                "boxcolor=black@0.65:boxborderw=h/150:x=h/60:y=h-th-h/60")
# post effects for the festival look: slight lens softness, grain, vignette, desaturated teal-grey grade; label last (sharp)
FFMPEG_POST = ("gblur=sigma=0.7,noise=alls=6:allf=t+u:all_seed=7,vignette=angle=PI/5,eq=saturation=0.82:contrast=1.05:brightness=-0.015,"
               "colorbalance=rs=-0.03:bs=0.05:rm=-0.03:bm=0.04:rh=-0.02:bh=0.03")


def vf_for(look):
    return (FFMPEG_POST + "," if look == "festival" else "") + FFMPEG_LABEL


def encode(root, look="clean", name=None):
    """frames/NNNN.jpg -> mp4 (h264, yuv420p), label burned into the bottom-left corner (festival: plus post effects, ~8 Mbps)."""
    import shutil
    import subprocess
    ff = shutil.which("ffmpeg") or "ffmpeg"
    mp4 = (root.parent if look == "festival" else root) / (name or ("crowd_festival_80s.mp4" if look == "festival" else "crowd_clean_80s.mp4"))
    rate = ["-b:v", "24M", "-maxrate", "30M", "-bufsize", "48M"] if look == "festival" else ["-crf", "17"]   # festival: 4K, ~8 Mbps per 1080p-equivalent x3
    cmd = [ff, "-y", "-framerate", str(FPS), "-i", str(root / "frames" / "%04d.jpg"), "-vf", vf_for(look), "-c:v", "libx264",
           "-preset", "medium", *rate, "-pix_fmt", "yuv420p", "-r", str(FPS), str(mp4)]
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)
    print("ENCODED", mp4, mp4.stat().st_size // 1024, "KB")


def post_still(src, dst, look):
    import shutil
    import subprocess
    subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-y", "-i", str(src), "-vf", vf_for(look), "-q:v", "4", str(dst)], check=True)


def main():
    global CAM_LOC, CAM_PITCH_DEG, BACK
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="full", choices=["full", "test"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--end", type=int, default=N_FRAMES)
    ap.add_argument("--no-render", action="store_true", help="only write truth.csv and areas.json")
    ap.add_argument("--encode-only", action="store_true")
    ap.add_argument("--look", default="clean", choices=["clean", "festival"])
    ap.add_argument("--post", nargs=2, metavar=("SRC", "DST"), help="apply the look's post effects + label to one still and exit")
    ap.add_argument("--no-encode", action="store_true")
    ap.add_argument("--empty", action="store_true", help="render ONE frame of the scene with no people at all (-> <out>/../festival_empty.png)")
    ap.add_argument("--cam", default=None, help="festival look only: x,y,z,pitch_deg,back_y0 override, e.g. 0,-46,28,40,-31")
    a = ap.parse_args(argv)
    root = Path(a.out).resolve()
    root.mkdir(parents=True, exist_ok=True)
    if a.post:
        post_still(a.post[0], a.post[1], a.look)
        return
    if a.encode_only:
        encode(root, a.look)
        return
    festival = a.look == "festival"
    if festival:
        exec(compile((Path(sys.argv[sys.argv.index("-P") + 1] if "-P" in sys.argv else __file__).resolve().parent / "look_festival.py").read_text(encoding="utf8"),
                     "look_festival.py", "exec"), globals())
        apply_festival()
        if a.cam:
            cx, cy, cz, cp, by0 = (float(t) for t in a.cam.split(","))
            CAM_LOC, CAM_PITCH_DEG = (cx, cy, cz), cp
            BACK = [(-16.0, by0), (16.0, by0), (16.0, -14.0), (-16.0, -14.0)]
    out = root / "test" if a.mode == "test" else root
    frames = root / "test" if a.mode == "test" else root / "frames"
    out.mkdir(parents=True, exist_ok=True)
    frames.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    rng = np.random.default_rng(SEED)
    setup_render(scene, a.width, a.height)
    if festival:
        for vt in ("AgX", "Filmic"):
            try:
                scene.view_settings.view_transform = vt
                scene.view_settings.look = "None"
                break
            except Exception:
                continue
    (build_world_festival if festival else build_world)(scene)
    cam = build_camera(scene)
    bpy.context.view_layer.update()
    proj = projector(scene, cam)

    # areas projected to the image: feet on the ground, and at mid-body height (0.9 m) where a detector box centre lies
    areas = {}
    for key, poly in (("front", PEN), ("back", BACK)):
        g = np.array([(x, y, 0.0) for x, y in poly])
        m = np.array([(x, y, 0.9) for x, y in poly])
        ug, vg, _ = proj(g)
        um, vm, _ = proj(m)
        areas[key] = {"ground_poly_world_m": [list(p) for p in poly],
                      "ground": [[round(float(u), 4), round(float(v), 4)] for u, v in zip(ug, vg)],
                      "body": [[round(float(u), 4), round(float(v), 4)] for u, v in zip(um, vm)]}
    (out / "areas.json").write_text(json.dumps(areas, indent=1))
    print("areas", json.dumps({k: v["ground"] for k, v in areas.items()}))

    # people meshes (shared) and objects
    vrng = np.random.default_rng(SEED + 1)
    variants = make_variants_festival(vrng) if festival else make_variants(vrng)
    pm = make_mat("Person", (1, 1, 1, 1), rough=0.8)
    nt = pm.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    ca = nt.nodes.new("ShaderNodeVertexColor")
    ca.layer_name = "Col"
    nt.links.new(ca.outputs["Color"], bsdf.inputs["Base Color"])
    if festival:
        add_ao(pm, 0.7)
    meshes = {}
    for vi, v in enumerate(variants):
        for p in POSES:
            me = build_person_mesh(f"P{vi}_{p}", v, p)
            me.materials.append(pm)
            meshes[(vi, p)] = me

    if a.mode == "test":
        trng = np.random.default_rng(11)
        # about 60 people at different distances, spaced out so occlusion is not what is being measured
        pts = poisson_slots(60, ((-15.0, -26.0), (15.0, -1.5)), 2.4, trng)
        n = len(pts)
        yaw = trng.normal(0, 0.4, n)
        var = trng.integers(0, N_COLOUR_VARIANTS, n)
        poses = trng.choice([0, 0, 0, 1, 2], n)
        objs = []
        for i in range(n):
            ob = bpy.data.objects.new(f"person{i}", meshes[(int(var[i]), POSES[poses[i]])])
            scene.collection.objects.link(ob)
            ob.location = (pts[i, 0], pts[i, 1], 0)
            ob.rotation_euler = (0, 0, yaw[i])
            s = trng.uniform(0.95, 1.05)
            ob.scale = (s, s, s)
            objs.append(ob)
        scene.render.filepath = str(frames / "test_frame.jpg")
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        print("TEST RENDER SECONDS", round(time.time() - t0, 2))
        # true boxes: head top 1.78 m, feet 0, half width 0.25 m
        boxes = []
        for i in range(n):
            ob = objs[i]
            s = ob.scale[0]
            ring = []
            for dx in (-0.28, 0.28):
                for dz in (0.0, 1.78 * s):
                    ring.append((pts[i, 0] + dx, pts[i, 1], dz))
            u, v, _ = proj(np.array(ring))
            boxes.append([float(u.min()), float(v.min()), float(u.max()), float(v.max())])
        (out / "boxes.json").write_text(json.dumps(boxes))
        return

    if a.empty:   # same camera, light and post effects, nobody in the picture
        scene.render.filepath = str(frames / "empty.jpg")
        bpy.ops.render.render(write_still=True)
        post_still(frames / "empty.jpg", root.parent / "festival_empty.png", a.look)
        print("EMPTY FRAME", root.parent / "festival_empty.png")
        return
    sim = (simulate_festival if festival else simulate)(rng)
    n = sim["n"]
    if festival and not a.empty:
        place_stage_people(scene, meshes, N_FEST_VARIANTS)
        place_extras(scene, meshes)
    objs = []
    for i in range(n):
        ob = bpy.data.objects.new(f"person{i}", meshes[(int(sim["var"][i]), "stand")])
        scene.collection.objects.link(ob)
        objs.append(ob)

    # ground truth for every frame
    def shoelace(poly):
        x, y = np.array(poly).T
        return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))
    area_pen, area_back = shoelace(PEN), shoelace(BACK)
    rows = []
    for f in range(N_FRAMES):
        p = sim["pos"][f]
        fr = int(in_poly(p, PEN).sum())
        bk = int(in_poly(p, BACK).sum())
        u, v, w = proj(np.column_stack([p, np.zeros(n)]))
        vis = int(((u >= 0) & (u <= 1) & (v >= 0) & (v <= 1) & (w > 0)).sum())
        rows.append((f, round(f / FPS, 4), fr, bk, vis, round(fr / area_pen, 4), round(bk / area_back, 4)))
    with open(out / "truth.csv", "w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["frame", "time_s", "front_count", "back_count", "total_visible", "front_per_m2", "back_per_m2"])
        wr.writerows(rows)
    np.save(out / "feet.npy", sim["pos"].astype(np.float32))
    print("truth written; front calm/hold/end:", rows[100][2], rows[700][2], rows[-1][2], "back", rows[100][3], rows[700][3], rows[-1][3])
    if a.no_render:
        return

    times = []
    for f in range(a.start, a.end):
        for i, ob in enumerate(objs):
            ob.location = (sim["pos"][f, i, 0], sim["pos"][f, i, 1], sim["z"][f, i])
            ob.rotation_euler = (0, 0, sim["yaw"][f, i])
            s = sim["scl"][f, i] if False else sim["scl"][i]
            ob.scale = (s * sim["scl_w"][i], s * sim["scl_w"][i], s)
            me = meshes[(int(sim["var"][i]), POSES[int(sim["pose"][f, i])])]
            if ob.data is not me:
                ob.data = me
        scene.render.filepath = str(frames / f"{f:04d}.jpg")
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        times.append(time.time() - t0)
        if f % 25 == 0:
            print(f"frame {f} {times[-1]:.2f}s  mean {np.mean(times):.2f}s", flush=True)
    print("RENDER DONE mean s/frame", round(float(np.mean(times)), 3), "total s", round(float(np.sum(times)), 1))
    if a.start == 0 and a.end == N_FRAMES and not a.no_encode:
        encode(root, a.look)


main()
