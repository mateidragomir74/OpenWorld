"""Beach, Please! 2026 site (NIBIRU, Costinesti) for the crowd simulator, from two official sources:

1. The site geometry published in the organiser's interactive map (https://nibiru.net/harta): every building, stall, bar, stage,
   lawn, path and tree as a polygon or point in real longitude / latitude, with names and heights. It is the resort's layout as
   published after the festival, and it is to scale. A copy of that geometry, as read from the page, is expected in
   data/sim/ref_beach_please/nibiru_map_geometry.txt (git-ignored: it is the organiser's data, with the stand names).
2. The festival's own 2026 map (the illustrated one with the stages A to D). It is the only source for what stood on the big west
   lawn during the festival: the main stage with its catwalk and LED wings, and the VIP building with its two bars. Those are
   measured on that map in pixels (below) and placed by fitting the map to the official geometry on landmarks both show.

Output, in simulator metres (origin at the centre of the main stage's front edge, +y towards the stage, +x to the right of someone
facing the stage; the axes follow the resort's building grid, so the stage is square to the NIBIRU Arena stage and the buildings.
The festival map's "up" is roughly -y and its "left" roughly +x; the drawing is turned about 6 degrees against the real grid):
    sim/src/site_bp_data.js      the data module the simulator imports
    sim/assets/bp_ground.png     the ground plan (grass, paths, paving) drawn in flat colours, used as the ground texture
    sim/evidence/bp_plan.png     the plan drawn from the data, with labels
    data/sim/ref_beach_please/check_*.png   the plan over / beside the festival map, when the reference images are there

Run:  .venv/Scripts/python.exe sim/tools/bp_layout.py
"""
import json, math, os, sys
import numpy as np
import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REF = os.path.join(ROOT, 'data', 'sim', 'ref_beach_please')
GEOM = os.path.join(REF, 'nibiru_map_geometry.txt')

# ---------------------------------------------------------------- official geometry -> local east / north metres
LAT0, LON0 = 43.963659, 28.641053            # reference corner the geometry file's integers are relative to (micro-degrees)
M_N = 111111.5e-6                            # metres per micro-degree of latitude at this latitude
M_E = 80254.2e-6                             # metres per micro-degree of longitude at this latitude
SURF = {'iarbă': 'grass', 'terasă': 'terrace', 'alee': 'path', 'piațetă': 'plaza', 'beton': 'concrete', 'nisip': 'sand', 'sine': 'rail'}


def ring(s):
    pts, x, y = [], 0, 0
    for i, t in enumerate(s.split(' ')):
        a, b = map(int, t.split(','))
        x, y = (a, b) if i == 0 else (x + a, y + b)
        pts.append((x * M_E, y * M_N))
    return pts


def load():
    if not os.path.exists(GEOM):
        sys.exit('missing ' + GEOM + '\nIt holds the site geometry read from https://nibiru.net/harta (see the docstring).')
    surfaces, buildings, trees, props = [], [], [], []
    for line in open(GEOM, encoding='utf-8'):
        f = line.rstrip('\n').split('|')
        if f[0] == 'S': surfaces.append({'type': SURF[f[1]], 'en': ring(f[2])})
        elif f[0] == 'B': buildings.append({'id': f[1], 'name': f[2], 'cls': f[3], 'h': float(f[4] or 3.6), 'model': f[5], 'face': f[6], 'en': ring(f[8])})
        elif f[0] == 'P': props.append({'type': f[1], 'color': f[2], 'h': float(f[3] or 3), 'en': ring(f[4])[0]})
        else: trees.append({'type': f[0][0], 'en': ring(f[1])[0]})
    return surfaces, buildings, trees, props


SURFACES, BUILDINGS, TREES_EN, PROPS = load()


def centre(pts): a = np.array(pts); return (a.min(0) + a.max(0)) / 2
def by_name(n): return next(b for b in BUILDINGS if b['name'] == n)
def surf_at(typ, first):   # the surface of that type whose first vertex is `first` (micro-degrees)
    return next(s for s in SURFACES if s['type'] == typ and abs(s['en'][0][0] - first[0] * M_E) < 0.02 and abs(s['en'][0][1] - first[1] * M_N) < 0.02)


# ---------------------------------------------------------------- festival map (pixels of the 1600 x 1520 mosaic of the map image)
ORIGIN = (355.0, 1160.0)    # centre of the main stage's front edge
STAGE = {   # main stage ("Beach, Please! Stage", A on the map), faces grid-north (the map draws it facing up)
    'deck': (250, 1160, 460, 1262), 'deck_h': 2.6,
    'led_wall': (268, 1236, 442, 1250), 'led_h': 20.0,
    'roof': (262, 1180, 448, 1262), 'roof_h': 24.0,
    'runway': (349, 1052, 361, 1160), 'runway_h': 1.8, 'runway_tip': ((355, 1052), 15),
    'wings': [   # staggered LED / PA walls either side of the deck: (rect, height m)
        ((190, 1140, 262, 1165), 14), ((105, 1135, 165, 1158), 10), ((130, 1165, 230, 1187), 12), ((65, 1192, 187, 1212), 10), ((200, 1222, 245, 1245), 8),
        ((425, 1165, 500, 1187), 14), ((520, 1166, 602, 1186), 10), ((450, 1195, 560, 1215), 12), ((488, 1225, 610, 1247), 10),
    ],
}
FEST_BOXES = [('vip_main', 'VIP', 'building', (100, 690, 200, 1000), 9), ('vip_annex', 'VIP terrace', 'building', (50, 700, 100, 990), 5)]
FEST_BARS = [('vip_a', 'VIP bar 1', (213, 810), 'E'), ('vip_b', 'VIP bar 2', (210, 865), 'E')]
VIP_ANCHOR = (150, 845)      # centre of the VIP building on the map: the VIP block and its two bars keep their layout around it
FEST_PAVED = {'runway_strip': [(325, 905), (395, 905), (395, 1125), (325, 1125)], 'stage_apron': [(58, 1128), (618, 1128), (618, 1262), (58, 1262)]}
CUPS = {   # every drinks icon on the festival map, to check against the official bars
    'fun_zone': (583, 280), 'north_w': (645, 320), 'north_e': (705, 345), 'essence': (1305, 475), 'east_garden': (1440, 642), 'field_north': (648, 655),
    'j_north': (755, 733), 'vip_a': (213, 810), 'vip_b': (210, 865), 'field_east': (707, 918), 'palm_garden': (740, 1035), 'arena_w': (722, 1185),
    'arena_e': (995, 1195), 'market_e': (1332, 855), 'standup': (1118, 918), 'frame_e': (1282, 928), 'east_strip': (1437, 985), 'market_k': (1237, 683),
}
ROADS_MAP = {'henri_coanda': [(650, 1420), (1200, 1440), (1600, 1470)], 'emil_costinescu': [(1590, 700), (1560, 1000), (1575, 1300)], 'costinesti_road': [(20, 1370), (650, 1375)]}

