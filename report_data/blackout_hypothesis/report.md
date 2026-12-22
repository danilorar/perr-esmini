# Blackout hypothesis: results (2026-12-22)

Simulation with one forced blackout of the car ahead, HiDrive, AEB forgets the lost car. This shows where the AEB is
fragile; it is not a crash risk on real roads. Prediction and rules were written before the runs: `prediction.md`.
Numbers: `numbers.json`. Rerun: `.venv/bin/python output/blackout_hypothesis/analysis.py`.

## In plain words

1. Faster closing means a shorter blackout is enough to cause a crash. This holds clearly over the 9 constant-speed tests.
2. The simple stopping model only fits once we use the braking while still closing in. That variant was chosen after seeing the
   results, so it is post-hoc.
3. April's Markov detection model, run over these crash maps, predicts the crashes of the detection-alone Monte Carlo runs well.
   It gets 219 of 220 runs right, one by one, and the pooled count within the factor-of-2 rule. The one miss is a loss longer than
   the map.

## Sanity checks (all passed)

| Check | Result |
|---|---|
| Runs, failed | 5,731, 0 failed |
| No-blackout runs vs perfect-sensor runs | no crash, same trigger time and same smallest gap, in all 11 tests |
| Crash map cells vs run folders | identical |
| A longer blackout never turns a crash back into no crash | 0 cases |
| Last start column (0.5 s after trigger) free of crashes | yes, in all 11 tests |
| Miss rate recomputed along the path vs logged in the detection runs | same (largest difference 0.0005) |
| Detection-alone runs, seeds 0-9 and 10-19 | same settings (seeds 10-19 are `confirm_ccr` group `vanish_hidrive_l4dr_detection_1x`) |

The grid runs used uncommitted files (the new plugin), so the pipeline flags them against commit 12cd49f.

## 1. L* against closing speed

| Test | Closing (km/h) | TTC at trigger (s) | L* (s) | Model, pre-registered (s) | Model, post-hoc (s) |
|---|---|---|---|---|---|
| CCRs v10 | 10 | 2.31 | 1.8 | 1.99 | 1.88 |
| CCRm v30 | 10 | 2.51 | 2.0 | 1.60 | 1.99 |
| CCRs v20 | 20 | 1.58 | 0.7 | 1.14 | 1.03 |
| CCRs v30 | 30 | 1.46 | 0.5 | 0.88 | 0.78 |
| CCRm v50 | 30 | 1.72 | 0.8 | -0.08 | 0.75 |
| CCRs v40 | 40 | 1.49 | 0.5 | 0.76 | 0.66 |
| CCRs v50 | 50 | 1.51 | 0.4 | 0.64 | 0.54 |
| CCRm v70 | 50 | 1.71 | 0.6 | -0.39 | 0.56 |
| CCRm v80 | 60 | 1.75 | 0.5 | -0.46 | 0.51 |
| CCRb v50 (braking lead) | 19 | 2.04 | 0.3 | 1.72 | 1.66 |
| TASC 1582583 (braking lead) | 28 | 1.88 | 0.4 | 1.30 | 1.31 |

- **Trend:** Spearman rho = -0.78, 95% bootstrap CI [-0.97, -0.23], 9 tests. The interval excludes 0, so by the rule written
  beforehand the trend holds.
- **Worst start:** in every constant-speed test, the shortest crashing blackout starts 0.01 to 0.09 s before the trigger, as
  predicted.
- **Pre-registered model:** 3 of 9 tests are within 0.3 s.
  - CCRs: the measured L* is 0.19 to 0.44 s below the model, as predicted (the model ignores the time from trigger to full braking).
  - CCRm: the model is far off and even negative. The reason is the deceleration we measured. HiDrive brakes hard (about 5.3 m/s²)
    until our speed matches the lead's, then slows gently (1 m/s²) to a stop. The mean over the whole braking time includes that
    gentle tail, which has nothing to do with avoiding the crash.
- **Post-hoc model** (same formula, deceleration averaged only while still closing in): 8 of 9 tests are within 0.3 s. This is
  chosen after seeing the results, so it is an explanation to test, not a confirmed result.
- **Braking leads:** L* is 0.9 to 1.4 s below the model. The model assumes a lead at constant speed, so it does not apply here.

**What the crash maps show** (`crash_maps.png`; a description, not a tested claim):
- The edge on the left of each red area is a diagonal of slope -1. So what decides the crash is when the car comes back, not how
  long it was gone. If it is still hidden shortly after the trigger, the AEB brakes too late.
- To the right of the trigger is a second region. A loss after braking has started (about 0.35 to 1.1 s long, depending on the
  test) makes the AEB that forgets let go of the brake.

