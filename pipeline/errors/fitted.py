"""Fitted: range error and missed frames with parameters fitted from a paired log, not assumed.

Reads a file as `python -m pipeline fit-kradar` writes it (parameters; default pipeline/kradar/parameters.json, the
shared fit of ASF and PV-RCNN++, in Git) and uses one profile in it (profile: a detector of that file, such as "asf" or "pvrcnn"). Per sensor frame of
the log (frame_period_s there, 0.1 s) and per target:

    range += b + sigma_ou * z + sigma_white * w
        z   unit OU process with the fitted correlation time tau, one step per frame
        w   independent N(0, 1) per frame
    missed frames: from a seen frame a miss starts with probability enter; its length in frames is drawn from the
        miss runs of the log; enter = p_miss / ((1 - p_miss) * mean run), so the long-run share is p_miss and the mean
        run is t_miss_s, as in the detection plugin's Markov chain; only the spread of run lengths comes from the log.
        The first frame is missed with probability p_miss, for a remaining length drawn as in a running miss.

condition picks the row of the file: "all" (every lead row), "range" (the row of the range band holding the true range,
looked up every frame; below or above the bands, the nearest band) or a weather group (normal, rain, fog, snow).
tau and how the spread splits into OU and white always come from the "all" row; the chosen row gives b, the spread and
p_miss. The miss runs are pooled over all rows.

offset "none" is the model above. offset "target" gives each target one whole-run offset instead of b, drawn from the
mean errors of the log's lead tracks (target_offset in the file, pooled over all rows), plus OU and white noise with
the spread around each track's mean (per row as above) and the tau of that rest:

    range += offset + sigma_ou' * z + sigma_white' * w

The log's errors are a narrow spread plus a few targets read too far for their whole track (ASF: one car 2.3 m too far
down to 11 m); one Gaussian with the pooled spread is wider in the middle and almost never gives such a target.

offset "fixed" is "target" with the same offset for every target, offset_m (metres, > 0 too far), for sensitivity
studies: how large a whole-run offset can be before a case crashes. spread_scale multiplies sigma_ou and sigma_white
in every mode (0: no random part; 1, the default: as fitted).

Cars other than the lead, and the lateral error (all off by default; off, nothing changes). With any of the three
settings on, the errors are along the axes of the ego car, for every target: longitudinal (forward positive; the range
error above, which for the lead straight ahead is the same thing) and lateral (left positive). The reported centre is the
true centre plus the two; the total error is the root of both squared.

other_cars "fitted": a target that is not the lead of this step (the nearest target ahead with its centre less than
LANE_M to the side, as in the fit) uses the values fitted on the other cars (b, spread, tau, p_miss and miss runs).
"as_lead": every target uses the lead's values. Both OU processes use the same random numbers, so a target that
becomes the lead keeps about the same error. The log's misses of other cars include cars hidden behind others, so they
are an upper bound for a car in plain view. Not with offset "target" or "fixed".

lateral_error: the lateral error, fitted and drawn like the longitudinal one (b + OU + white, own random stream).

angle_factor: more than SIDE_DEG off straight ahead both spreads are multiplied by one fitted factor, from cars at 45 to
60 degrees. Beyond 60 degrees, beside and behind the ego, the log has no usable boxes: there the factor, and all other
values, are an assumption.

The position goes out as range and bearing_error (errors/__init__.py), so plugins after this one may still change the
range. While a frame is missed, the last seen bearing_error is kept.

A missed frame is handled by the detection plugin's code with lost_target, lost_target_motion and
lost_target_distance, after the range error, so the remembered range includes it. Put this plugin after every plugin
that changes the range, as detection, and do not stack it with ou or detection. A size plugin with keep near_end
(size_bearing, box) and classify may come after it: they leave the gap to the near end unchanged (the perception unit,
docs/UNIT.md). range_error and misses switch the two parts on and off; each has its own random stream, so switching one
off leaves the other unchanged.
"""
import hashlib
import json
import math
from pathlib import Path
import random

