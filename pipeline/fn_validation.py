"""Offline exercises of the existing FN plugins on frozen inputs."""
import math
from pathlib import Path
from types import SimpleNamespace

from .fn_audit import (MODULES, annotate_run_age, audit_run, digest, episodes, first_detections,
                       model_config, parameters, statistics_report)


def plugin(model, rows, seed):
    targets = {r['object_id']: r['object_name'] for r in rows}
    steps = max(r['step'] for r in rows)+1
    run = SimpleNamespace(seed=seed, dt_s=model['dt_s'], steps=steps,
                          targets=[dict(id=ident, name=name) for ident, name in targets.items()])
    return MODULES[model['kind']].Error(model['settings'], run)


def evaluate(error, row):
    """Rebuild ego-relative geometry; no vehicle/controller execution."""
    distance = row['sample_range_m']
    angle = math.radians(row['sample_bearing_deg'] or 0.0)
    true = dict(x=distance*math.cos(angle), y=distance*math.sin(angle))
    target = dict(id=row['object_id'], name=row['object_name'], true=true,
                  true_range=distance, range=distance, seen=True, log={})
    error.perceive(row['step'], row['time_s'], dict(x=0.0, y=0.0, heading=0.0), [target])
    return bool(target['log']['missed']), target['log']


def replay_run(folder, seed=None):
    bundle = audit_run(folder)
    source = bundle['report']
    if source['status'] == 'failed':
        raise ValueError('Source audit failed; resolve inconsistent records before replay')
    model = source['model']
    original_seed = model['seed']
    seed = original_seed if seed is None else seed
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2147483647:
        raise ValueError('seed must be an integer in [0, 2147483647]')
    error = plugin(model, bundle['frames'], seed)
    rows, differences = [], []
    for saved in bundle['frames']:
        row = dict(saved)
        missed, log = evaluate(error, row)
        if missed != saved['missed']:
            differences.append(dict(object_id=row['object_id'], frame=row['frame'],
                                    recorded_missed=saved['missed'], replayed_missed=missed))
        row.update(recorded_missed=saved['missed'], missed=missed, expected_missed=missed,
                   bridge_available=not missed,
                   observation_available=None if row['eligible'] is None else row['eligible'] and not missed)
        # These probabilities describe the new sequence, not the original state history.
        if 'p_detect' in log:
            row['logged_p_detect'] = log['p_detect']
            row['logged_previous'] = log['previous_detected']
        rows.append(row)
    period = model['settings']['sensor_period_s']
    annotate_run_age(rows, period)
    bouts = episodes(rows, period, source['window']['end_reason'])
    same_seed = seed == original_seed
    report = dict(schema_version=1, status='failed' if same_seed and differences else 'passed',
        mode='same_seed_reproduction' if same_seed else 'new_seed_frozen_geometry', seed=seed,
        source_seed=original_seed, source_audit_status=source['status'], model=dict(model, seed=seed),
        differing_frames=len(differences), same_seed_flags_match=not differences if same_seed else None,
        differences= differences if same_seed else [], statistics=statistics_report(rows, bouts),
        scope='Offline replay of the existing FN plugin on recorded geometry; no closed-loop safety result.',
        limitations=['Geometry, eligibility and recorded sampling times are frozen.',
                     'Ego-relative coordinates are reconstructed from logged range/bearing; numeric probabilities may differ by roundoff.',
                     'Replayed observation availability is derived, not a newly measured controller input.',
                     *source['limitations']],
        input_sha256=source['input_sha256'], source_directory=str(Path(folder).resolve()),
        plugin_sha256=digest(Path(MODULES[model['kind']].__file__)))
    return dict(report=report, frames=rows, episodes=bouts, first_detections=first_detections(rows))


