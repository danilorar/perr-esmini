"""
Poster figure: 3-panel results for the AEP project poster.

Usage:
    python3 experiments/plot_poster_figure.py

Reads (all required unless marked optional):
  output/grids/baseline_comparison/results.csv   [optional — panel (a)]
  output/grids/fragility_miss_rate/results.csv
  output/grids/fragility_offset/results.csv

Produces:
  output/poster_results.png
  Copy to poster/content-images/poster_results.png before compiling.

Colours match the LaTeX poster exactly (Okabe-Ito):
  AEB  #D55E00   ACC  #009E73   ALKS  #CC79A7
"""
import csv
import sys
from pathlib import Path
import numpy as np
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.lines as mlines

REPO = Path(__file__).parent.parent
OUT  = REPO / 'output'

# Exact colours from aep-poster.tex
CTRL_COLORS = {
    'hidrive':    '#D55E00',
    'acc':        '#009E73',
    'alks_r157sm':'#CC79A7',
}
CTRL_LABELS = {
    'hidrive':    'AEB (HiDrive)',
    'acc':        'ACC',
    'alks_r157sm':'ALKS R157',
}
CONTROLLERS = ['hidrive', 'acc', 'alks_r157sm']

KRADAR_MISS_RATE = 0.12121341349296892   # K-Radar PV-RCNN baseline
KRADAR_OFFSET_M  = 0.0                   # no systematic offset in baseline


def load_csv(grid_name):
    path = OUT / 'grids' / grid_name / 'results.csv'
    if not path.exists():
        return None
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def is_collision(row):
    return row.get('collision', '').strip().lower() in ('true', '1')


def wilson_ci(n, hits, z=1.96):
    """Return (p, lo, hi) with 95 % Wilson score interval."""
    if n == 0:
        return np.nan, np.nan, np.nan
    p = hits / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2*n)) / denom
    half   = z * np.sqrt(p*(1-p)/n + z**2/(4*n**2)) / denom
    return p, max(0.0, centre - half), min(1.0, centre + half)


# ---------------------------------------------------------------------------
# Panel (a): baseline comparison
# ---------------------------------------------------------------------------

def panel_baseline(ax, rows):
    """Grouped bars: no-errors vs K-Radar baseline, per controller."""
    groups    = ['no_errors', 'kradar_baseline']
    glabels   = ['No errors', 'K-Radar\nbaseline']
    x         = np.arange(len(CONTROLLERS))
    bar_w     = 0.35

    for gi, (grp, glabel) in enumerate(zip(groups, glabels)):
        ps, errs = [], []
        for ctrl in CONTROLLERS:
            subset = [r for r in rows
                      if r['controller'] == ctrl and r['group'] == grp]
            n    = len(subset)
            hits = sum(1 for r in subset if is_collision(r))
            p, lo, hi = wilson_ci(n, hits)
            ps.append(p)
            errs.append((p - lo, hi - p) if not np.isnan(p) else (0, 0))

        err_lo = [e[0] for e in errs]
        err_hi = [e[1] for e in errs]
        offset = (gi - 0.5) * bar_w
        bars = ax.bar(x + offset, ps, bar_w,
                      color=[CTRL_COLORS[c] for c in CONTROLLERS],
                      alpha=0.90 if grp == 'kradar_baseline' else 0.45,
                      label=glabel,
                      yerr=[err_lo, err_hi], capsize=4,
                      error_kw={'elinewidth': 1.5, 'ecolor': 'black'})
        # hatch to distinguish no-errors
        if grp == 'no_errors':
            for bar in bars:
                bar.set_hatch('//')
                bar.set_edgecolor('black')
                bar.set_linewidth(0.6)

    ax.set_xticks(x)
    ax.set_xticklabels([CTRL_LABELS[c] for c in CONTROLLERS], fontsize=10)
    ax.set_ylabel('Collision rate', fontsize=11)
    ax.set_ylim(0, 0.20)   # zoom to 20% — all bars are under 10%, 100% wastes space
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f'{y:.0%}'))
    ax.grid(axis='y', alpha=0.3)
    ax.set_title('(a) Perfect vs K-Radar perception', fontsize=12, fontweight='bold', pad=6)

    # Manual legend: solid fill = K-Radar, hatched = no errors
    from matplotlib.patches import Patch
    legend_handles = [
        Patch(facecolor='grey', alpha=0.45, hatch='//', edgecolor='black',
              linewidth=0.6, label='No errors'),
        Patch(facecolor='grey', alpha=0.90, label='K-Radar baseline'),
    ]
    ax.legend(handles=legend_handles, fontsize=9, loc='upper left')


# ---------------------------------------------------------------------------
# Panel (b)/(c): continuous fragility curves
# ---------------------------------------------------------------------------

