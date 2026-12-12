"""The organizer clicks an area and asks for a quest: QuestEngine.draft_for, the snapshot's `suggest`, the route, --fake. Offline, seeded."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import server
from app.quests.engine import MANUAL_BUSY
from tests.conftest import BP_CONFIG_PATH, build_env
from tests.test_feed import Env as FeedEnv
from tests.test_invariants import Checker

JOIN, ORG = "join-token-test", "org-token-test-1234"


def quiet(e):
    e.scenario.frozen = True


def run_and_check(e, qid, ticks=120):
    chk, problems = Checker(e), []
    assert e.engine.approve(qid)["ok"]
    for _ in range(ticks):
        problems += chk.check(e.step(15.0))
    assert not problems, problems[:5]
    return e.world.quests[qid]


# ------------------------------------------------------------------ mode
def test_suggest_mode_follows_half_the_crowded_line():
    e = build_env(seed=1, config=BP_CONFIG_PATH)
    w, eng = e.world, e.engine
    quiet(e)
    assert w.crowded_at("main_front") == 0.54                 # its own line, not thresholds.crowded
    w.set_base("main_front", 0.27 * w.zones["main_front"].capacity)
    assert eng.suggest_mode("main_front") == "disperse"
    w.set_base("main_front", 0.26 * w.zones["main_front"].capacity)
    assert eng.suggest_mode("main_front") == "attract"
    assert eng.suggest_mode("bar_12") == "attract"
    assert eng.suggest_mode("nowhere") == "attract"


def test_auto_mode_picks_disperse_for_crowded_and_attract_for_quiet():
    e = build_env(seed=2)
    quiet(e)
    assert e.world.fill("main_front") > 0.85
    r = e.engine.draft_for("main_front")
    assert r["ok"] and r["mode"] == "disperse"
    e2 = build_env(seed=2)
    quiet(e2)
    r2 = e2.engine.draft_for("bar_nord")
    assert r2["ok"] and r2["mode"] == "attract"


# ------------------------------------------------------------------ disperse
@pytest.mark.parametrize("cfg", [None, BP_CONFIG_PATH])
def test_disperse_the_main_zone_drafts_a_go_quest_out_of_it(cfg):
    e = build_env(seed=3, n_fans=500, config=cfg)
    quiet(e)
    w = e.world
    main = w.role("main")
    w.set_base(main, 0.9 * w.zones[main].capacity)
    r = e.engine.draft_for(main, "disperse")
    assert r["ok"] and r["mode"] == "disperse" and r["quest_id"] in w.quests
    ev = [x for x in r["events"] if x["type"] == "quest_drafted"]
    assert len(ev) == 1 and ev[0]["quest"]["id"] == r["quest_id"]
    q = w.quests[r["quest_id"]]
    assert (q.status, q.kind, q.proof, q.source_zone) == ("draft", "go", "tap", main)
    assert q.dest_zone != main and w.zones[q.dest_zone].terminals
    assert "You asked to thin out" in q.reason and w.zones[main].name in q.reason
    excess = w.occupancy(main) - int(w.cleared_at(main) * w.zones[main].capacity)
    assert 1 <= q.slots <= excess


def test_disperse_a_busy_but_not_crowded_zone_moves_about_ten_percent_and_is_not_closed_as_cleared():
    e = build_env(seed=4, n_fans=500, config=BP_CONFIG_PATH)
    quiet(e)
    w = e.world
    w.set_base("main_front", 0.35 * 2400)                      # below its 0.54 crowded line and 0.42 cleared line
    r = e.engine.draft_for("main_front")
    assert r["ok"] and r["mode"] == "disperse"
    q = w.quests[r["quest_id"]]
    assert 10 <= q.slots <= 84                                 # 10% of the 840 people there, clamped to the bar's room
    e.step(15.0, drift=False, use_crowd=False)
    assert q.status == "draft"                                 # an automatic crowd quest would be dropped as source_cleared
    assert e.engine.approve(q.id)["ok"]
    e.step(15.0, drift=False, use_crowd=False)
    assert q.status == "active"


def test_disperse_falls_back_to_the_dispersal_angle_when_no_bar_has_room():
    e = build_env(seed=5, n_fans=300, config=BP_CONFIG_PATH)
    quiet(e)
    w = e.world
    w.set_base("main_front", 0.7 * 2400)
    for z in w.zones.values():
        if z.id != "main_front" and z.terminals:
            w.set_base(z.id, 0.9 * z.capacity)                 # every bar is full
    r = e.engine.draft_for("main_front", "disperse")
    assert r["ok"]
    q = w.quests[r["quest_id"]]
    assert (q.kind, q.film_type, q.proof, q.dest_zone) == ("film", "dispersal_angle", "clip", w.role("deck"))


def test_disperse_with_nowhere_to_go_is_refused():
    e = build_env(seed=5, n_fans=300, config=BP_CONFIG_PATH)
    quiet(e)
    w = e.world
    for z in w.zones.values():
        if z.id != "arena":
            w.set_base(z.id, 0.9 * z.capacity)
    r = e.engine.draft_for("arena", "disperse")
    assert not r["ok"] and r["reason"] == f"No quiet place near {w.zones['arena'].name} has room for these people right now."
    assert not any(q.status == "draft" for q in w.quests.values())


# ------------------------------------------------------------------ attract
def test_attract_a_quiet_bar_drafts_a_go_quest_into_it_from_the_fullest_neighbour():
    e = build_env(seed=6, n_fans=400)
    quiet(e)
    w = e.world
    r = e.engine.draft_for("bar_nord", "attract")
    assert r["ok"] and r["mode"] == "attract"
    q = w.quests[r["quest_id"]]
    assert (q.status, q.kind, q.proof, q.dest_zone) == ("draft", "go", "tap", "bar_nord")
    near = [z for z in w.zones if z not in ("bar_nord", "gate") and w.walk_minutes(z, "bar_nord") <= e.engine.th["max_walk_min"]
            and w.occupancy(z) >= 5]
    assert q.source_zone in near
    assert w.fill(q.source_zone) == max(w.fill(z) for z in near)
    assert "You asked for a crowd at" in q.reason
    assert q.slots <= max(5, round(0.1 * w.occupancy(q.source_zone)))
    assert e.engine.approve(q.id)["ok"]                        # the source was never "crowded": still approvable
    assert q.status == "active"


def test_attract_offers_every_funding_option_like_the_go_menu():
    e = build_env(seed=6, n_fans=400)
    quiet(e)
    r = e.engine.draft_for("bar_sud", "attract")
    q = e.world.quests[r["quest_id"]]
    menu = {o["option_id"] for o in e.engine._funding_options("bar_sud", q.source_zone)}
    assert q.option_id in menu and len(menu) >= 2


def test_attract_a_zone_without_terminals_drafts_a_film_quest():
    e = build_env(seed=7, n_fans=400)
    quiet(e)
    w = e.world
    assert not w.zones["side_deck"].terminals
    r = e.engine.draft_for("side_deck", "attract")
    assert r["ok"] and r["mode"] == "attract"
    q = w.quests[r["quest_id"]]
    assert (q.kind, q.film_type, q.proof, q.dest_zone) == ("film", "film_the_festival", "clip", "side_deck")
    assert q.source_zone != "side_deck"


def test_attract_a_full_zone_is_refused():
    e = build_env(seed=7, n_fans=400)
    quiet(e)
    r = e.engine.draft_for("main_front", "attract")
    assert not r["ok"] and r["reason"] == f"{e.world.zones['main_front'].name} is already too full to bring more people in."


# ------------------------------------------------------------------ refusals
def test_a_second_identical_request_is_refused_and_unknown_zone_too():
    e = build_env(seed=8, n_fans=400)
    quiet(e)
    first = e.engine.draft_for("bar_nord", "attract")
    again = e.engine.draft_for("bar_nord", "attract")
    assert first["ok"] and again == {"ok": False, "reason": MANUAL_BUSY, "events": []}
    assert MANUAL_BUSY == "A quest for this area is already waiting or running."
    assert e.engine.draft_for("small_stage", "disperse")["ok"]
    assert e.engine.draft_for("small_stage", "disperse")["reason"] == MANUAL_BUSY
    # the attract quest above takes its people out of main_front, so a second quest out of that same place is a duplicate too
    assert e.world.quests[first["quest_id"]].source_zone == "main_front"
    assert e.engine.draft_for("main_front", "disperse")["reason"] == MANUAL_BUSY
    bad = e.engine.draft_for("nowhere")
    assert bad == {"ok": False, "reason": "That area is not on the map.", "events": []}
    assert e.engine.draft_for("bar_nord", "sideways")["reason"] == "Ask either to disperse the crowd or to bring a crowd."


def test_an_empty_zone_cannot_be_dispersed():
    e = build_env(seed=8, n_fans=400)
    quiet(e)
    e.world.set_base("small_stage", 0)
    e.world.zones["small_stage"].delta = 0
    r = e.engine.draft_for("small_stage", "disperse")
    assert r["reason"] == f"Nobody is in {e.world.zones['small_stage'].name} right now, so there is nobody to move out."


def test_a_manual_request_ignores_the_automatic_cooldown():
    e = build_env(seed=9, n_fans=400)
    quiet(e)
    r = e.engine.draft_for("main_front", "disperse")
    assert e.engine.reject(r["quest_id"])["ok"]                # blocks the automatic trigger for REJECT_BLOCK_S
    assert e.engine.draft_for("main_front", "disperse")["ok"]


# ------------------------------------------------------------------ the whole loop
@pytest.mark.parametrize("mode,zone", [("disperse", "main_front"), ("attract", "bar_nord")])
def test_manual_quest_runs_through_approval_and_keeps_the_invariants(mode, zone):
    e = build_env(seed=10, n_fans=600)
    quiet(e)
    r = e.engine.draft_for(zone, mode)
    assert r["ok"]
    q = run_and_check(e, r["quest_id"])
    assert len(q.completed) > 0 and len(q.accepted) <= q.slots
    assert sum(z.delta for z in e.world.zones.values()) == 0
    if mode == "attract":
        assert q.dest_zone == zone and e.world.zones[zone].delta > 0


def test_manual_quest_on_the_beachplease_site_keeps_the_invariants():
    e = build_env(seed=11, n_fans=600, config=BP_CONFIG_PATH)
    quiet(e)
    r = e.engine.draft_for("bar_12", "attract")
    assert r["ok"]
    q = run_and_check(e, r["quest_id"])
    assert len(q.completed) > 0 and q.dest_zone == "bar_12"


def test_a_late_language_model_rewrite_cannot_move_a_hand_asked_destination():
    e = build_env(seed=12, n_fans=400)
    quiet(e)
    r = e.engine.draft_for("bar_nord", "attract")
    q = e.world.quests[r["quest_id"]]
    other = next(o for o in e.engine._go_menu(q.source_zone) if o["zone_id"] != "bar_nord")
    res = e.engine.revise_draft(q.id, {"option_id": other["option_id"], "title": "T", "body": "B"})
    assert not res["ok"] and q.dest_zone == "bar_nord"
    mine = e.engine._funding_options("bar_nord", q.source_zone, exclude=q)[-1]
    assert e.engine.revise_draft(q.id, {"option_id": mine["option_id"], "title": "T", "body": "B", "reason": "x"})["ok"]
    assert q.dest_zone == "bar_nord"


def test_the_prompt_tells_the_model_the_organizer_asked():
    from app.quests.drafting import build_prompt

    class Spy:
        seen = None

        def draft(self, options):
            Spy.seen = options
            from app.quests.drafting import TemplateDrafter
            return TemplateDrafter().draft(options)

    e = build_env(seed=13, n_fans=300, drafter=Spy())
    quiet(e)
    assert e.engine.draft_for("bar_sud", "attract")["ok"]
    p = build_prompt(Spy.seen)
    assert "organizer_request" in p and "bring a crowd to Bar Sud" in p


# ------------------------------------------------------------------ beacon fans: offered party by party
def test_a_hand_asked_quest_is_offered_to_beacon_fans_party_by_party():
    f = FeedEnv()
    party = f.crowd_front(300)
    for _ in range(2):
        f.step()
    r = f.engine.draft_for("main_front", "disperse")
    assert r["ok"], r
    q = f.world.quests[r["quest_id"]]
    assert f.engine.approve(q.id, {"slots": 40})["ok"]
    f.step()
    offers = [o for o in f.tick()["offers"] if o["quest"] == q.id]
    assert offers and offers[0]["pids"]
    offered = set(offers[0]["pids"])
    for pid in offered:                                        # a party is offered whole or not at all
        assert {p for p, g in party.items() if g == party[pid]} <= offered


# ------------------------------------------------------------------ HTTP
def make(tmp_path, **kw):
    app = server.create_app(start_loop=False, use_camera=False, tokens=(JOIN, ORG), upload_dir=tmp_path / "uploads", **kw)
    c = TestClient(app)
    c.cookies.set(server.COOKIE, ORG)
    return app, c


@pytest.mark.parametrize("site", [None, "beachplease"])
def test_route_drafts_and_snapshot_shows_it(tmp_path, site):
    app, c = make(tmp_path, site=site)
    app.state.tick_now()
    snap = c.get("/api/snapshot").json()
    assert all(z["suggest"] in ("disperse", "attract") for z in snap["zones"])
    zone = next(z for z in snap["zones"] if z["id"] == {None: "small_stage", "beachplease": "bar_12"}[site])
    assert zone["suggest"] == "attract"
    r = c.post(f"/api/zones/{zone['id']}/quest", json={"mode": "attract"})
    assert r.status_code == 200 and r.json()["ok"] and r.json()["mode"] == "attract"
    qid = r.json()["quest_id"]
    drafts = c.get("/api/snapshot").json()["quests"]["drafts"]
    d = next(q for q in drafts if q["id"] == qid)
    assert d["dest"]["id"] == zone["id"] and d["reason"].startswith("You asked for a crowd at")
    again = c.post(f"/api/zones/{zone['id']}/quest")                 # no body: the suggestion decides, and it is a duplicate
    assert again.status_code == 409 and again.json() == {"ok": False, "reason": MANUAL_BUSY}
    assert c.post("/api/zones/nowhere/quest").json()["reason"] == "That area is not on the map."
    assert c.post(f"/api/zones/{zone['id']}/quest", json={"mode": "x"}).status_code == 409


def test_route_needs_the_organizer_token(tmp_path):
    app, c = make(tmp_path)
    anon = TestClient(app)
    assert anon.post("/api/zones/bar_nord/quest").status_code == 401
    anon.cookies.set(server.COOKIE, JOIN)                            # the fan token is not the organizer's
    assert anon.post("/api/zones/bar_nord/quest").status_code == 401
    assert not any(q for q in app.state.backend.world.quests.values())


def test_fake_mode_route_and_snapshot(tmp_path):
    app, c = make(tmp_path, fake=True)
    snap = c.get("/api/snapshot").json()
    assert all(z["suggest"] in ("disperse", "attract") for z in snap["zones"])
    out = c.post("/api/zones/main_front/quest", json={"mode": "disperse"})
    assert out.json()["ok"]
    o = next(q for q in c.get("/api/snapshot").json()["quests"]["drafts"] if q["id"] == out.json()["quest_id"])
    assert o["source"]["id"] == "main_front" and o["reason"].startswith("You asked to thin out")
    assert c.post("/api/zones/main_front/quest", json={"mode": "disperse"}).status_code == 409
    r = c.post("/api/zones/bar_nord/quest", json={"mode": "attract"})
    assert r.status_code == 200 and r.json()["ok"]
    d = next(q for q in c.get("/api/snapshot").json()["quests"]["drafts"] if q["id"] == r.json()["quest_id"])
    assert d["dest"]["id"] == "bar_nord" and d["reason"].startswith("You asked for a crowd at") and d["slots"] >= 5
    assert c.post("/api/zones/bar_nord/quest", json={"mode": "attract"}).status_code == 409
    film = c.post("/api/zones/side_deck/quest", json={"mode": "attract"})
    assert film.json()["ok"]
    fq = next(q for q in c.get("/api/snapshot").json()["quests"]["drafts"] if q["id"] == film.json()["quest_id"])
    assert (fq["kind"], fq["proof"], fq["film_type"]) == ("film", "clip", "film_the_festival")
    assert c.post(f"/api/quests/{o['id']}/approve").json()["ok"]
    assert c.post("/api/zones/nowhere/quest").status_code == 409
    anon = TestClient(app)
    assert anon.post("/api/zones/bar_nord/quest").status_code == 401


# ------------------------------------------------------------------ fuzz: manual drafts among everything else
@pytest.mark.parametrize("cfg", [None, BP_CONFIG_PATH])
def test_random_runs_with_manual_drafts_violate_nothing(cfg):
    import random

    from app.sim.crowd import SCENARIO_EVENTS
    problems, drafted, refusals = [], 0, set()
    for seed in range(25):
        rng = random.Random(50_000 + seed)
        e = build_env(seed, n_fans=rng.choice([150, 250]), autopilot=rng.random() < 0.4, config=cfg)
        w, eng, chk = e.world, e.engine, None
        chk = Checker(e)
        for tick in range(40):
            if rng.random() < 0.08:
                e.scenario.apply(rng.choice(SCENARIO_EVENTS) if rng.random() < 0.9 else "reset")
            if rng.random() < 0.04:
                eng.autopilot = not eng.autopilot
            if rng.random() < 0.5:
                r = eng.draft_for(rng.choice(list(w.zones)), rng.choice([None, "disperse", "attract"]))
                if r["ok"]:
                    drafted += 1
                else:
                    refusals.add(r["reason"].split(" ")[0])
                    assert not r["reason"].startswith("The drafter could not"), r
            for q in list(w.quests.values()):
                if q.status == "draft":
                    x = rng.random()
                    if x < 0.3:
                        eng.approve(q.id, {"slots": rng.choice([1, 5, 50, 10 ** 6])} if rng.random() < 0.5 else None)
                    elif x < 0.4:
                        eng.reject(q.id)
            for v in chk.check(e.step(rng.choice([10, 20, 40, 60]))):
                problems.append(f"seed {seed} tick {tick}: {v}")
        if len(problems) > 5:
            break
    assert not problems, problems[:5]
    assert drafted > 100, drafted


# ------------------------------------------------------------------ the test-phone loop (video flow)
def test_an_automatic_draft_for_the_area_is_handed_back_to_the_click():
    e = build_env(seed=2)
    quiet(e)
    e.step(15.0)
    waiting = [q for q in e.world.quests.values() if q.status == "draft" and q.source_zone == "main_front" and e.engine._is_crowd_quest(q)]
    assert waiting, "the crowded front pen has an automatic draft"
    r = e.engine.draft_for("main_front", "disperse")
    assert r["ok"] and r["existing"] and r["quest_id"] == waiting[0].id and r["quest_id"] in e.engine._manual


def test_a_phone_that_arrives_after_the_simulated_offers_filled_up_is_still_offered():
    e = build_env(seed=3, n_fans=500)
    quiet(e)
    w, eng = e.world, e.engine
    qid = eng.draft_for("main_front", "disperse")["quest_id"]
    assert eng.approve(qid)["ok"]
    q = w.quests[qid]
    q.offered_to.update(f"x{i}" for i in range(q.slots * 2))          # the simulated people used up every offer
    phone = w.add_phone_fan("Late", ["pop"], "main_front")
    e.step(1.0)
    assert phone.id in q.offered_to


def test_a_test_phone_that_walks_to_the_destination_before_it_taps_counts_as_moved():
    e = build_env(seed=3, n_fans=500)
    quiet(e)
    w, eng = e.world, e.engine
    qid = eng.draft_for("main_front", "disperse")["quest_id"]
    assert eng.approve(qid)["ok"]
    q = w.quests[qid]
    phone = w.add_phone_fan("Test", ["pop"], q.source_zone)
    e.step(1.0)                                                           # the offer goes out on the next tick
    assert eng.accept(phone.id, qid)["ok"]
    w.move(phone.id, q.dest_zone)                                         # the page's area picker
    r = eng.complete(phone.id, qid, {"type": "tap", "terminal_id": w.zones[q.dest_zone].terminals[0]})
    assert r["ok"] and eng.people_moved == 1 and eng._moved[q.source_zone] == 1
