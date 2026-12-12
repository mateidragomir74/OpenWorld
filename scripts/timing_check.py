"""Time two things on the organizer's data feed, in real seconds, with a simulated crowd (no camera):
how long after a surge the front zone is flagged crowded, and how long after a bar goes quiet it is flagged idle.

The demo normally starts with the front already crowded and Bar Nord already idle, so this first moves the scene
to a calm state (front about 60% full, Bar Nord busy), waits for both flags to clear, and only then fires the events.
The app runs in this process with its real tick loop at the given speed.

  .venv/Scripts/python.exe scripts/timing_check.py [speed] [runs]
"""
import json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fastapi.testclient import TestClient  # noqa: E402
from app import server  # noqa: E402

SPEED = float(sys.argv[1]) if len(sys.argv) > 1 else 10.0
RUNS = int(sys.argv[2]) if len(sys.argv) > 2 else 5
ORG = "org-timing-check-123456"
app = server.create_app(fake=False, speed=SPEED, use_camera=False, tokens=("join-timing", ORG), upload_dir=ROOT / "data/work/timing_uploads")
out = {"speed": SPEED, "runs": []}
with TestClient(app) as c:
    c.cookies.set(server.COOKIE, ORG)
    S = app.state

    def zone(zid):
        return next(z for z in c.get("/api/snapshot").json()["zones"] if z["id"] == zid)

    def wait_flag(zid, flag, want, limit):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < limit:
            if bool(zone(zid).get(flag)) == want:
                return round(time.perf_counter() - t0, 2)
            time.sleep(0.05)
        return None

    for i in range(RUNS):
        c.post("/api/scenario/reset")
        with S.lock:
            sc, w = S.backend.scenario, S.backend.world
            sc._set_center("main_front", 0.60 * w.zones["main_front"].capacity)
            sc._set_center("bar_nord", 0.60 * w.zones["bar_nord"].capacity)
        calm = wait_flag("main_front", "crowded", False, 120)
        busy = wait_flag("bar_nord", "idle", False, 240)
        row = {"calm_state_reached": calm is not None and busy is not None,
               "front_fill_before": zone("main_front")["fill"], "bar_nord_fill_before": zone("bar_nord")["fill"]}
        if row["calm_state_reached"]:
            t0 = time.perf_counter(); c.post("/api/scenario/surge_main")
            red = wait_flag("main_front", "crowded", True, 120)
            row["seconds_to_crowded"] = red if red is None else round(time.perf_counter() - t0, 2)
            t0 = time.perf_counter(); c.post("/api/scenario/bar_nord_idle")
            idle = wait_flag("bar_nord", "idle", True, 240)
            row["seconds_to_idle"] = idle if idle is None else round(time.perf_counter() - t0, 2)
        out["runs"].append(row)
        print(row, flush=True)
(ROOT / "data/work").mkdir(parents=True, exist_ok=True)
(ROOT / "data/work/timing_check.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
