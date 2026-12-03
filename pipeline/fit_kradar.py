"""Fit error-model parameters from K-Radar: reference boxes against detector boxes, on test frames only.

    python -m pipeline fit-kradar <data folder> [--meta <folder>] [--detectors asf pvrcnn l4dr] [--output <folder>]
                                  [--other-data]

<data folder>: reference/kradar_P3.parquet and candidates/kradar_<detector>.parquet (the teacher's tables, not in Git:
K-Radar licence; the detector tables are the corrected set of 2026-11-25). Each table must match its sha256 in
pipeline/kradar/tables.sha256, so everyone fits the same data; --other-data skips that check.
<meta folder>: default pipeline/kradar/meta. K-Radar's split lists train.txt and test.txt (github.com/kaist-avelab/K-Radar,
resources/split) and sequences.csv (sequence, road_type, time, weather, frames), Table 5 of the K-Radar paper
(arXiv 2206.08171).
Needs pandas and pyarrow on top of pipeline/requirements.txt. At the end the new parameters.json is compared with
pipeline/kradar/parameters.json, the shared fit that the fitted plugin reads by default.

Of a detector's boxes of the same class in the same frame closer than DUPLICATE_M, only the most confident is kept (L4DR
gives many such pairs, ASF and PV-RCNN++ none). Every detector box is paired with at most one reference box of the same
frame: nearest centres first, at most GATE_M apart. The lead is the nearest reference vehicle ahead in the ego lane (|y| < LANE_M); its rows count when it is a
Sedan. The model for the lead, in metres:

    range error e(t) = b + sigma_ou * z(t) + sigma_white * w(t)
        b        mean error
        z        unit OU process with correlation time tau
        w        independent from frame to frame (0.1 s)
    misses: share of lead frames with no paired box (p_miss) and mean length of a run of missed frames (t_miss_s),
        the two settings of the detection plugin's Markov chain; the table also gives how many runs last 0.5, 1
        and 2 s or more, because the data has more one-frame misses and more long losses than that chain

b, the spread and the misses are fitted per cell: range band (all weather) and weather group (all ranges). tau and the
white share come from the autocovariance of e along each lead's track (lags up to MAX_LAG frames). A constant offset
per target and an OU with a tau of several seconds look the same over these lags, so the OU part holds both.
Sizes: detector length and width over the reference's, per class, for every reference vehicle in the detector area.
Lead size and class (since 2026-11-29): the lead's length and width error as ln(detector / reference), with the
settings of the size_bearing plugin that give it (lead_size), and how often a Sedan ahead in the ego lane gets the
wrong class by the length ratio of its box (class_from_size, read by the classify plugin). Every older value of
parameters.json is unchanged by them.
Cars other than the lead and the lateral error (since 2026-12-03, also without changing any older value). Both errors are
along the axes of the ego car: longitudinal (forward positive) and lateral (left positive), detected centre minus true
centre; the total position error is sqrt(longitudinal^2 + lateral^2). The lead is straight ahead, so its range error
above is its longitudinal error (the two spreads differ by about 1 mm) and is not fitted again.
- other_cars: the Sedans that are not the lead, centres more than OTHER_X_M ahead, less than OTHER_Y_M to the side and
  within OTHER_DEG of straight ahead (nearer to the edges of the detector area most cars are missed or cut off), in
  three classes by the heading of the car against the ego's (yaw_est of the reference): same_way (cos above
  HEADING_COS), oncoming (cos below -HEADING_COS) and across (the rest). Pooled, the other cars look worse than the
  lead only because of the oncoming and crossing cars among them. Per class: the longitudinal error, fitted like the
  lead's range error, and the miss runs. Only rows in clear view count: less than CLEAR_BELOW of the car's angular
  width, seen from the ego, is covered by one nearer labelled object (function covered). The rows left out are listed
  in the summary as a check.
- lateral: the lateral error, fitted in the same way for the lead and for each class.
- angle_factor: spread of the total error at OTHER_DEG to SIDE_DEG over the one within OTHER_DEG, at equal distance,
  taken inside each class and averaged with the rows beside the car as weights, so that a different mix of traffic
  beside the car does not count as an effect of the angle. One factor for both errors; the factors of each error alone
  are listed as a check.
The detectors give no box behind the car, so nothing here describes the sides beyond SIDE_DEG or the rear.

parameters.json also lists the lengths of the lead's miss runs, which the fitted error plugin draws from. A run cut off
by the end of a track or of a block of test frames counts with the length seen, so long losses are if anything short.
It also lists each lead track's mean error and the spread around it (target_offset), for the plugin's offset "target":
the log is a narrow spread plus a few targets read too far for their whole track, which one Gaussian does not give.

Checks on the data, before the fit (they need two or more detectors):
- Timing: per recording and detector, the frame lag that pairs best (smallest median |error| of the lead).
- Reference: what every detector shows alike is taken as a fault of the reference, not of the detectors. A recording
  is left out when every detector's best lag is TIMING_LAG frames or more off zero, the same way; a lead track is left
  out when its offset shared by the detectors is an outlier among the tracks (modified z-score above SUSPECT_Z). The
  rows left out are the same for every detector.
- Shared part: on frames where every detector has the lead, the covariance between detectors is the part of the error
  they share (reference error, or an error all of them make); the rest is each detector's own.

Check after the fit: fit on half of the recordings of each weather group (A) and compare with the other half (B).
"""
from pathlib import Path
import hashlib
import json
import math
import subprocess

import numpy as np

KRADAR = Path(__file__).resolve().parent / 'kradar'
DT_S = 0.1
AREA_X_M = (0.0, 72.0)
AREA_Y_M = 16.0
LANE_M = 2.0
GATE_M = 3.0
GHOST_CLEAR_M = 5.0
BANDS_M = (0.0, 25.0, 45.0, 72.0)
MAX_LAG = 30
LONG_TRACK = 20
CLASSES = ('Sedan', 'BusOrTruck')
WEATHER_GROUP = {'normal': 'normal', 'overcast': 'normal', 'rain': 'rain', 'sleet': 'rain', 'fog': 'fog',
                 'light snow': 'snow', 'heavy snow': 'snow'}
# The first detector tables (2026-11-17) needed fixes here: PV-RCNN++ boxes 2.55 m back and 0.31 m left, ASF and L4DR
# boxes in the wrong frames. The corrected tables (2026-11-25) hold the shift and the right frames; nothing is moved.
DUPLICATE_M = 1.0
LAGS = range(-10, 11)
TIMING_MIN_FRAMES = 30
TIMING_LAG = 2
SUSPECT_Z = 3.5
OTHER_X_M, OTHER_Y_M, OTHER_DEG, SIDE_DEG = 5.0, 14.0, 45.0, 60.0
SIDE_RANGE_M = (7.0, 16.0)
HEADING_COS, CLEAR_BELOW = 0.7, 0.2
KINDS = ('same_way', 'oncoming', 'across')
SLOW_M_S = 1.5
LATERAL_COLUMNS = ['cell', 'rows', 'tracks', 'recordings', 'b_m', 'sd_m', 'robust_sd_m', 'sigma_ou_m', 'sigma_white_m', 'tau_s']


