"""Error plugins. Every module in this folder with SETTINGS and a class Error is one plugin.

A configuration lists the plugins to use, in the order they run:

    "errors": [{"type": "size", "scale": 1.1}, {"type": "detection", "miss_rate": 0.1}]

"type" is the module name, "name" is needed only when a type appears twice, the rest are settings.
To write a plugin, copy template.py. A plugin module has:

    SETTINGS = {...}            default of every setting; a configuration may only set these
    RANGES = {...}              optional: (low, high) of number settings
    CHOICES = {...}             optional: allowed values of text settings
    LOG = (...)                 optional: values the plugin writes to target['log'] (perception_applied.tsv)
    def check(settings, run)    optional: further checks; raise ValueError
    class Error:
        def __init__(self, settings, run)           once per run
        def perceive(self, step, t, ego, targets)   before every controller step; change targets in place
        def describe(self)                          optional: saved in summary.json

run has seed, dt_s, steps, duration_s, scenario, ego (name), targets ([{'id', 'name'}]) and label.
A target is a dict:
    read only   id, name, true_range, true (x, y, z, heading, speed, vx, vy, vz, ax, ay, az, length, width, height)
    change      range        centre-to-centre distance; the target moves along the line of sight
                x, y         centre of its box; when changed, they win over range
                heading, speed, vx, vy, vz, ax, ay, az, length, width
                bearing_error  radians, left positive: turns the target about the ego at the range it ends up with, so
                             plugins that run later may still change range; ignored when x, y were changed
                seen         False: the controller does not see the target this step
                log          values for perception_applied.tsv, under the names in LOG
    shared      class_correct (identification sets it, size reads it), predicted (set by detection)
ego has id, name and the same fields as true; it is read only. A negative range hides the target.
The controller sees the result for one step; esmini puts the true state back right after it.

An object generator declares GENERATES_OBJECTS = True and implements generate(step, t, ego)
instead of perceive(). It returns (complete observations, optional frame diagnostic).
For v1, at most one generator is allowed, last in the list: truth-relative plugins never
receive synthetic objects without a true state. FP metadata stays in separate evaluator logs.
"""
import csv
import hashlib
import importlib
import math
from pathlib import Path
import pkgutil
from types import SimpleNamespace

FOLDER = Path(__file__).resolve().parent
STATE = ('x', 'y', 'z', 'heading', 'speed', 'vx', 'vy', 'vz', 'ax', 'ay', 'az', 'length', 'width', 'height')
MOTION = ('speed', 'vx', 'vy', 'vz', 'ax', 'ay', 'az')
PREFIX = b'@@PB'
# Error samples run this long past the scenario end, so a run can never run out of them.
MARGIN_S = 2.0
LOG_FIELDS = ['time_s', 'object_name', 'true_range_m', 'raw_range_m', 'valid', 'observed_center_x_m',
              'observed_center_y_m', 'class_correct', 'predicted']
SEEN, POSITION, HEADING, MOVING, SIZE = 1, 2, 4, 8, 16


def all_plugins():
    found = {}
    for info in pkgutil.iter_modules([str(FOLDER)]):
        if not info.name.startswith('_'):
            module = importlib.import_module(f'{__name__}.{info.name}')
            if hasattr(module, 'Error') and hasattr(module, 'SETTINGS'):
                found[info.name] = module
    return dict(sorted(found.items()))


def plugin_seed(c):
    """Seed the plugins draw from: the configured seed mixed with the scenario name, or the configured seed itself
    with seed_scope "shared" (every scenario then gets the same samples)."""
    if c.get('seed_scope', 'scenario') == 'shared':
        return c['seed']
    digest = hashlib.sha256(f'{c["seed"]}:{c["scenario"]}'.encode('utf-8')).digest()
    return int.from_bytes(digest[:4], 'big') >> 1


def label(entry):
    return entry.get('name') or entry['type']


def check_setting(where, key, value, default, module):
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ValueError(f'{where}.{key}: must be true or false')
        return value
    if isinstance(default, (int, float)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f'{where}.{key}: must be a number')
        low, high = getattr(module, 'RANGES', {}).get(key, (-math.inf, math.inf))
        if not low <= value <= high:
            raise ValueError(f'{where}.{key}: must be between {low} and {high}')
        return float(value) if isinstance(default, float) else value
    choices = getattr(module, 'CHOICES', {}).get(key)
    if choices and value not in choices:
        raise ValueError(f'{where}.{key}: must be one of {", ".join(choices)}')
    return value


