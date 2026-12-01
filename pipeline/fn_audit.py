"""Read-only audit of single-FN pipeline runs; no simulation/controller changes.

The input contract is the saved pipeline log, not the current scenario registry.
In particular, native ideal-sensor availability is independent of internal FN state.
"""
from collections import defaultdict
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import statistics

from .errors import check_setting
from .errors import detection, detection_spatial_v1, detection_spatial_iid
from .errors import frames as frame_module
from .errors.frames import iid_frames, markov_frames, markov_draw
from types import SimpleNamespace

MODULES = {'detection': detection, 'detection_spatial_v1': detection_spatial_v1,
           'detection_spatial_iid': detection_spatial_iid}
TOL = 1e-9


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def digest(path):
    """Only call on explicitly selected audit data/public Python files."""
    with Path(path).open('rb') as stream:
        checksum = hashlib.sha256()
        for block in iter(lambda: stream.read(1024*1024), b''):
            checksum.update(block)
        return checksum.hexdigest()


def table_path(folder, relative):
    path = Path(folder) / relative
    if path.is_file():
        return path
    compressed = path.with_name(path.name + '.gz')
    return compressed if compressed.is_file() else None


def table(path):
    opener = gzip.open if str(path).endswith('.gz') else open
    delimiter = '\t' if '.tsv' in Path(path).suffixes else ','
    with opener(path, 'rt', encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream, delimiter=delimiter):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f'Malformed table row in {path}')
            yield row


def number(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f'Expected a finite number, got {value!r}')
    return result


def bit(value):
    if str(value).lower() not in ('0', '1', 'false', 'true'):
        raise ValueError(f'Expected a boolean, got {value!r}')
    return str(value).lower() in ('1', 'true')


def integer(value):
    n = number(value)
    if n != int(n) or n < 0:
        raise ValueError(f'Expected a nonnegative integer, got {value!r}')
    return int(n)


def model_config(config):
    """Resolve only FN settings, without looking up changed/archived scenarios."""
    if config.get('controller') not in ('hidrive', 'native_aeb'):
        raise ValueError('FN auditing supports hidrive and native_aeb only')
    entries = config.get('errors', [])
    if len(entries) != 1 or entries[0].get('type') not in MODULES:
        raise ValueError('Require exactly one supported FN plugin; mixed errors are unsupported')
    entry = entries[0]
    module = MODULES[entry['type']]
    extra = set(entry) - set(module.SETTINGS) - {'type', 'name'}
    if extra:
        raise ValueError(f'Unknown saved FN settings: {sorted(extra)}')
    settings = {key: check_setting('FN', key, entry.get(key, default), default, module)
                for key, default in module.SETTINGS.items()}
    dt = number(config['dt_s'])
    if dt <= 0:
        raise ValueError('dt_s must be positive')
    if isinstance(config['seed'], bool):
        raise ValueError('seed must be an integer, not a boolean')
    seed = integer(config['seed'])
    module.check(settings, SimpleNamespace(dt_s=dt))
    if settings.get('lost_target', 'vanish') != 'vanish':
        raise ValueError('Only lost_target=vanish is supported; prediction is not injected FN removal')
    return dict(kind=entry['type'], label=entry.get('name') or entry['type'], settings=settings,
                dt_s=dt, seed=seed, controller=config['controller'], scenario=config.get('scenario'),
                defaulted_settings=sorted(set(module.SETTINGS) - set(entry)))


def parameters(model, distance, bearing):
    """Independent formula reconstruction, including v1's p=0 special case."""
    s = model['settings']
    period = s['sensor_period_s']
    if model['kind'] in ('detection_spatial_v1', 'detection_spatial_iid'):
        xr = max(0.0, distance - s['range_start_m'])
        xa = max(0.0, abs(bearing) - s['angle_start_deg'])
        uncapped = s['base_miss_rate'] + xr*s['range_slope_per_m'] + xa*s['angle_slope_per_deg']
        p = min(0.5, uncapped)
        if model['kind'] == 'detection_spatial_iid':
            alpha, beta = p, 1-p
        else:
            factor = math.exp(-(xr*s['recovery_range_decay_per_m'] + xa*s['recovery_angle_decay_per_deg']))
            beta = period / s['miss_mean_s']
            alpha = p * beta / (1-p)
            alpha, beta = (alpha*factor, beta*factor) if p else (0.0, 1.0)
    else:
        p = uncapped = s['miss_rate']
        if s['miss_model'] == 'iid':
            alpha, beta = p, 1-p
        else:
            beta = period / s['miss_mean_s'] if p else 1.0
            alpha = p * beta / (1-p)
    return dict(local_miss_rate=p, alpha=alpha, beta=beta,
                local_mean_miss_s=period/beta if p > 0 and beta > 0 else None,
                duration_unbounded=(p > 0 and beta == 0), probability_at_cap=uncapped >= 0.5)


