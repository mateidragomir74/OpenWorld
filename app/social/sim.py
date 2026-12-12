"""'Simulate 24h': made-up views for the demo, so the recommendation can be seen to move. Every observation is flagged
`sim` and the page says so ("Views on this page are simulated."); "Clear simulated views" removes them.

Each press goes clip by clip, oldest first, and gives every recommended variant that has no observation yet
    views = round(10 ** (2.5 + 2.5 * pref[t] + gauss(0, 0.15)))
pref is 1.0 for a hidden favourite (about 100 000 views) and a fixed 0..0.3 for every other template (300 to 1 800 views).
The favourite is the "testing" pick of the first clip handled at the first press (its "best" pick if it has only one
candidate): it is not the current leader, so the move is visible, and it gets views in that same press. Each number comes
from its own seeded generator, so results do not depend on call order. Real observations are never overwritten.
"""
from __future__ import annotations

import random

SEED = 7


def _pref(tid: str, favourite: str | None, seed: int) -> float:
    return 1.0 if tid == favourite else random.Random(f"{seed}:pref:{tid}").uniform(0.0, 0.3)


def simulated_views(clip_id: str, tid: str, favourite: str | None, seed: int = SEED) -> int:
    noise = random.Random(f"{seed}:{clip_id}:{tid}").gauss(0.0, 0.15)
    return int(round(10 ** (2.5 + 2.5 * _pref(tid, favourite, seed) + noise)))


def simulate_24h(state, clips: list[dict], seed: int = SEED) -> int:
    """Write simulated views for the recommended variants of `clips` (eligible, not left out). Returns how many."""
    added = 0
    for c in sorted(clips, key=lambda c: c.get("created") or 0):
        ready = [tid for tid, v in (c.get("variants") or {}).items() if v.get("status") == "ready"]
        recs = state.recommend(ready)                       # stats re-read per clip: exploration spreads within a press
        if not recs:
            continue
        if state.sim_favourite is None:
            state.set_favourite(recs[1]["template_id"] if len(recs) > 1 else recs[0]["template_id"])
        for r in recs:
            tid = r["template_id"]
            if state.obs(c["clip_id"], tid) is not None:
                continue
            state.set_obs(c["clip_id"], tid, True, simulated_views(c["clip_id"], tid, state.sim_favourite, seed), sim=True)
            added += 1
    return added
