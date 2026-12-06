"""Poster figure: extra AEB crashes per 100 runs against a perfect sensor, for each sensor error alone and for all together
(K-Radar size, L4DR), in each situation.

Usage: python experiments/plot_poster_figure.py
Reads output/grids/sensor_breakdown_*/results.csv and confirm_*/results.csv (docs/EXPERIMENTS.md, "Sensor breakdown");
writes poster/content-images/poster_results.pdf.
"""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

REPO = Path(__file__).resolve().parent.parent
SITUATIONS = [('Standing\ncar', 'ccr', 'ncap_ccrs'), ('Slower\ncar', 'ccr', 'ncap_ccrm'),
              ('Braking\ncar', 'ccr', 'ncap_ccrb'), ('Real\ncases', 'ccr', 'tasc_car'), ('Crossing\ncyclist', 'crossing', 'ncap_cb')]
SOURCES = [(0, 2, 'Euro NCAP'), (3, 3, 'TASC'), (4, 4, 'Euro NCAP')]
BLUE = '#003050'
# label, colour, grid prefix, error type. vanish_: a lost target is gone (forgotten), otherwise it is predicted (remembered).
INDIVIDUAL = [('Target lost and forgotten', '#D55E00', 'vanish_', 'detection'), ('Wrong distance', '#0072B2', '', 'range'),
              ('Wrong side position', '#8A9BA8', '', 'lateral'), ('Wrong size', '#C9D1D6', '', 'size')]
COMBINED = [('AEB forgets lost target', '#D55E00', 'vanish_', 'all'), ('AEB remembers lost target', '#F2B68A', '', 'all')]


def load(name, cases):
    data = pd.read_csv(REPO / f'output/grids/{name}/results.csv')
    if not data.status.isin(['completed', 'completed_with_warnings']).all():
        raise ValueError(f'{name}: failed runs')
    data = data[data.scenario.str.startswith(cases)]
    return data.assign(hit=100.0 * data.collision.astype(str).eq('True'))


def extra_crashes(prefix, grid, cases, kind):
    """Crashes per 100 runs with this error (seeds 0 to 9 and 10 to 19 together), minus those without errors."""
    first = load(f'sensor_breakdown_{prefix}{grid}', cases)
    perfect = first[first.group == 'hidrive_none'].hit.mean()
    if kind == 'all' and prefix:
        return load('sensor_breakdown_vanish_all', cases).hit.mean() - perfect
    second = load(f'confirm_all_{grid}' if kind == 'all' else f'confirm_{grid}', cases)
    group = f'hidrive_l4dr_{kind}_1x'
    return pd.concat([first[first.group == group], second[second.group == prefix + group]]).hit.mean() - perfect


def panel(ax, title, errors):
    width = 0.8 / len(errors)
    for i, (label, colour, prefix, kind) in enumerate(errors):
        for x, (_, grid, cases) in enumerate(SITUATIONS):
            value = extra_crashes(prefix, grid, cases, kind)
            at, shown = x + (i - (len(errors) - 1) / 2) * width, int(value + 0.5)
            ax.bar(at, value, 0.9 * width, color=colour, label=label if x == 0 else None)
            ax.text(at, value + 0.15, shown, ha='center', fontsize=13 if shown else 11,
                    color='black' if shown else '#999999', fontweight='bold' if shown else 'normal')
            print(f'{title:24s}{label:28s}{cases:10s}{value:6.2f}')
    for first, last, source in SOURCES:
        ax.plot([first - 0.42, last + 0.42], [-2.95] * 2, color=BLUE, lw=1.1, clip_on=False)
        ax.text((first + last) / 2, -3.15, source, ha='center', va='top', fontsize=10.5, color=BLUE)
    ax.set_title(title, loc='left', x=0, fontweight='bold', fontsize=14.5, color=BLUE)
    ax.set_xticks(range(len(SITUATIONS)), [name for name, _, _ in SITUATIONS])
    ax.set(xlim=(-0.5, 4.5), ylim=(0, 11.5), yticks=[])
    ax.tick_params(length=0)
    ax.spines[['top', 'right', 'left']].set_visible(False)
    ax.spines['bottom'].set_color('#888888')
    ax.legend(frameon=False, loc='upper left', ncol=2 if len(errors) > 2 else 1, borderaxespad=0, borderpad=0.1,
              handlelength=0.9, handleheight=0.9, handletextpad=0.5, columnspacing=1.5, labelspacing=0.3)


def main():
    plt.rcParams.update({'font.sans-serif': ['Arial', 'Helvetica', 'DejaVu Sans'], 'font.size': 12.5,
                         'pdf.fonttype': 42})
    figure, axes = plt.subplots(1, 2, figsize=(11.9, 2.85), sharey=True, width_ratios=[1.2, 1])
    figure.subplots_adjust(left=0.002, right=0.998, top=0.9, bottom=0.235, wspace=0.07)
    panel(axes[0], '1. Each error alone', INDIVIDUAL)
    panel(axes[1], '2. All errors combined', COMBINED)
    figure.savefig(REPO / 'poster/content-images/poster_results.pdf')


if __name__ == '__main__':
    main()
