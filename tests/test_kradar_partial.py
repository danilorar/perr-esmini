"""Independent path enumeration, gradients and recovery under state-dependent ambiguity."""
import itertools
import unittest

import numpy as np
import pandas as pd
from scipy.special import expit,logit

from pipeline.calibration import partial as h


def data(obs,initial=None):
    n=len(obs)
    return dict(observation=np.array(obs,np.int8),
                initial=np.array([1]+[0]*(n-1) if initial is None else initial,np.int8),
                x=np.column_stack([np.linspace(0,1,n),np.linspace(.2,.8,n)]),
                z=np.column_stack([np.ones(n),np.linspace(0,1,n),np.linspace(.2,.8,n),np.linspace(0,1.5,n)]))


def enumerate_probability(d,theta,model,emission):
    p,q,sd,sm,*_=h.arrays(np.array(theta,float),model,emission,d)
    total=0.
    for states in itertools.product((0,1),repeat=len(p)):
        value=1.
        for i,s in enumerate(states):
            m=p[i] if d['initial'][i] else ((1-q[i]) if states[i-1] else p[i]*q[i]/(1-p[i]))
            value*=m if s else 1-m
            o=d['observation'][i]
            value*=((sd[i] if s==0 else 0.) if o==0 else
                    (sm[i] if s==1 else 0.) if o==1 else (1-sm[i] if s else 1-sd[i]))
        total+=value
    return total