def read_split(meta):
    """recording_id, frame_idx and part (train or test) for every labelled frame."""
    import pandas as pd
    sequences = pd.read_csv(Path(meta) / 'sequences.csv').set_index('sequence')
    rows = []
    for part in ('train', 'test'):
        for line in (Path(meta) / f'{part}.txt').read_text().split():
            sequence, name = line.split(',')
            rows.append((int(sequence), name, int(name.split('.')[0].split('_')[1]), part))
    table = pd.DataFrame(rows, columns=['sequence', 'name', 'lidar', 'part']).sort_values(['sequence', 'name'])
    out = []
    for sequence, group in table.groupby('sequence'):
        frames = int(sequences.loc[sequence, 'frames'])
        if group.lidar.max() - group.lidar.min() + 1 == frames:
            index = group.lidar - group.lidar.min()       # one frame may be in neither list
        elif len(group) == frames:
            index = np.arange(len(group))                  # label numbers with gaps
        else:
            raise ValueError(f'sequence {sequence}: cannot match {len(group)} split entries to {frames} frames')
        out.append(pd.DataFrame({'recording_id': f'kradar_{sequence:03d}', 'frame_idx': np.asarray(index),
                                 'part': group.part.values}))
    return pd.concat(out, ignore_index=True)


def read_weather(meta):
    import pandas as pd
    sequences = pd.read_csv(Path(meta) / 'sequences.csv')
    return {f'kradar_{s:03d}': WEATHER_GROUP[w] for s, w in zip(sequences.sequence, sequences.weather)}


def assign(ax, ay, bx, by, gate):
    """Nearest pairs first, each box used once, pairs closer than gate. Returns index arrays into a and b."""
    distance = np.hypot(ax[:, None] - bx[None, :], ay[:, None] - by[None, :])
    used_a, used_b, pairs = set(), set(), []
    for flat in np.argsort(distance, axis=None, kind='stable'):
        i, j = divmod(int(flat), distance.shape[1])
        if distance[i, j] >= gate:
            break
        if i not in used_a and j not in used_b:
            used_a.add(i)
            used_b.add(j)
            pairs.append((i, j))
    return np.array([p[0] for p in pairs], dtype=int), np.array([p[1] for p in pairs], dtype=int)


def pair(ref, det, gate=GATE_M):
    """Reference rows with the paired detector box (columns det_*; hit False when none) and the unpaired boxes."""
    ref = ref.reset_index(drop=True)
    det = det.reset_index(drop=True)
    columns = {name: np.full(len(ref), np.nan) for name in ('det_x', 'det_y', 'det_length', 'det_width')}
    det_class = np.full(len(ref), None, dtype=object)
    det_used = np.zeros(len(det), dtype=bool)
    det_frames = det.groupby(['recording_id', 'frame_idx']).indices
    for key, rows in ref.groupby(['recording_id', 'frame_idx']).indices.items():
        boxes = det_frames.get(key)
        if boxes is None:
            continue
        i, j = assign(ref.x_est.values[rows], ref.y_est.values[rows], det.x.values[boxes], det.y.values[boxes], gate)
        for name, source in (('det_x', 'x'), ('det_y', 'y'), ('det_length', 'length'), ('det_width', 'width')):
            columns[name][rows[i]] = det[source].values[boxes[j]]
        if 'class_name' in det:
            det_class[rows[i]] = det.class_name.values[boxes[j]]
        det_used[boxes[j]] = True
    out = ref.assign(**columns, det_class=det_class)
    out['hit'] = out.det_x.notna()
    out['error_m'] = np.hypot(out.det_x, out.det_y) - np.hypot(out.x_est, out.y_est)
    return out, det[~det_used]


def mark_lead(ref):
    """The nearest reference vehicle ahead in the ego lane of each frame."""
    lane = ref[(ref.x_est > 0) & (ref.y_est.abs() < LANE_M)]
    lead = lane.loc[lane.groupby(['recording_id', 'frame_idx']).x_est.idxmin()]
    return ref.index.isin(lead.index)


def band_of(range_m):
    import pandas as pd
    labels = [f'{a:g}-{b:g}' for a, b in zip(BANDS_M[:-1], BANDS_M[1:])]
    return pd.cut(range_m, BANDS_M, labels=labels).astype(str)


def autocovariance(rows):
    """Mean of u(t) * u(t + k) over pairs inside one track, lags 0..MAX_LAG. Rows: hits only, with column u."""
    base = rows[['track_id', 'frame_idx', 'u']]
    c, n = [], []
    for lag in range(MAX_LAG + 1):
        both = base.merge(base.assign(frame_idx=base.frame_idx - lag), on=['track_id', 'frame_idx'])
        c.append(float((both.u_x * both.u_y).mean()))
        n.append(len(both))
    return np.arange(MAX_LAG + 1), np.array(c), np.array(n, dtype=float)


def fit_time_structure(lags, c, n):
    """c(0) = ou + white, c(k >= 1) = ou * exp(-k dt / tau), weighted by the pair counts. Returns tau and shares."""
    best = None
    for tau in np.geomspace(0.05, 30.0, 281):
        x = np.exp(-lags[1:] * DT_S / tau)
        ou = max(0.0, float(np.sum(n[1:] * x * c[1:]) / np.sum(n[1:] * x * x)))
        cost = float(np.sum(n[1:] * (ou * x - c[1:]) ** 2))
        if best is None or cost < best[0]:
            best = (cost, tau, ou)
    _, tau, ou = best
    ou = min(ou, c[0])
    return {'tau_s': tau, 'share_ou': ou / c[0], 'share_white': 1 - ou / c[0]}


def miss_stretches(rows):
    """Lengths in frames of the runs of consecutive misses along each track."""
    lengths = []
    for _, g in rows.sort_values(['track_id', 'frame_idx']).groupby('track_id'):
        run, last = 0, None
        for frame, hit in zip(g.frame_idx.values, g.hit.values):
            if run and (hit or frame != last + 1):
                lengths.append(run)
                run = 0
            if not hit:
                run += 1
            last = frame
        if run:
            lengths.append(run)
    return np.array(lengths)


def cell(rows):
    """Parameters of one cell of lead rows."""
    hits = rows[rows.hit]
    e = hits.error_m
    hits = hits.assign(u=e - e.mean())
    shape = fit_time_structure(*autocovariance(hits))
    sd = float(e.std())
    stretches = miss_stretches(rows) * DT_S
    per_track = hits.groupby('track_id').error_m.agg(['mean', 'size'])
    long = per_track[per_track['size'] >= LONG_TRACK]['mean']
    return {'rows': len(rows), 'tracks': rows.track_id.nunique(), 'recordings': rows.recording_id.nunique(),
            'b_m': float(e.mean()), 'sd_m': sd, 'robust_sd_m': float(1.4826 * (e - e.median()).abs().median()),
            'q05_m': float(e.quantile(0.05)), 'q95_m': float(e.quantile(0.95)),
            'sd_pct_of_range': 100 * sd / float(rows.range_m.median()),
            'sigma_ou_m': sd * math.sqrt(shape['share_ou']), 'sigma_white_m': sd * math.sqrt(shape['share_white']),
            'tau_s': shape['tau_s'], 'p_miss': float((~rows.hit).mean()),
            't_miss_s': float(stretches.mean()) if len(stretches) else math.nan,
            'misses_0.5s_up': float(np.mean(stretches >= 0.5 - 1e-9)) if len(stretches) else math.nan,
            'misses_1s_up': float(np.mean(stretches >= 1 - 1e-9)) if len(stretches) else math.nan,
            'misses_2s_up': float(np.mean(stretches >= 2 - 1e-9)) if len(stretches) else math.nan,
            'targets_over_1m_far': float((long > 1).mean()), 'targets_over_1m_near': float((long < -1).mean())}


