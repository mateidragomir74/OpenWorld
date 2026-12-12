# Benchmark results: the app's camera counter against exact truth in the simulator

Everything below is measured on COMPUTER-GENERATED footage (`sim/`), 45 s per run: 10 s calm (front pen at 40% of its packed count, back area 606), 10 s surge, 15 s packed hold (back area 270: the pen fills from the back area, people walk at 1.6x speed), 10 s dispersal of a quarter of the pen. 4K runs are captured at 6 frames per second (clear / mast / 2.7 at 4K is the earlier run at 10), 1080p runs at 10; estimators are sampled about 3 per second. Truth is exact: a person counts for a zone when their feet are inside its ground polygon (`count`), `visible` counts the ones whose head shows in the id pass. Both estimators are scored against `count`.

Settings: detector = the app's real `_Detector` + `count_in_areas` + `Smoother(7)` with the settings of `app/config/camera.json` (yolo11n, 640 px tiles upscaled to 960, conf 0.25, tile and conf from `ZoneCounter` defaults), box centres tested against the zone polygon lifted to 0.9 m, scale (people per detection) fitted on the calm phase only. Head blobs = `spikes/6-dense-measure/dense.py` defaults, piecewise-linear map through 4 labelled frames of the same run (t = 5, 15, 27 and 43 s, true counts from truth.csv, no empty-site frame), then `Smoother(7)`. Neither estimator was changed or tuned for the simulator.

Bars: ranking right in 8 of 10 samples (fuller zone by truth is fuller by estimate); crowded line (85% of the packed count) crossed within 3 s of the truth; no crossings of that line during the hold. 'no flicker' is marked FAIL when the estimate never gets near the line (0 crossings because it is always far below). n/m = not meaningful: the detector's verdicts are only meaningful when it finds at least 5% of the front pen when calm, because its scale is fitted on that phase.

# 4K (3840x2160, the app's real camera resolution)

## Estimator 1: the app's detector (`_Detector` + `count_in_areas`) (4k)

| run | finds >= 5% of the pen when calm | Spearman raw vs true (front) | error in the hold (front, MAPE / bias) | crowded lag | ranking right | crossings of the crowded line in the hold (share of hold above it) | ranking >=8/10 | crowded <=3 s | no flicker | level right in the hold (bias within 50%) |
|---|---|---|---|---|---|---|---|---|---|---|
| clear / mast / 2.7 | yes (23.9%) | -0.32 | 62% / -62% | never | 41% | 0 (0%) | FAIL | FAIL | FAIL | FAIL |
| overcast / mast / 2.7 | yes (24.2%) | -0.16 | 62% / -62% | never | 40% | 0 (0%) | FAIL | FAIL | FAIL | FAIL |
| haze / mast / 2.7 | yes (22.2%) | 0.20 | 58% / -58% | never | 40% | 0 (0%) | FAIL | FAIL | FAIL | FAIL |
| fog / mast / 2.7 | NO (1.3%) | 0.57 | 20% / -5% | +2.5 s | 82% | 4 (67%) | n/m | n/m | n/m | n/m |
| rain / mast / 2.7 | yes (19.0%) | 0.49 | 52% / -52% | never | 40% | 0 (0%) | FAIL | FAIL | FAIL | FAIL |
| dusk / mast / 2.7 | yes (32.7%) | -0.38 | 65% / -65% | never | 40% | 0 (0%) | FAIL | FAIL | FAIL | FAIL |
| night / mast / 2.7 | yes (29.4%) | -0.12 | 63% / -63% | never | 40% | 0 (0%) | FAIL | FAIL | FAIL | FAIL |

## Estimator 2: head blobs (spike 6 `dense.py`) (4k)

