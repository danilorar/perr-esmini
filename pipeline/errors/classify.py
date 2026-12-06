"""Classify: is the class right in this sensor frame? Decided from the reported size, as in the K-Radar log: the longer
the box against the true length, the more often a car is read as a bus or truck. Reported only: the class changes
nothing the controller gets (the bridge carries no class), so it never touches the range or the box.

Per sensor frame (frame_period_s of the parameter file, 0.1 s) in which the target is measured (seen and not
predicted), the class is wrong with probability p(ratio), ratio = reported length / true length, from the four
length-ratio bins of class_from_size in the parameter file (python -m pipeline fit-kradar; profile as in the fitted
plugin). The bins were fitted on Sedans ahead in the ego lane, so the plugin describes a car ahead, not a cyclist.
The frame's result holds for every step inside it. While the target is missed or predicted there is no new box, so
the class of the last measured frame is kept; before the first one the class counts as right.

Put it after the plugin that sets the length (size_bearing), because it reads the reported length. Each target has
its own random stream with one draw per frame, so whether a frame is measured does not shift the later draws.
"""
from bisect import bisect_left
import hashlib
import json
import random

from .fitted import parameter_path

SETTINGS = {'parameters': 'pipeline/kradar/parameters.json', 'profile': ''}
LOG = ('measured', 'ratio', 'p_wrong', 'wrong')


def load(settings):
    path = parameter_path(settings)
    if not path.is_file():
        raise ValueError(f'{path} not found; run "python -m pipeline fit-kradar" first')
    profiles = json.loads(path.read_text(encoding='utf-8'))
    if settings['profile'] not in profiles:
        raise ValueError(f'profile must be one of {", ".join(profiles)}')
    profile = profiles[settings['profile']]
    curve = profile.get('class_from_size')
    if not curve:
        raise ValueError(f'{path}: profile {settings["profile"]} has no class_from_size; rerun fit-kradar')
    if len(curve['p_wrong']) != len(curve['ratio_edges']) + 1 or any(p != p for p in curve['p_wrong']):
        raise ValueError(f'{path}: profile {settings["profile"]} has an incomplete class_from_size')
    return {'path': path, 'edges': curve['ratio_edges'], 'p_wrong': curve['p_wrong'],
            'period_s': profile['frame_period_s']}


def check(settings, run):
    fit = load(settings)
    ratio = fit['period_s'] / run.dt_s
    if abs(ratio - round(ratio)) > 1e-9:
        raise ValueError(f'the frame period {fit["period_s"]} s must be a whole number of time steps')


class Error:
    def __init__(self, settings, run):
        self.settings = settings
        self.fit = load(settings)
        self.per_frame = round(self.fit['period_s'] / run.dt_s)
        frames = run.steps // self.per_frame + 1
        self.draws, self.state = {}, {}
        for target in run.targets:
            stream = random.Random(f'{run.seed}:{run.label}:{target["id"]}:class')
            self.draws[target['name']] = [stream.random() for _ in range(frames)]
            self.state[target['name']] = {'frame': -1, 'wrong': False}

    def p_wrong(self, ratio):
        """Bins (0, e1], (e1, e2], ..., (e_last, inf), as fit-kradar counts them."""
        return self.fit['p_wrong'][bisect_left(self.fit['edges'], ratio)]

    def perceive(self, step, t, ego, targets):
        frame = step // self.per_frame
        for target in targets:
            name, state = target['name'], self.state[target['name']]
            measured = bool(target['seen']) and not target['predicted'] and target['range'] >= 0.0
            target['log']['measured'] = int(measured)
            if measured and state['frame'] != frame:
                ratio = target['length'] / target['true']['length']
                p = self.p_wrong(ratio)
                state.update(frame=frame, wrong=self.draws[name][frame] < p, ratio=ratio, p=p)
            if measured:
                target['log'].update(ratio=state['ratio'], p_wrong=state['p'])
            target['class_correct'] = not state['wrong']
            target['log']['wrong'] = int(state['wrong'])

    def describe(self):
        digest = hashlib.sha256(self.fit['path'].read_bytes()).hexdigest()[:12]
        return {'class': 'wrong with p(reported length / true length) per measured frame, from K-Radar; '
                         'reported only, nothing the controller gets changes',
                'parameters_sha256': digest, 'ratio_edges': self.fit['edges'], 'p_wrong': self.fit['p_wrong'],
                'frame_period_s': self.fit['period_s'], **self.settings}
