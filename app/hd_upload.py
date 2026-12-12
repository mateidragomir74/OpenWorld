"""Deferred full-quality clip upload.

At the festival the phone sends only a proof of the clip it filmed: a small JPEG frame taken in the browser plus the
file's size, duration, lastModified and name. The fan gets a personal link (/up/<token>). Later, on Wi-Fi, they open it,
pick the same clip from the gallery, the server matches it (size + lastModified, else duration) and the original comes
in in chunks that resume after a dropped connection, with no quest timer, until a configurable deadline
(HD_UPLOAD_UNTIL, default "10:00": the first 10:00 at least 6 hours after the proof, in HD_UPLOAD_TZ). "Upload now" on
the fan page uses the same chunks.

Quest rule (NOT decided here): by default a film quest completes exactly as before, when the whole clip has arrived and
ffprobe accepted it, through the existing backend.complete_clip(fan_id, qid, clip_id). Completing on the proof instead
is one switch, CLIP_PROOF_COMPLETES=1 (or create_app(..., clip_proof_completes=True)), which then makes that same call
at proof time. That switch belongs to whoever owns the quest rules.

Records live in memory and in <data>/hd_pending.json, so links keep working after a restart. Files: <uploads>/hd/.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response

WEB = Path(__file__).resolve().parent / "web"
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{16,64}")
CLIP_RE = re.compile(r"[0-9a-f]{32}")
TYPE_RE = re.compile(r"video/[A-Za-z0-9.+-]{1,40}")
THUMB_MAX = 200_000
CHUNK_MAX = 8 * 1024 * 1024
EXT = {"video/quicktime": ".mov", "video/webm": ".webm", "video/mp4": ".mp4", "video/3gpp": ".3gp", "video/x-matroska": ".mkv"}


def err(status: int, code: str, detail: str = "", **extra) -> JSONResponse:
    return JSONResponse({"error": code, "detail": detail, **extra}, status_code=status)


def deadline_from(now: float, spec: str | None, tz_name: str | None) -> float:
    """'HH:MM': the first such clock time at least 6 h after now (a clip filmed at 23:00 or at 01:00 both get "10:00
    the next morning"). 'Nh': N hours. Anything else: 24 h."""
    spec = (spec or "10:00").strip()
    m = re.fullmatch(r"(\d+)h", spec)
    if m:
        return now + int(m.group(1)) * 3600
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", spec)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return now + 86400
    tz = None
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(tz_name or "Europe/Bucharest")
    except Exception:  # noqa: BLE001
        tz = None
    t = datetime.fromtimestamp(now, tz)
    d = t.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
    while d.timestamp() < now + 6 * 3600:
        d += timedelta(days=1)
    return d.timestamp()


def clean_meta(raw: Any, hd_max: int, max_seconds: float) -> dict | None:
    """Whitelist and clamp what the phone says about its file (same idea as phone_metrics.clean_client_fields).
    size is required; the rest is optional, because some browsers cannot read a duration (HEVC on Android Chrome)."""
    if not isinstance(raw, dict):
        return None
    size = raw.get("size")
    if isinstance(size, bool) or not isinstance(size, int) or not 0 < size <= hd_max:
        return None
    out: dict = {"size": size}
    d = raw.get("duration")
    if isinstance(d, (int, float)) and not isinstance(d, bool) and 0 < d <= max_seconds + 1:
        out["duration"] = round(float(d), 2)
    lm = raw.get("last_modified")
    if isinstance(lm, (int, float)) and not isinstance(lm, bool) and 0 < lm < 4e12:
        out["last_modified"] = int(lm)
    name = raw.get("name")
    if isinstance(name, str):
        out["name"] = " ".join(re.sub(r"[\x00-\x1f\x7f/\\]", " ", name).split())[:80]
    t = raw.get("type")
    if isinstance(t, str) and TYPE_RE.fullmatch(t.split(";")[0].strip()):
        out["type"] = t.split(";")[0].strip().lower()
    return out


def decode_thumb(v: Any) -> bytes | None:
    if not isinstance(v, str) or len(v) > THUMB_MAX * 4 // 3 + 8:
        return None
    try:
        b = base64.b64decode(v, validate=True)
    except Exception:  # noqa: BLE001
        return None
    return b if 0 < len(b) <= THUMB_MAX and b[:3] == b"\xff\xd8\xff" else None


class HdUploads:
    def __init__(self, *, lock, uploads: Path, state_path: Path, hd_max: int, max_seconds: float,
                 proof_completes: bool, until: str | None = None, tz: str | None = None):
        self.lock = lock
        self.dir = Path(uploads) / "hd"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.final_dir = Path(uploads)
        self.state_path = Path(state_path)
        self.hd_max = hd_max
        self.max_seconds = max_seconds
        self.proof_completes = proof_completes
        self.until = until
        self.tz = tz
        self.recs: dict[str, dict] = {}            # clip_id -> record
        self.tok_of: dict[str, str] = {}           # sid -> personal upload token
        self._locks: dict[str, asyncio.Lock] = {}
        self._load()

    # ---- store -----------------------------------------------------------------------------------
    def _load(self) -> None:
        try:
            rows = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for r in rows if isinstance(rows, list) else []:
            if isinstance(r, dict) and isinstance(r.get("clip_id"), str) and isinstance(r.get("token"), str):
                part = self.dir / f"{r['clip_id']}.part"
                if r.get("status") in ("uploading", "awaiting"):
                    r["offset"] = part.stat().st_size if part.is_file() else 0
                if r.get("status") == "checking":            # the run that was checking it is gone: let it be sent again
                    r.update(status="awaiting", offset=0)
                self.recs[r["clip_id"]] = r

    def save(self) -> None:
        """Caller holds the lock."""
        try:
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(list(self.recs.values()), indent=1), encoding="utf-8")
            tmp.replace(self.state_path)
        except OSError:
            pass

    def of_token(self, tok: str) -> list[dict]:
        return [r for r in self.recs.values() if r["token"] == tok]

    def known_token(self, tok: str) -> bool:
        return bool(TOKEN_RE.fullmatch(tok or "")) and any(r["token"] == tok for r in self.recs.values())

    def view(self, r: dict, clips: dict) -> dict:
        c = clips.get(r["clip_id"]) or {}
        status = r["status"]
        if status == "received" and c:
            status = "checking" if c.get("checking") and c.get("status") == "received" else c.get("status", "received")
        base = f"/api/up/{r['token']}/{r['clip_id']}"
        return {"clip_id": r["clip_id"], "quest_title": r["quest"].get("title") or "Film quest", "created": r["created"],
                "deadline": r["deadline"], "open": time.time() < r["deadline"] and r["status"] != "received",
                "status": status, "message": c.get("message") or r.get("message") or "",
                "size": r["meta"]["size"], "uploaded": r.get("offset", 0), "upload_size": r.get("upload_size"),
                "duration": r["meta"].get("duration"), "name": r["meta"].get("name", ""),
                "quest_completed": bool(r.get("completed")),
                "thumb_url": f"{base}/thumb" if r.get("thumb") else None,
                "original_url": f"{base}/original" if r["status"] == "received" and c.get("path") else None,
                "edit_url": f"{base}/edit" if c.get("status") == "ready" and c.get("edit_path") else None}

    @staticmethod
    def public(r: dict) -> dict:
        return {"clip_id": r["clip_id"], "token": r["token"], "upload_url": f"/up/{r['token']}", "deadline": r["deadline"],
                "quest_completed": bool(r.get("completed")), "status": r["status"]}

    # ---- routes ----------------------------------------------------------------------------------
    def install(self, app, *, sessions: dict, clips: dict, backend, fan_payload: Callable, idem, probe: Callable,
                register: Callable, broadcast: Callable, metrics, err_fn: Callable) -> None:
        lock = self.lock

        def owned(tok: str, clip_id: str) -> dict | None:
            r = self.recs.get(clip_id) if CLIP_RE.fullmatch(clip_id or "") else None
            return r if r and TOKEN_RE.fullmatch(tok or "") and r["token"] == tok else None

        @app.post("/api/fan/{sid}/proof/{qid}")
        async def proof(sid: str, qid: str, request: Request):
            """Thumbnail + metadata of the clip the fan filmed for their active film quest. Idempotent (key and quest)."""
            if sid not in sessions:
                return err_fn(401, "bad_session")
            cl = request.headers.get("content-length")
            if cl and cl.isdigit() and int(cl) > THUMB_MAX * 2:
                return err(413, "too_large", "The preview image is too big.")
            try:
                body = await request.json()
            except Exception:  # noqa: BLE001
                return err(400, "bad_json")
            meta = clean_meta(body, self.hd_max, self.max_seconds)
            if meta is None:
                return err(400, "bad_meta", f"The clip must be a video file of at most {self.hd_max // (1024 * 1024)} MB.")
            if "type" in body and "type" not in meta:
                return err(415, "not_video", "Only video files are accepted.")
            thumb = decode_thumb(body.get("thumb")) if body.get("thumb") is not None else None
            if body.get("thumb") is not None and thumb is None:
                return err(400, "bad_thumb", "The preview image could not be read.")

            def make() -> tuple[int, dict]:
                st = fan_payload(sid)
                act = st.get("active")
                have = next((r for r in self.recs.values() if r["sid"] == sid and r["quest_id"] == qid), None)
                if have:                                                     # the same proof again: same answer
                    return 200, {"ok": True, **self.public(have)}
                if not act or act["quest_id"] != qid or act["proof"] != "clip":
                    return 409, {"error": "no_active_quest", "detail": "Accept a filming quest first."}
                clip_id = secrets.token_hex(16)
                tok = self.tok_of.get(sid) or next((r["token"] for r in self.recs.values() if r["sid"] == sid), None) \
                    or secrets.token_urlsafe(18)
                self.tok_of[sid] = tok
                qp = backend.organizer_payload()["quests"]
                q = next((x for x in qp["active"] + qp["closed"] if x["id"] == qid), {"id": qid})
                ctx_q = backend.clip_context(qid) if hasattr(backend, "clip_context") else {}
                quest = {**{k: q.get(k) for k in ("id", "title", "film_type", "set_id", "dest", "zone_id") if k in q}, **ctx_q,
                         "title": act.get("title") or q.get("title")}
                fan = {k: st["fan"][k] for k in ("id", "name", "tastes", "zone_id")}
                now = time.time()
                if thumb:
                    (self.dir / f"{clip_id}.jpg").write_bytes(thumb)
                r = {"clip_id": clip_id, "token": tok, "sid": sid, "fan": fan, "quest_id": qid, "quest": quest, "meta": meta,
                     "thumb": bool(thumb), "created": now, "deadline": deadline_from(now, self.until, self.tz),
                     "status": "awaiting", "offset": 0, "completed": False, "message": ""}
                if self.proof_completes:                                     # the quest owner's switch (see module doc)
                    res = backend.complete_clip(fan["id"], qid, clip_id)
                    r["completed"] = bool(res.get("ok"))
                    if not res.get("ok"):
                        return 409, res
                self.recs[clip_id] = r
                self.save()
                return 200, {"ok": True, **self.public(r)}

            with lock:
                code, out = idem.run(sid, request.headers.get("idempotency-key"), make)
            if code == 200 and out.get("quest_completed"):
                await broadcast()
            metrics.log("clip_proof", sid, bytes=meta["size"], duration_s=meta.get("duration"), thumb=bool(thumb), ok=code == 200)
            return JSONResponse(out, status_code=code)

        @app.get("/up/{tok}")
        async def up_page(tok: str):
            if not self.known_token(tok):
                return PlainTextResponse("This upload link is not valid.", status_code=404)
            return FileResponse(WEB / "up.html", media_type="text/html", headers={"Cache-Control": "no-store"})

        @app.get("/api/up/{tok}")
        async def up_list(tok: str):
            if not self.known_token(tok):
                return err(404, "unknown_link", "This upload link is not valid.")
            with lock:
                rows = sorted(self.of_token(tok), key=lambda r: -r["created"])
                return {"clips": [self.view(r, clips) for r in rows], "max_bytes": self.hd_max, "chunk": 4 * 1024 * 1024}

        @app.get("/api/up/{tok}/{clip_id}/thumb")
        async def up_thumb(tok: str, clip_id: str):
            r = owned(tok, clip_id)
            f = self.dir / f"{clip_id}.jpg"
            if not r or not f.is_file():
                return err(404, "not_found")
            return FileResponse(f, media_type="image/jpeg")

        @app.post("/api/up/{tok}/match")
        async def up_match(tok: str, request: Request):
            """Which of this link's clips is the file the fan just picked? Exact size + lastModified first, then size,
            then duration within a second; one candidate left wins. Galleries may re-encode, so no match is not an error."""
            if not self.known_token(tok):
                return err(404, "unknown_link")
            try:
                meta = clean_meta(await request.json(), self.hd_max, self.max_seconds)
            except Exception:  # noqa: BLE001
                meta = None
            if meta is None:
                return err(400, "bad_meta", "Pick a video file.")
            with lock:
                rows = [r for r in self.of_token(tok) if r["status"] != "received"]
            tests = [lambda r: r["meta"]["size"] == meta["size"] and r["meta"].get("last_modified") == meta.get("last_modified"),
                     lambda r: r["meta"]["size"] == meta["size"],
                     lambda r: meta.get("duration") and r["meta"].get("duration") and abs(r["meta"]["duration"] - meta["duration"]) <= 1.0]
            for how, t in zip(("exact", "size", "duration"), tests):
                hit = [r for r in rows if t(r)]
                if len(hit) == 1:
                    return {"clip_id": hit[0]["clip_id"], "how": how}
            return err(404, "no_match", "We could not tell which clip this is. Choose it from the list.",
                       candidates=[r["clip_id"] for r in rows])

        @app.post("/api/up/{tok}/{clip_id}/start")
        async def up_start(tok: str, clip_id: str, request: Request):
            r = owned(tok, clip_id)
            if not r:
                return err(404, "not_found")
            try:
                body = await request.json()
            except Exception:  # noqa: BLE001
                return err(400, "bad_json")
            meta = clean_meta(body, self.hd_max, self.max_seconds)
            if meta is None or "type" not in meta:
                return err(415, "not_video", f"Only video files up to {self.hd_max // (1024 * 1024)} MB are accepted.")
            with lock:
                if r["status"] == "received":
                    return {"offset": r.get("upload_size") or r["meta"]["size"], "done": True, "clip_id": clip_id}
                if r["status"] == "checking":
                    return {"offset": r.get("upload_size"), "done": False, "checking": True}
                if time.time() > r["deadline"]:
                    return err(410, "deadline_passed", "The upload window for this clip has closed.")
                part = self.dir / f"{clip_id}.part"
                if r.get("upload_size") != meta["size"] or r.get("upload_type") != meta["type"] or not part.is_file():
                    part.write_bytes(b"")                                   # a different file than last time: start over
                    r.update(upload_size=meta["size"], upload_type=meta["type"], offset=0, t_start=time.time())
                r["status"] = "uploading"
                r["offset"] = part.stat().st_size
                self.save()
                return {"offset": r["offset"], "done": False, "size": r["upload_size"], "chunk_max": CHUNK_MAX}

        @app.put("/api/up/{tok}/{clip_id}")
        async def up_chunk(tok: str, clip_id: str, request: Request):
            """Raw bytes for [offset, offset+len). A wrong offset answers 409 with the right one, so a resend after a
            lost answer never writes twice."""
            r = owned(tok, clip_id)
            if not r:
                return err(404, "not_found")
            try:
                offset = int(request.query_params.get("offset", ""))
            except ValueError:
                return err(400, "bad_offset")
            cl = request.headers.get("content-length")
            if cl and cl.isdigit() and int(cl) > CHUNK_MAX:
                return err(413, "chunk_too_large", f"Chunks are at most {CHUNK_MAX} bytes.")
            lk = self._locks.setdefault(clip_id, asyncio.Lock())
            async with lk:
                if r["status"] == "received":
                    return {"offset": r["upload_size"], "done": True, "clip_id": clip_id}
                if r["status"] != "uploading":
                    return err(409, "not_started", "Start the upload first.", offset=r.get("offset", 0))
                if time.time() > r["deadline"]:
                    return err(410, "deadline_passed", "The upload window for this clip has closed.")
                part = self.dir / f"{clip_id}.part"
                have = part.stat().st_size if part.is_file() else 0
                if offset != have:
                    return err(409, "wrong_offset", "Continue from the offset given.", offset=have)
                data = bytearray()
                async for chunk in request.stream():
                    data += chunk
                    if len(data) > CHUNK_MAX:
                        return err(413, "chunk_too_large")
                if have + len(data) > r["upload_size"]:
                    return err(400, "past_end", "More bytes than the size announced.", offset=have)
                await asyncio.to_thread(_append, part, bytes(data))
                with lock:
                    r["offset"] = have + len(data)
                    done = r["offset"] == r["upload_size"]
                    if done:
                        r["status"] = "checking"
                    self.save()
                if not done:
                    return {"offset": r["offset"], "done": False}
                return await finish(r, part)

        async def finish(r: dict, part: Path) -> Response:
            clip_id = r["clip_id"]
            path = self.final_dir / f"{clip_id}{EXT.get(r['upload_type'], '.bin')}"
            part.replace(path)
            pr = await asyncio.to_thread(probe, path)
            if not pr["ok"]:
                path.unlink(missing_ok=True)
                with lock:
                    r.update(status="awaiting", offset=0, message=pr["why"])
                    self.save()
                return err(422, "bad_video", pr["why"])
            sid, fan, qid = r["sid"], r["fan"], r["quest_id"]
            rewarded = bool(r.get("completed"))
            reason = None
            with lock:
                if not r.get("completed") and sid in sessions and sessions[sid] == fan["id"]:
                    res = backend.complete_clip(fan["id"], qid, clip_id)     # exactly the call the old upload route makes
                    r["completed"] = rewarded = bool(res.get("ok"))
                    reason = res.get("reason")
                r.update(status="received", offset=r["upload_size"],
                         message="" if rewarded else "Your clip is in. It arrived after the quest ended, so it goes to the artist pack without the reward.")
                self.save()
            await register(clip_id, sid if sid in sessions else None, fan, qid, path, r["upload_size"], pr["duration"],
                           {}, round((time.time() - r.get("t_start", time.time())) * 1000, 1), None, r["quest"], rewarded)
            return JSONResponse({"offset": r["upload_size"], "done": True, "clip_id": clip_id, "quest_completed": rewarded,
                                 "reason": reason, "duration": pr["duration"]})

        @app.get("/api/up/{tok}/{clip_id}/original")
        async def up_original(tok: str, clip_id: str):
            r = owned(tok, clip_id)
            c = clips.get(clip_id) if r else None
            if not c or not c.get("path") or not Path(c["path"]).is_file():
                return err(404, "not_found")
            return FileResponse(c["path"], media_type=r.get("upload_type") or "video/mp4",
                                filename=f"festival-clip-hd{Path(c['path']).suffix}", content_disposition_type="attachment")

        @app.get("/api/up/{tok}/{clip_id}/edit")
        async def up_edit(tok: str, clip_id: str):
            r = owned(tok, clip_id)
            c = clips.get(clip_id) if r else None
            if not c or c.get("status") != "ready" or not c.get("edit_path") or not Path(c["edit_path"]).is_file():
                return err(404, "not_found")
            return FileResponse(c["edit_path"], media_type="video/mp4", filename="my-festival-edit.mp4", content_disposition_type="inline")


def _append(path: Path, data: bytes) -> None:
    with open(path, "ab") as f:
        f.write(data)