# landmarks both the festival map and the official geometry show: (map px, east / north m, what)
CONTROL = [
    ((370, 875), centre(surf_at('path', (622, 959))['en']), 'round plaza on the main field'),
    ((350, 575), centre(surf_at('grass', (731, 1844))['en']), 'small roundabout north of the field'),
    ((1500, 460), centre(by_name('Center Stage')['en']), 'Essence stage (B)'),
    ((860, 1279), centre(by_name('Scena 02')['en']), 'NIBIRU Arena stage (C)'),
    ((1150, 945), centre(by_name('The Fool')['en']), 'stand-up arena (D)'),
    ((107, 582), centre(by_name('Cort Medical')['en']), 'medical tent'),
    ((1550, 640), centre(by_name('LIDL')['en']), 'supermarket'),
    ((1305, 475), centre(by_name('BAR 09')['en']), 'bar by the Essence stage'),
    ((648, 655), centre(by_name('BAR 08')['en']), 'bar north of the field'),
    ((583, 280), centre(by_name('BAR 03')['en']), 'bar in the fun zone'),
]


def fit():   # least-squares similarity: east = a*mx + c*my + tx, north = c*mx - a*my + ty  (map y points down)
    A, b = [], []
    for (mx, my), (e, n), _ in CONTROL:
        A.append([mx, my, 1, 0]); b.append(e)
        A.append([-my, mx, 0, 1]); b.append(n)
    return np.linalg.lstsq(np.array(A, float), np.array(b, float), rcond=None)[0]


A_, C_, TX, TY = fit()
S = round(float(math.hypot(A_, C_)), 4)                 # metres per map pixel
def map2en(mx, my): return A_ * mx + C_ * my + TX, C_ * mx - A_ * my + TY
O_E, O_N = map2en(*ORIGIN)
D_E, D_N = np.array(map2en(ORIGIN[0], ORIGIN[1] + 1)) - (O_E, O_N)
BEARING_FIT = math.degrees(math.atan2(D_E, D_N)) % 360      # where the festival map's "down" points according to the landmark fit


def grid_bearing():   # the resort is built on one grid: the long side of its rectangular buildings, as a compass bearing mod 90
    out = []
    for n in GRID_NAMES:
        (_, _), (w, h), a = cv2.minAreaRect(np.array(by_name(n)['en'], np.float32)); out.append((90 - (a + (90 if w < h else 0))) % 90)
    return float(np.median(out)), out


# The festival map draws the main stage square to the NIBIRU Arena stage and the other buildings, but as a drawing it is turned a few
# degrees against the real grid. So the simulator's axes follow the grid (the grid direction nearest to the fitted one), and the stage,
# which is axis-aligned in this frame, is then parallel to the arena. Positions still come from the landmark fit.
GRID_NAMES = ('Scena 02', 'BAR 12', 'Mina Square', 'Nibiru Space Theater', 'LIDL', 'Energy Games Roller Rink', 'The Fool', 'Basketball Court', 'Cort Medical', 'Beer Garden', 'WC')
GRID_MOD90, GRID_EACH = grid_bearing()
BEARING_Y = min((GRID_MOD90 + 90 * k for k in range(5)), key=lambda b: abs((b - BEARING_FIT + 180) % 360 - 180)) % 360
D_E, D_N = math.sin(math.radians(BEARING_Y)), math.cos(math.radians(BEARING_Y))                    # unit vector of +y (away from the crowd, grid-south)
R_E, R_N = D_N, -D_E                                                                              # unit vector of +x (right of +y)


def en2sim(e, n): return (e - O_E) * R_E + (n - O_N) * R_N, (e - O_E) * D_E + (n - O_N) * D_N
def m(mx, my): return [round(-(mx - ORIGIN[0]) * S, 2), round((my - ORIGIN[1]) * S, 2)]           # festival map px -> sim, for the stage's own parts (offsets from its front edge, square to the grid)
def mfit(mx, my): return [round(float(v), 2) for v in en2sim(*map2en(mx, my))]                    # festival map px -> sim, for a position on the site (through the landmark fit)
def sim2map(p):   # sim -> festival map px (inverse of mfit), for drawing over the map
    e, n = O_E + p[0] * R_E + p[1] * D_E, O_N + p[0] * R_N + p[1] * D_N; de, dn = e - TX, n - TY; k = A_ * A_ + C_ * C_
    return (A_ * de + C_ * dn) / k, (C_ * de - A_ * dn) / k