def group_targets(frames):
    groups = defaultdict(list)
    for row in frames:
        groups[row['object_id']].append(row)
    return {key: sorted(value, key=lambda r: r['frame']) for key, value in groups.items()}


def annotate_run_age(frames, period):
    for rows in group_targets(frames).values():
        previous, length, left_censored = None, 0, False
        for row in rows:
            continuous = previous is not None and row['frame'] == previous['frame']+1
            if row['missed']:
                length = length+1 if continuous and previous['missed'] else 1
                if length == 1:
                    left_censored = not continuous
            else:
                length, left_censored = 0, False
            row.update(internal_miss_run_frames=length,
                       internal_miss_age_lower_bound_s=max(0, length-1)*period,
                       internal_run_left_censored=left_censored)
            previous = row


def episodes(frames, period, end_reason):
    """Censor at observation boundaries; never count FoV exit as FN recovery."""
    result = []
    for ident, rows in group_targets(frames).items():
        for scope in ('internal', 'eligible'):
            active = None
            previous = None

            def finish(reason, censored):
                nonlocal active
                if active is not None:
                    active.update(right_censored=censored, end_reason=reason,
                                  complete=not (active['left_censored'] or censored))
                    result.append(active)
                    active = None

            for row in rows:
                continuous = previous is not None and row['frame'] == previous['frame'] + 1
                if previous is not None and not continuous:
                    finish('log_gap', True)
                allowed = scope == 'internal' or row['eligible'] is True
                if not allowed:
                    finish('eligibility_unknown' if row['eligible'] is None else 'left_eligible_region', True)
                elif row['missed']:
                    if active is None:
                        known_start = continuous and not previous['missed'] and (
                            scope == 'internal' or previous['eligible'] is True)
                        active = dict(object_id=ident, object_name=row['object_name'], scope=scope,
                                      start_frame=row['frame'], end_frame=row['frame'], start_time_s=row['time_s'],
                                      frames=0, duration_s=0.0, sampled_duration_s=0.0,
                                      left_censored=not known_start,
                                      start_reason='observed_onset' if known_start else 'boundary_or_initial_miss')
                    active['frames'] += 1
                    active['end_frame'] = row['frame']
                    active['duration_s'] += row['exposure_s']
                    active['sampled_duration_s'] += period
                else:
                    finish('recovered', False)
                previous = row
            finish(end_reason, True)
    return result


def first_detections(frames):
    """One record per contiguous eligible spell; no detection is right-censored."""
    result = []
    for ident, rows in group_targets(frames).items():
        spell = None
        previous = None

        def finish(reason):
            nonlocal spell
            if spell is not None:
                spell['right_censored'] = spell['delay_s'] is None
                spell['end_reason'] = reason
                result.append(spell)
                spell = None

        for row in rows:
            if previous is not None and row['frame'] != previous['frame']+1:
                finish('log_gap')
            if row['eligible'] is not True:
                finish('left_eligible_region' if row['eligible'] is False else 'eligibility_unknown')
            else:
                if spell is None:
                    known_entry = previous is not None and row['frame'] == previous['frame']+1 and previous['eligible'] is False
                    spell = dict(object_id=ident, start_time_s=row['time_s'], entry_observed=known_entry,
                                 delay_s=None, observed_duration_s=0.0, observation_unknown=False)
                spell['observed_duration_s'] += row['exposure_s']
                spell['observation_unknown'] |= row['observation_available'] is None
                if row['observation_available'] is True and spell['delay_s'] is None:
                    spell['delay_s'] = row['time_s']-spell['start_time_s']
            previous = row
        finish('end_of_record')
    return result


