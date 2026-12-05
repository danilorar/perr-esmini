# K-Radar Fitted Baseline Configs

These three configs are the **fully K-Radar fitted baseline** — every subsystem uses
parameters fitted from real K-Radar data, not assumed values. One config per detector.

## What is fitted in each config

| Plugin | Subsystem | Source |
|---|---|---|
| `detection_spatial_v1` | Miss probability (spatial: grows with range + angle) | April's fit — `docs/calibration/kradar_detection_partial_20261204/` |
| `fitted` (range error) | OU range bias + noise, by distance band | Aron-dev fit — `pipeline/kradar/parameters.json` |
| `fitted` (lateral error) | Lateral position error, by car class | Aron-dev fit — `pipeline/kradar/parameters.json` |
| `fitted` (angle factor) | Miss rate widens off-axis (45–60°) | Aron-dev fit — `pipeline/kradar/parameters.json` |
| `size_bearing` | Length/width error | Aron-dev fit — `pipeline/kradar/parameters.json` (lead_size) |
| `classify` | Wrong-class probability from box size | Aron-dev fit — `pipeline/kradar/parameters.json` (class_from_size) |

`size_bearing` width slope is not yet K-Radar fitted (Yecheng Wang's fit pending); the
current width coefficients are from `parameters.json` lead_size entries.

## Detectors

| Config | Detector | Miss rate (base) | Range spread (all dist.) | Notes |
|---|---|---|---|---|
| `baseline_asf.json` | ASF (camera + 4D radar + lidar) | 5.0% | ~0.56 m OU | Fewest misses |
| `baseline_pvrcnn.json` | PV-RCNN++ (lidar) | 12.1% | ~0.24 m OU | Most misses, lowest range noise |
| `baseline_l4dr.json` | L4DR (4D radar + lidar) | 2.4% | ~0.24 m OU | Fewest misses overall |

## How to run

```bash
python -m pipeline run configs/kradar_fitted/baseline_asf.json --output output/kradar_fitted/asf
python -m pipeline run configs/kradar_fitted/baseline_pvrcnn.json --output output/kradar_fitted/pvrcnn
python -m pipeline run configs/kradar_fitted/baseline_l4dr.json --output output/kradar_fitted/l4dr
```

The scenario and controller fields can be changed freely; the error chain is what matters here.
