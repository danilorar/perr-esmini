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

<!-- Add new experiments below this line -->
