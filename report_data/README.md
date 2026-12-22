# Report data

Summary files cited in the report, copied from `output/` (which is not in Git) on 2026-12-22. They are simulation results: the error
values are assumed or fitted from K-Radar, and a forced blackout is a what-if, not crash risk on real roads. The scenarios are TASC
data. The run folders are not included; every number can be rebuilt with the analysis scripts in `output/` (named in each report).

## kpi_concentration/
Which tests crash, and does a perfect-sensor KPI tell them apart (HiDrive, L4DR, all errors, 20 seeds)?

| File | What it is |
|---|---|
| `report.md` | Results: crash concentration, rank correlations with 95% bootstrap CIs, high-crash vs never-crash tests |
| `numbers.json` | All numbers of the report |
| `per_test.csv` | One row per test: perfect-sensor KPIs (speeds, TTC, gap, brake range), crashes with the AEB forgetting / remembering |
| `crash_rate_vs_kpi.png` | Crash rate per test against the perfect-sensor KPIs |

## blackout_hypothesis/
Falsification map: one forced blackout of the car ahead over start time x length, 11 tests, AEB forgets.

| File | What it is |
|---|---|
| `prediction.md` | Hypothesis, model and rules, written before any run |
| `report.md` | Results: L* against closing speed, step 4 (Markov detection model over the map), follow-up checks |
| `numbers.json` | All numbers of the report |
| `lstar_vs_closing_speed.png` | Shortest blackout that causes a crash against closing speed, with the model |
| `crash_maps.png` | Crash map per test (start x length, 0.1-2 s) |
| `step4_predicted_vs_observed.png` | Crash rate predicted from the Markov model over the map against the detection-alone runs (seeds 0-19) |

## blackout_hypothesis/braking_check/

| File | What it is |
|---|---|
| `findings.md` | Each follow-up check with its rule (written before the runs) and result: braking-lead excess, more seeds, 5 s map, independent misses |
| `extended.json` | Map up to 5 s: run-by-run lookup of all 2,420 detection-alone runs, pooled predicted vs observed |
| `iid.json` | Independent-miss comparison: crashes of both models, prediction, ratio (one-sided 95% upper bound 0.12%) |
| `iid_per_test.csv` | Per test: miss rates (computed and from the logs) and crashes, Markov vs independent, predictions |
| `iid_vs_markov.png` | Crash rate per test, Markov vs independent misses |

Labels "post-hoc" or "chosen after seeing the results" in these files mark choices that were not written down in advance.
