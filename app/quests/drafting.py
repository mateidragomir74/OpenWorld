"""Quest drafting. The engine builds `options` (allowed choices) and clamps whatever comes back."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

TITLE_MAX = 40
BODY_MAX = 140
REASON_MAX = 120

TASTE_LABEL = {"trap": "Trap fans", "pop": "Pop fans", "house": "House heads", "rock": "Rock fans", "manele": "Manele fans"}
SHORT = {
    None: "a quiet spot nearby",
    "dispersal_angle": "a new angle",
    "film_the_festival": "film the vibe",
    "first_set_crew": "first-set crew",
    "drop_your_clip": "drop your clip",
}


def fit(text: str, limit: int) -> str:
    """Trim to `limit` characters on a word boundary."""
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    if " " in cut[limit // 2:]:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,.;:-") + "…"


class Drafter(Protocol):
    def draft(self, options: dict) -> dict: ...


SOURCE_WORD = {"camera": "camera", "beacon": "beacons", "feed": "feed", "simulated": "simulated"}


def _inputs_by_zone(options: dict) -> dict:
    return {d["zone_id"]: d for d in options.get("inputs") or [] if isinstance(d, dict) and "zone_id" in d}


def _measured_by_feed(inputs: dict) -> bool:
    return any(d.get("source") in ("feed", "beacon") for d in inputs.values())


def density_reason(options: dict, dest: dict) -> str | None:
    """One line on what the numbers say ("Front pen at 1.27 people/m2 (camera), VIP bars quiet: 2 taps/min"), or None."""
    inputs = _inputs_by_zone(options)
    src = inputs.get(options.get("source_zone"))
    if not src or src.get("per_m2") is None:
        return None
    text = f"{options.get('source_name', 'Here')} at {src['per_m2']:.2f} people/m² ({SOURCE_WORD.get(src.get('source'), 'simulated')})"
    d = inputs.get(dest["zone_id"])
    if d and d.get("taps_per_min") is not None:
        text += f", {dest['name']} quiet: {d['taps_per_min']:.0f} taps/min"
    else:
        text += f", {dest['name']} has room, {int(round(dest['walk_min']))} min away"
    return text


def organizer_request(options: dict) -> dict | None:
    """What the organizer asked for by hand (trigger type "organizer"): {"mode", "place", "fill"} or None."""
    trig = options.get("trigger") or {}
    if trig.get("type") != "organizer":
        return None
    attract = trig.get("mode") == "attract"
    place = (options.get("destinations") or [{}])[0].get("name") if attract else options.get("source_name")
    fill = trig.get("dest_fill") if attract else trig.get("source_fill")
    return {"mode": "attract" if attract else "disperse", "place": place or "this area", "fill": float(fill or 0)}


def organizer_reason(req: dict, dest: dict, source_name: str) -> str:
    """"You asked to thin out Stage A (0.84 full): Bar 12 is 2 min away, 31% full." (or the bring-a-crowd wording)."""
    walk, pct = int(round(dest["walk_min"])), int(round(dest["fill"] * 100))
    if req["mode"] == "attract":
        return f"You asked for a crowd at {req['place']} ({req['fill']:.2f} full): {source_name} is {walk} min away."
    return f"You asked to thin out {req['place']} ({req['fill']:.2f} full): {dest['name']} is {walk} min away, {pct}% full."


class TemplateDrafter:
    """Deterministic, no network. Used in tests and as the fallback for any other drafter."""

    def draft(self, options: dict) -> dict:
        trig = options["trigger"]
        ft = trig.get("film_type")
        dests = options["destinations"]
        inputs = _inputs_by_zone(options)
        if _measured_by_feed(inputs):   # a feed site: of equally near places, send people to the one with the fewest taps
            def taps(d):
                v = (inputs.get(d["zone_id"]) or {}).get("taps_per_min")
                return float("inf") if v is None else v
            dest = min(dests, key=lambda d: (d["walk_min"], taps(d), d["fill"], d["zone_id"]))
        else:
            dest = min(dests, key=lambda d: (d["walk_min"], d["fill"], d["zone_id"]))  # ties keep list order: sponsors, then venue
        slots = min(dest["slot_ceiling"], max(1, int(options.get("default_slots") or dest["slot_ceiling"])))
        walk = int(round(dest["walk_min"]))
        pct = int(round(dest["fill"] * 100))
        src = options.get("source_name", "here")
        artist = options.get("artist", "the artist")
        req = organizer_request(options)
        if ft == "dispersal_angle":
            title = "A new angle from the side deck"
            body = f"The front of {src} is packed. {dest['name']} is {walk} min away with room and a clear view. Film the stage from there."
        elif ft == "film_the_festival":
            title = "Film the festival, not the stage"
            body = f"{dest['name']} is quiet right now. Walk {walk} min, film the vibe there and upload your clip."
        elif ft == "first_set_crew":
            title = f"Join the first-set crew: {artist}"
            body = f"{artist} starts soon at {dest['name']}. Get the front rail and film the opening song."
        elif ft == "drop_your_clip":
            title = "Drop your clip"
            body = f"That was {artist}! Upload your best clip from where you stood for a shot at the big screen."
        elif req and req["mode"] == "attract":
            title = f"A quiet round at {dest['name']}"
            body = f"{dest['name']} is {walk} min from {src} and has room. Tap your wristband there to claim your reward."
        elif req:
            title = f"Beat the rush: {dest['name']}"
            body = f"{src} is getting busy. {dest['name']} is {walk} min away and {pct}% full. Tap your wristband there to claim your reward."
        else:
            title = f"Skip the crush: {dest['name']}"
            body = f"{src} is packed. {dest['name']} is {walk} min away and {pct}% full. Tap your wristband there to claim your reward."
        if req:
            reason = organizer_reason(req, dest, src)
        elif ft is None and density_reason(options, dest):
            reason = density_reason(options, dest)
        elif ft is None:
            reason = f"Closest place with room: {walk} min, {pct}% full. {dest.get('sponsor_name') or 'The festival'} pays."
        else:
            reason = f"{dest['name']} has room, {walk} min away."
        variants = {}
        for taste in list(options.get("taste_groups", {}))[:3]:
            label = TASTE_LABEL.get(taste, taste.title())
            variants[taste] = {
                "title": fit(f"{label}: {SHORT.get(ft, 'a quiet spot nearby')}", TITLE_MAX),
                "body": fit(f"{label}: {body}", BODY_MAX),
            }
        return {
            "dest_zone": dest["zone_id"], "option_id": dest.get("option_id"), "reason": fit(reason, REASON_MAX), "slots": slots, "tier_index": 0,
            "title": fit(title, TITLE_MAX), "body": fit(body, BODY_MAX),
            "variants": variants, "drafted_by": "template",
        }


SYSTEM_PROMPT = (
    "You write push-notification copy for a music festival's quest system. "
    "Reply with one JSON object and nothing else: no prose, no code fences."
)

PROMPT = """A festival zone is crowded and the system is inviting fans to a quieter place for a reward.
Write the quest copy. Everything below is fictitious demo data.
If the situation has "organizer_request", the organizer asked for this quest by hand ({{"mode": "disperse"}} to thin out a busy place, {{"mode": "attract"}} to bring people to a quiet one): say so in the copy's reason, keep to the mode, and do not call a place crowded unless the situation says so.

