"""Which song is in a clip: AudD (token optional, env AUDD_API_TOKEN), or "Artist - Title" in a name. Never raises.

Concert audio often fails (crowd, live version, ad-libs instead of the studio vocals): callers fall back to a name.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

import httpx

AUDD_URL = "https://api.audd.io/"
SEGMENT_S = 12


def song_from_text(text: str) -> dict | None:
    """'Artist - Title' (also with an en dash) -> {"artist", "title"}; anything else -> None."""
    m = re.fullmatch(r"\s*(.+?)\s+[-–]\s+(.+?)\s*", text or "")
    return {"artist": m.group(1), "title": m.group(2)} if m else None


def recognize_file(audio: Path, token: str | None, client: httpx.Client | None = None) -> dict | None:
    own = client is None
    client = client or httpx.Client(timeout=60)
    try:
        data = {"return": "apple_music"}
        if token:
            data["api_token"] = token
        with open(audio, "rb") as f:
            r = client.post(AUDD_URL, data=data, files={"file": (Path(audio).name, f, "audio/mpeg")})
        if r.status_code >= 400:
            return None
        res = (r.json() or {}).get("result")
        if not res or not res.get("title"):
            return None
        return {"artist": res.get("artist", ""), "title": res["title"]}
    except Exception:
        return None
    finally:
        if own:
            client.close()


def recognize_clip(clip: Path, token: str | None = None) -> dict | None:
    """Cut SEGMENT_S of mono audio from the start of the clip and ask AudD."""
    with tempfile.TemporaryDirectory() as td:
        seg = Path(td) / "seg.mp3"
        p = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(clip), "-t", str(SEGMENT_S), "-vn", "-ac", "1",
                            "-ar", "44100", "-b:a", "128k", str(seg)], capture_output=True)
        if p.returncode != 0 or not seg.is_file():
            return None
        return recognize_file(seg, token)
