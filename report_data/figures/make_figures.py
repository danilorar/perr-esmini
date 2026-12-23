"""IEEE two-column figures for the report (Fig. 2 crash maps, Fig. 3 L* vs closing speed, Fig. 4 predicted vs observed).
Each figure is made at its final printed size; save as vector PDF in report_data/figures/.

Data: report_data/ (copied summaries) plus, for the crash maps, the 5 s map cells exported once from output/grids/blackout_hypothesis
into report_data/figures/crash_maps_5s.csv (the runs themselves are not in Git). Seeds 0-219 everywhere.
Run from the repository root: .venv/bin/python report_data/figures/make_figures.py
"""
import json
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.lines import Line2D
from matplotlib import patheffects
from scipy.stats import beta

HERE = Path('report_data/figures'); RD = Path('report_data/blackout_hypothesis')
CRASH, NOCRASH, MODEL, ACCENT = '#D55E00', '#E5E5E5', 'black', '#0072B2'
plt.rcParams.update({'font.family': 'serif', 'font.serif': ['Times New Roman', 'STIXGeneral'], 'mathtext.fontset': 'stix',
                     'font.size': 8, 'axes.labelsize': 8, 'axes.titlesize': 8, 'xtick.labelsize': 8, 'ytick.labelsize': 8,
                     'legend.fontsize': 7.5, 'axes.linewidth': 0.6, 'xtick.major.width': 0.6, 'ytick.major.width': 0.6,
                     'xtick.major.size': 2.5, 'ytick.major.size': 2.5, 'pdf.fonttype': 42, 'ps.fonttype': 42})
SAVE = dict(bbox_inches='tight', pad_inches=0.02)
# Fig. 2 single-column: crash cells coloured by relative impact speed (our speed minus the lead's at impact, as logged by the runs),
# on the light-orange to dark-red part of ColorBrewer OrRd (sequential, colour-blind safe), one scale for all panels.
SPEED_CMAP = matplotlib.colors.LinearSegmentedColormap.from_list('orrd_part', plt.get_cmap('OrRd')(np.linspace(0.3, 1.0, 256)))
SPEED_NORM = matplotlib.colors.Normalize(0, 60)
# Chance of each blackout (pi): sequential blues, log scale set from the data.
PI_CMAP = matplotlib.colors.LinearSegmentedColormap.from_list('blues_part', plt.get_cmap('Blues')(np.linspace(0.25, 1.0, 256)))
num = json.load(open(RD / 'numbers.json'))['per_test']
FIG2_TESTS = [('ncap_ccrs_v10_i50', 'Standing lead, 10 km/h'), ('ncap_ccrs_v30_i50', 'Standing lead, 30 km/h'),
              ('ncap_ccrs_v50_i50', 'Standing lead, 50 km/h'), ('ncap_ccrm_v80_i50', 'Slower lead, 60 km/h')]
NAME = {'ncap_ccrs_v10_i50': 'Standing 10', 'ncap_ccrs_v20_i50': 'Standing 20', 'ncap_ccrs_v30_i50': 'Standing 30',
        'ncap_ccrs_v40_i50': 'Standing 40', 'ncap_ccrs_v50_i50': 'Standing 50', 'ncap_ccrm_v30_i50': 'Slower 10',
        'ncap_ccrm_v50_i50': 'Slower 30', 'ncap_ccrm_v70_i50': 'Slower 50', 'ncap_ccrm_v80_i50': 'Slower 60',
        'ncap_ccrb_v50_i50': 'Braking 19', 'tasc_car_1582583': 'Braking 28 (TASC)'}  # number = closing speed at trigger, km/h


def export_maps():
    """Crash map cells (start, length, crash, impact speeds as logged by the runs) on the 0.1-5.0 s map for every test, from the grid results (needs output/)."""
    g = json.load(open('experiments/blackout_hypothesis.json')); start = g['base']['errors'][0]['start_s']
    r = pd.read_csv('output/grids/blackout_hypothesis/results.csv'); r = r[r.group.isin(['forgets', 'forgets_long'])]
    rows = []
    for _, x in r.iterrows():
        t = x.scenario; s0 = start[t] + x['errors.blackout.start_from_trigger_s']
        rows.append(dict(test=t, start_rel_trigger_s=round(s0 - num[t]['trigger_s'], 3), length_s=x['errors.blackout.length_s'],
                         window_before_t0=s0 < -1e-9, crash=bool(x.collision),
                         impact_speed_kph=x.impact_speed_kph, relative_impact_speed_kph=x.relative_impact_speed_kph))
    pd.DataFrame(rows).sort_values(['test', 'start_rel_trigger_s', 'length_s']).to_csv(HERE / 'crash_maps_5s.csv', index=False)



def export_pi():
    """Chance pi(s, l) of each blackout on the 5 s map, from the exact step-4 forward calculation of April's Markov detection chain along
    the perfect-sensor path (same lookup and recursion as braking_check/extended.py), for the four Fig. 2 tests (needs output/).
    pi_carried = losses that began before the first simulated start and were already running there: the lookup counts them in that
    first column with the remaining length. They enter the sum but are not drawn."""
    import sys; sys.path.insert(0, 'output/blackout_hypothesis/braking_check'); sys.path.insert(0, '.')
    import replay_chain as rc
    res = pd.read_csv(rc.G / 'results.csv').set_index('run'); LENS = [round(0.1 * i, 1) for i in range(1, 51)]
    pred = pd.read_csv(RD / 'braking_check/iid_per_test.csv').set_index('test').pred_markov; rows = []
    for t, _ in FIG2_TESTS:
        MAP = np.array([[bool(res.loc[f"{t}__{'forgets' if L <= 2.0 + 1e-9 else 'forgets_long'}__start_from_trigger_s={o}__length_s={L}__seed0",
                                      'collision']) for L in LENS] for o in rc.OFFS])
        first = next(rc.OFFS[i] for i in range(26) if not rc.CUT[t][i]); own, carried = np.zeros(MAP.shape), np.zeros(MAP.shape)
        def add(s, n, w):
            off = round(s * rc.PER - rc.START[t], 1); tgt = own
            if off > rc.OFFS[-1] + 1e-9: return False
            if off < first - 1e-9:
                n -= round((first - off) / rc.PER); off = first; tgt = carried
                if n <= 0: return False
            c = (rc.OFFS.index(off), LENS.index(min(round(n * rc.PER, 1), LENS[-1]))); tgt[c] += w; return bool(MAP[c])
        P = rc.path_p(t); K = len(P); m = 1 - P[0][0]; lost = {0: P[0][0]}
        for k in range(1, K):
            p, en, rec = P[k]; new = {}; back = 0.0
            for s0, q in lost.items():  # a run whose loss ends in a crash cell has crashed: it does not return to 'detected'
                back += 0.0 if add(s0, k - s0, q * rec) else q * rec; new[s0] = q * (1 - rec)
            new[k] = m * en; m = m * (1 - en) + back; lost = new
        for s0, q in lost.items(): add(s0, K - s0, q)
        total = float(((own + carried) * MAP).sum()); assert abs(total - pred[t]) < 1e-12, (t, total, pred[t])  # must equal Fig. 4
        for i, o in enumerate(rc.OFFS):
            if rc.CUT[t][i]: continue
            for j, L in enumerate(LENS):
                rows.append(dict(test=t, start_rel_trigger_s=round(rc.START[t] + o - num[t]['trigger_s'], 3), length_s=L, crash=bool(MAP[i, j]),
                                 pi=own[i, j], pi_carried=carried[i, j]))
    pd.DataFrame(rows).to_csv(HERE / 'pi_5s.csv', index=False, float_format='%.6g')


