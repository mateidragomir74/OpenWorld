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

## What is simulated

- Agents (SoA arrays, up to 4800) with position, goal and mode; 0.5 m uniform grid for neighbour separation; barriers, stage, tents and bars are hard obstacles; routing through a gate/waypoint graph. The pen and the back area can only be entered through the gates.
- Zones with target counts (side, front pen, back area, two bar queues with slots). A dispatcher moves people from the zone with the largest excess to the one with the largest deficit until targets are met.
- Uneven density: denser toward the stage, clumps, gaps, sitting groups at the back.
- Seeded (mulberry32) and fixed step 1/30 s: same seed plus same control history gives identical `truth()`.
- Total includes 8 stewards (hi-vis) and 6 performers on stage.
- Rendering: instanced people (8 body variants, 1.55-1.95 m), CPU-posed bones in a data texture, walk cycle with distance-driven stride and leg IK, sway, arms up, sitting. Sun and sky, 4096 shadow map, depth AO, bloom, AgX, MSAA, grain, softness, vignette.

## Capture, evaluation and the benchmark (`bench/`)

Needs the project venv (`websockets`, `opencv`, `scipy`, `matplotlib`, `torch`, `ultralytics`), Edge with a GPU and `ffmpeg` on the PATH. All large output goes to `data/sim/<run>/` (git-ignored). Every script starts its own server (first free port from 8790) and headless Edge and stops both by PID.

- **Capture** `python sim/bench/capture.py <scenario.json> --run <name> [--width 3840 --height 2160] [--fps 10] [--check-determinism]`. The page (`?manual=1`) plays the scenario at 30 simulation steps per second and for every captured frame POSTs the canvas as JPEG (quality 0.92) and the truth to `serve.py` (`POST /post/<begin|frame|truth|file|end>?run=...`). Writes `frames/NNNNN.jpg`, `truth.csv` (frame, time_s, step, total_on_site, then per zone front/back/bar1/bar2: count, visible, per_m2), `people.jsonl` (per frame, per person: id, zone, feet and head in 0..1 image coordinates, visible_px, head_visible, x, y in metres, state, role, in_frame), `areas.json` (zone ground polygons in the image, the same lifted to 0.9 m ("body") and 1.65 m ("head"), the world polygons, and ground-plane sample points `homography_points_xy_uv` (x, y metres, u, v) from which the image-to-ground homography is fitted with `cv2.findHomography`), `scenario.json` (exactly what was played) and `video.mp4` (h264, yuv420p, 8 Mbps at 1080p, 24 Mbps at 4K, at the capture rate). The label is in every frame (it is in the canvas pixels).
- **Scenario file**: `{"seed": 7, "duration_s": 45, "capture_fps": 10, "steps_per_second": 30, "initial": {any sim.set keys, e.g. "front": 224, "back": 606, "total": 1300, "weather": "clear", "camPreset": "mast"}, "timeline": [{"t": 10, "set": {"front": 560, "back": 472}}, {"t": 15, "action": "surge", "share": 0.6}, {"t": 35, "action": "disperse", "share": 0.25}]}`. Frame k shows simulation time k / capture_fps; an event with time t applies after the first captured frame at or after t. `bench/scen.py` builds the standard 45 s timeline.
- **Random single frames**: `python sim/bench/capture.py --random N --seed S` draws N scenes (front and back 0..900, clumpiness, energy, camera height 6-40 m with pitch and lens, pen size, weather, sun, camera effects), settles 60 steps and saves one frame, truth and people per scene in `data/sim/random_S/` with `scenes.json` (the parameters).
- **Visibility truth**: `truth()` renders an id pass (each person a unique flat colour, depth-tested against the world, at the capture resolution) and reports per person `visible_px`, `head_px`, `head_visible` (head_px >= 3) and per zone `visible` (people with the head visible) and `visible_body`. Rain, sky and light beams are not occluders. Hidden-behind-tent people count in `count` but not in `visible`.
- **Evaluate** `python sim/bench/evaluate.py <run>`: samples about 3 frames a second and runs the estimators (plug-ins, see the docstring): `detector` (the app's real `_Detector`, `count_in_areas` and `Smoother`, settings of `app/config/camera.json`, scale fitted on the calm phase only) and `headblob` (`spikes/6-dense-measure/dense.py`, mapped through 4 labelled frames of the same run). Writes `results.json`, `series_<estimator>.csv/png` into the run folder.
- **Matrix** `python sim/bench/matrix.py [--resume] [--only a,b] [--no-4k]`: 12 runs (7 weathers at the mast camera, low and drone cameras, packed density 1.5 and 4.0 per m2, one run at 4K), then `bench/RESULTS.md`, `bench/evidence/matrix.png` and per-run plots and frames. Results and what they mean are in `bench/RESULTS.md`.
- `bench/overlay.py <run> <frame> <out.jpg>` draws the truth feet/head points and both polygons on a captured frame.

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
