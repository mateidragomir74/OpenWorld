# Spike 5: synthetic fixed-camera crowd with exact truth

Why: nobody can film a fixed camera over a real dense festival crowd before the event, so we rendered one in Blender, where the number of people in each area is known on every frame, and tested the counter (`app/sensing/counter.py`) against it.
**The footage is computer-generated and is labelled so in every frame ("Simulated crowd (computer-generated)").** All numbers below are copied from `results_clean.json` and `results_festival.json`.

## What was built
Two looks of the same scene logic (`make_scene.py`, Blender 5.2 background mode, Eevee, seed 7, 80 s, 15 fps, 1200 frames, camera never moves):

| | clean (baseline) | festival (main) |
|---|---|---|
| video | `data/synthetic/crowd_clean_80s.mp4`, 1920x1080 | `data/synthetic/crowd_festival_80s.mp4`, 3840x2160 (4K, like the real feed), 24 Mbps |
| camera | 15 m high, 33 deg down | 22 m high, 35 deg down, 24 mm lens |
| front pen | 18 x 11 m, 120 people calm, 300 packed (1.5 per m2) | 16 x 13 m, 224 calm, 560 packed (2.7 per m2, core 3.7) |
| back area | 26 x 14 m, 260 calm, 187 at the hold | 32 x 20 m, 606 calm, 472 at the hold, clumps, rows along the barriers, about 60 sitting |
| look | flat toy colours, plain boxes | low sun, shadows, sand, mesh barriers, bunting, truss stage, LED pattern, tents, palms, sea, far trees; grain, softness, vignette, grade |
| render | 0.65 s per frame, 785 s | 1.65 s per frame, 1982 s (33 min) |

Phases: 0-15 s calm (pen at 40% of its packed count), 15-30 s surge (people walk in from the back area and the sides through gates), 30-60 s hold (packed, people only sway, arms go up in waves), 60-80 s dispersal (a quarter of the pen walks out to a bar at the side or to the back area).
Stills (from the mp4, one per phase): `evidence/still_<look>_{calm,surge,hold,dispersal}_f*.jpg`. Festival hold next to the real beach reference: `evidence/festival_hold_vs_real.jpg` (it still reads as a render: the back area is thinner than the real packed pens, grey haze instead of warm light, plain structures).
Extras: `data/synthetic/festival_empty.png` (same scene and effects, nobody in it, 4K).

## How the truth is known
People are placed by a numpy simulation; a person is "in" an area when their **feet** are inside its ground polygon. `truth.csv` has one row per frame: frame, time_s, front_count, back_count, total_visible, front_per_m2, back_per_m2 (festival folder: `data/synthetic/festival/`, clean: `data/synthetic/`). `areas.json` holds the two polygons projected through the camera (`ground`) and lifted to 0.9 m body height (`body`).
Checks done: feet of every person projected with a homography onto frame 100 of each video and counted inside the projected polygons: 120/260 (clean) and 224/606 (festival), identical to truth.csv (`evidence/truth_overlay_*_f0100.jpg`). First vs last frame: background differs by 0.4 (clean) and 0.9 (festival, film grain) grey levels of 255, so the camera did not move. Frame count 1200 = truth rows, asserted by `evaluate.py`.
Not in the truth areas: 6 performers on the stage and about 80 background extras far away (never inside a polygon); stewards, walkers and a bar queue are real simulated people (outside both polygons). A sound-desk tent hides a few back-area people from the camera but they are still counted (truth is physical, not visible).
Choice that departs from the brief: the counter tests the centre of each detection box, which lies about 0.9 m above the feet, so the counter config uses the `body` polygons. With the ground polygons exactly as projected the rates change (festival front calm 26% instead of 18%, hold 7.5% instead of 4.3%; in `results_festival.json`, `sensitivity_ground_polygons`) but nothing else changes.

## How the counter was tested
`evaluate.py` decodes the mp4 and runs the real `_Detector` (yolo11n, sliced 640 px tiles upscaled to 960, as `camera.json`), `count_in_areas` and `Smoother` (window 7) on every 5th frame (3 per second, the live rate; 240 samples). It does not reimplement them. Scale per area is fitted on the calm phase only (people per detection) and judged on the other three phases.

## Results (festival, 4K; clean in brackets)
Detection rate = raw detections in the area / true people (a count ratio, not a match of individuals):

| area | calm | surge | hold | dispersal |
|---|---|---|---|---|
| front pen | 18% (12%) | 9% (4.5%) | 4.3% (2.9%) | 5.0% (1.9%) |
| back area | 69% (76%) | 72% (74%) | 87% (93%) | 82% (87%) |

Front pen, detections against true count (all sampled frames, 8 equal bins of the true count; few samples in the middle bins because the surge is quick):

| festival true count | samples | mean true | mean raw detections | share |
|---|---|---|---|---|
| 224-266 | 66 | 226 | 40.3 | 17.8% |
| 266-308 | 3 | 278 | 39.3 | 14.2% |
| 308-350 | 2 | 324 | 31.0 | 9.6% |
| 350-392 | 2 | 369 | 23.0 | 6.2% |
| 392-434 | 31 | 421 | 26.6 | 6.3% |
| 434-476 | 7 | 459 | 22.7 | 5.0% |
| 476-518 | 7 | 499 | 15.9 | 3.2% |
| 518-560 | 122 | 558 | 23.4 | 4.2% |

