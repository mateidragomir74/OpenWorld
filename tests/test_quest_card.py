"""The organizer's quest card carries the model's reason and the chosen menu option (fake and real backend)."""
from __future__ import annotations

import json
import time

import pytest

from tests.test_server import make, org, tick


def drafts_go(c):
    return [q for q in c.get("/api/snapshot").json()["quests"]["drafts"] if q["kind"] == "go"]


def test_fake_snapshot_go_draft_has_reason_and_option(tmp_path):
    app, c = make(tmp_path)
    org(c)
    c.post("/api/scenario/surge_main")
    tick(app)
    snap = c.get("/api/snapshot").json()
    go = drafts_go(c)
    assert go, "no go draft in the fake snapshot"
    for q in go:
        assert q["reason"] and len(q["reason"]) <= 120
        assert q["option_id"] and q["option_id"].startswith(q["dest"]["id"] + ":")
    assert "fizzo" not in json.dumps(snap).lower()


def test_real_snapshot_reason_matches_engine(tmp_path):
    pytest.importorskip("app.quests.engine")
    pytest.importorskip("app.sim.crowd")
    app, c = make(tmp_path, fake=False)
    org(c)
    c.post("/api/scenario/surge_main")
    for _ in range(40):
        tick(app, 1)
        go = [q for q in drafts_go(c) if q["source"]["id"] == "main_front"]
        if go:
            break
        time.sleep(0.05)
    assert go, "no go draft after a surge"
    q = go[0]
    eq = app.state.backend.engine.world.quests[q["id"]]
    assert q["reason"] and q["reason"] == eq.reason
    assert q["option_id"] == eq.option_id
