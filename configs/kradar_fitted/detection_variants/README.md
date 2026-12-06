# Detection model variants (complexity progression)

Three configs that isolate the effect of detection model complexity.
Everything else is identical across all three: PV-RCNN OU range error,
lateral error, angle factor, size, and classification (all K-Radar fitted).
Only the detection plugin changes.

| Config | Detection model | What it adds over previous |
|---|---|---|
| `v1_iid.json` | `detection` iid | Baseline: flat miss rate, each frame independent |
| `v2_spatial_iid.json` | `detection_spatial_iid` | Miss rate grows with range + angle; still iid |
| `v3_spatial_markov.json` | `detection_spatial_v1` | Same as v2 + bursts (~0.80 s mean miss duration) |

`v3_spatial_markov.json` is identical in outcome to `../baseline_pvrcnn.json`
(same detector, same parameters). It is duplicated here so the three-way
comparison is self-contained.

All use PV-RCNN parameters (12.1% base miss rate). Spatial slopes and burst
duration are from April's K-Radar fit
(`docs/calibration/kradar_detection_partial_20261204/pvrcnn_parameters.json`).
The flat miss rate in v1 uses the same base_miss_rate so the three share the
same zero-range, zero-angle miss probability.

## How to run

```bash
python -m pipeline run configs/kradar_fitted/detection_variants/v1_iid.json \
    --output output/detection_variants/v1_iid
python -m pipeline run configs/kradar_fitted/detection_variants/v2_spatial_iid.json \
    --output output/detection_variants/v2_spatial_iid
python -m pipeline run configs/kradar_fitted/detection_variants/v3_spatial_markov.json \
    --output output/detection_variants/v3_spatial_markov
```