def fig2(col=False, pi=False):
    """Full width: 1 x 4 panels, 7.16 x 2.1 in. col=True: single column, 2 x 2 panels, 2.9 x 2.65 in (same aspect as 3.5 x 3.2).
    pi=True (single column only): crash cells coloured by the chance pi of that blackout (step-4 forward calculation, pi_5s.csv) instead of
    impact speed, with the sum over the whole 5 s map per panel; losses already running at the first simulated start are summed, not drawn."""
    m = pd.read_csv(HERE / 'crash_maps_5s.csv')
    if pi:
        q = pd.read_csv(HERE / 'pi_5s.csv'); PIV = {(r.test, round(r.start_rel_trigger_s, 2), round(r.length_s, 1)): r.pi for r in q.itertuples()}
        vis = q[q.crash & (q.length_s <= 2.5 + 1e-9) & (q.pi > 0)].pi * 100; PI_NORM = matplotlib.colors.LogNorm(vis.min(), vis.max())
    tests = [('ncap_ccrs_v10_i50', 'Standing lead, 10 km/h'), ('ncap_ccrs_v30_i50', 'Standing lead, 30 km/h'),
             ('ncap_ccrs_v50_i50', 'Standing lead, 50 km/h'), ('ncap_ccrm_v80_i50', 'Slower lead, 60 km/h')]
    f, axs = plt.subplots(2, 2, figsize=(2.9, 2.65), sharex=True, sharey=True) if col else plt.subplots(1, 4, figsize=(7.16, 2.1), sharex=True, sharey=True)
    axs = np.ravel(axs)
    for k, (ax, (t, title)) in enumerate(zip(axs, tests)):
        d = m[(m.test == t) & ~m.window_before_t0]
        ax.set_facecolor('white')
        for _, c in d.iterrows():  # one 0.1 s x 0.1 s cell per run; crash vermillion, no crash light grey
            y0 = 0.0 if c.length_s < 0.15 else c.length_s - 0.05  # lowest row reaches the axis
            ax.add_patch(plt.Rectangle((c.start_rel_trigger_s - 0.05, y0), 0.1, c.length_s + 0.05 - y0, lw=0,
                                       facecolor=((PI_CMAP(PI_NORM(100 * PIV[(t, round(c.start_rel_trigger_s, 2), round(c.length_s, 1))])) if pi else
                                                   SPEED_CMAP(SPEED_NORM(c.relative_impact_speed_kph))) if col else CRASH) if c.crash else NOCRASH))
        # The map runs to 5 s; the axis stops at 2.5 s, where all four tests have long crashed.
        ax.set_xlim(-2.05, 0.55); ax.set_ylim(0, 2.5)
        ax.axvline(0, color='black', ls='--', lw=0.7)
        L = num[t]['lstar_s']; s = d[(d.length_s.round(1) == L) & d.crash].start_rel_trigger_s
        s = s.iloc[int(np.argmin(np.abs(s.to_numpy())))]
        ax.plot(s, L, marker='o', ms=3.2, mfc='black', mec='white', mew=0.5, zorder=4)
        if col and t == 'ncap_ccrs_v30_i50':  # two example cells at length 2.0 s: start about -1.8 s (no crash) and about -0.8 s (crash)
            for target in (-1.8, -0.8):
                e = d[(d.length_s.round(1) == 2.0) & ((d.start_rel_trigger_s - target).abs() < 0.06)].iloc[0]
                ax.plot(e.start_rel_trigger_s, e.length_s, marker='o', ms=3.4, mfc='white', mec='black', mew=0.7, zorder=5)  # white fill: visible on both colours
        if col:  # blackout length l = L* - t_s: every blackout on this line ends L* after the trigger; drawn from the L* dot up to the top-left
            xs = np.array([-2.05, s]); ax.plot(xs, L - xs, color='black', ls='--', lw=0.6, dashes=(3, 2), zorder=3, clip_on=True)
        if k == 0:
            ax.text(0.07, 0.08, 'AEB trigger', rotation=90, ha='left', va='bottom', fontsize=7.5)
            ax.annotate('$L^*$', xy=(s, L), xytext=(s - 0.4, L - 0.55), ha='center', va='center', fontsize=8,
                        arrowprops=dict(arrowstyle='-', lw=0.5, color='black', shrinkA=0, shrinkB=2))
        if pi:  # sum of pi * crash over the whole 5 s map, carried-in losses included (equals the Fig. 4 Markov prediction)
            e = q[q.test == t]; ax.text(0.04, 0.05, f'$\\Sigma$ = {100 * float(((e.pi + e.pi_carried) * e.crash).sum()):.2f} %', transform=ax.transAxes,
                                        ha='left', va='bottom', fontsize=7.5)
        ax.set_title(title, pad=3)
        ax.set_xticks([-2, -1.5, -1, -0.5, 0, 0.5]); ax.set_xticklabels(['−2', '', '−1', '', '0', ''])
        ax.tick_params(direction='out')
        ax.set_yticks([0, 0.5, 1, 1.5, 2, 2.5]); ax.set_yticklabels(['0.0', '0.5', '1.0', '1.5', '2.0', '2.5'])
    if not col: axs[0].set_ylabel('Blackout length (s)')  # single column: one shared label, set below
    # Shared legend in the empty corner of the first panel (white there = blackout would start before the simulation does).
    handles = [Patch(facecolor=CRASH, label='crash'), Patch(facecolor=NOCRASH, label='no crash'),
               Patch(facecolor='white', edgecolor='#8C8C8C', lw=0.4, label='not simulated')]
    if col:  # below the panels: legend on the left, colour bar for the crash cells on the right
        handles = handles[1:] + [Line2D([], [], color='black', ls='--', lw=0.6, dashes=(3, 2), label='blackout ends $L^*$ after trigger')]
        f.legend(handles=handles, loc='lower left', ncol=1, frameon=False, bbox_to_anchor=(0.0, 0.0),
                 handlelength=1.6, handleheight=0.9, labelspacing=0.3, borderaxespad=0.1)
        f.subplots_adjust(left=0.135, right=0.985, top=0.94, bottom=0.315, wspace=0.13, hspace=0.33)  # panels placed by hand
        f.canvas.draw(); r_ = f.canvas.get_renderer(); inv = f.transFigure.inverted()
        tick_bottom = min(inv.transform(t.get_window_extent(r_))[0, 1] for t in axs[2].get_xticklabels() if t.get_text())
        lo_, hi_ = axs[2].get_position().y0, axs[0].get_position().y1
        f.text(0.005, (lo_ + hi_) / 2, 'Blackout length (s)', rotation=90, ha='left', va='center', fontsize=8)
        f.text((axs[2].get_position().x0 + axs[3].get_position().x1) / 2, tick_bottom - 0.012, 'Blackout start relative to AEB trigger (s)',
               ha='center', va='top', fontsize=8)
        cax = f.add_axes([0.66, 0.075, 0.32, 0.03])
        cb = f.colorbar(matplotlib.cm.ScalarMappable(norm=PI_NORM if pi else SPEED_NORM, cmap=PI_CMAP if pi else SPEED_CMAP), cax=cax, orientation='horizontal')
        cb.set_label('Chance of that blackout (%)' if pi else 'Impact speed (km/h)', fontsize=8, labelpad=2); cb.ax.xaxis.set_label_position('top')
        cb.ax.tick_params(labelsize=8, width=0.6, length=2.5); cb.outline.set_linewidth(0.6)
        if pi: cb.ax.xaxis.label.set_horizontalalignment('right'); cb.ax.xaxis.label.set_verticalalignment('bottom'); cb.ax.xaxis.set_label_coords(1.0, 1.25)  # long label: end it at the bar's right end
        if pi: cb.set_ticks([0.002, 0.01, 0.05]); cb.set_ticklabels(['0.002', '0.01', '0.05']); cb.ax.tick_params(which='minor', width=0.4, length=1.5)
        else: cb.set_ticks([0, 20, 40, 60])
    else:
        axs[0].legend(handles=handles, loc='lower left', frameon=False, handlelength=1.0, handleheight=0.9, borderaxespad=0.2, labelspacing=0.3)
        f.tight_layout(w_pad=0.6, h_pad=0.6, rect=(0, 0.07, 1, 1))
        f.text(0.5, 0.015, 'Blackout start relative to AEB trigger (s)', ha='center', va='bottom', fontsize=8)
    f.savefig(HERE / (('fig2_crash_maps_pi.pdf' if pi else 'fig2_crash_maps_col.pdf') if col else 'fig2_crash_maps.pdf'), **SAVE); return f



