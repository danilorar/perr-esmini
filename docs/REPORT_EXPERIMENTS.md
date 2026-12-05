# Report experiments — planned runs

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

## 3 — Controller robustness sweep

**Question:** How much perception degradation can each controller tolerate
before it fails? The K-Radar fitted miss rate is the reference point on the
curve — how much margin does each controller have above it?

The sweep varies the miss rate multiplier applied to the PV-RCNN base miss
rate (12.1%). All other error components (OU range error, lateral, size,
classify) stay fixed at the PV-RCNN fitted values throughout.

| Field | Value |
|---|---|
| Base config | `configs/kradar_fitted/baseline_pvrcnn.json` |
| Controllers | HiDrive, ACC, ALKS_R157SM, ECE_ALKS_RefDriver |
| Scenarios | All 126 |
| Sweep | Miss rate multiplier: 0×, 0.5×, **1× (K-Radar reference)**, 2×, 4× |
| | → miss rates: 0%, ~6%, ~12% (fitted), ~24%, ~48% |
| Seeds | 3 per scenario |
| Run count | 126 × 4 controllers × 5 levels × 3 seeds = **7 560 runs** |
| Metrics | Collision rate vs miss rate multiplier (curve per controller) |
| Key result | Threshold multiplier at which collision rate exceeds 50%; margin above 1× |
| Status | `planned` |

---

**Total across all three experiments: ~11 340 runs.**

<!-- Add new experiments below this line -->
