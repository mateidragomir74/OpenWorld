"""Capture the Beach, Please! feed-camera run (site beachplease, preset mast, clear, 1920x1080, 2 fps) into data/sim/bp_feedcam.

  python sim/bench/capture_feedcam.py [--sim-root PATH] [--run bp_feedcam]

capture.py opens the simulator page without `?site=beachplease`; this wrapper reuses its Session but opens the real site.
--sim-root runs the simulator from a copy of the sim folder (so edits in sim/src do not disturb a capture); output still goes to
<repo>/data/sim. Writes frames/, truth.csv, areas.json, people.jsonl, scenario.json (no video: the feed is a stream of JPEGs)."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ap = argparse.ArgumentParser()
ap.add_argument("--sim-root", default=str(REPO / "sim"))
ap.add_argument("--run", default="bp_feedcam")
ap.add_argument("--scenario", default=str(Path(__file__).resolve().parent / "scenarios" / "beachplease_feedcam.json"))
a = ap.parse_args()
sim_root = Path(a.sim_root).resolve()
os.environ["SIM_DATA"] = str(REPO / "data" / "sim")
sys.path.insert(0, str(sim_root / "bench"))
import capture as C  # noqa: E402

C.DATA = REPO / "data" / "sim"
scn = json.loads(Path(a.scenario).read_text())
with C.Session(1920, 1080) as s:
    s.open("site=beachplease")
    print("GPU:", s.gpu(), "site:", s.eval("sim.params ? sim.params.site : 'n/a'"), flush=True)
    t0 = time.time()
    s.eval(f"sim.play({json.dumps(scn)}, {json.dumps(a.run)})")
    st, secs = s.wait_play(a.run)
    info = {"run": a.run, "frames": st["frame"], "seconds": secs, "errors": list(s.errors), "sim_root": str(sim_root)}
    (C.DATA / a.run / "capture_info.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))
