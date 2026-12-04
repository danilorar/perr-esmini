#!/usr/bin/env python3
"""Fit the existing detection generator with informative association uncertainty."""
import argparse
from concurrent.futures import ProcessPoolExecutor,as_completed
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

import numpy as np
import pandas as pd

from pipeline.calibration import kradar as k
from pipeline.calibration import partial as h
from pipeline.calibration import validate_spatial as v

INPUT=ROOT/'output/kradar_identity_audit_20261204'
DETECTORS=('asf','pvrcnn','l4dr')


def get_data(detector,split):
    return h.prepare(pd.read_parquet(INPUT/f'{detector}_identity_labels.parquet'),split)


def fit_job(job):
    detector,state,emission=job
    fit=h.estimate(get_data(detector,'train'),state,emission)
    if not fit['optimizer_success']:
        raise RuntimeError(f'Fit failed: {job}: {fit["optimizer_message"]}')
    fit['validation']=h.scores(get_data(detector,'validation'),fit)[0]
    return detector,f'{state}_{emission}',fit


def bootstrap_job(job):
    detector,fitted,index=job
    data=get_data(detector,'train')
    names=sorted(data['frame'].recording_id.unique())
    codes=data['frame'].recording_id.map({name:i for i,name in enumerate(names)}).to_numpy()
    counts=np.random.default_rng(20261204+index).multinomial(len(names),np.full(len(names),1/len(names)))
    fit=h.estimate(data,fitted['state_model'],fitted['emission'],counts[codes],start=fitted['theta'],multi=False)
    return detector,dict(replicate=index,optimizer_success=fit['optimizer_success'],
                         train_nll=fit['train_nll'],theta=fit['theta'],**fit['parameters'])


