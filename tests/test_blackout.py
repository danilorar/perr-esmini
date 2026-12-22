"""The blackout plugin: one fixed window, placed per scenario, handled like a detection miss."""
from types import SimpleNamespace
import unittest

from pipeline.config import validate
from pipeline.errors import blackout

DT = 0.01


def run(scenario='a', steps=500):
    return SimpleNamespace(seed=0, dt_s=DT, steps=steps, duration_s=steps * DT, scenario=scenario, ego='ego',
                           targets=[{'id': 1, 'name': 'lead'}], label='blackout')


def settings(**kw):
    return {**blackout.SETTINGS, **kw}


def target(range_m=30.0, speed=10.0):
    true = dict(x=range_m, y=0.0, z=0.0, heading=0.0, speed=speed, vx=speed, vy=0.0, vz=0.0, ax=0.0, ay=0.0, az=0.0,
                length=4.0, width=2.0, height=1.5)
    return {'id': 1, 'name': 'lead', 'true': true, 'true_range': range_m, 'range': range_m, 'seen': True,
            'bearing_error': 0.0, 'log': {}}


class BlackoutTests(unittest.TestCase):
    def lost_steps(self, s, r):
        return [i for i, x in enumerate(blackout.Error(s, r).missed['lead']) if x]

    def test_window_from_the_scenario_trigger(self):
        s = settings(start_s={'a': 2.0, 'b': 3.0}, start_from_trigger_s=-0.5, length_s=0.3)
        self.assertEqual(self.lost_steps(s, run('a')), list(range(150, 180)))
        self.assertEqual(self.lost_steps(s, run('b')), list(range(250, 280)))

    def test_zero_length_and_window_before_start(self):
        self.assertEqual(self.lost_steps(settings(start_s=1.0, length_s=0.0), run()), [])
        self.assertEqual(self.lost_steps(settings(start_s=0.5, start_from_trigger_s=-1.0, length_s=0.7), run()), list(range(0, 20)))

    def test_missing_scenario_is_an_error(self):
        with self.assertRaises(ValueError):
            blackout.check(settings(start_s={'b': 1.0}), run('a'))

    def test_vanish_hides_only_inside_the_window(self):
        e = blackout.Error(settings(start_s=1.0, length_s=0.5), run()); ego = {'speed': 20.0, 'length': 4.0}
        seen = []
        for step in (99, 100, 149, 150):
            t = target(); e.perceive(step, step * DT, ego, [t]); seen.append(t['seen'])
        self.assertEqual(seen, [True, False, False, True])

    def test_predict_moves_the_last_range_on(self):
        s = settings(start_s=1.0, length_s=0.5, lost_target='predict', lost_target_motion='frozen')
        e = blackout.Error(s, run()); ego = {'speed': 20.0, 'length': 4.0}
        e.perceive(99, 0.99, ego, [target(30.0)])
        t = target(25.0); e.perceive(149, 1.49, ego, [t])
        self.assertTrue(t['seen']); self.assertTrue(t['predicted'])
        self.assertAlmostEqual(t['range'], 30.0 - 10.0 * 0.5)  # closing 20 - 10 m/s for 0.5 s

    def test_config_with_a_real_scenario(self):
        c = validate({'scenario': 'ncap_ccrs_v30_i50', 'controller': 'hidrive',
                      'errors': [{'type': 'blackout', 'start_s': {'ncap_ccrs_v30_i50': 3.0}, 'length_s': 0.4}]})
        self.assertEqual(c['errors'][0]['length_s'], 0.4)


if __name__ == '__main__':
    unittest.main()