def target_offsets(lead):
    """Each lead track's mean error (tracks with LONG_TRACK+ paired frames) and the error left around it.

    The log's errors are a narrow spread plus a few targets read too far for their whole track; one Gaussian with the
    pooled spread is wider in the middle and gives almost none of those targets. The fitted plugin with offset
    "target" draws one of these means per target for the whole run and adds the rest as OU + white noise, with the
    spread per cell (the error around each track's mean) and tau from all rows."""
    hits = lead[lead.hit]
    hits = hits[hits.groupby('track_id').error_m.transform('size') >= LONG_TRACK]
    hits = hits.assign(u=hits.error_m - hits.groupby('track_id').error_m.transform('mean'))
    shape = fit_time_structure(*autocovariance(hits))

    def residual(rows):
        return {'rows': len(rows), 'sd_m': float(np.sqrt((rows.u ** 2).mean()))}

    cells = {'all': residual(hits)}
    cells.update({f'range {band} m': residual(g) for band, g in hits.groupby('band') if '-' in band})
    cells.update({f'weather {w}': residual(g) for w, g in hits.groupby('group')})
    return {'min_frames': LONG_TRACK, 'offsets_m': sorted(float(v) for v in hits.groupby('track_id').error_m.mean()),
            'tau_s': shape['tau_s'], 'share_ou': shape['share_ou'], 'residual': cells}


def tables(lead):
    import pandas as pd
    rows = [{'cell': 'all', **cell(lead)}]
    rows += [{'cell': f'range {band} m', **cell(g)} for band, g in sorted(lead.groupby('band'), key=lambda kv: float(kv[0].split('-')[0]))]
    rows += [{'cell': f'weather {w}', **cell(g)} for w, g in lead.groupby('group')]
    return pd.DataFrame(rows)


def check(lead):
    """Fit on half of the recordings of each weather group (A), compare with the other half (B)."""
    import pandas as pd
    recordings = lead[['recording_id', 'group']].drop_duplicates().sort_values('recording_id')
    half = {rec: i % 2 for _, g in recordings.groupby('group') for i, rec in enumerate(g.recording_id)}
    lead = lead.assign(half=lead.recording_id.map(half))
    a, b = lead[lead.half == 0], lead[lead.half == 1]
    table_a, table_b = tables(a), tables(b)
    both = table_a.merge(table_b, on='cell', suffixes=('_A', '_B'))
    inside = []
    for _, row in both.iterrows():
        rows = b[b.hit]
        if row.cell.startswith('range'):
            rows = rows[rows.band == row.cell.split()[1]]
        elif row.cell.startswith('weather'):
            rows = rows[rows.group == row.cell.split()[1]]
        low, high = row.b_m_A - 1.645 * row.sd_m_A, row.b_m_A + 1.645 * row.sd_m_A
        inside.append(float(rows.error_m.between(low, high).mean()))
    both['B_inside_A_90pct'] = inside
    # correlation over time of B against A's model, all rows
    hits_b = b[b.hit].assign(u=lambda d: d.error_m - d.error_m.mean())
    lags, c, _ = autocovariance(hits_b)
    shape = table_a.set_index('cell').loc['all']
    share_ou = shape.sigma_ou_m ** 2 / shape.sd_m ** 2
    model = np.where(lags == 0, 1.0, share_ou * np.exp(-lags * DT_S / shape.tau_s))
    correlation = pd.DataFrame({'lag_s': lags * DT_S, 'B_data': c / c[0], 'A_model': model})
    # miss runs of B against the geometric law of a Markov chain with A's mean run length
    stretches = miss_stretches(b)
    leave = DT_S / shape.t_miss_s
    stretch = pd.DataFrame({'at_least_s': [0.2, 0.5, 1.0, 2.0],
                            'B_data': [float(np.mean(stretches >= m)) for m in (2, 5, 10, 20)],
                            'A_model': [(1 - leave) ** (m - 1) for m in (2, 5, 10, 20)]})
    return both, correlation, stretch


def size_table(pairs):
    import pandas as pd
    rows = []
    for name, g in pairs[pairs.hit].groupby('class_name'):
        length = g.det_length / g.length_est
        width = g.det_width / g.width_est
        per_track = g.assign(lr=length).groupby('track_id').lr.agg(['mean', 'size'])
        # targets roughly ahead and aligned: how far the centre moves per metre of length error
        ahead = g[(g.x_est > 0) & (np.cos(g.yaw_est).abs() > 0.9)]
        dl = ahead.det_length - ahead.length_est
        dx = ahead.det_x - ahead.x_est
        rows.append({'class': name, 'boxes': len(g), 'tracks': g.track_id.nunique(),
                     'length_scale_mean': length.mean(), 'length_scale_sd': length.std(),
                     'length_scale_sd_between_targets': per_track[per_track['size'] >= LONG_TRACK]['mean'].std(),
                     'width_scale_mean': width.mean(), 'width_scale_sd': width.std(),
                     'length_error_sd_m': (g.det_length - g.length_est).std(),
                     'centre_shift_per_length_error': float(np.cov(dx, dl)[0, 1] / np.var(dl, ddof=1))})
    return pd.DataFrame(rows)


def lead_size(lead):
    """Length and width error of the lead (Sedan, paired frames), as the log ratio x = ln(detector / reference): mean,
    sd, tau and OU share as for the distance error, the share of the variance that stays with a target for its whole
    track (variance of the means of tracks with LONG_TRACK+ paired frames over the total), per range band, and the
    correlation of the two. size_bearing: the settings of the size_bearing plugin that give the same mean and sd at
    every distance and bearing. No distance law: the length's spread is largest in the middle band, so a law in
    ln(1 + r / 50 m) as size_bearing has would not follow the bands. One OU with the length's tau carries the whole
    spread (size_bearing has no white part)."""
    hits = lead[lead.hit & (lead.det_length > 0) & (lead.det_width > 0)]
    logs = {'length': np.log(hits.det_length / hits.length_est), 'width': np.log(hits.det_width / hits.width_est)}
    out = {'rows': len(hits), 'tracks': int(hits.track_id.nunique()),
           'length_width_correlation': float(np.corrcoef(logs['length'], logs['width'])[0, 1])}
    settings = {}
    for name, x in logs.items():
        rows = hits.assign(x=x.values, u=(x - x.mean()).values)
        shape = fit_time_structure(*autocovariance(rows))
        per_track = rows.groupby('track_id').x.agg(['mean', 'size'])
        bands = {}
        for band, g in sorted(rows.groupby('band'), key=lambda kv: float(kv[0].split('-')[0])):
            if '-' in band:
                bands[f'range {band} m'] = {'rows': len(g), 'range_m': float(g.range_m.median()),
                                            'mean_log': float(g.x.mean()), 'sd_log': float(g.x.std())}
        out[name] = {'mean_log': float(x.mean()), 'sd_log': float(x.std()), 'tau_s': shape['tau_s'],
                     'share_ou': shape['share_ou'],
                     'share_between_tracks': float(per_track[per_track['size'] >= LONG_TRACK]['mean'].var() / x.var()),
                     'bands': bands}
        settings.update({f'{name}_mu': [float(x.mean()), 0.0, 0.0, 0.0], f'{name}_sigma_ref': float(x.std()),
                         f'{name}_sigma_log': [0.0, 0.0, 0.0, 0.0]})
    out['size_bearing'] = {**settings, 'correlation_time_s': out['length']['tau_s'],
                           'length_width_correlation': out['length_width_correlation']}
    return out


