"""Clip pipeline: match a fan clip to a timetable track, score it, cut a 15 s vertical edit, build the artist pack.

`ClipPipeline` is a callable with the signature of the server hook `process_clip(clip_id, path, quest, fan)`.
The server runs it on `pipeline.executor` (own pool, `workers` threads); the rest queue there (their record
stays "received" until a thread is free). It never raises into the server on its own account: the server marks the
record "failed" with the reason when an exception comes out.

`build_pack(records, sets, ...)` is a pure function used by GET /api/artist/pack.
"""
from __future__ import annotations

import hashlib
import subprocess
from concurrent.futures import ThreadPoolExecutor
import time
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
MAX_WORKERS = 2
AMBIGUOUS_RATIO = 0.97
MOMENTS_ID = "moments"
MOMENTS_NAME = "Festival moments"
HOOKS = [
    "You had to be there",
    "Front of the crowd, phones up",
    "Loud enough to feel it",
    "The night in fifteen seconds",
    "This is what the room sounded like",
    "One chorus, ten thousand voices",
]
FILM_LABELS = {
    "drop_your_clip": "Drop your clip",
    "film_the_festival": "Film the festival",
    "dispersal_angle": "Dispersal angle",
    "first_set_crew": "First-set crew",
}
SCORE_KEYS = ("steadiness", "sharpness", "audio_energy", "motion")


def timetable_sets(config: dict) -> list[dict]:
    """One entry per timetable set: id, artist, song, stage, time (HH:MM), track file name."""
    from app.ui_state import clock_label
    zones = {z["id"]: z["name"] for z in config.get("zones", [])}
    out = []
    for s in config.get("timetable", []):
        out.append({"id": s["id"], "artist": s["artist"], "song": s.get("title") or "", "stage": zones.get(s["zone_id"], s["zone_id"]),
                    "time": clock_label(float(s["start_min"]) * 60.0), "track": s.get("track")})
    return out


def pick_hook(clip_id: str) -> str:
    return HOOKS[int(hashlib.md5(clip_id.encode()).hexdigest(), 16) % len(HOOKS)]


class ClipPipeline:
    manages_status = True        # the server leaves the "editing" status to us (a clip waiting for a slot is not editing yet)

    def __init__(self, config: dict, edits_dir: Path, mark: Callable[..., None], tracks_dir: Path | None = None,
                 workers: int = MAX_WORKERS):
        self.config = config
        self.edits_dir = Path(edits_dir)
        self.edits_dir.mkdir(parents=True, exist_ok=True)
        self.mark = mark
        self.tracks_dir = Path(tracks_dir) if tracks_dir else ROOT / "data" / "tracks"
        self.executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="clip-edit")   # own pool: waiting clips never hold server threads
        self.sets = timetable_sets(config)
        self.festival = config.get("festival", "Festival")
        self.day = "Day 1"

    # ------------------------------------------------------------------ tracks
    def tracks(self) -> dict[str, dict]:
        """track path -> set dict, for tracks that exist on disk."""
        out = {}
        for s in self.sets:
            if s.get("track") and (self.tracks_dir / s["track"]).is_file():
                out[str(self.tracks_dir / s["track"])] = s
        return out

    def warm(self) -> None:
        """Load track features and beat grids now so the first clip of the night is not the slow one."""
        try:
            from app.media import audio_match, autoedit
            for tp in self.tracks():
                audio_match.track_features(tp)
                autoedit.beat_grid(tp)
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------ main entry
    def __call__(self, clip_id: str, path: str, quest: dict, fan: dict) -> dict:
        return self._run(clip_id, path, quest, fan)

    def _run(self, clip_id: str, path: str, quest: dict, fan: dict) -> dict:
        from app.media import audio_match, autoedit, rank
        t0 = time.time()
        by_path = self.tracks()
        sets = {s["id"]: s for s in self.sets}
        self.mark(clip_id, message="Checking your clip...")

        match = {"track": None, "offset_s": 0.0, "confidence": 0.0, "runner_up_ratio": 1.0}
        match_error = None
        if by_path:
            try:
                match = audio_match.match_track(path, list(by_path))
            except Exception as e:  # noqa: BLE001  (a clip we cannot match is still edited with its own audio)
                match_error = f"{type(e).__name__}: {e}"
        matched = by_path.get(match["track"]) if match.get("track") else None

        try:
            scores = rank.score_clip(path)
        except Exception as e:  # noqa: BLE001
            scores = {"steadiness": 0.0, "sharpness": 0.0, "audio_energy": 0.0, "motion": 0.0, "score": 0.0}
            match_error = (match_error or "") + f" score: {type(e).__name__}"

        quest_set = sets.get(quest.get("set_id") or "")
        filed = matched or quest_set
        ratio = float(match.get("runner_up_ratio", 1.0))
        info = {
            "matched": matched is not None,
            "set_id": filed["id"] if filed else MOMENTS_ID,
            "artist": filed["artist"] if filed else MOMENTS_NAME,
            "song": matched["song"] if matched else "",
            "confidence": round(float(match.get("confidence", 0.0)), 4),
            "runner_up_ratio": round(ratio, 4),
            "position_ambiguous": bool(matched and ratio >= AMBIGUOUS_RATIO),
            "offset_s": round(float(match.get("offset_s", 0.0)), 3),
            "scores": {k: round(float(scores.get(k, 0.0)), 4) for k in (*SCORE_KEYS, "score")},
            "match_note": match_error,
        }
        self.mark(clip_id, status="editing", message="Making your edit...", **info)

        out = self.edits_dir / f"{clip_id}.mp4"
        caption = {"artist": filed["artist"] if filed else self.festival, "song": info["song"], "festival": self.festival,
                   "day": self.day, "hook": pick_hook(clip_id)}
        res = autoedit.make_edit([path], matched and match["track"], out, caption, duration=15.0)
        poster = self.edits_dir / f"{clip_id}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-nostdin", "-ss", "3", "-i", str(out), "-frames:v", "1",
                        "-vf", "scale=360:-2", "-q:v", "4", str(poster)], capture_output=True, timeout=60)
        self.mark(clip_id, poster_path=str(poster) if poster.is_file() else None, render_s=round(float(res["render_s"]), 2),
                  edit_width=res.get("width"), edit_height=res.get("height"), total_s=round(time.time() - t0, 2))
        return {"edit_path": str(out), "message": "Your edit is ready."}


