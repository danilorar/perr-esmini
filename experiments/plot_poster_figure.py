"""Poster figure: extra crashes per sensor error type at its K-Radar size (1x, L4DR), rear-end and crossing.

Usage: python experiments/plot_poster_figure.py
Reads output/grids/sensor_breakdown_*/results.csv (docs/EXPERIMENTS.md, "Sensor breakdown");
writes poster/content-images/poster_results.png. Colours as in poster/aep-poster.tex.
"""
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parent.parent
CONTROLLERS = {'hidrive': ('AEB', '#D55E00'), 'acc': ('ACC', '#009E73'), 'alks_r157sm': ('ALKS', '#CC79A7')}
# label, grid, error type
BARS = [('Missed,\ntarget gone', 'vanish_', 'detection'), ('Missed,\nposition guessed', '', 'detection'),
        ('Range', '', 'range'), ('Lateral', '', 'lateral'), ('Size', '', 'size')]


def extra_crashes(grid, controller, kind):
    """Mean over cases of crash rate minus crash rate without error, in points, with a 95% bootstrap interval."""
    data = pd.read_csv(REPO / f'output/grids/sensor_breakdown_{grid}/results.csv')
    if not data.status.isin(['completed', 'completed_with_warnings']).all():
        raise ValueError(f'{grid}: failed runs')
    data['hit'] = data.collision.astype(str).eq('True') * 100.0
    rate = data.groupby(['group', 'scenario']).hit.mean()
    change = (rate[f'{controller}_l4dr_{kind}_1x'] - rate[f'{controller}_none']).to_numpy()
    means = change[np.random.default_rng(0).integers(0, len(change), (10000, len(change)))].mean(axis=1)
    return change.mean(), *np.percentile(means, [2.5, 97.5])


def panel(ax, situation, controllers, title):
    width = 0.27
    for i, controller in enumerate(controllers):
        name, colour = CONTROLLERS[controller]
        for x, (_, variant, kind) in enumerate(BARS):
            mean, low, high = extra_crashes(variant + situation, controller, kind)
            print(f'{situation:9s}{name:5s}{variant}{kind:10s}{mean:6.2f} [{low:.2f}, {high:.2f}]')
            at = x + (i - (len(controllers) - 1) / 2) * width
            ax.bar(at, mean, width - 0.03, color=colour, label=name if x == 0 else None, zorder=3)
            if high > low:
                ax.plot([at, at], [low, high], color='#333333', lw=2, zorder=4)
            ax.text(at, max(mean, high) + 0.25, f'{mean:.1f}' if abs(mean) >= 0.05 else '0', ha='center', va='bottom',
                    fontsize=17, color='#333333')
    ax.set_xticks(range(len(BARS)), [bar[0] for bar in BARS])
    ax.set_ylim(0, 12)
    ax.set_yticks([0, 5, 10])
    ax.set_ylabel('Extra crashes\n(% points)')
    ax.set_title(title, loc='left', fontweight='bold')
    ax.grid(axis='y', alpha=0.25, zorder=0)
    ax.spines[['top', 'right']].set_visible(False)
    ax.tick_params(axis='x', length=0)
    ax.legend(loc='upper right', ncols=3, frameon=False)


def main():
    plt.rcParams.update({'font.size': 19, 'axes.titlesize': 21, 'axes.labelsize': 18})
    figure, (top, bottom) = plt.subplots(2, 1, figsize=(12, 8), constrained_layout=True)
    panel(top, 'ccr', list(CONTROLLERS), '(a) Rear-end: 0% crashes without errors')
    panel(bottom, 'crossing', ['hidrive'], '(b) Crossing cyclist: 61% crashes without errors')
    figure.savefig(REPO / 'poster/content-images/poster_results.png', dpi=160, facecolor='white')


if __name__ == '__main__':
    main()
