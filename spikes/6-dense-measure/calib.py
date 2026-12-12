"""Calibration helpers: monotone piecewise-linear map from one measure to PEOPLE through labelled anchor frames."""
import numpy as np
from scipy.stats import spearmanr

def fit_map(ms, ns):
    """anchors (measure, people) -> callable. Sorted by measure; linear extrapolation with the nearest segment's slope
    (floored at 0, estimate floored at 0). If two anchors have the same measure the later one is dropped."""
    o = np.argsort(ms); m = np.asarray(ms, float)[o]; n = np.asarray(ns, float)[o]
    keep = np.concatenate([[True], np.diff(m) > 1e-12]); m, n = m[keep], n[keep]
    def f(x):
        x = np.asarray(x, float)
        y = np.interp(x, m, n)
        if len(m) >= 2:
            s0 = (n[1] - n[0]) / (m[1] - m[0]); s1 = (n[-1] - n[-2]) / (m[-1] - m[-2])
            y = np.where(x < m[0], n[0] + s0 * (x - m[0]), y); y = np.where(x > m[-1], n[-1] + max(s1, 0) * (x - m[-1]), y)
        return np.maximum(y, 0)
    return f

def phase_mask(fr, a, b): return (fr / 15 >= a) & (fr / 15 < b)

def mape(est, tr): return float(100 * np.mean(np.abs(est - tr) / tr))
