"""social.json: the shipped file loads clean; bad entries are dropped and reported, never raised."""
import json
from pathlib import Path

from app.media import autoedit
from app.social.config import MIN_SOCIAL_SCORE, load_social
from app.ui_state import load_config


def test_shipped_config_is_clean():
    cfg = load_social(festival=load_config())
    assert cfg.problems == [] and len(cfg.templates) == 11 and len(cfg.quests) == 3 and cfg.live_variants == 4
    assert cfg.templates[0]["id"] == "classic" and cfg.templates[0]["params"] == autoedit.TEMPLATE_DEFAULTS
    assert cfg.opusclip == {"send": "none"} and cfg.min_score == MIN_SOCIAL_SCORE == 0.35
    assert all("AI-edited" in t["post_text"] for t in cfg.templates)


def test_bad_entries_are_dropped_and_reported(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"quests": [
        {"id": "ok", "title": "Film it", "body": "b", "set_id": "set_nova"},
        {"id": "long", "title": "x" * 60, "body": "b", "set_id": "set_nova"},
        {"id": "ghost", "title": "t", "body": "b", "set_id": "set_nope"},
        {"id": "nowhere", "title": "t", "body": "b"}],
      "templates": [
        {"id": "a", "name": "A", "description": "", "params": {}},
        {"id": "a", "name": "dup", "description": "", "params": {}},
        {"id": "b", "name": "B", "description": "", "params": {"beats_per_shot": 3}},
        {"id": "c", "name": "C", "description": "", "params": {"hook_text": "y" * 41}}]}), encoding="utf-8")
    cfg = load_social(p, festival=load_config())
    assert [q["id"] for q in cfg.quests] == ["ok"] and [t["id"] for t in cfg.templates] == ["a"]
    assert len(cfg.problems) == 6 and any("long" in s and "title" in s for s in cfg.problems)


def test_missing_file_is_empty(tmp_path):
    cfg = load_social(tmp_path / "none.json")
    assert cfg.quests == [] and cfg.templates == [] and cfg.problems == []


def test_broken_json_is_one_problem(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{nope", encoding="utf-8")
    cfg = load_social(p)
    assert cfg.quests == [] and cfg.templates == [] and len(cfg.problems) == 1


def test_plays_param_is_checked(tmp_path):
    import json
    from app.social.config import load_social
    base = json.loads(Path("app/config/social.json").read_text(encoding="utf-8"))
    for bad in ("179", 0, True, 10000):
        cfg_d = dict(base, templates=[{"id": "p", "name": "P", "params": {"caption_style": "stats_card", "plays": bad}}])
        f = tmp_path / "s.json"; f.write_text(json.dumps(cfg_d), encoding="utf-8")
        assert any("plays" in p for p in load_social(f, None).problems), bad