Situation:
{situation}

Return JSON with exactly these keys:
- "title": at most {title_max} characters. Concrete and inviting, no emoji, no exclamation marks in a row.
- "body": at most {body_max} characters. Say where to go, how far it is, and what to do there to claim the reward. Do not invent facts that are not in the situation.
- "variants": an object with one entry for each of these music tastes: {tastes}. Each entry is {{"title": ..., "body": ...}} with the same limits, written so that a fan of that music feels it was meant for them. Do not name real artists or brands.
- "slots": an integer from 1 to {slot_ceiling}: how many fans to invite. Fewer slots feel scarcer; the template suggests {default_slots}.
- "tier_index": an integer from 0 to {max_tier}: which reward to start with (0 is the cheapest). The system raises it later if too few accept, so start low unless the zone is close to full.
"""

GO_PROMPT = """A festival zone is crowded and the system is inviting fans to a quieter place for a reward.
You choose which place, and who pays for the reward, from the options in the situation. Then write the quest copy.
Everything below is fictitious demo data.
If the situation has "organizer_request", the organizer asked for this quest by hand ({{"mode": "disperse"}} to thin out a busy place, {{"mode": "attract"}} to bring people to a quiet one): say so in the copy's reason, keep to the mode, and do not call a place crowded unless the situation says so.