def fig2_pred():
    """Full width, 2 x 4 panels, 7.16 x 3.2 in. Top: crash maps coloured by impact speed (as the single-column Fig. 2).
    Bottom: chance pi of each blackout (step-4 forward calculation), drawn in crash cells only (no crash light grey, as on top); the sum is over the whole 5 s map,
    including the losses already running at the first simulated start (pi_carried), which are not drawn."""
    m = pd.read_csv(HERE / 'crash_maps_5s.csv'); q = pd.read_csv(HERE / 'pi_5s.csv')
    vis = q[q.crash & (q.length_s <= 2.5 + 1e-9) & (q.pi > 0)].pi * 100; PI_NORM = matplotlib.colors.LogNorm(vis.min(), vis.max())
    f, axs = plt.subplots(2, 4, figsize=(7.16, 3.2), sharex=True, sharey=True)
    for k, (t, title) in enumerate(FIG2_TESTS):
        d = m[(m.test == t) & ~m.window_before_t0]; e = q[q.test == t]; top, bot = axs[0, k], axs[1, k]
        L = num[t]['lstar_s']; s_ = d[(d.length_s.round(1) == L) & d.crash].start_rel_trigger_s; s_ = s_.iloc[int(np.argmin(np.abs(s_.to_numpy())))]
        for _, c in d.iterrows():
            if c.length_s > 2.55: continue
            y0 = 0.0 if c.length_s < 0.15 else c.length_s - 0.05
            top.add_patch(plt.Rectangle((c.start_rel_trigger_s - 0.05, y0), 0.1, c.length_s + 0.05 - y0, lw=0,
                                        facecolor=SPEED_CMAP(SPEED_NORM(c.relative_impact_speed_kph)) if c.crash else NOCRASH))
        for _, c in e[e.length_s <= 2.55].iterrows():
            y0 = 0.0 if c.length_s < 0.15 else c.length_s - 0.05
            fc = PI_CMAP(PI_NORM(100 * c.pi)) if (c.crash and c.pi > 0) else NOCRASH
            bot.add_patch(plt.Rectangle((c.start_rel_trigger_s - 0.05, y0), 0.1, c.length_s + 0.05 - y0, lw=0, facecolor=fc))
        for ax in (top, bot):
            ax.set_xlim(-2.05, 0.55); ax.set_ylim(0, 2.5); ax.axvline(0, color='black', ls='--', lw=0.7)
            ax.set_xticks([-2, -1.5, -1, -0.5, 0, 0.5]); ax.set_xticklabels(['−2', '', '−1', '', '0', ''])
            ax.set_yticks([0, 0.5, 1, 1.5, 2, 2.5]); ax.set_yticklabels(['0.0', '', '1.0', '', '2.0', '']); ax.tick_params(direction='out')
        top.plot(s_, L, marker='o', ms=3.2, mfc='black', mec='white', mew=0.5, zorder=4)
        xs = np.array([-2.05, s_])
        for ax in (top, bot): ax.plot(xs, L - xs, color='black', ls='--', lw=0.6, dashes=(3, 2), zorder=3)
        if t == 'ncap_ccrs_v30_i50':
            for target in (-1.8, -0.8):
                c = d[(d.length_s.round(1) == 2.0) & ((d.start_rel_trigger_s - target).abs() < 0.06)].iloc[0]
                top.plot(c.start_rel_trigger_s, c.length_s, marker='o', ms=3.4, mfc='white', mec='black', mew=0.7, zorder=5)
                # Label: when this blackout ends relative to the trigger (start + length). Left one below its circle (the dashed line
                # passes above it), right one to the right of its circle (clear of the title and the trigger line).
                end = c.start_rel_trigger_s + c.length_s; lab = f'ends\n{end:+.1f} s'  # two short lines: fits beside the dashed line
                if target < -1: top.annotate(lab, (c.start_rel_trigger_s, c.length_s), xytext=(0, -4), textcoords='offset points', ha='left', linespacing=0.95,
                                             va='top', fontsize=7, color='black').set_x(-2.0)
                else: top.annotate(lab, (c.start_rel_trigger_s, c.length_s), xytext=(4, 0), textcoords='offset points', ha='left', va='center', linespacing=0.95,
                                   fontsize=7, color='black')
        if k == 0:
            top.text(0.07, 0.08, 'AEB trigger', rotation=90, ha='left', va='bottom', fontsize=7.5)
        top.set_title(title, pad=3)
        top.text(0.04, 0.05, f'$L^*$ = {L:.1f} s', transform=top.transAxes, ha='left', va='bottom', fontsize=8)  # same place as the sum below
        tot = 100 * float(((e.pi + e.pi_carried) * e.crash).sum())
        bot.text(0.04, 0.05, f'$\\Sigma$ = {tot:.2f} %', transform=bot.transAxes, ha='left', va='bottom', fontsize=8)
    f.subplots_adjust(left=0.065, right=0.885, top=0.93, bottom=0.2, wspace=0.08, hspace=0.18)
    f.text(0.008, (axs[1, 0].get_position().y0 + axs[0, 0].get_position().y1) / 2, 'Blackout length $\\ell$ (s)', rotation=90, ha='left', va='center')
    f.canvas.draw(); inv = f.transFigure.inverted()  # x label just under the tick numbers, measured from the drawing
    tick_bottom = min(inv.transform(t.get_window_extent())[0, 1] for t in axs[1, 0].get_xticklabels() if t.get_text())
    f.text((axs[1, 0].get_position().x0 + axs[1, 3].get_position().x1) / 2, tick_bottom - 0.012, 'Blackout start $t_s$ relative to AEB trigger (s)', ha='center', va='top')
    for row, (cm_, nm_, lab) in enumerate(((SPEED_CMAP, SPEED_NORM, 'Impact speed (km/h)'), (PI_CMAP, PI_NORM, 'Chance of that blackout (%)'))):
        p0 = axs[row, 3].get_position(); cax = f.add_axes([0.9, p0.y0, 0.012, p0.height])
        cb = f.colorbar(matplotlib.cm.ScalarMappable(norm=nm_, cmap=cm_), cax=cax); cb.set_label(lab, fontsize=7.5)
        cb.ax.tick_params(labelsize=7.5, width=0.6, length=2.5); cb.ax.tick_params(which='minor', width=0.4, length=1.5); cb.outline.set_linewidth(0.6)
        if row == 0: cb.set_ticks([0, 20, 40, 60])
        else: cb.set_ticks([0.002, 0.005, 0.01, 0.02, 0.05]); cb.set_ticklabels(['0.002', '0.005', '0.01', '0.02', '0.05'])
    handles = [Patch(facecolor=NOCRASH, label='no crash'),
               Patch(facecolor='white', edgecolor='#8C8C8C', lw=0.4, label='not simulated'),
               Line2D([], [], color='black', ls='--', lw=0.6, dashes=(3, 2), label='$t_s + \\ell = L^*$'),
               Line2D([], [], marker='o', ls='none', ms=3.2, mfc='black', mec='white', mew=0.5, label='$L^*$')]
    f.legend(handles=handles, loc='lower center', ncol=5, frameon=False, bbox_to_anchor=(0.475, 0.0), handlelength=1.6, handleheight=0.9, columnspacing=1.2)
    f.savefig(HERE / 'fig2_maps_and_prediction.pdf', **SAVE); return f


def fig3():
    T = pd.DataFrame(num).T; T[['closing_kph', 'lstar_s', 'posthoc_model_lstar_s']] = T[['closing_kph', 'lstar_s', 'posthoc_model_lstar_s']].astype(float)
    f, ax = plt.subplots(figsize=(2.6, 1.9))
    con = T[T.lead == 'constant'].copy()
    # Small horizontal offset so tests with the same closing speed (10, 30, 50 km/h) do not hide each other:
    # standing lead -0.6 km/h, slower lead +0.6 km/h; each test's model cross moves with it.
    con['x'] = con.closing_kph + np.where(con.index.str.startswith('ncap_ccrm'), 0.6, -0.6)
    for kind, mk, lab in (('ncap_ccrs', 'o', 'standing lead'), ('ncap_ccrm', '^', 'slower lead')):
        s = con[con.index.str.startswith(kind)]
        ax.scatter(s.x, s.lstar_s, marker=mk, s=30, color=CRASH, edgecolor='none', zorder=3, label=lab)
    b = T[T.lead == 'braking']
    ax.scatter(b.closing_kph, b.lstar_s, marker='s', s=26, color='#8C8C8C', edgecolor='none', zorder=3, label='braking lead (not in trend)')
    # Kinematic model L = TTC - v_rel / (2a), with a averaged while still closing in (chosen after seeing the results); constant leads only.
    ax.scatter(con.x, con.posthoc_model_lstar_s, marker='x', s=28, color=MODEL, linewidths=0.9, zorder=4, label='kinematic model')
    ax.set_xlabel('Closing speed at trigger (km/h)'); ax.set_ylabel('Shortest fatal blackout $L^*$ (s)')
    ax.set_ylim(0, 2.2); ax.set_xlim(5, 65); ax.set_xticks(range(10, 61, 10))
    ax.spines[['top', 'right']].set_visible(False)
    ax.legend(frameon=False, loc='upper right', handletextpad=0.3, borderaxespad=0.2, labelspacing=0.3, fontsize=8)
    f.tight_layout(); f.savefig(HERE / 'fig3_lstar_vs_closing_speed.pdf', **SAVE); return f



