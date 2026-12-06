"""Error plugins: the registry, settings, the plugin chain and the frame sequences."""
import csv
import json
import math
from pathlib import Path
import statistics
import tempfile
from types import SimpleNamespace
import unittest

from pipeline import errors, scenarios
from pipeline.config import validate
from pipeline.errors.frames import hold_per_step, iid_frames, markov_frames, markov_parameters, missed_steps, wrong_class_steps
from pipeline.errors import fitted
from pipeline.errors.ou import SIGMA_PER_MAE, CorrelatedRangeNoise, unit_samples

TARGET = {'id': 1, 'name': 'object_2'}
DT = 0.01
# ego at the origin at 20 m/s; both boxes 4 m x 2 m
EGO = [0.0, 0.0, 0.0, 0.0, 20.0, 20.0, 0.0, 0.0, 0.0, 0.0, 0.0, 4.0, 2.0, 1.5, 0.0]
REPLY = ('range', 'x', 'y', 'heading', 'speed', 'vx', 'vy', 'vz', 'ax', 'ay', 'az', 'length', 'width')


def longest_run(states):
    best = current = 0
    for state in states:
        current = current + 1 if state else 0
        best = max(best, current)
    return best


def config(entries, seed=0):
    return validate({'scenario': 'gidas_1549178', 'errors': entries, 'seed': seed})


def message(step, gap=30.0, speed=5.0, left=0.0, heading=0.0):
    """A bridge request as esmini writes it: time, object count, the observer, then every target. gap: centre distance
    ahead of the ego, left: centre distance to its left, heading: of the target, radians."""
    target = [gap, left, 0.0, heading, speed, speed, 0.0, 0.0, 0.0, 0.0, 0.0, 4.0, 2.0, 1.5, math.hypot(gap, left)]
    cells = [b'@@PB', b'S', (step * DT).hex().encode(), b'2', b'object_1', *(v.hex().encode() for v in EGO),
             b'object_2', *(v.hex().encode() for v in target)]
    return b'\t'.join(cells) + b'\n'


def reply(line):
    cells = line.rstrip(b'\n').split(b'\t')
    assert cells[:2] == [b'@@PB', b'R'] and len(cells) == 3 + len(REPLY), cells
    return int(cells[2]), dict(zip(REPLY, (float.fromhex(cell.decode()) for cell in cells[3:])))


class ChainRun:
    """A plugin chain fed with made-up esmini requests."""

    def __init__(self, entries, seed=0):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / 'applied.tsv'
        self.chain = errors.Chain(config(entries, seed), scenarios.get('gidas_1549178'), self.path)

    def step(self, step, **target):
        return reply(self.chain.answer(message(step, **target)))

    def log(self):
        self.chain.close()
        with self.path.open(encoding='utf-8') as stream:
            rows = list(csv.DictReader(stream, delimiter='\t'))
        self.folder.cleanup()
        return rows


class SeedScopeTests(unittest.TestCase):
    def test_each_scenario_gets_its_own_seed_unless_shared(self):
        def seeds(**extra):
            return [errors.plugin_seed(validate({'scenario': name, 'seed': 3, **extra}))
                    for name in ('gidas_1549178', 'gidas_1554254', 'gidas_1549178')]
        first, second, again = seeds()
        self.assertNotEqual(first, second)
        self.assertEqual(first, again)
        self.assertTrue(0 <= first <= 2147483647)
        self.assertEqual(seeds(seed_scope='shared'), [3, 3, 3])
        with self.assertRaises(ValueError):
            validate({'seed_scope': 'case'})

    def test_the_chain_draws_from_the_plugin_seed(self):
        entry = {'type': 'detection', 'miss_rate': 0.3, 'miss_mean_s': 0.2}
        for scope in ('scenario', 'shared'):
            c = validate({'scenario': 'gidas_1549178', 'errors': [entry], 'seed': 1, 'seed_scope': scope})
            chain = errors.Chain(c, scenarios.get('gidas_1549178'), Path(tempfile.gettempdir()) / f'seed_scope_{scope}.tsv')
            plugin = chain.plugins[0][1]
            chain.close()
            self.assertEqual(plugin.missed['object_2'], missed_steps(c['errors'][0], errors.plugin_seed(c), 1, DT, chain.steps))


class ZhuoMaPortTests(unittest.TestCase):
    """Counts from sensitivity_runs.csv of reports/aeb_markov_20261006 (commit 484675b): 200 frames, p=0.1."""

    def test_iid_matches_recorded_frames(self):
        for seed, dropped, longest in ((0, 25, 3), (1, 21, 2)):
            states = iid_frames(0.1, seed, TARGET['id'], 200)
            self.assertEqual((sum(states), longest_run(states)), (dropped, longest))

    def test_markov_matches_recorded_frames(self):
        cases = ((0.2, 0, 33, 11), (0.2, 1, 24, 13), (0.5, 0, 62, 53), (0.5, 1, 6, 6), (1.0, 0, 9, 9), (1.0, 1, 29, 29))
        for mean_s, seed, dropped, longest in cases:
            states = markov_frames(0.1, mean_s, 0.05, seed, TARGET['id'], 200)
            self.assertEqual((sum(states), longest_run(states)), (dropped, longest))

    def test_chain_parameters(self):
        enter, recover = markov_parameters(0.1, 0.5, 0.05)
        self.assertAlmostEqual(recover, 0.1)
        self.assertAlmostEqual(enter, 0.1 * 0.1 / 0.9)
        self.assertEqual(markov_parameters(0, 0.5, 0.05), (0.0, 1.0))
        with self.assertRaises(ValueError):
            markov_parameters(0.1, 0.01, 0.05)

    def test_realized_rate_and_duration_follow_settings(self):
        states = markov_frames(0.1, 0.5, 0.05, 3, TARGET['id'], 400000)
        runs = sum(1 for before, now in zip(states, states[1:]) if now and not before)
        self.assertAlmostEqual(sum(states) / len(states), 0.1, delta=0.01)
        self.assertAlmostEqual(sum(states) * 0.05 / runs, 0.5, delta=0.03)

    def test_frame_state_holds_between_frames(self):
        self.assertEqual(hold_per_step([True, False], 0.05, 0.01, 7), [True] * 5 + [False] * 2)

    def test_identification_stream_is_independent_of_detection(self):
        settings = {'miss_rate': 0.2, 'miss_model': 'markov', 'miss_mean_s': 0.5, 'sensor_period_s': 0.05,
                    'wrong_rate': 0.2, 'wrong_mean_s': 0.5}
        self.assertNotEqual(missed_steps(settings, 0, 1, DT, 1000), wrong_class_steps(settings, 0, 1, DT, 1000))


