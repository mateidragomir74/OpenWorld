"""FastAPI server: pages, REST, WebSockets, camera stream, uploads.

Run:  .venv/Scripts/python.exe -m app.server --port 8765 [--fake] [--no-camera] [--speed N] [--host H] [--sensors app/config/sensors.json] [--site beachplease]
"""
from __future__ import annotations

import argparse
import asyncio
import hmac
import io
import json
import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from app.phone_metrics import PhoneMetrics, clean_client_fields
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response, StreamingResponse

ROOT = Path(__file__).resolve().parent.parent
WEB = Path(__file__).resolve().parent / "web"
DATA = ROOT / "data"
MAX_UPLOAD = 80 * 1024 * 1024
MAX_CLIP_SECONDS = 120
MAX_SESSIONS = 300
JOIN_PER_MIN = 90      # new sessions per minute per client address (a tunnel makes many phones look alike)
BAD_TOKEN_PER_MIN = 20
COOKIE = "hs_org"
MAX_FEED_BODY = 1_000_000
SCENARIOS = {"reset", "surge_main", "bar_nord_idle", "set_ends", "small_set_soon"}


def err(status: int, code: str, detail: str = "") -> JSONResponse:
    return JSONResponse({"error": code, "detail": detail}, status_code=status)


# --------------------------------------------------------------------------------------
# Hook for the auto-edit worker. Called in a worker thread right after a clip passed
# validation and the quest was completed. Replace the body (or assign app.state.process_clip)
# and report progress with  app.state.mark_clip(clip_id, status=..., message=..., edit_path=...)
# Return the path of the finished edit (str, or {"edit_path": ..., "message": ...}); raise on failure; return None for
# "nothing to show". The server marks the clip "editing" before the call and "ready"/"failed" after it, so the hook
# needs no handle on the server. app.state.mark_clip(clip_id, status=, message=, edit_path=) is there for progress text.
# To plug in: set  app.state.process_clip = my_function  (or replace the body below). quest: the organizer quest dict (see CONTRACT "UI payload"); fan: {"id","name","tastes","zone_id"}.
# --------------------------------------------------------------------------------------
def process_clip(clip_id: str, path: str, quest: dict, fan: dict) -> None:  # HOOK
    return None


# --------------------------------------------------------------------------------------
def find_ffprobe() -> str | None:
    p = os.environ.get("FFPROBE") or shutil.which("ffprobe")
    if p:
        return p
    base = Path.home() / "AppData/Local/Microsoft/WinGet/Packages"
    if base.exists():
        for c in base.glob("**/bin/ffprobe.exe"):
            return str(c)
    return None


def probe_video(path: Path) -> dict:
    """Returns {"ok": True, "duration": s} or {"ok": False, "why": ...}."""
    exe = find_ffprobe()
    if not exe:
        return {"ok": False, "why": "ffprobe is not installed on the server"}
    try:
        r = subprocess.run([exe, "-v", "error", "-show_entries", "stream=codec_type:format=duration", "-of", "json", str(path)],
                           capture_output=True, text=True, timeout=30)
        info = json.loads(r.stdout or "{}")
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "why": f"ffprobe failed: {e}"}
    if r.returncode != 0 or not any(s.get("codec_type") == "video" for s in info.get("streams", [])):
        return {"ok": False, "why": "no video stream found"}
    try:
        dur = float(info["format"]["duration"])
    except Exception:  # noqa: BLE001
        return {"ok": False, "why": "could not read the duration"}
    if dur > MAX_CLIP_SECONDS:
        return {"ok": False, "why": f"clip is {dur:.0f}s, the limit is {MAX_CLIP_SECONDS}s"}
    return {"ok": True, "duration": dur}


def lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:  # noqa: BLE001
        return "127.0.0.1"


def make_qr_png(url: str) -> bytes:
    import qrcode
    q = qrcode.QRCode(border=2, box_size=10, error_correction=qrcode.constants.ERROR_CORRECT_M)
    q.add_data(url)
    q.make(fit=True)
    buf = io.BytesIO()
    q.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
    return buf.getvalue()


# --------------------------------------------------------------------------------------
class Camera:
    """Wraps ZoneCounter if camera.json, its source and the module are all present."""

    def __init__(self):
        self.counter = None
        self.scale: dict[str, float] = {}
        self.reason = "not started"
        self.stale_s: float | None = None      # feed site: frames older than this mean "no camera"
        self._push_lock = threading.Lock()
        self._push_failed_at = -1e9

    def start(self, cfg_path: Path | None = None) -> None:
        cfg_path = Path(cfg_path or os.environ.get("CAMERA_CONFIG") or ROOT / "app" / "config" / "camera.json")
        if not cfg_path.exists():
            self.reason = f"{cfg_path.name} missing"
            return
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            src = cfg.get("source")
            if isinstance(src, str) and src != "push":
                sp = Path(src)
                if not sp.is_absolute():
                    sp = ROOT / sp
                if not sp.exists():
                    self.reason = f"video source missing: {src}"
                    return
                src = str(sp)
            from app.sensing.counter import ZoneCounter
            areas = cfg.get("areas") or cfg.get("polygons") or {}
            self.scale = {k: float(v) for k, v in (cfg.get("scale") or {}).items()}   # optional; head blobs already give people
            kw = {k: cfg[k] for k in ("overlay", "method", "headblob", "smooth_window", "loop_start_s") if k in cfg}
            self.counter = ZoneCounter(src, areas, **kw)
            self.counter.start()
            self.reason = "ok"
        except Exception as e:  # noqa: BLE001
            self.counter = None
            self.reason = f"camera unavailable: {type(e).__name__}: {e}"

    def stop(self) -> None:
        if self.counter:
            try:
                self.counter.stop()
            except Exception:  # noqa: BLE001
                pass

    def start_push(self, feed_cfg: dict) -> bool:
        """Feed site: the counter takes pushed frames (source "push") and needs no device. Started on the first frame."""
        with self._push_lock:
            if self.counter is not None:
                return True
            if time.monotonic() - self._push_failed_at < 30:
                return False
            self.stale_s = float(feed_cfg.get("stale_s", 6))
            rel = feed_cfg.get("camera")
            path = Path(os.environ.get("CAMERA_CONFIG") or (ROOT / rel if rel else ROOT / "app" / "config" / "camera.json"))
            self.start(path)
            if self.counter is not None and not callable(getattr(self.counter, "push", None)):
                self.stop()
                self.counter, self.reason = None, "camera counter has no push source (app/sensing/counter.py is too old)"
            if self.counter is None:
                if not path.exists():
                    self.reason = "calibration file missing"
                self._push_failed_at = time.monotonic()
            return self.counter is not None

    def push(self, jpeg: bytes) -> bool:
        return bool(self.counter is not None and self.counter.push(jpeg))

    def read(self) -> tuple[dict, dict, dict] | None:
        if not self.counter:
            return None
        lt = self.counter.latest()
        raw = dict(lt.get("counts") or {})
        if self.stale_s is not None:          # push camera: no fresh frame, no camera
            age = lt.get("age_s")
            if age is None or age > self.stale_s or not raw:
                return None
        scaled = {k: v * self.scale.get(k, 1.0) for k, v in raw.items()}
        return scaled, {"available": True, "fps": lt.get("fps"), "total": lt.get("total")}, raw