def grect(r, anchor):   # a map rectangle kept square to the grid: its place from the fit of `anchor`, its size and offset from the pixels
    ax, ay = mfit(*anchor); xs = [ax - (r[0] - anchor[0]) * S, ax - (r[2] - anchor[0]) * S]; ys = [ay + (r[1] - anchor[1]) * S, ay + (r[3] - anchor[1]) * S]
    return [round(min(xs), 2), round(min(ys), 2), round(max(xs), 2), round(max(ys), 2)]
def mm(px): return round(px * S, 2)
def rect(x0, y0, x1, y1): a, b = m(x0, y0), m(x1, y1); return [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]
def mpoly(pts): return [m(*p) for p in pts]
def spoly(en): return [[round(v, 2) for v in en2sim(*p)] for p in en]
def rpoly(r): return [[r[0], r[1]], [r[2], r[1]], [r[2], r[3]], [r[0], r[3]]]
def area(p): a = np.array(p); return abs(float(np.dot(a[:, 0], np.roll(a[:, 1], -1)) - np.dot(a[:, 1], np.roll(a[:, 0], -1)))) / 2
def bbox(p): a = np.array(p); return [round(float(v), 2) for v in (*a.min(0), *a.max(0))]


# ---------------------------------------------------------------- footprints
HEIGHTS = {'Scena 02': 12, 'Center Stage': 14, 'Scena 01': 6, 'The Fool': 7, 'Fly Tower': 32, 'Enterprise': 14, 'Pendul': 18, 'Ferris Wheel': 34,
           'Hype Play': 9.6, 'Cort Medical': 4.5, 'Energy Games Roller Rink': 1.2, 'Basketball Court': 1.2, 'Padel Court': 3.2, 'Parc de distracții': 1.2}
SKIP_MODELS = {'perimeter', 'dedicat'}         # fenced areas and car parks, not solids
SERVICE = ('Tehnic', 'Depozitare', 'Backstage', 'Birou', 'Receptie')
DRINKS = ('B10 · Redbull', 'Cocktail bar + Kiss FM', 'Ursus Beer Station', 'Ursus Beer Garden Bar', 'Ursus Cooler', 'Ursus Remix', 'Jagermeister', 'Tuborg', 'Red Bull',
          'RedBull', 'Altos', 'Bumbu')      # the sponsors' own drinks stands: drawn as bars, not numbered


def kind_of(b):
    n, mo = b['name'], b['model']
    if mo == 'stage' or n == 'The Fool': return 'stage'
    if n.startswith('BAR') or n in DRINKS: return 'bar'
    if n.startswith('WC'): return 'toilets'
    if 'Medical' in n: return 'medical'
    if n.startswith('Poarta'): return 'gate'
    if n.startswith('Top-up'): return 'topup'
    if n.startswith(SERVICE) or n == 'MAI' or n == 'Help Desk': return 'service'
    if mo in ('court_b', 'court_p', 'skate', 'track'): return 'court'
    if mo == 'wheel': return 'wheel'
    if n in ('Fly Tower', 'Enterprise', 'Pendul'): return 'ride'
    if b['h'] >= 9 or area(b['en']) > 260: return 'building'
    return 'stalls'


def clip_slab(poly, axis, lo, hi):   # Sutherland-Hodgman against lo <= p[axis] <= hi
    def half(P, sign, lim):
        out = []
        for i in range(len(P)):
            a, b = P[i], P[(i + 1) % len(P)]; ia, ib = sign * (a[axis] - lim) >= 0, sign * (b[axis] - lim) >= 0
            if ia: out.append(a)
            if ia != ib: t = (lim - a[axis]) / (b[axis] - a[axis]); out.append([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])])
        return out
    P = half([list(p) for p in poly], 1, lo)
    return half(P, -1, hi) if P else []


def rects_of(poly):   # axis-aligned rectangles that cover a footprint: one when it is (nearly) axis-aligned, slices otherwise
    b = bbox(poly); w, d = b[2] - b[0], b[3] - b[1]
    if w * d <= 1.3 * area(poly) + 4: return [b]
    axis = 0 if w >= d else 1; lo, hi = b[axis], b[axis + 2]; n = max(2, math.ceil((hi - lo) / 2.5)); out = []
    for k in range(n):
        c = clip_slab(poly, axis, lo + (hi - lo) * k / n, lo + (hi - lo) * (k + 1) / n)
        if len(c) >= 3: out.append(bbox(c))
    return out


def face_vec(b, poly):
    g = {'N': (0, 1), 'S': (0, -1), 'E': (1, 0), 'W': (-1, 0)}.get(b['face'])
    if g: v = np.array([g[0] * R_E + g[1] * R_N, g[0] * D_E + g[1] * D_N])
    else:   # no side given: across the short side, towards the middle of the site
        (cx, cy), (w, h), ang = cv2.minAreaRect(np.array(poly, np.float32)); a = math.radians(ang + (0 if w < h else 90)); v = np.array([math.cos(a), math.sin(a)])
        if np.dot(v, np.array(en2sim(200, 100)) - (cx, cy)) < 0: v = -v
    return [round(float(x), 2) for x in v / np.linalg.norm(v)]


