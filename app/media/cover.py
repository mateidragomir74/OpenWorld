"""Song cover for the stats card, from the public iTunes Search API (no key). Cached on disk; never raises."""
from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path

import httpx

SEARCH_URL = "https://itunes.apple.com/search"
SIZE = 600


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _pick(results: list[dict], song: str, artist: str) -> dict | None:
    """The first result whose artist matches; one whose title matches too wins."""
    a, t = _norm(artist), _norm(song)
    by_artist = [r for r in results if r.get("artworkUrl100") and a and (a in _norm(r.get("artistName", "")) or _norm(r.get("artistName", "")) in a)]
    for r in by_artist:
        if t and (t in _norm(r.get("trackName", "")) or _norm(r.get("trackName", "")) in t):
            return r
    return by_artist[0] if by_artist else None


def find_cover(song: str, artist: str, cache_dir, client: httpx.Client | None = None) -> Path | None:
    """Path to a 600x600 JPEG cover for song + artist, or None when there is no match or no network."""
    if not (song or "").strip() or not (artist or "").strip():
        return None
    cache_dir = Path(cache_dir)
    out = cache_dir / (hashlib.md5(f"{_norm(artist)}|{_norm(song)}".encode()).hexdigest() + ".jpg")
    if out.is_file():
        return out
    own = client is None
    client = client or httpx.Client(timeout=10, follow_redirects=True)
    try:
        r = client.get(SEARCH_URL, params={"term": f"{song} {artist}", "entity": "song", "limit": 10})
        r.raise_for_status()
        hit = _pick(r.json().get("results") or [], song, artist)
        if hit is None:
            return None
        url = hit["artworkUrl100"].replace("100x100bb", f"{SIZE}x{SIZE}bb")
        img = client.get(url)
        img.raise_for_status()
        from PIL import Image
        im = Image.open(io.BytesIO(img.content)).convert("RGB")
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".part")
        im.save(tmp, "JPEG", quality=92)
        tmp.replace(out)
        return out
    except Exception:
        return None
    finally:
        if own:
            client.close()
