# K-Radar: measured errors instead of assumed ones

Until now our error values were assumed (for example a random distance error of 5–20% of the distance). The teacher's
K-Radar tables let us measure them: they hold where each car really was and where real detectors put it. This page
says what the data is, how `fit-kradar` turns it into error values, what came out, and how to use it.

## Words used here

- **Reference box:** where an object really was, labelled by people on lidar points, then refined. We take it as the
  truth, and check it where we can (see "Checks on the data").
- **Detector:** a program that finds cars in sensor data and gives one box per car per frame. Its boxes are what an
  AEB would get.
- **Frame:** one time step of the data, 0.1 s.
- **Miss:** a frame in which the detector gives no box for a car that is there.

## The data

K-Radar is a public dataset from KAIST: 58 drives of one research car in Korea, in normal weather, rain, fog and snow.
The teacher made four tables from it:

| Table | One row is | Detector reads |
|---|---|---|
| `reference/kradar_P3.parquet` | a reference box; `track_id` follows one object through a drive | (labelled by people) |
| `candidates/kradar_asf.parquet` | a box from the detector ASF | camera, 4D radar, lidar |
| `candidates/kradar_pvrcnn.parquet` | a box from the detector PV-RCNN++ | lidar |
| `candidates/kradar_l4dr.parquet` | a box from the detector L4DR | 4D radar, lidar |

- Join the tables on `recording_id` and `frame_idx`. Detector boxes are not matched to reference boxes; that is our job.
- Detectors cover only the area ahead (about 76 m forward, 16 m to each side) and only two classes, Sedan and
  BusOrTruck.
- The teacher's README next to the tables describes every column. The detector tables also carry ids from three
  trackers; the fit does not use them.

**Use the corrected detector tables of 2026-11-25.** They replace the first set (2026-11-17); do not mix the two.
In the first set, PV-RCNN++ boxes sat 2.54 m behind and 0.30 m left of the reference (`fit-kradar` used to shift them
back), 17% of ASF's boxes and about half of L4DR's sat in the wrong frames, and ASF lacked 707 boxes. The corrected
set has the same boxes in the right place. The wrong frames had made ASF look twice as noisy as it is (spread 0.58 m,
now 0.27 m), with a car read 2.26 m too far and losses of up to 14.9 s; none of that is in the corrected data.

What we found in the data:

- About half of the frames were used to train the detectors, and there they look better (ASF finds 90% of the cars
  there, 78% elsewhere). We use only the other half, K-Radar's test frames.
- L4DR often gives two boxes for one car: in the test frames, 6,677 boxes have a more confident box of the same class
  less than 1 m away. `fit-kradar` keeps only the most confident one.

## Why the tables are not in Git

This repository is public. K-Radar's licence (CC BY-NC-ND) does not allow sharing changed versions of the data, and the
teacher's tables are such a version. So they stay outside Git. What is in Git, in `pipeline/kradar/`:

| File | What it is |
|---|---|
| `parameters.json` | the fitted values; numbers only, no boxes. The `fitted` plugin reads it |
| `tables.sha256` | the sha256 fingerprint of each of the teacher's tables (corrected detector set) |
| `meta/` | K-Radar's train/test split (github.com/kaist-avelab/K-Radar) and the weather of each drive (K-Radar paper, Table 5) |

Without the tables you can still run the `fitted` plugin. With them you can redo the fit and check it.

## Redo the fit

1. Get the four tables from the teacher: the reference table and the corrected detector tables of 2026-11-25. Keep
   `reference/` and `candidates/` as they are, in a folder outside the repo.
2. Run:

```bash
pip install pandas pyarrow
python -m pipeline fit-kradar <data folder>
```

It takes about half a minute. It stops if a table is not the teacher's version, and it ends with:

```
asf: same as pipeline/kradar/parameters.json (largest difference 0)
pvrcnn: same as pipeline/kradar/parameters.json (largest difference 0)
l4dr: same as pipeline/kradar/parameters.json (largest difference 0)
```

