# What the KPIs say about the whole-model runs

Date 2026-12-22. Data: existing runs, no new simulations. Car-ahead tests (81 TASC + 51 Euro NCAP), Detector 3 (L4DR), all four errors at 1x, HiDrive, seeds 0 to 19.
These are simulation results with our error model, not a crash risk on real roads.

| Set | Grid(s) | Runs | Crashes |
|---|---|---|---|
| Perfect sensor | `sensor_breakdown_vanish_ccr`, `hidrive_none` | 132 | 0 |
| AEB forgets the lost car | `sensor_breakdown_vanish_all` | 2,640 | 112 (4.2%) |
| AEB remembers it | `sensor_breakdown_ccr` (seeds 0-9) + `confirm_all_ccr` (seeds 10-19) | 2,640 | 62 (2.3%) |

## Main result

Crashes are concentrated in a few tests, and how a test goes with a perfect sensor only partly tells you which ones.
The best single explanation is the closing speed at the moment the AEB should brake: the faster the two cars close, the more a short loss of the car ahead costs.
(This explanation was found after looking at the table below, so it is a hypothesis to test, not a planned result.)

## 1. Concentration (AEB forgets)

- 15 of 132 tests hold 51% of the 112 crashes; 71 tests never crash; 61 crash at least once.
- Near misses (no crash, smallest true gap under 1 m): 29 runs when the AEB forgets, 32 when it remembers. So near misses are fewer than crashes.

## 2. Rank correlations with the crash rate per test

Spearman, 132 tests. 95% CI from 10,000 bootstrap samples that resample tests and, inside each test, its 20 runs.

| Measured with a perfect sensor | AEB forgets | AEB remembers |
|---|---|---|
| Smallest gap | -0.15 [-0.31, 0.05] | -0.40 [-0.49, -0.21] |
| Smallest TTC | -0.38 [-0.48, -0.16] | -0.36 [-0.47, -0.16] |
| Our speed when the AEB starts braking | 0.32 [0.10, 0.43] | 0.28 [0.09, 0.41] |
| Closing speed when the AEB starts braking | 0.44 [0.20, 0.52] | 0.17 [0.01, 0.32] |

The two requested ones are the first two rows. The smallest gap does not clearly predict crashes when the AEB forgets (the interval includes 0); the smallest TTC does, but weakly.
Resampling the runs adds noise to every test's crash rate, which pulls the correlation towards 0; that is why some point estimates lie near the edge of their interval. Intervals that resample tests only are in `numbers.json`.

## 3. The 15 high-crash tests against the 71 that never crash

Median [25%, 75%] over tests.

| | 15 high-crash tests | 71 never crash | all 132 |
|---|---|---|---|
| Tests | 15 | 71 | 132 |
| TASC real crash | 8 | 44 | 81 |
| NCAP standing (CCRs) | 4 | 6 | 15 |
| NCAP slower (CCRm) | 2 | 11 | 18 |
| NCAP braking (CCRb) | 1 | 10 | 18 |
| Our speed when the perfect-sensor AEB starts braking (km/h) | 67.24 [47.54, 74.99] | 46.79 [43.93, 50.71] | 47.34 [44.52, 61.21] |
| Closing speed at that moment (km/h) | 39.92 [30.45, 48.78] | 21.00 [19.59, 27.04] | 22.76 [19.92, 29.92] |
| Distance to the car ahead at that moment (m) | 19.18 [18.54, 23.73] | 14.74 [13.58, 16.46] | 14.97 [14.50, 18.54] |
| TTC at that moment (s) | 1.55 [1.41, 1.68] | 1.62 [1.54, 1.74] | 1.62 [1.53, 1.71] |
| Our speed at the start (km/h) | 65.20 [47.77, 75.00] | 44.53 [42.67, 50.00] | 46.45 [43.35, 60.48] |
| Speed of the car ahead at the start (km/h) | 34.46 [10.00, 52.68] | 34.44 [30.00, 34.56] | 34.46 [27.07, 42.50] |
| Car ahead brakes during the test | 9 of 15 | 54 of 71 | 99 of 132 |
| Side offset of the car ahead at the start, absolute (m) | 0.26 [0.03, 0.45] | 0.45 [0.04, 0.47] | 0.45 [0.05, 0.53] |
| Distance at the start (m) | 49.71 [33.18, 62.51] | 24.98 [24.39, 34.03] | 26.80 [24.69, 34.35] |
| TTC at the start (s) | 6.47 [4.70, 7.55] | 7.12 [6.01, 7.85] | 6.84 [5.88, 7.94] |
| Smallest gap, perfect sensor (m) | 3.68 [2.13, 4.52] | 3.97 [3.19, 4.71] | 3.79 [2.95, 4.63] |
| Smallest TTC, perfect sensor (s) | 0.93 [0.76, 1.03] | 1.12 [1.01, 1.21] | 1.06 [0.94, 1.16] |

What stands out: the high-crash tests are faster (about 67 against 47 km/h when the AEB starts braking) and close in about twice as fast (40 against 21 km/h).
The perfect-sensor AEB still starts braking at about the same TTC (1.55 against 1.62 s), but further away (19 against 15 m).
Losing the car for the same 0.5 s then costs about 5.5 m of closing at 40 km/h, against 3 m at 21 km/h.
Most high-crash tests are TASC (8) and NCAP standing car (4). The side offset is not larger in the high-crash tests.

## Not measured

- When the car ahead enters the sensor's field of view: our pipeline has no field-of-view limit. In every error run the car ahead is in the sensor stream from the first step. HiDrive may apply its own limit, but its files are protected and were not read.
- The speed of the car ahead is rebuilt from the logged true range and bearing. Checked on the 51 NCAP tests, where the scenario sets it: largest difference 1.4e-05 km/h.

## Checks against the run logs

Every run folder was read (`summary.json`, `metrics.csv.gz`, `config.json`, and for the geometry `ego.csv.gz` and `observations.csv.gz`).

| Set | Runs | Failed | Crash flag: summary vs per-step log | Crash flag: summary vs grid table | Smallest gap, largest difference | Memory setting in config |
|---|---|---|---|---|---|---|
| perfect | 132 | 0 | 0 differ | 0 differ | 0.0 m | ['[]'] |
| forgets | 2640 | 0 | 0 differ | 0 differ | 0.0 m | ["['vanish']"] |
| remembers | 2640 | 0 | 0 differ | 0 differ | 0.0 m | ["['predict']"] |

Correction: an earlier quick look (2026-12-21, in chat) mixed `sensor_breakdown_vanish_all` with `confirm_all_ccr` and reported 3,960 runs, 148 crashes, 179 near misses and 14 tests. Those numbers are wrong; the ones above replace them.

Files: `analysis.py` (reruns everything), `numbers.json`, `per_test.csv`, `crash_rate_vs_kpi.png`.