def statistics_report(frames, bouts):
    eligible = [r for r in frames if r['eligible'] is True]
    known = [r for r in frames if r['eligible'] is not None]
    transitions = {key: 0 for key in ('detected_to_detected', 'detected_to_missed', 'missed_to_detected', 'missed_to_missed')}
    for rows in group_targets(frames).values():
        for previous, row in zip(rows, rows[1:]):
            if row['frame'] == previous['frame']+1:
                a, b = ('missed' if r['missed'] else 'detected' for r in (previous, row))
                transitions[f'{a}_to_{b}'] += 1
    episode_stats = {}
    for scope in ('internal', 'eligible'):
        items = [b for b in bouts if b['scope'] == scope]
        complete = sorted(b['duration_s'] for b in items if b['complete'])
        episode_stats[scope] = dict(count=len(items), complete_count=len(complete),
            left_censored_count=sum(b['left_censored'] for b in items),
            right_censored_count=sum(b['right_censored'] for b in items),
            complete_mean_s=statistics.mean(complete) if complete else None,
            complete_p95_s=complete[math.ceil(.95*len(complete))-1] if complete else None,
            maximum_observed_duration_s=max((b['duration_s'] for b in items), default=None))
    total = len(frames)
    complete_eligibility = len(known) == total
    return dict(target_frames=total, internal_missed_frames=sum(r['missed'] for r in frames),
        internal_miss_fraction=sum(r['missed'] for r in frames)/total if total else None,
        known_eligibility_frames=len(known), unknown_eligibility_frames=total-len(known),
        eligible_target_frames=len(eligible) if complete_eligibility else None,
        known_eligible_target_frames=len(eligible),
        injected_missed_frames=sum(r['missed'] for r in eligible) if complete_eligibility else None,
        known_injected_missed_frames=sum(r['missed'] for r in eligible),
        injected_miss_fraction=sum(r['missed'] for r in eligible)/len(eligible) if eligible and complete_eligibility else None,
        observed_target_frames=sum(r['observation_available'] is True for r in frames),
        unknown_observation_frames=sum(r['observation_available'] is None for r in frames),
        probability_at_cap_frames=sum(r['probability_at_cap'] for r in frames),
        eligible_probability_at_cap_frames=sum(r['probability_at_cap'] for r in eligible) if complete_eligibility else None,
        unbounded_local_duration_frames=sum(r['duration_unbounded'] for r in frames),
        maximum_local_mean_s=max((r['local_mean_miss_s'] for r in frames if r['local_mean_miss_s'] is not None), default=None),
        internal_transitions=transitions, episodes=episode_stats)


