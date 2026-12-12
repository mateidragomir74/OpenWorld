# Crowd simulator (first slice)

Real-time festival crowd for benchmarking the people counter. three.js, no build step, no CDN at run time (three r187 is in `vendor/`, with its LICENSE).

## Run

    .venv/Scripts/python.exe sim/serve.py --port 8780        # then open http://127.0.0.1:8780/index.html

Or the preview config "crowd-sim" in `.claude/launch.json`. Needs a browser with WebGL2 (checked on Edge, RTX 4050, ANGLE/D3D11).
The canvas is a fixed 1920x1080 at pixel ratio 1 (`?w=&h=` to change), scaled to fit.

## Controls (right panel)

Every control is also a URL query key and a `sim.set({...})` key.

- Crowd: `front` 0-900, `back` 0-900, `total` (on site, 0-4000), `barFill`, `clump`, `energy`, `rush` (walking-speed factor for people sent to another zone), `transferTime`, `share`, `speed`, `paused`, `seed`. Buttons: "Surge to the front", "Disperse to the bar" (move `share` of the people over about 15 s).
- Placement: `camPreset` mast (22 m, 35 deg down, 24 mm, default, same as the Blender camera at (0,-50,22)) / low (8 m) / drone (40 m), `camMode` fixed or free (drag orbit, right-drag pan, wheel zoom), `camH` 5-40, `camDist`, `camPitch`, `lens`, `penW`, `penD`.
- Weather and light: `weather` clear, overcast, haze, fog, rain, dusk, night; `sunEl`, `sunAz`, `cloud`, `haze`, `fog`, `rain`, `wind`, `stageLights`.
- Camera effects: `exposure`, `grain`, `soft`, `vignette`, `bloom`, `ao`, `quality` (full / fast).
- "Copy scenario" copies the JSON of all current settings; paste it into `sim.set()`.
- `?manual=1` stops the live loop so you drive time with `sim.step(n)` (deterministic capture).

The read-out (top-left, outside the frame) shows fps, true per-zone counts (feet inside the zone polygon) and people per m2. The only text in the rendered pixels is "Simulated crowd (computer-generated)", bottom-left, always on.

## window.sim

- `set(params)`, `get()`: settings in and out (`set` also accepts a whole `scenario()` object; `get()` shows requested values at once). Crowd changes apply at the next step boundary.
- `step(n)`: n fixed steps of 1/30 s, then render.
- `truth()`: per zone `{name, count, area, per_m2}`; per person `id, zone` (by feet in polygon), `assigned`, `x, y` (m), `state` stand/walk/sit, `role`, `height`, `feet{u,v}`, `head{u,v}` (image space 0..1, v down, current camera), `in_frame`.
- `zones()`: ground polygons in metres (`polygon_m`) and image-space projections (`image`).
- Also: `surge(share)`, `disperse(share)`, `capture()`, `bench(seconds)`, `render()`, `scenario()`.
- `quest({from, to, offered, appeal, decide_s, noShow, slots, name})`, `quests()`: offer a quest to people in one zone (zones: side, front, back, bar1, bar2). Details below.

## Quests (`crowd.quest`)

An offer goes to `offered` visitors (default 100) standing in zone `from`, picked at random; stewards, performers and people already walking are never offered. Each decides on their own after a delay (1 s plus an exponential wait with mean `decide_s`, default 20 s), with chance `appeal` (default 0.5) x taste (fixed per person, 0.5 to 1.5) x walk (1 next to the destination, down to 0.4 at 75 m or more), at most 0.95. With the defaults about a third say yes. Of those who say yes, a share `noShow` (default 0.1) never go. The rest walk to `to`: into the front pen, back area or sides they stay; at a bar they join the back of the queue, are served like anyone else and then go to the sides. `slots` caps how many can say yes; a bar quest also turns people away (`full`) once the queue's slots are taken.