Situation:
{situation}

Return JSON with exactly these keys:
- "option_id": exactly one of the option_id values listed in the situation. Choose the option that suits this situation best: enough spots for the people_to_move (spots_affordable), room at the place, a short walk, a reward that fits these fans, and the money. Money, seen from the festival: when a sponsor pays, the sponsor covers the reward and also pays the festival a fee for every visitor (festival_earns_per_visitor_lei), so it costs the festival nothing; when "the festival" pays, the reward comes out of the festival's own budget (festival_pays_per_visitor_lei, and it can rise if too few accept) and earns nothing.
- "reason": one sentence, at most {reason_max} characters, saying why you chose it. Use only facts from the situation. You may name the sponsor that pays.
- "title": at most {title_max} characters. Concrete and inviting, no emoji, no exclamation marks in a row.
- "body": at most {body_max} characters. Say where to go, how far it is, and what to do there to claim the reward. Do not invent facts that are not in the situation.
- "variants": an object with one entry for each of these music tastes: {tastes}. Each entry is {{"title": ..., "body": ...}} with the same limits, written so that a fan of that music feels it was meant for them. Do not name artists or brands other than the sponsors listed in the situation.
- "slots": an integer from 1 to the chosen option's spots_affordable: how many fans to invite. Fewer slots feel scarcer; the template suggests {default_slots}.
- "tier_index": an integer from 0 to the number of that option's rewards minus 1: which reward to start with (0 is the cheapest). The system raises it later if too few accept, so start low unless the place is close to full.
"""

def _clean_env() -> dict:
    """The environment for the `claude` child process: the basics Windows needs, and nothing from this
    process that looks like a credential or session setting."""
    keep = ("PATH", "USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "SYSTEMROOT",
            "SYSTEMDRIVE", "COMSPEC", "PATHEXT", "TEMP", "TMP", "WINDIR", "PROGRAMDATA", "LANG")
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    if "SYSTEMROOT" in {k.upper() for k in env}:
        env["SystemRoot"] = next(v for k, v in env.items() if k.upper() == "SYSTEMROOT")
    return env


def extract_json(text: str) -> dict:
    """Pull the first JSON object out of a model reply (tolerates code fences and stray prose)."""
    text = str(text).strip()
    start, depth, in_str, esc = text.find("{"), 0, False, False
    if start < 0:
        raise ValueError("no JSON object in reply")
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            esc = (c == "\\") and not esc
            if c == '"' and not esc:
                in_str = False
            if c != "\\":
                esc = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise ValueError("unterminated JSON object in reply")


TASK = {
    None: "walk to the destination and tap their wristband at a terminal there",
    "dispersal_angle": "walk to the destination, film a short clip of the stage from that unusual angle, and upload it",
    "film_the_festival": "walk to the destination, film a short clip of the festival there (not the stage), and upload it",
    "first_set_crew": "go to the destination stage before the set starts, film the opening song from the front, and upload it",
    "drop_your_clip": "stay where they are and upload the best clip they already filmed during the set that just ended",
}


def _measurements(options: dict, chosen: dict | None = None) -> dict:
    """Readings of the source and the destinations, only on sites that know people per square metre."""
    inputs = _inputs_by_zone(options)
    ids = [options.get("source_zone")] + [d["zone_id"] for d in ([chosen] if chosen else options.get("destinations") or []) if "zone_id" in d]
    rows = [{"place": d["name"], "people_per_m2": d.get("per_m2"), "percent_full": int(round(float(d.get("fill") or 0) * 100)),
             "counted_by": SOURCE_WORD.get(d.get("source"), "simulated"), "camera_count": d.get("camera"),
             "wristband_count": d.get("beacon"), "payments_per_minute": d.get("taps_per_min")}
            for zid in ids if (d := inputs.get(zid))]
    return {"measurements": rows} if any(r["people_per_m2"] is not None for r in rows) else {}


def _organizer_note(options: dict) -> dict:
    req = organizer_request(options)
    if not req:
        return {}
    ask = ("bring a crowd to " if req["mode"] == "attract" else "thin out the crowd at ") + str(req["place"])
    return {"organizer_request": {"mode": req["mode"], "asked_for": ask, "place_percent_full": int(round(req["fill"] * 100))}}


def build_prompt(options: dict) -> str:
    chosen = options.get("chosen") or (options.get("destinations") or [{}])[0]
    trig = options.get("trigger", {})
    if trig.get("kind") == "go" and any("option_id" in d for d in options.get("destinations") or []):
        return _go_prompt(options)
    tiers = [t["label"] for t in chosen.get("tiers", [])]
    situation = {
        "crowded_place": options.get("source_name"),
        "what_the_fan_does": TASK.get(trig.get("film_type"), TASK[None]),
        "destination": chosen.get("name"),
        "destination_kind": chosen.get("kind"),
        "destination_percent_full": int(round(float(chosen.get("fill", 0)) * 100)),
        "walk_minutes": chosen.get("walk_min"),
        "rewards_cheapest_first": tiers,
        "paid_by_sponsor": chosen.get("sponsor_id"),
        "artist_on_stage": options.get("artist"),
        "fans_by_taste_in_crowded_place": options.get("taste_groups", {}),
    }
    situation.update(_measurements(options, chosen))
    situation.update(_organizer_note(options))
    tastes = list(options.get("taste_groups", {}))[:3]
    return PROMPT.format(
        situation=json.dumps(situation, ensure_ascii=False, indent=1), title_max=TITLE_MAX, body_max=BODY_MAX,
        tastes=json.dumps(tastes), slot_ceiling=int(chosen.get("slot_ceiling", 1)),
        default_slots=int(options.get("slots") or options.get("default_slots") or 1),
        max_tier=max(0, len(tiers) - 1),
    )


def _go_prompt(options: dict) -> str:
    menu = [{
        "option_id": d["option_id"], "place": d["name"], "kind": d["kind"],
        "percent_full": int(round(float(d["fill"]) * 100)), "walk_minutes": d["walk_min"],
        "rewards_cheapest_first": [{"label": t["label"], "cost_lei": t["cost"]} for t in d["tiers"]],
        "reward_paid_by": d.get("sponsor_name") or "the festival",
        # money from the festival's side: a sponsor pays the reward AND a fee to the festival per visitor;
        # "the festival" pays the reward from its own budget and earns nothing
        "festival_earns_per_visitor_lei": d.get("fee_per_visitor", 0.0) if d.get("sponsor_id") else 0.0,
        "festival_pays_per_visitor_lei": 0.0 if d.get("sponsor_id") else (d["tiers"][0]["cost"] if d["tiers"] else 0.0),
        "spots_affordable": d["slot_ceiling"],
    } for d in options["destinations"]]
    situation = {
        "crowded_place": options.get("source_name"),
        "crowded_place_percent_full": int(round(float(options.get("trigger", {}).get("source_fill", 0)) * 100)),
        "people_to_move": int(options.get("default_slots") or 0),   # how far the crowded place is over its "cleared" line
        "what_the_fan_does": TASK[None],
        "artist_on_stage": options.get("artist"),
        "fans_by_taste_in_crowded_place": options.get("taste_groups", {}),
        "options": menu,
    }
    situation.update(_measurements(options))
    situation.update(_organizer_note(options))
    return GO_PROMPT.format(
        situation=json.dumps(situation, ensure_ascii=False, indent=1), title_max=TITLE_MAX, body_max=BODY_MAX,
        reason_max=REASON_MAX - 20, tastes=json.dumps(list(options.get("taste_groups", {}))[:3]),
        default_slots=int(options.get("slots") or options.get("default_slots") or 1),
    )


def run_claude_cli(prompt: str, timeout_s: float, model: str = "haiku") -> str:
    """Run the local `claude` command once and return the model's text. Raises on any failure."""
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("claude command not found")
    cwd = tempfile.mkdtemp(prefix="quest-draft-")
    try:
        mcp = os.path.join(cwd, "no-mcp.json")
        with open(mcp, "w", encoding="utf-8") as f:
            f.write('{"mcpServers":{}}')
        cmd = [exe, "-p", "--model", model, "--output-format", "json", "--no-session-persistence",
               "--strict-mcp-config", "--mcp-config", mcp, "--disable-slash-commands", "--no-chrome",
               "--tools", "", "--system-prompt", SYSTEM_PROMPT]
        res = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                             timeout=timeout_s, env=_clean_env(), cwd=cwd)
        line = next((ln for ln in res.stdout.splitlines() if ln.lstrip().startswith("{")), "")
        data = json.loads(line)
        if data.get("is_error") or not data.get("result"):
            raise RuntimeError(str(data.get("result") or "empty reply")[:200])
        return str(data["result"])
    finally:
        shutil.rmtree(cwd, ignore_errors=True)


