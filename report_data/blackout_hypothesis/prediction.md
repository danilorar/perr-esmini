# Prediction, written 2026-12-22 before any blackout run (revised the same day, still before any run)

Grid `blackout_hypothesis` (experiments/blackout_hypothesis.json): 5,731 runs, HiDrive, AEB forgets the lost car (vanish).
One forced blackout of the car ahead (plugin `blackout`), every other error off, so every run is deterministic.
Simulation what-if: it shows where the AEB is fragile, not how often this happens on real roads.
Revisions before any run: the mismatch list in step 4a was added. The "AEB remembers" group was dropped before any run (halves the grid); step 4 was added.

## Tests

9 leads at constant speed or standing (NCAP CCRs v10-v50, CCRm v30-v80, impact 50%) and 2 braking leads, shown separately
(CCRb v50 i50, TASC 1582583). Window start: from 2.0 s before to 0.5 s after the perfect-sensor trigger, rounded to the detection
model's 0.1 s frame (so every cell is a loss the Markov chain can produce; the rounding moves the start by at most 0.05 s).
Length 0.1 to 2.0 s. 26 x 20 cells per test, plus one run without blackout.

## 1. Hypothesis and model

The shortest blackout that causes a crash, L*, falls as the closing speed at the perfect-sensor AEB trigger rises.
Model, for a lead at constant speed or standing, the blackout starting at the trigger, the AEB braking as soon as the car is back:
    L*_model = TTC_trigger - v_rel / (2 a)
TTC_trigger and v_rel (closing speed) from the truth at the trigger of the no-blackout run; a = mean deceleration of our car while
the perfect-sensor AEB brakes, from its ego log.

Expected:
- L* falls with closing speed (Spearman rho < 0 over the 9 constant-speed tests). The worst start lies at or just before the trigger.
- L*_model is larger than the measured L* by about 0.2 s or more: the model ignores the 0.2 s from trigger to braking in the
  perfect-sensor runs and any time the AEB needs once the car is back.

Rules: the trend holds if rho < 0 and its 95% bootstrap interval excludes 0 (with 9 tests it may not: then "no clear trend").
"Close to the model" = within 0.3 s, reported per test. The braking leads are not used for rho.

## 2. Step 4: back to the error model

Question: does April's spatial Markov detection model (Detector 3 fit, as in the detection-alone runs of
`sensor_breakdown_vanish_ccr`, group `hidrive_l4dr_detection_1x`, seeds 0-19), combined with the crash map, predict how often each test
crashes?

Predicted crash probability per test: exact forward computation of the model's two-state chain, frame by frame (0.1 s), with the
model's own miss rate, enter and recover probabilities at each frame from the range and bearing logged along the test's path in its
no-blackout run. A loss from frame s to frame e counts as a crash if its map cell (start s, length e - s) crashed.
Assumptions, stated now:
- the path is the perfect-sensor path (a loss before the one that matters barely changes it);
- a loss that starts before the map window and is still going at its start counts as starting at the window start, with what is left;
- a loss longer than 2.0 s counts as the 2.0 s cell (longer losses are assumed to crash too; checked on the map: no crash cell may
  turn back to no crash when the length grows);
- a loss that starts after the window counts as no crash (checked: the map's last start column must be free of crashes);
- two separate losses never add up.

Two comparisons:
a) Per run: for each of the 220 detection-alone runs (11 tests x 20 seeds), read its own logged loss frames, look up the map, and
   predict crash or no crash. Table of predicted against actual. Every mismatch is listed with its actual loss pattern: start
   (relative to the trigger), length, and whether there were several losses close together (another loss within 1.0 s).
b) Per test: predicted probability against the observed rate out of 20 runs (95% Clopper-Pearson interval).

Rule (factor of 2): the loss window alone does not explain the crashes if
- the predicted and the observed number of crashes, summed over the 9 constant-speed tests, differ by more than a factor of 2, or
- in more than half of the tests where 20 runs can decide it, the observed 95% interval lies wholly outside [p/2, 2p].
With 20 runs per test and rates of a few percent, most single tests cannot decide it; that is why the pooled sum and the per-run
table (a) are the main checks. If the rule fails, we report it, without searching for another explanation in this step.

## Sanity checks before any analysis

- The no-blackout runs must match the perfect-sensor runs of `sensor_breakdown_vanish_ccr` (no crash, same trigger time). If not,
  stop and report.
- 0 failed runs.
