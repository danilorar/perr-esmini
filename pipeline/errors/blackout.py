"""Blackout: the target is lost for one fixed window, nothing else is random. For falsification maps.

The window starts at start_s + start_from_trigger_s and lasts length_s. start_s (required) is either a number or, per scenario,
{"<scenario>": time}, for example the time the AEB triggers with a perfect sensor, so one grid can place the window
around each test's own trigger. A window before 0 s is cut at 0 s. What the controller gets while the target is
lost (lost_target, lost_target_motion, lost_target_distance) is handled by the detection plugin's code, so
"vanish" and "predict" work exactly as there. Every run is deterministic: the seed is not used.
"""
from . import detection

SETTINGS = {'start_s': None, 'start_from_trigger_s': 0.0, 'length_s': 0.0,
            'lost_target': 'vanish', 'lost_target_motion': 'live', 'lost_target_distance': 'frozen_difference'}
RANGES = {'length_s': (0, 60), 'start_from_trigger_s': (-60, 60)}
CHOICES = {key: detection.CHOICES[key] for key in ('lost_target', 'lost_target_motion', 'lost_target_distance')}
LOG = ('missed',)


def start(settings, scenario):
    base = settings['start_s']
    if isinstance(base, dict):
        if scenario not in base:
            raise ValueError(f'blackout.start_s: no time for scenario {scenario}')
        base = base[scenario]
    if isinstance(base, bool) or not isinstance(base, (int, float)) or base != base:
        raise ValueError('blackout.start_s: must be a number or {scenario: number}')
    return float(base) + settings['start_from_trigger_s']


def check(settings, run):
    # Config checks do not pass the scenario; then only the form is checked here, and the run itself checks the rest.
    scenario = getattr(run, 'scenario', None)
    if scenario is not None or not isinstance(settings['start_s'], dict):
        start(settings, scenario)
    elif not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in settings['start_s'].values()):
        raise ValueError('blackout.start_s: every scenario needs a number')
    if settings['lost_target_motion'] == 'frozen' and settings['lost_target'] != 'predict':
        raise ValueError('lost_target_motion "frozen" needs lost_target "predict"')
    if settings['lost_target_distance'] != 'frozen_difference' and settings['lost_target_motion'] != 'frozen':
        raise ValueError(f'lost_target_distance "{settings["lost_target_distance"]}" needs lost_target_motion "frozen"')


class Error(detection.Error):
    def __init__(self, settings, run):
        t0 = start(settings, run.scenario); t1 = t0 + settings['length_s']
        self.window = (max(t0, 0.0), max(t1, 0.0))
        lost = [self.window[0] - 1e-9 <= step * run.dt_s < self.window[1] - 1e-9 for step in range(run.steps + 1)]
        self.settings = settings
        self.predict = settings['lost_target'] == 'predict'
        self.freeze = settings['lost_target_motion'] == 'frozen'
        self.live_ego = settings['lost_target_distance'] == 'frozen_object'
        self.coast = settings['lost_target_distance'] == 'frozen_velocity'
        self.missed = {target['name']: lost for target in run.targets}
        self.last = {}

    def describe(self):
        return {'model': 'one fixed blackout window', 'window_s': list(self.window), **self.settings}