| run | Spearman raw vs true (front) | error in the hold (front, MAPE / bias) | crowded lag | ranking right | crossings of the crowded line in the hold (share of hold above it) | ranking >=8/10 | crowded <=3 s | no flicker | level right in the hold (bias within 50%) |
|---|---|---|---|---|---|---|---|---|---|
| clear / mast / 2.7 | 0.92 | 4% / +0% | +0.7 s | 98% | 0 (100%) | pass | pass | pass | pass |
| overcast / mast / 2.7 | 0.95 | 6% / -5% | +1.5 s | 98% | 1 (96%) | pass | pass | FAIL | pass |
| haze / mast / 2.7 | 0.76 | 14% / -3% | -1.8 s | 92% | 2 (76%) | pass | pass | FAIL | pass |
| fog / mast / 2.7 | n/a | 60% / -60% | never | 40% | 0 (0%) | FAIL | FAIL | FAIL | FAIL |
| rain / mast / 2.7 | 0.86 | 35% / -35% | never | 93% | 0 (0%) | pass | FAIL | FAIL | pass |
| dusk / mast / 2.7 | 0.90 | 5% / -5% | +1.8 s | 98% | 2 (91%) | pass | pass | FAIL | pass |
| night / mast / 2.7 | 0.64 | 20% / -13% | +8.5 s | 98% | 1 (49%) | pass | FAIL | FAIL | pass |

## Detector: share of the true front-pen count that is detected, by phase (4k)

| run | calm | surge | hold | dispersal | back area calm / hold | seconds per update | updates per s |
|---|---|---|---|---|---|---|---|
| clear / mast / 2.7 | 23.9% | 16.6% | 8.9% | 9.1% | 71% / 101% | 0.38 | 2.6 |
| overcast / mast / 2.7 | 24.2% | 15.7% | 8.9% | 9.7% | 74% / 103% | 0.56 | 1.8 |
| haze / mast / 2.7 | 22.2% | 14.1% | 9.3% | 9.9% | 71% / 102% | 0.36 | 2.8 |
| fog / mast / 2.7 | 1.3% | 1.0% | 1.3% | 1.5% | 53% / 82% | 0.34 | 2.9 |
| rain / mast / 2.7 | 19.0% | 12.9% | 8.9% | 9.6% | 69% / 101% | 0.35 | 2.8 |
| dusk / mast / 2.7 | 32.7% | 19.9% | 11.4% | 11.8% | 77% / 105% | 0.30 | 3.4 |
| night / mast / 2.7 | 29.4% | 18.4% | 10.9% | 11.5% | 74% / 95% | 0.29 | 3.4 |

## Cross-check against the Blender render (spike 5), clear / mast / 2.7 at 4k: detections against the true front-pen count

| true count bin | samples | mean true | mean raw detections | detected share |
|---|---|---|---|---|
| 224-266 | 45 | 227 | 53.3 | 23.5% |
| 266-308 | 6 | 288 | 56.2 | 19.5% |
| 308-350 | 4 | 328 | 55.5 | 16.9% |
| 350-392 | 4 | 368 | 55.0 | 14.9% |
| 392-434 | 7 | 426 | 43.1 | 10.1% |
| 434-476 | 15 | 451 | 43.7 | 9.7% |
| 476-518 | 9 | 497 | 51.3 | 10.3% |
| 518-560 | 60 | 556 | 49.3 | 8.9% |

Spearman true vs raw detections in the front pen: **-0.32** (Blender festival render at 4K: -0.66; clean render: -0.26).

## Timings (4k)

| run | capture + encode (s) | frames written per s | encode (s) | evaluate (s) | capture rate (fps) |
|---|---|---|---|---|---|
| clear / mast / 2.7 | 149 | 4.3 | 42 | 218 | 10 |
| overcast / mast / 2.7 | 108 | 3.5 | 29 | 253 | 6 |
| haze / mast / 2.7 | 89 | 5.7 | 40 | 187 | 6 |
| fog / mast / 2.7 | 74 | 6.1 | 28 | 175 | 6 |
| rain / mast / 2.7 | 98 | 3.9 | 27 | 186 | 6 |
| dusk / mast / 2.7 | 121 | 6.0 | 22 | 168 | 6 |
| night / mast / 2.7 | 63 | 6.5 | 20 | 151 | 6 |

Set total (capture + encode + evaluate): 34.0 min.

# 1080p (secondary)

Secondary: the app's real camera feed is 4K, and at 1080p the detector finds under 5% of the pen, so its verdicts there are marked n/m (not meaningful) and only the head-blob table carries information.

## Estimator 1: the app's detector (`_Detector` + `count_in_areas`) (1080p)

