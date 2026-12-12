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
WEIGHTS = REPO / "data" / "models" / f"{CAMERA.get('model', 'yolo11m')}.pt"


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


@pytest.mark.skipif(not FOOTAGE.exists() or not WEIGHTS.exists(), reason="footage or weights not present on this machine")
def test_zone_counter_on_chosen_clip():
    zc = ZoneCounter(CAMERA["source"], CAMERA["areas"], imgsz=CAMERA.get("imgsz", 1280),
                     **{k: CAMERA[k] for k in ("model", "sliced", "max_side", "overlay") if k in CAMERA})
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
