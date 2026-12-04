"""Conservative offline association evidence, not ground-truth object identity.

Separate class/box errors from object availability. A box can be recovered across
a short IoU failure only with unambiguous anchors on both sides and agreement of
all three supplied trackers. Trackers are correlated algorithmic evidence, not
independent identity labels. Unresolved association is never a binary FN label.
"""
from collections import Counter, defaultdict

import numpy as np
import pandas as pd

from . import kradar as k

TRACKERS = ('track_id_baseline', 'track_id_simpletrack', 'track_id_immortal')


def associate(reference, candidates, max_bridge_frames=5, anchor_iou=.7):
    if max_bridge_frames < 0 or not .5 <= anchor_iou <= 1:
        raise ValueError('Require nonnegative bridge length and anchor IoU in [0.5, 1]')
    r, d = reference.reset_index(drop=True).copy(), candidates.reset_index(drop=True).copy()
    if r.duplicated(k.KEY + ['track_id']).any():
        raise ValueError('Reference identity is not unique within a frame')
    if r.reference_row.duplicated().any() or d.candidate_row.duplicated().any():
        raise ValueError('Row identifiers must be unique')
    # All reference classes and positions compete. Only the evaluation mask uses ROI/classes.
    rp, dp = k.polygons(r), k.polygons(d)
    rg, dg = r.groupby(k.KEY, sort=False).indices, d.groupby(k.KEY, sort=False).indices
    assigned = np.full(len(r), -1, dtype=int)
    reverse = np.full(len(d), -1, dtype=int)
    overlap = np.full(len(r), np.nan)
    strong = np.zeros(len(d), dtype=bool)
    nonempty = np.zeros(len(r), dtype=bool)
    for key, ri in rg.items():
        di = dg.get(key)
        if di is None:
            continue
        nonempty[ri] = True
        scores = k.ious(r.iloc[ri], d.iloc[di], rp[ri], dp[di])
        valid = scores >= .5
        for i, j in k.assign(scores, .5):
            a, b = ri[i], di[j]
            assigned[a], reverse[b], overlap[a] = b, a, scores[i, j]
            strong[b] = (scores[i, j] >= anchor_iou and valid[i].sum() == 1
                         and valid[:, j].sum() == 1)
    baseline = assigned.copy()
    tracker_valid = np.ones(len(d), dtype=bool)
    tracker_audit = {}
    for col in TRACKERS:
        if col not in d:
            tracker_valid[:] = False
            tracker_audit[col] = dict(missing_column=True)
            continue
        missing = d[col].isna() | d[col].astype(str).str.strip().eq('')
        duplicates = d.duplicated(k.KEY + [col], keep=False)
        tracker_valid &= ~(missing | duplicates).to_numpy()
        tracker_audit[col] = dict(missing_rows=int(missing.sum()),
                                  duplicate_frame_rows=int(duplicates.sum()))

    groups = defaultdict(list)
    if all(col in d for col in TRACKERS):
        for j, row in enumerate(d[['recording_id', *TRACKERS]].itertuples(index=False, name=None)):
            if tracker_valid[j]:
                groups[row].append(j)
    lookup = {(row.recording_id, row.track_id, int(row.frame_idx)): i
              for i, row in enumerate(r.itertuples(index=False))}
    dframes, rframes = d.frame_idx.to_numpy(int), r.frame_idx.to_numpy(int)
    rtracks, records = r.track_id.to_numpy(), r.recording_id.to_numpy()
    proposals = []
    rejected = Counter()
    for members in groups.values():
        members.sort(key=lambda j: dframes[j])
        anchors = [j for j in members if strong[j]]
        frame_members = {int(dframes[j]): j for j in members}
        for left, right in zip(anchors, anchors[1:]):
            a, b = reverse[left], reverse[right]
            gap = int(dframes[right]-dframes[left]-1)
            if gap < 1 or gap > max_bridge_frames:
                continue
            if records[a] != records[b] or rtracks[a] != rtracks[b]:
                rejected['different_reference_at_anchors'] += 1
                continue
            pairs = []
            for frame in range(int(dframes[left])+1, int(dframes[right])):
                j = frame_members.get(frame)
                i = lookup.get((records[a], rtracks[a], frame))
                if j is None or i is None:
                    rejected['missing_frame_or_tracker_disagreement'] += 1
                    break
                if ((assigned[i] >= 0 and assigned[i] != j)
                        or (reverse[j] >= 0 and reverse[j] != i)):
                    rejected['competing_geometric_match'] += 1
                    break
                pairs.append((i, j))
            else:
                rescue = [(i, j) for i, j in pairs if assigned[i] < 0]
                if rescue:
                    proposals.append((rescue, left, right))
    # Reject conflicting entire intervals. Never steal an accepted box/target.
    by_ref, by_candidate = defaultdict(set), defaultdict(set)
    for pairs, _, _ in proposals:
        for i, j in pairs:
            by_ref[i].add(j)
            by_candidate[j].add(i)
    evidence = []
    for pairs, left, right in proposals:
        if any(len(by_ref[i]) != 1 or len(by_candidate[j]) != 1 for i, j in pairs):
            rejected['conflicting_bridge'] += 1
            continue
        for i, j in pairs:
            if assigned[i] >= 0:
                continue
            assigned[i], reverse[j] = j, i
            overlap[i] = float(k.ious(r.iloc[[i]], d.iloc[[j]], rp[[i]], dp[[j]])[0, 0])
            evidence.append(dict(reference_row=int(r.reference_row.iloc[i]),
                                 candidate_row=int(d.candidate_row.iloc[j]),
                                 left_candidate_row=int(d.candidate_row.iloc[left]),
                                 right_candidate_row=int(d.candidate_row.iloc[right]),
                                 left_reference_row=int(r.reference_row.iloc[reverse[left]]),
                                 right_reference_row=int(r.reference_row.iloc[reverse[right]]),
                                 left_frame=int(dframes[left]), right_frame=int(dframes[right])))
    selected = assigned[assigned >= 0]
    if len(set(selected)) != len(selected):
        raise AssertionError('A candidate was associated to multiple reference rows')
    out = r[['reference_row', *k.KEY, 'track_id', 'class_name', *k.BOX]].copy()
    out['eligible'] = k.eligible(r)
    out['range_m'] = np.hypot(r.x, r.y)
    out['bearing_deg'] = np.degrees(np.arctan2(r.y, r.x))
    out['export_nonempty'] = nonempty
    out['baseline_unmatched'] = baseline < 0
    out['unmatched_after_recovery'] = assigned < 0
    out['association_status'] = np.where(baseline >= 0, 'geometric_match',
        np.where(assigned >= 0, 'temporal_supported_match',
                 np.where(nonempty, 'unresolved_association', 'no_exported_boxes')))
    out['missed'] = pd.array([False if j >= 0 else (True if not nonempty[i] else pd.NA)
                              for i, j in enumerate(assigned)], dtype='boolean')
    out['candidate_row'] = -1
    out['candidate_class'] = pd.Series(pd.NA, index=out.index, dtype='string')
    out['class_correct'] = pd.Series(pd.NA, index=out.index, dtype='boolean')
    out['match_iou'] = overlap
    for col in ('dx', 'dy', 'dz', 'dlength', 'dwidth', 'dheight', 'center_error_m'):
        out[col] = np.nan
    ii = np.flatnonzero(assigned >= 0)
    jj = assigned[ii]
    out.loc[ii, 'candidate_row'] = d.candidate_row.to_numpy()[jj]
    out.loc[ii, 'candidate_class'] = d.class_name.to_numpy()[jj]
    out.loc[ii, 'class_correct'] = r.class_name.to_numpy()[ii] == d.class_name.to_numpy()[jj]
    for col in ('x', 'y', 'z', 'length', 'width', 'height'):
        out.loc[ii, 'd'+col] = d[col].to_numpy()[jj] - r[col].to_numpy()[ii]
    out['center_error_m'] = np.hypot(out.dx, out.dy)
    audit = dict(trackers=tracker_audit, valid_tracker_rows=int(tracker_valid.sum()),
                 strong_anchor_rows=int((strong & tracker_valid).sum()),
                 rejected_intervals=dict(rejected), accepted_bridge_rows=len(evidence),
                 max_bridge_frames=max_bridge_frames, anchor_iou=anchor_iou)
    return out, pd.DataFrame(evidence), audit
