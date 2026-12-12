"""Organizer test phone (/phonesim): stand a phone fan in an area, ask that area to disperse, the phone gets the offer."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import server

JOIN, ORG = "join-token-test", "org-token-test-1234"


def make(tmp_path, **kw):
    app = server.create_app(start_loop=False, use_camera=False, tokens=(JOIN, ORG), upload_dir=tmp_path / "uploads", **kw)
    c = TestClient(app)
    c.cookies.set(server.COOKIE, ORG)
    return app, c


def test_phone_routes_need_the_organizer_token(tmp_path):
    app, _ = make(tmp_path)
    anon = TestClient(app)
    assert anon.get("/phonesim").status_code == 401
    assert anon.post("/api/phone/join", json={}).status_code == 401
    assert anon.post("/api/phone/x/zone/main_front").status_code == 401


@pytest.mark.parametrize("site", [None, "beachplease"])
def test_disperse_reaches_the_phone_in_that_area(tmp_path, site):
    app, c = make(tmp_path, site=site)
    app.state.tick_now()
    j = c.post("/api/phone/join", json={}).json()
    sid, zones = j["sid"], j["zones"]
    snap = c.get("/api/snapshot").json()
    busiest = max(snap["zones"], key=lambda z: z["fill"])["id"]
    assert busiest in {z["id"] for z in zones}
    r = c.post(f"/api/phone/{sid}/zone/{busiest}")
    assert r.status_code == 200 and r.json()["state"]["fan"]["zone_id"] == busiest
    assert c.post(f"/api/phone/{sid}/zone/nowhere").status_code == 404
    again = c.post("/api/phone/join", json={"sid": sid}).json()          # reload: same phone, same place
    assert again["sid"] == sid and again["state"]["fan"]["zone_id"] == busiest

    d = c.post(f"/api/zones/{busiest}/quest", json={"mode": "disperse"})
    if d.status_code == 200:
        qid = d.json()["quest_id"]
    else:                                                              # the app already drafted one for this area by itself
        qid = next(q["id"] for q in c.get("/api/snapshot").json()["quests"]["drafts"] if q["source"]["id"] == busiest)
    assert c.get(f"/api/fan/{sid}/state").json()["offers"] == []      # a draft is not offered yet
    assert c.post(f"/api/quests/{qid}/approve").json()["ok"]
    app.state.tick_now()
    offers = c.get(f"/api/fan/{sid}/state").json()["offers"]
    assert [o["id"] for o in offers] == [qid]
    assert c.post(f"/api/fan/{sid}/accept/{qid}").json()["ok"]


def test_fake_mode_phone(tmp_path):
    app, c = make(tmp_path, fake=True)
    j = c.post("/api/phone/join", json={"zone_id": "bar_nord"}).json()
    assert j["state"]["fan"]["zone_id"] == "bar_nord"
