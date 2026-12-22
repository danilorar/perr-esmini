# Braking-lead mismatch: checks (2026-12-22, after the main results)

Question: why do the 2 braking-lead tests crash 5 times in 40 detection-alone runs when step 4 predicts 1.16?
No change to the method yet. Scripts: `check_path.py`, `replay_chain.py`; numbers: `numbers.json`, `replay.json`, `path_vs_perfect.csv`.

| Check | Result |
|---|---|
| 1. Do earlier losses change the path? Speed and gap at the perfect-sensor trigger time, 220 runs | identical in all 220 (difference 0.0); no run brakes before the map window |
| 2. Map, run by run, braking leads | all 5 crashes predicted from their own losses, 0 false alarms |
| 3a. Offline replay of the detection chain with the plugin's random draws (seed mixed with the scenario name) | reproduces the logged losses up to the trigger in 220 of 220 runs |
| 3b. Replay over 20,000 seeds vs the exact forward calculation | agree in all 11 tests (CCRb 2.6% vs 2.5%, TASC 3.3% vs 3.3%) |
| Braking leads, expected vs observed | 1.16 vs 5; Poisson P(5 or more) = 0.007 |

Reading: the path assumption holds, the map is right in each run, and the probability calculation is right. So the excess is in which
losses seeds 0-19 happened to draw, not in the method. P = 0.007 is small, but it is the most extreme of several comparisons and was
only looked at because it stood out. Seeds 0-19 of the constant-speed tests also run a little high (6 vs 4.3).
Not yet checked: whether more seeds in esmini bring the braking-lead rate down to about 3%.

## Rule for more seeds, written 2026-12-22 before these runs

Grid `blackout_more_seeds` (experiments/blackout_more_seeds.json): detection alone, same settings as the 220 runs above, HiDrive, AEB forgets,
fresh seeds 20 to 219. Part 1: the 2 braking leads (400 runs). Part 2, only after the run count and time are reported: the 9 constant-speed
tests (1,800 runs). Only the fresh seeds are judged; seeds 0 to 19 are not added in, because they are why we look.

Prediction: the pre-registered exact calculation of step 4 (not the post-hoc long-loss rule; that one is reported alongside).
- Braking leads: 200 x (2.49% + 3.30%) = 11.6 crashes expected in 400 runs (2.9%).
- Constant-speed tests: 200 x sum of the 9 predictions = 43.4 crashes expected in 1,800 runs (2.4%).

For each part, with the 95% Clopper-Pearson interval of the observed rate:
- Chance explained it: the predicted rate lies inside the interval.
- The method misses something: the interval lies wholly outside [p/2, 2p] (the factor-of-2 rule of prediction.md).
- Anything else: reported as unresolved, without searching for another explanation in this step.
Also reported: run-by-run agreement of the map with each run's own losses, as in step 4a, with every mismatch listed.
Sanity: 0 failed runs; seeds 20 to 219 must not repeat any loss pattern check of seeds 0 to 19 (the replay above stays valid only if the
logged losses up to the trigger again match the replay, checked on all fresh runs).

## Result of the more seeds runs (2026-12-22)

| | Runs | Predicted | Observed | 95% CI | Verdict |
|---|---|---|---|---|---|
| Braking leads | 400 | 2.9% (11.6) | 3.5% (14) | 1.9-5.8% | chance explained it |
| Constant-speed tests | 1,800 | 2.4% (43.4) | 2.7% (48) | 2.0-3.5% | chance explained it |

Checks: 0 failed; replay matches the logged losses up to the trigger in all 2,200 runs. Run by run: 0 false alarms, 19 of 62 crashes
missed by the map, every one a single loss longer than 2 s (2.2 to 5.4 s) that covers the trigger. Details: `more_seeds.json`.

## Extended map, written 2026-12-22 before these runs

Group `forgets_long` in `blackout_hypothesis`: the same 26 starts (2.0 s before to 0.5 s after the trigger) x length 2.1 to 5.0 s in 0.1 s
steps, the same 11 tests: 8,580 runs. Together with `forgets`, the map covers lengths 0.1 to 5.0 s.

Then the run-by-run lookup and the exact prediction are redone with the 0.1-5.0 s map and the pre-registered rules of prediction.md
(a loss that starts before the window counts from the window start; a loss longer than 5.0 s counts as the 5.0 s cell), without the post-hoc
long-loss rule. Applied to all 2,420 detection-alone runs (seeds 0 to 219).

Expected: the 20 misses so far (1 in seeds 0-19, 19 in seeds 20-219) all become hits, with no new false alarms; the predicted rate rises
to about the post-hoc values (constant 2.9%, braking 3.2%). Rules:
- The long-loss explanation holds if at most 2 of the 20 known misses stay misses and no false alarm appears. Any remaining mismatch is
  listed with its loss pattern.
- The pooled comparison (seeds 20-219) is judged again with the rule above (predicted rate inside the 95% interval).
- A crash cell that turns back to no crash as the length grows, beyond 2 s, is reported (the map would then not be monotone).

## Result of the extended map (2026-12-22)