from . import detection

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = {'parameters': 'pipeline/kradar/parameters.json', 'profile': '', 'condition': 'all', 'offset': 'none',
            'offset_m': 0.0, 'spread_scale': 1.0, 'range_error': True, 'misses': True, 'other_cars': 'as_lead',
            'lateral_error': False, 'angle_factor': False, 'lost_target': 'vanish', 'lost_target_motion': 'live',
            'lost_target_distance': 'frozen_difference'}
LOST = ('lost_target', 'lost_target_motion', 'lost_target_distance')
LANE_M, SIDE_DEG = 2.0, 45.0
CHOICES = {'condition': ('all', 'range', 'normal', 'rain', 'fog', 'snow'), 'offset': ('none', 'target', 'fixed'),
           'other_cars': ('as_lead', 'fitted'),
           **{key: detection.CHOICES[key] for key in LOST}}
RANGES = {'offset_m': (-20.0, 20.0), 'spread_scale': (0.0, 10.0)}
LOG = ('bias_m', 'offset_m', 'sigma_ou_m', 'sigma_white_m', 'z', 'w', 'error_m', 'missed', 'car', 'bearing_deg',
       'factor', 'lateral_m')


def parameter_path(settings):
    path = Path(settings['parameters'])
    return path if path.is_absolute() else ROOT / path


def choose(cells, condition):
    """[(low_m, high_m, cell or None)]: the rows of a fitted table that the condition picks."""
    if condition == 'all':
        return [(-math.inf, math.inf, cells['all'])]
    if condition != 'range':
        return [(-math.inf, math.inf, cells.get(f'weather {condition}'))]
    chosen = []
    for key, cell in cells.items():
        if key.startswith('range '):
            low, high = (float(value) for value in key.split()[1].split('-'))
            chosen.append((low, high, cell))
    return sorted(chosen, key=lambda item: item[0])


def around(settings, profile, path):
    """The parts for the other cars, the lateral error and the angle factor that the settings switch on."""
    wanted = {'other_cars': settings['other_cars'] == 'fitted', 'lateral': settings['lateral_error'],
              'angle_factor': settings['angle_factor']}
    for key, on in wanted.items():
        if on and not profile.get(key):
            raise ValueError(f'{path}: profile {settings["profile"]} has no {key}; rerun fit-kradar')
    if wanted['other_cars'] and settings['offset'] != 'none':
        raise ValueError('other_cars "fitted" needs offset "none"; the offsets are those of lead cars')

    def table(cells, runs=None):
        cells = {cell['cell']: cell for cell in cells}
        shape, rows = cells['all'], []
        share = (shape['sigma_ou_m'] / shape['sd_m']) ** 2
        for low, high, cell in choose(cells, settings['condition']):
            keys = ('b_m', 'sd_m', 'p_miss') if runs else ('b_m', 'sd_m')
            if cell is None or any(not math.isfinite(cell[key]) for key in keys):
                raise ValueError(f'{path}: profile {settings["profile"]} has no complete row for condition '
                                 f'{settings["condition"]} of the other cars or the lateral error')
            sd = cell['sd_m'] * settings['spread_scale']
            row = {'cell': cell['cell'], 'b_m': cell['b_m'], 'sigma_ou_m': sd * math.sqrt(share),
                   'sigma_white_m': sd * math.sqrt(1.0 - share)}
            if runs:
                p = cell['p_miss']
                row.update(p_miss=p, enter=p * len(runs) / ((1.0 - p) * sum(runs)) if p < 1 else 1.0)
                if row['enter'] > 1:
                    raise ValueError(f'{path}: p_miss {p} of the other cars needs enter > 1')
            rows.append((low, high, row))
        return {'rows': rows, 'tau_s': shape['tau_s'], 'share_ou': share, **({'runs': runs} if runs else {})}

    out = {'other': None, 'lateral': None, 'factor': None}
    if wanted['other_cars']:
        out['other'] = table(profile['other_cars']['cells'], profile['other_cars']['miss_runs_frames'])
    if wanted['lateral']:
        lead = table(profile['lateral']['lead'])
        out['lateral'] = {'lead': lead, 'other': table(profile['lateral']['other']) if wanted['other_cars'] else lead}
    if wanted['angle_factor']:
        out['factor'] = profile['angle_factor']['factor']
    return out