The people a quest moves are added to the zone targets (source -1, destination +1), so the dispatcher keeps them where they went and the total on site does not change. Decisions use the quest's own random stream: a run without quests is unchanged, and the same seed with the same quests gives the same crowd. `quests()` reports per quest: offered, accepted, pending, declined, walking, arrived, served, noshow, full, closed, gone. `truth()` gives each person's `quest` ({id, state} or null). The panel's "Quest: free drink at bar 1" button offers back area to bar 1 to 120 people; the read-out shows the last two quests. In a scenario timeline: `{"t": 10, "action": "quest", "from": "back", "to": "bar1", "offered": 120}`. Checks: `node sim/tools/test_quest.mjs`. Example capture: `evidence/quest_back_to_bar1.jpg`.

**Linked to the app** (`src/applink.js`). The app serves this page at `/sim/` to organizers (link "3D crowd" in the organizer header; only `index.html`, `src/*.js` and `vendor/**.js` are served). There the page reads the organizer snapshot every 1.5 s. A quest the organizer approves becomes an external 3D quest: offered to 3 times its slots divided by 6.5 (app people per 3D person, as `people_scale` in `app/config/sensors.json`; `?scale=` changes it), in the mapped source zone. The app's quest engine decides how many say yes; every rise in its `accepted` makes that many more 3D people go (`crowd.questAccept`), picked by their own chance, so people near the destination who like offers go first. When the quest closes, the rest say no (`crowd.questClose`). Zones: main_front > front, main_back > back, bar_sud > bar1, bar_nord > bar2, every other app zone > the sides (off this camera); a quest whose both ends map to the sides is not shown. Only counts are mirrored, not timing (the app runs 10 times faster). The 3D count only goes up: when the app releases no-shows its `accepted` drops, but people already walking are not called back. Bar Nord (bar 2) is mostly outside the mast camera; the drone preset shows it. Example: `evidence/quest_linked_bar_nord.jpg` (app 177 accepted at the peak, 3D 27).

## What is simulated

- Agents (SoA arrays, up to 4800) with position, goal and mode; 0.5 m uniform grid for neighbour separation; barriers, stage, tents and bars are hard obstacles; routing through a gate/waypoint graph. The pen and the back area can only be entered through the gates.
- Zones with target counts (side, front pen, back area, two bar queues with slots). A dispatcher moves people from the zone with the largest excess to the one with the largest deficit until targets are met.
- Uneven density: denser toward the stage, clumps, gaps, sitting groups at the back.
- Seeded (mulberry32) and fixed step 1/30 s: same seed plus same control history gives identical `truth()`.
- Total includes 8 stewards (hi-vis) and 6 performers on stage.
- Rendering: instanced people (8 body variants, 1.55-1.95 m), CPU-posed bones in a data texture, walk cycle with distance-driven stride and leg IK, sway, arms up, sitting. Sun and sky, 4096 shadow map, depth AO, bloom, AgX, MSAA, grain, softness, vignette.

## Sites: the default one and Beach, Please! 2026 (`?site=beachplease`)

The page opens on the small default site (one stage, two bars), the one every benchmark and saved run uses. `?site=beachplease`
(or the Site select in the panel) loads the real Beach, Please! 2026 ground at NIBIRU, Costinesti, at true scale (about 540 x 420 m):
`http://127.0.0.1:8780/index.html?site=beachplease&camPreset=aerial`. The default site is unchanged, bit for bit
(`node sim/tools/site_baseline.mjs --check sim/tools/site_baseline.json`).

