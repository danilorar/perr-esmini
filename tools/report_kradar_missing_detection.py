#!/usr/bin/env python3
"""Build meeting figures from audited K-Radar association results, without fitting."""
import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd

from pipeline.calibration import kradar as k
from pipeline.calibration import validate_spatial as v

ORDER = ('asf', 'pvrcnn', 'l4dr')
NAMES = ('ASF', 'PV-RCNN++', 'L4DR')
COLORS = ('#246b9e', '#d47b22', '#31836a')


def save(fig, path):
    fig.savefig(path, dpi=180, bbox_inches='tight', facecolor='white')
    plt.close(fig)


def style(ax, ylabel=None):
    ax.spines[['top', 'right']].set_visible(False)
    ax.grid(axis='y', alpha=.18)
    ax.set_axisbelow(True)
    if ylabel:
        ax.set_ylabel(ylabel)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--assets', type=Path, required=True)
    args = p.parse_args()
    assets = args.assets.resolve()
    assets.mkdir(parents=True, exist_ok=True)
    identity = ROOT/'output/kradar_identity_audit_20261204'
    historical = ROOT/'output/kradar_fn_distribution_20261203/observed_summary.json'
    old = json.loads(historical.read_text())['detectors']
    current = json.loads((identity/'summary.json').read_text())
    input_hashes = json.loads((identity/'input_and_code_hashes.json').read_text())
    for path, digest in input_hashes.items():
        if k.sha256(ROOT/path) != digest:
            raise RuntimeError(f'Audited source changed: {path}')
    file_hashes = {str(historical.relative_to(ROOT)): k.sha256(historical)}
    derived, checks = {}, {}
    for name in ORDER:
        legacy_path = ROOT/f'output/kradar_fn_corrected_20261201/{name}_matches.parquet'
        labels_path = identity/f'{name}_identity_labels.parquet'
        file_hashes[str(legacy_path.relative_to(ROOT))] = k.sha256(legacy_path)
        file_hashes[str(labels_path.relative_to(ROOT))] = k.sha256(labels_path)
        raw = pd.read_parquet(legacy_path)
        d = k.segments(raw)
        stats = v.summarize(d.missed.to_numpy(bool), d.initial.to_numpy(bool))
        measured = v.metrics(stats)
        for key, value in measured.items():
            np.testing.assert_allclose(value, old[name]['metrics'][key], rtol=1e-12, atol=1e-12)
        for key, value in v.counts(stats).items():
            assert value == old[name]['stats'][key]
        pieces = k.spells(d)
        complete = pieces[~pieces.left_censored & ~pieces.right_censored]
        assert len(complete) == old[name]['stats']['complete']
        np.testing.assert_allclose(complete.duration_s.mean(), measured['complete_mean_s'])
        # Recount duration bins independently of the stored JSON.
        for row, mask in zip(old[name]['complete_histogram'],
                             [complete.frames.eq(1), complete.frames.between(2, 4),
                              complete.frames.between(5, 9), complete.frames.between(10, 19),
                              complete.frames.ge(20)]):
            assert row['n'] == int(mask.sum())
        e = pd.read_parquet(labels_path)
        e = e[e.eligible].copy()
        assert len(e) == len(d) == 75716
        assert int(e.unmatched_after_recovery.sum()) == current[name]['unmatched_after_recovery']
        assert e.association_status.value_counts().to_dict() == current[name]['status_counts']
        baseline = e.set_index('reference_row').baseline_unmatched
        previous = raw[raw.eligible].set_index('reference_row').missed_class_agnostic
        assert baseline.sort_index().equals(previous.sort_index())
        bins = {}
        for col, edges in [('range_m', [0,20,40,60,80]), ('bearing_deg', [0,5,15,30,90])]:
            new_bin = pd.cut(e[col].abs(), edges, right=False)
            rows = []
            for label, group in e.groupby(new_bin, observed=True):
                rows.append(dict(bin=str(label), n=len(group),
                                 unmatched_percent=float(100*group.unmatched_after_recovery.mean()),
                                 no_export_percent=float(100*group.association_status.eq('no_exported_boxes').mean()),
                                 unresolved_percent=float(100*group.association_status.eq('unresolved_association').mean())))
            assert sum(row['n'] for row in rows) == len(e)
            bins[col] = rows
        class_rows = [dict(reference_class=cls, n=len(group),
                           unmatched_percent=float(100*group.unmatched_after_recovery.mean()))
                      for cls, group in e.groupby('class_name')]
        derived[name] = dict(current_spatial_bins=bins, current_reference_class=class_rows,
                            historical_known_onset_survival=v.survival(stats).tolist())
        checks[name] = dict(historical_counts_and_metrics_recounted=True,
                            complete_spells_independently_recounted=True,
                            current_statuses_recounted=True,
                            class_agnostic_baseline_identical=True)

    plt.rcParams.update({'font.size':11, 'axes.titlesize':13, 'axes.labelsize':11,
                         'legend.fontsize':10, 'font.family':'DejaVu Sans'})
    # 1. Definition changes, with a fixed denominator throughout.
    fig, ax = plt.subplots(figsize=(10.5, 5.2))
    x, w = np.arange(3), .25
    stages = [('Historical: same class + IoU', [100*old[n]['metrics']['miss_rate'] for n in ORDER], '#9aa5b1'),
              ('Ignore class, retain IoU gate', [current[n]['baseline_unmatched_percent'] for n in ORDER], '#4383ab'),
              ('Also retain track-supported boxes', [current[n]['unmatched_after_recovery_percent'] for n in ORDER], '#25775e')]
    for i, (label, values, color) in enumerate(stages):
        bars = ax.bar(x+(i-1)*w, values, w, label=label, color=color)
        ax.bar_label(bars, labels=[f'{z:.2f}%' for z in values], padding=4, fontsize=10)
    ax.set_xticks(x, NAMES)
    ax.set_ylim(0, 29)
    style(ax, 'Unmatched reference object-frames (%)')
    ax.legend(loc='upper right', frameon=False)
    ax.set_title('The matching definition changes the reported rate')
    fig.text(.5, .015, 'Current unmatched = no exported boxes + unresolved association; it is not a pure miss rate.', ha='center', fontsize=10)
    fig.tight_layout(rect=(0,.06,1,1))
    save(fig, assets/'01_matching_definition.png')

    # 2. Two distinct duration estimands; keep their populations explicit.
    fig, axes = plt.subplots(1,2,figsize=(13,5.6), gridspec_kw={'width_ratios':[1.1,1]})
    ax=axes[0]
    labels=['0.1 s', '0.2–0.4 s', '0.5–0.9 s', '1.0–1.9 s', '≥2.0 s']
    palette=['#bdd7e7','#6baed6','#3182bd','#d28a3c','#914b26']
    left=np.zeros(3)
    for j,(label,color) in enumerate(zip(labels,palette)):
        values=np.array([100*old[n]['complete_histogram'][j]['fraction'] for n in ORDER])
        ax.barh(x,values,left=left,color=color,label=label,height=.58)
        for i,z in enumerate(values):
            if z>=6: ax.text(left[i]+z/2,i,f'{z:.1f}%',ha='center',va='center',fontsize=10,color='white' if j>1 else '#152536')
        left+=values
    ax.set_yticks(x,[f'{label}\n(n={int(old[n]["stats"]["complete"]):,})' for n,label in zip(ORDER,NAMES)])
    ax.invert_yaxis(); ax.set_xlim(0,100)
    ax.set_xlabel('Share of complete episodes (%)')
    ax.set_title('Complete episodes: most are short')
    ax.spines[['top','right']].set_visible(False)
    ax.legend(loc='upper center',bbox_to_anchor=(.5,-.17),ncol=3,frameon=False)
    ax=axes[1]
    xx=np.arange(3)
    for i,(name,label,color) in enumerate(zip(ORDER,NAMES,COLORS)):
        values=[100*old[name]['metrics'][f'known_onset_ge_{t}s'] for t in ('0.5','1','2')]
        bars=ax.bar(xx+(i-1)*w,values,w,color=color,label=label)
        ax.bar_label(bars,labels=[f'{z:.1f}' for z in values],padding=3,fontsize=9)
    ax.set_xticks(xx,['≥0.5 s','≥1.0 s','≥2.0 s']);ax.set_ylim(0,35)
    ax.set_title('Known onset: account for unfinished episodes')
    style(ax,'Estimated share reaching duration (%)')
    ax.legend(loc='upper right',frameon=False)
    fig.suptitle('Historical same-class matching labels • All 58 recordings',fontsize=15)
    fig.tight_layout(rect=(0,.03,1,.95))
    save(fig,assets/'02_duration_distribution.png')

    # 3. Dependence and descriptive recovery conditional on elapsed miss age.
    fig,axes=plt.subplots(1,2,figsize=(12.8,5.3))
    ax=axes[0]
    for offset,label,color,key in [(-.17,'Previous frame matched','#88b7d1','enter_probability'),
                                   (.17,'Previous frame unmatched','#3a6283','recovery_probability')]:
        vals=[100*old[n]['metrics'][key] if key=='enter_probability' else 100*(1-old[n]['metrics'][key]) for n in ORDER]
        bars=ax.bar(x+offset,vals,.32,label=label,color=color)
        ax.bar_label(bars,labels=[f'{z:.1f}%' for z in vals],padding=4,fontsize=10)
    ax.set_xticks(x,NAMES);ax.set_ylim(0,103)
    style(ax,'Next frame unmatched (%)');ax.legend(loc='upper left',frameon=False)
    ax.set_title('Previous state strongly predicts the next state')
    ax=axes[1]
    for name,label,color in zip(ORDER,NAMES,COLORS):
        vals=[100*old[name]['metrics'][f'recovery_age{a}'] for a in ('1','2_5','6_10','11_plus')]
        ax.plot(range(4),vals,'o-',color=color,label=label,linewidth=2)
    ax.set_xticks(range(4),['1','2–5','6–10','11+']);ax.set_ylim(0,60)
    ax.set_xlabel('Consecutive unmatched frames so far')
    style(ax,'Next-frame recovery to a match (%)')
    ax.set_title('Persistent episodes recover less often in the pool')
    ax.legend(frameon=False)
    fig.suptitle('Historical labels • Descriptive pooled statistics, not isolated causal effects',fontsize=14)
    fig.tight_layout(rect=(0,0,1,.94))
    save(fig,assets/'03_temporal_dependence.png')

    # 4. Full-data spatial distributions for old and current association rules.
    fig,axes=plt.subplots(1,2,figsize=(12.5,5.6))
    for ax,col,ticks,xlabel in zip(axes,['range_m','bearing_deg'],
                                 [['0–20','20–40','40–60','60+'],['0–5','5–15','15–30','30–90']],
                                 ['Range (m), within the analysis ROI','Absolute bearing (degrees)']):
        for name,label,color in zip(ORDER,NAMES,COLORS):
            before=[100*b['rate'] for b in old[name]['bins'][col]]
            after=[b['unmatched_percent'] for b in derived[name]['current_spatial_bins'][col]]
            ax.plot(range(4),before,'--',color=color,alpha=.55,linewidth=1.6)
            ax.plot(range(4),after,'o-',color=color,label=label,linewidth=2)
        n=[row['n'] for row in old['asf']['bins'][col]]
        ax.set_xticks(range(4),[f'{tick}\nn={num:,}' for tick,num in zip(ticks,n)])
        ax.set_xlabel(xlabel);ax.set_ylim(0,52);style(ax,'Unmatched object-frames (%)')
    axes[0].set_title('The range pattern is not simply increasing')
    axes[1].set_title('Sideward targets have more unmatched observations')
    handles=[Line2D([0],[0],color=c,marker='o',label=n) for n,c in zip(NAMES,COLORS)]
    handles += [Line2D([0],[0],color='#444',label='Current association'),Line2D([0],[0],color='#777',linestyle='--',label='Historical same-class rule')]
    fig.legend(handles=handles,loc='lower center',ncol=5,frameon=False)
    fig.suptitle('All 58 recordings • Same object-frame populations before and after revision',fontsize=14)
    fig.tight_layout(rect=(0,.09,1,.94))
    save(fig,assets/'04_spatial_distribution.png')

    # Class-sensitive matching disproportionately changes the apparent class pattern.
    fig,axes=plt.subplots(1,3,figsize=(12.8,4.7),sharey=True)
    for ax,name,label,color in zip(axes,ORDER,NAMES,COLORS):
        historic={b['bin']:100*b['rate'] for b in old[name]['bins']['class_name']}
        revised={b['reference_class']:b['unmatched_percent'] for b in derived[name]['current_reference_class']}
        xx=np.arange(2)
        for offset,values,series,shade in [(-.18,historic,'Historical','#a7b2bd'),(.18,revised,'Current',color)]:
            bars=ax.bar(xx+offset,[values[c] for c in ('Sedan','BusOrTruck')],.34,color=shade,label=series)
            ax.bar_label(bars,labels=[f'{values[c]:.1f}' for c in ('Sedan','BusOrTruck')],padding=4,fontsize=10)
        ax.set_xticks(xx,['Sedan','Bus / truck']);ax.set_ylim(0,39)
        ax.set_title(label);style(ax)
    axes[0].set_ylabel('Unmatched object-frames (%)')
    axes[0].legend(frameon=False,loc='upper left')
    fig.suptitle('A higher bus / truck rate does not persist across definitions',fontsize=14)
    fig.text(.5,.015,'Current = class-agnostic geometry plus conservative track recovery; reference class defines each group.',ha='center',fontsize=10)
    fig.tight_layout(rect=(0,.06,1,.93))
    save(fig,assets/'07_reference_class_distribution.png')

    # 5. Current three-way labels, without treating unresolved rows as FN.
    fig,ax=plt.subplots(figsize=(11.5,4.6))
    states=[('Accepted association','#378269'),('No exported boxes in frame','#cd8a3c'),('Unresolved association','#a8b1bd')]
    left=np.zeros(3)
    for j,(label,color) in enumerate(states):
        vals=[]
        for n in ORDER:
            cc=current[n]['status_counts']
            count=(cc.get('geometric_match',0)+cc.get('temporal_supported_match',0)) if j==0 else cc.get('no_exported_boxes' if j==1 else 'unresolved_association',0)
            vals.append(100*count/current[n]['rows'])
        vals=np.asarray(vals)
        ax.barh(x,vals,left=left,height=.55,label=label,color=color)
        for i,z in enumerate(vals):
            if j==1: ax.annotate(f'{z:.2f}%',(left[i]+z/2,i),xytext=(0,24),textcoords='offset points',ha='center',va='bottom',fontsize=9,arrowprops={'arrowstyle':'-','color':'#777'})
            else: ax.text(left[i]+z/2,i,f'{z:.2f}%',ha='center',va='center',color='white' if j==0 else '#1a2330',fontsize=11)
        left+=vals
    ax.set_yticks(x,NAMES);ax.invert_yaxis();ax.set_xlim(0,100)
    ax.set_xlabel('Share of the same 75,716 reference object-frames (%)')
    ax.set_title('Current treatment preserves uncertainty about object identity')
    ax.spines[['top','right']].set_visible(False)
    ax.legend(loc='upper center',bbox_to_anchor=(.5,-.18),ncol=3,frameon=False)
    fig.tight_layout()
    save(fig,assets/'05_current_labels.png')

    source_examples=ROOT/'docs/calibration/kradar_identity_audit_20261204'
    shutil.copyfile(source_examples/'recovered_examples.png',assets/'06_recovered_examples.png')
    for name in ('protocol.json','verification.json','examples.json','summary.json'):
        shutil.copyfile(source_examples/name,assets/('identity_'+name))
    shutil.copyfile(historical,assets/'historical_observed_summary.json')
    k.dump(assets/'report_data.json',dict(date='2026-12-04',population='All 58 recordings; 75716 object-frames per detector',
                                       historical_label_definition='same-class BEV IoU >= 0.5',
                                       current_rate_definition='unassigned after class-agnostic geometry and conservative track recovery; not pure FN',
                                       derived=derived,checks=checks))
    hashes={**input_hashes,**file_hashes}
    assert all(k.sha256(ROOT/path)==digest for path,digest in hashes.items())
    k.dump(assets/'source_hashes.json',hashes)
    print(f'Created seven figures and verified aggregate data in {assets}')


if __name__=='__main__':
    main()