def load(settings):
    """The chosen profile as plain numbers: rows [(low_m, high_m, row)], shape, miss runs, frame period."""
    path = parameter_path(settings)
    if not path.is_file():
        raise ValueError(f'{path} not found; run "python -m pipeline fit-kradar" first')
    profiles = json.loads(path.read_text(encoding='utf-8'))
    if settings['profile'] not in profiles:
        raise ValueError(f'profile must be one of {", ".join(profiles)}')
    profile = profiles[settings['profile']]
    cells = {cell['cell']: cell for cell in profile['cells']}
    shape = cells['all']
    share_ou = (shape['sigma_ou_m'] / shape['sd_m']) ** 2
    runs = profile['miss_runs_frames']
    if not runs or min(runs) < 1:
        raise ValueError(f'{path}: profile {settings["profile"]} has no miss runs')
    mean_run = sum(runs) / len(runs)
    condition = settings['condition']
    chosen = choose(cells, condition)
    tau, offsets = shape['tau_s'], []
    if settings['offset'] in ('target', 'fixed'):
        target = profile.get('target_offset')
        if not target or not target['offsets_m']:
            raise ValueError(f'{path}: profile {settings["profile"]} has no target_offset; rerun fit-kradar')
        tau, share_ou = target['tau_s'], target['share_ou']
        offsets = target['offsets_m'] if settings['offset'] == 'target' else [settings['offset_m']]
    rows = []
    for low, high, cell in chosen:
        if cell is None or any(not math.isfinite(cell[key]) for key in ('b_m', 'sd_m', 'p_miss')):
            raise ValueError(f'{path}: profile {settings["profile"]} has no complete row for condition {condition}')
        p = cell['p_miss']
        enter = p / ((1.0 - p) * mean_run) if p < 1 else 1.0
        if enter > 1:
            raise ValueError(f'{path}: p_miss {p} with a mean miss run of {mean_run} frames needs enter > 1')
        b, sd = cell['b_m'], cell['sd_m']
        if offsets:
            rest = target['residual'].get(cell['cell'])
            if rest is None:
                raise ValueError(f'{path}: profile {settings["profile"]} has no target_offset row {cell["cell"]}')
            b, sd = 0.0, rest['sd_m']
        sd *= settings['spread_scale']
        rows.append((low, high, {'cell': cell['cell'], 'b_m': b, 'p_miss': p, 'enter': enter,
                                 'sigma_ou_m': sd * math.sqrt(share_ou),
                                 'sigma_white_m': sd * math.sqrt(1.0 - share_ou)}))
    return {'path': path, 'rows': rows, 'tau_s': tau, 'share_ou': share_ou, 'runs': runs, 'offsets': offsets,
            'mean_run': mean_run, 'period_s': profile['frame_period_s'], **around(settings, profile, path)}


def detection_settings(settings):
    """Settings for the detection plugin's code: no misses of its own, the lost-target handling of this entry."""
    return {**detection.SETTINGS, **{key: settings[key] for key in LOST}}


def check(settings, run):
    fit = load(settings)
    ratio = fit['period_s'] / run.dt_s
    if abs(ratio - round(ratio)) > 1e-9:
        raise ValueError(f'the frame period {fit["period_s"]} s must be a whole number of time steps')
    detection.check(detection_settings(settings), run)


def lead_and_bearings(ego, targets):
    """Name of the lead (nearest true centre ahead, less than LANE_M to the side; None without one) and every target's
    true bearing from the ego's heading in degrees, left positive."""
    lead, nearest, bearings = None, math.inf, {}
    for target in targets:
        dx, dy = target['true']['x'] - ego['x'], target['true']['y'] - ego['y']
        c, s = math.cos(ego['heading']), math.sin(ego['heading'])
        forward, left = c * dx + s * dy, c * dy - s * dx
        bearings[target['name']] = math.degrees(math.atan2(left, forward))
        if 0.0 < forward < nearest and abs(left) < LANE_M:
            lead, nearest = target['name'], forward
    return lead, bearings