# --------------------------------------------------------------------------------------
def build_real_backend(speed: float | None, sensors: str | os.PathLike | None = None, site: str | None = None,
                       social_path: str | os.PathLike | None = None):
    import random
    from app.core.clock import RealClock
    from app.core.world import World
    from app.quests.engine import QuestEngine
    from app.sim.crowd import CrowdSim, Scenario
    from app.sim.taps import TapFeed
    from app.ui_state import RealBackend, load_config, resolve_site

    site_name, config_path = resolve_site(site)
    cfg = load_config(config_path)
    speed = float(speed or cfg["time_speed"])
    rng = random.Random()
    world = World.from_config(config_path, rng)
    clock = RealClock(speed)
    replay, feed_cfg = None, cfg.get("feed")
    if sensors:     # opt-in: replay a simulator run as the payment feed and the app-GPS feed (all simulated)
        from app.sim.replay import ReplayTapFeed, SensorReplay, load_sensor_config
        scfg, serr = load_sensor_config(sensors)
        replay = SensorReplay(scfg, world, clock, config_error=serr)
        taps = ReplayTapFeed(world, clock, rng, replay)
    elif feed_cfg:      # a feed site: payments come from the festival feed while it is live (app/feed.py, docs/FEED.md)
        from app.feed import DEFAULT_IDLE_GAP_S, FeedTapFeed
        bars = {z for z in feed_cfg.get("zone_map", {}).values() if z in world.zones and world.zones[z].kind == "bar"}
        taps = FeedTapFeed(world, clock, rng, bars, float(feed_cfg.get("idle_gap_s", DEFAULT_IDLE_GAP_S)))
    else:
        taps = TapFeed(world, clock, rng)
    drafter = None
    try:
        from app.quests import drafting
        if os.environ.get("QUEST_LLM") == "1" and hasattr(drafting, "ClaudeCliDrafter"):
            drafter = drafting.ClaudeCliDrafter()
        else:
            drafter = drafting.TemplateDrafter()
    except ImportError as e:
        raise RuntimeError(f"app.quests.drafting missing: {e}") from e
    engine = QuestEngine(world, clock, rng, drafter, taps)
    engine.autopilot = bool(cfg["organizer"]["autopilot"])
    engine.nightly_budget = float(cfg["organizer"]["nightly_budget"])
    from app.social.config import SOCIAL_PATH, load_social
    engine.social_quests = load_social(social_path or SOCIAL_PATH, festival=cfg).quests
    crowd = CrowdSim(world, engine, clock, rng)
    scenario = Scenario(world, clock, rng)
    feed = None
    if feed_cfg and hasattr(taps, "receive"):
        from app.feed import FestivalFeed
        feed = FestivalFeed(world, engine, taps, clock, rng, feed_cfg)
        taps.feed = feed
    backend = RealBackend(world, clock, engine, taps, crowd, scenario, speed, replay=replay, feed=feed)
    backend.site = site_name
    return backend


