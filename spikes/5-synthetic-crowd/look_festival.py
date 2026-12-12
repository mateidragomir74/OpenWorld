"""The 'festival' look for make_scene.py (exec'd into its namespace, so it shares Box, make_mat, srgb, in_poly, ...).
Same truth logic as the clean look (feet inside a ground polygon, per frame); different geometry, crowd, materials, light.
Everything here is procedural. No text, logos or flags anywhere."""

PALETTE_SHIRT = [("#16161a", .20), ("#6e1f24", .10), ("#f1efe8", .10), ("#8a8d92", .10), ("#3f5f86", .09), ("#5a5f4a", .05),
                 ("#2b3550", .06), ("#7a2a2a", .06), ("#b8a98c", .05), ("#4a6e70", .04), ("#a33b30", .04), ("#d4a92e", .03),
                 ("#3c8f4f", .02), ("#d9642b", .02), ("#c4c6c9", .04)]
PALETTE_PANTS = [("#18181b", .30), ("#3f5a82", .25), ("#44464c", .12), ("#8a7a5c", .10), ("#222a40", .10), ("#5a4636", .08), ("#9aa0a6", .05)]
PALETTE_SKIN = [("#f0c8a0", .08), ("#d9a577", .14), ("#b9794e", .20), ("#8a5634", .24), ("#5f3a24", .22), ("#40271a", .12)]
PALETTE_HAIR = [("#15100c", .60), ("#2a1a10", .20), ("#4a3020", .08), ("#9a9a98", .05), ("#8a6a3a", .04), ("#7a3a1c", .03)]
N_FEST_VARIANTS = 48


def _pick(rng, pal):
    cols, w = zip(*pal)
    w = np.array(w) / sum(w)
    return cols[rng.choice(len(cols), p=w)]


def apply_festival():
    global PEN, BACK, CAM_LOC, CAM_PITCH_DEG, CAM_LENS
    global N_PEN_CALM, N_PEN_HOLD, N_BACK_CALM, N_MOVE_BACK_TO_PEN, N_MOVE_SIDE_TO_PEN, N_MOVE_SIDE_TO_BACK, N_SIDE
    global N_DISPERSE_BAR, N_DISPERSE_BACK, N_COLOUR_VARIANTS
    PEN = [(-8.0, -14.0), (8.0, -14.0), (8.0, -1.0), (-8.0, -1.0)]
    BACK = [(-16.0, -34.0), (16.0, -34.0), (16.0, -14.0), (-16.0, -14.0)]
    CAM_LOC = (0.0, -50.0, 22.0)
    CAM_PITCH_DEG = 35.0
    CAM_LENS = 24.0
    N_PEN_CALM, N_PEN_HOLD = 224, 560
    N_BACK_CALM = 610
    N_MOVE_BACK_TO_PEN, N_MOVE_SIDE_TO_PEN, N_MOVE_SIDE_TO_BACK = 170, 166, 40
    N_SIDE = 236
    N_DISPERSE_BAR, N_DISPERSE_BACK = 90, 50
    N_COLOUR_VARIANTS = N_FEST_VARIANTS + 2


def make_variants_festival(rng):
    out = []
    for i in range(N_FEST_VARIANTS):
        hs = _pick(rng, PALETTE_HAIR)
        v = dict(skin=_pick(rng, PALETTE_SKIN), hair=hs, shirt=_pick(rng, PALETTE_SHIRT), pants=_pick(rng, PALETTE_PANTS),
                 shoe=["#1d1d20", "#e8e8e4", "#5a4636", "#2b3a55", "#1d1d20"][rng.integers(5)],
                 shorts=bool(rng.random() < 0.18), hair_style=["short", "short", "short", "long", "none"][rng.integers(5)],
                 cap=_pick(rng, [("#16161a", .3), ("#f1efe8", .2), ("#6e1f24", .2), ("#3f5f86", .2), ("#d4a92e", .1)]) if rng.random() < 0.08 else None,
                 bag=_pick(rng, PALETTE_SHIRT) if rng.random() < 0.12 else None,
                 sleeves=int(rng.choice([0, 1, 2], p=[.35, .35, .3])), width=float(rng.uniform(0.9, 1.2)),
                 head=float(rng.uniform(0.9, 1.0)))
        if v["cap"] and v["hair_style"] == "none":
            v["hair_style"] = "short"
        out.append(v)
    for k in range(2):  # stewards in hi-vis vests
        out.append(dict(skin=_pick(rng, PALETTE_SKIN), hair="#15100c", shirt="#c4d818", pants="#18181b", shoe="#1d1d20", shorts=False,
                        hair_style="short", cap=None, bag=None, sleeves=1, width=1.05, head=0.95))
    return out


# ------------------------------------------------------------------ slots
def relax(pts, d, rect, iters, excl=()):
    (x0, y0), (x1, y1) = rect
    pts = pts.copy()
    for _ in range(iters):
        diff = pts[:, None, :] - pts[None, :, :]
        dist = np.hypot(diff[..., 0], diff[..., 1]) + np.eye(len(pts)) * 1e9
        over = np.clip(d - dist, 0, None)
        if over.max() < 0.02:
            break
        push = diff / (dist[..., None] + 1e-9) * (over[..., None] * 0.5)
        pts += push.sum(1) * 0.8
        pts[:, 0] = np.clip(pts[:, 0], x0, x1)
        pts[:, 1] = np.clip(pts[:, 1], y0, y1)
        for (ex0, ey0), (ex1, ey1) in excl:
            inside = (pts[:, 0] > ex0) & (pts[:, 0] < ex1) & (pts[:, 1] > ey0) & (pts[:, 1] < ey1)
            if inside.any():
                q = pts[inside]
                dl, dr, db, dt = q[:, 0] - ex0, ex1 - q[:, 0], q[:, 1] - ey0, ey1 - q[:, 1]
                m = np.argmin(np.stack([dl, dr, db, dt], 1), 1)
                q[m == 0, 0] = ex0 - 0.01; q[m == 1, 0] = ex1 + 0.01; q[m == 2, 1] = ey0 - 0.01; q[m == 3, 1] = ey1 + 0.01
                pts[inside] = q
    return pts


