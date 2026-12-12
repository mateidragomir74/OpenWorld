# Spike 1: counting people per camera area

Run on the build laptop (RTX 4050 6 GB, torch 2.11+cu128, ultralytics 8.4, supervision 0.33). Everything below was measured on 2026-12-11.
Ground truth was **counted or ranked by the AI builder by eye, not by a human**, and written down (`eye.py`) before any detector output was looked at.

## Footage (data/ is git-ignored; licence: Pexels licence, free use, no identifiable people shown in a bad light, no implied endorsement)

| id | Pexels page | what it shows | res / length | used as | faces / brands |
|---|---|---|---|---|---|
| 41274289 | https://www.pexels.com/video/41274289/ | daytime oblique aerial: crowd arc around a plaza, dancers in the middle, ferry on the right | 3840x2160, 35.7 s | **dense clip B** (first 8 s, `pexels-41274289-0to8s-4k.mp4`) | people ~15 px tall, no faces; purple banners with Spanish lettering, flags |
| 18897331 | https://www.pexels.com/video/18897331/ | night, vertical, floodlit crowd ring below an arena with a bonfire and two effigies | 1440x2560, 27.4 s | **dense clip C** (first 26 s) | no identifiable faces |
| 3255274 | https://www.pexels.com/video/3255274/ | straight top-down, 8 people shaking hands round a table (room scale, static camera) | 3840x2160, 15.6 s | **room clip R** (1080p copy) | faces/heads visible from above, no brands (laptops without readable logos) |
| 34004639 | https://www.pexels.com/video/34004639/ | daytime top-down park concert, seated rows + lawn | 4K, 22 s | rejected | people are 5-10 px blobs; at 1920 px yolo11m finds 0-6, camera zooms out hard |
| 8087044 | https://www.pexels.com/video/8087044/ | night, lit stages, dense crowd in the dark | 4K, 36 s | rejected | detector finds 0 people (night, top-down) |
| 3941288, 14881072, 2361938 | https://www.pexels.com/video/3941288/ etc. | night / extreme-density top-down crowds, a tent hall | 4K | rejected | 0-26 detections, not countable by eye |
| 6951402, 3373658, 8656776, 9003393, 8039289, 7353408 | https://www.pexels.com/video/<id>/ | room-scale candidates (conference side view, close-up audience, dancers, packed stands) | 1080p-4K | rejected | side/close views, 1-4 people or ~60 faces; 9003393 (8 dancers, eye level, 32 s) is the fallback room clip |

Pexels' search pages return a bot wall to curl, so the room candidates came from web search results, not from the Pexels search page.
Both dense clips move the camera, so fixed polygons drift; B was trimmed to the first 8 s (least drift). Neither dense clip is a static scene.

## Method
10 frames per clip sampled evenly (`extract.py`), 2-4 polygon areas per clip (`areas.py`), counts per area from box centres inside the polygon.
Speed = decode + inference + zone counting on consecutive frames of the real video file (24 timed frames after 3 warm-up), `torch.cuda.reset_peak_memory_stats()` per configuration. Peak VRAM is `torch.cuda.max_memory_allocated`.
B was timed at its 4K source and at a 1080p downscale; C at 1440x2560 and 1080x1920. Raw table for all 78 configurations: `evidence/spike_results.json` (also holds the per-frame counts). Annotated frames of the chosen configs: `evidence/R_*.jpg`, `B_*.jpg`, `C_*.jpg` (C uses the best detector config and shows the failure).

## Results (selected rows; yolo11n/s/m are the weights Ultralytics 8.4 ships)

**Room clip R (by-eye truth: left 2 / mid 4 / right 2 in all 10 frames; bar: within 2 people or 15%, busiest area right 9 of 10, >= 5 updates/s)**

