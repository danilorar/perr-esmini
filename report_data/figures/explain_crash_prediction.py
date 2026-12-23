"""Explanatory figure (not for the report): how the step-4 prediction for Standing lead 30 km/h (ncap_ccrs_v30_i50) is built.
(a) crash map, (b) chance pi(s, l) of each blackout from the exact forward calculation of April's Markov detection chain along the
perfect-sensor path, (c) pi only in crash cells, with the total sum pi*c. Same code path as braking_check/extended.py (5 s map),
so the total equals the Markov prediction in Fig. 4. Needs output/.
Rerun: .venv/bin/python report_data/figures/explain_crash_prediction.py"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Patch
from matplotlib.colors import LogNorm
sys.path.insert(0, 'output/blackout_hypothesis/braking_check'); sys.path.insert(0, '.')
import replay_chain as rc
T = 'ncap_ccrs_v30_i50'; HERE = Path('report_data/figures'); PER, START, OFFS, CUT = rc.PER, rc.START, rc.OFFS, rc.CUT
LENS = [round(0.1 * i, 1) for i in range(1, 51)]
trig = rc.num['per_test'][T]['trigger_s']
res = pd.read_csv(rc.G / 'results.csv').set_index('run')
MAP = np.array([[bool(res.loc[f"{T}__{'forgets' if L <= 2.0 + 1e-9 else 'forgets_long'}__start_from_trigger_s={o}__length_s={L}__seed0", 'collision'])
                 for L in LENS] for o in OFFS])
def cell(s, n):  # the pre-registered lookup of extended.py, returning the map cell a loss (start frame s, n frames) falls in
    off = round(s * PER - START[T], 1); first = next(OFFS[i] for i in range(26) if not CUT[T][i])
    if off > OFFS[-1] + 1e-9: return None
    if off < first - 1e-9:
        n -= round((first - off) / PER); off = first
        if n <= 0: return None
    return OFFS.index(off), LENS.index(min(round(n * PER, 1), LENS[-1]))
# Exact forward calculation (as extended.predicted): m = chance of being detected, lost[s] = chance of a loss that started at frame s
# and is still going; a loss ends by recovery (q * rec) or is cut at the end of the run; a loss ending in a crash cell ends the run.
P = rc.path_p(T); K = len(P); PI = np.zeros(MAP.shape); m = 1 - P[0][0]; lost = {0: P[0][0]}; outside = 0.0
def add(s, n, w):
    global outside
    c = cell(s, n)
    if c is None: outside += w; return False
    PI[c] += w; return bool(MAP[c])
for k in range(1, K):
    p, en, rec = P[k]; new = {}; back = 0.0
    for s, q in lost.items():
        back += 0.0 if add(s, k - s, q * rec) else q * rec; new[s] = q * (1 - rec)  # a crashed run does not return to 'detected'
    new[k] = m * en; m = m * (1 - en) + back; lost = new
for s, q in lost.items(): add(s, K - s, q)
total = float((PI * MAP).sum())
fig4 = float(pd.read_csv('report_data/blackout_hypothesis/braking_check/iid_per_test.csv').set_index('test').loc[T, 'pred_markov'])
print(f'sum pi*c = {100 * total:.4f} %, Fig. 4 Markov prediction = {100 * fig4:.4f} %, difference {abs(total - fig4):.2e}')
assert abs(total - fig4) < 1e-12
shown = sum(PI[i, j] * MAP[i, j] for i in range(26) for j in range(50) if LENS[j] <= 2.5 + 1e-9)
print(f'crash chance in cells shown (length <= 2.5 s): {100 * shown:.4f} %; loss chance outside the map (starts after +0.5 s): {100 * outside:.2f} %')

plt.rcParams.update({'font.family': 'serif', 'font.serif': ['Times New Roman', 'STIXGeneral'], 'mathtext.fontset': 'stix', 'font.size': 8,
                     'axes.titlesize': 8, 'axes.labelsize': 8, 'xtick.labelsize': 8, 'ytick.labelsize': 8, 'axes.linewidth': 0.6})
x0 = [START[T] + o - trig for o in OFFS]; pos = PI[PI > 0]
vis = 100 * PI[:, :25][PI[:, :25] > 0]; norm = LogNorm(10 ** np.floor(np.log10(vis.min())), 10 ** np.ceil(np.log10(vis.max()))); cmap = plt.get_cmap('viridis')
f, axs = plt.subplots(1, 3, figsize=(7.2, 2.7), sharex=True, sharey=True)
for a, ax in enumerate(axs):
    for i in range(26):
        if CUT[T][i]: continue
        for j in range(25):
            lo = 0 if j == 0 else LENS[j] - 0.05; h = LENS[j] + 0.05 - lo; c = MAP[i, j]; v = 100 * PI[i, j]
            if a == 0: fc = '#D55E00' if c else '#E5E5E5'
            elif a == 1: fc = cmap(norm(v)) if v > 0 else 'white'
            else: fc = cmap(norm(v)) if (c and v > 0) else 'white'
            ax.add_patch(Rectangle((x0[i] - 0.05, lo), 0.1, h, facecolor=fc, edgecolor='none'))
    ax.axvline(0, color='black', ls='--', lw=0.6, dashes=(3, 2))
    ax.set_xlim(-2.05, 0.55); ax.set_ylim(0, 2.5); ax.set_xlabel('Blackout start relative to AEB trigger (s)')
axs[0].set_ylabel('Blackout length (s)')
axs[0].set_title('(a) Crash map $c(s,\\ell)$'); axs[1].set_title('(b) Chance of each blackout $\\pi(s,\\ell)$'); axs[2].set_title('(c) $\\pi$ in crash cells only')
axs[0].legend(handles=[Patch(facecolor='#D55E00', label='crash'), Patch(facecolor='#E5E5E5', label='no crash')], loc='upper right', frameon=True,
              framealpha=0.9, edgecolor='none', handlelength=1.0, fontsize=7.5)
axs[2].text(0.04, 0.06, f'$\\Sigma\\,\\pi\\,c$ = {100 * total:.2f} % (whole map, to 5 s)\n{100 * shown:.2f} % from the cells shown', transform=axs[2].transAxes, fontsize=7.5,
            bbox=dict(facecolor='white', edgecolor='none', alpha=0.9, pad=1.5))
f.suptitle('Standing lead, 30 km/h (ncap_ccrs_v30_i50): predicted crash chance = sum of blackout chances over crash cells', fontsize=8, y=0.995)
f.tight_layout(rect=(0, 0, 0.92, 1.0), w_pad=0.8)
cax = f.add_axes([0.925, axs[0].get_position().y0, 0.012, axs[0].get_position().height])
cb = f.colorbar(matplotlib.cm.ScalarMappable(norm=norm, cmap=cmap), cax=cax); cb.set_label('chance of that blackout (%)', fontsize=8)
cb.ax.tick_params(labelsize=7.5, width=0.6); cb.outline.set_linewidth(0.6)
f.canvas.draw(); r = f.canvas.get_renderer()
sizes = [t.get_fontsize() for t in f.findobj(matplotlib.text.Text) if t.get_text() and t.get_visible()]; print('smallest font', min(sizes))
f.savefig(HERE / 'explain_crash_prediction_30kmh.png', dpi=300)
