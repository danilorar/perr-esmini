"""Constrained likelihood fits of the existing FN model and held-out checks.

Hinges are fixed a priori at the current model's 20 m / 5 degrees. Model
selection uses validation recordings only. Bootstrap resamples recordings,
not correlated object frames. All output remains an offline research artifact.
"""
import json
from pathlib import Path
import platform

import numpy as np
import pandas as pd
import scipy
from scipy.optimize import minimize

from . import kradar as k

MODELS = ('iid', 'fixed_markov', 'spatial_markov')


def features(d):
    return np.column_stack((np.maximum(d.range_m.to_numpy() - 20., 0.) / 50.,
                            np.maximum(np.abs(d.bearing_deg.to_numpy()) - 5., 0.) / 30.))


def components(theta, model, x):
    n = len(x)
    if model != 'spatial_markov':
        return np.full(n, theta[0]), np.full(n, 1. if model == 'iid' else theta[1])
    p = np.minimum(.5, theta[0] + x @ np.array(theta[1:3]))
    recover = theta[3] * np.exp(-x @ np.array(theta[4:6]))
    return p, recover


def probabilities(theta, model, d):
    p, recover = components(theta, model, features(d))
    if model == 'iid':
        return p
    enter = p * recover / (1 - p)
    return np.where(d.initial, p, np.where(d.previous_missed, 1 - recover, enter))


def objective(theta, model, x, initial, previous, y, weights):
    """Mean negative log likelihood and analytic gradient (miss=1)."""
    p, recover = components(theta, model, x)
    dims = len(theta)
    dp, dq = np.zeros((len(y), dims)), np.zeros((len(y), dims))
    dp[:, 0] = 1.
    if model == 'spatial_markov':
        dp[:, 1:3] = x
        dp[p >= .5] = 0.
        dq[:, 3] = recover / theta[3]
        dq[:, 4:6] = -recover[:, None] * x
    elif model == 'fixed_markov':
        dq[:, 1] = 1.
    if model == 'iid':
        prob, jac = p, dp
    else:
        enter = p * recover / (1 - p)
        de = dp * (recover / (1 - p)**2)[:, None] + dq * (p / (1 - p))[:, None]
        prob = np.where(initial, p, np.where(previous, 1 - recover, enter))
        jac = np.where(initial[:, None], dp, np.where(previous[:, None], -dq, de))
    prob = np.clip(prob, 1e-10, 1 - 1e-10)
    loss = -(y * np.log(prob) + (1 - y) * np.log1p(-prob))
    factor = weights * (prob - y) / (prob * (1 - prob))
    return np.dot(weights, loss) / weights.sum(), factor @ jac / weights.sum()


def fit(d, model, weights=None, start=None, multi=True):
    y = d.missed.to_numpy(float)
    weights = np.ones(len(d)) if weights is None else np.asarray(weights)
    p = np.clip(np.average(y, weights=weights), .001, .49)
    prev = (~d.initial & d.previous_missed).to_numpy()
    q = np.clip(np.sum(weights * prev * (1 - y)) / max(np.sum(weights * prev), 1.), .01, .99)
    bounds = [(1e-6, .5)]
    starts = [[p]]
    if model == 'fixed_markov':
        bounds += [(k.PERIOD/20., 1.)]
        starts = [[p, q]]
    elif model == 'spatial_markov':
        # Spatial slopes/decays have only the existing nonnegative constraints.
        bounds = [(1e-6, .5), (0., None), (0., None), (k.PERIOD/20., 1.), (0., None), (0., None)]
        starts = [[p, 0., 0., q, 0., 0.]]
        if multi:
            starts += [[min(p, .15), .12, .12, min(q * 2, .95), .5, .5],
                       [min(p, .05), .3, .05, .8, 1., .1]]
    if start is not None:
        starts.insert(0, list(start))
    args = (model, features(d), d.initial.to_numpy(bool), d.previous_missed.to_numpy(bool), y, weights)
    results = [minimize(objective, x0, args=args, jac=True, method='L-BFGS-B', bounds=bounds,
                        options=dict(maxiter=500, ftol=1e-11, gtol=1e-6)) for x0 in starts]
    good = [r for r in results if r.success and np.isfinite(r.fun)]
    best = min(good or results, key=lambda r: r.fun)
    return dict(model=model, theta=best.x.tolist(), train_nll=float(best.fun),
                optimizer_success=bool(best.success), optimizer_message=str(best.message),
                starts=len(starts), successful_starts=sum(bool(r.success) for r in results),
                parameters=parameters(best.x, model))


