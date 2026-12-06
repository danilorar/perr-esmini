"""Independent checks of the validation math, censoring and actual plugin scheduling."""
import itertools
import math
from types import SimpleNamespace
import unittest

try:
    import numpy as np
    from pipeline.calibration import validate_spatial as v
    from pipeline.errors.detection_spatial_v1 import Error, SETTINGS
except ImportError:
    np = None


@unittest.skipIf(np is None, 'optional calibration dependencies not installed')
class SpatialValidationTests(unittest.TestCase):
    def settings(self, **overrides):
        return SETTINGS | dict(base_miss_rate=.1, sensor_period_s=.1, miss_mean_s=.5,
                               recovery_range_decay_per_m=.01, recovery_angle_decay_per_deg=.02) | overrides

    def test_constant_geometry_has_prescribed_stationary_share_and_duration(self):
        s = self.settings()
        p, a, b = v.theory(s, 30., 15.)
        self.assertAlmostEqual(float(p), .175)
        self.assertAlmostEqual(float(a/(a+b)), .175)
        self.assertAlmostEqual(float(.1/b), .5*math.exp(.3))
        zero = self.settings(base_miss_rate=0., range_slope_per_m=0., angle_slope_per_deg=0.)
        self.assertEqual(tuple(float(x) for x in v.theory(zero, 70., 60.)), (0., 0., 1.))

    def test_hinges_saturation_symmetry_and_nonzero_recovery_decay(self):
        s = self.settings()
        p, a, b = v.theory(s, [10., 20., 21., 200.], [0., 5., 5., 60.])
        np.testing.assert_allclose(p, [.1, .1, .1025, .5])
        np.testing.assert_allclose(v.theory(s, 35., -20.), v.theory(s, 35., 20.))
        self.assertTrue(np.all(np.diff(b) <= 0))
        self.assertTrue(np.all(a <= 1))

    def test_marginal_recursion_matches_enumeration_with_a_reset(self):
        p = np.array([.2, .3, .4, .1])
        a = np.array([.1, .2, .3, .4])
        b = np.array([.5, .4, .3, .2])
        initial = np.array([1, 0, 1, 0], bool)
        expected = np.zeros(4)
        total = 0.
        for path in itertools.product((0, 1), repeat=4):
            probability = 1.
            for i, y in enumerate(path):
                miss = p[i] if initial[i] else 1-b[i] if path[i-1] else a[i]
                probability *= miss if y else 1-miss
            expected += probability*np.array(path)
            total += probability
        self.assertAlmostEqual(total, 1.)
        np.testing.assert_allclose(v.marginal(p, a, b, initial), expected, atol=1e-14)

    def test_unknown_next_frame_is_not_a_recovery_or_age_exposure(self):
        # A complete two-frame miss, then a one-frame right-censored miss.
        y = np.array([0, 1, 1, 0, 1], bool)
        initial = np.array([1, 0, 0, 0, 0], bool)
        s = v.summarize(y, initial)
        c = v.counts(s)
        self.assertEqual((c['complete'], c['right_censored'], c['known_onset']), (1, 1, 2))
        np.testing.assert_array_equal(s[v.RISK][:3], [1, 1, 0])
        np.testing.assert_array_equal(s[v.EVENT][:3], [0, 1, 0])
        np.testing.assert_allclose(v.survival(s)[:4], [1, 1, 0, 0])
        np.testing.assert_array_equal(v.recovery_ages(y, initial), [0, 0, 1, 2, 0])

    def test_unknown_start_age_does_not_pollute_duration_survival(self):
        y = np.array([1, 1, 0, 0, 1, 0], bool)
        initial = np.array([1, 0, 0, 0, 0, 0], bool)
        s = v.summarize(y, initial)
        self.assertEqual(v.counts(s)['m_to_d'], 2)
        self.assertEqual(v.counts(s)['left_censored'], 1)
        self.assertEqual(v.counts(s)['known_onset'], 1)
        np.testing.assert_array_equal(s[v.RISK][:3], [1, 0, 0])
        self.assertEqual(v.metrics(s)['complete_single_fraction'], 1.)

    def test_segment_boundary_never_connects_two_miss_runs(self):
        y = np.array([0, 1, 1, 1, 0, 1], bool)
        initial = np.array([1, 0, 0, 1, 0, 0], bool)
        s = v.summarize(y, initial)
        c = v.counts(s)
        self.assertEqual((c['spells'], c['complete'], c['left_censored'], c['right_censored']), (3, 0, 1, 2))
        self.assertEqual((c['m_exposure'], c['m_to_d']), (2, 1))
        self.assertTrue(np.isnan(v.survival(s)[2]))  # no opportunity to observe recovery at age 2
        np.testing.assert_array_equal(v.recovery_ages(y, initial), [0, 0, 1, 0, 0, 0])

    def test_censoring_statistics_add_across_recordings(self):
        a = np.array([0, 1, 0, 1], bool)
        b = np.array([1, 0, 1, 1, 0], bool)
        ia, ib = np.array([1, 0, 0, 0], bool), np.array([1, 0, 0, 0, 0], bool)
        np.testing.assert_array_equal(v.summarize(np.r_[a, b], np.r_[ia, ib]),
                                      v.summarize(a, ia)+v.summarize(b, ib))

    def test_actual_plugin_matches_formula_and_resets_at_gaps(self):
        s = self.settings()
        r, a = np.array([10., 40., 25., 70.]), np.array([0., 15., -5., 60.])
        y, actual, reset = v.plugin_rollout(s, 9, r, a, frames=[2, 3, 7, 8], audit=True)
        np.testing.assert_array_equal(reset, [1, 0, 1, 0])
        p, enter, recover = v.theory(s, r, a)
        expected = np.where(reset, p, np.where(np.r_[False, y[:-1]], 1-recover, enter))
        np.testing.assert_allclose(actual, expected, atol=1e-14)

    def test_sensor_frame_is_held_despite_within_frame_geometry_change(self):
        s = self.settings()
        for dt in (.01, .02, .05):
            plugin = Error(s, SimpleNamespace(seed=42, dt_s=dt))
            original = None
            for step in range(round(.1/dt)):
                r = 10. if step == 0 else 100.
                target = dict(id=1, true=dict(x=r, y=0.), true_range=r, seen=True, log={})
                plugin.perceive(step, step*dt, dict(x=0., y=0., heading=0.), [target])
                if original is None:
                    original = target['log'].copy()
                self.assertEqual(target['log'], original)

    def test_mirrored_geometry_reuses_the_same_state_stream(self):
        r = np.linspace(10, 70, 200)
        a = np.linspace(0, 60, 200)
        np.testing.assert_array_equal(v.plugin_rollout(self.settings(), 7, r, a),
                                      v.plugin_rollout(self.settings(), 7, r, -a))

    def test_paired_recording_bootstrap_of_identical_outputs_has_zero_difference(self):
        initial = np.array([1, 0, 0, 0], bool)
        records = np.array([v.summarize([0, 1, 1, 0], initial), v.summarize([1, 0, 1, 0], initial)])
        result = v.bootstrap_comparison(records, records, repetitions=30)
        for entry in result.values():
            if entry['valid_replicates']:
                np.testing.assert_array_equal(entry['difference_95'], [0., 0.])


if __name__ == '__main__':
    unittest.main()
