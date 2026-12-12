"""Bar judging on a 3 Hz series (every 5th frame) through the real Smoother."""
import numpy as np
from common import *
from app.sensing.counter import Smoother

def smooth_series(x):
    s = Smoother(window=7); return np.array([s.update(float(v)) for v in x], float)

def crossings(x, line):
    s = np.sign(np.asarray(x) - line); s[s == 0] = 1; return int(np.sum(s[1:] != s[:-1]))

def first_cross(t, x, line, up, t_lo, t_hi=1e9):
    for j in range(1, len(t)):
        if t_lo <= t[j] <= t_hi and ((up and x[j - 1] < line <= x[j]) or (not up and x[j - 1] >= line > x[j])): return float(t[j])
    return None

def judge(fr, est, T, areas_m2, cal_frames=()):
    """est: {'front': array, 'back': array} raw people estimates at frames fr. Returns dict of bars."""
    t = fr / FPS; tr = {k: T[f"{k}_count"][fr] for k in est}; ph = np.array([phase_of(x) for x in t])
    sm = {k: smooth_series(est[k]) for k in est}
    o = {}
    # ranking, by count and by density
    for nm, a, b, ta, tb in (("count", sm["front"], sm["back"], tr["front"], tr["back"]),
                             ("density", sm["front"] / areas_m2["front"], sm["back"] / areas_m2["back"], tr["front"] / areas_m2["front"], tr["back"] / areas_m2["back"])):
        ok = (a > b) == (ta > tb)
        o[f"ranking_{nm}"] = {**{p: round(float(ok[ph == p].mean()), 3) for p, _, _ in PHASES}, "all": round(float(ok.mean()), 3)}
    o["truth_front_fuller_by_count_share"] = {p: round(float((tr["front"] > tr["back"])[ph == p].mean()), 3) for p, _, _ in PHASES}
    hold_true = float(np.median(tr["front"][ph == "hold"])); crowded, cleared = 0.85 * hold_true, 0.75 * hold_true
    tf = T["front_count"]; tt = np.arange(len(tf)) / FPS
    tu = first_cross(tt, tf, crowded, True, 15, 45)
    mu = first_cross(t, sm["front"], crowded, True, 15, 60); mur = first_cross(t, est["front"], crowded, True, 15, 60)
    o["crowded"] = {"line": crowded, "truth_cross_s": tu, "smoothed_cross_s": mu, "lag_s": None if (tu is None or mu is None) else round(mu - tu, 2),
                    "raw_cross_s": mur, "smoothed_est_at_hold_end": float(sm["front"][(t >= 55) & (t < 60)].mean())}
    h = ph == "hold"
    o["hold"] = {"crossings_raw": crossings(est["front"][h], crowded), "crossings_smoothed": crossings(sm["front"][h], crowded),
                 "smoothed_range": [float(sm["front"][h].min()), float(sm["front"][h].max())], "raw_range": [float(est["front"][h].min()), float(est["front"][h].max())],
                 "share_smoothed_above_line": round(float((sm["front"][h] >= crowded).mean()), 3)}
    end = (t >= 75); hd = (t >= 55) & (t < 60)
    td = first_cross(tt, tf, cleared, False, 60); md = first_cross(t, sm["front"], cleared, False, 60)
    o["dispersal"] = {"true_hold_mean": float(tr["front"][hd].mean()), "true_end_mean": float(tr["front"][end].mean()),
                      "est_hold_mean_55_60": round(float(sm["front"][hd].mean()), 1), "est_end_mean_75_80": round(float(sm["front"][end].mean()), 1),
                      "est_drop": round(float(sm["front"][hd].mean() - sm["front"][end].mean()), 1),
                      "true_cross_cleared_s": td, "smoothed_cross_cleared_s": md, "cleared_line": cleared,
                      "est_end_below_cleared": bool(sm["front"][end].mean() < cleared)}
    jm = ~np.isin(fr, list(cal_frames))
    o["mape_smoothed"] = {k: {p: round(float(100 * np.mean(np.abs(sm[k] - tr[k])[(ph == p) & jm] / tr[k][(ph == p) & jm])), 1) for p, _, _ in PHASES} | {"all": round(float(100 * np.mean(np.abs(sm[k] - tr[k])[jm] / tr[k][jm])), 1)} for k in est}
    o["mape_raw"] = {k: {p: round(float(100 * np.mean(np.abs(est[k] - tr[k])[(ph == p) & jm] / tr[k][(ph == p) & jm])), 1) for p, _, _ in PHASES} for k in est}
    return o, sm
