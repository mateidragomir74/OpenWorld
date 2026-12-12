# Build contract

One shared agreement for everyone writing code in this repo. If code and this file disagree, fix one of them in the same change.

## Layout

```
app/
  config/festival.json     zones, walk times, terminals, sponsors, rewards, timetable, thresholds
  config/camera.json       video source and the polygons that map camera areas to zones
  core/clock.py            Clock, SimClock, RealClock
  core/models.py           dataclasses below
  core/world.py            World: all mutable state, no I/O
  sim/crowd.py             simulated fans reacting to offers
  sim/taps.py              simulated wristband taps, idle-bar detection
  quests/engine.py         quest lifecycle and guardrails
  quests/drafting.py       TemplateDrafter, ClaudeCliDrafter
  sensing/counter.py       video -> people per camera area
  media/audio_match.py     where a noisy clip sits inside a clean track
  media/autoedit.py        clip(s) -> 15 s vertical edit
  media/rank.py            clip quality score
  server.py                FastAPI app: REST, WebSockets, static pages
  web/                     organizer.html, fan.html, artist.html, sponsor.html (plain JS, no build step)
tests/                     pytest
spikes/N-name/             measurement scripts and NOTES.md per spike
data/                      runtime media and footage (git-ignored)
```

Python 3.12, environment in `.venv` (create with `uv venv --python 3.12 .venv`). Run things as `.venv/Scripts/python.exe -m pytest` from the repo root. Imports are absolute: `from app.core.world import World`.

## Rules for all code

- **Time and randomness are injected.** Nothing in `core`, `sim` or `quests` calls `time.time()`, `time.sleep()`, `datetime.now()` or the global `random`. They take a `Clock` and a `random.Random`. Tests use `SimClock` and a fixed seed.
- **All times in `core`, `sim` and `quests` are simulation seconds** (floats) from the start of the scenario.
- **No real people, artists or brands.** Fans, artists and sponsors are invented names. The festival name comes from config.
- **Every simulated number is flagged.** Anything shown to a user that did not come from the camera carries `simulated: true` in its payload, and the UI marks it.
- **No network calls** outside `quests/drafting.py` and the server itself.
- **Do not commit.** The orchestrator commits. Do not add dependencies without saying so in your report.

## Clock

```python
class Clock(Protocol):
    def now(self) -> float: ...          # simulation seconds

class SimClock:                           # tests
    def __init__(self, start: float = 0.0): ...
    def advance(self, dt: float) -> None: ...

class RealClock:                          # server
    def __init__(self, speed: float = 30.0): ...   # simulation seconds per real second
```

## Models (`core/models.py`)

```python
@dataclass
class Zone:
    id: str; name: str
    kind: str                 # "stage" | "bar" | "food" | "sponsor" | "viewpoint" | "gate"
    capacity: int
    terminals: list[str]      # terminal ids located in this zone
    camera_key: str | None    # key in camera.json if a camera covers this zone
    base: float = 0.0         # background headcount: from the camera, or from the scenario
    delta: int = 0            # net moves caused by quests (sum over all zones is always 0)

@dataclass
class Reward:
    kind: str                 # "perk" | "status" | "access" | "merch"
    label: str
    cost: float               # lei per redemption, simulated
    funded_by: str            # "sponsor:<id>" | "venue:<zone_id>" | "organizer"

@dataclass
class Fan:
    id: str; name: str
    kind: str                 # "sim" | "phone"
    zone_id: str
    tastes: list[str]
    reward_pref: dict[str, list[float]]   # reward kind -> [accepts+1, ignores+1]
    active_quest_id: str | None = None
    cooldown_until: float = 0.0
    level: int = 1

@dataclass
class Quest:
    id: str
    kind: str                 # "go" | "film"
    film_type: str | None     # "drop_your_clip" | "film_the_festival" | "dispersal_angle" | "first_set_crew"
    proof: str                # "tap" | "clip"
    source_zone: str; dest_zone: str
    title: str; body: str
    variants: dict[str, dict] # taste -> {"title":..., "body":...}
    reward_tiers: list[Reward]; tier_index: int
    slots: int
    time_limit_s: float       # how long a fan has after accepting
    offer_window_s: float     # how long the quest stays open after approval
    sponsor_id: str | None; fee_per_visitor: float
    budget_cap: float; spent: float
    status: str               # "draft" | "active" | "closed" | "rejected"
    closed_reason: str | None # "filled" | "expired" | "source_cleared" | "dest_filling" | "budget"
    created_at: float; approved_at: float | None
    offered_to: set[str]; accepted: dict[str, float]; completed: dict[str, float]  # fan_id -> time
    drafted_by: str           # "template" | "llm"
```

## World (`core/world.py`)

```python
class World:
    zones: dict[str, Zone]; fans: dict[str, Fan]; quests: dict[str, Quest]
    sponsors: dict[str, dict]; config: dict

    @classmethod
    def from_config(cls, path, rng, n_sim_fans=3000) -> "World": ...
    def occupancy(self, zone_id) -> int            # max(0, round(base + delta))
    def fill(self, zone_id) -> float               # occupancy / capacity
    def set_base(self, zone_id, headcount) -> None # camera or scenario
    def move(self, fan_id, to_zone) -> None        # updates fan.zone_id and both deltas
    def walk_minutes(self, a, b) -> float
    def snapshot(self) -> dict                     # JSON-ready, for the UI
```