def fig3_survival():
    """Single column, 3.4 x 2.4 in: chance that a blackout, once started, lasts at least l, near the car (within the fit's range and angle
    start, where the L4DR miss chance is the base rate p and the recovery chance per frame is q = period / mean loss).
    Markov: (1 - q)^(l/dt - 1). Independent misses at the same rate: p^(l/dt - 1). Tests marked at their L* on the Markov line."""
    D = next(e for e in json.load(open('configs/kradar_fitted/baseline_l4dr.json'))['errors'] if e['type'] == 'detection_spatial_v1')
    dt, p = D['sensor_period_s'], D['base_miss_rate']; q = dt / D['miss_mean_s']
    surv = lambda l, r: r ** (np.asarray(l) / dt - 1)
    T = pd.DataFrame(num).T; T[['closing_kph', 'lstar_s']] = T[['closing_kph', 'lstar_s']].astype(float)
    f, ax = plt.subplots(figsize=(3.4, 2.4))
    l = np.linspace(dt, 2.5, 300)
    ax.plot(l, surv(l, 1 - q), color='black', lw=1.0, label=f'Markov misses, $q$ = {q:.3f}', zorder=2)
    ax.plot(l, surv(l, p), color='black', lw=1.0, ls='--', dashes=(4, 2), label=f'independent misses, $p$ = {p:.4f}', zorder=2)
    CS_CMAP, CS_NORM = plt.get_cmap('viridis'), matplotlib.colors.Normalize(10, 60)
    # L* is on a 0.1 s grid and several tests share a value (0.4 s: two, 0.5 s: three). Markers closer than GAP are drawn as a chain GAP
    # apart, centred on the chain's mean true L* (shift at most 0.05 s), so all stay visible; each marker stays on the Markov line at its drawn position.
    GAP = 0.055; T = T.sort_values(['lstar_s', 'lead', 'closing_kph']); v = T.lstar_s.to_numpy(); chains = [[i] for i in range(len(v))]
    pos = lambda c: v[c].mean() + (np.arange(len(c)) - (len(c) - 1) / 2) * GAP
    while True:  # merge neighbouring chains whose drawn markers would be closer than GAP
        k = next((k for k in range(len(chains) - 1) if pos(chains[k + 1])[0] - pos(chains[k])[-1] < GAP - 1e-9), None)
        if k is None: break
        chains[k] = chains[k] + chains.pop(k + 1)
    T['x'] = np.concatenate([pos(c) for c in chains])
    con = T[T.lead == 'constant']
    for kind, mk, lab in (('ncap_ccrs', 'o', 'standing lead'), ('ncap_ccrm', '^', 'slower lead')):
        c = con[con.index.str.startswith(kind)]
        ax.scatter(c.x, surv(c.x, 1 - q), marker=mk, s=17, c=c.closing_kph, cmap=CS_CMAP, norm=CS_NORM, edgecolor='black', linewidths=0.4,
                   zorder=4, label=lab)
    b = T[T.lead == 'braking']
    ax.scatter(b.x, surv(b.x, 1 - q), marker='s', s=14, color='#8C8C8C', edgecolor='black', linewidths=0.4, zorder=3, label='braking lead')
    ax.set_yscale('log'); ax.set_xlim(0, 2.5); ax.set_ylim(1e-4, 1.5); ax.set_yticks([1, 1e-1, 1e-2, 1e-3, 1e-4])
    # The independent-miss line leaves the plot after a few frames; its value at 2.5 s is printed instead.
    ex = int(np.floor(np.log10(surv(2.5, p)))); ax.text(0.47, 1.6e-4, f'dashed line at 2.5 s: {surv(2.5, p) / 10 ** ex:.0f}' + ' $\\times\\,10^{' + str(ex) + '}$',
                                                       fontsize=7.5, ha='left', va='bottom')
    ax.set_xlabel('Blackout length $\\ell$ (s)'); ax.set_ylabel('Chance blackout lasts $\\geq\\ell$')
    ax.spines[['top', 'right']].set_visible(False)
    h, lb = ax.get_legend_handles_labels()
    h = h[:2] + [Line2D([], [], marker=m, ls='none', ms=4.5, mfc=c, mec='black', mew=0.4) for m, c in (('o', 'white'), ('^', 'white'), ('s', '#8C8C8C'))]  # neutral fill: colour = closing speed
    ax.legend(h, lb, frameon=False, loc='lower right', handletextpad=0.4, borderaxespad=0.2, labelspacing=0.3, fontsize=7.5, handlelength=2.0,
              bbox_to_anchor=(1.0, 0.1))
    f.tight_layout(rect=(0, 0, 0.9, 1))
    p0 = ax.get_position(); cax = f.add_axes([0.905, p0.y0 + 0.3 * p0.height, 0.022, 0.65 * p0.height])
    cb = f.colorbar(matplotlib.cm.ScalarMappable(norm=CS_NORM, cmap=CS_CMAP), cax=cax); cb.set_ticks([10, 30, 60])
    cb.set_label('Closing speed (km/h)', fontsize=7.5); cb.ax.tick_params(labelsize=7.5, width=0.6, length=2); cb.outline.set_linewidth(0.6)
    f.savefig(HERE / 'fig3_blackout_survival.pdf', **SAVE); return f


def fig4():
    # Seeds 0-219 for every bar, interval and observed rate (220 runs per test and model).
    I = pd.read_csv(RD / 'braking_check/iid_per_test.csv', index_col=0)
    order = sorted(I.index, key=lambda t: (num[t]['closing_kph'], NAME[t]))
    def cp(k, n): return (0.0 if k == 0 else beta.ppf(.025, k, n - k + 1), 1.0 if k == n else beta.ppf(.975, k + 1, n - k))
    f, ax = plt.subplots(figsize=(7.16, 2.2)); x = np.arange(len(order)); w = 0.36
    km = I.loc[order, 'crashes_markov'].to_numpy(); n = I.loc[order, 'runs'].to_numpy()
    obs = 100 * km / n; lo = np.array([cp(int(a), int(b))[0] for a, b in zip(km, n)]) * 100; hi = np.array([cp(int(a), int(b))[1] for a, b in zip(km, n)]) * 100
    ax.bar(x - w / 2, obs, w, color=CRASH, zorder=2)
    eb = ax.errorbar(x - w / 2, obs, yerr=[obs - lo, hi - obs], fmt='none', ecolor='black', elinewidth=0.6, capsize=1.5, capthick=0.6, zorder=5)
    # Drawn over the diamonds, with a thin white outline on the caps, so a cap that crosses a diamond (Standing 30) stays visible.
    for artist in eb.lines[1]:  # the caps only
        artist.set_path_effects([patheffects.withStroke(linewidth=1.5, foreground='white')])
    ax.scatter(x - w / 2, 100 * I.loc[order, 'pred_markov'], marker='D', s=9, color=MODEL, zorder=4)
    ki = I.loc[order, 'crashes_iid'].to_numpy()
    ax.bar(x + w / 2, 100 * ki / n, w, color=NOCRASH, edgecolor='#8C8C8C', lw=0.4, zorder=2)
    ax.scatter(x + w / 2, 100 * I.loc[order, 'pred_iid'], marker='D', s=9, color=NOCRASH, edgecolor='black', linewidths=0.5, zorder=4)
    ax.set_xticks(x, [NAME[t].replace(' ', '\n', 1) for t in order]); ax.tick_params(axis='x', length=0)
    ax.set_ylabel('Runs that crash (%)'); ax.set_ylim(0, 15); ax.set_yticks([0, 5, 10, 15]); ax.set_xlim(-0.6, len(order) - 0.4)
    ax.spines[['top', 'right']].set_visible(False); ax.yaxis.grid(True, color='#E5E5E5', lw=0.5, zorder=0); ax.set_axisbelow(True)
    ax.legend(handles=[Patch(facecolor=CRASH, label='observed, Markov misses (95% CI)'),
                       Line2D([], [], marker='D', ls='none', color=MODEL, ms=3.0, label='predicted, Markov misses'),
                       Patch(facecolor=NOCRASH, edgecolor='#8C8C8C', lw=0.4, label='observed, independent misses (all 0)'),
                       Line2D([], [], marker='D', ls='none', mfc=NOCRASH, mec='black', mew=0.5, ms=3.0, label='predicted, independent misses')],
              frameon=False, loc='upper left', ncol=2, columnspacing=1.2, handletextpad=0.4, borderaxespad=0.1)
    f.tight_layout(); f.savefig(HERE / 'fig4_predicted_vs_observed.pdf', **SAVE); return f



