import json
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.sensing.counter import Smoother, ZoneCounter, count_in_areas

REPO = Path(__file__).resolve().parents[1]
CAMERA = json.loads((REPO / "app" / "config" / "camera.json").read_text())
FOOTAGE = REPO / CAMERA["source"]
SYN = json.loads((REPO / "app" / "config" / "camera.synthetic.json").read_text())
SYN_VIDEO = REPO / SYN["source"]
SYN_TRUTH = REPO / "data" / "synthetic" / "festival" / "truth.csv"


def test_polygon_assignment():
    areas = {"left": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]], "right": [[0.5, 0], [1, 0], [1, 1], [0.5, 1]],
             "small": [[0.1, 0.1], [0.2, 0.1], [0.2, 0.2], [0.1, 0.2]]}
    pts = np.array([[100, 100], [150, 150], [700, 500], [900, 900], [2000, 10]])  # frame 1000x1000, last is outside
    assert count_in_areas(pts, areas, 1000, 1000) == {"left": 2, "right": 2, "small": 2}
    assert count_in_areas(np.zeros((0, 2)), areas, 1000, 1000) == {"left": 0, "right": 0, "small": 0}


def test_smoother_median_and_dead_band():
    s = Smoother(window=5, band_abs=0.9, band_rel=0.0)
    assert s.update(10) == 10
    # a single spike is rejected by the median
    assert [s.update(v) for v in (10, 30, 10, 10)] == [10, 10, 10, 10]
    # jitter of one person never moves the published value
    s = Smoother(window=5, band_abs=1.5, band_rel=0.0)
    out = [s.update(v) for v in (20, 21, 20, 21, 20, 21, 20, 21)]
    assert set(out) == {20}
    # a real change gets through once the median follows
    out = [s.update(v) for v in (30, 30, 30, 30, 30)]
    assert out[-1] == 30


def test_smoother_static_scene_has_no_flicker():
    rng = np.random.default_rng(0)
    s = Smoother()
    series = [s.update(int(100 + rng.integers(-3, 4))) for _ in range(200)]
    steps = np.abs(np.diff(series))
    assert steps.max() <= 8  # no big jumps
    changes = int((steps > 0).sum())
    assert changes < 60  # raw noise would change on almost every update


def test_fit_map_through_anchors():
    from app.sensing.dense import fit_map
    f = fit_map([1, 371, 535, 686], [0, 224, 311, 560])
    assert float(f(371)) == 224 and float(f(686)) == 560
    assert 224 < float(f(450)) < 311                       # interpolated between anchors
    assert float(f(800)) > 560                              # extrapolated with the last slope
    assert float(f(0)) == 0                                 # never negative
    g = fit_map([629.1], [3740])                            # one anchor: straight line through the origin
    assert abs(float(g(314.55)) - 1870) < 1e-6


def test_headblob_config_is_checked():
    sq = [[0.1, 0.5], [0.4, 0.5], [0.4, 0.9], [0.1, 0.9]]
    with pytest.raises(ValueError):                          # size in metres is required
        ZoneCounter("0", {"a": sq}, method="headblob", headblob={})
    with pytest.raises(ValueError):                          # ground polygons must be quads
        ZoneCounter("0", {"a": sq + [[0.2, 0.95]]}, method="headblob", headblob={"size_m": {"a": [10, 10]}})
    with pytest.raises(ValueError):
        ZoneCounter("0", {"a": sq}, method="nope")


@pytest.mark.skipif(not SYN_VIDEO.exists() or not SYN_TRUTH.exists(), reason="simulated feed not present on this machine")
def test_headblob_estimate_follows_the_simulated_crowd():
    """On the rendered feed with exact counts: the people estimate is near the truth on frames that were NOT used
    for calibration (the anchors use 75, 345 and 675), and the front rises from calm to packed."""
    import csv
    from app.sensing.counter import _HeadBlobs
    hb = _HeadBlobs(SYN["areas"], SYN["headblob"])
    rows = list(csv.DictReader(open(SYN_TRUTH)))
    want = {150: None, 600: None}                           # 10 s (calm) and 40 s (packed)
    cap = cv2.VideoCapture(str(SYN_VIDEO))
    f = 0
    while cap.grab() and f <= max(want):
        if f in want:
            want[f] = hb.measure(cap.retrieve()[1])
        f += 1
    cap.release()
    (_, _, calm), (_, _, packed) = want[150], want[600]
    assert packed["front"] > calm["front"] * 1.5
    for fr, est in ((150, calm), (600, packed)):
        true = float(rows[fr]["front_count"])
        assert abs(est["front"] - true) / true < 0.20, (fr, est["front"], true)


@pytest.mark.skipif(not SYN_VIDEO.exists(), reason="simulated feed not present on this machine")
def test_headblob_area_resolution():
    """An area counted on a shrunk frame gives the same count as shrinking the whole frame; the other area keeps full
    resolution; blob points stay in 0..1 frame coordinates."""
    from app.sensing.counter import _HeadBlobs
    cfg = {k: v for k, v in SYN["headblob"].items() if k != "anchors"}
    cap = cv2.VideoCapture(str(SYN_VIDEO))
    cap.set(cv2.CAP_PROP_POS_FRAMES, 675)
    frame = cap.read()[1]
    cap.release()
    full = _HeadBlobs(SYN["areas"], cfg).measure(frame)[1]
    half = _HeadBlobs(SYN["areas"], {**cfg, "max_side": 1920}).measure(frame)[1]
    pts, mixed, _ = _HeadBlobs(SYN["areas"], {**cfg, "area_max_side": {"back": 1920}}).measure(frame)
    assert mixed == {"front": full["front"], "back": half["back"]}
    assert len(pts) and pts.min() >= 0 and pts.max() <= 1


@pytest.mark.skipif(not FOOTAGE.exists(), reason="footage not present on this machine")
def test_zone_counter_on_chosen_clip():
    zc = ZoneCounter(CAMERA["source"], CAMERA["areas"],
                     **{k: CAMERA[k] for k in ("overlay", "method", "headblob", "smooth_window", "loop_start_s")
                        if k in CAMERA})
    assert zc.latest()["counts"] == {}  # nothing before the first real update
    zc.start()
    try:
        deadline = time.time() + 60
        while time.time() < deadline and set(zc.latest()["counts"]) != set(CAMERA["areas"]):
            time.sleep(0.2)
        got = zc.latest()
        assert set(got["counts"]) == {"front", "back"}, zc.last_error
        assert got["total"] == sum(got["counts"].values()) and got["total"] > 0
        assert got["fps"] >= 0 and got["t"] > 0
        data = zc.jpeg()
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        assert img is not None and img.shape[1] <= 960
        # the picture runs at the video's pace, faster than inference updates
        jpegs, ts, t_end = set(), set(), time.time() + 4
        while time.time() < t_end:
            jpegs.add(hash(zc.jpeg()))
            ts.add(zc.latest()["t"])
            time.sleep(0.01)
        assert len(jpegs) >= 3 * len(ts), (len(jpegs), len(ts))
        assert zc.latest()["display_fps"] >= 8
    finally:
        zc.stop()
    assert zc._thread is None


def test_detector_method_is_refused():
    """The YOLO detector was removed from the app; a leftover config must fail loudly, not count with nothing."""
    with pytest.raises(ValueError, match="head blobs only"):
        ZoneCounter(str(FOOTAGE), CAMERA["areas"], method="detector")
