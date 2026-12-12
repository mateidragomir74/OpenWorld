"""Drop a clip in, get back the edited clip and its score.

    python -m scripts.process_clip                      # every new clip in data/inbox -> data/outbox/<name>/
    python -m scripts.process_clip --watch              # same, and keep watching the folder
    python -m scripts.process_clip clip.mp4 --song "Playboi Carti - Stop Breathing"

For each clip, in data/outbox/<clip name>/:
  edit.mp4    the "Play count" edit (stats card with the real cover, the clip's own sound, 1080x1920)
  score.json  OpusClip's score of the RAW clip (score, hook, coherence, connection, trend, their comments),
              the song and where it came from, the numbers on the card, the status

The song comes from --song, else AudD (env AUDD_API_TOKEN, optional), else a file name like "Artist - Title.mp4".
None of them: status "needs_manual_song", the score is still made; rename the file "Artist - Title.mp4" and it runs again.
OpusClip needs env OPUSCLIP_API_KEY and costs credits (10 a clip at least): a clip already scored is never sent again.
--no-score skips it.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.media import autoedit, cover, recognize
from app.social import opusclip

ROOT = Path(__file__).resolve().parent.parent
INBOX, OUTBOX, COVERS = ROOT / "data" / "inbox", ROOT / "data" / "outbox", ROOT / "data" / "covers"
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
PLAYS_MIN, PLAYS_MAX = 80, 250


def _write(d: Path, rep: dict) -> dict:
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "score.json.part"
    tmp.write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(d / "score.json")
    return rep


def _score(clip: Path, key: str | None, prev: dict, log) -> tuple[dict | None, str | None]:
    if prev.get("opusclip"):
        return prev["opusclip"], None
    if not key:
        return None, None
    try:
        return opusclip.score_clip(clip, key, log=log), None
    except Exception as e:                       # OpusClipError, or anything else: the edit still gets made
        return None, f"opusclip: {e}"


def _song(clip: Path, song: str | None, audd_token: str | None) -> dict | None:
    if song:
        s = recognize.song_from_text(song)
        return {**s, "source": "manual"} if s else None
    s = recognize.recognize_clip(clip, token=audd_token)
    if s:
        return {**s, "source": "AudD"}
    s = recognize.song_from_text(clip.stem)
    return {**s, "source": "file name"} if s else None


def process(clip, out_root=OUTBOX, song: str | None = None, key: str | None = None, audd_token: str | None = None,
            seed: int | None = None, plays: int | None = None, line: str = "", log=lambda s: None) -> dict:
    clip, out_root = Path(clip), Path(out_root)
    d = out_root / clip.stem
    prev = {}
    if (d / "score.json").is_file():
        try:
            prev = json.loads((d / "score.json").read_text(encoding="utf-8"))
        except ValueError:
            prev = {}
    rep = {"clip": clip.name, "status": "working", "opusclip": None, "song": None, "numbers": None, "edit": None, "errors": []}
    with ThreadPoolExecutor(1) as pool:
        scoring = pool.submit(_score, clip, key, prev, log)          # 2-3 min at OpusClip while the edit renders here
        s = _song(clip, song, audd_token)
        if s is None:
            rep["status"] = "needs_manual_song"
            log("song: not found (rename the file 'Artist - Title.mp4' or pass --song)")
        else:
            meta = cover.lookup(s["title"], s["artist"], COVERS) or {}
            s = {"artist": meta.get("artist") or s["artist"], "title": meta.get("title") or s["title"], "source": s["source"]}
            rep["song"] = s
            log(f"song: {s['artist']} - {s['title']} ({s['source']})")
            n = plays or random.Random(seed).randint(PLAYS_MIN, PLAYS_MAX)
            track_s = meta.get("duration_s")
            n, minutes = autoedit.stats_numbers(s["title"], s["artist"], n, track_s)
            rep["numbers"] = {"plays": n, "minutes": minutes, "track_s": track_s}
            caption = {"artist": s["artist"], "song": s["title"], "cover": str(meta["cover"]) if meta.get("cover") else None,
                       "track_s": track_s}
            tpl = {"beats_per_shot": 8, "punch_in": 1.0, "caption_style": "stats_card", "audio": "own", "plays": n, "hook_text": line}
            try:
                res = autoedit.make_edit([clip], None, d / "edit.mp4", caption, template=tpl)
                rep["edit"] = str(Path(res["out_path"]).name)
                rep["status"] = "done"
                log(f"edit: {d / 'edit.mp4'}")
            except Exception as e:
                rep["status"] = "edit_failed"
                rep["errors"].append(f"edit: {e}")
        rep["opusclip"], err = scoring.result()
        if err:
            rep["errors"].append(err)
    if rep["opusclip"]:
        o = rep["opusclip"]
        log(f"score: {o['score']}/100  hook {o['hook']}  coherence {o['coherence']}  connection {o['connection']}  trend {o['trend']}")
    return _write(d, rep)


def process_folder(inbox=INBOX, out_root=OUTBOX, min_age_s: float = 0.0, **kw) -> list[dict]:
    """Every video in inbox without a result yet. min_age_s skips files still being copied in."""
    inbox, out_root = Path(inbox), Path(out_root)
    done = []
    for f in sorted(inbox.iterdir()) if inbox.is_dir() else []:
        if f.suffix.lower() not in VIDEO_EXT or (out_root / f.stem / "score.json").is_file():
            continue
        if min_age_s and time.time() - f.stat().st_mtime < min_age_s:
            continue
        done.append(process(f, out_root, **kw))
    return done


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Drop a clip in, get the edited clip and its score.")
    ap.add_argument("path", nargs="?", default=str(INBOX), help="a clip, or a folder (default data/inbox)")
    ap.add_argument("--out", default=str(OUTBOX))
    ap.add_argument("--song", help='"Artist - Title"')
    ap.add_argument("--plays", type=int)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--line", default="", help="replaces the big line under the card")
    ap.add_argument("--no-score", action="store_true", help="do not send to OpusClip")
    ap.add_argument("--watch", action="store_true", help="keep watching the folder")
    a = ap.parse_args(argv)
    key = None if a.no_score else os.environ.get("OPUSCLIP_API_KEY")
    if not a.no_score and not key:
        print("OPUSCLIP_API_KEY is not set: no score, the edit is still made", file=sys.stderr)
    kw = dict(key=key, audd_token=os.environ.get("AUDD_API_TOKEN"), seed=a.seed, plays=a.plays, line=a.line,
              log=lambda s: print(s, flush=True))
    p = Path(a.path)
    if p.is_file():
        rep = process(p, a.out, song=a.song, **kw)
        print(f"{rep['status']}: {Path(a.out) / p.stem}")
        return 0 if rep["status"] == "done" else 1
    p.mkdir(parents=True, exist_ok=True)
    print(f"inbox: {p}\noutbox: {a.out}")
    while True:
        for rep in process_folder(p, a.out, min_age_s=3 if a.watch else 0, **kw):
            print(f"{rep['clip']}: {rep['status']}")
        if not a.watch:
            return 0
        time.sleep(5)


if __name__ == "__main__":
    raise SystemExit(main())
