"""Geometry, one-to-one matching, censoring, and exact FN likelihood checks."""
import math
from types import SimpleNamespace
import unittest

try:
    import numpy as np
    import pandas as pd
    from pipeline.calibration import kradar as k
    from pipeline.calibration import fit as f
except ImportError:
    np = None


def box(x=10., y=0., yaw=0.):
    return dict(x=x, y=y, z=0., yaw=yaw, length=4., width=2., height=2.)


def state_frame(states, frames=None, eligible=None):
    n = len(states)
    d = pd.DataFrame(dict(recording_id=['r']*n, track_id=['t']*n,
                         frame_idx=range(n) if frames is None else frames,
                         missed=states, eligible=[True]*n if eligible is None else eligible,
                         export_nonempty=[True]*n, range_m=[30.]*n, bearing_deg=[10.]*n))
    return k.segments(d)


@unittest.skipIf(np is None, 'optional calibration dependencies not installed')
class GeometryTests(unittest.TestCase):
    def test_full_dimensions_and_pi_invariance(self):
        r = pd.DataFrame([box()])
        d = pd.DataFrame([box(), box(x=12.), box(yaw=math.pi), box(yaw=math.pi/2), box(x=14.)])
        np.testing.assert_allclose(k.ious(r, d), [[1., 1/3, 1., 1/3, 0.]], atol=1e-12)

    def test_assignment_maximizes_valid_count_before_score(self):
        # A plain IoU-sum assignment would retain only one above-threshold pair.
        scores = np.array([[.99, .5], [.5, .49]])
        self.assertEqual(set(k.assign(scores, .5)), {(0, 1), (1, 0)})
        self.assertEqual(k.assign(np.zeros((1, 2)), .5), [])
        self.assertEqual(k.assign(np.zeros((0, 2)), .5), [])

    def test_missing_export_and_wrong_class_are_fn(self):
        r = pd.DataFrame([dict(box(), recording_id='r', frame_idx=i, track_id='t',
                               class_name='Sedan', reference_row=i) for i in range(3)])
        d = pd.DataFrame([dict(box(), recording_id='r', frame_idx=0, track_id='candidate1',
                               class_name='Sedan', confidence=.8, candidate_row=0),
                          dict(box(), recording_id='r', frame_idx=2, track_id='candidate2',
                               class_name='BusOrTruck', confidence=.8, candidate_row=1)])
        d['z'] = 1.7
        result = k.match(r, d, {'r': 'train'}, 'asf')
        self.assertEqual(result.missed.tolist(), [False, True, True])
        self.assertEqual(result.export_nonempty.tolist(), [True, False, True])
        self.assertEqual(result.missed_class_agnostic.tolist(), [False, True, False])
        self.assertTrue(result.iou3d_pv_z_corrected.isna().all())
        self.assertEqual(d.z.tolist(), [1.7, 1.7])

    def test_competing_references_cannot_share_detection(self):
        self.assertEqual(len(k.assign(np.ones((2, 1)))), 1)

    def test_roi_excludes_unsupported_and_outside_centres(self):
        d = pd.DataFrame([dict(box(x=10), class_name='Sedan'),
                          dict(box(x=73), class_name='Sedan'),
                          dict(box(x=10), class_name='Bicycle')])
        self.assertEqual(k.eligible(d).tolist(), [True, False, False])


