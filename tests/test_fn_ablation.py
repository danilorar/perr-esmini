"""Spatial IID equivalence, seven-group design, evidence retention and pairing."""
import json
from pathlib import Path
import tempfile
import unittest

from pipeline.config import validate
from pipeline.fn_audit import audit_run, model_config, table_path
from pipeline.fn_validation import evaluate, plugin, replay_run
from pipeline.fn_ablation import (conditions, default_plan, jobs_for, effective_seed,
                                 compress_evidence, paired_interval, select_scenarios)
from pipeline.errors.frames import iid_frames


class SpatialIIDTests(unittest.TestCase):
    def test_zero_spatial_slopes_exactly_match_legacy_iid(self):
        c=dict(controller='hidrive',scenario='synthetic',seed=0,dt_s=.01,
               errors=[dict(type='detection_spatial_iid',range_slope_per_m=0,angle_slope_per_deg=0)])
        model=model_config(c)
        for ident in (1,4):
            for seed in (0,18,93):
                row=dict(object_id=ident,object_name=f'target{ident}',step=4995,
                         sample_range_m=80.,sample_bearing_deg=30.)
                error=plugin(model,[row],seed)
                flags=[evaluate(error,dict(row,step=i*5,time_s=i*.05))[0] for i in range(1000)]
                self.assertEqual(flags,iid_frames(.1,seed,ident,1000))

    def test_probability_changes_between_frames_but_is_held_within_frame(self):
        model=model_config(dict(controller='hidrive',seed=18,dt_s=.01,errors=[conditions()['C']]))
        row=dict(object_id=1,object_name='target',step=10,sample_range_m=20.,sample_bearing_deg=0.)
        error=plugin(model,[row],18)
        a=evaluate(error,dict(row,step=0,time_s=0))
        b=evaluate(error,dict(row,step=1,time_s=.01,sample_range_m=60.))
        c=evaluate(error,dict(row,step=5,time_s=.05,sample_range_m=60.))
        self.assertEqual(a,b)
        self.assertAlmostEqual(c[1]['local_miss_rate'],.2)
        self.assertEqual(c[1]['previous_detected'],'')

    def test_spatial_iid_trace_can_be_audited_and_replayed(self):
        from test_fn_audit import fixture
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            fixture(folder,controller='native_aeb',kind='detection_spatial_iid')
            self.assertEqual(audit_run(folder)['report']['status'],'passed')
            self.assertTrue(replay_run(folder)['report']['same_seed_flags_match'])

    def test_iid_does_not_accept_irrelevant_markov_duration(self):
        with self.assertRaisesRegex(ValueError,'unknown settings'):
            validate({'errors':[dict(type='detection_spatial_iid',miss_mean_s=.5)]})


class SevenGroupTests(unittest.TestCase):
    def test_groups_change_the_intended_factors_only(self):
        c=conditions()
        self.assertEqual(set(c),set('RABCDEF'))
        self.assertEqual(c['D']['recovery_range_decay_per_m'],0)
        self.assertGreater(c['D']['range_slope_per_m'],0)
        self.assertEqual(c['F']['range_slope_per_m'],0)
        self.assertGreater(c['F']['recovery_range_decay_per_m'],0)
        self.assertEqual(c['R']['base_miss_rate'],0)
        self.assertEqual(c['R']['angle_slope_per_deg'],0)

    def test_one_reference_and_complete_paired_repetitions(self):
        plan=default_plan(['rear_end_car_car_1549178'],3)
        jobs=jobs_for(plan)
        self.assertEqual(len(jobs),38)
        self.assertEqual(sum(j['group']=='R' for j in jobs),2)
        for rep in range(3):
            matching=[j for j in jobs if j['group']!='R' and j['replicate']==rep]
            self.assertEqual(len(matching),12)
            self.assertEqual(len({j['seed'] for j in matching}),1)
        self.assertNotEqual(effective_seed('case_a',0),effective_seed('case_b',0))

    def test_reject_unsupported_controller_or_duplicate_scenarios(self):
        p=default_plan(['rear_end_car_car_1549178'],1)
        p['controllers']=['example_aeb']
        with self.assertRaises(ValueError): jobs_for(p)
        p=default_plan(['rear_end_car_car_1549178']*2,1)
        with self.assertRaises(ValueError): jobs_for(p)

    def test_compression_keeps_native_audit_evidence(self):
        from test_fn_audit import fixture
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            fixture(folder,controller='native_aeb')
            (folder/'replay.dat').write_bytes(b'generated scratch recording')
            before=audit_run(folder)['report']['statistics']
            compress_evidence(folder)
            self.assertFalse((folder/'replay.dat').exists())
            self.assertTrue(table_path(folder,'truth.csv'))
            self.assertTrue(table_path(folder,'native/perceptions.csv'))
            after=audit_run(folder)
            self.assertEqual(after['report']['status'],'passed')
            self.assertEqual(before,after['report']['statistics'])

    def test_selection_excludes_zero_coverage_and_uses_only_baselines(self):
        rows=[]
        for i in range(17):
            scenario=f'rear_end_car_{"cyclist" if i%3==0 else "car"}_{i}'
            for controller in ('hidrive','native_aeb'):
                rows.append(dict(scenario=scenario,controller=controller,initial_contact=False,
                                 audit_status='passed',eligible_frames=0 if i==0 else 100,
                                 angle_active_frames=i*5,collision=bool(i%2)))
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            (folder/'preflight.json').write_text(json.dumps(dict(rows=rows,failures=[])))
            selected,detail=select_scenarios(folder,12)
            self.assertEqual(len(selected),12)
            self.assertNotIn('rear_end_car_cyclist_0',selected)
            self.assertTrue(all('controllers' in x for x in detail['selected']))
            self.assertGreaterEqual(sum('cyclist' in k for k in selected),4)

    def test_paired_interval_keeps_direction_and_zero_pairs(self):
        mean,lo,hi=paired_interval([0,0,1,1],resamples=100)
        self.assertEqual(mean,.5)
        self.assertLessEqual(lo,mean)
        self.assertGreaterEqual(hi,mean)
        self.assertEqual(paired_interval([0]*100),(0,0,0))


if __name__=='__main__': unittest.main()
