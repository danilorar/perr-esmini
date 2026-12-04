# K-Radar Detection Model Parameter Fit

**Reference profiles with unresolved object associations retained** · 4 December 2026

The fit is complete for ASF, PV-RCNN++ and L4DR. Each detector has a separate parameter profile for the existing spatial two-state Markov generator. The fit uses the revised, class-agnostic association results and retains supported low-overlap boxes as detections. Unresolved identities remain unknown; they are neither relabelled as misses nor removed from the sequences.

**These are assumption-dependent reference profiles for sensitivity experiments.** All three select a spatial Markov model with a context-dependent observation model on the validation recordings. However, free generation still produces too many unassigned observations and overly long complete unassigned episodes on the test recordings. The result does not establish a fully isolated, calibrated missing-object process. Runtime defaults have not been replaced.

## 1. Data, definitions and split

The data and identity audit are documented in the [missing-detection report](KRADAR_MISSING_DETECTION_REPORT_EN_20261204.md) and [identity report](KRADAR_DETECTION_IDENTITY_20261204.md). Each detector uses the same 75,716 eligible reference object-frames from 58 recordings. The reference is the supplied P3 export. Evaluation covers Sedan and BusOrTruck reference centres in x=[0,72] m, y=[−16,16] m and z=[−2,7.6] m. Candidate exports contain no scores below 0.30. A missing export is interpreted using the package README, without an independent inference-completion manifest.

The original recording split is preserved:

| Partition | Recordings | Object-frames | Continuous reference segments | Use |
| --- | ---: | ---: | ---: | --- |
| Train | 35 | 50,670 | 904 | Estimate parameters |
| Validation | 11 | 11,393 | 159 | Select among four specifications |
| Test | 12 | 13,653 | 253 | Evaluate the frozen fitted profiles |

These test recordings were inspected in earlier analyses. This is a retrospective held-out evaluation, not a new blind test. No controller scenario, braking outcome or collision metric enters estimation or selection.

There are **two generator states**, D (object detected) and M (object missed), but **three observable association outcomes**:

| Observation | Evidence | Constraint used by the fit |
| --- | --- | --- |
| A: accepted association | Class-agnostic geometric match or supported temporal identity | State D, conditional on the association being correct |
| B: no exported boxes | No candidate boxes in the entire frame | State M, under the export convention |
| U: unresolved identity | Boxes exist, but no accepted correspondence for this target | Either D or M |

The identity audit recovered 81 ASF, 114 PV-RCNN++ and 6 L4DR eligible object-frames with low overlap. These 201 observations stay in A, with their original position, size and class errors intact. Other unresolved geometry errors cannot be identified completely from the supplied data. They are kept in U, not declared to be confirmed absence.

## 2. Generator equations and parameter meanings

Let r be target range in metres and β its position bearing in degrees relative to the ego vehicle's forward direction. Bearing is not target heading. Define the excess beyond the fixed base region:

$$d_r=\max(0,r-20),\qquad d_\beta=\max(0,|\beta|-5).$$

The local stationary miss fraction is

$$p=\min\{0.5,\ p_0+k_r d_r+k_\beta d_\beta\}.$$

With sampling period Δt=0.1 s, the probability of recovering from M to D on the next sample is

$$q=\frac{\Delta t}{T_0}\exp(-\lambda_r d_r-\lambda_\beta d_\beta).$$

The probability of entering M from D is

$$a=\frac{p q}{1-p},\qquad
P_t=\begin{pmatrix}1-a_t&a_t\\q_t&1-q_t\end{pmatrix},$$

where rows are the previous state D/M and columns are the current state D/M. At constant geometry, the long-run miss fraction is p and the mean complete duration of the underlying miss process in an unbounded sequence is

$$E[L_M]=\frac{\Delta t}{q}=T_0\exp(\lambda_r d_r+\lambda_\beta d_\beta).$$

Thus p0 controls the base miss fraction, kr and kβ increase that fraction with range and absolute bearing, T0 controls the base duration, and λr and λβ lengthen the duration away from the base region. Increasing a decay coefficient reduces both a and q: it makes switches rarer while preserving p at fixed geometry. A higher miss fraction is not itself a next-frame entry probability.