Occupancy is `base + delta`. A fan standing in a zone at the start is part of that zone's `base`. Moving a fan subtracts one from the source's `delta` and adds one to the destination's. This lets a real camera count drive `base` while quests visibly change the total.

## Quest engine (`quests/engine.py`)

```python
class QuestEngine:
    def __init__(self, world, clock, rng, drafter, taps=None): ...
    autopilot: bool; nightly_budget: float

    def tick(self) -> list[dict]                   # triggers, offers, escalation, expiry; returns events
    def approve(self, quest_id, edits: dict | None = None) -> dict
    def reject(self, quest_id) -> dict
    def draft_for(self, zone_id, mode: str | None = None) -> dict   # organizer asked for a quest at an area (see "Organizer asks for a quest")
    def suggest_mode(self, zone_id) -> str         # "disperse" | "attract"
    def accept(self, fan_id, quest_id) -> dict     # {"ok": bool, "reason": str | None}
    def complete(self, fan_id, quest_id, proof: dict) -> dict
    def stats(self) -> dict
```

`proof` is `{"type": "tap", "terminal_id": ...}` or `{"type": "clip", "zone_id": ..., "at": ..., "clip_id": ...}`.

Lifecycle:

1. **Trigger.** A zone's fill is at or above `crowded` and a destination within `max_walk_min` has fill at or below `dest_available`, or is a bar flagged idle by the tap feed. Film triggers come from the timetable (set ended, small-stage set starting soon) and from idle sponsor or viewpoint zones.
2. **Draft.** The engine builds a list of allowed options (destinations, reward tiers, slot ceiling). The drafter picks among them and writes the copy. The engine then clamps whatever comes back to the guardrails. Status `draft`.
3. **Approve.** Organizer action, or automatic if `autopilot` and budget allow. Status `active`.
4. **Offer.** Sent in batches to fans in the source zone who have no active quest and no cooldown.
5. **Escalate.** Every `escalate_every_s`, if accepted slots are under `escalate_below` of the total, move to the next reward tier, or widen the audience if there is no higher tier or the budget would be exceeded.
6. **Complete.** Proof is checked against the destination and the time limit. The reward is charged to `spent`. For sponsor quests the fee is recorded.
7. **Close.** Slots filled, offer window over, source fill at or below `cleared`, destination fill at or above `dest_limit`, or budget reached.
8. **Learn.** Accepting adds to the fan's `reward_pref` for that reward kind; ignoring an offer until it closes adds to the other side.

Invariants (each one has a test, and the 1,000-run random test asserts all of them every tick):

- Accepted slots never exceed `slots`, and `slots` never exceeds the destination's free capacity at approval.
- A fan holds at most one active quest, and is never offered a quest before `cooldown_until`.
- No quest is created or kept open toward a zone at or above `dest_limit`.
- `spent` never exceeds `budget_cap`, and the tier does not rise once slots are full.
- An accepted slot is released when the fan's time limit passes.
- Nothing is offered while a quest is `draft`, unless autopilot approved it.
- A completion is refused without valid proof for the destination inside the time limit.
- The sum of all zone `delta` values is zero.

## Events

`tick()` and the action methods return events as plain dicts with a `type` and a `t`:

`zone_update`, `tap`, `bar_idle`, `quest_drafted`, `quest_approved`, `quest_offered` (with `fan_id`), `quest_accepted`, `quest_escalated`, `quest_completed`, `quest_slot_released`, `quest_closed`, `clip_received`, `edit_ready`, `stats`.

## Drafting (`quests/drafting.py`)

```python
class Drafter(Protocol):
    def draft(self, options: dict) -> dict: ...
```

`options` holds the trigger, the allowed destinations with their fill and walk time, the allowed reward tiers per destination, the slot ceiling, the taste groups present in the source zone and their sizes, and sponsor budgets. The return value holds `dest_zone`, `slots`, `tier_index`, `title`, `body`, `variants` and `drafted_by`. Titles are at most 40 characters and bodies at most 140.

Trigger types in `options["trigger"]`: `crowded` (`source_fill`), `idle_zone` (`dest_fill`), `set_soon`, `set_ended`, and `organizer` (the organizer asked by hand: `mode` "disperse" | "attract", `source_fill`, and for "attract" `dest_fill`). For `organizer` the template reason reads "You asked to thin out <zone> (0.84 full): <dest> is 2 min away, 31% full." or "You asked for a crowd at <zone> (0.12 full): <source> is 3 min away.", and the language model's prompt carries an `organizer_request` entry saying what was asked.

- `TemplateDrafter`: deterministic, no network. Used in tests and as the fallback.
- `ClaudeCliDrafter`: runs the local `claude` command with a JSON-only prompt, in a worker thread, with a timeout. On any failure it returns the template result. Only fictitious data goes into the prompt.

## Taps (`sim/taps.py`)

```python
class TapFeed:
    def __init__(self, world, clock, rng): ...
    def tick(self) -> list[dict]                   # tap events: terminal_id, zone_id, amount, t, simulated
    def rate(self, zone_id) -> float               # taps per simulated minute, smoothed
    def is_idle(self, zone_id) -> bool
    def record(self, terminal_id, amount, fan_id=None) -> dict   # a tap caused by a quest completion
```

## Sensor replay (`sim/replay.py`, opt-in, all simulated)

