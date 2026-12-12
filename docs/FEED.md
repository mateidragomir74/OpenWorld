# Festival feed: the 3D simulator as the festival

Wire contract between the simulator page (`sim/`, opened at `/sim/?site=beachplease&feed=1`) and the app. In feed mode the
simulator plays the festival: it sends what a real site would give the organizer's computer (camera frames, wristband
payments, wristband beacon sightings) and the app sends back who was offered which quest. Everything is simulated and every
payload says so. All routes need the organizer cookie/token, like `/sim/` itself. With no feed arriving the app behaves
exactly as without this file.

Only on a site whose config has a `feed` block (`app/config/festival.beachplease.json`). The default site ignores all of it.

## Site config: `feed` block

```json
"feed": {
  "zone_map": {"front": "main_front", "back": "main_back", "bar1": "bar_vip", "bar2": "bar_12"},
  "receivers": {"R_front": "main_front", "R_back": "main_back", "R_bar1": "bar_vip", "R_bar2": "bar_12", "R_field": null},
  "terminal_map": {"B1-1": "V1", "B1-2": "V2", "B1-3": "V3", "B2-1": "T1", "B2-2": "T2", "B2-3": "T3"},
  "camera": "app/config/camera.beachplease.json",
  "stale_s": 6,
  "idle_gap_s": 120,
  "calm":  {"front": 900,  "back": 1100, "rush": 1.0, "transferTime": 6},
  "surge": {"front": 1800, "back": 600,  "rush": 1.6, "transferTime": 2}
}
```