def fig4_scatter():
    """Single column, 3.4 x 2.6 in: predicted (step-4 forward calculation, 5 s map) vs observed crash rate of the detection-alone runs
    (Markov misses, seeds 0-219), one point per test, with 95 % Clopper-Pearson intervals on the observed rate."""
    I = pd.read_csv(RD / 'braking_check/iid_per_test.csv', index_col=0)
    def cp(k, n): return (0.0 if k == 0 else beta.ppf(.025, k, n - k + 1), 1.0 if k == n else beta.ppf(.975, k + 1, n - k))
    pr = 100 * I.pred_markov; ob = 100 * I.crashes_markov / I.runs
    ci = np.array([cp(int(k), int(n)) for k, n in zip(I.crashes_markov, I.runs)]) * 100
    f, ax = plt.subplots(figsize=(3.4, 2.6))
    ax.plot([0, 14], [0, 14], color='black', ls='--', lw=0.7, dashes=(4, 2), zorder=1, label='predicted = observed')
    for lead, mk, col, lab, sz in (('constant', 'o', CRASH, 'constant-speed lead', 20), ('braking', 's', '#8C8C8C', 'braking lead', 18)):
        m = (I.lead == lead).to_numpy()
        ax.errorbar(pr[m], ob[m], yerr=[ob[m] - ci[m, 0], ci[m, 1] - ob[m]], fmt='none', ecolor='black', elinewidth=0.6, capsize=1.8, capthick=0.6, zorder=2)
        ax.scatter(pr[m], ob[m], marker=mk, s=sz, color=col, edgecolor='black', linewidths=0.4, zorder=3, label=lab, clip_on=False)  # 0 % points sit on the axis
    for t, dx, dy, ha in (('ncap_ccrs_v50_i50', -4, 3, 'right'), ('ncap_ccrm_v80_i50', 4, -3, 'left'), ('ncap_ccrs_v30_i50', 5, 6, 'left')):
        ax.annotate(NAME[t], (pr[t], ob[t]), xytext=(dx, dy), textcoords='offset points', ha=ha, va='center', fontsize=7.5)
    n_iid = int(I.crashes_iid.sum()); assert n_iid == 0, n_iid
    ax.text(0.97, 0.04, 'independent misses:\n0 collisions in all tests', transform=ax.transAxes, ha='right', va='bottom', fontsize=7.5)
    ax.set_xlim(0, 9); ax.set_ylim(0, 14); ax.set_xticks(range(0, 10, 2)); ax.set_yticks(range(0, 15, 2))
    ax.set_xlabel('Predicted crash rate (%)'); ax.set_ylabel('Observed crash rate (%), 220 seeds')
    ax.spines[['top', 'right']].set_visible(False)
    ax.legend(frameon=False, loc='upper left', handletextpad=0.4, borderaxespad=0.2, labelspacing=0.3, fontsize=7.5)
    f.tight_layout(); f.savefig(HERE / 'fig4_predicted_vs_observed_scatter.pdf', **SAVE); return f



def fig4_rows():
    """Single column, 3.4 x 3.0 in: one row per test, sorted by closing speed (10 km/h at the top). Observed crash rate of the
    detection-alone runs (Markov misses, seeds 0-219) with its 95 % Clopper-Pearson interval, and the predicted rate (step-4 forward
    calculation, 5 s map). Braking-lead rows in grey."""
    I = pd.read_csv(RD / 'braking_check/iid_per_test.csv', index_col=0)
    order = sorted(I.index, key=lambda t: (num[t]['closing_kph'], NAME[t]))
    def cp(k, n): return (0.0 if k == 0 else beta.ppf(.025, k, n - k + 1), 1.0 if k == n else beta.ppf(.975, k + 1, n - k))
    f, ax = plt.subplots(figsize=(3.4, 3.0)); GREY = '#8C8C8C'
    for y, t in enumerate(order):
        k, n = int(I.loc[t, 'crashes_markov']), int(I.loc[t, 'runs']); lo, hi = cp(k, n); col = GREY if I.loc[t, 'lead'] == 'braking' else CRASH
        ax.plot([100 * lo, 100 * hi], [y, y], color=col, lw=1.0, solid_capstyle='butt', zorder=2)
        ax.scatter(100 * k / n, y, marker='o', s=18, color=col, edgecolor='none', zorder=3, clip_on=False)
        ax.scatter(100 * I.loc[t, 'pred_markov'], y, marker='D', s=16, facecolor='none', edgecolor='black', linewidths=0.7, zorder=4, clip_on=False)
    ax.set_yticks(range(len(order))); ax.set_yticklabels([NAME[t] for t in order])
    for lab, t in zip(ax.get_yticklabels(), order):
        if I.loc[t, 'lead'] == 'braking': lab.set_color('#6E6E6E')  # slightly darker than the marks so the label stays readable
    ax.set_ylim(len(order) - 0.5, -0.5); ax.set_xlim(0, 14); ax.set_xticks(range(0, 15, 2)); ax.set_xlabel('Crash rate (%)')
    ax.tick_params(axis='y', length=0); ax.grid(axis='y', color='#E5E5E5', lw=0.5, zorder=0); ax.set_axisbelow(True)
    ax.spines[['top', 'right', 'left']].set_visible(False)
    ax.legend(handles=[Line2D([], [], color=CRASH, lw=1.0, marker='o', ms=4, mec='none', label='observed (95 % CI)'),
                       Line2D([], [], ls='none', marker='D', ms=4, mfc='none', mec='black', mew=0.7, label='predicted')],
              frameon=False, loc='upper right', handletextpad=0.4, borderaxespad=0.2, labelspacing=0.3, fontsize=7.5, handlelength=1.8)
    f.tight_layout(); f.savefig(HERE / 'fig4_predicted_vs_observed_rows.pdf', **SAVE); return f



def fig4_pairs():
    """Single column, 3.4 x 3.2 in: one row per test, sorted by closing speed (10 km/h at the top), two thin bars per row: predicted crash
    rate (step-4 forward calculation, 5 s map) in the 'no crash' grey, and observed rate of the detection-alone runs (Markov misses,
    seeds 0-219) in vermillion with its 95 % Clopper-Pearson interval."""
    I = pd.read_csv(RD / 'braking_check/iid_per_test.csv', index_col=0)
    order = sorted(I.index, key=lambda t: (num[t]['closing_kph'], NAME[t]))
    def cp(k, n): return (0.0 if k == 0 else beta.ppf(.025, k, n - k + 1), 1.0 if k == n else beta.ppf(.975, k + 1, n - k))
    f, ax = plt.subplots(figsize=(3.4, 3.2)); h = 0.34; y = np.arange(len(order))
    pr = 100 * I.loc[order, 'pred_markov'].to_numpy(); k = I.loc[order, 'crashes_markov'].to_numpy(); n = I.loc[order, 'runs'].to_numpy()
    ob = 100 * k / n; ci = np.array([cp(int(a), int(b)) for a, b in zip(k, n)]) * 100
    ax.barh(y - h / 2, pr, height=h, color=NOCRASH, edgecolor='#8C8C8C', linewidth=0.4, label='predicted', zorder=2)  # edge: light grey on white
    ax.barh(y + h / 2, ob, height=h, color=CRASH, edgecolor='none', label='observed (95 % CI)', zorder=2)
    ax.errorbar(ob, y + h / 2, xerr=[ob - ci[:, 0], ci[:, 1] - ob], fmt='none', ecolor='black', elinewidth=0.6, capsize=1.5, capthick=0.6, zorder=3)
    ax.set_yticks(y); ax.set_yticklabels([NAME[t] for t in order]); ax.set_ylim(len(order) - 0.5, -0.5)
    ax.set_xlim(0, 14); ax.set_xticks(range(0, 15, 2)); ax.set_xlabel('Runs that crash (%)')
    ax.tick_params(axis='y', length=0); ax.spines[['top', 'right', 'left']].set_visible(False)
    ax.legend(loc='lower center', bbox_to_anchor=(0.4, 1.0), ncol=2, frameon=False, handlelength=1.4, handleheight=0.7, columnspacing=1.5,
              borderaxespad=0.2, fontsize=7.5)
    f.tight_layout(); f.savefig(HERE / 'fig4_predicted_vs_observed_pairs.pdf', **SAVE); return f



def fig4_dumbbell():
    """Single column, 3.4 x 3.2 in, rows as fig4_pairs: predicted rate (step-4 forward calculation) as a grey open circle, observed rate of
    the detection-alone runs (seeds 0-219) as a vermillion dot with its 95 % Clopper-Pearson interval in light vermillion behind it,
    and a thin grey line joining the two."""
    I = pd.read_csv(RD / 'braking_check/iid_per_test.csv', index_col=0)
    order = sorted(I.index, key=lambda t: (num[t]['closing_kph'], NAME[t]))
    def cp(k, n): return (0.0 if k == 0 else beta.ppf(.025, k, n - k + 1), 1.0 if k == n else beta.ppf(.975, k + 1, n - k))
    LIGHT, PGREY = '#F2B795', '#7A7A7A'  # light vermillion for the interval, grey for the predicted marker
    f, ax = plt.subplots(figsize=(3.4, 3.2)); y = np.arange(len(order))
    pr = 100 * I.loc[order, 'pred_markov'].to_numpy(); k = I.loc[order, 'crashes_markov'].to_numpy(); n = I.loc[order, 'runs'].to_numpy()
    ob = 100 * k / n; ci = np.array([cp(int(a), int(b)) for a, b in zip(k, n)]) * 100
    ax.hlines(y, ci[:, 0], ci[:, 1], color=LIGHT, lw=1.4, zorder=1)
    ax.hlines(y, np.minimum(pr, ob), np.maximum(pr, ob), color='#8C8C8C', lw=0.8, zorder=2)
    ax.scatter(ob, y, s=22, color=CRASH, edgecolor='none', zorder=3, clip_on=False)
    ax.scatter(pr, y, s=22, facecolor='none', edgecolor=PGREY,  # open: an equal observed dot stays visible
               linewidths=0.9, zorder=4, clip_on=False)
    ax.set_yticks(y); ax.set_yticklabels([NAME[t] for t in order]); ax.set_ylim(len(order) - 0.5, -0.5)
    ax.set_xlim(0, 14); ax.set_xticks(range(0, 15, 2)); ax.set_xlabel('Runs that crash (%)')
    ax.grid(axis='x', color='#E5E5E5', lw=0.5); ax.set_axisbelow(True)
    ax.tick_params(axis='y', length=0); ax.spines[['top', 'right', 'left']].set_visible(False)
    ax.legend(handles=[Line2D([], [], ls='none', marker='o', ms=4.5, mfc='none', mec=PGREY, mew=0.9, label='predicted'),
                       Line2D([], [], color=LIGHT, lw=1.4, marker='o', ms=4.5, mfc=CRASH, mec='none', label='observed (95 % CI)')],
              loc='lower center', bbox_to_anchor=(0.4, 1.0), ncol=2, frameon=False, handlelength=1.6, columnspacing=1.5, borderaxespad=0.2, fontsize=7.5)
    f.tight_layout(); f.savefig(HERE / 'fig4_predicted_vs_observed_dumbbell.pdf', **SAVE); return f