| run | finds >= 5% of the pen when calm | Spearman raw vs true (front) | error in the hold (front, MAPE / bias) | crowded lag | ranking right | crossings of the crowded line in the hold (share of hold above it) | ranking >=8/10 | crowded <=3 s | no flicker | level right in the hold (bias within 50%) |
|---|---|---|---|---|---|---|---|---|---|---|
| clear / mast / 2.7 | NO (0.4%) | 0.81 | 363% / +365% | +0.4 s | 96% | 0 (100%) | n/m | n/m | n/m | n/m |
| overcast / mast / 2.7 | NO (0.5%) | 0.80 | 264% / +264% | +1.3 s | 95% | 1 (96%) | n/m | n/m | n/m | n/m |
| haze / mast / 2.7 | NO (0.1%) | 0.84 | 1411% / +1416% | -8.3 s | 93% | 0 (100%) | n/m | n/m | n/m | n/m |
| fog / mast / 2.7 | NO (0.0%) | 0.33 | 262% / +91% | +7.6 s | 47% | 4 (14%) | n/m | n/m | n/m | n/m |
| rain / mast / 2.7 | NO (0.2%) | 0.85 | 943% / +946% | -8.3 s | 97% | 0 (100%) | n/m | n/m | n/m | n/m |
| dusk / mast / 2.7 | NO (0.8%) | 0.83 | 229% / +230% | +0.1 s | 97% | 0 (100%) | n/m | n/m | n/m | n/m |
| night / mast / 2.7 | NO (0.8%) | 0.82 | 247% / +248% | +0.4 s | 97% | 0 (100%) | n/m | n/m | n/m | n/m |
| clear / low 8 m / 2.7 | NO (0.0%) | 0.85 | 10315% / +10344% | -0.2 s | 98% | 0 (100%) | n/m | n/m | n/m | n/m |
| clear / drone 40 m / 2.7 | NO (0.4%) | 0.80 | 302% / +302% | -2.6 s | 98% | 0 (100%) | n/m | n/m | n/m | n/m |
| clear / mast / 1.5 | NO (3.1%) | 0.51 | 30% / -30% | +12.9 s | 56% | 2 (8%) | n/m | n/m | n/m | n/m |
| clear / mast / 4.0 | NO (0.0%) | 0.80 | 13827% / +13989% | -0.4 s | 93% | 0 (100%) | n/m | n/m | n/m | n/m |

## Estimator 2: head blobs (spike 6 `dense.py`) (1080p)

| run | Spearman raw vs true (front) | error in the hold (front, MAPE / bias) | crowded lag | ranking right | crossings of the crowded line in the hold (share of hold above it) | ranking >=8/10 | crowded <=3 s | no flicker | level right in the hold (bias within 50%) |
|---|---|---|---|---|---|---|---|---|---|
| clear / mast / 2.7 | 0.79 | 6% / +2% | -2.3 s | 95% | 0 (100%) | pass | pass | pass | pass |
| overcast / mast / 2.7 | 0.94 | 14% / -4% | +4.9 s | 99% | 1 (72%) | pass | FAIL | FAIL | pass |
| haze / mast / 2.7 | 0.55 | 60% / -60% | never | 41% | 0 (0%) | FAIL | FAIL | FAIL | FAIL |
| fog / mast / 2.7 | n/a | 60% / -60% | never | 41% | 0 (0%) | FAIL | FAIL | FAIL | FAIL |
| rain / mast / 2.7 | 0.47 | 59% / -59% | never | 45% | 0 (0%) | FAIL | FAIL | FAIL | FAIL |
| dusk / mast / 2.7 | 0.84 | 11% / +6% | -2.3 s | 97% | 1 (98%) | pass | pass | FAIL | pass |
| night / mast / 2.7 | 0.31 | 42% / -8% | -2.9 s | 79% | 1 (48%) | FAIL | pass | FAIL | pass |
| clear / low 8 m / 2.7 | 0.54 | 22% / +8% | +2.2 s | 95% | 5 (76%) | pass | pass | FAIL | pass |
| clear / drone 40 m / 2.7 | 0.52 | 60% / -60% | +21.1 s | 47% | 0 (0%) | FAIL | FAIL | FAIL | FAIL |
| clear / mast / 1.5 | 0.83 | 14% / +0% | +0.3 s | 83% | 3 (72%) | pass | pass | FAIL | pass |
| clear / mast / 4.0 | 0.21 | 47% / +12% | -3.1 s | 95% | 6 (52%) | pass | pass | FAIL | pass |

## Detector: share of the true front-pen count that is detected, by phase (1080p)

