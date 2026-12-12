"""Phone test mode: an append-only JSON-lines log of what real phones experience.

Off by default (a no-op). Privacy: a session is logged only as the first 6 hex chars of its SHA-256, the device only as
iphone / android / other. The User-Agent string, IP address and the session id itself are never written.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path


def short_id(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:6]


def device_family(user_agent: str | None) -> str:
    ua = (user_agent or "").lower()
    if "iphone" in ua or "ipad" in ua or "ipod" in ua:
        return "iphone"
    if "android" in ua:
        return "android"
    return "other"


class PhoneMetrics:
    def __init__(self, directory: Path | str | None = None, clock=time.time):
        self.dir = Path(directory) if directory else None
        self.enabled = self.dir is not None
        self._clock = clock
        self._lock = threading.Lock()
        self._device: dict[str, str] = {}          # sid -> family (memory only)
        self._conns: dict[str, int] = {}           # sid -> websocket connections so far
        self._seen: dict[str, set] = {}            # sid -> client message ids already logged
        self.path = self.dir / "events.jsonl" if self.dir else None
        self.playing: str | None = None            # sound-check track playing right now (stem)

    # ---- bookkeeping (memory only) ----
    def set_device(self, sid: str, user_agent: str | None) -> None:
        if self.enabled:
            with self._lock:
                self._device[sid] = device_family(user_agent)

    def device(self, sid: str | None) -> str | None:
        return self._device.get(sid) if sid else None

    def next_conn(self, sid: str) -> int:
        with self._lock:
            self._conns[sid] = self._conns.get(sid, 0) + 1
            return self._conns[sid]

    def first_time(self, sid: str, msg_id) -> bool:
        """Clients resend their outbox after every reconnect; log each message once."""
        with self._lock:
            seen = self._seen.setdefault(sid, set())
            if msg_id in seen:
                return False
            if len(seen) > 500:
                seen.clear()
            seen.add(msg_id)
            return True

    # ---- the log ----
    def log(self, kind: str, sid: str | None = None, **fields) -> None:
        if not self.enabled:
            return
        row = {"t": round(self._clock(), 3), "kind": kind}
        if sid is not None:
            row["sid"] = short_id(sid)
            row["device"] = self._device.get(sid, "other")
        row.update({k: v for k, v in fields.items() if v is not None or k in ("matched_track",)})
        line = json.dumps(row, separators=(",", ":"))
        with self._lock:
            try:
                self.dir.mkdir(parents=True, exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError:
                pass


# What a phone may report over the WebSocket: kind -> {field: (type, low, high)} or {field: tuple of allowed strings}.
CLIENT_FIELDS: dict[str, dict] = {
    "ack": {"shown": (bool,)},
    "visibility": {"state": ("hidden", "visible"), "hidden_ms": (float, 0, 86_400_000)},
    "join_client": {"ready_ms": (float, 0, 600_000), "join_ms": (float, 0, 600_000), "total_ms": (float, 0, 1_200_000)},
    "upload_client": {"clip": (str,), "client_ms": (float, 0, 3_600_000), "ok": (bool,)},
    "edit_play": {"state": ("playing", "error"), "code": (float, 0, 10)},
    # sent when the link comes back after a drop (net.js): how long it was gone, how many queued actions went out after
    "net": {"state": ("offline", "weak", "online"), "offline_ms": (float, 0, 86_400_000), "replayed": (float, 0, 100)},
}


def clean_client_fields(kind: str, raw: dict) -> dict | None:
    """Whitelist and clamp what a phone sent, so nothing free-form reaches the log."""
    spec = CLIENT_FIELDS.get(kind)
    if spec is None:
        return None
    out: dict = {}
    for key, rule in spec.items():
        v = raw.get(key)
        if v is None:
            continue
        if rule and isinstance(rule[0], str):
            if v in rule:
                out[key] = v
        elif rule == (bool,):
            out[key] = bool(v)
        elif rule == (str,):
            if isinstance(v, str) and len(v) <= 12 and v.isalnum():
                out[key] = v
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[key] = round(min(max(float(v), rule[1]), rule[2]), 1)
    ago = raw.get("ago_ms")
    if isinstance(ago, (int, float)) and not isinstance(ago, bool):
        out["ago_ms"] = round(min(max(float(ago), 0.0), 86_400_000.0), 1)
    return out
