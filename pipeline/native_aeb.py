"""Native esmini 3.8.1 ReferenceDriver AEB, with the historical plant and Python perception.

The controller algorithm is supplied by the existing ABI-2 esmini library. This module
builds the public runner, transports observations and exports the standard pipeline tables.
"""
import csv
from datetime import datetime, timezone
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import traceback
from types import SimpleNamespace

from . import errors, results, scenarios
from .common import ENGINE, REPO, RUNTIME, code_version, read_json, sha256, write_json

CORE = REPO / 'experiments/esmini-perception/simulation/acc_cpp'
SOURCE = Path(__file__).with_name('native_src')
HOME = RUNTIME / 'native-aeb-engine'
BUILD = RUNTIME / 'native-aeb'
BINARY = BUILD / ('acc_sim.exe' if os.name == 'nt' else 'acc_sim')
INFO = BUILD / 'build_info.json'
COMMIT = '19d26b68f7f473de4e55046a794b5fd2f91c58c8'
CORE_SOURCES = ('esmini_adapter.cpp', 'esmini_acc.cpp', 'esmini_aeb.cpp', 'vehicle.cpp', 'perception.cpp', 'metrics.cpp')


def inputs():
    paths = [SOURCE / 'main.cpp', SOURCE / 'scenario.cpp', SOURCE / 'PythonPerception.hpp',
             CORE / 'third_party/pugixml/pugixml.cpp', CORE / 'third_party/pugixml/pugixml.hpp',
             CORE / 'third_party/pugixml/pugiconfig.hpp', *sorted((CORE / 'include').rglob('*.hpp')),
             CORE / 'include/native_acc_bridge.h', *(CORE / 'src' / name for name in CORE_SOURCES)]
    return {str(p.relative_to(REPO)): sha256(p) for p in paths}


def engine_library(home=HOME):
    suffix = '.dylib' if sys.platform == 'darwin' else '.so'
    return home / 'bin' / ('libesminiLib' + suffix)


def engine_manifest(home):
    manifest = read_json(home / 'accsim_bridge.json')
    if manifest.get('abi_version') != 2 or manifest.get('commit') != COMMIT or 'aeb' not in manifest.get('controllers', []):
        raise RuntimeError('Native AEB requires pinned esmini v3.8.1 with ACCSIM bridge ABI 2')
    for name in ('native_acc_bridge.cpp', 'native_aeb_bridge.cpp'):
        if manifest.get('bridge_sha256', {}).get(name) != sha256(CORE / 'src' / name):
            raise RuntimeError(f'Native library manifest does not match {name}; rebuild the ABI-2 distribution')
    return manifest


def build(engine_home=None):
    if os.name == 'nt':
        raise RuntimeError('This native runner build wrapper currently supports macOS/Linux C++ compilers only')
    source_home = Path(engine_home).resolve() if engine_home else HOME
    manifest = engine_manifest(source_home)
    if source_home != HOME:
        HOME.mkdir(parents=True, exist_ok=True)
        for relative in ('accsim_bridge.json', 'version.txt', 'EnvironmentSimulator/Libraries/esminiLib/esminiLib.hpp',
                         str(engine_library(source_home).relative_to(source_home))):
            destination = HOME / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_home / relative, destination)
    compiler = shutil.which('c++')
    if compiler is None:
        raise RuntimeError('A C++17 compiler is required to build native AEB')
    BUILD.mkdir(parents=True, exist_ok=True)
    INFO.unlink(missing_ok=True)
    sources = [SOURCE / 'main.cpp', SOURCE / 'scenario.cpp', *(CORE / 'src' / name for name in CORE_SOURCES),
               CORE / 'third_party/pugixml/pugixml.cpp']
    command = [compiler, '-std=c++17', '-O2', '-Dpugi=accsim_xml', '-I', CORE / 'include',
               '-I', CORE / 'third_party/pugixml', '-I', HOME / 'EnvironmentSimulator/Libraries/esminiLib',
               *sources, engine_library(), '-Wl,-rpath,' + str(HOME / 'bin'), '-o', BINARY]
    print('Compiling the public native AEB runner...', flush=True)
    # Only these public sources are compiler inputs. No HiDrive source or object file is involved.
    log_path = BUILD / 'build-public.log'
    with log_path.open('w') as log:
        status = subprocess.run(list(map(str, command)), stdout=log, stderr=subprocess.STDOUT).returncode
    if status:
        raise RuntimeError(f'Native runner compilation failed; see {log_path}')
    write_json(INFO, dict(inputs=inputs(), engine_manifest=manifest, library_sha256=sha256(engine_library()),
                          binary_sha256=sha256(BINARY)))
    print(f'Ready: {BINARY}', flush=True)


