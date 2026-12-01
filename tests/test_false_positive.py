"""FP model statistics, observation contract, and compatibility with existing FN errors."""
import csv
import math
from pathlib import Path
import random
import statistics
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pipeline import errors, scenarios
from pipeline.config import validate
from pipeline.errors.false_positive import Error, SETTINGS, poisson
from pipeline.common import ESMINI
from pipeline.run import run


EGO = dict(x=0.0, y=0.0, z=0.0, heading=0.0)


def model(seed=18, **changes):
    settings = {**SETTINGS, **changes}
    return Error(settings, SimpleNamespace(seed=seed, dt_s=0.01, label='false_positive'))


def request(step, target=True):
    ego = [0.0] * 11 + [4.0, 2.0, 1.5, 0.0]
    other = [30.0, 0.0, 0.0, 0.0] + [0.0] * 7 + [4.0, 2.0, 1.5, 30.0]
    cells = [b'@@PB', b'S', (step * 0.01).hex().encode(), b'2' if target else b'1', b'object_1']
    cells += [x.hex().encode() for x in ego]
    if target:
        cells += [b'object_2', *(x.hex().encode() for x in other)]
    return b'\t'.join(cells) + b'\n'


class FalsePositiveTests(unittest.TestCase):
    def test_parameter_checks(self):
        for changes in ({'range_min_m': 80}, {'half_fov_deg': 0}, {'mean_lifetime_s': 0.02},
                        {'sensor_period_s': 0.015}, {'birth_rate_per_s': -1}, {'max_active': 1.5},
                        {'birth_rate_per_s': float('nan')}, {'max_active': True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate({'errors': [{'type': 'false_positive', **changes}]})
        for entries in ([{'type': 'false_positive'}, {'type': 'size'}],
                        [{'type': 'false_positive', 'name': 'a'}, {'type': 'false_positive', 'name': 'b'}]):
            with self.assertRaisesRegex(ValueError, 'generator must be last'):
                validate({'errors': entries})

    def test_unverified_controller_fp_is_rejected_but_zero_is_allowed(self):
        with self.assertRaisesRegex(ValueError, 'no verified dynamic FP'):
            validate({'controller': 'hidrive', 'errors': [{'type': 'false_positive', 'birth_rate_per_s': 1}]})
        validate({'controller': 'hidrive', 'errors': [{'type': 'false_positive', 'birth_rate_per_s': 0}]})

    def test_poisson_counts_mean_variance_and_zero_probability(self):
        rng = random.Random(8)
        self.assertEqual(poisson(0, rng), 0)
        for mean in (0.1, 3.0, 100.0):
            draws = [poisson(mean, rng) for _ in range(30000)]
            self.assertAlmostEqual(statistics.mean(draws), mean, delta=max(0.015, mean * 0.02))
            self.assertAlmostEqual(statistics.pvariance(draws), mean, delta=max(0.015, mean * 0.04))
            self.assertAlmostEqual(draws.count(0) / len(draws), math.exp(-mean), delta=0.01)

    def test_placement_uniform_by_area_rotates_with_ego(self):
        error = model(range_min_m=10.0, range_max_m=30.0, half_fov_deg=25.0)
        ego = {**EGO, 'x': 50.0, 'y': -10.0, 'heading': 1.2}
        radii_squared, bearings = [], []
        for _ in range(15000):
            obj = error.birth(ego, 0)
            self.assertTrue(error.in_roi(ego, obj))
            dx, dy = obj['x'] - ego['x'], obj['y'] - ego['y']
            radii_squared.append(dx * dx + dy * dy)
            bearings.append(math.atan2(dy, dx) - ego['heading'])
            self.assertIsNone(obj['true_id'])
        self.assertAlmostEqual(statistics.mean(radii_squared), 500.0, delta=8)
        self.assertAlmostEqual(statistics.mean(bearings), 0, delta=0.01)
        self.assertAlmostEqual(statistics.pvariance(bearings), math.radians(25) ** 2 / 3, delta=0.003)

    def test_frame_hold_and_world_static_motion(self):
        error = model(birth_rate_per_s=100.0, mean_lifetime_s=60)
        first, frame = error.generate(0, 0, EGO)
        self.assertTrue(first)
        moved, repeated = error.generate(1, 0.01, {**EGO, 'x': 1.0, 'heading': 0.1})
        self.assertIsNone(repeated)
        self.assertEqual([o['id'] for o in first], [o['id'] for o in moved])
        self.assertEqual([(o['x'], o['y']) for o in first], [(o['x'], o['y']) for o in moved])
        self.assertNotEqual(first[0]['range'], moved[0]['range'])
        self.assertEqual(first[0]['vx'], 0)
        self.assertEqual(frame['active'], len(first))
        with self.assertRaisesRegex(ValueError, 'consecutive'):
            error.generate(15, 0.15, EGO)

    def test_one_frame_lifetime_and_roi_exit(self):
        error = model(birth_rate_per_s=100, mean_lifetime_s=0.05)
        first, _ = error.generate(0, 0, EGO)
        next_frame, row = error.generate(5, 0.05, EGO)
        self.assertEqual(row['died_lifetime'], len(first))
        self.assertFalse(set(o['id'] for o in first) & set(o['id'] for o in next_frame))
        _, row = error.generate(10, 0.1, {**EGO, 'x': 10000})
        self.assertEqual(row['died_roi'], len(next_frame))

    def test_geometric_lifetimes_and_stationary_count(self):
        error = model(birth_rate_per_s=20.0, mean_lifetime_s=0.5, max_active=1000)
        starts, lifetimes, counts = {}, [], []
        for frame in range(15000):
            observations, row = error.generate(frame * 5, frame * 0.05, EGO)
            live = {o['id'] for o in observations}
            for ident in starts.keys() - live:
                lifetimes.append((frame - starts.pop(ident)) * 0.05)
            for obj in observations:
                starts.setdefault(obj['id'], frame)
            if frame > 100:
                counts.append(len(observations))
            self.assertEqual(row['capacity_rejections'], 0)
        self.assertAlmostEqual(statistics.mean(lifetimes), 0.5, delta=0.015)
        self.assertAlmostEqual(statistics.mean(counts), 20 * 0.5, delta=0.35)

    def test_capacity_is_explicit_and_reproducible(self):
        a, b = model(birth_rate_per_s=100.0, max_active=1), model(birth_rate_per_s=100.0, max_active=1)
        for step in range(200):
            left, record = a.generate(step, step * 0.01, EGO)
            self.assertEqual((left, record), b.generate(step, step * 0.01, EGO))
            self.assertLessEqual(len(left), 1)
            if record:
                self.assertEqual(record['sampled_births'], record['accepted_births'] + record['capacity_rejections'])
        self.assertGreater(a.describe()['totals']['capacity_rejections'], 0)
        self.assertNotEqual(model(seed=1, birth_rate_per_s=100).generate(0, 0, EGO),
                            model(seed=2, birth_rate_per_s=100).generate(0, 0, EGO))

    def test_zero_fp_preserves_fn_protocol_and_truth_log(self):
        with tempfile.TemporaryDirectory() as folder:
            c = validate({'seed': 18, 'errors': [{'type': 'detection_spatial_v1'}]})
            both = validate({**c, 'errors': c['errors'] + [{'type': 'false_positive'}]})
            a_path, b_path = Path(folder) / 'a.tsv', Path(folder) / 'b.tsv'
            a, b = errors.Chain(c, scenarios.get(c['scenario']), a_path), errors.Chain(both, scenarios.get(c['scenario']), b_path)
            try:
                for step in range(500):
                    self.assertEqual(a.answer(request(step)), b.answer(request(step)))
            finally:
                a.close(); b.close()
            self.assertEqual(a_path.read_bytes(), b_path.read_bytes())

    def test_fp_without_truth_targets_and_without_false_truth_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            c = validate({'controller': 'native_aeb', 'seed': 18,
                          'errors': [{'type': 'false_positive', 'birth_rate_per_s': 100}]})
            chain = errors.Chain(c, scenarios.get(c['scenario']), Path(folder) / 'applied.tsv')
            try:
                cells = chain.answer(request(0, target=False)).strip().split(b'\t')
                self.assertEqual(cells[:3], [b'@@PB', b'R', b'FP'])
                count = int(cells[3])
                self.assertGreater(count, 0)
                self.assertEqual(len(cells), 4 + 15 * count)
                self.assertGreaterEqual(int(cells[4]), 1_000_000_000)
                self.assertEqual(float.fromhex(cells[9].decode()), 0.0)  # speed
            finally:
                chain.close()
            self.assertEqual(len((Path(folder) / 'applied.tsv').read_text().splitlines()), 1)
            with (Path(folder) / 'false_positive_observations.tsv').open() as stream:
                rows = list(csv.DictReader(stream, delimiter='\t'))
            self.assertEqual(len(rows), count)
            self.assertTrue(all(row['true_id'] == '' and row['is_false_positive'] == '1' for row in rows))

    def test_enabled_fp_does_not_change_fn_draws_for_same_truth_input(self):
        with tempfile.TemporaryDirectory() as folder:
            c = validate({'controller': 'native_aeb', 'seed': 18, 'errors': [{'type': 'detection_spatial_v1'}]})
            both = validate({**c, 'errors': c['errors'] + [{'type': 'false_positive', 'birth_rate_per_s': 20}]})
            a = errors.Chain(c, scenarios.get(c['scenario']), Path(folder) / 'a.tsv')
            b = errors.Chain(both, scenarios.get(c['scenario']), Path(folder) / 'b.tsv')
            try:
                for step in range(500):
                    self.assertEqual(a.answer(request(step)).strip().split(b'\t'),
                                     b.answer(request(step)).strip().split(b'\t')[:16])
            finally:
                a.close(); b.close()


@unittest.skipUnless(ESMINI.is_file(), 'esmini is not built; run: python -m pipeline setup')
class FalsePositiveIntegrationTests(unittest.TestCase):
    def test_zero_fp_preserves_both_controllers(self):
        with tempfile.TemporaryDirectory() as folder:
            for controller in ('hidrive', 'native_aeb'):
                base = validate({'controller': controller, 'seed': 18,
                                 'errors': [{'type': 'detection_spatial_v1'}]})
                zero = validate({**base, 'errors': base['errors'] + [{'type': 'false_positive'}]})
                a, b = Path(folder) / f'{controller}_base', Path(folder) / f'{controller}_zero'
                run(base, a, plots=False)
                run(zero, b, plots=False)
                for name in ('ego.csv', 'truth.csv', 'metrics.csv', 'observations.csv', 'perception_applied.tsv'):
                    self.assertEqual((a / name).read_bytes(), (b / name).read_bytes(), (controller, name))

    def test_only_fp_observations_trigger_native_aeb_without_adding_truth_objects(self):
        # Hide real observations in the test harness only. Do not change production FN limits.
        class HideTruth:
            def perceive(self, step, t, ego, targets):
                for target in targets:
                    target['seen'] = False

        class HiddenChain(errors.Chain):
            def __init__(self, *args):
                super().__init__(*args)
                self.plugins.insert(0, ('test_hide_truth', HideTruth()))

        def rows(path, delimiter=','):
            with path.open() as stream:
                return list(csv.DictReader(stream, delimiter=delimiter))

        with tempfile.TemporaryDirectory() as folder, patch('pipeline.run.errors.Chain', HiddenChain):
            for controller in ('native_aeb',):
                base = validate({'controller': controller, 'seed': 18,
                                 'errors': [{'type': 'template', 'sigma_m': 0}]})
                with_fp = validate({**base, 'errors': base['errors'] + [{
                    'type': 'false_positive', 'birth_rate_per_s': 20, 'mean_lifetime_s': 1.0,
                    'range_min_m': 15, 'range_max_m': 20, 'half_fov_deg': 1}]})
                a, b = Path(folder) / f'{controller}_hidden', Path(folder) / f'{controller}_fp'
                hidden, fp = run(base, a, plots=False), run(with_fp, b, plots=False)
                self.assertIsNone(hidden['first_brake_time_s'])
                self.assertIsNotNone(fp['first_brake_time_s'])
                self.assertLess(fp['first_brake_time_s'], 0.5)
                self.assertTrue(all(row['valid'] == '0' for row in rows(b / 'perception_applied.tsv', '\t')))
                observations = rows(b / 'false_positive_observations.tsv', '\t')
                self.assertTrue(observations)
                names = {row['object_name'] for row in observations}
                self.assertFalse(names & {row['object_name'] for row in rows(b / 'truth.csv')})
                self.assertTrue(all(not row['collision_ids'] for row in rows(b / 'ego.csv')))
                self.assertTrue(any(int(row['lead_id']) >= 1_000_000_000 and row['aeb_active'] == '1'
                                    for row in rows(b / 'control.csv')))
                self.assertTrue(any(row['is_false_positive'] == '1' for row in rows(b / 'controller_input.csv')))


if __name__ == '__main__':
    unittest.main()