PEM_RUN = 'output/grids/sensor_breakdown_vanish_all/runs/ncap_ccrs_v50_i50__hidrive_l4dr_all_1x__seed'


def export_pem_example():
    """One full-model run (detection + distance + size, L4DR fit, HiDrive, AEB forgets) of Euro NCAP CCRs 50 km/h, for fig_pem_example.
    Seed rule: the lowest seed with at least one blackout of 0.3 s or more before the trigger (needs output/)."""
    for seed in range(20):
        d = PEM_RUN + str(seed); tr = json.load(open(d + '/summary.json'))['first_trigger_time_s']
        p = pd.read_csv(d + '/perception_applied.tsv.gz', sep='\t'); p = p[p.object_name == p.object_name.iloc[0]]
        miss = (p.valid == 0).to_numpy(); run = best = 0
        for m, t in zip(miss, p.time_s):
            run = run + 1 if (m and t < tr) else 0; best = max(best, run)
        if best * 0.01 >= 0.3 - 1e-9: break
    out = pd.DataFrame(dict(t_rel_trigger_s=(p.time_s - tr).round(3), true_range_m=p.true_range_m,
                            perceived_range_m=p.raw_range_m.where(p.valid == 1), missed=miss.astype(int),
                            true_length_m=p['size_bearing.true_length_m'], perceived_length_m=p['size_bearing.estimated_length_m'].where(p.valid == 1)))
    out.attrs['seed'] = seed; out.to_csv(HERE / 'pem_example.csv', index=False, float_format='%.4f')
    json.dump(dict(run=PEM_RUN + str(seed), seed=seed, trigger_s=tr, longest_blackout_before_trigger_s=round(best * 0.01, 2)),
              open(HERE / 'pem_example.json', 'w'), indent=1)


def fig_pem_example():
    """Single column, 3.4 x 2.4 in: true and perceived range (top) and lead length (bottom) of one full-model run, missed frames shaded."""
    d = pd.read_csv(HERE / 'pem_example.csv'); t = d.t_rel_trigger_s.to_numpy(); BLUE, MISS = '#0072B2', '#F6C9AE'
    f, (a1, a2) = plt.subplots(2, 1, figsize=(3.4, 2.4), sharex=True, gridspec_kw=dict(height_ratios=[2.2, 1]))
    m = d.missed.to_numpy().astype(bool); edges = np.flatnonzero(np.diff(np.r_[0, m.astype(int), 0]))
    for ax in (a1, a2):
        for s0, s1 in zip(edges[::2], edges[1::2]): ax.axvspan(t[s0], t[s1 - 1] + 0.01, color=MISS, lw=0, zorder=0)
        ax.axvline(0, color='black', ls='--', lw=0.6, dashes=(3, 2), zorder=1)
        ax.spines[['top', 'right']].set_visible(False)
    a1.plot(t, d.true_range_m, color='black', lw=0.9, label='true', zorder=2)
    a1.plot(t, d.perceived_range_m, color=BLUE, lw=0.9, label='perceived', zorder=3)
    a2.plot(t, d.true_length_m, color='black', lw=0.9, zorder=2); a2.plot(t, d.perceived_length_m, color=BLUE, lw=0.9, zorder=3)
    a1.set_ylabel('Range (m)'); a2.set_ylabel('Length (m)'); a2.set_xlabel('Time relative to AEB trigger (s)')
    a1.set_ylim(0, None); lo, hi = np.nanmin(d[['true_length_m', 'perceived_length_m']].to_numpy()), np.nanmax(d[['true_length_m', 'perceived_length_m']].to_numpy())
    a2.set_ylim(lo - 0.15 * (hi - lo) - 0.05, hi + 0.15 * (hi - lo) + 0.05); a1.set_xlim(t[0], t[-1])
    a1.text(0.06, 0.98, 'AEB trigger', transform=matplotlib.transforms.blended_transform_factory(a1.transData, a1.transAxes), rotation=90,
            ha='left', va='top', fontsize=7.5)
    a1.legend(handles=[Line2D([], [], color='black', lw=0.9, label='true'), Line2D([], [], color=BLUE, lw=0.9, label='perceived'),
                       Patch(facecolor=MISS, label='missed')], frameon=False, loc='upper right', fontsize=7.5, handlelength=1.4, labelspacing=0.3)
    f.tight_layout(h_pad=0.3); f.align_ylabels((a1, a2)); f.savefig(HERE / 'fig_pem_example.pdf', **SAVE); return f



# Ego box (VW_Golf_Sportsvan_2015, OSC-NCAP-scenarios/OpenSCENARIO/NCAP/Catalogs/Vehicles/Vehicles.xosc): length, width, centre ahead of reference.
EGO_L, EGO_W, EGO_CX = 4.358, 1.815, 1.349


def export_filmstrip():
    """Four frames of one full-model run (detection + distance + size, L4DR fit, HiDrive, AEB forgets) of Euro NCAP CCRs 50 km/h that
    collides after a blackout covering the trigger. Run rule: the lowest colliding seed whose target is missed at the perfect-sensor
    trigger time. Times are relative to that trigger (needs output/)."""
    tref = json.load(open(PEM_RUN.replace('sensor_breakdown_vanish_all', 'sensor_breakdown_vanish_ccr').replace('l4dr_all_1x__seed', 'none__seed') + '0/summary.json'))['first_trigger_time_s']
    for seed in range(20):
        d = PEM_RUN + str(seed); S = json.load(open(d + '/summary.json'))
        o = pd.read_csv(d + '/observations.csv.gz'); o = o.set_index(o.time_s.round(2))
        if S['collision'] and not o.observation_valid.loc[round(tref, 2)]: break
    e = pd.read_csv(d + '/ego.csv.gz'); e = e.set_index(e.time_s.round(2))  # times rounded to the 0.01 s step
    p = pd.read_csv(d + '/perception_applied.tsv.gz', sep='\t'); p = p[p.object_name == p.object_name.iloc[0]]; p = p.set_index(p.time_s.round(2))
    seen = o.index[(o.index > tref) & o.observation_valid.astype(bool)][0]; hit = S['collision_details']['time_s']
    rows = []
    for t, cap in ((round(tref - 1.0, 2), 'detected'), (round(tref, 2), 'missed'), (round(seen, 2), 'seen again, AEB brakes'), (round(hit, 2), 'collision')):
        cx = e.x_m.loc[t] + EGO_CX * np.cos(e.heading_rad.loc[t]); cy = e.y_m.loc[t]; r, b = o.true_range_m.loc[t], np.radians(o.bearing_deg.loc[t])
        valid = bool(o.observation_valid.loc[t])
        rows.append(dict(t_s=t, t_rel_trigger_s=round(t - tref, 2), caption=cap, ego_speed_kph=e.speed_kph.loc[t], brake_active=bool(e.brake_active.loc[t]),
                         lead_x_m=r * np.cos(b), lead_y_m=r * np.sin(b), lead_length_m=p['size_bearing.true_length_m'].loc[t], lead_width_m=p['size_bearing.true_width_m'].loc[t],
                         seen=valid, perc_x_m=o.observed_center_x_m.loc[t] - cx if valid else np.nan, perc_y_m=o.observed_center_y_m.loc[t] - cy if valid else np.nan,
                         perc_length_m=p['size_bearing.estimated_length_m'].loc[t] if valid else np.nan, perc_width_m=p['size_bearing.estimated_width_m'].loc[t] if valid else np.nan))
    b = e[e.brake_active.astype(bool) & (e.index >= S['first_brake_time_s'])]  # AEB's mean deceleration in this run: speed drop / braking time
    decel = float((b.speed_mps.iloc[0] - b.speed_mps.iloc[-1]) / (b.index[-1] - b.index[0]))
    for r_ in rows: r_['stopping_distance_m'] = (r_['ego_speed_kph'] / 3.6) ** 2 / (2 * decel)
    pd.DataFrame(rows).to_csv(HERE / 'filmstrip_frames.csv', index=False, float_format='%.3f')
    json.dump(dict(run=d, seed=seed, perfect_sensor_trigger_s=tref, seen_again_s=float(seen), collision_s=hit, own_trigger_s=S['first_trigger_time_s'],
                   first_brake_s=S['first_brake_time_s'], impact_speed_kph=S['collision_details']['ego_speed_kph'],
                   aeb_mean_decel_mps2=decel), open(HERE / 'filmstrip_frames.json', 'w'), indent=1)


