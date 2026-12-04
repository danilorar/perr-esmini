#!/usr/bin/env python3
"""Independently recount saved held-out states using scalar episode scans."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from pipeline.calibration.validate_spatial import SCALARS, MAX_AGE


def scalar_counts(state, initial):
    c = {key: 0 for key in SCALARS}
    risk, event = [0]*MAX_AGE, [0]*MAX_AGE
    c['frames'], c['misses'] = len(state), sum(bool(x) for x in state)
    begins = [i for i, flag in enumerate(initial) if flag]
    for start, end in zip(begins, begins[1:]+[len(state)]):
        y = state[start:end]
        c['segments'] += 1
        c['initial_misses'] += int(y[0])
        c['all_missed_segments'] += int(all(y))
        for before, after in zip(y[:-1], y[1:]):
            c['m_exposure' if before else 'd_exposure'] += 1
            if before and not after:
                c['m_to_d'] += 1
            if not before and after:
                c['d_to_m'] += 1
        j = 0
        while j < len(y):
            if not y[j]:
                j += 1
                continue
            a = j
            while j < len(y) and y[j]:
                j += 1
            length = j-a
            left, right = a == 0, j == len(y)
            c['spells'] += 1
            c['left_censored'] += left
            c['right_censored'] += right
            c['both_censored'] += left and right
            if not left:
                c['known_onset'] += 1
                c['known_exposure'] += length-int(right)
                for age in range(1, min(length-int(right), MAX_AGE)+1):
                    risk[age-1] += 1
            if not left and not right:
                c['complete'] += 1
                c['complete_frames'] += length
                c['complete_single'] += length == 1
                for threshold in (5, 10, 20):
                    c[f'complete_ge{threshold}'] += length >= threshold
                if length <= MAX_AGE:
                    event[length-1] += 1
    return np.array([c[key] for key in SCALARS]+risk+event)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    results = json.loads((args.output/'results.json').read_text())
    checked = {}
    for detector, report in results['heldout'].items():
        arrays = np.load(args.output/f'{detector}_heldout.npz', allow_pickle=False)
        for i, recording in enumerate(report['recordings']):
            mask = arrays['recording_ids'] == recording
            init = arrays['initial'][mask]
            actual = scalar_counts(arrays['observed'][mask], init)
            np.testing.assert_array_equal(actual, arrays['record_statistics_observed'][i])
            for seed, state in enumerate(arrays['states']):
                actual = scalar_counts(state[mask], init)
                np.testing.assert_array_equal(actual, arrays['record_statistics_simulated'][seed, i])
        checked[detector] = dict(recordings=len(report['recordings']), seeds=len(arrays['states']),
                                  observed_and_all_simulated_episode_counts_equal=True,
                                  rows=int(arrays['states'].size+len(arrays['observed'])))
    checks = [check['consistent'] for cell in results['fixed'] for check in cell['checks'].values()]
    checks += [cell['consistency']['consistent'] for cell in results['dynamic']]
    checks += [cell['marginal_consistency']['consistent'] for cell in results['heldout'].values()]
    verification = dict(independent_scalar_recount=checked, simultaneous_generator_checks=len(checks),
                         generator_checks_consistent=sum(checks), all_generator_checks_consistent=all(checks),
                         raw_inputs_parameters_and_analysis_source_unchanged=results['input_and_code_unchanged'])
    (args.output/'verification.json').write_text(json.dumps(verification, indent=2)+'\n')
    print(json.dumps(verification, indent=2))


if __name__ == '__main__':
    main()