def parameters(t, model):
    if model == 'iid':
        return dict(miss_rate=float(t[0]), sensor_period_s=k.PERIOD)
    if model == 'fixed_markov':
        return dict(miss_rate=float(t[0]), miss_mean_s=float(k.PERIOD/t[1]), sensor_period_s=k.PERIOD)
    return dict(base_miss_rate=float(t[0]), range_start_m=20., angle_start_deg=5.,
                range_slope_per_m=float(t[1]/50.), angle_slope_per_deg=float(t[2]/30.),
                miss_mean_s=float(k.PERIOD/t[3]), recovery_range_decay_per_m=float(t[4]/50.),
                recovery_angle_decay_per_deg=float(t[5]/30.), sensor_period_s=k.PERIOD)


def free_probabilities(theta, model, d):
    """Marginal rollout on held-out geometry without observed previous states."""
    p, recover = components(theta, model, features(d))
    if model == 'iid':
        return p
    enter = p * recover / (1 - p)
    out = np.empty(len(d))
    initial = d.initial.to_numpy(bool)
    for i in range(len(d)):
        out[i] = p[i] if initial[i] else (1 - out[i-1]) * enter[i] + out[i-1] * (1 - recover[i])
    return out


def observed(d):
    y, initial, prev = d.missed.to_numpy(bool), d.initial.to_numpy(bool), d.previous_missed.to_numpy(bool)
    n01, n00 = int((~initial & ~prev & y).sum()), int((~initial & ~prev & ~y).sum())
    n10, n11 = int((~initial & prev & ~y).sum()), int((~initial & prev & y).sum())
    runs = k.spells(d)
    complete = runs[~runs.left_censored & ~runs.right_censored].duration_s
    return dict(rows=len(d), recordings=int(d.recording_id.nunique()), segments=int(initial.sum()),
                miss_rate=float(y.mean()), transitions=dict(D_D=n00, D_M=n01, M_D=n10, M_M=n11),
                enter_rate=n01/(n01+n00) if n01+n00 else None,
                recovery_rate=n10/(n10+n11) if n10+n11 else None,
                # Conditional transition MLE includes right-censored survival exposure.
                transition_implied_miss_mean_s=k.PERIOD*(n10+n11)/n10 if n10 else None,
                miss_runs=len(runs), left_censored=int(runs.left_censored.sum()),
                right_censored=int(runs.right_censored.sum()), complete_runs=len(complete),
                complete_run_mean_s=float(complete.mean()) if len(complete) else None,
                complete_run_q90_s=float(complete.quantile(.9)) if len(complete) else None)


def scores(d, fitted):
    q = np.clip(probabilities(fitted['theta'], fitted['model'], d), 1e-10, 1-1e-10)
    y = d.missed.to_numpy(float)
    losses = -(y*np.log(q) + (1-y)*np.log1p(-q))
    marginal = free_probabilities(fitted['theta'], fitted['model'], d)
    stationary, _ = components(fitted['theta'], fitted['model'], features(d))
    return dict(nll=float(losses.mean()), brier=float(np.mean((q-y)**2)),
                transition_nll=float(losses[~d.initial.to_numpy()].mean()),
                free_expected_miss_rate=float(marginal.mean()), observed_miss_rate=float(y.mean()),
                capped_fraction=float(np.mean(stationary >= .5 - 1e-10)))


def bootstrap_parameters(train, fitted, repetitions=100, seed=712):
    names = sorted(train.recording_id.unique())
    index = {name: i for i, name in enumerate(names)}
    codes = train.recording_id.map(index).to_numpy()
    rng = np.random.default_rng(seed)
    rows = []
    for b in range(repetitions):
        counts = np.bincount(rng.integers(len(names), size=len(names)), minlength=len(names))
        result = fit(train, fitted['model'], weights=counts[codes], start=fitted['theta'], multi=False)
        rows.append(dict(replicate=b, optimizer_success=result['optimizer_success'], **result['parameters']))
    table = pd.DataFrame(rows)
    good = table[table.optimizer_success]
    if not len(good):
        raise RuntimeError('No bootstrap optimization converged')
    ci = {c: good[c].quantile([.025, .975]).tolist() for c in fitted['parameters']}
    return table, dict(method='recording cluster percentile bootstrap; fixed hinges and model',
                       repetitions=repetitions, successful=len(good), intervals_95=ci)


