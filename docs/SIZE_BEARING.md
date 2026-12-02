# Distance and azimuth dependent physical-size error

`size_bearing` changes the physical length and width **perceived by the controller**.
It uses the existing Python plugin and C++ SIZE bridge interface; adding or changing
this plugin needs no engine rebuild. The bridge restores true dimensions immediately
after the controller step. Height is not currently an output of that interface.

The existing `size` plugin retains its meaning: a size assumption represented as
range scale/bias. `size_bearing` supplies dimension errors directly and, when
`keep` or `range_coupling` asks for it, passes them on to the range (below).

## Model

Distance r is planar sensor-origin to true target-box centre distance, in metres.
Azimuth beta is the wrapped angle from sensor forward to the target, in radians
internally and degrees in logs/configuration. It is NOT target heading or aspect angle.
The sensor starts at the ego-box centre, with optional `sensor_forward_m`,
`sensor_left_m` and `sensor_yaw_deg` mounting offsets. Positive lateral offset and
positive azimuth are left. No image renderer or sensor estimator runs here.

Define

```
u = log(1 + r/reference_distance_m)
v = (sin(beta)/sin(reference_bearing_deg))**2
phi = [1, u, v, u*v]
mu_k = dot(k_mu, phi)
sigma_k = k_sigma_ref * exp(dot(k_sigma_log, phi))
e_k = clip(mu_k + sigma_k*z_k, -max_abs_log_error, max_abs_log_error)
perceived_k = incoming_k * exp(e_k)       k = length or width
```

Used alone, incoming dimensions are the truth. Multiple dimension-changing plugins
compose multiplicatively in chain order. The features assume equal behaviour on the
left and right; add an odd angular term only when data support asymmetry.

`mu` and `sigma` are the mean and standard deviation of the UNCLIPPED log-ratio,
not metres or percentages. Before clipping, median output/input is exp(mu), mean is
exp(mu+sigma^2/2), and coefficient of variation is sqrt(exp(sigma^2)-1). Consequently
mu=0 with nonzero sigma is median-unbiased, not mean-unbiased. Clipping changes these
moments, so clipped samples must be included when validating the actual model.

The sigma reference is an amplitude, not automatically the standard deviation at
`reference_distance_m`: with a nonzero distance coefficient, u=log(2) there. For
identifiable fitting, either fix sigma_ref (e.g. to 1) and fit all four sigma-log
coefficients, or fix their constant term to 0 and fit sigma_ref plus the remaining
three. Do not fit the sigma reference and log-intercept freely at the same time.

Noise z is stationary unit Gaussian OU with rho=exp(-dt/correlation_time_s).
Each plugin label and target ID has independent seeded streams. Optional
`length_width_correlation` correlates length/width innovations and stationary states.
`correlation_time_s=0` gives independent samples every simulation step. This is a
simulation-step process; it does not implement a separate camera frame rate or delay.

## How a dimension error reaches the range

The bridge range is centre to centre, and the controller brakes on the gap to the
near end of the box. With the defaults, only length and width change, so which point
of the box stays right and whether the range itself is wrong are assumptions that
decide whether the error matters at all (`size_geometry` in EXPERIMENTS.md: with the
near end right, a length error changed nothing). Two settings make them explicit:

| Setting | Values | Range given to the controller |
|---|---|---|
| `keep` | `centre` (default) | unchanged: the centre stays, each end moves by half the length change, so the gap is wrong by that half |
| | `near_end` | += (output length − input length) / 2 × \|cos(target heading − line of sight)\|: the end facing the ego stays |
| `range_coupling` | `none` (default) | unchanged |
| | `width` or `length` | += (output/input − 1) × true range of that dimension: a camera that ranges from an assumed object size, as in `size` |

The two changes add, use the same line of sight from the ego centre as `box`, and are
logged as `range_shift_m` and `range_coupling_m`. Skipped frames (outside the domain,
wrong class) keep their range. The coupling factor is the dimension's own random draw,
so the range error inherits its distance/azimuth dependence, OU correlation and
clipping. Coupling `length` with `keep: near_end` adds both effects of one draw.