SIZE_BINS = (1.0, 1.1, 1.2)


def size_bin(ratio):
    """Index of the length-ratio bin: (0, 1.0], (1.0, 1.1], (1.1, 1.2], (1.2, inf)."""
    return np.searchsorted(SIZE_BINS, ratio, side='left')


def class_from_size(pairs, lead):
    """How often the detector gives a Sedan the wrong class, by the length ratio of its box (detector / reference), over
    the Sedans ahead in the ego lane (x > 0, |y| < LANE_M) with a paired box: in other lanes the class is wrong two to
    three times as often at the same ratio, so they would not describe a lead. Four bins, as a lead has only 16 to 66
    wrong frames. Check: the lead's own share of wrong frames against the share this curve gives for its ratios."""
    sedans = pairs[pairs.hit & (pairs.class_name == 'Sedan') & pairs.det_class.notna() & (pairs.x_est > 0)
                   & (pairs.y_est.abs() < LANE_M)]
    ratio = (sedans.det_length / sedans.length_est).values
    wrong = (sedans.det_class != 'Sedan').values
    index = size_bin(ratio)
    p = [float(wrong[index == k].mean()) if np.any(index == k) else math.nan for k in range(len(SIZE_BINS) + 1)]
    lead_hits = lead[lead.hit & lead.det_class.notna()]
    lead_index = size_bin((lead_hits.det_length / lead_hits.length_est).values)
    return {'ratio_edges': list(SIZE_BINS), 'p_wrong': p,
            'boxes': [int(np.sum(index == k)) for k in range(len(SIZE_BINS) + 1)],
            'sedan_boxes': len(sedans), 'sedan_wrong': float(wrong.mean()),
            'lead_boxes': len(lead_hits), 'lead_wrong': float((lead_hits.det_class != 'Sedan').mean()),
            'lead_wrong_from_curve': float(np.mean(np.array(p)[lead_index]))}


def size_lines(size, curve):
    """The summary's part on the lead's size error and the class curve."""
    lines = ['### Lead: size error (size_bearing plugin) and class from size (classify plugin)', '',
             f'x = ln(detector / reference) over {size["rows"]} paired lead frames, {size["tracks"]} tracks; '
             f'correlation of length and width {size["length_width_correlation"]:.2f}.', '']
    for name in ('length', 'width'):
        d = size[name]
        lines.append(f'- {name}: mean {d["mean_log"]:+.3f}, sd {d["sd_log"]:.3f}, tau {d["tau_s"]:.2f} s, OU share '
                     f'{d["share_ou"]:.2f}, share that stays with the track {d["share_between_tracks"]:.2f}; by band: '
                     + '; '.join(f'{band} mean {b["mean_log"]:+.3f} sd {b["sd_log"]:.3f}' for band, b in d['bands'].items()))
    edges = ['0'] + [f'{e:g}' for e in curve['ratio_edges']] + ['inf']
    lines += ['', f'size_bearing settings: {json.dumps(size["size_bearing"])}', '',
              f'Wrong class (Sedan read as another class) by length ratio, {curve["sedan_boxes"]} paired Sedan boxes ahead in the lane '
              f'(wrong {curve["sedan_wrong"]:.2%}): '
              + ', '.join(f'({a}, {b}] {p:.2%} of {n}' for a, b, p, n in zip(edges[:-1], edges[1:], curve['p_wrong'],
                                                                             curve['boxes'])) + '.', '',
              f'Lead: wrong in {curve["lead_wrong"]:.2%} of {curve["lead_boxes"]} paired frames; the curve gives '
              f'{curve["lead_wrong_from_curve"]:.2%} for the length ratios of the lead.', '']
    return lines


def ghosts(unpaired, reference, test_frames):
    """Unpaired detector boxes in the ego lane with no reference object of any class within GHOST_CLEAR_M."""
    lane = unpaired[unpaired.x.between(*AREA_X_M) & (unpaired.y.abs() < LANE_M)].reset_index(drop=True)
    near = np.zeros(len(lane), dtype=bool)
    ref_frames = reference.groupby(['recording_id', 'frame_idx']).indices
    for key, rows in lane.groupby(['recording_id', 'frame_idx']).indices.items():
        objects = ref_frames.get(key)
        if objects is None:
            continue
        d = np.hypot(lane.x.values[rows][:, None] - reference.x_est.values[objects][None, :],
                     lane.y.values[rows][:, None] - reference.y_est.values[objects][None, :])
        near[rows] = d.min(axis=1) < GHOST_CLEAR_M
    clear = lane[~near]
    seconds = test_frames * DT_S
    return {'unpaired_in_lane_per_s': len(lane) / seconds, 'nothing_within_5m_per_s': len(clear) / seconds,
            'nothing_within_5m_conf_0.5_per_s': int((clear.confidence >= 0.5).sum()) / seconds}


def drop_duplicates(det, radius=DUPLICATE_M):
    """Of boxes of the same class in the same frame closer than radius, keep only the most confident.
    Returns the boxes kept and how many were dropped."""
    det = det.sort_values('confidence', ascending=False, kind='stable').reset_index(drop=True)
    keep = np.ones(len(det), dtype=bool)
    for rows in det.groupby(['recording_id', 'frame_idx', 'class_name']).indices.values():
        if len(rows) < 2:
            continue
        rows = np.sort(rows)                       # most confident first
        x, y = det.x.values[rows], det.y.values[rows]
        for k in range(1, len(rows)):
            if (keep[rows[:k]] & (np.hypot(x[:k] - x[k], y[:k] - y[k]) < radius)).any():
                keep[rows[k]] = False
    return det[keep].reset_index(drop=True), int((~keep).sum())


