"""
Poster figure: 2-panel results for the AEP project poster.

Panel A — Grouped sensitivity (Morris μ*):
  4 human-readable error groups × 3 controllers.
  Shows which class of error matters and to which controller.

Panel B — Range-offset fragility:
  Collision rate vs systematic range offset (the dominant failure mode).

Usage:
    python3 experiments/plot_poster_figure.py

Reads:
  output/grids/morris_screening/morris_indices.csv
  output/grids/fragility_offset/results.csv

Produces:
  output/poster_results.png
  Copy to poster/content-images/poster_results.png before compiling.

Colours match aep-poster.tex exactly (Okabe-Ito, colour-blind safe):
  AEB  #D55E00   ACC  #009E73   ALKS  #CC79A7
"""
import csv
from pathlib import Path
import numpy as np
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

REPO = Path(__file__).parent.parent
OUT  = REPO / 'output'

# --- identical to aep-poster.tex colour definitions ---
CTRL_COLORS = {
    'hidrive':    '#D55E00',
    'acc':        '#009E73',
    'alks_r157sm':'#CC79A7',
}
CTRL_LABELS = {
    'hidrive':    'AEB',
    'acc':        'ACC',
    'alks_r157sm':'ALKS R157',
}
CONTROLLERS = ['hidrive', 'acc', 'alks_r157sm']

# --- Morris parameter groupings (max μ* within group per controller) ---
GROUPS = {
    'Detection\ngaps':    ['base_miss_rate', 'miss_mean_s'],
    'Range\nerrors':      ['offset_m', 'spread_scale', 'range_slope_per_m', 'range_start_m'],
    'Lost\ntarget':       ['lost_target'],
    'Size &\nangle':      ['length_sigma_ref', 'angle_slope_per_deg'],
}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def load_csv(path):
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def wilson_ci(n, hits, z=1.96):
    if n == 0:
        return np.nan, np.nan, np.nan
    p = hits / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2*n)) / denom
    half   = z * np.sqrt(p*(1-p)/n + z**2/(4*n**2)) / denom
    return p, max(0.0, centre - half), min(1.0, centre + half)


def is_collision(row):
    return row.get('collision', '').strip().lower() in ('true', '1')


# ---------------------------------------------------------------------------
# Panel A: grouped Morris sensitivity
# ---------------------------------------------------------------------------

def panel_sensitivity(ax, morris_rows):
    group_names = list(GROUPS.keys())
    n_groups = len(group_names)
    n_ctrl   = len(CONTROLLERS)
    bar_w    = 0.22
    x        = np.arange(n_groups)

    # max μ* within each group per controller
    mu_star = {}
    for ctrl in CONTROLLERS:
        ctrl_rows = {r['parameter']: float(r['mu_star'])
                     for r in morris_rows if r['controller'] == ctrl}
        mu_star[ctrl] = [
            max((ctrl_rows.get(p, 0.0) for p in GROUPS[g]), default=0.0)
            for g in group_names
        ]

    for i, ctrl in enumerate(CONTROLLERS):
        offset = (i - 1) * bar_w
        vals = mu_star[ctrl]
        bars = ax.bar(x + offset, vals, bar_w,
                      color=CTRL_COLORS[ctrl],
                      label=CTRL_LABELS[ctrl],
                      zorder=3,
                      alpha=0.92)

    # clean up
    ax.set_xticks(x)
    ax.set_xticklabels(group_names, ha='center')
    ax.set_ylabel('Sensitivity  (Morris μ*)', labelpad=10)
    ax.set_title('(a)  What breaks each controller?', pad=12, loc='left')
    ax.set_ylim(0, 1.25)
    ax.yaxis.set_major_locator(mticker.MultipleLocator(0.25))
    ax.yaxis.set_minor_locator(mticker.MultipleLocator(0.125))
    ax.grid(axis='y', which='major', alpha=0.25, zorder=0)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)

    # annotation: ALKS is zero everywhere
    ax.annotate('ALKS: 0 across\nall error types',
                xy=(x[-1] + bar_w, 0.03),
                xytext=(2.9, 0.38),
                fontsize=15, color=CTRL_COLORS['alks_r157sm'],
                fontstyle='italic',
                arrowprops=dict(arrowstyle='->', color=CTRL_COLORS['alks_r157sm'],
                                lw=1.6))

    ax.legend(loc='upper left', framealpha=0.0)


