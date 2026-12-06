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

- `other_cars` `fitted`: a car that is not the lead gets the bias, spread, tau and misses of its class. The class is
  the car's heading against the ego's: **same way** (less than 45° between the two headings), **oncoming** (more than
  135°) or **across** (the rest).
- `lateral_error` `true`: adds the lateral error.
- `angle_factor` `true`: both spreads are multiplied by a factor `k` that is 1 up to 45° off straight ahead, rises in a
  straight line to the fitted value at 60° and stays there.

`z₁` and `z₂` are OU processes plus white noise, as before, and independent of each other:

```
longitudinal error = b(class, d)   + k(angle) · σ(class, d)   · z₁(t)
lateral error      = b_l(class, d) + k(angle) · σ_l(class, d) · z₂(t)
```

**Which rows.** K-Radar test frames, the same three drives left out. Other cars: Sedans more than 5 m ahead, less than
14 m to the side and at most 45° off straight ahead. Closer to the edges of the detector area most cars are missed
(80–87% when the centre is less than 3 m ahead), and that is the area, not the detector. The rule that leaves out
reference faults (a car that every detector reads off the same way) leaves out six more cars here, for example
kradar_050 T0006: +1.96, +1.95 and +1.93 m. Only cars in clear view count: less than 20% of the car's width, seen from
the ego, is behind one nearer labelled object. That leaves 13,457 frames.

**Why classes.** Pooled, the other cars look worse than the lead (longitudinal spread 0.31–0.34 m against 0.24–0.27 m,
17–21% of frames missed against 5–8%). That is the mix of traffic, not the place beside the lead: a car going the same
way has the lead's values, and the rest comes from oncoming and crossing cars and from cars behind other cars.

| | ASF | PV-RCNN++ | L4DR |
|---|---|---|---|
| Frames, cars: lead / same way / oncoming / across | 5,603, 106 / 8,040, 171 / 4,512, 262 / 905, 42 | same | same |
| Longitudinal error, spread: lead / same way / oncoming / across | 0.27 / 0.27 / 0.36 / 0.31 m | 0.25 / 0.26 / 0.37 / 0.35 m | 0.24 / 0.26 / 0.36 / 0.31 m |
| Lateral error, spread: lead / same way / oncoming / across | 0.21 / 0.17 / 0.19 / 0.57 m | 0.19 / 0.15 / 0.18 / 0.55 m | 0.20 / 0.16 / 0.19 / 0.47 m |
| **Total error, spread: lead / same way / oncoming / across** | **0.35 / 0.32 / 0.41 / 0.65 m** | **0.31 / 0.30 / 0.41 / 0.65 m** | **0.31 / 0.31 / 0.41 / 0.56 m** |
| Longitudinal error, tau: lead / same way / oncoming / across | 4.2 / 4.8 / 2.2 / 1.3 s | 5.5 / 4.4 / 3.3 / 0.6 s | 4.1 / 5.2 / 2.7 / 18.6 s |
| Lateral error, tau: lead / same way / oncoming / across | 2.7 / 1.7 / 1.8 / 0.7 s | 2.5 / 1.6 / 2.4 / 0.8 s | 2.3 / 1.7 / 2.6 / 4.0 s |
| Frames missed: lead / same way / oncoming / across | 5.7 / 9.0 / 20.1 / 46.7% | 8.2 / 10.6 / 19.7 / 38.0% | 4.9 / 7.1 / 15.3 / 39.8% |
| Factor at 45–60° (95%) | 1.59 (1.17–2.07) | 1.82 (1.23–2.54) | 1.24 (0.85–1.77) |
| Longitudinal alone / lateral alone | 1.66 / 1.54 | 1.85 / 1.59 | 1.20 / 1.33 |

The two errors hardly go together (correlation 0.02–0.04 over the other cars, 0.09–0.13 for the lead), so they are drawn
independently; so are the errors of two cars in the same frame (0.01–0.15). The factor compares cars at 45–60° with cars
within 45° at the same distance (7–16 m), inside each class, so that more oncoming cars beside the ego do not count as an
effect of the angle. It rests on about 300 frames of 130–144 cars, two frames per car, and L4DR's interval includes 1.

**How much to trust each class.**

- Same way and oncoming: fitted on half of the drives, the 90% range holds 85–96% of the other half's errors.
- Across: 42 cars. The two halves disagree (lateral spread 0.3–0.5 m in one, 0.7–0.9 m in the other), and its range
  bands hold 5–37 cars. `fitted` therefore uses a class's row over all frames wherever a range band or weather group of
  that class rests on fewer than 50 cars; for the crossing cars that is every band.
- Large errors are rarer in the model than in the log. The longitudinal error of a car going the same way is beyond
  0.75 m in 1.5–2.1% of frames; one normal spread gives 0.4–0.6%. A whole-run offset per car, as `offset` `target` does
  for the lead, would give 0.7–1.5%, and nothing for the oncoming and crossing cars, most of which are seen for less
  than 2 s. It is not built for the other cars.
- Inside a class the errors still grow with the car's speed against the ego: going the same way, the longitudinal spread
  is 0.18–0.23 m below 1.5 m/s and 0.28–0.29 m above; oncoming cars that stand still against the ego (12 cars, at a
  stop) have 0.12–0.15 m and 2–4% missed frames. The model does not use that speed, so each class describes the traffic
  K-Radar met.

**Use.** `configs/fitted_around.json` switches all three on. With any of them on, the reported centre of every target is
its true centre plus the two errors. The lead is the nearest target ahead with its centre less than 2 m to the side,
whatever its heading, decided from the true positions at every step, as in the fit; the class of every other target
comes from its true heading at every step. The plugin hands the position over as a range and an angle
(`bearing_error`), and the chain places the target after the last plugin, so a size plugin that changes the range after
`fitted` still works (`docs/UNIT.md`). A missed frame keeps the last angle. No closed-loop run has used these settings
yet. Every scenario in the pipeline holds one car besides the ego, so errors of several cars at once need new scenarios.

**Limits of this part.**

- The detectors give no box beside (beyond about 60°) or behind the car. There the plugin uses the values of the cars
  ahead and the 45–60° factor. That is an assumption, not a measurement.
- The values are for cars in clear view, and only labelled objects count as cover. The plugin does not hide a car behind
  another; behind a labelled object the log has 21–30% missed frames for cars going the same way. The
  `detection_spatial_v1` plugin (Zhuo Ma) describes misses by distance and angle, fitted on all cars in the area; the
  perception unit uses it in place of these misses (`misses_from` `earlier_plugin`, `docs/UNIT.md`).
- The angle is measured from the centre of the ego's box in the simulation, from the origin of K-Radar's frame in the log.

## Limits

- One research car and one dataset; ASF, PV-RCNN++ and L4DR are research detectors, not a production sensor.
- Sedan only, up to 72 m. The results above are for the lead; for other cars see the section before this one.
- The errors are measured against the reference, which has its own error; 70–85% of the variance is shared by all
  three detectors (see "Checks on the data").
- The values per weather and the per-band tau change between the two halves of the drives, so we do not use them.