## 2. Step 4: April's Markov detection model over the maps

The prediction uses the model's own miss and recovery probabilities at each 0.1 s frame along each test's path.

**(a) Per run, 220 detection-alone runs (11 tests x 20 seeds):**

| | Map says crash | Map says no crash |
|---|---|---|
| Crashed | 10 | 1 |
| No crash | 0 | 209 |

The one mismatch:

| Test | Seed | Actual | Map | Loss start (s from trigger) | Length (s) | Several losses close together |
|---|---|---|---|---|---|---|
| CCRs v20 | 13 | crash | no crash | -2.26 | 3.3 | no (this was the only loss) |

Why the map got it wrong:
- This loss starts before the map window and is longer than the 2 s the map covers. The car only comes back 1.0 s after the trigger.
- The rule written beforehand cut it to the 2 s cell that starts at -2.0 s. That cell ends right at the trigger, so the map says
  no crash.
- So it is a limit of the map's size, not of the model. In none of the 220 runs did several losses close together cause a crash on
  their own.

Post-hoc check: count a loss longer than 2 s as a crash if it fully covers a crash cell. Then all 220 runs are right (11 / 0 / 0 /
209), and the pooled prediction rises from 4.3 to 5.3.

**(b) Per test and the factor-of-2 rule:**

| Test | Predicted | Observed (20 runs) | 95% CI |
|---|---|---|---|
| CCRs v10 | 0.07% | 0 | 0-17% |
| CCRs v20 | 0.9% | 1 | 0.1-25% |
| CCRs v30 | 1.5% | 0 | 0-17% |
| CCRs v40 | 2.8% | 1 | 0.1-25% |
| CCRs v50 | 5.2% | 2 | 1.2-32% |
| CCRm v30 | 0.02% | 0 | 0-17% |
| CCRm v50 | 1.0% | 0 | 0-17% |
| CCRm v70 | 4.0% | 0 | 0-17% |
| CCRm v80 | 6.4% | 2 | 1.2-32% |
| CCRb v50 (braking) | 2.5% | 2 | 1.2-32% |
| TASC 1582583 (braking) | 3.3% | 3 | 3.2-38% |

- **Pooled over the 9 constant-speed tests:** 4.3 crashes predicted, 6 observed out of 180 runs. The ratio of 1.4 is within the
  factor of 2.
- **Per test:** with 20 runs, no single test can decide it. So by the rule written beforehand, the loss window explains the crashes.
- **Caveat:** 6 crashes is a small number. "Within a factor of 2" is a weak test with so few crashes; the run-by-run table (a) is
  the stronger evidence.
- **Braking leads** (shown separately, not part of the rule): 1.2 predicted, 5 observed out of 40. That is about 4 times more crashes
  than predicted. Following the rule, this is reported without searching for an explanation in this step.

## What this means for the report

- The error model (April's detection Markov chain) and the falsification map connect.
- The map shows which losses crash: a loss covering a short time right after the AEB trigger.
- The Markov chain gives how likely such a loss is along each test's path. Together they reproduce the Monte Carlo result run by
  run, without rerunning the Monte Carlo.
- This is the importance-sampling idea in small: find the failure region first, then weigh it by the model's probability.

## Follow-up checks (2026-12-22): more seeds and a longer map

Details and the rules written before each run: `braking_check/findings.md`.

- **Braking-lead excess (5 crashes observed, 1.2 predicted, seeds 0-19):**
  - Earlier losses do not change the path. Speed and gap at the trigger are identical to the perfect-sensor run in all 220 runs.
  - An offline replay of the chain reproduces every logged loss and matches the exact calculation.
  - On fresh seeds 20-219 the braking leads crash in 3.5% of runs (14 of 400), predicted 2.9%. Chance explained it.
- **Constant-speed tests, fresh seeds 20-219:** 2.7% observed (48 of 1,800), predicted 2.4%, 95% CI 2.0-3.5%. Chance explained it.
  The pooled comparison now rests on 62 crashes, not 6.
- **Map limited to 2 s:** all 20 run-by-run misses were single losses longer than 2 s covering the trigger. A map extended to 5 s
  (written down before running) predicts all 2,420 detection-alone runs correctly, with 0 mismatches. The pooled predictions become
  2.9% (constant) and 3.2% (braking), both inside the observed intervals.
- **About the two choices made after seeing the results:**
  - The long-loss rule is now confirmed by the planned 5 s map; it gives the same predictions.
  - The braking average used only while closing in (section 1) stays a post-hoc explanation; nothing here tests it.