- **Where the layout comes from.** Every footprint (217 buildings, stalls, stages, bars), lawn, path, plaza and tree (346) is the
  organiser's own geometry, published with real coordinates in the interactive map at https://nibiru.net/harta. It is the layout as
  published after the festival. What stood on the big west lawn during the festival is not in it, so the main stage with its catwalk
  and LED wings and the VIP building with its two bars are measured on the festival's 2026 map
  (https://www.infomusic.ro/2026/07/beach-please-2026-program-scene-ore/) and placed by fitting that map to the official geometry on
  ten landmarks (0.325 m per map pixel; 3 to 7 m off around the main field, up to 18 m at the far east end, because the map is a drawing).
  The simulator's axes follow the resort's building grid (the 11 rectangular buildings measured, among them the arena stage, BAR 12 and the stand-up arena, sit within 0.5 degrees of one direction), so the
  main stage is square to the NIBIRU Arena stage and the buildings, as the festival map draws it. The drawing as a whole is turned 6.1 degrees
  against that grid, so positions come from the landmark fit and directions from the grid; the VIP block is kept square to the grid at its fitted place.
  `sim/tools/bp_layout.py` does all of it and writes `src/site_bp_data.js`, `assets/bp_ground.png` (the ground plan, used as the ground
  texture) and `evidence/bp_plan.png`. Scale check against things of known size: the two padel courts come out 20.8 x 10.6 and
  21.3 x 10.3 m (standard 20 x 10) and the basketball court 26.9 x 14.7 m (28 x 15). The main stage, catwalk, wings and VIP block are measured off
  the festival drawing, not surveyed; the stage heights (deck 2.6 m, LED wall 20 m, roof 24 m) are estimates. It needs the geometry file in `data/` (git-ignored: it is the organiser's data and holds the
  stands' brand names). By default stalls get no names in the module; `bp_layout.py --names` keeps them and labels every stall.
- **Bars.** The 15 numbered bars of the official map (BAR 01 to 16, there is no 04) at their real footprints, 17 sponsor drinks stands
  drawn in the bar colour, and 5 bars that only the festival map shows (the two VIP bars and three icons with no official stand within 30 m),
  kept at their map positions. `bp_layout.py` prints which icon of the festival map is which official bar. Five official bars
  (BAR 01, 02, 06, 07, 10) have no drinks icon on the festival map: `festival_map: false` in `BP.bars`, they may not have been open.
- **What the crowd does there.** The model holds 4,800 people and the real field held tens of thousands, so the live zones are a
  front pen around the catwalk (40 x 46 m by default) and a block behind it, not the whole field. The two live queues are VIP
  bar 1 (bar1) and BAR 12, the 57 m bar on the east edge of the field (bar2). People arrive from the roundabout north of the field.
  Limits here: front 2,400, back 2,000. `bench/scenarios/beachplease_evening.json` is a 10 minute run; the headless runner takes
  `"site": "beachplease"` in a scenario or `--set site=beachplease`, and GPS fixes then use the site's real origin
  (43.963847 N, 28.641158 E, stage facing north-north-east).
- **Views.** Camera presets `mast`, `low`, `drone` (as on the default site, scaled), `plan` (straight down, drawn like the map),
  `aerial` and `site` (the whole ground, from the south-west and from the north). `camYaw` turns the fixed camera. `labels=1` shows
  the stage, zone and bar names, with the festival map's own legend letters (A to D stages, Q, R, S music spots; its other letters
  have no published key) (on by default in the interactive page, off with `manual=1`, so captured frames carry no text).
- **Not modelled.** Queues at the other bars, people anywhere but the main field, the crowd at the three other stages, the look of
  the stage beyond its shape. The app's linked view (`/sim/`) serves only scripts, so it stays on the default site.
- Captures: `evidence/bp_plan.png` (2D plan with names), `evidence/bp_plan_view.jpg`, `bp_aerial.jpg`, `bp_mast.jpg`, `bp_stage_close.jpg`,
  `bp_bar_west.jpg`, `bp_bar_east.jpg`, `bp_night.jpg`; re-shoot with `node sim/tools/shot_bp.mjs`.

## Capture, evaluation and the benchmark (`bench/`)

Needs the project venv (`websockets`, `opencv`, `scipy`, `matplotlib`; plus `ultralytics` and model weights only for the detector baseline, which the app no longer installs), Edge with a GPU and `ffmpeg` on the PATH. All large output goes to `data/sim/<run>/` (git-ignored). Every script starts its own server (first free port from 8790) and headless Edge and stops both by PID.

- **Capture** `python sim/bench/capture.py <scenario.json> --run <name> [--width 3840 --height 2160] [--fps 10] [--check-determinism]`. The page (`?manual=1`) plays the scenario at 30 simulation steps per second and for every captured frame POSTs the canvas as JPEG (quality 0.92) and the truth to `serve.py` (`POST /post/<begin|frame|truth|file|end>?run=...`). Writes `frames/NNNNN.jpg`, `truth.csv` (frame, time_s, step, total_on_site, then per zone front/back/bar1/bar2: count, visible, per_m2), `people.jsonl` (per frame, per person: id, zone, feet and head in 0..1 image coordinates, visible_px, head_visible, x, y in metres, state, role, in_frame), `areas.json` (zone ground polygons in the image, the same lifted to 0.9 m ("body") and 1.65 m ("head"), the world polygons, and ground-plane sample points `homography_points_xy_uv` (x, y metres, u, v) from which the image-to-ground homography is fitted with `cv2.findHomography`), `scenario.json` (exactly what was played) and `video.mp4` (h264, yuv420p, 8 Mbps at 1080p, 24 Mbps at 4K, at the capture rate). The label is in every frame (it is in the canvas pixels).
- **Scenario file**: `{"seed": 7, "duration_s": 45, "capture_fps": 10, "steps_per_second": 30, "initial": {any sim.set keys, e.g. "front": 224, "back": 606, "total": 1300, "weather": "clear", "camPreset": "mast"}, "timeline": [{"t": 10, "set": {"front": 560, "back": 472}}, {"t": 15, "action": "surge", "share": 0.6}, {"t": 35, "action": "disperse", "share": 0.25}]}`. Frame k shows simulation time k / capture_fps; an event with time t applies after the first captured frame at or after t. `bench/scen.py` builds the standard 45 s timeline.
- **Random single frames**: `python sim/bench/capture.py --random N --seed S` draws N scenes (front and back 0..900, clumpiness, energy, camera height 6-40 m with pitch and lens, pen size, weather, sun, camera effects), settles 60 steps and saves one frame, truth and people per scene in `data/sim/random_S/` with `scenes.json` (the parameters).
- **Visibility truth**: `truth()` renders an id pass (each person a unique flat colour, depth-tested against the world, at the capture resolution) and reports per person `visible_px`, `head_px`, `head_visible` (head_px >= 3) and per zone `visible` (people with the head visible) and `visible_body`. Rain, sky and light beams are not occluders. Hidden-behind-tent people count in `count` but not in `visible`.
- **Evaluate** `python sim/bench/evaluate.py <run>`: samples about 3 frames a second and runs the estimators (plug-ins, see the docstring): `detector` (the YOLO detector the app used before 12 Dec, now in `sim/bench/detector_baseline.py`, with the app's `count_in_areas` and `Smoother` and the settings camera.json had then; scale fitted on the calm phase only) and `headblob` (`spikes/6-dense-measure/dense.py`, mapped through 4 labelled frames of the same run). Writes `results.json`, `series_<estimator>.csv/png` into the run folder.
- **Matrix** `python sim/bench/matrix.py [--resume] [--only a,b] [--no-4k]`: 12 runs (7 weathers at the mast camera, low and drone cameras, packed density 1.5 and 4.0 per m2, one run at 4K), then `bench/RESULTS.md`, `bench/evidence/matrix.png` and per-run plots and frames. Results and what they mean are in `bench/RESULTS.md`.
- `bench/overlay.py <run> <frame> <out.jpg>` draws the truth feet/head points and both polygons on a captured frame.

## Payments and app GPS (headless, `tools/headless.mjs`, `src/sensors.js`)

The same crowd model, run in Node without rendering (about 60 times faster than real time: 11 simulated minutes in about 10 s), with two simulated sensors observing it. For the same scenario the crowd is identical to the browser capture's: `--check-truth <capture>/truth.csv` compares every frame (checked on `res_4k`, `4k_w_dusk`, `w_night` and a phased test run: every frame identical).

- **Payments**: a person at the front of a bar queue who has been served pays once, by wristband, at one of that bar's terminals (`payments.csv`: t, payment_id, wristband_id, terminal_id, bar, amount, currency). People who leave a queue from the back are not served and do not pay. Each bar has one serving point; service takes `serviceMin` to `serviceMax` seconds (default 6 to 14). Per-bar queue targets `barFill1` / `barFill2` (-1 follows `barFill`) let a scenario close one bar.
- **App GPS**: a share of visitors have the app with location on (`app_share` x `location_share`, decided per person id, so a bigger share keeps the same phones and adds more). Each phone reports every `interval_s` (with jitter) a position with an error that drifts slowly (AR(1), `correlation_s`) and grows with crowd density (`accuracy_m.open` to `accuracy_m.dense` at `dense_at_per_m2`), rare far outliers, a reported accuracy that is itself noisy, and phones that drop out for good (`dropout_per_min`). `gps.csv` holds only what the app server would receive (t, device_id, lat, lon, accuracy_m); `gps_truth.csv` has the true positions for scoring. Stewards and performers carry no app.
- Sensors draw from their own random streams: turning them on or changing their settings never changes the crowd.
- Every sensor number is an assumption (app share, accuracy, interval, service time, amounts), not festival data. They are settings in the scenario's `sensors` block (defaults in `src/sensors.js`).

**Scenarios with configurable durations** (`bench/scenarios/*.json`, also accepted by `capture.py`): `phases: [{name, duration_s}, ...]` replaces `duration_s`; timeline events can be placed in a phase (`{"phase": "hold", "at_s": 30}` or `"at": 0.5` as a share of the phase), so changing a phase's length moves its events. `standard_45s.json` is the camera benchmark's timeline (same crowd as `res_4k` with `--set initial.legacyRules=1`); `evening.json` is 11 minutes: calm, surge, packed hold, dispersal, bar 2 closed, bar 2 open.

    node sim/tools/headless.mjs sim/bench/scenarios/evening.json --out data/sim/evening [--phase hold=600] [--scale 2] [--set sensors.gps.app_share=0.5] [--set initial.serviceMax=70]

Writes `truth_zones.csv` (true counts per zone, bar queue length, served and paid totals, phones reporting, one row per simulated second), `payments.csv`, `gps.csv`, `gps_truth.csv`, `zones_m.json` (zone polygons in metres and the lat/lon origin), `scenario.json`, `scenario_resolved.json`, `run.json`.

**Bar queue rules changed on 12 Dec.** Long payment runs showed bars that stopped serving for up to 5 minutes while 10 to 50 people waited. Three causes, all in `src/crowd.js`: a newcomer could take the free front slot and walk across the site while the whole queue waited for them; a person moved up the line while still walking kept a route to their old slot and could walk into a pen barrier; and someone stuck against a barrier never re-planned. Now newcomers join behind the last person, the line moves up in the same step a person is served, a walker whose straight way is blocked gets a new route, and anyone who has not moved for 2 s against a barrier re-plans. A test checks that no bar is silent for more than 40 s while people queue (`tests/test_headless.py`). The crowd therefore differs a little from captures made before 12 Dec (front pen up to 10 people, bars up to 4); `--set initial.legacyRules=1` reproduces those exactly (checked frame by frame on `res_4k`, `4k_w_dusk`, `w_night`).

**Configurable benchmarks** (`bench/benchmarks/*.json`): estimator settings plus a list of bars (sensor, metric, zone(s), phases, `min` or `max`). `organizer.json` holds what the organizer screen needs; `strict.json` tighter bars. Scoring, metric definitions and the matrix: `bench/sensors.py`; results: `bench/SENSORS.md`.

**Results (12 Dec, `bench/SENSORS.md`, plots `bench/evidence/sensors_*.png`).** Payments: on the 11-minute evening an emptied bar is flagged idle 33 s after its queue empties, with no false idle flag in the three runs with normal service (standard, `--phase hold=600`, seed 3); it fails when service is slow (`serviceMin` 20, `serviceMax` 70 gives 155 s of false idle, because a slow bar and an empty bar look the same in payments), and a rate rule instead of the gap rule is 99 s late. Strict bars: 3 s of false idle at 617 to 619 s, when bar 2 reopens (the flag clears only at the first sale, 18 s after the queue forms, and the grace is 15 s). App GPS at the assumed phone accuracy (5 m in the open, 15 m in a packed crowd) cannot read the 16 by 13 m front pen with either estimator tried (point and soft assignment): the pen is read about 70% low, the fuller area is named right only 19% of the time and the crowded flag never comes; fewer or more phones (10% or 50% app share instead of 30%), a shorter window or soft assignment do not change that. At 3 m everywhere it passes 6 of 7 organizer bars, at 0.5 m (a control that checks the scoring) 7 of 7, and every GPS bar of the strict file. The back area (640 m2) is read within 12 to 19%. Durations and bar files change verdicts with no code change: the 45 s camera timeline has 3 to 5 sales per bar and no idle spell, so it cannot judge payments; the strict bars flip the back-area and false-idle verdicts.

## Evidence

`evidence/`: default packed (560/470), calm (224/606), weather presets, low and drone cameras, free-orbit close-up, `real_vs_blender_vs_sim.jpg`, `truth_overlay.jpg`, walk cycle and surge sequences. Scripts in `tools/` (`capture_all.mjs`, `check_all.mjs`, `fps.mjs`, `foot_slide.mjs`, `test_crowd.mjs`, `walk_seq.mjs`); they start and stop their own server and Edge by PID.

## Known limits (what still reads as fake)

- Bodies are simple: no faces, no hands, plain clothes without texture; arms-up and sway are the same loop for everyone.
- Facing: most people look at the stage (within about 35 degrees), about a third stand in groups of 2 to 5 facing each other, walkers face their direction of travel. The real clip also has phones, children, people carried and sitting rows, which are not modelled.
- The sun is warmer and the sand more uniform than the real clip; sea and far trees are crude; the LED screen is a pastel pattern.
- Feet are planted on steady walks (stance drift 0-3 mm), but about 5-7 cm of slide remains on some strides while turning or changing speed; no ankle roll.
- `truth()` lists everyone on site, including people hidden behind tents; `in_frame` means inside the image, not visible.
- "Surge to the front" is walking-limited: 90% of the move by about 16 s, complete by about 22 s (pen counts end within 2 of the target because of people on the boundary).
- Night: the LED screen blows out and the pool of light under the pen reads flat.
- "Fast" quality changes nothing measurable: rendering is CPU bound (pose and texture upload), not GPU bound.
- Bars are serpentine queues of 56 and 45 people; "Disperse to the bar" fills them and sends the rest to the sides. Bar 2's queue (south of the second counter) is mostly outside the mast camera frame.
- Large pen sizes with 900 people overlap people. Rain is streaks only, no splashes or wet reflections.
- Not built: posting frames to the server, wind other than bunting.

## Benchmark results and evidence

`bench/RESULTS.md` has the tables (12 runs, both estimators, the Blender cross-check at 1080p and 4K, timings). Heat map: `bench/evidence/matrix.png`. Per-run plots and one frame per run: `bench/evidence/`. Before/after of the realism fixes: `evidence/A_before_after_default.jpg`. Truth overlays: `evidence/truth_overlay_capture_1080p.jpg` and `_4k.jpg`. The standard surge uses `rush` 1.6 and `transferTime` 2 so the pen fills inside 10 s (at rush 1 it takes about 20 s, limited by walking from the back area).