NAMES = '--names' in sys.argv     # keep the stands' real (brand) names and label every stall; off by default, the module is served and tracked
LABELS_T2 = {'Ultra VIP': 'Ultra VIP', 'Hype Play': 'Play zone', 'Ferris Wheel': 'Ferris wheel', 'Fly Tower': 'Fly Tower', 'Enterprise': 'Enterprise', 'Pendul': 'Pendul',
             'Nibiru Space Theater': 'Space Theater', 'LIDL': 'Supermarket', 'Energy Games Roller Rink': 'Roller rink', 'Cort Medical': 'Medical tent',
             'WC': 'WC', 'WC 1': 'WC', 'Poarta Acces 1': 'Entrance 1', 'Poarta Acces 2': 'Entrance 2', 'Basketball Court': 'Basketball', 'Parc de distracții': 'Amusement park',
             'Scena 01': 'Beer Garden stage', 'Medical': 'First aid'}
LABELS_T1 = {'Center Stage': 'B · Essence Stage', 'Scena 02': 'C · NIBIRU Arena', 'The Fool': 'D · The Fool Stand-up Comedy'}


def match_cups(barfoot):   # each drinks icon of the festival map -> the nearest official drinks stand within 30 m, one icon per stand
    pairs = sorted((math.hypot(*(np.array(mfit(*p)) - centre(f['poly']))), cup, f['id']) for cup, p in CUPS.items() for f in barfoot)
    out, used = {c: (None, None) for c in CUPS}, set()
    for d, cup, fid in pairs:
        if d > 30: break
        if out[cup][0] is None and fid not in used: out[cup] = (fid, round(d, 1)); used.add(fid)
    return out


