"""Load and check app/config/social.json. Never raises on bad content: a bad entry is dropped and named in `problems`."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from app.media.autoedit import TEMPLATE_DEFAULTS

SOCIAL_PATH = Path(__file__).resolve().parent.parent / "config" / "social.json"
MIN_SOCIAL_SCORE = 0.35
TITLE_MAX, BODY_MAX, HOOK_MAX = 40, 140, 40
DEFAULT_POST_TEXT = "{artist} live at {festival}. Filmed by fans, AI-edited."
PARAM_VALUES = {
    "duration_s": (7, 15, 30),
    "beats_per_shot": (2, 4, 8),
    "punch_in": (1.0, 1.15, 1.3),
    "audio": ("clean", "own"),
    "caption_style": ("bottom", "top_hook", "none", "stats_card"),
    "start_at": ("drop", "start"),
}
OPUSCLIP_SEND = ("none", "all")


@dataclass
class SocialConfig:
    quests: list[dict] = field(default_factory=list)
    templates: list[dict] = field(default_factory=list)
    live_variants: int = 4
    opusclip: dict = field(default_factory=lambda: {"send": "none"})
    min_score: float = MIN_SOCIAL_SCORE
    problems: list[str] = field(default_factory=list)

    def template(self, tid: str) -> dict | None:
        return next((t for t in self.templates if t["id"] == tid), None)


def _text(v, limit: int) -> bool:
    return isinstance(v, str) and 0 < len(v.strip()) <= limit


def _check_quest(q, festival: dict | None) -> tuple[dict | None, str | None]:
    if not isinstance(q, dict) or not isinstance(q.get("id"), str) or not q["id"].strip():
        return None, "quest without an id: dropped"
    qid = q["id"]
    if not _text(q.get("title"), TITLE_MAX):
        return None, f"quest {qid}: title must be 1-{TITLE_MAX} characters"
    if not _text(q.get("body"), BODY_MAX):
        return None, f"quest {qid}: body must be 1-{BODY_MAX} characters"
    set_id, zone_id = q.get("set_id"), q.get("zone_id")
    if not set_id and not zone_id:
        return None, f"quest {qid}: set_id or zone_id is required"
    if festival is not None:
        sets = {s["id"] for s in festival.get("timetable", [])}
        zones = {z["id"] for z in festival.get("zones", [])}
        if set_id and set_id not in sets:
            return None, f"quest {qid}: set_id {set_id!r} is not in the timetable"
        if zone_id and zone_id not in zones:
            return None, f"quest {qid}: zone_id {zone_id!r} is not a zone"
    out = {"id": qid, "title": q["title"].strip(), "body": q["body"].strip(), "set_id": set_id or None, "zone_id": zone_id or None}
    return out, None


def _check_template(t) -> tuple[dict | None, str | None]:
    if not isinstance(t, dict) or not isinstance(t.get("id"), str) or not t["id"].strip():
        return None, "template without an id: dropped"
    tid = t["id"]
    if not isinstance(t.get("name"), str) or not t["name"].strip():
        return None, f"template {tid}: name is required"
    params = t.get("params", {})
    if not isinstance(params, dict):
        return None, f"template {tid}: params must be an object"
    for k, v in params.items():
        if k == "hook_text":
            if not isinstance(v, str) or len(v) > HOOK_MAX:
                return None, f"template {tid}: hook_text must be text of at most {HOOK_MAX} characters"
        elif k == "plays":
            if v is not None and (not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 9999):
                return None, f"template {tid}: plays must be a whole number from 1 to 9999"
        elif k not in PARAM_VALUES:
            return None, f"template {tid}: unknown parameter {k}"
        elif isinstance(v, bool) or v not in PARAM_VALUES[k]:
            return None, f"template {tid}: {k} must be one of {', '.join(str(x) for x in PARAM_VALUES[k])}"
    post = t.get("post_text", DEFAULT_POST_TEXT)
    if not isinstance(post, str) or not post.strip():
        return None, f"template {tid}: post_text must be text"
    return {"id": tid, "name": t["name"].strip(), "description": str(t.get("description") or ""), "post_text": post,
            "params": {**TEMPLATE_DEFAULTS, **params}}, None


def load_social(path=SOCIAL_PATH, festival: dict | None = None) -> SocialConfig:
    cfg = SocialConfig()
    p = Path(path)
    if not p.is_file():
        return cfg
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        cfg.problems.append(f"{p.name}: could not be read ({type(e).__name__})")
        return cfg
    if not isinstance(raw, dict):
        cfg.problems.append(f"{p.name}: must be a JSON object")
        return cfg

    lv = raw.get("live_variants", 4)
    if isinstance(lv, int) and not isinstance(lv, bool) and lv >= 1:
        cfg.live_variants = lv
    else:
        cfg.problems.append("live_variants must be a whole number of at least 1; using 4")
    oc = raw.get("opusclip", {"send": "none"})
    if isinstance(oc, dict) and oc.get("send", "none") in OPUSCLIP_SEND:
        cfg.opusclip = {**oc, "send": oc.get("send", "none")}
    else:
        cfg.problems.append("opusclip.send must be \"none\" or \"all\"; using \"none\"")
    ms = raw.get("min_score", MIN_SOCIAL_SCORE)
    if isinstance(ms, (int, float)) and not isinstance(ms, bool) and 0 <= ms <= 1:
        cfg.min_score = float(ms)
    else:
        cfg.problems.append(f"min_score must be a number from 0 to 1; using {MIN_SOCIAL_SCORE}")

    seen = set()
    for q in raw.get("quests") or []:
        out, why = _check_quest(q, festival)
        if out and out["id"] in seen:
            out, why = None, f"quest {out['id']}: id is used twice"
        if why:
            cfg.problems.append(why)
        if out:
            seen.add(out["id"])
            cfg.quests.append(out)
    seen = set()
    for t in raw.get("templates") or []:
        out, why = _check_template(t)
        if out and out["id"] in seen:
            out, why = None, f"template {out['id']}: id is used twice"
        if why:
            cfg.problems.append(why)
        if out:
            seen.add(out["id"])
            cfg.templates.append(out)
    return cfg
