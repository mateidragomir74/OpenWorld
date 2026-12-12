"""ZoneCounter with source="push": frames arrive as JPEG bytes (offline, synthetic images)."""
import time

import cv2
import numpy as np
import pytest

from app.sensing.counter import ZoneCounter

AREAS = {"front": [[0.2, 0.9], [0.8, 0.9], [0.7, 0.5], [0.3, 0.5]],
         "back": [[0.1, 0.45], [0.9, 0.45], [0.8, 0.2], [0.2, 0.2]]}
HB = {"size_m": {"front": [10, 8], "back": [20, 10]}, "ref": [0.0, 0.92, 0.2, 1.0]}


def jpg(w=320, h=180, dots=0, seed=0) -> bytes:
    img = np.full((h, w, 3), (90, 160, 100), np.uint8)
    rng = np.random.default_rng(seed)
    for _ in range(dots):
        cv2.circle(img, (int(rng.integers(80, 240)), int(rng.integers(95, 160))), 2, (20, 20, 200), -1)
    return cv2.imencode(".jpg", img)[1].tobytes()


def make():
    return ZoneCounter("push", AREAS, headblob=HB, smooth_window=1)


def wait_counts(zc, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if zc.latest()["counts"]:
            return zc.latest()
        time.sleep(0.05)
    raise AssertionError(f"no counts: {zc.last_error}")


def test_push_rejects_bad_input():
    zc = make()
    assert zc.push(b"") is False
    assert zc.push(b"not a jpeg at all") is False
    assert zc.push(jpg()[:200]) is False                    # truncated JPEG: decode failure
    assert zc.push(cv2.imencode(".png", np.zeros((9, 9, 3), np.uint8))[1].tobytes()) is False
    assert zc.latest()["age_s"] is None and zc.jpeg() == b""


def test_push_size_must_match_first_frame():
    zc = make()
    assert zc.push(jpg(320, 180)) is True
    assert zc.push(jpg(640, 360)) is False
    assert zc.push(jpg(320, 180, dots=5)) is True


def test_push_counts_jpeg_and_age():
    zc = make()
    zc.start()
    try:
        assert zc.push(jpg(dots=40)) is True
        lt = wait_counts(zc)
        assert set(lt["counts"]) == {"front", "back"} and lt["age_s"] is not None
        pic = zc.jpeg()
        assert pic[:2] == b"\xff\xd8" and cv2.imdecode(np.frombuffer(pic, np.uint8), 1).shape[1] == 320
        a1 = zc.latest()["age_s"]
        time.sleep(0.3)
        assert zc.latest()["age_s"] > a1
        zc.push(jpg(dots=60, seed=1))
        assert zc.latest()["age_s"] < 0.3                    # a new push resets the age
    finally:
        zc.stop()
    assert zc._thread is None and zc._infer_thread is None   # no display loop for a push source


def test_push_requires_push_source():
    zc = ZoneCounter("data/does_not_exist.mp4", AREAS, headblob=HB)
    with pytest.raises(RuntimeError):
        zc.push(jpg())


def test_file_source_unchanged(tmp_path):
    p = tmp_path / "v.mp4"
    w = cv2.VideoWriter(str(p), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 180))
    if not w.isOpened():
        pytest.skip("no mp4 writer")
    for _ in range(30):
        w.write(cv2.imdecode(np.frombuffer(jpg(dots=30), np.uint8), 1))
    w.release()
    zc = ZoneCounter(str(p), AREAS, headblob=HB, smooth_window=1)
    zc.start()
    try:
        lt = wait_counts(zc)
        assert lt["age_s"] is None and lt["frame"] >= 0
        assert zc._thread is not None                       # display loop runs for files
        assert zc.jpeg()[:2] == b"\xff\xd8"
    finally:
        zc.stop()
