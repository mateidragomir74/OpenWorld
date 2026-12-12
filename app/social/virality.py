"""Virality note per rendered variant, 0-99. The note is only the starting point before real views come in.

LocalScorer (default): note = round(99 * clip score * loudness of the variant's first 2 s). Shown as "Local estimate".
OpusClip is one optional scorer behind the same interface (Task 9 of the plan, gated on a paid key): it is used only
when social.json says opusclip.send == "all" AND OPUSCLIP_API_KEY is set. Until it exists, make_scorer returns
LocalScorer whatever the config says. A scorer never raises.
"""
from __future__ import annotations


class LocalScorer:
    source = "local"

    def score(self, variant_path, clip: dict) -> dict:
        try:
            from app.media import rank
            clip_score = float(((clip or {}).get("scores") or {}).get("score", 0.0))
            energy = rank.audio_energy(variant_path, max_s=2.0)
            note = int(round(99 * max(0.0, min(1.0, clip_score)) * max(0.0, min(1.0, energy))))
        except Exception:  # noqa: BLE001  (a scorer never raises)
            note = 0
        return {"note": max(0, min(99, note)), "source": "local", "components": None}


def make_scorer(cfg) -> LocalScorer:
    """The scorer for this config. OpusClip is not wired in yet (no key): always the local estimate."""
    return LocalScorer()