def panel_curve(ax, rows, level_col, x_vals, group_key, kradar_x,
                xlabel, panel_label, pct_x=False):
    """P(collision) vs a continuous parameter for all 3 controllers."""
    for ctrl in CONTROLLERS:
        ps, lo_arr, hi_arr = [], [], []
        for xv in x_vals:
            xv_cmp = xv / 100.0 if pct_x else xv
            subset = [r for r in rows
                      if r['controller'] == ctrl
                      and r['group'] == group_key
                      and abs(float(r.get(level_col) or 'nan') - xv_cmp) < 1e-9]
            n    = len(subset)
            hits = sum(1 for r in subset if is_collision(r))
            p, lo, hi = wilson_ci(n, hits)
            ps.append(p); lo_arr.append(lo); hi_arr.append(hi)

        ps    = np.array(ps)
        lo_a  = np.array(lo_arr)
        hi_a  = np.array(hi_arr)
        c = CTRL_COLORS[ctrl]
        ax.plot(x_vals, ps, 'o-', color=c, label=CTRL_LABELS[ctrl],
                lw=2.2, ms=7, zorder=3)
        ax.fill_between(x_vals, lo_a, hi_a, color=c, alpha=0.15, zorder=2)

    # K-Radar reference line (skip if kradar_x is None)
    if kradar_x is not None:
        kx = kradar_x * 100 if pct_x else kradar_x
        if min(x_vals) <= kx <= max(x_vals):
            ax.axvline(kx, color='black', linestyle='--', lw=1.4, alpha=0.55,
                       label='K-Radar', zorder=1)

    ax.set_xlabel(xlabel, fontsize=11)
    ax.set_ylabel('Collision rate', fontsize=11)
    ax.set_ylim(-0.03, 1.05)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f'{y:.0%}'))
    ax.grid(alpha=0.3)
    ax.legend(fontsize=9)
    ax.set_title(panel_label, fontsize=12, fontweight='bold', pad=6)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    miss_rows   = load_csv('fragility_miss_rate')
    offset_rows = load_csv('fragility_offset')
    baseline_rows = load_csv('baseline_comparison')

    if miss_rows is None or offset_rows is None:
        print('ERROR: fragility grids missing. Run Stage B first.')
        sys.exit(1)

    has_baseline = baseline_rows is not None
    if not has_baseline:
        print('WARNING: baseline_comparison not ready — generating 2-panel figure.')

    n_panels = 3 if has_baseline else 2
    fig, axes = plt.subplots(1, n_panels,
                             figsize=(7.0 * n_panels, 4.2),   # shorter → smaller height on poster
                             constrained_layout=True)
    if n_panels == 2:
        ax_miss, ax_off = axes
    else:
        ax_base, ax_miss, ax_off = axes

    matplotlib.rcParams.update({'font.size': 11})

    # --- panel (a) ---
    if has_baseline:
        panel_baseline(ax_base, baseline_rows)

    # --- panel (b): miss rate ---
    miss_levels_raw = [0.0,
                       0.06060670673648446,
                       0.12121341349296892,
                       0.24242682698593784,
                       0.5]
    miss_pct = [v * 100 for v in miss_levels_raw]

    # remap rows to pct column for filtering
    miss_rows_pct = []
    for r in miss_rows:
        r2 = dict(r)
        v  = r2.get('errors.detection_spatial_v1.base_miss_rate', '')
        if v:
            r2['miss_rate_pct'] = str(float(v) * 100)
        miss_rows_pct.append(r2)

    b_label = '(b) Miss-rate fragility' if has_baseline else '(a) Miss-rate fragility'
    panel_curve(ax_miss, miss_rows_pct,
                level_col='miss_rate_pct',
                x_vals=miss_pct,
                group_key='miss_rate',
                kradar_x=KRADAR_MISS_RATE * 100,   # x_vals are in %, so kradar_x must be too
                xlabel='Detection miss rate (%)',
                panel_label=b_label,
                pct_x=False)

    # --- panel (c): offset ---
    offset_levels = [0.0, 2.0, 5.0, 10.0, 20.0]
    c_label = '(c) Range-offset fragility' if has_baseline else '(b) Range-offset fragility'
    panel_curve(ax_off, offset_rows,
                level_col='errors.fitted.offset_m',
                x_vals=offset_levels,
                group_key='offset_m',
                kradar_x=None,   # K-Radar offset=0 m coincides with y-axis — skip the line
                xlabel='Range offset (m)',
                panel_label=c_label,
                pct_x=False)

    out_path = OUT / 'poster_results.png'
    fig.savefig(out_path, dpi=180, bbox_inches='tight')
    print(f'Saved: {out_path}')
    print('Copy to poster/content-images/poster_results.png')
    plt.close()


if __name__ == '__main__':
    main()
