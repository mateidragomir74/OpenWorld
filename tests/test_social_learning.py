"""Learning from views: SocialState (persisted), means on a 0-99 scale, recommendation, render order, simulated views."""
from app.social.learning import SocialState, view_score

IDS = ["a", "b", "c", "d"]


def test_view_score_scale():
    assert view_score(0) == 0 and abs(view_score(999) - 49.5) < 0.01 and view_score(10**6 - 1) <= 99 and view_score(10**9) == 99.0


def test_prior_then_views_take_over():
    s = SocialState(None, IDS)
    assert s.stats()["a"]["prior"] == 50.0 and s.stats()["a"]["mean"] == 50.0
    s.add_note("a", 20); s.add_note("a", 40)
    assert s.stats()["a"]["prior"] == 30.0 and s.stats()["a"]["mean"] == 30.0
    s.set_obs("c1", "a", True, 9999)                                  # view_score = 66.0
    assert abs(s.stats()["a"]["mean"] - (3 * 30 + 66.0) / 4) < 0.01 and s.stats()["a"]["n"] == 1
    s.set_obs("c1", "a", True, 99)                                    # replaces, does not add
    assert s.stats()["a"]["n"] == 1 and abs(s.stats()["a"]["mean"] - (3 * 30 + 33.0) / 4) < 0.01
    s.set_obs("c1", "a", True, None)                                  # posted, views not in yet
    assert s.stats()["a"]["n"] == 0 and s.stats()["a"]["posts"] == 1
    s.set_obs("c1", "a", False, None)                                 # not posted: the observation goes
    assert s.obs("c1", "a") is None and s.stats()["a"]["posts"] == 0


def test_recommend_best_and_least_tested_with_ties():
    s = SocialState(None, IDS)
    assert s.recommend(["a", "b", "c"]) == [{"template_id": "a", "why": "best"}, {"template_id": "b", "why": "testing"}]
    s.set_obs("c1", "c", True, 10**6); s.set_obs("c1", "b", True, 10)
    assert s.recommend(["a", "b", "c"]) == [{"template_id": "c", "why": "best"}, {"template_id": "a", "why": "testing"}]
    assert s.recommend(["c"]) == [{"template_id": "c", "why": "best"}] and s.recommend([]) == []
    assert s.render_order()[:2] == ["c", "a"] and sorted(s.render_order()) == IDS


def test_disabled_template_is_not_recommended():
    s = SocialState(None, IDS); s.set_obs("c1", "c", True, 10**6); s.set_enabled("c", False)
    assert "c" not in [r["template_id"] for r in s.recommend(IDS)] and "c" not in s.render_order()
    assert s.stats()["c"]["n"] == 1 and s.stats()["c"]["enabled"] is False


def test_state_survives_restart_and_bad_file(tmp_path):
    p = tmp_path / "social_state.json"
    s = SocialState(p, IDS); s.add_note("a", 80); s.set_obs("c1", "b", True, 500, sim=True); s.set_enabled("d", False)
    t = SocialState(p, IDS)
    assert t.stats() == s.stats() and t.has_sim() and t.enabled() == ["a", "b", "c"]
    assert t.clear_sim() == 1 and not SocialState(p, IDS).has_sim()
    p.write_text("{not json", encoding="utf-8")
    assert SocialState(p, IDS).stats()["a"]["mean"] == 50.0


def test_unknown_template_ids_in_the_file_are_ignored(tmp_path):
    p = tmp_path / "social_state.json"
    s = SocialState(p, ["a", "gone"]); s.add_note("gone", 99); s.set_obs("c1", "gone", True, 10**6)
    t = SocialState(p, ["a"])
    assert set(t.stats()) == {"a"} and t.recommend(["a"]) == [{"template_id": "a", "why": "best"}]


# ------------------------------------------------------------------ "Simulate 24h"
from app.social.sim import simulate_24h  # noqa: E402


def test_simulation_moves_the_recommendation_within_three_presses():
    ids = ["a", "b", "c", "d"]
    s = SocialState(None, ids)
    for tid, note in zip(ids, (60, 40, 30, 20)):          # the notes favour "a"; the favourite becomes "b", the first clip's "testing" pick
        s.add_note(tid, note)
    clips = [{"clip_id": f"c{i}", "created": i, "variants": {t: {"status": "ready"} for t in ids}} for i in range(3)]
    assert s.recommend(ids)[0]["template_id"] == "a"
    for _ in range(3):
        simulate_24h(s, clips)
    assert s.sim_favourite == "b" and s.recommend(ids)[0] == {"template_id": "b", "why": "best"}
    assert s.has_sim() and all(o["sim"] for o in (s.obs(c["clip_id"], t) for c in clips for t in ids) if o)


def test_simulation_keeps_real_views_and_can_be_cleared():
    s = SocialState(None, ["a", "b"]); s.set_obs("c0", "a", True, 123)
    simulate_24h(s, [{"clip_id": "c0", "created": 0, "variants": {"a": {"status": "ready"}, "b": {"status": "ready"}}}])
    assert s.obs("c0", "a") == {"posted": True, "views": 123, "sim": False} and s.obs("c0", "b")["sim"] is True
    s.clear_sim(); assert s.obs("c0", "b") is None and s.sim_favourite is None and s.obs("c0", "a")["views"] == 123


def test_simulation_is_deterministic_and_ignores_unready_variants():
    def run():
        s = SocialState(None, ["a", "b", "c"])
        clips = [{"clip_id": "c0", "created": 0, "variants": {"a": {"status": "ready"}, "b": {"status": "skipped"}, "c": {"status": "ready"}}}]
        n = simulate_24h(s, clips)
        return n, s.obs("c0", "a"), s.obs("c0", "b"), s.obs("c0", "c")
    assert run() == run() and run()[0] == 2 and run()[2] is None
    assert simulate_24h(SocialState(None, ["a"]), []) == 0
