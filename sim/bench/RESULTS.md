# Benchmark results: the app's camera counter against exact truth in the simulator

Everything below is measured on COMPUTER-GENERATED footage (`sim/`), 45 s per run: 10 s calm (front pen at 40% of its packed count, back area 606), 10 s surge, 15 s packed hold (back area 270: the pen fills from the back area, people walk at 1.6x speed), 10 s dispersal of a quarter of the pen. Frames at 10 per second, estimators sampled about 3 per second (every 3rd frame). Truth is exact: a person counts for a zone when their feet are inside its ground polygon (`count`), `visible` counts the ones whose head shows in the id pass. Both estimators are scored against `count`.

Settings: detector = the app's real `_Detector` + `count_in_areas` + `Smoother(7)` with the settings of `app/config/camera.json` (yolo11n, 640 px tiles upscaled to 960, conf 0.25, tile and conf from `ZoneCounter` defaults), box centres tested against the zone polygon lifted to 0.9 m, scale (people per detection) fitted on the calm phase only. Head blobs = `spikes/6-dense-measure/dense.py` defaults, piecewise-linear map through 4 labelled frames of the same run (t = 5, 15, 27 and 43 s, true counts from truth.csv, no empty-site frame), then `Smoother(7)`. Neither estimator was changed or tuned for the simulator.

Bars: ranking right in 8 of 10 samples (fuller zone by truth is fuller by estimate); crowded line (85% of the packed count) crossed within 3 s of the truth; no crossings of that line during the hold. 'no flicker' is marked FAIL when the estimate never gets near the line (0 crossings because it is always far below).

## Estimator 1: the app's detector (`_Detector` + `count_in_areas`)

| run | Spearman raw vs true (front) | error in the hold (front, MAPE / bias) | crowded lag | ranking right | crossings of the crowded line in the hold (share of hold above it) | ranking >=8/10 | crowded <=3 s | no flicker | level right in the hold (bias within 50%) |
|---|---|---|---|---|---|---|---|---|---|
| clear / mast / 2.7 | 0.81 | 363% / +365% | +0.4 s | 96% | 0 (100%) | pass | pass | pass | FAIL |
| overcast / mast / 2.7 | 0.80 | 264% / +264% | +1.3 s | 95% | 1 (96%) | pass | pass | FAIL | FAIL |
| haze / mast / 2.7 | 0.84 | 1411% / +1416% | -8.3 s | 93% | 0 (100%) | pass | pass | pass | FAIL |
| fog / mast / 2.7 | 0.33 | 262% / +91% | +7.6 s | 47% | 4 (14%) | FAIL | FAIL | FAIL | FAIL |
| rain / mast / 2.7 | 0.85 | 943% / +946% | -8.3 s | 97% | 0 (100%) | pass | pass | pass | FAIL |
| dusk / mast / 2.7 | 0.83 | 229% / +230% | +0.1 s | 97% | 0 (100%) | pass | pass | pass | FAIL |
| night / mast / 2.7 | 0.82 | 247% / +248% | +0.4 s | 97% | 0 (100%) | pass | pass | pass | FAIL |
| clear / low 8 m / 2.7 | 0.85 | 10315% / +10344% | -0.2 s | 98% | 0 (100%) | pass | pass | pass | FAIL |
| clear / drone 40 m / 2.7 | 0.80 | 302% / +302% | -2.6 s | 98% | 0 (100%) | pass | pass | pass | FAIL |
| clear / mast / 1.5 | 0.51 | 30% / -30% | +12.9 s | 56% | 2 (8%) | FAIL | FAIL | FAIL | pass |
| clear / mast / 4.0 | 0.80 | 13827% / +13989% | -0.4 s | 93% | 0 (100%) | pass | pass | pass | FAIL |
| clear / mast / 2.7 at 4K | -0.32 | 62% / -62% | never | 41% | 0 (0%) | FAIL | FAIL | FAIL | FAIL |

## Estimator 2: head blobs (spike 6 `dense.py`)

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
| clear / mast / 2.7 at 4K | 0.92 | 4% / +0% | +0.7 s | 98% | 0 (100%) | pass | pass | pass | pass |

## Detector: share of the true front-pen count that is detected, by phase (raw detections / true people)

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
| clear / mast / 2.7 at 4K | 23.9% | 16.6% | 8.9% | 9.1% | 71% / 101% | 0.38 | 2.6 |

## Cross-check against the Blender render (spike 5): detections against the true front-pen count, clear / mast / 2.7 at 1080p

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

## Cross-check against the Blender render (spike 5): detections against the true front-pen count, clear / mast / 2.7 at 4K (the resolution of the Blender render)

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

## Timings

| run | capture (s) | frames written per s | encode (s) | evaluate (s) |
|---|---|---|---|---|
| clear / mast / 2.7 | 44 | 15.7 | 12 | 70 |
| overcast / mast / 2.7 | 40 | 16.7 | 10 | 77 |
| haze / mast / 2.7 | 39 | 16.4 | 10 | 50 |
| fog / mast / 2.7 | 38 | 17.1 | 11 | 47 |
| rain / mast / 2.7 | 44 | 15.6 | 12 | 64 |
| dusk / mast / 2.7 | 44 | 13.9 | 10 | 50 |
| night / mast / 2.7 | 39 | 15.7 | 9 | 54 |
| clear / low 8 m / 2.7 | 38 | 17.1 | 11 | 53 |
| clear / drone 40 m / 2.7 | 40 | 16.7 | 11 | 40 |
| clear / mast / 1.5 | 52 | 11.8 | 11 | 48 |
| clear / mast / 4.0 | 40 | 15.7 | 11 | 49 |
| clear / mast / 2.7 at 4K | 149 | 4.3 | 42 | 218 |

Whole matrix, wall clock: 23.8 min. GPU: ANGLE (NVIDIA, NVIDIA GeForce RTX 4050 Laptop GPU (0x000028E1) Direct3D11 vs_5_0 ps_5_0, D3D11)

## Files

Per run `data/sim/<run>/` (git-ignored): frames, `video.mp4`, `truth.csv`, `people.jsonl`, `areas.json`, `scenario.json`, `results.json`, `series_<estimator>.csv/png`. Here `sim/bench/evidence/`: `matrix.png`, `series_*` plots, `frame_<run>.jpg` (hold phase, t = 28 s).