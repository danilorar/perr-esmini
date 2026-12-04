#!/usr/bin/env python3
"""Publish the offline partial-observation fit and its limitations, without refitting."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
import numpy as np
import pandas as pd

from pipeline.calibration import kradar as k
from pipeline.calibration import partial as h

ORDER = ('asf', 'pvrcnn', 'l4dr')
NAMES = ('ASF', 'PV-RCNN++', 'L4DR')
PARAMETERS = (
    ('base_miss_rate', 'Base miss fraction, p0', '%', 100),
    ('range_slope_per_m', 'Range slope, kr', '1/m', 1),
    ('angle_slope_per_deg', 'Bearing slope, kβ', '1/degree', 1),
    ('miss_mean_s', 'Base mean miss duration, T0', 's', 1),
    ('recovery_range_decay_per_m', 'Recovery range decay, λr', '1/m', 1),
    ('recovery_angle_decay_per_deg', 'Recovery bearing decay, λβ', '1/degree', 1),
)


def style(ax, ylabel):
    ax.spines[['top', 'right']].set_visible(False)
    ax.grid(axis='y', alpha=.18)
    ax.set_axisbelow(True)
    ax.set_ylabel(ylabel)


def save(fig, path):
    fig.savefig(path, dpi=180, bbox_inches='tight', facecolor='white')
    plt.close(fig)


def table(headers, rows):
    return '\n'.join(['| ' + ' | '.join(headers) + ' |',
                      '| ' + ' | '.join(['---'] * len(headers)) + ' |'] +
                     ['| ' + ' | '.join(map(str, row)) + ' |' for row in rows])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    source, assets, report = args.input.resolve(), args.snapshot.resolve(), args.report.resolve()
    assets.mkdir(parents=True, exist_ok=True)
    result = json.loads((source/'results.json').read_text())
    verification = json.loads((source/'verification.json').read_text())
    assert result['inputs_and_code_unchanged'] and verification['raw_inputs_labels_and_fitting_sources_unchanged']
    for path, digest in json.loads((source/'input_code_hashes.json').read_text()).items():
        assert k.sha256(ROOT/path) == digest, path
    fits = result['detectors']
    selected = {n: fits[n]['candidates'][fits[n]['selected']] for n in ORDER}
    derived = {}
    for name in ORDER:
        labels = pd.read_parquet(ROOT/f'output/kradar_identity_audit_20261204/{name}_identity_labels.parquet')
        partitions = {split: h.prepare(labels, split) for split in ('train', 'validation', 'test')}
        data = partitions['test']
        frame = data['frame']
        counts = {split: dict(rows=len(d['frame']), recordings=int(d['frame'].recording_id.nunique()),
                              segments=int(d['initial'].sum()),
                              observations=np.bincount(d['observation'], minlength=3).tolist())
                  for split, d in partitions.items()}
        with np.load(source/f'{name}_test_simulations.npz') as replay:
            posterior = replay['posterior_inferred_not_labels']
            obs = replay['observations']
            np.testing.assert_array_equal(obs, data['observation'])
            lower, upper = float(np.mean(obs == 1)), float(np.mean(obs != 0))
            assert lower <= posterior.mean() <= upper
            inferred = dict(overall=float(posterior.mean()), unknown_mean=float(posterior[obs == 2].mean()),
                            unknown_fraction_above_095=float(np.mean(posterior[obs == 2] >= .95)),
                            observable_bounds=[lower, upper])
        # Retrospective uncertainty diagnostic only; it does not select or refit models.
        logs = {key: h.evaluate(f['theta'], f['state_model'], f['emission'], data, details=True)['logprob']
                for key, f in fits[name]['candidates'].items()}
        records = sorted(frame.recording_id.unique())
        masks = [frame.recording_id.eq(rec).to_numpy() for rec in records]
        sizes = np.array([mask.sum() for mask in masks])
        weights = np.random.default_rng(20261204).multinomial(len(records), np.full(len(records), 1/len(records)), size=2000)
        contrasts = {}
        for baseline in ('fixed_markov_context', 'spatial_markov_constant'):
            per_row = logs[baseline] - logs[fits[name]['selected']]
            sums = np.array([per_row[mask].sum() for mask in masks])
            interval = np.quantile((weights@sums)/(weights@sizes), [.025, .975])
            contrasts[baseline] = dict(selected_minus_baseline_nll=float(per_row.mean()),
                                      paired_recording_95=interval.tolist())
        derived[name] = dict(partitions=counts, model_inference_not_truth=inferred, test_nll_contrasts=contrasts)
    k.dump(assets/'report_data.json', derived)
    for filename in ['results.json', 'protocol.json', 'verification.json', 'input_code_hashes.json'] + [f'{n}_parameters.json' for n in ORDER]:
        shutil.copy2(source/filename, assets/filename)
    k.dump(assets/'report_source_hashes.json', {str(p.relative_to(ROOT)): k.sha256(p) for p in
        [Path(__file__).resolve(), ROOT/'tools/verify_kradar_partial.py', ROOT/'tests/test_kradar_partial.py',
         source/'results.json', source/'verification.json']})

    plt.rcParams.update({'font.size': 11, 'axes.titlesize': 12, 'font.family': 'DejaVu Sans'})
    fig, axes = plt.subplots(2, 3, figsize=(13, 7.4))
    for ax, (key, title, unit, scale) in zip(axes.flat, PARAMETERS):
        for j, name in enumerate(ORDER):
            point = selected[name]['parameters'][key]*scale
            low, high = np.array(fits[name]['bootstrap']['intervals_95'][key])*scale
            ax.hlines(j, low, high, color='#246b9e', linewidth=2)
            ax.plot(point, j, 'o', color='#246b9e', markersize=6, clip_on=False)
        ax.set_yticks(range(3), NAMES)
        ax.set_ylim(2.5, -.5)
        ax.set_xlim(left=0)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=4))
        ax.set_xlabel(unit)
        ax.set_title(title)
        ax.spines[['top', 'right']].set_visible(False)
        ax.grid(axis='x', alpha=.2)
    fig.suptitle('Reference parameters depend on the association-observation model', fontsize=15)
    fig.text(.5, .015, 'Dots: fitted values. Lines: 95% percentile intervals from 100 training-recording bootstraps.\nIntervals are conditional on the selected model and accepted anchors; they do not cover structural uncertainty.', ha='center', fontsize=10)
    fig.tight_layout(rect=(0, .07, 1, .95))
    save(fig, assets/'01_parameter_intervals.png')

    fig, axes = plt.subplots(1, 3, figsize=(13, 5.2))
    x, width = np.arange(3), .34
    for index, (ax, title) in enumerate(zip(axes, ['Accepted association (A)', 'No exported boxes (B)', 'Unresolved identity (U)'])):
        observed = [100*fits[n]['validation']['test']['observed_fractions'][index] for n in ORDER]
        modeled = [100*fits[n]['validation']['test']['free_observed_fractions'][index] for n in ORDER]
        for offset, values, label, color in [(-width/2, observed, 'Observed', '#246b9e'),
                                             (width/2, modeled, 'Free model expectation', '#d47b22')]:
            bars = ax.bar(x+offset, values, width, color=color, label=label)
            ax.bar_label(bars, fmt='%.2f', fontsize=9, padding=3)
        ax.set_xticks(x, NAMES)
        ax.set_ylim(0, max(observed+modeled)*1.2)
        style(ax, 'Object-frames (%)')
        ax.set_title(title)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='upper center', bbox_to_anchor=(.5, .98), ncol=2, frameon=False)
    fig.text(.5, .015, 'Same 13,653 object-frames in 12 test recordings. Vertical scales differ across panels.\nThese are observable association outcomes, not three latent detection states.', ha='center', fontsize=10)
    fig.tight_layout(rect=(0, .09, 1, .89))
    save(fig, assets/'02_test_observable_frequencies.png')

    fig, axes = plt.subplots(1, 3, figsize=(13, 5.2))
    metric_specs = [('complete_mean_s', 'Mean complete episode', 'Seconds', 1),
                    ('complete_single_fraction', 'Single-frame complete episodes', 'Share (%)', 100),
                    ('known_onset_ge_2s', 'Known-onset survival to 2 s', 'Estimated share (%)', 100)]
    for ax, (metric, title, unit, scale) in zip(axes, metric_specs):
        for i, name in enumerate(ORDER):
            d = fits[name]['validation']['unassigned_episode_diagnostics'][metric]
            ax.plot(i-.10, scale*d['observed_unassigned'], 'o', color='#246b9e', label='Observed' if i == 0 else None)
            low, high = scale*np.array(d['seed_95'])
            ax.vlines(i+.10, low, high, color='#d47b22', linewidth=2)
            ax.plot(i+.10, scale*d['simulated_mean'], 's', color='#d47b22', label='Simulation mean + 95% seed range' if i == 0 else None)
        ax.set_xticks(x, NAMES)
        ax.set_ylim(bottom=0)
        ax.margins(x=.2, y=.15)
        ax.set_title(title)
        style(ax, unit)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='upper center', bbox_to_anchor=(.5, .98), ncol=2, frameon=False)
    fig.text(.5, .015, 'Episodes combine B + U (no accepted association). They are not verified missing-object episodes.\nSeed ranges use fixed fitted parameters and geometry; they are not sampling confidence intervals.', ha='center', fontsize=10)
    fig.tight_layout(rect=(0, .09, 1, .89))
    save(fig, assets/'03_test_unassigned_episodes.png')

    relative = Path(os.path.relpath(assets, report.parent)).as_posix()
    parameter_rows = []
    for key, title, unit, scale in PARAMETERS:
        cells = []
        for name in ORDER:
            point = selected[name]['parameters'][key]*scale
            low, high = np.array(fits[name]['bootstrap']['intervals_95'][key])*scale
            fmt = '.2f' if scale == 100 else '.3f' if key == 'miss_mean_s' else '.5f'
            cells.append(f'{point:{fmt}} [{low:{fmt}}, {high:{fmt}}]')
        parameter_rows.append([title, unit, *cells])
    validation_rows = [[key, *[f"{fits[n]['candidates'][key]['validation']['forward_nll']:.6f}" for n in ORDER]]
                       for key in ('fixed_markov_constant', 'spatial_markov_constant', 'fixed_markov_context', 'spatial_markov_context')]
    observable_rows, episode_rows, inference_rows, observation_rows, sensitivity_rows, contrast_rows = [], [], [], [], [], []
    for name, label in zip(ORDER, NAMES):
        v = fits[name]['validation']; observed = v['test']['observed_fractions']; modeled = v['test']['free_observed_fractions']
        difference = 100*(observed[0]-modeled[0])
        ci = -100*np.array(v['observed_frequency_difference_recording_95'])[::-1, 0]
        observable_rows.append([label, *[f'{100*observed[j]:.2f} / {100*modeled[j]:.2f}' for j in range(3)],
                                f'{difference:+.2f} [{ci[0]:+.2f}, {ci[1]:+.2f}]'])
        metric_cells = []
        for key, scale, precision in [('complete_mean_s', 1, 3), ('complete_single_fraction', 100, 1), ('known_onset_ge_2s', 100, 1)]:
            d = v['unassigned_episode_diagnostics'][key]
            metric_cells.append(f"{scale*d['observed_unassigned']:.{precision}f} / {scale*d['simulated_mean']:.{precision}f}")
        episode_rows.append([label, *metric_cells])
        inf = derived[name]['model_inference_not_truth']; lower, upper = inf['observable_bounds']
        inference_rows.append([label, f'{100*lower:.2f}–{100*upper:.2f}', f"{100*inf['overall']:.2f}",
                               f"{100*v['test']['model_latent_free_miss_rate']:.2f}", f"{100*inf['unknown_mean']:.2f}"])
        coefficients = selected[name]['observation_coefficients']
        for state in ('detected', 'missed'):
            observation_rows.append([label, state, *[f'{value:.5f}' for value in coefficients[state]]])
        for spec in ('spatial_markov_constant', 'spatial_markov_context'):
            f = fits[name]['candidates'][spec]
            sensitivity_rows.append([label, f['emission'], f"{100*f['parameters']['base_miss_rate']:.2f}",
                                     f"{f['parameters']['miss_mean_s']:.3f}", f"{100*f['test']['model_latent_free_miss_rate']:.2f}"])
        contrast = derived[name]['test_nll_contrasts']['fixed_markov_context']
        lo, hi = contrast['paired_recording_95']
        contrast_rows.append([label, f"{v['test']['forward_nll']:.6f}", f"{contrast['selected_minus_baseline_nll']:+.6f}", f'[{lo:+.6f}, {hi:+.6f}]'])

    text = r'''# K-Radar Detection Model Parameter Fit

**Reference profiles with unresolved object associations retained** · 4 December 2026

The fit is complete for ASF, PV-RCNN++ and L4DR. Each detector has a separate parameter profile for the existing spatial two-state Markov generator. The fit uses the revised, class-agnostic association results and retains supported low-overlap boxes as detections. Unresolved identities remain unknown; they are neither relabelled as misses nor removed from the sequences.

**These are assumption-dependent reference profiles for sensitivity experiments.** All three select a spatial Markov model with a context-dependent observation model on the validation recordings. However, free generation still produces too many unassigned observations and overly long complete unassigned episodes on the test recordings. The result does not establish a fully isolated, calibrated missing-object process. Runtime defaults have not been replaced.

## 1. Data, definitions and split

The data and identity audit are documented in the [missing-detection report]({DISTRIBUTION_REPORT}) and [identity report]({IDENTITY_REPORT}). Each detector uses the same 75,716 eligible reference object-frames from 58 recordings. The reference is the supplied P3 export. Evaluation covers Sedan and BusOrTruck reference centres in x=[0,72] m, y=[−16,16] m and z=[−2,7.6] m. Candidate exports contain no scores below 0.30. A missing export is interpreted using the package README, without an independent inference-completion manifest.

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

{PARAMETER_TABLE}

Common fixed settings: range_start_m=20, angle_start_deg=5, sensor_period_s=0.1. Do not silently substitute the runtime default sampling interval of 0.05 s; changing the interval requires an explicit conversion and renewed checks.

![Parameter estimates and conditional intervals]({ASSETS}/01_parameter_intervals.png)

For a simple reading, the ASF profile says that a target kept within 20 m and 5° has a model stationary miss fraction of about 4.99%, with an underlying mean missing duration of about 0.647 s. This is a fitted model statement, not an observed K-Radar rate for all nearby objects.

The exported [ASF]({ASSETS}/asf_parameters.json), [PV-RCNN++]({ASSETS}/pvrcnn_parameters.json) and [L4DR]({ASSETS}/l4dr_parameters.json) JSON files contain the nine existing generator settings with full precision. They are profile artifacts, not complete run configurations. Existing defaults and controller inputs are unchanged.

## 5. Selection and prediction results

Lower forward NLL is better. All three detectors select spatial_markov_context by the validation score:

{VALIDATION_TABLE}

Here fixed/spatial refers to the detection transition model; constant/context refers to the offline observation model. The context alternatives improve the score more than the remaining spatial-versus-fixed difference. This indicates the importance of modelling how associations are observed, not just changing the dropout process.

For the selected model on the test partition:

{CONTRAST_TABLE}

The difference is selected minus fixed_markov_context, so negative favours the selected model. Intervals resample the 12 test recordings 2,000 times with fitted parameters held fixed. This is a retrospective uncertainty diagnostic, not another selection stage.

## 6. What free generation does and does not reproduce

The actual spatial error plugin was run for 100 random seeds along the test reference geometries, without resetting to observed detection states. The offline observation model then generated A/B/U outcomes. The table gives **observed / exact free model expectation** in percent. The final column is the model-minus-observed difference for B+U in percentage points, with a paired test-recording bootstrap interval:

{OBSERVABLE_TABLE}

The point discrepancies show excess unassigned observations in this test sample. The recording intervals are wide and include zero, so these results do not establish a population-wide bias with high precision. The 100-seed ranges in the underlying results measure simulation variability for these fixed recordings and parameters; they are not recording-sampling confidence intervals.

![Observable outcomes on the test partition]({ASSETS}/02_test_observable_frequencies.png)

For temporal diagnostics, an **unassigned episode** is a consecutive run of B or U. It is not a verified sequence of genuinely missed objects. Observed / simulated values are:

{EPISODE_TABLE}

Complete episodes have both observed onset and recovery. Their mean favours episodes that finish before a boundary. The 2 s tail uses known-onset episodes and retains right-censored continuation exposure. Unknown-onset episodes are excluded from that tail. Position-dependent sequence endings can still affect interpretation.

![Unassigned episode diagnostics]({ASSETS}/03_test_unassigned_episodes.png)

Mean complete episodes are too long for all three profiles on these fixed recordings. The simulation also underrepresents single-frame episodes, although L4DR's observed value lies within its seed range. The 2 s tail is too small for ASF and PV-RCNN++, while L4DR does not show the same discrepancy. A single average duration does not capture both brief interruptions and persistent episodes.

These failures could originate in the hidden detection process, the association-observation process or both. They do not, on their own, justify changing the physical interpretation of the generator.

## 7. Inferred missing states are not new truth labels

Given the accepted A and B anchors, the realized missing fraction in the test sample lies between B/N and (B+U)/N. Within those bounds, offline forward/backward inference gives a conditional state estimate. Separately, free generation predicts an expectation without conditioning on the observed outcomes:

{INFERENCE_TABLE}

The model assigns a high average missing probability to unresolved observations. This is an outcome of its transition and observation assumptions, not evidence that the ambiguous boxes have now been identified. No posterior is written back into the nullable `missed` label. The free expectation can exceed the observable upper bound for the particular observed sample because it is an expectation for new sequences, not a reconstruction constrained by those anchors; the discrepancy reinforces the limited data reproduction.

Observation assumptions also affect parameters. Keeping the spatial state model but changing only the observation specification gives:

{SENSITIVITY_TABLE}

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

The fit output directory must be new. Full bootstrap replicates, simulated sequences and posterior diagnostics stay in the local `output` directory. The documentation snapshot contains [the frozen protocol]({ASSETS}/protocol.json), [all candidate fits and validation results]({ASSETS}/results.json), [independent verification]({ASSETS}/verification.json), [report aggregates]({ASSETS}/report_data.json) and [input/source hashes]({ASSETS}/input_code_hashes.json).

## 9. Interpretation and next improvements

These three profiles can serve as distinct K-Radar-informed assumptions in the general error generator, alongside explicit parameter sweeps. They should not be pooled into a detector-independent calibrated risk or tuned to obtain a desired result from one controller.

The next step for improving empirical calibration is to review a stratified sample of unresolved intervals and accepted temporal associations, covering both short and long episodes, geometry and crowded frames. Better identity evidence would test whether the fitted model is assigning too much of U to M. A subsequent observation model can explicitly represent frame-shared export events and persistent association ambiguity. Only after distinguishing those effects should duration dependence or an additional detection state be introduced; each change should be selected with validation recordings and assessed on fresh data where available.

The present implementation keeps the existing two-state generator and produces reviewable reference profiles. Controller studies using them remain **sensitivity results**, with the stated association and sampling assumptions.

## Appendix: selected offline observation coefficients

Feature order is (1, d_r/50, d_β/30, log n_ref). These coefficients reproduce the selected fitting likelihood; they are not runtime dropout settings.

{OBSERVATION_TABLE}
'''
    replacements = {
        '{ASSETS}': relative,
        '{DISTRIBUTION_REPORT}': Path(os.path.relpath(ROOT/'docs/KRADAR_MISSING_DETECTION_REPORT_EN_20261204.md', report.parent)).as_posix(),
        '{IDENTITY_REPORT}': Path(os.path.relpath(ROOT/'docs/KRADAR_DETECTION_IDENTITY_20261204.md', report.parent)).as_posix(),
        '{PARAMETER_TABLE}': table(['Parameter', 'Unit', *NAMES], parameter_rows),
        '{VALIDATION_TABLE}': table(['Specification', *NAMES], validation_rows),
        '{CONTRAST_TABLE}': table(['Detector', 'Test NLL', 'Difference from fixed/context', 'Paired recording 95% interval'], contrast_rows),
        '{OBSERVABLE_TABLE}': table(['Detector', 'A (%)', 'B (%)', 'U (%)', 'Excess B+U (pp) [95% interval]'], observable_rows),
        '{EPISODE_TABLE}': table(['Detector', 'Complete mean (s)', 'Single-frame share (%)', 'Known-onset survival to 2 s (%)'], episode_rows),
        '{INFERENCE_TABLE}': table(['Detector', 'Observable bounds (%)', 'Conditional inferred miss (%)', 'Free expected miss (%)', 'Mean inferred M probability within U (%)'], inference_rows),
        '{SENSITIVITY_TABLE}': table(['Detector', 'Observation model', 'Base p0 (%)', 'Base T0 (s)', 'Test free expected miss (%)'], sensitivity_rows),
        '{OBSERVATION_TABLE}': table(['Detector', 'Hidden state', 'Intercept', 'Range', 'Bearing', 'Log reference count'], observation_rows),
    }
    for token, value in replacements.items():
        text = text.replace(token, value)
    report.write_text(text)
    print(f'Wrote {report.relative_to(ROOT)} and {assets.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