def load(data, meta, detector):
    """Test frames only: reference vehicles in the detector area with their paired box (pairs), the boxes left over
    (unpaired), all reference rows, the detector's boxes after drop_duplicates, and counts."""
    import pandas as pd
    reference = pd.read_parquet(Path(data) / 'reference' / 'kradar_P3.parquet')
    det = pd.read_parquet(Path(data) / 'candidates' / f'kradar_{detector}.parquet')
    split = read_split(meta)
    test = split[split.part == 'test'][['recording_id', 'frame_idx']]
    reference = reference.merge(test, on=['recording_id', 'frame_idx']).reset_index(drop=True)
    det, duplicates = drop_duplicates(det.merge(test, on=['recording_id', 'frame_idx']))
    vehicles = reference[reference.class_name.isin(CLASSES) & reference.x_est.between(*AREA_X_M)
                         & (reference.y_est.abs() < AREA_Y_M)]
    hidden = covered(reference)
    pairs, unpaired = pair(vehicles, det)
    pairs['covered'] = hidden[vehicles.index.values]
    pairs['heading'] = heading_kind(pairs.yaw_est.values)
    pairs['group'] = pairs.recording_id.map(read_weather(meta))
    pairs['range_m'] = np.hypot(pairs.x_est, pairs.y_est)
    pairs['band'] = band_of(pairs.range_m)
    pairs['lead'] = mark_lead(pairs)
    pairs['bearing_deg'] = np.degrees(np.arctan2(pairs.y_est, pairs.x_est))
    pairs['longitudinal_m'] = pairs.det_x - pairs.x_est
    pairs['lateral_m'] = pairs.det_y - pairs.y_est
    return {'pairs': pairs, 'unpaired': unpaired, 'reference': reference, 'test_frames': len(test), 'boxes': det,
            'duplicates': duplicates}


def covered(reference):
    """Per reference row: the largest share of the object's angular width, seen from the ego, that one labelled object
    of the same frame covers which is more than 1 m nearer. Objects without a label (walls, parked trucks outside the
    labels) are not known, so 0 means: not covered by a labelled object."""
    distance = np.hypot(reference.x_est.values, reference.y_est.values)
    bearing = np.arctan2(reference.y_est.values, reference.x_est.values)
    turned = reference.yaw_est.values - bearing
    half = np.arctan2(0.5 * (np.abs(reference.length_est.values * np.sin(turned))
                             + np.abs(reference.width_est.values * np.cos(turned))), distance)
    out = np.zeros(len(reference))
    for rows in reference.reset_index(drop=True).groupby(['recording_id', 'frame_idx']).indices.values():
        if len(rows) < 2:
            continue
        low, high, d = bearing[rows] - half[rows], bearing[rows] + half[rows], distance[rows]
        shared = np.clip(np.minimum(high[:, None], high[None, :]) - np.maximum(low[:, None], low[None, :]), 0.0, None)
        shared = shared / np.maximum(high - low, 1e-12)[:, None]
        shared[~(d[None, :] < d[:, None] - 1.0)] = 0.0
        out[rows] = shared.max(axis=1)
    return out


def heading_kind(yaw):
    """Class of a car by its heading against the ego's: same_way, oncoming or across."""
    c = np.cos(yaw)
    return np.where(c > HEADING_COS, 'same_way', np.where(c < -HEADING_COS, 'oncoming', 'across'))


def lead_rows(pairs):
    return pairs[pairs.lead & (pairs.class_name == 'Sedan')]


def other_rows(pairs, max_deg=OTHER_DEG):
    """Sedans that are not the lead, away from the edges of the detector area."""
    return pairs[~pairs.lead & (pairs.class_name == 'Sedan') & (pairs.x_est > OTHER_X_M)
                 & (pairs.y_est.abs() < OTHER_Y_M) & (pairs.bearing_deg.abs() <= max_deg)]


def use(rows, column):
    """The same rows with the error in `column` in place of the range error, for the functions that read error_m."""
    return rows.assign(error_m=rows[column])


def angle_factor(others, draws=1000):
    """Spread of the total, longitudinal and lateral error at OTHER_DEG to SIDE_DEG over the spread within OTHER_DEG, at
    SIDE_RANGE_M, with a 95% interval (bootstrap over recordings). The ratio of the variances is taken inside each
    heading class and averaged with the rows beside the car as weights. others: other_rows up to SIDE_DEG."""
    hits = others[others.hit & others.range_m.between(*SIDE_RANGE_M)]
    arrays = [(g.bearing_deg.abs().values > OTHER_DEG, g.heading.values, g.longitudinal_m.values, g.lateral_m.values)
              for _, g in hits.groupby('recording_id')]

    def ratios(chosen):
        beside, kind, longitudinal, lateral = (np.concatenate([arrays[i][k] for i in chosen]) for k in range(4))
        total, weight = np.zeros(3), 0
        for name in KINDS:
            there, ahead = beside & (kind == name), ~beside & (kind == name)
            if there.sum() < 2 or ahead.sum() < 2:
                continue
            (a, b), (c, d) = [(e[there].var(), e[ahead].var()) for e in (longitudinal, lateral)]
            if b <= 0 or d <= 0:
                continue
            total += there.sum() * np.array([(a + c) / (b + d), a / b, c / d])
            weight += there.sum()
        return list(np.sqrt(total / weight)) if weight else [math.nan] * 3

    rng = np.random.default_rng(1)
    sampled = np.array([ratios(rng.integers(0, len(arrays), len(arrays))) for _ in range(draws)])
    low, high = np.nanquantile(sampled, [0.025, 0.975], axis=0)
    total, longitudinal, lateral = [{'factor': float(v), 'low': float(a), 'high': float(b)}
                                    for v, a, b in zip(ratios(range(len(arrays))), low, high)]
    beyond = hits[hits.bearing_deg.abs() > OTHER_DEG]
    return {'rows': len(beyond), 'tracks': int(beyond.track_id.nunique()), 'range_m': list(SIDE_RANGE_M),
            'from_deg': OTHER_DEG, 'to_deg': SIDE_DEG,
            'rows_by_class': {name: int((beyond.heading == name).sum()) for name in KINDS}, **total,
            'longitudinal_alone': longitudinal, 'lateral_alone': lateral}


def timing(loaded):
    """Best lag per recording (rows) and detector (columns): the detector frame f + lag paired with reference frame f,
    the lag with the smallest median |error| of the lead; only recordings with TIMING_MIN_FRAMES+ paired lead frames at
    lag 0. Row 'all': the best lag over all lead rows."""
    import pandas as pd
    columns = {}
    for detector, item in loaded.items():
        lead = lead_rows(item['pairs'])[['recording_id', 'frame_idx', 'track_id', 'x_est', 'y_est']]
        boxes = item['boxes']
        per_recording, pooled = {}, {}
        for lag in LAGS:
            shifted, _ = pair(lead, boxes.assign(frame_idx=boxes.frame_idx - lag))
            per_recording[lag] = shifted.groupby('recording_id').error_m.apply(lambda e: e.abs().median())
            pooled[lag] = float(shifted.error_m.abs().median())
            if lag == 0:
                count = shifted.groupby('recording_id').hit.sum()
        table = pd.DataFrame(per_recording)
        table = table[count.reindex(table.index).fillna(0) >= TIMING_MIN_FRAMES].dropna()
        best = table.idxmin(axis=1).astype(float)
        best['all'] = float(min(pooled, key=pooled.get))
        columns[detector] = best
    return pd.DataFrame(columns)


def track_means(lead):
    """Mean error of each lead track with LONG_TRACK+ paired frames."""
    per = lead[lead.hit].groupby('track_id').error_m.agg(['mean', 'size'])
    return per[per['size'] >= LONG_TRACK]['mean']


