"""Network robustness for the fan side: idempotent actions, prioritized sends, heartbeats, the safety message,
the service worker route and reloading the clip store at start.

Nothing here decides anything about quests. It only carries what the backend already decided, more reliably.

    net = NetLayer(lock)                      in create_app
    net.install(app, org_ok=..., deny=..., broadcast=...)
    net.idem.run(sid, key, fn)                call fn once per (session, Idempotency-Key); the caller holds the server lock
    net.decorate(payload)                     adds "prio" and "safety" to every fan payload
    net.fan_text(sid, payload, stamped)       full JSON, or a small heartbeat when nothing but the timers changed
    await net.send(ws, text, prio)            True sent / False dead / None deferred (a quest or info message to a
                                              socket that is still busy with the previous one; safety is never deferred)
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable

from fastapi import Request
from fastapi.responses import JSONResponse, Response

WEB = Path(__file__).resolve().parent / "web"
KEY_RE = re.compile(r"[A-Za-z0-9]{8,24}")
PRIOS = ("safety", "quest", "info")
SAFETY_MAX = 280
HB_FULL_EVERY_S = 10.0        # a full state at least this often, even when nothing changed
TIMER_KEYS = ("seconds_left",)


def clean_text(v: Any, limit: int) -> str:
    """Control characters out, whitespace collapsed, cut to limit. Same treatment as organizer edits get."""
    if not isinstance(v, str):
        return ""
    return " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", v).split())[:limit]


def load_clips(path: Path) -> dict[str, dict]:
    """Clip records written by the server (data/clips.json). The session id is never written there, so reloaded
    records belong to no live session (sid None): the fan page will not show them, the artist pack and the HD upload
    links will."""
    try:
        rows = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict[str, dict] = {}
    for c in rows if isinstance(rows, list) else []:
        if not isinstance(c, dict) or not isinstance(c.get("clip_id"), str):
            continue
        c.setdefault("sid", None)
        if c.get("status") in ("received", "editing"):        # the run that was editing it is gone
            c["checking"] = False
            if c.get("status") == "editing":
                c.update(status="failed", message="The edit was interrupted by a restart. Your clip is kept.")
        out[c["clip_id"]] = c
    return out


class IdemCache:
    """Answers of the last actions per session, keyed by the Idempotency-Key the phone sent with them.
    A resend after a lost answer gets the first answer back instead of running again. Memory only, like sessions."""

    def __init__(self, per_sid: int = 32):
        self.per_sid = per_sid
        self.box: dict[str, OrderedDict] = {}

    @staticmethod
    def valid(key: str | None) -> bool:
        return bool(key) and bool(KEY_RE.fullmatch(key))

    def run(self, sid: str, key: str | None, fn: Callable[[], Any]) -> Any:
        """Caller holds the server lock, so check, run and store happen with no other request in between."""
        if not self.valid(key):
            return fn()
        box = self.box.setdefault(sid, OrderedDict())
        if key in box:
            return box[key]
        res = fn()
        box[key] = res
        while len(box) > self.per_sid:
            box.popitem(last=False)
        return res


def settle_accept(res: dict, payload: dict, qid: str) -> dict:
    """An accept refused only because this very quest is already the fan's active one was applied before (a resend
    without a key, or after the key was forgotten): report it as done instead of as an error."""
    if not res.get("ok") and res.get("reason") in ("already", "busy", "already_on_quest") \
            and (payload.get("active") or {}).get("quest_id") == qid:
        return {"ok": True, "reason": None, "duplicate": True}
    return res


def _strip_timers(v):
    if isinstance(v, dict):
        return {k: _strip_timers(x) for k, x in v.items() if k not in TIMER_KEYS}
    if isinstance(v, list):
        return [_strip_timers(x) for x in v]
    return v


class NetLayer:
    def __init__(self, lock, heartbeat: bool | None = None):
        self.lock = lock
        self.idem = IdemCache()
        self.safety = {"on": False, "text": "", "since": None}
        self._inflight: dict[Any, int] = {}
        self._last: dict[str, tuple[str, float]] = {}                 # sid -> (signature of the last full state, when)
        self.heartbeat = (os.environ.get("WS_HEARTBEAT", "1") != "0") if heartbeat is None else heartbeat
        self.fan_sockets: dict | None = None

    # ---- payloads ------------------------------------------------------------------------------
    def safety_public(self) -> dict:
        return {"on": self.safety["on"], "text": self.safety["text"], "since": self.safety["since"]}

    def decorate(self, p: dict) -> dict:
        p["prio"] = "safety" if self.safety["on"] else "quest"
        p["safety"] = {"on": self.safety["on"], "text": self.safety["text"]}
        return p

    def fan_text(self, sid: str, p: dict, stamped: bool = False, force: bool = False) -> tuple[str, str, bool]:
        """(text, prio, is_full). A heartbeat replaces the full state when only the timers moved: the phone counts
        those down by itself. A state carrying a probe (phone test mode) is always sent in full."""
        full = json.dumps(p)
        prio = p.get("prio", "quest")
        if not self.heartbeat:
            return full, prio, True
        sig = json.dumps(_strip_timers({k: v for k, v in p.items() if k != "probe"}), sort_keys=True)
        now = time.monotonic()
        last = self._last.get(sid)
        if not force and not stamped and last and last[0] == sig and now - last[1] < HB_FULL_EVERY_S:
            return json.dumps({"type": "hb", "prio": "info", "t": round(time.time(), 3)}), "info", False
        self._last[sid] = (sig, now)
        return full, prio, True

    def forget(self, sid: str) -> None:
        """A full state did not reach every socket of this session: send it in full again next time."""
        self._last.pop(sid, None)

    # ---- sending -------------------------------------------------------------------------------
    async def send(self, ws, text: str, prio: str = "quest") -> bool | None:
        if prio != "safety" and self._inflight.get(ws):
            return None                                   # still busy with the last one: the next tick carries the news
        self._inflight[ws] = self._inflight.get(ws, 0) + 1
        try:
            await asyncio.wait_for(ws.send_text(text), timeout=3)
            return True
        except Exception:  # noqa: BLE001
            return False
        finally:
            n = self._inflight.get(ws, 1) - 1
            if n <= 0:
                self._inflight.pop(ws, None)
            else:
                self._inflight[ws] = n

    async def push_safety(self) -> None:
        """The safety message goes to every phone at once, ahead of everything else."""
        if self.fan_sockets is None:
            return
        text = json.dumps({"type": "safety", "prio": "safety", **self.safety_public(), "t": round(time.time(), 3)})
        socks = [w for ws in list(self.fan_sockets.values()) for w in list(ws)]
        await asyncio.gather(*[self.send(w, text, "safety") for w in socks])

    # ---- routes --------------------------------------------------------------------------------
    def install(self, app, *, org_ok: Callable, deny: Callable, broadcast: Callable, fan_sockets: dict) -> None:
        self.fan_sockets = fan_sockets

        @app.get("/api/safety")
        async def safety_get(request: Request):
            if not org_ok(request):
                return deny()
            return self.safety_public()

        @app.post("/api/safety")
        async def safety_set(request: Request):
            """Organizer only. {on: bool, text: str}. Shows a full-screen message on every fan phone; touches no quest."""
            if not org_ok(request):
                return deny()
            try:
                body = await request.json()
            except Exception:  # noqa: BLE001
                return JSONResponse({"error": "bad_json", "detail": ""}, status_code=400)
            if not isinstance(body, dict) or not isinstance(body.get("on"), bool):
                return JSONResponse({"error": "bad_safety", "detail": "on must be true or false"}, status_code=400)
            text = clean_text(body.get("text"), SAFETY_MAX)
            if body["on"] and not text:
                return JSONResponse({"error": "bad_safety", "detail": "Write the message the fans should see."}, status_code=400)
            with self.lock:
                self.safety = {"on": body["on"], "text": text if body["on"] else "", "since": time.time() if body["on"] else None}
            await self.push_safety()
            await broadcast()
            return {"ok": True, **self.safety_public()}

        @app.get("/sw.js")
        async def service_worker():
            """At the site root so it may serve /fan offline. SW_KILL=1 serves a worker that removes itself."""
            if os.environ.get("SW_KILL") == "1":
                body = ("self.addEventListener('install',()=>self.skipWaiting());"
                        "self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.map(n=>caches.delete(n))))"
                        ".then(()=>self.registration.unregister()).then(()=>self.clients.matchAll()).then(cs=>cs.forEach(c=>c.navigate(c.url)))));")
            else:
                f = WEB / "sw.js"
                body = f.read_text(encoding="utf-8") if f.is_file() else "/* no service worker */"
            return Response(body, media_type="application/javascript",
                            headers={"Cache-Control": "no-store", "Service-Worker-Allowed": "/"})
