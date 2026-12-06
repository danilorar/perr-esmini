"""Standalone scientific heatmap of the seven-group pilot collision fractions."""
import argparse
import csv
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('batch',type=Path)
    args=parser.parse_args()
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    with (args.batch/'scenario_summary.csv').open() as stream:
        rows=list(csv.DictReader(stream))
    scenarios=list(dict.fromkeys(r['scenario'] for r in rows))
    fig,axes=plt.subplots(1,2,figsize=(12,8),sharey=True,layout='constrained')
    for ax,controller,title in zip(axes,['hidrive','native_aeb'],['HiDrive','Native AEB']):
        index={(r['scenario'],r['group']):float(r['collision_fraction']) for r in rows if r['controller']==controller}
        values=np.array([[index[(s,g)] for g in 'RABCDEF'] for s in scenarios])
        im=ax.imshow(values,cmap='Blues',vmin=0,vmax=1,aspect='auto')
        ax.set_title(title)
        labels=[]
        for group in 'RABCDEF':
            counts={int(r['runs']) for r in rows if r['controller']==controller and r['group']==group}
            if len(counts)!=1:
                raise ValueError(f'Unequal repetitions in {controller}/{group}; annotate each cell instead')
            labels.append(f'{group}\n(n={counts.pop()})')
        ax.set_xticks(range(7),labels)
        ax.set_yticks(range(len(scenarios)),[s.rsplit('_',1)[-1]+(' (cyclist)' if 'cyclist' in s else '') for s in scenarios])
        ax.set_xlabel('FN condition')
        for (i,j),v in np.ndenumerate(values):
            ax.text(j,i,f'{100*v:.0f}%',ha='center',va='center',fontsize=9,color='white' if v>.6 else 'black')
    fig.colorbar(im,ax=axes,label='Collision fraction',shrink=.8)
    fig.suptitle(f'Assumed-error sensitivity: {len(scenarios)} selected TASC scenarios\n'
                'R: zero FN; A: fixed IID; B: fixed Markov; C: spatial IID\n'
                'D: spatial p, fixed T; E: spatial p and T; F: fixed p, spatial T',fontsize=11)
    destination=args.batch/'collision_heatmap.png'
    fig.savefig(destination,dpi=180)
    print(destination)


if __name__=='__main__': main()
