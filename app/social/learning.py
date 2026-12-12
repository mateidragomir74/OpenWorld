"""Learning which edit template works, from views. Pure Python, no media imports.

Everything is on a 0-99 scale:
  view_score(v) = min(99, 16.5 * log10(v + 1))          (1 000 000 views = 99)
  prior(t)      = mean virality note of every rendered variant of template t, 50 when there is none
  mean(t)       = (K * prior(t) + sum of view_score) / (K + n),  K = 3,  n = posted observations of t that have views
Recommendation among a clip's ready variants of enabled templates: "best" = highest mean, "testing" = fewest
observations among the others; ties go to the template earlier in social.json.

State (toggles, observations, note sums, the simulation's favourite) is saved to social_state.json after every change
(temp file, then replace) and loaded at start, so an app restart keeps what the social team typed in.
"""
from __future__ import annotations

import json
import math
import threading
from pathlib import Path

K = 3
PRIOR_DEFAULT = 50.0


def view_score(views: int) -> float:
    return min(99.0, 16.5 * math.log10(max(0, int(views)) + 1))


class SocialState:
    def __init__(self, path: Path | None, template_ids: list[str]):
        self.path = Path(path) if path else None
        self.template_ids = list(template_ids)
        self._lock = threading.RLock()
        self._enabled: dict[str, bool] = {}
        self._notes: dict[str, list[float]] = {}             # tid -> [sum, count]
        self._obs: dict[str, dict[str, dict]] = {}           # clip_id -> tid -> {"posted", "views", "sim"}
        self.sim_favourite: str | None = None
        self._load()

    # ------------------------------------------------------------------ persistence
    def _load(self) -> None:
        if not self.path or not self.path.is_file():
            return
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            enabled = {str(k): bool(v) for k, v in (d.get("enabled") or {}).items()}
            notes = {str(k): [float(v[0]), float(v[1])] for k, v in (d.get("notes") or {}).items()}
            obs = {}
            for cid, per in (d.get("obs") or {}).items():
                obs[str(cid)] = {}
                for tid, o in per.items():
                    views = o.get("views")
                    obs[str(cid)][str(tid)] = {"posted": bool(o.get("posted")), "sim": bool(o.get("sim")),
                                               "views": int(views) if isinstance(views, (int, float)) and not isinstance(views, bool) else None}
            fav = d.get("sim_favourite")
        except (OSError, ValueError, TypeError, AttributeError, IndexError):
            return                     # a corrupt file starts empty instead of crashing the app
        self._enabled, self._notes, self._obs = enabled, notes, obs
        self.sim_favourite = fav if isinstance(fav, str) else None

    def _save(self) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"enabled": self._enabled, "notes": self._notes, "obs": self._obs,
                                       "sim_favourite": self.sim_favourite}, indent=1), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    # ------------------------------------------------------------------ changes
    def set_enabled(self, tid: str, on: bool) -> None:
        with self._lock:
            self._enabled[tid] = bool(on)
            self._save()

    def enabled(self) -> list[str]:
        with self._lock:
            return [t for t in self.template_ids if self._enabled.get(t, True)]

    def add_note(self, tid: str, note: float) -> None:
        with self._lock:
            s = self._notes.setdefault(tid, [0.0, 0.0])
            s[0] += float(note)
            s[1] += 1
            self._save()

    def set_obs(self, clip_id: str, tid: str, posted: bool, views: int | None, sim: bool = False) -> None:
        with self._lock:
            per = self._obs.setdefault(clip_id, {})
            if posted:
                per[tid] = {"posted": True, "views": None if views is None else int(views), "sim": bool(sim)}
            else:
                per.pop(tid, None)
                if not per:
                    self._obs.pop(clip_id, None)
            self._save()

    def obs(self, clip_id: str, tid: str) -> dict | None:
        with self._lock:
            o = self._obs.get(clip_id, {}).get(tid)
            return dict(o) if o else None

    def set_favourite(self, tid: str | None) -> None:
        with self._lock:
            self.sim_favourite = tid
            self._save()

    def clear_sim(self) -> int:
        with self._lock:
            n = 0
            for cid in list(self._obs):
                for tid in [t for t, o in self._obs[cid].items() if o.get("sim")]:
                    del self._obs[cid][tid]
                    n += 1
                if not self._obs[cid]:
                    del self._obs[cid]
            self.sim_favourite = None
            self._save()
            return n

    def has_sim(self) -> bool:
        with self._lock:
            return any(o.get("sim") for per in self._obs.values() for o in per.values())

    # ------------------------------------------------------------------ numbers
    def stats(self) -> dict[str, dict]:
        with self._lock:
            out = {}
            for tid in self.template_ids:
                s, c = self._notes.get(tid, [0.0, 0.0])
                prior = s / c if c else PRIOR_DEFAULT
                seen = [per[tid] for per in self._obs.values() if tid in per and per[tid].get("posted")]
                with_views = [o for o in seen if o.get("views") is not None]
                total = sum(view_score(o["views"]) for o in with_views)
                out[tid] = {"prior": prior, "mean": (K * prior + total) / (K + len(with_views)), "n": len(with_views),
                            "n_sim": sum(1 for o in with_views if o.get("sim")), "posts": len(seen),
                            "enabled": self._enabled.get(tid, True)}
            return out

    def recommend(self, ready_tids: list[str]) -> list[dict]:
        with self._lock:
            st = self.stats()
            ready = set(ready_tids)
            cands = [(i, t) for i, t in enumerate(self.template_ids) if t in ready and st[t]["enabled"]]
            if not cands:
                return []
            best = min(cands, key=lambda it: (-st[it[1]]["mean"], it[0]))
            out = [{"template_id": best[1], "why": "best"}]
            rest = [it for it in cands if it != best]
            if rest:
                test = min(rest, key=lambda it: (st[it[1]]["n"], it[0]))
                out.append({"template_id": test[1], "why": "testing"})
            return out

    def render_order(self) -> list[str]:
        """Enabled templates: best, testing, then the rest in config order. The first is the fan's variant."""
        with self._lock:
            en = self.enabled()
            head = [r["template_id"] for r in self.recommend(en)]
            return head + [t for t in en if t not in head]