8,580 runs, 0 failed. The pipeline warns that `blackout_hypothesis` now holds runs from two code labels (12cd49f with the then-uncommitted
plugin, and ca83a67); `pipeline/` has no difference since ca83a67, which committed exactly those files, so the code is the same.
Map: no crash cell turns back to no crash as the length grows, up to 5 s, in any test.

| | Result | Rule |
|---|---|---|
| Run by run, 2,420 detection-alone runs (seeds 0-219) | 73 crashes all predicted, 2,347 no-crash all predicted: 0 mismatches | |
| The 20 known misses | 0 still missed, 0 new false alarms | long-loss explanation holds |
| Constant-speed, seeds 20-219 | predicted 2.9% (52.6), observed 2.7% (48), 95% CI 2.0-3.5% | chance explained it |
| Braking leads, seeds 20-219 | predicted 3.2% (12.7), observed 3.5% (14), 95% CI 1.9-5.8% | chance explained it |

The predictions from the 5 s map equal the earlier post-hoc long-loss values in every test: that rule, chosen after seeing the results,
turns out to give the same answer as the longer map, which was planned before running.

## Independent-miss comparison, written 2026-12-22 before the runs

Question: at the same per-frame miss probability, how many fewer crashes does a model with independent misses (no bursts) give than
April's Markov model? Simulation only, not real-road risk.

Model: the existing plugin `detection_spatial_iid` (from the earlier FN ablation; the Markov plugin is not changed) with the L4DR fit's
base miss rate, range and angle slopes and 0.1 s frames. Each frame is missed independently with p(range, angle), which is also the
Markov chain's long-run miss share at that range and angle (the recovery-decay factor scales entering and leaving a loss alike, so it
changes burst length, not the long-run share).
Grid `blackout_iid`: HiDrive, AEB forgets, the same 11 tests, seeds 0 to 219: 2,420 runs. Compared with the 2,420 Markov runs
(seeds 0-19 from `sensor_breakdown_vanish_ccr` and `confirm_ccr`, 20-219 from `blackout_more_seeds`).

Average miss rate along each path (perfect-sensor path, computed before the runs, `iid_prediction.csv`): per frame the two models use the
same long-run rate, but the actual Markov miss chance lags behind as the range shrinks, so it is higher during the approach. Up to the
trigger: equal in CCRs v10 and CCRb (constant 2.4%), Markov higher by 7 to 19% elsewhere (for example CCRm v80 24.5% against 22.0%).
Not equal, so the comparison is "same per-frame long-run rate", not "same realised average".

Prediction (exact calculation with the 0.1-5.0 s map, as before): 0.0045 crashes in all 2,420 runs; largest single test 1.5e-5 per run
(CCRb). Markov, same map: 2.4% to 3.5% depending on the group. Expectation: 0 crashes with independent misses.

Rules:
- (a) Run by run, the map lookup with each run's own losses: every mismatch is listed with its loss pattern.
- (b) Pooled: the prediction is below 1 crash, so the factor-of-2 rule cannot be applied; instead, the prediction holds if 0 crashes are
  seen (the 95% Poisson upper count for 0.0045 expected is 0). Every crash is listed.
- (c) Ratio Markov / independent: if the independent model has 0 crashes, report its one-sided 95% upper bound (3.0 / 2,420 = 0.12%)
  and the ratio's lower bound = Markov observed rate / that bound. Otherwise the ratio with a 95% interval (bootstrap over runs).
- Measured miss rate per test, both models, from the logs up to the trigger, against the values above.

Added before the runs: a second prediction for the independent model with each test's per-frame miss chance scaled up (factor 1.00 to
1.23) so that its average up to the trigger equals the Markov model's realised rate. No runs; computed with the same map. Result: 0.0057
crashes in 2,420 runs (unscaled 0.0045). The runs use the unscaled model, as written above.

## Result of the independent-miss comparison (2026-12-22)

2,420 runs, 0 failed. Simulation with assumed burst structure removed, not real-road risk. Numbers: `iid.json`, `iid_per_test.csv`;
figure: `iid_vs_markov.png`.

| | Markov (April's fit) | Independent |
|---|---|---|
| Crashes, 2,420 runs | 73 = 3.0% (95% CI 2.4-3.8%) | 0 (one-sided 95% upper bound 0.12%) |
| Predicted from the 5 s map | 2.4-3.5% by group | 0.0045 crashes (scaled to Markov's realised rate: 0.0057) |
| Run by run, map vs actual | 0 mismatches (earlier) | 0 mismatches (2,420 of 2,420) |

(b) prediction holds (0 crashes). (c) The ratio uses the one-sided 95% upper bound of the independent rate, 0.12% (3.0 / 2,420, since 0 crashes were seen); the
Markov model gives at least 24 times more crashes than independent misses (3.0% / 0.12%).
Realised miss rates up to the trigger, from the logs, are close to the computed ones (for example CCRs v50: Markov 16.7% vs 14.9%
computed, independent 12.7% vs 12.6%); the Markov values scatter more, because bursts make 220 runs a smaller sample.
