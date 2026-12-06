"""
Post-process Morris screening results.

Usage:
    python3 experiments/post_morris.py [--output output/grids/morris_screening]

Reads:
  - output/grids/morris_screening/results.csv
  - experiments/morris_trajectories.npy

Produces:
  - output/grids/morris_screening/morris_indices.csv   (mu_star, sigma per param per controller)
  - output/grids/morris_screening/morris_indices.json  (same, for programmatic use)
  - prints ASCII scatter plot mu* vs sigma
"""
import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).parent.parent
sys.path.insert(0, str(REPO))

PARAM_NAMES = [
    'base_miss_rate',
    'miss_mean_s',
    'range_slope_per_m',
    'angle_slope_per_deg',
    'range_start_m',
    'spread_scale',
    'offset_m',
    'length_sigma_ref',
    'lost_target',
]
CONTROLLERS = ['hidrive', 'acc', 'alks_r157sm']  # ECE excluded: always crashes, EEs are all zero
N_TRAJ = 10
D = 9
N_STEPS = D + 1   # steps per trajectory = 10
N_POINTS = N_TRAJ * N_STEPS  # 100 trajectory points


def load_results(results_csv):
    """Load results.csv; return dict (scenario, group_name, controller) -> collision (0 or 1)."""
    results = {}
    with open(results_csv, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            col = row.get('collision')
            if col == '' or col is None:
                continue
            key = (row['scenario'], row['group'], row['controller'])
            results[key] = int(col == 'True' or col == '1' or col == 'true')
    return results


def collision_rate(results, group_name, controller, scenarios):
    """Fraction of scenarios that ended in a collision for this group+controller."""
    hits = sum(1 for s in scenarios if results.get((s, group_name, controller)) == 1)
    total = sum(1 for s in scenarios if (s, group_name, controller) in results)
    return hits / total if total > 0 else None


def compute_ee(trajectories, results, scenarios, controller):
    """
    Compute elementary effects for one controller using collision rate as output.

    Output Y = collision rate across all 101 scenarios for a (group, controller) pair.
    EE_i = (Y(x + delta*e_i) - Y(x)) / delta_normalised

    Returns mu_star[d], sigma[d] arrays.
    """
    group_names = [f't{t:02d}s{s:02d}' for t in range(N_TRAJ) for s in range(N_STEPS)]

    all_ee = {i: [] for i in range(D)}

    for traj_idx in range(N_TRAJ):
        base = traj_idx * N_STEPS
        pts = trajectories[base:base + N_STEPS]

        for step in range(1, N_STEPS):
            diff = pts[step] - pts[step - 1]
            changed = np.nonzero(diff)[0]
            if len(changed) != 1:
                continue
            param_idx = int(changed[0])
            delta = float(diff[param_idx])

            prev_group = group_names[base + step - 1]
            curr_group = group_names[base + step]

            y_prev = collision_rate(results, prev_group, controller, scenarios)
            y_curr = collision_rate(results, curr_group, controller, scenarios)
            if y_prev is None or y_curr is None:
                continue

            bounds = {
                0: (0.0, 0.5), 1: (0.1, 2.5), 2: (0.0, 0.007), 3: (0.0, 0.018),
                4: (0.0, 50.0), 5: (0.0, 10.0), 6: (0.0, 20.0), 7: (0.0, 1.0),
                8: (0.0, 1.0),
            }
            lo, hi = bounds[param_idx]
            delta_norm = delta / (hi - lo)
            if abs(delta_norm) < 1e-12:
                continue

            ee = (y_curr - y_prev) / delta_norm
            all_ee[param_idx].append(float(ee))

    mu_star = np.array([np.mean(np.abs(all_ee[i])) if all_ee[i] else 0.0 for i in range(D)])
    sigma   = np.array([np.std(all_ee[i])            if all_ee[i] else 0.0 for i in range(D)])
    return mu_star, sigma


def ascii_scatter(indices):
    """Print ASCII scatter plot mu* (x) vs sigma (y) per controller."""
    print('\n--- Morris mu* vs sigma (larger = more important / more nonlinear) ---')
    for ctrl, (mu_star, sigma) in indices.items():
        print(f'\n  Controller: {ctrl}')
        print(f'  {"Parameter":<25} {"mu*":>8} {"sigma":>8} {"sigma/mu*":>10}')
        print(f'  {"-"*53}')
        order = np.argsort(mu_star)[::-1]
        for i in order:
            ratio = sigma[i] / mu_star[i] if mu_star[i] > 1e-9 else float('nan')
            bar = '#' * int(mu_star[i] / max(mu_star) * 20) if max(mu_star) > 0 else ''
            print(f'  {PARAM_NAMES[i]:<25} {mu_star[i]:>8.3f} {sigma[i]:>8.3f} {ratio:>10.2f}  {bar}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='output/grids/morris_screening')
    args = parser.parse_args()

    out = Path(args.output)
    results_csv = out / 'results.csv'
    traj_npy = REPO / 'experiments' / 'morris_trajectories.npy'

    if not results_csv.exists():
        print(f'ERROR: {results_csv} not found. Run the grid first.')
        sys.exit(1)
    if not traj_npy.exists():
        print(f'ERROR: {traj_npy} not found. Re-run gen_morris.py.')
        sys.exit(1)

    trajectories = np.load(str(traj_npy))
    print(f'Loaded trajectories: {trajectories.shape}')

    results = load_results(results_csv)
    print(f'Loaded {len(results)} result rows')

    # Extract scenario list from results
    scenarios = sorted({k[0] for k in results})
    print(f'Scenarios: {len(scenarios)}')

    indices = {}
    for ctrl in CONTROLLERS:
        mu_star, sigma = compute_ee(trajectories, results, scenarios, ctrl)
        indices[ctrl] = (mu_star, sigma)
        print(f'{ctrl}: mu* range [{mu_star.min():.4f}, {mu_star.max():.4f}]  (collision rate EE)')

    ascii_scatter(indices)

    # Write CSV
    rows = []
    for ctrl, (mu_star, sigma) in indices.items():
        for i, name in enumerate(PARAM_NAMES):
            rows.append({
                'controller': ctrl,
                'parameter': name,
                'mu_star': round(float(mu_star[i]), 5),
                'sigma': round(float(sigma[i]), 5),
                'sigma_over_mu_star': round(float(sigma[i] / mu_star[i]), 3) if mu_star[i] > 1e-9 else None,
            })

    csv_out = out / 'morris_indices.csv'
    with open(csv_out, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['controller', 'parameter', 'mu_star', 'sigma', 'sigma_over_mu_star'])
        w.writeheader()
        w.writerows(rows)
    print(f'\nWritten: {csv_out}')

    json_out = out / 'morris_indices.json'
    json_out.write_text(json.dumps(rows, indent=2))
    print(f'Written: {json_out}')


if __name__ == '__main__':
    main()
