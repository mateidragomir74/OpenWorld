"""Score the payment and app-GPS sensors of a headless simulator run against exact truth.

  python sim/bench/sensors.py run <scenario.json> [--run NAME] [--phase hold=600 ...] [--scale 2] [--set k=v ...]
                                  [--bench FILE ...] [--est gps.assign=soft ...]
  python sim/bench/sensors.py score <run name or dir> [--bench FILE ...] [--est gps.window_s=30 ...] [--tag T]
  python sim/bench/sensors.py matrix [--spec sim/bench/sensor_matrix.json] [--resume]

A run is the folder written by sim/tools/headless.mjs (data/sim/<name>). The estimators are the app's own code
(app/sensing/gps.py, payments.py, counter.Smoother) and are used unchanged. A benchmark file (sim/bench/benchmarks/*.json) holds
the estimator settings and the bars (metric + threshold). Every metric is a function in METRICS; see the docstrings.

Time grid: the truth rows (one per simulated second). At each grid time T every gps fix and payment with t <= T has been fed
to the estimators, then the estimators are read. The estimator never sees gps_truth.csv.
Outputs per (run, bench): <run>/sensors_<bench>[_<tag>].json / .md / .png.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DATA = REPO / "data" / "sim"
BENCH_DIR = HERE / "benchmarks"
HEADLESS = REPO / "sim" / "tools" / "headless.mjs"
sys.path.insert(0, str(REPO))

from app.sensing.counter import Smoother  # noqa: E402
from app.sensing.geo import LocalFrame  # noqa: E402
from app.sensing.gps import GpsZoneEstimator  # noqa: E402
from app.sensing.payments import BarActivity  # noqa: E402

ZONES = ("front", "back", "bar1", "bar2")
BARS = ("bar1", "bar2")
SCORER_ONLY_GPS_KEYS = {"smooth_window"}
PHASE_COLORS = {"calm": "#e8f0e8", "surge": "#f6ecd6", "hold": "#e6e8f6", "dispersal": "#f3e0e0",
                "bar2_closed": "#e3eef0", "bar2_open": "#eef0dc"}
EXTRA_COLORS = ["#efe6f0", "#f0ece0", "#e0f0ea", "#f0e0ea"]
ZONE_COLOR = {"front": "#2a6fb0", "back": "#d9822b", "bar1": "#2a9d8f", "bar2": "#8e5bb5"}


# ------------------------------------------------------------------ settings
def parse_kv(items) -> dict:
    out = {}
    for s in items or []:
        k, _, v = s.partition("=")
        if not _:
            raise SystemExit(f"expected key=value, got {s!r}")
        try:
            out[k] = json.loads(v)
        except ValueError:
            out[k] = v
    return out


def apply_est(estimators: dict, overrides: dict) -> dict:
    est = copy.deepcopy(estimators)
    for key, v in (overrides or {}).items():
        sec, _, name = key.partition(".")
        if sec not in ("gps", "payments") or not name:
            raise SystemExit(f"--est key must be gps.<name> or payments.<name>, got {key!r}")
        est.setdefault(sec, {})[name] = v
    return est


# ------------------------------------------------------------------ run loading
def resolve_run_dir(run: str) -> Path:
    p = Path(run)
    if p.is_dir():
        return p
    if (DATA / run).is_dir():
        return DATA / run
    raise SystemExit(f"no run folder {run!r} (looked in {DATA})")


def _read_csv(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def load_run(run_dir: Path) -> dict:
    resolved = json.loads((run_dir / "scenario_resolved.json").read_text())
    zones = json.loads((run_dir / "zones_m.json").read_text())
    rows = _read_csv(run_dir / "truth_zones.csv")
    cols = {k: np.array([float(r[k]) for r in rows]) for k in rows[0]}
    gps = sorted(((float(r["t"]), r["device_id"], float(r["lat"]), float(r["lon"]), float(r["accuracy_m"]))
                  for r in _read_csv(run_dir / "gps.csv")), key=lambda r: r[0])
    pays = sorted(((float(r["t"]), r["terminal_id"], r["bar"], float(r["amount"]))
                   for r in _read_csv(run_dir / "payments.csv")), key=lambda r: r[0])
    return {"name": run_dir.name, "dir": run_dir, "phases": resolved["phases"], "duration_s": resolved["duration_s"],
            "terminals": resolved["sensors"]["payments"]["bars"], "zones": zones["zones"], "origin": zones["origin"],
            "truth": cols, "gps": gps, "payments": pays}


# ------------------------------------------------------------------ series (the estimators run over the time grid)
def compute_series(run: dict, est: dict) -> dict:
    """Run GpsZoneEstimator and BarActivity over the truth grid. Returns the series every metric reads."""
    t0 = time.time()
    truth = run["truth"]
    t = truth["t"]
    gcfg = {k: v for k, v in est.get("gps", {}).items() if k not in SCORER_ONLY_GPS_KEYS}
    smooth = int(est.get("gps", {}).get("smooth_window", 1))
    gps = GpsZoneEstimator(run["zones"], run["origin"], **gcfg)
    bars = BarActivity(run["terminals"], start_t=float(t[0]), **est.get("payments", {}))
    smoothers = {z: Smoother(window=smooth) for z in ZONES} if smooth > 1 else None
    n = len(t)
    est_p = {z: np.zeros(n) for z in ZONES}
    idle = {b: np.zeros(n, bool) for b in BARS}
    rate = {b: np.zeros(n) for b in BARS}
    active = np.zeros(n)
    gi = pi = 0
    G, P = run["gps"], run["payments"]
    for i, T in enumerate(t):
        while gi < len(G) and G[gi][0] <= T:
            _t, dev, lat, lon, acc = G[gi]
            gps.add(_t, dev, lat=lat, lon=lon, accuracy_m=acc)
            gi += 1
        while pi < len(P) and P[pi][0] <= T:
            bars.add(P[pi][0], P[pi][1], P[pi][3])
            pi += 1
        e = gps.estimate(float(T), site_total=float(truth["visitors"][i]) if gcfg.get("expansion", "site_total") == "site_total" else None)
        active[i] = e["active_phones"]
        for z in ZONES:
            v = e["people"].get(z, 0.0)
            est_p[z][i] = smoothers[z].update(v) if smoothers else v
        for b in BARS:
            idle[b][i] = bars.idle(b, float(T))
            rate[b][i] = bars.rate(b, float(T))
    return {"t": t, "phases": run["phases"], "true": {z: truth[f"count_{z}"] for z in ZONES}, "est": est_p,
            "queue": {b: truth[f"queue_{b}"] for b in BARS}, "idle": idle, "rate": rate,
            "pay_t": np.array([p[0] for p in P]), "pay_bar": np.array([p[2] for p in P]),
            "pay_amount": np.array([p[3] for p in P]), "active_phones": active,
            "visitors": truth["visitors"], "phones_reporting": truth["phones_reporting"],
            "fixes_ignored": gps.fixes_ignored, "fixes_used": gps.fixes_used, "unknown_terminals": bars.unknown_terminals,
            "series_wall_s": time.time() - t0}


# ------------------------------------------------------------------ helpers for metrics
def _mask(S: dict, phases, times=None) -> np.ndarray:
    t = S["t"] if times is None else np.asarray(times)
    if phases in (None, "all"):
        return np.ones(len(t), bool)
    m = np.zeros(len(t), bool)
    for p in S["phases"]:
        if p["name"] in phases:
            m |= (t >= p["start_s"]) & (t < p["end_s"])
    return m


def _phase_of(S: dict, T: float):
    for p in S["phases"]:
        if p["start_s"] <= T < p["end_s"]:
            return p
    return None


def _dt(S: dict) -> float:
    return float(np.median(np.diff(S["t"]))) if len(S["t"]) > 1 else 1.0


def _spells(S: dict, bar: str, min_idle_s: float) -> list[tuple[int, int]]:
    """Maximal runs of seconds with queue_<bar> == 0 that last at least min_idle_s: (first index, last index)."""
    q = S["queue"][bar]
    dt = _dt(S)
    out, i, n = [], 0, len(q)
    while i < n:
        if q[i] == 0:
            j = i
            while j + 1 < n and q[j + 1] == 0:
                j += 1
            if (j - i + 1) * dt >= min_idle_s:
                out.append((i, j))
            i = j + 1
        else:
            i += 1
    return out


def _crowd_cross(spec: dict, S: dict):
    """Returns (line, truth_i, est_i, reason). reason is set when the truth never crosses or the estimate never does."""
    z = spec["zone"]
    pm = _mask(S, [spec["packed_phase"]])
    if not pm.any():
        return None, None, None, "not exercised"
    line = spec["line_share"] * float(np.mean(S["true"][z][pm]))
    tr, es, t = S["true"][z], S["est"][z], S["t"]
    hits = np.nonzero(tr >= line)[0]
    if len(hits) == 0:
        return line, None, None, "not exercised"
    ti = int(hits[0])
    ph = _phase_of(S, t[ti])
    start = ph["start_s"] if ph else t[ti]
    cand = np.nonzero((t >= start) & (es >= line))[0]
    if len(cand) == 0:
        return line, ti, None, "never flagged"
    return line, ti, int(cand[0]), None


# ------------------------------------------------------------------ metrics: f(spec, S) -> (value, details, reason or None)
def m_mape_pct(spec, S):
    """Mean over the selected seconds of |est - true| / max(true, 1) x 100. Details: bias_pct."""
    z, m = spec["zone"], _mask(S, spec.get("phases"))
    tr, es = S["true"][z][m], S["est"][z][m]
    if not len(tr):
        return None, {}, "not exercised"
    mape = float(np.mean(np.abs(es - tr) / np.maximum(tr, 1)) * 100)
    bias = float(100 * np.mean(es - tr) / max(np.mean(tr), 1))
    return mape, {"bias_pct": bias, "seconds": int(m.sum())}, None


def m_ranking_share(spec, S):
    """Over seconds where |true_a - true_b| >= 5% of the larger, share where sign(est_a - est_b) == sign(true_a - true_b)."""
    a, b = spec["zones"]
    m = _mask(S, spec.get("phases"))
    ta, tb, ea, eb = S["true"][a][m], S["true"][b][m], S["est"][a][m], S["est"][b][m]
    usable = np.abs(ta - tb) >= 0.05 * np.maximum(ta, tb)
    used = int(usable.sum())
    det = {"seconds_used": used, "ties_skipped": int(len(ta) - used)}
    if used == 0:
        return None, det, "not exercised"
    ok = np.sign(ea - eb)[usable] == np.sign(ta - tb)[usable]
    return float(ok.mean()), det, None


def m_crowded_lag_s(spec, S):
    """Seconds from the true crossing of line (line_share x mean true count over packed_phase) to the estimate's.
    Negative = early. Estimate searched from the start of the phase holding the true crossing."""
    line, ti, ei, reason = _crowd_cross(spec, S)
    if reason:
        return None, {"line": line}, reason
    lag = float(S["t"][ei] - S["t"][ti])
    det = {"line": line, "truth_cross_t": float(S["t"][ti]), "est_cross_t": float(S["t"][ei])}
    if spec.get("max_early_s") is not None and lag < -spec["max_early_s"]:
        return lag, det, f"early by {-lag:.0f} s"
    return lag, det, None


def m_flicker_after_flag(spec, S):
    """Downward crossings of the line by the estimate after it was first raised, inside the selected phases."""
    line, ti, ei, reason = _crowd_cross(spec, S)
    if reason:
        return None, {"line": line}, reason
    es, m = S["est"][spec["zone"]], _mask(S, spec.get("phases"))
    cnt = 0
    for i in range(ei + 1, len(es)):
        if m[i] and es[i - 1] >= line and es[i] < line:
            cnt += 1
    return cnt, {"line": line, "est_cross_t": float(S["t"][ei])}, None


def m_idle_lag_s(spec, S):
    """Per true idle spell (queue 0 for >= min_idle_s): seconds until the estimator says idle. Value = worst lag."""
    spells, missed, lags = [], False, []
    for b in spec["zones"]:
        for i, j in _spells(S, b, spec["min_idle_s"]):
            hit = np.nonzero(S["idle"][b][i:j + 1])[0]
            lag = None if len(hit) == 0 else float(S["t"][i + hit[0]] - S["t"][i])
            spells.append({"bar": b, "start": float(S["t"][i]), "end": float(S["t"][j]), "lag": lag})
            if lag is None:
                missed = True
            else:
                lags.append(lag)
    det = {"spells": spells}
    if not spells:
        return None, det, "not exercised"
    if missed:
        return (max(lags) if lags else None), det, "missed"
    return max(lags), det, None


def m_false_idle_s(spec, S):
    """Seconds (summed over bars) where the estimator says idle while queue >= 1, and the queue has been >= 1 for more
    than grace_s continuously."""
    dt, total, per = _dt(S), 0.0, {}
    for b in spec["zones"]:
        q, idl, t = S["queue"][b], S["idle"][b], S["t"]
        run_start, n = None, 0
        for i in range(len(q)):
            if q[i] >= 1:
                if run_start is None:
                    run_start = t[i]
                if t[i] - run_start > spec["grace_s"] and idl[i]:
                    n += 1
            else:
                run_start = None
        per[b] = n * dt
        total += n * dt
    return total, {"per_bar": per}, None


def m_payments_per_bar(spec, S):
    """Minimum over the bars of payments inside the selected phases."""
    m = _mask(S, spec.get("phases"), S["pay_t"])
    per = {b: int(np.sum(m & (S["pay_bar"] == b))) for b in spec["zones"]}
    return min(per.values()), {"per_bar": per}, None


METRICS = {"mape_pct": m_mape_pct, "ranking_share": m_ranking_share, "crowded_lag_s": m_crowded_lag_s,
           "flicker_after_flag": m_flicker_after_flag, "idle_lag_s": m_idle_lag_s, "false_idle_s": m_false_idle_s,
           "payments_per_bar": m_payments_per_bar}


def judge(spec: dict, S: dict) -> dict:
    value, det, reason = METRICS[spec["metric"]](spec, S)
    ok = reason is None and value is not None
    if ok and spec.get("max") is not None and value > spec["max"]:
        ok, reason = False, f"above max {spec['max']}"
    if ok and spec.get("min") is not None and value < spec["min"]:
        ok, reason = False, f"below min {spec['min']}"
    if value is not None and isinstance(value, float):
        value = round(value, 4)
    out = {"id": spec["id"], "label": spec["label"], "metric": spec["metric"], "value": value, "pass": bool(ok),
           "limit": {k: spec[k] for k in ("min", "max", "max_early_s") if k in spec}, "details": det}
    if not ok:
        out["reason"] = reason or "fail"
    return out


# ------------------------------------------------------------------ diagnostics
def diagnostics(S: dict) -> dict:
    zone_err = {}
    for z in ZONES:
        def one(m):
            tr, es = S["true"][z][m], S["est"][z][m]
            if not len(tr):
                return None
            return {"mape_pct": round(float(np.mean(np.abs(es - tr) / np.maximum(tr, 1)) * 100), 2),
                    "bias_pct": round(float(100 * np.mean(es - tr) / max(np.mean(tr), 1)), 2)}
        zone_err[z] = {"all": one(np.ones(len(S["t"]), bool)),
                       **{p["name"]: one(_mask(S, [p["name"]])) for p in S["phases"]}}
    per_phase = {b: {p["name"]: int(np.sum(_mask(S, [p["name"]], S["pay_t"]) & (S["pay_bar"] == b))) for p in S["phases"]}
                 for b in BARS}
    return {"zone_error": zone_err, "mean_active_phones": round(float(S["active_phones"].mean()), 1),
            "true_app_coverage": round(float(np.mean(S["phones_reporting"] / np.maximum(S["visitors"], 1))), 4),
            "payments_per_phase": per_phase,
            "payments_total": {b: int(np.sum(S["pay_bar"] == b)) for b in BARS},
            "revenue": {b: round(float(S["pay_amount"][S["pay_bar"] == b].sum()), 2) for b in BARS},
            "gps_fixes_used": S["fixes_used"], "gps_fixes_ignored_by_accuracy_filter": S["fixes_ignored"],
            "payments_unknown_terminal": S["unknown_terminals"]}


# ------------------------------------------------------------------ scoring one (run, bench)
def load_bench(path) -> dict:
    p = Path(path)
    if not p.exists() and (BENCH_DIR / p.name).exists():
        p = BENCH_DIR / p.name
    return json.loads(p.read_text())


def default_benches() -> list[Path]:
    return sorted(BENCH_DIR.glob("*.json"))


def auto_tag(overrides: dict) -> str:
    return "_".join(f"{k.split('.')[-1]}-{v}" for k, v in overrides.items())


def score_run(run: dict, bench_path, est_over=None, tag: str | None = None, series_cache: dict | None = None,
              plot: bool = True) -> dict:
    t0 = time.time()
    bench = load_bench(bench_path)
    est = apply_est(bench["estimators"], est_over or {})
    key = json.dumps(est, sort_keys=True)
    cache = series_cache if series_cache is not None else {}
    if key not in cache:
        cache[key] = compute_series(run, est)
    S = cache[key]
    bars = [judge(b, S) for b in bench["bars"]]
    passes = sum(b["pass"] for b in bars)
    tag = tag if tag is not None else (auto_tag(est_over) if est_over else "")
    rep = {"run": run["name"], "bench": bench["name"], "tag": tag, "estimators": est, "overrides": est_over or {},
           "passes": passes, "total": len(bars), "summary": f"passes {passes} of {len(bars)}", "bars": bars,
           "diagnostics": diagnostics(S), "series_wall_s": round(S["series_wall_s"], 2)}
    stem = f"sensors_{bench['name']}" + (f"_{tag}" if tag else "")
    rep["files"] = {"json": f"{stem}.json", "md": f"{stem}.md", "png": f"{stem}.png"}
    if plot:
        make_plot(run, S, bench, rep, run["dir"] / rep["files"]["png"])
    rep["wall_s"] = round(time.time() - t0, 2)
    (run["dir"] / rep["files"]["json"]).write_text(json.dumps(rep, indent=1, default=float))
    (run["dir"] / rep["files"]["md"]).write_text(report_md(rep))
    return rep


def fmt_value(b: dict) -> str:
    v = b["value"]
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.2f}".rstrip("0").rstrip(".")
    return str(v)


def verdict_text(rep: dict) -> str:
    w = max(len(b["id"]) for b in rep["bars"])
    lines = [f"{rep['run']} / {rep['bench']}" + (f" [{rep['tag']}]" if rep["tag"] else "") + f": {rep['summary']}"]
    for b in rep["bars"]:
        lim = " ".join(f"{k}={v}" for k, v in b["limit"].items())
        lines.append(f"  {b['id']:<{w}}  {'PASS' if b['pass'] else 'FAIL'}  value={fmt_value(b):<8} {lim:<18} "
                     f"{b.get('reason', '')}")
    return "\n".join(lines)


def report_md(rep: dict) -> str:
    out = [f"# {rep['run']} / {rep['bench']}" + (f" [{rep['tag']}]" if rep["tag"] else "") + f": {rep['summary']}", "",
           "Simulated run. Estimators: " + json.dumps(rep["estimators"]), "",
           "| bar | value | limit | verdict | what |", "|---|---|---|---|---|"]
    for b in rep["bars"]:
        lim = ", ".join(f"{k} {v}" for k, v in b["limit"].items())
        out.append(f"| {b['id']} | {fmt_value(b)} | {lim} | {'pass' if b['pass'] else 'FAIL: ' + b.get('reason', '')} | {b['label']} |")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ plot
def make_plot(run: dict, S: dict, bench: dict, rep: dict, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, grid = "#333333", "#dddddd"
    t = S["t"]
    fig, axs = plt.subplots(3, 1, figsize=(11, 9.5), sharex=True, gridspec_kw={"height_ratios": [3, 3, 2]})
    extra = iter(EXTRA_COLORS)
    for ax in axs:
        for p in S["phases"]:
            c = PHASE_COLORS.get(p["name"]) or next(extra, "#eeeeee")
            ax.axvspan(p["start_s"], p["end_s"], color=c, alpha=.85, lw=0)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        ax.grid(axis="y", color=grid, lw=.6)
        ax.tick_params(colors=ink, labelsize=9)
    for p in S["phases"]:
        axs[0].text((p["start_s"] + p["end_s"]) / 2, 1.01, p["name"], transform=axs[0].get_xaxis_transform(),
                    ha="center", fontsize=9, color=ink)
    ax = axs[0]
    for z in ("front", "back"):
        ax.plot(t, S["true"][z], color=ZONE_COLOR[z], lw=1.8, label=f"{z} true (simulated)")
        ax.plot(t, S["est"][z], color=ZONE_COLOR[z], lw=1.4, ls="--", label=f"{z} app GPS estimate")
    for spec in bench["bars"]:
        if spec["metric"] == "crowded_lag_s":
            line, ti, ei, _r = _crowd_cross(spec, S)
            if line is not None:
                ax.axhline(line, color=ink, lw=.9, ls=":", label=f"crowded line {line:.0f} ({spec['zone']})")
                if ti is not None:
                    ax.plot([t[ti]], [line], marker="o", ms=7, color=ZONE_COLOR[spec["zone"]], mec="white", mew=1.5, ls="")
                if ei is not None:
                    ax.plot([t[ei]], [line], marker="D", ms=7, color=ZONE_COLOR[spec["zone"]], mec="white", mew=1.5, ls="")
            break
    ax.set_ylim(0, 1.3 * max(float(S["true"][z].max()) for z in ("front", "back")))
    ax.set_ylabel("people (simulated)", color=ink)
    ax.legend(loc="upper left", fontsize=8, frameon=False, ncol=2)
    ax = axs[1]
    ymax = max(1.0, float(max(S["queue"][b].max() for b in BARS)))
    for b in BARS:
        ax.plot(t, S["queue"][b], color=ZONE_COLOR[b], lw=1.8, label=f"{b} true queue (simulated)")
    ax.set_ylim(-0.42 * ymax, ymax * 1.08)
    ax.set_yticks([v for v in ax.get_yticks() if v >= 0])
    for k, b in enumerate(BARS):
        lo, hi = -0.12 * ymax - k * 0.14 * ymax, -0.02 * ymax - k * 0.14 * ymax
        ax.fill_between(t, lo, hi, where=S["idle"][b], step="post", color=ZONE_COLOR[b], alpha=.35, lw=0)
        ax.vlines(S["pay_t"][S["pay_bar"] == b], lo, hi, color=ZONE_COLOR[b], lw=1.0)
    from matplotlib.patches import Patch
    from matplotlib.lines import Line2D
    h, _l = ax.get_legend_handles_labels()
    h += [Patch(color="#999999", alpha=.35, label="estimator says idle (band, lower rows: bar1 then bar2)"),
          Line2D([0], [0], color="#555555", lw=1, label="payment (tick)")]
    ax.legend(handles=h, loc="upper left", fontsize=8, frameon=False, ncol=2)
    ax.set_ylabel("people in queue (simulated)", color=ink)
    ax = axs[2]
    for b in BARS:
        ax.plot(t, S["rate"][b], color=ZONE_COLOR[b], lw=1.6, label=f"{b} payments per minute (simulated)")
    ax.set_ylabel("payments per minute", color=ink)
    ax.set_xlabel("simulated time (s)", color=ink)
    ax.legend(loc="upper left", fontsize=8, frameon=False)
    ax.set_xlim(t[0], t[-1])
    fig.suptitle(f"{run['name']}  |  bench {bench['name']}  |  {rep['summary']}" + (f"  |  {rep['tag']}" if rep["tag"] else ""),
                 fontsize=12, color=ink, y=0.995)
    fig.tight_layout(rect=(0, 0, 1, 0.985))
    fig.savefig(path, dpi=110)
    plt.close(fig)


# ------------------------------------------------------------------ running headless
def run_headless(scenario: str, name: str, phases=None, scale=None, sets=None, quiet=True) -> Path:
    out = DATA / name
    cmd = ["node", str(HEADLESS), str(Path(scenario)), "--out", str(out)]
    for k, v in (phases or {}).items():
        cmd += ["--phase", f"{k}={v}"]
    if scale not in (None, 1):
        cmd += ["--scale", str(scale)]
    for k, v in (sets or {}).items():
        cmd += ["--set", f"{k}={json.dumps(v) if not isinstance(v, str) else v}"]
    if quiet:
        cmd.append("--quiet")
    r = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"headless failed ({r.returncode}):\n{r.stdout}\n{r.stderr}")
    return out


def benches_from(args) -> list[Path]:
    return [Path(b) for b in args.bench] if args.bench else default_benches()


def score_all(run_dir: Path, benches, est_over, tag) -> list[dict]:
    run, cache, reps = load_run(run_dir), {}, []
    for b in benches:
        rep = score_run(run, b, est_over, tag, cache)
        print(verdict_text(rep) + f"\n  (scored in {rep['wall_s']} s)\n")
        reps.append(rep)
    return reps


# ------------------------------------------------------------------ matrix
def short(b: dict) -> str:
    v = fmt_value(b)
    return f"{'ok' if b['pass'] else 'FAIL'} {v}" if b["value"] is not None else f"FAIL ({b.get('reason', '-')})"


def run_matrix(spec_path: Path, resume: bool) -> None:
    spec = json.loads(spec_path.read_text())
    benches = default_benches()
    evidence = HERE / "evidence"
    evidence.mkdir(exist_ok=True)
    rows = []   # (entry, {bench: report})
    for e in spec["entries"]:
        name = e["name"]
        run_name = e.get("run", name)
        tag = name if "run" in e else ""
        rdir = DATA / run_name
        stems = [f"sensors_{load_bench(b)['name']}" + (f"_{tag}" if tag else "") + ".json" for b in benches]
        if resume and all((rdir / s).exists() for s in stems):
            reps = {json.loads((rdir / s).read_text())["bench"]: json.loads((rdir / s).read_text()) for s in stems}
            print(f"[{name}] resumed")
        else:
            if "run" not in e and not (resume and (rdir / "run.json").exists()):
                print(f"[{name}] simulating ...", flush=True)
                run_headless(REPO / e["scenario"], run_name, e.get("phases"), e.get("scale"), e.get("set"))
            print(f"[{name}] scoring ...", flush=True)
            run, cache, reps = load_run(rdir), {}, {}
            for b in benches:
                rep = score_run(run, b, e.get("est") or None,
                                tag or None, cache)
                reps[rep["bench"]] = rep
        for rep in reps.values():
            print("  " + verdict_text(rep).splitlines()[0])
        if e.get("evidence"):
            src = rdir / next(iter(reps.values()))["files"]["png"]
            shutil.copy(src, evidence / f"sensors_{name}.png")
        rows.append((e, reps))
    (HERE / "SENSORS.md").write_text(matrix_md(rows, benches, spec))
    print("wrote", HERE / "SENSORS.md")


def matrix_md(rows, benches, spec) -> str:
    out = ["# Sensor benchmark: payments and app GPS (simulated)", "",
           spec.get("description", ""), "",
           "Every run is a simulated crowd (sim/tools/headless.mjs); truth is exact. Estimators are the app's own code, "
           "settings in sim/bench/benchmarks/*.json. Cell = verdict and measured value. Regenerate: "
           "`python sim/bench/sensors.py matrix`.", ""]
    for b in benches:
        bench = load_bench(b)
        ids = [x["id"] for x in bench["bars"]]
        out += [f"## Bench: {bench['name']}", "", bench.get("description", ""), "",
                "| run | passes | " + " | ".join(ids) + " |", "|---|---|" + "---|" * len(ids)]
        for e, reps in rows:
            rep = reps.get(bench["name"])
            if not rep:
                continue
            byid = {x["id"]: x for x in rep["bars"]}
            out.append(f"| {e['name']} | {rep['passes']}/{rep['total']} | " + " | ".join(short(byid[i]) for i in ids) + " |")
        out.append("")
        out += ["Bars:", ""] + [f"- `{x['id']}`: {x['label']} ({', '.join(f'{k} {v}' for k, v in x.items() if k in ('min', 'max', 'max_early_s'))})"
                                for x in bench["bars"]] + [""]
    out += ["## Diagnostics (first bench's settings)", "",
            "| run | app coverage | mean active phones | front MAPE hold % | front bias hold % | back MAPE % | payments bar1/bar2 | GPS fixes ignored |",
            "|---|---|---|---|---|---|---|---|"]
    for e, reps in rows:
        rep = next(iter(reps.values()))
        d = rep["diagnostics"]
        fe = d["zone_error"]["front"].get("hold") or {}
        be = d["zone_error"]["back"]["all"] or {}
        out.append(f"| {e['name']} | {d['true_app_coverage']:.2f} | {d['mean_active_phones']} | {fe.get('mape_pct', '-')} | "
                   f"{fe.get('bias_pct', '-')} | {be.get('mape_pct', '-')} | {d['payments_total']['bar1']}/{d['payments_total']['bar2']} | "
                   f"{d['gps_fixes_ignored_by_accuracy_filter']} |")
    out += ["", "## Entries", ""]
    for e, _r in rows:
        ex = {k: v for k, v in e.items() if k not in ("name", "evidence")}
        out.append(f"- `{e['name']}`: {json.dumps(ex)}")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ CLI
def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("scenario")
    r.add_argument("--run")
    r.add_argument("--phase", action="append", default=[])
    r.add_argument("--scale", type=float)
    r.add_argument("--set", action="append", default=[])
    r.add_argument("--bench", action="append")
    r.add_argument("--est", action="append", default=[])
    r.add_argument("--tag")
    s = sub.add_parser("score")
    s.add_argument("run")
    s.add_argument("--bench", action="append")
    s.add_argument("--est", action="append", default=[])
    s.add_argument("--tag")
    m = sub.add_parser("matrix")
    m.add_argument("--spec", default=str(HERE / "sensor_matrix.json"))
    m.add_argument("--resume", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        name = a.run or Path(a.scenario).stem
        phases = {k: float(v) for k, v in parse_kv(a.phase).items()}
        out = run_headless(a.scenario, name, phases, a.scale, parse_kv(a.set))
        score_all(out, benches_from(a), parse_kv(a.est), a.tag)
    elif a.cmd == "score":
        score_all(resolve_run_dir(a.run), benches_from(a), parse_kv(a.est), a.tag)
    else:
        run_matrix(Path(a.spec), a.resume)


if __name__ == "__main__":
    main()