`--sensors app/config/sensors.json` (or env `SENSORS_CONFIG`) makes the real backend replay a crowd-simulator run folder
(`payments.csv`, `gps.csv`, `truth_zones.csv`, `zones_m.json`, `scenario_resolved.json`) as a payment feed and an app-GPS feed.
Without the flag nothing changes. If the run folder is missing it is generated once with `node sim/tools/headless.mjs`;
if that is not possible the app starts normally and `gps` is `{available: false, reason}`. The startup log prints one
`sensors:` line saying whether the replay is on.

- **Time base.** Run time `t_run = (clock.now() - t0) mod duration_s`, in simulated seconds (at `--speed 10` an 11 minute run
  loops every 66 real seconds). When `t_run` wraps, or `world.epoch` changes (scenario Reset), both estimators are reset and the
  replay starts again from the start of the run (on a Reset, `t0` is the tick that sees the new epoch).
- **Payments.** Each tick delivers every payment with `t <= t_run` not yet delivered. `ReplayTapFeed(TapFeed)` serves the mapped bar
  zones (`zone_map` + `terminal_map`): `tick()` yields `tap` events (`source: "replay"`, mapped app terminal) and one `bar_idle`
  event when the idle flag turns on; `rate(zone)` is payments per simulated minute, `is_idle(zone)` the "gap" rule
  (no payment for `idle_gap_s`). Other zones keep the Poisson taps. `record()` and `extra_revenue` work as before.
- **GPS.** `GpsZoneEstimator` over the run's zone polygons; `site_total` is the run's `visitors` at `floor(t_run)`. `people` in
  `gps.areas` is multiplied by `people_scale` (the simulated site is smaller than the festival map). It never calls
  `world.set_base` and never changes camera-driven zones.
- **UI.** The organizer shows an "App GPS (simulated replay)" panel when `gps.available`, "GPS ≈ N" on the zone map label, and
  marks replay bars "· sim replay" after the rate (tooltip: wristband payments from a simulated replay, not live data). `FakeBackend` sends `gps: {available: false}`.

## Sensing (`sensing/counter.py`)

```python
class ZoneCounter:
    def __init__(self, source, areas: dict[str, list[list[float]]], imgsz=1280, device="cuda"): ...
    def start(self) -> None                        # background thread; loops a video file
    def stop(self) -> None
    def latest(self) -> dict                       # {"counts": {key: int}, "total": int, "fps": float, "t": float}
    def jpeg(self) -> bytes                        # latest annotated frame
```

`source` is a file path or a camera index. `areas` are polygons in 0..1 frame coordinates. Counts are smoothed so a static scene does not flicker.

## Media

```python
# media/audio_match.py
def find_offset(clip_path, track_path) -> dict     # {"offset_s", "confidence", "runner_up_ratio"}

def match_track(clip_path, track_paths: list) -> dict   # {"track": path | None, "offset_s", "confidence", "runner_up_ratio"}; None below the match threshold

# media/autoedit.py
def make_edit(clip_paths, track_path, out_path, caption: dict, duration=15.0, template: dict | None = None) -> dict
    # {"out_path", "offset_s", "cuts": [seconds], "render_s", "width", "height"}; with a template also "audio": "clean"|"own"
    # template keys (TEMPLATE_DEFAULTS fills the rest): duration_s 7|15|30, beats_per_shot 2|4|8, punch_in 1.0|1.15|1.3,
    # audio clean|own, caption_style bottom|top_hook|none, hook_text (<=40), start_at drop|start.
    # raises TemplateSkipped(reason) with reason "no_track" (clean audio, no matched track) or "clip_too_short" (< 0.6 x duration)

# media/rank.py
def score_clip(path) -> dict                       # {"steadiness", "sharpness", "audio_energy", "motion", "score"}
def audio_energy(path, max_s=45.0) -> float        # 0..1 loudness of the first max_s seconds
```

Edits are 1080×1920, H.264 + AAC, 30 fps, with the caption and a visible "AI-edited" tag burned in.

## Server (`server.py`)

- Pages: `/` organizer, `/fan` fan (needs `?j=<join token>`), `/artist`, `/sponsor/{id}`, `/social`.
- Test phone (organizer token): page `/phonesim`; `POST /api/phone/join {zone_id?, sid?}` returns `{sid, zones[{id, name, kind}], festival, state}` (a phone fan, new or the one behind `sid`, standing in `zone_id`); `POST /api/phone/{sid}/zone/{zone_id}` moves it (404 `no_zone`). The page then uses `/ws/fan/{sid}` and the fan accept/complete routes. When a quest is offered, phone fans in its source area are offered first, before the random batch; an organizer-requested quest (`draft_for`) skips the taste filter for them.
- WebSockets: `/ws/organizer`, `/ws/fan/{session_id}`. Each sends a full snapshot on connect, then events.
- REST: `POST /api/fan/join`, `POST /api/fan/{sid}/accept/{qid}`, `POST /api/fan/{sid}/complete/{qid}`, `POST /api/fan/{sid}/clip/{qid}?consent=1` (multipart), `POST /api/quests/{qid}/approve`, `POST /api/quests/{qid}/reject`, `POST /api/zones/{zone_id}/quest`, `POST /api/autopilot`, `POST /api/scenario/{name}`, `GET /api/snapshot`, `GET /api/artist/pack`, `GET /api/sponsor/{id}`, `GET /camera.mjpg`, `GET /qr.png`.
- A one-second loop runs the scenario, the tap feed and the engine, then broadcasts.
- The fan side is reachable from the public internet during demos. Joining needs the token from the QR code. Uploads are capped at 80 MB, must be video, and are checked with `ffprobe` before any processing. Organizer, artist and sponsor routes need the organizer token.

