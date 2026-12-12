# Fan side on a weak network

How the fan page keeps working when the festival network drops, and what each piece needs from the rest of the app.
Nothing here decides anything about quests: it carries what the backend already decided, more reliably.

## Pieces

| Piece | Files | What it does |
|---|---|---|
| Requests that never hang | `assets/common.js` `api()` | 10 s timeout; a network failure comes back as `{ok:false, status:0, network:true}` instead of an exception |
| WebSocket reconnect | `assets/common.js` `connect()` | backoff with ±30% jitter, ceiling 5 s then 15 s after 5 failures, nothing while the browser is offline, at once on `online`; `stop()` and a `4401` close are final |
| Link status | `assets/net.js` | `online` / `weak` (no message for 3.5 s) / `offline` / `back`; paints the banner; queued actions are counted in it |
| Cached state | `assets/net.js` | last fan state per session in localStorage; a reload without signal shows it with the timers moved on; the last reward survives a server restart |
| Outbox | `assets/net.js`, `app/net_routes.py` | accept, tap, clip proof and arrival code are kept on the phone until the server gives a final answer; each carries an `Idempotency-Key`, so a resend is applied once; safety-priority actions go first; an action past its quest timer is dropped and shown as "sent too late" |
| Message priority | `app/net_routes.py`, `server.broadcast()` | every server → fan message has `prio`: `safety` > `quest` > `info`. A phone still busy with the last message skips quest/info ones (the next tick carries the news); safety is never skipped and goes first |
| Safety mode | `assets/safety.js` (organizer screen), `POST /api/safety` | the organizer writes a message; every phone shows it full screen above everything until it is stopped. No automatic trigger, no quest change |
| Heartbeat | `app/net_routes.py` | when only the timers changed, the phone gets `{"type":"hb","prio":"info"}` instead of the full state (full at least every 10 s) |
| Service worker | `web/sw.js`, `GET /sw.js` | network first (pages 4 s, assets 8 s), last good copy when there is no signal; only `/fan`, `/fan/arrive`, `/up/<link>` and their assets. HTTPS only (skipped on plain-http LAN) |
| Full-quality clips later | `app/hd_upload.py`, `assets/clip.js`, `web/up.html`, `assets/up.js` | at the festival only a JPEG frame + size, duration, lastModified, name go up; the fan gets a personal link `/up/<token>`; the original goes up now or later on Wi-Fi in resumable chunks, until the deadline |
| Smaller edits | `app/media/autoedit.py` | the fan's edit is capped at about 4 MB for 15 s; the original stays downloadable through the link |
| Clip store after a restart | `app/net_routes.py` `load_clips()` | `data/clips.json` is read back at start (sessions are not) |
| Signed arrival codes | `app/arrive.py`, `web/arrive.html`, `assets/arrive.js`, `web/arrive_qr.html` | a QR code at each destination links to `/fan/arrive?t=<token>`; the token goes through the outbox and is checked on the server (signature, time window, active tap quest to that zone, once per fan); then the existing `complete_tap` runs |

## Routes added

| Route | Who | |
|---|---|---|
| `GET/POST /api/safety` | organizer | `{on, text}` (text ≤ 280 chars) |
| `GET /sw.js` | anyone | the service worker, `Service-Worker-Allowed: /` |
| `POST /api/fan/{sid}/proof/{qid}` | fan session | `{thumb (base64 JPEG ≤ 200 KB, optional), size, duration?, last_modified?, name?, type}` → `{clip_id, token, upload_url, deadline, quest_completed}` |
| `GET /up/{token}`, `GET /api/up/{token}` | link holder | the upload page and its clip list |
| `POST /api/up/{token}/match` | link holder | which clip is this file (size + lastModified, else size, else duration ± 1 s) |
| `POST /api/up/{token}/{clip_id}/start`, `PUT /api/up/{token}/{clip_id}?offset=N` | link holder | resumable upload: a wrong offset answers `409 {offset}`; the last chunk runs ffprobe and registers the clip |
| `GET /api/up/{token}/{clip_id}/thumb|original|edit` | link holder | preview frame, full-quality original, the edit |
| `GET /fan/arrive?t=` | anyone | arrival page (puts the code in the outbox) |
| `POST /api/fan/{sid}/arrive` | fan session | `{token}` |
| `GET /arrive-qr`, `GET /api/arrive/codes`, `GET /api/arrive/qr/{zone}.png` | organizer | current code per destination, for a tablet or print |