def fig_filmstrip():
    """Single column, 3.4 x 2.6 in: four top-down frames of the lane at one x-scale (distance from the ego's rear). The lateral scale is
    stretched 2x so the strips fill the height. Light vermillion band: stopping distance v^2/(2a) ahead of the ego, with a the AEB's mean
    deceleration in this run. The perceived box is drawn only where an edge is off by 0.5 m or more."""
    F = pd.read_csv(HERE / 'filmstrip_frames.csv'); BLUE, BAND, UNSEEN = '#0072B2', '#F6C9AE', '#D9D9D9'
    f, axs = plt.subplots(len(F), 1, figsize=(3.4, 2.6), sharex=True)
    LANE, STRETCH, SHOW = 3.5, 2.0, 0.5; R0 = EGO_L / 2  # x: distance from the ego's rear = distance from its centre + half its length
    for k, (ax, (_, r)) in enumerate(zip(axs, F.iterrows())):
        ax.set_aspect(STRETCH); ax.set_xlim(0, 45); ax.set_ylim(-LANE / 2 - 0.15, LANE / 2 + 0.15)
        for yy in (-LANE / 2, LANE / 2): ax.axhline(yy, color='#8C8C8C', lw=0.5)
        ax.add_patch(plt.Rectangle((EGO_L, -EGO_W / 2), r.stopping_distance_m, EGO_W, facecolor=BAND, edgecolor='none', zorder=1))
        ego = CRASH if r.brake_active else '#BDBDBD'
        ax.add_patch(plt.Rectangle((0, -EGO_W / 2), EGO_L, EGO_W, facecolor=ego, edgecolor='none', zorder=2))
        lx = r.lead_x_m + R0 - r.lead_length_m / 2
        ax.add_patch(plt.Rectangle((lx, r.lead_y_m - r.lead_width_m / 2), r.lead_length_m, r.lead_width_m, facecolor=UNSEEN if not r.seen else 'none',
                                   edgecolor='#8C8C8C' if not r.seen else 'black', lw=0.8, zorder=3))
        if not r.seen:
            ax.text(lx + r.lead_length_m + 0.8, 0, 'not seen by AEB', ha='left', va='center', fontsize=7, color='#6E6E6E')
        else:
            px = r.perc_x_m + R0
            edges = np.abs([px - r.perc_length_m / 2 - lx, px + r.perc_length_m / 2 - (lx + r.lead_length_m),
                            r.perc_y_m + r.perc_width_m / 2 - (r.lead_y_m + r.lead_width_m / 2), r.perc_y_m - r.perc_width_m / 2 - (r.lead_y_m - r.lead_width_m / 2)])
            if edges.max() >= SHOW:
                ax.add_patch(plt.Rectangle((px - r.perc_length_m / 2, r.perc_y_m - r.perc_width_m / 2), r.perc_length_m, r.perc_width_m,
                                           facecolor='none', edgecolor=BLUE, lw=0.8, ls=(0, (2.5, 1.5)), zorder=4))
        if k == 0: ax.text(EGO_L + r.stopping_distance_m / 2, 0, 'stopping distance', ha='center', va='center', fontsize=7, color='#8A3B12', zorder=2)
        ax.set_yticks([]); ax.spines[['top', 'right', 'left']].set_visible(False)
        if ax is not axs[-1]: ax.spines['bottom'].set_visible(False); ax.tick_params(axis='x', length=0)
        tl = '0.0 s' if abs(r.t_rel_trigger_s) < 0.05 else f'{r.t_rel_trigger_s:+.1f} s'.replace('-', '\u2212')
        ax.text(-0.03, 0.5, f'{tl}\n{r.caption}', transform=ax.transAxes, ha='right', va='center', fontsize=7.5, linespacing=1.0)
    axs[-1].set_xticks(range(0, 46, 5)); axs[-1].set_xticklabels([str(v) if v % 10 == 0 else '' for v in range(0, 46, 5)])
    axs[-1].set_xlabel('Distance from ego rear (m)')
    axs[-1].text(44.5, 0, 'lateral scale \u00d72', ha='right', va='center', fontsize=7, color='#6E6E6E')  # empty end of the last strip
    f.legend(handles=[Patch(facecolor='#BDBDBD', label='ego'), Patch(facecolor=CRASH, label='ego, AEB'),
                      Patch(facecolor='none', edgecolor='black', lw=0.8, label='true lead'),
                      Patch(facecolor='none', edgecolor=BLUE, lw=0.8, ls=(0, (2.5, 1.5)), label='perceived lead')],
             loc='upper center', ncol=4, frameon=False, fontsize=7, handlelength=1.3, columnspacing=0.8, handletextpad=0.4, bbox_to_anchor=(0.6, 1.0))
    f.subplots_adjust(left=0.36, right=0.98, top=0.92, bottom=0.17, hspace=0.08)
    f.savefig(HERE / 'fig_filmstrip.pdf', **SAVE); return f

# Fig. error models: the two error models of the L4DR fit, read from configs/kradar_fitted/baseline_l4dr.json through the plugins' own
# loaders. (a) detection chain: stationary miss share p and mean loss -> q = dt/mean loss, a = p q / (1 - p) (near car: within 20 m, 5 deg).
# (b) range error, eq. 2: sigma_ou * z_t (unit OU, correlation time tau) + sigma_white * w_t, near-car cell 0-25 m, bias b left out.
ERR_SEED = 0  # rng seed for both samples; the strip window rule is fixed in export_error_models before looking at it


def export_error_models():
    """Parameters and samples for fig_error_models, from configs/kradar_fitted/baseline_l4dr.json through the plugins' own code:
    detection_spatial_v1 (p at zero range/bearing excess -> frames.markov_parameters; draws frames.markov_draw, as the plugin) and
    fitted (row 0-25 m, tau of the 'all' row; unit OU fitted.ou from one gauss stream, white noise from the next draws, as the plugin).
    Small bearing: angle factor 1 and recovery factor exp(0) = 1."""
    import sys, math, random; sys.path.insert(0, '.')
    from pipeline.config import validate
    from pipeline.errors import fitted
    from pipeline.errors.frames import markov_parameters, markov_draw
    cfg = validate(json.load(open('configs/kradar_fitted/baseline_l4dr.json')))
    det = [e for e in cfg['errors'] if e['type'] == 'detection_spatial_v1'][0]
    fit = fitted.load([e for e in cfg['errors'] if e['type'] == 'fitted'][0])
    dt, p0, T0 = det['sensor_period_s'], det['base_miss_rate'], det['miss_mean_s']
    a, q = markov_parameters(p0, T0, dt)  # (enter, recover) per frame
    lo, hi, row = fit['rows'][0]; tau, period = fit['tau_s'], fit['period_s']
    sx, sw = row['sigma_ou_m'], row['sigma_white_m']; sd = math.hypot(sx, sw)
    # Chain, drawn as the plugin does for one target (id 1): first frame from p0, then a / q.
    n, missed = 20000, []
    for f in range(n):
        u = markov_draw(ERR_SEED, f, 1, f == 0)
        missed.append(u < p0 if f == 0 else (not (u < q)) if missed[-1] else (u < a))
    s = np.array(missed, bool); start = None
    for i in range(n - 60):  # rule fixed before looking: first 60-frame window with exactly one burst of 6-7 frames, >= 10 frames from both edges
        e = np.flatnonzero(np.diff(np.r_[0, s[i:i + 60].astype(int), 0]))
        if len(e) == 2 and 6 <= e[1] - e[0] <= 7 and e[0] >= 10 and e[1] <= 50: start = i; break
    k = int(s[start:start + 60].sum())
    # Independent misses, drawn as detection_spatial_iid does (u = hash of seed, frame, id; missed if u < p0), same seed and id;
    # rule: first 60-frame window with exactly k misses (k = the Markov burst length).
    from pipeline.errors.frames import mix, ID_OFFSET, TO_UNIT
    iid = np.array([((mix(mix(ERR_SEED) ^ mix(f) ^ mix(1 + ID_OFFSET)) >> 11) * TO_UNIT) < p0 for f in range(200000)])
    c = np.convolve(iid.astype(int), np.ones(60, int), 'valid'); istart = int(np.flatnonzero(c == k)[0])
    # Distance error over 10 s (100 frames), as the plugin: one stream, OU draws first, then the white-noise draws.
    stream = random.Random(f'{ERR_SEED}:example:1:range'); frames = 100
    z = np.array(fitted.ou(tau, period, [stream.gauss(0.0, 1.0) for _ in range(frames)]))
    w = np.array([stream.gauss(0.0, 1.0) for _ in range(frames)])
    drift, err = sx * z, sx * z + sw * w
    pd.DataFrame({'t_s': np.arange(frames) * period, 'drift_m': drift, 'error_m': err}).to_csv(HERE / 'error_models_ou.csv', index=False)
    out = {'source': 'configs/kradar_fitted/baseline_l4dr.json via detection_spatial_v1/frames.markov_parameters and fitted.load/fitted.ou',
           'seed': ERR_SEED, 'dt_s': dt, 'p0': p0, 'T0_s': T0, 'a': a, 'q': q, 'check_q_dt_over_T0': dt / T0, 'check_a': p0 * q / (1 - p0),
           'band': f'{lo:g}-{hi:g} m', 'b_m': row['b_m'], 'sigma_x_m': sx, 'sigma_w_m': sw, 'sigma_m': sd, 'tau_s': tau,
           'share_error_within_1sigma': float(np.mean(np.abs(err) <= sd)),
           'markov_seed': ERR_SEED, 'markov_start_frame': int(start), 'markov_missed': s[start:start + 60].astype(int).tolist(), 'markov_misses': k,
           'markov_rule': 'first 60-frame window with exactly one burst of 6-7 frames, >= 10 frames from both edges',
           'iid_seed': ERR_SEED, 'iid_start_frame': istart, 'iid_missed': iid[istart:istart + 60].astype(int).tolist(),
           'iid_misses': int(iid[istart:istart + 60].sum()), 'iid_rule': 'first 60-frame window with the same number of misses as the Markov row',
           'iid_share_of_windows_with_k_misses': float(np.mean(c == k)), 'iid_share_of_windows_with_k_or_more': float(np.mean(c >= k))}
    json.dump(out, open(HERE / 'error_models.json', 'w'), indent=1)
    return out