| config | updates/s | peak VRAM | mean abs error per area | cells within bar | busiest right |
|---|---|---|---|---|---|
| yolo11n full 640 | 56.8 | 54 MB | 0.43 | 30/30 | 7/10 |
| **yolo11n full 1280** | 49.4 | 74 MB | 0.07 | 30/30 | 10/10 |
| yolo11s full 1280 | 37.0 | 151 MB | 0.07 | 30/30 | 10/10 |
| yolo11m full 1280 | 31.7 | 311 MB | 0.00 | 30/30 | 10/10 |
| yolo11m full 1920 | 19.9 | 423 MB | 0.03 | 30/30 | 10/10 |
| yolo11n sliced 640 | 30.7 | 142 MB | 2.20 | 13/30 | 4/10 |
| yolo11m sliced 960 | 4.8 | 937 MB | 3.23 | 11/30 | 2/10 |

Slicing is harmful at room scale (people are bigger than a tile, so they get cut in two and double counted).

**Dense clip B (4 areas; by-eye order arc_top > left > right > plaza in all 10 frames; bar: ranking right in 8 of 10, >= 1 update/s). Ranking = exact order of raw counts, ties count as wrong.**

| config | source res | updates/s | peak VRAM | exact order | densest right | emptiest right |
|---|---|---|---|---|---|---|
| yolo11n full 640 / 1280 | 4K | 28.8 / 19.7 | 227 / 246 MB | 0/10 | 4/10 | 0-1/10 |
| yolo11n full 1920 | 4K or 1080p (same input) | 23.7 / 12.7 | 279 MB | 10/10 | 10/10 | 10/10 |
| yolo11s full 1920 | 4K | 18.8 | 327 MB | 3/10 | 5/10 | 8/10 |
| yolo11m full 1920 | 4K | 9.2 | 423 MB | 6/10 | 6/10 | 10/10 |
| yolo11n sliced 640 | 4K | 8.8 | 407 MB | 9/10 | 9/10 | 10/10 |
| **yolo11n sliced (640 px tiles -> 960)** | 4K | **3.05** | 641 MB | **10/10** | 10/10 | 10/10 |
| yolo11s sliced 960 | 4K | 2.1 | 978 MB | 10/10 | 10/10 | 10/10 |
| yolo11m sliced 640 | 4K | 2.1 | 856 MB | 8/10 | 8/10 | 10/10 |
| yolo11n sliced 960 | 1080p | 7.0 | 258 MB | 3/10 | 3/10 | 10/10 |
| yolo11m sliced 960 (conf 0.15 or 0.25) | 1080p | 2.4-3.4 | 937 MB | 0/10 | 0/10 | 10/10 |

Absolute counts (sliced n960, 4K): arc_top 71-93, left 33-42, right 10-24, plaza 3-6, about 130-160 people detected in all; by eye the crowd is well over 200, so it undercounts (not gated; no absolute by-eye count was attempted). Full-frame rankings flip between models and sizes (see the 0/10 rows), so only sliced 4K inference is trustworthy here; at 1080p the people are too small for tiles. The left-vs-right order is my closest call: the detector agrees with my eye in 10/10 frames, DM-Count (below) disagrees in 10/10 (left 44-52 vs right 55-66), so that pair of ground truth is uncertain. Densest (arc_top) and emptiest (plaza) are not in doubt.

**Dense clip C (night, vertical; areas ring_right, ring_left, far_edge, arena; by-eye order ring_left/ring_right > far_edge > arena, with the two rings a near toss-up).**
Best detector result: yolo11s full 1920, 6/10 frames with the two rings on top, exact order 2/10, tiers (rings > far_edge > arena) 4/10. Most configs score 0/10. Cause: people in the dark are blobs, and the lit bonfire/effigies in `arena` produce 2-16 false detections, so the empty area is not the emptiest. **Night footage fails with this detector.**

