"""Seven-condition FN pilot with preserved evidence and deterministic paired seeds."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import shutil
import statistics

from . import scenarios
from .common import REPO, code_version, read_json, write_json
from .config import validate
from .run import run
from .fn_audit import audit_run, digest, table, table_path, write_bundle
from .fn_validation import replay_run

CONTROLLERS = ('hidrive', 'native_aeb')
CONTRASTS = (('B', 'A'), ('C', 'A'), ('D', 'C'), ('F', 'B'), ('E', 'D'), ('E', 'F'))
EVIDENCE = ('truth.csv', 'ego.csv', 'metrics.csv', 'observations.csv', 'perception_applied.tsv',
            'controller_input.csv', 'control.csv', 'native/perceptions.csv')


def conditions():
    spatial = dict(type='detection_spatial_v1', base_miss_rate=.1, range_start_m=20., angle_start_deg=5.,
                   range_slope_per_m=.0025, angle_slope_per_deg=.005, miss_mean_s=.5, sensor_period_s=.05,
                   recovery_range_decay_per_m=math.log(2)/10, recovery_angle_decay_per_deg=math.log(2)/10)
    fixed = dict(type='detection', miss_rate=.1, miss_mean_s=.5, sensor_period_s=.05,
                 lost_target='vanish', lost_target_motion='live', lost_target_distance='frozen_difference')
    iid = {key: value for key, value in spatial.items() if not key.startswith('recovery_') and key != 'miss_mean_s'}
    iid['type'] = 'detection_spatial_iid'
    return {
        'R': dict(spatial, base_miss_rate=0., range_slope_per_m=0., angle_slope_per_deg=0.,
                  recovery_range_decay_per_m=0., recovery_angle_decay_per_deg=0.),
        'A': dict(fixed, miss_model='iid'), 'B': dict(fixed, miss_model='markov'), 'C': iid,
        'D': dict(spatial, recovery_range_decay_per_m=0., recovery_angle_decay_per_deg=0.),
        'E': spatial, 'F': dict(spatial, range_slope_per_m=0., angle_slope_per_deg=0.)}


def effective_seed(scenario, replicate):
    text = f'tme180-fn-ablation-v1:{scenario}:{replicate}'.encode()
    return int.from_bytes(hashlib.sha256(text).digest()[:4], 'big') & 0x7fffffff


def default_plan(selected, repetitions=100):
    return dict(schema_version=1, name='fn_ablation_small', scenarios=list(selected),
                controllers=list(CONTROLLERS), repetitions=repetitions, dt_s=.01,
                seed_scheme='sha256-scenario-replicate-v1', conditions=conditions())


def jobs_for(plan):
    if plan.get('schema_version') != 1 or plan.get('seed_scheme') != 'sha256-scenario-replicate-v1':
        raise ValueError('Unsupported plan/seed scheme')
    if tuple(plan['controllers']) != CONTROLLERS or set(plan['conditions']) != set('RABCDEF'):
        raise ValueError('Require both supported controllers and exactly R,A,B,C,D,E,F')
    repetitions = plan['repetitions']
    if isinstance(repetitions, bool) or not isinstance(repetitions, int) or repetitions < 1:
        raise ValueError('repetitions must be a positive integer')
    selected = plan['scenarios']
    if len(set(selected)) != len(selected) or not selected:
        raise ValueError('Require unique, nonempty scenario list')
    seed_map = {(s, rep): effective_seed(s, rep) for s in selected for rep in range(repetitions)}
    if len(set(seed_map.values())) != len(seed_map):
        raise ValueError('Seed hash collision; use a new explicitly versioned seed scheme')
    jobs = []
    for scenario in selected:
        for controller in CONTROLLERS:
            for group, entry in plan['conditions'].items():
                for replicate in range(1 if group == 'R' else repetitions):
                    seed = 0 if group == 'R' else seed_map[(scenario, replicate)]
                    config = validate(dict(scenario=scenario, controller=controller, dt_s=plan['dt_s'],
                                           seed=seed, errors=[entry]))
                    jobs.append(dict(name=f'{scenario}__{controller}__{group}__rep{replicate:03d}',
                                     scenario=scenario, controller=controller, group=group,
                                     replicate=replicate, seed=seed, config=config))
    return jobs


def provenance(selected):
    # All hashed files are public Python or TASC scenario data, never opaque controllers.
    paths = list((REPO/'pipeline').rglob('*.py'))
    paths += [REPO/'pipeline/engine/PerceptionBridge.hpp']
    paths += list((REPO/'pipeline/native_src').glob('*.cpp'))+list((REPO/'pipeline/native_src').glob('*.hpp'))
    for scenario in selected:
        source = scenarios.get(scenario).source
        paths += [source, source.with_suffix('.xodr')]
    return {str(p.relative_to(REPO)): digest(p) for p in sorted(set(paths))}


def initialize(output, specification):
    output = Path(output).resolve()
    manifest = dict(specification=specification, public_input_sha256=provenance(specification['scenarios']))
    if output.exists():
        if not (output/'manifest.json').is_file() or read_json(output/'manifest.json') != manifest:
            raise ValueError('Existing output has a different plan or public inputs; choose a new directory')
    else:
        output.mkdir(parents=True)
        write_json(output/'manifest.json', manifest)
        write_json(output/'code_version.json', code_version())
    return output


def compress_evidence(folder):
    """Only for newly created runs owned by this batch; retain every audit input."""
    keep = {'config.json', 'summary.json', 'versions.json'}
    for relative in EVIDENCE:
        path = folder/relative
        if path.is_file():
            target = path.with_name(path.name+'.gz')
            with path.open('rb') as source, target.open('xb') as raw:
                with gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as destination:
                    shutil.copyfileobj(source, destination)
            path.unlink()
            keep.add(str(target.relative_to(folder)))
    # No runtime/build/controller files are in a pipeline run directory.
    for path in list(folder.iterdir()):
        if path.name == 'native':
            for child in list(path.iterdir()):
                if str(child.relative_to(folder)) not in keep:
                    shutil.rmtree(child) if child.is_dir() else child.unlink()
        elif path.name not in keep:
            shutil.rmtree(path) if path.is_dir() else path.unlink()


def compact_audit(folder):
    for path in folder.glob('*.csv'):
        with path.open('rb') as source, gzip.open(str(path)+'.gz', 'wb') as destination:
            shutil.copyfileobj(source, destination)
        path.unlink()


def write_csv(path, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with Path(path).open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def execute_job(job, output, preflight=False):
    folder = output/'runs'/job['name']
    receipt = output/'receipts'/f'{job["name"]}.json'
    if receipt.is_file():
        record = read_json(receipt)
        if read_json(folder/'config.json') != job['config']:
            raise ValueError(f'Saved configuration differs: {job["name"]}')
        # Check saved evidence before accepting a resumed result.
        for relative, checksum in record['evidence_sha256'].items():
            if digest(output/relative) != checksum:
                raise ValueError(f'Resumed evidence changed: {relative}')
        return record['row']
    if folder.exists():
        raise ValueError(f'Incomplete prior run preserved at {folder}; use a new output directory')
    folder.parent.mkdir(parents=True, exist_ok=True)
    summary = run(job['config'], folder, plots=False)
    initial_contact = bool(summary['collision'] and (summary.get('collision_details') or {}).get('time_s', math.inf) <= 1e-9)
    compress_evidence(folder)
    row = {key:job[key] for key in ('name','scenario','controller','group','replicate','seed')}
    row.update(category=job['scenario'].rsplit('_',1)[0], status=summary['status'],
               collision=bool(summary['collision']), initial_contact=initial_contact,
               end_time_s=summary['end_time_s'], first_brake_time_s=summary['first_brake_time_s'],
               first_trigger_time_s=summary['first_trigger_time_s'], minimum_gap_m=summary['minimum_gap_m'],
               minimum_ttc_s=summary['minimum_ttc_s'],
               impact_speed_kph=(summary.get('collision_details') or {}).get('ego_speed_kph'),
               warning_count=len(summary.get('esmini_error_lines', [])))
    hashes = {str((folder/name).relative_to(output)): digest(folder/name) for name in ('config.json','summary.json','versions.json')}
    if preflight and initial_contact:
        row.update(audit_status='not_applicable_initial_contact', eligible_frames=0,
                   angle_active_frames=0, range_active_frames=0)
    else:
        bundle = audit_run(folder)
        report = bundle['report']
        audit_folder = output/'audits'/job['name']
        write_bundle(bundle, audit_folder, forbidden=folder)
        compact_audit(audit_folder)
        if report['status'] != 'passed':
            raise ValueError(f'FN audit {report["status"]}: {job["name"]}; inspect {audit_folder}')
        stats = report['statistics']
        eligible = [r for r in bundle['frames'] if r['eligible']]
        bearing_known = all(r['sample_bearing_deg'] is not None for r in eligible)
        row.update(audit_status=report['status'], target_frames=stats['target_frames'],
                   eligible_frames=stats['eligible_target_frames'], injected_missed_frames=stats['injected_missed_frames'],
                   miss_fraction=stats['injected_miss_fraction'], internal_miss_fraction=stats['internal_miss_fraction'],
                   angle_active_frames=sum(abs(r['sample_bearing_deg'])>5 for r in eligible) if bearing_known else None,
                   range_active_frames=sum(r['sample_range_m']>20 for r in eligible),
                   max_bearing_deg=max((abs(r['sample_bearing_deg'] or 0) for r in eligible), default=None),
                   max_range_m=max((r['sample_range_m'] for r in eligible), default=None),
                   max_local_mean_s=stats['maximum_local_mean_s'],
                   max_observed_FN_s=stats['episodes']['eligible']['maximum_observed_duration_s'],
                   capped_frames=stats['eligible_probability_at_cap_frames'])
        for relative, checksum in report['input_sha256'].items():
            hashes[str((folder/relative).relative_to(output))] = checksum
        hashes[str((audit_folder/'audit.json').relative_to(output))] = digest(audit_folder/'audit.json')
        if not preflight and job['replicate']==0:
            replay = replay_run(folder)
            if replay['report']['status'] != 'passed' or not replay['report']['same_seed_flags_match']:
                raise ValueError(f'Same-seed replay failed: {job["name"]}')
            replay_path = audit_folder/'replay.json'
            write_json(replay_path, replay['report'])
            hashes[str(replay_path.relative_to(output))] = digest(replay_path)
            row['replay_checked'] = True
        else:
            row['replay_checked'] = False
    receipt.parent.mkdir(parents=True, exist_ok=True)
    write_json(receipt, dict(row=row, evidence_sha256=hashes))
    return row


def execute_jobs(jobs, output, workers, preflight=False):
    rows, failures = [], []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(execute_job, job, output, preflight): job for job in jobs}
        for i, future in enumerate(as_completed(futures), 1):
            job = futures[future]
            try:
                rows.append(future.result())
            except Exception as error:
                failures.append(dict(run=job['name'], error=str(error)))
            if i % max(1,len(jobs)//40) == 0 or i == len(jobs):
                print(f'{i}/{len(jobs)}; failed={len(failures)}', flush=True)
    rows.sort(key=lambda r:r['name'])
    write_csv(output/'results.csv', rows)
    write_json(output/'failures.json', failures)
    return rows, failures


def preflight(output, workers=4):
    selected = sorted(scenarios.all_scenarios())
    plan = default_plan(selected, 1)
    root = initialize(output, dict(mode='preflight', **plan))
    jobs = [j for j in jobs_for(plan) if j['group']=='R']
    rows, failures = execute_jobs(jobs, root, workers, preflight=True)
    write_json(root/'preflight.json', dict(expected_runs=len(jobs), completed=len(rows), failures=failures,
               initial_contacts=sum(r['initial_contact'] for r in rows), rows=rows))
    return 1 if failures else 0


def select_scenarios(preflight_folder, count=12):
    source = read_json(Path(preflight_folder)/'preflight.json')
    if source['failures']:
        raise ValueError('Resolve preflight failures before selection')
    by_case = defaultdict(dict)
    for row in source['rows']:
        by_case[row['scenario']][row['controller']] = row
    eligible = {key: pair for key,pair in by_case.items() if set(pair)==set(CONTROLLERS) and
                all(not r['initial_contact'] and r['audit_status']=='passed' and r['eligible_frames']>=40 for r in pair.values())}
    if len(eligible)<count:
        raise ValueError(f'Only {len(eligible)} scenes have >=40 eligible frames in both controllers')
    chosen, reasons = [], {}

    def add(key, reason):
        if key in eligible and key not in chosen and len(chosen)<count:
            chosen.append(key);reasons[key]=reason

    for key in ('rear_end_car_car_1549178','rear_end_car_car_1554254','rear_end_car_car_1554431'):
        add(key, 'continuity_with_previous_three_scenario_runs')
    def angle(key): return min(r['angle_active_frames'] for r in eligible[key].values())
    # Cover each available pair of baseline outcomes before FN treatment is observed.
    for outcome in ((False,False),(False,True),(True,False),(True,True)):
        candidates = [k for k,p in eligible.items() if tuple(p[c]['collision'] for c in CONTROLLERS)==outcome]
        if candidates and not any(k in chosen for k in candidates):
            add(sorted(candidates,key=lambda k:(-angle(k),k))[0],f'baseline_outcome_{outcome}')
    # TASC categories are scenario labels; do not infer detector object classes.
    for category in sorted({k.rsplit('_',1)[0] for k in eligible}):
        candidates = sorted((k for k in eligible if k.rsplit('_',1)[0]==category),key=lambda k:(-angle(k),k))
        desired = 4 if category=='rear_end_car_cyclist' else 1
        for key in candidates:
            if sum(k.rsplit('_',1)[0]==category for k in chosen)>=desired: break
            add(key, f'category_coverage_{category}')
    for key in sorted(eligible,key=lambda k:(-angle(k),k)):
        add(key,'joint_angle_exposure')
    detail = [dict(scenario=k, reason=reasons[k], controllers=eligible[k]) for k in chosen]
    selection = dict(criteria='>=40 eligible frames and no t=0 contact in both controllers; baseline strata, category and angle coverage',
                     candidate_count=len(eligible), selected=detail,
                     excluded=[dict(scenario=k, controllers=p) for k,p in by_case.items() if k not in eligible])
    return chosen, selection


def paired_interval(values, seed=20261124, resamples=2000):
    if not values:
        return None, None, None
    mean = statistics.mean(values)
    if min(values)==max(values): return mean,mean,mean
    rng = random.Random(seed)
    n=len(values)
    samples=sorted(sum(rng.choices(values,k=n))/n for _ in range(resamples))
    return mean,samples[int(.025*resamples)],samples[min(resamples-1,int(.975*resamples))]


def summarize(rows, root):
    cells=defaultdict(list)
    for row in rows: cells[(row['scenario'],row['controller'],row['group'])].append(row)
    summaries=[]
    for (scenario,controller,group), items in sorted(cells.items()):
        baseline=cells[(scenario,controller,'R')][0]
        total=sum(r['eligible_frames'] for r in items)
        summaries.append(dict(scenario=scenario,controller=controller,group=group,runs=len(items),
            collisions=sum(r['collision'] for r in items),collision_fraction=statistics.mean(r['collision'] for r in items),
            baseline_collision=baseline['collision'],pooled_eligible_frames=total,
            pooled_miss_fraction=sum(r['injected_missed_frames'] for r in items)/total if total else None,
            never_braked=sum(r['first_brake_time_s'] is None for r in items),
            mean_impact_speed_kph=statistics.mean([r['impact_speed_kph'] for r in items if r['impact_speed_kph'] is not None]) if any(r['impact_speed_kph'] is not None for r in items) else None,
            zero_eligible_runs=sum(r['eligible_frames']==0 for r in items)))
    contrasts=[]
    for scenario,controller in sorted({(r['scenario'],r['controller']) for r in rows}):
        for left,right in CONTRASTS+tuple((g,'R') for g in 'ABCDEF'):
            a={r['replicate']:r for r in cells[(scenario,controller,left)]}
            b={r['replicate']:r for r in cells[(scenario,controller,right)]}
            pairs=[(a[k],b[0] if right=='R' else b[k]) for k in sorted(a)]
            delta=[int(x['collision'])-int(y['collision']) for x,y in pairs]
            mean,lo,hi=paired_interval(delta)
            discordant=sum(value!=0 for value in delta)
            brakes=[x['first_brake_time_s']-y['first_brake_time_s'] for x,y in pairs if x['first_brake_time_s'] is not None and y['first_brake_time_s'] is not None]
            speeds=[x['impact_speed_kph']-y['impact_speed_kph'] for x,y in pairs if x['collision'] and y['collision']]
            contrasts.append(dict(scenario=scenario,controller=controller,contrast=f'{left}-{right}',pairs=len(pairs),
                collision_delta=mean,ci95_low=lo,ci95_high=hi,
                discordant_pairs=discordant, bootstrap_degenerate=min(delta)==max(delta),
                zero_discordance_upper_95=(1-.05**(1/len(delta))) if discordant==0 else None,
                left_only_collisions=sum(x['collision'] and not y['collision'] for x,y in pairs),
                right_only_collisions=sum(y['collision'] and not x['collision'] for x,y in pairs),
                jointly_braking_pairs=len(brakes),mean_brake_delay_s=statistics.mean(brakes) if brakes else None,
                joint_collision_pairs=len(speeds),mean_impact_delta_kph=statistics.mean(speeds) if speeds else None))
    write_csv(root/'scenario_summary.csv',summaries)
    write_csv(root/'paired_comparisons.csv',contrasts)
    overall=[]
    for controller in CONTROLLERS:
        for group in 'RABCDEF':
            entries=[r for r in summaries if r['controller']==controller and r['group']==group]
            total=sum(r['pooled_eligible_frames'] for r in entries)
            original=[r for r in rows if r['controller']==controller and r['group']==group]
            overall.append(dict(controller=controller,group=group,scenarios=len(entries),runs=len(original),
                collisions=sum(r['collision'] for r in original),
                equal_scenario_collision_fraction=statistics.mean(r['collision_fraction'] for r in entries),
                pooled_miss_fraction=sum(r['injected_missed_frames'] for r in original)/total if total else None,
                zero_eligible_runs=sum(r['eligible_frames']==0 for r in original)))
    write_csv(root/'overall_summary.csv',overall)


def verify_no_injection(plan, root):
    """Zero-probability gate must agree with truly disabled error injection."""
    checks=[]
    for job in jobs_for(plan):
        if job['group']!='R': continue
        folder=root/'no_injection'/job['name']
        config=validate(dict(job['config'],errors=[]))
        if not folder.exists():
            run(config,folder,plots=False)
            compress_evidence(folder)
        elif read_json(folder/'config.json')!=config:
            raise ValueError('No-injection reference configuration changed')
        reference=root/'runs'/job['name']
        fields=['ego.csv','truth.csv','metrics.csv']
        if job['controller']=='native_aeb': fields+=['controller_input.csv','control.csv','native/perceptions.csv']
        for name in fields:
            def content(base):
                p=table_path(base,name)
                return gzip.open(p,'rb').read() if p.suffix=='.gz' else p.read_bytes()
            checks.append(dict(scenario=job['scenario'],controller=job['controller'],artifact=name,
                               identical=content(folder)==content(reference)))
    write_json(root/'zero_gate_parity.json',checks)
    return all(c['identical'] for c in checks)


def run_pilot(plan_path, output, workers=8):
    plan=read_json(plan_path)
    jobs=jobs_for(plan)
    root=initialize(output,dict(mode='seven_condition_pilot',**plan))
    write_json(root/'plan.json',plan)
    write_csv(root/'seed_map.csv',[dict(scenario=s,replicate=r,seed=effective_seed(s,r))
        for s in plan['scenarios'] for r in range(plan['repetitions'])])
    print(f'{len(jobs)} runs, {len(plan["scenarios"])} scenarios, {plan["repetitions"]} paired repetitions',flush=True)
    rows,failures=execute_jobs(jobs,root,workers)
    if failures:
        write_json(root/'verification.json',dict(status='failed',expected_runs=len(jobs),completed=len(rows),failures=failures))
        return 1
    summarize(rows,root)
    parity=verify_no_injection(plan,root)
    expected={j['name'] for j in jobs};actual={r['name'] for r in rows}
    valid=expected==actual and len(actual)==len(rows) and parity and all(r['audit_status']=='passed' for r in rows)
    write_json(root/'verification.json',dict(status='passed' if valid else 'failed',expected_runs=len(jobs),completed=len(rows),
        exact_coverage=expected==actual,duplicate_runs=len(rows)-len(actual),audit_failures=0,simulation_failures=failures,
        replay_checks=sum(r['replay_checked'] for r in rows),zero_gate_matches_no_injection=parity,
        warning_runs=sum(r['warning_count']>0 for r in rows),zero_eligible_runs=sum(r['eligible_frames']==0 for r in rows),
        scope='Assumed-error sensitivity on a coverage-selected TASC pilot; not measured sensor risk.',
        inference='Per-scenario pointwise paired seed-bootstrap percentile intervals; overall rows describe these selected scenarios only. Degenerate bootstrap intervals are flagged, and zero-discordance pairs have a separate one-sided binomial upper bound.'))
    return 0 if valid else 1
