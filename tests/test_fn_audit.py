"""FN audit denominators, corruption detection, censoring and offline reproduction."""
import csv
import gzip
import json
import math
from pathlib import Path
import tempfile
import unittest

from pipeline import fn_audit as audit
from pipeline.fn_validation import evaluate, fixed_geometry, plugin, replay_run


def write_table(path, rows, delimiter=','):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), delimiter=delimiter)
        writer.writeheader()
        writer.writerows(rows)


def configuration(kind='detection_spatial_v1', controller='hidrive', **settings):
    return dict(controller=controller, scenario='synthetic_fixture', seed=18, dt_s=.01,
                errors=[dict(type=kind, **settings)])


def fixture(folder, controller='hidrive', eligible=None, kind='detection_spatial_v1', **settings):
    """A genuine plugin trace, with fabricated transport logs and no esmini execution."""
    c = configuration(kind, controller, **settings)
    model = audit.model_config(c)
    period = model['settings']['sensor_period_s']
    n = len(eligible) if eligible is not None else 20
    eligible = eligible if eligible is not None else [True]*n
    stride = round(period/c['dt_s'])
    target = 'entity_1' if controller == 'native_aeb' else 'object_2'
    base = dict(object_id=1, object_name=target, sample_range_m=30., sample_bearing_deg=12.)
    error = plugin(model, [dict(base, step=n*stride)], c['seed'])
    applied, raw_rows, inputs = [], [], []
    for frame in range(n):
        for j in range(stride):
            step = frame*stride+j
            t = round(step*c['dt_s'], 10)
            missed, log = evaluate(error, dict(base, time_s=t, step=step))
            applied.append(dict(time_s=t, object_name=target, true_range_m=30, raw_range_m=30,
                                valid=int(not missed), **{f'{kind}.{k}': v for k, v in log.items()}))
            if controller == 'native_aeb':
                seen = eligible[frame] and not missed
                inputs.append(dict(time_s=t, sequence=frame, measurement_time_s=frame*period,
                                   object_count=int(seen), track_id=1 if seen else ''))
                if j == 0:
                    raw_rows.append(dict(sequence=frame, measurement_time_s=frame*period,
                                         track_id=1 if eligible[frame] else '', raw_detected=int(eligible[frame]),
                                         observed=int(seen), dropped=int(eligible[frame] and missed)))
    (folder/'config.json').write_text(json.dumps(c))
    (folder/'summary.json').write_text(json.dumps(dict(status='completed', end_time_s=n*period-.02, end_reason='collision')))
    write_table(folder/'truth.csv', [dict(object_id=0, object_name='object_1'), dict(object_id=1, object_name='object_2')])
    write_table(folder/'perception_applied.tsv', applied, '\t')
    if controller == 'native_aeb':
        write_table(folder/'native/perceptions.csv', raw_rows)
        write_table(folder/'controller_input.csv', inputs)
    return c


def simple_frames(states, eligible=None, indices=None, exposure=.05):
    indices = indices if indices is not None else range(len(states))
    eligible = eligible if eligible is not None else [True]*len(states)
    return [dict(object_id=1, object_name='target', frame=i, time_s=i*.05, missed=bool(m),
                 eligible=e, observation_available=None if e is None else e and not m, exposure_s=exposure)
            for i, m, e in zip(indices, states, eligible)]


