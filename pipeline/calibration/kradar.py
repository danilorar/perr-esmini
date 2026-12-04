"""Corrected K-Radar export audit and reference-anchored FN matching.

No detector training, tracking, smoothing, controller access or FP modelling.
Only explicitly named corrected inputs are read. Input files are never written.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
import shapely

CLASSES = ('Sedan', 'BusOrTruck')
BOX = ('x', 'y', 'z', 'yaw', 'length', 'width', 'height')
KEY = ['recording_id', 'frame_idx']
PERIOD = .1
ROI = dict(x=[0., 72.], y=[-16., 16.], z=[-2., 7.6])


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def dump(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def eligible(d, roi=ROI):
    mask = d.class_name.isin(CLASSES)
    for c, (low, high) in roi.items():
        mask &= d[c].between(low, high)
    return mask


def load_inputs(root):
    root = Path(root)
    folder = root / 'pipeline/sensor-data/KRadar-new'
    rp = root / 'pipeline/sensor-data/KRadar/reference/kradar_P3.parquet'
    r = pd.read_parquet(rp).rename(columns={c + '_est': c for c in BOX})
    r['reference_row'] = np.arange(len(r))
    sources = {str(rp.relative_to(root)): sha256(rp)}
    # Allowlist prevents accidentally accepting old candidates or extra packages.
    metadata = {m['model']: m for m in json.loads((folder / '_files.json').read_text())}
    candidates = {}
    for model in ('asf', 'l4dr', 'pvrcnn'):
        path = folder / f'kradar_{model}.parquet'
        digest = sha256(path)
        if digest != metadata[model]['sha256']:
            raise ValueError(f'Checksum mismatch: {path.name}')
        d = pd.read_parquet(path)
        if len(d) != metadata[model]['rows']:
            raise ValueError(f'Row count mismatch: {path.name}')
        d['candidate_row'] = np.arange(len(d))
        candidates[model] = d
        sources[str(path.relative_to(root))] = digest
    for path in (folder / 'README.md', folder / '_files.json', rp.with_suffix('.md')):
        sources[str(path.relative_to(root))] = sha256(path)
    for name, d in [('reference', r), *candidates.items()]:
        if not np.isfinite(d[list(BOX)].to_numpy()).all():
            raise ValueError(f'Nonfinite geometry in {name}')
        if (d[['length', 'width', 'height']] <= 0).any().any():
            raise ValueError(f'Nonpositive dimensions in {name}')
        if d[KEY + ['track_id', 'class_name']].isna().any().any():
            raise ValueError(f'Missing identity in {name}')
        if (d.frame_idx < 0).any() or (d.frame_idx % 1 != 0).any():
            raise ValueError(f'Invalid frame indices in {name}')
        if d.duplicated(KEY + ['track_id']).any():
            raise ValueError(f'Duplicate track/frame in {name}')
        if name != 'reference' and (not d.confidence.between(.3, 1).all()
                                     or not d.class_name.isin(CLASSES).all()):
            raise ValueError(f'Unexpected score/class in {name}')
    if (r.groupby(['recording_id', 'track_id']).class_name.nunique() != 1).any():
        raise ValueError('Reference class changes within track')
    return r, candidates, sources


def inventory(r, candidates):
    report, frame_tables = {}, []
    rf = pd.MultiIndex.from_frame(r[KEY].drop_duplicates())
    for name, d in [('reference', r), *candidates.items()]:
        counts = d.groupby(KEY).size().rename(name + '_boxes')
        frame_tables.append(counts)
        f = counts.reset_index()[KEY]
        span = f.groupby('recording_id').frame_idx.agg(['min', 'max', 'count'])
        ids = {}
        for c in d.columns:
            if c.startswith('track_id'):
                ids[c] = dict(unique=int(d[c].nunique()),
                              duplicate_same_frame=int(d.duplicated(KEY + [c]).sum()))
        report[name] = dict(rows=len(d), frames=len(f), recordings=int(d.recording_id.nunique()),
                            columns=d.dtypes.astype(str).to_dict(), nulls=d.isna().sum().to_dict(),
                            classes=d.class_name.value_counts().to_dict(), ids=ids,
                            geometry_quantiles=d[list(BOX)].quantile([0, .01, .5, .99, 1]).to_dict(),
                            missing_indices_within_observed_span=int((span['max'] - span['min'] + 1 - span['count']).sum()))
        if name != 'reference':
            cf = pd.MultiIndex.from_frame(f)
            report[name].update(frames_outside_reference=len(cf.difference(rf)),
                                reference_frames_without_export=len(rf.difference(cf)),
                                score_min=float(d.confidence.min()), score_max=float(d.confidence.max()),
                                source_values=d.source.unique().tolist(),
                                visibility_values=d.visibility.value_counts().to_dict())
        else:
            s = d.sort_values(['recording_id', 'track_id', 'frame_idx'])
            gaps = s.groupby(['recording_id', 'track_id']).frame_idx.diff().dropna()
            report[name]['track_frame_deltas'] = gaps.value_counts().sort_index().to_dict()
            report[name]['eligible_reference_boxes'] = int(eligible(d).sum())
    frames = pd.concat(frame_tables, axis=1).fillna(0).astype(int).reset_index()
    frames['time_from_label_index_s'] = frames.frame_idx * PERIOD
    # This union is an observed export manifest, not an invented raw-frame manifest.
    return report, frames


def polygons(d):
    """Full length/width, yaw CCW, invariant to yaw + pi."""
    template = np.array([[.5, .5], [-.5, .5], [-.5, -.5], [.5, -.5]])
    corners = template[None] * d[['length', 'width']].to_numpy()[:, None]
    yaw = d.yaw.to_numpy()
    c, s = np.cos(yaw), np.sin(yaw)
    x, y = corners[:, :, 0], corners[:, :, 1]
    xy = np.stack((x * c[:, None] - y * s[:, None],
                   x * s[:, None] + y * c[:, None]), axis=2)
    xy += d[['x', 'y']].to_numpy()[:, None]
    return shapely.polygons(xy)


def ious(r, d, rp=None, dp=None):
    rp = polygons(r) if rp is None else rp
    dp = polygons(d) if dp is None else dp
    intersection = shapely.area(shapely.intersection(rp[:, None], dp[None, :]))
    area_r = (r.length * r.width).to_numpy()[:, None]
    area_d = (d.length * d.width).to_numpy()[None, :]
    return intersection / (area_r + area_d - intersection)


def assign(scores, threshold=.5):
    """Maximum valid cardinality first, then maximum sum of IoUs.

    A plain maximum-IoU Hungarian assignment followed by thresholding can lose
    valid matches. A bonus larger than any possible total IoU prevents that.
    """
    if not scores.size:
        return []
    valid = scores >= threshold
    benefit = valid * (min(scores.shape) + 1 + scores)
    a, b = linear_sum_assignment(benefit, maximize=True)
    return [(int(i), int(j)) for i, j in zip(a, b) if valid[i, j]]


def make_split(recordings, seed=20261201):
    names = np.array(sorted(recordings))
    np.random.default_rng(seed).shuffle(names)
    a, b = round(len(names) * .6), round(len(names) * .8)
    return {str(k): group for group, part in zip(('train', 'validation', 'test'),
            (names[:a], names[a:b], names[b:])) for k in part}


def match(r, d, split, detector, thresholds=(.3, .5, .7), score_thresholds=(.3, .5, .7)):
    """Match all supported references before ROI filtering, preserving competition.

    Primary rule is same-class rotated BEV IoU >= .5 at confidence >= .3.
    Candidates are not cropped at the ROI boundary. Unmatched predictions are
    neither exported as FP labels nor used for any FP fit.
    """
    r = r[r.class_name.isin(CLASSES)].copy()
    rp, dp = polygons(r), polygons(d)
    # Group indices below are positional, independent of input DataFrame indices.
    r = r.reset_index(drop=True)
    d = d.reset_index(drop=True)
    dg = d.groupby(KEY + ['class_name']).indices
    out = r[['reference_row', *KEY, 'track_id', 'class_name', *BOX]].copy()
    out['eligible'] = eligible(r)
    out['split'] = out.recording_id.map(split)
    out['range_m'] = np.hypot(out.x, out.y)
    out['bearing_deg'] = np.rad2deg(np.arctan2(out.y, out.x))
    nonempty = pd.MultiIndex.from_frame(d[KEY].drop_duplicates())
    out['export_nonempty'] = pd.MultiIndex.from_frame(out[KEY]).isin(nonempty)
    for t in thresholds:
        out[f'missed_iou_{t:g}'] = True
    for s in score_thresholds:
        out[f'missed_score_{s:g}'] = True
    out['missed_center_2m'] = True
    out['missed_class_agnostic'] = True
    out['candidate_row'] = -1
    for c in ('match_iou', 'dx', 'dy', 'dz', 'yaw_error_mod_pi', 'iou3d_raw', 'iou3d_pv_z_corrected'):
        out[c] = np.nan
    for key, ri in r.groupby(KEY + ['class_name']).indices.items():
        di = dg.get(key)
        if di is None:
            continue
        rr, dd = r.iloc[ri], d.iloc[di]
        scores = ious(rr, dd, rp[ri], dp[di])
        for t in thresholds:
            pairs = assign(scores, t)
            for i, j in pairs:
                ix, dx = ri[i], di[j]
                out.loc[ix, f'missed_iou_{t:g}'] = False
                if t != .5:
                    continue
                rv, dv = r.iloc[ix], d.iloc[dx]
                out.loc[ix, 'candidate_row'] = dv.candidate_row
                out.loc[ix, 'match_iou'] = scores[i, j]
                out.loc[ix, ['dx', 'dy', 'dz']] = dv[['x', 'y', 'z']].to_numpy() - rv[['x', 'y', 'z']].to_numpy()
                delta = dv.yaw - rv.yaw
                out.loc[ix, 'yaw_error_mod_pi'] = abs((delta + np.pi/2) % np.pi - np.pi/2)
                ar, ad = rv.length * rv.width, dv.length * dv.width
                inter = scores[i, j] * (ar + ad) / (1 + scores[i, j])
                z_diagnostics = [(0., 'iou3d_raw')]
                if detector == 'pvrcnn':
                    z_diagnostics.append((.7, 'iou3d_pv_z_corrected'))
                for shift, col in z_diagnostics:
                    overlap = max(0., min(rv.z + rv.height/2, dv.z - shift + dv.height/2)
                                  - max(rv.z - rv.height/2, dv.z - shift - dv.height/2))
                    volume = inter * overlap
                    out.loc[ix, col] = volume / (ar * rv.height + ad * dv.height - volume)
        for s in score_thresholds:
            filtered = np.where(dd.confidence.to_numpy()[None, :] >= s, scores, -1.)
            for i, j in assign(filtered, .5):
                out.loc[ri[i], f'missed_score_{s:g}'] = False
        distance = np.linalg.norm(rr[['x', 'y']].to_numpy()[:, None] - dd[['x', 'y']].to_numpy()[None, :], axis=2)
        for i, j in assign(np.maximum(-1., 1 - distance/2), 0.):
            out.loc[ri[i], 'missed_center_2m'] = False
    # Class-agnostic control distinguishes identity/class mismatch sensitivity.
    dframes = d.groupby(KEY).indices
    for key, ri in r.groupby(KEY).indices.items():
        di = dframes.get(key)
        if di is not None:
            for i, j in assign(ious(r.iloc[ri], d.iloc[di], rp[ri], dp[di]), .5):
                out.loc[ri[i], 'missed_class_agnostic'] = False
    out['missed'] = out['missed_iou_0.5']
    return out


def segments(rows, nonempty_only=False):
    """Break at reference gaps, ROI exits and optionally unknown-output frames."""
    d = rows[rows.eligible].copy()
    if d.missed.isna().any():
        raise ValueError('Unresolved object associations cannot be used as binary FN labels; '
                         'do not silently drop them or convert them to misses.')
    if nonempty_only:
        d = d[d.export_nonempty].copy()
    d = d.sort_values(['recording_id', 'track_id', 'frame_idx']).reset_index(drop=True)
    same = (d.recording_id.eq(d.recording_id.shift()) & d.track_id.eq(d.track_id.shift())
            & d.frame_idx.eq(d.frame_idx.shift() + 1))
    d['initial'] = ~same
    d['segment'] = (~same).cumsum().astype(int)
    d['previous_missed'] = d.missed.shift(fill_value=False) & same
    d['segment_end'] = ~same.shift(-1, fill_value=False)
    return d


def spells(d):
    """Observed FN runs, explicitly left/right censored at segment boundaries."""
    rows = []
    for ident, g in d.groupby('segment', sort=False):
        state = g.missed.to_numpy(bool)
        starts = np.flatnonzero(state & ~np.r_[False, state[:-1]])
        ends = np.flatnonzero(state & ~np.r_[state[1:], False])
        for a, b in zip(starts, ends):
            rows.append(dict(recording_id=g.recording_id.iloc[0], track_id=g.track_id.iloc[0],
                             segment=int(ident), frames=int(b - a + 1), duration_s=(b - a + 1)*PERIOD,
                             left_censored=bool(a == 0), right_censored=bool(b == len(g) - 1)))
    return pd.DataFrame(rows, columns=['recording_id', 'track_id', 'segment', 'frames', 'duration_s',
                                      'left_censored', 'right_censored'])