def fig_error_models():
    """(a) the detection chain, and 60 frames of it next to 60 independent frames with the same number of misses;
    (b) a 10 s sample of the range error (bias left out). L4DR fit, near range."""
    from matplotlib.patches import Rectangle, Circle, FancyArrowPatch
    J = json.load(open(HERE / 'error_models.json')); O = pd.read_csv(HERE / 'error_models_ou.csv')
    BLUE, LIGHT, DET = '#0072B2', '#56B4E9', '#4D4D4D'
    W, H = 3.4, 2.2; fig = plt.figure(figsize=(W, H))
    box = lambda x, y, w, h: fig.add_axes([x / W, y / H, w / W, h / H])  # positions in inches
    ad = box(0.8, 1.68, 2.4, 0.46); sm = box(0.8, 1.40, 2.4, 0.1); si = box(0.8, 1.24, 2.4, 0.1); ao = box(0.48, 0.3, 2.24, 0.72)
    # (a) chain
    ad.set_xlim(-1.6, 4.6); ad.set_ylim(-0.95, 0.98); ad.set_aspect('equal'); ad.axis('off')
    for x, k, c in ((0, 'D', DET), (3, 'M', CRASH)):
        ad.add_patch(Circle((x, 0), 0.42, fc=c, ec='none')); ad.text(x, 0, k, ha='center', va='center', fontsize=7, color='white')
    arr = dict(arrowstyle='-|>,head_length=2.2,head_width=1.1', lw=0.6, color='black', shrinkA=0, shrinkB=0)
    ad.add_patch(FancyArrowPatch((0.3, 0.3), (2.7, 0.3), connectionstyle='arc3,rad=-0.35', **arr))
    ad.add_patch(FancyArrowPatch((2.7, -0.3), (0.3, -0.3), connectionstyle='arc3,rad=-0.35', **arr))
    ad.add_patch(FancyArrowPatch((-0.3, 0.3), (-0.3, -0.3), connectionstyle='arc3,rad=1.6', **arr))
    ad.add_patch(FancyArrowPatch((3.3, -0.3), (3.3, 0.3), connectionstyle='arc3,rad=1.6', **arr))
    ad.text(1.5, 0.76, '$a$', ha='center', va='bottom', fontsize=7); ad.text(1.5, -0.74, '$q$', ha='center', va='top', fontsize=7)
    fig.text(0.02, 0.99, '(a)', ha='left', va='top', fontsize=8, fontweight='bold')
    # two 60-frame rows with the same number of misses
    for ax, key, name in ((sm, 'markov_missed', 'Markov'), (si, 'iid_missed', 'independent')):
        m = J[key]; ax.set_xlim(0, len(m)); ax.set_ylim(0, 1); ax.axis('off')
        for i, v in enumerate(m): ax.add_patch(Rectangle((i + 0.1, 0), 0.8, 1, fc=CRASH if v else DET, lw=0))
        ax.text(-0.8, 0.5, name, ha='right', va='center', fontsize=7)
    m = J['markov_missed']; b0 = m.index(1); b1 = len(m) - m[::-1].index(1); yb = 1.35
    sm.plot([b0 + 0.1, b0 + 0.1, b1 - 0.1, b1 - 0.1], [yb - 0.25, yb, yb, yb - 0.25], color='black', lw=0.6, clip_on=False)
    sm.text((b0 + b1) / 2, yb + 0.15, 'blackout', ha='center', va='bottom', fontsize=7)
    # (b) range error, bias left out (unchanged)
    t, sd = O.t_s.to_numpy(), J['sigma_m']
    ao.axhspan(-sd, sd, color=LIGHT, alpha=0.18, lw=0, zorder=0)
    ao.axhline(0, color='black', lw=0.4, zorder=1)
    ao.plot(t, O.error_m, color=LIGHT, lw=0.6, zorder=2); ao.plot(t, O.drift_m, color=BLUE, lw=1.3, zorder=3)
    ao.set_xlim(0, 10); ao.set_ylim(-0.6, 0.6); ao.spines[['top', 'right']].set_visible(False)
    ao.set_yticks([-0.5, 0, 0.5]); ao.set_yticklabels(['−0.5', '0', '0.5'])
    ao.set_xticks([0, 2, 4, 6, 8, 10]); ao.set_xlabel('Time (s)', labelpad=1); ao.set_ylabel('Range error (m)', labelpad=1)
    yd, ye = O.drift_m.iloc[-1], O.error_m.iloc[-1]
    if abs(yd - ye) < 0.24: mid = (yd + ye) / 2; s_ = 1 if yd >= ye else -1; yd, ye = mid + s_ * 0.12, mid - s_ * 0.12
    ao.text(10.15, yd, 'drift', ha='left', va='center', fontsize=7, color=BLUE)
    ao.text(10.15, ye, 'drift + noise', ha='left', va='center', fontsize=7, color=LIGHT)
    fig.text(0.02, 1.12 / H, '(b)', ha='left', va='top', fontsize=8, fontweight='bold')
    fig.savefig(HERE / 'fig_error_models.pdf')  # exact 3.4 x 2.2 in page, all content placed inside
    return fig


def text_check(fig, name):
    """Smallest font size and any overlapping text boxes, at final size."""
    fig.canvas.draw(); r = fig.canvas.get_renderer()
    texts = [t for t in fig.findobj(matplotlib.text.Text) if t.get_visible() and t.get_text().strip()]
    boxes = [(t.get_text().replace('\n', ' '), t.get_window_extent(r)) for t in texts]
    over = [(a, b) for i, (a, ba) in enumerate(boxes) for (b, bb) in boxes[i + 1:] if ba.overlaps(bb)]
    print(f'{name}: smallest text {min(t.get_fontsize() for t in texts):.1f} pt, overlapping text pairs: {over or "none"}')


if __name__ == '__main__':
    if Path('output/grids/blackout_hypothesis/results.csv').exists():
        export_maps(); export_pi(); export_pem_example(); export_filmstrip()
    if not (HERE / 'error_models.json').exists(): export_error_models()
    for fn, name in ((fig2, 'fig2'), (lambda: fig2(col=True), 'fig2_col'), (lambda: fig2(col=True, pi=True), 'fig2_pi'), (fig2_pred, 'fig2_pred'), (fig3, 'fig3'), (fig3_survival, 'fig3_surv'), (fig4, 'fig4'), (fig4_scatter, 'fig4_scatter'), (fig4_rows, 'fig4_rows'), (fig4_pairs, 'fig4_pairs'), (fig4_dumbbell, 'fig4_dumbbell'), (fig_pem_example, 'fig_pem'), (fig_filmstrip, 'fig_filmstrip'), (fig_error_models, 'fig_error_models')):
        text_check(fn(), name)
