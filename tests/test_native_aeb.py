"""Native AEB transport/cache checks and preservation of FP audit files."""
import csv
import gzip
from pathlib import Path
import tempfile
import unittest

from pipeline.config import validate
from pipeline.grid import compact
from pipeline.native_aeb import BINARY
from pipeline.run import run


def rows(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


class NativeConfigurationTests(unittest.TestCase):
    def test_native_sensor_period_is_explicit_and_consistent(self):
        with self.assertRaisesRegex(ValueError, 'same sensor_period'):
            validate({'controller':'native_aeb','errors':[{'type':'detection','sensor_period_s':0.05},
                                                        {'type':'false_positive','sensor_period_s':0.1}]})
        with self.assertRaisesRegex(ValueError, 'whole number'):
            validate({'controller':'native_aeb','dt_s':0.02})

    def test_grid_keeps_fp_and_controller_audits(self):
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)
            for name in ('false_positive_frames.tsv','false_positive_observations.tsv','controller_input.csv','control.csv'):
                (out/name).write_text('header\nsample\n')
            compact(out)
            for name in ('false_positive_frames.tsv','false_positive_observations.tsv','controller_input.csv','control.csv'):
                with gzip.open(out/(name+'.gz'),'rt') as stream:
                    self.assertEqual(stream.read(),'header\nsample\n')


@unittest.skipUnless(BINARY.is_file(), 'native AEB is not built; run: python -m pipeline setup-native-aeb')
class NativeInputTests(unittest.TestCase):
    def test_fp_works_without_initial_sensor_hit_and_holds_for_five_steps(self):
        c=validate({'controller':'native_aeb','scenario':'cut_in_1556273','seed':18,'errors':[
            {'type':'false_positive','birth_rate_per_s':20,'range_min_m':15,'range_max_m':20,
             'half_fov_deg':1,'mean_lifetime_s':1}]})
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)/'run';summary=run(c,out,plots=False)
            raw=rows(out/'native/perceptions.csv');inputs=rows(out/'controller_input.csv');control=rows(out/'control.csv')
            self.assertEqual(raw[0]['raw_detected'],'0')
            self.assertEqual(control[0]['aeb_active'],'1')
            self.assertGreaterEqual(int(control[0]['lead_id']),1_000_000_000)
            first=[r for r in inputs if r['sequence']=='0']
            self.assertEqual(len(first),5)
            self.assertEqual(len({(r['track_id'],r['x_m'],r['y_m'],r['measurement_time_s']) for r in first}),1)
            self.assertTrue(all(None not in row for row in inputs))
            self.assertFalse(summary['collision'])
            self.assertTrue(all(int(r['object_id'])<1_000_000_000 for r in rows(out/'truth.csv')))

    def test_empty_native_inputs_have_valid_csv_rows(self):
        c=validate({'controller':'native_aeb','scenario':'cut_in_1556273','seed':18})
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)/'run';run(c,out,plots=False)
            inputs=rows(out/'controller_input.csv')
            self.assertTrue(inputs)
            self.assertTrue(all(None not in row and row['object_count']=='0' and row['track_id']=='' for row in inputs))


if __name__ == '__main__':
    unittest.main()
