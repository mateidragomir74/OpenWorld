# The app's counter on the Beach, Please! feed camera (simulated)

Setup: `sim/bench/capture_feedcam.py` plays `scenarios/beachplease_feedcam.json` (site beachplease, preset mast, clear, 1920x1080, 2 frames/s, 150 s: low, build, surge, hold, dispersal, low) into `data/sim/bp_feedcam` (seed 7, calibration run), `bp_feedcam_val` (seed 11, same timeline, never used to pick anything but read as a check) and `bp_feedcam_empty` (no crowd: static mask). Pen truth 600..2299, back block 573..1921.
Config `app/config/camera.beachplease.json` (`source: push`, made by `scripts/calibrate_feedcam.py`): ground quads from areas.json, sizes 40x46 and 80x24 m, `ref: outside` (grass and paving mixed: its wide spread acts as a two-ground model), empty-site mask, `params.thr` 0.08, full 1920 px, 5 anchors at t = 5, 45, 60, 80, 122 s. Scoring `sim/bench/feedcam_eval.py` (anchor frames excluded; smoothing window 3 as the app). Plot: `sim/bench/evidence/bp_feedcam_counter.png`.

Mean absolute error, % (JPEG q0.85 = live feed; q0.92 as captured in brackets), correlation with truth:

| run / area | all | low | build | surge | hold | dispersal | low2 | corr |
|---|---|---|---|---|---|---|---|---|
| calib run, pen | 13.0 (14.4) | 3.8 | 11.3 | 12.5 | 12.6 | 23.1 | 5.1 | 0.87 |
| calib run, back | 13.7 (9.3) | 6.3 | 12.7 | 10.9 | 8.6 | 20.0 | 20.7 | 0.93 |
| val run, pen | 17.4 (16.6) | 12.2 | 17.7 | 21.1 | 12.4 | 26.0 | 5.4 | 0.80 |
| val run, back | 12.5 (11.4) | 15.2 | 10.1 | 7.7 | 6.5 | 18.0 | 18.6 | 0.94 |

The pen reading rises and falls with the truth (corr 0.80-0.87) and is within 25% (13-17% mean); it is NOT precise.
Speed: `measure()` 75-95 ms per 1920x1080 frame (one count well under 0.5 s; machine was loaded by other jobs). `max_side` 1280 / 960 is faster (46 / 30 ms) but the pen falls to 51-63% / 24% error: keep full size.

Weak spots:
- Pen heads are 3-4 px wide at this distance, so blobs are crowd texture and saturate: 1758 and 2296 people give the same blob count (229 vs 221). Between about 1700 and 2300 the reading jumps +-400 from frame to frame (see plot, surge/hold). No fix without a higher-resolution view or another measure (coverage/edges, not in the counter).
- Dispersal and the second low phase: pen error 23-26%, back 18-21%. The reading moves ahead of the truth (people leaving are already off the pen/back floor before the simulator's polygon count drops), so part of this is timing, not size.
- Single anchors in a flat blob region amplify noise: more anchors near 1700-2300 would help but the brief fixed 4-5.
- Other levers tried (calibration run): `ref: grass` or `pave` boxes (pen corr 0.43-0.63), two-ground passes (`grounds` option, pen collapses to ~20 blobs, back corr 0.5), `thr` 0.04-0.25, `k`, per-area settings: none beat the one above. Choices were made on the calibration run and thr/max_side compared on both runs.
- Only clear weather, one camera, one seed pair: no evidence for other light.

## Live use (12 Dec, later)

Run live through `/api/feed/frame` (real simulator page, 2 frames a second) the pen reading jumps by about ±300 once the pen is
packed, so `app/config/camera.beachplease.json` now smooths over 9 readings (`smooth_window`, about 4.5 s) instead of 3, and the
site config puts the pen's crowded line at 54% of 2,400 (about 1,300 read) with the calm crowd at 900 and the demo surge at 1,800.
Seen live: calm 980 people read 750 to 970; 1,200 read 620 to 1,030 (not a steady rise); 1,790 read 1,760 to 2,160. The field
behind read 1,135 for 1,100 when calm and about 790 for 540 after the surge; while people were crossing it (the crowd walking
from 1,500 down to 900 in the pen) it read about 1,700 for 1,050. Recalibrating on frames saved from the live feed is the next step.

## Recalibrated for the uneven crowd (12 Dec, evening)

The Beach, Please! crowd no longer stands in mirror-image blocks (`organic` in `sim/src/site.js`), so the settings above were redone:
`python sim/bench/capture_feedcam.py --run bp_feedcam2`, then `python scripts/calibrate_feedcam.py --run bp_feedcam2 --frames 10,60,90,120,160`.
The script now adds a (0 blobs, 0 people) point, keeps people from falling as blobs rise, and copies the empty-site picture to
`app/config/camera.beachplease.empty.jpg` (the server has no `data/` folder). On the whole run the error is about 28% in the pen
and 24% in the field (the plot in `evidence/bp_feedcam_counter.png` is this run); it is worst while people stream through the
field. Live through the app (`node sim/tools/app_check.mjs`): calm 785 to 983 read for 900 in the pen and 1,031 for 1,098 in the
field; after the surge 1,540 to 1,790 for 1,780 in the pen and 510 to 535 for 550 in the field.