# ------------------------------------------------------------------------------ pack
def _clip_view(c: dict) -> dict:
    s = c.get("scores") or {}
    return {
        "clip_id": c["clip_id"], "fan_label": c.get("fan_name") or "Fan", "film_type": c.get("film_type"),
        "quest_type": FILM_LABELS.get(c.get("film_type") or "", "Clip quest"), "zone_id": c.get("zone_id"),
        "score": float(s.get("score", 0.0)),
        "bars": {"steadiness": float(s.get("steadiness", 0.0)), "sharpness": float(s.get("sharpness", 0.0)),
                 "sound": float(s.get("audio_energy", 0.0)), "motion": float(s.get("motion", 0.0))},
        "position_ambiguous": bool(c.get("position_ambiguous")), "matched": bool(c.get("matched")),
        "confidence": c.get("confidence"), "render_s": c.get("render_s"),
        "poster_url": f"/api/artist/poster/{c['clip_id']}" if c.get("poster_path") else None,
        "edit_url": f"/api/artist/edit/{c['clip_id']}",
        "created": c.get("created"),
    }


def build_pack(records: list[dict], sets: list[dict], festival: str, day: str = "Day 1", top_n: int = 12) -> dict:
    groups = {s["id"]: {"set_id": s["id"], "artist": s["artist"], "song": s["song"], "stage": s["stage"], "time": s["time"],
                        "received": 0, "ready": 0, "clips": []} for s in sets}
    groups[MOMENTS_ID] = {"set_id": MOMENTS_ID, "artist": MOMENTS_NAME, "song": "", "stage": "Around the site", "time": "",
                          "received": 0, "ready": 0, "clips": []}
    for c in records:
        g = groups.get(c.get("set_id") or MOMENTS_ID) or groups[MOMENTS_ID]
        g["received"] += 1
        if c.get("status") == "ready" and c.get("edit_path"):
            g["ready"] += 1
            g["clips"].append(_clip_view(c))
    out = []
    for g in groups.values():
        g["clips"].sort(key=lambda v: (-v["score"], v.get("created") or 0))
        g["featured"] = [v["clip_id"] for v in g["clips"][:3]]
        g["clips"] = g["clips"][:top_n]
        if g["set_id"] == MOMENTS_ID and not g["received"]:
            continue
        out.append(g)
    totals = {"clips_received": len(records), "edits_ready": sum(1 for c in records if c.get("status") == "ready"),
              "fans_filmed": len({c.get("fan_id") for c in records}), "edits_failed": sum(1 for c in records if c.get("status") == "failed"),
              "edits_pending": sum(1 for c in records if c.get("status") in ("received", "editing"))}
    return {"festival": festival, "day": day, "totals": totals, "sets": out,
            "rights_note": "Submitting a clip includes the uploader's permission to use it. That permission does not cover other people visible in the shot."}