`POST /api/fan/{sid}/accept/{qid}` and `/complete/{qid}` accept an optional `Idempotency-Key` header (8-24 letters or
digits). Without it they behave exactly as before.

## Settings (environment)

| Name | Default | |
|---|---|---|
| `CLIP_PROOF_COMPLETES` | off | `1`: the clip proof completes the film quest (see below; the quest owner's call) |
| `HD_UPLOAD_UNTIL` | `10:00` | `HH:MM` = the first such time at least 6 h after the proof; `Nh` = N hours |
| `HD_UPLOAD_TZ` | `Europe/Bucharest` | time zone for `HD_UPLOAD_UNTIL` |
| `HD_MAX_MB` | 500 | largest original accepted through the link |
| `EDIT_MAX_KBPS` | 2000 | video bitrate cap of the fan's edit (+160 kbps audio ≈ 4 MB per 15 s) |
| `ARRIVE_KEY` | derived from `ORG_TOKEN` | signing key of the arrival codes |
| `ARRIVE_WINDOW_MIN` | 240 | a code is valid for its window plus half of one |
| `WS_HEARTBEAT` | on | `0` sends the full state every second as before |
| `SW_KILL` | off | `1` serves a service worker that empties its caches and unregisters itself |

Stored next to `clips.json`: `hd_pending.json` (proofs and upload progress), `uploads/hd/` (preview frames, partial files).

## For the quest owner: where this touches quest rules

1. **Completing a film quest on the proof (thumbnail + metadata).** Not on by default: today a film quest still completes
   when the whole clip has arrived and ffprobe accepted it, through `backend.complete_clip(fan_id, qid, clip_id)`, exactly
   as the old upload route does. To complete on the proof, set `CLIP_PROOF_COMPLETES=1`: `app/hd_upload.py`
   (`proof()`) then makes that same `backend.complete_clip(fan_id, qid, clip_id)` call when the proof arrives, and the
   later upload does not call it again. No engine change is needed for that to work (`engine._proof_ok` for clips checks
   `clip_id`, `zone_id == dest` and `at <= now`, all satisfied). What the owner should decide: whether an unverified proof
   may count (for sponsor quests `engine.complete` adds `fee_per_clip` and a sponsor clip at that moment), and whether
   `RealBackend.complete_clip` / `FakeBackend.complete_clip` should mark such a proof (for example
   `proof["kind"] = "thumb"`) so stats can tell proofs from videos.
2. **Late full-quality uploads.** When the original arrives and the session is still alive, `complete_clip` is called as
   before; the engine refuses it after the quest timer (`timeout` / `no_slot`), and the clip is kept for the artist pack
   without the reward.
3. **Arrival codes** call the existing `backend.complete_tap(fan_id, active.quest_id)`, only when the fan's state shows
   `active.proof == "tap"` and `active.dest_id ==` the code's zone. The deadline is the server's.
4. **Field names relied on:** fan payload `active.{quest_id, proof, dest_id, seconds_left, title}`, `offers[].seconds_left`;
   organizer payload `quests.active/closed[].{id, title, film_type, set_id, dest}`; `backend.clip_context(qid)`.
   Accept refusals `already` / `busy` (real) and `already_on_quest` (fake) for this very quest are reported as done
   (`net_routes.settle_accept`).
5. **Payload additions:** fan payload `prio`, `safety`; organizer snapshot `safety`. A new timer field that changes every
   second should be added to `net_routes.TIMER_KEYS`, or the heartbeat will send the full state every tick (harmless).
6. **After accept / tap** only that fan and the organizer get an immediate push; the other phones see the new slot count
   at the next 1 s tick.
