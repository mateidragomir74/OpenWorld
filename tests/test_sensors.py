"""Tests of the sensor benchmark scorer (sim/bench/sensors.py) and the GPS / payment estimators it drives."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "sim" / "bench"))
sys.path.insert(0, str(REPO))
import sensors as sx  # noqa: E402
from app.sensing.gps import GpsZoneEstimator  # noqa: E402
from app.sensing.payments import BarActivity  # noqa: E402


def series(n=100, phases=None, **kw):
    t = np.arange(n, dtype=float)
    z = np.zeros(n)
    S = {"t": t, "phases": phases or [{"name": "a", "start_s": 0, "end_s": n}],
         "true": {k: z.copy() for k in sx.ZONES}, "est": {k: z.copy() for k in sx.ZONES},
         "queue": {b: np.ones(n) for b in sx.BARS}, "idle": {b: np.zeros(n, bool) for b in sx.BARS},
         "rate": {b: z.copy() for b in sx.BARS}, "pay_t": np.array([]), "pay_bar": np.array([])}
    S.update(kw)
    return S


def judge(spec, S):
    spec = {"id": "x", "label": "x", **spec}
    return sx.judge(spec, S)


# ---------------------------------------------------------------- metrics
def test_ranking_share_and_ties():
    S = series(10)
    S["true"]["front"][:] = [10, 10, 10, 10, 10, 10, 10, 10, 10, 10]
    S["true"]["back"][:] = [5, 5, 5, 5, 5, 5, 5, 5, 10, 10.2]      # last two are ties (< 5%)
    S["est"]["front"][:] = [9, 9, 9, 9, 1, 1, 1, 1, 0, 0]
    S["est"]["back"][:] = [1, 1, 1, 1, 9, 9, 9, 9, 5, 5]
    r = judge({"metric": "ranking_share", "zones": ["front", "back"], "min": 0.5}, S)
    assert r["value"] == 0.5 and r["details"]["ties_skipped"] == 2 and r["pass"]
    S["true"]["back"][:] = S["true"]["front"]
    r = judge({"metric": "ranking_share", "zones": ["front", "back"], "min": 0.5}, S)
    assert r["value"] is None and not r["pass"] and r["reason"] == "not exercised"


def test_mape_and_bias_with_phase_filter():
    S = series(4, phases=[{"name": "a", "start_s": 0, "end_s": 2}, {"name": "b", "start_s": 2, "end_s": 4}])
    S["true"]["front"][:] = [100, 100, 100, 0]
    S["est"]["front"][:] = [0, 0, 150, 2]
    r = judge({"metric": "mape_pct", "zone": "front", "phases": ["b"], "max": 100}, S)
    assert r["value"] == pytest.approx((50 + 200) / 2)           # truth 0 uses a floor of 1
    assert r["details"]["bias_pct"] == pytest.approx(100 * 26 / 50)
    r = judge({"metric": "mape_pct", "zone": "front", "phases": "all", "max": 10}, S)
    assert not r["pass"] and r["reason"].startswith("above")


def crowd_series():
    ph = [{"name": "ramp", "start_s": 0, "end_s": 20}, {"name": "hold", "start_s": 20, "end_s": 60}]
    S = series(60, phases=ph)
    S["true"]["front"][:] = np.where(np.arange(60) < 20, 0, 100)    # mean over hold 100 -> line 85 at share .85
    return S


SPEC = {"metric": "crowded_lag_s", "zone": "front", "line_share": 0.85, "packed_phase": "hold", "max": 10}


def test_crowded_lag_on_time_late_early_never():
    S = crowd_series()
    S["est"]["front"][:] = np.where(np.arange(60) < 25, 0, 100)
    r = judge(SPEC, S)
    assert r["value"] == 5 and r["pass"]
    S["est"]["front"][:] = np.where(np.arange(60) < 35, 0, 100)
    r = judge(SPEC, S)
    assert r["value"] == 15 and not r["pass"]
    S["est"]["front"][:] = 0
    r = judge(SPEC, S)
    assert r["value"] is None and r["reason"] == "never flagged"
    # early: estimate already above the line at the start of the hold phase, true crosses 3 s into hold
    S = crowd_series()
    S["true"]["front"][:] = np.where(np.arange(60) < 23, 0, 100)
    S["est"]["front"][:] = np.where(np.arange(60) < 20, 0, 100)
    assert judge(SPEC, S)["value"] == -3 and judge(SPEC, S)["pass"]
    r = judge({**SPEC, "max_early_s": 2}, S)
    assert not r["pass"] and "early" in r["reason"]
    # truth never crosses
    r = judge({**SPEC, "line_share": 1.5}, S)               # line above anything the truth reaches
    assert r["value"] is None and r["reason"] == "not exercised"


def test_flicker_counts_drops_after_flag_inside_phases():
    S = crowd_series()
    e = np.where(np.arange(60) < 22, 0, 100.0)
    e[30], e[40], e[41] = 10, 10, 10                                # two drops after the flag
    S["est"]["front"][:] = e
    spec = {"metric": "flicker_after_flag", "zone": "front", "line_share": 0.85, "packed_phase": "hold",
            "phases": ["hold"], "max": 0}
    r = judge(spec, S)
    assert r["value"] == 2 and not r["pass"]
    e[30], e[40], e[41] = 100, 100, 100
    S["est"]["front"][:] = e
    assert judge(spec, S)["value"] == 0 and judge(spec, S)["pass"]
    S["est"]["front"][:] = 0
    assert judge(spec, S)["reason"] == "never flagged"


def idle_series():
    S = series(100)
    for b in sx.BARS:
        S["queue"][b][:] = 5
    S["queue"]["bar1"][20:60] = 0                                   # 40 s spell
    S["queue"]["bar1"][70:80] = 0                                   # 10 s: too short
    return S


def test_idle_episodes_found_by_length():
    S = idle_series()
    assert sx._spells(S, "bar1", 30) == [(20, 59)]
    assert sx._spells(S, "bar1", 5) == [(20, 59), (70, 79)]
    assert sx._spells(S, "bar2", 5) == []


IDLE = {"metric": "idle_lag_s", "zones": ["bar1", "bar2"], "min_idle_s": 30, "max": 20}


def test_idle_lag_ok_late_missed_not_exercised():
    S = idle_series()
    S["idle"]["bar1"][35:70] = True
    r = judge(IDLE, S)
    assert r["value"] == 15 and r["pass"] and r["details"]["spells"][0]["lag"] == 15
    S["idle"]["bar1"][:] = False
    S["idle"]["bar1"][50:70] = True
    r = judge(IDLE, S)
    assert r["value"] == 30 and not r["pass"]
    S["idle"]["bar1"][:] = False
    r = judge(IDLE, S)
    assert not r["pass"] and r["reason"] == "missed"
    S["queue"]["bar1"][:] = 3
    r = judge(IDLE, S)
    assert r["value"] is None and r["reason"] == "not exercised"


def test_false_idle_respects_grace():
    S = series(100)
    S["queue"]["bar1"][:] = 0
    S["queue"]["bar1"][10:] = 4                                     # queue forms at t=10
    S["idle"]["bar1"][:] = False
    S["idle"]["bar1"][12:50] = True                                 # idle flag while queue 4
    spec = {"metric": "false_idle_s", "zones": ["bar1", "bar2"], "grace_s": 30, "max": 0}
    r = judge(spec, S)
    assert r["value"] == 9 and not r["pass"]                        # t = 41..49: age > 30
    assert judge({**spec, "grace_s": 60}, S)["value"] == 0
    assert judge({**spec, "grace_s": 5}, S)["value"] == 34          # t = 16..49 (age > 5)


def test_payments_per_bar_min_in_phases():
    ph = [{"name": "a", "start_s": 0, "end_s": 50}, {"name": "b", "start_s": 50, "end_s": 100}]
    S = series(100, phases=ph, pay_t=np.array([1, 2, 3, 60, 61.0]), pay_bar=np.array(["bar1", "bar1", "bar2", "bar1", "bar1"]))
    spec = {"metric": "payments_per_bar", "zones": ["bar1", "bar2"], "min": 2}
    r = judge(spec, S)
    assert r["value"] == 1 and not r["pass"] and r["details"]["per_bar"] == {"bar1": 4, "bar2": 1}
    assert judge({**spec, "phases": ["b"]}, S)["value"] == 0


# ---------------------------------------------------------------- GpsZoneEstimator
ZONES = {"front": [(-8, -14), (8, -14), (8, -1), (-8, -1)], "back": [(-16, -34), (16, -34), (16, -14), (-16, -14)]}


def test_gps_point_vs_soft():
    for assign, expect_all in (("point", True), ("soft", False)):
        g = GpsZoneEstimator(ZONES, assign=assign, expansion="share", assumed_share=1.0)
        g.add(0, "d", x=7.5, y=-8, accuracy_m=10)                    # inside front, near its edge
        p = g.estimate(1)["people"]
        assert (p["front"] == 1.0) is expect_all
        assert p["front"] + p["back"] + p["side"] == pytest.approx(1.0)
    assert 0 < p["front"] < 1 and p["side"] > 0                       # soft spread


def test_gps_window_expiry_and_accuracy_filter():
    g = GpsZoneEstimator(ZONES, window_s=30, max_accuracy_m=40, expansion="share", assumed_share=0.5)
    assert g.add(0, "a", x=0, y=-5, accuracy_m=10)
    assert not g.add(0, "b", x=0, y=-5, accuracy_m=80) and g.fixes_ignored == 1
    assert g.estimate(10)["people"]["front"] == pytest.approx(2.0)   # one phone / 0.5 share
    assert g.estimate(31)["people"]["front"] == 0.0                   # older than window
    assert not g.add(-5, "a", x=0, y=-5)                              # older than the device's latest fix


def test_gps_both_expansions():
    g = GpsZoneEstimator(ZONES, expansion="site_total")
    for i in range(4):
        g.add(0, f"d{i}", x=0, y=-5, accuracy_m=5)
    for i in range(4, 8):
        g.add(0, f"d{i}", x=0, y=-20, accuracy_m=5)
    e = g.estimate(1, site_total=800)
    assert e["factor"] == 100 and e["people"]["front"] == 400 and e["people"]["back"] == 400
    with pytest.raises(ValueError):
        g.estimate(1)
    s = GpsZoneEstimator(ZONES, expansion="share", assumed_share=0.25)
    s.add(0, "a", x=0, y=-5, accuracy_m=5)
    assert s.estimate(1)["people"]["front"] == 4.0


# ---------------------------------------------------------------- BarActivity
TERMS = {"bar1": {"terminals": ["T1", "T2"]}, "bar2": {"terminals": ["T3"]}}


def test_payments_gap_rule_and_startup():
    b = BarActivity(TERMS, rule="gap", idle_gap_s=45)
    assert not b.idle("bar1", 30) and not b.idle("bar2", 44)           # start-up period: never idle
    assert b.idle("bar1", 45)                                          # nothing yet, watched for 45 s
    b.add(50, "T1", 20)
    assert not b.idle("bar1", 94) and b.idle("bar1", 95)
    assert b.idle("bar2", 95)


def test_payments_rate_rule_and_unknown_terminal():
    b = BarActivity(TERMS, rule="rate", window_s=60, idle_below_per_min=2.0)
    for t in (10, 20, 30, 40):
        b.add(t, "T3", 5)
    assert not b.idle("bar2", 59)                                      # window not yet full
    assert b.rate("bar2", 60) == pytest.approx(4.0)
    assert not b.idle("bar2", 60)
    assert b.idle("bar2", 100)                                         # payments aged out of the 60 s window
    assert b.add(5, "ZZ", 9) is None and b.unknown_terminals == 1


# ---------------------------------------------------------------- end to end
@pytest.mark.skipif(shutil.which("node") is None, reason="node not found")
def test_end_to_end_standard_45s(tmp_path):
    out = tmp_path / "run"
    cmd = ["node", str(REPO / "sim" / "tools" / "headless.mjs"), str(REPO / "sim" / "bench" / "scenarios" / "standard_45s.json"),
           "--out", str(out), "--quiet"]
    subprocess.run(cmd, cwd=REPO, check=True, capture_output=True)
    run = sx.load_run(out)
    bench = REPO / "sim" / "bench" / "benchmarks" / "organizer.json"
    rep = sx.score_run(run, bench, plot=True)
    want = [b["id"] for b in json.loads(bench.read_text())["bars"]]
    saved = json.loads((out / "sensors_organizer.json").read_text())
    assert [b["id"] for b in saved["bars"]] == want
    assert (out / "sensors_organizer.png").stat().st_size > 5000 and (out / "sensors_organizer.md").exists()
    idle_bar = next(b for b in saved["bars"] if b["id"] == "pay_idle_flag")
    # the 45 s run has no idle spell: the bar must not pass, and it must say why
    assert idle_bar["pass"] is False and idle_bar["reason"] == "not exercised", idle_bar