## UI payload

The server owns the mapping from world/engine state to these payloads (`app/ui_state.py` for the real engine, `app/fake_state.py` for `--fake`). The screens never read internal class shapes. Every value that did not come from the camera or a real phone action carries `simulated: true` and the UI shows a "SIM" chip next to it; camera-driven values are tagged "camera". All JSON, sent as WebSocket messages `{"type": ..., ...}`.

`seconds_left` everywhere is **real wall-clock seconds** (simulation seconds divided by the clock speed), so a countdown on screen matches what people see on their watch. `t` is simulation seconds. `clock` is the simulated time of night as "HH:MM" (the night starts at 21:30).

### Organizer: `{"type": "snapshot", ...}` (sent on connect and every second; `GET /api/snapshot` returns the same object)

```
mode            "fake" | "real"
festival        str
t, clock, speed
map             {width, height}
zones[]         {id, name, kind, capacity, occupancy, fill, crowded, suggest: "disperse"|"attract", shape: [[x,y]...],
                 source: "camera" | "simulated", simulated: bool,
                 camera_key: str|null, idle: bool, tap_rate: float|null (taps per sim minute),
                 terminals: int,
                 gps_estimate: int|null}                      # simulated app-GPS people (see gps), null if the zone is not mapped
camera          {available: bool, fps: float|null, total: int|null,
                 areas: [{key, zone_id, name, count}]}        # counts are real (camera)
taps[]          {zone_id, name, rate, idle, history: [float, ...<=40], simulated: true,
                 source: "simulated" | "replay"}              # "replay": rate and idle come from replayed payments (payments per sim minute)
gps             {available: false, simulated: true, reason?}  # no replay (default), or the replay could not load
                | {available: true, simulated: true, run, t_run, duration_s, active_phones, people_scale, note,
                   areas: [{zone_id, name, sim_zone, people, phones}]}   # second estimate only; never drives zone headcounts
quests          {drafts: [Q], active: [Q], closed: [Q]}       # closed: newest first, max 12
movers[]        {quest_id, from, to, progress: 0..1}          # <= 150, simulated: true as a whole
stats           {people_moved:{value,simulated}, extra_revenue:{value,simulated}, reward_cost:{...},
                 sponsor_fees:{...}, clips_received:{value,simulated:false},
                 source:{zone_id,name,fill_at_approval:float|null,fill_now,simulated}}
autopilot       {on, budget_total, budget_left, simulated: true}
timetable[]     {artist, zone_id, zone_name, start, end, state: "live"|"next"|"done"}
history         {zone_id: [fill, ...]}  one sample per real second, last 180 (3 minutes), added by the server
join_url        str   (QR target; image at /qr.png)
fans_joined     int   (phone sessions)
```

Quest object `Q`:

```
id, status ("draft"|"active"|"closed"|"rejected"), title, body, kind ("go"|"film"), film_type, proof ("tap"|"clip"),
source {id,name}, dest {id,name}, walk_min,
tiers[] {label, kind, cost, funded_by_name}, tier_index,
slots, accepted, completed, seconds_left (null for drafts), funded_by (display string), sponsor (name|null),
fee_per_visitor, drafted_by ("template"|"llm"), reason (str, may be ""; one line, at most 120 chars, shown as "Why:" on draft cards),
option_id (str|null, "zone_id:sponsor_id_or_venue" of the chosen menu option; go quests), closed_reason (str|null), source_fill_at_approval (float|null),
approved_ago_s (real seconds since approval, null for drafts),
simulated: bool   # true when accepted/completed numbers include simulated fans
```

Card tag on the organizer screen: `drafted_by == "llm"` and `kind == "go"` shows "AI pick"; `drafted_by == "llm"` otherwise "AI draft"; `"template"` shows "Template".

### Fan: `{"type": "fan", ...}` (sent on connect and every second to `/ws/fan/{sid}`; `GET /api/fan/{sid}/state` returns it)

```
fan          {id, name, level, zone_id, zone_name, tastes[], completed_count}
offers[]     {id, title, body (in the fan's taste variant), kind, proof, film_type, source_name, dest_id, dest_name,
              walk_min, reward:{label, kind, tier, tiers}, slots_left, seconds_left}
active       null | {quest_id, title, body, dest_id, dest_name, walk_min, proof, film_type, seconds_left,
                     reward:{label, kind, tier, tiers}}
last_result  null | {id, quest_title, reward_label, level, level_up}   # id increases; the UI shows each id once
clip         null | {clip_id, quest_id, status: "checking"|"received"|"editing"|"ready"|"failed", message, edit_url|null, selected}
                     # selected: the clip is ready and eligible for the social pack; message is then "Your clip made the selection."
                     # "received" = clip accepted and reward given, no editor attached (the default until media/autoedit is plugged into server.process_clip)
tastes_available[]   (join screen)
```

### REST bodies and errors

`GET /api/fan/config?j=<join token>` returns `{tastes, festival}` for the join screen. `POST /api/fan/join {token, tastes[<=2], sid?}` returns `{sid, state}` (`state` is a fan payload); a valid `sid` re-attaches to the same fan without needing the token. Env `ORG_TOKEN` / `JOIN_TOKEN` fix the tokens (dev only), `PUBLIC_URL` sets the QR base, `CAMERA_CONFIG` points at another camera.json.