def heldout_bootstrap(d, fits, repetitions=2000):
    """Paired recording bootstrap for model differences and empirical miss rate."""
    a = d[['recording_id', 'missed']].copy()
    for model, f in fits.items():
        q = np.clip(probabilities(f['theta'], model, d), 1e-10, 1-1e-10)
        y = d.missed.to_numpy(float)
        a[model] = -(y*np.log(q)+(1-y)*np.log1p(-q))
    a['n'] = 1
    sums = a.groupby('recording_id').sum(numeric_only=True)
    rng = np.random.default_rng(814)
    vals = sums.to_numpy()
    samples = vals[rng.integers(len(vals), size=(repetitions, len(vals)))].sum(axis=1)
    estimates = pd.DataFrame(samples, columns=sums.columns)
    for col in estimates.columns:
        if col != 'n':
            estimates[col] /= estimates.n
    estimates['spatial_minus_fixed_nll'] = estimates.spatial_markov - estimates.fixed_markov
    return {col: estimates[col].quantile([.025, .975]).tolist() for col in estimates if col != 'n'}


def simulate(d, fitted, repetitions=100):
    """Free-running state simulations on frozen test geometry; no true-state resets."""
    p, rec = components(fitted['theta'], fitted['model'], features(d))
    enter = p * rec / (1-p)
    initial = d.initial.to_numpy(bool)
    ending = d.segment_end.to_numpy(bool)
    rows = []
    for seed in range(repetitions):
        u = np.random.default_rng(seed).random(len(d))
        state = np.empty(len(d), dtype=bool)
        for i in range(len(d)):
            if initial[i] or fitted['model'] == 'iid':
                state[i] = u[i] < p[i]
            else:
                state[i] = u[i] >= rec[i] if state[i-1] else u[i] < enter[i]
        prev = np.r_[False, state[:-1]]
        starts = np.flatnonzero(state & (initial | ~prev))
        ends = np.flatnonzero(state & (ending | ~np.r_[state[1:], False]))
        complete = (ends - starts + 1)[~initial[starts] & ~ending[ends]] * k.PERIOD
        pm = ~initial & prev
        pd_ = ~initial & ~prev
        rows.append(dict(seed=seed, miss_rate=float(state.mean()),
                         enter_rate=float(state[pd_].mean()) if pd_.any() else None,
                         recovery_rate=float((~state[pm]).mean()) if pm.any() else None,
                         complete_run_mean_s=float(complete.mean()) if len(complete) else None,
                         complete_run_q90_s=float(np.quantile(complete, .9)) if len(complete) else None))
    return rows


def binned(d, fitted):
    a = d.copy()
    a['predicted_conditional'] = probabilities(fitted['theta'], fitted['model'], d)
    a['predicted_free'] = free_probabilities(fitted['theta'], fitted['model'], d)
    a['range_bin'] = pd.cut(a.range_m, [0, 20, 40, 60, 80], right=False)
    a['angle_bin'] = pd.cut(a.bearing_deg.abs(), [0, 5, 15, 30, 90], right=False)
    rows = []
    for dimension in ('range_bin', 'angle_bin', 'class_name', 'recording_id'):
        for value, g in a.groupby(dimension, observed=True):
            rows.append(dict(dimension=dimension, bin=str(value), rows=len(g),
                             observed_miss_rate=float(g.missed.mean()),
                             predicted_conditional=float(g.predicted_conditional.mean()),
                             predicted_free=float(g.predicted_free.mean())))
    return rows


