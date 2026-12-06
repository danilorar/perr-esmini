#!/usr/bin/env python3
"""Freeze a validation protocol, verify the plugin, then audit the existing K-Radar fit.

No refitting, scenario/controller execution, raw-data changes, or FP analysis.
Only public Python code, named fit files and named dataset artifacts are hashed.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for variable in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ.setdefault(variable, '1')
import numpy as np
import pandas as pd
from pipeline.calibration import kradar as k
from pipeline.calibration import fit
from pipeline.calibration import validate_spatial as v

DETECTORS = ('asf', 'pvrcnn', 'l4dr')


def clean(value):
    if isinstance(value, dict):
        return {key: clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, np.ndarray)):
        return [clean(item) for item in value]
    if isinstance(value, (float, np.floating)):
        return float(value) if math_isfinite(value) else None
    if isinstance(value, (np.integer, np.bool_)):
        return value.item()
    return value


def math_isfinite(value):
    return bool(np.isfinite(value))


def write(path, value):
    path.write_text(json.dumps(clean(value), indent=2, ensure_ascii=False, allow_nan=False)+'\n')


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def dynamic(settings, name, seeds, frames=1000):
    time_axis = np.linspace(0, 1, frames)
    paths = {
        'approach': (70.-60.*time_axis, np.zeros(frames)),
        'bearing_sweep': (np.full(frames, 35.), 60.*(1.-np.abs(2.*time_axis-1.))),
        'abrupt_geometry': (np.repeat([40., 10., 70., 20.], frames//4),
                            np.repeat([15., 0., 60., 5.], frames//4))}
    results = []
    for label, (r, a) in paths.items():
        p, enter, recover = v.theory(settings, r, a)
        initial = np.zeros(frames, bool)
        initial[0] = True
        expected = v.marginal(p, enter, recover, initial)
        states = np.array([v.plugin_rollout(settings, seed, r, a) for seed in range(seeds)])
        y, conditional, actual_initial = v.plugin_rollout(settings, 0, r, a, audit=True)
        conditional_expected = np.where(initial, p, np.where(np.r_[False, y[:-1]], 1.-recover, enter))
        error = float(np.max(np.abs(conditional-conditional_expected)))
        if error > 1e-12 or not np.array_equal(initial, actual_initial):
            raise AssertionError('Plugin transition/reset differs from independent formula')
        # A compact 20-frame time series is enough for the diagnostic figure.
        results.append(dict(detector=name, path=label, frames=frames, seeds=seeds,
                            expected_miss=float(expected.mean()), simulated_miss=float(states.mean()),
                            consistency=v.consistency(states.mean(axis=1)-expected.mean()),
                            max_probability_difference=error,
                            time_s=(np.arange(frames).reshape(-1, 20).mean(axis=1)*v.PERIOD).tolist(),
                            expected_blocks=expected.reshape(-1, 20).mean(axis=1).tolist(),
                            simulated_blocks=states.mean(axis=0).reshape(-1, 20).mean(axis=1).tolist()))
    return results


def heldout(folder, output, detector, settings, seeds, bootstrap):
    report = json.loads((folder/'fit'/f'{detector}_fit.json').read_text())
    data = k.segments(pd.read_parquet(folder/f'{detector}_matches.parquet'))
    data = data[data.split == 'test'].copy().reset_index(drop=True)
    # Stable reference-track IDs; frame gaps/ROI exits trigger the actual plugin's reset.
    identities = sorted(set(zip(data.recording_id, data.track_id)))
    ids = {identity: i+1 for i, identity in enumerate(identities)}
    target_ids = np.array([ids[key] for key in zip(data.recording_id, data.track_id)])
    ranges, angles, frames = (data[key].to_numpy() for key in ('range_m', 'bearing_deg', 'frame_idx'))
    initial = data.initial.to_numpy(bool)
    p, enter, recover = v.theory(settings, ranges, angles)
    expected = v.marginal(p, enter, recover, initial)
    fitted_expected = fit.free_probabilities(report['fits']['spatial_markov']['theta'], 'spatial_markov', data)
    fit_difference = float(np.max(np.abs(expected-fitted_expected)))
    if fit_difference > 1e-12:
        raise AssertionError('Independent marginal calculation differs from saved fit formula')
    rows = len(data)
    states = np.empty((seeds, rows), dtype=bool)
    max_difference = 0.
    for seed in range(seeds):
        if seed == 0:
            states[seed], conditional, reset = v.plugin_rollout(settings, seed, ranges, angles, frames, target_ids, True)
            reference = np.where(initial, p, np.where(np.r_[False, states[seed, :-1]], 1-recover, enter))
            max_difference = float(np.max(np.abs(conditional-reference)))
            if max_difference > 1e-12 or not np.array_equal(initial, reset):
                raise AssertionError('Plugin mismatch on held-out geometry/gaps/reference tracks')
        else:
            states[seed] = v.plugin_rollout(settings, seed, ranges, angles, frames, target_ids)
    records = sorted(data.recording_id.unique())
    masks = [data.recording_id.eq(record).to_numpy() for record in records]
    observed_state = data.missed.to_numpy(bool)
    observed = np.array([v.summarize(observed_state[mask], initial[mask]) for mask in masks])
    simulations = np.array([[v.summarize(state[mask], initial[mask]) for mask in masks] for state in states])
    modeled = simulations.mean(axis=0)
    model_boot = modeled.copy()
    # Use exact finite-trajectory expectations for the FN/initial-rate bootstrap.
    for i, mask in enumerate(masks):
        model_boot[i, v.INDEX['misses']] = expected[mask].sum()
        model_boot[i, v.INDEX['initial_misses']] = p[mask & initial].sum()
    comparisons = v.bootstrap_comparison(observed, model_boot, bootstrap)
    per_seed = [v.metrics(stats.sum(axis=0)) for stats in simulations]
    seed_ranges = {key: np.nanquantile([row[key] for row in per_seed], [.025, .975]).tolist()
                   for key in v.METRICS}
    bins = []
    for dimension, labels in (
            ('range', pd.cut(ranges, [0, 20, 40, 60, 80], right=False)),
            ('abs_bearing', pd.cut(np.abs(angles), [0, 5, 15, 30, 90], right=False)),
            ('class', data.class_name), ('recording', data.recording_id)):
        labels = np.asarray(labels.astype(str))
        for label in sorted(set(labels)):
            mask = labels == label
            observed_counts = np.array([[(mask & m).sum(), observed_state[mask & m].sum()] for m in masks])
            expected_counts = np.array([[(mask & m).sum(), expected[mask & m].sum()] for m in masks])
            weights = np.random.default_rng(20261203).multinomial(len(records), np.full(len(records), 1/len(records)), size=bootstrap)
            o, e = weights @ observed_counts, weights @ expected_counts
            valid = o[:, 0] > 0
            delta = (e[valid, 1]-o[valid, 1])/o[valid, 0]
            bins.append(dict(dimension=dimension, bin=label, rows=int(mask.sum()),
                             recordings=int(data.loc[mask, 'recording_id'].nunique()),
                             observed_miss=float(observed_state[mask].mean()), expected_miss=float(expected[mask].mean()),
                             simulated_miss=float(states[:, mask].mean()),
                             paired_difference_95=np.quantile(delta, [.025, .975]).tolist()))
    ages = v.recovery_ages(observed_state, initial)
    age_rows = []
    for label, mask in [('1 frame', ages == 1), ('2-5 frames', (ages >= 2) & (ages <= 5)),
                        ('6-10 frames', (ages >= 6) & (ages <= 10)), ('11+ frames', ages >= 11)]:
        age_rows.append(dict(age=label, exposures=int(mask.sum()), recoveries=int((~observed_state[mask]).sum()),
                             observed_recovery=float((~observed_state[mask]).mean()),
                             conditional_model_recovery=float(recover[mask].mean())))
    np.savez_compressed(output/f'{detector}_heldout.npz', states=states, reference_rows=data.reference_row.to_numpy(),
                        observed=observed_state, initial=initial, expected=expected,
                        target_ids=target_ids, frame_idx=frames, recording_ids=data.recording_id.to_numpy(str),
                        record_statistics_observed=observed, record_statistics_simulated=simulations)
    result = dict(detector=detector, rows=rows, recordings=records, segments=int(initial.sum()), seeds=seeds,
                  observed=v.metrics(observed.sum(axis=0)), simulated=v.metrics(modeled.sum(axis=0)),
                  counts_observed=v.counts(observed.sum(axis=0)),
                  counts_simulated_mean=v.counts(modeled.sum(axis=0)),
                  exact_expected_miss_rate=float(expected.mean()), exact_initial_miss_rate=float(p[initial].mean()),
                  simulation_seed_range_95=seed_ranges, paired_recording_bootstrap=comparisons,
                  marginal_consistency=v.consistency(states.mean(axis=1)-expected.mean()),
                  max_plugin_probability_difference=max_difference, max_fit_formula_difference=fit_difference,
                  survival_observed=v.survival(observed.sum(axis=0)).tolist(),
                  survival_simulated=v.survival(modeled.sum(axis=0)).tolist(),
                  survival_risk_observed=observed.sum(axis=0)[v.RISK].tolist(),
                  survival_risk_simulated_mean=modeled.sum(axis=0)[v.RISK].tolist(),
                  recovery_by_observed_age=age_rows, spatial_bins=bins,
                  original_one_step_scores=report['metrics']['test'])
    write(output/f'{detector}_heldout.json', result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=ROOT/'output/kradar_fn_corrected_20261201')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seeds', type=int, default=100)
    parser.add_argument('--fixed-frames', type=int, default=10000)
    parser.add_argument('--bootstrap', type=int, default=2000)
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    if args.seeds < 2 or args.fixed_frames < 20 or args.bootstrap < 10:
        parser.error('Need at least 2 seeds, 20 frames and 10 bootstrap replicates')
    args.input, args.output = args.input.resolve(), args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    before = time.monotonic()
    parameters = {det: json.loads((args.input/'fit'/f'{det}_fit.json').read_text())['fits']['spatial_markov']['parameters']
                  for det in DETECTORS}
    raw_hashes = json.loads((args.input/'input_hashes.json').read_text())
    inputs = [ROOT/name for name in raw_hashes]
    inputs += [args.input/f'{det}_matches.parquet' for det in DETECTORS]
    inputs += [args.input/'fit'/f'{det}_fit.json' for det in DETECTORS]
    inputs += [args.input/'split.json', args.input/'protocol.json']
    sources = [ROOT/name for name in ('pipeline/errors/detection_spatial_v1.py', 'pipeline/errors/frames.py',
                                     'pipeline/calibration/kradar.py', 'pipeline/calibration/fit.py',
                                     'pipeline/calibration/validate_spatial.py', 'tools/validate_spatial_markov.py')]
    hashes = {str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path): digest(path)
              for path in inputs+sources}
    if any(hashes[name] != expected for name, expected in raw_hashes.items()):
        raise RuntimeError('A source input differs from the original calibration input manifest')
    protocol = dict(date='2026-12-03', task='Generator verification and frozen K-Radar reference-fit evaluation',
                    code_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                    parameters=parameters, parameter_fit_date='2026-12-01',
                    scope='Full original analysis ROI and classes; no lead-only filter, refit, controller run or FP analysis',
                    period_s=.1, fixed_ranges_m=[10., 20., 40., 70.], fixed_abs_bearings_deg=[0., 5., 20., 60.],
                    mathematical_grid_note='Includes positions outside the K-Radar analysis ROI to test the generator, not measured sensor coverage',
                    seeds=list(range(args.seeds)), fixed_frames_per_seed=args.fixed_frames,
                    dynamic_paths=['approach', 'bearing_sweep', 'abrupt_geometry'], dynamic_frames=1000,
                    generator_acceptance='Independent conditional probabilities within 1e-12; seed-cluster t consistency with Bonferroni family alpha 0.01 across 156 scalar checks. Approximate statistical consistency, not equivalence.',
                    family_tests=156, data_split='Original 12 test recordings; reused retrospective evaluation, not a new blind test',
                    recording_bootstrap=args.bootstrap, bootstrap_seed=20261203,
                    data_acceptance='Report effect sizes, paired recording-bootstrap differences and distributions; no post-hoc parameter tuning or invented universal pass threshold',
                    censoring='Preserve gaps and ROI exits. Complete spells exclude both boundary types. Known-onset recovery risk excludes unknown first-spell age and unobserved transitions after segment ends. Survival assumes comparable censoring and is diagnostic.',
                    survival_definition='P(N >= n), N in sensor frames; recovery opportunity at age j only when the next reference frame exists',
                    uncertainty='Recording bootstrap conditional on fixed parameters; 95% seed ranges are simulation variability, not data CIs; parameter-fit uncertainty not propagated',
                    input_and_code_sha256=hashes)
    # Written before any validation simulations. The script refuses an existing output folder.
    write(args.output/'protocol.json', protocol)
    jobs = [(det, parameters[det], r, a, args.seeds, args.fixed_frames, 156) for det in DETECTORS
            for r in protocol['fixed_ranges_m'] for a in protocol['fixed_abs_bearings_deg']]
    fixed = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, result in enumerate(pool.map(v.fixed_cell, jobs), 1):
            write(args.output/f'fixed_{i:02}.json', result)
            fixed.append({key: value for key, value in result.items() if key != 'per_seed_counts'})
            print(f'Fixed geometry {i}/{len(jobs)}: {result["detector"]}, r={result["range_m"]:g}, angle={result["bearing_deg"]:g}, consistent={result["all_consistent"]}', flush=True)
    write(args.output/'fixed_geometry.json', fixed)
    moving = []
    datasets = {}
    for det in DETECTORS:
        print(f'{det}: changing geometry and held-out reference trajectories', flush=True)
        moving.extend(dynamic(parameters[det], det, args.seeds))
        datasets[det] = heldout(args.input, args.output, det, parameters[det], args.seeds, args.bootstrap)
        write(args.output/'dynamic_geometry.json', moving)
        print(f'{det}: data FN={datasets[det]["observed"]["miss_rate"]:.5f}; exact model FN={datasets[det]["exact_expected_miss_rate"]:.5f}', flush=True)
    unchanged = all(digest(path) == hashes[str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)] for path in inputs+sources)
    if not unchanged:
        raise RuntimeError('Inputs or analysis source changed during validation')
    write(args.output/'results.json', dict(protocol_file='protocol.json', fixed=fixed, dynamic=moving,
                                         heldout=datasets, input_and_code_unchanged=unchanged,
                                         total_plugin_frames=len(jobs)*args.seeds*args.fixed_frames
                                         +9*args.seeds*1000+sum(d['rows']*args.seeds for d in datasets.values()),
                                         elapsed_s=time.monotonic()-before))
    print(f'Completed: {args.output}; {time.monotonic()-before:.1f} s', flush=True)


if __name__ == '__main__':
    main()
