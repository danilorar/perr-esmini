/* Two-state forward likelihood and forward sensitivities. Own calibration code;
 * no controller/simulator sources, runtime hooks, or filtering of observations. */
#include <math.h>
#include <stddef.h>

int partial_forward(int n, int k, const double *p, const double *q,
                    const double *sd, const double *sm,
                    const double *dp, const double *dq,
                    const double *dsd, const double *dsm,
                    const signed char *obs, const signed char *initial,
                    const double *weights, double *loss, double *gradient,
                    double *prior, double *posterior, double *logprob) {
    if (k > 32 || k < 1 || n < 1 || !initial[0]) return 1;
    double previous_d = 1., previous_m = 0.,
           derivative_d[32] = {0.}, derivative_m[32] = {0.}, total = 0.;
    *loss = 0.;
    for (int j=0; j<k; ++j) gradient[j] = 0.;
    for (int i=0; i<n; ++i) {
        const size_t base = (size_t)i*k;
        const double a = p[i]*q[i]/(1.-p[i]);
        /* Keep both masses: 1 - m loses a rare recovery when m rounds to 1. */
        const double m = initial[i] ? p[i] : a*previous_d+(1.-q[i])*previous_m;
        const double d = initial[i] ? 1.-p[i] : (1.-a)*previous_d+q[i]*previous_m;
        double dm[32], dd[32];
        for (int j=0; j<k; ++j) {
            const double da = dp[base+j]*q[i]/((1.-p[i])*(1.-p[i]))
                            + dq[base+j]*p[i]/(1.-p[i]);
            dm[j] = initial[i] ? dp[base+j] : a*derivative_d[j]+(1.-q[i])*derivative_m[j]
                                                     +da*previous_d-dq[base+j]*previous_m;
            dd[j] = initial[i] ? -dp[base+j] : (1.-a)*derivative_d[j]+q[i]*derivative_m[j]
                                                     -da*previous_d+dq[base+j]*previous_m;
        }
        double probability, next_d, next_m;
        if (obs[i] == 0) {
            probability = d*sd[i]; next_d = 1.; next_m = 0.;
        } else if (obs[i] == 1) {
            probability = m*sm[i]; next_d = 0.; next_m = 1.;
        } else if (obs[i] == 2) {
            probability = d*(1.-sd[i])+m*(1.-sm[i]);
            next_d = d*(1.-sd[i])/probability;
            next_m = m*(1.-sm[i])/probability;
        } else return 2;
        if (!isfinite(probability) || probability <= 0.) return 3;
        for (int j=0; j<k; ++j) {
            double de;
            if (obs[i] == 0) de = dd[j]*sd[i]+d*dsd[base+j];
            else if (obs[i] == 1) de = dm[j]*sm[i]+m*dsm[base+j];
            else de = dd[j]*(1.-sd[i])+dm[j]*(1.-sm[i])-d*dsd[base+j]-m*dsm[base+j];
            gradient[j] -= weights[i]*de/probability;
            derivative_m[j] = obs[i] == 2
                ? (dm[j]*(1.-sm[i])-m*dsm[base+j]-next_m*de)/probability : 0.;
            derivative_d[j] = obs[i] == 2
                ? (dd[j]*(1.-sd[i])-d*dsd[base+j]-next_d*de)/probability : 0.;
        }
        prior[i] = m; posterior[i] = next_m; logprob[i] = log(probability);
        *loss -= weights[i]*logprob[i]; total += weights[i];
        previous_d = next_d; previous_m = next_m;
    }
    if (total <= 0.) return 4;
    *loss /= total;
    for (int j=0; j<k; ++j) gradient[j] /= total;
    return 0;
}
