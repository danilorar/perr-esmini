"""Poster grid: AEB crashes per 100 runs, for each sensor error type (K-Radar size, L4DR) in each situation.

The colour shows the crashes added against no error.

Usage: python experiments/plot_poster_figure.py
Reads output/grids/sensor_breakdown_*/results.csv and confirm_*/results.csv (docs/EXPERIMENTS.md, "Sensor breakdown");
writes poster/parts/results_grid.tex, which poster/parts/results.tex draws.
"""
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parent.parent
SITUATIONS = [('ccr', 'ncap_ccrs'), ('ccr', 'ncap_ccrm'), ('ccr', 'ncap_ccrb'), ('ccr', 'tasc_car'), ('crossing', 'ncap_cb')]
# label, grid prefix, error type. Forgotten: a lost target is gone (vanish), not predicted.
ERRORS = [('Perfect sensor', '', None), ('Lost and forgotten', 'vanish_', 'detection'), ('Wrong distance', '', 'range'),
          ('Wrong side position', '', 'lateral'), ('Wrong size', '', 'size')]


def load(name, cases):
    data = pd.read_csv(REPO / f'output/grids/{name}/results.csv')
    if not data.status.isin(['completed', 'completed_with_warnings']).all():
        raise ValueError(f'{name}: failed runs')
    data = data[data.scenario.str.startswith(cases)]
    return data.assign(hit=100.0 * data.collision.astype(str).eq('True'))


def crash_rates(prefix, grid, cases, kind):
    """Crashes per 100 runs: with this error (seeds 0 to 9 and 10 to 19 together), and without errors."""
    first = load(f'sensor_breakdown_{prefix}{grid}', cases)
    perfect = first[first.group == 'hidrive_none'].hit.mean()
    if kind is None:
        return perfect, perfect
    second = load(f'confirm_{grid}', cases)
    group = f'hidrive_l4dr_{kind}_1x'
    return pd.concat([first[first.group == group], second[second.group == prefix + group]]).hit.mean(), perfect


def main():
    lines = ['% Written by experiments/plot_poster_figure.py; do not edit.']
    for row, (label, prefix, kind) in enumerate(ERRORS, 1):
        lines.append(f'\\gridlabel{{{row}}}{{{label}}}')
        for column, (grid, cases) in enumerate(SITUATIONS):
            rate, perfect = crash_rates(prefix, grid, cases, kind)
            lines.append(f'\\gridcell{{{column}}}{{{row}}}{{{round(rate)}}}{{{min(90, round(13 * (rate - perfect)))}}}')
    text = '\n'.join(lines) + '\n'
    (REPO / 'poster/parts/results_grid.tex').write_text(text, encoding='utf-8')
    print(text)


if __name__ == '__main__':
    main()
