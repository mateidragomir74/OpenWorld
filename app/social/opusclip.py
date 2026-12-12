"""OpusClip: score one raw clip (upload, make a project, wait, read the best clip's judge result).

Each project costs credits (10 at least), so callers keep the result and never send the same clip twice.
The key comes from the caller (env OPUSCLIP_API_KEY); it is never logged.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

import httpx

BASE = "https://api.opus.pro"
DONE, FAILED = {"COMPLETE", "COMPLETED", "DONE"}, {"FAILED", "ERROR"}
POLL_S, MAX_WAIT_S = 20, 30 * 60


class OpusClipError(RuntimeError):
    pass


def _ok(r: httpx.Response, what: str) -> httpx.Response:
    if r.status_code >= 400:
        raise OpusClipError(f"{what}: HTTP {r.status_code} {r.text[:200]}")
    return r


def upload(path: Path, client: httpx.Client, headers: dict) -> str:
    """Upload a local file; returns the uploadId to give a project as videoUrl."""
    up = _ok(client.post(f"{BASE}/api/upload-links-v2", headers=headers, json={"usecase": "LocalUpload"}), "upload link").json()
    h = dict(up.get("requiredHeaders") or {})
    h["Content-Length"] = "0"
    loc = _ok(client.post(up["url"], headers=h, content=b""), "upload start").headers.get("location")
    if not loc:
        raise OpusClipError("upload start: no location")
    _ok(client.put(loc, headers={"Content-Type": "application/octet-stream"}, content=Path(path).read_bytes()), "upload")
    return up["uploadId"]


def summary(clip: dict, project_id: str) -> dict:
    j = clip.get("judgeResult") or {}
    comments = {k: j[f"{k}Comment"] for k in ("hook", "coherence", "connection", "trend") if j.get(f"{k}Comment")}
    return {"project_id": project_id, "score": clip.get("score"), "hook": j.get("hookScore"), "coherence": j.get("coherenceScore"),
            "connection": j.get("connectionScore"), "trend": j.get("trendScore"), "title": clip.get("title"),
            "description": clip.get("description"), "comments": comments}


def score_clip(path, key: str, client: httpx.Client | None = None, sleep: Callable[[float], None] = time.sleep,
               log: Callable[[str], None] = lambda s: None) -> dict:
    """Score a raw clip. Returns summary() of OpusClip's best clip; raises OpusClipError on failure."""
    own = client is None
    client = client or httpx.Client(timeout=120, follow_redirects=False)
    headers = {"Authorization": f"Bearer {key}"}
    try:
        log("OpusClip: uploading")
        uid = upload(Path(path), client, headers)
        body = {"videoUrl": uid, "curationPref": {"model": "ClipBasic", "clipDurations": [[0, 30]]},
                "renderPref": {"layoutAspectRatio": "portrait"}}
        pid = _ok(client.post(f"{BASE}/api/clip-projects", headers=headers, json=body), "project").json()["id"]
        log(f"OpusClip: project {pid}, waiting (about 2-3 min)")
        waited = 0.0
        while True:
            stage = _ok(client.get(f"{BASE}/api/clip-projects/{pid}", headers=headers), "status").json().get("stage")
            if stage in DONE:
                break
            if stage in FAILED:
                raise OpusClipError(f"project {pid} {stage}")
            if waited >= MAX_WAIT_S:
                raise OpusClipError(f"project {pid} not done after {MAX_WAIT_S // 60} min")
            sleep(POLL_S)
            waited += POLL_S
        clips = _ok(client.get(f"{BASE}/api/exportable-clips", headers=headers,
                               params={"q": "findByProjectId", "projectId": pid}), "clips").json().get("data") or []
        if not clips:
            raise OpusClipError(f"project {pid}: no clips")
        best = min(clips, key=lambda c: (c.get("rank") or 99, -(c.get("score") or 0)))
        return summary(best, pid)
    except httpx.HTTPError as e:
        raise OpusClipError(f"network: {e}") from e
    finally:
        if own:
            client.close()