# --------------------------------------------------------------------------------------
def create_app(backend=None, *, fake: bool = False, speed: float | None = None, use_camera: bool = True,
               start_loop: bool = True, tokens: tuple[str, str] | None = None, upload_dir: Path | None = None,
               max_upload: int = MAX_UPLOAD, tracks_dir: Path | None = None, phone_test_dir: Path | None = None,
               sensors: str | os.PathLike | None = None, site: str | None = None,
               social_path: str | os.PathLike | None = None, open_org: bool = False) -> FastAPI:
    """`site`: "default" / None (app/config/festival.json) or "beachplease"; real engine only (--fake stays on the default site)."""
    if backend is None:
        if fake:
            from app.fake_state import FakeBackend
            backend = FakeBackend(speed)
        else:
            backend = build_real_backend(speed, sensors or os.environ.get("SENSORS_CONFIG") or None, site, social_path=social_path)
    join_token, org_token = tokens or (os.environ.get("JOIN_TOKEN") or secrets.token_urlsafe(9), os.environ.get("ORG_TOKEN") or secrets.token_urlsafe(18))
    uploads = Path(upload_dir or DATA / "uploads")
    uploads.mkdir(parents=True, exist_ok=True)
    clips_json = (uploads.parent / "clips.json") if upload_dir is None else (uploads / "clips.json")

    @asynccontextmanager
    async def lifespan(_app):
        if feed_on:
            camera.reason = "waiting for the first feed frame"      # the push camera starts on the first frame, whatever --no-camera says
        elif use_camera:
            await asyncio.to_thread(camera.start)
        else:
            camera.reason = "disabled with --no-camera"
        if start_loop:
            S.loop_task = asyncio.create_task(loop())
        if S.pipeline is not None and start_loop:
            threading.Thread(target=S.pipeline.warm, daemon=True).start()
        yield
        t = getattr(S, "loop_task", None)
        if t:
            t.cancel()
        camera.stop()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    lock = threading.RLock()
    sessions: dict[str, str] = {}            # sid -> fan_id
    clips: dict[str, dict] = {}              # clip_id -> record
    org_sockets: set[WebSocket] = set()
    fan_sockets: dict[str, set[WebSocket]] = defaultdict(set)
    join_hits: dict[str, deque] = defaultdict(deque)
    bad_hits: dict[str, deque] = defaultdict(deque)
    camera = Camera()
    feed_on = getattr(backend, "feed", None) is not None
    ctx: dict[str, Any] = {"base": None}
    history: dict[str, deque] = defaultdict(lambda: deque(maxlen=180))

    S = app.state
    S.backend, S.join_token, S.org_token = backend, join_token, org_token
    S.sessions, S.clips, S.camera, S.lock = sessions, clips, camera, lock
    S.process_clip = process_clip
    S.pipeline = None
    # phone test mode (off unless phone_test_dir is given): see app/phone_metrics.py and CONTRACT "Phone test mode"
    metrics = PhoneMetrics(phone_test_dir)
    S.metrics = metrics
    metrics.log("run_start")
    probes: dict[str, tuple] = {}                   # probe id -> (sid, sent monotonic, new offers, approved-at wall time | None)
    offer_sent: dict[str, set] = defaultdict(set)   # sid -> offer ids already pushed over a WebSocket
    approved_at: dict[str, float] = {}              # quest id -> wall time the organizer approved it
    tracks_root = Path(tracks_dir) if tracks_dir else DATA / "tracks"
    if getattr(backend, "mode", "") == "fake":
        def fake_edit(clip_id, path, quest, fan):
            """--fake only: pretend the auto-edit ran, and hand the upload back as the "edit"."""
            time.sleep(3)
            return {"edit_path": path, "message": "Demo edit (fake mode)."}
        S.process_clip = fake_edit

    # ---- auth -----------------------------------------------------------------
    def org_ok(conn) -> bool:
        if open_org:                 # open organizer (the command line's default): anyone may use the dashboard and its controls
            return True
        # either may be right: a cookie left over from an earlier run must not block a fresh link
        return any(tok and hmac.compare_digest(tok.encode(), org_token.encode())
                   for tok in (conn.query_params.get("k"), conn.cookies.get(COOKIE)))

    def deny_org():
        return err(401, "organizer_token_required", "Open the organizer link printed by the server.")

    def public_base(request: Request | None = None) -> str:
        env = os.environ.get("PUBLIC_URL")
        if env:
            return env.rstrip("/")
        if request is not None:
            return str(request.base_url).rstrip("/")
        return ctx["base"] or "http://127.0.0.1:8765"

    def join_url(request: Request | None = None) -> str:
        return f"{public_base(request)}/fan?j={join_token}"

    # ---- clip store ---------------------------------------------------------------
    def save_clips() -> None:
        try:
            rows = [{k: v for k, v in c.items() if k != "sid"} for c in clips.values()]
            tmp = clips_json.with_suffix(".tmp")
            tmp.write_text(json.dumps(rows, indent=1), encoding="utf-8")
            tmp.replace(clips_json)
        except Exception:  # noqa: BLE001
            pass

    def mark_clip(clip_id: str, **fields) -> None:
        with lock:
            c = clips.get(clip_id)
            if not c:
                return
            c.update(fields)
            save_clips()

    S.mark_clip = mark_clip

    def mark_variant(clip_id: str, template_id: str, **fields) -> None:
        with lock:
            c = clips.get(clip_id)
            if not c:
                return
            v = c.setdefault("variants", {})
            v[template_id] = {**v.get(template_id, {}), **fields}
            save_clips()

    S.mark_variant = mark_variant

    def get_clip(clip_id: str) -> dict:
        with lock:
            return dict(clips.get(clip_id) or {})

    # the social team's templates and what has been learnt from views (UGC social quests)
    from app.social.config import SOCIAL_PATH, load_social
    from app.social.learning import SocialState
    S.social = load_social(social_path or SOCIAL_PATH, festival=backend.config)
    S.social_state = SocialState(clips_json.parent / "social_state.json", [t["id"] for t in S.social.templates])

    if getattr(backend, "mode", "") == "real":
        from app.clips import ClipPipeline
        S.pipeline = ClipPipeline(backend.config, clips_json.parent / "edits", mark_clip, tracks_dir=tracks_dir,
                                  social=S.social, state=S.social_state, mark_variant=mark_variant, get_clip=get_clip)
        S.process_clip = S.pipeline

    def fan_clip(sid: str) -> dict | None:
        mine = [c for c in clips.values() if c["sid"] == sid]
        if not mine:
            return None
        c = mine[-1]
        url = f"/api/fan/{sid}/edit/{c['clip_id']}" if c.get("edit_path") and c["status"] == "ready" else None
        status = "checking" if c.get("checking") and c["status"] == "received" else c["status"]
        selected = bool(c["status"] == "ready" and (c.get("social") or {}).get("eligible"))
        msg = "Your clip made the selection." if selected else c.get("message", "")
        return {"clip_id": c["clip_id"], "quest_id": c["quest_id"], "status": status, "message": msg, "edit_url": url,
                "selected": selected}

    def sc_tracks() -> list[dict]:
        out = []
        for e in backend.config.get("timetable", []):
            if e.get("track"):
                out.append({"id": e["id"], "artist": e.get("artist", ""), "title": e.get("title", ""), "stem": Path(e["track"]).stem,
                            "file": e["track"], "available": (tracks_root / e["track"]).is_file()})
        return out

    def track_stem_of_set(set_id: str | None) -> str | None:
        return next((t["stem"] for t in sc_tracks() if t["id"] == set_id), None) if set_id else None

    def stamp_probe(sid: str, p: dict):
        """Phone test mode: tag a state that carries an offer this phone was never pushed, so the page can ack it when rendered."""
        if not metrics.enabled:
            return None
        new = [o["id"] for o in (p.get("offers") or []) if o["id"] not in offer_sent[sid]]
        if not new:
            return None
        pid = secrets.token_hex(4)
        now = time.monotonic()
        for k in [k for k, v in probes.items() if now - v[1] > 120]:
            probes.pop(k, None)
        p["probe"] = pid
        probes[pid] = (sid, now, len(new), approved_at.get(new[0]), time.time())
        return pid, new

    def commit_probe(stamp, sid: str, sent_ok: bool) -> None:
        if not stamp:
            return
        pid, new = stamp
        if sent_ok:
            offer_sent[sid].update(new)
        else:
            probes.pop(pid, None)

    def pm_message(sid: str, text: str) -> None:
        """A phone-test report from the fan page. Whitelisted, clamped, deduplicated; never trusted for anything but a number."""
        if len(text) > 2000:
            return
        try:
            msg = json.loads(text)
        except ValueError:
            return
        if not isinstance(msg, dict) or msg.get("type") != "pm":
            return
        kind = msg.get("kind")
        fields = clean_client_fields(kind, msg) if isinstance(kind, str) else None
        if fields is None:
            return
        if kind == "ack":
            rec = probes.pop(str(msg.get("probe")), None)
            if not rec or rec[0] != sid:
                return
            shown = fields.get("shown", True)
            metrics.log("push", sid, latency_ms=round((time.monotonic() - rec[1]) * 1000, 1) if shown else None, shown=shown,
                        new_offers=rec[2], since_approval_s=round(rec[4] - rec[3], 2) if rec[3] else None)
            return
        mid = msg.get("id")
        if not isinstance(mid, str) or len(mid) > 16 or not metrics.first_time(sid, mid):
            return
        metrics.log(kind, sid, **fields)

    # ---- payload builders (call under lock) --------------------------------------------
    def org_payload(request: Request | None = None) -> dict:
        p = backend.organizer_payload()
        cam = p.get("camera") or {}
        if not camera.counter and not cam.get("available"):
            cam["reason"] = camera.reason
        p["camera"] = cam
        p["join_url"] = join_url(request)
        p["fans_joined"] = len(sessions)
        p["sponsors"] = [{"id": s["id"], "name": s["name"]} for s in backend.config.get("sponsors", [])]
        p["history"] = {z: list(h) for z, h in history.items()}
        p.setdefault("stats", {})["clips_social"] = {"simulated": False, "value": sum(
            1 for c in clips.values() if c.get("consent") is True and (c.get("social") or {}).get("eligible"))}
        return p

    def fan_payload(sid: str) -> dict:
        p = backend.fan_payload(sessions[sid])
        p["clip"] = fan_clip(sid)
        return p

    # ---- ticking and broadcasting ---------------------------------------------------------
    def do_tick() -> None:
        with lock:
            backend.tick()
            for zid, f in backend.fills().items():
                history[zid].append(f)
            r = camera.read()
            if r:
                backend.apply_camera(r[0], r[1], r[2])
                cam_on[0] = True
            elif cam_on[0] and hasattr(backend, "camera_lost"):     # the push camera went quiet: back to the app's own numbers
                backend.camera_lost()
                cam_on[0] = False
            if hasattr(backend, "post_tick"):
                backend.post_tick()

    cam_on = [False]
    S.tick_now = do_tick

    async def _send(ws: WebSocket, text: str) -> bool:
        try:
            await asyncio.wait_for(ws.send_text(text), timeout=3)
            return True
        except Exception:  # noqa: BLE001
            return False

    async def broadcast() -> None:
        if org_sockets:
            def build():
                with lock:
                    return json.dumps(org_payload())
            text = await asyncio.to_thread(build)
            dead = [w for w, ok in zip(list(org_sockets), await asyncio.gather(*[_send(w, text) for w in list(org_sockets)])) if not ok]
            for w in dead:
                org_sockets.discard(w)
        for sid in list(fan_sockets):
            socks = list(fan_sockets[sid])
            if not socks or sid not in sessions:
                continue
            with lock:
                p = fan_payload(sid)
                stamp = stamp_probe(sid, p)
                text = json.dumps(p)
            oks = await asyncio.gather(*[_send(w, text) for w in socks])
            commit_probe(stamp, sid, any(oks))
            for w, ok in zip(socks, oks):
                if not ok:
                    fan_sockets[sid].discard(w)

    S.broadcast = broadcast

    async def emit(ev: dict) -> None:
        """One-off event to organizer screens (clip_received, edit_ready)."""
        text = json.dumps({"type": "event", "event": ev, "t": time.time()})
        await asyncio.gather(*[_send(w, text) for w in list(org_sockets)])

    async def loop() -> None:
        nxt = time.monotonic()
        while True:
            try:
                await asyncio.to_thread(do_tick)
                await broadcast()
            except Exception as e:  # noqa: BLE001
                print("tick error:", type(e).__name__, e, flush=True)
            nxt += 1.0
            await asyncio.sleep(max(0.05, nxt - time.monotonic()))

    @app.middleware("http")
    async def _headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path in ("/", "/fan", "/artist", "/soundcheck", "/social") or request.url.path.startswith("/sponsor/") or request.url.path.startswith("/assets/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---- pages -----------------------------------------------------------------------------
    def page(name: str) -> Response:
        f = WEB / name
        if not f.exists():
            return err(404, "not_built", f"{name} is not built yet")
        return FileResponse(f, media_type="text/html")

    @app.get("/")
    async def organizer_page(request: Request):
        if not org_ok(request):
            return deny_org()
        ctx["base"] = str(request.base_url).rstrip("/")
        if request.query_params.get("k"):
            r = RedirectResponse("/", status_code=303)
            r.set_cookie(COOKIE, org_token, httponly=True, samesite="lax", max_age=86400)
            return r
        return page("organizer.html")

    def keep_token(request: Request):
        """Opened with ?k=<token>: set the cookie and drop the token from the address bar (the page's API calls need the cookie)."""
        if not request.query_params.get("k"):
            return None
        r = RedirectResponse(request.url.path, status_code=303)
        r.set_cookie(COOKIE, org_token, httponly=True, samesite="lax", max_age=86400)
        return r

    @app.get("/artist")
    async def artist_page(request: Request):
        if not org_ok(request):
            return deny_org()
        return keep_token(request) or page("artist.html")

    @app.get("/soundcheck")
    async def soundcheck_page(request: Request):
        if not org_ok(request):
            return deny_org()
        return keep_token(request) or page("soundcheck.html")

    @app.get("/api/soundcheck/tracks")
    async def soundcheck_tracks(request: Request):
        if not org_ok(request):
            return deny_org()
        return {"enabled": metrics.enabled, "tracks": [{k: v for k, v in t.items() if k != "file"} for t in sc_tracks()]}

    @app.get("/api/soundcheck/audio/{set_id}")
    async def soundcheck_audio(set_id: str, request: Request):
        if not org_ok(request):
            return deny_org()
        t = next((t for t in sc_tracks() if t["id"] == set_id and t["available"]), None)
        if not t:
            return err(404, "not_found")
        mt = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".ogg": "audio/ogg"}.get(Path(t["file"]).suffix.lower(), "application/octet-stream")
        return serve_file(str(tracks_root / t["file"]), mt, t["file"])        # same Range-capable path as the artist edit route

    @app.post("/api/soundcheck/event")
    async def soundcheck_event(request: Request):
        if not org_ok(request):
            return deny_org()
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return err(400, "bad_json")
        ev = body.get("event") if isinstance(body, dict) else None
        stem = next((t["stem"] for t in sc_tracks() if t["stem"] == body.get("track")), None)
        if ev not in ("play", "stop") or not stem:
            return err(400, "bad_event", "event must be play or stop, track must be one of the timetable tracks")
        if ev == "play":
            metrics.playing = stem
        elif metrics.playing == stem:
            metrics.playing = None
        metrics.log(f"soundcheck_{ev}", None, track=stem)
        return {"ok": True, "logged": metrics.enabled}

    @app.get("/social")
    async def social_page(request: Request):
        if not org_ok(request):
            return deny_org()
        return keep_token(request) or page("social.html")

    @app.get("/sponsor/{sponsor_id}")
    async def sponsor_page(sponsor_id: str, request: Request):
        if not org_ok(request):
            return deny_org()
        return keep_token(request) or page("sponsor.html")

    @app.get("/fan")
    async def fan_page(request: Request):
        tok = request.query_params.get("j", "")
        if not hmac.compare_digest(tok.encode(), join_token.encode()):
            return PlainTextResponse("This link is not valid. Scan the QR code on the big screen again.", status_code=403)
        return page("fan.html")

    @app.get("/video")
    async def video_page():
        """Public: the demo video (app/web/video.html plays assets/brag_crowd_dispersal.mp4). No token needed."""
        return page("video.html")

    @app.get("/assets/{name}")
    async def assets(name: str):
        import re
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name.startswith("."):
            return err(404, "not_found")
        f = WEB / "assets" / name
        if not f.is_file():
            return err(404, "not_found")
        return FileResponse(f)

    # The 3D crowd (sim/), linked to this app's quests (sim/src/applink.js). Organizer only, and only the page, its
    # modules and three.js: never the rest of sim/ (bench data, tools).
    SIM = Path(__file__).resolve().parents[1] / "sim"

    @app.get("/sim")
    async def sim_root(request: Request):
        return RedirectResponse("/sim/", status_code=307)

    @app.get("/sim/{path:path}")
    async def sim_files(path: str, request: Request):
        import re
        if not org_ok(request):
            return deny_org()
        path = path or "index.html"
        if not re.fullmatch(r"index\.html|src/[a-z_]+\.js|assets/[a-z_]+\.png|vendor/(?:[a-z]+/)*[A-Za-z0-9_.-]+\.js", path) or ".." in path:
            return err(404, "not_found")
        f = (SIM / path).resolve()
        if SIM.resolve() not in f.parents or not f.is_file():
            return err(404, "not_found")
        return FileResponse(f, media_type="text/html" if path.endswith(".html") else "image/png" if path.endswith(".png") else "text/javascript",
                            headers={"Cache-Control": "no-store"})

    @app.get("/qr.png")
    async def qr(request: Request):
        # needed by the organizer page; also fine to show to anyone with the organizer cookie
        if not org_ok(request):
            return deny_org()
        png = await asyncio.to_thread(make_qr_png, join_url(request))
        return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.get("/camera.mjpg")
    async def camera_stream(request: Request):
        if not org_ok(request):
            return deny_org()
        if not camera.counter:
            return err(404, "no_camera", camera.reason)

        async def gen():
            while True:
                if await request.is_disconnected():
                    return
                try:
                    jpg = camera.counter.jpeg()
                except Exception:  # noqa: BLE001
                    jpg = b""
                if jpg:
                    yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n"
                await asyncio.sleep(0.125)
        return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")

    # ---- festival feed (docs/FEED.md): the simulator plays the festival -----------------------
    async def read_capped(request: Request, cap: int) -> bytes | None:
        """The request body, or None if it is larger than `cap` bytes."""
        try:
            if int(request.headers.get("content-length") or 0) > cap:
                return None
        except ValueError:
            return None
        buf = bytearray()
        async for chunk in request.stream():
            buf += chunk
            if len(buf) > cap:
                return None
        return bytes(buf)

    @app.post("/api/feed/frame")
    async def feed_frame(request: Request):
        if not org_ok(request):
            return deny_org()
        if not feed_on:
            return err(409, "no_feed", "this site has no festival feed")
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "image/jpeg":
            return err(415, "not_jpeg", "send the frame as image/jpeg")
        body = await read_capped(request, 2 * 1024 * 1024)
        if body is None:
            return err(413, "too_large", "a frame is at most 2 MB")
        ok = await asyncio.to_thread(camera.start_push, backend.config["feed"])
        if not ok:
            return err(503, "no_camera", camera.reason)
        if not await asyncio.to_thread(camera.push, body):
            return err(422, "bad_frame", "the frame could not be read")
        return {"ok": True}

    @app.post("/api/feed/tick")
    async def feed_tick(request: Request):
        if not org_ok(request):
            return deny_org()
        if not feed_on:
            return err(409, "no_feed", "this site has no festival feed")
        raw = await read_capped(request, MAX_FEED_BODY)
        if raw is None:
            return err(413, "too_large", "tick body too large")
        try:
            body = json.loads(raw)
        except ValueError:
            return err(400, "bad_json")
        with lock:
            status, reply = backend.feed.handle_tick(body)
        return JSONResponse(reply, status_code=status)

    # ---- organizer API ------------------------------------------------------------------------
    @app.get("/api/snapshot")
    async def snapshot(request: Request):
        if not org_ok(request):
            return deny_org()
        with lock:
            return org_payload(request)

    @app.post("/api/quests/{qid}/approve")
    async def approve(qid: str, request: Request):
        if not org_ok(request):
            return deny_org()
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = None
        with lock:
            res = backend.approve(qid) if not body or not hasattr(backend, "approve_with") else backend.approve_with(qid, body)
        if metrics.enabled and res.get("ok", True):
            approved_at[qid] = time.time()
        await broadcast()
        return res if res.get("ok", True) else JSONResponse(res, status_code=409)

    @app.post("/api/quests/{qid}/reject")
    async def reject(qid: str, request: Request):
        if not org_ok(request):
            return deny_org()
        with lock:
            res = backend.reject(qid)
        await broadcast()
        return res if res.get("ok", True) else JSONResponse(res, status_code=409)

    @app.post("/api/zones/{zone_id}/quest")
    async def zone_quest(zone_id: str, request: Request):
        """The organizer clicked an area: draft a quest that moves people out of it ("disperse") or to it ("attract").
        Body (optional): {"mode": "disperse" | "attract"}; without it the zone's `suggest` decides."""
        if not org_ok(request):
            return deny_org()
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = None
        mode = body.get("mode") if isinstance(body, dict) else None
        if mode is not None and mode not in ("disperse", "attract"):
            return JSONResponse({"ok": False, "reason": "Ask either to disperse the crowd or to bring a crowd."}, status_code=409)
        with lock:
            res = backend.draft_for(zone_id, mode)
        await broadcast()
        return res if res.get("ok", True) else JSONResponse(res, status_code=409)

    @app.post("/api/autopilot")
    async def autopilot(request: Request):
        if not org_ok(request):
            return deny_org()
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return err(400, "bad_json")
        with lock:
            backend.set_autopilot(bool(body.get("on")))
        await broadcast()
        return {"ok": True, "on": bool(body.get("on"))}

    @app.post("/api/scenario/{name}")
    async def scenario(name: str, request: Request):
        if not org_ok(request):
            return deny_org()
        if name not in SCENARIOS:
            return err(404, "unknown_scenario", name)
        with lock:
            res = backend.scenario_apply(name)
        await broadcast()
        return res if isinstance(res, dict) else {"ok": True}

    @app.get("/api/artist/pack")
    async def artist_pack(request: Request):
        if not org_ok(request):
            return deny_org()
        from app.clips import build_pack, timetable_sets
        with lock:
            return build_pack([dict(c) for c in clips.values()], timetable_sets(backend.config), backend.config["festival"])

    def serve_file(path_str: str | None, media_type: str, filename: str):
        if not path_str or not Path(path_str).is_file():
            return err(404, "not_found")
        return FileResponse(path_str, media_type=media_type, filename=filename, content_disposition_type="inline")

    @app.get("/api/artist/edit/{clip_id}")
    async def artist_edit(clip_id: str, request: Request):
        if not org_ok(request):
            return deny_org()
        c = clips.get(clip_id)
        if not c or c.get("status") != "ready":
            return err(404, "not_found")
        return serve_file(c.get("edit_path"), "video/mp4", f"edit-{clip_id[:8]}.mp4")

    @app.get("/api/artist/poster/{clip_id}")
    async def artist_poster(clip_id: str, request: Request):
        if not org_ok(request):
            return deny_org()
        c = clips.get(clip_id)
        if not c:
            return err(404, "not_found")
        return serve_file(c.get("poster_path"), "image/jpeg", f"poster-{clip_id[:8]}.jpg")

    # ---- social pack (UGC social quests) ----------------------------------------------------
    def social_state_payload() -> dict:
        st = S.social_state
        stats = st.stats()
        tpls = {t["id"]: t for t in S.social.templates}
        templates = [{"id": t["id"], "name": t["name"], "description": t["description"], "params": t["params"],
                      **{k: (round(v, 2) if isinstance(v, float) else v) for k, v in stats[t["id"]].items()}}
                     for t in S.social.templates]
        with lock:
            recs = [dict(c) for c in clips.values() if c.get("consent") is True]
        recs.sort(key=lambda c: -(c.get("created") or 0))
        out_clips = []
        for c in recs:
            soc = c.get("social") or {}
            vs = c.get("variants") or {}
            ready = [tid for tid, v in vs.items() if v.get("status") == "ready"]
            recs_ = {r["template_id"]: r["why"] for r in st.recommend(ready)}
            variants = []
            for tid in [t for t in tpls if t in vs] + [t for t in vs if t not in tpls]:
                v, o = vs[tid], st.obs(c["clip_id"], tid) or {}
                variants.append({"template_id": tid, "template_name": (tpls.get(tid) or {}).get("name", tid), "status": v.get("status"),
                                 "reason": v.get("reason"), "note": v.get("note"), "note_source": v.get("note_source"),
                                 "recommended": tid in recs_, "why": recs_.get(tid), "posted": bool(o.get("posted")),
                                 "views": o.get("views"), "sim": bool(o.get("sim")),
                                 "url": f"/api/social/variant/{c['clip_id']}/{tid}" if v.get("status") == "ready" else None})
            out_clips.append({"clip_id": c["clip_id"], "artist": c.get("artist"), "song": c.get("song") or "",
                              "fan_label": c.get("fan_name") or "Fan", "score": float((c.get("scores") or {}).get("score", 0.0)),
                              "status": c.get("status"), "eligible": bool(soc.get("eligible")), "reason": soc.get("reason"),
                              "excluded": bool(c.get("social_excluded")),
                              "poster_url": f"/api/artist/poster/{c['clip_id']}" if c.get("poster_path") else None,
                              "variants": variants})
        scorer = getattr(getattr(S.pipeline, "scorer", None), "source", "local")
        sets = {s["id"]: s for s in backend.config.get("timetable", [])}
        zones = {z["id"]: z["name"] for z in backend.config.get("zones", [])}
        quests = []
        for q in S.social.quests:
            s = sets.get(q.get("set_id") or "")
            where = f"During {s['artist']}, {zones.get(s['zone_id'], s['zone_id'])}" if s else zones.get(q.get("zone_id") or "", q.get("zone_id") or "")
            quests.append({**q, "where": where})
        return {"templates": templates, "clips": out_clips, "quests": quests, "sim_active": st.has_sim(),
                "problems": list(S.social.problems), "scorer": scorer,
                "rendering": bool(S.pipeline is not None and not S.pipeline.variants_idle()),
                "festival": backend.config.get("festival", "Festival")}

    async def json_body(request: Request):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return None
        return body if isinstance(body, dict) else None

    @app.get("/api/social/state")
    async def social_state(request: Request):
        if not org_ok(request):
            return deny_org()
        return await asyncio.to_thread(social_state_payload)

    @app.post("/api/social/template/{tid}")
    async def social_template(tid: str, request: Request):
        if not org_ok(request):
            return deny_org()
        if not S.social.template(tid):
            return err(404, "unknown_template", tid)
        body = await json_body(request)
        if body is None or not isinstance(body.get("enabled"), bool):
            return err(400, "bad_body", "Send {\"enabled\": true or false}.")
        S.social_state.set_enabled(tid, body["enabled"])
        return {"ok": True, "id": tid, "enabled": body["enabled"]}

    @app.post("/api/social/clip/{clip_id}")
    async def social_clip(clip_id: str, request: Request):
        if not org_ok(request):
            return deny_org()
        if clip_id not in clips:
            return err(404, "unknown_clip", clip_id)
        body = await json_body(request)
        if body is None or not isinstance(body.get("excluded"), bool):
            return err(400, "bad_body", "Send {\"excluded\": true or false}.")
        mark_clip(clip_id, social_excluded=body["excluded"])
        return {"ok": True, "clip_id": clip_id, "excluded": body["excluded"]}

    @app.post("/api/social/views")
    async def social_views(request: Request):
        if not org_ok(request):
            return deny_org()
        body = await json_body(request)
        if body is None:
            return err(400, "bad_body", "Send a JSON object.")
        cid, tid, posted, views = body.get("clip_id"), body.get("template_id"), body.get("posted"), body.get("views")
        with lock:
            c = clips.get(cid) if isinstance(cid, str) else None
            v = ((c or {}).get("variants") or {}).get(tid) if isinstance(tid, str) else None
            ok_clip = bool(c and c.get("consent") is True and v and v.get("status") == "ready")
        if not ok_clip:
            return err(400, "unknown_variant", "No ready variant with that clip and template.")
        if not isinstance(posted, bool):
            return err(400, "bad_posted", "posted must be true or false.")
        if views is not None and (not isinstance(views, int) or isinstance(views, bool) or not 0 <= views <= 1_000_000_000):
            return err(400, "bad_views", "Views must be a whole number from 0 to 1,000,000,000.")
        S.social_state.set_obs(cid, tid, posted, views, sim=False)
        return {"ok": True}

    def social_records() -> list[dict]:
        """Clips that may go to the social team: consent, eligible, not left out."""
        with lock:
            return [dict(c) for c in clips.values() if c.get("consent") is True and (c.get("social") or {}).get("eligible")
                    and not c.get("social_excluded")]

    @app.post("/api/social/simulate")
    async def social_simulate(request: Request):
        if not org_ok(request):
            return deny_org()
        from app.social.sim import simulate_24h
        added = await asyncio.to_thread(simulate_24h, S.social_state, social_records())
        return {"ok": True, "added": added, "favourite": S.social_state.sim_favourite}

    @app.post("/api/social/clear_sim")
    async def social_clear_sim(request: Request):
        if not org_ok(request):
            return deny_org()
        return {"ok": True, "removed": S.social_state.clear_sim()}

    @app.get("/api/social/pack.zip")
    async def social_pack(request: Request):
        if not org_ok(request):
            return deny_org()
        from app.social.export import NothingToPack, build_pack
        out = clips_json.parent / "packs" / "Day-1.zip"
        try:
            await asyncio.to_thread(build_pack, social_records(), S.social_state, S.social, backend.config.get("festival", "Festival"), out)
        except NothingToPack:
            return err(409, "nothing_to_pack", "No clip is ready for the pack yet.")
        return FileResponse(out, media_type="application/zip", filename="Day-1.zip")

    @app.get("/api/social/variant/{clip_id}/{tid}")
    async def social_variant(clip_id: str, tid: str, request: Request):
        if not org_ok(request):
            return deny_org()
        v = ((clips.get(clip_id) or {}).get("variants") or {}).get(tid)
        if not v or v.get("status") != "ready":
            return err(404, "not_found")
        return serve_file(v.get("path"), "video/mp4", f"{clip_id[:8]}-{tid}.mp4")

    @app.get("/api/sponsor/{sid}")
    async def sponsor_api(sid: str, request: Request):
        if not org_ok(request):
            return deny_org()
        fn = getattr(backend, "sponsor_receipt", None)
        if fn is None:
            return err(404, "not_available", "No sponsor statements in this mode.")
        with lock:
            res = fn(sid)
        return res if res is not None else err(404, "unknown_sponsor", sid)

    @app.websocket("/ws/organizer")
    async def ws_org(ws: WebSocket):
        if not org_ok(ws):
            await ws.close(code=4401)
            return
        await ws.accept()
        with lock:
            text = json.dumps(org_payload())
        await ws.send_text(text)
        org_sockets.add(ws)
        try:
            while True:
                await ws.receive_text()
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            org_sockets.discard(ws)

    # ---- fan API ----------------------------------------------------------------------------------
    def sid_ok(sid: str) -> bool:
        return sid in sessions

    def client_key(request: Request) -> str:
        fwd = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        return fwd or (request.client.host if request.client else "?")

    def over_limit(bucket: dict, key: str, limit: int, count: bool = True) -> bool:
        now = time.monotonic()
        hits = bucket[key]
        while hits and now - hits[0] > 60:
            hits.popleft()
        if len(hits) >= limit:
            return True
        if count:
            hits.append(now)
        return False

    @app.post("/api/fan/join")
    async def join(request: Request):
        t_join = time.perf_counter()
        key = client_key(request)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return err(400, "bad_json")
        old = body.get("sid")
        if old and old in sessions:                       # reload / reconnect: free, not rate limited
            with lock:
                out = {"sid": old, "state": fan_payload(old)}
            if metrics.enabled:
                out["pm"] = True
                if metrics.device(old) is None:
                    metrics.set_device(old, request.headers.get("user-agent"))
            return out
        if over_limit(bad_hits, key, BAD_TOKEN_PER_MIN, count=False) or over_limit(join_hits, key, JOIN_PER_MIN, count=False):
            return err(429, "slow_down", "Too many joins from this connection. Wait a minute.")
        if not hmac.compare_digest(str(body.get("token", "")).encode(), join_token.encode()):
            over_limit(bad_hits, key, BAD_TOKEN_PER_MIN)
            return err(403, "bad_token", "This join link is not valid. Scan the QR code again.")
        if len(sessions) >= MAX_SESSIONS:
            return err(503, "full", "The demo is full.")
        over_limit(join_hits, key, JOIN_PER_MIN)
        allowed = backend.config["tastes"]
        tastes = [t for t in dict.fromkeys(body.get("tastes") or []) if t in allowed][:2] or ["pop"]
        with lock:
            fid = backend.add_fan(tastes)
            sid = secrets.token_urlsafe(16)
            sessions[sid] = fid
            state = fan_payload(sid)
        out = {"sid": sid, "state": state}
        if metrics.enabled:
            metrics.set_device(sid, request.headers.get("user-agent"))
            rdy = body.get("ready_ms")
            metrics.log("join", sid, server_ms=round((time.perf_counter() - t_join) * 1000, 1),
                        ready_ms=round(min(max(float(rdy), 0.0), 600000.0), 1) if isinstance(rdy, (int, float)) and not isinstance(rdy, bool) else None)
            out["pm"] = True
        return out

    # ---- test phone: an organizer-only fan the organizer can stand in any area ---------------
    @app.get("/phonesim")
    async def phone_page(request: Request):
        if not org_ok(request):
            return deny_org()
        return keep_token(request) or page("phone.html")

    @app.post("/api/phone/join")
    async def phone_join(request: Request):
        """Body {"zone_id", "sid"?}: a phone fan (new, or the one behind `sid`) standing in that area. Organizer only."""
        if not org_ok(request):
            return deny_org()
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        body = body if isinstance(body, dict) else {}
        with lock:
            zones = backend.zone_list()
            zid = body.get("zone_id") if body.get("zone_id") in {z["id"] for z in zones} else None
            sid = body.get("sid") if body.get("sid") in sessions else None
            if sid is None:
                if len(sessions) >= MAX_SESSIONS:
                    return err(503, "full", "The demo is full.")
                tastes = list(backend.config["tastes"])[:2] or ["pop"]
                sid = secrets.token_urlsafe(16)
                sessions[sid] = backend.add_fan(tastes)
            if zid:
                backend.place_fan(sessions[sid], zid)
            out = {"sid": sid, "zones": zones, "festival": backend.config.get("festival", ""), "state": fan_payload(sid)}
        await broadcast()
        return out

    @app.post("/api/phone/{sid}/zone/{zone_id}")
    async def phone_move(sid: str, zone_id: str, request: Request):
        if not org_ok(request):
            return deny_org()
        if not sid_ok(sid):
            return err(401, "bad_session", "This phone is gone (the app restarted). Reload the page.")
        with lock:
            ok = backend.place_fan(sessions[sid], zone_id)
            state = fan_payload(sid) if ok else None
        if not ok:
            return err(404, "no_zone", "That area is not on the map.")
        await broadcast()
        return {"ok": True, "state": state}

    @app.get("/api/fan/config")
    async def fan_config(request: Request):
        if not hmac.compare_digest(request.query_params.get("j", "").encode(), join_token.encode()):
            return err(403, "bad_token", "This join link is not valid.")
        out = {"tastes": backend.config["tastes"], "festival": backend.config["festival"]}
        if metrics.enabled:
            out["pm"] = True
        return out

    @app.get("/api/fan/{sid}/state")
    async def fan_state(sid: str):
        if not sid_ok(sid):
            return err(401, "bad_session", "Join again from the QR code.")
        with lock:
            return fan_payload(sid)

    @app.post("/api/fan/{sid}/accept/{qid}")
    async def fan_accept(sid: str, qid: str):
        if not sid_ok(sid):
            return err(401, "bad_session")
        with lock:
            res = backend.accept(sessions[sid], qid)
        await push_fan_and_org(sid)
        return res if res.get("ok") else JSONResponse(res, status_code=409)

    @app.post("/api/fan/{sid}/complete/{qid}")
    async def fan_complete(sid: str, qid: str):
        if not sid_ok(sid):
            return err(401, "bad_session")
        with lock:
            res = backend.complete_tap(sessions[sid], qid)
        await push_fan_and_org(sid)
        return res if res.get("ok") else JSONResponse(res, status_code=409)

    async def push_fan_and_org(sid: str) -> None:
        await broadcast()

    @app.post("/api/fan/{sid}/clip/{qid}")
    async def fan_clip_upload(sid: str, qid: str, request: Request):
        if not sid_ok(sid):
            return err(401, "bad_session")
        with lock:
            st = fan_payload(sid)
        act = st.get("active")
        if not act or act["quest_id"] != qid or act["proof"] != "clip":
            return err(409, "no_active_quest", "Accept a filming quest first.")
        if request.query_params.get("consent") != "1":     # before any byte of the body is read
            return err(400, "consent_required", "Tick the box to let the festival post your clip.")
        consent_at = time.time()
        t_req = time.perf_counter()
        playing_now = metrics.playing
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > max_upload + 64 * 1024:
            return err(413, "too_large", "The clip is bigger than 80 MB.")
        ctype = request.headers.get("content-type", "")
        clip_id = uuid.uuid4().hex
        tmp = uploads / f"{clip_id}.part"
        size = 0
        part_type: dict[str, Any] = {"ct": None, "name": ""}
        early: JSONResponse | None = None
        try:
            with open(tmp, "wb") as out:
                if ctype.lower().startswith("multipart/form-data"):
                    from python_multipart.multipart import MultipartParser, parse_options_header
                    _, opts = parse_options_header(ctype)
                    boundary = opts.get(b"boundary")
                    if not boundary:
                        early = err(400, "bad_multipart")
                        raise StopAsyncIteration
                    hdr = {"f": b"", "v": b"", "cur": {}, "in_file": False, "done": False}

                    def on_hfield(d, s, e): hdr["f"] += d[s:e]
                    def on_hvalue(d, s, e): hdr["v"] += d[s:e]
                    def on_hend():
                        hdr["cur"][hdr["f"].lower()] = hdr["v"]; hdr["f"] = b""; hdr["v"] = b""
                    def on_hfin():
                        cd = hdr["cur"].get(b"content-disposition", b"")
                        hdr["in_file"] = b"filename=" in cd and not hdr["done"]
                        if hdr["in_file"]:
                            part_type["ct"] = hdr["cur"].get(b"content-type", b"").decode("latin-1")
                    def on_data(d, s, e):
                        if hdr["in_file"]:
                            out.write(d[s:e])
                    def on_pend():
                        if hdr["in_file"]:
                            hdr["done"] = True
                        hdr["in_file"] = False; hdr["cur"] = {}
                    parser = MultipartParser(boundary, {"on_header_field": on_hfield, "on_header_value": on_hvalue,
                                                        "on_header_end": on_hend, "on_headers_finished": on_hfin,
                                                        "on_part_data": on_data, "on_part_end": on_pend})
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > max_upload + 64 * 1024:
                            early = err(413, "too_large", "The clip is bigger than 80 MB.")
                            break
                        parser.write(chunk)
                        if not hdr["in_file"] and part_type["ct"] is None and size > 1024 * 1024:
                            early = err(400, "no_file", "No file in the upload.")
                            break
                    if early is None:
                        parser.finalize()
                else:
                    part_type["ct"] = ctype
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > max_upload:
                            early = err(413, "too_large", "The clip is bigger than 80 MB.")
                            break
                        out.write(chunk)
        except StopAsyncIteration:
            pass
        except Exception as e:  # noqa: BLE001
            tmp.unlink(missing_ok=True)
            return err(400, "bad_upload", f"{type(e).__name__}")
        if early is not None:
            tmp.unlink(missing_ok=True)
            return early
        recv_ms = round((time.perf_counter() - t_req) * 1000, 1)
        fsize = tmp.stat().st_size if tmp.exists() else 0
        if fsize == 0 or part_type["ct"] is None:
            tmp.unlink(missing_ok=True)
            return err(400, "no_file", "No file in the upload.")
        if fsize > max_upload:
            tmp.unlink(missing_ok=True)
            return err(413, "too_large", "The clip is bigger than 80 MB.")
        if not part_type["ct"].lower().startswith("video/"):
            tmp.unlink(missing_ok=True)
            return err(415, "not_video", "Only video files are accepted.")
        ext = {"video/quicktime": ".mov", "video/webm": ".webm", "video/mp4": ".mp4"}.get(part_type["ct"].lower().split(";")[0], ".bin")
        path = uploads / f"{clip_id}{ext}"
        tmp.replace(path)
        probe = await asyncio.to_thread(probe_video, path)
        if not probe["ok"]:
            path.unlink(missing_ok=True)
            return err(422, "bad_video", probe["why"])
        with lock:
            res = backend.complete_clip(sessions[sid], qid, clip_id)
            fan = st["fan"]
            ctx_q = backend.clip_context(qid) if hasattr(backend, "clip_context") else {}
        if not res.get("ok"):
            path.unlink(missing_ok=True)
            return JSONResponse(res, status_code=409)
        has_editor = S.process_clip is not process_clip
        with lock:
            qp = backend.organizer_payload()["quests"]
            quest = next((q for q in qp["active"] + qp["closed"] if q["id"] == qid), {"id": qid})
            quest = {**quest, **ctx_q}
            clips[clip_id] = {"clip_id": clip_id, "sid": sid, "fan_id": fan["id"], "fan_name": fan["name"], "quest_id": qid,
                              "film_type": quest.get("film_type"), "zone_id": (quest.get("dest") or {}).get("id") or quest.get("zone_id"),
                              "set_id": quest.get("set_id"), "artist": None, "song": None, "confidence": None,
                              "runner_up_ratio": None, "position_ambiguous": False, "scores": None, "poster_path": None,
                              "render_s": None, "error": None, "checking": has_editor,
                              "consent": True, "consent_at": consent_at,
                              "status": "received", "message": "Checking your clip..." if has_editor else "Clip received.",
                              "path": str(path), "size": fsize, "duration": probe["duration"],
                              "at": time.time(), "created": time.time(), "edit_path": None}
            save_clips()
        metrics.log("upload", sid, clip=clip_id[:6], bytes=fsize, duration_s=round(probe["duration"], 2), server_ms=recv_ms,
                    soundcheck_track=playing_now)
        await emit({"type": "clip_received", "clip_id": clip_id, "quest_id": qid, "fan": fan["name"]})

        async def run_hook():
            try:
                if has_editor and not getattr(S.process_clip, "manages_status", False):
                    mark_clip(clip_id, status="editing", checking=False, message="Making your edit...")
                    await broadcast()
                pool = getattr(S.process_clip, "executor", None)       # the clip pipeline has its own small pool
                call = (S.process_clip, clip_id, str(path), quest, {k: fan[k] for k in ("id", "name", "tastes", "zone_id")})
                res = await (asyncio.get_running_loop().run_in_executor(pool, *call) if pool else asyncio.to_thread(*call))
                edit = res.get("edit_path") if isinstance(res, dict) else res
                if edit:
                    mark_clip(clip_id, status="ready", checking=False, message=(res.get("message") if isinstance(res, dict) else None) or "Your edit is ready.", edit_path=str(edit))
                    c = clips.get(clip_id) or {}
                    if metrics.enabled:
                        metrics.log("edit_ready", sid, clip=clip_id[:6], secs=round(time.time() - c.get("at", time.time()), 2),
                                    matched_track=track_stem_of_set(c.get("set_id")) if c.get("matched") else None,
                                    confidence=c.get("confidence"), quest_set=quest.get("set_id"),
                                    quest_track=track_stem_of_set(quest.get("set_id")))
                    await emit({"type": "edit_ready", "clip_id": clip_id, "quest_id": qid, "artist": c.get("artist"), "song": c.get("song")})
                elif has_editor:
                    mark_clip(clip_id, status="received", checking=False, message="Clip received.")
            except Exception as e:  # noqa: BLE001
                metrics.log("edit_failed", sid, clip=clip_id[:6], secs=round(time.time() - (clips.get(clip_id) or {}).get("at", time.time()), 2))
                mark_clip(clip_id, status="failed", checking=False, error=f"{type(e).__name__}: {e}"[:400],
                          message="The edit could not be made. Your reward still counts.")
            await broadcast()
        asyncio.create_task(run_hook())
        await broadcast()
        return {"ok": True, "clip_id": clip_id, "duration": probe["duration"]}

    @app.get("/api/fan/{sid}/edit/{clip_id}")
    async def fan_edit(sid: str, clip_id: str):
        c = clips.get(clip_id)
        if not sid_ok(sid) or not c or c["sid"] != sid or c.get("status") != "ready" or not c.get("edit_path") or not Path(c["edit_path"]).is_file():
            return err(404, "not_found")
        return FileResponse(c["edit_path"], media_type="video/mp4", filename="my-festival-edit.mp4", content_disposition_type="inline")

    @app.websocket("/ws/fan/{sid}")
    async def ws_fan(ws: WebSocket, sid: str):
        if not sid_ok(sid):
            await ws.accept()
            await ws.close(code=4401)
            return
        await ws.accept()
        conn_n, opened, code = 0, time.monotonic(), None
        if metrics.enabled:
            if metrics.device(sid) is None:
                metrics.set_device(sid, ws.headers.get("user-agent"))
            conn_n = metrics.next_conn(sid)
            metrics.log("ws_open", sid, n=conn_n)
        with lock:
            p = fan_payload(sid)
            stamp = stamp_probe(sid, p)
            text = json.dumps(p)
        try:
            await ws.send_text(text)
        except Exception:  # noqa: BLE001
            commit_probe(stamp, sid, False)
            metrics.log("ws_close", sid, n=conn_n, dur_s=round(time.monotonic() - opened, 1), code=1006)
            return
        commit_probe(stamp, sid, True)
        fan_sockets[sid].add(ws)
        try:
            while True:
                msg = await ws.receive_text()
                if metrics.enabled:
                    pm_message(sid, msg)
        except WebSocketDisconnect as e:
            code = e.code
        except RuntimeError:
            pass
        finally:
            fan_sockets[sid].discard(ws)
            metrics.log("ws_close", sid, n=conn_n, dur_s=round(time.monotonic() - opened, 1), code=code)

    return app