`idle_gap_s` (optional, simulated seconds, default 120): a fed bar with no payment for this long is idle. `calm` / `surge`:
crowd settings the app sends to the simulator (see `commands`): `calm` when a page connects and on the Reset demo button,
`surge` on "Surge at main stage" (while the feed is live the app's own surge has no effect on measured zones: the
measurement wins, so the simulator's crowd has to move).

`zone_map`: simulator zone -> app zone. App zones not in it (the Arena section) are never sensor-driven: they keep the
app's own simulated background and the SIM chip; a quest towards one makes the 3D people walk to the simulator's `side`.

## Feed camera

One fixed camera, never the view the person is orbiting: site `beachplease`, preset `mast`, weather `clear`, 1920x1080,
rendered in its own pass (like the id pass) with the quest highlight hidden. `camera.beachplease.json` (areas `front` and
`back`, head-blob calibration) is made for exactly this camera.

## Hidden, minimised or covered window

The page keeps feeding when its window is not visible. In feed mode (`?feed=1` only) `sim/src/main.js` starts a tiny Web Worker
(Blob URL) that posts a message every ~66 ms; worker timers are not clamped in background tabs, page timers are (1 s, and after about
5 minutes hidden 1 per minute). When `document.hidden` or `requestAnimationFrame` has been silent for 250 ms the worker message
runs the same step: the crowd advances in real time (same `dt` clamp as the rAF loop, 0.1 s), a render happens about 8 times a second
(the feed camera pass included) and `feed.js` encodes the JPEG with the synchronous `toDataURL` (`toBlob` callbacks can stall in a
hidden tab). While rAF runs, rAF does everything and the worker only drives the frame-due flag and the 1 s tick, so nothing runs twice.
The page also holds a Web Lock, which keeps Chrome and Edge from freezing it. Measured (headless Edge, `document.hidden` true, 6 min):
frames about 2 per second, one tick per second, crowd at 30 steps per second, surge makes the pen read crowded.

Still not covered: the browser discarding the tab (Edge "sleeping tabs", memory saver), a frozen tab (not seen with the Web Lock, but
only tested headless), the operating system suspending the whole browser (laptop sleep, battery saver that throttles workers), and a
minimised window on a machine whose GPU stops drawing to a hidden WebGL canvas. If the organizer sees "No camera feed" with the
simulator window hidden, bring the window back.

## Simulator -> app

### `POST /api/feed/frame`  (body: JPEG bytes, `Content-Type: image/jpeg`, at most 2 MB, about 2 per second)
The latest feed-camera frame. The app's `ZoneCounter` counts it (started on the first frame, also with `--no-camera`).
Reply `{"ok": true}`; 409 `no_feed` (site has no feed block), 503 `no_camera` (e.g. calibration file missing), 422
`bad_frame`, 413, 415. The page sends frames only while its ticks are accepted.

### `POST /api/feed/tick`  (JSON, once per second)

```json
{
  "session": "f3a9c1",            // random per page load; a new session resets the app's feed state
  "seq": 17, "t": 42.0,           // simulator seconds since page load
  "site": "beachplease",
  "simulated": true,
  "payments": [{"terminal": "B1-2", "bar": "bar1", "amount": 24, "pid": 1812}],     // since the last tick
  "beacons":  [[1812, "R_bar1", -61, 207], [44, "R_front", -70, 12]],                // [pid, receiver, rssi_dbm, party]
  "accept":   [{"quest": "q7", "party": 207, "pids": [1812, 1813]}],                 // a party says yes (all or nothing)
  "arrived":  [{"quest": "q7", "pid": 1812}],                                        // reached the destination
  "gone":     [{"quest": "q7", "pid": 1813}]                                         // gave up / no-show
}
```

- `pid`: the simulator's stable person id (`uid`). `party`: group of friends, 1 to 5 people, fixed per person.
  Visitors and stewards have wristbands; the performers on stage are not reported.
- One festival at a time: while one `session` is live, a tick with another `session` is refused with 409 `feed_busy`;
  it is accepted once the first page has been quiet for `stale_s`.
- `beacons`: every wristband is heard by the nearest fixed receiver. Each person is reported about every 5 s (a rotating
  slice per tick), with RSSI noise and about 5% missed sightings. `R_field` = on the field outside every mapped area.
- At most 2,000 beacon rows, 200 payments and 500 quest rows per tick; larger bodies are refused (413).

Reply:

```json
{
  "ok": true, "seq": 17,
  "offers":   [{"quest": "q7", "from": "back", "to": "bar1", "title": "Skip the queue at the VIP bar", "pids": [1812, 1813, 2001]}],
  "accepted": [{"quest": "q7", "pids": [1812, 1813]}],     // answers to this tick's `accept`: these people may walk
  "refused":  [{"quest": "q7", "pids": [2001], "reason": "full"}],
  "closed":   ["q5"],                                      // quests that ended: everyone still deciding stands down
  "commands": [{"name": "surge", "set": {"front": 1800, "back": 600, "rush": 1.6, "transferTime": 2}}]   // crowd settings, sent once
}
```

- `offers[].pids` are new offers since the last reply (never repeated). `from`/`to` are simulator zones (`side` for an
  unmapped app zone). A party is always offered whole.
- The simulator decides who says yes (party by party, by its own chance: reward, walk, taste); the app's engine keeps
  every guardrail (slots, budget, destination limit) and answers `accepted` / `refused`.
- `arrived` completes the quest for that person (proof: a wristband tap at the destination's terminal, or a clip).

## What the app does with it

- **Camera**: `front` / `back` counts drive `main_front` / `main_back` headcounts (chip CAM). While the feed is live a
  sensor-driven zone's occupancy is the measured number (quest moves are not added on top: the camera already sees them).
- **Payments**: taps per simulated minute and the idle flag of `bar_vip` / `bar_12` come from the feed (`source: "feed"`).
- **Beacons**: people per area by beacon (shown next to the camera number), each person's current area, and their party.
  Offers go to the people the beacons place in the source area, party by party.
- **Fans**: in feed mode the simulated fans are the simulator's people (`Fan.kind == "beacon"`, id `b<pid>`); the app's own
  `CrowdSim` does not answer for them.
- **Stale feed**: no tick for `stale_s` seconds -> the feed is off: zones fall back to the app's own simulation and the
  organizer screen says the festival simulation is not connected.

## Organizer snapshot additions

```
feed    {available: false, simulated: true}                       // site has no feed block
        | {available: true, live: bool, simulated: true, session, age_s, people: int (wristbands seen),
           areas: [{zone_id, name, camera: int|null, beacon: int|null, per_m2: float|null, crowded: bool}],
           bars:  [{zone_id, name, taps_per_min: float, idle: bool, source: "feed"|"simulated"}]}
zones[] gain  per_m2: float|null (people per square metre; zones with `area_m2` in the config),
              beacon_estimate: int|null (null outside `zone_map` and while the feed is not live)
map gains     ground: {src, x, y, width, height} (the site's flat ground plan under the map; Beach, Please! only)
```