**Density model (stretch, lwcc 0.0.7 DM-Count; CPU, about 1.2 s per frame, so about 0.8 updates/s; torch CUDA build unchanged afterwards).** Same frames:
- B: densest (arc_top) 10/10 and emptiest (plaza) 10/10 for both QNRF and SHA weights; exact order 0/10 only because it puts right above left (see above).
- C (night): tiers 8/10 (QNRF) and 9/10 (SHA) vs 4/10 for the best detector; totals 140-270 people. It handles the night clip where the detector fails.
- R (8 people): mean abs error 0.73-0.75 per area, busiest area 8/10 (QNRF) / 6/10 (SHA); worse than the detector at room scale.
Setup problems: lwcc writes weights to `C:/.lwcc` (broken path join on Windows), so `density_lwcc.py` patches `weights_check` and loads weights I downloaded from github.com/tersekmatija/lwcc_weights (release v0.1) into `data/models/lwcc/`. Needs `gdown` just to import. Licence: the lwcc package metadata says MIT classifier but "License: UNKNOWN" and a LICENSE file; the DM-Count code/weights, and the ShanghaiTech and UCF-QNRF training data licences, are **unknown / not checked**. Not used in the product module.

**Stability (1c).** `stability.py` runs the real `ZoneCounter` for 30 s after its first update and logs raw and smoothed readings (`evidence/stability_*.csv/png/json`). Smoothing = rolling median of 7 plus a dead band (max(0.9 + 4% of the value)).

| clip | config | updates/s (live) | area | raw max step (% of reading) | smoothed max step | smoothed A-B-A one-level flips |
|---|---|---|---|---|---|---|
| R, static camera | yolo11n full 1280 | 18.7 | left / mid / right | 0 / 25 / 33 | 0 / 0 / 33 (one 1-person move, 1 of 3) | 0 |
| B, moving camera, loops every 8 s | yolo11n sliced 960 (4K) | 1.7 | front / back | 22.9 / 42.9 | 8.3 / 22.6 (7 people) | 0 |

On R the raw reading flickered between adjacent levels 16 times (mid 12, right 4) and the smoothed one 0 times. On B the raw detector noise is about +-10 heads on 80, smoothing cuts the largest step from 23% to 8% but the back area still moves by 7 heads (about 600 people after the demo scale). B is not a static scene (camera drift and the 8 s loop jump are in the series), so a true static dense 30 s test was **not run**.

## Chosen configuration
- **Dense aerial / camera.json:** yolo11n (ultralytics 8.4 weights), sliced inference on the 4K frame (640 px tiles, 20% overlap, upscaled to 960, NMS 0.5), conf 0.25, class person, rolling median 7 + dead band. About 3 updates/s sweep, 1.7 live in `ZoneCounter` (4K decode and 10 skipped frames per update included), 0.64 GB peak VRAM. A 4K source is needed.
- **Room / webcam:** yolo11n, full frame, imgsz 1280, no slicing, same smoothing; 49 updates/s sweep, 18.7 live (paced to a 25 fps file), 74 MB.
- Weights are loaded from `data/models/<name>.pt`; the first update takes about 10 s (model load and warm-up), a webcam first update about 15 s on this laptop (DirectShow open is slow).

## Pass bars (README section 9)
| bar | result | how judged |
|---|---|---|
| 1a room counting: within 2 people or 15%, busiest zone 9/10, >= 5 updates/s | **pass** (30/30 cells within the bar, 28 exact; busiest 10/10; 49 updates/s sweep, 18.7 live) | by the AI builder's own eye count, one clip, 8 people, top-down, 3 vertical strips. Not tested on a real webcam view: the laptop camera test (below) saw 0 people. |
| 1b dense ranking: right in 8 of 10, >= 1 update/s | **pass on clip B** (10/10 exact order, 10/10 densest and emptiest; 3.05 updates/s sweep, 1.7 live); **fail on night clip C** (best detector 2/10 exact, 4/10 by tiers; DM-Count SHA 9/10 tiers) | ranking by the AI builder's own eye; left-vs-right on B is a close call; absolute error recorded, not gated: detector counts about 130-160 where by eye there are well over 200. Result is config-sensitive (see 0/10 rows). |
| 1c stability: no flicker between adjacent levels after smoothing over 30 s on a static scene | **pass on R** (0 flips vs 16 raw); **not run** on a static dense scene (neither dense clip is static) | script count of one-level reversals on the logged series |

