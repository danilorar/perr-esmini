# Report experiments — planned runs

> **Correction, 2026-12-06. Do not use the ACC, ALKS, ECE or NCAP results below.** In those TASC runs the ego started at
> 0 km/h: ALKS never drove, ACC accelerated from standstill, ECE only followed the trajectory. The "ALKS is architecturally
> robust" statements are therefore wrong. The old NCAP import lost its start speed too. HiDrive results on TASC cases stand.
> These grids used PV-RCNN++, a lidar detector. The new runs are in `docs/EXPERIMENTS.md`, "Sensor breakdown".

A living list of experiments to run for the project report.
Add a row whenever an interesting comparison comes up. Once the list is
stable, do a cleanup pass, run everything, and generate figures.

Status values: `planned` | `running` | `done` | `skip`

---

## Scenario–controller mapping

Which scenario groups are a valid, meaningful test of each controller.
✓ = representative evaluation; ✗ = out of scope (results would be uninformative or misleading).

| Scenario group | N | HiDrive | ACC | ALKS_R157SM | ECE_ALKS_RefDriver |
|---|---:|:---:|:---:|:---:|:---:|
| `tasc_car_*` — rear-end C2C (TASC) | 98 | ✓ | ✓ | ✓ | ✓ |
| `tasc_cyclist_*` — rear-end C2VRU (TASC) | 21 | ✓ | ✓ | ✓ | ✓ |
| `ncap_ccr` — CCRs + CCRb + CCRm (50 kph) | 3 | ✓ | ✓ | ✓ | ✓ |
| `ncap_vru_cb` — CBNA + CBNAO + CBFA + CBLA | 4 | ✓ | ✓ | ✓ | ✓ |
| **Total** | **126** | 126 | 126 | 126 | 126 |

**Notes:**
- `tasc_bicycle_*` (21) are the same cases as `tasc_cyclist_*` with object_2 resized to bicycle
  dimensions; run them in place of `tasc_cyclist_*` only when investigating object-size error effects.
- ACC runs on all 126 scenarios; on C2VRU it has no AEB so collision rate will be near 100% —
  useful as a no-AEB reference rather than a capability test.
- ECE_ALKS_RefDriver always has a 1.15 s braking delay; it is used as the human-driver baseline
  against ALKS, not as a safety system.

---

## 1 — Detection model complexity (iid → spatial → Markov)

**Question:** How much does each layer of detection realism shift collision
rate and impact speed? Does the burst structure (Markov) matter beyond
the spatial miss rate alone?

| Field | Value |
|---|---|
| Configs | `configs/kradar_fitted/detection_variants/v1_iid.json` |
| | `configs/kradar_fitted/detection_variants/v2_spatial_iid.json` |
| | `configs/kradar_fitted/detection_variants/v3_spatial_markov.json` |
| Detector | PV-RCNN (all three use same base miss rate and spatial slopes) |
| Controller | HiDrive |
| Scenarios | `tasc_car_*` (98) + `tasc_cyclist_*` (21) + `ncap_ccr` (3) + `ncap_vru_cb` (4) = **126** |
| Seeds | 5 per scenario |
| Varies | Detection plugin only; OU/lateral/size/classify identical across all three |
| Run count | 126 × 5 seeds × 3 configs = **1 890 runs** |
| Metrics | Collision rate, impact speed (kph), TTC at first brake |
| Status | `planned` |

---

## 2 — Detector comparison (ASF vs PV-RCNN vs L4DR)

**Question:** How do the three K-Radar detectors compare in terms of AEB
performance degradation? Which detector's errors are most dangerous?

| Field | Value |
|---|---|
| Configs | `configs/kradar_fitted/baseline_asf.json` |
| | `configs/kradar_fitted/baseline_pvrcnn.json` |
| | `configs/kradar_fitted/baseline_l4dr.json` |
| Controller | HiDrive |
| Scenarios | `tasc_car_*` (98) + `tasc_cyclist_*` (21) + `ncap_ccr` (3) + `ncap_vru_cb` (4) = **126** |
| Seeds | 5 per scenario |
| Varies | All fitted subsystems change together (detection + OU + lateral + size + classify) |
| Run count | 126 × 5 seeds × 3 configs = **1 890 runs** |
| Metrics | Collision rate, impact speed (kph), TTC at first brake |
| Status | `planned` |

---

