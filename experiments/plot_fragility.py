"""
Plot fragility curves for Stage B experiments.

Usage:
    python3 experiments/plot_fragility.py

Reads:
  output/grids/fragility_miss_rate/results.csv
  output/grids/fragility_offset/results.csv
  output/grids/fragility_lost_target/results.csv

Produces:
  output/fragility_curves.png   (3-panel figure)
"""
import csv
import sys
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.lines as mlines

REPO = Path(__file__).parent.parent
OUT  = REPO / 'output'

CTRL_LABELS = {
    'hidrive':    'HiDrive (AEB)',
    'acc':        'ACC',
    'alks_r157sm':'ALKS R157',
}
CTRL_COLORS = {
    'hidrive':    '#e05c2a',
    'acc':        '#2a7ae0',
    'alks_r157sm':'#2aab5a',
}
CONTROLLERS = ['hidrive', 'acc', 'alks_r157sm']

# K-Radar baseline reference values (vertical lines)
KRADAR_MISS_RATE = 0.12121341349296892
KRADAR_OFFSET    = 0.0   # no systematic offset in baseline


def load_grid_results(grid_name):
    path = OUT / 'grids' / grid_name / 'results.csv'
    if not path.exists():
        print(f'  MISSING: {path}')
        return []
    rows = []
    with open(path, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            rows.append(row)
    return rows


def collision_rate_ci(rows, group_key, ctrl, level_col, level_val):
    """P(collision) and 95% bootstrap CI for a specific (level, controller) slice."""
    subset = [r for r in rows
              if r['controller'] == ctrl
              and r['group'] == group_key
              and abs(float(r.get(level_col, 'nan') or 'nan') - level_val) < 1e-9]
    if not subset:
        return None, None, None
    n = len(subset)
    hits = sum(1 for r in subset if r.get('collision') in ('True', '1', 'true'))
    p = hits / n
    # Wilson score CI
    z = 1.96
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2*n)) / denom
    half = z * np.sqrt(p*(1-p)/n + z**2/(4*n**2)) / denom
    return p, max(0, centre - half), min(1, centre + half)


def plot_panel_continuous(ax, rows, level_col, levels, group_key, kradar_val, xlabel, title):
    """Plot P(collision) vs a continuous parameter for all 3 controllers."""
    for ctrl in CONTROLLERS:
        ps, lo_cis, hi_cis = [], [], []
        for lv in levels:
            p, lo, hi = collision_rate_ci(rows, group_key, ctrl, level_col, lv)
            ps.append(p if p is not None else np.nan)
            lo_cis.append(lo if lo is not None else np.nan)
            hi_cis.append(hi if hi is not None else np.nan)
        ps = np.array(ps); lo_cis = np.array(lo_cis); hi_cis = np.array(hi_cis)
        ax.plot(levels, ps, 'o-', color=CTRL_COLORS[ctrl],
                label=CTRL_LABELS[ctrl], lw=2, ms=6)
        ax.fill_between(levels, lo_cis, hi_cis,
                        color=CTRL_COLORS[ctrl], alpha=0.15)

    if kradar_val is not None:
        ax.axvline(kradar_val, color='black', linestyle='--', lw=1.2, alpha=0.6,
                   label='K-Radar baseline')

    ax.set_xlabel(xlabel, fontsize=10)
    ax.set_ylabel('P(collision)', fontsize=10)
    ax.set_title(title, fontsize=11, fontweight='bold')
    ax.set_ylim(-0.05, 1.05)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f'{y:.0%}'))
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=9)


def plot_panel_binary(ax, rows, groups, group_labels, title):
    """Plot P(collision) for two discrete modes side by side."""
    x = np.arange(len(groups))
    width = 0.25
    for i, ctrl in enumerate(CONTROLLERS):
        ps, errs = [], []
        for grp in groups:
            subset = [r for r in rows
                      if r['controller'] == ctrl and r['group'] == grp]
            if not subset:
                ps.append(np.nan); errs.append(0); continue
            n    = len(subset)
            hits = sum(1 for r in subset if r.get('collision') in ('True', '1', 'true'))
            p    = hits / n
            # Wilson half-width for error bar
            z = 1.96
            denom = 1 + z**2/n
            half = z * np.sqrt(p*(1-p)/n + z**2/(4*n**2)) / denom
            ps.append(p); errs.append(half)
        offset = (i - 1) * width
        ax.bar(x + offset, ps, width, label=CTRL_LABELS[ctrl],
               color=CTRL_COLORS[ctrl], alpha=0.85, yerr=errs,
               capsize=4, error_kw={'elinewidth': 1.2})

    ax.set_xticks(x)
    ax.set_xticklabels(group_labels, fontsize=11)
    ax.set_ylabel('P(collision)', fontsize=10)
    ax.set_title(title, fontsize=11, fontweight='bold')
    ax.set_ylim(-0.05, 1.05)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f'{y:.0%}'))
    ax.grid(axis='y', alpha=0.3)
    ax.legend(fontsize=9)


def main():
    miss_rows   = load_grid_results('fragility_miss_rate')
    offset_rows = load_grid_results('fragility_offset')
    lt_rows     = load_grid_results('fragility_lost_target')

    missing = [n for n, r in [('miss_rate', miss_rows), ('offset', offset_rows), ('lost_target', lt_rows)] if not r]
    if missing:
        print(f'Missing grids: {missing}. Run Stage B first.')
        sys.exit(1)

    fig, axes = plt.subplots(1, 3, figsize=(16, 5))
    fig.suptitle('Fragility curves — P(collision) vs perception error parameter\n'
                 '101 avoidable TASC scenarios, 10 seeds, 95% Wilson CI shaded',
                 fontsize=12, fontweight='bold')

    # B-1: miss rate
    miss_levels = [0.0, 0.06060670673648446, 0.12121341349296892, 0.24242682698593784, 0.5]
    miss_pct    = [v * 100 for v in miss_levels]
    miss_rows_pct = []
    for r in miss_rows:
        r2 = dict(r)
        v = r2.get('errors.detection_spatial_v1.base_miss_rate')
        if v:
            r2['miss_pct'] = str(float(v) * 100)
        miss_rows_pct.append(r2)
    plot_panel_continuous(axes[0], miss_rows_pct, 'miss_pct', miss_pct,
                          'miss_rate', KRADAR_MISS_RATE * 100,
                          'Miss rate (%)', 'B-1: Miss rate sweep')

    # B-2: offset
    offset_levels = [0.0, 2.0, 5.0, 10.0, 20.0]
    plot_panel_continuous(axes[1], offset_rows, 'errors.fitted.offset_m', offset_levels,
                          'offset_m', KRADAR_OFFSET,
                          'Range offset (m)', 'B-2: Systematic offset sweep')

    # B-3: lost_target
    plot_panel_binary(axes[2], lt_rows,
                      groups=['predict', 'vanish'],
                      group_labels=['predict\n(frozen estimate)', 'vanish\n(target gone)'],
                      title='B-3: Lost-target mode')

    plt.tight_layout()
    out_path = OUT / 'fragility_curves.png'
    plt.savefig(out_path, dpi=150, bbox_inches='tight')
    print(f'Saved: {out_path}')
    plt.close()


if __name__ == '__main__':
    main()