| run | calm | surge | hold | dispersal | back area calm / hold | seconds per update | updates per s |
|---|---|---|---|---|---|---|---|
| clear / mast / 2.7 | 0.4% | 0.2% | 1.7% | 1.8% | 26% / 52% | 0.12 | 8.4 |
| overcast / mast / 2.7 | 0.5% | 0.2% | 1.9% | 2.0% | 29% / 55% | 0.15 | 6.8 |
| haze / mast / 2.7 | 0.1% | 0.2% | 2.2% | 2.3% | 27% / 52% | 0.09 | 10.9 |
| fog / mast / 2.7 | 0.0% | 0.0% | 0.1% | 0.1% | 19% / 40% | 0.09 | 11.6 |
| rain / mast / 2.7 | 0.2% | 0.3% | 2.2% | 2.3% | 28% / 52% | 0.10 | 10.1 |
| dusk / mast / 2.7 | 0.8% | 0.6% | 2.9% | 3.1% | 32% / 56% | 0.09 | 10.8 |
| night / mast / 2.7 | 0.8% | 0.5% | 2.9% | 3.2% | 29% / 51% | 0.09 | 10.9 |
| clear / low 8 m / 2.7 | 0.0% | 0.1% | 1.4% | 1.5% | 17% / 44% | 0.10 | 10.0 |
| clear / drone 40 m / 2.7 | 0.4% | 0.6% | 1.7% | 2.0% | 9% / 30% | 0.10 | 10.2 |
| clear / mast / 1.5 | 3.1% | 2.1% | 2.2% | 3.0% | 27% / 47% | 0.10 | 10.2 |
| clear / mast / 4.0 | 0.0% | 0.1% | 1.3% | 1.9% | 24% / 48% | 0.09 | 10.7 |

## Cross-check against the Blender render (spike 5), clear / mast / 2.7 at 1080p: detections against the true front-pen count

| true count bin | samples | mean true | mean raw detections | detected share |
|---|---|---|---|---|
| 224-266 | 45 | 227 | 0.6 | 0.3% |
| 266-308 | 6 | 288 | 0.0 | 0.0% |
| 308-350 | 4 | 328 | 0.5 | 0.2% |
| 350-392 | 4 | 368 | 0.2 | 0.1% |
| 392-434 | 7 | 426 | 3.9 | 0.9% |
| 434-476 | 15 | 451 | 7.7 | 1.7% |
| 476-518 | 9 | 497 | 7.1 | 1.4% |
| 518-560 | 60 | 556 | 9.7 | 1.7% |

Spearman true vs raw detections in the front pen: **0.81** (Blender festival render at 4K: -0.66; clean render: -0.26).

## Timings (1080p)

| run | capture + encode (s) | frames written per s | encode (s) | evaluate (s) | capture rate (fps) |
|---|---|---|---|---|---|
| clear / mast / 2.7 | 44 | 15.7 | 12 | 70 | 10 |
| overcast / mast / 2.7 | 40 | 16.7 | 10 | 77 | 10 |
| haze / mast / 2.7 | 39 | 16.4 | 10 | 50 | 10 |
| fog / mast / 2.7 | 38 | 17.1 | 11 | 47 | 10 |
| rain / mast / 2.7 | 44 | 15.6 | 12 | 64 | 10 |
| dusk / mast / 2.7 | 44 | 13.9 | 10 | 50 | 10 |
| night / mast / 2.7 | 39 | 15.7 | 9 | 54 | 10 |
| clear / low 8 m / 2.7 | 38 | 17.1 | 11 | 53 | 10 |
| clear / drone 40 m / 2.7 | 40 | 16.7 | 11 | 40 | 10 |
| clear / mast / 1.5 | 52 | 11.8 | 11 | 48 | 10 |
| clear / mast / 4.0 | 40 | 15.7 | 11 | 49 | 10 |

Set total (capture + encode + evaluate): 17.7 min.

## Files

Per run `data/sim/<run>/` (git-ignored): `video.mp4`, `truth.csv`, `people.jsonl`, `areas.json`, `scenario.json`, `results.json`, `series_<estimator>.csv/png`, `hold_frame.jpg` (the frames themselves are deleted after evaluation). Here `sim/bench/evidence/`: `matrix_4k.png`, `matrix_1080p.png`, `series_*` plots, `frame_<run>.jpg` (hold phase, t = 28 s).