New continuous reference segments initialize with P(M)=p. A segment ends at a real frame gap, loss of reference eligibility or track end; U does not break the chain. For moving geometry, the free-running miss probability follows

$$m_t=(1-m_{t-1})a_t+m_{t-1}(1-q_t),$$

so it need not equal the instantaneous p_t. The sample's pooled miss fraction and its finite, censored episode mean are not p0 and T0.

The 20 m and 5° hinges and the 0.5 cap are existing model assumptions, not estimated physical thresholds. Slopes and decays are constrained to be nonnegative. Estimation restricts p0 to [0.000001,0.5] and base recovery Δt/T0 to [0.005,0.999999], approximately T0∈(0.1,20] s. Zero estimated decay is a boundary solution within this model, not proof that range has no effect in reality.

## 3. How unresolved observations enter estimation

An extra **offline observation model** describes whether an underlying state receives a resolved label. It is not added to the runtime error generator:

$$
\begin{array}{c|ccc}
 &A&B&U\\\hline
D&s_D(x)&0&1-s_D(x)\\
M&0&s_M(x)&1-s_M(x)
\end{array}
$$

Here sD is the probability of an accepted association given D; sM is the probability of the particular B observation given M. An object can be missed while other objects still produce boxes, so sM is not generally one. These probabilities describe the analysis/export process, not additional physical sensor parameters.

Two alternatives were specified before this run. The constant model uses one intercept per state. The context model uses

$$x=(1,d_r/50,d_\beta/30,\log n_{ref}),\qquad
s_D(x)=\sigma(c_D^T x),\quad s_M(x)=\sigma(c_M^T x),\qquad
\sigma(z)=\frac{1}{1+e^{-z}}.$$

n_ref is the number of all supplied reference boxes in that frame, counted before the evaluation mask. It allows a frame containing many reference objects to have a different chance of producing zero boxes. Each observation coefficient is bounded to [−12,12]; probability evaluation is clipped to [10⁻¹²,1−10⁻¹²] for numerical stability. The spatial context specification estimates six generator parameters plus eight observation coefficients.

For the first frame of each object sequence, the prior is (1−p,p); it is multiplied directly by the A/B/U observation probabilities and normalized. On subsequent frames the forward recursion first predicts with P_t. If α is the previous normalized state distribution and e is the appropriate observation column, then

$$\widetilde\alpha_t=\alpha_{t-1}P_t,\quad
z_t=\sum_{s\in\{D,M\}}\widetilde\alpha_t(s)e_t(s),\quad
\alpha_t(s)=\widetilde\alpha_t(s)e_t(s)/z_t.$$

The objective is the mean negative log likelihood, −Σ log(z_t)/N, summed over object sequences. It sums over both possibilities at U; it does not create hard labels or connect observations across a removed unknown interval. The implementation uses analytic gradients and four initial parameter choices per primary fit.