def displaced(ego, true, longitudinal, lateral):
    """Change of the centre distance (m) and of the bearing (radians, left positive) when the target's true centre is
    moved by these errors along the ego's axes."""
    dx, dy = true['x'] - ego['x'], true['y'] - ego['y']
    c, s = math.cos(ego['heading']), math.sin(ego['heading'])
    moved_x, moved_y = dx + c * longitudinal - s * lateral, dy + s * longitudinal + c * lateral
    turn = math.atan2(moved_y, moved_x) - math.atan2(dy, dx)
    return math.hypot(moved_x, moved_y) - math.hypot(dx, dy), math.remainder(turn, 2.0 * math.pi)


def ou(tau_s, period_s, draws):
    """Unit OU samples, one per frame, from standard normal draws (the first is the stationary start)."""
    rho = math.exp(-period_s / tau_s)
    z = [draws[0]]
    for g in draws[1:]:
        z.append(rho * z[-1] + math.sqrt(1.0 - rho * rho) * g)
    return z


def left_over(runs):
    """Weights of the remaining length of a miss already running at the start: P(k) proportional to the runs of k
    frames or more."""
    return [sum(1 for n in runs if n >= k) for k in range(1, max(runs) + 1)]


class Error:
    def __init__(self, settings, run):
        self.settings = settings
        self.fit = load(settings)
        self.per_frame = round(self.fit['period_s'] / run.dt_s)
        frames = run.steps // self.per_frame + 1
        period, other, lateral = self.fit['period_s'], self.fit['other'], self.fit['lateral']
        self.around = bool(other or lateral or self.fit['factor'])
        # One entry per kind of car; "other" is the lead's unless other_cars is "fitted".
        self.kinds = {'lead': {'rows': self.fit['rows'], 'runs': self.fit['runs'], 'tau_s': self.fit['tau_s']}}
        self.kinds['other'] = other or self.kinds['lead']
        for kind in self.kinds.values():
            kind['residual'] = left_over(kind['runs'])
        self.z, self.w, self.miss, self.offset, self.lateral, self.held = {}, {}, {}, {}, {}, {}
        for target in run.targets:
            if self.fit['offsets']:
                draw = random.Random(f'{run.seed}:{run.label}:{target["id"]}:offset')
                self.offset[target['name']] = draw.choice(self.fit['offsets'])
            stream = random.Random(f'{run.seed}:{run.label}:{target["id"]}:range')
            draws = [stream.gauss(0.0, 1.0) for _ in range(frames)]
            self.z[target['name']] = {name: ou(kind['tau_s'], period, draws) for name, kind in self.kinds.items()}
            self.w[target['name']] = [stream.gauss(0.0, 1.0) for _ in range(frames)]
            self.held[target['name']] = 0.0
            if lateral:
                stream = random.Random(f'{run.seed}:{run.label}:{target["id"]}:lateral')
                draws = [stream.gauss(0.0, 1.0) for _ in range(frames)]
                self.lateral[target['name']] = {'z': {name: ou(lateral[name]['tau_s'], period, draws) for name in lateral},
                                                'w': [stream.gauss(0.0, 1.0) for _ in range(frames)]}
            self.miss[target['name']] = {'random': random.Random(f'{run.seed}:{run.label}:{target["id"]}:miss'),
                                         'frame': -1, 'left': 0}
        self.detection = detection.Error(detection_settings(settings), run) if settings['misses'] else None

    def row(self, true_range, rows=None):
        rows = rows or self.fit['rows']
        for low, high, row in rows:
            if true_range < high:
                return row
        return rows[-1][2]

    def advance(self, state, frame, row, kind=None):
        """Move a target's miss state on to `frame`; left = missed frames still to come, this one included."""
        kind = kind or self.kinds['lead']
        while state['frame'] < frame:
            draw = state['random']
            if state['frame'] < 0:
                if draw.random() < row['p_miss']:
                    state['left'] = draw.choices(range(1, len(kind['residual']) + 1), weights=kind['residual'])[0]
            elif state['left'] > 0:
                state['left'] -= 1
            elif draw.random() < row['enter']:
                state['left'] = draw.choice(kind['runs'])
            state['frame'] += 1

    def lateral_error(self, target, car, frame, factor):
        """This frame's lateral error in metres, left positive; 0 with lateral_error off."""
        if not self.lateral:
            return 0.0
        row, draws = self.row(target['true_range'], self.fit['lateral'][car]['rows']), self.lateral[target['name']]
        metres = row['b_m'] + factor * (row['sigma_ou_m'] * draws['z'][car][frame] + row['sigma_white_m'] * draws['w'][frame])
        target['log']['lateral_m'] = metres
        return metres

    def perceive(self, step, t, ego, targets):
        frame = step // self.per_frame
        lead, bearings = lead_and_bearings(ego, targets) if self.around else (None, {})
        for target in targets:
            name = target['name']
            car = 'lead' if name == lead or not self.around else 'other'
            kind = self.kinds[car]
            row = self.row(target['true_range'], kind['rows'])
            factor, longitudinal = 1.0, 0.0
            if self.around:
                if self.fit['factor'] and abs(bearings[name]) > SIDE_DEG:
                    factor = self.fit['factor']
                target['log'].update(car=car, bearing_deg=bearings[name], factor=factor)
            if self.settings['range_error']:
                z, w = self.z[name][car][frame], self.w[name][frame]
                offset = self.offset.get(name, 0.0)
                error = row['b_m'] + offset + factor * row['sigma_ou_m'] * z + factor * row['sigma_white_m'] * w
                if self.around:
                    longitudinal = error
                else:
                    target['range'] += error
                target['log'].update(bias_m=row['b_m'], offset_m=offset, sigma_ou_m=row['sigma_ou_m'],
                                     sigma_white_m=row['sigma_white_m'], z=z, w=w, error_m=error)
            state = self.miss[name]
            if self.detection is not None:
                self.advance(state, frame, row, kind)
                # The detection code reads its missed flag per step from this list.
                self.detection.missed[name][step] = state['left'] > 0
            if self.around:
                lateral = self.lateral_error(target, car, frame, factor)
                change, turn = displaced(ego, target['true'], longitudinal, lateral)
                target['range'] += change
                if state['left'] == 0:
                    self.held[name] = turn
                target['bearing_error'] = self.held[name]
        if self.detection is not None:
            self.detection.perceive(step, t, ego, targets)

    def describe(self):
        digest = hashlib.sha256(self.fit['path'].read_bytes()).hexdigest()[:12]
        return {'calibration': 'Fitted from a paired log (python -m pipeline fit-kradar), not assumed values.',
                'parameters_sha256': digest, 'tau_s': self.fit['tau_s'], 'share_ou': self.fit['share_ou'],
                'target_offsets_m': {name: offset for name, offset in self.offset.items()},
                'mean_miss_run_frames': self.fit['mean_run'], 'frame_period_s': self.fit['period_s'],
                'rows': self.plain(self.fit['rows']),
                **({'other_cars_rows': self.plain(self.fit['other']['rows']), 'other_cars_tau_s': self.fit['other']['tau_s'],
                    'other_cars_mean_miss_run_frames': sum(self.fit['other']['runs']) / len(self.fit['other']['runs'])}
                   if self.fit['other'] else {}),
                **({'lateral_rows': {car: self.plain(table['rows']) for car, table in self.fit['lateral'].items()},
                    'lateral_tau_s': {car: table['tau_s'] for car, table in self.fit['lateral'].items()}}
                   if self.fit['lateral'] else {}),
                **({'spread_factor_beyond_45_deg': self.fit['factor']} if self.fit['factor'] else {}),
                **self.settings}

    @staticmethod
    def plain(rows):
        return [{'low_m': low if math.isfinite(low) else None, 'high_m': high if math.isfinite(high) else None, **row}
                for low, high, row in rows]