## Licences
Ultralytics YOLO (code and weights) is **AGPL-3.0** (the whole app must be offered under AGPL-3.0 or an Ultralytics enterprise licence is needed; decide before publishing). supervision is MIT (installed, not used by the product module; the spike's slicing is own code plus torchvision NMS). lwcc/DM-Count: unknown, see above. Footage: Pexels licence.

## Known weaknesses
- Undercounts dense crowds (130-160 detected vs well over 200 by eye) and swings by +-10% frame to frame; the demo `scale` hides this.
- Night / dark footage: the detector fails (C, 8087044); a density model works better there.
- Top-down views of seated crowds (34004639): heads too small. Needs a 4K source and sliced inference; 1080p sliced fails on B.
- Moving camera: fixed 0..1 polygons drift; the product needs a fixed camera.
- Slicing double-counts / splits people at room scale; use full-frame there.
- Ranking by raw count assumes similar-sized areas; B's areas differ in pixel area (arc_top is the smallest densest one, so this favours the right answer).
- 4K sliced inference is 1-3 updates/s on a 6 GB laptop GPU.
- The ground truth is by-eye by the AI builder, on 10 frames from one clip per case.

## Festival footage (follow-up)

Reason: the first demo clip (41274289) is a street rally with readable banners. Two festival candidates were tested. All judgements below are **by the AI builder's eye, not a human's**, on 10 frames sampled evenly over the whole clip (`extract_f.py`), areas "front" (dense) and "back" (sparser). Raw table: `evidence/festival_results.json` (24 configurations), final runs `evidence/festival_chosen.json`, frames `evidence/F1_*.jpg`, `evidence/F2_*.jpg`.

| clip | URL | what it shows | length / res | camera | visible brands / readable signs |
|---|---|---|---|---|---|
| **F1** 35386384 | https://www.pexels.com/video/35386384/ | daytime oblique aerial of a beach stage: a fenced, packed seated crowd beside the stage, sparser groups at fences and a tent, beach walkers behind | 18.4 s, 3840x2160 | one continuous shot, slow push-in; the crowd pen stays in the same part of the frame | stage roof and banners carry readable event text ("Happy Independence 47th Anniversary" and a country name on the stage roof); no commercial brand logos seen; faces not identifiable |
| **F2** 17222825 | https://www.pexels.com/video/17222825/ | daytime elevated side view of a standing crowd in front of a DJ truck | 36.9 s, 1920x1080 | camera flies in and zooms from a wide view to a close-up of the truck | **large Red Bull logos and other brand names (Pabst, Pioneer)**, many umbrellas with the logo |

Results (rows are the configurations that mattered; "front > back" = the detector ranks the two areas as I do, strictly, in x of 10 frames):

| clip | config | updates/s (decode + inference + zones) | peak VRAM | front > back | counts front / back (range over the 10 frames) |
|---|---|---|---|---|---|
| F1, back = top strip (first drawn) | n/s/m full 1280 or 1920 | 12-22 | 74-422 MB | 10/10 | front 2-42, back 0-9 |
| F1, back = top strip | n/s/m sliced 640 or 960 (4K) | 1.2-6.4 | 236-1655 MB | **0-1/10** | front 28-133, back 37-140: the strip holds ~120 tiny beach walkers |
| F1, back = bottom-right groups (**revised after seeing this; chosen**) | **yolo11n sliced 960, 4K** | 2.0 | 469 MB | **10/10** | front 105-133, back 28-55 |
| F1, back = bottom-right | yolo11n sliced 640, yolo11s sliced 960, yolo11n full 1920 | 6.4 / 2.2 / 16.7 | 236 / 863 / 107 MB | 10/10 each | back/front never above 0.9 |
| F2 (all configs) | n/s/m full 1280/1920, sliced 640/960 | 4.8-45.8 | 246-937 MB | 10/10 | front 12-105, back 0-34 |

Verdict. F1 passes by eye: the packed pen is the densest area in every frame and the bottom-right groups are clearly sparser (front is 2-4x back with yolo11n sliced 960). The change of back area was made after the first polygons failed in sliced mode, so it is tuned on these 10 frames; its ranking is stable over a denser 0.5 s sampling of the whole clip (front 101-132 vs back 44-64 for the earlier, overlapping polygon). Caveats: the detector badly undercounts the packed pen (about 110-130 detections where the picture shows several hundred people, mostly at its edges), so counts are not a headcount and ranking only works because the other area is sparse; the first-drawn "far back" strip fails under slicing. F2 also ranks 10/10 but is **rejected for the demo**: prominent third-party brands (Red Bull, Pabst) and a camera that changes scale many times over the clip. 

Decision: F1 (beach) is the demo camera feed. Loop = 6.4 s to 18.4 s of the clip (12 s), file `data/footage/pexels-35386384-6to18s-4k.mp4`. Over a loop the smoothed live readings are front 107-120 and back 43-53 heads (40 s run, 107 updates, `evidence/stability_F1_loop.*`, smoothed maximum step 6.1% front, 14.0% back, 0 one-level flips).
`scale` front 33, back 48 gives front 3531-3960 (88.3-99.0% of 4000) and back 2064-2544 (41.3-50.9% of 5000), well below the 0.60 dest_available threshold (raw unsmoothed maximum 59 heads would be 57%). The scale is a demo calibration, not a measurement. The camera zooms in slowly over the 12 s, so the loop jump at the wrap is visible.

Stream: `ZoneCounter` now has a display thread (decodes and paces the file at its own speed, capped at 15 pictures per second, redraws outlines, counts and detections on every picture) and a separate inference thread that always takes the newest frame and never blocks the display. Overlay: small yellow dots at detection centres. Boxes were tried too: with the slow camera zoom they lag the picture and clutter the dense area, dots read better, so dots is the default (`overlay` argument; "boxes" and "none" exist). The per-area number drawn is the smoothed raw head count, not the scaled headcount. Measured together on this GPU with the beach clip, 4K, yolo11n sliced: 148 distinct pictures in 10 s (about 15 display fps) and about 2.0-2.8 inference updates per second (`latest()["fps"]`, `latest()["display_fps"]` is a smoothed estimate). Start-up: the picture starts once the model is loaded (about 5 s warm, 30 s cold on this laptop); decoding 4K while the model loads slowed loading 4x, which is why the display waits for the detector.

## Static dense scene, 30 s (1c follow-up, 11 December)

Script: `stability_static.py`. Output: `evidence/stability_static_dense.json` and `.csv`.

The earlier dense clips all have camera movement, so 1c was never run on a dense static scene. This run uses a made-up one: a single frame of the demo clip (Pexels 35386384, 6 s into the loop) held still for 34 s, with per-frame camera noise added by ffmpeg. The crowd does not move at all, so every change in the reading is detector noise. It ran through the app's own `ZoneCounter` with the settings in `app/config/camera.json`.

| | Front area | Back area |
|---|---|---|
| Raw reading (heads) | 86 to 107 | 38 to 54 |
| Reading after smoothing (heads) | 95 to 100 | 42 to 48 |
| Times the raw reading crossed the "crowded" line (85% full) | 14, of which 13 flipped straight back | 0 |
| Times the smoothed reading crossed it | 0 | 0 |
| Updates | 84 in 29.9 s (2.8 a second) | |

Verdict against the bar ("no flicker between adjacent levels after smoothing"): **pass on this made-up static scene.**

What it also shows: on a picture where nothing moves, the raw count still swings by about 10% from noise alone. Smoothing holds the published value within 5 heads (about 4 points of fill after the demo scale). A zone sitting within about 4 points of the 85% line could still cross it now and then on a longer run; the quest engine's separate "cleared" line at 75% is what stops a quest being drafted and withdrawn in a loop.

Not covered: a real fixed camera over a real dense crowd, where people sway and lighting changes.

## Fixed camera over a real dense crowd (stock footage)

Measured 11 December. Every number below is in `evidence/camera_motion.json`, `evidence/rank_fixed.json` or `evidence/stability_fixed_*.json/csv`. Eye counts and eye rankings are by the AI builder (an AI, not a person), written to `eye_fixed.json` before the detector was run on those frames. Scripts: `camera_motion.py`, `frames_fixed.py`, `rank_fixed.py`, `stability_static.py` (now takes arguments; with none it still does the old made-up static run), areas in `areas_fixed.json`, crops in `crops_fixed.json`.

### Step 1: which clips really have a fixed camera

`camera_motion.py` samples 2 frames a second at 960 px width, fits a similarity transform between consecutive samples with ORB features and RANSAC, and reports translation (px/s at 960 px), zoom over the clip and rotation. "Fixed" = median and maximum under 1.5 px/s and total scale change under 1%. Of the 24 clips already in `data/footage/` (plus the made-up static clip), only these passed: `pexels-2361938` (night drone hover, 32 s), `pexels-8087044` (night, 36 s) and the made-up static clip. All other Pexels clips fail (the table is in the JSON). The cumulative zoom column is unreliable when few features match (for example -100% on 3941288, a failed fit), so it only counts where the inlier count is high.
Two of those are not clean: 8087044 passes per step (median 0.37 px/s) but its first-to-last transform shows 16 px (1.7% of the width) and 1% scale, so it is **slight drift**. And `pexels-7353408` (seated crowd, daytime) fails per step (median 1.62 px/s) but a direct first-to-last fit gives 5.9 px over 15.9 s (0.37 px/s, 0.27% scale); a fit using only the static planks and the row sign gives 11.5 px (0.7 px/s, 0.6% scale). I read that as a camera on a support with a hair of settling and a crowd that moves, so it is **near-fixed**, not perfectly locked. I looked at first/middle/last frames of all candidates (`evidence/montage_candidates1.jpg`): 2361938 and 8087044 are night drone hovers over a lit crowd; mixkit-4401 and 7353408 look locked-off.

Only two fixed clips show a crowd in daylight and both fall short of the brief (see below), so I searched for more.

### Step 2: new candidates (Mixkit; downloaded 6 into `data/footage/`)

Pexels search pages and Pixabay clip pages return a bot wall (HTTP 403) to curl, and the Coverr listing only linked to Shutterstock pages, so I could not download from those. Mixkit serves files directly (`assets.mixkit.co/videos/<id>/<id>-1080.mp4`). Mixkit licence: Mixkit Stock Video Free License, "free for commercial or personal use" per each clip page (I could not retrieve the licence's full text from the site, so restrictions are not checked). Mixkit has no 4K version of 4401 (1080p and 720p only; 2160 and 1440 paths return 403).

| clip | page | what it shows | length / res | camera | verdict |
|---|---|---|---|---|---|
| **mixkit-4401** | https://mixkit.co/free-stock-video/crowds-of-people-cross-a-street-junction-4401/ | daytime high-angle view of a big scramble crossing, crowds cross in waves, cars, an ad truck, a billboard | 19.8 s, 1920x1080 | **fixed** (median 0.06 px/s, net 0.2 px) | used. It is tagged time lapse: people and cars move fast and the crowd comes and goes several times in 20 s |
| mixkit-4139 | .../hyperlapse-of-the-esplanade-of-a-music-festival-4139/ | muddy festival ground, side view | 9.6 s, 1080p | fixed | rejected: a few dozen people at eye level, 9.6 s |
| mixkit-4185 | .../audience-of-a-music-festival-4185/ | close crowd at night, time lapse | 5.2 s | moving | rejected |
| mixkit-4269 | .../audience-at-a-concert-4269/ | close crowd, smoke | 7.0 s | moving | rejected |
| mixkit-9585 | .../crowd-cheering-at-the-stadium-9585/ | packed stand behind a wire fence | 26.6 s, 720p | handheld (6 px/s) | rejected: moving, fence in front of every head |
| mixkit-30492 | .../aerial-view-of-a-small-spring-festival-in-the-beach-30492/ | drone over a small beach club | 15 s, 720p | drifting | rejected |

Previously rejected Pexels clips keep their reasons from the first section. `pexels-2361938` and `pexels-8087044` are fixed and dense (hundreds, from above) but at night and the detector finds 0 to 26 people in them (shown earlier), so I did not test them again and did not use them.

**Neither chosen clip is a fixed, daylight, overhead festival crowd of 30 s or more. I did not find one.** What exists is: a fixed daylight crowd that moves in waves but is a time lapse (4401, 19.8 s) and a fixed, near-static seated crowd in real time but with only about 40 people in frame at eye level with readable faces (7353408, 15.9 s). Neither run was looped; the stability run stops 1 s before the end of the clip so the wrap does not enter the series.

### Step 3: the two clips

Pexels 7353408: https://www.pexels.com/video/7353408/ (Pexels licence: free use, no credit, no implied endorsement, no unflattering use of identifiable people; faces are identifiable here, brands are small shirt logos). Counts and settings: yolo11n, 640 px tiles upscaled to 960 on the full frame (the `camera.json` config), conf 0.25; the other run is full frame at 1280 (labelled). Updates and GPU memory are from this process on the laptop GPU while the app server (port 8765) was also running on it (nvidia-smi showed 1.9 GB used and 31% utilisation before my runs), so speeds are measured under contention.

| | mixkit-4401 (Shibuya, time lapse, 1080p) | pexels-7353408 (seated stand, real time, 4K) |
|---|---|---|
| Source and licence | page above, Mixkit free licence | https://www.pexels.com/video/7353408/, Pexels licence |
| Shot | high angle, crowd arrives in waves; ad truck and a billboard visible | frontal view of a seated crowd, about 40 people in frame, large faces |
| How fixed | fixed, net drift 0.2 px | near-fixed, net drift 5.9 px (up to 11.5 px on static parts) over 15.9 s |
| Areas | far_crowd (hundreds, 8-px people), crossing_centre (empty to 100 people), front_right (0 to 10) | left_block (about 17 by eye), top_rows (about 13), right_edge (empty planks, about 2) |
| Ranking (1b), `camera.json` sliced | far_crowd first 6/10; second place right 5/8; exact order 1/8 | exact order 10/10 (left > top > right_edge) |
| Ranking, other config | full 1920: far_crowd first 6/10, second 6/8, exact 2/8 | full 1280: exact order 10/10 |
| Detection rate in 3 crops (detector / my eye) | sliced 29/33, 39/36, **0/45** = 0.60 overall; full 1920 0.34 | sliced 35/28, 26/22, 44/36 = **1.22**; full 1280 0.71 |
| Stability (1c), sliced, run length / updates | 18.6 s, 69 updates (3.7 a second), 258 MB | 14.4 s, 16 updates (1.1 a second), 469 MB |
| Stability, full frame | 167 updates (8.9 a second), 193 MB | 108 updates (7.3 a second), 94 MB |

Why the ranking on 4401 fails: the far crowd (the area my eye says is fullest in every frame) holds hundreds of people only 8 to 15 px tall; the sliced detector counts 10 to 39 there and in frames 2, 4, 6 and 9 the open crossing in front, where people are 40 to 80 px tall, outranks it. The detector counts the near people well (crop 1 and 2: 0.88 and 1.08) and the far ones not at all (crop 3: 0, see `evidence/fixed_mixkit-4401_crop_c3_*.jpg`). On 7353408 the ranking is right every time but the numbers are off: sliced tiles cut people in two and several dots sit on shirts (`evidence/fixed_pexels-7353408_crop_c1_camera_json_sliced960.jpg`), giving 1.2 times my count; full frame gives 0.7 times. Frame overlays: `evidence/fixed_*_areas_*.jpg`. My eye counts in crops are approximate (plus or minus 10 on the far crop of 4401, plus or minus 5 on the top half of 7353408).

Stability: "crowded line" = the area's own median smoothed reading + 4% (at least half a head above the median). Counts are readings crossing it; reversals are value changes undone by the next change (A, B, A).

| clip, config | area | raw range | smoothed range | line | crossings raw / smoothed | reversals raw / smoothed |
|---|---|---|---|---|---|---|
| 4401 sliced | far_crowd | 5-46 | 7-39 | 29.1 | 17 / 8 | 3 / 2 |
| 4401 sliced | crossing_centre | 1-102 | 4-78 | 10.5 | 10 / 8 | 5 / 0 |
| 4401 sliced | front_right | 0-16 | 3-13 | 8.5 | 25 / 7 | 7 / 4 |
| 7353408 sliced | left_block | 23-36 | 23-31 | 32.2 | 8 / 0 | 2 / 0 |
| 7353408 sliced | top_rows | 16-31 | 19-25 | 23.9 | 5 / 1 | 1 / 1 |
| 7353408 sliced | right_edge | 2-5 | 4-4 | 4.5 | 3 / 0 | 6 / 0 |
| 7353408 full 1280 | left_block | 16-25 | 17-23 | 21.8 | 31 / 4 | 17 / 5 |
| 7353408 full 1280 | top_rows | 6-12 | 6-10 | 8.5 | 22 / 5 | 34 / 4 |
| 7353408 full 1280 | right_edge | 2-4 | 3-3 | 3.5 | 10 / 0 | 31 / 0 |

On 4401 the readings change because the crowd really changes (a time lapse; the true count goes from near 0 to 100 and back), so those crossings are not flicker and 4401 cannot answer 1c. 7353408 is the usable 1c clip: nothing in the picture changes much, so every change is detector noise. Smoothing removes most of it (raw crossings 3 to 31, smoothed 0 to 5), but it does not remove all: with the `camera.json` config only one of three areas touched the tight line once (top_rows, 1), and in full-frame 1280 two areas crossed it 4 and 5 times because the swing (about 3 heads on 20) is larger than the 4% margin (under 1 head). The sliced run has only 16 updates in 14 s (7-update median window, so about 6 s of memory), which is a weak sample.

### Verdict against the rows
- **1b (dense ranking): pass on 7353408 (10/10 in both configs, but the three areas differ clearly only because one is nearly empty, and the numbers are 0.7x to 1.2x my count); fail on 4401** (far crowd not detectable at 8-px size from 1080p; 1/8 exact order, 2/8 with full 1920). A 1080p dense-crowd source with small people stays a fail, as in the earlier clip B at 1080p.
- **1c (stability, real fixed camera): partly passes.** On the only real-time fixed clip the app's config gave smoothed crossings 0, 1, 0 against raw 8, 5, 3 (pass for two areas, one single crossing), the full-frame variant gave 0, 4, 5 (fail with a 4% line). Short run (14 s, 16 updates) and 40 people in frame, so a small test.

### What stock footage still does not tell us
Our venue, our camera height and angle, night lighting, a crowd of hundreds from a raised position in daylight in real time (no such clip found), 30 s of one continuous locked-off shot, how a crowd that sways and moves behaves over minutes, and the real GPU speed without the server competing for the same GPU. Eye counts are one AI's judgement on 10 frames and 3 crops per clip.