class ClaudeCliDrafter:
    """Drafts with the local `claude` command without ever making the engine wait.

    `draft()` returns the template result at once. When the engine has created the quest it calls
    `on_drafted()`, which starts the model in a worker thread. Finished rewrites are collected by the
    engine through `ready()` on a later tick and applied with `QuestEngine.revise_draft`, which clamps
    them to the same limits as any other draft. Any failure leaves the template copy in place.
    Only fictitious demo data goes into the prompt."""

    def __init__(self, timeout_s: float = 25.0, fallback=None, model: str = "haiku", max_workers: int = 2, runner=None):
        self.timeout_s = timeout_s
        self.fallback = fallback or TemplateDrafter()
        self.model = model
        self.runner = runner or (lambda prompt: run_claude_cli(prompt, self.timeout_s, self.model))
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="quest-draft")
        self._lock = threading.Lock()
        self._pending: set[str] = set()
        self._ready: list[tuple[str, dict]] = []
        self.failures: list[str] = []

    def draft(self, options: dict) -> dict:
        return self.fallback.draft(options)

    def on_drafted(self, quest_id: str, options: dict) -> None:
        with self._lock:
            self._pending.add(quest_id)
        self._pool.submit(self._work, quest_id, options)

    def is_pending(self, quest_id: str) -> bool:
        with self._lock:
            return quest_id in self._pending

    def ready(self) -> list[tuple[str, dict]]:
        with self._lock:
            out, self._ready = self._ready, []
        return out

    def rewrite(self, options: dict) -> dict:
        """One blocking model call. Returns the parsed reply marked as drafted by the model."""
        out = extract_json(self.runner(build_prompt(options)))
        if not out.get("title") or not out.get("body"):
            raise ValueError("reply is missing title or body")
        if (options.get("trigger") or {}).get("kind") == "go" and not isinstance(out.get("option_id"), str):
            # the copy was written for a place the model had in mind: without its pick, keep the template whole
            raise ValueError("go reply is missing option_id")
        out["drafted_by"] = "llm"
        return out

    def _work(self, quest_id: str, options: dict) -> None:
        try:
            out = self.rewrite(options)
            with self._lock:
                self._ready.append((quest_id, out))
        except Exception as exc:  # keep the template copy
            with self._lock:
                self.failures.append(f"{quest_id}: {type(exc).__name__}: {str(exc)[:160]}")
        finally:
            with self._lock:
                self._pending.discard(quest_id)
