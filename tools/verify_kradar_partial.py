#!/usr/bin/env python3
"""Independently recount the fitted likelihood with explicit 2x2 matrices."""
import argparse
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import numpy as np
import pandas as pd
from pipeline.calibration import kradar as k
from pipeline.calibration import partial as h


def sigmoid(x):
    return 1/(1+math.exp(-x)) if x>=0 else math.exp(x)/(1+math.exp(x))


def matrix_logprob(data,fit):
    s=fit['parameters'];c=fit['observation_coefficients']
    logp=[];alpha=np.array([1.,0.])
    for i,row in enumerate(data['frame'].itertuples(index=False)):
        dr=max(0.,row.range_m-20.);da=max(0.,abs(row.bearing_deg)-5.)
        p=min(.5,s['base_miss_rate']+s['range_slope_per_m']*dr+s['angle_slope_per_deg']*da)
        q=(.1/s['miss_mean_s'])*math.exp(-s['recovery_range_decay_per_m']*dr-s['recovery_angle_decay_per_deg']*da)
        enter=p*q/(1-p)
        transition=np.array([[1-enter,enter],[q,1-q]])
        prior=np.array([1-p,p]) if row.initial else alpha@transition
        x=np.array([1.]) if fit['emission']=='constant' else np.array([1.,dr/50.,da/30.,math.log(row.reference_count)])
        sd=sigmoid(float(x@np.array(c['detected'])));sm=sigmoid(float(x@np.array(c['missed'])))
        emission=np.array([sd,0.]) if row.observation==0 else np.array([0.,sm]) if row.observation==1 else np.array([1-sd,1-sm])
        joint=prior*emission;normalizer=float(joint.sum());alpha=joint/normalizer
        logp.append(math.log(normalizer))
    return np.array(logp)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();out=args.output.resolve()
    results=json.loads((out/'results.json').read_text())
    verification={}
    for detector,result in results['detectors'].items():
        selected=result['candidates'][result['selected']]
        labels=pd.read_parquet(ROOT/f'output/kradar_identity_audit_20261204/{detector}_identity_labels.parquet')
        maximum=0.
        for split in ('train','validation','test'):
            data=h.prepare(labels,split)
            direct=matrix_logprob(data,selected)
            compiled=h.evaluate(selected['theta'],selected['state_model'],selected['emission'],data,details=True)
            maximum=max(maximum,float(np.max(np.abs(direct-compiled['logprob']))))
        if maximum>1e-10:raise AssertionError('Independent likelihood mismatch')
        params=json.loads((out/f'{detector}_parameters.json').read_text())
        assert params==selected['parameters']
        boot=json.loads((out/f'{detector}_bootstrap.json').read_text())
        assert len(boot)==result['bootstrap']['requested']
        assert sum(b['optimizer_success'] for b in boot)==result['bootstrap']['successful']
        with np.load(out/f'{detector}_test_simulations.npz') as replay:
            latent=replay['latent'];obs=replay['observed_simulations'];original=replay['observations']
            assert latent.shape==obs.shape
            assert not np.any((obs==0)&latent)
            assert not np.any((obs==1)&~latent)
            inferred=replay['posterior_inferred_not_labels']
            np.testing.assert_array_equal(inferred[original==0],0.)
            np.testing.assert_array_equal(inferred[original==1],1.)
        verification[detector]=dict(matrix_likelihood_max_log_difference=maximum,
                                    runtime_profile_equals_fit=True,bootstrap_count_checked=True,
                                    simulation_observation_consistency=True,known_anchors_preserved=True)
    hashes=json.loads((out/'input_code_hashes.json').read_text())
    unchanged=all(k.sha256(ROOT/p)==digest for p,digest in hashes.items())
    assert unchanged
    verification['raw_inputs_labels_and_fitting_sources_unchanged']=unchanged
    k.dump(out/'verification.json',verification)
    print(json.dumps(verification,indent=2))


if __name__=='__main__':main()
