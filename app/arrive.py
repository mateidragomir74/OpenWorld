"""Proof of arrival by a signed QR code: an offline-capable alternative to the "tap wristband" button.

At each destination hangs a QR code with a link, /fan/arrive?t=<token>. The token carries {zone, time window, nonce}
and an HMAC signature made with a key only the server has (ARRIVE_KEY, else derived from the organizer token, which is
fixed in production, so printed codes survive a redeploy). The phone's normal camera opens the link; the page puts the
token in the fan's outbox, so it works without signal, and it is checked when it reaches the server:

  signature, time window (server clock), the fan has an active tap quest to that zone, once per fan per quest.

Then it calls the backend's existing complete_tap(fan_id, quest_id), unchanged. The QR code neither offers nor shows
quests. The old complete route stays as it is. The quest deadline is the server's, as for every completion.

Codes rotate per window (ARRIVE_WINDOW_MIN, default 240): the code for a window is valid for that window plus half of
one, so a code printed or shown just before a change keeps working.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import time
from pathlib import Path
from typing import Callable

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse, Response

WEB = Path(__file__).resolve().parent / "web"
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{8,300}\.[A-Za-z0-9_-]{16,40}")


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class Arrivals:
    def __init__(self, org_token: str, window_min: int | None = None, key: str | None = None, clock: Callable[[], float] = time.time):
        secret = key or os.environ.get("ARRIVE_KEY")
        self.key = hashlib.sha256((secret or f"arrive:{org_token}").encode()).digest()
        self.window = int(window_min or os.environ.get("ARRIVE_WINDOW_MIN") or 240) * 60
        self.clock = clock
        self.used: set[tuple[str, str]] = set()          # (fan_id, quest_id) completed by a code: memory only, like sessions

    def _sig(self, payload: str) -> str:
        return b64(hmac.new(self.key, payload.encode(), hashlib.sha256).digest()[:18])

    def token(self, zone_id: str, now: float | None = None) -> tuple[str, float]:
        """The current code for a zone and when it stops being valid."""
        now = self.clock() if now is None else now
        a = int(now // self.window * self.window)
        b = a + self.window + self.window // 2
        nonce = b64(hmac.new(self.key, f"nonce:{zone_id}:{a}".encode(), hashlib.sha256).digest()[:9])
        payload = b64(json.dumps({"z": zone_id, "a": a, "b": b, "n": nonce}, separators=(",", ":")).encode())
        return f"{payload}.{self._sig(payload)}", float(b)

    def check(self, token: str, now: float | None = None) -> dict | None:
        """{z, a, b, n} if the signature is right and the server clock is inside the window, else None."""
        if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
            return None
        payload, sig = token.split(".", 1)
        if not hmac.compare_digest(sig, self._sig(payload)):
            return None
        try:
            d = json.loads(unb64(payload))
        except ValueError:
            return None
        if not isinstance(d, dict) or not all(isinstance(d.get(k), t) for k, t in (("z", str), ("a", int), ("b", int), ("n", str))):
            return None
        now = self.clock() if now is None else now
        return d if d["a"] <= now <= d["b"] else None

    # ---- routes ----------------------------------------------------------------------------------
    def install(self, app, *, lock, sessions: dict, backend, fan_payload: Callable, idem, org_ok: Callable, deny: Callable,
                err: Callable, broadcast: Callable, public_base: Callable, qr_png: Callable, keep_token: Callable, metrics) -> None:

        def zones() -> list[dict]:
            return [{"id": z["id"], "name": z["name"], "terminals": bool(z.get("terminals"))} for z in backend.config.get("zones", [])]

        @app.get("/fan/arrive")
        async def arrive_page():
            return FileResponse(WEB / "arrive.html", media_type="text/html", headers={"Cache-Control": "no-store"})

        @app.post("/api/fan/{sid}/arrive")
        async def arrive(sid: str, request: Request):
            if sid not in sessions:
                return err(401, "bad_session")
            try:
                body = await request.json()
            except Exception:  # noqa: BLE001
                return err(400, "bad_json")
            tok = body.get("token") if isinstance(body, dict) else None

            def run() -> tuple[int, dict]:
                d = self.check(tok)
                if d is None:
                    return 403, {"error": "bad_code", "reason": "bad_code", "detail": "This code is not valid here or not any more."}
                act = fan_payload(sid).get("active")
                if not act or act.get("proof") != "tap" or act.get("dest_id") != d["z"]:
                    return 409, {"error": "no_quest_here", "reason": "no_quest_here", "detail": "You have no quest to this place right now."}
                fan_id = sessions[sid]
                # once per quest, not once per code: a second quest to the same bar in the same window works. The backend
                # refuses a finished quest anyway; this keeps the rule here even if a backend did not.
                if (fan_id, act["quest_id"]) in self.used:
                    return 409, {"error": "already_used", "reason": "already_used", "detail": "This quest is already done."}
                res = backend.complete_tap(fan_id, act["quest_id"])            # the existing completion, unchanged
                if res.get("ok"):
                    self.used.add((fan_id, act["quest_id"]))
                    return 200, {**res, "quest_id": act["quest_id"]}
                return 409, res

            with lock:
                code, out = idem.run(sid, request.headers.get("idempotency-key"), run)
            metrics.log("arrive", sid, ok=code == 200)
            if code == 200:
                await broadcast(only=sid)
            return JSONResponse(out, status_code=code)

        @app.get("/arrive-qr")
        async def qr_page(request: Request):
            if not org_ok(request):
                return deny()
            return keep_token(request) or FileResponse(WEB / "arrive_qr.html", media_type="text/html", headers={"Cache-Control": "no-store"})

        @app.get("/api/arrive/codes")
        async def codes(request: Request):
            if not org_ok(request):
                return deny()
            out = []
            for z in zones():
                tok, until = self.token(z["id"])
                out.append({**z, "url": f"{public_base(request)}/fan/arrive?t={tok}", "valid_until": until,
                            "png": f"/api/arrive/qr/{z['id']}.png"})
            return {"zones": out, "window_min": self.window // 60}

        @app.get("/api/arrive/qr/{zone_id}.png")
        async def code_png(zone_id: str, request: Request):
            if not org_ok(request):
                return deny()
            if zone_id not in {z["id"] for z in zones()}:
                return err(404, "unknown_zone")
            tok, _ = self.token(zone_id)
            return Response(qr_png(f"{public_base(request)}/fan/arrive?t={tok}"), media_type="image/png",
                            headers={"Cache-Control": "no-store"})