# --------------------------------------------------------------------------------------
def main() -> None:
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--fake", action="store_true", default=os.environ.get("FAKE") == "1")
    ap.add_argument("--no-camera", action="store_true")
    ap.add_argument("--speed", type=float, default=None, help="simulation seconds per real second")
    ap.add_argument("--llm", action="store_true", help="rewrite quest drafts with the local claude command (same as QUEST_LLM=1)")
    ap.add_argument("--phone-test", action="store_true", help="log what real phones measure to data/phone_test/events.jsonl (same as PHONE_TEST=1)")
    ap.add_argument("--sensors", default=None, help="replay a simulator run as the payment and app-GPS feed: path to a sensors.json (same as SENSORS_CONFIG)")
    ap.add_argument("--site", default=None, help="which site config: beachplease (the default) or default (festival.json, the small test ground); same as env SITE, the flag wins")
    ap.add_argument("--public-url", default=None, help="public base address for the join QR code (same as PUBLIC_URL)")
    ap.add_argument("--private", action="store_true", default=os.environ.get("ORG_PRIVATE") == "1",
                    help="require the organizer token for the dashboard and its controls (same as ORG_PRIVATE=1); without it anyone may use them")
    a = ap.parse_args()
    if a.llm:
        os.environ["QUEST_LLM"] = "1"
    if a.public_url:
        os.environ["PUBLIC_URL"] = a.public_url
    phone_test = a.phone_test or os.environ.get("PHONE_TEST") == "1"
    site_arg = a.site if a.site is not None else os.environ.get("SITE")
    if not site_arg and not a.fake and not a.sensors:
        site_arg = "beachplease"        # what the live site shows; `--site default` (or SITE=default) is the small test ground
    try:
        from app.ui_state import resolve_site
        resolve_site(site_arg)
    except ValueError as e:
        ap.error(str(e))
    app = create_app(fake=a.fake, speed=a.speed, use_camera=not a.no_camera, phone_test_dir=DATA / "phone_test" if phone_test else None,
                     sensors=a.sensors, site=site_arg, open_org=not a.private)
    host = lan_ip() if a.host in ("0.0.0.0", "::") else "127.0.0.1"
    pub = os.environ.get("PUBLIC_URL", f"http://{host}:{a.port}").rstrip("/")
    print(f"\n  mode:       {'FAKE data' if a.fake else 'real engine'}", flush=True)
    site_name = getattr(app.state.backend, "site", "default")
    print(f"  site:       {site_name} ({app.state.backend.config.get('festival', '')})", flush=True)
    if a.fake and resolve_site(site_arg)[0] != "default":
        print(f"  note:       --fake always runs the default site; --site {site_arg} is ignored", flush=True)
    print(f"  organizer:  http://127.0.0.1:{a.port}/?k={app.state.org_token}", flush=True)
    print(f"  fan (QR):   {pub}/fan?j={app.state.join_token}", flush=True)
    rp = getattr(app.state.backend, "replay", None)
    why = "fake mode" if a.fake else "not requested: no --sensors / SENSORS_CONFIG"
    print(f"  sensors:    {rp.status_line() if rp else 'replay OFF (' + why + ')'}", flush=True)
    if phone_test:
        print(f"  phone test: logging to {DATA / 'phone_test' / 'events.jsonl'}", flush=True)
    print(flush=True)
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