## 3 — Sensitivity analysis: which perception errors break each controller?

This experiment has two stages. Stage A is a global sensitivity screening
(Morris method) across all 9 error magnitude parameters. Stage B uses the
screening results to draw fragility curves for the most important parameters.

### Background: OAT screening (`experiments/oat_sanity.json`)

Before the full SA, a one-at-a-time (OAT) sanity check was run on
5 TASC car scenarios, 4 controllers, 1 seed. All 10 parameter groups were
swept (540 runs, `output/grids/oat_sanity/`). Key findings:

| Parameter | Range swept | HiDrive | ACC | ALKS | ECE | Verdict |
|---|---|---|---|---|---|---|
| `base_miss_rate` | 0×, 1×, 3× | sensitive | flat | flat | flat | include |
| `miss_mean_s` | 0×, 1×, 3× | small signal | small at 3× | flat | flat | include |
| `spread_scale` | 0×, 1×, 3× | flat | flat | flat | flat | include (may emerge globally) |
| `length_sigma_ref` | 0×, 1×, 3× | flat | flat | flat | flat | include (may emerge globally) |
| `range_slope_per_m` | 0×, 1×, 3× | flat | flat | flat | flat | include (may emerge globally) |
| `angle_slope_per_deg` | 0×, 1×, 3× | flat | flat | flat | flat | include (may emerge globally) |
| `range_start_m` | 0m, 20m, 50m | flat | flat | flat | flat | include (may emerge globally) |
| `condition` | range/rain/fog | flat | flat | flat | flat | skip — weather identical to range |
| `offset_m` | 0, 2, 5, 10, 20m | collapse at 5m | collapse at 10m | flat | flat | include |
| `lost_target` | predict / vanish | 20% → **80%** | 0% → **20%** | flat | flat | include |

**Key OAT finding — `lost_target` mode:** Switching from `predict` (controller
keeps a frozen prediction during detection-loss bursts) to `vanish` (controller
sees nothing) raised HiDrive's collision rate from 20% to 80% and created a new
failure mode in ACC. This is larger than the miss_rate effect and means the
K-Radar baseline with `predict` mode is **optimistic**: it understates the real
risk if firmware behaviour is closer to vanish. This distinction must be clearly
stated in the report and treated as a separate sensitivity dimension.

OAT limitation: local method (one parameter moves at a time from the K-Radar
operating point). It cannot detect parameters that only matter in combination,
or parameters whose effect only appears far from the K-Radar operating point.
Morris addresses both.

### Stage A — Morris screening (global sensitivity, all parameters)

**Question:** Across the full parameter space, which of the 9 error magnitude
parameters most influence `minimum_gap_m`, and do any of them interact?

The Morris method draws r=10 random starting points in the 9-dimensional
parameter space and from each walks one parameter at a time by a step Δ.
Each step produces one "elementary effect" (EE) for that parameter. Averaging
|EE| over all starting points gives μ* (importance); the standard deviation σ
captures nonlinearity and interactions.

**Parameters (d=9), normalized to [0,1]:**

| # | Parameter | Plugin | Physical range |
|---|---|---|---|
| 1 | `base_miss_rate` | detection_spatial_v1 | [0.0, 0.5] |
| 2 | `miss_mean_s` | detection_spatial_v1 | [0.1, 2.5] |
| 3 | `range_slope_per_m` | detection_spatial_v1 | [0.0, 0.007] |
| 4 | `angle_slope_per_deg` | detection_spatial_v1 | [0.0, 0.018] |
| 5 | `range_start_m` | detection_spatial_v1 | [0.0, 50.0] |
| 6 | `spread_scale` | fitted | [0.0, 10.0] |
| 7 | `offset_m` | fitted | [0.0, 20.0] |
| 8 | `length_sigma_ref` | size_bearing | [0.0, 1.0] |
| 9 | `lost_target` (0=predict, 1=vanish) | fitted | {0, 1} |

**Output:** `minimum_gap_m` — defined for every run (positive = safe, negative
= collision depth). Better than binary `collision` for Morris because EEs
can only be 0 or 1 with binary output.

