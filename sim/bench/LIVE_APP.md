# The app's live counter on simulator videos

What the app itself publishes, scored against the simulator's exact counts. `sim/bench/live_app.py` starts `app.sensing.counter.ZoneCounter` (method headblob, the code the server runs) on each 4K run's `video.mp4`, played in real time at the video's own rate, for two loops of the 45 s timeline (calm, surge, packed hold, dispersal). Each published update is matched to the video frame it counted and timed when it appears in the app (frame time plus the processing time per update, about 1 s). Calibration as the benchmark: blobs on the frames at 5, 15, 27 and 43 s paired with the true counts. Smoothing over 3 readings (as `app/config/camera.json`). Scored with the benchmark's `analyse` and bars. Run on 11 Dec, no other heavy program running.

| weather | updates per s | front error in the hold (loop 1 / 2) | crowded line reached, after the truth (loop 1 / 2) | crossings of the line in the hold | zone ranking right | all three bars |
|---|---|---|---|---|---|---|
| clear | 0.97 | 9.3% / 5.8% | 4.03 s / 2.63 s | 1 / 1 | 95% / 98% | none |
| overcast | 0.97 | 6.0% / 4.2% | 2.2 s / 0.86 s | 1 / 0 | 98% / 96% |  loop 2 |
| dusk | 1.0 | 5.8% / 7.2% | 4.33 s / 4.0 s | 1 / 1 | 98% / 96% | none |
| night | 1.03 | 12.9% / 15.3% | 6.14 s / 5.3 s | 1 / 3 | 100% / 96% | none |

Reading the plots (`evidence/live_app_<run>.png`):
- The back area follows the truth in every weather, 1 to 2 s behind it.
- The front pen is right to within 4 to 15% once packed, and ranking is right 95 to 100% of the time. The dispersal is followed (clear: the reading ends near 460 where the truth is 435).
- The crowded flag is the weak part: 0.9 to 6 s after the truth (bar: 3 s), because the app updates about once a second (the simulator's back area covers much of the 4K frame) and the median over 3 readings adds about 1 to 2 s. One crossing of the line in the hold in most loops.
- Calm-phase errors (overcast 28 to 43%, night 60%) come mostly from the calibration: the dispersal frame (about 440 people, few more blobs than the surge frame) makes the blobs-to-people map steep at the low end, so small blob noise swings the estimate. At night the calm reading also drops to 0 to 130 people (truth 224).
- Loop 2 starts with the end of loop 1 in the smoother (the video jumps from about 440 people back to 224); real crowds do not do that.

Why this is worse than the benchmark (`RESULTS.md`, `live_rate.py`): the app reads the compressed video (front blobs 2 to 23% fewer than on the captured JPEG frames, so noisier), it counts whichever frame is newest when the counter is free, and the processing delay (about 1 s) is counted here and not in the benchmark.

Files per run in `data/sim/<run>/` (git-ignored): `live_app.json` (scores per loop, anchors), `live_app_updates.json` (every published update), `live_app.png`.

## Faster counting (11 Dec, later)

Calibration variants were re-scored on the recorded readings first (3 anchors without the dispersal frame, a straight line through 4 anchors, a straight line through calm and packed): none was better in every weather, so the 4-frame calibration stays. Speed was the lever. One count of a 4K simulator frame takes 0.94 s, of which the front pen takes 0.10 s and the big back area 0.73 s (0.18 s at 1920 px). New counter options: `headblob.max_side` (shrink the whole frame) and `headblob.area_max_side` (per area, e.g. `{"back": 1920}`).

Flicker here is counted only AFTER the reading first rises above the crowded line: the benchmark's hold count also counts a late first arrival (the truth crosses at about 19.3 s and the hold starts at 20 s), so its 'no flicker' bar in practice also needs the flag before 20 s.

| setup | weather | updates per s | crowded line reached, after the truth | flicker after the flag | front error in the hold | zone ranking right |
|---|---|---|---|---|---|---|
| 4K (as the app ran before) | clear | 1.08 | 4.7, 3.2, 2.9, 3.5 s | 0, 0, 0, 0 | 9.2, 7.5, 6.3, 6.7% | 96%, 96%, 96%, 94% |
| 4K (as the app ran before) | overcast | 0.97 | 2.2, 0.9 s | 0, 0 | 6.0, 4.2% | 98%, 96% |
| 4K (as the app ran before) | dusk | 1.0 | 4.3, 4.0 s | 0, 0 | 5.8, 7.2% | 98%, 96% |
| 4K (as the app ran before) | night | 1.03 | 6.1, 5.3 s | 0, 2 | 12.9, 15.3% | 100%, 96% |
| whole frame at 2560 px | clear | 2.36 | -1.8, -1.9, 2.2, -1.8 s | 1, 1, 0, 1 | 8.5, 8.5, 8.7, 8.3% | 94%, 96%, 96%, 93% |
| whole frame at 2560 px | overcast | 2.0 | 2.5, 1.8 s | 0, 0 | 7.2, 8.6% | 99%, 97% |
| whole frame at 2560 px | dusk | 2.06 | -1.4, 2.6 s | 1, 0 | 6.9, 7.9% | 99%, 97% |
| whole frame at 2560 px | night | 2.02 | -2.2, -1.8 s | 4, 4 | 25.3, 28.7% | 83%, 84% |
| front at 4K, back at 1920 px | clear | 3.08 | 1.1, 0.9, 0.9, 0.9 s | 0, 0, 0, 0 | 6.3, 6.2, 6.1, 6.4% | 90%, 94%, 93%, 91% |
| front at 4K, back at 1920 px | overcast | 3.0 | 1.7, 0.5 s | 0, 0 | 4.8, 4.0% | 96%, 97% |
| front at 4K, back at 1920 px | dusk | 3.0 | 2.2, 2.0 s | 0, 0 | 5.6, 7.3% | 98%, 98% |
| front at 4K, back at 1920 px | night | 3.0 | 4.3, 4.3 s | 2, 2 | 13.5, 13.5% | 98%, 96% |

One value per loop; clear has 5 loops and shows loops 2 to 5 (loop 1 starts cold), the other weathers 2 loops. At 4K the clear 5-loop run is used (the first 2-loop run gave 4.0 and 2.6 s).

Reading:
- Front at 4K with the back at 1920 px is the best of the three: about 3 updates a second, the crowded flag 0.5 to 2.2 s after the truth in clear, overcast and dusk (every loop within 3 s), no flicker once it is up, front error while packed 4 to 7%.
- The whole frame at 2560 px is fast (about 2 a second) but the front pen gets too few blobs: the flag sometimes comes about 1.8 s EARLY and drops back once, and at night error rises to 25 to 29% with 4 flickers per loop.
- Night stays the weak case in every setup: about 4.3 s late and 2 flickers after the flag with the mixed setup.
- Calm-phase error is still 11 to 68% in some weathers (the calibration's steep low end); the bars do not test it.
- Not changed in the app's configs: the beach clip has no truth to show that the mixed setup helps there (it already runs at 1.6 to 1.9 updates a second), and the Blender feed config is left as it was. To use it: add `"area_max_side": {"back": 1920}` under `headblob` and recalibrate.

Plot: `evidence/live_app_res_4k_4k_vs_mixed.png` (same clear video, 4K and mixed). Run again: `python sim/bench/live_app.py res_4k --loops 5 --area-max-side back=1920 --tag _mixed_x5`.
