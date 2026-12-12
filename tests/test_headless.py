"""Headless crowd runs with simulated payments and app GPS (sim/tools/headless.mjs): durations from phases, identical crowd
to the browser capture, sensors never changing the crowd. Skipped when node is not installed."""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
HEADLESS = REPO / "sim" / "tools" / "headless.mjs"
STD = REPO / "sim" / "bench" / "scenarios" / "standard_45s.json"
EVENING = REPO / "sim" / "bench" / "scenarios" / "evening.json"
RES_4K = REPO / "data" / "sim" / "res_4k"

pytestmark = pytest.mark.skipif(NODE is None, reason="node not installed")


def run(scenario: Path, out: Path | None, *args: str) -> subprocess.CompletedProcess:
    cmd = [NODE, str(HEADLESS), str(scenario), "--quiet", *args]
    if out is not None:
        cmd += ["--out", str(out)]
    return subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=180)


def test_phases_set_the_duration_and_move_their_events(tmp_path):
    p = tmp_path / "evening"
    r = run(EVENING, p, "--phase", "hold=30", "--phase", "calm=20")
    assert r.returncode == 0, r.stderr
    res = json.loads((p / "scenario_resolved.json").read_text())
    ph = {x["name"]: x for x in res["phases"]}
    assert ph["calm"]["end_s"] == 20 and ph["hold"]["duration_s"] == 30
    assert res["duration_s"] == 20 + 60 + 30 + 90 + 180 + 60
    t_close = [e["t"] for e in res["timeline"] if e.get("set", {}).get("barFill2") == 0]
    assert t_close == [ph["bar2_closed"]["start_s"]]
    rows = list(csv.DictReader(open(p / "truth_zones.csv")))
    assert len(rows) == res["duration_s"]                 # one truth row per simulated second


def test_unknown_phase_is_refused(tmp_path):
    r = run(EVENING, None, "--phase", "encore=60")
    assert r.returncode != 0 and "unknown phase" in r.stderr


def test_sensors_do_not_change_the_crowd(tmp_path):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    assert run(STD, a).returncode == 0
    assert run(STD, b, "--no-sensors").returncode == 0
    assert run(STD, c, "--set", "sensors.gps.app_share=0.9", "--set", "sensors.gps.interval_s=5").returncode == 0
    h = [json.loads((x / "run.json").read_text())["crowd_hash_end"] for x in (a, b, c)]
    assert h[0] == h[1] == h[2]
    n_a = sum(1 for _ in open(a / "gps.csv")) - 1
    n_c = sum(1 for _ in open(c / "gps.csv")) - 1
    assert n_c > 5 * n_a                                  # more phones, more often


def test_payments_only_from_served_people(tmp_path):
    p = tmp_path / "e"
    assert run(EVENING, p).returncode == 0
    pay = list(csv.DictReader(open(p / "payments.csv")))
    rows = list(csv.DictReader(open(p / "truth_zones.csv")))
    last = rows[-1]
    for bar in ("bar1", "bar2"):
        n = sum(1 for x in pay if x["bar"] == bar and float(x["t"]) <= float(last["t"]) + 1e-9)
        assert n == int(last[f"paid_cum_{bar}"]) <= int(last[f"served_cum_{bar}"])
    # bar 2 is closed from the start of bar2_closed: no payment there after its queue has emptied
    res = json.loads((p / "scenario_resolved.json").read_text())
    ph = {x["name"]: x for x in res["phases"]}
    empty = next(int(r["t"]) for r in rows if float(r["t"]) >= ph["bar2_closed"]["start_s"] and int(r["queue_bar2"]) == 0)
    assert not [x for x in pay if x["bar"] == "bar2" and empty + 1 < float(x["t"]) < ph["bar2_open"]["start_s"]]


