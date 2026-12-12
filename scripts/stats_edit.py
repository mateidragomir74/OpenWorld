"""Make a "Play count" (stats card) edit from one clip.

    python -m scripts.stats_edit CLIP --song "E85" --artist "Don Toliver" [--plays 179] [--out out.mp4]

Looks up the cover on iTunes (cached in data/covers; none found: a square with the artist's initial),
keeps the clip's own sound, writes a 1080x1920 MP4 next to the clip unless --out is given.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from app.media import autoedit, cover

ROOT = Path(__file__).resolve().parent.parent


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("clip")
    ap.add_argument("--song", required=True)
    ap.add_argument("--artist", required=True)
    ap.add_argument("--plays", type=int, default=None)
    ap.add_argument("--line", default="", help="replaces the big line under the card")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    clip = Path(a.clip)
    out = Path(a.out) if a.out else clip.with_name(clip.stem + "_play_count.mp4")
    cov = cover.find_cover(a.song, a.artist, ROOT / "data" / "covers")
    print("cover:", cov or "none found, using the initial")
    caption = {"artist": a.artist, "song": a.song, "cover": str(cov) if cov else None}
    tpl = {"beats_per_shot": 8, "punch_in": 1.0, "caption_style": "stats_card", "audio": "own", "plays": a.plays, "hook_text": a.line}
    res = autoedit.make_edit([clip], None, out, caption, template=tpl)
    print(f"wrote {res['out_path']} in {res['render_s']:.1f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