def packed_slots(n, rect, d, rng):
    (x0, y0), (x1, y1) = rect
    x = rng.uniform(x0, x1, n)
    y = y1 - (y1 - y0) * rng.beta(1.0, 1.35, n)       # denser towards the stage
    return relax(np.column_stack([x, y]), d, rect, 400)


def clumped_slots(n, rect, d, rng, excl=()):
    (x0, y0), (x1, y1) = rect
    nc = 34
    cx = rng.uniform(x0, x1, nc)
    cy = y1 - (y1 - y0) * rng.beta(1.0, 1.7, nc)
    sig = np.where(rng.random(nc) < 0.45, rng.uniform(0.5, 0.9, nc), rng.uniform(1.6, 4.2, nc))
    w = sig ** 2 * rng.uniform(0.6, 1.4, nc)
    w /= w.sum()
    pts = np.zeros((n, 2))
    grp = np.full(n, -1)
    for i in range(n):
        u = rng.random()
        if u < 0.60:
            c = rng.choice(nc, p=w)
            pts[i] = (cx[c] + rng.normal(0, sig[c]), cy[c] + rng.normal(0, sig[c]))
            grp[i] = c
        elif u < 0.82:   # rows along the barriers (left, right, bottom)
            side = rng.integers(3)
            if side == 0:
                pts[i] = (x0 + rng.uniform(0, 1.0), rng.uniform(y0, y1))
            elif side == 1:
                pts[i] = (x1 - rng.uniform(0, 1.0), rng.uniform(y0, y1))
            else:
                pts[i] = (rng.uniform(x0, x1), y0 + rng.uniform(0, 1.0))
        else:
            pts[i] = (rng.uniform(x0, x1), rng.uniform(y0, y1))
    pts[:, 0] = np.clip(pts[:, 0], x0, x1)
    pts[:, 1] = np.clip(pts[:, 1], y0, y1)
    return relax(pts, d, rect, 250, excl), grp


FOH_RECT = ((-17.0, -23.0), (-10.5, -16.5))     # sound-desk tent inside the back area: nobody stands there