def run(folder, bootstrap=100):
    if bootstrap < 1:
        raise ValueError('bootstrap must be positive')
    folder = Path(folder)
    output = folder / 'fit'
    output.mkdir(exist_ok=False)
    report = dict(status='exploratory_export_conditional_fit', detectors={},
                  versions=dict(python=platform.python_version(), numpy=np.__version__,
                                pandas=pd.__version__, scipy=scipy.__version__),
                  limitations=['No independent inference manifest; absent rows treated per README.',
                               'Actual detector ROI and detector training split unavailable.',
                               'P3 reference independence from PV-RCNN++ auto labels unknown.',
                               'Existing nonnegative spatial slopes and p<=0.5 constraints retained.',
                               'No FP fit, controller changes, or calibrated sensor-risk claims.'])
    for detector in ('asf', 'l4dr', 'pvrcnn'):
        matched = pd.read_parquet(folder / f'{detector}_matches.parquet')
        d = k.segments(matched)
        d.to_parquet(output / f'{detector}_fn_states.parquet', index=False)
        pieces = {s: d[d.split == s].copy() for s in ('train', 'validation', 'test')}
        fits = {m: fit(pieces['train'], m) for m in MODELS}
        if not all(f['optimizer_success'] for f in fits.values()):
            raise RuntimeError(f'{detector}: primary optimizer failed')
        metrics = {s: {m: scores(part, f) for m, f in fits.items()} for s, part in pieces.items()}
        selected = min(MODELS, key=lambda m: metrics['validation'][m]['nll'])
        print(f'{detector}: selected={selected}; bootstrapping spatial parameters', flush=True)
        boot, intervals = bootstrap_parameters(pieces['train'], fits['spatial_markov'], bootstrap)
        boot.to_parquet(output / f'{detector}_parameter_bootstrap.parquet', index=False)
        simulations = simulate(pieces['test'], fits[selected])
        pd.DataFrame(simulations).to_parquet(output / f'{detector}_test_simulations.parquet', index=False)
        bin_rows = binned(pieces['test'], fits[selected])
        pd.DataFrame(bin_rows).to_parquet(output / f'{detector}_test_bins.parquet', index=False)
        k.spells(d).to_parquet(output / f'{detector}_miss_spells.parquet', index=False)
        e = matched[matched.eligible]
        sensitivity = {c: {s: float(g[c].mean()) for s, g in e.groupby('split')}
                       for c in e if c.startswith('missed_')}
        nonempty = k.segments(matched, nonempty_only=True)
        nonempty_pieces = {s: nonempty[nonempty.split == s] for s in pieces}
        nonempty_fit = fit(nonempty_pieces['train'], 'spatial_markov')
        residual = matched[matched.eligible & ~matched.missed & (matched.split == 'train')]
        rescols = ['dx', 'dy', 'dz', 'yaw_error_mod_pi', 'match_iou', 'iou3d_raw']
        if detector == 'pvrcnn':
            rescols += ['iou3d_pv_z_corrected']
        results = dict(fits=fits, selected_by_validation=selected, metrics=metrics,
                       observed={s: observed(part) for s, part in pieces.items()},
                       spatial_parameter_uncertainty=intervals,
                       heldout_recording_bootstrap_95=heldout_bootstrap(pieces['test'], fits),
                       sensitivity=sensitivity, training_match_residual_quantiles=residual[rescols].quantile([.05, .5, .95]).to_dict(),
                       nonempty_only=dict(fit=nonempty_fit,
                           observed={s: observed(part) for s, part in nonempty_pieces.items()},
                           metrics={s: scores(part, nonempty_fit) for s, part in nonempty_pieces.items()}),
                       deployment_status='not promoted; retain existing simulation defaults')
        report['detectors'][detector] = results
        k.dump(output / f'{detector}_fit.json', results)
        print(f'{detector}: test FN={metrics["test"][selected]["observed_miss_rate"]:.4f}; '
              f'free prediction={metrics["test"][selected]["free_expected_miss_rate"]:.4f}', flush=True)
    k.dump(output / 'report.json', report)
    hashes = json.loads((folder / 'input_hashes.json').read_text())
    root = Path(__file__).resolve().parents[2]
    unchanged = all(k.sha256(root / path) == digest for path, digest in hashes.items())
    k.dump(output / 'input_integrity.json', dict(unchanged=unchanged))
    if not unchanged:
        raise RuntimeError('Raw inputs changed')
