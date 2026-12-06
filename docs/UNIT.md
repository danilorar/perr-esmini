# Perception unit

The four perception parts of the project in one configuration, all fitted to the same K-Radar detector: detection
(seen or missed), distance error, size (length and width) and identification (class right or wrong).

![Perception unit](figures/perception_unit.png)

The figure is drawn by `docs/figures/perception_unit.py`.

## Parts and order

| Part | Plugin | Fitted from K-Radar | What reaches the controller |
|---|---|---|---|
| Detection | `detection_spatial_v1` (Zhuo Ma's plugin and fit) | which frames are missed: a two-state chain whose miss share grows with distance and angle, fitted on every car and truck in the detector area, class ignored (her refit of 2026-12-04) | the target, or nothing / a predicted target while missed |
| Distance error | `fitted` (range error) | bias, OU and white spread per range band, lead Sedans, test frames | the gap, with the error |
| Size | `size_bearing` (yecheng-wang's plugin and fit), `keep` `near_end` | length and width error of the lead box, lead Sedans, test frames: length as `lead_size`, width growing with distance as Yecheng Wang fitted it (since 2026-12-03, [SIZE_BEARING.md](SIZE_BEARING.md) 'K-Radar fit') | the box; its near end stays where the distance error put it, so the gap is unchanged |
| Identification | `classify` | how often a Sedan ahead in the lane is given another class, by the length ratio of its box (`class_from_size`), test frames | nothing: the bridge carries no class; logged only |

In a configuration the order is `detection_spatial_v1`, `fitted`, `size_bearing`, `classify`
(`configs/unit_kradar.json`):

- `detection_spatial_v1` decides seen or missed, per 0.1 s frame, from the true distance and angle. It only hides the
  target.
- `fitted` adds the distance error. With `misses_from` `earlier_plugin` it draws no misses of its own: a target the
  detection plugin has hidden is a missed step, and `fitted` predicts it from the last seen range, which already
  holds the error, as in `lost_target`.
- `size_bearing` comes after it. With `keep` `near_end` it moves the box centre by half the length error and changes the
  length by the full error, so the near end, and with it the gap, stays where `fitted` put it. Its condition is the true
  distance, not the one with the error. `range_coupling` is `none`: the camera size law is not used.
- `classify` reads the reported length, so it comes last. It sets `class_correct` and changes nothing else.

The K-Radar check of 2026-11-24 supports leaving the gap to `fitted`: the near-end error of the log has the same
spread as the centre error the distance part is fitted to, and a Sedan's centre moves only about 0.35 m per metre
of length error. With `keep` `centre`, the length error would be counted twice.

## Detection: Zhuo Ma's fit since 2026-12-03

Until 2026-12-03 the unit took its misses from `fitted` (the lead's share of missed frames and its miss runs). Since
then the detection part is Zhuo Ma's: the plugin `pipeline/errors/detection_spatial_v1.py`, copied unchanged from
`feature/esmini-perception` (commit `2ff8c8e`; still the same at `5ebbfb5`), with her K-Radar values. The plugin is
described in [DETECTION_SPATIAL_V1.md](DETECTION_SPATIAL_V1.md). Her documents link to other files of her branch that
are not copied here. Her fitting code, tests, false-positive plugin and scenario registry stay on her branch: merged
whole, it renames the scenarios and removes the tracked scenario files.

```
p_miss = min(0.5, base + range_slope · max(0, d − 20 m) + angle_slope · max(0, |angle| − 5°))
```

### Her refit of 2026-12-04 (the unit's values since 2026-12-06)

Copied from `5ebbfb5`: [KRADAR_DETECTION_FIT_20261204.md](KRADAR_DETECTION_FIT_20261204.md) (the fit),
[KRADAR_DETECTION_IDENTITY_20261204.md](KRADAR_DETECTION_IDENTITY_20261204.md) (which box belongs to which car),
[KRADAR_MISSING_DETECTION_REPORT_EN_20261204.md](KRADAR_MISSING_DETECTION_REPORT_EN_20261204.md) (the data) and
[SPATIAL_MARKOV_VALIDATION_20261203.md](SPATIAL_MARKOV_VALIDATION_20261203.md); the values are
`docs/calibration/kradar_detection_partial_20261204/<detector>_parameters.json`. Against her first fit:

- The class is ignored: a box of the other class on the car counts as seen. The class is `classify`'s part.
- A box that overlaps the car by less than half, but that the trackers tie to the same car in the frames around it,
  counts as seen, with its position and size error (201 frames over the three detectors). In the unit that error is
  `fitted`'s and `size_bearing`'s part.
- Frames with boxes where it is unclear which car a box belongs to are left open in the fit (its likelihood sums over
  seen and missed) instead of being counted as missed.
- Unchanged: every Sedan and BusOrTruck with its centre in 0–72 m ahead and 16 m to each side, her own split of the 58
  drives, the same model and fixed 20 m / 5° / 0.5 settings.

She writes that her first values describe failed matches, not missed cars, and should not be used as a detection fit;
the new ones she calls reference values for sensitivity studies, not a calibrated miss process.

| | ASF | PV-RCNN++ | L4DR |
|---|---|---|---|
| `base_miss_rate` | 0.050 | 0.121 | 0.024 |
| `range_slope_per_m` | 0.0048 | 0.0021 | 0.0038 |
| `angle_slope_per_deg` | 0.0087 | 0.0057 | 0.0066 |
| `miss_mean_s` | 0.65 s | 0.80 s | 0.73 s |
| `recovery_range_decay_per_m` | 0.0069 | 0 | 0 |
| `recovery_angle_decay_per_deg` | 0.0153 | 0.0104 | 0.0105 |
| Missed frames straight ahead at 10 / 20 / 35 / 60 m | 5.0 / 5.0 / 12.2 / 24.2% | 12.1 / 12.1 / 15.3 / 20.6% | 2.4 / 2.4 / 8.0 / 17.5% |
| Mean loss at 10 / 60 m | 0.65 / 0.85 s | 0.80 / 0.80 s | 0.73 / 0.73 s |
| Her model at the lead's place in the log, 0–25 / 25–45 / 45–72 m | 5.7 / 12.6 / 22.5% | 12.5 / 15.5 / 19.9% | 2.9 / 8.3 / 16.2% |
| The lead in the log, box overlap of half or more, class ignored | 5.8 / 4.4 / 8.0% | 8.7 / 8.6 / 15.0% | 4.6 / 4.6 / 6.5% |

The last two rows use all 58 drives (lead Sedans, `output/kradar/compare_fn_zhuo_20261202` flags). Her new rule keeps a
few more frames as seen than the last row, so that row is, if anything, high. Under 25 m the refit is close to the lead
for ASF and L4DR and about 4 points above it for PV-RCNN++; beyond 25 m it is still two to three times the lead,
because it counts every car in the area. Losses get longer than in her first fit (0.65–0.80 s against 0.57–0.61 s),
while the lead's miss runs last 0.25–0.35 s; her own check agrees: run freely on her test drives, the model's
unassigned runs last 0.46–0.49 s against 0.26–0.31 s observed. Crash shares with it stay an upper case for the car
ahead. In the closed loop (`experiments/unit_kradar_detection_1204.json`, 3038 runs, 2026-12-06, paired with
`unit_kradar_width`; see `docs/EXPERIMENTS.md`) 34 / 79 / 22 of the 810 runs of the safe cases crash (ASF / PV-RCNN++ /
L4DR) against 46 / 59 / 20 with her first fit and 20 / 39 / 9 with the lead's own misses. Only PV-RCNN++ changes by
the rule: the same share of missed frames, but losses about 40% longer. ASF's drop (fewer missed frames) misses the
sign test (p = 0.058).

### Her first fit of 2026-12-01 (the unit's values 2026-12-03 to 2026-12-06)

Described in [KRADAR_FN_FIT_SUMMARY_ZH_EN.md](KRADAR_FN_FIT_SUMMARY_ZH_EN.md) and
[KRADAR_FN_CALIBRATION_20261201.md](KRADAR_FN_CALIBRATION_20261201.md) (both now carry her note of 2026-12-04); the
values are `fits.spatial_markov.parameters` in `docs/calibration/kradar_fn_corrected_20261201/fit/<detector>_fit.json`.
They stay for the record of `unit_kradar_spatial`, `unit_kradar_spatial_nosize` and `unit_kradar_width`.

| | ASF | PV-RCNN++ | L4DR |
|---|---|---|---|
| `base_miss_rate` | 0.085 | 0.119 | 0.018 |
| `range_slope_per_m` | 0.0047 | 0.0039 | 0.0052 |
| `angle_slope_per_deg` | 0.0081 | 0.0059 | 0.0070 |
| `miss_mean_s` | 0.59 s | 0.57 s | 0.61 s |
| Missed frames straight ahead at 10 / 20 / 35 / 60 m | 8.5 / 8.5 / 15.5 / 27.1% | 11.9 / 11.9 / 17.7 / 27.4% | 1.8 / 1.8 / 9.7 / 22.8% |
| The lead in the log (`fitted`, not used by the unit now) at 0–25 / 25–45 / 45–72 m | 4.3 / 4.9 / 7.0% | 5.7 / 6.6 / 10.7% | 1.9 / 4.7 / 6.5% |
| Mean miss run of the lead in the log | 0.26 s | 0.35 s | 0.25 s |

What the two fits count differs, so with it the unit missed the car ahead more often and for longer than the lead of
the log was missed:

- Hers: every Sedan and BusOrTruck with its centre in 0–72 m ahead and 16 m to each side, all 58 drives split into her
  own train, validation and test drives; a car is detected when a box of the same class overlaps its box by half or
  more (IoU ≥ 0.5).
- `fitted`: the car ahead in the ego lane only, K-Radar's test frames; detected when any box lies within 3 m.
- Her own check: run freely, the model misses 3.9–5.0 points more frames than her test drives, and its miss runs last
  about 0.55 s against 0.27–0.31 s. She calls the values offline candidates.

In the closed loop (`experiments/unit_kradar_spatial.json`, 3038 runs, 2026-12-03, see `docs/EXPERIMENTS.md`) each run
pairs with the `unit_kradar` run of 2026-11-29 of the same case, detector and seed, which used the unit as it was then
(`fitted`'s own misses, commit `c415a48`; `experiments/unit_kradar.json` still describes that run). Distance and size
samples are the same in every pair, only the missed frames differ. Of the 810 runs of the 81 cases that are safe
without error, 46 / 59 / 20 crash (ASF / PV-RCNN++ / L4DR) against 20 / 39 / 9 with the lead's own misses, in
31 / 40 / 12 cases against 12 / 25 / 3. The extra crashes come with the long losses: runs whose longest loss stays
under 0.5 s crash in 2 of 333 (ASF), runs with a loss of 2 s or more in 8 of 30, and her fit gives 36 / 42 / 13
losses of 1 s or more per 100 runs against 5 / 15 / 3. Because her fit overstates the misses of the car ahead (above),
these shares are an upper case for it.

## Values of the other parts

`python -m pipeline fit-kradar` on the corrected detector tables (2026-11-25), `pipeline/kradar/parameters.json` since
`e9c4a80`. All older values in that file are unchanged, so the `fitted` grids still reproduce.

| | ASF | PV-RCNN++ | L4DR |
|---|---|---|---|
| Distance error, sd (all ranges) | 0.27 m | 0.25 m | 0.24 m |
| Length error, mean / sd of ln(reported / true) | -0.3% / 7.8% | -0.7% / 8.2% | +0.9% / 7.4% |
| Length error, tau / share that stays with a car | 12.0 s / 0.68 | 11.0 s / 0.65 | 8.7 s / 0.89 |
| Width error, mean / sd | +1.5% / 10.4% | +1.7% / 10.6% | +2.0% / 9.8% |
| Wrong class at length ratio ≤ 1.0 / 1.0-1.1 / 1.1-1.2 / > 1.2 | 0 / 0.05 / 1.8 / 8.9% | 0.15 / 1.2 / 2.2 / 19% | 0 / 0.12 / 1.9 / 4.1% |
| Wrong class of the lead: log / from the curve | 0.49 / 0.44% | 1.28 / 1.35% | 0.30 / 0.30% |

The class bins rest on 214-376 boxes above a ratio of 1.1 and 16-66 wrong lead frames per detector.

## What is checked

- Gap: in `tests/test_errors.py` (`UnitTests`) the whole unit gives, at every step of 3 seeds x 800 steps with missed
  and predicted frames, the same seen flag, speed and gap to the near end (centre range minus half the length) as
  `detection_spatial_v1` and `fitted` alone, to 1e-9 m.
- Detection: the frames `fitted` handles as missed are exactly the frames `detection_spatial_v1` hides, with
  `lost_target` `vanish` and `predict` (`FittedTests`); the unit's detection values equal her refit file
  (`kradar_detection_partial_20261204/<detector>_parameters.json`) of the same detector.
- HiDrive reacts to that gap: in `size_geometry` (2026-11-10, rechecked step by step 2026-11-27) a length error with
  `keep` `near_end` left the brake command equal to the run without error at every 0.01 s step (to about 1e-6).
- `classify`: it changes no value the controller gets, draws once per 0.1 s frame, keeps the last measured class while
  the target is missed, and follows the curve (tests `ClassifyTests`).
- Closed loop, with the unit before 2026-12-03 (`fitted`'s own misses; `experiments/unit_kradar.json`, 2940 runs,
  2026-11-29, see `docs/EXPERIMENTS.md`): who crashes is the
  same as in `fitted_profiles` (group `both`) in every run, but not everything is equal. HiDrive reads the box width:
  in 5 cases it moves the first trigger by up to 0.27 s (impact speed 0.6 km/h in the one of them that crashes). In
  `1573661`, where the lead is 7-10 degrees off the axis, the length error moves the impact speed by up to 8.7 km/h
  (the case crashes without error, and its impact speed already spans 14-23 km/h over seeds). Two more cases move
  by 0.7 and 1.2 km/h (`1571564`, `1568678`, not isolated). Elsewhere the minimum gap differs by millimetres. So the
  crash counts of `fitted_profiles` hold for the unit; impact speeds and trigger times of these cases depend on the
  size error as well.
- Class in the closed loop: wrong in 0.24 / 0.87 / 0.29% of measured frames (ASF / PV-RCNN++ / L4DR), against
  0.49 / 1.28 / 0.30% for the K-Radar lead. The lognormal length error gives a ratio above 1.2 in 0.7-0.8% of frames,
  the log's in-lane Sedans in 3.5-3.9%, and that bin carries most of the wrong class.

## Choices and limits

- Car targets only. Distance, size and class are fitted to lead Sedans, detection to cars and trucks, and the detectors
  give only Sedan or BusOrTruck, so the unit does not describe the TASC bicycle and cyclist cases.
- The length has no distance law: its spread is largest at 25-45 m (0-25 / 25-45 / 45-72 m: ASF 6.1 / 9.6 / 6.8%), and
  in Yecheng Wang's held-out comparison no law beats a constant on both splits, so its mean and spread are the same at
  every distance. The width's spread grows with distance (ASF 7.5 / 10.2 / 11.6%); since 2026-12-03 the unit uses his
  fitted law in ln(1 + r / 50 m) (`docs/calibration/size_bearing_lead_20261203.json`, copied from his branch at
  `b44f430`): spread 0.078 / 0.069 / 0.072 at 15 m and 0.121 / 0.129 / 0.115 at 60 m (ASF / PV-RCNN++ / L4DR),
  extrapolated beyond 72 m. Length, correlation time and length-width correlation are `lead_size`'s, which he reproduced.
- Size time structure: in the log most of the length error stays with a car (65-89%). `size_bearing` has one OU, here
  with the length's tau (9-12 s), which gives about that within a 10 s run; the log's small frame-to-frame part is
  carried by the same OU.
- While the target is missed, `size_bearing` still draws a new length every step. The gap does not change, and
  `classify` ignores those frames, but size columns in `perception_applied.tsv` are measurements only where
  `classify.measured` is 1.
- With `keep` `near_end` the centre moves along the line of sight by half the length error times |cos| of the angle
  between the target's heading and the line of sight; for a target off to the side this is an approximation, and in
  `1573661` (7-10 degrees) it does not keep what HiDrive gets equal.
- The width error does reach HiDrive (see above); it is in the unit, with the spread growing with distance as fitted.
- The length error has a thinner tail than the log (ratio above 1.2: 0.7-0.8% against 3.5-3.9%), so the wrong class
  is too rare for ASF and PV-RCNN++.
- The class curve comes from Sedans ahead in the ego lane; in other lanes the class is wrong two to three times as
  often at the same ratio. Using the absolute length instead of the ratio would be wrong here: the TASC cars are 5.0 m
  long, the K-Radar Sedans 4.6 m.
- Left out on purpose: `fov` (on `feature/SNR`; in the TASC rear-end cases the bearing stays under 1.7 degrees), `ou` and `detection`
  (replaced by `fitted` and `detection_spatial_v1`), the misses of `fitted` (replaced by `detection_spatial_v1` since
  2026-12-03), `size`, `identification` and `range_coupling` (the camera size law, which changes the gap),
  `box` (the same geometry as `size_bearing` with fixed scales), `lateral` and `velocity` (on `Aron`; `lateral` places
  the target by x and y, which drops the range error).
- The unit's configuration is for the lead. `other_cars`, `lateral_error` and `angle_factor` of `fitted` (since
  2026-12-03, off here) add the other cars and the lateral error (`docs/KRADAR.md`). `size_bearing` still moves the
  range with them on: `fitted` hands over an angle (`bearing_error`) and the chain places the target after the last
  plugin. A plugin that changes x and y itself, such as `lateral`, still drops the range error.
- Open: the distance error includes the part all three detectors share (70-85% of its variance, see `docs/KRADAR.md`),
  which may be error of the reference rather than of the detector.

## Run

```
python -m pipeline run configs/unit_kradar.json --output output/unit_run
```
