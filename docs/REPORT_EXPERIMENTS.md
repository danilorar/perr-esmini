# Report experiments — planned runs

A living list of experiments to run for the project report and proposal.
Add a row whenever an interesting comparison comes up. Once the list is
stable, we do a cleanup pass, run everything, and generate figures.

Status values: `planned` | `running` | `done` | `skip`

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
| Varies | Detection plugin only; OU/lateral/size/classify identical across all three |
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
| Varies | All fitted subsystems change together (detection + OU + lateral + size) |
| Metrics | Collision rate, impact speed (kph), TTC at first brake |
| Status | `planned` |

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
| `ncap_ccftap` — CCFtap (10/30 kph) | 1 | ✗ | ✗ | ✓ | ✓ |

**Notes:**
- `tasc_bicycle_*` (21) are the same cases as `tasc_cyclist_*` with object_2 resized to bicycle dimensions; run them in place of `tasc_cyclist_*` only when investigating object-size error effects.
- ACC is included on C2C scenarios because the results show the collision rate *without* AEB — a meaningful contrast, not a capability test.
- ACC is excluded from C2VRU and CCFtap because the target is not in the following lane; ACC has no defined behaviour there.
- ECE_ALKS_RefDriver always has a 1.15 s braking delay; it is used as the human-driver baseline against ALKS, not as a safety system.

<!-- Add new experiments below this line -->