# ---------------------------------------------------------------------------
# Panel B: range-offset fragility
# ---------------------------------------------------------------------------

def panel_offset(ax, offset_rows):
    levels = [0.0, 2.0, 5.0, 10.0, 20.0]

    for ctrl in CONTROLLERS:
        ps, lo_arr, hi_arr = [], [], []
        for lv in levels:
            subset = [r for r in offset_rows
                      if r['controller'] == ctrl
                      and r['group'] == 'offset_m'
                      and abs(float(r.get('errors.fitted.offset_m') or 'nan') - lv) < 1e-9]
            n    = len(subset)
            hits = sum(1 for r in subset if is_collision(r))
            p, lo, hi = wilson_ci(n, hits)
            ps.append(p); lo_arr.append(lo); hi_arr.append(hi)

        ps    = np.array(ps)
        lo_a  = np.array(lo_arr)
        hi_a  = np.array(hi_arr)
        c = CTRL_COLORS[ctrl]
        ax.plot(levels, ps, 'o-', color=c, label=CTRL_LABELS[ctrl],
                lw=3.5, ms=14, zorder=3, solid_capstyle='round')
        ax.fill_between(levels, lo_a, hi_a, color=c, alpha=0.15, zorder=2)

    ax.set_xlabel('Systematic range offset  (m)', labelpad=10)
    ax.set_ylabel('Collision rate', labelpad=10)
    ax.set_title('(b)  How much does range offset matter?', pad=12, loc='left')
    ax.set_xlim(-0.5, 21)
    ax.set_ylim(-0.03, 1.08)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda y, _: f'{y:.0%}'))
    ax.xaxis.set_major_locator(mticker.MultipleLocator(5))
    ax.xaxis.set_minor_locator(mticker.MultipleLocator(1))
    ax.grid(axis='y', which='major', alpha=0.25, zorder=0)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)

    # threshold annotations
    ax.annotate('', xy=(5, 0.86), xytext=(5, 1.06),
                arrowprops=dict(arrowstyle='->', color=CTRL_COLORS['hidrive'], lw=2.0))
    ax.text(5.3, 1.04, 'AEB fails\nat 5 m', color=CTRL_COLORS['hidrive'],
            fontsize=16, va='top')

    ax.annotate('', xy=(10, 0.88), xytext=(10, 0.72),
                arrowprops=dict(arrowstyle='->', color=CTRL_COLORS['acc'], lw=2.0))
    ax.text(10.3, 0.74, 'ACC fails\nat 10 m', color=CTRL_COLORS['acc'],
            fontsize=16, va='bottom')

    ax.legend(loc='center right', framealpha=0.0)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    morris_path = OUT / 'grids' / 'morris_screening' / 'morris_indices.csv'
    offset_path = OUT / 'grids' / 'fragility_offset'  / 'results.csv'

    for p in [morris_path, offset_path]:
        if not p.exists():
            print(f'MISSING: {p}'); return

    morris_rows = load_csv(morris_path)
    offset_rows = load_csv(offset_path)

    # --- poster-scale rcParams ---
    matplotlib.rcParams.update({
        'font.family':          'sans-serif',
        'font.size':            20,
        'axes.titlesize':       22,
        'axes.labelsize':       20,
        'xtick.labelsize':      18,
        'ytick.labelsize':      18,
        'legend.fontsize':      18,
        'legend.frameon':       False,
        'lines.linewidth':      3.5,
        'lines.markersize':     14,
        'axes.linewidth':       1.6,
        'xtick.major.width':    1.6,
        'ytick.major.width':    1.6,
        'xtick.major.size':     7,
        'ytick.major.size':     7,
        'xtick.minor.width':    1.0,
        'xtick.minor.size':     4,
        'figure.facecolor':     'white',
        'axes.facecolor':       'white',
    })

    fig, (ax_a, ax_b) = plt.subplots(1, 2, figsize=(26, 4.5),
                                      constrained_layout=True)

    panel_sensitivity(ax_a, morris_rows)
    panel_offset(ax_b, offset_rows)

    out_path = OUT / 'poster_results.png'
    fig.savefig(out_path, dpi=160, bbox_inches='tight', facecolor='white')
    print(f'Saved: {out_path}')
    plt.close()


if __name__ == '__main__':
    main()