def audit_run(folder):
    """Return an audit bundle. No files are created or modified."""
    folder = Path(folder).resolve()
    sources = {}

    def source(relative, required=False):
        path = table_path(folder, relative)
        if path:
            sources[str(path.relative_to(folder))] = digest(path)
        elif required:
            raise ValueError(f'Missing required input: {relative} (or .gz)')
        return path

    config = read_json(source('config.json', True))
    summary = read_json(source('summary.json', True))
    if summary.get('status') not in ('completed', 'completed_with_warnings'):
        raise ValueError('Require a completed run; failed/truncated runs need separate investigation')
    model = model_config(config)
    end = number(summary['end_time_s'])
    if end < 0:
        raise ValueError('Negative run end time')
    dt, period = model['dt_s'], model['settings']['sensor_period_s']
    stride = round(period/dt)
    spatial = model['kind'] in ('detection_spatial_v1', 'detection_spatial_iid')
    spatial_iid = model['kind'] == 'detection_spatial_iid'
    label = model['label']
    issues, warnings = [], []

    def issue(code, row=None, **detail):
        issues.append(dict(code=code, **({k: row[k] for k in ('object_id', 'frame')} if row else {}), **detail))

    names = {}
    for raw in table(source('truth.csv', True)):
        ident = integer(raw['object_id'])
        name = raw['object_name']
        if name in names and names[name] != ident:
            raise ValueError(f'Object identity changes for {name}')
        names[name] = ident
    if model['controller'] == 'native_aeb':
        names.update({f'entity_{ident}': ident for ident in list(names.values())})

    raw_frames, raw_objects, raw_ids_by_frame = set(), {}, defaultdict(set)
    raw_empty_frames = set()
    control_frames = {}
    if model['controller'] == 'native_aeb':
        native = source('native/perceptions.csv')
        if native:
            for raw in table(native):
                if number(raw['measurement_time_s']) > end + TOL:
                    continue
                frame = integer(raw['sequence'])
                if abs(number(raw['measurement_time_s'])-frame*period) > TOL:
                    issue('native_frame_time_mismatch', sequence=frame)
                raw_frames.add(frame)
                if raw['track_id']:
                    key = (integer(raw['track_id']), frame)
                    if key in raw_objects:
                        issue('duplicate_native_object', sequence=frame, target=key[0])
                    raw_objects[key] = (bit(raw['raw_detected']), bit(raw['observed']), bit(raw['dropped']))
                    if raw_objects[key][0]:
                        raw_ids_by_frame[frame].add(key[0])
                else:
                    raw_empty_frames.add(frame)
                    if any(bit(raw[field]) for field in ('raw_detected', 'observed', 'dropped')):
                        issue('invalid_empty_native_snapshot', sequence=frame)
            for frame in raw_empty_frames:
                if raw_ids_by_frame[frame]:
                    issue('conflicting_empty_native_snapshot', sequence=frame)
        else:
            warnings.append('Missing native/perceptions.csv: eligibility and actual injected FN are unknown, not zero.')
        inputs = source('controller_input.csv') or source('native/controller_input.csv')
        if inputs:
            snapshots = defaultdict(set)
            counts = {}
            for raw in table(inputs):
                t = number(raw['time_s'])
                if t > end+TOL:
                    continue
                frame = integer(raw['sequence'])
                if (abs(t-round(t/dt)*dt) > TOL or round(t/dt)//stride != frame or
                        abs(number(raw['measurement_time_s'])-frame*period) > TOL):
                    issue('controller_frame_time_mismatch', sequence=frame, time_s=t)
                key = (frame, t)
                count = integer(raw['object_count'])
                if key in counts and counts[key] != count:
                    issue('controller_object_count_inconsistent', sequence=frame)
                counts[key] = count
                snapshots[key]  # retain empty snapshots
                if raw['track_id']:
                    ident = integer(raw['track_id'])
                    if ident in snapshots[key]:
                        issue('duplicate_controller_object', sequence=frame, target=ident)
                    snapshots[key].add(ident)
            for (frame, t), ids in sorted(snapshots.items()):
                if len(ids) != counts[(frame, t)]:
                    issue('controller_object_count_mismatch', sequence=frame)
                if frame in control_frames and ids != control_frames[frame]:
                    issue('controller_frame_not_held', sequence=frame)
                control_frames.setdefault(frame, ids)
        else:
            warnings.append('Missing controller_input.csv: native controller delivery is unverified.')

    observations = {}
    obs_path = source('observations.csv') if model['controller'] == 'hidrive' else None
    if obs_path:
        for raw in table(obs_path):
            if raw['observation_valid'] not in ('', None):
                observations[(integer(raw['object_id']), round(number(raw['time_s'])/dt))] = bit(raw['observation_valid'])

    frames, duplicates, excluded = {}, 0, 0
    previous_times = {}
    for raw in table(source('perception_applied.tsv', True)):
        t = number(raw['time_s'])
        if t > end + TOL:
            excluded += 1
            continue
        step = round(t/dt)
        if t < 0 or abs(t-step*dt) > TOL:
            raise ValueError(f'Perception timestamp is not a control step: {t}')
        name = raw['object_name']
        if name not in names:
            raise ValueError(f'Cannot map {name!r} to a saved truth object ID')
        ident = names[name]
        if ident in previous_times and t <= previous_times[ident]:
            raise ValueError(f'Non-increasing perception timestamps for {name}')
        previous_times[ident] = t
        frame = step//stride
        missed, valid = bit(raw[f'{label}.missed']), bit(raw['valid'])
        if spatial and integer(raw[f'{label}.frame']) != frame:
            raise ValueError(f'Logged sensor frame disagrees with time for {name} at {t}')
        row = dict(object_id=ident, object_name=name, frame=frame, step=step, time_s=t,
                   sample_range_m=number(raw[f'{label}.sample_range_m'] if spatial else raw['true_range_m']),
                   sample_bearing_deg=number(raw[f'{label}.sample_bearing_deg']) if spatial else None,
                   missed=missed, bridge_available=valid, control_rows=1,
                   exposure_s=max(0.0, min((frame+1)*period, end)-t))
        if spatial:
            row.update(logged_p=number(raw[f'{label}.local_miss_rate']),
                       logged_p_detect=number(raw[f'{label}.p_detect']),
                       logged_previous=raw[f'{label}.previous_detected'])
        if valid != (not missed):
            issue('bridge_FN_mismatch', row)
        if model['controller'] == 'hidrive':
            row.update(eligible=True, observation_available=valid)
            obs = observations.get((ident, step))
            if obs is not None and obs != valid:
                issue('observation_export_mismatch', row)
        else:
            key = (ident, frame)
            eligible = raw_objects.get(key, (False, False, False))[0] if frame in raw_frames else None
            delivered = ident in control_frames[frame] if frame in control_frames else None
            row.update(eligible=eligible, observation_available=delivered)
            if eligible is not None:
                expected = eligible and not missed
                if key in raw_objects and raw_objects[key][1:] != (expected, eligible and missed):
                    issue('native_FN_gate_mismatch', row)
                if delivered is not None and delivered != expected:
                    issue('native_delivery_mismatch', row)
        key = (ident, frame)
        if key in frames:
            duplicates += 1
            old = frames[key]
            fields = ['missed', 'bridge_available'] + (['sample_range_m', 'sample_bearing_deg', 'logged_p', 'logged_p_detect', 'logged_previous'] if spatial else [])
            if any(row[k] != old[k] for k in fields):
                issue('inconsistent_frame_repetition', row)
            old['control_rows'] += 1
        else:
            frames[key] = row
    frames = sorted(frames.values(), key=lambda r: (r['frame'], r['object_id']))
    if not frames:
        raise ValueError('No FN target frames in the analysis window')
    for ident, rows in group_targets(frames).items():
        expected = None
        if not spatial:
            s = model['settings']
            args = (s['miss_rate'], model['seed'], ident, rows[-1]['frame']+1)
            expected = (iid_frames(*args) if s['miss_model'] == 'iid' else
                        markov_frames(s['miss_rate'], s['miss_mean_s'], period, *args[1:]))
        previous, reference_missed, q = None, None, None
        for row in rows:
            p = parameters(model, row['sample_range_m'], row['sample_bearing_deg'])
            row.update(p)
            initial = previous is None or row['frame'] != previous['frame']+1
            row['initialization'] = ('first_observed_frame' if previous is None else 'history_gap') if initial else ''
            if initial and not spatial:
                row['initialization'] = 'stationary_at_frame_zero' if row['frame'] == 0 else 'precomputed_history'
            if spatial:
                prev = '' if initial or spatial_iid else str(int(not previous['missed']))
                conditional = 1-p['local_miss_rate'] if initial or spatial_iid else p['beta'] if previous['missed'] else 1-p['alpha']
                if row['logged_previous'] != prev:
                    issue('previous_state_mismatch', row)
                if abs(row['logged_p']-p['local_miss_rate']) > TOL or abs(row['logged_p_detect']-conditional) > TOL:
                    issue('probability_mismatch', row)
                if spatial_iid:
                    key = frame_module.mix(model['seed']) ^ frame_module.mix(row['frame']) ^ frame_module.mix(ident+frame_module.ID_OFFSET)
                    u = (frame_module.mix(key) >> 11)*frame_module.TO_UNIT
                    reference_missed = u < p['local_miss_rate']
                    q = p['local_miss_rate']
                else:
                    u = markov_draw(model['seed'], row['frame'], ident, initial)
                    reference_missed = (u < p['local_miss_rate'] if initial else
                                        not u < p['beta'] if reference_missed else u < p['alpha'])
                    q = p['local_miss_rate'] if initial else (1-q)*p['alpha']+q*(1-p['beta'])
            else:
                reference_missed = expected[row['frame']]
                q = p['local_miss_rate']
            row['expected_miss_probability'] = q
            row['expected_missed'] = reference_missed
            if reference_missed != row['missed']:
                issue('random_sequence_mismatch', row)
            if previous is not None and row['frame'] != previous['frame']+1:
                warnings.append(f'History gap for object {ident} before frame {row["frame"]}.')
            previous = row
    annotate_run_age(frames, period)
    if model['controller'] == 'native_aeb':
        model_objects = defaultdict(set)
        for row in frames:
            model_objects[row['frame']].add(row['object_id'])
        for (ident, frame), raw in raw_objects.items():
            if ident not in model_objects[frame]:
                issue('native_target_missing_FN_record', sequence=frame, target=ident)
        for frame, ids in control_frames.items():
            if frame in raw_frames:
                raw_ids = raw_ids_by_frame[frame]
                if ids - raw_ids:
                    issue('unexpected_controller_object', sequence=frame, targets=sorted(ids-raw_ids))
    bouts = episodes(frames, period, summary.get('end_reason') or 'run_end')
    stats = statistics_report(frames, bouts)
    incomplete = stats['unknown_eligibility_frames'] or stats['unknown_observation_frames']
    if not stats['eligible_target_frames'] and not stats['unknown_eligibility_frames']:
        warnings.append('Zero eligible target frames: this run cannot measure injected FN sensitivity.')
    if model['defaulted_settings']:
        warnings.append('Saved config omits settings; resolved defaults are listed explicitly.')
    if stats['unknown_eligibility_frames']:
        warnings.append('Some ideal-sensor snapshots are absent: full-run eligible counts/rates are null; known subsets are separate.')
    if stats['unknown_observation_frames']:
        warnings.append('Some controller snapshots are absent: delivery coverage is incomplete.')
    version_path = source('versions.json')
    recorded_code = read_json(version_path).get('code') if version_path else None
    report = dict(schema_version=1, status='failed' if issues else 'incomplete' if incomplete else 'passed',
        scope='Assumed-error FN implementation audit, not sensor calibration or measured sensor risk.',
        run_directory=str(folder), controller=model['controller'], scenario=model['scenario'], seed=model['seed'],
        model=model, window=dict(end_time_s=end, end_reason=summary.get('end_reason'), excluded_post_end_rows=excluded),
        eligibility_source='native ideal-sensor snapshots' if model['controller']=='native_aeb' else 'HiDrive public bridge target stream (no additional FoV gate inferred)',
        observation_source='native controller_input snapshots' if model['controller']=='native_aeb' else 'public bridge SEEN flag; controller internals remain opaque',
        duplicate_control_rows_collapsed=duplicates, statistics=stats, issues=issues, warnings=sorted(set(warnings)),
        limitations=['Complete-episode summaries are conditional on completion, not unbiased dwell-time estimates.',
                     'Boundary episodes retain left/right censoring; durations are clipped to the saved run end.',
                     'Expected probabilities condition on the recorded geometry; closed-loop trajectories are endogenous.',
                     'A passed audit verifies saved FN records against current formulas, not physical sensor realism.'],
        input_sha256=sources, recorded_code=recorded_code,
        audit_implementation_sha256={p.name: digest(p) for p in
            (Path(__file__), Path(MODULES[model['kind']].__file__), Path(frame_module.__file__))})
    return dict(report=report, frames=frames, episodes=bouts, first_detections=first_detections(frames))


def write_bundle(bundle, output, forbidden=None):
    output = Path(output).resolve()
    if forbidden is not None and (output == Path(forbidden).resolve() or Path(forbidden).resolve() in output.parents):
        raise ValueError('Write audit output outside the source run directory')
    if output.exists():
        raise ValueError(f'Output already exists; choose a new directory: {output}')
    # Check serialization before creating a partial result directory.
    report_text = json.dumps(bundle['report'], ensure_ascii=False, indent=2, allow_nan=False)+'\n'
    output.mkdir(parents=True)
    for name in ('frames', 'episodes', 'first_detections'):
        rows = bundle.get(name, [])
        fields = list(dict.fromkeys(key for row in rows for key in row))
        if not fields:
            fields = {'frames':['object_id','frame'], 'episodes':['object_id','scope','start_frame','complete'],
                      'first_detections':['object_id','start_time_s','delay_s','right_censored']}[name]
        with (output/f'fn_{name}.csv').open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    (output/'audit.json').write_text(report_text, encoding='utf-8')