@unittest.skipIf(np is None, 'optional calibration dependencies not installed')
class SequenceTests(unittest.TestCase):
    def test_reference_gap_and_roi_exit_break_transitions(self):
        d = state_frame([True]*5, frames=[0, 1, 3, 4, 5], eligible=[True, True, True, False, True])
        self.assertEqual(d.initial.tolist(), [True, False, True, True])
        self.assertEqual(d.previous_missed.tolist(), [False, True, False, False])
        runs = k.spells(d)
        self.assertEqual(runs.frames.tolist(), [2, 1, 1])
        self.assertTrue(runs.left_censored.all() and runs.right_censored.all())

    def test_censoring_and_completed_duration(self):
        d = state_frame([True, False, True, True, False, True])
        runs = k.spells(d)
        self.assertEqual(runs.left_censored.tolist(), [True, False, False])
        self.assertEqual(runs.right_censored.tolist(), [False, False, True])
        self.assertEqual(runs.duration_s.tolist(), [.1, .2, .1])

    def test_recording_split_is_deterministic_and_disjoint(self):
        names = [f'r{i}' for i in range(58)]
        a = k.make_split(names)
        self.assertEqual(a, k.make_split(list(reversed(names))))
        self.assertEqual(set(a), set(names))
        self.assertEqual({s: list(a.values()).count(s) for s in set(a.values())},
                         dict(train=35, validation=11, test=12))


@unittest.skipIf(np is None, 'optional calibration dependencies not installed')
class LikelihoodTests(unittest.TestCase):
    def test_analytic_gradient(self):
        d = state_frame([False, True, True, False, False, True])
        d['range_m'] = [10., 30., 50., 70., 30., 40.]
        d['bearing_deg'] = [0., 10., 20., 30., 6., 12.]
        for model, t in [('iid', [.2]), ('fixed_markov', [.2, .3]),
                         ('spatial_markov', [.1, .2, .1, .4, .3, .2]),
                         ('spatial_markov', [.3, .4, .4, .4, .3, .2])]:
            args = (model, f.features(d), d.initial.to_numpy(), d.previous_missed.to_numpy(),
                    d.missed.to_numpy(float), np.ones(len(d)))
            loss, jac = f.objective(np.array(t), *args)
            h = 1e-6
            shifts = np.eye(len(t))*h
            numerical = np.array([(f.objective(np.array(t)+v, *args)[0]
                                   - f.objective(np.array(t)-v, *args)[0])/(2*h) for v in shifts])
            np.testing.assert_allclose(jac, numerical, atol=1e-7)

    def test_spatial_probabilities_equal_existing_plugin(self):
        from pipeline.errors.detection_spatial_v1 import Error
        theta = [.1, .125, .15, .2, .5, .3]
        settings = f.parameters(theta, 'spatial_markov')
        error = Error(settings, SimpleNamespace(seed=42, dt_s=.01))
        states, expected, ranges, bearings = [], [], [], []
        for i in range(200):
            radius, angle = 10. + i/3, (i % 40) - 20.
            rads = math.radians(angle)
            target = dict(id=1, true=dict(x=radius*math.cos(rads), y=radius*math.sin(rads)),
                          true_range=radius, seen=True, log={})
            error.perceive(i*10, i*.1, dict(x=0., y=0., heading=0.), [target])
            states.append(bool(target['log']['missed']))
            expected.append(1-target['log']['p_detect'])
            ranges.append(radius)
            bearings.append(angle)
        d = state_frame(states)
        d['range_m'], d['bearing_deg'] = ranges, bearings
        np.testing.assert_allclose(f.probabilities(theta, 'spatial_markov', d), expected, atol=1e-12)

    def test_fixed_markov_recovers_synthetic_parameters(self):
        rng = np.random.default_rng(42)
        p, q = .2, .25
        states = np.empty(30000, bool)
        u = rng.random(len(states))
        states[0] = u[0] < p
        for i in range(1, len(states)):
            states[i] = u[i] >= q if states[i-1] else u[i] < p*q/(1-p)
        d = state_frame(states)
        result = f.fit(d, 'fixed_markov')
        self.assertTrue(result['optimizer_success'])
        np.testing.assert_allclose(result['theta'], [p, q], atol=.02)
        fixed = f.free_probabilities([p, q], 'fixed_markov', d)
        np.testing.assert_allclose(fixed, p, atol=1e-12)


if __name__ == '__main__':
    unittest.main()