class PartialTests(unittest.TestCase):
    def test_forward_matches_exhaustive_hidden_paths_and_reset(self):
        theta=[.18,.24,logit(.9),logit(.35)]
        for reset in ([1,0,0,0,0],[1,0,0,1,0]):
            d=data([0,2,2,1,0],reset)
            expected=-np.log(enumerate_probability(d,theta,'fixed_markov','constant'))/5
            actual,_=h.evaluate(theta,'fixed_markov','constant',d)
            self.assertAlmostEqual(actual,expected,places=12)

    def test_analytic_gradient_with_unknowns_covariates_and_cap(self):
        d=data([0,2,1,2,0,2,1],[1,0,0,0,1,0,0])
        for model,emission,theta in [
                ('fixed_markov','constant',[.2,.3,2.,-.8]),
                ('spatial_markov','constant',[.12,.15,.1,.3,.2,.3,2.,-.8]),
                ('spatial_markov','context',[.3,.4,.1,.3,.2,.3,2.,.1,-.2,.3,-.8,.2,-.1,-.3])]:
            theta=np.array(theta)
            _,analytic=h.evaluate(theta,model,emission,d)
            eps=1e-6
            numeric=np.array([(h.evaluate(theta+shift,model,emission,d)[0]-h.evaluate(theta-shift,model,emission,d)[0])/(2*eps) for shift in np.eye(len(theta))*eps])
            np.testing.assert_allclose(analytic,numeric,rtol=2e-5,atol=2e-7)

    def test_unknown_frames_do_not_reset_the_chain(self):
        theta=[.2,.2,2.,-.5]
        a,_=h.evaluate(theta,'fixed_markov','constant',data([1,2,2,1]))
        b,_=h.evaluate(theta,'fixed_markov','constant',data([1,2,2,1],[1,1,1,1]))
        self.assertGreater(abs(a-b),.05)

    def test_known_anchors_are_preserved_and_unknowns_remain_probabilistic(self):
        result=h.evaluate([.2,.3,2.,-.8],'fixed_markov','constant',data([0,2,1,2]),details=True)
        self.assertEqual(result['posterior'][0],0.)
        self.assertEqual(result['posterior'][2],1.)
        self.assertTrue(np.all((result['posterior'][[1,3]]>0)&(result['posterior'][[1,3]]<1)))

    def test_smoothing_matches_exhaustive_paths_including_future_anchor(self):
        d=data([0,2,2,1,0]);theta=[.2,.3,2.,-.8]
        details=h.evaluate(theta,'fixed_markov','constant',d,details=True)
        smoothed=h.smooth(d,details)
        p,q,sd,sm,*_=h.arrays(np.array(theta),'fixed_markov','constant',d)
        total=0.;mass=np.zeros(5)
        for states in itertools.product((0,1),repeat=5):
            value=1.
            for i,s in enumerate(states):
                m=p[i] if d['initial'][i] else (1-q[i] if states[i-1] else p[i]*q[i]/(1-p[i]))
                value*=m if s else 1-m
                o=d['observation'][i]
                value*=((sd[i] if not s else 0.) if o==0 else
                        (sm[i] if s else 0.) if o==1 else (1-sm[i] if s else 1-sd[i]))
            total+=value;mass+=value*np.array(states)
        np.testing.assert_allclose(smoothed,mass/total,atol=1e-12)
        self.assertGreater(smoothed[2],details['posterior'][2])

    def test_all_unknown_with_equal_resolution_has_no_state_information(self):
        loss,grad=h.evaluate([.2,.3,logit(.8),logit(.8)],'fixed_markov','constant',data([2]*6))
        self.assertAlmostEqual(loss,-np.log(.2),places=12)
        np.testing.assert_allclose(grad[:2],0.,atol=1e-12)

    def test_tiny_recovery_probability_does_not_cancel_to_zero(self):
        d=data([1,0,2,0])
        d['x'][:]=[1.,0.]
        theta=[.2,0.,0.,.3,100.,0.,2.,-.8]
        loss,grad=h.evaluate(theta,'spatial_markov','constant',d)
        self.assertTrue(np.isfinite(loss) and np.isfinite(grad).all())
        self.assertGreater(loss,20.)
        # Enumeration also needs separate D/M masses at rare transition boundaries.
        q=.3*np.exp(-100.)
        sd,sm=expit(2.),expit(-.8)
        direct=.2*sm*q*sd*((1-.2*q/.8)*(1-sd)*(1-.2*q/.8)*sd
                            +(.2*q/.8)*(1-sm)*q*sd)
        self.assertAlmostEqual(loss,-np.log(direct)/4,places=10)

    def test_recording_weight_equals_whole_sequence_replication(self):
        theta=[.2,.3,2.,-.8]
        a,_=h.evaluate(theta,'fixed_markov','constant',data([0,2,1,0,2],[1,0,0,1,0]),np.array([2,2,2,1,1.]))
        b,_=h.evaluate(theta,'fixed_markov','constant',data([0,2,1,0,2,1,0,2],[1,0,0,1,0,0,1,0]))
        self.assertAlmostEqual(a,b,places=12)

    def test_prepare_preserves_unknowns_and_breaks_only_actual_gaps(self):
        frame=pd.DataFrame(dict(reference_row=range(5),recording_id=['r']*5,track_id=['t']*5,
                                frame_idx=[0,1,2,4,5],eligible=[True]*5,split=['train']*5,
                                range_m=[30.]*5,bearing_deg=[10.]*5,
                                association_status=['geometric_match','unresolved_association','no_exported_boxes','geometric_match','temporal_supported_match']))
        result=h.prepare(frame)
        self.assertEqual(result['observation'].tolist(),[0,2,1,0,0])
        self.assertEqual(result['initial'].tolist(),[1,0,0,1,0])

    def test_synthetic_state_dependent_observation_parameter_recovery(self):
        rng=np.random.default_rng(42);n=45000
        p,q,sd,sm=.18,.25,.93,.35
        obs=np.empty(n,np.int8);initial=np.zeros(n,np.int8);initial[::500]=1
        state=0
        for i in range(n):
            chance=p if initial[i] else (1-q if state else p*q/(1-p))
            state=int(rng.random()<chance)
            obs[i]=state if rng.random()<(sm if state else sd) else 2
        fit=h.estimate(data(obs,initial),'fixed_markov','constant',multi=False)
        self.assertTrue(fit['optimizer_success'])
        t=fit['theta'];actual=[t[0],t[1],expit(t[2]),expit(t[3])]
        np.testing.assert_allclose(actual,[p,q,sd,sm],atol=.025,rtol=0.)


if __name__=='__main__':unittest.main()
