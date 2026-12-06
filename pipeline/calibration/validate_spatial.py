"""Read-only validation of the existing spatial FN generator; no fitting or controller runs.

Theory is written independently of frames.markov_parameters and calibration.fit.
Simulation calls the actual Error.perceive implementation. Episode statistics preserve
reference segment boundaries; a track ending while missed is never a recovery.
"""
import math
from types import SimpleNamespace

import numpy as np
from scipy.stats import t as student_t

from ..errors.detection_spatial_v1 import Error

PERIOD = 0.1
MAX_AGE = 30
SCALARS = ('frames', 'misses', 'd_exposure', 'd_to_m', 'm_exposure', 'm_to_d',
           'segments', 'initial_misses', 'all_missed_segments', 'spells',
           'left_censored', 'right_censored', 'both_censored', 'complete',
           'complete_frames', 'complete_single', 'complete_ge5', 'complete_ge10',
           'complete_ge20', 'known_onset', 'known_exposure')
INDEX = {key: i for i, key in enumerate(SCALARS)}
RISK = slice(len(SCALARS), len(SCALARS) + MAX_AGE)
EVENT = slice(RISK.stop, RISK.stop + MAX_AGE)
WIDTH = EVENT.stop
METRICS = ('miss_rate', 'enter_probability', 'recovery_probability', 'initial_miss_rate',
           'all_missed_segment_fraction', 'complete_mean_s', 'complete_single_fraction',
           'complete_ge_0.5s', 'complete_ge_1s', 'complete_ge_2s',
           'known_onset_ge_0.5s', 'known_onset_ge_1s', 'known_onset_ge_2s',
           'recovery_age1', 'recovery_age2_5', 'recovery_age6_10', 'recovery_age11_plus')


def theory(settings, ranges, bearings):
    r, angle = np.broadcast_arrays(np.asarray(ranges, float), np.asarray(bearings, float))
    dr = np.maximum(0., r - settings['range_start_m'])
    da = np.maximum(0., np.abs(angle) - settings['angle_start_deg'])
    p = np.minimum(.5, settings['base_miss_rate'] + settings['range_slope_per_m'] * dr
                   + settings['angle_slope_per_deg'] * da)
    factor = np.exp(-settings['recovery_range_decay_per_m'] * dr
                    - settings['recovery_angle_decay_per_deg'] * da)
    recover = settings['sensor_period_s'] / settings['miss_mean_s'] * factor
    # The implementation deliberately treats p=0 as the absorbing detected state.
    recover = np.where(p == 0., 1., recover)
    enter = p * recover / (1. - p)
    return p, enter, recover


def marginal(p, enter, recover, initial):
    out = np.empty(len(p))
    for i in range(len(p)):
        out[i] = p[i] if initial[i] else (1 - out[i-1]) * enter[i] + out[i-1] * (1 - recover[i])
    return out


def plugin_rollout(settings, seed, ranges, bearings, frames=None, target_ids=None, audit=False):
    """One actual plugin call per sensor frame, with control-step indexes at dt=0.01.

    Recorded frame indexes and stable per-recording/reference-track IDs preserve gaps
    and independent streams. Geometry never depends on measured detection states.
    """
    n = len(ranges)
    frames = np.arange(n) if frames is None else np.asarray(frames)
    target_ids = np.ones(n, dtype=int) if target_ids is None else np.asarray(target_ids)
    dt = .01
    per_frame = round(settings['sensor_period_s'] / dt)
    plugin = Error(settings, SimpleNamespace(seed=int(seed), dt_s=dt))
    ego = dict(x=0., y=0., heading=0.)
    state = np.empty(n, dtype=bool)
    conditional = np.empty(n) if audit else None
    initial = np.empty(n, dtype=bool) if audit else None
    for i, (radius, bearing, frame, ident) in enumerate(zip(ranges, bearings, frames, target_ids)):
        angle = math.radians(float(bearing))
        target = dict(id=int(ident), true=dict(x=float(radius)*math.cos(angle), y=float(radius)*math.sin(angle)),
                      true_range=float(radius), seen=True, log={})
        plugin.perceive(int(frame) * per_frame, float(frame)*settings['sensor_period_s'], ego, [target])
        state[i] = bool(target['log']['missed'])
        if audit:
            conditional[i] = 1. - target['log']['p_detect']
            initial[i] = target['log']['previous_detected'] == ''
    return (state, conditional, initial) if audit else state