def build():
    st = STAGE
    stage = {'deck': rect(*st['deck']), 'deck_h': st['deck_h'], 'led_wall': rect(*st['led_wall']), 'led_h': st['led_h'], 'roof': rect(*st['roof']), 'roof_h': st['roof_h'],
             'runway': rect(*st['runway']), 'runway_h': st['runway_h'], 'runway_tip': {'c': m(*st['runway_tip'][0]), 'r': mm(st['runway_tip'][1])},
             'wings': [{'rect': rect(*r), 'h': h} for r, h in st['wings']]}
    orig = {}     # official name -> footprint
    foot, boxes, bars, labels = [], [], [], [{'text': 'A · Beach, Please! Stage', 'pos': [0.0, round(stage['deck'][3] / 2, 1)], 'h': st['roof_h'] + 3, 'tier': 1}]
    for b in BUILDINGS:
        if b['model'] in SKIP_MODELS or b['name'] == 'Camping': continue
        p = spoly(b['en']); k = kind_of(b); h = HEIGHTS.get(b['name'], 2.6 if k == 'topup' else b['h']); c = [round(float(v), 2) for v in centre(p)]
        fid = 'n' + b['id']
        t = 1 if b['name'] in LABELS_T1 else 2 if b['name'] in LABELS_T2 else 3 if k == 'bar' and b['name'].startswith('BAR') else 0 if k in ('service', 'topup') else 4
        text = LABELS_T1.get(b['name']) or LABELS_T2.get(b['name']) or (b['name'] if t == 3 or NAMES else '')
        foot.append({'id': fid, 'name': text, 'kind': k, 'h': h, 'poly': p}); orig.setdefault(b['name'], foot[-1])
        for i, r in enumerate(rects_of(p)): boxes.append({'id': fid + ('' if i == 0 else '_%d' % i), 'kind': k, 'rect': r, 'h': h})
        if k == 'bar' and b['name'].startswith('BAR'): bars.append({'id': 'bar' + b['name'][4:6], 'name': b['name'][:6], 'pos': c, 'faces': face_vec(b, p), 'poly': p, 'fid': fid})
        if t and text: labels.append({'text': text, 'pos': c, 'h': round(h + 2.5, 1), 'tier': t})
    for i, n, k, r, h in FEST_BOXES:
        rr = grect(r, VIP_ANCHOR); foot.append({'id': i, 'name': n, 'kind': k, 'h': h, 'poly': rpoly(rr)}); boxes.append({'id': i, 'kind': k, 'rect': rr, 'h': h})
    labels.append({'text': 'VIP', 'pos': [round((foot[-2]['poly'][0][0] + foot[-1]['poly'][1][0]) / 2, 1), round(float(centre(foot[-2]['poly'])[1]), 1)], 'h': 12, 'tier': 2})
    for i, n, p, f in FEST_BARS:
        g = grect((p[0], p[1], p[0], p[1]), VIP_ANCHOR); c = [g[0], g[1]]; bars.append({'id': i, 'name': n, 'pos': c, 'faces': {'E': [-1, 0], 'W': [1, 0]}[f], 'poly': rpoly([c[0] - 0.6, c[1] - 4, c[0] + 0.6, c[1] + 4]), 'festival_map': True})
        labels.append({'text': n, 'pos': c, 'h': 6.0, 'tier': 3})
    for cup, (who, dist) in match_cups([f for f in foot if f['kind'] == 'bar']).items():     # icons with no official drinks stand nearby stay as bars at their map position
        if who is None and cup not in [b[0] for b in FEST_BARS]:
            c = mfit(*CUPS[cup]); n = {'north_w': 'Bar · rides', 'arena_w': 'Bar · arena west', 'standup': 'Bar · stand-up'}.get(cup, 'Bar · ' + cup.replace('_', ' '))
            bars.append({'id': 'fest_' + cup, 'name': n, 'pos': c, 'faces': [0, -1], 'poly': rpoly([c[0] - 4, c[1] - 0.8, c[0] + 4, c[1] + 0.8]), 'festival_map': True})
            labels.append({'text': n, 'pos': c, 'h': 6.0, 'tier': 3})
    bg = next(b for b in BUILDINGS if b['name'] == 'Beer Garden'); labels.append({'text': 'Beer Garden', 'pos': [round(float(v), 1) for v in centre(spoly(bg['en']))], 'h': 6.0, 'tier': 2})
    for text, px in (('Q · Eclipse Music Spot', (960, 619)), ('R · Domeniile Mitroi', (659, 349)), ('S · The Bus', (500, 661))):     # the festival map's own legend
        labels.append({'text': text, 'pos': mfit(*px), 'h': 7.0, 'tier': 2})
    seen = {v[0] for v in match_cups([f for f in foot if f['kind'] == 'bar']).values()}
    for b in bars: b.setdefault('festival_map', b.pop('fid', None) in seen)     # False: an official bar with no drinks icon on the festival's own map
    bars.sort(key=lambda b: b['id'])

    # trees and the two domes; the planet sculptures of the resort's "planet museum" stood on the main field after the festival, so they are left out
    rng = np.random.default_rng(11); trees = []
    for t in TREES_EN:
        x, y = en2sim(*t['en']); trees.append([round(x, 1), round(y, 1), round(float(rng.uniform(5, 7) if t['type'] == 't' else rng.uniform(6.5, 9.5)), 1)])
    domes = [{'id': 'dome_%d' % i, 'c': [round(v, 1) for v in en2sim(*p['en'])], 'r': 6.0, 'h': p['h']} for i, p in enumerate(q for q in PROPS if q['type'] == 'dome')]

    # the site = everything the geometry draws apart from the camping field, the access roads and the railway
    core = np.array([p for f in foot for p in f['poly']]); cb = [core[:, 0].min() - 30, core[:, 1].min() - 30, core[:, 0].max() + 30, core[:, 1].max() + 30]
    surfaces = []
    for s in SURFACES:
        p = spoly(s['en']); bb = bbox(p)
        inside = bb[0] > cb[0] - 40 and bb[1] > cb[1] - 40 and bb[2] < cb[2] + 40 and bb[3] < cb[3] + 40
        surfaces.append({'type': s['type'], 'poly': p, 'site': bool(inside and s['type'] != 'rail')})
    surfaces.append({'type': 'cobble', 'poly': mpoly(FEST_PAVED['stage_apron']), 'site': True, 'festival': True})
    surfaces.append({'type': 'cobble', 'poly': mpoly(FEST_PAVED['runway_strip']), 'site': True, 'festival': True})
    k = 2.0; x0, y0 = cb[0] - 20, cb[1] - 20; W, H = int((cb[2] - cb[0] + 40) * k), int((cb[3] - cb[1] + 40) * k); mask = np.zeros((H, W), np.uint8)
    for s in surfaces:
        if s['site']: cv2.fillPoly(mask, [np.array([[(p[0] - x0) * k, (p[1] - y0) * k] for p in s['poly']], np.int32)], 255)
    for r in [stage['deck']] + [w['rect'] for w in stage['wings']] + [grect(b[3], VIP_ANCHOR) for b in FEST_BOXES]:
        cv2.fillPoly(mask, [np.array([[(p[0] - x0) * k, (p[1] - y0) * k] for p in rpoly([r[0] - 3, r[1] - 3, r[2] + 3, r[3] + 3])], np.int32)], 255)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
    cnt = max(cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=cv2.contourArea)
    outline = [[round(float(p[0][0]) / k + x0, 1), round(float(p[0][1]) / k + y0, 1)] for p in cv2.approxPolyDP(cnt, 1.6, True)]
    ob = bbox(outline); bounds = [math.floor(ob[0]) - 14, math.floor(ob[1]) - 14, math.ceil(ob[2]) + 14, math.ceil(ob[3]) + 14]

    plaza = surf_at('path', (622, 959))['en']; pc = en2sim(*centre(plaza)); pr = float(np.ptp(np.array(plaza)[:, 0])) / 2
    node = en2sim(*centre(surf_at('grass', (731, 1844))['en']))
    rail = next(s for s in SURFACES if s['type'] == 'rail')['en']; rail = [[round(v, 1) for v in en2sim(*p)] for p in rail[:len(rail) // 2]]
    lat, lon = LAT0 + O_N / M_N * 1e-6, LON0 + O_E / M_E * 1e-6

    # ---- what the crowd model simulates here (see the README): a front pen around the catwalk, a block behind it, two live bar queues
    va = next(b for b in bars if b['id'] == 'vip_a'); c1 = (round(min(q[0] for q in va['poly']) - 1.0, 1), round(va['pos'][1], 1))     # the queue ends at VIP bar 1's face towards the field
    b12 = orig['BAR 12']; cy2 = round(float(centre(b12['poly'])[1]), 1)
    xf = round(max(p[0] for p in clip_slab(b12['poly'], 1, cy2 - 6, cy2 + 6)), 1)        # the bar's face towards the field, where the queue stands
    sim = {
        'area': [-150, -210, 125, 40],
        'pen': {'w': 40, 'd': 46, 'min_w': 20, 'max_w': 58, 'min_d': 46, 'max_d': 60},     # wider would run into the LED wings
        'back': [[-40, -86], [40, -86], [40, -62], [-40, -62]],
        'limits': {'front': 2400, 'back': 2000, 'total': 4500},
        'defaults': {'front': 1500, 'back': 1100, 'total': 3300, 'barFill': 14, 'penW': 40, 'penD': 46},
        'counters': [{'name': 'bar1', 'bars': ['vip_a'], 'cx': c1[0], 'cy': c1[1], 'sx': 0.8, 'sy': 8.0},
                     {'name': 'bar2', 'bars': ['bar12'], 'cx': round(xf + 0.5, 1), 'cy': cy2, 'sx': 0.8, 'sy': 12.0}],
        'queues': [{'name': 'bar1', 'y0': round(c1[1] + 1.5, 1), 'dy': -1.0, 'xa': round(c1[0] - 1.2, 1), 'xb': round(c1[0] - 12.4, 1), 'lanes': 4, 'serve': [round(c1[0] - 0.4, 1), round(c1[1] + 1.5, 1)]},
                   {'name': 'bar2', 'y0': round(cy2 + 1.5, 1), 'dy': -1.0, 'xa': round(xf + 1.7, 1), 'xb': round(xf + 11.0, 1), 'lanes': 4, 'serve': [round(xf + 0.9, 1), round(cy2 + 1.5, 1)]}],
        'side_rects': [[-84, -80, -44, -12], [44, -44, 100, -12], [-60, -150, 26, -96], [-90, -150, -66, -20]],
        'entrance': [round(node[0], 1), round(node[1], 1)],
        'sit_area': [-38, -85, 38, -68],
        'performers': [[-8, 6], [-3, 9], [5, 7], [-14, 11], [12, 5], [0, 3]],
    }
    return {
        'name': 'beachplease', 'title': 'Beach, Please! 2026 site (NIBIRU, Costinesti)',
        'source': 'site geometry from the organiser\'s interactive map (nibiru.net/harta); main stage, catwalk, wings and VIP from the festival\'s 2026 map (sim/tools/bp_layout.py)',
        'm_per_map_px': S, 'map_origin_px': list(ORIGIN),
        'geo': {'lat': round(lat, 6), 'lon': round(lon, 6), 'bearing_y_deg': round(BEARING_Y, 1)},
        'bounds': bounds, 'outline': outline,
        'ground_image': {'src': 'assets/bp_ground.png', 'bounds': bounds, 'px_per_m': 4},
        'stage': stage, 'footprints': foot, 'boxes': boxes, 'rotated': [], 'domes': domes,
        'lawns': {}, 'paths': [], 'round_lawns': [],
        'paved': {'node_plaza': {'c': [round(pc[0], 1), round(pc[1], 1)], 'r': round(pr, 1)}, 'runway_strip': mpoly(FEST_PAVED['runway_strip']), 'stage_apron': mpoly(FEST_PAVED['stage_apron'])},
        'bars': bars,
        'entrances': [{'id': 'main', 'pos': [round(float(v), 1) for v in centre(orig['Poarta Acces 1']['poly'])]},
                      {'id': 'secondary', 'pos': [round(float(v), 1) for v in centre(orig['Poarta Acces 2']['poly'])]}],
        'roads': dict({'railway': rail}, **{k_: [mfit(*q) for q in v] for k_, v in ROADS_MAP.items()}),
        'sea': [[bounds[0] - 150, bounds[1] - 300], [bounds[0] - 1600, bounds[1] - 300], [bounds[0] - 1600, bounds[3] + 300], [bounds[0] - 150, bounds[3] + 300]],
        'trees': trees, 'labels': labels, 'sim': sim,
    }, surfaces


# ---------------------------------------------------------------- outputs
GROUND = {'surround': (62, 92, 58), 'sand': (226, 214, 170), 'concrete': (203, 200, 190), 'plaza': (228, 220, 198), 'path': (240, 234, 216), 'terrace': (220, 204, 172),
          'cobble': (206, 196, 184), 'grass': (64, 168, 62), 'rail': (84, 76, 68)}
ORDER = ['sand', 'concrete', 'plaza', 'path', 'terrace', 'grass', 'cobble', 'rail']


def paint(surfaces, P, im, aa=True):
    for t in ORDER:
        for s in surfaces:
            if s['type'] == t: cv2.fillPoly(im, [np.array([P(p) for p in s['poly']], np.int32)], GROUND[t][::-1], cv2.LINE_AA if aa else cv2.LINE_8)


def write_ground(data, surfaces):
    x0, y0, x1, y1 = data['bounds']; k = data['ground_image']['px_per_m']; ss = 2
    im = np.full((int((y1 - y0) * k * ss), int((x1 - x0) * k * ss), 3), GROUND['surround'][::-1], np.uint8)
    paint(surfaces, lambda p: ((x1 - p[0]) * k * ss, (p[1] - y0) * k * ss), im)            # image left = +x (west), image top = -y (north)
    im = cv2.resize(im, (im.shape[1] // ss, im.shape[0] // ss), interpolation=cv2.INTER_AREA)
    out = os.path.join(ROOT, 'sim', 'assets', 'bp_ground.png'); os.makedirs(os.path.dirname(out), exist_ok=True); cv2.imwrite(out, im); return out


def write_js(data):
    out = os.path.join(ROOT, 'sim', 'src', 'site_bp_data.js')
    body = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    for key in ('"geo"', '"bounds"', '"outline"', '"ground_image"', '"stage"', '"footprints"', '"boxes"', '"rotated"', '"domes"', '"lawns"', '"paved"', '"bars"', '"entrances"', '"roads"', '"sea"', '"trees"', '"labels"', '"sim"'):
        body = body.replace(',' + key + ':', ',\n' + key + ':', 1)
    for key in ('{"id":', '{"text":'): body = body.replace(key, '\n ' + key)
    with open(out, 'w', encoding='utf-8', newline='\n') as f:
        f.write('// Beach, Please! 2026 site in simulator metres. GENERATED by sim/tools/bp_layout.py: change it there, not here.\n'
                '// Frame: origin at the centre of the main stage\'s front edge, +y towards the stage, +x to the right of someone facing the stage\n'
                '// The axes follow the resort\'s building grid, so the main stage is square to the NIBIRU Arena stage and the buildings\n'
                '// (the festival map\'s "up" is roughly -y and its "left" roughly +x). Sources and method: the docstring of sim/tools/bp_layout.py.\n'
                'export const BP = ' + body + ';\n')
    return out


KCOL = {'stage': (176, 48, 170), 'bar': (240, 190, 40), 'building': (128, 82, 150), 'stalls': (206, 120, 196), 'toilets': (70, 70, 80), 'medical': (220, 70, 70),
        'gate': (30, 30, 30), 'topup': (120, 120, 120), 'service': (120, 110, 130), 'court': (60, 110, 190), 'wheel': (230, 120, 200), 'ride': (230, 120, 200)}


def draw(data, surfaces, path, scale=4.0, tiers=(1, 2, 3)):
    from PIL import Image, ImageDraw, ImageFont
    x0, y0, x1, y1 = data['bounds']; P = lambda p: ((x1 - p[0]) * scale, (p[1] - y0) * scale)
    im = np.full((int((y1 - y0) * scale), int((x1 - x0) * scale), 3), GROUND['surround'][::-1], np.uint8); paint(surfaces, P, im)
    I = lambda pts: [np.array([P(p) for p in pts], np.int32)]
    st = data['stage']
    for w in st['wings']: cv2.fillPoly(im, I(rpoly(w['rect'])), (90, 30, 80))
    cv2.fillPoly(im, I(rpoly(st['deck'])), (238, 190, 236)); cv2.fillPoly(im, I(rpoly(st['led_wall'])), (255, 60, 235)); cv2.fillPoly(im, I(rpoly(st['runway'])), (80, 220, 80))
    cv2.circle(im, tuple(int(v) for v in P(st['runway_tip']['c'])), int(st['runway_tip']['r'] * scale), (80, 220, 80), -1, cv2.LINE_AA)
    for f in data['footprints']: cv2.fillPoly(im, I(f['poly']), KCOL[f['kind']][::-1], cv2.LINE_AA); cv2.polylines(im, I(f['poly']), True, (40, 30, 40), 1, cv2.LINE_AA)
    for b in data['bars']: cv2.fillPoly(im, I(b['poly']), KCOL['bar'][::-1], cv2.LINE_AA); cv2.polylines(im, I(b['poly']), True, (20, 20, 20), 1, cv2.LINE_AA)
    for d in data['domes']: cv2.circle(im, tuple(int(v) for v in P(d['c'])), int(d['r'] * scale), (230, 83, 243), -1, cv2.LINE_AA)
    for t in data['trees']: cv2.circle(im, tuple(int(v) for v in P(t)), int(1.6 * scale), (40, 96, 34), -1, cv2.LINE_AA)
    cv2.polylines(im, I(data['outline']), True, (255, 255, 255), 1, cv2.LINE_AA)
    s = data['sim']; pen = s['pen']
    cv2.polylines(im, I(rpoly([-pen['w'] / 2, -1 - pen['d'], pen['w'] / 2, -1])), True, (0, 0, 255), 2); cv2.polylines(im, I(s['back']), True, (0, 140, 255), 2)
    for q in s['queues']: cv2.polylines(im, I(rpoly([min(q['xa'], q['xb']), q['y0'] - 4, max(q['xa'], q['xb']), q['y0']])), True, (0, 200, 255), 2)
    pil = Image.fromarray(im[:, :, ::-1]); d = ImageDraw.Draw(pil)
    def font(sz):
        try: return ImageFont.truetype('arialbd.ttf', sz)
        except Exception: return ImageFont.load_default()
    for L in sorted(data['labels'], key=lambda L: -L['tier']):
        if L['tier'] not in tiers: continue
        f = font({1: 17, 2: 13, 3: 12, 4: 9}[L['tier']]); x, y = P(L['pos']); w = d.textlength(L['text'], font=f); hh = f.size
        d.rounded_rectangle([x - w / 2 - 4, y - hh / 2 - 3, x + w / 2 + 4, y + hh / 2 + 3], 4, fill=(20, 20, 26) if L['tier'] != 3 else (60, 44, 0))
        d.text((x - w / 2, y - hh / 2 - 1), L['text'], fill=(255, 255, 255) if L['tier'] != 3 else (255, 214, 90), font=f)
    f = font(13); d.line([(20, pil.height - 24), (20 + 100 * scale, pil.height - 24)], fill=(255, 255, 255), width=3); d.text((20, pil.height - 20), '100 m', fill=(255, 255, 255), font=f)
    b = math.radians(data['geo']['bearing_y_deg'] + 180); ax, ay = pil.width - 50, 60     # image up is -y; north is that bearing turned back
    d.line([(ax, ay), (ax - 34 * math.sin(b), ay - 34 * math.cos(b))], fill=(255, 255, 255), width=3); d.text((ax - 34 * math.sin(b) - 4, ay - 34 * math.cos(b) - 16), 'N', fill=(255, 255, 255), font=f)
    pil.save(path); return pil


def checks(data):
    print('festival map -> official geometry: %.4f m per map px, map "down" fitted at bearing %.1f deg, origin %.6f N %.6f E' % (S, BEARING_FIT, data['geo']['lat'], data['geo']['lon']))
    print('resort grid: bearing %.2f deg mod 90 (the %d buildings range %.2f to %.2f); simulator +y at bearing %.2f deg, so the drawing is turned %.1f deg against the grid' % (
        GRID_MOD90, len(GRID_EACH), min(GRID_EACH), max(GRID_EACH), BEARING_Y, (BEARING_Y - BEARING_FIT + 180) % 360 - 180))
    for n in ('Scena 02', 'BAR 12', 'The Fool', 'Nibiru Space Theater'):
        (_, _), (w, h), a = cv2.minAreaRect(np.array(spoly(by_name(n)['en']), np.float32)); a = (a + 45) % 90 - 45; print('  %-22s long side %.2f deg off the simulator axes' % (n, a))
    pz = data['paved']['node_plaza']['c']; print('  round plaza on the main field: %.1f m off the catwalk line, %.1f m in front of the stage' % (pz[0], -pz[1]))
    for (mx, my), (e, n), what in CONTROL: fe, fn = map2en(mx, my); print('  %-36s residual %5.1f m' % (what, math.hypot(fe - e, fn - n)))
    barfoot = [f for f in data['footprints'] if f['kind'] == 'bar']; mc = match_cups(barfoot); nm = {b['id']: b['name'] for b in BUILDINGS}
    print('drinks icons on the festival map -> official drinks stands (within 30 m, one each):')
    for cup, (fid, d) in mc.items(): print('  %-12s -> %s' % (cup, 'none: kept as a festival bar at its map position' if fid is None else '%-28s %5.1f m' % (nm[fid[1:]], d)))
    got = {v[0] for v in mc.values()}
    print('official numbered bars with no icon on the festival map:', ', '.join(sorted(nm[f['id'][1:]] for f in barfoot if f['id'] not in got and nm[f['id'][1:]].startswith('BAR'))) or 'none')
    s = data['sim']; pen = s['pen']; zones = {'pen (max)': [-pen['max_w'] / 2, -1 - pen['max_d'], pen['max_w'] / 2, -1], 'back': bbox(s['back']), 'sit': s['sit_area']}
    for i, r in enumerate(s['side_rects']): zones['side %d' % i] = r
    for q in s['queues']: zones['queue ' + q['name']] = [min(q['xa'], q['xb']) - 0.5, q['y0'] - 4.5, max(q['xa'], q['xb']) + 0.5, q['y0'] + 0.5]
    obst = [(b['id'], b['rect']) for b in data['boxes']] + [('wing', w['rect']) for w in data['stage']['wings']] + [('tree', [t[0] - .4, t[1] - .4, t[0] + .4, t[1] + .4]) for t in data['trees']]
    for zn, z in zones.items():
        hit = [i for i, r in obst if r[0] < z[2] and r[2] > z[0] and r[1] < z[3] and r[3] > z[1]]
        if hit: print('  OVERLAP %-10s %s' % (zn, hit[:8]))
    a = s['area']; n = sum(1 for b in data['boxes'] if b['rect'][0] < a[2] and b['rect'][2] > a[0] and b['rect'][1] < a[3] and b['rect'][3] > a[1])
    print('footprints %d, obstacle rects %d (%d in the crowd area), bars %d, trees %d, labels %d, outline points %d, bounds %s' % (
        len(data['footprints']), len(data['boxes']), n, len(data['bars']), len(data['trees']), len(data['labels']), len(data['outline']), data['bounds']))


def compare(data, surfaces):   # the plan in the festival map's own pixel frame, over and beside the map
    mp = os.path.join(REF, 'map2026_mosaic.png')
    if not os.path.exists(mp): return
    mapim = cv2.imread(mp); H, W = mapim.shape[:2]; P = sim2map
    I = lambda pts: [np.array([P(p) for p in pts], np.int32)]
    over = (mapim * 0.75).astype(np.uint8)
    for s in surfaces:
        if s['type'] == 'grass': cv2.polylines(over, I(s['poly']), True, (255, 255, 255), 1, cv2.LINE_AA)
    for f in data['footprints']: cv2.polylines(over, I(f['poly']), True, (0, 255, 255) if f['kind'] != 'bar' else (0, 160, 255), 2 if f['kind'] in ('bar', 'stage') else 1, cv2.LINE_AA)
    st = data['stage']
    for r in [st['deck'], st['runway']] + [w['rect'] for w in st['wings']]: cv2.polylines(over, I(rpoly(r)), True, (255, 255, 0), 2, cv2.LINE_AA)
    cv2.imwrite(os.path.join(REF, 'check_plan_over_map.png'), over)
    plan = np.full((H, W, 3), GROUND['surround'][::-1], np.uint8); paint(surfaces, P, plan)
    for w in st['wings']: cv2.fillPoly(plan, I(rpoly(w['rect'])), (90, 30, 80))
    cv2.fillPoly(plan, I(rpoly(st['deck'])), (238, 190, 236)); cv2.fillPoly(plan, I(rpoly(st['runway'])), (80, 220, 80))
    cv2.circle(plan, tuple(int(v) for v in P(st['runway_tip']['c'])), int(st['runway_tip']['r'] / S), (80, 220, 80), -1, cv2.LINE_AA)
    for f in data['footprints']: cv2.fillPoly(plan, I(f['poly']), KCOL[f['kind']][::-1], cv2.LINE_AA)
    for b in data['bars']: cv2.fillPoly(plan, I(b['poly']), KCOL['bar'][::-1], cv2.LINE_AA)
    for t in data['trees']: cv2.circle(plan, tuple(int(v) for v in P(t)), 5, (40, 96, 34), -1, cv2.LINE_AA)
    cv2.imwrite(os.path.join(REF, 'check_plan_beside_map.png'), np.hstack([mapim, np.full((H, 12, 3), 255, np.uint8), plan]))


if __name__ == '__main__':
    data, surfaces = build()
    checks(data)
    print('wrote', write_js(data)); print('wrote', write_ground(data, surfaces))
    os.makedirs(os.path.join(ROOT, 'sim', 'evidence'), exist_ok=True)
    draw(data, surfaces, os.path.join(ROOT, 'sim', 'evidence', 'bp_plan.png')); print('wrote sim/evidence/bp_plan.png')
    compare(data, surfaces)