def reference_suspects(leads, lags):
    """Recordings and lead tracks where the reference is likely wrong, because every detector shows the same.

    Recording: at least two detectors have a best lag, and all are TIMING_LAG+ frames off zero the same way.
    Track: at least two detectors have its mean error, all with the same sign; their mean (the shared offset) has a
    modified z-score (0.6745 (x - median) / MAD over such tracks, Iglewicz and Hoaglin) above SUSPECT_Z."""
    import pandas as pd
    lags = lags.drop(index='all', errors='ignore')
    recordings = []
    for recording, row in lags.iterrows():
        values = row.dropna().values
        if len(values) >= 2 and (np.all(values >= TIMING_LAG) or np.all(values <= -TIMING_LAG)):
            recordings.append(recording)
    means = pd.DataFrame({detector: track_means(lead) for detector, lead in leads.items()})
    seen = means.notna().sum(axis=1)
    signs = np.sign(means).nunique(axis=1)
    means = means.assign(shared_m=means.mean(axis=1), detectors=seen)
    usable = means[(seen >= 2) & (signs == 1)].copy()
    if len(usable):
        mad = float((usable.shared_m - usable.shared_m.median()).abs().median())
        usable['z'] = 0.6745 * (usable.shared_m - usable.shared_m.median()) / mad if mad > 0 else 0.0
    else:
        usable['z'] = []
    tracks = sorted(usable.index[usable.z.abs() > SUSPECT_Z])
    return {'recordings': sorted(recordings), 'tracks': tracks,
            'table': usable.loc[tracks].sort_values('shared_m') if tracks else usable.iloc[:0]}


def drop_suspects(lead, suspects):
    return lead[~lead.recording_id.isin(suspects['recordings']) & ~lead.track_id.isin(suspects['tracks'])]


def error_split(leads):
    """Per detector: the sd of the lead's error, the part all detectors share and its own part, on frames where every
    detector has a paired box. Shared variance = mean covariance with the other detectors; own = the rest. Also the
    correlation between detectors of the per-track mean errors. Empty with fewer than two detectors."""
    import pandas as pd
    if len(leads) < 2:
        return {}
    errors = pd.DataFrame({detector: lead[lead.hit].set_index(['track_id', 'frame_idx']).error_m
                           for detector, lead in leads.items()}).dropna()
    first = next(iter(leads.values()))
    ranges = first.set_index(['track_id', 'frame_idx']).range_m.reindex(errors.index)
    out = {detector: {'frames': len(errors)} for detector in leads}
    for name, rows in (('all', errors), ('range 0-25 m', errors[ranges.values < 25])):
        if len(rows) < 2:
            continue
        cov = rows.cov()
        for detector in leads:
            shared = float(np.mean([cov.loc[detector, other] for other in leads if other != detector]))
            total = float(cov.loc[detector, detector])
            out[detector][name] = {'sd_m': math.sqrt(total), 'shared_sd_m': math.sqrt(max(shared, 0.0)),
                                   'own_sd_m': math.sqrt(max(total - shared, 0.0)), 'shared_share': shared / total}
    counts = errors.groupby(level='track_id').size()
    means = errors.groupby(level='track_id').mean()[counts >= LONG_TRACK]
    corr = means.corr()
    for detector in leads:
        out[detector]['track_mean_correlation'] = {other: float(corr.loc[detector, other]) for other in leads
                                                   if other != detector}
        out[detector]['tracks'] = len(means)
    return out


def fit_around(lead, others):
    """Other cars by heading class and the lateral error: the new parts of parameters.json, and checks for the summary.
    others: other_rows up to SIDE_DEG, reference faults left out."""
    clear = others[others.covered < CLEAR_BELOW]
    ahead = clear[clear.bearing_deg.abs() <= OTHER_DEG]
    hidden = others[(others.covered >= CLEAR_BELOW) & (others.bearing_deg.abs() <= OTHER_DEG)]
    classes = {}
    lateral = {'lead': tables(use(lead, 'lateral_m'))[LATERAL_COLUMNS].to_dict('records')}
    checks = {'halves': {'lead, lateral': check(use(lead, 'lateral_m'))[0]}, 'covered': [], 'speed': []}
    for kind in KINDS:
        rows = ahead[ahead.heading == kind]
        classes[kind] = {'cells': tables(use(rows, 'longitudinal_m')).to_dict('records'),
                         'miss_runs_frames': sorted(int(n) for n in miss_stretches(rows))}
        lateral[kind] = tables(use(rows, 'lateral_m'))[LATERAL_COLUMNS].to_dict('records')
        for name, column in (('longitudinal', 'longitudinal_m'), ('lateral', 'lateral_m')):
            checks['halves'][f'{kind}, {name}'] = check(use(rows, column))[0]
        covered_rows = hidden[hidden.heading == kind]
        for view, part in (('clear', rows), ('covered', covered_rows)):
            hits = part[part.hit]
            checks['covered'].append({'class': kind, 'view': view, 'rows': len(part), 'tracks': part.track_id.nunique(),
                                      'p_miss': float((~part.hit).mean()) if len(part) else math.nan,
                                      'longitudinal_sd_m': float(hits.longitudinal_m.std()),
                                      'lateral_sd_m': float(hits.lateral_m.std())})
        slow = rows.vx_est.abs() < SLOW_M_S
        for speed, part in ((f'under {SLOW_M_S:g} m/s', rows[slow]), (f'{SLOW_M_S:g} m/s and more', rows[~slow & rows.vx_est.notna()])):
            hits = part[part.hit]
            checks['speed'].append({'class': kind, 'speed against the ego': speed, 'rows': len(part),
                                    'tracks': part.track_id.nunique(),
                                    'p_miss': float((~part.hit).mean()) if len(part) else math.nan,
                                    'longitudinal_sd_m': float(hits.longitudinal_m.std()),
                                    'lateral_sd_m': float(hits.lateral_m.std())})
    return {'other_cars': {'classes': classes, 'heading_cos_above': HEADING_COS, 'clear_view_covered_below': CLEAR_BELOW,
                           'area': {'x_m_above': OTHER_X_M, 'y_m_below': OTHER_Y_M, 'bearing_deg_up_to': OTHER_DEG}},
            'lateral': lateral, 'angle_factor': angle_factor(clear)}, checks