def validate(entries, c):
    """Complete and check the "errors" list of configuration c."""
    if not isinstance(entries, list):
        raise ValueError('"errors" must be a list, such as [{"type": "size", "scale": 1.1}].')
    plugins = all_plugins()
    checked, labels = [], set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or entry.get('type') not in plugins:
            raise ValueError(f'errors[{index}]: needs a "type" out of {", ".join(plugins)}')
        if 'name' in entry and not (isinstance(entry['name'], str) and entry['name'] and '.' not in entry['name']):
            raise ValueError(f'errors[{index}]: "name" must be a short text without dots')
        where = f'errors.{label(entry)}'
        if label(entry) in labels:
            raise ValueError(f'{where}: used twice; give each a different "name"')
        labels.add(label(entry))
        module = plugins[entry['type']]
        if getattr(module, 'GENERATES_OBJECTS', False) and index != len(entries) - 1:
            raise ValueError(f'{where}: an object generator must be last; only one is supported')
        raw = {key: value for key, value in entry.items() if key not in ('type', 'name')}
        extra = set(raw) - set(module.SETTINGS)
        if extra:
            raise ValueError(f'{where}: unknown settings {", ".join(sorted(extra))}; '
                             f'known: {", ".join(module.SETTINGS) or "none"}')
        settings = {key: check_setting(where, key, raw.get(key, default), default, module)
                    for key, default in module.SETTINGS.items()}
        if hasattr(module, 'check'):
            try:
                module.check(settings, SimpleNamespace(seed=plugin_seed(c), dt_s=c['dt_s'], controller=c['controller']))
            except ValueError as error:
                raise ValueError(f'{where}: {error}') from None
        checked.append({'type': entry['type'], **({'name': entry['name']} if 'name' in entry else {}), **settings})
    return checked


