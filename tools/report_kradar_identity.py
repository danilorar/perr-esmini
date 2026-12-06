#!/usr/bin/env python3
"""Render aggregate identity-audit evidence and two traceable box examples."""
import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
import numpy as np
import pandas as pd

from pipeline.calibration import kradar as k


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--snapshot', type=Path, required=True)
    args = p.parse_args()
    folder, snapshot = args.output.resolve(), args.snapshot.resolve()
    hashes = json.loads((folder/'input_and_code_hashes.json').read_text())
    for path, digest in hashes.items():
        if k.sha256(ROOT/path) != digest:
            raise RuntimeError(f'Audited source changed: {path}')
    snapshot.mkdir(parents=True, exist_ok=True)
    for name in ('summary.json', 'protocol.json', 'verification.json', 'input_and_code_hashes.json'):
        shutil.copyfile(folder/name, snapshot/name)
    reference, detectors, _ = k.load_inputs(ROOT)
    # Examples illustrate two accepted cases; they do not choose association thresholds.
    examples = [('pvrcnn', 65479, 'Position difference'), ('asf', 14353, 'Size difference')]
    fig, axes = plt.subplots(2, 3, figsize=(13, 7.5))
    rows = []
    for row_index, (name, ref_id, title) in enumerate(examples):
        labels = pd.read_parquet(folder/f'{name}_identity_labels.parquet').set_index('reference_row')
        evidence = pd.read_parquet(folder/f'{name}_bridge_evidence.parquet')
        proof = evidence[evidence.reference_row == ref_id].iloc[0]
        ids = [int(proof.left_reference_row), ref_id, int(proof.right_reference_row)]
        refs = reference.set_index('reference_row')
        dets = detectors[name].set_index('candidate_row')
        limits = []
        for col_index, ident in enumerate(ids):
            a = refs.loc[ident].copy()
            b = dets.loc[int(labels.loc[ident, 'candidate_row'])].copy()
            origin = a[['x', 'y']].to_numpy(float)
            a[['x', 'y']] = a[['x', 'y']].to_numpy(float)-origin
            b[['x', 'y']] = b[['x', 'y']].to_numpy(float)-origin
            ax = axes[row_index, col_index]
            for box, color, label in ((a, '#286b9c', 'P3 reference'), (b, '#d16920', 'Exported box')):
                poly = k.polygons(pd.DataFrame([box]))[0]
                points = np.asarray(poly.exterior.coords)
                ax.add_patch(Polygon(points, fill=False, edgecolor=color, linewidth=2, label=label))
                limits.append(points)
            ax.set_aspect('equal')
            ax.grid(alpha=.2)
            stat = labels.loc[ident]
            role = 'Recovered observation' if col_index == 1 else 'Anchor'
            ax.set_title(f'{role}: frame {int(stat.frame_idx)}\nIoU = {stat.match_iou:.3f}')
            ax.set_xlabel('x relative to reference centre (m)')
            if col_index == 0:
                ax.set_ylabel(f'{name.upper()} / {title}\ny relative to reference centre (m)')
            rows.append(dict(detector=name, reference_row=ident, candidate_row=int(stat.candidate_row),
                             recording_id=stat.recording_id, frame_idx=int(stat.frame_idx),
                             role=role, iou=float(stat.match_iou),
                             center_error_m=float(stat.center_error_m),
                             length_error_m=float(stat.dlength), width_error_m=float(stat.dwidth)))
        points = np.vstack(limits)
        low, high = points.min(axis=0)-.7, points.max(axis=0)+.7
        for ax in axes[row_index]:
            ax.set_xlim(low[0], high[0])
            ax.set_ylim(low[1], high[1])
    axes[0, 0].legend(loc='upper left', fontsize=9)
    fig.suptitle('Raw boxes retained through a short overlap failure\nAssociation supported by existing tracks; identity is inferred', fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, .91))
    fig.savefig(snapshot/'recovered_examples.png', dpi=150)
    plt.close(fig)
    k.dump(snapshot/'examples.json', rows)


if __name__ == '__main__':
    main()
