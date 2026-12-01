"""Background object-level FP births and persistence; assumptions, not calibrated sensor errors.

This generator runs AFTER truth-relative errors. See docs/DETECTION_FALSE_POSITIVE_V1.md.
It needs ego pose but no real targets. No tracking filter or physical radar simulation is used.
"""
import math
import random

from .frames import check_period

GENERATES_OBJECTS = True
FIRST_ID = 1_000_000_000
SETTINGS = {
    'birth_rate_per_s': 0.0,
    'mean_lifetime_s': 0.5,
    'sensor_period_s': 0.05,
    'range_min_m': 5.0,
    'range_max_m': 80.0,
    'half_fov_deg': 30.0,
    'length_m': 4.5,
    'width_m': 1.8,
    'height_m': 1.5,
    'max_active': 100,
}
RANGES = {
    'birth_rate_per_s': (0.0, 100.0),
    'mean_lifetime_s': (0.01, 60.0),
    'sensor_period_s': (0.01, 1.0),
    'range_min_m': (0.0, 1000.0),
    'range_max_m': (0.01, 1000.0),
    'half_fov_deg': (0.01, 180.0),
    'length_m': (0.01, 30.0),
    'width_m': (0.01, 10.0),
    'height_m': (0.01, 10.0),
    'max_active': (1, 10000),
}
FRAME_FIELDS = ('time_s', 'frame', 'birth_mean', 'survival_probability', 'sampled_births',
                'accepted_births', 'capacity_rejections', 'survived', 'died_lifetime',
                'died_roi', 'active')
OBSERVATION_FIELDS = ('time_s', 'frame', 'object_id', 'object_name', 'true_id', 'is_false_positive',
                      'observed_class', 'birth_frame', 'age_s', 'range_m', 'bearing_deg',
                      'x_m', 'y_m', 'z_m', 'heading_rad', 'speed_mps', 'vx_mps', 'vy_mps',
                      'length_m', 'width_m', 'height_m')


def check(settings, run):
    check_period(settings['sensor_period_s'], settings['mean_lifetime_s'], run.dt_s)
    if settings['range_min_m'] >= settings['range_max_m']:
        raise ValueError('range_min_m must be less than range_max_m')
    if not isinstance(settings['max_active'], int):
        raise ValueError('max_active must be an integer')
    from ..controllers import get
    if settings['birth_rate_per_s'] > 0 and not get(run.controller).supports_dynamic_observations:
        raise ValueError(f'controller {run.controller!r} has no verified dynamic FP observation input; '
                         'use controller="native_aeb" for FP, or birth_rate_per_s=0 for compatibility')


def poisson(mean, rng):
    """Knuth's exact Poisson sampler. Validated settings bound mean to <= 100."""
    if mean == 0:
        return 0
    limit, product, count = math.exp(-mean), 1.0, 0
    while product > limit:
        product *= rng.random()
        count += 1
    return count - 1


def polar(ego, obj):
    dx, dy = obj['x'] - ego['x'], obj['y'] - ego['y']
    angle = math.atan2(dy, dx) - ego['heading']
    return math.hypot(dx, dy), math.degrees(math.atan2(math.sin(angle), math.cos(angle)))


class Error:
    def __init__(self, settings, run):
        self.s = settings
        self.steps_per_frame = round(settings['sensor_period_s'] / run.dt_s)
        self.frame = None
        self.active = []
        self.next_id = FIRST_ID
        self.survival = 1.0 - settings['sensor_period_s'] / settings['mean_lifetime_s']
        self.birth_mean = settings['birth_rate_per_s'] * settings['sensor_period_s']
        # Separate domains: neither counts, placement nor survival consume FN random draws.
        self.birth_rng = random.Random(f'fp-v1:birth:{run.seed}:{run.label}')
        self.place_rng = random.Random(f'fp-v1:place:{run.seed}:{run.label}')
        self.life_rng = random.Random(f'fp-v1:life:{run.seed}:{run.label}')
        self.frame_record = None
        self.totals = dict(frames=0, sampled_births=0, accepted_births=0, capacity_rejections=0,
                           died_lifetime=0, died_roi=0, peak_active=0)

    def in_roi(self, ego, obj):
        r, angle = polar(ego, obj)
        return self.s['range_min_m'] <= r <= self.s['range_max_m'] and abs(angle) <= self.s['half_fov_deg']

    def birth(self, ego, frame):
        s = self.s
        r = math.sqrt(s['range_min_m'] ** 2 + self.place_rng.random() *
                      (s['range_max_m'] ** 2 - s['range_min_m'] ** 2))
        angle = math.radians(self.place_rng.uniform(-s['half_fov_deg'], s['half_fov_deg'])) + ego['heading']
        ident = self.next_id
        if ident > 2_147_483_647:
            raise RuntimeError('FP observation ID space exhausted')
        self.next_id += 1
        return dict(id=ident, name=f'observation_{ident}', true_id=None, is_false_positive=True,
                    observed_class='car', birth_frame=frame,
                    x=ego['x'] + r * math.cos(angle), y=ego['y'] + r * math.sin(angle), z=ego['z'],
                    heading=ego['heading'], speed=0.0, vx=0.0, vy=0.0, vz=0.0, ax=0.0, ay=0.0, az=0.0,
                    length=s['length_m'], width=s['width_m'], height=s['height_m'])

    def generate(self, step, t, ego):
        """Return complete FP observations plus one diagnostic record on a new sensor frame.

        First call initializes an empty process at the current frame, then samples births.
        Later calls must visit consecutive sensor frames; skipped poses cannot be reconstructed.
        Repeated calls within a frame reuse membership and world positions without new draws.
        """
        frame = step // self.steps_per_frame
        record = None
        if self.frame is not None and (frame < self.frame or frame > self.frame + 1):
            raise ValueError('FP requires consecutive sensor frames in increasing time order')
        if frame != self.frame:
            survivors, died_roi, died_lifetime = [], 0, 0
            for obj in self.active:
                if not self.in_roi(ego, obj):
                    died_roi += 1
                elif self.life_rng.random() < self.survival:
                    survivors.append(obj)
                else:
                    died_lifetime += 1
            count = poisson(self.birth_mean, self.birth_rng)
            accepted = min(count, self.s['max_active'] - len(survivors))
            self.active = survivors + [self.birth(ego, frame) for _ in range(accepted)]
            self.frame = frame
            record = dict(time_s=t, frame=frame, birth_mean=self.birth_mean, survival_probability=self.survival,
                          sampled_births=count, accepted_births=accepted, capacity_rejections=count - accepted,
                          survived=len(survivors), died_lifetime=died_lifetime, died_roi=died_roi, active=len(self.active))
            self.frame_record = record
            self.totals['frames'] += 1
            for key in ('sampled_births', 'accepted_births', 'capacity_rejections', 'died_lifetime', 'died_roi'):
                self.totals[key] += record[key]
            self.totals['peak_active'] = max(self.totals['peak_active'], len(self.active))
        # Relative geometry follows ego motion even while frame membership is held.
        observations = []
        for obj in self.active:
            r, angle = polar(ego, obj)
            observations.append({**obj, 'range': r, 'bearing_deg': angle, 'frame': frame,
                                 'age_s': (frame - obj['birth_frame']) * self.s['sensor_period_s']})
        return observations, record

    def describe(self):
        return dict(model='Uncalibrated background FP: Poisson births, geometric survival, world-static cars',
                    **self.s, totals=dict(self.totals), active_at_end=len(self.active))