def episodes(state, initial):
    state, initial = np.asarray(state, bool), np.asarray(initial, bool)
    if not len(state) or not initial[0]:
        raise ValueError('A nonempty sequence must start at a segment boundary')
    ending = np.r_[initial[1:], True]
    starts = np.flatnonzero(state & (initial | ~np.r_[False, state[:-1]]))
    ends = np.flatnonzero(state & (ending | ~np.r_[state[1:], False]))
    if len(starts) != len(ends) or np.any(ends < starts):
        raise AssertionError('Episode boundary mismatch')
    return starts, ends, initial[starts], ending[ends]


def summarize(state, initial):
    """Additive per-recording statistics, including censor-aware discrete risk sets.

    A known-onset right-censored run with N observed missed frames provides recovery
    opportunities at ages 1..N-1, not age N: its next frame is unknown. A complete run
    of N frames provides ages 1..N and a recovery at age N. Left-censored runs are
    excluded from age-specific survival because their age is unknown; their observed
    transitions still count in the ordinary transition totals.
    """
    y, initial = np.asarray(state, bool), np.asarray(initial, bool)
    starts, ends, left, right = episodes(y, initial)
    lengths = ends - starts + 1
    complete = lengths[~left & ~right]
    known = lengths[~left]
    known_right = right[~left]
    prev = np.r_[False, y[:-1]]
    d_risk, m_risk = ~initial & ~prev, ~initial & prev
    segment_starts = np.flatnonzero(initial)
    segment_ends = np.r_[segment_starts[1:], len(y)]
    counts = dict(frames=len(y), misses=int(y.sum()), d_exposure=int(d_risk.sum()),
                  d_to_m=int((d_risk & y).sum()), m_exposure=int(m_risk.sum()),
                  m_to_d=int((m_risk & ~y).sum()), segments=int(initial.sum()),
                  initial_misses=int(y[initial].sum()),
                  all_missed_segments=sum(bool(y[a:b].all()) for a, b in zip(segment_starts, segment_ends)),
                  spells=len(lengths), left_censored=int(left.sum()), right_censored=int(right.sum()),
                  both_censored=int((left & right).sum()), complete=len(complete),
                  complete_frames=int(complete.sum()), complete_single=int((complete == 1).sum()),
                  complete_ge5=int((complete >= 5).sum()), complete_ge10=int((complete >= 10).sum()),
                  complete_ge20=int((complete >= 20).sum()), known_onset=len(known),
                  known_exposure=int((known-known_right.astype(int)).sum()))
    result = np.zeros(WIDTH)
    result[:len(SCALARS)] = [counts[name] for name in SCALARS]
    age = np.arange(1, MAX_AGE+1)
    max_exposure = known - known_right.astype(int)
    result[RISK] = (max_exposure[:, None] >= age).sum(axis=0)
    result[EVENT] = (complete[:, None] == age).sum(axis=0)
    return result


def recovery_ages(state, initial):
    """Known previous miss-age at each observable transition; 0 otherwise."""
    ages = np.zeros(len(state), dtype=int)
    starts, ends, left, right = episodes(state, initial)
    for a, b, l, r in zip(starts, ends, left, right):
        if not l:
            stop = b + 1 if r else b + 2
            ages[a+1:stop] = np.arange(1, stop-a)
    return ages


def ratio(a, b):
    return float(a / b) if b > 0 else math.nan


def survival(stats):
    """P(N >= n), n=1..MAX_AGE+1; no extrapolation after the last risk set."""
    risks, events = stats[RISK], stats[EVENT]
    values = np.full(MAX_AGE+1, np.nan)
    values[0] = 1. if stats[INDEX['known_onset']] else math.nan
    for j in range(MAX_AGE):
        if risks[j] > 0:
            values[j+1] = values[j] * (1. - events[j]/risks[j])
        elif values[j] == 0:
            values[j+1] = 0.
    return values


