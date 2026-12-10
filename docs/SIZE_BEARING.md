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

## K-Radar fit (2026-12-03)

Short bilingual summary: [SIZE_FIT_SUMMARY_ZH_EN.md](SIZE_FIT_SUMMARY_ZH_EN.md).

Three detectors (ASF, PV-RCNN++, L4DR) on the corrected K-Radar tables of 2026-11-25, with the pairing, test frames and
reference checks of `Aron-dev`'s `pipeline/fit_kradar.py` (commit `befd07f`): boxes paired to reference boxes within 3 m,
nearest first; recordings `kradar_003`, `kradar_041`, `kradar_052` and one lead track that `fit_kradar` flags as reference
faults left out. Error = ln(detected / reference) for length and width. Two samples:

- **lead**: the nearest reference Sedan ahead in the ego lane, as `fit_kradar.lead_size`. This reproduces Aron's
  `lead_size` exactly (ASF length sd 0.07826, width 0.10392) and is what the perception unit (`docs/UNIT.md` on
  `Aron-dev`) uses. ASF / PV-RCNN++ / L4DR: 5,283 / 5,143 / 5,331 boxes, 93 / 93 / 99 cars, 43–45 recordings.
- **all**: every Sedan ahead within |azimuth| <= 60°. 21,821 / 22,278 / 22,771 boxes, 553–566 cars, 48–50 recordings.

Method:

1. Gaussian maximum likelihood of the mean and log-sd with four feature sets: constant; distance (1, u); hump
   (1, u, u²), to test Aron's finding that the lead's length spread is largest at 25–45 m; and full (1, u, v, uv).
2. Held-out score (mean negative log-likelihood per box) on two splits of whole recordings: Aron's halves per weather
   group (`fit_kradar` check) and Zhuo Ma's split (`docs/calibration/kradar_fn_corrected_20261201/split.json`): fit on
   her training and validation recordings, score on her test recordings. A term is kept only if it wins on both.
3. Final values on all recordings; 95% intervals from a bootstrap over recordings (500).
4. Tau and OU share from the within-track autocovariance with `fit_kradar.fit_time_structure`; share between cars as in
   `lead_size` (variance of the means of tracks with 20+ frames over the total).

Values (log-mean, log-sd with 95% interval; tau; length–width correlation):

| Detector | Sample | Length | Width | Tau L / W | Corr. |
|---|---|---|---|---|---|
| ASF | lead | −0.003, 0.078 (0.061–0.095) | +0.015, 0.104 (0.086–0.117) | 12.0 / 14.1 s | 0.57 |
| PV-RCNN++ | lead | −0.007, 0.082 (0.064–0.098) | +0.017, 0.106 (0.084–0.124) | 11.0 / 9.6 s | 0.48 |
| L4DR | lead | +0.009, 0.074 (0.052–0.093) | +0.020, 0.098 (0.078–0.116) | 8.7 / 10.7 s | 0.58 |
| ASF | all | −0.015, 0.094 (0.077–0.107) | +0.002, 0.112 (0.099–0.120) | 14.1 / 15.1 s | 0.47 |
| PV-RCNN++ | all | −0.019, 0.101 (0.085–0.115) | +0.002, 0.115 (0.103–0.127) | 10.0 / 11.2 s | 0.46 |
| L4DR | all | +0.003, 0.096 (0.079–0.110) | +0.008, 0.113 (0.099–0.125) | 9.4 / 9.6 s | 0.50 |

OU share 0.72–0.88; share between cars 0.65–0.96. The length error has heavy tails (excess kurtosis 3.5–13; 96–97% of
boxes inside the Gaussian 99% interval); the width is close to Gaussian (0.3–1.5).

What the held-out comparison shows:

- **Lead width grows with distance.** The distance model wins on both splits for PV-RCNN++ and L4DR; for ASF it ties on
  Aron's halves and wins on Zhuo Ma's split. Per band, the lead's width sd is 0.06–0.075 at 0–25 m, 0.09–0.10 at
  25–45 m and 0.11–0.12 at 45–72 m for all three detectors. Fitted law (plugin form, `width_sigma_log` [0, b, 0, 0]):
  sd 0.078 / 0.069 / 0.072 at 15 m and 0.121 / 0.129 / 0.115 at 60 m (ASF / PV-RCNN++ / L4DR). Beyond 72 m it is
  extrapolated (PV-RCNN++ 0.26 at 150 m).
- **Lead length: no law.** The middle band is largest, as Aron found, but the band intervals overlap, and the hump
  model wins on both splits only for PV-RCNN++. Length stays constant.
- **All cars:** a distance term for the length wins on both splits for all three detectors, but by 0.001–0.009 per
  box (sd about 0.09 at 15 m, 0.10–0.11 at 60 m). The width is nearly flat (band sd 0.11–0.12), unlike the lead's.
- **Azimuth:** for same-direction cars in clear view the width sd rises from 0.10–0.11 at 0–5° to 0.11–0.13 beyond
  15°, with overlapping intervals; the full model is not consistently better. No azimuth term; the TASC car-car
  cases are close to 0°.
- **Lead against all:** the lead's spread is smaller. Heading and occlusion explain little of it: same-direction cars
  in clear view still give length 0.091–0.094 and width 0.110–0.114. Configurations for the car ahead use the lead.

`configs/size_bearing_kradar_fit.json` holds L4DR's lead values with the width law (L4DR is the team's headline
detector in `sensor_breakdown`; the perception unit uses the same law with PV-RCNN++ values). The team's other runs
leave the range alone (`range_coupling` `none`), and there the size error changes who crashes in no run
(`unit_kradar_width`, `sensor_breakdown`). `experiments/size_bearing_kradar_fit.json` asks what the assumed camera
link does with L4DR's lead values, with the width spread constant and growing with distance: at braking start (about
15 m) the law gives 0.072 instead of 0.098. Result (2026-12-10): of the 81 safe cases, 6.5% of runs crash with the
constant spread and 2.8% with the law; paired, 30 runs crash only with the constant spread and none only with the law
(`docs/EXPERIMENTS.md`).

Limits:

- `size_bearing` has no white part; the 12–28% of white variance is folded into the OU part, with the length's tau for
  both dimensions (as `lead_size`).
- The detectors do not range from size: the size error is measured, the camera link is assumed.
- The fit runs in a notebook on the teacher's tables, which stay out of Git; the code goes into `fit_kradar.py` once
  `Aron-dev` is merged.