def check_build():
    if not INFO.is_file() or not BINARY.is_file():
        raise RuntimeError('Native AEB is not built. Run: python -m pipeline setup-native-aeb --engine-home <ABI-2 distribution>')
    info = read_json(INFO)
    if info['inputs'] != inputs() or info['library_sha256'] != sha256(engine_library()) or info['binary_sha256'] != sha256(BINARY):
        raise RuntimeError('Native AEB inputs changed. Run: python -m pipeline setup-native-aeb')
    engine_manifest(HOME)
    return info


def sensor_period(c):
    periods = {entry['sensor_period_s'] for entry in c['errors'] if 'sensor_period_s' in entry}
    if len(periods) > 1:
        raise ValueError('native_aeb requires the same sensor_period_s for all frame-based plugins')
    period = next(iter(periods), 0.05)
    if abs(period / c['dt_s'] - round(period / c['dt_s'])) > 1e-9:
        raise ValueError('native_aeb sensor period (default 0.05 s) must be a whole number of dt_s steps')
    return period


def rows(path):
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def num(value):
    return results.number(value)


def export_tables(out, case, native):
    """Export canonical tables without changing native controller/plant/metric calculations."""
    world = rows(native / 'truth.csv')
    control = {round(float(r['time_s']), 8): r for r in rows(native / 'control.csv')}
    perception = {}
    for row in rows(native / 'controller_input.csv'):
        frame = perception.setdefault(round(float(row['time_s']), 8), {})
        if row['track_id']:
            frame[int(row['track_id'])] = row
    names = {item['id']: item['name'] for item in case.objects}
    frames = {}
    for row in world:
        frames.setdefault(round(float(row['time_s']), 8), []).append(row)
    contacts = {}
    for row in rows(native / 'truth_contacts.csv'):
        contacts.setdefault(round(float(row['time_s']), 8), []).append(int(row['object_id']))
    residuals, invalid, brake_range, stop_time = [], 0, None, None
    first_brake = read_json(native / 'summary.json')['first_deceleration_s']
    with results.Tables(out) as writers:
        for t, objects in frames.items():
            ego = next(r for r in objects if r['role'] == 'ego')
            def centre(row):
                h = float(row['h_rad']);cx,cy = float(row['center_x_m']),float(row['center_y_m'])
                return float(row['x_m'])+math.cos(h)*cx-math.sin(h)*cy, float(row['y_m'])+math.sin(h)*cx+math.cos(h)*cy
            ex,ey = centre(ego)
            distances = []
            for row in objects:
                ident = int(row['object_id'])
                writers['truth'].writerow(dict(zip(results.TRUTH_FIELDS, [t,ident,names[ident],
                    *[row[k] for k in ('x_m','y_m','z_m','h_rad')], 0.0, row['speed_mps'],row['vx_mps'],row['vy_mps'],
                    *[row[k] for k in ('length_m','width_m','height_m','center_x_m','center_y_m','center_z_m')]])))
                if row['role'] == 'ego':
                    continue
                tx,ty = centre(row);distance = math.hypot(tx-ex,ty-ey);distances.append(distance)
                obs = perception.get(t, {}).get(ident)
                observed = math.hypot(float(obs['x_m'])-ex,float(obs['y_m'])-ey) if obs else None
                valid = bool(obs) if t in perception else None
                residual = observed-distance if obs else None
                angle = math.atan2(ty-ey,tx-ex)-float(ego['h_rad'])
                writers['observations'].writerow(dict(time_s=t,object_id=ident,object_name=names[ident],
                    observation_valid=valid,true_range_m=distance,observed_range_m=observed,raw_observed_range_m=observed,
                    actual_range_error_m=residual,bearing_deg=math.degrees(math.atan2(math.sin(angle),math.cos(angle))),
                    observed_center_x_m=obs['x_m'] if obs else None,observed_center_y_m=obs['y_m'] if obs else None))
                if valid is False: invalid += 1
                if residual is not None: residuals.append(residual)
            if first_brake is not None and abs(t-first_brake)<1e-8:
                brake_range = min(distances, default=None)
            command = control.get(t, {})
            active = command.get('aeb_active') == '1'
            if first_brake is not None and t >= first_brake and float(ego['speed_mps']) <= 1e-6 and stop_time is None:
                stop_time = t
            writers['ego'].writerow(dict(time_s=t,x_m=ego['x_m'],y_m=ego['y_m'],heading_rad=ego['h_rad'],
                speed_mps=ego['speed_mps'],speed_kph=float(ego['speed_mps'])*3.6,
                command_accel_mps2=command.get('requested_acceleration_mps2'),brake_active=active,
                collision_ids=';'.join(map(str, contacts.get(t, []))),
                controller_state='collision' if t in contacts else 'braking' if active else 'monitoring'))
        for row in rows(native / 'metrics.csv'):
            writers['metrics'].writerow({key: row[key] for key in results.METRIC_FIELDS})
    return dict(invalid_range_observations=invalid,observed_error_samples=len(residuals),
                observed_range_rmse_m=math.sqrt(sum(x*x for x in residuals)/len(residuals)) if residuals else None,
                true_center_range_at_brake_m=brake_range,samples=len(frames),stop_time_s=stop_time)


