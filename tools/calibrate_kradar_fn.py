#!/usr/bin/env python3
"""Reproducible, offline FN calibration of the 2026-11-25 corrected exports."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage', choices=['match', 'fit'])
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--bootstrap', type=int, default=100)
    args = p.parse_args()
    from pipeline.calibration import kradar as k
    out = args.output.resolve()
    if args.stage == 'match':
        out.mkdir(parents=True, exist_ok=False)
        r, candidates, sources = k.load_inputs(ROOT)
        inventory, frames = k.inventory(r, candidates)
        split = k.make_split(r.recording_id.unique())
        k.dump(out / 'input_hashes.json', sources)
        k.dump(out / 'inventory.json', inventory)
        k.dump(out / 'split.json', split)
        k.dump(out / 'protocol.json', dict(
            corrected_set='2026-11-25', reference='P3', scope='detection/FN only',
            period_s=k.PERIOD, roi=k.ROI, classes=k.CLASSES,
            roi_status='analysis choice, actual detector ROIs unavailable',
            roi_source='https://github.com/kaist-avelab/K-Radar/blob/main/docs/detection.md',
            frame_policy='reference-present frames; absent candidate rows = zero exported boxes per README',
            frame_completeness='no independent per-frame inference manifest',
            tracking='P3 reference track_id only; gaps/ROI exits break segments',
            matching='same class; BEV IoU >= 0.5; maximum cardinality then IoU',
            confidence=.3, sensitivity_iou=[.3, .7], sensitivity_confidence=[.5, .7],
            z_policy='no shifts in primary BEV; PV-RCNN++ only -0.70 m diagnostic',
            split_seed=20261201, split_unit='recording',
            detector_training_overlap='unknown', reference_independence='unknown',
            model_hinges=dict(range_start_m=20., angle_start_deg=5.),
            simulation_parameters_replaced=False))
        frames.to_parquet(out / 'observed_frame_manifest.parquet', index=False)
        for detector, d in candidates.items():
            print(f'Matching {detector}: {len(d)} boxes', flush=True)
            matched = k.match(r, d, split, detector)
            matched.to_parquet(out / f'{detector}_matches.parquet', index=False)
            e = matched[matched.eligible]
            print(f'{detector}: eligible={len(e)}, FN={e.missed.mean():.5f}', flush=True)
        after = {p: k.sha256(ROOT / p) for p in sources}
        k.dump(out / 'input_integrity_after_match.json', dict(unchanged=after == sources, hashes=after))
        if after != sources:
            raise RuntimeError('Input changed during matching')
    else:
        from pipeline.calibration.fit import run
        run(out, args.bootstrap)


if __name__ == '__main__':
    main()