def simulate_festival(rng):
    T = np.arange(N_FRAMES) / FPS
    pen_rect = ((-7.65, -13.65), (7.65, -1.75))
    back_rect = ((-15.6, BACK[0][1] + 0.4), (15.6, -14.5))
    pen_slots = packed_slots(N_PEN_HOLD, pen_rect, 0.46, rng)
    n_back = N_BACK_CALM + N_MOVE_SIDE_TO_BACK + N_DISPERSE_BACK
    back_slots, back_grp = clumped_slots(n_back, back_rect, 0.55, rng, [FOH_RECT])
    order = np.argsort(-(pen_slots[:, 1] + rng.normal(0, 3.5, len(pen_slots))))
    calm_idx, incoming_idx = order[:N_PEN_CALM], order[N_PEN_CALM:]
    incoming_idx = list(rng.permutation(incoming_idx))
    agents = []

    def new(kind, p0, pen_member=False, **kw):
        agents.append(dict(kind=kind, p0=np.array(p0, float), knots=[(0.0, float(p0[0]), float(p0[1]))], pen=pen_member, **kw))
        return agents[-1]

    def move(a, pts, t0, t_end_max, vmin=1.2, vmax=1.6):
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
    for k in calm_idx:
        pen_hold_agents.append(new("pen_calm", pen_slots[k], True))
    # back area calm: sitters at the far back, movers from the pen-side half
    back_idx = list(range(N_BACK_CALM))
    by_y = sorted(back_idx, key=lambda i: back_slots[i, 1])
    sitters = set(i for i in by_y[:130] if back_slots[i, 1] < BACK[0][1] + 4.5)
    cand = [i for i in back_idx if i not in sitters]
    wts = np.array([1.0 + 0.12 * (back_slots[i, 1] + 34) for i in cand])
    movers = set(int(i) for i in rng.choice(cand, N_MOVE_BACK_TO_PEN, replace=False, p=wts / wts.sum()))
    for i in back_idx:
        a = new("back_calm", back_slots[i], sit=(i in sitters), grp=int(back_grp[i]))
        if i in movers:
            slot = pen_slots[incoming_idx.pop()]
            gx = rng.uniform(-3.5, 3.5)
            way = [(gx, -15.4), (gx, -12.8), slot]
            L = dist(a["p0"], way[0]) + dist(way[0], way[1]) + dist(way[1], slot)
            move(a, way, start_time(15, 29, L), 29.5)
            a["pen"] = True
            pen_hold_agents.append(a)
    spare_back = list(range(N_BACK_CALM, n_back))
    rng.shuffle(spare_back)
    for i in range(N_SIDE):
        side = 1 if i % 2 == 0 else -1
        p0 = (side * rng.uniform(18.0, 24.5), rng.uniform(-27.0, -3.0))
        a = new("side", p0)
        if i < N_MOVE_SIDE_TO_PEN:
            slot = pen_slots[incoming_idx.pop()]
            go, gi = (side * 10.5, -10.0 + rng.uniform(-1.8, 1.8)), (side * 8.8, -10.0 + rng.uniform(-1.8, 1.8))
            L = dist(p0, go) + dist(go, gi) + dist(gi, slot)
            move(a, [go, gi, slot], start_time(15, 29, L), 29.5)
            a["pen"] = True
            pen_hold_agents.append(a)
        elif i < N_MOVE_SIDE_TO_PEN + N_MOVE_SIDE_TO_BACK:
            slot = back_slots[spare_back.pop()]
            gate = (side * 16.8, rng.uniform(-25.5, -22.5))
            L = dist(p0, gate) + dist(gate, slot)
            move(a, [gate, (side * 15.0, gate[1]), slot], start_time(20, 48, L), 55.0)
    assert not incoming_idx
    # stewards at the pen side barriers (outside both areas), a queue at a bar, walkers along the sides
    for j in range(8):
        side = 1 if j % 2 == 0 else -1
        new("steward", (side * rng.uniform(8.9, 9.4), -2.5 - 3.1 * (j // 2) - rng.uniform(0, 0.8)), steward=True)
    for j in range(20):
        new("queue", (19.3 + rng.uniform(-0.25, 0.25), -15.0 - 0.72 * j + rng.uniform(-0.1, 0.1)))
    for j in range(26):
        side = 1 if j % 2 == 0 else -1
        a = new("walker", (side * rng.uniform(19.0, 27.0), rng.uniform(-30.0, 14.0)), walker=True)
        y_far, y_near = rng.uniform(10.0, 22.0), rng.uniform(-31.0, -20.0)
        x = a["p0"][0]
        d = 1 if rng.random() < 0.5 else -1
        pts, cur_y = [], a["p0"][1]
        for leg in range(4):
            tgt = y_far if d > 0 else y_near
            pts.append((x + rng.uniform(-1.5, 1.5), tgt))
            d = -d
        move(a, pts, 0.0, 1e9, vmin=0.9, vmax=1.5)
    # dispersal: a quarter of the pen walks out
    chosen = rng.choice(len(pen_hold_agents), N_DISPERSE_BAR + N_DISPERSE_BACK, replace=False)
    for j, ci in enumerate(chosen):
        a = pen_hold_agents[ci]
        cur = np.array(a["knots"][-1][1:])
        a["pen"] = False
        if j < N_DISPERSE_BAR:
            gi, go = (8.8, -10.0 + rng.uniform(-1.8, 1.8)), (10.5, -10.0 + rng.uniform(-1.8, 1.8))
            dest = (rng.uniform(18.5, 21.5), rng.uniform(-10.5, -4.5))
            L = dist(cur, gi) + dist(gi, go) + dist(go, dest)
            move(a, [gi, go, dest], start_time(60.5, 78.5, L), 78.8)
        else:
            slot = back_slots[spare_back.pop()]
            gx = rng.uniform(-3.5, 3.5)
            way = [(gx, -12.8), (gx, -15.4), slot]
            L = dist(cur, way[0]) + dist(way[0], way[1]) + dist(way[1], slot)
            move(a, way, start_time(60.5, 78.5, L), 78.8)
    n = len(agents)
    pos = np.zeros((N_FRAMES, n, 2))
    for i, a in enumerate(agents):
        kt, kx, ky = (np.array(c) for c in zip(*a["knots"]))
        pos[:, i, 0] = np.interp(T, kt, kx)
        pos[:, i, 1] = np.interp(T, kt, ky)
    vel = np.gradient(pos, 1 / FPS, axis=0)
    speed = np.hypot(vel[..., 0], vel[..., 1])
    moving = speed > 0.45
    heading = np.arctan2(-vel[..., 0], vel[..., 1])
    idle_yaw = rng.normal(0, 0.35, n)
    for i, a in enumerate(agents):
        if a["kind"] == "queue":
            idle_yaw[i] = -math.pi / 2 + rng.normal(0, 0.15)
        elif a["kind"] == "steward":
            idle_yaw[i] = (-math.pi / 2 if a["p0"][0] > 0 else math.pi / 2) + rng.normal(0, 0.3)   # facing the crowd
        elif a["kind"] in ("back_calm", "side") and rng.random() < (0.45 if a["kind"] == "back_calm" else 0.8):
            idle_yaw[i] = rng.uniform(-math.pi, math.pi)
    amp = rng.uniform(0.03, 0.08, n)
    drift = rng.uniform(0.04, 0.12, n)
    f1, f2 = rng.uniform(0.25, 0.7, n), rng.uniform(0.05, 0.12, n)
    ph = rng.uniform(0, 2 * math.pi, (n, 4))
    sway = np.zeros_like(pos)
    for i in range(n):
        sway[:, i, 0] = amp[i] * np.sin(2 * math.pi * f1[i] * T + ph[i, 0]) + drift[i] * np.sin(2 * math.pi * f2[i] * T + ph[i, 1])
        sway[:, i, 1] = amp[i] * 0.8 * np.sin(2 * math.pi * f1[i] * 0.83 * T + ph[i, 2]) + drift[i] * 0.8 * np.sin(2 * math.pi * f2[i] * 1.3 * T + ph[i, 3])
    still = (~moving).astype(float)
    k = np.ones(8) / 8
    still_s = np.stack([np.convolve(still[:, i], k, mode="same") for i in range(n)], 1)
    for i, a in enumerate(agents):   # sitters and stewards hardly move; pen people in the hold shuffle a bit more
        if a.get("sit") or a["kind"] == "steward":
            still_s[:, i] *= 0.25
    pos = pos + sway * still_s[..., None]
    yaw = np.zeros((N_FRAMES, n))
    cur = idle_yaw.copy()
    for f in range(N_FRAMES):
        target = np.where(moving[f], heading[f], idle_yaw + 0.12 * np.sin(2 * math.pi * 0.2 * T[f] + ph[:, 0]))
        d = (target - cur + math.pi) % (2 * math.pi) - math.pi
        cur = cur + np.clip(d, -0.15, 0.15)
        yaw[f] = cur
    z = np.zeros((N_FRAMES, n))
    bob = rng.uniform(0.0, 0.03, n)
    for i, a in enumerate(agents):
        if (a["pen"] or a["kind"] == "pen_calm") and not a.get("sit"):
            z[:, i] = bob[i] * np.abs(np.sin(2 * math.pi * rng.uniform(0.9, 1.1) * T + ph[i, 0]))
    z = np.where(moving, 0.025 * np.abs(np.sin(2 * math.pi * 2.0 * T[:, None] + ph[None, :, 1])), z)
    # arms: baseline random; a travelling wave of raised arms through the front half of the pen from 20 s to 70 s
    arms = np.zeros((N_FRAMES, n), int)
    for i, a in enumerate(agents):
        t = 0.0
        while t < DURATION:
            dur = rng.uniform(2.0, 6.0)
            st = 0
            if rng.random() < (0.22 if (a["pen"] and 20 < t < 70) else 0.05):
                st = 1 if rng.random() < 0.6 else 2
            arms[int(t * FPS):int(min(DURATION, t + dur) * FPS), i] = st
            t += dur
    for i, a in enumerate(agents):
        if a["pen"] and a["p0"][1] > -9.0 and not a.get("sit"):
            wave = np.sin(2 * math.pi * (0.22 * T - 0.09 * a["knots"][-1][1] - 0.04 * a["knots"][-1][2] if False else 0.22 * T - 0.1 * pos[:, i, 0] * 0 - 0.09 * pos[:, i, 1]))
            on = (wave > 0.55) & (T > 20) & (T < 70)
            arms[:, i] = np.where(on, 2, arms[:, i])
    pose = np.where(moving, 3 + ((np.arange(N_FRAMES)[:, None] // 7 + (ph[None, :, 2] > 3.14).astype(int)) % 2), arms)
    for i, a in enumerate(agents):
        if a.get("sit"):
            pose[:, i] = 5
    var = rng.integers(0, N_FEST_VARIANTS, n)
    for i, a in enumerate(agents):
        if a.get("steward"):
            var[i] = N_FEST_VARIANTS + rng.integers(0, 2)
    scl = rng.uniform(0.9, 1.07, n)
    child = rng.random(n) < 0.05
    scl = np.where(child, rng.uniform(0.72, 0.85, n), scl)
    scl_w = rng.uniform(0.92, 1.08, n)
    return dict(pos=pos, yaw=yaw, z=z, pose=pose, var=var, scl=scl, scl_w=scl_w, n=n, kinds=[a["kind"] for a in agents])


# ------------------------------------------------------------------ world
def smooth_noise(res, cells, rng):
    g = rng.random((cells + 1, cells + 1))
    xs = np.linspace(0, cells, res)
    i0 = np.floor(xs).astype(int).clip(0, cells - 1)
    f = xs - i0
    f = f * f * (3 - 2 * f)
    rows = g[i0] * (1 - f)[:, None] + g[i0 + 1] * f[:, None]
    return rows[:, i0] * (1 - f)[None, :] + rows[:, i0 + 1] * f[None, :]


def add_ao(mat, dist=0.6):
    nt = mat.node_tree
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.inputs["Distance"].default_value = dist
    link = next((l for l in nt.links if l.to_socket == b.inputs["Base Color"]), None)
    if link:
        nt.links.new(link.from_socket, ao.inputs["Color"])
    else:
        ao.inputs["Color"].default_value = b.inputs["Base Color"].default_value
    nt.links.new(ao.outputs["Color"], b.inputs["Base Color"])


def _beam(bx, p0, p1, t):
    a = Vector(p1) - Vector(p0)
    mid = (Vector(p0) + Vector(p1)) / 2
    up = "X" if abs(a.y) > 0.9 * a.length else "Y"
    rot = a.to_track_quat("Z", up).to_matrix().to_4x4()
    bmesh.ops.create_cube(bx.bm, size=2.0, matrix=Matrix.Translation(mid) @ rot @ Matrix.Diagonal((t / 2, t / 2, a.length / 2, 1)))


def truss_tower(bx, cx, cy, z0, z1, w=0.5, seg=1.0, t=0.045):
    zs = np.arange(z0, z1 + 1e-6, seg)
    corners = [(-w / 2, -w / 2), (w / 2, -w / 2), (w / 2, w / 2), (-w / 2, w / 2)]
    for (dx, dy) in corners:
        _beam(bx, (cx + dx, cy + dy, z0), (cx + dx, cy + dy, zs[-1]), t * 1.6)
    for k in range(len(zs) - 1):
        for i in range(4):
            a, b = corners[i], corners[(i + 1) % 4]
            _beam(bx, (cx + a[0], cy + a[1], zs[k]), (cx + b[0], cy + b[1], zs[k]), t)
            lo, hi = ((cx + a[0], cy + a[1], zs[k]), (cx + b[0], cy + b[1], zs[k + 1])) if k % 2 == 0 else \
                     ((cx + b[0], cy + b[1], zs[k]), (cx + a[0], cy + a[1], zs[k + 1]))
            _beam(bx, lo, hi, t)


def truss_span(bx, p0, p1, w=0.45, seg=1.0, t=0.04):
    """horizontal lattice beam between p0 and p1 (same z, rectangular section w x w)"""
    p0, p1 = Vector(p0), Vector(p1)
    ax = (p1 - p0)
    L = ax.length
    ax.normalize()
    side = Vector((-ax.y, ax.x, 0))
    n = max(1, int(L / seg))
    offs = [(side * (-w / 2) + Vector((0, 0, -w / 2))), (side * (w / 2) + Vector((0, 0, -w / 2))),
            (side * (w / 2) + Vector((0, 0, w / 2))), (side * (-w / 2) + Vector((0, 0, w / 2)))]
    for o in offs:
        _beam(bx, p0 + o, p1 + o, t * 1.6)
    for k in range(n):
        a = p0 + ax * (L * k / n)
        b = p0 + ax * (L * (k + 1) / n)
        for i in range(4):
            o1, o2 = offs[i], offs[(i + 1) % 4]
            _beam(bx, a + o1, a + o2, t)
            _beam(bx, a + o1, b + o2, t)


def build_world_festival(scene):
    rng = np.random.default_rng(5)
    M = make_mat
    # ---- world: low hazy late-afternoon sky and sun
    w = bpy.data.worlds.new("Sky")
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    sky = nt.nodes.new("ShaderNodeTexSky")
    for attr, val in (("sun_elevation", math.radians(23)), ("sun_rotation", math.radians(215)), ("air_density", 2.6),
                      ("dust_density", 5.0), ("sun_disc", False)):
        try:
            setattr(sky, attr, val)
        except Exception:
            pass
    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.17
    sun = bpy.data.lights.new("Sun", "SUN")
    sun.energy = 6.5
    sun.angle = math.radians(2.2)
    sun.color = (1.0, 0.80, 0.60)
    so = bpy.data.objects.new("Sun", sun)
    scene.collection.objects.link(so)
    so.rotation_euler = Vector((0.92, 0.14, -0.40)).to_track_quat("-Z", "Y").to_euler()   # low sun from camera-left/behind

    # ---- ground: pale sand with noise colour, bump, and a painted 'trampled' layer under the crowd areas
    gm = bpy.data.materials.new("Sand")
    gm.use_nodes = True
    n = gm.node_tree.nodes
    L = gm.node_tree.links
    b = next(x for x in n if x.type == "BSDF_PRINCIPLED")
    nz = n.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 0.22; nz.inputs["Detail"].default_value = 5
    nz2 = n.new("ShaderNodeTexNoise"); nz2.inputs["Scale"].default_value = 45.0; nz2.inputs["Detail"].default_value = 3
    ramp = n.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = srgb("#b08e5e"); ramp.color_ramp.elements[1].color = srgb("#dcc08f")
    ramp.color_ramp.elements[0].position = 0.35; ramp.color_ramp.elements[1].position = 0.7
    L.new(nz.outputs["Fac"], ramp.inputs["Fac"])
    bump = n.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.9; bump.inputs["Distance"].default_value = 0.02
    L.new(nz2.outputs["Fac"], bump.inputs["Height"])
    nz3 = n.new("ShaderNodeTexNoise"); nz3.inputs["Scale"].default_value = 7.0; nz3.inputs["Detail"].default_value = 8
    mmul = n.new("ShaderNodeMix"); mmul.data_type = "RGBA"; mmul.blend_type = "MULTIPLY"; mmul.inputs["Factor"].default_value = 0.45
    L.new(ramp.outputs["Color"], mmul.inputs[6]); L.new(nz3.outputs["Fac"], mmul.inputs[7])
    geo = n.new("ShaderNodeNewGeometry"); sepx = n.new("ShaderNodeSeparateXYZ")
    L.new(geo.outputs["Position"], sepx.inputs["Vector"])
    mr = n.new("ShaderNodeMapRange"); mr.inputs["From Min"].default_value = 6.0; mr.inputs["From Max"].default_value = 75.0
    mr.inputs["To Min"].default_value = 0.0; mr.inputs["To Max"].default_value = 0.8
    L.new(sepx.outputs["Y"], mr.inputs["Value"])
    mhz = n.new("ShaderNodeMix"); mhz.data_type = "RGBA"
    mhz.inputs[7].default_value = srgb("#b9c3c0")
    L.new(mr.outputs["Result"], mhz.inputs["Factor"]); L.new(mmul.outputs[2], mhz.inputs[6])
    L.new(mhz.outputs[2], b.inputs["Base Color"])
    L.new(bump.outputs["Normal"], b.inputs["Normal"])
    b.inputs["Roughness"].default_value = 0.97
    bpy.ops.mesh.primitive_plane_add(size=500, location=(0, 0, -0.01))
    g = bpy.context.active_object
    g.name = "Ground"
    g.data.materials.append(gm)
    # trampled / footprint layer painted from numpy
    res = 1024
    X0, X1, Y0, Y1 = -36.0, 36.0, -46.0, 14.0
    xs = np.linspace(X0, X1, res)[None, :]
    ys = np.linspace(Y0, Y1, res)[:, None]

    def soft_rect(x0, x1, y0, y1, s):
        return np.clip(np.minimum(np.minimum(xs - x0, x1 - xs), np.minimum(ys - y0, y1 - ys)) / s + 0.5, 0, 1)
    m_pen = soft_rect(-8.5, 8.5, -14.5, -0.5, 1.2)
    m_back = soft_rect(-16.5, 16.5, BACK[0][1] - 0.5, -14.0, 2.5) * 0.7
    m_side = np.clip(1 - np.abs(np.abs(xs) - 22.0) / 4.0, 0, 1) * soft_rect(-40, 40, -34, 10, 4) * 0.55   # walked sides
    base = np.maximum.reduce([m_pen, m_back, m_side])
    nse = smooth_noise(res, 14, rng) * 0.6 + smooth_noise(res, 60, rng) * 0.4
    spots = (rng.random((res, res)) < 0.012).astype(float)
    spots = np.maximum(spots, np.roll(spots, 1, 0)) * m_back
    alpha = np.clip(base * (0.05 + 1.15 * np.clip(nse - 0.25, 0, 1)) + 0.22 * spots, 0, 0.85)
    img = bpy.data.images.new("trample", res, res, alpha=True)
    px = np.zeros((res, res, 4), np.float32)
    px[..., 0], px[..., 1], px[..., 2] = 0.14, 0.095, 0.06
    px[..., 3] = alpha
    img.pixels.foreach_set(px.ravel())
    tm = bpy.data.materials.new("Trample")
    tm.use_nodes = True
    tb = next(x for x in tm.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    tex = tm.node_tree.nodes.new("ShaderNodeTexImage"); tex.image = img; tex.interpolation = "Linear"
    tm.node_tree.links.new(tex.outputs["Color"], tb.inputs["Base Color"])
    tm.node_tree.links.new(tex.outputs["Alpha"], tb.inputs["Alpha"])
    tb.inputs["Roughness"].default_value = 1.0
    try:
        tm.surface_render_method = "DITHERED"
    except Exception:
        pass
    bpy.ops.mesh.primitive_plane_add(size=1, location=((X0 + X1) / 2, (Y0 + Y1) / 2, 0.006))
    tp = bpy.context.active_object
    tp.scale = (X1 - X0, Y1 - Y0, 1)
    tp.data.materials.append(tm)
    add_ao(gm, 1.2)

    # ---- sea strip and wet sand on the right
    def quad(name, pts, mat, z):
        me = bpy.data.meshes.new(name)
        bm = bmesh.new()
        vs = [bm.verts.new((x, y, z)) for x, y in pts]
        bm.faces.new(vs)
        bm.to_mesh(me); bm.free()
        ob = bpy.data.objects.new(name, me)
        me.materials.append(mat)
        scene.collection.objects.link(ob)
    quad("Wet", [(31.5, -40), (27.0, 10), (11.0, 90), (300, 90), (300, -40)], M("WetSand", "#8f8571", rough=0.35), 0.0)
    quad("Sea", [(35.0, -40), (30.5, 10), (14.5, 90), (300, 90), (300, -40)], M("Sea", "#7fa3a8", rough=0.05), 0.03)

    # ---- barriers: mesh crowd-control panels
    bar = Box("Barriers", M("Barrier", "#b9bdc2", rough=0.45, metal=0.75))
    bunt = [Box("BuntingA", M("BuntA", "#a8332c", rough=0.8)), Box("BuntingB", M("BuntB", "#e9e4d6", rough=0.8)),
            Box("BuntingC", M("BuntC", "#d9a62e", rough=0.8))]

    def barrier_run(p0, p1, bunting=False):
        p0, p1 = np.array(p0, float), np.array(p1, float)
        Ln = float(np.hypot(*(p1 - p0)))
        k = max(1, int(round(Ln / 2.5)))
        ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
        for i in range(k):
            a = p0 + (p1 - p0) * (i + 0.5) / k
            ln = Ln / k
            for zz in (0.12, 1.02):
                bar.box((a[0], a[1], zz), (ln, 0.03, 0.035), rz=ang)
            for j in range(int(ln / 0.14)):
                tpos = (j + 0.5) / int(ln / 0.14) - 0.5
                px_, py_ = a[0] + math.cos(ang) * ln * tpos, a[1] + math.sin(ang) * ln * tpos
                bar.box((px_, py_, 0.57), (0.012, 0.012, 0.9), rz=ang)
            for e in (0, 1):
                q = p0 + (p1 - p0) * (i + e) / k
                bar.box((q[0], q[1], 0.52), (0.05, 0.05, 1.05))
                bar.box((q[0], q[1], 0.02), (0.14, 0.6, 0.04), rz=ang + math.pi / 2)
        if bunting:
            nb = int(Ln / 0.42)
            for j in range(nb):
                q = p0 + (p1 - p0) * (j + 0.5) / nb
                sag = 0.12 * math.sin(math.pi * ((j % 6) / 6.0))
                z = 1.12 - sag
                d = np.array([math.cos(ang), math.sin(ang)]) * 0.13
                bx_ = bunt[j % 3]
                v = [bx_.bm.verts.new((q[0] - d[0], q[1] - d[1], z)), bx_.bm.verts.new((q[0] + d[0], q[1] + d[1], z)),
                     bx_.bm.verts.new((q[0], q[1], z - 0.24))]
                bx_.bm.faces.new(v)

    barrier_run((-8.1, -0.8), (8.1, -0.8), True)
    barrier_run((-8.1, -0.8), (-8.1, -7.5), True)
    barrier_run((8.1, -0.8), (8.1, -7.5), True)
    barrier_run((-8.1, -12.5), (-8.1, -14.1), True)
    barrier_run((8.1, -12.5), (8.1, -14.1), True)
    barrier_run((-8.1, -14.1), (-4.0, -14.1), True)
    barrier_run((4.0, -14.1), (8.1, -14.1), True)
    barrier_run((-16.1, -14.1), (-8.1, -14.1))
    barrier_run((8.1, -14.1), (16.1, -14.1))
    barrier_run((-16.1, -14.1), (-16.1, -22.0), True)
    barrier_run((-16.1, -26.0), (-16.1, BACK[0][1] - 0.2))
    barrier_run((16.1, -14.1), (16.1, -22.0), True)
    barrier_run((16.1, -26.0), (16.1, BACK[0][1] - 0.2))
    barrier_run((-16.1, BACK[0][1] - 0.2), (16.1, BACK[0][1] - 0.2), True)
    bar.finish()
    for b_ in bunt:
        b_.finish()

    # ---- stage
    deck = Box("StageDeck", M("Deck", "#25282e", rough=0.55))
    deck.box((0, 5.0, 0.75), (26, 10, 1.5))
    deck.finish()
    fas = Box("StageFascia", M("Fascia", "#c27a2a", rough=0.7))
    fas.box((0, 0.06, 0.62), (26.1, 0.12, 1.1))
    fas.finish()
    pa = Box("PA", M("PA", "#141417", rough=0.6))
    for sx in (-15.0, 15.0):
        pa.box((sx, 2.0, 2.4), (2.6, 1.7, 5.8))
        pa.box((sx, 2.0, 5.9), (2.4, 1.5, 1.2))
    pa.box((0, 9.4, 4.6), (22, 0.5, 6.2))                   # backdrop
    for dx in (-5.0, 0.0, 5.0):
        pa.box((dx, 0.8, 1.75), (1.8, 1.2, 0.5))           # wedge monitors
    pa.finish()
    ledm = bpy.data.materials.new("Led")
    ledm.use_nodes = True
    ln_ = ledm.node_tree.nodes
    for x in list(ln_):
        ln_.remove(x)
    out_ = ln_.new("ShaderNodeOutputMaterial")
    em = ln_.new("ShaderNodeEmission"); em.inputs["Strength"].default_value = 2.0
    wv = ln_.new("ShaderNodeTexWave"); wv.inputs["Scale"].default_value = 2.2; wv.inputs["Distortion"].default_value = 6.0
    rp = ln_.new("ShaderNodeValToRGB")
    cr = rp.color_ramp
    cr.elements[0].color = srgb("#e0408a"); cr.elements[1].color = srgb("#2fb7e8")
    e3 = cr.elements.new(0.5); e3.color = srgb("#f2a43a")
    ledm.node_tree.links.new(wv.outputs["Fac"], rp.inputs["Fac"])
    ledm.node_tree.links.new(rp.outputs["Color"], em.inputs["Color"])
    ledm.node_tree.links.new(em.outputs["Emission"], out_.inputs["Surface"])
    led = Box("LedScreen", ledm)
    led.box((0, 9.0, 5.0), (15, 0.2, 5.0))
    led.finish()
    # drum kit, amps, keyboard on stage
    inst = Box("Instruments", M("Inst", "#1a1a1d", rough=0.5))
    for (x, y, z, r, h) in ((0.0, 6.3, 1.5, 0.28, 0.5), (-0.6, 5.6, 1.5, 0.22, 0.35), (0.7, 5.7, 1.5, 0.22, 0.35), (0.0, 5.4, 1.5, 0.16, 0.7)):
        inst.cone((x, y, z), r, h, seg=10, r2=r)
    for x in (-6.0, -4.5, 5.0, 6.5):
        inst.box((x, 7.5, 2.25), (1.1, 0.6, 1.5))
    inst.box((3.3, 5.0, 2.0), (1.6, 0.5, 0.1))
    inst.finish()
    cym = Box("Cymbals", M("Brass", "#b69a50", rough=0.3, metal=0.9))
    for (x, y, z) in ((-0.5, 6.5, 2.4), (0.9, 6.0, 2.3), (-0.9, 5.9, 2.2)):
        cym.cone((x, y, z), 0.2, 0.02, seg=10, r2=0.2)
    cym.finish()
    # truss frame + peaked white canopy
    tr = Box("Truss", M("Truss", "#a8abb0", rough=0.4, metal=0.85))
    for sx in (-12.8, 12.8):
        for sy in (0.4, 9.2):
            truss_tower(tr, sx, sy, 1.5, 8.5, w=0.6)
    for sy in (0.4, 9.2):
        truss_span(tr, (-12.8, sy, 8.6), (12.8, sy, 8.6), w=0.6)
    for sx in (-12.8, 12.8):
        truss_span(tr, (sx, 0.4, 8.6), (sx, 9.2, 8.6), w=0.6)
    truss_span(tr, (-12.8, 0.9, 7.2), (12.8, 0.9, 7.2), w=0.5)   # lighting bar
    tr.finish()
    cloth = Box("Canopy", M("Cloth", "#efece3", rough=0.95))
    cloth.pyramid((0, 4.8, 8.9), 27.5, 11.5, 2.6, top=0.0)
    cloth.finish()
    lamp_body = Box("LampBodies", M("Lamp", "#121214", rough=0.5))
    lamp_lens = Box("LampLens", M("Lens", "#fff2d0", emit="#fff0cc", emit_strength=18.0))
    for k in range(10):
        x = -11.5 + k * 2.55
        lamp_body.box((x, 0.9, 6.9), (0.5, 0.45, 0.45)); lamp_lens.box((x, 0.9, 6.62), (0.34, 0.3, 0.06))
    for sx in (-12.8, 12.8):                                    # head lamps on the corner towers
        for sy in (0.4, 9.2):
            lamp_body.box((sx, sy, 8.9), (0.7, 0.5, 0.45)); lamp_lens.box((sx, sy, 8.62), (0.5, 0.34, 0.06))
    for sx in (-11.8, 11.8):                                    # free-standing towers near the pen sides
        truss_tower(tr_ := Box("TowerTruss", M("TowerTruss", "#a8abb0", rough=0.4, metal=0.85)), sx, -5.0, 0.0, 9.0, w=0.55)
        lamp_body.box((sx, -5.0, 9.3), (1.5, 0.5, 0.5)); lamp_lens.box((sx, -5.0 + 0.0, 9.0), (1.2, 0.3, 0.06))
        tr_.finish()
    lamp_body.finish(); lamp_lens.finish()

    # ---- marquee tents (white, peaked), sound-desk tent, bars
    white = Box("TentWhite", M("TentWhite", "#ece9e0", rough=0.95))
    pole = Box("Poles", M("Pole", "#c9ccd1", metal=0.6, rough=0.4))
    wood = Box("Wood", M("Wood", "#6b4a2e"))
    dark = Box("Dark", M("TentInterior", "#1a1a1c", rough=1.0))

    def marquee(cx, cy, sx, sy, h=2.6, walls=("n",)):
        for dx in (-1, 1):
            for dy in (-1, 1):
                pole.box((cx + dx * sx / 2, cy + dy * sy / 2, h / 2), (0.1, 0.1, h))
        white.pyramid((cx, cy, h), sx + 0.5, sy + 0.5, 3.4, top=0.12)
        for wl in walls:
            if wl == "n":
                white.box((cx, cy + sy / 2, h / 2), (sx, 0.05, h))
            if wl == "s":
                white.box((cx, cy - sy / 2, h / 2), (sx, 0.05, h))
            if wl == "w":
                white.box((cx - sx / 2, cy, h / 2), (0.05, sy, h))
            if wl == "e":
                white.box((cx + sx / 2, cy, h / 2), (0.05, sy, h))
        dark.box((cx, cy, 0.03), (sx - 0.2, sy - 0.2, 0.02))

    marquee(-27.0, -12.0, 8, 12, walls=("n", "e"))
    marquee(-27.0, -26.0, 8, 9, walls=("w",))
    marquee(27.0, -8.0, 7, 9, walls=("e", "n"))
    marquee(27.5, -24.0, 7, 8, walls=("e",))
    marquee(-13.5, -19.7, 5, 5, h=2.5, walls=("s", "e", "w"))     # sound desk
    wood.box((22.6, -8.0, 0.55), (0.8, 8, 1.1))
    wood.box((23.3, -24.0, 0.55), (0.8, 7, 1.1))
    wood.box((-13.5, -18.2, 0.75), (3.0, 1.0, 1.5))
    marquee(-31.0, 8.0, 6, 6, walls=("w",))
    for b_ in (white, pole, wood, dark):
        b_.finish()
    # cable covers across the gates, litter
    cab = Box("Cables", M("Cable", "#2a2b2e", rough=0.8))
    for (x, y, ln) in ((0, -15.0, 5), (-8.8, -10.0, 3.4), (8.8, -10.0, 3.4), (16.8, -24.0, 3.4), (-16.8, -24.0, 3.4)):
        cab.box((x, y, 0.025), (ln, 0.35, 0.05))
    cab.box((0, -6, 0.025), (0.35, 12, 0.05))
    cab.finish()
    lit = {}
    for k in range(120):
        col = ["#cfc9b8", "#a89050", "#8a5a48", "#56687a", "#bdbdb8", "#33332f"][k % 6]
        lit.setdefault(col, Box("Litter" + col, M("Lit" + col, col, rough=0.8)))
        lit[col].box((rng.uniform(-16, 16), rng.uniform(BACK[0][1], -14), 0.015), (rng.uniform(0.05, 0.12), rng.uniform(0.04, 0.09), 0.02), rz=rng.uniform(0, 3))
    for bx_ in lit.values():
        bx_.finish()
    # palms and plants
    trunk = Box("PalmTrunks", M("PalmTrunk", "#6b5a44"))
    frond = Box("PalmFronds", M("Frond", "#4e7a3c", rough=0.8))
    pots = Box("Pots", M("Pot", "#7a5a40"))
    for (x, y, h) in ((-17, 6, 6.5), (17, 7, 7.0), (-24, -3, 5.5), (24.5, -1, 6.0), (25, 14, 6.5), (-36, -6, 6.0), (-8, 12, 7), (9, 13, 6.5), (30, -32, 5.5)):
        trunk.cone((x, y, 0), 0.22, h, seg=6, r2=0.14)
        for k in range(8):
            ang = k * math.tau / 8 + rng.uniform(0, 0.4)
            tip = (x + math.cos(ang) * 2.3, y + math.sin(ang) * 2.3, y * 0 + h - 0.9)
            _beam(frond, (x, y, h), tip, 0.1)
            _beam(frond, (x + math.cos(ang) * 1.0, y + math.sin(ang) * 1.0, h + 0.15), (x + math.cos(ang + 0.3) * 2.0, y + math.sin(ang + 0.3) * 2.0, h - 0.5), 0.35)
    for x in np.linspace(-11, 11, 7):
        pots.cone((x, 10.5, 1.5), 0.3, 0.45, seg=8)
        frond.cone((x, 10.5, 1.95), 0.45, 0.9, seg=7, r2=0.05)
    for bx_ in (trunk, frond, pots):
        bx_.finish()
    # far scenery: hills, low buildings, tree line, extra tents (all pale towards the horizon)
    hill = Box("Hills", M("Hill", "#8da094", rough=1.0))
    for (x, y, r, h) in ((-120, 90, 60, 22), (-40, 110, 70, 28), (30, 120, 50, 18), (-190, 80, 50, 20)):
        hill.cone((x, y, 0), r, h, seg=14, r2=r * 0.35)
    hill.finish()
    bld = Box("Buildings", M("Bld", "#d6d4cb", rough=0.9))
    for k in range(14):
        hb = rng.uniform(6, 14)
        bld.box((rng.uniform(-100, -15), rng.uniform(52, 64), hb / 2), (rng.uniform(5, 11), rng.uniform(5, 9), hb))
    bld.finish()
    ftents = Box("FarTents", M("FarTent", "#e6e3da", rough=0.95))
    for k in range(7):
        x = -62 + k * 6.5
        ftents.box((x, 33.0, 1.4), (4.5, 6.0, 2.8))
        ftents.pyramid((x, 33.0, 2.8), 5.0, 6.5, 1.6, top=0.1)
    for k in range(3):
        ftents.box((18 + k * 5, 24.0, 1.4), (4.0, 5.0, 2.8)); ftents.pyramid((18 + k * 5, 24.0, 2.8), 4.4, 5.4, 1.5, top=0.1)
    ftents.finish()
    # background scrub / trees
    trunk2 = Box("Trunks", M("Trunk", "#5a4028"))
    leaf = Box("Leaves", M("Leaf", "#5f7a4a", rough=0.9))
    for k in range(150):
        x = rng.uniform(-110, 18); y = rng.uniform(27, 52)
        h = rng.uniform(5, 9)
        trunk2.cone((x, y, 0), 0.25, h * 0.45, seg=6, r2=0.18)
        leaf.cone((x, y, h * 0.3), rng.uniform(1.8, 2.8), h * 0.8, seg=7, r2=0.1)
    trunk2.finish(); leaf.finish()


def place_stage_people(scene, meshes, variants_n):
    """six performers on the stage (static, not counted in truth)"""
    objs = []
    spots = [(-1.5, 3.2, "armBoth"), (1.5, 3.6, "stand"), (0.0, 6.9, "stand"), (-4.8, 6.4, "stand"), (4.6, 6.4, "armL"), (3.3, 4.6, "stand")]
    for k, (x, y, pose) in enumerate(spots):
        ob = bpy.data.objects.new(f"performer{k}", meshes[(k * 7 % N_FEST_VARIANTS, pose)])
        scene.collection.objects.link(ob)
        ob.location = (x, y, 1.5)
        ob.rotation_euler = (0, 0, 0.1 * k)
        objs.append(ob)
    return objs


def place_extras(scene, meshes):
    """background extras: ~80 static people far from the crowd areas (never inside either polygon), not part of the truth"""
    rng = np.random.default_rng(21)
    objs = []
    pts = []
    for k in range(80):
        if k < 30:
            pts.append((rng.uniform(19, 28), rng.uniform(12, 34)))        # near the shore
        else:
            pts.append((rng.uniform(-58, -16), rng.uniform(12, 31)))      # in front of the far tents and trees
    for k, (x, y) in enumerate(pts):
        ob = bpy.data.objects.new(f"extra{k}", meshes[(int(rng.integers(0, N_FEST_VARIANTS)), "stand" if k % 5 else "walkA")])
        scene.collection.objects.link(ob)
        s_ = rng.uniform(0.92, 1.05)
        ob.location, ob.rotation_euler, ob.scale = (x, y, 0), (0, 0, rng.uniform(-3.1, 3.1)), (s_, s_, s_)
        objs.append(ob)
    return objs
