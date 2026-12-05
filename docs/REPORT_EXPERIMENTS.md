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
| `tasc_cyclist_*` — rear-end C2VRU (TASC) | 21 | ✓ | ✗ | ✓ | ✓ |
| `ncap_ccr` — CCRs + CCRb + CCRm (50 kph) | 3 | ✓ | ✓ | ✓ | ✓ |
| `ncap_vru_cb` — CBNA + CBNAO + CBFA + CBLA | 4 | ✓ | ✗ | ✓ | ✓ |
| **Total** | **126** | 126 | 101 | 126 | 126 |

**Notes:**
- `tasc_bicycle_*` (21) are the same cases as `tasc_cyclist_*` with object_2 resized to bicycle
  dimensions; run them in place of `tasc_cyclist_*` only when investigating object-size error effects.
- ACC is included on C2C scenarios to show the collision rate *without* AEB — a meaningful contrast.
- ACC is excluded from C2VRU scenarios because the target is not in the following lane.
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

## 3 — Controller comparison (HiDrive vs ACC vs ALKS vs ECE)

**Question:** Given K-Radar errors (PV-RCNN baseline), how does the choice
of controller affect collision rate and impact speed? Does ALKS outperform
HiDrive, and how far does the ECE reference driver fall behind?

| Field | Value |
|---|---|
| Config | `configs/kradar_fitted/baseline_pvrcnn.json` (fixed) |
| Controllers | HiDrive, ACC, ALKS_R157SM, ECE_ALKS_RefDriver |
| Scenarios | Per mapping table above (ACC excluded from C2VRU) |
| | `tasc_car_*` (98) × 4 controllers |
| | `tasc_cyclist_*` (21) × 3 controllers (no ACC) |
| | `ncap_ccr` (3) × 4 controllers |
| | `ncap_vru_cb` (4) × 3 controllers (no ACC) |
| Seeds | 5 per scenario |
| Run count | (98×4 + 21×3 + 3×4 + 4×3) × 5 seeds = **2 395 runs** |
| Metrics | Collision rate, impact speed (kph), TTC at first brake |
| Status | `planned` |

---

**Total across all three experiments: ~6 175 runs.**

<!-- Add new experiments below this line -->