All tables and checks are in `output/kradar/fit/summary.md`.

## How the fit works

1. Take K-Radar's test frames only. Drop L4DR's double boxes.
2. Match each detector box to the nearest reference box in the same frame, if the centres are less than 3 m apart.
3. Follow the **lead**: the nearest reference vehicle ahead whose centre is less than 2 m to the side, when it is a Sedan.
4. Distance error in a frame = distance to the detector box minus distance to the reference box. A frame with no
   matched box is a miss.
5. Check the data (next section) and leave out what is a fault of the reference. This leaves 5,603 frames of 106 cars
   in 45 drives, the same rows for every detector.
6. Fit the model `error = b + OU + white noise`:
   - **b**, the mean error, and **sigma**, the spread, per distance band: 0–25, 25–45 and 45–72 m.
   - **tau**, how long an error lasts, from how similar the error of the same car is 0.1 to 3 s later, over all
     distances.
7. Misses: the share of missed frames, and the length of every run of missed frames.
8. Check: fit on half of the drives and test on the other half. 94% (ASF), 91% (PV-RCNN++) and 94% (L4DR) of the other
   half's errors fall inside the first half's 90% range.

## Checks on the data

The three detectors read different sensors, so an error that all three show alike is most likely in the reference.

- **Timing.** For each drive, the frame lag at which detector and reference fit best. Over all drives it is 0 for every
  detector. In three drives every detector is 2 or more frames off the same way (kradar_003: 2–3 frames,
  kradar_041: 5, kradar_052: 5–10): there the reference runs late. These drives are left out.
- **Single cars.** For each car, its mean error per detector. One car is read alike by every detector that sees it
  and far from all others (kradar_055 T0003, snow: +1.07 m by PV-RCNN++ and L4DR; modified z-score 3.6, limit 3.5).
  It is left out.
- **Shared part.** Even after this, most of the error is common to the three detectors: on frames where all three see
  the lead, their errors correlate about 0.7, and the per-car mean errors about 0.9. Split into a part they share and
  a part of their own:

| | ASF | PV-RCNN++ | L4DR |
|---|---|---|---|
| Spread of the error, all distances | 0.24 m | 0.24 m | 0.22 m |
| ... shared by all three | 0.20 m | 0.20 m | 0.20 m |
| ... the detector's own | 0.13 m | 0.12 m | 0.09 m |
| Own part under 25 m | 0.11 m | 0.10 m | 0.07 m |

  The shared part is either an error of the reference or an error all three detectors make; the data cannot tell
  which. The fitted values below contain both, so they are an upper bound for the detector's own error.

## Results

Lead car, test frames, all distances:

| | ASF | PV-RCNN++ | L4DR | Assumed before |
|---|---|---|---|---|
| Bias b | −0.03 m | −0.02 m | +0.01 m | 0 |
| Spread sigma | 0.27 m | 0.25 m | 0.24 m | |
| Spread / distance, per band | 0.5–1.2% | 0.4–1.1% | 0.4–1.2% | 5–20% (mean error) |
| tau | 4.2 s | 5.5 s | 4.1 s | 0.5 s |
| Frames missed | 5.7% | 8.2% | 4.9% | set by hand |
| Mean miss length | 0.26 s | 0.35 s | 0.25 s | 0.5 s |
| Longest miss | 1.8 s | 3.4 s | 1.6 s | |

- The real distance error is small and slow: almost no bias, a spread of at most about 1% of the distance, and an
  error that lasts several seconds. The three detectors are alike.
- No car is read more than 1 m off on average by any detector.
- Misses are short. PV-RCNN++ misses most, and all three miss two to four times as often in snow (10–19% of frames,
  about 5% in normal weather).

### Which model: one spread for all cars, or one offset per car

The fitted plugin can give every car the same bias and spread (`offset` `none`) or let each car keep the whole-run
offset of one real car (`offset` `target`). The second was added for the first tables, where ASF read one car 2.26 m
too far; that car came from the wrong frames. Run on the same cars and frames (500 replicas each,
`output/kradar/tail_check_20261126/`):