Forward recursion is a standard way to sum hidden-state paths; see [Rabiner's HMM tutorial](https://www.cs.cmu.edu/~tom/10601_sp09/lectures/Rabiner_HMM_tutorial.pdf). Modelling resolution separately by state avoids assuming that identity uncertainty is independent of detection state. This choice is motivated by work on [non-ignorable observations in HMMs](https://arxiv.org/abs/2109.02770); that work does not validate our particular K-Radar observation model.

The approximation still matters: B is shared by all targets in a frame, accepted temporal associations use future anchors, and association difficulty can persist over time. Conditional independence of object-wise emissions is therefore a working approximation, not a coherent joint simulator of whole-frame export events. The simulations below evaluate object-wise marginal behaviour. Recording-level bootstrap preserves dependence within each sampled recording, but cannot repair an incorrect observation model.

## 4. Selected parameter profiles

Values below are **estimate [95% percentile interval]**, from 100 resamples of the 35 training recordings, jointly refitting generator and observation coefficients. All 100 fits converged for each detector. Intervals condition on the selected specification and accepted anchors; model selection and identity uncertainty are not included.

| Parameter | Unit | ASF | PV-RCNN++ | L4DR |
| --- | --- | --- | --- | --- |
| Base miss fraction, p0 | % | 4.99 [1.88, 9.38] | 12.12 [5.17, 20.19] | 2.38 [0.29, 5.44] |
| Range slope, kr | 1/m | 0.00479 [0.00321, 0.00728] | 0.00213 [0.00057, 0.00420] | 0.00377 [0.00227, 0.00529] |
| Bearing slope, kβ | 1/degree | 0.00871 [0.00644, 0.01363] | 0.00575 [0.00436, 0.00792] | 0.00660 [0.00543, 0.00773] |
| Base mean miss duration, T0 | s | 0.647 [0.406, 0.921] | 0.796 [0.592, 1.020] | 0.727 [0.474, 0.943] |
| Recovery range decay, λr | 1/m | 0.00688 [0.00000, 0.02040] | 0.00000 [0.00000, 0.00786] | 0.00000 [0.00000, 0.00495] |
| Recovery bearing decay, λβ | 1/degree | 0.01529 [0.00349, 0.02641] | 0.01040 [0.00280, 0.01842] | 0.01046 [0.00258, 0.02378] |

Common fixed settings: range_start_m=20, angle_start_deg=5, sensor_period_s=0.1. Do not silently substitute the runtime default sampling interval of 0.05 s; changing the interval requires an explicit conversion and renewed checks.

![Parameter estimates and conditional intervals](calibration/kradar_detection_partial_20261204/01_parameter_intervals.png)

For a simple reading, the ASF profile says that a target kept within 20 m and 5° has a model stationary miss fraction of about 4.99%, with an underlying mean missing duration of about 0.647 s. This is a fitted model statement, not an observed K-Radar rate for all nearby objects.

The exported [ASF](calibration/kradar_detection_partial_20261204/asf_parameters.json), [PV-RCNN++](calibration/kradar_detection_partial_20261204/pvrcnn_parameters.json) and [L4DR](calibration/kradar_detection_partial_20261204/l4dr_parameters.json) JSON files contain the nine existing generator settings with full precision. They are profile artifacts, not complete run configurations. Existing defaults and controller inputs are unchanged.

## 5. Selection and prediction results

Lower forward NLL is better. All three detectors select spatial_markov_context by the validation score:

| Specification | ASF | PV-RCNN++ | L4DR |
| --- | --- | --- | --- |
| fixed_markov_constant | 0.265492 | 0.253585 | 0.180282 |
| spatial_markov_constant | 0.255585 | 0.243549 | 0.169182 |
| fixed_markov_context | 0.225582 | 0.219653 | 0.156369 |
| spatial_markov_context | 0.222975 | 0.217543 | 0.155314 |

Here fixed/spatial refers to the detection transition model; constant/context refers to the offline observation model. The context alternatives improve the score more than the remaining spatial-versus-fixed difference. This indicates the importance of modelling how associations are observed, not just changing the dropout process.

For the selected model on the test partition:

| Detector | Test NLL | Difference from fixed/context | Paired recording 95% interval |
| --- | --- | --- | --- |
| ASF | 0.248500 | -0.003357 | [-0.006043, -0.000475] |
| PV-RCNN++ | 0.293186 | -0.002468 | [-0.004056, -0.000834] |
| L4DR | 0.184930 | -0.002886 | [-0.005281, -0.000549] |

The difference is selected minus fixed_markov_context, so negative favours the selected model. Intervals resample the 12 test recordings 2,000 times with fitted parameters held fixed. This is a retrospective uncertainty diagnostic, not another selection stage.

## 6. What free generation does and does not reproduce

The actual spatial error plugin was run for 100 random seeds along the test reference geometries, without resetting to observed detection states. The offline observation model then generated A/B/U outcomes. The table gives **observed / exact free model expectation** in percent. The final column is the model-minus-observed difference for B+U in percentage points, with a paired test-recording bootstrap interval:

| Detector | A (%) | B (%) | U (%) | Excess B+U (pp) [95% interval] |
| --- | --- | --- | --- | --- |
| ASF | 81.81 / 76.77 | 1.93 / 2.97 | 16.27 / 20.26 | +5.04 [-5.10, +12.89] |
| PV-RCNN++ | 81.44 / 76.71 | 3.79 / 4.13 | 14.77 / 19.16 | +4.73 [-6.27, +13.19] |
| L4DR | 86.49 / 82.89 | 1.36 / 1.93 | 12.15 / 15.18 | +3.60 [-4.62, +9.24] |

The point discrepancies show excess unassigned observations in this test sample. The recording intervals are wide and include zero, so these results do not establish a population-wide bias with high precision. The 100-seed ranges in the underlying results measure simulation variability for these fixed recordings and parameters; they are not recording-sampling confidence intervals.

![Observable outcomes on the test partition](calibration/kradar_detection_partial_20261204/02_test_observable_frequencies.png)

For temporal diagnostics, an **unassigned episode** is a consecutive run of B or U. It is not a verified sequence of genuinely missed objects. Observed / simulated values are:

| Detector | Complete mean (s) | Single-frame share (%) | Known-onset survival to 2 s (%) |
| --- | --- | --- | --- |
| ASF | 0.295 / 0.488 | 56.9 / 46.0 | 10.7 / 7.1 |
| PV-RCNN++ | 0.312 / 0.470 | 54.8 / 49.7 | 10.9 / 6.9 |
| L4DR | 0.261 / 0.461 | 50.0 / 45.9 | 5.2 / 6.5 |

Complete episodes have both observed onset and recovery. Their mean favours episodes that finish before a boundary. The 2 s tail uses known-onset episodes and retains right-censored continuation exposure. Unknown-onset episodes are excluded from that tail. Position-dependent sequence endings can still affect interpretation.

![Unassigned episode diagnostics](calibration/kradar_detection_partial_20261204/03_test_unassigned_episodes.png)

Mean complete episodes are too long for all three profiles on these fixed recordings. The simulation also underrepresents single-frame episodes, although L4DR's observed value lies within its seed range. The 2 s tail is too small for ASF and PV-RCNN++, while L4DR does not show the same discrepancy. A single average duration does not capture both brief interruptions and persistent episodes.

These failures could originate in the hidden detection process, the association-observation process or both. They do not, on their own, justify changing the physical interpretation of the generator.

## 7. Inferred missing states are not new truth labels

Given the accepted A and B anchors, the realized missing fraction in the test sample lies between B/N and (B+U)/N. Within those bounds, offline forward/backward inference gives a conditional state estimate. Separately, free generation predicts an expectation without conditioning on the observed outcomes:

| Detector | Observable bounds (%) | Conditional inferred miss (%) | Free expected miss (%) | Mean inferred M probability within U (%) |
| --- | --- | --- | --- | --- |
| ASF | 1.93–18.19 | 16.44 | 21.17 | 89.22 |
| PV-RCNN++ | 3.79–18.56 | 16.52 | 20.88 | 86.22 |
| L4DR | 1.36–13.51 | 11.77 | 15.04 | 85.61 |

The model assigns a high average missing probability to unresolved observations. This is an outcome of its transition and observation assumptions, not evidence that the ambiguous boxes have now been identified. No posterior is written back into the nullable `missed` label. The free expectation can exceed the observable upper bound for the particular observed sample because it is an expectation for new sequences, not a reconstruction constrained by those anchors; the discrepancy reinforces the limited data reproduction.

Observation assumptions also affect parameters. Keeping the spatial state model but changing only the observation specification gives:

| Detector | Observation model | Base p0 (%) | Base T0 (s) | Test free expected miss (%) |
| --- | --- | --- | --- | --- |
| ASF | constant | 4.88 | 0.848 | 21.55 |
| ASF | context | 4.99 | 0.647 | 21.17 |
| PV-RCNN++ | constant | 9.41 | 0.844 | 21.03 |
| PV-RCNN++ | context | 12.12 | 0.796 | 20.88 |
| L4DR | constant | 0.43 | 0.787 | 15.73 |
| L4DR | context | 2.38 | 0.727 | 15.04 |

For example, L4DR's base fraction changes substantially even though its pooled free expectation changes less. Bootstrap intervals within one specification do not cover all such structural uncertainty. The data support conditional reference profiles, not a uniquely established physical missing-detection process.

## 8. Verification and reproducibility

The full project suite passed **145 tests**, including 10 new tests for this estimation path. They check exhaustive hidden-path likelihoods, analytic gradients, unknown-frame continuity, known anchors, backward inference, whole-sequence bootstrap weighting, synthetic parameter recovery with state-dependent ambiguity, and stability under extremely small recovery probabilities.

An independent implementation using explicit 2×2 matrices recounts every selected-model forward probability across train, validation and test. Maximum log-probability difference is below 1.7×10⁻¹⁴. Actual-plugin conditional probabilities agree with the independently written generator equations within 1.7×10⁻¹⁶ on the test trajectories; all three 100-seed means are consistent with their exact finite-trajectory expectations. These checks verify calculation and implementation, not real-data adequacy. Input data, audited labels and fitting sources remained unchanged during fitting and verification.

The first bootstrap attempt stopped on floating-point cancellation at extremely small recovery probabilities. That incomplete output is retained locally under `output/kradar_detection_partial_20261204_failed_numeric`. The final run was restarted after a stable two-mass recursion and a regression test were added. Only the completed, verified run is used here.

With the audited data present and a C compiler plus the project's Python environment available:

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
  .venv/bin/python tools/fit_kradar_partial.py \
  --output output/kradar_detection_partial_repeat \
  --bootstrap 100 --seeds 100 --workers 3

.venv/bin/python tools/verify_kradar_partial.py \
  --output output/kradar_detection_partial_repeat

MPLCONFIGDIR=/private/tmp/tme180-matplotlib .venv/bin/python \
  tools/report_kradar_partial.py \
  --input output/kradar_detection_partial_repeat \
  --snapshot output/kradar_detection_partial_repeat/report_assets \
  --report output/kradar_detection_partial_repeat/KRADAR_DETECTION_FIT_20261204.md

.venv/bin/python -m unittest discover tests
```

The fit output directory must be new. Full bootstrap replicates, simulated sequences and posterior diagnostics stay in the local `output` directory. The documentation snapshot contains [the frozen protocol](calibration/kradar_detection_partial_20261204/protocol.json), [all candidate fits and validation results](calibration/kradar_detection_partial_20261204/results.json), [independent verification](calibration/kradar_detection_partial_20261204/verification.json), [report aggregates](calibration/kradar_detection_partial_20261204/report_data.json) and [input/source hashes](calibration/kradar_detection_partial_20261204/input_code_hashes.json).

## 9. Interpretation and next improvements

These three profiles can serve as distinct K-Radar-informed assumptions in the general error generator, alongside explicit parameter sweeps. They should not be pooled into a detector-independent calibrated risk or tuned to obtain a desired result from one controller.

The next step for improving empirical calibration is to review a stratified sample of unresolved intervals and accepted temporal associations, covering both short and long episodes, geometry and crowded frames. Better identity evidence would test whether the fitted model is assigning too much of U to M. A subsequent observation model can explicitly represent frame-shared export events and persistent association ambiguity. Only after distinguishing those effects should duration dependence or an additional detection state be introduced; each change should be selected with validation recordings and assessed on fresh data where available.

The present implementation keeps the existing two-state generator and produces reviewable reference profiles. Controller studies using them remain **sensitivity results**, with the stated association and sampling assumptions.

## Appendix: selected offline observation coefficients

Feature order is (1, d_r/50, d_β/30, log n_ref). These coefficients reproduce the selected fitting likelihood; they are not runtime dropout settings.

| Detector | Hidden state | Intercept | Range | Bearing | Log reference count |
| --- | --- | --- | --- | --- | --- |
| ASF | detected | 6.07186 | -2.51085 | -2.18170 | -0.18100 |
| ASF | missed | 0.02867 | -0.73755 | 0.01692 | -1.32091 |
| PV-RCNN++ | detected | 5.55676 | -2.72407 | -2.13695 | 0.10187 |
| PV-RCNN++ | missed | 0.45373 | -0.49127 | -0.08893 | -1.35018 |
| L4DR | detected | 7.49416 | -4.78452 | -3.27306 | 0.26281 |
| L4DR | missed | -0.37513 | -0.17573 | 0.41683 | -1.45055 |
