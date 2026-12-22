# Experiments

Every grid in `experiments/` gets a row here. Results live in `output/grids/<name>/` (not in Git),
so this file is the shared record of what was run and what it showed.

## Protocol
1. **One question per grid.** Write the question and the decision rule here *before* running it.
2. **Error values are assumed.** Report results as sensitivity ("collisions start above X % range
   error"), never as measured sensor risk.
3. **Always include a reference:** a `no_error` group on the same scenarios, so every change is
   compared with the error-free controller.
4. **Paired comparisons.** Two variants run on the same scenarios and seeds are compared seed by seed
   (difference per seed, then mean and a bootstrap 95% CI), not as two separate averages.
5. **Report the seed count.** Rates from few seeds (e.g. 2 collisions in 50) are uncertain: give the
   count and a confidence interval, not only the percentage.
6. **Reproducibility check:** the same config and seed must give the same `summary.json` on the same
   machine. Windows and macOS may differ slightly; say which machine produced a number.
7. **Negative results are results.** "No effect up to X" goes in the table with one line of reason.

## Grid log

| Grid | Question | Runs | Date run | Machine | Main result | Verdict |
|---|---|---|---|---|---|---|
| `smoke` | Does the pipeline work end to end? | 6 | 2026-11-08 | Windows 11, `247f6cc` | 6/6 finish; only `gidas_1554431` without error crashes | Works; same numbers before and after a fresh setup from `main` |
| `size_bearing_smoke` | Does the physical-size plugin pass through neutrally and run with assumed distance/azimuth coefficients? | 9 | 2026-11-12 | Windows 11 x64 | 9 completed; neutral ego outputs equal all 3 references; 6 road-geometry warnings | Integration passed; coefficients uncalibrated |
| `size_bearing_bias` | A constant width error passed to the range like a camera that ranges from an assumed size (`range_coupling: width`): where do the TASC car-car cases start to crash? | 686 | 2026-11-17 | Windows 11, `c32dac3` | Safe cases (81) that crash at width factor 0.8 / 0.9 / 0.95 / 1.05 / 1.1 / 1.2: 0 / 0 / 0 / 2 / 4 / 34; median range error at braking start −3.0 / −1.5 / −0.75 / +0.75 / +1.5 / +3.0 m. The 2 at 1.05 are `1571693` and `1620061`, the same two that crash at OU bias +5%. The 17 cases that crash without error: 16, 16, 14 avoid it at 0.8, 0.9, 0.95; all 17 crash from 1.05, median relative impact +11, +16, +23 km/h | Same direction as `ou_bias`: reading too far eats the margin, too near is safe and brakes earlier (median −0.2 s at 0.9). Per percentage the size law is harsher than the OU bias (34 against 23 of 81 at 20%), as it gives about 20% more error at braking start (3.0 against 2.5 m); at 5% the same two cases crash. Sensitivity levels, not sensor values |
| `size_bearing_random` | Random correlated width error, passed to the range, flat or growing with distance: does the crash rate follow the spread as for OU, and does it matter where in distance the error is large? | 5978 | 2026-11-17 | Windows 11, `c32dac3` | Safe-case runs that crash, of 810, `flat` / `growing`: 5%: 13 / 13; 10%: 82 (8.2–12.4%) / 21 (1.7–3.9%); 20%: 74 (7.3–11.3%) / 106 (10.9–15.6%). Paired, crash only with `flat` / only with `growing`: 2 / 2 (p = 1), 64 / 3 (p < 1e-15), 27 / 59 (p = 7e-4). Cases that crash without error: 14–38% of runs avoid it; median relative impact +2 to +15 km/h when they crash | The distance law matters, but only through the spread it gives near braking start (about 15 m, where `growing` is 0.65 × the level): ordered by that spread, the six groups lie on one curve, 1.6, 1.6, 2.6, 10.1, 13.1% from 0.5 to 1.9 m, then 9.1% at 3.0 m, where too-near readings trigger early in 541 of 810 runs (as in `ou_tau`). Close to OU up to about 1.5 m (OU 10%: 6.8%); at 3 m OU still rises (16.8%) while this falls; why is not known. Sensitivity levels, not sensor values |
| `size_bearing_width` | Width alone, no range change: does the controller use the perceived width? | 700 | 2026-11-17 | Windows 11, `c32dac3` | No collision outcome changes at any factor (0.5–1.5) in car-car (98), cyclist (21) or bicycle (21) cases. First trigger moves by more than 0.01 s in 4, 1, 1, 2 car cases and 1, 1, 0, 0 cyclist cases at 0.5, 0.75, 1.25, 1.5 (at most 0.06 s), in no bicycle case; minimum gap changes by at most 0.31 m | By the rule HiDrive does read the perceived width, as some trigger times move, but the effect is small: no new or avoided crash up to ±50%, and a narrower width took no bicycle out of the path. A width error matters through the range (camera size law), not by itself. Sensitivity levels, not sensor values |
| `range_factors` | Size, identification, detection and OU errors, each alone: which matter? | 1899 | 2026-11-08 | Windows 11, `247f6cc` | Safe scenarios: target vanishing while missed 30/400 crash (95% CI 5.3–10.5%); wrong class ×1.77 at 20% 9/60 (8.1–26.1%), at 5% 1/60; size scale 1.1 1/2, 1.2 2/2; OU 0.8% and 1.4% 0/60; all other cells 0 | At these assumed values detection, identification (×1.77) and size (from +10%) can cause crashes, OU at 0.8–1.4% does not. Same as the 2026-11-01 studio sweep, run by run |
| `detection_seeds_50_99` | Extra seeds 50–99 for the detection groups of `range_factors` | 600 | | | | |
| `ou_size` | How large must the OU error be before safety changes? | 282 | 2026-11-08 | Windows 11, `247f6cc` | Safe scenarios: 0/60 at 5%, 5/60 at 10% (3.6–18.1%), 8/60 at 20% (6.9–24.2%). `gidas_1554431`: 17, 14, 12 of 30 crash, median impact 17.5, 19.6, 24.7 km/h (no error 10.5) | Safe scenarios start crashing between 5% and 10%; on `gidas_1554431` fewer but harder crashes as the error grows. Sizes are sensitivity levels, not sensor values. Same as the 2026-11-03 studio sweep, run by run |
| `ou_tau` | OU error: mean error at 100 m x correlation time | 1803 | 2026-11-08 | Windows 11, `8954bdf` | Safe scenarios, crashes of 60 at tau 0.05 / 0.2 / 0.5 / 1 / 2 s: 5% 0/0/0/0/0; 10% 0/4/5/4/5; 20% 0/1/8/8/9; 50% 0/0/1/3/9 (4/60: 2.6–15.9%, 9/60: 8.1–26.1%). At tau 0.05 s no crash up to 50%, but the brake triggers more than 0.1 s early in 47–60 of 60 runs from 10% | Up to 5% no crash at any correlation time. From 10% crashes need an error that lasts (none at 0.05 s, 4–5/60 from 0.2 s); larger errors that change fast trigger early braking instead of crashes. Sensitivity levels, not sensor values |
| `ou_bias` | Same mean error size: does a constant too-far reading hurt more than random error, and where does bias plus random error start to crash? | 579 | 2026-11-08 | Windows 11, `685e3a0` | Constant bias, one run per level: reading too near (−5, −10%) never crashes and also avoids the no-error crash on `gidas_1554431`; reading too far first crashes at +15% on `gidas_1554254` and +20% on `gidas_1549178` (about 2.4 m at braking start), while the gap shrinks from +5% (`gidas_1554254` 1.90 → 0.56 m at +10%). Random error alone (`ou_tau`, tau 0.5 s) already crashes 5/60 at 10%. Bias + random, safe scenarios: random 2.5% with bias up to +5% 0/60; random 5% 0/60, with +2.5% bias 2/60, with +5% bias 4/60 (2.6–15.9%). `gidas_1554431`: random 2.5% 20/30 crash, with +5% bias 30/30, median impact 13.2 → 22.1 km/h | Direction matters: too near is safe here, too far eats the margin in every run and crashes for sure from about 15–20%. A random error of the same mean size crashes earlier (10%) but only in some runs, as it is sometimes two to three times its mean. A +5% bias and 5% random error, harmless alone, crash together about as often as 10% random alone. Sensitivity levels, not sensor values |
| `size_geometry` | A wrong reported length of the target box (`box` plugin): does braking follow the box length, and how much does safety change when the centre or the near end stays right? | 27 | 2026-11-10 | Windows 11, `711fd6a` | Target is 5.0 m long, so ±10% and ±20% move each end by 0.25 and 0.5 m. Near end right: all 12 runs equal the no-error run (differences below 1e-5). Centre right, safe scenarios: no crash; shorter box (near end read too far) lowers the minimum gap, `gidas_1549178` 3.20 → 3.17 → 3.13 m and `gidas_1554254` 1.90 → 1.84 → 1.74 m at −10 and −20%; longer box raises it on `gidas_1554254` (2.11, 2.60 m) and changes nothing on `gidas_1549178`. `gidas_1554431` (crashes without error at 10.5 km/h relative): 12.6 and 17.5 km/h at −10 and −20%, 3.1 km/h at +10%, no crash at +20% (gap 0.18 m) | The controller reacts to the gap to the near end of the box. A length error changes safety only if the centre, not the near end, is what is measured right, and then by half the length error: same direction as a range bias (too far is worse), no new crash up to ±20% on the safe scenarios. One run per level, no randomness. Sensitivity levels, not sensor values |
| `lost_target` | What the vehicle gets while the target is lost (vanish / predict / frozen) | 3000 | 2026-11-08 | Windows 11, `247f6cc` | Safe scenarios, against 30/400 when the target vanishes: object speed held (`ou_speed`) 17/400 (2.7–6.7%); speed difference held (`frozen`, `ou_frozen`) 14/400; true speed kept (`predict`, `ou_predict`) 4/400. `gidas_1554431`: 162/200 with OU, 198–200/200 without | Holding the object speed avoids 13 of the 30 vanish crashes and adds none. The 4/400 groups still get the true target speed, so they flatter the prediction. Same as the 2026-11-02/03 studio sweeps, run by run |
| `tasc_baseline` | No error on every imported TASC case: which ones does HiDrive avoid, and do converted copies match the shared files? | 133 | 2026-11-11 | Windows 11, `e6f1024` | Car-car 81 of 101 safe; the 20 crashes are 17 cases in lane at ego 95–110 km/h and 3 side contacts where HiDrive never triggers. Cyclist 20 of 24 safe; the 4 crashes enter the ego path late or touch at the side. Cut-in 5 of 5 crash and HiDrive never triggers. `tasc_car_1554254` and `1554431` equal the shared runs exactly; `tasc_car_1549178` (real road instead of the straight one) differs by under 0.01 m | Every car-car case up to ego 75 km/h is safe without error; the cut-in cases cannot show a range-error effect with this controller |
| `tasc_tolerance` | Do the limits found on the three shared scenarios hold across the TASC car-car and cyclist cases? | 5355 | 2026-11-17 | Windows 11, `03043b2` | Each case draws its own errors. Car-car, 81 cases safe without error, 10 seeds each: OU 5/10/20% crash in 16/810 = 2.0% (0.0–5.1%, bootstrap over cases), 41/810 = 5.1% (2.8–7.5%) and 64/810 = 7.9% (5.8–10.4%) of runs, in 3, 24 and 41 cases; at 5% 15 of the 16 are the two cases with 0.20 and 0.32 m left without error (`1571693`, `1620061`). 10% miss rate (target vanishes): 76/810 = 9.4% (7.4–11.5%) in 52 cases. Too-far bias (no randomness, unchanged) crashes 2, 3, 14, 23 of 81 cases at +5, +10, +15, +20%; 58 do not crash up to +20%. Cluster ego/target 65/55 km/h (17 cases): 11 and 16 crash at +15 and +20%; cluster 45/35 (44 cases): 0 and 1 (`1549178`). Cyclist (a car-sized box), 20 safe cases: no crash from OU or bias up to 20%, miss rate 4/200. Car-car cases that crash without error (17): median relative impact +3.1, +8.5, +12.6 km/h at OU 5/10/20% (29%, 39% and 60% of those runs avoid the crash), +10 to +22 km/h with bias and never avoided; misses never avoid one | Random error starts to crash between 5% and 10% (at 5% almost only where the margin is a few decimetres) and grows slowly: 20% crashes 8% of runs. A 10% miss rate with the target vanishing crashes more often than 20% random error. "Too far crashes for sure from 15–20%" holds only where the margin is small: the minimum gap without error, divided by the range at braking start, ranks the cases (Spearman −0.50 with the random-error and miss crashes per case), and cases under 15% hold 20 of the 23 crashes at +20%. Sensitivity levels, not sensor values. The first run (2026-11-11, `e6f1024`, 5625 runs, one error pattern per seed shared by all cases) gave OU 1.2/6.8/16.8% and misses 5.2%, mostly from seeds 2 and 4 (OU) and 10 (misses); it is kept in `output/grids/tasc_tolerance_shared_seeds/` |
| `fitted_profiles` | With the distance error and misses of two real detectors (fitted from K-Radar, `fitted` plugin), does HiDrive still avoid the TASC car-car crashes it avoids without error, and is it the distance error or the misses? | 5978 | 2026-11-17 | Windows 11, `407795b` | **First K-Radar tables (ASF and L4DR boxes partly in the wrong frames); superseded by the rerun below.** 81 of 98 cases safe without error; each case draws its own errors. Distance error alone: only the two cases with 0.20 and 0.32 m left without error (`1571693`, `1620061`) crash, in 11/20 (ASF) and 10/20 (PV-RCNN) runs; 0/1580 in the other 79. Misses alone: 36/810 = 4.4% (3.0–6.0%, bootstrap over cases) ASF and 32/810 = 4.0% (2.6–5.4%) PV-RCNN, in 29 and 25 cases, spread over all seeds. By the longest miss while the ego moves, both detectors together: under 0.5 s 5/709 crash, 0.5–1 s 9/152, 1–2 s 19/74, 2–3 s 14/33, 3 s or more 21/28. Both errors: 43/810 = 5.3% (3.1–8.1%) and 37/810 = 4.6% (2.7–7.2%), relative impact median 24 km/h, max 58. Cases that crash without error (17): misses avoid 0/170 and 1/170 of the crashes, the distance error 27/170 and 13/170 | The fitted distance error (0.24–0.71 m spread) matters only where the margin is a few decimetres. Misses decide: about 4% of runs crash, 54 of the 68 after a loss of 1 s or more while closing in. ASF and PV-RCNN do not differ beyond the noise. Error values fitted from one research car's log, not assumed. The first run, at `ab2d102` with one pattern per seed shared by all cases, gave 50/810 and 76/810 misses-only crashes, mostly from seed 9 (`output/grids/fitted_profiles_shared_seeds/`) |
| `fitted_profiles` (rerun) | The same question with the fit of the corrected detector tables (2026-11-25, `pipeline/kradar/parameters.json` at `0b612ab`) and L4DR as a third detector. Written before running: expected, distance error alone crashes only the two low-margin cases; ASF misses-only crashes fall below the first 4.4% because its longest loss is now 1.8 s, not 14.9 s. Detectors count as different only if their 95% intervals (bootstrap over cases) do not overlap | 8918 | 2026-11-26 | Windows 11, `8e5ee80` | 81 of 98 cases safe without error, 810 runs per detector and part. Distance error alone: the same two cases as before (`1571693`, `1620061`, 0.20 and 0.32 m left) and nothing else: ASF 8/810, PV-RCNN++ 9/810, L4DR 8/810 (first tables: 11 and 10). Misses alone: ASF 11/810 = 1.4% (0.6–2.2%, bootstrap over cases) in 11 cases (first tables 36/810 in 29), PV-RCNN++ 34/810 = 4.2% (2.8–5.7%) in 27 cases (first 32/810), L4DR 2/810 = 0.2% (0.0–0.6%). By the longest miss while the ego moves: under 0.5 s 1/1112 crash, 0.5–1 s 9/187, 1–2 s 26/86, 2–3 s 4/6, 3 s or more 7/12 (all PV-RCNN++, whose log holds losses up to 3.4 s). Both errors: ASF 20/810 = 2.5% (1.0–4.3%), PV-RCNN++ 39/810 = 4.8% (2.8–7.2%), L4DR 9/810 = 1.1% (0.0–2.7%), relative impact median 16–25 km/h, max 55. Generated errors match the fit (mean and spread per band within 0.02 m, lag-1 correlation as fitted) | The corrected fit keeps the first conclusion that the distance error matters only where a few decimetres are left. The misses change: with the wrong frames gone ASF's crash share drops from 4.4% to 1.4%; PV-RCNN++ stays at about 4% because it misses most often and longest; L4DR almost never crashes from misses. The detectors differ in misses by the decision rule (PV-RCNN++ against ASF and L4DR; ASF and L4DR touch at 0.6%). 37 of the 47 miss crashes follow a loss of 1 s or more while closing in |
| `fitted_target_offsets` | Does the fitted distance error still crash only the two cases with a few decimetres of margin when each car keeps one whole-run offset drawn from the K-Radar log (`offset` `target`)? The log has a few cars read 1–2.3 m too far for their whole track, which one Gaussian almost never gives under 25 m (`output/kradar/tail_check/`) | 2058 | 2026-11-23 | Windows 11, `86756ab` | **First K-Radar tables (ASF and L4DR boxes partly in the wrong frames); superseded by the rerun below.** 81 safe cases, 810 runs per detector, misses off. ASF 15/810 = 1.9% in 4 cases (was 11/810 in 2): the two low-margin cases as before, plus `1595368` and `1553490` (2.50 and 2.80 m left without error), both after drawing ASF's +2.26 m car. That car was drawn in 15 runs: 2 crashes, 2 more ended within 0.6 m, the gap shrank by about 2–3 m in most. PV-RCNN 12/810 = 1.5% in 3 cases (was 10/810 in 2): its largest offset (+1.08 m) was drawn in 15 runs, all in cases with 1.8 m or more, no crash; the third case (`1605269`, 4.83 m) crashed with a +0.09 m offset because HiDrive never braked harder than 3.5 m/s² (31 runs in each grid stay below 4 m/s², this is the only crash among them) | A car misread by about 2 m for its whole track turns cases with 2–3 m margin into crashes; the pooled share moves little (1.4 to 1.9% for ASF) because such a car is 1 of 46 in the log. Whether it is 1 in 46 is uncertain: in a half split the extreme cars fall in one half, so fitting on the other half does not reproduce them |
| `fitted_target_offsets` (rerun) | With the corrected tables, does `offset` `target` crash other cases than one bias and spread for all cars (`range_only` of the `fitted_profiles` rerun)? Written before running: if the crashes are the same cases within the seed noise, the per-car offset changes nothing and `offset` `none` stays the model (`docs/KRADAR.md`) | 3038 | 2026-11-26 | Windows 11, `8e5ee80` | 81 safe cases, 810 runs per detector, misses off. ASF 11/810 and PV-RCNN++ 10/810, all in the two low-margin cases (`offset` `none`: 8 and 9); L4DR 11/810, 10 of them in the same two cases plus one run of `1605269` (4.83 m left, drawn offset +0.10 m), the case where HiDrive never brakes harder than 3.5 m/s². No drawn offset is above 1 m (largest +0.53 m, ASF) | Same cases within the seed noise: the per-car offset changes nothing, so `offset` `none` stays the model. The 2–3 m-margin crashes of the first run came from ASF's car read 2.26 m too far, which was an artefact of the first tables |
| `fitted_offset_tolerance` | How large may a whole-run too-far offset be before the 81 safe TASC car-car cases start to crash, and where do the K-Radar cars fall? Offset 0–4 m in 0.5 m steps, the same for every car (`fitted`, `offset` `fixed`); without a random part, and with PV-RCNN++'s or ASF's spread around each car's mean. Written before running: if a case crashes once the offset exceeds its margin without error, the no-spread line follows the margins (2 cases up to 1.5 m, 6 at 2 m, 13 at 2.5 m, 23 at 3 m, 58 at 4 m); a large gap means something else counts too (one case with 1.82 m did not crash at +2.26 m in `fitted_target_offsets`). Read off the offset at which 5% of cases (4) crash, expected between 1.5 and 2 m, and count the log's cars above it | 9800 | 2026-11-23 | Windows 11, `26cca32` | 81 safe cases. Offset only (one run per case): 0 m no crash; 0.5–1.5 m the same 2 low-margin cases; 2.0 m 7 (8.6%), 2.5 m 20 (25%), 3.0 m 29 (36%), 3.5 m 53 (65%), 4.0 m 73 (90%); 5% of cases crash at about 1.7 m. The margin rule holds up to 1.5 m; beyond, an offset also crashes cases with more margin than the offset (at 2.0 m up to 2.80 m, at 3.0 m up to 4.10 m), and `1583291` (1.82 m) never crashes (gap 1.5 m or more even at 4 m). The fitted spread barely moves the curve: 5% at 1.78 m with PV-RCNN++'s, 1.67 m with ASF's; at 0 m they crash 4 and 7 of 405 runs, all in the 2 low-margin cases. K-Radar cars above 1.7 m: PV-RCNN++ 0 of 46 (largest 1.08 m), ASF 1 of 46 (2.26 m, where about 17% of cases crash). Chart `offset_tolerance.png` | A too-far error kept for the whole run has to stay below about 1.7 m to keep 95% of these cases safe; a random spread of the real size adds almost nothing. The real detectors meet that for 46 and 45 of 46 cars; ASF's one car at 2.26 m sits on the steep part. Holds for these TASC cases and HiDrive only |
| `unit_kradar` | The perception unit ([UNIT.md](UNIT.md)): `fitted`, `size_bearing` (`keep` `near_end`) and `classify`, all fitted to one K-Radar detector. Do size and class leave what HiDrive does unchanged, as the unit diagram says? Written before running: every run must equal the `fitted_profiles` run (group `both`) of the same case, detector and seed in collision, impact speed, first trigger time and minimum gap (the `fitted` streams are the same); any difference is a link between the parts that the diagram does not show and is looked into before any number is used. Then, from `perception_applied.tsv` on measured frames: length error and share of wrong-class frames over the run and in the second before braking starts, per detector | 2940 | 2026-11-29 | Windows 11, `6c92757` | All 2940 completed. Who crashes is the same in every run (ASF 180, PV-RCNN++ 197, L4DR 169 of 980; safe cases 20 / 39 / 9 of 810, as in `fitted_profiles`). Not every run is equal, so the rule fails: the minimum gap differs in 2214 runs, by a median of 2.5e-5 m (95% under 3.8 mm, more than 1 cm in 47, largest 0.74 m); the relative impact speed by more than 0.5 km/h in 27 of 546 crashes, 24 of them in `1573661` (-8.6 to +8.7 km/h), the others 0.6, 0.7 and 1.2 km/h; the first trigger by more than 0.01 s in 32 runs (largest 0.27 s), 20 of them in `1573661`. With each size error turned off in the 24 most different runs, both off gives the `fitted_profiles` run in 24 of 24; the width alone causes the difference in 5 cases (`1553490`, `1552884`, `1593357`, `1613182`, `1577615`; in `1553490` trigger 3.39 -> 3.66 s, impact 35.8 -> 35.2 km/h), the length alone in `1573661`, where the lead is 7-10 degrees off the axis. On measured frames: sd of ln(reported / true length) 0.078 / 0.081 / 0.074; ratio above 1.2 in 0.7-0.8% of frames (in-lane K-Radar Sedans 3.5-3.9%); wrong class in 0.24 / 0.87 / 0.29% of frames (K-Radar lead 0.49 / 1.28 / 0.30%), in 129 / 446 / 184 of 980 runs, and 0.30 / 0.82 / 0.33% in the second before braking starts | Size reaches HiDrive by two links the unit diagram does not show: HiDrive reads the box width, which moves the first trigger by up to 0.27 s, and off the axis the near-end shift along the line of sight does not keep what HiDrive gets equal (`1573661`, which crashes without error and whose impact speed already spans 14-23 km/h over seeds). Neither changes who crashes, so the crash counts of `fitted_profiles` stand for the unit; impact speeds and trigger times of these cases are not the distance error alone. The class comes out lower than in the log for ASF and PV-RCNN++ (about half and two thirds) because the lognormal length error has about a fifth of the log's boxes above ratio 1.2 |
| `unit_kradar_spatial` | The unit with Zhuo Ma's detection ([UNIT.md](UNIT.md), since 2026-12-03): `detection_spatial_v1` with her K-Radar fit, then `fitted` (`misses_from` `earlier_plugin`), `size_bearing` and `classify`. How many more of the car-car cases that are safe without error crash when the missed frames come from her fit (every car and truck in the detector area) instead of the lead's own misses in the log? Written before running: each run is compared with the `unit_kradar` run of 2026-11-29 of the same case, detector and seed, where distance error, size and class draw the same samples and only the missed frames differ. Expected: more crashes for all three detectors, because her losses last about 0.6 s against 0.25-0.35 s and, for ASF and PV-RCNN++, come about twice as often under 20 m. For a detector the change counts if the runs that crash only with her detection outnumber those that crash only with the old one (exact sign test, p < 0.05) and the 95% interval of the difference in crash share (bootstrap over cases) leaves out 0. `no_error` (98 runs) must equal the `no_error` runs of `fitted_profiles` (2026-11-26); if not, the engine has changed and the pairing with the stored runs does not hold | 3038 | 2026-12-03 | Windows 11, `60b7e51` plus the grid file, this table, UNIT.md and one test not yet committed (no plugin or engine file) | All 3038 completed. `no_error` equals `fitted_profiles` `no_error` in every outcome field (81 of 98 cases safe). `fitted`'s and `size_bearing`'s samples equal the `unit_kradar` run in all 2940 runs, so only the missed frames differ. Safe cases, runs that crash of 810, her detection / the lead's own misses: ASF 46 = 5.7% (3.8-7.8%) / 20 = 2.5% (1.0-4.3%); PV-RCNN++ 59 = 7.3% (5.2-9.8%) / 39 = 4.8% (2.8-7.2%); L4DR 20 = 2.5% (1.0-4.3%) / 9 = 1.1% (0.0-2.7%); in 31 / 12, 40 / 25 and 12 / 3 cases. Paired, crash only with hers / only with the old: 38 / 12 (p = 0.0003), 48 / 28 (p = 0.029), 12 / 1 (p = 0.003); difference +3.2 (+1.5 to +5.1), +2.5 (+0.2 to +4.7) and +1.4 (+0.5 to +2.3) points. Missed frames along the runs: 11.0 / 13.9 / 4.0% against 4.8 / 6.3 / 2.4%; mean loss 0.59 / 0.56 / 0.60 s against 0.27 / 0.34 / 0.24 s; losses of 1 s or more per 100 runs 36 / 42 / 13 against 5 / 15 / 3. Crash share by the longest loss of the run (ASF): up to 0.5 s 2/333, 0.5-1 s 14/235, 1-1.5 s 13/142, 1.5-2 s 9/70, 2 s or more 8/30. The 17 cases that crash without error: 162 / 159 / 161 of 170 crash (old 160 / 158 / 160), median relative impact speed 15.0 / 15.6 / 14.6 km/h (old 14.6 / 14.2 / 14.6) | By the rule the change counts for all three detectors: with her detection about twice as many runs of the safe cases crash (ASF 2.3, L4DR 2.2, PV-RCNN++ 1.5 times), and in 1.6 to 4 times as many cases. The crashes follow the long losses: a run whose longest loss stays under 0.5 s almost never crashes, one with 2 s or more does in about a quarter of the runs, and her fit gives three to seven times as many losses of 1 s or more. Her fit counts every car and truck in the detector area and makes losses about twice as long as in her own test drives ([UNIT.md](UNIT.md)), so these shares are an upper case for the car ahead, not its measured miss behaviour |
| `unit_kradar_spatial_nosize` | `unit_kradar_spatial` with `size_bearing` and `classify` taken out (`detection_spatial_v1`, then `fitted`). Do size and class leave who crashes unchanged with Zhuo Ma's detection, as they did with the lead's own misses (`unit_kradar`)? Written before running: each run is compared with the `unit_kradar_spatial` run of the same case, detector and seed; the missed frames and `fitted`'s `z` and `w` must match until the two runs part, or the pairing does not hold. Size and class leave who crashes unchanged if the collision outcome is the same in all 2940 pairs; differences in impact speed (> 0.5 km/h), first trigger (> 0.01 s) and minimum gap (> 1 cm) are counted and listed by case. `no_error` (98) must equal `unit_kradar_spatial` `no_error` | 3038 | 2026-12-03 | Windows 11, `9148830` plus the grid file and this table not yet committed (no plugin or engine file) | All 3038 completed. `no_error` equals `unit_kradar_spatial` `no_error` in every outcome field. Before the two runs of a pair part, the missed frames and `fitted`'s `z` and `w` are the same in all 2940 pairs (ego motion parts at some step in 2517). Who crashes is the same in all 2940 pairs (ASF 208, PV-RCNN++ 218, L4DR 181 of 980; safe cases 46 / 59 / 20 of 810). The relative impact speed differs by more than 0.5 km/h in 26 of 607 pairs that crash in both, 24 of them in `1573661` (-8.6 to +8.7 km/h), one in `1554943` (L4DR seed 6, 26.0 -> 18.7 km/h, same trigger and brake time) and one in `1568678` (1.2 km/h); the first trigger by more than 0.01 s in 32 pairs (largest 0.09 s, 23 in `1573661`); the minimum gap by more than 1 cm in 55 pairs (largest 0.74 m). Script and output: `compare_size.py` -> `comparison.txt` in `output/grids/unit_kradar_spatial_nosize/` | By the rule size and class leave who crashes unchanged with Zhuo Ma's detection too, so the crash counts of the unit are those of detection and distance error. As with the lead's own misses, size still moves impact speed and trigger in a few runs, mostly in the off-axis case `1573661`; `1554943` is new and was not looked into |
| `unit_kradar_width` | The unit with Yecheng Wang's size fit (2026-12-03): `unit_kradar_spatial`, but the width's mean and spread grow with distance as he fitted them on the lead (spread about 0.07 at 15 m, 0.12 at 60 m, against a constant 0.10; `docs/calibration/size_bearing_lead_20261203.json`); length, correlation time and length-width correlation unchanged. Does the width law change who crashes or the KPIs? Written before running: each run is compared with the `unit_kradar_spatial` run of the same case, detector and seed, where detection, distance error and length draw the same samples and only the width differs. Expected: who crashes unchanged; HiDrive reads the width, so first trigger and impact speed may move in a few runs. The width law leaves who crashes unchanged if the collision outcome is the same in all 2940 pairs; differences in impact speed (> 0.5 km/h), first trigger (> 0.01 s) and minimum gap (> 1 cm) are counted and listed by case. `no_error` (98) must equal `unit_kradar_spatial` `no_error` | 3038 | 2026-12-03 | Windows 11, `befd07f` plus the grid file, the copied fit file, `configs/unit_kradar.json`, UNIT.md, SIZE_BEARING.md (his latest), this table and the unit tests not yet committed (no plugin or engine file) | All 3038 completed. `no_error` equals `unit_kradar_spatial` `no_error` in every outcome field. Detection, distance error and length draw the same samples as the `unit_kradar_spatial` run until the two runs part (all 2940 pairs). Who crashes is the same in all 2940 pairs (ASF 208, PV-RCNN++ 218, L4DR 181 of 980; safe cases 46 / 59 / 20 of 810). Impact speed moves by more than 0.5 km/h in 1 of 607 pairs that crash in both (`1554943`, L4DR seed 6, +7.3 km/h: the 26.0 km/h of the no-size run comes back), the first trigger by more than 0.01 s in 1 (0.04 s), the minimum gap by more than 1 cm in 17 (largest 0.68 m). Against `unit_kradar_spatial_nosize` (size and class off): who crashes the same in all 2940 pairs; impact speed > 0.5 km/h in 25 of 607, 24 in `1573661` (-8.6 to +8.7 km/h) and one in `1568678` (1.2 km/h). Safe-case KPIs of the unit talk change only in the median crash speed of L4DR (19 -> 20 km/h). Script and output: `compare_width.py` -> `comparison.txt` in `output/grids/unit_kradar_width/` | By the rule the width law leaves who crashes unchanged; it moves outcomes in fewer runs than the constant width did, because at braking start (about 15 m) its spread is 0.07-0.08 against 0.10-0.11. The unit's crash counts and KPIs stand with Yecheng Wang's size fit; `1554943`'s jump with the constant width was its larger width error at short range |

## Notes per grid

### Scenarios and the 2026-11-08 check
- `gidas_1549178` and `gidas_1554254` do not crash without error ("safe scenarios" above);
  `gidas_1554431` crashes without error at 10.5 km/h. The data are TASC, although the names say GIDAS.
- `smoke`, `range_factors`, `ou_size` and `lost_target` ran on `main` at `247f6cc` with no local changes
  and 0 failed runs. Each run was compared with the simulation-studio sweeps of 2026-11-01 to 11-03
  (collision, impact speed, trigger time, minimum gap and TTC): `range_factors` 1899/1899 and
  `lost_target` 3000/3000 identical; `ou_size` 279/279 identical (its 3 `no_error` runs had no
  counterpart there and match `range_factors`).
- CIs are Wilson 95% intervals on the crash count.

### `range_factors`
- Detection seeds 0–49 miss 11.9% of frames on average (IID 10.3%, T = 0.2 s 11.2%, 0.5 s 12.7%,
  1 s 13.4%) against the set 10%, so 30/400 may be high; `detection_seeds_50_99` is the check.
- Size runs once per level and scenario (no randomness), so where crashes start is a coarse boundary.
- Identification at 1% gives a wrong class in only 3 of 30 seeds, so 0/60 there proves little.

### `ou_tau`
- Seeds 1–30 (`ou_size` used 0–29). The tau 0.5 s runs on the 29 shared seeds equal `ou_size` run by run
  (261/261), and 0 of 1803 failed.
- OU changes every 0.01 s step, faster than the 0.05 s sensor frame of `detection`, so tau 0.05 s is
  close to independent noise per frame.
- "Early" means the first trigger is more than 0.1 s before the no-error run on the same scenario.
- `gidas_1554431` (crashes without error at 10.5 km/h): at tau 0.5 s 18, 15, 12, 3 of 30 crash at 5, 10,
  20, 50%, median impact 18.7, 20.5, 24.7, 18.6 km/h; at tau 0.05 s 16, 7, 0, 0 of 30.

### `ou_bias`
- `bias_pct` uses the same distance law as `mae_pct`, so the same percentage gives the same mean error size. At
  braking start (no-error run) 1% is about 0.12 m on `gidas_1549178`, 0.16 m on `gidas_1554254` and 0.23 m on
  `gidas_1554431`.
- Bias-only runs have no randomness: one run per level and scenario, so where crashes start is a coarse boundary.
- Random 5% with bias 0 equals `ou_tau` 5% at tau 0.5 s run by run (90/90). With `bias_pct` 0 the plugin skips
  the bias, and 120 `ou_tau` runs repeated exactly before the grid ran.
- `size` scale 1.1 crashed `gidas_1554254` in `range_factors`, while bias +10% here does not: the size law
  (scale − 1) × r gives a larger offset at that range (1.89 against 1.64 m when braking starts).

### `size_geometry`
- `box` changes only the reported length; `keep: near_end` also moves the centre by half the length error along
  the line of sight, so the end facing the ego stays where it is. `size` (range scaled by an assumed size) is
  the camera-type link and gives much larger errors: scale 1.1 is 1.89 m at braking start on `gidas_1554254`, against 0.25 m here.
- The first trigger moves only on `gidas_1554254` at +20% (3.20 → 3.16 s) and on `gidas_1554431` (3.23 s without
  error; 3.28, 3.24, 3.21, 3.19 s at −20, −10, +10, +20%). Why a longer box changes nothing on `gidas_1549178`
  is not known; the controller is a black box here.
- Which point a real perception system measures right is an assumption, not a result of this grid.

### `lost_target`
- The vanish reference is the detection groups of `range_factors`: same seeds, same misses.
- `frozen` holds the speed difference of the last seen step, so its distance does not follow the ego's
  braking; `ou_speed` holds the object speed and uses the ego's live speed. No `ou_speed` run without OU
  exists, so 17/400 is with OU only.
- OU enters only as the error of the last seen reading and stays constant through a miss.

### TASC cases (`tasc_baseline`, `tasc_tolerance`, `tasc_bicycle`)
- Source: the teacher's upload of 2026-11-11 (Cut-in 7, Rear-end car-car 110, Rear-end car-cyclist 32 files), imported
  with `python -m pipeline import-tasc`. The files stay out of Git (teacher data, public repository); each registry
  entry in `pipeline/scenarios/local/scenarios.json` keeps the SHA-1 of its source file.
- Scope changed on 2026-11-15: `import-tasc` now keeps only cases where the ego's front runs into the other road user,
  119 of 149 (car-car 98, cyclist 21); see `docs/TASC_SCENARIOS.md`. The runs recorded here used the import of
  2026-11-11 below, which also held 5 cut-in, 3 car-car and 3 cyclist cases that are now skipped. All 11 crashed without
  error; the results on cases that are safe without error are unchanged.
- 130 of 149 imported on 2026-11-11. Skipped: 7 whose boxes overlap from the start (car-car 1553190, 1556158, 1571692; cut-in 1539179,
  1567320; cyclist 1587666, 1614846), 6 car-car copies of cut-in cases (the teacher's cut-in `_s` files swap the roles
  and have their own road), and 6 cyclist cases where object_2, the car, strikes the cyclist object_1 from behind.
- Those 6 were first run with the trajectories swapped: in 5 the ego jumped about 10 m along the road at brake onset.
  The road follows object_1's path, so a swap needs a road along the new ego's path; they are skipped until one exists.
- Cyclists are a 5.0 x 1.8 m car box in the files (category `car`, model `car_white.osgb`, the same as the ego), so
  the `tasc_cyclist_*` results are about a slow car-sized target.
- `tasc_bicycle` (2026-11-13, 1080 runs, none failed): `import-tasc --bicycle` writes the same 24 cases a second time
  as `tasc_bicycle_*`, with object_2 as category `bicycle`, a 1.8 x 0.6 x 1.7 m box and `cyclist.osgb`. The size is
  assumed; the files hold none. The box stays centred on the trajectory point. Groups and levels are those of
  `tasc_tolerance`, so each case compares with its car-box run.
  - HiDrive brakes for the bicycle as for the car. Without error 4 of 24 crash with either box, the same 4 cases
    (`1554559`, `1555622`, `1588450`, `1598752`), 3–4 km/h slower with the bicycle box.
  - Crashes, car box against bicycle box: OU 5% 40/240 and 40/240, OU 10% 35/240 and 37/240, OU 20% 27/240 and
    28/240, bias +5 to +20% 4/24 at every level with both, 10% misses 44/240 and 45/240.
  - In the 20 cases that are safe without error, the minimum gap changes by −0.18 to +0.23 m: HiDrive brakes on the
    distance to the box, so a shorter box moves the stopping point, not the gap.
  - These runs were made before the importer change was committed (the grid notes "files differ from commit c9ecdde").
- Cut-in: contact is at the side, with the cutting car faster than the ego, and HiDrive never triggers in any of the 5
  cases. A range error cannot change them; a lateral or lane-assignment error with a controller that reacts to cut-ins
  could.
- Polyline roads make esmini report "Last geometry of road 0 does not end at road end", so those runs are
  `completed_with_warnings`. The shared `gidas_1554254` and `gidas_1554431` give the same line; results are unaffected.
- Check (first run, shared seeds): the 68 OU and bias runs of `tasc_car_1554254` and `tasc_car_1554431` equal the
  `ou_tau` (tau 0.5 s) and `ou_bias` runs with the same seed. Since `407795b` the TASC copies draw other samples than
  the `gidas_*` scenarios, so only the bias runs still match.
- Car-car safe cases by margin without error (minimum gap / range at braking start), crashes at +20% bias, OU 10% and
  10% misses: under 10%, 3 cases, 3, 10/30 and 7/30; 10–15%, 18 cases, 17, 20/180 and 20/180; 15–20%, 5 cases, 2, 1/50
  and 4/50; 20–30%, 47 cases, 1, 10/470 and 43/470; over 30%, 8 cases, 0, 0/80 and 2/80. Random error follows the margin,
  misses much less. The two cases that crash already at OU 5% and bias +5% (`1571693`, `1620061`, ego 95–100 km/h) keep
  0.2–0.3 m without error; the third case at OU 5% (`1611189`, 1/10) keeps 2.0 m.
- Per-case table: `output/grids/tasc_tolerance/per_case.csv`, with `analyse_tolerance.py` and `tolerance_rates.py`
  (bootstrap over cases, crashes per seed, crashes by margin) next to it. The same files for the first run are in
  `output/grids/tasc_tolerance_shared_seeds/`.

### `fitted_profiles`
- Error model and parameters: `pipeline/errors/fitted.py` with the parameter file from `python -m pipeline fit-kradar`
  at `9ecc56b` (sha256 starting `549dba29f9a7`), then in `output/kradar/fit/`; the same file is in Git as
  `pipeline/kradar/parameters.json` since `82c4eb0`. The K-Radar tables are not in Git.
  Rows per range band (`condition` `range`), lead predicted with the object speed held while missed, as in `lost_target`.
  Values are fitted from a paired log of one research car, not assumed; ASF and PV-RCNN are the two detectors fitted.
- Generator check: the plugin alone, 3000 seeds of 10 s per band with no esmini (`gen_check.py`), gives the fitted
  miss share in every band (for example PV-RCNN 5.72% against 5.71% at 0–25 m), the same share in the first frame, and
  the fitted spread (0.242 against 0.241 m). In the grid the outer bands read a little higher (ASF 25–45 m 14.2%
  against 12.0%): the miss runs are pooled over bands, so a miss that starts farther out carries on into the next band.
  Complete miss runs are shorter than in the log (ASF mean 3.7 against 5.0 frames) because a 10 s run cannot hold a
  whole long one; the offline check shows the same.
- Shared seeds: until `407795b` every plugin drew its random numbers from the seed and the target id only, so a seed
  gave the same miss pattern (and the same OU draws) in every case. The first run of this grid (`ab2d102`, kept in
  `output/grids/fitted_profiles_shared_seeds/`) got 44 of 81 (ASF) and 74 of 81 (PV-RCNN) misses-only crashes from
  seed 9 alone, a loss of about 3–5 s early in the approach that every case shared. Earlier TASC grids ran that way:
  in `tasc_tolerance`, seeds 2 and 4 give 47 of the 55 OU 10% crashes on safe car-car cases and seed 10 gives 22 of the
  42 miss crashes, so their confidence intervals, which treat runs as independent, are too narrow.
- Since `407795b` each scenario draws its own samples (`seed_scope` `scenario`, the default). `"seed_scope": "shared"`
  repeats the old runs: 17 runs from the first `fitted_profiles` run and `tasc_tolerance` repeated exactly with it.
- ASF's log has one loss of 149 frames (14.9 s); started already missed, a run draws its remaining length in
  proportion to the run lengths, so this one loss gives 16% of such starts a remaining miss over 4 s.
- Scripts and full output: `rates.py` (crash shares, bootstrap over cases, crashes by miss length), `analyse_fitted.py`,
  `gen_check.py` and `analysis.txt` in `output/grids/fitted_profiles_first_tables/`; `per_seed.py` with the first run.
- Rerun 2026-11-26 (`8e5ee80`): parameters from the corrected detector tables (`pipeline/kradar/parameters.json` at
  `0b612ab`, see `docs/KRADAR.md`), L4DR added. The first run's folder is now `output/grids/fitted_profiles_first_tables/`;
  the rerun is in `output/grids/fitted_profiles/` with `rates.py` (`rates.txt`), `analyse_fitted.py` (`analysis.txt`)
  and `compare_first.py` (`compare_first.txt`: crashes per detector and part against the first run). The notes above on
  ASF's 14.9 s loss describe the first tables only; the corrected logs' longest losses are 1.8 s (ASF), 3.4 s
  (PV-RCNN++) and 1.6 s (L4DR).

### `fitted_target_offsets`
- Model: `fitted` with `offset` `target`. Each target draws one of the 46 per-track mean errors of the log (tracks with
  20+ paired frames) for the whole run, in place of b; the rest is OU + white noise with the spread around each track's
  mean (ASF 0.32 m at 0–25 m, PV-RCNN 0.12 m) and its tau (2.0 and 1.4 s). Written by `fit-kradar` since `86756ab`
  (`target_offset` in `pipeline/kradar/parameters.json`; every older value unchanged). `offset` `none`, the default,
  repeats the old model.
- Tail check before the run (`output/kradar/tail_check/`, no esmini): the old model has the right spread (ASF 0.58 m,
  PV-RCNN 0.27 m) but the wrong shape. Under 25 m it gives > 1 m too far in 0.08% (ASF) and 0% (PV-RCNN) of frames,
  the log 1.4% for both, each from one car: ASF `kradar_008:R:T0004` +2.26 m down to 11 m (PV-RCNN reads it right),
  PV-RCNN `kradar_055:R:T0003` +1.08 m in snow. The near-end (rear) error is the same, so not a length error.
  The new model gives these cars (in-sample), but its middle is still wider than the log (ASF robust spread 0.46
  against 0.25 m). Fitted on half of the recordings it does not reproduce the other half's extreme cars, because
  they fall in one half: the share of such cars rests on 1–3 cars per detector.
- Scripts and output of the first run: `analysis.py` and `analysis.txt` in `output/grids/fitted_target_offsets_first_tables/`. The tail check above describes the first tables.
- Rerun 2026-11-26 (`8e5ee80`) with the corrected tables and L4DR: `analysis.py` and `analysis.txt` in
  `output/grids/fitted_target_offsets/`, compared with the `range_only` group of the `fitted_profiles` rerun. Tail
  check on the corrected fit: `output/kradar/tail_check_20261126/`.

### `fitted_offset_tolerance`
- `fitted` with `offset` `fixed`: every target keeps `offset_m` for the whole run, with the random part of
  PV-RCNN++ or ASF around it (`spread_scale` 1) or none (`spread_scale` 0, one seed, no random draw left).
  Misses off; lost target as in `fitted_profiles`. `spread_scale` 1 repeats earlier runs (60 runs of
  `fitted_target_offsets` identical).
- Scripts and output: `analysis.py`, `analysis.txt`, `crash_by_offset.csv` and `offset_tolerance.png` in
  `output/grids/fitted_offset_tolerance/`.

### `unit_kradar`
- `fitted`, `size_bearing` (`keep` `near_end`) and `classify` with one K-Radar detector, compared run by run with `fitted_profiles` group `both` (the same `fitted` random streams and seeds); see [UNIT.md](UNIT.md).
- The brake command leaves its `fitted_profiles` twin at some step in 2571 of 2940 runs, mostly by a tiny amount; up to that step the gap to the near end (centre range minus half the reported length) differs by under 4.2 mm in 95% of them.
- Isolation: the 24 most different runs again with `width` error 0, `length` error 0, or both 0 (`size_bearing` `width_mu` and `width_sigma_ref` set to 0, the same for `length`, or both).
- Scripts and output: `analyse_unit.py` -> `analysis.txt`, `diverge.py` -> `diverge.csv`, `isolate.py` -> `isolate.txt` and `isolate/` in `output/grids/unit_kradar/`.

### `unit_kradar_spatial`
- The unit with `detection_spatial_v1` (Zhuo Ma's K-Radar fit) in front, compared run by run with `unit_kradar` (2026-11-29): the same case, detector and seed, the same `fitted` and `size_bearing` samples in all 2940 runs (checked on the logged `z` and `w` of every frame).
- The longest loss over all runs is 4.7 s for each detector: the three detectors draw the same random numbers per case and seed and their recovery probabilities are nearly equal, so long losses fall in the same frames.
- Script and output: `analyse_spatial.py` -> `analysis.txt` in `output/grids/unit_kradar_spatial/`.

### `size_bearing_smoke`

Preregistered decision rule (2026-11-12): every baseline/neutral/demo run must complete;
the neutral controller outputs must equal the matching baseline outputs. Perception
logs must contain applied physical dimensions, and demo dimensions must differ from
truth. This checks integration only: current rear-end scenarios do not cover large
azimuths, and one seed per cell cannot establish a collision probability. Assumed demo
coefficients and model details are in SIZE_BEARING.md. Separately, the integration test
must show that increased perceived length reaches the example AEB and changes its
braking time while true dimensions remain unchanged.

### `size_bearing_bias`, `size_bearing_random`, `size_bearing_width` (decision rules written 2026-11-17, before running)

Needed first: `python -m pipeline import-tasc <folder>`, plus `--bicycle` for `size_bearing_width`. All three use
`size_bearing` with assumed levels; `parameter_source` says so in every run. The "safe cases" are the 81 car-car cases
that do not crash without error (`tasc_baseline`). Report the range error at braking start in metres, so the levels
compare with `tasc_tolerance` and `ou_bias`.

- `size_bearing_bias`: width factor 0.8, 0.9, 0.95, 1.05, 1.1, 1.2, `range_coupling: width`, no randomness, one run per case
  and level. With sigma 0 this equals the `size` plugin at the same scale (tested), so it is the camera size law on the
  TASC cases, which `tasc_tolerance` ran only with the `ou` distance law.
  - Rule: per level, the number of safe cases that crash, and the smallest factor with a new crash on each side of 1.
    Prediction from `ou_bias`: a too-far reading (factor > 1) crashes, a too-near one does not. If a factor of 1.05 or
    0.95 already adds a crash, report it as more harmful than the `ou` bias of the same percentage, as the size law
    scales with the whole range. For the 17 cases that crash without error, the change in median impact speed.
- `size_bearing_random`: width log-ratio standard deviation 5, 10, 20% at 50 m, tau 0.5 s, `range_coupling: width`,
  seeds 1–10 per case. `flat`: same spread at every distance. `growing`: spread × (1 + r/50) / 2, so half at 0 m, equal
  at 50 m, double at 150 m. The noise stream depends only on seed, plugin label and target, so `flat` and `growing`
  at the same level use the same draws and differ only in how far each draw is scaled.
  - Rule 1: crash rate of the safe cases per law and level, with a Wilson 95% CI, beside `tasc_tolerance` OU 5/10/20%
    (1.2, 6.8, 16.8%) and matched by the error at braking start, not by the percentage.
  - Rule 2, paired: per level, count the case-seed pairs that crash only with `flat` and only with `growing`; the
    distance law matters if an exact two-sided sign test on those counts gives p < 0.05. Prediction: braking starts
    well inside 50 m, where `growing` is smaller, so `growing` crashes less. That would mean the near-range error drives
    safety, not the error at long range.
- `size_bearing_width`: width factor 0.5, 0.75, 1.25, 1.5 alone, no range change, no randomness, on car-car,
  cyclist (car-sized box) and bicycle (0.6 m wide) cases.
  - Rule: the controller uses the perceived width if, at any level, a case changes its collision outcome or its
    first trigger time by more than 0.01 s against `no_error`. Otherwise record "no effect of width alone up to ±50%"
    as a negative result. Car-car cases, in lane, are the control; bicycle cases are where a narrower width could take
    an offset cyclist out of the path. `example_aeb` does use width for that; whether HiDrive does is not known (black box).

Results (2026-11-17, Windows 11, `c32dac3`, no local changes, 0 of 7364 runs failed; `completed_with_warnings` is the
known polyline road warning). 81 car-car cases are safe and 17 crash without error, as in `tasc_baseline`.

- `size_bearing_bias`. Rule: new crashes start at 1.05 above 1 (2 cases) and not at all below 1 (none down to 0.8).
  The rule's clause "a crash already at 1.05 means more harmful than the `ou` bias of the same percentage" is met, but
  at 5% the `ou` bias crashes the same two cases, so the difference only shows at larger factors (20%: 34 against 23 of
  81), where the size law gives more error at braking start. As in `tasc_tolerance`, the margin without error ranks the
  cases: at 1.2, all 21 with a margin under 15% crash, 10 of 47 at 20–30% and none of 8 over 30%. The predicted
  direction (too far crashes, too near does not) holds.
- `size_bearing_random`. Rule 1: see the table; the crash rate rises with the spread at braking start, about as for
  OU up to 1.5 m, and falls again at 3 m. Rule 2: the distance law matters at 10% and 20% (p < 1e-15 and 7e-4), not
  at 5%. The prediction that `growing` crashes less held at 10% only: at 20% `growing` crashes more, because its 1.9 m
  spread at braking start is near the peak of the curve, while `flat` at 3.0 m is past it. The common reading: what
  counts is the error at the range where braking starts, not at long range.
- `size_bearing_width`. Rule met (trigger times move by up to 0.06 s), so HiDrive uses the perceived width in some
  way; no outcome changes, so width alone is a negative result up to ±50%. The prediction that a narrower width takes
  an offset cyclist out of the path did not hold for these 21 bicycle cases.
- Analysis: `output/grids/size_bearing_analysis.py` on the machine that ran the grids (not in Git), next to the results.

## Sensor breakdown: one error type at a time (written 2026-12-06, before the runs)

Corrections that come first. In every earlier ACC and ALKS run on TASC cases the ego started at 0 km/h: ALKS never drove
(its "0% collisions" in `baseline_comparison`, `morris_screening` and `fragility_*` means nothing) and ACC accelerated
from standstill. `ece_alks_refdriver` only followed the trajectory. Do not use those rows. HiDrive rows are not affected.
The old NCAP import dropped the start speed too (esmini keeps only the last action of a `PrivateAction`). Both are fixed
in `scenarios/__init__.py` (`start_speed` in `controller.json`) and `scenarios/ncap.py`.

Check without error ("sight") and with every target hidden ("blind"), crashes / cases:

| Cases | HiDrive sight / blind | ACC | ALKS |
|---|---|---|---|
| TASC car (98) | 17 / 98 | 0 / 98 | 0 / 98 |
| NCAP CCRs, CCRm, CCRb (51) | 0 / 51 | 0 / 51 | 0 / 51 |
| NCAP CBNA, CBNAO, CBFA crossing (36) | 22 / 36 | not run | not run |

`ece_alks_refdriver` still crashes in all 98 TASC car cases with sight after the fix; leave it out.

Question: which error type of the sensor is dangerous, in which situation (rear-end, crossing)?

- Grids `sensor_breakdown_ccr` (81 TASC car cases HiDrive avoids without error, and 51 NCAP CCR) and
  `sensor_breakdown_crossing` (36). Detection, range, lateral, size, each alone, and all together, at 1, 2 and 4 times
  the K-Radar fit. HiDrive with L4DR (4D radar and lidar, 10 seeds), ASF and PV-RCNN++ (5 seeds); ACC and ALKS with L4DR
  (5 seeds, rear-end only).
- The factor multiplies the miss rate with its slopes (capped at 50%), or the spread. Means and miss durations stay as
  fitted. Values above 1x are assumed, for sensitivity.
- Lost targets are predicted. Crossing uses `lost_target_distance` `frozen_velocity`: `frozen_object` assumes the target
  drives the ego's way.
- KPIs: crash rate, median minimum gap, median minimum TTC; for crossing also the mean impact speed (no crash = 0),
  because HiDrive avoids only 14 of 36 without error.
- Rule: an error type "matters" at a level if, over cases, the mean change against no error has a 95% bootstrap interval
  (cases resampled, 10,000 times) above 0 and is at least 1 percentage point of crash rate, or for crossing at least
  1 km/h of mean impact speed. The most dangerous type is the one with the largest change at 1x; if none matters at 1x,
  at the lowest level where one does.
- Headline detector: L4DR, the only one of the two with 4D radar that has no camera. ASF and PV-RCNN++ show whether the
  ranking holds.
- Limits: esmini does not hide the bicycle behind the parked cars, so CBNAO is a 10 km/h cyclist in clear view. The fit is
  for cars, so crossing is a what-if. `size_bearing` keeps the near end in place, so a wrong length cannot move the gap:
  a small size effect is partly built in. Minimum gap and TTC only count a target in the ego's path.

Results (2026-12-06, Linux, `eb30348` with the uncommitted changes of the commit that adds this text; 0 of 70,632 runs
failed). Crash rate at 1x / 2x / 4x; no error: 0% rear-end, 61.1% crossing.

| Rear-end (132 cases) | Detection | Range | Lateral | Size | All |
|---|---|---|---|---|---|
| HiDrive, L4DR | 1.4 / 2.7 / 5.6 | 0.7 / 1.1 / 1.2 | 0 / 0.1 / 1.0 | 0 / 0 / 0 | 2.0 / 3.7 / 7.4 |
| HiDrive, ASF | 3.2 / 5.5 / 11.2 | 0.8 / 1.1 / 1.4 | 0 / 0.3 / 1.8 | 0 / 0 / 0 | 3.8 / 6.5 / 13.9 |
| HiDrive, PV-RCNN++ | 6.8 / 13.8 / 29.1 | 0.9 / 1.1 / 1.4 | 0 / 0.2 / 1.1 | 0 / 0 / 0 | 7.6 / 15.5 / 31.2 |
| ACC, L4DR | 0 / 0.2 / 0.2 | 0 / 0 / 0.2 | 0 / 0.2 / 0.2 | 0 / 0 / 0 | 0 / 0.3 / 0.5 |
| ALKS, L4DR | 0.3 / 0.3 / 1.2 | 0 / 0 / 0 | 0 / 0 / 0.2 | 0 / 0 / 0 | 0.5 / 0.3 / 1.1 |

- Rear-end, rule: detection is the most dangerous type for HiDrive and the only one that matters at 1x, with all three
  detectors. Range does not meet the rule at any level (interval touches 0). Lateral meets it at 4x with ASF and PV-RCNN++.
  ACC: none. ALKS: detection at 4x only.
- Crossing, rule: only range at 4x matters (+1.1 to +1.5 km/h mean impact speed). HiDrive brakes late without error too.
- Found after the runs: a lost target is predicted at its last speed, which is exactly right for a target that does not
  change speed. So detection has no effect in crossing, and almost none in CCRs and CCRm, by construction. The detection
  crashes come from braking lead cars.

Follow-up, written before its runs: `sensor_breakdown_vanish_ccr` and `sensor_breakdown_vanish_crossing` repeat the
detection part with the lost target gone instead of predicted. Same rule. Predicted and gone are the best and worst case
for a real tracker; report both.

Results of the follow-up (2026-12-06, `7d9fac8`, only poster and docs files changed locally; 0 of 14,472 runs failed).
Crash rate at 1x / 2x / 4x with the lost target gone:

| | Rear-end (no error 0%) | Crossing (no error 61.1%) |
|---|---|---|
| HiDrive, L4DR | 3.8 / 6.3 / 11.3 | 66.4 / 70.3 / 78.9 |
| HiDrive, ASF | 6.2 / 10.3 / 19.4 | 66.7 / 72.8 / 81.7 |
| HiDrive, PV-RCNN++ | 12.7 / 24.1 / 45.9 | 67.2 / 78.9 / 85.6 |
| ACC, L4DR | 4.5 / 6.7 / 13.3 | not run |
| ALKS, L4DR | 5.8 / 10.3 / 18.3 | not run |

- Rule: detection matters at every level, for every controller and detector, in both situations (crossing at 1x: +2.8 to
  +3.1 km/h mean impact speed). It is the most dangerous type in both situations once a lost target is gone.
- ACC and ALKS speed up when the lead car disappears: in 29 of 30 ACC and 35 of 38 ALKS crashes at 1x the ego gained more
  than 1 km/h before impact. Many are in NCAP CCRs and CCRb, where the car waits behind a stopped target until 25 s, so
  these rates depend on how long the run lasts. Do not rank the controllers on them.

Per situation (the poster grid, split after seeing the results; `experiments/plot_poster_figure.py`). HiDrive, L4DR, 1x,
extra crashes per 1,000 runs against no error:

| | CCRs | CCRm | CCRb | TASC car | Crossing |
|---|---|---|---|---|---|
| Detection, target gone | 67 | 39 | 22 | 36 | 53 |
| Detection, target predicted | 0 | 0 | 17 | 20 | 0 |
| Range | 0 | 0 | 0 | 11 | 31 |
| Lateral | 0 | 0 | 0 | 0 | 8 |
| Size | 0 | 0 | 0 | 0 | 3 |

- Few crashes per cell (4 to 29 in the rear-end cells of the first row): do not rank the situations.
- Range at 1x does not meet the rule above in either situation. Its rear-end crashes come from 2 of the 81 TASC cases, its
  crossing crashes from 4 of 36 cases that HiDrive avoids by 2 to 12 cm without error.

ACC and ALKS in crossing, written before the runs: first the 36 cases with sight and blind (as in the check table above).
If a controller gives the same crashes and impact speeds with and without sight, it does not use the cyclist: no error
runs, and it is reported as "does not react". Otherwise a new grid runs L4DR detection (predicted
and gone), range, lateral and size at 1, 2 and 4 times, 5 seeds, with the crossing rule above.

Results (2026-12-06, `a431eed` with local poster, docs and grid files; 0 of 2,736 runs failed):

- ALKS does not react to the cyclist: it hits it in 36 of 36 cases at full speed, with sight and blind. No error runs.
- ACC with sight crashes in 2 of 36, blind in 36 of 36. But **esmini's ACC sets its speed to 0 in one step when the gap is
  below 1 m** (`ControllerACC.cpp`). In 14 of the 34 avoided cases it does so from more than 4.5 m/s, about the most a car
  can stop from in 1 m at 10 m/s2. Counted as crashes, ACC crashes in 16 of 36. Never compare ACC with HiDrive here.
- `sensor_breakdown_crossing_acc`, extra crashes per 1,000 runs at 1x / 2x / 4x, as simulated:

| | Gone | Predicted | Range | Lateral | Size |
|---|---|---|---|---|---|
| ACC, L4DR, crossing | 50 / 139 / 222 | 0 / 0 / 0 | 0 / 11 / 67 | 0 / 0 / 6 | 0 / 0 / -28 |
| Instant stops counted as crashes | 39 / 133 / 178 | 0 / 0 / 0 | 22 / 44 / 61 | 22 / 39 / 56 | 17 / 22 / 0 |

  At 1x only the target gone has a 95% interval above 0, with either count.
- The same instant stop in the rear-end ACC runs: none without error, or with range, lateral or size error at 1x. With
  L4DR detection at 1x it saved 2 of 660 runs (predicted) and 21 of 660 (gone), so ACC would crash in 0.3% and 7.7%
  instead of 0% and 4.5%. The ranking of the error types stays. ALKS never brakes harder than 8.4 m/s2.

Confirmation of the poster grid, written before the runs: the five HiDrive L4DR 1x groups again with new seeds (10 to 19),
`experiments/confirm_ccr.json` and `confirm_crossing.json`.
Confirmed if, pooled over each situation, the target gone again adds crashes in all five, lateral and size add none in the
rear-end situations, and range adds none in CCRs, CCRm and CCRb. Otherwise the poster text changes.

Results (2026-12-06; 0 of 8,400 runs failed; `output/grids/confirm_ccr` and `confirm_crossing`). Crash rate in %, seeds 0 to 9
/ seeds 10 to 19:

| | CCRs | CCRm | CCRb | TASC car | Crossing |
|---|---|---|---|---|---|
| Detection, target gone | 6.7 / 6.0 | 3.9 / 2.8 | 2.2 / 3.9 | 3.6 / 3.3 | 66.4 / 67.2 |
| Detection, target predicted | 0 / 0 | 0 / 0 | 1.7 / 3.3 | 2.0 / 2.8 | 61.1 / 61.1 |
| Range | 0 / 0 | 0 / 0 | 0 / 0 | 1.1 / 1.2 | 64.2 / 66.4 |
| Lateral | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0.1 | 61.9 / 62.2 |
| Size | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 61.4 / 61.1 |

Confirmed, except that lateral error now causes 1 crash in 1,320 rear-end runs, so "none" does not hold strictly. Prediction
hardly helps in CCRb: the poster line "at most 2 added" was wrong with the new seeds and is replaced. The poster grid pools
both sets of seeds.

All errors together with the lost target gone, written before the runs: `sensor_breakdown_vanish_all`, HiDrive, L4DR, 1x, seeds
0 to 19 (`sensor_breakdown_ccr` and `_crossing` ran "all" only with the target predicted). Reported whatever comes out.

Results (2026-12-06, 0 of 3,360 runs failed), crash rate in %, next to detection alone with the target gone (20 seeds each):

| | CCRs | CCRm | CCRb | TASC car | Crossing |
|---|---|---|---|---|---|
| All together, target gone | 6.3 | 3.6 | 3.1 | 4.3 | 70.4 |
| Detection alone, target gone | 6.3 | 3.3 | 3.1 | 3.5 | 66.8 |

Rear-end: nearly all of the combined effect is the lost target. Crossing: the other errors add to it.

The same with the target predicted, 10 more seeds (`confirm_all_ccr`, `confirm_all_crossing`; 0 of 1,680 runs failed). Seeds 0 to
9 / 10 to 19 / both: CCRs 0 / 0 / 0, CCRm 0 / 0 / 0, CCRb 1.7 / 3.3 / 2.5, TASC car 2.8 / 3.7 / 3.3, crossing 64.4 / 66.9 / 65.7.
The poster shows both combined rows, 20 seeds each.

The other controllers with all errors together, written before any result was seen: `controllers_all`, ACC and ALKS, L4DR, 1x, rear-end
(81 TASC car + 51 NCAP CCR), target gone and target predicted, seeds 0 to 19. Question: does the main finding (the lost target
causes most crashes, remembering it helps) also hold for the other controllers? Expected: with the target gone both crash in about 4 to
6% of the runs, as with detection alone (ACC 4.5%, ALKS 5.8%, 5 seeds); with the target predicted in less than 1%. It holds for a
controller if predicting removes at least half of its crash runs. Reported whatever comes out.

Results (2026-12-15, Linux, `12cd49f` plus the grid file and this text, 0 of 10,560 runs failed), runs that crash of 2,640 per cell; HiDrive from the
grids above:

| | Target gone | Target predicted |
|---|---|---|
| HiDrive | 112 = 4.2% | 62 = 2.3% |
| ACC | 106 = 4.0% | 2 = 0.1% |
| ALKS | 135 = 5.1% | 11 = 0.4% |

Holds for both by the rule. The 1,320 runs shared with `sensor_breakdown_ccr` (predicted, seeds 0 to 4) have the same outcome. The low crash
rates of ACC and ALKS therefore depend on the prediction: with the target gone they crash about as often as HiDrive. For HiDrive, 95 of the 112
crash runs also crash with detection alone (same scenario and seed), 15 of the other 17 with the range error alone.

Falsification map for the closing-speed hypothesis, written 2026-12-22 before the runs: `blackout_hypothesis`, HiDrive, AEB forgets,
one forced blackout of the car ahead (new plugin `blackout`, every other error off, deterministic, one run per cell). 9 constant-speed or
standing leads (NCAP CCRs v10 to v50 and CCRm v30 to v80, impact 50%) and 2 braking leads (CCRb v50 i50, TASC 1582583), chosen from
`output/kpi_concentration/per_test.csv` by closing speed at the perfect-sensor trigger. Window start from 2.0 s before to 0.5 s after that
trigger (on the 0.1 s sensor frame) x length 0.1 to 2.0 s, both in 0.1 s steps: 5,731 runs. Questions: does the shortest blackout that causes
a crash fall as the closing speed rises (L* = TTC_trigger - v_rel / (2a))? And does April's spatial Markov detection model, weighed over this
map along each test's path, predict the crash rate of the detection-alone runs (`sensor_breakdown_vanish_ccr`) within a factor of 2?
Prediction and rules: `output/blackout_hypothesis/prediction.md`. A simulation what-if, not a crash risk on real roads. Reported whatever comes out.
Results (2026-12-22, `output/blackout_hypothesis/report.md`): 5,731 runs, 0 failed; the no-blackout runs match the perfect-sensor
runs. L* falls with closing speed (Spearman rho -0.78, 95% CI [-0.97, -0.23], 9 constant-speed tests), and the worst start is just before the trigger.
The pre-registered model fits 3 of 9 tests within 0.3 s. It fails for CCRm because the mean deceleration includes the gentle braking after the speeds match;
averaging only while closing in fits 8 of 9 (chosen after seeing the results). Step 4: April's Markov chain over the maps predicts the detection-alone runs (seeds 0-19, `sensor_breakdown_vanish_ccr`
and `confirm_ccr` vanish group) 219 of 220 runs correctly. Pooled over the constant-speed tests: 4.3 predicted, 6 observed, within the factor of 2.
The one miss is a 3.3 s loss longer than the map; counting a long loss as a crash when it covers a whole crash cell fixes it
(a rule chosen after seeing the results). Braking leads: 1.2 predicted, 5 observed (reported, not explained).

Follow-up, 2026-12-22, each rule written down before its runs in `output/blackout_hypothesis/braking_check/findings.md`.
(1) Braking-lead excess: earlier losses leave speed and gap at the trigger unchanged in all 220 runs, and an offline replay of the chain matches every logged loss.
(2) `blackout_more_seeds`: detection alone, AEB forgets, seeds 20 to 219, the same 11 tests, 2,200 runs, 0 failed. Constant-speed: 48 of 1,800 = 2.7%
(95% CI 2.0-3.5%) against 2.4% predicted. Braking leads: 14 of 400 = 3.5% (1.9-5.8%) against 2.9%. Chance explained both.
(3) Group `forgets_long` in `blackout_hypothesis`: blackouts 2.1 to 5.0 s, 8,580 runs, 0 failed. All 20 run-by-run misses were single losses longer than
2 s; with the 0.1-5.0 s map, all 2,420 detection-alone runs (seeds 0 to 219) are predicted right (73 crashes, 0 mismatches), and the pooled predictions are
2.9% and 3.2%, inside the observed intervals. These equal the post-hoc long-loss values. The braking average used only while closing in stays post-hoc.

Independent-miss comparison, 2026-12-22, written down before the runs in `output/blackout_hypothesis/braking_check/findings.md`: `blackout_iid`,
the existing `detection_spatial_iid` plugin with the L4DR fit's per-frame miss probability (no bursts), HiDrive, AEB forgets, the same 11 tests, seeds 0 to 219,
2,420 runs, 0 failed. Per frame both models use the same long-run rate; the realised Markov rate during the approach is 7 to 19% higher (lag of the chain).
Prediction from the 5 s map: 0.0045 crashes (0.0057 with the per-frame chance scaled to the Markov realised rate). Observed: 0 crashes (one-sided 95% upper bound 0.12%, used for the ratio),
against 73 of 2,420 (3.0%) with the Markov model; the map calls all 2,420 runs right. Bursts give at least 24 times more crashes at the same per-frame rate.
A simulation result with an assumed AEB that forgets, not real-road risk.


