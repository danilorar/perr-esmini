#!/usr/bin/env python3
"""Separate class/box errors from FN using conservative supplied-track evidence.

Produces nullable detection labels and auditable recovered pairs. Does not fit
parameters, interpolate detections, train/run trackers, or modify raw exports.
"""
import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.calibration import kradar as k
from pipeline.calibration.identity import TRACKERS, associate


def verify_evidence(reference, candidates, labels, evidence):
    """Independent row-by-row check of every recovered pair and its anchors."""
    rr = reference.set_index('reference_row', drop=False)
    dd = candidates.set_index('candidate_row', drop=False)
    ll = labels.set_index('reference_row', drop=False)
    r_lookup = {(row.recording_id, row.track_id, int(row.frame_idx)): row.reference_row
                for row in reference.itertuples(index=False)}
    for row in evidence.itertuples(index=False):
        ref, box = rr.loc[row.reference_row], dd.loc[row.candidate_row]
        assert ref.recording_id == box.recording_id and ref.frame_idx == box.frame_idx
        assert ll.loc[row.reference_row, 'association_status'] == 'temporal_supported_match'
        assert ll.loc[row.reference_row, 'missed'] == False
        assert float(k.ious(pd.DataFrame([ref]), pd.DataFrame([box]))[0, 0]) < .5
        for side in ('left', 'right'):
            a = rr.loc[getattr(row, side+'_reference_row')]
            b = dd.loc[getattr(row, side+'_candidate_row')]
            assert a.track_id == ref.track_id and a.recording_id == ref.recording_id
            assert a.frame_idx == b.frame_idx == getattr(row, side+'_frame')
            assert float(k.ious(pd.DataFrame([a]), pd.DataFrame([b]))[0, 0]) >= .7
            same_frame_r = reference[(reference.recording_id == a.recording_id)
                                     & (reference.frame_idx == a.frame_idx)]
            same_frame_d = candidates[(candidates.recording_id == b.recording_id)
                                      & (candidates.frame_idx == b.frame_idx)]
            assert int((k.ious(same_frame_r, pd.DataFrame([b])) >= .5).sum()) == 1
            assert int((k.ious(pd.DataFrame([a]), same_frame_d) >= .5).sum()) == 1
            assert all(b[col] == box[col] for col in TRACKERS)
        assert 1 <= row.right_frame-row.left_frame-1 <= 5
        for frame in range(row.left_frame, row.right_frame+1):
            assert (ref.recording_id, ref.track_id, frame) in r_lookup
            at = candidates[(candidates.recording_id == ref.recording_id)
                            & (candidates.frame_idx == frame)]
            ids = []
            for col in TRACKERS:
                same = at[at[col] == box[col]]
                assert len(same) == 1
                ids.append(int(same.candidate_row.iloc[0]))
            assert len(set(ids)) == 1
    found = labels[labels.candidate_row >= 0]
    assert not found.candidate_row.duplicated().any()
    assert len(evidence) == int(labels.association_status.eq('temporal_supported_match').sum())
    assert labels.loc[labels.association_status.eq('unresolved_association'), 'missed'].isna().all()
    return dict(recovered_rows_checked=len(evidence), one_to_one=True,
                anchors_and_continuity_checked=True, unresolved_not_binary=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    reference, detectors, hashes = k.load_inputs(ROOT)
    code = ['pipeline/calibration/identity.py', 'pipeline/calibration/kradar.py',
            'tools/audit_kradar_identity.py']
    hashes.update({p: k.sha256(ROOT/p) for p in code})
    k.dump(out/'input_and_code_hashes.json', hashes)
    k.dump(out/'protocol.json', dict(
        date='2026-12-04', scope='object availability, not class-sensitive benchmark FN',
        eligible_reference_classes=k.CLASSES, roi=k.ROI,
        matching_competition='all reference classes and positions before evaluation mask',
        geometric_association='class agnostic, BEV IoU >= 0.5, maximum cardinality then IoU',
        anchor_iou=.7, max_bridge_frames=5, period_s=k.PERIOD, trackers=TRACKERS,
        bridge='same reference at both unique anchors; every interior frame has a raw box '
               'and reference; three tracker IDs agree; no duplicate IDs or competing association',
        inference_status='track-supported inference, not independently labelled true identity',
        unresolved_policy='missed=null; reject binary calibration; never silently drop rows',
        no_export_policy='missed=true only where the frame has no exported candidates per README',
        thresholds_status='conservative analysis choices, not fitted to FN rate or controller results',
        no_parameter_fit=True, raw_inputs_unchanged=True))
    summary, verification = {}, {}
    legacy = ROOT/'output/kradar_fn_corrected_20261201'
    for name, candidates in detectors.items():
        print(f'{name}: associating {len(candidates)} raw boxes', flush=True)
        labels, evidence, audit = associate(reference, candidates)
        labels['split'] = labels.recording_id.map(k.make_split(reference.recording_id.unique()))
        labels.to_parquet(out/f'{name}_identity_labels.parquet', index=False)
        evidence.to_parquet(out/f'{name}_bridge_evidence.parquet', index=False)
        verification[name] = verify_evidence(reference, candidates, labels, evidence)
        e = labels[labels.eligible]
        recovered = e[e.association_status == 'temporal_supported_match'].copy()
        # Recovered raw observations are retained, including the actual bad dimensions/positions.
        for col in TRACKERS:
            recovered[col] = candidates.set_index('candidate_row')[col].reindex(recovered.candidate_row).to_numpy()
        recovered.to_parquet(out/f'{name}_recovered_observations.parquet', index=False)
        recovered.to_json(out/f'{name}_recovered_observations.json', orient='records', indent=2)
        counts = e.association_status.value_counts().to_dict()
        n = len(e)
        data = dict(rows=n, recordings=int(e.recording_id.nunique()),
                    status_counts={key:int(value) for key,value in counts.items()},
                    class_errors_among_associated=int(e.class_correct.eq(False).sum()),
                    baseline_unmatched=int(e.baseline_unmatched.sum()),
                    unmatched_after_recovery=int(e.unmatched_after_recovery.sum()),
                    baseline_unmatched_percent=float(100*e.baseline_unmatched.mean()),
                    unmatched_after_recovery_percent=float(100*e.unmatched_after_recovery.mean()),
                    recovered_rows=len(recovered),
                    recovered_center_error_m_quantiles=recovered.center_error_m.quantile([0,.5,.9,1]).to_dict(),
                    recovered_iou_quantiles=recovered.match_iou.quantile([0,.5,.9,1]).to_dict(),
                    unassigned_no_export_percent=100*counts.get('no_exported_boxes',0)/n,
                    unresolved_percent=100*counts.get('unresolved_association',0)/n,
                    tracker_audit=audit)
        historical_path = legacy/f'{name}_matches.parquet'
        if historical_path.exists():
            old = pd.read_parquet(historical_path)
            old = old[old.eligible].set_index('reference_row')
            assert set(old.index) == set(e.reference_row)
            data['legacy_same_class_unmatched'] = int(old.missed.sum())
            data['legacy_class_agnostic_unmatched'] = int(old.missed_class_agnostic.sum())
            data['recovered_previously_class_agnostic_unmatched'] = int(
                old.missed_class_agnostic.reindex(recovered.reference_row).sum())
        # True FN time distributions cannot be obtained by converting unknown labels to True.
        data['binary_fn_distribution_available'] = not bool(e.missed.isna().any())
        summary[name] = data
        print(f'{name}: recovered={len(recovered)}, unresolved={counts.get("unresolved_association",0)}', flush=True)
    after = {p:k.sha256(ROOT/p) for p in hashes}
    verification['inputs_and_analysis_code_unchanged'] = hashes == after
    if hashes != after:
        raise RuntimeError('Input or analysis code changed during audit')
    k.dump(out/'summary.json', summary)
    k.dump(out/'verification.json', verification)


if __name__ == '__main__':
    main()