class OuTests(unittest.TestCase):
    def test_stationary_distribution_and_correlation(self):
        for interval in (0.1, 1.0):
            first, second = [], []
            for seed in range(6000):
                process = CorrelatedRangeNoise(seed, 0.5)
                first.append(process.sample(1, 0))
                second.append(process.sample(1, interval))
            self.assertAlmostEqual(statistics.mean(second), 0, delta=0.04)
            self.assertAlmostEqual(statistics.pvariance(second), 1, delta=0.06)
            self.assertAlmostEqual(statistics.correlation(first, second), math.exp(-interval / 0.5), delta=0.03)

    def test_a_second_object_does_not_change_the_first(self):
        alone, together = CorrelatedRangeNoise(42, 0.5), CorrelatedRangeNoise(42, 0.5)
        for step in range(30):
            time = step * DT
            if step >= 10:
                together.sample(2, time)
            self.assertEqual(alone.sample(1, time), together.sample(1, time))


class SettingsTests(unittest.TestCase):
    def test_registry_finds_every_plugin_and_no_helper(self):
        self.assertEqual(set(errors.all_plugins()), {'box', 'classify', 'detection', 'detection_spatial_v1', 'fitted', 'identification', 'ou',
                                                         'size', 'size_bearing', 'template'})

    def test_defaults_are_filled_in(self):
        entries = config([{'type': 'detection'}, {'type': 'size', 'name': 'big', 'scale': 2}])['errors']
        self.assertEqual(entries[0], {'type': 'detection', **errors.all_plugins()['detection'].SETTINGS})
        self.assertEqual(entries[1], {'type': 'size', 'name': 'big', 'scale': 2.0, 'bias_m': 0.0})
        self.assertIsInstance(entries[1]['scale'], float)

    def test_defaults_are_neutral(self):
        detection, identification = config([{'type': 'detection'}, {'type': 'identification'}])['errors']
        self.assertFalse(any(missed_steps(detection, 0, 1, DT, 1000)))
        self.assertFalse(any(wrong_class_steps(identification, 0, 1, DT, 1000)))

    def test_rejects_bad_entries(self):
        for bad in (None, {}, [{}], [{'type': 'gauss'}], [{'type': 'size', 'nope': 1}], [{'type': 'size', 'scale': 0}],
                    [{'type': 'size', 'scale': True}], [{'type': 'size', 'scale': float('nan')}],
                    [{'type': 'detection', 'miss_model': 'gauss'}], [{'type': 'detection', 'miss_mean_s': 0.01}],
                    [{'type': 'detection', 'sensor_period_s': 0.015}], [{'type': 'detection', 'lost_target': 'hold'}],
                    [{'type': 'detection', 'lost_target_motion': 'frozen'}],
                    [{'type': 'detection', 'lost_target': 'predict', 'lost_target_distance': 'frozen_object'}],
                    [{'type': 'ou', 'zero_range_m': 100}], [{'type': 'ou', 'correlation_time_s': 0}],
                    [{'type': 'size'}, {'type': 'size'}], [{'type': 'size', 'name': 'a.b'}]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                config(bad)

    def test_the_same_type_twice_with_names(self):
        entries = config([{'type': 'template', 'name': 'a', 'sigma_m': 1}, {'type': 'template', 'name': 'b'}])['errors']
        self.assertEqual([entry['name'] for entry in entries], ['a', 'b'])

    def test_old_settings_point_to_errors(self):
        for raw in ({'uncertainty': 'distance_ou_range'}, {'range_factors': {}}, {'noise_reference_mae_pct': 5.0}):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, '"errors"'):
                validate(raw)


class ChainTests(unittest.TestCase):
    def test_neutral_plugin_changes_nothing(self):
        run = ChainRun([{'type': 'size'}])
        flags, seen = run.step(0)
        run.log()
        self.assertEqual(flags, errors.SEEN)
        self.assertEqual((seen['range'], seen['x'], seen['speed'], seen['length']), (30.0, 30.0, 5.0, 4.0))

    def test_ou_adds_the_scaled_sample(self):
        run = ChainRun([{'type': 'ou', 'mae_pct': 5.0}], seed=4)
        z = unit_samples(errors.plugin_seed(config([], 4)), 0.5, TARGET['id'], DT, 20)
        sigma = 100.0 * 5.0 / 100.0 * (30.0 - 3.0) / (100.0 - 3.0) * SIGMA_PER_MAE
        for step in (0, 7, 19):
            self.assertEqual(run.step(step)[1]['range'], 30.0 + sigma * z[step])
        rows = run.log()
        self.assertEqual(float(rows[1]['ou.z']), z[7])
        self.assertEqual(float(rows[1]['raw_range_m']), 30.0 + sigma * z[7])

    def test_ou_bias_follows_the_same_distance_law(self):
        z = unit_samples(errors.plugin_seed(config([], 4)), 0.5, TARGET['id'], DT, 20)
        share = (30.0 - 3.0) / (100.0 - 3.0)
        bias_only = ChainRun([{'type': 'ou', 'mae_pct': 0.0, 'bias_pct': 5.0}], seed=4)
        both = ChainRun([{'type': 'ou', 'mae_pct': 5.0, 'bias_pct': -2.0}], seed=4)
        for step in (0, 7, 19):
            self.assertAlmostEqual(bias_only.step(step)[1]['range'], 30.0 + 5.0 * share, places=12)
            self.assertAlmostEqual(both.step(step)[1]['range'], 30.0 - 2.0 * share + 5.0 * share * SIGMA_PER_MAE * z[step],
                                   places=12)

    def test_box_length_moves_the_ends_or_the_centre(self):
        neutral = ChainRun([{'type': 'box'}])
        centre = ChainRun([{'type': 'box', 'length_scale': 1.1, 'width_scale': 0.5}])
        near_end = ChainRun([{'type': 'box', 'length_scale': 1.1, 'keep': 'near_end'}])
        shorter = ChainRun([{'type': 'box', 'length_scale': 0.8, 'keep': 'near_end'}, {'type': 'size', 'bias_m': 1.0}])
        flags, seen = neutral.step(0)
        self.assertEqual((flags, seen['range'], seen['length'], seen['width']), (errors.SEEN, 30.0, 4.0, 2.0))
        flags, seen = centre.step(0)
        self.assertEqual(flags, errors.SEEN | errors.SIZE)
        self.assertEqual((seen['range'], seen['length'], seen['width']), (30.0, 4.0 * 1.1, 1.0))
        # The end facing the ego stays at 30 - 2 m: the centre is half the new length behind it.
        flags, seen = near_end.step(0)
        self.assertEqual(flags, errors.SEEN | errors.SIZE)
        self.assertAlmostEqual(seen['range'] - seen['length'] / 2.0, 28.0, places=12)
        self.assertAlmostEqual(shorter.step(0)[1]['range'], 30.0 - 0.4 + 1.0, places=12)
        self.assertAlmostEqual(float(near_end.log()[0]['box.range_shift_m']), 0.2, places=12)
        for run in (neutral, centre, shorter):
            run.log()

    def test_identification_replaces_size_on_wrong_frames(self):
        entries = [{'type': 'identification', 'wrong_rate': 0.5, 'wrong_scale': 2.0, 'wrong_mean_s': 0.2},
                   {'type': 'size', 'bias_m': 1.0}]
        run, wrong = ChainRun(entries, seed=2), wrong_class_steps(config(entries, 2)['errors'][0], errors.plugin_seed(config(entries, 2)), 1, DT, 300)
        for step in range(300):
            self.assertEqual(run.step(step)[1]['range'], 60.0 if wrong[step] else 31.0)
        rows = run.log()
        self.assertEqual([row['class_correct'] == '0' for row in rows], wrong)
        self.assertTrue(any(wrong) and not all(wrong))

    def test_detection_hides_the_target_on_missed_steps(self):
        entry = {'type': 'detection', 'miss_rate': 0.3, 'miss_mean_s': 0.2}
        run, missed = ChainRun([entry], seed=1), missed_steps(config([entry], 1)['errors'][0], errors.plugin_seed(config([entry], 1)), 1, DT, 300)
        flags = [run.step(step)[0] for step in range(300)]
        self.assertEqual([not flag & errors.SEEN for flag in flags], missed)
        self.assertTrue(any(missed))
        self.assertEqual([row['valid'] == '0' for row in run.log()], missed)

    def test_prediction_moves_the_last_range_on(self):
        entry = {'type': 'detection', 'miss_rate': 0.3, 'miss_mean_s': 0.2, 'lost_target': 'predict',
                 'lost_target_motion': 'frozen'}
        run, missed = ChainRun([entry], seed=1), missed_steps(config([entry], 1)['errors'][0], errors.plugin_seed(config([entry], 1)), 1, DT, 1000)
        first = missed.index(True, missed.index(False))
        self.assertLess(first, 150)
        for step in range(first):
            run.step(step, gap=30.0 - 0.15 * step)
        # While lost, the true target stops; the controller still gets its old speed and closing.
        flags, seen = run.step(first, gap=29.0, speed=0.0)
        self.assertEqual(flags & (errors.SEEN | errors.MOVING), errors.SEEN | errors.MOVING)
        self.assertEqual(seen['speed'], 5.0)
        self.assertAlmostEqual(seen['range'], 30.0 - 0.15 * (first - 1) - 15.0 * DT, places=9)
        self.assertEqual(run.log()[-1]['predicted'], '1')

    def test_plugins_stack_in_order_with_their_own_streams(self):
        both = ChainRun([{'type': 'template', 'name': 'a', 'sigma_m': 0.5}, {'type': 'template', 'name': 'b', 'sigma_m': 0.5}])
        only = ChainRun([{'type': 'template', 'name': 'a', 'sigma_m': 0.5}])
        for step in range(5):
            both.step(step)
            only.step(step)
        both_rows, only_rows = both.log(), only.log()
        self.assertEqual([row['a.error_m'] for row in both_rows], [row['a.error_m'] for row in only_rows])
        self.assertNotEqual(both_rows[0]['a.error_m'], both_rows[0]['b.error_m'])
        total = 30.0 + float(both_rows[0]['a.error_m']) + float(both_rows[0]['b.error_m'])
        self.assertAlmostEqual(float(both_rows[0]['raw_range_m']), total, places=12)

    def test_a_moved_position_wins_over_range(self):
        class Shift:
            def perceive(self, step, t, ego, targets):
                targets[0]['y'] = 1.0
        run = ChainRun([])
        run.chain.plugins = [('shift', Shift())]
        flags, seen = run.step(0)
        run.log()
        self.assertEqual(flags, errors.SEEN | errors.POSITION)
        self.assertEqual((seen['x'], seen['y']), (30.0, 1.0))