def fixed_geometry(config, distance=20.0, bearing=0.0, frames=20000, seeds=8):
    """Six-standard-error stochastic checks, accounting for Markov correlation.

    Recovery/entry estimates use all observed transitions, including boundary runs.
    These are implementation sanity checks, not confidence in a physical sensor model.
    """
    if frames < 2 or seeds < 1:
        raise ValueError('Require frames >= 2 and seeds >= 1')
    if not math.isfinite(distance) or distance < 0 or not math.isfinite(bearing) or abs(bearing) > 180:
        raise ValueError('Require finite range >= 0 and bearing in [-180, 180] degrees')
    model = model_config(config)
    s = model['settings']
    period, dt = s['sensor_period_s'], model['dt_s']
    stride = round(period/dt)
    template = dict(object_id=1, object_name='synthetic_target', sample_range_m=distance,
                    sample_bearing_deg=bearing, eligible=True)
    theory = parameters(model, distance, bearing)
    p, alpha, beta = theory['local_miss_rate'], theory['alpha'], theory['beta']
    counts = dict(missed=0, missing_predecessors=0, detected_predecessors=0, recoveries=0, entries=0)
    per_seed = []
    for seed in range(seeds):
        error = plugin(model, [dict(template, step=(frames-1)*stride)], seed)
        previous = None
        misses = 0
        for frame in range(frames):
            row = dict(template, step=frame*stride, time_s=frame*period)
            missed, _ = evaluate(error, row)
            misses += missed
            if previous is not None:
                counts['missing_predecessors' if previous else 'detected_predecessors'] += 1
                counts['recoveries'] += bool(previous and not missed)
                counts['entries'] += bool(not previous and missed)
            previous = missed
        counts['missed'] += misses
        per_seed.append(dict(seed=seed, missed=misses, fraction=misses/frames))
    rho = 1-alpha-beta
    weighted = sum((frames-lag)*rho**lag for lag in range(1, frames))
    variance_mean = max(0.0, p*(1-p)*(frames+2*weighted)/(frames*frames*seeds))
    rate = counts['missed']/(frames*seeds)
    checks = [dict(name='stationary_miss_fraction', expected=p, actual=rate,
                   tolerance=6*math.sqrt(variance_mean)+1e-12,
                   passed=abs(rate-p) <= 6*math.sqrt(variance_mean)+1e-12)]
    fitted = {}
    for name, events, exposure, probability in (
            ('alpha', counts['entries'], counts['detected_predecessors'], alpha),
            ('beta', counts['recoveries'], counts['missing_predecessors'], beta)):
        actual = events/exposure if exposure else None
        fitted[name] = actual
        tolerance = 6*math.sqrt(probability*(1-probability)/exposure)+1e-12 if exposure else None
        # Need sufficient transition events unless the tested probability is deterministic.
        sufficient = exposure > 0 and (probability in (0, 1) or min(probability, 1-probability)*exposure >= 30)
        checks.append(dict(name=name, expected=probability, actual=actual, tolerance=tolerance,
                           sufficient_exposure=sufficient,
                           passed=abs(actual-probability) <= tolerance if sufficient else None))
    # An all-detected p=0 chain legitimately supplies no recovery samples.
    required = [c for c in checks if not (p == 0 and c['name'] == 'beta')]
    status = 'failed' if any(c['passed'] is False for c in required) else 'inconclusive' if any(c['passed'] is None for c in required) else 'passed'
    return dict(report=dict(schema_version=1, mode='fixed_geometry', status=status, model=model,
        geometry=dict(range_m=distance, bearing_deg=bearing), frames_per_seed=frames, seeds=list(range(seeds)),
        theory=theory, counts=counts, checks=checks, per_seed=per_seed,
        estimated_mean_miss_s=period/fitted['beta'] if fitted['beta'] else None,
        scope='Synthetic implementation validation under assumed errors; not K-Radar fitting.',
        limitations=['Six-standard-error checks are stochastic sanity checks, not sensor validation.',
                     'Too few transition events yields inconclusive, not a pass.',
                     'Mean duration is estimated from the recovery hazard, not complete-only episodes.'],
        plugin_sha256=digest(Path(MODULES[model['kind']].__file__))), frames=[], episodes=[], first_detections=[])
