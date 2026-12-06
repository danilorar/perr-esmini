"""Offline fitting with observed D/M anchors and unresolved associations.

The runtime remains the existing spatial two-state Markov generator. This fit
marginalizes unresolved states and models state-dependent resolution explicitly.
It is a working observation model, not proof of true identity or calibrated risk.
"""
import ctypes
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import tempfile

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, logit

from . import fit as legacy

_FORWARD = None
STATUS = {'geometric_match': 0, 'temporal_supported_match': 0,
          'no_exported_boxes': 1, 'unresolved_association': 2}
SPECS = (('fixed_markov','constant'), ('spatial_markov','constant'),
         ('fixed_markov','context'), ('spatial_markov','context'))


def library():
    global _FORWARD
    if _FORWARD is not None:
        return _FORWARD
    source = Path(__file__).with_name('partial_forward.c')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()[:20]
    target = Path(tempfile.gettempdir())/f'tme180-partial-{digest}.dylib'
    if not target.exists():
        tmp = target.with_name(target.name+f'.{os.getpid()}.tmp')
        mode = '-dynamiclib' if platform.system() == 'Darwin' else '-shared'
        subprocess.run(['cc','-O3','-std=c99',mode,'-fPIC',str(source),'-o',str(tmp)],
                       check=True, capture_output=True, text=True)
        os.replace(tmp,target)
    fun = ctypes.CDLL(str(target)).partial_forward
    double = np.ctypeslib.ndpointer(dtype=np.float64,flags='C_CONTIGUOUS')
    byte = np.ctypeslib.ndpointer(dtype=np.int8,flags='C_CONTIGUOUS')
    fun.argtypes = [ctypes.c_int,ctypes.c_int]+[double]*8+[byte,byte]+[double]*6
    fun.restype = ctypes.c_int
    _FORWARD = fun
    return fun


def prepare(labels, split=None):
    """Keep every eligible frame, including unknowns; reset only at true gaps."""
    d=labels.copy()
    d['reference_count'] = d.groupby(['recording_id','frame_idx']).reference_row.transform('size')
    d=d[d.eligible & (True if split is None else d.split.eq(split))].copy()
    d=d.sort_values(['recording_id','track_id','frame_idx']).reset_index(drop=True)
    same=(d.recording_id.eq(d.recording_id.shift()) & d.track_id.eq(d.track_id.shift())
          & d.frame_idx.eq(d.frame_idx.shift()+1))
    d['initial']=~same
    d['observation']=d.association_status.map(STATUS)
    if d.observation.isna().any() or d.empty:
        raise ValueError('Nonempty, recognized three-way labels required')
    x=legacy.features(d)
    z=np.column_stack([np.ones(len(d)),x,np.log(d.reference_count.to_numpy(float))])
    return dict(frame=d, x=x, z=z, observation=d.observation.to_numpy(np.int8),
                initial=d.initial.to_numpy(np.int8))


def arrays(theta, state_model, emission, data):
    x=data['x']; n=len(x); dim=len(theta)
    ns=6 if state_model=='spatial_markov' else 2
    design=data['z'] if emission=='context' else np.ones((n,1))
    p,q=legacy.components(theta[:ns],state_model,x)
    dp,dq=np.zeros((n,dim)),np.zeros((n,dim))
    dp[:,0]=1.
    if ns==6:
        dp[:,1:3]=x;dp[p>=.5]=0.
        dq[:,3]=q/theta[3];dq[:,4:6]=-q[:,None]*x
    else: dq[:,1]=1.
    m=design.shape[1]
    sd_raw=expit(design @ theta[ns:ns+m]);sm_raw=expit(design @ theta[ns+m:])
    sd=np.clip(sd_raw,1e-12,1-1e-12);sm=np.clip(sm_raw,1e-12,1-1e-12)
    dsd,dsm=np.zeros((n,dim)),np.zeros((n,dim))
    dsd[:,ns:ns+m]=((sd*(1-sd))*(sd==sd_raw))[:,None]*design
    dsm[:,ns+m:]=((sm*(1-sm))*(sm==sm_raw))[:,None]*design
    return [np.ascontiguousarray(v,dtype=float) for v in (p,q,sd,sm,dp,dq,dsd,dsm)]


def evaluate(theta,state_model,emission,data,weights=None,details=False):
    theta=np.asarray(theta,float)
    a=arrays(theta,state_model,emission,data)
    n=len(data['x']); dim=len(theta)
    weights=np.ones(n) if weights is None else np.ascontiguousarray(weights,dtype=float)
    loss=np.zeros(1);grad=np.zeros(dim)
    prior=np.empty(n);posterior=np.empty(n);logprob=np.empty(n)
    result=library()(n,dim,*a,data['observation'],data['initial'],weights,
                     loss,grad,prior,posterior,logprob)
    if result:
        if result==3 and not details:
            # An impossible/numerically underflowed trial has infinite loss.
            # The line search must reject it; it is not a successful fit.
            return float('inf'),np.zeros(dim)
        raise FloatingPointError(f'Forward recursion failed with code {result}')
    if details:
        return dict(nll=float(loss[0]),prior=prior,posterior=posterior,logprob=logprob,
                    p=a[0],recover=a[1],resolve_detected=a[2],resolve_missed=a[3])
    return float(loss[0]),grad