def fitted_file(folder, rows=(), runs=(1, 1, 1, 2, 10), p_miss=0.1, target=None):
    """A parameter file as fit-kradar writes it, with one profile "test": b 0.2 m, spread 0.5 m, 80% of it OU.
    target: the target_offset block, left out when None."""
    shape = {'cell': 'all', 'b_m': 0.2, 'sd_m': 0.5, 'sigma_ou_m': 0.5 * math.sqrt(0.8), 'tau_s': 1.0, 'p_miss': p_miss}
    profile = {'frame_period_s': 0.1, 'cells': [shape, *rows], 'miss_runs_frames': list(runs)}
    if target is not None:
        profile['target_offset'] = target
    path = Path(folder) / 'parameters.json'
    path.write_text(json.dumps({'test': profile}), encoding='utf-8')
    return str(path)


def target_at(gap):
    """A target as the chain hands it to a plugin."""
    true = dict(zip(errors.STATE, [gap, 0.0, 0.0, 0.0, 5.0, 5.0, 0.0, 0.0, 0.0, 0.0, 0.0, 4.0, 2.0, 1.5]))
    return {'id': 1, 'name': 'object_2', 'true': true, 'true_range': gap, 'range': gap, **true, 'seen': True,
            'class_correct': True, 'predicted': False, 'log': {}}


class FittedTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def entry(self, **settings):
        return {'type': 'fitted', 'parameters': fitted_file(self.folder.name, **settings.pop('file', {})),
                'profile': 'test', **settings}

    def test_error_holds_for_a_frame_and_adds_up(self):
        run = ChainRun([self.entry(misses=False)], seed=3)
        ranges = [run.step(step)[1]['range'] for step in range(25)]
        rows = run.log()
        self.assertEqual(len(set(ranges[:10])), 1)
        self.assertEqual(len(set(ranges[10:20])), 1)
        self.assertNotEqual(ranges[9], ranges[10])
        row = rows[12]
        error = 0.2 + 0.5 * math.sqrt(0.8) * float(row['fitted.z']) + 0.5 * math.sqrt(0.2) * float(row['fitted.w'])
        self.assertAlmostEqual(float(row['fitted.error_m']), error, places=12)
        self.assertAlmostEqual(float(row['raw_range_m']), 30.0 + error, places=12)
        self.assertEqual(row['fitted.missed'], '')

    def test_error_and_misses_follow_the_fitted_values(self):
        settings = config([self.entry()], 1)['errors'][0]
        settings = {key: value for key, value in settings.items() if key != 'type'}
        run = SimpleNamespace(seed=1, dt_s=0.05, steps=40002, duration_s=2000.0, scenario='test', ego='object_1',
                              targets=[{'id': 1, 'name': 'object_2'}], label='fitted')
        plugin = fitted.Error(settings, run)
        error, missed = [], []
        for frame in range(20000):
            target = target_at(30.0)
            plugin.perceive(2 * frame, 0.1 * frame, {'speed': 10.0, 'length': 4.0}, [target])
            error.append(target['log']['error_m'])
            missed.append(not target['seen'])
        self.assertAlmostEqual(statistics.mean(error), 0.2, delta=0.06)
        self.assertAlmostEqual(statistics.stdev(error), 0.5, delta=0.04)
        self.assertAlmostEqual(statistics.correlation(error[:-1], error[1:]), 0.8 * math.exp(-0.1), delta=0.05)
        self.assertAlmostEqual(sum(missed) / len(missed), 0.1, delta=0.02)
        runs, length = [], 0
        for state in missed:
            if state:
                length += 1
            elif length:
                runs.append(length)
                length = 0
        self.assertEqual(set(runs[1:]), {1, 2, 10})

    def test_misses_use_the_detection_code_and_their_own_stream(self):
        file = {'p_miss': 0.4, 'runs': (3,)}
        vanish = ChainRun([self.entry(file=file)], seed=2)
        predict = ChainRun([self.entry(file=file, lost_target='predict')], seed=2)
        no_misses = ChainRun([self.entry(file=file, misses=False)], seed=2)
        flags = [(vanish.step(step)[0], predict.step(step)[0]) for step in range(400)]
        for step in range(400):
            no_misses.step(step)
        rows_vanish, rows_predict, rows_none = vanish.log(), predict.log(), no_misses.log()
        missed = [row['fitted.missed'] == '1' for row in rows_vanish]
        self.assertTrue(any(missed) and not all(missed))
        self.assertEqual([not seen & errors.SEEN for seen, _ in flags], missed)
        first_seen = missed.index(False)
        later = [step for step in range(first_seen, 400) if missed[step]]
        self.assertTrue(later)
        self.assertTrue(all(flags[step][1] & errors.SEEN and rows_predict[step]['predicted'] == '1' for step in later))
        self.assertEqual([row['fitted.error_m'] for row in rows_vanish], [row['fitted.error_m'] for row in rows_none])

    def test_range_condition_uses_the_band_of_the_true_range(self):
        bands = ({'cell': 'range 0-25 m', 'b_m': -1.0, 'sd_m': 0.0, 'p_miss': 0.0},
                 {'cell': 'range 25-45 m', 'b_m': 1.0, 'sd_m': 0.0, 'p_miss': 0.0})
        run = ChainRun([self.entry(file={'rows': bands}, condition='range')])
        for step, gap, seen in ((0, 30.0, 31.0), (1, 10.0, 9.0), (2, 100.0, 101.0)):
            self.assertAlmostEqual(run.step(step, gap=gap)[1]['range'], seen, places=12)
        run.log()

    def test_target_offset_holds_for_the_whole_run_and_replaces_b(self):
        target = {'min_frames': 20, 'offsets_m': [-1.0, 2.0], 'tau_s': 0.5, 'share_ou': 0.5,
                  'residual': {'all': {'rows': 10, 'sd_m': 0.0}}}
        seen = set()
        for seed in range(1, 30):
            run = ChainRun([self.entry(file={'target': target}, offset='target', misses=False)], seed=seed)
            ranges = {run.step(step)[1]['range'] for step in range(30)}
            rows = run.log()
            self.assertEqual(len(ranges), 1)                       # no spread left: the offset alone, all run
            offset = ranges.pop() - 30.0
            self.assertIn(round(offset, 9), (-1.0, 2.0))          # b 0.2 is not added
            self.assertAlmostEqual(float(rows[0]['fitted.offset_m']), offset, places=12)
            seen.add(round(offset, 9))
        self.assertEqual(seen, {-1.0, 2.0})

    def test_target_offset_uses_the_spread_around_the_track_means(self):
        target = {'min_frames': 20, 'offsets_m': [0.0], 'tau_s': 0.5, 'share_ou': 0.5,
                  'residual': {'all': {'rows': 10, 'sd_m': 0.3}}}
        run = ChainRun([self.entry(file={'target': target}, offset='target', misses=False)], seed=4)
        for step in range(25):
            run.step(step)
        row = run.log()[12]
        self.assertAlmostEqual(float(row['fitted.sigma_ou_m']), 0.3 * math.sqrt(0.5), places=12)
        self.assertAlmostEqual(float(row['fitted.sigma_white_m']), 0.3 * math.sqrt(0.5), places=12)
        self.assertEqual(float(row['fitted.bias_m']), 0.0)

    def test_fixed_offset_is_the_same_for_every_target_and_spread_scale_scales_the_rest(self):
        target = {'min_frames': 20, 'offsets_m': [-1.0, 2.0], 'tau_s': 0.5, 'share_ou': 0.5,
                  'residual': {'all': {'rows': 10, 'sd_m': 0.4}}}
        for seed in (1, 2, 3):
            run = ChainRun([self.entry(file={'target': target}, offset='fixed', offset_m=1.5, spread_scale=0.0,
                                       misses=False)], seed=seed)
            self.assertEqual({run.step(step)[1]['range'] for step in range(30)}, {31.5})
            run.log()
        run = ChainRun([self.entry(file={'target': target}, offset='fixed', offset_m=1.5, spread_scale=2.5,
                                   misses=False)], seed=1)
        for step in range(25):
            run.step(step)
        row = run.log()[12]
        self.assertAlmostEqual(float(row['fitted.sigma_ou_m']), 2.5 * 0.4 * math.sqrt(0.5), places=12)
        self.assertAlmostEqual(float(row['fitted.offset_m']), 1.5, places=12)

    def test_spread_scale_one_leaves_the_old_model(self):
        plain = ChainRun([self.entry(misses=False)], seed=3)
        scaled = ChainRun([self.entry(misses=False, spread_scale=1.0)], seed=3)
        self.assertEqual([plain.step(s)[1]['range'] for s in range(25)], [scaled.step(s)[1]['range'] for s in range(25)])
        plain.log()
        scaled.log()

    def test_offset_none_leaves_the_old_model(self):
        target = {'min_frames': 20, 'offsets_m': [5.0], 'tau_s': 0.5, 'share_ou': 0.5,
                  'residual': {'all': {'rows': 10, 'sd_m': 0.0}}}
        plain = ChainRun([self.entry(misses=False)], seed=3)
        with_block = ChainRun([self.entry(file={'target': target}, misses=False)], seed=3)
        self.assertEqual([plain.step(s)[1]['range'] for s in range(25)],
                         [with_block.step(s)[1]['range'] for s in range(25)])
        plain.log()
        with_block.log()

    def around_entry(self, cells=None, **settings):
        """Lead: b 0.2, spread 0.5. Other cars going the same way: b -1, spread 1 (half OU), p_miss 0.2 in runs of 4;
        oncoming: b -2, spread 1.5; across: b 0.3, spread 2. Lateral: lead b 0, spread 0.1; same way b 0.5, spread 0.2;
        oncoming b 0.6, spread 0.3; across b 0.7, spread 0.4. Factor from 60 deg on: 2."""
        path = Path(fitted_file(self.folder.name, **settings.pop('file', {})))
        profiles = json.loads(path.read_text(encoding='utf-8'))
        cells = cells or {}

        def table(b, sd, p_miss=0.0):
            return [{'cell': 'all', 'b_m': b, 'sd_m': sd, 'sigma_ou_m': sd * math.sqrt(0.5), 'tau_s': 2.0, 'p_miss': p_miss}]

        longitudinal = {'same_way': (-1.0, 1.0), 'oncoming': (-2.0, 1.5), 'across': (0.3, 2.0)}
        lateral = {'lead': (0.0, 0.1), 'same_way': (0.5, 0.2), 'oncoming': (0.6, 0.3), 'across': (0.7, 0.4)}
        classes = {kind: {'cells': table(b, sd, 0.2) + list(cells.get(kind, ())), 'miss_runs_frames': [4]}
                   for kind, (b, sd) in longitudinal.items()}
        profiles['test'].update(
            other_cars={'classes': classes, 'heading_cos_above': 0.7},
            lateral={kind: table(b, sd) for kind, (b, sd) in lateral.items()},
            angle_factor={'factor': 2.0, 'from_deg': 45.0, 'to_deg': 60.0})
        path.write_text(json.dumps(profiles), encoding='utf-8')
        return {'type': 'fitted', 'parameters': str(path), 'profile': 'test', **settings}

    def test_other_cars_use_their_own_values_and_the_lead_keeps_its(self):
        for left, car, bias in ((0.0, 'lead', 0.2), (1.9, 'lead', 0.2), (3.5, 'same_way', -1.0)):
            plain = ChainRun([self.around_entry(misses=False)], seed=3)
            around = ChainRun([self.around_entry(misses=False, other_cars='fitted')], seed=3)
            for step in range(50):
                plain.step(step, left=left)
                around.step(step, left=left)
            row, before = around.log()[12], plain.log()[12]
            self.assertEqual((row['fitted.car'], float(row['fitted.bias_m'])), (car, bias))
            self.assertEqual(row['fitted.error_m'] == before['fitted.error_m'], car == 'lead')
            if left == 0.0:         # straight ahead the longitudinal error is the range error
                self.assertAlmostEqual(float(row['raw_range_m']), float(before['raw_range_m']), places=9)
        behind = ChainRun([self.around_entry(misses=False, other_cars='fitted')], seed=3)
        behind.step(0, gap=-20.0)
        self.assertEqual(behind.log()[0]['fitted.car'], 'same_way')

    def test_other_cars_get_the_values_of_their_heading_class(self):
        cases = ((0.0, 'same_way', -1.0), (math.radians(44.0), 'same_way', -1.0), (math.radians(46.0), 'across', 0.3),
                 (math.pi / 2, 'across', 0.3), (-math.pi / 2, 'across', 0.3), (math.radians(136.0), 'oncoming', -2.0),
                 (math.pi, 'oncoming', -2.0))
        for heading, car, bias in cases:
            run = ChainRun([self.around_entry(misses=False, other_cars='fitted', lateral_error=True)], seed=3)
            run.step(0, left=3.5, heading=heading)
            row = run.log()[0]
            self.assertEqual((row['fitted.car'], float(row['fitted.bias_m'])), (car, bias))
        # In the ego's lane the nearest target is the lead whatever its heading, as in the fit.
        run = ChainRun([self.around_entry(misses=False, other_cars='fitted')], seed=3)
        run.step(0, left=0.5, heading=math.pi)
        self.assertEqual(run.log()[0]['fitted.car'], 'lead')
        # Without other_cars "fitted" every target has the lead's values.
        run = ChainRun([self.around_entry(misses=False, lateral_error=True)], seed=3)
        run.step(0, left=3.5, heading=math.pi)
        row = run.log()[0]
        self.assertEqual((row['fitted.car'], float(row['fitted.bias_m'])), ('lead', 0.2))

    def test_a_class_row_from_few_cars_gives_way_to_the_row_over_all_frames(self):
        def band(low, high, b, tracks):
            return {'cell': f'range {low}-{high} m', 'b_m': b, 'sd_m': 1.0, 'sigma_ou_m': 0.5, 'tau_s': 2.0, 'p_miss': 0.1,
                    'tracks': tracks}

        lead_rows = [{'cell': f'range {low}-{high} m', 'b_m': 0.2, 'sd_m': 0.5, 'p_miss': 0.1}
                     for low, high in ((0, 25), (25, 72))]
        cells = {kind: [band(0, 25, 5.0, fitted.MIN_TRACKS), band(25, 72, 7.0, fitted.MIN_TRACKS - 1)]
                 for kind in fitted.KINDS}
        entry = self.around_entry(cells=cells, file={'rows': lead_rows}, misses=False, other_cars='fitted',
                                  condition='range')
        for gap, bias in ((10.0, 5.0), (40.0, -1.0)):
            run = ChainRun([entry], seed=3)
            run.step(0, gap=gap, left=3.5)
            self.assertEqual(float(run.log()[0]['fitted.bias_m']), bias)

    def test_only_the_nearest_target_ahead_is_the_lead(self):
        targets = []
        for k, (x, y) in enumerate(((40.0, 0.0), (25.0, 1.0), (10.0, 4.0))):
            target = target_at(x)
            target['name'], target['true']['y'] = f'object_{k}', y
            targets.append(target)
        lead, bearings = fitted.lead_and_bearings({'x': 0.0, 'y': 0.0, 'heading': 0.0}, targets)
        self.assertEqual(lead, 'object_1')
        self.assertAlmostEqual(bearings['object_2'], math.degrees(math.atan2(4.0, 10.0)))
        # The ego turned left by 90 degrees: a target at +x is on its right.
        _, bearings = fitted.lead_and_bearings({'x': 0.0, 'y': 0.0, 'heading': math.pi / 2}, targets[:1])
        self.assertAlmostEqual(bearings['object_0'], -90.0)

    def test_the_reported_centre_is_the_true_one_plus_both_errors(self):
        for gap, left in ((30.0, 0.0), (30.0, 8.0), (5.0, -12.0), (-20.0, 3.0)):
            run = ChainRun([self.around_entry(misses=False, other_cars='fitted', lateral_error=True)], seed=3)
            seen = []
            for step in range(30):
                flags, values = run.step(step, gap=gap, left=left)
                self.assertTrue(flags & errors.POSITION)
                seen.append((values['x'], values['y']))
            for (x, y), row in zip(seen, run.log()):
                self.assertAlmostEqual(x - gap, float(row['fitted.error_m']), places=9)
                self.assertAlmostEqual(y - left, float(row['fitted.lateral_m']), places=9)
                self.assertAlmostEqual(math.hypot(x, y), float(row['raw_range_m']), places=9)

    def test_both_errors_follow_the_heading_of_the_ego(self):
        ego = {'x': 5.0, 'y': -2.0, 'heading': math.radians(120.0)}
        true = {'x': 9.0, 'y': 12.0}
        change, turn = fitted.displaced(ego, true, 0.7, -0.4)
        dx, dy = true['x'] - ego['x'], true['y'] - ego['y']
        angle, distance = math.atan2(dy, dx) + turn, math.hypot(dx, dy) + change
        mx, my = distance * math.cos(angle) - dx, distance * math.sin(angle) - dy
        c, s = math.cos(ego['heading']), math.sin(ego['heading'])
        self.assertAlmostEqual(c * mx + s * my, 0.7, places=12)
        self.assertAlmostEqual(c * my - s * mx, -0.4, places=12)

    def test_angle_factor_rises_from_45_to_60_degrees_and_stays(self):
        for degrees, factor in ((44.0, 1.0), (45.0, 1.0), (48.0, 1.2), (-52.5, 1.5), (60.0, 2.0), (170.0, 2.0)):
            x, y = 12.0 * math.cos(math.radians(degrees)), 12.0 * math.sin(math.radians(degrees))
            values = {}
            for on in (False, True):
                run = ChainRun([self.around_entry(misses=False, other_cars='fitted', lateral_error=True, angle_factor=on)],
                               seed=3)
                run.step(0, gap=x, left=y)
                row = run.log()[0]
                values[on] = float(row['fitted.error_m']) + 1.0, float(row['fitted.lateral_m']) - 0.5
            for k in (0, 1):
                self.assertAlmostEqual(values[True][k], factor * values[False][k], places=9)

    def test_other_cars_error_and_misses_follow_their_values(self):
        settings = config([self.around_entry(other_cars='fitted', lateral_error=True)], 1)['errors'][0]
        settings = {key: value for key, value in settings.items() if key != 'type'}
        run = SimpleNamespace(seed=1, dt_s=0.05, steps=40002, duration_s=2000.0, scenario='test', ego='object_1',
                              targets=[{'id': 1, 'name': 'object_2'}], label='fitted')
        plugin = fitted.Error(settings, run)
        error, lateral, missed = [], [], []
        for frame in range(20000):
            target = target_at(30.0)
            target['true']['y'] = 10.0
            plugin.perceive(2 * frame, 0.1 * frame, {'x': 0.0, 'y': 0.0, 'heading': 0.0, 'speed': 10.0, 'length': 4.0}, [target])
            error.append(target['log']['error_m'])
            missed.append(not target['seen'])
            lateral.append(target['log']['lateral_m'])
        self.assertAlmostEqual(statistics.mean(error), -1.0, delta=0.1)
        self.assertAlmostEqual(statistics.stdev(error), 1.0, delta=0.06)
        self.assertAlmostEqual(statistics.mean(lateral), 0.5, delta=0.03)
        self.assertAlmostEqual(statistics.stdev(lateral), 0.2, delta=0.02)
        self.assertAlmostEqual(sum(missed) / len(missed), 0.2, delta=0.02)

    def test_a_missed_frame_keeps_the_last_angle_error(self):
        run = ChainRun([self.around_entry(other_cars='fitted', lateral_error=True, lost_target='predict')], seed=2)
        angles = [(lambda seen: math.atan2(seen['y'], seen['x']))(run.step(step, left=8.0)[1]) for step in range(600)]
        missed = [row['fitted.missed'] == '1' for row in run.log()]
        start = missed.index(False)
        held = [step for step in range(start + 1, 600) if missed[step]]
        self.assertTrue(held)
        for step in held:
            self.assertAlmostEqual(angles[step], angles[step - 1], places=12)

    def test_around_settings_are_off_by_default_and_rejected_without_their_values(self):
        run = ChainRun([self.around_entry()], seed=3)
        flags = [run.step(step, left=8.0)[0] for step in range(30)]
        self.assertFalse(any(flag & errors.POSITION for flag in flags))
        self.assertEqual({row['fitted.car'] + row['fitted.lateral_m'] for row in run.log()}, {''})
        for bad in ({'other_cars': 'fitted'}, {'lateral_error': True}, {'angle_factor': True}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                config([self.entry(**bad)])
        # A file from before the heading classes: one set of values for all other cars.
        old = self.around_entry(other_cars='fitted')
        profiles = json.loads(Path(old['parameters']).read_text(encoding='utf-8'))
        profiles['test']['other_cars'] = {'cells': profiles['test']['other_cars']['classes']['same_way']['cells'],
                                          'miss_runs_frames': [4]}
        Path(old['parameters']).write_text(json.dumps(profiles), encoding='utf-8')
        with self.assertRaises(ValueError):
            config([old])
        with self.assertRaises(ValueError):
            config([self.around_entry(other_cars='fitted', offset='fixed')])

    def test_frames_hidden_by_an_earlier_plugin_are_the_missed_frames(self):
        """detection_spatial_v1 before fitted with misses_from earlier_plugin: its missed frames, and none of the
        file's (p_miss 0.4), are what lost_target handles."""
        spatial = {'type': 'detection_spatial_v1', 'base_miss_rate': 0.3, 'miss_mean_s': 0.5, 'sensor_period_s': 0.1}
        for lost, seed in (('vanish', 4), ('predict', 4), ('vanish', 5), ('predict', 5)):
            entry = self.entry(file={'p_miss': 0.4}, misses_from='earlier_plugin', lost_target=lost)
            both, alone = ChainRun([spatial, entry], seed=seed), ChainRun([spatial], seed=seed)
            flags = []
            for step in range(1000):
                flags.append(both.step(step, gap=15.0)[0] & errors.SEEN)
                alone.step(step, gap=15.0)
            rows = both.log()
            hidden = [row['detection_spatial_v1.missed'] == '1' for row in alone.log()]
            self.assertEqual([row['detection_spatial_v1.missed'] == '1' for row in rows], hidden)
            self.assertEqual([row['fitted.missed'] == '1' for row in rows], hidden)
            self.assertGreater(sum(hidden), 50)
            self.assertLess(sum(hidden), 700)
            first_seen = hidden.index(False)
            for step in range(first_seen, 1000):
                if lost == 'vanish':
                    self.assertEqual(bool(flags[step]), not hidden[step])
                else:
                    self.assertTrue(flags[step])
                    self.assertEqual(rows[step]['predicted'] == '1', hidden[step])

    def test_misses_from_an_earlier_plugin_need_misses_on(self):
        with self.assertRaises(ValueError):
            config([self.entry(misses_from='earlier_plugin', misses=False)])
        with self.assertRaises(ValueError):
            config([self.entry(misses_from='later_plugin')])

    def test_rejects_missing_file_profile_or_row(self):
        for bad in ({'parameters': str(Path(self.folder.name) / 'none.json')}, {'profile': 'other'},
                    {'condition': 'fog'}, {'condition': 'dry'}, {'lost_target_motion': 'frozen'},
                    {'offset': 'target'}, {'offset': 'fixed'}, {'offset': 'per_frame'}, {'spread_scale': -1.0},
                    {'offset_m': 50.0}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                config([{**self.entry(), **bad}])


REPO = Path(__file__).resolve().parents[1]


def classify_file(folder, p_wrong=(0.0, 0.0, 0.5, 1.0)):
    """A parameter file with only what classify reads, profile "test"."""
    path = Path(folder) / 'classes.json'
    curve = {'ratio_edges': [1.0, 1.1, 1.2], 'p_wrong': list(p_wrong)}
    path.write_text(json.dumps({'test': {'frame_period_s': 0.1, 'class_from_size': curve}}), encoding='utf-8')
    return str(path)


class ClassifyTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def entry(self):
        return {'type': 'classify', 'parameters': classify_file(self.folder.name), 'profile': 'test'}

    def test_class_follows_the_length_ratio_and_changes_nothing_else(self):
        for scale, share in ((1.0, 0.0), (1.15, 0.5), (1.25, 1.0)):
            box = {'type': 'box', 'length_scale': scale, 'keep': 'near_end'}
            with_class, without = ChainRun([box, self.entry()], seed=5), ChainRun([box], seed=5)
            for step in range(1200):
                self.assertEqual(with_class.step(step), without.step(step))
            rows = with_class.log()
            without.log()
            wrong = [row['classify.wrong'] == '1' for row in rows]
            self.assertEqual(wrong, [row['class_correct'] == '0' for row in rows])
            self.assertTrue(all(len(set(wrong[k:k + 10])) == 1 for k in range(0, 1200, 10)))  # one draw per frame
            self.assertAlmostEqual(sum(wrong) / len(wrong), share, delta=0.12)

    def test_missed_frames_keep_the_last_measured_class(self):
        run = ChainRun([{'type': 'box', 'length_scale': 1.15, 'keep': 'near_end'},
                        {'type': 'detection', 'miss_rate': 0.3, 'lost_target': 'predict'}, self.entry()], seed=7)
        for step in range(1200):
            run.step(step)
        rows = run.log()
        measured = [row['classify.measured'] == '1' for row in rows]
        first = measured.index(True)
        self.assertTrue(all(row['classify.wrong'] == '0' for row in rows[:first]))
        kept, last = 0, None
        for row, now in zip(rows[first:], measured[first:]):
            if now:
                last = row['classify.wrong']
            else:
                self.assertEqual(row['classify.wrong'], last)
                kept += 1
        self.assertGreater(kept, 50)

    def test_rejects_missing_curve_or_profile(self):
        for bad in ({'profile': 'other'}, {'parameters': fitted_file(self.folder.name)}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                config([{**self.entry(), **bad}])


WIDTH_LAW = ('width_mu', 'width_sigma_ref', 'width_sigma_log')


class UnitTests(unittest.TestCase):
    """The perception unit (docs/UNIT.md): detection_spatial_v1, fitted, then size_bearing with keep near_end, then
    classify."""

    def test_size_and_class_leave_the_gap_of_detection_and_fitted_alone(self):
        entries = json.loads((REPO / 'configs' / 'unit_kradar.json').read_text(encoding='utf-8'))['errors']
        self.assertEqual([entry['type'] for entry in entries], ['detection_spatial_v1', 'fitted', 'size_bearing', 'classify'])
        lengths, predicted = set(), 0
        for seed in (1, 2, 3):
            whole, alone = ChainRun(entries, seed), ChainRun(entries[:2], seed)
            for step in range(800):
                gap = 45.0 - 0.05 * step
                flags_whole, seen_whole = whole.step(step, gap=gap)
                flags_alone, seen_alone = alone.step(step, gap=gap)
                self.assertEqual(flags_whole & errors.SEEN, flags_alone & errors.SEEN)
                # The gap to the near end (centre range - half the length) is what HiDrive reacts to.
                self.assertAlmostEqual(seen_whole['range'] - seen_whole['length'] / 2.0,
                                       seen_alone['range'] - seen_alone['length'] / 2.0, places=9)
                self.assertEqual(seen_whole['speed'], seen_alone['speed'])
                lengths.add(seen_whole['length'])
            predicted += sum(row['predicted'] == '1' for row in whole.log())
            alone.log()
        self.assertGreater(len(lengths), 100)      # the size error is on
        self.assertGreater(predicted, 0)           # and missed frames are predicted

    def test_size_still_moves_the_range_when_the_target_is_turned(self):
        """size_bearing runs after fitted and changes the range; the lateral error must not drop that."""
        entries = json.loads((REPO / 'configs' / 'unit_kradar.json').read_text(encoding='utf-8'))['errors']
        entries = entries[1:]           # without the detection plugin: every frame is seen
        entries[0].update(other_cars='fitted', lateral_error=True, angle_factor=True, misses=False, misses_from='fitted')
        whole, alone = ChainRun(entries, 1), ChainRun(entries[:1], 1)
        shifts = set()
        for step in range(300):
            place = {'gap': 45.0 - 0.1 * step, 'left': 0.5}
            (_, seen), (_, seen_alone) = whole.step(step, **place), alone.step(step, **place)
            moved = math.hypot(seen['x'], seen['y']) - math.hypot(seen_alone['x'], seen_alone['y'])
            along = place['gap'] / math.hypot(place['gap'], place['left'])
            self.assertAlmostEqual(moved, (seen['length'] - 4.0) / 2.0 * along, places=9)
            self.assertAlmostEqual(math.atan2(seen['y'], seen['x']), math.atan2(seen_alone['y'], seen_alone['x']), places=12)
            shifts.add(round(moved, 6))
        whole.log()
        alone.log()
        self.assertGreater(len(shifts), 100)

    def test_unit_files_use_the_fitted_size_settings(self):
        parameters = json.loads((REPO / 'pipeline' / 'kradar' / 'parameters.json').read_text(encoding='utf-8'))
        grid = json.loads((REPO / 'experiments' / 'unit_kradar.json').read_text(encoding='utf-8'))
        single = json.loads((REPO / 'configs' / 'unit_kradar.json').read_text(encoding='utf-8'))['errors']
        self.assertEqual({group['name'] for group in grid['groups']}, {'asf', 'pvrcnn', 'l4dr'})
        for group in grid['groups']:
            profile, settings = group['name'], group['set']
            self.assertEqual((settings['errors.fitted.profile'], settings['errors.classify.profile']), (profile, profile))
            for key, value in parameters[profile]['lead_size']['size_bearing'].items():
                self.assertEqual(settings[f'errors.size_bearing.{key}'], value, f'{profile} {key}')
        unit = {entry['type']: entry for entry in single}
        width = json.loads((REPO / 'docs' / 'calibration' / 'size_bearing_lead_20261203.json')
                           .read_text(encoding='utf-8'))['lead'][unit['fitted']['profile']]
        for key, value in parameters[unit['fitted']['profile']]['lead_size']['size_bearing'].items():
            # since 2026-12-03 the width follows Yecheng Wang's fit, which grows with distance
            expected = width[key] if key in WIDTH_LAW else value
            self.assertEqual(unit['size_bearing'][key], expected, key)

    def test_unit_detection_is_the_spatial_markov_fit_of_the_same_detector(self):
        """Zhuo Ma's K-Radar refit of 2026-12-04 (docs/KRADAR_DETECTION_FIT_20261204.md), copied from
        feature/esmini-perception 5ebbfb5; her 2026-12-01 fit stays for the record of unit_kradar_spatial."""
        single = json.loads((REPO / 'configs' / 'unit_kradar.json').read_text(encoding='utf-8'))['errors']
        unit = {entry['type']: entry for entry in single}
        self.assertEqual((unit['fitted']['misses_from'], unit['fitted'].get('misses', True)), ('earlier_plugin', True))
        folder = REPO / 'docs' / 'calibration' / 'kradar_detection_partial_20261204'
        for profile in ('asf', 'pvrcnn', 'l4dr'):
            values = json.loads((folder / f'{profile}_parameters.json').read_text(encoding='utf-8'))
            config([{'type': 'detection_spatial_v1', **values}])            # every fitted value is a valid setting
            if profile == unit['fitted']['profile']:
                self.assertEqual({key: value for key, value in unit['detection_spatial_v1'].items() if key != 'type'}, values)
        old = REPO / 'docs' / 'calibration' / 'kradar_fn_corrected_20261201' / 'fit'
        for profile in ('asf', 'pvrcnn', 'l4dr'):
            fit = json.loads((old / f'{profile}_fit.json').read_text(encoding='utf-8'))
            self.assertEqual(fit['selected_by_validation'], 'spatial_markov')
            config([{'type': 'detection_spatial_v1', **fit['fits']['spatial_markov']['parameters']}])

    def test_spatial_unit_grid_is_the_unit_of_each_detector(self):
        """experiments/unit_kradar_spatial.json (the run of 2026-12-03 morning): per detector her detection values, the
        fitted size settings of lead_size and the same profile in every part."""
        from pipeline import grid as grids
        parameters = json.loads((REPO / 'pipeline' / 'kradar' / 'parameters.json').read_text(encoding='utf-8'))
        grid = json.loads((REPO / 'experiments' / 'unit_kradar_spatial.json').read_text(encoding='utf-8'))
        single = json.loads((REPO / 'configs' / 'unit_kradar.json').read_text(encoding='utf-8'))['errors']
        folder = REPO / 'docs' / 'calibration' / 'kradar_fn_corrected_20261201' / 'fit'
        self.assertEqual([group['name'] for group in grid['groups']], ['no_error', 'asf', 'pvrcnn', 'l4dr'])
        seen = set()
        for job in grids.expand({**grid, 'scenarios': ['gidas_1549178']}):
            entries = job['config']['errors']
            if job['group'] == 'no_error':
                self.assertEqual(entries, [])
                continue
            if job['group'] in seen:
                continue
            seen.add(job['group'])
            unit = {entry['type']: entry for entry in entries}
            self.assertEqual(list(unit), ['detection_spatial_v1', 'fitted', 'size_bearing', 'classify'])
            values = json.loads((folder / f'{job["group"]}_fit.json').read_text(encoding='utf-8'))
            for key, value in values['fits']['spatial_markov']['parameters'].items():
                self.assertEqual(unit['detection_spatial_v1'][key], value, f'{job["group"]} {key}')
            self.assertEqual((unit['fitted']['profile'], unit['classify']['profile']), (job['group'], job['group']))
            self.assertEqual((unit['fitted']['misses_from'], unit['fitted']['misses']), ('earlier_plugin', True))
            for key, value in parameters[job['group']]['lead_size']['size_bearing'].items():
                self.assertEqual(unit['size_bearing'][key], value, f'{job["group"]} {key}')
        self.assertEqual(seen, {'asf', 'pvrcnn', 'l4dr'})

    def test_width_unit_grid_is_the_spatial_unit_with_the_width_law(self):
        """experiments/unit_kradar_width.json: unit_kradar_spatial with the width of Yecheng Wang's lead fit
        (docs/calibration/size_bearing_lead_20261203.json); its pvrcnn group was configs/unit_kradar.json until the
        detection refit of 2026-12-04, and is it now apart from the detection values."""
        from pipeline import grid as grids
        spatial = json.loads((REPO / 'experiments' / 'unit_kradar_spatial.json').read_text(encoding='utf-8'))
        width = json.loads((REPO / 'experiments' / 'unit_kradar_width.json').read_text(encoding='utf-8'))
        law = json.loads((REPO / 'docs' / 'calibration' / 'size_bearing_lead_20261203.json')
                         .read_text(encoding='utf-8'))['lead']
        single = json.loads((REPO / 'configs' / 'unit_kradar.json').read_text(encoding='utf-8'))['errors']
        self.assertEqual(width['base'], spatial['base'])
        self.assertEqual([g['name'] for g in width['groups']], [g['name'] for g in spatial['groups']])
        for old, new in zip(spatial['groups'], width['groups']):
            changed = {key for key in new['set'] if new['set'][key] != old['set'].get(key)}
            if new['name'] == 'no_error':
                self.assertEqual(changed, set())
                continue
            self.assertEqual(changed, {f'errors.size_bearing.{key}' for key in WIDTH_LAW + ('parameter_source',)})
            for key in WIDTH_LAW:
                self.assertEqual(new['set'][f'errors.size_bearing.{key}'], law[new['name']][key])
        job = next(job for job in grids.expand({**width, 'scenarios': ['gidas_1549178']}) if job['group'] == 'pvrcnn')
        self.assertEqual(job['config']['errors'][1:], config(single)['errors'][1:])

    def test_refit_unit_grid_is_the_width_unit_with_her_new_detection(self):
        """experiments/unit_kradar_detection_1204.json: unit_kradar_width with Zhuo Ma's refit of 2026-12-04 per detector
        (docs/calibration/kradar_detection_partial_20261204); nothing else changes; its pvrcnn group is
        configs/unit_kradar.json."""
        from pipeline import grid as grids
        width = json.loads((REPO / 'experiments' / 'unit_kradar_width.json').read_text(encoding='utf-8'))
        refit = json.loads((REPO / 'experiments' / 'unit_kradar_detection_1204.json').read_text(encoding='utf-8'))
        folder = REPO / 'docs' / 'calibration' / 'kradar_detection_partial_20261204'
        single = json.loads((REPO / 'configs' / 'unit_kradar.json').read_text(encoding='utf-8'))['errors']
        self.assertEqual((refit['base'], refit['scenarios']), (width['base'], width['scenarios']))
        self.assertEqual([g['name'] for g in refit['groups']], [g['name'] for g in width['groups']])
        for old, new in zip(width['groups'], refit['groups']):
            self.assertEqual(new.get('seeds'), old.get('seeds'))
            self.assertEqual(set(new['set']), set(old['set']))
            changed = {key for key in new['set'] if new['set'][key] != old['set'][key]}
            self.assertTrue(all(key.startswith('errors.detection_spatial_v1.') for key in changed), new['name'])
            if new['name'] == 'no_error':
                self.assertEqual(changed, set())
                continue
            values = json.loads((folder / f'{new["name"]}_parameters.json').read_text(encoding='utf-8'))
            for key, value in values.items():
                self.assertEqual(new['set'][f'errors.detection_spatial_v1.{key}'], value, f'{new["name"]} {key}')
        jobs = list(grids.expand({**refit, 'scenarios': ['gidas_1549178']}))
        self.assertEqual(len(jobs), 31)
        job = next(job for job in jobs if job['group'] == 'pvrcnn')
        self.assertEqual(job['config']['errors'], config(single)['errors'])

    def test_spatial_detection_gives_its_base_rate_near_and_more_far_away(self):
        values = json.loads((REPO / 'docs' / 'calibration' / 'kradar_detection_partial_20261204' / 'pvrcnn_parameters.json')
                            .read_text(encoding='utf-8'))
        from pipeline.errors import detection_spatial_v1
        ego = {'x': 0.0, 'y': 0.0, 'heading': 0.0}
        for gap, share in ((15.0, values['base_miss_rate']), (50.0, values['base_miss_rate'] + 30.0 * values['range_slope_per_m'])):
            plugin = detection_spatial_v1.Error(values, SimpleNamespace(seed=6, dt_s=0.05))
            missed = []
            for frame in range(40000):
                target = target_at(gap)
                plugin.perceive(2 * frame, 0.1 * frame, ego, [target])
                missed.append(not target['seen'])
            self.assertAlmostEqual(sum(missed) / len(missed), share, delta=0.02)
            runs = [len(part) for part in ''.join('m' if m else ' ' for m in missed).split()]
            self.assertAlmostEqual(0.1 * sum(runs) / len(runs), values['miss_mean_s'], delta=0.12)


if __name__ == '__main__':
    unittest.main()