With sigma 0 the plugin equals the existing plugins exactly; the tests require
identical bridge replies (and, where esmini is built, identical `ego.csv` and
`metrics.csv`) for

| `size_bearing` | equals |
|---|---|
| `length_mu`/`width_mu` constant ln(s) | `box` with `length_scale`/`width_scale` s, same `keep` |
| `width_mu` constant ln(s), `range_coupling: width` | `size` scale s, then `box` `width_scale` s |
| `length_mu` constant ln(s), `range_coupling: length`, `keep: near_end` | `size` scale s, then `box` `length_scale` s, `keep: near_end` |

So results with sigma 0 can be read against `size_geometry` and `range_factors`, and
any difference with sigma > 0 comes from the random, distance/azimuth-dependent part.

## Neutral defaults, domain and limits

All default mean coefficients and sigma references are zero: a neutral plugin keeps
its incoming dimensions unchanged. Default domain: 0.1–150 m, |azimuth| <= 60 degrees.
Outside the domain it passes through unchanged and records `outside_domain`; it does
not hide the object or simulate field-of-view detection. By default it also passes
through when a preceding identification plugin marks the class wrong. Set
`only_correct_class=false` only when the experiment requires dimension errors in those
frames. Like `box` and `size`, it does not read whether detection hid the frame, so put
it where the chain puts those plugins: before detection when detection runs last (detection
then remembers the perceived range and size), after it when detection runs first.

The default log-error limit ln(4) bounds each plugin's multiplier to [0.25,4]. Clipping
is a declared numerical/model guard, NOT an inferred sensor property; both the raw
draw and clipping indicator are logged. Parameters are rejected if the deterministic
log-mean exceeds that limit or if log-ratio standard deviation exceeds 1 anywhere in
the configured domain. Those checks use the corners of the bilinear feature domain.

## Run

From the repository root, using the existing activated environment:

```
python -m pipeline list
python -m pipeline run configs/size_bearing_demo.json --output output/size_bearing_demo
python -m pipeline grid experiments/size_bearing_smoke.json --workers 1
python -m unittest discover tests -v
```

Use a new single-run output folder for each run. Set TME180_RUNTIME to the existing
engine location when it is outside this checkout. The installed local setup uses
`../rt` relative to this checkout, rather than its default `runtime/` directory.

`configs/size_bearing_demo.json` is deliberately marked as uncalibrated. Its nonzero
coefficients demonstrate increasing random variation and negative log-bias with
distance/absolute azimuth. They are not measured camera performance. The neutral
configuration and the no-error reference are controls. The nine-run smoke grid has
one seed per cell; it is an integration check, not a collision probability study.

Logs under `size_bearing.*` contain sensor distance/azimuth, application/skip flags,
true/input/estimated dimensions, mu/sigma, standard noise, raw log-errors, clipping
flags and final dimensional error in metres. Settings and `parameter_source` are
stored in the run summary and reproducibility metadata follows the normal pipeline.

## Calibrate and validate

Collect timestamp, track ID, true/estimated physical length and width, sensor distance
and azimuth, plus object class/pose where possible. Form log(estimated/true) residuals.
Fit conditional means and variances; constrain sigma positive and validate on held-out
tracks/sequences. Describe the coefficient source in `parameter_source`. Control for
target pose/class/occlusion so their effects are not silently attributed to azimuth.

Current TASC rear-end runs have azimuths around zero (the existing smoke runs are
within about +/-0.6 degrees). Large-azimuth behaviour needs independent validation
data and suitable geometry. Offline surface sweeps validate equations, not sensor
accuracy. To change azimuth, change target position or sensor pointing; rotating only
the target changes its aspect angle. Compare AEB variants on the same geometry and
seeds. The example controller reads length/width, enabling a bridge effect test;
an unchanged AEB result from another controller may indicate low input sensitivity.

Required checks include neutral equivalence, geometry/rotation, angular symmetry,
the distance-angle interaction, log-error statistics, OU and cross-dimension
correlation, target/label stream independence, clipping, protocol SIZE flags, true
dimension restoration and an actual controller response. Results remain sensitivity
results until validated against representative sensor dimension estimates.

## K-Radar fit (2026-12-02)

