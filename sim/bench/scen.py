"""The standard benchmark timeline, as scenario dicts for capture.py."""
from __future__ import annotations

CALM_S, SURGE_S, HOLD_S, DISP_S = 10, 10, 15, 10          # 45 s
PHASES = [("calm", 0, 10), ("surge", 10, 20), ("hold", 20, 35), ("dispersal", 35, 45)]
BACK_CALM, BACK_HOLD = 606, 270       # the pen fills from the back area; people near the stage move forward (spike 5 held 472 with people placed without collisions)


def standard_scenario(packed: int = 560, weather: str = "clear", camera: str = "mast", fps: int = 10, seed: int = 7, extra: dict | None = None) -> dict:
    calm = round(0.4 * packed)
    initial = {"front": calm, "back": BACK_CALM, "total": packed + BACK_CALM + 28 + 100, "weather": weather, "camPreset": camera, "energy": 0.5, "clump": 0.6, "rush": 1.6, "transferTime": 2}
    initial.update(extra or {})
    return {"seed": seed, "duration_s": CALM_S + SURGE_S + HOLD_S + DISP_S, "capture_fps": fps, "steps_per_second": 30, "initial": initial,
            "timeline": [{"t": CALM_S, "set": {"front": packed, "back": BACK_HOLD}},
                         {"t": CALM_S + SURGE_S + HOLD_S, "set": {"rush": 1.2}},
                         {"t": CALM_S + SURGE_S + HOLD_S, "action": "disperse", "share": 0.25}]}