Auto-edit hook: `app.server.process_clip(clip_id, path, quest, fan)` runs in a worker thread after a validated upload; report progress with `app.state.mark_clip(clip_id, status=..., message=..., edit_path=...)`. Errors are `{"error": code, "detail": text}` with 4xx status. Upload errors: `consent_required` (400: the query string lacks the literal `consent=1`; checked after the session and the active quest, before any byte of the body is read), `not_video` (415), `too_large` (413), `bad_video` (422), `no_active_quest` (409).

## Additions made while implementing core/sim/quests

Signatures above are unchanged; these are extras (all with defaults) that the server and tests can rely on.

- **Models.** `Zone` also has `start` (scenario headcount, the reset target) and `shape` (map polygon). `Quest` also has `fee_per_clip`, `fee_earned`, `set_id`, `taste_filter`, `audience` ("narrow" | "wide"), `tier_at_accept` (tier locked when the fan accepts), `released`, `offer_order`, `slot_ceiling`, `*_at_approval` fields, `next_escalation_at`, `escalations`, `approved_by` ("organizer" | "autopilot"). `quest_public(q)` in `core/models.py` is the JSON-ready summary.
- **World.** `add_phone_fan(name, tastes, zone_id)`, `fans_in(zone_id)`, `set_window(set)`, `end_set(set_id, t)`, `reset(origin)`, `camera_driven` (zone ids whose base comes from a camera, so their `simulated` flag is false), `epoch` (bumped by `reset`; engine, taps, crowd and scenario drop their state when it changes). `from_config` also accepts a config dict.
- **Engine action methods** (`approve(quest_id, edits=None, by="organizer")`, `reject`, `accept`, `complete`) return `{"ok", "reason", "events": [...]}`; the caller broadcasts those events. `tick()` returns its own events. Nothing is buffered inside the engine. `CrowdSim.tick()` returns the events of the accepts and completions it triggered; broadcast those too. Also: `offers_for(fan_id)`, `preferred_reward_kind(fan)`, `clips`, `people_moved`.
- **Closing rules.** A quest closes `filled` when the last slot is taken; accepted fans may still arrive. `dest_filling` also cancels accepted-but-not-arrived fans. A released slot is not re-offered (the trigger drafts a new quest if the source is still crowded). Accept reserves the reward cost up front, so `spent` never exceeds `budget_cap`.
- **Budgets.** Organizer-funded quests draw on `nightly_budget` (venue rewards count too); sponsor-funded quests are limited by the sponsor's `budget` (reward cost plus fee per visitor or clip). A sponsor with `zone_id: null` funds bars unless it has `funds_kinds`.
- **Sim.** `CrowdSim(world, engine, clock, rng)` and `Scenario(world, clock, rng)` (both in `sim/crowd.py`). Scenario events: `reset`, `surge_main`, `bar_nord_idle`, `set_ends`, `small_set_soon`; `Scenario.frozen = True` holds the background crowd still. Per server tick, call in this order: scenario, taps, crowd, engine.
- **Taps.** `record()` returns the redemption event (amount 0, with `extra_amount`); an extra paid purchase is queued and delivered by the next `tick()`. `TapFeed.extra_revenue` is what `stats()` reports.
- **Stats.** `stats()["extra_revenue"]` is a number, flagged by `extra_revenue_simulated` and the top-level `simulated: true`.
- **ClaudeCliDrafter** is a stub that delegates to `TemplateDrafter`; the constructor is `ClaudeCliDrafter(timeout_s=8.0, fallback=None)`.

## Additions: clip pipeline, artist pack, sponsor receipt

- **festival.json.** Each timetable entry has a fictitious `title` (song name): Neon Tide, Paper Moons, Slow Harbour.
- **`app/clips.py`.** `ClipPipeline(config, edits_dir, mark, tracks_dir=None)` is the real-mode `process_clip` (a callable with `manages_status = True`; the server leaves the "editing" status to it). At most 2 renders run at once; later clips wait with status `received` (the fan sees `checking`). Steps: `match_track` against the timetable's tracks (a match gives set, artist and song; none keeps the phone audio and files the clip under the quest's set, else "Festival moments", id `moments`), `score_clip`, `make_edit` (caption: artist, song, festival from config, "Day 1", a hook from a built-in list), poster JPEG. `build_pack(records, sets, festival)` is the pure function behind the artist pack.
- **Clip record** (memory plus `data/clips.json`, not reloaded on restart): `clip_id, fan_id, fan_name, quest_id, film_type, zone_id, set_id, artist, song, matched, confidence, runner_up_ratio, position_ambiguous (ratio >= 0.97), scores{steadiness,sharpness,audio_energy,motion,score}, edit_path, poster_path, status (received|editing|ready|failed), error, render_s, total_s, created, checking`. Edits and posters are written to `data/edits/<clip_id>.mp4|.jpg`.
- **Routes.** `GET /api/fan/{sid}/edit/{clip_id}` (owner session only), `GET /api/artist/edit/{clip_id}` and `/api/artist/poster/{clip_id}` (organizer token). Edits are served inline with HTTP Range (206). `GET /api/artist/pack` returns `{festival, day, totals{clips_received, edits_ready, fans_filmed, edits_failed, edits_pending}, sets[{set_id, artist, song, stage, time, received, ready, featured[3 clip ids], clips[ranked, max 12]}], rights_note}`. `GET /api/sponsor/{id}` returns the statement (visitors, clips, fees, reward cost, budget used and left, cost per visit, quests), `simulated: true`. `/artist` and `/sponsor/{id}` accept `?k=<organizer token>` once and set the cookie.
- **Payload.** Organizer snapshot gains `sponsors[{id, name}]` (for the links in the demo drawer). Events `clip_received` (adds `fan`) and `edit_ready` (adds `quest_id, artist, song`). Fan `clip.status` is `checking` while the clip waits or is matched, then `editing`, `ready` (with `edit_url`) or `failed`. Offers are ordered: taste copy variant, then the fan's preferred reward kind, then walk time.
- **Server.** `create_app(..., tracks_dir=None)` points the matcher at another folder (tests). Backend hooks used when present: `clip_context(qid)`, `sponsor_receipt(sid)`.

