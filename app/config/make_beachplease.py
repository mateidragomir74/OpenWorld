"""Writes app/config/festival.beachplease.json from the simulator's site data (sim/src/site_bp_data.js).

Run from the repo root:  .venv/Scripts/python.exe app/config/make_beachplease.py
The geometry (site outline, stage, footprints, bar counters, the pen) comes from the simulator file, so the app map and the 3D
site stay in step. Everything else (headcounts, prices, line-up, sponsors) is invented. tests/test_site_beachplease.py checks that
the committed JSON equals what this script produces.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SRC = ROOT / "sim" / "src" / "site_bp_data.js"
OUT = HERE / "festival.beachplease.json"

# crop window in simulator metres (x to the right of someone facing the stage, y towards the stage)
XMIN, XMAX, YMIN, YMAX = -215.0, 125.0, -150.0, 45.0
SCALE = 3.0                      # map px per metre
DETOUR, WALK_M_PER_MIN = 1.3, 75.0
MAX_POLYS = 80


def load_bp() -> dict:
    text = SRC.read_text(encoding="utf-8")
    body = text[text.index("export const BP =") + len("export const BP ="):].strip()
    return json.loads(body.rstrip(";").strip())


def to_map(x: float, y: float) -> list[float]:
    """Simulator metres -> map px. The festival plan has +x pointing left and +y pointing down."""
    return [round((XMAX - x) * SCALE, 1), round((y - YMIN) * SCALE, 1)]


def ground(bp: dict) -> dict:
    """The simulator's flat ground plan (grass, paths, paving) as the map's background picture: where it sits in map px.
    The picture is drawn like the map (+x left, +y down), so no flip is needed."""
    gi = bp["ground_image"]
    x0, y0, x1, y1 = gi["bounds"]
    return {"src": "/sim/" + gi["src"], "x": round((XMAX - x1) * SCALE, 1), "y": round((y0 - YMIN) * SCALE, 1),
            "width": round((x1 - x0) * SCALE, 1), "height": round((y1 - y0) * SCALE, 1)}


def rect(x0, y0, x1, y1) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def clip_window(poly: list[list[float]]) -> list[list[float]]:
    """Sutherland-Hodgman clip of a polygon (metres) to the crop window."""
    edges = [(lambda p: p[0] >= XMIN, lambda a, b: (XMIN, a[1] + (b[1] - a[1]) * (XMIN - a[0]) / (b[0] - a[0]))),
             (lambda p: p[0] <= XMAX, lambda a, b: (XMAX, a[1] + (b[1] - a[1]) * (XMAX - a[0]) / (b[0] - a[0]))),
             (lambda p: p[1] >= YMIN, lambda a, b: (a[0] + (b[0] - a[0]) * (YMIN - a[1]) / (b[1] - a[1]), YMIN)),
             (lambda p: p[1] <= YMAX, lambda a, b: (a[0] + (b[0] - a[0]) * (YMAX - a[1]) / (b[1] - a[1]), YMAX))]
    pts = [tuple(p) for p in poly]
    for inside, cut in edges:
        out = []
        for i, cur in enumerate(pts):
            prev = pts[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(cut(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(cut(prev, cur))
        pts = out
        if not pts:
            return []
    return [list(p) for p in pts]


def backdrop(bp: dict) -> list[dict]:
    items: list[dict] = []

    def add(kind: str, name: str, poly_m: list[list[float]], clip: bool = True) -> None:
        poly = clip_window(poly_m) if clip else poly_m
        if len(poly) >= 3:
            items.append({"kind": kind, "name": name, "poly": [to_map(x, y) for x, y in poly]})

    add("outline", "Site outline", bp["outline"])
    st = bp["stage"]
    add("stage", "A · Beach, Please! Stage", rect(*st["deck"]))
    add("path", "Runway", rect(*st["runway"]))
    for i, wg in enumerate(st["wings"], 1):
        add("building", f"Stage wing {i}", rect(*wg["rect"]))
    named, unnamed = [], []
    for f in bp["footprints"]:
        poly = clip_window(f["poly"])
        if len(poly) < 3:
            continue
        kind = f.get("kind") if f.get("kind") in ("stage", "bar") else "building"
        (named if f.get("name") else unnamed).append((kind, f.get("name", ""), poly))
    # keep every named footprint, then the biggest unnamed ones up to the cap
    def area(p):
        return abs(sum(p[i][0] * p[i - 1][1] - p[i - 1][0] * p[i][1] for i in range(len(p)))) / 2
    unnamed.sort(key=lambda t: -area(t[2]))
    room = max(0, MAX_POLYS - len(items) - len(named))
    for kind, name, poly in named + unnamed[:room]:
        add(kind, name, poly, clip=False)
    return items


def centroid(rect_m) -> tuple[float, float]:
    x0, y0, x1, y1 = rect_m
    return (x0 + x1) / 2, (y0 + y1) / 2


def build() -> dict:
    bp = load_bp()
    sim = bp["sim"]
    pen = sim["pen"]
    back = sim["back"]
    c1, c2 = sim["counters"][0], sim["counters"][1]
    # zones in simulator metres: id -> (name, kind, rect, capacity, start, camera_key, terminals, extras)
    z = [
        ("main_front", "Stage A · Front pen", "stage", (-pen["w"] / 2, -1 - pen["d"], pen["w"] / 2, -1), 2400, 900, "front", [],
         {"crowded": 0.54, "cleared": 0.42}),
        ("main_back", "Stage A · Field", "stage", (back[0][0], back[0][1], back[2][0], back[2][1]), 2400, 1100, "back", [], {}),
        ("bar_vip", "VIP bars", "bar", (c1["cx"] - 15.9, c1["cy"] - 8, c1["cx"] + 4.1, c1["cy"] + 8), 80, 20, None, ["V1", "V2", "V3"], {}),
        ("bar_12", "BAR 12", "bar", (c2["cx"] - 7.7, c2["cy"] - 8, c2["cx"] + 12.3, c2["cy"] + 8), 80, 20, None, ["T1", "T2", "T3"], {}),
        ("arena", "C · NIBIRU Arena", "stage", (-195, -34, -145, 6), 1500, 250, None, [], {}),
        ("bar_13", "BAR 13", "bar", (-131, -58, -110, -38), 200, 40, None, ["K1", "K2", "K3"], {}),
        ("ultra_vip", "Ultra VIP deck", "viewpoint", (-125, -28, -97, 0), 300, 40, None, [], {}),
    ]
    zones, cen = [], {}
    for zid, name, kind, r, cap, start, cam, terms, extra in z:
        x0, y0, x1, y1 = r
        cen[zid] = centroid(r)
        zones.append({"id": zid, "name": name, "kind": kind, "capacity": cap, "start": start, "camera_key": cam,
                      "terminals": terms, "area_m2": int(round(abs(x1 - x0) * abs(y1 - y0))), **extra,
                      "shape": [to_map(x, y) for x, y in rect(x0, y0, x1, y1)]})
    zones[0]["area_m2"] = 1840            # the pen is 40 m x 46 m
    walk: dict[str, dict[str, float]] = {}
    ids = [zz["id"] for zz in zones]
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            d = math.hypot(cen[a][0] - cen[b][0], cen[a][1] - cen[b][1])
            minutes = max(1.0, math.ceil(d * DETOUR / WALK_M_PER_MIN * 2) / 2)
            walk.setdefault(a, {})[b] = minutes
    base = json.loads((HERE / "festival.json").read_text(encoding="utf-8"))
    sponsors = []
    for s in base["sponsors"]:
        s = dict(s)
        if s.get("zone_id") not in ids:
            s["zone_id"] = None
        sponsors.append(s)
    timetable = []
    for s in base["timetable"]:
        s = dict(s)
        s["zone_id"] = "arena" if s.get("emerging") else "main_front"
        timetable.append(s)
    th = dict(base["thresholds"])
    th.update(offer_window_s=1800, time_limit_s=2400, escalate_every_s=300, cooldown_s=1200, max_walk_min=6, max_slots=120,
              offer_batch=90)
    return {
        "festival": "Beach, Please! 2026",
        "note": "Headcounts, prices, line-up and sponsors in this file are invented. Area names and geometry are the real ground "
                "(generated from sim/src/site_bp_data.js by app/config/make_beachplease.py).",
        "time_speed": 10,
        "map": {"width": int(round((XMAX - XMIN) * SCALE)), "height": int(round((YMAX - YMIN) * SCALE)),
                "ground": ground(bp), "backdrop": backdrop(bp)},
        "roles": {"main": "main_front", "deck": "ultra_vip", "idle_bar": "bar_12", "join": "main_back"},
        "zones": zones,
        "walk_minutes": walk,
        "thresholds": th,
        "tastes": base["tastes"],
        "venue_rewards": base["venue_rewards"],
        "sponsors": sponsors,
        "spend": base["spend"],
        "timetable": timetable,
        "organizer": base["organizer"],
        "feed": {
            "zone_map": {"front": "main_front", "back": "main_back", "bar1": "bar_vip", "bar2": "bar_12"},
            "receivers": {"R_front": "main_front", "R_back": "main_back", "R_bar1": "bar_vip", "R_bar2": "bar_12", "R_field": None},
            "terminal_map": {"B1-1": "V1", "B1-2": "V2", "B1-3": "V3", "B2-1": "T1", "B2-2": "T2", "B2-3": "T3"},
            "camera": "app/config/camera.beachplease.json",
            "stale_s": 6,
            "calm": {"front": 900, "back": 1100, "rush": 1.0, "transferTime": 6},      # the simulator's crowd when a page connects or on Reset
            "surge": {"front": 1800, "back": 600, "rush": 1.6, "transferTime": 2},    # "Surge at main stage" while the feed is live
        },
    }


def render(cfg: dict) -> str:
    """JSON with one line per list item for the long lists, so the file stays readable and diffs stay small."""
    parts = []
    for k, v in cfg.items():
        if isinstance(v, list):
            body = ",\n".join("    " + json.dumps(i, ensure_ascii=False) for i in v)
            parts.append(f'  {json.dumps(k)}: [\n{body}\n  ]')
        elif k == "map":
            bd = ",\n".join("      " + json.dumps(i, ensure_ascii=False) for i in v["backdrop"])
            head = ", ".join(f'{json.dumps(a)}: {json.dumps(b)}' for a, b in v.items() if a != "backdrop")
            parts.append(f'  "map": {{{head}, "backdrop": [\n{bd}\n    ]}}')
        elif k == "walk_minutes":
            body = ",\n".join(f"    {json.dumps(a)}: {json.dumps(r)}" for a, r in v.items())
            parts.append(f'  "walk_minutes": {{\n{body}\n  }}')
        else:
            parts.append(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}")
    return "{\n" + ",\n".join(parts) + "\n}\n"


def main() -> None:
    cfg = build()
    OUT.write_text(render(cfg), encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(cfg['zones'])} zones, {len(cfg['map']['backdrop'])} backdrop polygons")


if __name__ == "__main__":
    main()