Rank correlation true vs detections: -0.66. In the clean video (120 to 300 people): 14.2, 8.3, 5.0, 3.3, 3.8, 3.3, 3.3, 8.5 detections across the same kind of bins (correlation -0.26; `results_clean.json`). As measured, **the detections in the front pen do not rise with the true count; they fall from the calm level and then sit at a lower level.** Why is not established by this data (see "What the detection images show").

Calibration on calm only, then error of the scaled smoothed reading (festival front: surge -49%, hold -76%, dispersal -73%; clean front: -60%, -76%, -84%). Back area: +5% / +25% / +19% (festival), -1% / +22% / +15% (clean): the back reads high once the pen is packed.

### Verdicts against the team's bars
| bar | clean | festival |
|---|---|---|
| ranking correct in 8 of 10 (fuller area by truth is fuller by count) | **fails**, 35% of samples (calm 100%, surge 58%, hold 0%, dispersal 20%) | **fails**, 47% (calm 100%, surge 69%, hold 0%, dispersal 62%). In the hold the back reads fuller than the 560-person pen in every sample |
| no flicker between levels over the 30 s hold | crowded-line crossings 0 raw and 0 smoothed, **but only because the reading (50-100 of 300) never gets near the line**; smoothed level changes 11, range 6-12 detections | same: 0 crossings, 13 level changes, smoothed 19-30 detections (raw 16-36). Not a pass, the reading is just far below the line |
| crowded zone turns red within 3 s | **fails**: truth crosses the line (85% of 300 = 255) at 24.7 s, the reading never does | **fails**: truth crosses 476 at 25.4 s, the reading never does (max in the hold 166) |
| dispersal shows | true drop 300 to 220; measured 72 to 24 (right direction, from a tiny base) | true drop 560 to 420; measured 122 to 170 (**wrong direction**). The true count lands exactly on the 75% line (420), so there is no strict "cleared" crossing either |

Config check: `app/config/camera.synthetic.json` loads into a `ZoneCounter` (`check_config.py`); the server reads it through `CAMERA_CONFIG` (`app/server.py` line 123). Its `scale` is the calm-fitted one (front 5.551, back 1.453, people per detection). It was **not** tuned to make "calm 60%, hold above 85%" of the 4000 zone, because the detections do not rise with the pen: with the calm-fitted scale the festival front zone shows 5.5% in calm and 3.4% in the hold. **One scale factor cannot follow the surge on this footage.**

## What the detection images show
`evidence/det_<look>_{calm,hold}.jpg` (full frame) and `*_pencrop.jpg` (pen at native size): every box coloured by the area its centre falls in (red front, green back, grey outside both), both polygons, true feet as yellow dots.
- Clean hold: the few red boxes are people in the rear row of the pen and at its sides, whose whole body is visible. Nothing is found inside the mass, where only heads and shoulders show. Clean calm: people close to the camera in the open pen are boxed, the far rows (smaller, behind others) are not.
- Festival hold: about 27 red boxes against 560 dots, again on the rear and side rows; the interior of the packed pen is empty of boxes. The back area is boxed well but boxes overlap in clumps and along the barriers, and a number of boxes straddle the pen/back border: a person standing in the back area right behind the pen has a box whose centre can fall inside the pen polygon (and the reverse), so the two readings leak into each other near that line. This is the likeliest reason the back reads 20-25% high in the hold, but it was not separated from double boxes by this run.
- So detections are lost where bodies are hidden by the people in front and where figures are small at distance. How much each contributes was not isolated (no run varied one thing at a time). The 4% at 4K compares with the real config's front `scale` of 33 (about 3%).

## What a rendered crowd does and does not tell us
Does: the pipeline end to end (decode, slice, detect, count in polygons, smooth, scale), the sampling rate, the shape of the failure in a packed pen seen from a raised fixed camera, and exact lag and stability numbers that real footage cannot give.
Does not: the figures are simpler than real people (no loose clothing, bags, flags, signs, children carried, umbrellas), poses are a handful of fixed shapes, nobody sits or crouches inside the pen, there is no smoke, haze, flags or stage lighting glare, sun is ideal, the camera does not shake or auto-expose, compression is clean. Whether real faces and bodies are found better or worse than these figures is not answered here. Isolated figures at 1080p were detected 98% of the time on the first test frame (60 people, `detect_check.py`), so the detector does see these figures when they are not occluded.

## How to regenerate
```
blender -b -P spikes/5-synthetic-crowd/make_scene.py -- --look festival --out data/synthetic/festival --width 3840 --height 2160
.venv/Scripts/python.exe spikes/5-synthetic-crowd/evaluate.py --tag festival --synthetic-dir data/synthetic/festival
```
Clean: `... make_scene.py -- --out data/synthetic` then `evaluate.py --tag clean` (config source must point at `crowd_clean_80s.mp4`; the committed config points at the festival video). Empty frame: add `--empty`. Evidence: `spot_check.py`, `draw_detections.py`, `stack.py`. Blender is at `C:\Program Files\Blender Foundation\Blender 5.2\blender.exe`. The clean frames were rendered by an earlier revision of the script that wrote truth into `frames/`; later revisions changed only paths and added the festival look, truth logic is unchanged.
Model sources: none. Every figure, texture and object is procedural; nothing was downloaded. Ultralytics yolo11n weights are the project's own (AGPL-3.0).