## Additions: edit before approval

- `POST /api/quests/{qid}/approve` takes an optional JSON body `{"slots": int, "tier_index": int, "title": str, "body": str}`; every key is optional and unknown keys are ignored. A wrong type returns 409 `{"ok": false, "reason": "bad_edit"}` and the quest stays a draft. Both backends implement `approve_with(qid, body)`; `ui_state.parse_edits` is the shared validator.
- `QuestEngine.approve(..., edits)` clamps `slots` to the ceiling and `tier_index` to the quest's tiers, and trims `title` and `body` with the drafting limits (40 and 140) after turning control characters and newlines into spaces. Empty strings are ignored. A changed title or body drops `q.variants` so every fan sees the organizer's wording (a narrow audience is kept by pinning `taste_filter` to the old variant tastes). The `quest_approved` event carries `edited: true` when anything changed.
- Organizer screen: each draft card has an Edit button that opens an inline editor (`.cedit`). The editor and the frozen read-only view (`.cview`) are skipped by `reconcile()` while open, so snapshot updates cannot move focus, caret or typed text. If the draft disappears, the editor closes.

## Phone test mode

Off by default. On with `--phone-test` or env `PHONE_TEST=1` (read in `main()` only; `create_app(phone_test_dir=...)` is the switch for tests). `app/phone_metrics.py` appends one JSON line per event to `data/phone_test/events.jsonl`: `t` (server unix time), `kind`, `sid` (first 6 hex of SHA-256 of the session id), `device` (iphone / android / other, from the User-Agent; the User-Agent, IP address and session id are never stored), plus fields. Kinds: `run_start`, `join` (`server_ms`, `ready_ms`), `join_client`, `ws_open` / `ws_close` (`n` = connection count), `visibility`, `push` (`latency_ms`: server send to acked-after-render, server clock), `upload` (`bytes`, `duration_s`, `server_ms`, `soundcheck_track`), `upload_client` (`client_ms`), `edit_ready` / `edit_failed` (`secs`, `matched_track`, `confidence`, `quest_set`, `quest_track`), `edit_play`, `soundcheck_play` / `soundcheck_stop`.

When on, the join and config replies carry `pm: true`; a fan state pushed over the WebSocket with an offer that phone was not sent before carries `probe`. The fan page reports over its WebSocket as `{"type": "pm", "kind": ..., "id": ..., "ago_ms": ...}` (whitelisted, clamped, deduplicated by `id`; resent after reconnects) and acks a probe as `{"kind": "ack", "probe": ..., "shown": bool}`. With the mode off none of this is sent. `/soundcheck` (organizer token) plays the timetable tracks through `/api/soundcheck/audio/{set_id}` (Range) and posts `/api/soundcheck/event`; the track playing at upload time is the expected answer for "right track matched". `scripts/phone_report.py` prints pass/fail per test-plan row for the newest run (`--all` for every run) and exits 0 only if all rows pass; `scripts/phone_test.ps1` runs the tunnel, the server and the report.

## Additions: UGC social quests (social pack)