def validation_job(job):
    detector,fitted,seeds,output=job
    data=get_data(detector,'test');frame=data['frame'];settings=fitted['parameters']
    score,details=h.scores(data,fitted)
    initial=data['initial'].astype(bool);obs=data['observation']
    ids=sorted(set(zip(frame.recording_id,frame.track_id)))
    mapping={key:i+1 for i,key in enumerate(ids)}
    target_ids=np.array([mapping[key] for key in zip(frame.recording_id,frame.track_id)])
    ranges,angles,frames=(frame[col].to_numpy() for col in ('range_m','bearing_deg','frame_idx'))
    p,enter,recover=v.theory(settings,ranges,angles)
    exact=v.marginal(p,enter,recover,initial)
    assert np.max(np.abs(exact-details['free']))<1e-12
    states=[];emissions=[];stats=[]
    max_error=0.
    for seed in range(seeds):
        if seed==0:
            latent,conditional,reset=v.plugin_rollout(settings,seed,ranges,angles,frames,target_ids,True)
            expected=np.where(initial,p,np.where(np.r_[False,latent[:-1]],1-recover,enter))
            max_error=float(np.max(np.abs(conditional-expected)))
            assert max_error<1e-12 and np.array_equal(reset,initial)
        else: latent=v.plugin_rollout(settings,seed,ranges,angles,frames,target_ids)
        uniform=np.random.default_rng(81204+seed).random(len(obs))
        resolved=uniform<np.where(latent,details['resolve_missed'],details['resolve_detected'])
        emitted=np.where(resolved,latent.astype(np.int8),2)
        states.append(latent);emissions.append(emitted)
        stats.append(v.metrics(v.summarize(emitted!=0,initial)))
    states=np.asarray(states);emissions=np.asarray(emissions)
    observed_unassigned=v.metrics(v.summarize(obs!=0,initial))
    posterior=h.smooth(data,details)
    np.savez_compressed(Path(output)/f'{detector}_test_simulations.npz',latent=states,observed_simulations=emissions,
                        observations=obs,initial=initial,expected_latent=exact,
                        posterior_inferred_not_labels=posterior,reference_row=frame.reference_row.to_numpy())
    actual=np.array([(emissions==i).mean(axis=1) for i in range(3)]).T
    duration={key:dict(observed_unassigned=observed_unassigned[key],
                       simulated_mean=float(np.nanmean([s[key] for s in stats])),
                       seed_95=np.nanquantile([s[key] for s in stats],[.025,.975]).tolist())
              for key in ('complete_mean_s','complete_single_fraction','known_onset_ge_0.5s','known_onset_ge_1s','known_onset_ge_2s')}
    records=sorted(frame.recording_id.unique())
    sums=np.array([[int(frame.recording_id.eq(rec).sum()),*np.bincount(obs[frame.recording_id.eq(rec)],minlength=3),
                    *details['free_observation'][frame.recording_id.eq(rec)].sum(axis=0)] for rec in records])
    weights=np.random.default_rng(20261204).multinomial(len(records),np.full(len(records),1/len(records)),size=2000)
    boot=weights@sums;diff=(boot[:,4:7]-boot[:,1:4])/boot[:,:1]
    return detector,dict(test=score,plugin_formula_max_difference=max_error,
                         plugin_latent_miss_fraction=float(states.mean()),plugin_exact_latent_miss_fraction=float(exact.mean()),
                         plugin_seed_mean_consistency=v.consistency(states.mean(axis=1)-exact.mean(),family_tests=3),
                         simulated_observed_fractions=actual.mean(axis=0).tolist(),
                         emission_seed_95=np.quantile(actual,[.025,.975],axis=0).tolist(),
                         observed_frequency_difference_recording_95=np.quantile(diff,[.025,.975],axis=0).tolist(),
                         unassigned_episode_diagnostics=duration,
                         unknown_posterior_quantiles=np.quantile(posterior[obs==2],[0,.25,.5,.75,1]).tolist(),
                         posterior_not_ground_truth=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--bootstrap',type=int,default=100)
    p.add_argument('--seeds',type=int,default=100)
    p.add_argument('--workers',type=int,default=3)
    args=p.parse_args()
    if min(args.bootstrap,args.seeds,args.workers)<1:raise ValueError('Positive counts required')
    start=time.monotonic();out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
    hashes=json.loads((INPUT/'input_and_code_hashes.json').read_text())
    for path,digest in hashes.items():
        if k.sha256(ROOT/path)!=digest:raise RuntimeError(f'Audited source changed: {path}')
    for path in ['pipeline/calibration/partial.py','pipeline/calibration/partial_forward.c',
                 'pipeline/calibration/fit.py','pipeline/calibration/validate_spatial.py',
                 'pipeline/errors/detection_spatial_v1.py','pipeline/errors/frames.py','tools/fit_kradar_partial.py']:
        hashes[path]=k.sha256(ROOT/path)
    for name in DETECTORS:
        path=INPUT/f'{name}_identity_labels.parquet';hashes[str(path.relative_to(ROOT))]=k.sha256(path)
    k.dump(out/'input_code_hashes.json',hashes)
    k.dump(out/'protocol.json',dict(date='2026-12-04',method='two-state Markov with informative three-way observation model',
        label_order=['associated_D','no_export_M','unresolved_U'],state_model='existing spatial generator, unchanged',
        fit_scope='offline reference profiles conditional on association and observation assumptions',
        unknown_handling='marginalize both states; retain all frames; no hard imputation or complete-case deletion',
        emissions={'D':[ 's_D(x)',0,'1-s_D(x)'],'M':[0,'s_M(x)','1-s_M(x)']},
        emission_models={'constant':['intercept'],'context':['intercept','range_excess/50','bearing_excess/30','log_reference_count']},
        state_hinges={'range_m':20,'absolute_bearing_deg':5},period_s=.1,split='original recording split: 35 train / 11 validation / 12 test',
        test_status='retrospective held-out recordings previously inspected; not a new blind test',
        selection='minimum validation three-way forward NLL, all four predeclared state/emission specifications',
        specifications=h.SPECS,bootstrap_recordings=args.bootstrap,simulation_seeds=args.seeds,
        limitations=['Accepted associations treated as correct anchors; remaining identity error unmodelled.',
                     'Conditional independent emissions are a working approximation; no-export labels share frame-level causes.',
                     'Recovery association uses future anchors and is not an independent noisy annotation process.',
                     'Observation-model sensitivity and parameter bootstrap do not remove structural uncertainty.',
                     'Not measured sensor risk; no controller runs or runtime/default changes.'],
        sources=['https://arxiv.org/abs/2109.02770','https://www.cs.cmu.edu/~tom/10601_sp09/lectures/Rabiner_HMM_tutorial.pdf']))
    h.library()
    results={name:dict(candidates={}) for name in DETECTORS}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        jobs=[(name,*spec) for name in DETECTORS for spec in h.SPECS]
        for future in as_completed([pool.submit(fit_job,job) for job in jobs]):
            name,key,fit=future.result();results[name]['candidates'][key]=fit
            k.dump(out/f'{name}_{key}.json',fit)
            print(f'{name} {key}: validation NLL={fit["validation"]["forward_nll"]:.6f}',flush=True)
    for name in DETECTORS:
        result=results[name]
        selected=min(result['candidates'],key=lambda key:result['candidates'][key]['validation']['forward_nll'])
        spatial=min((key for key in result['candidates'] if key.startswith('spatial')),key=lambda key:result['candidates'][key]['validation']['forward_nll'])
        result['selected']=selected;result['best_spatial']=spatial
        k.dump(out/f'{name}_parameters.json',result['candidates'][selected]['parameters'])
        print(f'{name}: selected {selected}',flush=True)
        for key,fit in result['candidates'].items():
            fit['test']=h.scores(get_data(name,'test'),fit)[0]
    k.dump(out/'fits.json',results)
    rows={name:[] for name in DETECTORS}
    checkpoints=out/'bootstrap_replicates';checkpoints.mkdir()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        jobs=[(name,results[name]['candidates'][results[name]['selected']],i) for name in DETECTORS for i in range(args.bootstrap)]
        for j,future in enumerate(as_completed([pool.submit(bootstrap_job,job) for job in jobs]),1):
            name,row=future.result();rows[name].append(row)
            k.dump(checkpoints/f'{name}_{row["replicate"]:03d}.json',row)
            if j%20==0:print(f'Bootstrap {j}/{len(jobs)}',flush=True)
    for name in DETECTORS:
        frame=pd.DataFrame(rows[name]).sort_values('replicate')
        frame.to_json(out/f'{name}_bootstrap.json',orient='records',indent=2)
        good=frame[frame.optimizer_success]
        if len(good)<.9*args.bootstrap:raise RuntimeError(f'Too many failed bootstrap fits: {name}')
        params=results[name]['candidates'][results[name]['selected']]['parameters']
        results[name]['bootstrap']=dict(successful=len(good),requested=args.bootstrap,
            intervals_95={key:good[key].quantile([.025,.975]).tolist() for key in params})
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        jobs=[(name,results[name]['candidates'][results[name]['selected']],args.seeds,str(out)) for name in DETECTORS]
        for future in as_completed([pool.submit(validation_job,job) for job in jobs]):
            name,result=future.result();results[name]['validation']=result
            print(f'{name}: plugin replay and observed-sequence checks complete',flush=True)
    unchanged=all(k.sha256(ROOT/path)==digest for path,digest in hashes.items())
    if not unchanged:raise RuntimeError('Source/input changed during fit')
    k.dump(out/'results.json',dict(detectors=results,inputs_and_code_unchanged=unchanged,elapsed_s=time.monotonic()-start))
    print(f'Completed in {time.monotonic()-start:.1f} s',flush=True)


if __name__=='__main__':main()