- PV-RCNN++ and L4DR: `none` gives the spread between cars of the log (0.15 m real, 0.15 m model for PV-RCNN++;
  0.17 against 0.14 m for L4DR) and the same 5–95% range of errors; the log's 1% tails are a little wider.
  `target` adds nothing.
- ASF: `none` gives a little less spread between cars (0.23 m real, 0.17 m model), because of one car ASF reads
  0.93 m too near (kradar_057 T0003, seen long enough by ASF only). `target` gives it; the half split does not
  reproduce it, since it rests on that one car.
- Both models leave out the rare frames more than 1 m off (0.1–0.3% of frames in the log), and both are a little wider
  in the middle than the log.

So `none` is the model to use; `target` stays as an option.

## Simulation results

Grid `fitted_profiles` (rerun 2026-11-26 with this fit): the 81 TASC car-car cases that HiDrive handles without
error, 10 seeds, 810 runs per detector and part. 95% intervals are a bootstrap over cases.

| Error | ASF | PV-RCNN++ | L4DR |
|---|---|---|---|
| Distance error only | 8 crashes (1.0%) | 9 (1.1%) | 8 (1.0%) |
| Misses only | 11 (1.4%, 0.6–2.2%) | 34 (4.2%, 2.8–5.7%) | 2 (0.2%, 0.0–0.6%) |
| Both | 20 (2.5%) | 39 (4.8%) | 9 (1.1%) |

- Distance error alone crashes only the two cases that keep 0.20 and 0.32 m without error, for every detector.
- Misses decide, and here the detectors differ: PV-RCNN++ misses most often and longest (losses up to 3.4 s in its
  log) and crashes about four times as often as ASF. 37 of the 47 miss crashes follow a loss of 1 s or more while
  closing in.
- With `offset` `target` (grid `fitted_target_offsets`, rerun) the distance error crashes the same two cases (11, 10
  and 10 runs) plus one L4DR run in the case where HiDrive never brakes harder than 3.5 m/s². The per-car offset
  changes nothing.
- Against the first tables: ASF's misses-only crashes fall from 36 to 11 and its 2–3 m-margin crashes with
  `offset` `target` disappear; both came from boxes in the wrong frames. PV-RCNN++ stays about the same.
- The spread lines of `fitted_offset_tolerance` were not rerun; its offset-only curve does not depend on the fit.

Details: [EXPERIMENTS.md](EXPERIMENTS.md).

## Use it in a simulation

```json
{"errors": [{"type": "fitted", "profile": "pvrcnn", "condition": "range", "misses": false}]}
```

- `profile`: `asf`, `pvrcnn` or `l4dr`.
- `condition`: `range` uses the band of the current distance; `all` uses one value for all distances.
- `misses: false` gives the distance error only; `range_error: false` gives the misses only.
- `offset`: keep the default `none` (see above). `target` gives each car one offset for the whole run, drawn from the
  per-car mean errors of the log, plus the spread around them.
- The other settings are in the README's error plugin table. Ready-made grid: `experiments/fitted_profiles.json`.

## All cars around the ego

Everything above is about the lead. Since 2026-12-03 `fit-kradar` also fits three more things, and `fitted` can use them.
They are off by default; off, `fitted` gives exactly what it gave before, and no older value of `parameters.json` changed.

The position error of a car has two parts, along the axes of the ego car:

- **Longitudinal error**: forward positive. The lead is straight ahead, so the distance error fitted above is its
  longitudinal error (the spreads differ by about 1 mm) and stays as it is.
- **Lateral error**: left positive.
- **Total error** = √(longitudinal² + lateral²).

The settings:

- `other_cars` `fitted`: the Sedans that are not the lead get their own bias, spread, tau and misses.
- `lateral_error` `true`: adds the lateral error.
- `angle_factor` `true`: both spreads are multiplied by one fitted factor when a car is more than 45° off straight ahead.