- **`app/config/social.json`** (the social team edits it): `live_variants` (default 4), `opusclip {send: "none"|"all"}` (default `"none"`; only `"all"` may send fan clips to OpusClip, and only a human sets it, Art. 9.5), `min_score` (default 0.35), `quests[{id, title <=40, body <=140, set_id | zone_id}]`, `templates[{id, name, description, post_text?, params}]` (params as `make_edit`'s template). `app/social/config.load_social(path, festival)` drops a bad entry and lists it in `problems` (shown on `/social`); it never raises. `create_app(..., social_path=None)` / `build_real_backend(..., social_path=None)`: `None` means the shipped file.
- **Social quests in the engine.** `QuestEngine.social_quests` (from social.json). A quest with a `set_id` is drafted while its set runs (to 10 min after its end), a zone-only one from the first tick; once each (`("social", id)` in `_used_sets`). The title and body are the team's, verbatim; no drafter, no taste variants; `film_type "drop_your_clip"`, `drafted_by "social"`, `Quest.social_id` (also in `quest_public` and the organizer quest payload), `reason "Written by the social team"`. A social draft made during the set that is still a draft when the set ends is rejected (`expired`, no key pause) so the automatic after-set quest drafts as before. The organizer card tag reads "Social team".
- **Consent.** The fan ticks "The festival may post my clip" (session only); the page posts `?consent=1`. Clip records gain `consent: true, consent_at`. Records without the field count as no consent.
- **Clip record additions.** `social {eligible, reason}` with reason the first of `no_consent, below_threshold (score < min_score), no_artist (set_id "moments"), needs_check (review == "needs_check")`; `social_excluded` ("Leave out" on `/social`); `variants {template_id: {status queued|rendering|ready|failed|skipped, reason, path, audio, note 0-99, note_source "local"|"opusclip", components, render_s}}`. Variants are written to `edits/<clip_id>/<template_id>.mp4`.
- **Pipeline.** `ClipPipeline(..., social=None, state=None, mark_variant=None, scorer=None, get_clip=None)`. Eligible clip: the first template of `SocialState.render_order()` that renders becomes the fan's edit (inline); the next `live_variants - 1` go to a one-thread priority queue at priority 0, the rest at priority 1 (these wait while new clips are queued or editing). Not eligible, or no templates: today's single edit. `variants_idle()` is true when nothing is queued or rendering. The server's `mark_variant(clip_id, template_id, **fields)` merges and saves.
- **Learning** (`app/social/learning.py`, state in `social_state.json` next to `clips.json`, reloaded at start; a bad file starts empty). `view_score(v) = min(99, 16.5 log10(v+1))`; `prior(t)` = mean note of t's rendered variants (50 if none); `mean(t) = (3 prior + sum view_score) / (3 + n)`. Per clip, among ready variants of enabled templates: `best` = highest mean, `testing` = fewest observations among the others (ties: config order). One observation per (clip, template); saving again replaces it.
- **Scoring** (`app/social/virality.py`). `LocalScorer`: `note = round(99 * clip score * audio_energy(variant, first 2 s))`, shown as "Local estimate". `make_scorer(cfg)` returns it; OpusClip is not wired in (no key).
- **Routes** (all organizer token). `GET /social` (page; `?k=` sets the cookie like `/artist`). `GET /api/social/state` → `{templates[{id, name, description, params, enabled, prior, mean, n, n_sim, posts}], clips[{clip_id, artist, song, fan_label, score, status, eligible, reason, excluded, poster_url, variants[{template_id, template_name, status, reason, note, note_source, recommended, why "best"|"testing"|null, posted, views, sim, url}]}], quests, sim_active, problems, scorer "local"|"opusclip", rendering, festival}` (clips with consent only, newest first; never `sid` or `fan_id`). `POST /api/social/template/{id} {"enabled": bool}`, `POST /api/social/clip/{clip_id} {"excluded": bool}` (404 unknown, 400 wrong type). `POST /api/social/views {clip_id, template_id, posted: bool, views: int 0..1e9 | null}` (400 unless that variant is ready; `posted: false` removes the observation). `GET /api/social/variant/{clip_id}/{template_id}` (mp4, Range). `POST /api/social/simulate` → `{ok, added, favourite}`, `POST /api/social/clear_sim` → `{ok, removed}`. `GET /api/social/pack.zip` → `Day-1.zip` (409 `nothing_to_pack`).
- **Simulated views** (`app/social/sim.py`, demo only, every observation flagged `sim` and shown with a SIM badge and a banner). Each press, clip by clip (oldest first), gives the recommended variants that have no observation yet `views = round(10^(2.5 + 2.5 pref[t] + N(0, 0.15)))`: `pref` 1.0 for a hidden favourite (the first clip's "testing" pick at the first press), otherwise 0..0.3, seed 7. Real observations are never overwritten. "Clear simulated views" removes them and the favourite.
- **Pack** (`app/social/export.py`, `ZIP_STORED`, built on disk in a worker thread): `Day-1/README.txt`, `Day-1/manifest.csv` (utf-8 with BOM; one row per ready variant: `clip_id, fan, consent, set_id, artist, song, template_id, template_name, note, note_source, recommended, why, posted, views, views_source, post_text, file, people_check`), `Day-1/<artist-slug>/<clip_id[:8]>/original<ext>` and `<template_id>.mp4`. Only clips with consent, eligible, not left out, with at least one ready variant.
- **Organizer.** The clip counter gains "N selected for social"; the demo drawer links to `/social`.

## Sites, roles and per-zone thresholds

- **Site.** `python -m app.server --site <name>` or env `SITE` (the flag wins). With neither, the command line starts `beachplease` (the live site), except with `--fake` or `--sensors`; `create_app()` and the tests stay on `default`. `default` is `app/config/festival.json`; `beachplease` is `app/config/festival.beachplease.json` (generated from `sim/src/site_bp_data.js` by `app/config/make_beachplease.py`; a test checks that the committed file equals the generator's output). An unknown name stops the start with the list of valid names. `create_app(..., site=None)` is the same switch for tests; `app.ui_state.SITES` / `resolve_site(name)` map names to files, and `CONFIG_PATH` / `load_config()` still mean the default site. `--fake` always runs the default site (the startup log says so when `--site` is also given). The startup log prints `site: <name> (<festival name>)`.
- **Roles.** Optional config block `"roles": {"main", "deck", "idle_bar", "join"}`. Defaults are today's ids: `main_front`, `side_deck`, `bar_nord`, `main_front`. Read with `World.role(name)` (`World.roles()` for the resolved dict). `main` is the stage whose crowd the surge event pumps, the dispersal-angle film source and the headline stats source; `deck` is the dispersal-angle destination; `idle_bar` is the bar the "bar goes idle" event empties; `join` is where phone fans join. Scenario event names (`surge_main`, `bar_nord_idle`, ...) do not change.
- **Per-zone thresholds.** A zone may carry `"crowded"` and `"cleared"` (fill fractions) that override `thresholds.crowded` / `thresholds.cleared` when that zone is the quest source: trigger, `excess` (people to move), the `source_cleared` close rule and the `crowded` flag in the payload. `World.crowded_at(zone)` / `cleared_at(zone)`. A zone may also carry `"area_m2"`; `World.per_m2(zone)` is occupancy / area rounded to 2 decimals, or null.
- **Snapshot additions.** `roles` (the resolved dict), `map.backdrop` (passed through from the config's `map` when present; absent on the default site: a list of `{kind: "outline"|"building"|"stage"|"bar"|"path", name, poly: [[x, y], ...]}` in map coordinates, drawn behind the zones by the page), and `zones[].per_m2`. `docs/FEED.md` adds the `feed` block and `feed` / `beacon_estimate` payload fields; the config's `feed` block is carried but not yet used by the server.
- **Organizer page.** The "goes idle" demo button is labelled with the idle bar's name (`<name> goes idle`); the default site keeps "Bar Nord goes idle".

## Festival feed (app side)

The wire contract is `docs/FEED.md`; the logic is `app/feed.py` (pure, SimClock-testable), `server.py` only wires `POST /api/feed/frame` and `POST /api/feed/tick` (organizer token; 409 `no_feed` on a site without a `feed` block) and starts the push camera lazily on the first frame (even with `--no-camera`; `feed.camera` or env `CAMERA_CONFIG` picks the calibration file; frames older than `feed.stale_s` mean "no camera"). Additions: `Fan.kind == "beacon"` and `Fan.party`; `World.place(fan, zone|None)` (moves a fan between zone buckets without touching `delta`; `zone_id == ""` is "on the field"), `add_beacon_fan`, `remove_fan`, `beacon_counts`, `feed_live`/`set_feed_live` (the engine offers only beacon fans while live, only the app's own sim fans otherwise; phones always), `Scenario.value(zone)`; the engine offers to beacon fans party by party and passes an `inputs` block (per zone: per_m2, fill, camera, beacon, taps_per_min, source) in the drafter's `options`; `FeedTapFeed` (feed bars read taps, rate and idle from received payments; `feed.idle_gap_s`, default 120 simulated seconds). **Occupancy rule:** while the feed is live a zone in `feed.zone_map` reads exactly what is measured (camera count, or the wristband count where no camera drives it): `base = measured - delta` each loop tick, so quest moves are not added on top and the sum of deltas stays zero; when the feed goes stale the bases return to the scenario's values. Snapshot: `feed` block, `zones[].beacon_estimate`, `taps[].source` may be `"feed"`.



## Organizer asks for a quest (click an area)

`POST /api/zones/{zone_id}/quest` (organizer token; 401 without it). Optional JSON body `{"mode": "disperse" | "attract"}`; without a mode the zone's `suggest` decides. `suggest` (in every organizer-snapshot zone, `--fake` too) is "disperse" when the zone's fill is at or above half of its own crowded line (`World.crowded_at`), else "attract". Reply, like approve: 200 `{"ok": true, "quest_id": "q7", "mode": "attract"}`, or 409 `{"ok": false, "reason": "<one plain sentence for the organizer>"}`; then the state is broadcast. Refusals: "That area is not on the map.", "Ask either to disperse the crowd or to bring a crowd.", "A quest for this area is already waiting or running.", "Nobody is in <zone> right now, so there is nobody to move out.", "No quiet place near <zone> has room for these people right now.", "<zone> is already too full to bring more people in.", "Nobody is within a N minute walk of <zone> to invite.", "No busy place near <zone> can send people there right now (...)", "The drafter could not write a quest for this area. Try again in a moment."

`QuestEngine.draft_for(zone_id, mode=None)` returns the same dict plus `events` (the `quest_drafted` event). The draft is made by the engine's own drafter (template, or the language model with `--llm`) through `_draft`, lands in the drafts list and waits for approval like any draft (autopilot may approve it under its usual rules); once active it is offered like any quest (beacon fans party by party on a feed site).

- **disperse**: the zone is the source. Destinations come from the go menu ("go", proof "tap"); with an empty menu the main-role zone falls back to the "dispersal_angle" film draft. Slots: the crowded trigger's excess when the zone is at or above its crowded line, else 10% of the people there (at least 10, at most everyone).
- **attract**: the zone is the destination. The source is the fullest other non-gate zone with at least 5 people within `max_walk_min` that has no open quest of the same kind and for which the destination option exists. A zone with terminals of kind bar, food or sponsor gets a "go"/"tap" quest with every funding option; any other zone gets a "film_the_festival"/"clip" quest. Slots: 10% of the source's people, at least 5, clamped by the destination's ceiling like every draft (`dest_limit`, sponsor budget). Unlike the automatic go menu it does not require the destination to be under `dest_available`: the organizer chose it; `dest_limit` still holds.
- A manual request ignores the automatic cool-down after a close or reject (`KEY_GAP_S`, `REJECT_BLOCK_S`) but never duplicates an open quest: a second request is refused while any open quest takes people out of the zone (disperse) or toward it (attract) or holds the same source/kind/film type key.
- A manual quest is never closed or rejected as `source_cleared` (the area may never have been crowded). All other closing rules and the checker's invariants apply unchanged.
- A late language-model rewrite of a manual "attract" draft may change the funding but not the destination.