`configs/size_bearing_kradar_fit.json` holds every `size_bearing` parameter fitted on K-Radar. It replaces the
size level alone in `configs/size_bearing_kradar.json`, which took only the mean and sd from `parameters.json`.

Data: the corrected K-Radar tables of 2026-11-25 (`reference/kradar_P3.parquet` and `candidates/kradar_*.parquet`;
`tables.sha256` on `Aron-dev`, not yet on `main`). Test frames only. Reference Sedans ahead of the ego car within
|azimuth| <= 60°, paired with detector boxes as `Aron-dev`'s `pipeline/fit_kradar.py` does (3 m gate, duplicates
dropped); the pairing reproduces its counts (ASF 22,718 Sedan boxes, length ratio 0.990 sd 0.094, width 1.008 sd
0.114). Fitted set (ASF): 22,326 boxes, 566 cars, 53 recordings, 3.8–73.4 m, 95% of boxes within 38.6° azimuth.
Error = ln(detected / reference) for length and width.

Method:

1. Mean and log-sd as in the plugin (features 1, u, v, uv), fitted by Gaussian maximum likelihood. Three models:
   constant, distance (1, u) and full. Each is fitted on half the recordings of every weather group and scored on the
   other half (`fit_kradar.py`'s check split), as mean negative log-likelihood per box.
2. The model that predicts the held-out half best is fitted on all recordings. Intervals: bootstrap over recordings.
3. Correlation time: autocorrelation of the standardised error within each car's track, fitted with
   `fit_time_structure` from `fit_kradar.py` (OU part plus white part).
4. Length–width correlation: Pearson correlation of the two errors over all boxes.

Held-out score (lower is better), constant / distance / full:

| Detector | Length | Width |
|---|---|---|
| ASF | **−0.925** / −0.925 / −0.921 | **−0.798** / −0.792 / −0.796 |
| PV-RCNN++ | −0.857 / **−0.864** / −0.861 | −0.787 / −0.793 / **−0.794** |

The gains are below 0.01 per box and change sign between detectors. Distance and azimuth terms are therefore left at
zero: the size error does not grow with distance or azimuth in these data. All models hold 90–92% of the held-out
errors inside their 90% interval.

Fitted values:

| | ASF length | ASF width | PV-RCNN++ length | PV-RCNN++ width |
|---|---|---|---|---|
| log-mean (95% CI) | −0.014 (−0.027 to −0.0004) | 0.002 (−0.022 to 0.023) | −0.019 | 0.002 |
| log-sd (95% CI) | 0.093 (0.077–0.107) | 0.112 (0.100–0.121) | 0.100 | 0.115 |
| tau, OU part | 13.8 s, 0.81 | 15.1 s, 0.84 | 9.6 s, 0.74 | 11.2 s, 0.84 |
| autocorrelation at 1 s / 3 s | 0.74 / 0.65 | 0.77 / 0.70 | 0.67 / 0.53 | 0.76 / 0.66 |
| share of variance between cars | 0.80 | 0.82 | 0.69 | 0.89 |
| length–width correlation | 0.47 | | 0.47 | |

The config takes ASF: `length_mu` [−0.0143, 0, 0, 0], `length_sigma_ref` 0.0933, `width_mu` [0.0022, 0, 0, 0],
`width_sigma_ref` 0.1115, `correlation_time_s` 14, `length_width_correlation` 0.47.

Limits:

- The plugin has no white part. The fitted 16–19% of white variance is folded into the OU part, so the run error is a
  little more persistent than measured.
- The length error has heavy tails (excess kurtosis 8.7): 97.4% of the length errors, not 99%, lie inside the Gaussian
  99% interval. Width is close to Gaussian (kurtosis 0.3).
- Only 5% of boxes are beyond 39° azimuth and none beyond 73 m. The constant model is extrapolated there.
- The size error is measured. Whether it reaches the range (`range_coupling`) is still assumed: these detectors do not
  range from size.
- The fit code runs in a notebook, not in the repository: `main`'s `fit_kradar.py` refuses the corrected tables. It
  goes into `fit_kradar.py` once `Aron-dev` is merged.
