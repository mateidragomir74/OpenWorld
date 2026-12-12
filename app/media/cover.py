"""Song metadata for the stats card: title, artist, length, cover. iTunes Search first, Deezer when iTunes has no match.
Both are public and need no key. Cached on disk; never raises."""
from __future__ import annotations

import hashlib
import io
import json
import re
from pathlib import Path

import httpx

SEARCH_URL = "https://itunes.apple.com/search"
DEEZER_URL = "https://api.deezer.com/search"
SIZE = 600


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _close(a: str, b: str) -> bool:
    a, b = _norm(a), _norm(b)
    return bool(a and b) and (a in b or b in a)


def _pick(cands: list[dict], song: str, artist: str) -> dict | None:
    """The first candidate whose artist AND title match: another song by the same artist is not a match."""
    for c in cands:
        if c.get("art_url") and _close(artist, c.get("artist", "")) and _close(song, c.get("title", "")):
            return c
    return None


def _itunes(client, song, artist) -> list[dict]:
    r = client.get(SEARCH_URL, params={"term": f"{song} {artist}", "entity": "song", "limit": 25})
    r.raise_for_status()
    out = []
    for x in r.json().get("results") or []:
        ms = x.get("trackTimeMillis")
        out.append({"title": x.get("trackName", ""), "artist": x.get("artistName", ""), "duration_s": round(ms / 1000.0, 1) if ms else None,
                    "art_url": (x.get("artworkUrl100") or "").replace("100x100bb", f"{SIZE}x{SIZE}bb"), "source": "itunes"})
    return out


def _deezer(client, song, artist) -> list[dict]:
    r = client.get(DEEZER_URL, params={"q": f'artist:"{artist}" track:"{song}"', "limit": 25})
    r.raise_for_status()
    out = []
    for x in r.json().get("data") or []:
        al = x.get("album") or {}
        out.append({"title": x.get("title", ""), "artist": (x.get("artist") or {}).get("name", ""),
                    "duration_s": float(x["duration"]) if x.get("duration") else None,
                    "art_url": al.get("cover_xl") or al.get("cover_big") or "", "source": "deezer"})
    return out


def lookup(song: str, artist: str, cache_dir, client: httpx.Client | None = None) -> dict | None:
    """{"title", "artist", "duration_s", "source", "cover"} (cover: cached 600x600 JPEG path, or None); None: no match."""
    if not (song or "").strip() or not (artist or "").strip():
        return None
    cache_dir = Path(cache_dir)
    key = hashlib.md5(f"{_norm(artist)}|{_norm(song)}".encode()).hexdigest()
    out, meta_f = cache_dir / (key + ".jpg"), cache_dir / (key + ".json")
    if out.is_file() and meta_f.is_file():
        try:
            return {**json.loads(meta_f.read_text(encoding="utf-8")), "cover": out}
        except ValueError:
            pass
    own = client is None
    client = client or httpx.Client(timeout=10, follow_redirects=True)
    try:
        hit = None
        for source in (_itunes, _deezer):
            try:
                hit = _pick(source(client, song, artist), song, artist)
            except Exception:
                hit = None
            if hit:
                break
        if hit is None:
            return None
        meta = {k: hit[k] for k in ("title", "artist", "duration_s", "source")}
        cov = None
        try:
            img = client.get(hit["art_url"])
            img.raise_for_status()
            from PIL import Image
            im = Image.open(io.BytesIO(img.content)).convert("RGB").resize((SIZE, SIZE))
            cache_dir.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".part")
            im.save(tmp, "JPEG", quality=92)
            tmp.replace(out)
            meta_f.write_text(json.dumps(meta), encoding="utf-8")
            cov = out
        except Exception:
            cov = None
        return {**meta, "cover": cov}
    finally:
        if own:
            client.close()


def find_cover(song: str, artist: str, cache_dir, client: httpx.Client | None = None) -> Path | None:
    """Path to a 600x600 JPEG cover for song + artist, or None when there is no match or no network."""
    m = lookup(song, artist, cache_dir, client)
    return m["cover"] if m else None
