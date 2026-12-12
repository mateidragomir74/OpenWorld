"""Spike 4: does the local `claude` command return a valid quest for fictitious situations, and how fast?

Run from the repo root:  .venv/Scripts/python.exe spikes/4-quest-drafting/run.py [count] [model]
Writes spikes/4-quest-drafting/results.json.
"""
import json
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.core.clock import SimClock  # noqa: E402
from app.core.world import World  # noqa: E402
from app.quests.drafting import BODY_MAX, TITLE_MAX, ClaudeCliDrafter, TemplateDrafter  # noqa: E402
from app.quests.engine import QuestEngine  # noqa: E402
from app.sim.crowd import Scenario  # noqa: E402
from app.sim.taps import TapFeed  # noqa: E402

COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 20
MODEL = sys.argv[2] if len(sys.argv) > 2 else "haiku"
EVENTS = ["surge_main", "bar_nord_idle", "set_ends", "small_set_soon"]


class Recorder(TemplateDrafter):
    def __init__(self):
        self.seen = []

    def on_drafted(self, quest_id, options):
        self.seen.append(options)


def situations(n):
    out, seed = [], 0
    while len(out) < n:
        rng = random.Random(seed)
        clock = SimClock()
        world = World.from_config("app/config/festival.json", rng, n_sim_fans=400)
        rec = Recorder()
        engine = QuestEngine(world, clock, rng, rec, TapFeed(world, clock, rng))
        scenario = Scenario(world, clock, rng)
        for name in rng.sample(EVENTS, k=rng.randint(1, 3)):
            scenario.apply(name)
        for _ in range(30):
            clock.advance(30)
            scenario.tick()
            engine.tick()
        out.extend(rec.seen)
        seed += 1
    return out[:n]


def check(options, reply):
    problems = []
    for key in ("title", "body", "variants", "slots", "tier_index"):
        if key not in reply:
            problems.append(f"missing {key}")
    if len(str(reply.get("title", ""))) > TITLE_MAX:
        problems.append(f"title {len(reply['title'])} chars")
    if len(str(reply.get("body", ""))) > BODY_MAX:
        problems.append(f"body {len(reply['body'])} chars")
    wanted = list(options.get("taste_groups", {}))[:3]
    variants = reply.get("variants") or {}
    for taste in wanted:
        v = variants.get(taste)
        if not isinstance(v, dict) or not v.get("title") or not v.get("body"):
            problems.append(f"no variant for {taste}")
    chosen = options["chosen"]
    try:
        if not 1 <= int(reply.get("slots", 0)) <= chosen["slot_ceiling"]:
            problems.append("slots out of range")
        if not 0 <= int(reply.get("tier_index", -1)) < len(chosen["tiers"]):
            problems.append("tier out of range")
    except (TypeError, ValueError):
        problems.append("slots or tier not a number")
    return problems


def main():
    drafter = ClaudeCliDrafter(model=MODEL, timeout_s=40)
    rows = []
    for i, options in enumerate(situations(COUNT), 1):
        start = time.perf_counter()
        try:
            reply = drafter.rewrite(options)
            problems = check(options, reply)
            error = None
        except Exception as exc:
            reply, problems, error = None, ["no usable reply"], f"{type(exc).__name__}: {exc}"[:200]
        secs = round(time.perf_counter() - start, 2)
        rows.append({"n": i, "quest_type": options["trigger"].get("film_type") or "go", "destination": options["chosen"]["name"],
                     "seconds": secs, "strictly_valid": not problems, "problems": problems, "error": error, "reply": reply})
        print(i, rows[-1]["quest_type"], secs, "ok" if not problems else problems, flush=True)
    times = [r["seconds"] for r in rows]
    usable = sum(1 for r in rows if r["reply"] and r["reply"].get("title") and r["reply"].get("body"))
    summary = {"model": MODEL, "count": len(rows), "usable_replies": usable,
               "strictly_valid": sum(r["strictly_valid"] for r in rows),
               "median_s": round(statistics.median(times), 2), "min_s": min(times), "max_s": max(times),
               "under_3s": sum(t < 3 for t in times)}
    Path(__file__).with_name("results.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
