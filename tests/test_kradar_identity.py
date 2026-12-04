"""Identity evidence must not turn a nearby or competing box into a detection."""
import unittest

import numpy as np
import pandas as pd

from pipeline.calibration.identity import TRACKERS, associate
from pipeline.calibration import kradar as k


def streams(n=3):
    r = pd.DataFrame([dict(reference_row=i, recording_id='r', frame_idx=i,
                          track_id='truth', class_name='Sedan', x=20., y=0., z=0.,
                          yaw=0., length=4., width=2., height=2.) for i in range(n)])
    d = r.drop(columns='reference_row').copy()
    d['candidate_row'] = range(n)
    d['track_id'] = [f'box{i}' for i in range(n)]
    d['confidence'] = .9
    for col in TRACKERS:
        d[col] = col + ':1'
    return r, d


class IdentityTests(unittest.TestCase):
    def test_class_and_dimensions_are_separate_from_detection(self):
        r, d = streams()
        d['class_name'] = 'BusOrTruck'
        d.loc[1, ['length', 'width']] = [20., 8.]
        out, evidence, _ = associate(r, d)
        self.assertEqual(out.missed.tolist(), [False, False, False])
        self.assertEqual(out.class_correct.tolist(), [False, False, False])
        self.assertEqual(out.association_status.iloc[1], 'temporal_supported_match')
        self.assertAlmostEqual(out.dlength.iloc[1], 16.)
        self.assertEqual(len(evidence), 1)
        self.assertLess(out.match_iou.iloc[1], .5)

    def test_large_position_error_retained_when_temporally_supported(self):
        r, d = streams()
        d.loc[1, 'x'] += 10.
        out, evidence, _ = associate(r, d)
        self.assertFalse(out.missed.iloc[1])
        self.assertEqual(out.center_error_m.iloc[1], 10.)
        self.assertEqual(out.match_iou.iloc[1], 0.)
        self.assertEqual(evidence.left_frame.tolist(), [0])
        self.assertEqual(evidence.right_frame.tolist(), [2])

    def test_no_tracker_or_no_second_anchor_is_unresolved(self):
        for variant in ('missing_tracker', 'no_later_anchor', 'disagreement'):
            r, d = streams()
            d.loc[1, 'x'] += 10.
            if variant == 'missing_tracker':
                d = d.drop(columns=TRACKERS[0])
            elif variant == 'no_later_anchor':
                d.loc[2, 'x'] += 10.
            else:
                d.loc[1, TRACKERS[1]] = 'different'
            out, evidence, _ = associate(r, d)
            self.assertTrue(pd.isna(out.missed.iloc[1]))
            self.assertEqual(out.association_status.iloc[1], 'unresolved_association')
            self.assertTrue(evidence.empty)

    def test_missing_export_is_not_filled_by_track_prediction(self):
        r, d = streams()
        d = d.drop(index=1)
        out, evidence, _ = associate(r, d)
        self.assertTrue(out.missed.iloc[1])
        self.assertEqual(out.association_status.iloc[1], 'no_exported_boxes')
        self.assertTrue(evidence.empty)

    def test_reference_gap_is_not_bridged(self):
        r, d = streams(4)
        r = r.drop(index=1)
        d.loc[[1, 2], 'x'] += 10.
        out, evidence, _ = associate(r, d)
        self.assertTrue(pd.isna(out.loc[out.frame_idx == 2, 'missed'].iloc[0]))
        self.assertTrue(evidence.empty)

    def test_duplicate_tracker_id_in_frame_blocks_recovery(self):
        r, d = streams()
        d.loc[1, 'x'] += 10.
        extra = d.iloc[[1]].copy()
        extra['candidate_row'] = 3
        extra['track_id'] = 'extra'
        extra['x'] = 100.
        d = pd.concat([d, extra], ignore_index=True)
        out, evidence, audit = associate(r, d)
        self.assertTrue(pd.isna(out.missed.iloc[1]))
        self.assertTrue(evidence.empty)
        self.assertEqual(audit['trackers'][TRACKERS[0]]['duplicate_frame_rows'], 2)

    def test_candidate_matching_another_reference_cannot_be_stolen(self):
        r, d = streams()
        d.loc[1, 'x'] += 10.
        other = r.iloc[[1]].copy()
        other['reference_row'] = 3
        other['track_id'] = 'other'
        other['x'] = 30.
        r = pd.concat([r, other], ignore_index=True)
        out, evidence, _ = associate(r, d)
        self.assertTrue(pd.isna(out.missed.iloc[1]))
        self.assertFalse(out.missed.iloc[3])
        self.assertTrue(evidence.empty)
        self.assertEqual(out.loc[out.candidate_row >= 0, 'candidate_row'].nunique(), 3)

    def test_all_reference_classes_compete_before_evaluation_mask(self):
        r, d = streams(1)
        r.loc[0, 'x'] = 21.
        other = r.iloc[[0]].copy()
        other['reference_row'] = 1
        other['track_id'] = 'pedestrian'
        other['class_name'] = 'Pedestrian'
        other['x'] = 20.
        out, _, _ = associate(pd.concat([r, other], ignore_index=True), d)
        self.assertTrue(pd.isna(out.missed.iloc[0]))
        self.assertFalse(out.missed.iloc[1])
        self.assertEqual(out.eligible.tolist(), [True, False])

    def test_long_interval_and_changed_reference_identity_are_not_bridged(self):
        r, d = streams(8)
        d.loc[1:6, 'x'] += 10.
        out, evidence, _ = associate(r, d, max_bridge_frames=5)
        self.assertEqual(int(out.missed.isna().sum()), 6)
        self.assertTrue(evidence.empty)
        r, d = streams()
        d.loc[1, 'x'] += 10.
        r.loc[2, 'track_id'] = 'different_truth'
        _, evidence, _ = associate(r, d)
        self.assertTrue(evidence.empty)

    def test_input_order_does_not_change_identity_decisions(self):
        r, d = streams()
        d.loc[1, 'width'] = 20.
        a, _, _ = associate(r, d)
        b, _, _ = associate(r.iloc[::-1], d.iloc[::-1])
        pd.testing.assert_frame_equal(a.sort_values('reference_row').reset_index(drop=True),
                                      b.sort_values('reference_row').reset_index(drop=True))

    def test_unresolved_labels_are_rejected_by_sequence_builder(self):
        r, d = streams()
        d.loc[1, 'x'] += 10.
        out, _, _ = associate(r, d, max_bridge_frames=0)
        with self.assertRaisesRegex(ValueError, 'Unresolved'):
            k.segments(out)


if __name__ == '__main__':
    unittest.main()