def parameter_bounds(state_model,emission):
    b=[(1e-6,.5),(0.,None),(0.,None),(.005,.999999),(0.,None),(0.,None)] if state_model=='spatial_markov' else [(1e-6,.5),(.005,.999999)]
    return b+[(-12.,12.)]*(8 if emission=='context' else 2)


def estimate(data,state_model='spatial_markov',emission='context',weights=None,start=None,multi=True):
    if weights is not None:
        weights=np.asarray(weights,float)
        if np.any(weights<0) or not np.any(weights>0):
            raise ValueError('Nonnegative, nonzero sequence weights required')
        if np.any((weights[1:]!=weights[:-1]) & ~data['initial'][1:].astype(bool)):
            raise ValueError('Bootstrap weights must be constant within a sequence')
        keep=weights>0
        data={key:value[keep] for key,value in data.items() if key!='frame'}
        weights=weights[keep]
    bounds=parameter_bounds(state_model,emission)
    ns=6 if state_model=='spatial_markov' else 2
    obs=data['observation'];seen=float(np.mean(obs==0));absent=float(np.mean(obs==1))
    unknown=float(np.mean(obs==2));p0=np.clip(absent+.5*unknown,.01,.4)
    m=4 if emission=='context' else 1
    starts=[]
    for pp,qq in ([(p0,.2),(.05,.6),(.25,.08),(.12,.4)] if multi else [(p0,.2)]):
        gen=[pp,0.,0.,qq,0.,0.] if ns==6 else [pp,qq]
        obspar=np.zeros(2*m)
        obspar[0]=logit(np.clip(seen/(1-pp),.05,.99))
        obspar[m]=logit(np.clip(absent/pp,.01,.95))
        starts.append(np.r_[gen,obspar])
    if start is not None: starts.insert(0,np.asarray(start,float))
    results=[]
    for initial in starts:
        res=minimize(evaluate,initial,args=(state_model,emission,data,weights),jac=True,
                     method='L-BFGS-B',bounds=bounds,
                     options=dict(maxiter=700,ftol=1e-11,gtol=2e-6,maxls=40))
        results.append(res)
    good=[r for r in results if r.success and np.isfinite(r.fun)]
    best=min(good or results,key=lambda r:r.fun)
    params=legacy.parameters(best.x[:ns],state_model)
    if ns==2:
        params=dict(base_miss_rate=params['miss_rate'],range_start_m=20.,angle_start_deg=5.,
                    range_slope_per_m=0.,angle_slope_per_deg=0.,miss_mean_s=params['miss_mean_s'],
                    recovery_range_decay_per_m=0.,recovery_angle_decay_per_deg=0.,sensor_period_s=.1)
    return dict(state_model=state_model,emission=emission,theta=best.x.tolist(),
                parameters=params,train_nll=float(best.fun),optimizer_success=bool(best.success),
                optimizer_message=str(best.message),iterations=int(best.nit),
                starts=[dict(success=bool(r.success),nll=float(r.fun),iterations=int(r.nit)) for r in results],
                observation_coefficients=dict(features=['intercept','range_excess/50','bearing_excess/30','log_reference_count'] if m==4 else ['intercept'],
                                              detected=best.x[ns:ns+m].tolist(),missed=best.x[ns+m:].tolist()))


def scores(data,fitted):
    a=evaluate(fitted['theta'],fitted['state_model'],fitted['emission'],data,details=True)
    p,q=a['p'],a['recover'];enter=p*q/(1-p)
    free=np.empty(len(p))
    for i in range(len(p)):
        free[i]=p[i] if data['initial'][i] else enter[i]+(1-q[i]-enter[i])*free[i-1]
    def observations(m):
        prob=np.column_stack([(1-m)*a['resolve_detected'],m*a['resolve_missed']])
        return np.column_stack([prob,1-prob.sum(axis=1)])
    predicted=observations(a['prior']);marginal=observations(free)
    y=np.eye(3)[data['observation']]
    return dict(rows=len(p),recordings=int(data['frame'].recording_id.nunique()),
                observed_fractions=y.mean(axis=0).tolist(),free_observed_fractions=marginal.mean(axis=0).tolist(),
                forward_nll=a['nll'],three_way_brier=float(((predicted-y)**2).sum(axis=1).mean()),
                model_latent_free_miss_rate=float(free.mean()),
                capped_stationary_fraction=float((p>=.5-1e-10).mean())),dict(**a,free=free,free_observation=marginal)


def smooth(data,details):
    """Offline posterior using both sides of an unknown interval; never a new label."""
    filtered=details['posterior'];p=details['p'];q=details['recover']
    sd,sm=details['resolve_detected'],details['resolve_missed']
    result=filtered.copy();bd=bm=1.
    for i in range(len(filtered)-2,-1,-1):
        j=i+1
        if data['initial'][j]:
            bd=bm=1.
        else:
            o=data['observation'][j]
            ed=sd[j] if o==0 else (0. if o==1 else 1-sd[j])
            em=sm[j] if o==1 else (0. if o==0 else 1-sm[j])
            a=p[j]*q[j]/(1-p[j])
            nd=(1-a)*ed*bd+a*em*bm
            nm=q[j]*ed*bd+(1-q[j])*em*bm
            scale=max(nd,nm)
            bd,bm=nd/scale,nm/scale
        denominator=(1-filtered[i])*bd+filtered[i]*bm
        result[i]=filtered[i]*bm/denominator
    return result