def around_lines(around, checks, lead):
    """The summary's part on the other cars and the lateral error. lead: the lead's rows, for its longitudinal spread."""
    import pandas as pd
    columns = ['class', 'cell', 'rows', 'tracks', 'recordings', 'b_m', 'sd_m', 'robust_sd_m', 'tau_s', 'p_miss', 't_miss_s']
    keep = lambda cells: [c for c in cells if not c['cell'].startswith('weather')]
    hits = lead[lead.hit]
    longitudinal = {'lead': float(hits.longitudinal_m.std()),
                    **{kind: one['cells'][0]['sd_m'] for kind, one in around['other_cars']['classes'].items()}}
    lateral = {who: rows[0]['sd_m'] for who, rows in around['lateral'].items()}
    rows = [{'class': kind, **c} for kind, one in around['other_cars']['classes'].items() for c in keep(one['cells'])]
    lines = ['### Other cars (not the lead) by heading, clear view: longitudinal error and misses', '',
             f'same_way: cos of the heading against the ego above {HEADING_COS:g}; oncoming: below {-HEADING_COS:g}; '
             f'across: the rest. Clear view: under {100 * CLEAR_BELOW:g}% of the car\'s angular width covered by one '
             'nearer labelled object.', '', markdown(pd.DataFrame(rows)[columns]), '',
             '### Lateral error: lead and other cars by heading', '',
             markdown(pd.DataFrame([{'class': who, **c} for who, cells in around['lateral'].items() for c in keep(cells)])
                      [['class', *LATERAL_COLUMNS]]), '',
             'Spread of the total error (root of longitudinal and lateral squared): '
             + '; '.join(f'{who} {math.hypot(longitudinal[who], lateral[who]):.2f} m '
                         f'({longitudinal[who]:.3f} and {lateral[who]:.3f})' for who in longitudinal)
             + f'. The lead\'s range error: {float(hits.error_m.std()):.3f} m.', '',
             'Check, rows left out of the fit because the car is covered:', '', markdown(pd.DataFrame(checks['covered'])), '',
             'Check, by the car\'s speed against the ego along the road (not a condition of the model):', '',
             markdown(pd.DataFrame(checks['speed'])), '']
    f = around['angle_factor']
    ratios = [f'{name} x{v["factor"]:.2f} ({v["low"]:.2f}-{v["high"]:.2f})'
              for name, v in (('total error', f), ('longitudinal alone', f['longitudinal_alone']),
                              ('lateral alone', f['lateral_alone']))]
    halves = [f'{name} {table.B_inside_A_90pct.iloc[0]:.2f} (sd {table.sd_m_A.iloc[0]:.2f} / {table.sd_m_B.iloc[0]:.2f} m)'
              for name, table in checks['halves'].items()]
    return lines + [f'Spread at {OTHER_DEG:g}-{SIDE_DEG:g} deg over the spread within {OTHER_DEG:g} deg, inside each '
                    f'heading class, clear view, {f["range_m"][0]:g}-{f["range_m"][1]:g} m ({f["rows"]} rows of '
                    f'{f["tracks"]} cars beyond {OTHER_DEG:g} deg: '
                    + ', '.join(f'{name} {n}' for name, n in f['rows_by_class'].items()) + '): ' + '; '.join(ratios) + '.', '',
                    'Half A against half B, share of B inside the 90% range of A: ' + '; '.join(halves) + '.', '']


def fit_detector(item, lead):
    pairs = item['pairs']
    both, correlation, stretch = check(lead)
    return {'table': tables(lead), 'sizes': size_table(pairs),
            'ghosts': ghosts(item['unpaired'], item['reference'], item['test_frames']),
            'check': both, 'correlation': correlation, 'stretch': stretch, 'lead_rows': len(lead),
            'vehicle_rows': len(pairs), 'vehicle_hit': float(pairs.hit.mean()), 'duplicates': item['duplicates'],
            'miss_runs_frames': sorted(int(n) for n in miss_stretches(lead)), 'target_offset': target_offsets(lead),
            'lead_size': lead_size(lead), 'class_from_size': class_from_size(pairs, lead)}


def markdown(frame, digits=3):
    frame = frame.copy()
    for column in frame.columns:
        if frame[column].dtype.kind == 'f':
            frame[column] = frame[column].map(lambda v: '' if v != v else f'{v:.{digits}g}')
    head = '| ' + ' | '.join(map(str, frame.columns)) + ' |'
    rule = '|' + '---|' * len(frame.columns)
    body = ['| ' + ' | '.join(map(str, row)) + ' |' for row in frame.itertuples(index=False)]
    return '\n'.join([head, rule, *body])


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def read_sums(path):
    """{relative path: sha256} from a file in sha256sum format."""
    sums = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if line.strip():
            digest, name = line.split(maxsplit=1)
            sums[name.strip().lstrip('*')] = digest
    return sums


def table_sums(data, names, sums_file=None):
    """sha256 of each table (paths relative to data). With sums_file, every table must match the sum listed there."""
    expected = read_sums(sums_file) if sums_file else {}
    sums, differ = {}, []
    for name in names:
        path = Path(data) / name
        if not path.is_file():
            raise ValueError(f'{path} not found')
        sums[name] = sha256(path)
        if sums_file and sums[name] != expected.get(name):
            differ.append(name)
    if differ:
        raise ValueError(f'{", ".join(differ)} differ from {Path(sums_file).name}, so the fit would not match the shared '
                         'parameters; add --other-data to fit them anyway')
    return sums


def largest_difference(a, b):
    """Largest absolute difference between the numbers of two parameter files; None when anything else differs."""
    if isinstance(a, dict) and isinstance(b, dict):
        parts = [largest_difference(a[key], b[key]) for key in a] if a.keys() == b.keys() else [None]
    elif isinstance(a, list) and isinstance(b, list):
        parts = [largest_difference(x, y) for x, y in zip(a, b)] if len(a) == len(b) else [None]
    elif all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (a, b)):
        if a != a or b != b:                      # NaN
            return 0.0 if a != a and b != b else math.inf
        return abs(a - b)
    else:
        return 0.0 if a == b else None
    return None if None in parts else max(parts, default=0.0)


def compare_with_shared(path, shared=KRADAR / 'parameters.json'):
    """One line per detector: is the new fit the same as the shared file?"""
    name = f'pipeline/kradar/{Path(shared).name}'
    new = json.loads(Path(path).read_text(encoding='utf-8'))
    old = json.loads(Path(shared).read_text(encoding='utf-8')) if Path(shared).is_file() else {}
    lines = []
    for detector, profile in new.items():
        if detector not in old:
            lines.append(f'{detector}: not in {name}')
            continue
        difference = largest_difference(profile, old[detector])
        if difference is not None and difference < 1e-9:
            lines.append(f'{detector}: same as {name} (largest difference {difference:.1g})')
        else:
            size = 'layout' if difference is None else f'largest difference {difference:.3g}'
            lines.append(f'{detector}: differs from {name} ({size})')
    return '\n'.join(lines)


def git_state():
    root = Path(__file__).resolve().parents[1]
    try:
        commit = subprocess.run(['git', 'rev-parse', '--short=10', 'HEAD'], cwd=root, capture_output=True,
                                text=True).stdout.strip()
        status = subprocess.run(['git', 'status', '--porcelain', '--', 'pipeline'], cwd=root, capture_output=True,
                                text=True).stdout.splitlines()
        return commit, [line[3:] for line in status if line.strip()]
    except OSError:
        return 'unknown', []