class AuditInputTests(unittest.TestCase):
    def test_multi_target_frames_are_not_collapsed_together(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            fixture(folder, base_miss_rate=0, range_slope_per_m=0, angle_slope_per_deg=0)
            path = folder/'perception_applied.tsv'
            rows = list(audit.table(path))
            write_table(path, rows+[dict(r, object_name='object_3') for r in rows], '\t')
            write_table(folder/'truth.csv', [dict(object_id=i, object_name=f'object_{i+1}') for i in range(3)])
            bundle = audit.audit_run(folder)
            self.assertEqual(bundle['report']['status'], 'passed')
            self.assertEqual(len(bundle['frames']), 40)
            self.assertEqual({r['object_id'] for r in bundle['frames']}, {1, 2})

    def test_collapse_control_steps_and_stop_at_collision_without_writes(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            fixture(folder)
            before = {p.name: p.read_bytes() for p in folder.iterdir()}
            bundle = audit.audit_run(folder)
            self.assertEqual(bundle['report']['status'], 'passed')
            self.assertEqual(len(bundle['frames']), 20)
            self.assertEqual(bundle['report']['duplicate_control_rows_collapsed'], 79)
            self.assertEqual(bundle['report']['window']['excluded_post_end_rows'], 1)
            self.assertAlmostEqual(bundle['frames'][-1]['exposure_s'], .03)
            self.assertEqual(before, {p.name: p.read_bytes() for p in folder.iterdir()})

    def test_native_eligibility_is_not_internal_state(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            eligible = [False]*4+[True]*8+[False]*8
            fixture(folder, 'native_aeb', eligible)
            bundle = audit.audit_run(folder)
            stats = bundle['report']['statistics']
            self.assertEqual(bundle['report']['status'], 'passed')
            self.assertEqual(stats['target_frames'], 20)
            self.assertEqual(stats['eligible_target_frames'], 8)
            self.assertEqual(stats['injected_missed_frames'], sum(r['missed'] for r in bundle['frames'][4:12]))
            self.assertTrue(all(not r['observation_available'] for r in bundle['frames'][:4]))
            self.assertEqual(bundle['frames'][4]['initialization'], '')  # FoV entry does not reset v1.

    def test_zero_eligible_frames_has_no_defined_injected_rate(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            fixture(folder, 'native_aeb', [False]*10)
            report = audit.audit_run(folder)['report']
            self.assertEqual(report['status'], 'passed')
            self.assertIsNone(report['statistics']['injected_miss_fraction'])
            self.assertTrue(any('Zero eligible' in w for w in report['warnings']))

    def test_missing_native_snapshot_is_unknown_not_outside_FoV(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            fixture(folder, 'native_aeb')
            path = folder/'native/perceptions.csv'
            rows = list(audit.table(path))
            write_table(path, [r for r in rows if r['sequence'] != '4'])
            bundle = audit.audit_run(folder)
            self.assertEqual(bundle['report']['status'], 'incomplete')
            self.assertIsNone(bundle['frames'][4]['eligible'])
            self.assertIsNone(bundle['report']['statistics']['eligible_target_frames'])
            self.assertIsNone(bundle['report']['statistics']['injected_miss_fraction'])
            self.assertEqual(bundle['report']['statistics']['known_eligible_target_frames'], 19)

    def test_compacted_native_run_remains_explicitly_incomplete(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            fixture(folder, 'native_aeb')
            (folder/'native/perceptions.csv').unlink()
            report = audit.audit_run(folder)['report']
            self.assertEqual(report['status'], 'incomplete')
            self.assertEqual(report['statistics']['unknown_eligibility_frames'], 20)
            self.assertIsNone(report['statistics']['injected_miss_fraction'])

    def test_gzip_inputs_and_legacy_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            fixture(folder)
            path = folder/'perception_applied.tsv'
            with gzip.open(path.with_suffix('.tsv.gz'), 'wb') as stream:
                stream.write(path.read_bytes())
            path.unlink()
            report = audit.audit_run(folder)['report']
            self.assertEqual(report['status'], 'passed')
            self.assertIn('perception_applied.tsv.gz', report['input_sha256'])
            self.assertTrue(report['model']['defaulted_settings'])

    def test_corrupt_cached_probability_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            fixture(folder)
            path = folder/'perception_applied.tsv'
            rows = list(audit.table(path))
            rows[2]['detection_spatial_v1.p_detect'] = '0.123'
            write_table(path, rows, '\t')
            report = audit.audit_run(folder)['report']
            self.assertEqual(report['status'], 'failed')
            self.assertIn('inconsistent_frame_repetition', [i['code'] for i in report['issues']])

    def test_corrupt_random_result_and_previous_state_are_detected(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            fixture(folder)
            path = folder/'perception_applied.tsv'
            rows = list(audit.table(path))
            for row in rows[10:15]:
                row['detection_spatial_v1.missed'] = str(1-int(row['detection_spatial_v1.missed']))
                row['valid'] = str(1-int(row['valid']))
            write_table(path, rows, '\t')
            report = audit.audit_run(folder)['report']
            codes = {i['code'] for i in report['issues']}
            self.assertIn('random_sequence_mismatch', codes)
            self.assertIn('previous_state_mismatch', codes)

    def test_native_cached_controller_corruption_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            fixture(folder, 'native_aeb')
            path = folder/'controller_input.csv'
            rows = list(audit.table(path))
            rows[1].update(track_id='999', object_count='1')
            write_table(path, rows)
            report = audit.audit_run(folder)['report']
            self.assertIn('controller_frame_not_held', [i['code'] for i in report['issues']])

    def test_native_wrong_measurement_time_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            fixture(folder, 'native_aeb')
            path = folder/'controller_input.csv'
            rows = list(audit.table(path))
            rows[0]['measurement_time_s'] = '0.05'
            write_table(path, rows)
            report = audit.audit_run(folder)['report']
            self.assertIn('controller_frame_time_mismatch', [i['code'] for i in report['issues']])

    def test_reject_ambiguous_scope_and_nonmonotonic_time(self):
        for config in (configuration('false_positive'), configuration(controller='example_aeb'),
                       configuration('detection', lost_target='predict')):
            with self.assertRaises(ValueError):
                audit.model_config(config)
        config = configuration()
        config['errors'].append(dict(type='ou'))
        with self.assertRaises(ValueError):
            audit.model_config(config)
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            fixture(folder)
            path = folder/'perception_applied.tsv'
            rows = list(audit.table(path))
            rows[1]['time_s'] = rows[0]['time_s']
            write_table(path, rows, '\t')
            with self.assertRaisesRegex(ValueError, 'Non-increasing'):
                audit.audit_run(folder)

    def test_output_cannot_overwrite_source_or_existing_result(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            fixture(folder)
            bundle = audit.audit_run(folder)
            with self.assertRaisesRegex(ValueError, 'outside'):
                audit.write_bundle(bundle, folder/'audit', forbidden=folder)
            with self.assertRaisesRegex(ValueError, 'already exists'):
                audit.write_bundle(bundle, folder)


class CensoringTests(unittest.TestCase):
    def test_initial_final_and_complete_episodes(self):
        rows = simple_frames([1, 1, 0, 1, 1, 0, 1])
        bouts = [b for b in audit.episodes(rows, .05, 'collision') if b['scope']=='internal']
        self.assertEqual([(b['left_censored'], b['right_censored'], b['complete']) for b in bouts],
                         [(True, False, False), (False, False, True), (False, True, False)])
        self.assertAlmostEqual(bouts[1]['duration_s'], .1)
        self.assertEqual(bouts[-1]['end_reason'], 'collision')

    def test_FoV_exit_censors_injected_episode_without_ending_internal_episode(self):
        rows = simple_frames([0, 1, 1, 1, 1, 0], [True, True, False, False, True, True])
        bouts = audit.episodes(rows, .05, 'run_end')
        internal = [b for b in bouts if b['scope']=='internal']
        eligible = [b for b in bouts if b['scope']=='eligible']
        self.assertEqual(len(internal), 1)
        self.assertTrue(internal[0]['complete'])
        self.assertEqual(len(eligible), 2)
        self.assertEqual(eligible[0]['end_reason'], 'left_eligible_region')
        self.assertTrue(eligible[0]['right_censored'])
        self.assertTrue(eligible[1]['left_censored'])

    def test_gap_is_not_a_recovery_and_first_detection_is_censored(self):
        rows = simple_frames([0, 1, 1, 0], indices=[0, 1, 4, 5])
        bouts = [b for b in audit.episodes(rows, .05, 'run_end') if b['scope']=='internal']
        self.assertEqual(bouts[0]['end_reason'], 'log_gap')
        self.assertTrue(bouts[1]['left_censored'])
        spells = audit.first_detections(simple_frames([1, 1, 1], [False, True, True]))
        self.assertTrue(spells[0]['right_censored'])
        self.assertTrue(spells[0]['entry_observed'])
        self.assertIsNone(spells[0]['delay_s'])


class ModelValidationTests(unittest.TestCase):
    def test_frame_hold_initialization_and_history_gap(self):
        model = audit.model_config(configuration())
        row = dict(object_id=1, object_name='target', sample_range_m=25., sample_bearing_deg=0., step=30)
        error = plugin(model, [row], 18)
        first, first_log = evaluate(error, dict(row, step=0, time_s=0))
        held, held_log = evaluate(error, dict(row, step=1, time_s=.01, sample_range_m=60.))
        self.assertEqual((first, first_log), (held, held_log))
        _, resumed = evaluate(error, dict(row, step=10, time_s=.1))
        self.assertEqual(resumed['previous_detected'], '')
        self.assertAlmostEqual(resumed['p_detect'], 1-resumed['local_miss_rate'])

    def test_moving_geometry_marginals_follow_recursion(self):
        model = audit.model_config(configuration(recovery_range_decay_per_m=.04))
        rows = [dict(object_id=1, object_name='target', step=i*5, time_s=i*.05,
                     sample_range_m=60-i*2., sample_bearing_deg=15.) for i in range(20)]
        expected, q = [], None
        for row in rows:
            p = audit.parameters(model, row['sample_range_m'], row['sample_bearing_deg'])
            q = p['local_miss_rate'] if q is None else (1-q)*p['alpha']+q*(1-p['beta'])
            expected.append(q)
        counts = [0]*len(rows)
        for seed in range(1500):
            error = plugin(model, rows, seed)
            for i, row in enumerate(rows):
                counts[i] += evaluate(error, row)[0]
        for n, q in zip(counts, expected):
            self.assertLessEqual(abs(n/1500-q), 6*math.sqrt(q*(1-q)/1500))

    def test_spatial_formula_and_underflow_are_explicit(self):
        model = audit.model_config(configuration(recovery_range_decay_per_m=math.log(2)/10))
        p = audit.parameters(model, 60, 0)
        self.assertAlmostEqual(p['local_miss_rate'], .2)
        self.assertAlmostEqual(p['local_mean_miss_s'], 8)
        self.assertAlmostEqual(p['beta'], .05/8)
        p = audit.parameters(model, 1e6, 180)
        self.assertTrue(p['probability_at_cap'])
        self.assertTrue(p['duration_unbounded'])
        self.assertIsNone(p['local_mean_miss_s'])

    def test_same_seed_replays_all_existing_FN_models(self):
        for kind, settings in [('detection_spatial_v1', {}), ('detection', {'miss_rate':.2, 'miss_model':'iid'}),
                               ('detection', {'miss_rate':.2, 'miss_model':'markov'})]:
            with self.subTest(kind=kind, settings=settings), tempfile.TemporaryDirectory() as d:
                folder = Path(d)
                fixture(folder, kind=kind, **settings)
                report = replay_run(folder)['report']
                self.assertEqual(report['status'], 'passed')
                self.assertTrue(report['same_seed_flags_match'])

    def test_new_seed_differences_are_not_reproduction_failures(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            fixture(folder)
            replay = replay_run(folder, seed=17)
            report = replay['report']
            self.assertEqual(report['status'], 'passed')
            self.assertIsNone(report['same_seed_flags_match'])
            self.assertEqual(report['mode'], 'new_seed_frozen_geometry')
            self.assertEqual(report['model']['seed'], 17)
            length = 0
            for row in replay['frames']:
                length = length+1 if row['missed'] else 0
                self.assertEqual(row['internal_miss_run_frames'], length)

    def test_spatial_zero_terms_degenerate_to_fixed_markov(self):
        c = configuration(range_slope_per_m=0, angle_slope_per_deg=0)
        model = audit.model_config(c)
        row = dict(object_id=1, object_name='target', sample_range_m=20., sample_bearing_deg=0., step=9995)
        error = plugin(model, [row], 18)
        flags = [evaluate(error, dict(row, step=i*5, time_s=i*.05))[0] for i in range(2000)]
        self.assertEqual(flags, audit.markov_frames(.1, .5, .05, 18, 1, 2000))

    def test_fixed_geometry_statistics_and_zero_rate(self):
        config = configuration(base_miss_rate=.2, miss_mean_s=.1, range_slope_per_m=0, angle_slope_per_deg=0)
        report = fixed_geometry(config, frames=6000, seeds=4)['report']
        self.assertEqual(report['status'], 'passed')
        self.assertAlmostEqual(report['estimated_mean_miss_s'], .1, delta=.01)
        zero = configuration(base_miss_rate=0, range_slope_per_m=0, angle_slope_per_deg=0)
        self.assertEqual(fixed_geometry(zero, frames=100, seeds=2)['report']['status'], 'passed')

    def test_insufficient_duration_validation_is_inconclusive(self):
        config = configuration(miss_mean_s=20.)
        self.assertEqual(fixed_geometry(config, frames=5, seeds=1)['report']['status'], 'inconclusive')


if __name__ == '__main__':
    unittest.main()
