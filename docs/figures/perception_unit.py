"""The perception unit (docs/UNIT.md), version 4 of the chain drawn on 2026-11-26/27: as v3 (size hangs off
detection and uses the true distance), plus the box that does reach the controller without changing the gap, the
plugin behind each part, and the scope (car targets, one K-Radar detector per run).

Run:  python docs/figures/perception_unit.py [out.png]   (default: docs/figures/perception_unit.png)
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name('perception_unit.png'))

COL = {
    'blue': ('#dce8f6', '#3b6db3'),
    'red': ('#fde4e6', '#c9373d'),
    'orange': ('#fff1e0', '#b8560f'),
    'yellow': ('#fff6d8', '#b88400'),
    'grey': ('#f2f2f2', '#8a8a8a'),
}
GREY = '#8a8a8a'

fig, ax = plt.subplots(figsize=(9.6, 9.2), dpi=200)
ax.set_xlim(0, 12.2)
ax.set_ylim(2.2, 12.0)
ax.axis('off')

X1, X2 = 3.3, 9.1  # main column, side column


def box(x, y, text, colour, w=4.2, h=1.15, lw=2.0, dashed=False, size=13, plugin=None):
    fill, edge = COL[colour]
    lines = text.split('\n') + ([plugin] if plugin else [])
    step = 0.36
    h += step if plugin else 0.0
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle='round,pad=0.02,rounding_size=0.22',
                                fc=fill, ec=edge, lw=lw, ls='--' if dashed else '-'))
    top = y + step * (len(lines) - 1) / 2
    for i, line in enumerate(lines):
        if plugin and i == len(lines) - 1:   # the plugin behind this part, as named in a configuration
            ax.text(x, top - i * step, line, ha='center', va='center', color=GREY, fontsize=9, family='monospace')
            continue
        ax.text(x, top - i * step, line, ha='center', va='center', color=edge,
                fontsize=size if i == 0 else size - 2, fontweight='bold' if i == 0 else 'normal')
    return (x, y, w, h)


def arrow(a, b, label=None, colour='#555555', dashed=False):
    ax_, ay, aw, ah = a
    bx, by, bw, bh = b
    if abs(ax_ - bx) < 1e-6:  # vertical, downwards
        start, end = (ax_, ay - ah / 2), (bx, by + bh / 2)
    else:  # horizontal, to the right
        start, end = (ax_ + aw / 2, ay), (bx - bw / 2, by)
    ax.add_patch(FancyArrowPatch(start, end, arrowstyle='-|>', mutation_scale=18, color=colour, lw=1.8,
                                 ls='--' if dashed else '-'))
    if label:
        mx, my = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2
        if abs(ax_ - bx) < 1e-6:
            ax.text(mx + 0.25, my, label, ha='left', va='center', fontsize=10.5, color=colour)
        else:
            ax.text(mx, my + 0.2, label, ha='center', va='bottom', fontsize=10.5, color=colour)


gt = box(X1, 11.25, 'esmini\nground truth\n(true gap, speed, size)', 'blue', h=1.4)
det = box(X1, 9.3, 'Detection\nseen / missed', 'red', plugin='detection_spatial_v1 (Zhuo Ma)')
dist = box(X1, 6.85, 'Distance error\nmy sub-model, fitted to K-Radar\nerror on the gap\n(ego front to lead rear)',
           'orange', h=1.8, lw=3.0, plugin='fitted: range error')
ctrl = box(X1, 3.9, 'AEB controller\nHiDrive', 'blue')

size = box(X2, 9.3, 'Size\nlength and width error', 'yellow', w=3.4, lw=1.6, plugin='size_bearing, keep near_end')
ident = box(X2, 6.85, 'Identification\nclass right / wrong', 'grey', w=3.4, lw=1.6, dashed=True, plugin='classify')

arrow(gt, det)
arrow(det, dist, 'seen, or predicted\nwhile missed', colour='#c9373d')
arrow(dist, ctrl, 'perceived gap', colour='#b8560f')
arrow(det, size, 'seen; uses the\ntrue distance', colour=GREY)
arrow(size, ident, 'class from size', colour=GREY, dashed=True)

# The box does reach the controller, but its near end stays where the distance error put it.
right = X2 + 3.4 / 2
lane = 11.75
ax.plot([right, lane, lane], [9.3, 9.3, 3.9], color=GREY, lw=1.6, ls='--')
ax.add_patch(FancyArrowPatch((lane, 3.9), (X1 + 4.2 / 2, 3.9), arrowstyle='-|>', mutation_scale=18, color=GREY,
                             lw=1.6, ls='--'))
ax.text((lane + X1 + 2.1) / 2, 4.1, 'box sent; gap unchanged (near end kept)', ha='center', va='bottom',
        fontsize=10.5, color=GREY)

ax.text(X2, 5.9, 'side branch: outputs only,\ndoes not change the gap', ha='center', va='top', fontsize=10.5,
        color=GREY, style='italic')
ax.text(6.1, 2.75, 'Car targets only. Every part is fitted to one K-Radar detector per run: detection on all cars in the area,\n'
                   'the other parts on lead Sedans (ASF, PV-RCNN++ or L4DR), so all four parts describe the same sensor.',
        ha='center', va='center', fontsize=10, color='#555555')

fig.savefig(out, bbox_inches='tight', facecolor='white')
print(out)