`z₁` and `z₂` are OU processes plus white noise, as before, and independent of each other; `k` is 1 up to 45°:

```
longitudinal error = b(d)   + k(angle) · σ(d)   · z₁(t)
lateral error      = b_l(d) + k(angle) · σ_l(d) · z₂(t)
```

**Which rows.** K-Radar test frames, the same three drives left out. Other cars: Sedans more than 5 m ahead, less than
14 m to the side and at most 45° off straight ahead, 18,919 frames of 522 cars. Closer to the edges of the detector area
most cars are missed (80–87% when the centre is less than 3 m ahead), and that is the area, not the detector. The rule
that leaves out reference faults (a car that every detector reads off the same way) leaves out six more cars here, for
example kradar_050 T0006: +1.96, +1.95 and +1.93 m.

| | ASF | PV-RCNN++ | L4DR |
|---|---|---|---|
| Longitudinal error, spread: lead / other cars | 0.27 / 0.32 m | 0.25 / 0.34 m | 0.24 / 0.31 m |
| Lateral error, spread: lead / other cars | 0.21 / 0.22 m | 0.19 / 0.22 m | 0.20 / 0.21 m |
| **Total error, spread: lead / other cars** | **0.35 / 0.39 m** | **0.31 / 0.41 m** | **0.31 / 0.37 m** |
| Longitudinal error, tau: lead / other cars | 4.2 / 4.0 s | 5.5 / 3.7 s | 4.1 / 4.0 s |
| Lateral error, tau: lead / other cars | 2.7 / 1.7 s | 2.5 / 1.8 s | 2.3 / 2.3 s |
| Frames missed: lead / other cars | 5.7 / 21.3% | 8.2 / 18.9% | 4.9 / 16.5% |
| Factor at 45–60° (95%) | 1.74 (1.42–2.15) | 1.78 (1.27–2.39) | 1.18 (0.86–1.56) |
| Longitudinal alone / lateral alone | 1.74 / 1.74 | 1.73 / 1.95 | 1.17 / 1.19 |

The two errors hardly go together (correlation 0.02–0.04 for the other cars, 0.09–0.13 for the lead), so they are drawn
independently. The factor compares the total error of cars at 45–60° with cars within 45° at the same distance (7–16 m),
from about 300 frames of 140–155 cars. L4DR's interval includes 1. Fitted on half of the drives, the 90% range holds
94–98% of the other half's errors, so it is a little wide.

**Use.** `configs/fitted_around.json` switches all three on. With any of them on, the reported centre of every target is
its true centre plus the two errors. The lead is the nearest target ahead with its centre less than 2 m to the side,
decided from the true positions at every step. The plugin hands the position over as a range and an angle
(`bearing_error`), and the chain places the target after the last plugin, so a size plugin that changes the range after
`fitted` still works (`docs/UNIT.md`). A missed frame keeps the last angle. No closed-loop run has used these settings
yet. Every scenario in the pipeline holds one car besides the ego, so errors of several cars at once need new scenarios.

**Limits of this part.**

- The detectors give no box beside (beyond about 60°) or behind the car. There the plugin uses the values of the other
  cars ahead and the 45–60° factor. That is an assumption, not a measurement.
- The misses of other cars include cars hidden behind other cars, so for a car in plain view they are an upper bound. The
  `detection_spatial_v1` plugin (Zhuo) describes the same thing; use one of the two, with `misses` `false` for the other.
- The angle is measured from the centre of the ego's box in the simulation, from the origin of K-Radar's frame in the log.

## Limits

- One research car and one dataset; ASF, PV-RCNN++ and L4DR are research detectors, not a production sensor.
- Sedan only, up to 72 m. The results above are for the lead; for other cars see the section before this one.
- The errors are measured against the reference, which has its own error; 70–85% of the variance is shared by all
  three detectors (see "Checks on the data").
- The values per weather and the per-band tau change between the two halves of the drives, so we do not use them.
