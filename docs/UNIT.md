# Perception unit

The four perception parts of the project in one configuration, all fitted to the same K-Radar detector: detection
(seen or missed), distance error, size (length and width) and identification (class right or wrong).

![Perception unit](figures/perception_unit.png)

The figure is drawn by `docs/figures/perception_unit.py`.

## Parts and order

| Part | Plugin | Fitted from (K-Radar, test frames, lead Sedans) | What reaches the controller |
|---|---|---|---|
| Detection | `fitted` (misses) | share of missed frames and the lengths of miss runs | the target, or nothing / a predicted target while missed |
| Distance error | `fitted` (range error) | bias, OU and white spread per range band | the gap, with the error |
| Size | `size_bearing` (yecheng-wang's plugin), `keep` `near_end` | length and width error of the lead box (`lead_size`) | the box; its near end stays where the distance error put it, so the gap is unchanged |
| Identification | `classify` | how often a Sedan ahead in the lane is given another class, by the length ratio of its box (`class_from_size`) | nothing: the bridge carries no class; logged only |

In a configuration the order is `fitted`, `size_bearing`, `classify` (`configs/unit_kradar.json`):

- `fitted` decides seen or missed and adds the distance error; on a missed frame it predicts from the last seen range,
  which already holds the error, as in `lost_target`.
- `size_bearing` comes after it. With `keep` `near_end` it moves the box centre by half the length error and changes the
  length by the full error, so the near end, and with it the gap, stays where `fitted` put it. Its condition is the true
  distance, not the one with the error. `range_coupling` is `none`: the camera size law is not used.
- `classify` reads the reported length, so it comes last. It sets `class_correct` and changes nothing else.

The K-Radar check of 2026-11-24 supports leaving the gap to `fitted`: the near-end error of the log has the same
spread as the centre error the distance part is fitted to, and a Sedan's centre moves only about 0.35 m per metre
of length error. With `keep` `centre`, the length error would be counted twice.

## Values

`python -m pipeline fit-kradar` on the corrected detector tables (2026-11-25), `pipeline/kradar/parameters.json` since
`e9c4a80`. All older values in that file are unchanged, so the `fitted` grids still reproduce.

| | ASF | PV-RCNN++ | L4DR |
|---|---|---|---|
| Distance error, sd (all ranges) | 0.27 m | 0.25 m | 0.24 m |
| Missed frames, share / mean run | 5.7% / 0.26 s | 8.2% / 0.35 s | 4.9% / 0.25 s |
| Length error, mean / sd of ln(reported / true) | -0.3% / 7.8% | -0.7% / 8.2% | +0.9% / 7.4% |
| Length error, tau / share that stays with a car | 12.0 s / 0.68 | 11.0 s / 0.65 | 8.7 s / 0.89 |
| Width error, mean / sd | +1.5% / 10.4% | +1.7% / 10.6% | +2.0% / 9.8% |
| Wrong class at length ratio ≤ 1.0 / 1.0-1.1 / 1.1-1.2 / > 1.2 | 0 / 0.05 / 1.8 / 8.9% | 0.15 / 1.2 / 2.2 / 19% | 0 / 0.12 / 1.9 / 4.1% |
| Wrong class of the lead: log / from the curve | 0.49 / 0.44% | 1.28 / 1.35% | 0.30 / 0.30% |

The class bins rest on 214-376 boxes above a ratio of 1.1 and 16-66 wrong lead frames per detector.

## What is checked

- Gap: in `tests/test_errors.py` (`UnitTests`) the whole unit gives, at every step of 3 seeds x 800 steps with missed
  and predicted frames, the same seen flag, speed and gap to the near end (centre range minus half the length) as
  `fitted` alone, to 1e-9 m.
- HiDrive reacts to that gap: in `size_geometry` (2026-11-10, rechecked step by step 2026-11-27) a length error with
  `keep` `near_end` left the brake command equal to the run without error at every 0.01 s step (to about 1e-6).
- `classify`: it changes no value the controller gets, draws once per 0.1 s frame, keeps the last measured class while
  the target is missed, and follows the curve (tests `ClassifyTests`).
- Closed loop (`experiments/unit_kradar.json`, 2940 runs, 2026-11-29, see `docs/EXPERIMENTS.md`): who crashes is the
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

- Car targets only. Every part is fitted to lead Sedans, and the detectors give only Sedan or BusOrTruck, so the unit
  does not describe the TASC bicycle and cyclist cases.
- Size has no distance law: the length's spread is largest at 25-45 m (0-25 / 25-45 / 45-72 m: ASF 6.1 / 9.6 / 6.8%),
  which `size_bearing`'s law in ln(1 + r / 50 m) cannot follow, so mean and spread are the same at every distance.
  The width's spread does grow with distance (ASF 7.5 / 10.2 / 11.6%); this is not modelled, and width alone changed no
  outcome up to ±50% in `size_bearing_width`.
- Size time structure: in the log most of the length error stays with a car (65-89%). `size_bearing` has one OU, here
  with the length's tau (9-12 s), which gives about that within a 10 s run; the log's small frame-to-frame part is
  carried by the same OU.
- While the target is missed, `size_bearing` still draws a new length every step. The gap does not change, and
  `classify` ignores those frames, but size columns in `perception_applied.tsv` are measurements only where
  `classify.measured` is 1.
- With `keep` `near_end` the centre moves along the line of sight by half the length error times |cos| of the angle
  between the target's heading and the line of sight; for a target off to the side this is an approximation, and in
  `1573661` (7-10 degrees) it does not keep what HiDrive gets equal.
- The width error does reach HiDrive (see above); it is in the unit for now, at the K-Radar spread of about 10%.
- The length error has a thinner tail than the log (ratio above 1.2: 0.7-0.8% against 3.5-3.9%), so the wrong class
  is too rare for ASF and PV-RCNN++.
- The class curve comes from Sedans ahead in the ego lane; in other lanes the class is wrong two to three times as
  often at the same ratio. Using the absolute length instead of the ratio would be wrong here: the TASC cars are 5.0 m
  long, the K-Radar Sedans 4.6 m.
- Left out on purpose: `fov` (on `feature/SNR`; in the TASC rear-end cases the bearing stays under 1.7 degrees), `ou` and `detection`
  (replaced by `fitted`), `detection_spatial_v1` (on `feature/esmini-perception`; another miss model with assumed
  values, for the same part), `size`, `identification` and `range_coupling` (the camera size law, which changes the gap),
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
python -m pipeline grid experiments/unit_kradar.json --workers 16
```
