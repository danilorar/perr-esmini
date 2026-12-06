"""Independently verify a saved FN pilot without importing or rerunning its producer."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import statistics


REPO = Path(__file__).resolve().parents[1]
CONTRASTS = ('B-A', 'C-A', 'D-C', 'F-B', 'E-D', 'E-F') + tuple(g+'-R' for g in 'ABCDEF')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_text())


def rows(path):
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def safe_path(root, relative):
    """Reject path escapes and opaque controller/build files before reading anything."""
    path = root / relative
    require(not Path(relative).is_absolute() and '..' not in Path(relative).parts, 'Unsafe path')
    require(path.resolve().is_relative_to(root.resolve()), 'Path escapes root')
    require('ControllerHiDrive' not in path.name and path.name != 'build.log'
            and 'esmini-3.8.1' not in path.parts and path.suffix not in ('.o', '.obj'), 'Opaque path')
    return path


def same_fields(actual, expected, label):
    for key, value in expected.items():
        got = actual.get(key)
        if isinstance(value, bool) or value is None or isinstance(value, str):
            valid = got == ('' if value is None else str(value))
        else:
            valid = got not in (None, '') and math.isclose(float(got), value, rel_tol=1e-12, abs_tol=1e-12)
        require(valid, f'{label}: {key}: {got!r} != {value!r}')


def unique_index(items, keys):
    index = {tuple(row[k] for k in keys): row for row in items}
    require(len(index) == len(items), f'Duplicate rows: {keys}')
    return index


def verify(root, workers=8):
    root = root.resolve()
    plan = read_json(root/'plan.json')
    manifest = read_json(root/'manifest.json')
    require(manifest['specification'] == dict(mode='seven_condition_pilot', **plan), 'Manifest plan mismatch')
    require(plan['seed_scheme'] == 'sha256-scenario-replicate-v1', 'Unsupported seed scheme')
    require(plan['controllers'] == ['hidrive', 'native_aeb'] and set(plan['conditions']) == set('RABCDEF'), 'Wrong groups/controllers')
    public = manifest['public_input_sha256']
    for relative, checksum in public.items():
        path = safe_path(REPO, relative)
        require(relative.startswith('pipeline/') and path.suffix in ('.py', '.cpp', '.hpp', '.xosc', '.xodr'), 'Unexpected public input')
        require(sha(path) == checksum, f'Public input changed: {relative}')

    expected, seed_rows = {}, []
    for scenario in plan['scenarios']:
        for replicate in range(plan['repetitions']):
            seed = int(hashlib.sha256(f'tme180-fn-ablation-v1:{scenario}:{replicate}'.encode()).hexdigest()[:8], 16) % 2**31
            seed_rows.append(dict(scenario=scenario, replicate=replicate, seed=seed))
            for controller in plan['controllers']:
                for group in 'RABCDEF':
                    if group == 'R' and replicate:
                        continue
                    name = f'{scenario}__{controller}__{group}__rep{replicate:03d}'
                    require(name not in expected, f'Duplicate plan run: {name}')
                    expected[name] = dict(scenario=scenario, controller=controller, group=group,
                                          replicate=replicate, seed=0 if group == 'R' else seed)
    require(len({r['seed'] for r in seed_rows}) == len(seed_rows), 'Seed collision')
    seed_table = unique_index(rows(root/'seed_map.csv'), ('scenario', 'replicate'))
    require(len(seed_table) == len(seed_rows), 'Seed count mismatch')
    for item in seed_rows:
        same_fields(seed_table[(item['scenario'], str(item['replicate']))], item, 'seed_map')
    raw = rows(root/'results.csv')
    index = unique_index(raw, ('name',))
    require({key[0] for key in index} == set(expected), 'Results coverage mismatch')
    require({p.stem for p in (root/'receipts').glob('*.json')} == set(expected), 'Receipt coverage mismatch')
    require({p.name for p in (root/'runs').iterdir() if p.is_dir()} == set(expected), 'Run directory coverage mismatch')

    def check_run(name):
        record = read_json(root/'receipts'/f'{name}.json')
        row, hashes = record['row'], record['evidence_sha256']
        same_fields(index[(name,)], row, name)
        require(all(row[k] == v for k, v in expected[name].items()), f'Run identity mismatch: {name}')
        require(row['status'] in ('completed', 'completed_with_warnings') and row['audit_status'] == 'passed', f'Failed run: {name}')
        run_dir, audit_dir = root/'runs'/name, root/'audits'/name
        config, summary = read_json(run_dir/'config.json'), read_json(run_dir/'summary.json')
        require(all(config[k] == row[k] for k in ('scenario', 'controller', 'seed')), f'Config identity: {name}')
        require(config['dt_s'] == plan['dt_s'] and config['errors'] == [plan['conditions'][row['group']]], f'Config condition: {name}')
        for field in ('status', 'collision', 'end_time_s', 'first_brake_time_s', 'first_trigger_time_s', 'minimum_gap_m', 'minimum_ttc_s'):
            require(row[field] == summary[field], f'Summary field: {name}: {field}')
        require(row['impact_speed_kph'] == (summary.get('collision_details') or {}).get('ego_speed_kph'), f'Impact speed: {name}')
        require(row['warning_count'] == len(summary.get('esmini_error_lines', [])), f'Warning count: {name}')
        audit = read_json(audit_dir/'audit.json')
        require(audit['status'] == 'passed' and not audit['issues'], f'Audit failed: {name}')
        require(all(audit[k] == row[k] for k in ('scenario', 'controller', 'seed')), f'Audit identity: {name}')
        for key, source in (('target_frames', 'target_frames'), ('eligible_frames', 'eligible_target_frames'),
                            ('injected_missed_frames', 'injected_missed_frames'), ('miss_fraction', 'injected_miss_fraction')):
            require(row[key] == audit['statistics'][source], f'Audit statistic: {name}: {key}')
        required = {f'runs/{name}/{p}' for p in ('config.json', 'summary.json', 'versions.json')}
        required.add(f'audits/{name}/audit.json')
        for relative, checksum in audit['input_sha256'].items():
            key = f'runs/{name}/{relative}'
            require(hashes.get(key) == checksum, f'Audit input receipt mismatch: {key}')
            required.add(key)
        require(row['replay_checked'] == (row['replicate'] == 0), f'Replay coverage: {name}')
        if row['replay_checked']:
            replay = read_json(audit_dir/'replay.json')
            require(replay['status'] == 'passed' and replay['same_seed_flags_match'] and replay['differing_frames'] == 0, f'Replay failed: {name}')
            required.add(f'audits/{name}/replay.json')
        require(set(hashes) == required, f'Evidence inventory: {name}')
        for relative, checksum in hashes.items():
            require(sha(safe_path(root, relative)) == checksum, f'Evidence changed: {relative}')
        return row, len(hashes)

    verified, hash_count = [], 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i, (row, count) in enumerate(pool.map(check_run, sorted(expected)), 1):
            verified.append(row)
            hash_count += count
            if i % 1000 == 0 or i == len(expected):
                print(f'Evidence checked: {i}/{len(expected)}', flush=True)

    cells = defaultdict(list)
    for row in verified:
        cells[(row['scenario'], row['controller'], row['group'])].append(row)
    scenarios = unique_index(rows(root/'scenario_summary.csv'), ('scenario', 'controller', 'group'))
    require(set(scenarios) == set(cells), 'Scenario summary coverage')
    for key, items in cells.items():
        eligible = sum(r['eligible_frames'] for r in items)
        impacts = [r['impact_speed_kph'] for r in items if r['impact_speed_kph'] is not None]
        same_fields(scenarios[key], dict(runs=len(items), collisions=sum(r['collision'] for r in items),
            collision_fraction=sum(r['collision'] for r in items)/len(items),
            baseline_collision=cells[(key[0], key[1], 'R')][0]['collision'], pooled_eligible_frames=eligible,
            pooled_miss_fraction=sum(r['injected_missed_frames'] for r in items)/eligible if eligible else None,
            never_braked=sum(r['first_brake_time_s'] is None for r in items),
            mean_impact_speed_kph=statistics.mean(impacts) if impacts else None,
            zero_eligible_runs=sum(r['eligible_frames'] == 0 for r in items)), str(key))
    overall = unique_index(rows(root/'overall_summary.csv'), ('controller', 'group'))
    require(set(overall) == {(c, g) for c in plan['controllers'] for g in 'RABCDEF'}, 'Overall coverage')
    for (controller, group), summary in overall.items():
        items = [r for r in verified if r['controller'] == controller and r['group'] == group]
        eligible = sum(r['eligible_frames'] for r in items)
        same_fields(summary, dict(scenarios=len(plan['scenarios']), runs=len(items), collisions=sum(r['collision'] for r in items),
            equal_scenario_collision_fraction=statistics.mean(float(scenarios[(s, controller, group)]['collision_fraction']) for s in plan['scenarios']),
            pooled_miss_fraction=sum(r['injected_missed_frames'] for r in items)/eligible if eligible else None,
            zero_eligible_runs=sum(r['eligible_frames'] == 0 for r in items)), str((controller, group)))

    comparisons = unique_index(rows(root/'paired_comparisons.csv'), ('scenario', 'controller', 'contrast'))
    require(set(comparisons) == {(s, c, contrast) for s in plan['scenarios'] for c in plan['controllers'] for contrast in CONTRASTS}, 'Paired coverage')
    for (scenario, controller, contrast), summary in comparisons.items():
        left, right = contrast.split('-')
        a = {r['replicate']: r for r in cells[(scenario, controller, left)]}
        b = {r['replicate']: r for r in cells[(scenario, controller, right)]}
        pairs = [(a[k], b[0 if right == 'R' else k]) for k in sorted(a)]
        delta = [int(x['collision'])-int(y['collision']) for x, y in pairs]
        discordant = sum(d != 0 for d in delta)
        brakes = [x['first_brake_time_s']-y['first_brake_time_s'] for x, y in pairs if x['first_brake_time_s'] is not None and y['first_brake_time_s'] is not None]
        speeds = [x['impact_speed_kph']-y['impact_speed_kph'] for x, y in pairs if x['collision'] and y['collision']]
        if min(delta) == max(delta):
            lo = hi = delta[0]
        else:
            rng = random.Random(20261124)
            sampled = sorted(sum(rng.choices(delta, k=len(delta)))/len(delta) for _ in range(2000))
            lo, hi = sampled[50], sampled[1950]
        same_fields(summary, dict(pairs=len(pairs), collision_delta=statistics.mean(delta), ci95_low=lo, ci95_high=hi,
            discordant_pairs=discordant, bootstrap_degenerate=min(delta) == max(delta),
            zero_discordance_upper_95=1-.05**(1/len(delta)) if not discordant else None,
            left_only_collisions=sum(d == 1 for d in delta), right_only_collisions=sum(d == -1 for d in delta),
            jointly_braking_pairs=len(brakes), mean_brake_delay_s=statistics.mean(brakes) if brakes else None,
            joint_collision_pairs=len(speeds), mean_impact_delta_kph=statistics.mean(speeds) if speeds else None), str((scenario, controller, contrast)))

    parity = read_json(root/'zero_gate_parity.json')
    parity_keys = set()
    for name, item in expected.items():
        if item['group'] != 'R':
            continue
        artifacts = ['ego.csv', 'truth.csv', 'metrics.csv']
        if item['controller'] == 'native_aeb':
            artifacts += ['controller_input.csv', 'control.csv', 'native/perceptions.csv']
        reference_config = read_json(root/'no_injection'/name/'config.json')
        require(reference_config == dict(read_json(root/'runs'/name/'config.json'), errors=[]), f'No-injection config: {name}')
        for artifact in artifacts:
            parity_keys.add((item['scenario'], item['controller'], artifact))
            with gzip.open(root/'runs'/name/(artifact+'.gz'), 'rb') as a, gzip.open(root/'no_injection'/name/(artifact+'.gz'), 'rb') as b:
                require(a.read() == b.read(), f'No-injection mismatch: {name}: {artifact}')
    require(set(unique_index(parity, ('scenario', 'controller', 'artifact'))) == parity_keys and all(p['identical'] for p in parity), 'Parity table mismatch')
    require(read_json(root/'failures.json') == [], 'Recorded execution failures')
    original = read_json(root/'verification.json')
    require(original['status'] == 'passed' and original['expected_runs'] == original['completed'] == len(expected), 'Original verification mismatch')
    return dict(status='passed', runs=len(verified), public_inputs_checked=len(public), evidence_hashes_checked=hash_count,
        seed_map_rows=len(seed_rows), scenario_summary_rows=len(scenarios), overall_summary_rows=len(overall),
        paired_comparison_rows=len(comparisons), paired_intervals_recomputed=True,
        replay_reports_checked=sum(r['replay_checked'] for r in verified),
        zero_gate_artifacts_compared=len(parity_keys), warning_runs=sum(r['warning_count'] > 0 for r in verified),
        limitations='Verifies saved evidence integrity and independently recomputes summaries; does not rerun every FN audit or establish physical sensor realism.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('batch', type=Path)
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    try:
        report = verify(args.batch, args.workers)
    except (ValueError, KeyError, OSError, TypeError) as error:
        report = dict(status='failed', error=str(error))
    report.update(verified_at_utc=datetime.now(timezone.utc).isoformat(), verifier_sha256=sha(Path(__file__)))
    (args.batch/'independent_verification.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))
    return 0 if report['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
