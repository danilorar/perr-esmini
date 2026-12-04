"""Independent per-frame FN with the same spatial probability as spatial v1.

Uses the legacy IID uniform stream, so zero spatial slopes reproduce detection/IID.
No Markov state is carried between sensor frames; the within-frame result is cached.
"""
import math

from . import detection_spatial_v1
from .frames import check_period, mix, ID_OFFSET, TO_UNIT

SETTINGS = {key: detection_spatial_v1.SETTINGS[key] for key in (
    'base_miss_rate', 'range_start_m', 'angle_start_deg', 'range_slope_per_m',
    'angle_slope_per_deg', 'sensor_period_s')}
RANGES = {key: detection_spatial_v1.RANGES[key] for key in SETTINGS}
LOG = detection_spatial_v1.LOG


def check(settings, run):
    check_period(settings['sensor_period_s'], settings['sensor_period_s'], run.dt_s)


class Error:
    def __init__(self, settings, run):
        self.s = settings
        self.seed = run.seed
        self.steps_per_frame = round(settings['sensor_period_s']/run.dt_s)
        self.cache = {}

    def perceive(self, step, t, ego, targets):
        frame = step//self.steps_per_frame
        s = self.s
        for target in targets:
            ident = target['id']
            record = self.cache.get(ident)
            if record is None or record[0] != frame:
                true = target['true']
                distance = target['true_range']
                phi = math.atan2(true['y']-ego['y'], true['x']-ego['x'])-ego['heading']
                angle = math.degrees(math.atan2(math.sin(phi), math.cos(phi)))
                p = min(0.5, s['base_miss_rate']
                        + max(0.0, distance-s['range_start_m'])*s['range_slope_per_m']
                        + max(0.0, abs(angle)-s['angle_start_deg'])*s['angle_slope_per_deg'])
                key = mix(self.seed) ^ mix(frame) ^ mix(ident+ID_OFFSET)
                u = (mix(key) >> 11)*TO_UNIT
                record = (frame, distance, angle, p, '', 1-p, int(u < p))
                self.cache[ident] = record
            target['log'].update(zip(LOG, record))
            if record[-1]:
                target['seen'] = False

    def describe(self):
        return {'model': 'Range/bearing-conditioned independent FN', **self.s}
