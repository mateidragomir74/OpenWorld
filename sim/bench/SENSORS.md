# Sensor benchmark: payments and app GPS (simulated)

Payments and app-GPS benchmark matrix: the same estimators and bars over different simulated evenings. Entries with a "run" reuse that entry's simulated run and only change the estimator settings (--est).

Every run is a simulated crowd (sim/tools/headless.mjs); truth is exact. Estimators are the app's own code, settings in sim/bench/benchmarks/*.json. Cell = verdict and measured value. Regenerate: `python sim/bench/sensors.py matrix`.

## Bench: organizer

What the organizer screen relies on: which area is fuller, a crowded flag in time that does not flicker, and idle bars flagged without false alarms. Bars set on 11 Dec before the first scoring run.

| run | passes | gps_ranking | gps_front_error | gps_crowded_flag | gps_no_flicker | pay_enough_data | pay_idle_flag | pay_false_idle |
|---|---|---|---|---|---|---|---|---|
| standard_45s | 1/7 | FAIL 0.39 | FAIL 65.78 | FAIL (never flagged) | FAIL (never flagged) | FAIL 3 | FAIL (not exercised) | ok 0 |
| evening | 3/7 | FAIL 0.19 | FAIL 71.34 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | ok 0 |
| evening_hold600 | 3/7 | FAIL 0.11 | FAIL 71.82 | FAIL (never flagged) | FAIL (never flagged) | ok 84 | ok 40 | ok 0 |
| evening_app10 | 3/7 | FAIL 0.22 | FAIL 71.16 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | ok 0 |
| evening_app50 | 3/7 | FAIL 0.19 | FAIL 72.1 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | ok 0 |
| evening_poor_gps | 3/7 | FAIL 0.19 | FAIL 90.24 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | ok 0 |
| evening_interval60 | 3/7 | FAIL 0.19 | FAIL 70.38 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | ok 0 |
| evening_slow_service | 1/7 | FAIL 0.19 | FAIL 70.55 | FAIL (never flagged) | FAIL (never flagged) | FAIL 8 | ok 1 | FAIL 155 |
| evening_seed3 | 3/7 | FAIL 0.19 | FAIL 70.78 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 37 | ok 0 |
| evening_gps_3m | 6/7 | ok 0.99 | ok 15.42 | ok 11 | FAIL 6 | ok 41 | ok 33 | ok 0 |
| evening_gps_ideal | 7/7 | ok 0.99 | ok 2.63 | ok 9 | ok 0 | ok 41 | ok 33 | ok 0 |
| evening_soft | 3/7 | FAIL 0.19 | FAIL 80.89 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | ok 0 |
| evening_win30 | 3/7 | FAIL 0.19 | FAIL 71.38 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | ok 0 |
| evening_pay_rate | 1/7 | FAIL 0.19 | FAIL 71.34 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | FAIL 99 | FAIL 5 |

Bars:

- `gps_ranking`: App GPS puts the front pen and the back area in the right order (fuller first) at least 8 seconds in 10 (min 0.8)
- `gps_front_error`: App GPS front-pen headcount within 25% on average while packed (max 25)
- `gps_crowded_flag`: App GPS raises the front crowded flag at most 30 s after the truth (max 30)
- `gps_no_flicker`: Once raised, the crowded flag does not drop while the pen stays packed (max 0)
- `pay_enough_data`: At least 10 payments at each bar, enough to judge (min 10)
- `pay_idle_flag`: A bar whose queue has emptied is flagged idle within 90 s (needs at least one idle spell of 30 s or more) (max 90)
- `pay_false_idle`: No idle flag while people queue (30 s grace after a queue forms) (max 0)

## Bench: strict

Tighter bars, as a city safety office might set them: a 10 s crowded flag, 10% headcount error, idle bars within 45 s. Same estimators as 'organizer'. Set on 11 Dec before the first scoring run.

| run | passes | gps_ranking | gps_front_error | gps_back_error | gps_crowded_flag | gps_no_flicker | pay_enough_data | pay_idle_flag | pay_false_idle |
|---|---|---|---|---|---|---|---|---|---|
| standard_45s | 1/8 | FAIL 0.39 | FAIL 65.78 | FAIL 30.66 | FAIL (never flagged) | FAIL (never flagged) | FAIL 3 | FAIL (not exercised) | ok 0 |
| evening | 2/8 | FAIL 0.19 | FAIL 71.34 | FAIL 15.18 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | FAIL 3 |
| evening_hold600 | 3/8 | FAIL 0.11 | FAIL 71.82 | ok 14.5 | FAIL (never flagged) | FAIL (never flagged) | ok 84 | ok 40 | FAIL 1 |
| evening_app10 | 2/8 | FAIL 0.22 | FAIL 71.16 | FAIL 16.14 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | FAIL 3 |
| evening_app50 | 3/8 | FAIL 0.19 | FAIL 72.1 | ok 11.48 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | FAIL 3 |
| evening_poor_gps | 2/8 | FAIL 0.19 | FAIL 90.24 | FAIL 15.88 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | FAIL 3 |
| evening_interval60 | 3/8 | FAIL 0.19 | FAIL 70.38 | ok 14.62 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | FAIL 3 |
| evening_slow_service | 1/8 | FAIL 0.19 | FAIL 70.55 | FAIL 16.87 | FAIL (never flagged) | FAIL (never flagged) | FAIL 8 | ok 1 | FAIL 170 |
| evening_seed3 | 2/8 | FAIL 0.19 | FAIL 70.78 | FAIL 19.35 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 37 | FAIL 5 |
| evening_gps_3m | 4/8 | ok 0.99 | FAIL 15.42 | ok 11.93 | FAIL 11 | FAIL 6 | ok 41 | ok 33 | FAIL 3 |
| evening_gps_ideal | 7/8 | ok 0.99 | ok 2.63 | ok 6.46 | ok 9 | ok 0 | ok 41 | ok 33 | FAIL 3 |
| evening_soft | 3/8 | FAIL 0.19 | FAIL 80.89 | ok 13.73 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | FAIL 3 |
| evening_win30 | 2/8 | FAIL 0.19 | FAIL 71.38 | FAIL 15.08 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | ok 33 | FAIL 3 |
| evening_pay_rate | 1/8 | FAIL 0.19 | FAIL 71.34 | FAIL 15.18 | FAIL (never flagged) | FAIL (never flagged) | ok 41 | FAIL 99 | FAIL 20 |