def run(c, out, *, plots=True):
    from .run import talk
    out = Path(out).resolve();out.mkdir(parents=True, exist_ok=False)
    write_json(out / 'config.json', c)
    summary = dict(status='running', run_id=out.name, config=c, collision=None,
                   created_utc=datetime.now(timezone.utc).isoformat())
    write_json(out / 'summary.json', summary)
    chain = None
    try:
        info = check_build();period = sensor_period(c);case = scenarios.get(c['scenario'])
        duration = round(c['duration_s']-c['dt_s'],8)
        native = out / 'native';native.mkdir()
        alias = SimpleNamespace(ego=f"entity_{case.objects[0]['id']}",
            objects=[{'id':o['id'],'name':f"entity_{o['id']}"} for o in case.objects],
            targets=[{'id':o['id'],'name':f"entity_{o['id']}"} for o in case.targets])
        chain = errors.Chain(c, alias, out / 'perception_applied.tsv')
        command = [BINARY,'--controller','aeb','--scenario',case.source,'--esmini-home',ENGINE,
                   '--output-dir',native,'--dt',str(c['dt_s']),'--sensor-period',str(period),'--duration',str(duration),
                   '--seed',str(c['seed']),'--dropout-p','0','--aeb-ttc','1.5','--aeb-deceleration','8.3385']
        # A child-local environment flag; no process-global os.environ changes during grid runs.
        command = [sys.executable, '-c', 'import os,sys; os.environ["TME180_NATIVE_PYTHON"]="1"; os.execv(sys.argv[1],sys.argv[1:])',
                   *map(str,command)]
        with (out / 'native_console.log').open('w') as log:
            code = talk(command, out, log, chain)
        chain.close()
        if code:
            raise RuntimeError(f'Native AEB exited with code {code}; see native_console.log')
        result = read_json(native / 'summary.json')
        if not result.get('complete'):
            raise RuntimeError('Native AEB run is incomplete')
        diagnostics = export_tables(out, case, native)
        warnings = list(dict.fromkeys(line for line in (native / 'run.log').read_text(errors='replace').splitlines() if '[error]' in line))
        hit = result['collision']
        details = dict(time_s=result['first_collision_s'],ego_speed_mps=result['collision_ego_speed_mps'],
                       ego_speed_kph=result['collision_ego_speed_mps']*3.6,
                       relative_speed_kph=result['collision_relative_speed_mps']*3.6,
                       object_ids=sorted({int(r['object_id']) for r in rows(native/'truth_contacts.csv')})) if hit else None
        summary.update(diagnostics, status='completed_with_warnings' if warnings else 'completed', collision=hit,
            collision_details=details,first_trigger_time_s=result['first_aeb_s'],first_brake_time_s=result['first_deceleration_s'],
            minimum_gap_m=result['minimum_gap_m'],minimum_ttc_s=result['minimum_ttc_s'],
            minimum_acceleration_mps2=result['minimum_acceleration_mps2'],minimum_center_range_m=result['minimum_distance_m'],
            final_speed_kph=result['ego_final_speed_mps']*3.6,end_time_s=result['duration_s'],end_reason=result['end_reason'],
            error_plugins=chain.describe(),esmini_error_lines=warnings,
            controller_properties={'aebTTC':1.5,'aebDeceleration':8.3385,'brake_ramp_s':0.6},
            native_summary=result,controller='esmini ALKS_R157SM ReferenceDriver AEB component')
        write_json(out / 'summary.json', summary)
        write_json(out / 'versions.json', dict(code=code_version(),engine='esmini v3.8.1 native AEB ABI 2',
                    native_build=info,python=sys.version,sensor_period_s=period,
                    perception_sha256={str(p.relative_to(REPO)):sha256(p) for p in sorted((REPO/'pipeline/errors').glob('*.py'))}))
        native_config = read_json(native / 'run_config.json')
        native_config.update(dropout_model='python_plugin_chain',dropout_probability=None,markov_alpha=None,markov_beta=None,
            python_errors=c['errors'],perception_scope='ideal sensor -> Python errors -> real survivors plus FP -> cached controller input')
        write_json(native / 'run_config.json', native_config)
        shutil.copyfile(native / 'sim.dat', out / 'replay.dat')
        shutil.copytree(native / 'generated', out / 'generated')
        for filename in ('controller_input.csv', 'control.csv'):
            shutil.copyfile(native / filename, out / filename)
        if plots:
            from .plots import make_plots
            make_plots(out)
        return summary
    except Exception as error:
        summary.update(status='failed',error=str(error));write_json(out / 'summary.json',summary)
        (out / 'error.log').write_text(traceback.format_exc())
        raise RuntimeError(f'{error} (run folder: {out})') from error
    finally:
        if chain:
            chain.close()