class Chain:
    """The plugins of one run. Answers the bridge in esmini (engine/PerceptionBridge.hpp) once per controller step."""

    def __init__(self, c, scenario, log_path):
        plugins = all_plugins()
        self.dt = c['dt_s']
        self.steps = round((c['duration_s'] + MARGIN_S) / c['dt_s']) + 1
        self.ids = {item['name']: item['id'] for item in scenario.objects}
        self.plugins, self.generators, self.columns = [], [], []
        for entry in c['errors']:
            module = plugins[entry['type']]
            run = SimpleNamespace(seed=plugin_seed(c), dt_s=c['dt_s'], steps=self.steps, duration_s=c['duration_s'],
                                  scenario=c['scenario'], ego=scenario.ego, targets=scenario.targets, label=label(entry))
            settings = {key: value for key, value in entry.items() if key not in ('type', 'name')}
            destination = self.generators if getattr(module, 'GENERATES_OBJECTS', False) else self.plugins
            destination.append((label(entry), module.Error(settings, run)))
            self.columns += [f'{label(entry)}.{name}' for name in getattr(module, 'LOG', ())]
        self.log = Path(log_path).open('w', encoding='utf-8', newline='')
        self.writer = csv.writer(self.log, delimiter='\t', lineterminator='\n')
        self.writer.writerow(LOG_FIELDS + self.columns)
        self.fp_files = []
        if self.generators:
            from .false_positive import FRAME_FIELDS, OBSERVATION_FIELDS
            for suffix, fields in (('frames', FRAME_FIELDS), ('observations', OBSERVATION_FIELDS)):
                stream = Path(log_path).with_name(f'false_positive_{suffix}.tsv').open('w', encoding='utf-8', newline='')
                self.fp_files.append(stream)
                writer = csv.DictWriter(stream, fieldnames=fields, delimiter='\t', lineterminator='\n')
                writer.writeheader()
                setattr(self, f'fp_{suffix}', writer)

    def describe(self):
        return [{'plugin': name, **(plugin.describe() if hasattr(plugin, 'describe') else {})}
                for name, plugin in self.plugins + self.generators]

    def close(self):
        self.log.close()
        for stream in self.fp_files:
            stream.close()

    def answer(self, line):
        """One request line from esmini in, one reply line out."""
        cells = line.rstrip(b'\r\n').split(b'\t')
        t = float.fromhex(cells[2].decode('ascii'))
        objects = []
        for index in range(int(cells[3])):
            start = 4 + index * 16
            values = [float.fromhex(cell.decode('ascii')) for cell in cells[start + 1:start + 16]]
            objects.append((cells[start].decode('utf-8'), values))
        if len(cells) != 4 + 16 * len(objects):
            raise RuntimeError(f'Malformed message from esmini at t={t}')
        ego_name, ego_values = objects[0]
        ego = {'id': self.ids.get(ego_name), 'name': ego_name, **dict(zip(STATE, ego_values))}
        targets = []
        for name, values in objects[1:]:
            true = dict(zip(STATE, values))
            targets.append({'id': self.ids.get(name), 'name': name, 'true': true, 'true_range': values[14],
                            'range': values[14], **true, 'seen': True, 'class_correct': True, 'predicted': False,
                            'bearing_error': 0.0, 'log': {}})
        step = round(t / self.dt)
        if step >= self.steps:
            raise RuntimeError(f'The run is longer than its error samples (t={t} s).')
        notes = [{} for _ in targets]
        for name, plugin in self.plugins:
            for target in targets:
                target['log'] = {}
            plugin.perceive(step, t, dict(ego), targets)
            for target, note in zip(targets, notes):
                note.update({f'{name}.{key}': value for key, value in target['log'].items()})
        reply = [PREFIX, b'R']
        for target, note in zip(targets, notes):
            self.turn(ego, target)
            reply += self.encode(target)
            self.write_log(t, ego, target, note)
        for _, generator in self.generators:
            observations, frame_record = generator.generate(step, t, ego)
            if frame_record is not None:
                self.fp_frames.writerow(frame_record)
            if observations:
                # Preserve the original reply byte for byte whenever there are no FP objects.
                reply += [b'FP', str(len(observations)).encode('ascii')]
            for obj in observations:
                if obj['id'] in self.ids.values() or obj['name'] in self.ids:
                    raise RuntimeError('FP observation ID/name collides with a scenario object')
                reply += [str(obj['id']).encode('ascii'),
                          *(float(obj[key]).hex().encode('ascii') for key in STATE)]
                self.fp_observations.writerow(dict(
                    time_s=t, frame=obj['frame'], object_id=obj['id'], object_name=obj['name'],
                    true_id='', is_false_positive=1, observed_class=obj['observed_class'],
                    birth_frame=obj['birth_frame'], age_s=obj['age_s'], range_m=obj['range'],
                    bearing_deg=obj['bearing_deg'], x_m=obj['x'], y_m=obj['y'], z_m=obj['z'],
                    heading_rad=obj['heading'], speed_mps=obj['speed'], vx_mps=obj['vx'], vy_mps=obj['vy'],
                    length_m=obj['length'], width_m=obj['width'], height_m=obj['height']))
        return b'\t'.join(reply) + b'\n'

    @staticmethod
    def turn(ego, target):
        """Place the target at its range, turned by bearing_error about the ego."""
        true = target['true']
        if (target['bearing_error'] and target['seen'] and target['range'] >= 0.0
                and target['x'] == true['x'] and target['y'] == true['y']):
            angle = math.atan2(true['y'] - ego['y'], true['x'] - ego['x']) + target['bearing_error']
            target['x'] = ego['x'] + target['range'] * math.cos(angle)
            target['y'] = ego['y'] + target['range'] * math.sin(angle)

    @staticmethod
    def flags(target):
        true = target['true']
        position = target['x'] != true['x'] or target['y'] != true['y']
        seen = bool(target['seen']) and (position or target['range'] >= 0.0)
        return (SEEN * seen | POSITION * position | HEADING * (target['heading'] != true['heading'])
                | MOVING * any(target[key] != true[key] for key in MOTION)
                | SIZE * (target['length'] != true['length'] or target['width'] != true['width']))

    def encode(self, target):
        values = [target['range'], target['x'], target['y'], target['heading'], *(target[key] for key in MOTION),
                  target['length'], target['width']]
        return [str(self.flags(target)).encode('ascii'), *(float(value).hex().encode('ascii') for value in values)]

    def write_log(self, t, ego, target, note):
        flags, true = self.flags(target), target['true']
        if flags & POSITION:
            raw, x, y = math.hypot(target['x'] - ego['x'], target['y'] - ego['y']), target['x'], target['y']
        else:
            # The same arithmetic as the bridge, so the logged centre is where esmini put the target.
            raw = target['range']
            scale = raw / target['true_range'] if target['true_range'] > 1e-12 else 0.0
            x, y = ego['x'] + (true['x'] - ego['x']) * scale, ego['y'] + (true['y'] - ego['y']) * scale
        valid = bool(flags & SEEN)
        self.writer.writerow([repr(t), target['name'], repr(target['true_range']), repr(raw), int(valid),
                              repr(x) if valid else '', repr(y) if valid else '', int(bool(target['class_correct'])),
                              int(bool(target['predicted']))] + [note.get(column, '') for column in self.columns])