Bars:

- `gps_ranking`: Front and back in the right order at least 19 seconds in 20 (min 0.95)
- `gps_front_error`: Front-pen headcount within 10% while packed (max 10)
- `gps_back_error`: Back-area headcount within 15% throughout (max 15)
- `gps_crowded_flag`: Crowded flag within 10 s of the truth, and not more than 10 s early (max 10, max_early_s 10)
- `gps_no_flicker`: No flicker of the crowded flag while packed (max 0)
- `pay_enough_data`: At least 10 payments at each bar (min 10)
- `pay_idle_flag`: An emptied bar flagged idle within 45 s (max 45)
- `pay_false_idle`: No idle flag while people queue (15 s grace) (max 0)

## Diagnostics (first bench's settings)

| run | app coverage | mean active phones | front MAPE hold % | front bias hold % | back MAPE % | payments bar1/bar2 | GPS fixes ignored |
|---|---|---|---|---|---|---|---|
| standard_45s | 0.23 | 239.1 | 65.78 | -65.75 | 30.66 | 5/3 | 0 |
| evening | 0.21 | 267.5 | 71.34 | -71.34 | 15.18 | 62/41 | 0 |
| evening_hold600 | 0.20 | 256.4 | 71.82 | -71.82 | 14.5 | 104/84 | 0 |
| evening_app10 | 0.07 | 90.4 | 71.16 | -71.16 | 16.14 | 62/41 | 0 |
| evening_app50 | 0.34 | 429.2 | 72.1 | -72.1 | 11.48 | 62/41 | 0 |
| evening_poor_gps | 0.21 | 267.5 | 90.24 | -90.24 | 15.88 | 62/41 | 162 |
| evening_interval60 | 0.21 | 254.3 | 70.38 | -70.38 | 14.62 | 62/41 | 0 |
| evening_slow_service | 0.21 | 267.5 | 70.55 | -70.55 | 16.87 | 15/8 | 0 |
| evening_seed3 | 0.20 | 258.3 | 70.78 | -70.78 | 19.35 | 60/41 | 0 |
| evening_gps_3m | 0.21 | 267.5 | 15.42 | -15.42 | 11.93 | 62/41 | 0 |
| evening_gps_ideal | 0.21 | 267.5 | 2.63 | 2.57 | 6.46 | 62/41 | 0 |
| evening_soft | 0.21 | 267.5 | 80.89 | -80.89 | 13.73 | 62/41 | 0 |
| evening_win30 | 0.21 | 265.8 | 71.38 | -71.38 | 15.08 | 62/41 | 0 |
| evening_pay_rate | 0.21 | 267.5 | 71.34 | -71.34 | 15.18 | 62/41 | 0 |

## Entries

- `standard_45s`: {"scenario": "sim/bench/scenarios/standard_45s.json"}
- `evening`: {"scenario": "sim/bench/scenarios/evening.json"}
- `evening_hold600`: {"scenario": "sim/bench/scenarios/evening.json", "phases": {"hold": 600}}
- `evening_app10`: {"scenario": "sim/bench/scenarios/evening.json", "set": {"sensors.gps.app_share": 0.1}}
- `evening_app50`: {"scenario": "sim/bench/scenarios/evening.json", "set": {"sensors.gps.app_share": 0.5}}
- `evening_poor_gps`: {"scenario": "sim/bench/scenarios/evening.json", "set": {"sensors.gps.accuracy_m.open": 10, "sensors.gps.accuracy_m.dense": 30}}
- `evening_interval60`: {"scenario": "sim/bench/scenarios/evening.json", "set": {"sensors.gps.interval_s": 60}}
- `evening_slow_service`: {"scenario": "sim/bench/scenarios/evening.json", "set": {"initial.serviceMin": 20, "initial.serviceMax": 70}}
- `evening_seed3`: {"scenario": "sim/bench/scenarios/evening.json", "set": {"seed": 3}}
- `evening_gps_3m`: {"scenario": "sim/bench/scenarios/evening.json", "note": "good GPS everywhere (3 m, as in open sky with a recent phone)", "set": {"sensors.gps.accuracy_m.open": 3, "sensors.gps.accuracy_m.dense": 3}}
- `evening_gps_ideal`: {"scenario": "sim/bench/scenarios/evening.json", "note": "control: near-perfect GPS (0.5 m, no outliers): checks the pipeline, not a realistic phone", "set": {"sensors.gps.accuracy_m.open": 0.5, "sensors.gps.accuracy_m.dense": 0.5, "sensors.gps.outlier_share": 0, "sensors.gps.reported_accuracy_noise": 0}}
- `evening_soft`: {"run": "evening", "est": {"gps.assign": "soft"}}
- `evening_win30`: {"run": "evening", "est": {"gps.window_s": 30}}
- `evening_pay_rate`: {"run": "evening", "est": {"payments.rule": "rate"}}