def run(data, meta, detectors, output, check=True):
    meta = Path(meta) if meta else KRADAR / 'meta'
    names = ['reference/kradar_P3.parquet', *(f'candidates/kradar_{d}.parquet' for d in detectors)]
    sums = table_sums(data, names, KRADAR / 'tables.sha256' if check else None)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    commit, changed = git_state()
    lines = ['# K-Radar fit', '',
             f'Code: commit {commit}' + (f', changed: {", ".join(changed)}' if changed else ', no local changes'),
             'Data (sha256): ' + ', '.join(f'{Path(n).name} {s[:12]}' for n, s in sums.items())
             + ('' if check else ' (not checked against pipeline/kradar/tables.sha256)'),
             'Test frames only. Lead = nearest reference vehicle ahead with |y| < 2 m; rows kept when it is a Sedan.',
             'targets_over_1m_far: share of lead tracks with 20+ paired frames whose mean error is above +1 m.', '']
    parameters = {}
    columns = ['cell', 'rows', 'tracks', 'recordings', 'b_m', 'sd_m', 'robust_sd_m', 'q05_m', 'q95_m', 'sd_pct_of_range',
               'sigma_ou_m', 'sigma_white_m', 'tau_s', 'p_miss', 't_miss_s', 'misses_0.5s_up', 'misses_1s_up',
               'misses_2s_up', 'targets_over_1m_far', 'targets_over_1m_near']
    loaded = {detector: load(data, meta, detector) for detector in detectors}
    lags = timing(loaded)
    suspects = reference_suspects({d: lead_rows(item['pairs']) for d, item in loaded.items()}, lags)
    leads = {d: drop_suspects(lead_rows(item['pairs']), suspects) for d, item in loaded.items()}
    split = error_split(leads)
    # Other cars: the same two checks, on their longitudinal errors. Rows left out are the same for every detector.
    others = {d: drop_suspects(other_rows(item['pairs'], SIDE_DEG), suspects) for d, item in loaded.items()}
    faults = reference_suspects({d: use(rows[rows.bearing_deg.abs() <= OTHER_DEG], 'longitudinal_m')
                                 for d, rows in others.items()}, lags)
    others = {d: drop_suspects(rows, faults) for d, rows in others.items()}
    lags.to_csv(output / 'check_timing.csv', index_label='recording_id')
    off = lags.drop(index='all')
    off = off[(off.fillna(0) != 0).any(axis=1)]
    lines += ['## Checks on the data', '',
              'Duplicates dropped (same class, same frame, < 1 m): '
              + ', '.join(f'{d} {item["duplicates"]}' for d, item in loaded.items()) + '.', '',
              f'Timing: best lag over all lead rows (frames): '
              + ', '.join(f'{d} {lags.loc["all", d]:+.0f}' for d in detectors)
              + f'. {len(lags) - 1} recordings with {TIMING_MIN_FRAMES}+ paired lead frames; those with a best lag '
              'other than 0 for any detector:', '', markdown(off.reset_index(names='recording_id'), 2), '',
              'Left out as reference faults (the same rows for every detector): recordings '
              + (', '.join(suspects['recordings']) or 'none') + ' (every detector off by '
              f'{TIMING_LAG}+ frames the same way); lead tracks ' + (', '.join(suspects['tracks']) or 'none')
              + f' (offset shared by the detectors, modified z-score above {SUSPECT_Z}).', '']
    if len(suspects['table']):
        lines += [markdown(suspects['table'].reset_index(names='track_id')), '']
    if len(faults['table']):
        lines += ['Other cars left out by the same rule (offset shared by the detectors):', '',
                  markdown(faults['table'].reset_index(names='track_id')), '']
    if split:
        rows = [{'detector': d, 'frames': s['frames'], **{f'{k} {c}': s.get(c, {}).get(k, math.nan) for c in ('all', 'range 0-25 m')
                                                          for k in ('sd_m', 'shared_sd_m', 'own_sd_m')}}
                for d, s in split.items()]
        import pandas as pd
        lines += ['Shared part: on frames where every detector has the lead, the covariance between detectors is the '
                  'error they share (a reference error, or one all of them make); the rest is the detector\'s own.', '',
                  markdown(pd.DataFrame(rows)), '',
                  'Correlation between detectors of the per-track mean errors: '
                  + '; '.join(f'{d}: ' + ', '.join(f'{o} {v:.2f}' for o, v in s['track_mean_correlation'].items())
                              for d, s in split.items()) + '.', '']
    for detector in detectors:
        result = fit_detector(loaded[detector], leads[detector])
        around, around_checks = fit_around(leads[detector], others[detector])
        around['other_cars']['reference_left_out'] = {'recordings': suspects['recordings'],
                                                      'tracks': sorted({*suspects['tracks'], *faults['tracks']})}
        folder = output / detector
        folder.mkdir(exist_ok=True)
        result['table'].to_csv(folder / 'parameters.csv', index=False)
        result['sizes'].to_csv(folder / 'sizes.csv', index=False)
        result['check'].to_csv(folder / 'check_halves.csv', index=False)
        result['correlation'].to_csv(folder / 'check_correlation.csv', index=False)
        result['stretch'].to_csv(folder / 'check_miss_stretches.csv', index=False)
        parameters[detector] = {'frame_period_s': DT_S, 'cells': result['table'].to_dict('records'),
                                'miss_runs_frames': result['miss_runs_frames'],
                                'sizes': result['sizes'].to_dict('records'), 'ghosts': result['ghosts'],
                                'target_offset': result['target_offset'], 'duplicates_dropped': result['duplicates'],
                                'reference_left_out': {k: suspects[k] for k in ('recordings', 'tracks')},
                                'error_split': split.get(detector, {}), 'lead_size': result['lead_size'],
                                'class_from_size': result['class_from_size'], **around}
        offset = result['target_offset']
        spread = ', '.join(f'{name} {cell["sd_m"]:.3f}' for name, cell in offset['residual'].items())
        halves = result['check'][['cell', 'rows_A', 'rows_B', 'b_m_A', 'b_m_B', 'sd_m_A', 'sd_m_B', 'tau_s_A', 'tau_s_B',
                                  'p_miss_A', 'p_miss_B', 't_miss_s_A', 't_miss_s_B', 'B_inside_A_90pct']]
        g = result['ghosts']
        lines += [f'## {detector}', '',
                  f'Reference vehicles in the area (test frames): {result["vehicle_rows"]}, paired '
                  f'{result["vehicle_hit"]:.3f}. Lead rows: {result["lead_rows"]} (after the reference faults).', '',
                  '### Lead: distance error and misses', '', markdown(result['table'][columns]), '',
                  '### Lead: whole-track offsets (fitted plugin, offset "target")', '',
                  f'Mean error of each of the {len(offset["offsets_m"])} lead tracks with {offset["min_frames"]}+ '
                  f'paired frames, m: ' + ', '.join(f'{v:.2f}' for v in offset['offsets_m']) + '.', '',
                  f'Error around each track\'s mean: sd {spread} m; tau {offset["tau_s"]:.2f} s, '
                  f'OU share of the variance {offset["share_ou"]:.2f}.', '',
                  *around_lines(around, around_checks, leads[detector]), '### Sizes per class', '', markdown(result['sizes']), '',
                  *size_lines(result['lead_size'], result['class_from_size']),
                  f'Unpaired boxes in the ego lane: {g["unpaired_in_lane_per_s"]:.3f} per second; with no reference '
                  f'object within 5 m: {g["nothing_within_5m_per_s"]:.3f} per second '
                  f'({g["nothing_within_5m_conf_0.5_per_s"]:.3f} with confidence >= 0.5).', '',
                  '### Check: half A against half B of the recordings', '', markdown(halves), '',
                  markdown(result['correlation'].iloc[[1, 2, 5, 10, 20, 30]]), '', markdown(result['stretch']), '']
    (output / 'parameters.json').write_text(json.dumps(parameters, indent=1, default=float), encoding='utf-8')
    (output / 'summary.md').write_text('\n'.join(lines), encoding='utf-8')
    return output / 'summary.md'