def metrics(stats):
    s = {key: stats[i] for key, i in INDEX.items()}
    sv = survival(stats)
    out = dict(miss_rate=ratio(s['misses'], s['frames']),
               enter_probability=ratio(s['d_to_m'], s['d_exposure']),
               recovery_probability=ratio(s['m_to_d'], s['m_exposure']),
               initial_miss_rate=ratio(s['initial_misses'], s['segments']),
               all_missed_segment_fraction=ratio(s['all_missed_segments'], s['segments']),
               complete_mean_s=PERIOD*ratio(s['complete_frames'], s['complete']),
               complete_single_fraction=ratio(s['complete_single'], s['complete']))
    for frames, label in ((5, '0.5'), (10, '1'), (20, '2')):
        out[f'complete_ge_{label}s'] = ratio(s[f'complete_ge{frames}'], s['complete'])
        out[f'known_onset_ge_{label}s'] = float(sv[frames-1])
    for low, high, label in ((1, 1, '1'), (2, 5, '2_5'), (6, 10, '6_10')):
        sl = slice(low-1, high)
        out[f'recovery_age{label}'] = ratio(stats[EVENT][sl].sum(), stats[RISK][sl].sum())
    out['recovery_age11_plus'] = ratio(s['complete']-stats[EVENT][:10].sum(),
                                      s['known_exposure']-stats[RISK][:10].sum())
    return out


def counts(stats):
    return {key: float(stats[i]) for key, i in INDEX.items()}


def consistency(residuals, family_tests=156, alpha=.01):
    """Approximate simultaneous seed-cluster t check, not an equivalence certificate."""
    residuals = np.asarray(residuals, float)
    mean = float(residuals.mean())
    se = float(residuals.std(ddof=1) / math.sqrt(len(residuals)))
    threshold = float(student_t.ppf(1-alpha/(2*family_tests), len(residuals)-1))
    statistic = mean / se if se > 0 else (0. if abs(mean) < 1e-12 else math.copysign(math.inf, mean))
    return dict(mean_residual=mean, seed_cluster_se=se, t_statistic=statistic,
                simultaneous_t_threshold=threshold, consistent=bool(abs(statistic) <= threshold))


def fixed_cell(job):
    name, settings, radius, angle, seeds, frames, family_tests = job
    p, enter, recover = (float(v) for v in theory(settings, radius, angle))
    initial = np.zeros(frames, bool)
    initial[0] = True
    ranges, angles = np.full(frames, radius), np.full(frames, angle)
    data = np.array([summarize(plugin_rollout(settings, seed, ranges, angles), initial) for seed in range(seeds)])
    pooled = data.sum(axis=0)
    checks = {
        'miss_rate': consistency(data[:, INDEX['misses']]/frames-p, family_tests),
        'enter_probability': consistency(data[:, INDEX['d_to_m']]-enter*data[:, INDEX['d_exposure']], family_tests),
        'recovery_probability': consistency(data[:, INDEX['m_to_d']]-recover*data[:, INDEX['m_exposure']], family_tests)}
    measured = metrics(pooled)
    measured_mean = settings['sensor_period_s']/measured['recovery_probability']
    return dict(detector=name, range_m=radius, bearing_deg=angle, frames=frames, seeds=seeds,
                theory=dict(miss_rate=p, enter_probability=enter, recovery_probability=recover,
                            mean_miss_s=settings['sensor_period_s']/recover),
                measured=dict(miss_rate=measured['miss_rate'], enter_probability=measured['enter_probability'],
                              recovery_probability=measured['recovery_probability'],
                              mean_miss_s_from_transitions=measured_mean,
                              complete_mean_s=measured['complete_mean_s']),
                checks=checks, all_consistent=all(x['consistent'] for x in checks.values()),
                per_seed_counts=data[:, :len(SCALARS)].tolist())


def bootstrap_comparison(observed, modeled, repetitions=2000, seed=20261203):
    """Paired recording bootstrap of fixed-parameter model minus data.

    modeled is the ensemble-average sufficient statistics per recording. This is
    sampling variation across recordings, not parameter uncertainty or a seed range.
    """
    if observed.shape != modeled.shape:
        raise ValueError('Pair recordings and statistic columns before bootstrapping')
    n = len(observed)
    weights = np.random.default_rng(seed).multinomial(n, np.full(n, 1/n), size=repetitions)
    def values(rows):
        return np.array([[value[key] for key in METRICS] for value in map(metrics, rows)])
    o, m = values(weights @ observed), values(weights @ modeled)
    result = {}
    for i, key in enumerate(METRICS):
        good = np.isfinite(o[:, i]) & np.isfinite(m[:, i])
        result[key] = dict(valid_replicates=int(good.sum()),
                           observed_95=np.quantile(o[good, i], [.025, .975]).tolist() if good.any() else None,
                           model_95=np.quantile(m[good, i], [.025, .975]).tolist() if good.any() else None,
                           difference_95=np.quantile((m-o)[good, i], [.025, .975]).tolist() if good.any() else None)
    return result