@pytest.mark.skipif(not (RES_4K / "truth.csv").exists(), reason="captured 4K run not on this machine")
def test_same_crowd_as_the_browser_capture():
    legacy = ("--set", "initial.legacyRules=1")      # res_4k was captured before the bar-queue fix of 12 Dec
    r = run(RES_4K / "scenario.json", None, "--check-truth", str(RES_4K / "truth.csv"), *legacy)
    assert r.returncode == 0, r.stdout + r.stderr
    r2 = run(STD, None, "--check-truth", str(RES_4K / "truth.csv"), *legacy)    # the phase-based copy of the same timeline
    assert r2.returncode == 0, r2.stdout + r2.stderr
    r3 = run(STD, None, "--check-truth", str(RES_4K / "truth.csv"))               # with the fix, bar queues (and so the crowd) differ
    assert r3.returncode == 3


def test_bars_keep_serving_while_people_queue(tmp_path):
    """Regression for the three queue bugs fixed on 12 Dec (queue jumping into the front slot, stale route to a moved-up
    slot, a walker stuck against a pen barrier): with people queueing, a bar is never silent for more than 40 s."""
    p = tmp_path / "long"
    assert run(EVENING, p, "--phase", "hold=600").returncode == 0
    pay = list(csv.DictReader(open(p / "payments.csv")))
    rows = list(csv.DictReader(open(p / "truth_zones.csv")))
    for bar in ("bar1", "bar2"):
        ts = [float(x["t"]) for x in pay if x["bar"] == bar] + [float(rows[-1]["t"])]
        stalls = [(a, b - a) for a, b in zip(ts, ts[1:])
                  if b - a > 40 and min(int(rows[int(s)]["queue_" + bar]) for s in range(int(a) + 1, int(b))) > 0]
        assert not stalls, f"{bar} silent with a queue: {stalls}"


BP_EVENING = REPO / "sim" / "bench" / "scenarios" / "beachplease_evening.json"
BP_DATA = REPO / "sim" / "src" / "site_bp_data.js"


def test_beachplease_site_runs_end_to_end(tmp_path):
    """The second site (the real Beach, Please! ground, true scale): outputs exist and say which site, counts are conserved,
    both bars take payments, and every GPS fix lies within 400 m of the site's geographic origin."""
    import math
    import re

    p = tmp_path / "bp"
    r = run(BP_EVENING, p)
    assert r.returncode == 0, r.stderr
    for name in ("run.json", "scenario_resolved.json", "truth_zones.csv", "payments.csv", "gps.csv", "gps_truth.csv", "zones_m.json"):
        assert (p / name).exists(), name
    assert json.loads((p / "run.json").read_text())["site"] == "beachplease"
    rows = list(csv.DictReader(open(p / "truth_zones.csv")))
    zones = ("side", "front", "back", "bar1", "bar2")
    assert all(sum(int(x[f"count_{z}"]) for z in zones) == int(x["total_on_site"]) for x in rows)   # everybody is in exactly one zone
    assert len({int(x["total_on_site"]) for x in rows}) == 1                                          # nobody arrives or leaves in this scenario
    pay = list(csv.DictReader(open(p / "payments.csv")))
    assert {x["bar"] for x in pay} == {"bar1", "bar2"} and min(sum(1 for x in pay if x["bar"] == b) for b in ("bar1", "bar2")) > 20
    geo = re.search(r'"geo":\s*\{[^}]*\}', BP_DATA.read_text())
    lat0, lon0 = (float(re.search(rf'"{k}":\s*(-?[\d.]+)', geo.group(0)).group(1)) for k in ("lat", "lon"))
    fixes = list(csv.DictReader(open(p / "gps.csv")))
    assert len(fixes) > 1000
    dy = max(abs(float(f["lat"]) - lat0) for f in fixes) * 111_320
    dx = max(abs(float(f["lon"]) - lon0) for f in fixes) * 111_320 * math.cos(math.radians(lat0))
    assert dx < 400 and dy < 400, (dx, dy)
    zj = json.loads((p / "zones_m.json").read_text())
    assert zj["origin"]["lat"] == pytest.approx(lat0) and zj["site_bounds_m"][0] < -100