| Field | Value |
|---|---|
| Grid | `experiments/morris_screening.json` (to be created) |
| Base config | `configs/kradar_fitted/baseline_pvrcnn.json` |
| Controllers | HiDrive, ACC, ALKS_R157SM, ECE_ALKS_RefDriver |
| Scenarios | 101 avoidable TASC scenarios (81 tasc_car + 20 tasc_cyclist) |
| Trajectories | r=10 per controller |
| Seeds | 1 per run (averaging across 101 scenarios provides statistical stability) |
| Run count | 10×(9+1) × 101 × 4 = **40,400 runs** (~13 min at 8 workers) |
| Output | μ* and σ per parameter per controller; scatter plot μ* vs σ |
| Status | `planned` |

**Decision rule:** A parameter is "sensitive" if its μ* exceeds the median
μ* by more than a factor of 2 for at least one controller. A parameter
"interacts" if σ/μ* > 0.5.

### Stage B — Fragility curves (sensitive parameters)

**Question:** At what error level does each controller fail, and what is
the safety margin above the K-Radar operating point?

One fragility curve per sensitive parameter: x-axis = parameter value,
y-axis = P(collision), one curve per controller, vertical reference line
at the K-Radar fitted value. Report `minimum_gap_m` distribution alongside
P(collision) to capture near-misses.

Three sweeps are planned (may be refined after Morris results):

**3B-1: Miss rate sweep**

| Field | Value |
|---|---|
| Sweep | `base_miss_rate`: 0×, 0.5×, **1× (K-Radar=12.1%)**, 2×, 4×(=48%) |
| Controllers | All 4 |
| Scenarios | 101 avoidable |
| Seeds | 10 per scenario |
| Runs | 101 × 4 × 5 × 10 = **20,200 runs** |

**3B-2: Systematic offset sweep**

| Field | Value |
|---|---|
| Sweep | `offset_m`: 0, 2, 5, 10, 20 m (`offset: fixed` in fitted plugin) |
| Controllers | All 4 |
| Scenarios | 101 avoidable |
| Seeds | 10 per scenario |
| Runs | 101 × 4 × 5 × 10 = **20,200 runs** |

**3B-3: Lost-target mode comparison**

| Field | Value |
|---|---|
| Sweep | `lost_target`: predict (K-Radar baseline) vs vanish |
| Controllers | All 4 |
| Scenarios | 101 avoidable |
| Seeds | 10 per scenario |
| Runs | 101 × 4 × 2 × 10 = **8,080 runs** |

**Total Exp 3:** Morris 40,400 + fragility 48,480 = **~89,000 runs** (~30 min).

**Metrics:** P(collision), mean minimum_gap_m with 95% bootstrap CI over scenarios.

**Expected narrative:** Emergency AEB (HiDrive) fails under two independent
mechanisms — stochastic detection loss (miss rate) and systematic calibration
error (range bias) — and critically under the firmware assumption of what happens
during detection loss. Following-distance controllers (ACC) share the calibration
vulnerability. (Withdrawn: the claims about ACC and ALKS, see the correction at the top.)

| Sub-exp | Status |
|---|---|
| OAT sanity (540 runs) | `done` — `output/grids/oat_sanity/` |
| OAT extended (4,040 runs, spread_scale + miss_rate) | `done` — `output/grids/oat_extended/` |
| OAT offset (2,020 runs, offset_m) | `done` — `output/grids/oat_offset/` |
| Morris screening (40,400 runs) | `done` — `output/grids/morris_screening/` |
| Fragility — miss rate (15,150 runs) | `done` — `output/grids/fragility_miss_rate/` |
| Fragility — offset (15,150 runs) | `done` — `output/grids/fragility_offset/` |
| Fragility — lost_target (6,060 runs) | `done` — `output/grids/fragility_lost_target/` |

**Key findings (Exp 3):**
- `offset_m` dominates: HiDrive collapses at 5m, ACC at 10m, ALKS flat at 0% across all offsets
- Miss rate degrades HiDrive gradually (8%→28% over 0–50%); ACC unaffected by miss rate alone
- `lost_target` mode has small effect at K-Radar baseline miss rate (12.1%) — effect is conditional on high miss rate (confirmed by Morris σ/μ* = 2.4–2.6)
- ALKS: withdrawn, the car never moved in these runs
- Morris output: `output/grids/morris_screening/morris_indices.csv`, plots `morris_scatter_cr.png`, `morris_bar_cr.png`
- Fragility plot: `output/fragility_curves.png`

---

**Total across all three experiments: ~93,000 runs (~30 min at 8 workers).**

<!-- Add new experiments below this line -->
