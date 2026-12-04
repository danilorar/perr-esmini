# K-Radar Missing Detection Analysis

**Observed distributions, interpretation and current treatment**

Discussion report for the TME180 project · 4 December 2026

The purpose of this analysis is to obtain reference error characteristics for a general perception-error generator that can be used with different scenarios and controllers. The data are not being selected or adjusted to make a particular controller test behave as expected.

The main finding is that **a failed box match is not always a missed object**. A detector may produce a box for the correct object but assign the wrong class, position or size. These errors need to remain separate in the project's Detection, Classification, Distance and Size components.

The current analysis therefore distinguishes accepted associations, frames with no exported boxes, and unresolved object associations. It has retained **201 additional object-frames** that failed the original overlap threshold but have supporting temporal evidence. The remaining unresolved cases prevent us from claiming a fully isolated missing-detection distribution.

## 1. Data and scope

| Item | Scope used in this report |
| --- | --- |
| Data package | Corrected detector exports dated 25 November 2026, with the supplied P3 reference boxes |
| Detectors | ASF, PV-RCNN++ and L4DR, evaluated separately |
| Recordings | All 58 recordings |
| Evaluation population | The same 75,716 reference object-frames for each detector |
| Reference classes evaluated | Sedan and BusOrTruck |
| Analysis region | Reference centres with 0 ≤ x ≤ 72 m, −16 ≤ y ≤ 16 m, and −2 ≤ z ≤ 7.6 m |
| Sampling interval | 0.1 s, according to the supplied frame-index documentation |
| Exported confidence | No candidate boxes below 0.30 are available |

An **object-frame** is one reference object in one frame. Three objects in a frame provide three detection opportunities. The 75,716 observations are therefore not 75,716 independent video frames. Frames from the same object and recording are correlated.

All distributions here use the full 58-recording population. They should not be mixed with the earlier parameter-validation results based only on 12 test recordings. Pooling all recordings here is descriptive analysis, not a new held-out validation.

The analysis region is an explicit analysis choice, not a verified operating region for each detector. P3 is the provided, refined reference; its positions and dimensions are not guaranteed to be error-free. Missing candidate rows are interpreted as no exported boxes under the package README. There is no separate per-frame inference-completion manifest.

## 2. What is being counted

Three successive definitions must be kept separate:

| Definition | Rule | Interpretation |
| --- | --- | --- |
| Historical matching failure | Same frame, same class, one-to-one BEV IoU ≥ 0.50 | Mixes object absence with classification and box-geometry errors |
| Class-agnostic matching failure | Same frame and one-to-one BEV IoU ≥ 0.50, without a class requirement | Removes the same-class gate, but still depends on box overlap |
| Current association result | Class-agnostic geometry plus conservative temporal recovery of existing boxes | Retains supported low-overlap observations and explicitly marks unresolved identity |

BEV IoU measures the overlap of two boxes viewed from above: intersection area divided by their combined area. A value of 1 means identical footprints; 0 means no overlap. A low value alone does not establish that the object was not detected.

For example, a sedan represented by a truck-labelled box can be **detected with the wrong class**. A corresponding box displaced by several metres can be **detected with a large position error**, if the object association is supported. A box for another nearby object cannot be borrowed to count as a detection of the target.

![Effect of the matching definition on the unmatched rate](figures/kradar_missing_detection_20261204/01_matching_definition.png)

*Figure 1. Rates use the same denominator throughout. The final bars count all remaining unmatched object-frames, including unresolved associations; they are not a pure missing-detection rate.*

| Detector | Historical same-class rule | Ignore class | Also retain supported low-IoU boxes | Additional object-frames retained |
| --- | ---: | ---: | ---: | ---: |
| ASF | 22.32% | 19.70% | 19.59% | 81 |
| PV-RCNN++ | 22.44% | 19.53% | 19.38% | 114 |
| L4DR | 16.07% | 13.71% | 13.70% | 6 |

The class requirement has a larger aggregate effect than the conservative temporal correction. This does not mean that geometry errors are rare: the recovery rule deliberately accepts only a restricted subset with supporting evidence.

## 3. Duration distribution and temporal persistence

**This section describes the historical same-class matching labels.** It characterizes the sequences used in the previous fit, not a newly established distribution of pure object misses. The current unresolved labels cannot be silently converted into binary misses to produce an equivalent duration distribution.

### Many complete episodes are short, but a long tail matters

An episode is a consecutive sequence of unmatched frames for the same reference object. A complete episode has both an observed start and an observed recovery to a match. Its duration is the number of unmatched frames multiplied by 0.1 s.

![Historical episode lengths and estimates including unfinished episodes](figures/kradar_missing_detection_20261204/02_duration_distribution.png)

*Figure 2. Left: directly counted lengths of complete episodes. Right: estimated persistence of known-onset episodes, including valid information from episodes that end at an observation boundary. These panels have different populations and must not be interpreted as interchangeable histograms.*

| Detector | Complete episodes | Single-frame share | Mean complete duration | Estimated share reaching 2 s, with right censoring |
| --- | ---: | ---: | ---: | ---: |
| ASF | 1,951 | 53.56% | 0.295 s | 9.46% |
| PV-RCNN++ | 2,254 | 57.10% | 0.281 s | 7.84% |
| L4DR | 1,336 | 56.81% | 0.273 s | 8.86% |

About 87–89% of complete episodes end within 0.4 s. Episodes lasting at least 1 s account for only about 4–5% of complete episodes, but contribute approximately 33–35% of the unmatched frames within those complete episodes. A mean duration alone hides this difference between frequent short interruptions and less frequent persistent failures.

Observation boundaries matter. If a trajectory ends while the object is still unmatched, that is not an observed recovery. We only know that the episode lasted at least as long as the observed portion; this is **right censoring**. If the trajectory begins while already unmatched, its onset is unknown.

The right panel uses a discrete survival estimate for known-onset episodes, retaining recovery opportunities before right-censored endings. Its interpretation depends on the censoring process being sufficiently comparable. Exiting the analysis region can depend on position and matching difficulty, so these tail estimates remain diagnostic. The simple complete-episode mean is biased towards episodes that finish within the observation window.

### Adjacent frames are strongly dependent

![Historical transition and recovery probabilities](figures/kradar_missing_detection_20261204/03_temporal_dependence.png)

*Figure 3. Left: next-frame unmatched proportion conditional on the previous state. Right: recovery to a match after different lengths of an ongoing episode with known onset. Both use historical labels and pool different objects, positions and recordings.*

For ASF, the next frame is unmatched in **4.63%** of observable transitions after a matched frame, compared with **84.32%** after an unmatched frame. The historical sequence therefore cannot be represented adequately by independent random removal at each frame.

In known-onset ASF episodes, recovery after the first unmatched frame occurs in about **43%** of available opportunities. After 11 or more consecutive unmatched frames, the pooled recovery proportion is approximately **3.6%**. The other detectors show the same broad contrast.

This does not prove that elapsed duration itself causes a lower recovery probability. Difficult objects or conditions may be over-represented among long episodes. Geometry and object differences must be considered before introducing a duration-dependent model.

A high single-frame episode share and a high continuation probability are compatible: each episode is counted once in the duration histogram, whereas a long episode contributes many unmatched frames to transition statistics.

## 4. Spatial and object-class characteristics

### Range and bearing

![Spatial distributions before and after the association revision](figures/kradar_missing_detection_20261204/04_spatial_distribution.png)

*Figure 4. Dashed lines use the historical same-class rule. Solid lines use the current unmatched result after class-agnostic association and temporal recovery. Counts below the bins are the common numbers of reference object-frames. Bins include their lower bound and exclude their upper bound; the 60+ m group is limited to the analysis region.*

The range pattern is not simply “farther away means more misses”. In these pooled data, unmatched shares are higher below 20 m, lower around 20–60 m, and rise again in the farthest group. Under the current association rule, ASF's shares across these four groups are **25.32%, 16.75%, 16.02% and 21.15%**.

Sideward targets have a larger unmatched share than targets near the forward direction. For ASF, the current result rises from **10.84%** at absolute bearing below 5° to **41.50%** at 30–90°. This is a broad pattern rather than strict monotonicity in every detector and bin: L4DR has a small decrease between the 5–15° and 15–30° groups.

Bearing describes the direction of the target's position relative to the ego vehicle's forward axis, not the target's heading. Left and right bearings are pooled by absolute value. Range and bearing are related in this bounded analysis region, and each bin mixes object classes and recordings. These plots do not isolate the causal effect of either variable. The solid curves also include unresolved identity, not only confirmed absence of a detection.

### The apparent class effect changes when class is removed from matching

![Reference-class comparison under historical and current association rules](figures/kradar_missing_detection_20261204/07_reference_class_distribution.png)

*Figure 5. Groups are defined by the reference class. Historical same-class matching makes BusOrTruck look consistently worse. That conclusion does not persist across detectors under the current association rule.*

| Reference class | Object-frames | ASF current unmatched | PV-RCNN++ current unmatched | L4DR current unmatched |
| --- | ---: | ---: | ---: | ---: |
| Sedan | 62,442 | 19.37% | 19.86% | 13.90% |
| BusOrTruck | 13,274 | 20.62% | 17.17% | 12.74% |

The previous statement that buses and trucks have a higher missing-detection rate was dependent on the class-sensitive definition. It should not be carried over as a general property of object availability. Current class differences are still descriptive and mix different positions and recordings.

## 5. Current handling of classification and box errors

The raw exports have no direct detection-to-reference identity mapping. Reference track IDs are stable, but the original candidate IDs are unique per box and do not match reference IDs. Three additional tracker-ID columns are available; these provide supporting continuity evidence, not independently verified identity.

The implemented association process is:

1. **Associate boxes without a class requirement.** Use same-frame, one-to-one BEV IoU ≥ 0.50. All supplied reference classes and positions compete before the evaluation mask is applied.
2. **Find strong anchors before and after a difficult interval.** Each anchor must have IoU ≥ 0.70 and no alternative candidate or reference above the 0.50 association threshold.
3. **Check a short continuous interval.** Allow at most five interior frames. Both anchors must correspond to the same reference track, with an actual reference box and exported detection box in every interior frame. All three supplied tracker IDs must agree across the interval and be unique within each frame.
4. **Reject competition and missing evidence.** Do not reuse a box associated with another reference, override an existing association, bridge missing frames, or rely on only one anchor. Conflicting intervals are rejected.
5. **Keep the observation and its errors.** Accepted low-IoU boxes become detected observations. Their original position, dimensions, class and residual errors remain available to the corresponding error components.

The 0.70 anchor threshold and five-frame limit are conservative analysis choices fixed before this audit, not parameters tuned to a desired miss rate or controller result. No boxes are interpolated or created. No new tracker or smoothing filter is run here.

The three trackers share the same detector boxes, so agreement is not three independent confirmations. L4DR's supplied simpletrack IDs contain **4,318 rows involved in within-frame duplicate IDs**; those rows cannot support temporal recovery. The short interval requirement also means that some genuine long geometry failures will remain unresolved.

## 6. Current label distribution

![Three-way treatment of current association results](figures/kradar_missing_detection_20261204/05_current_labels.png)

*Figure 6. The current labels preserve uncertainty. The orange segment represents target-frames where the detector exported no boxes at all in that frame. It is not the total number of genuinely missed objects, which may also occur while other objects are detected.*

| Detector | Accepted association | No exported boxes in frame | Unresolved association |
| --- | ---: | ---: | ---: |
| ASF | 60,884 | 1,663 | 13,169 |
| PV-RCNN++ | 61,039 | 2,472 | 12,205 |
| L4DR | 65,345 | 1,053 | 9,318 |

The corresponding `missed` values are **false**, **true**, and **unknown**, respectively. The true value follows the export convention and confidence floor; it does not establish absence at an earlier stage of the physical sensor or detector.

An unresolved association can be a genuinely missed object, a box with a large error, or another association ambiguity. It is neither automatically accepted as a detection nor treated as a confirmed miss. Dropping these rows and reporting the remaining proportion as a full-data miss rate would change the sample composition. The calibration sequence builder now rejects unresolved labels rather than silently converting or dropping them.

## 7. Examples of observations retained despite low overlap

![Raw boxes before, during and after a low-overlap interval](figures/kradar_missing_detection_20261204/06_recovered_examples.png)

*Figure 7. Blue: supplied P3 reference. Orange: raw exported box. Each panel is centred on its reference box for display only. Supporting anchors are shown on either side of the recovered observation. These are associations supported by the implemented rule, not manually established ground truth.*

**Position example — PV-RCNN++, recording 021, reference track T0004, frame 11.** The centres differ by **2.96 m** and IoU is **0.207**. Frames 9 and 12 provide unique anchors with IoUs of 0.708 and 0.743. All required reference boxes, raw detection boxes and tracker IDs are present across the interval. Frame 11 is retained as a detected observation with its position difference intact.

**Size example — ASF, recording 009, reference track T0016, frame 340.** The exported box is **1.47 m shorter and 0.93 m narrower** than the reference, with a simultaneous 0.54 m centre difference. Its IoU is **0.463**. Frames 336 and 342 and the intervening observations satisfy the same anchor and continuity checks. The position and size differences are recorded separately.

Across the evaluation region, this treatment retains **81 ASF, 114 PV-RCNN++ and 6 L4DR object-frames**. The total of 201 is a count of observations, not independent objects or complete episodes. Across all reference classes and positions, 207 rows are recovered; six lie outside the evaluation population. All 207 have been checked against their raw rows and supporting anchors.

These differences are relative to P3. The audit does not determine how much error belongs to the detector and how much belongs to the reference.

## 8. Implications for the error generator

The earlier spatial Markov generator checks remain valid: the implementation followed its configured formulas under the tested conditions. However, **the old fitted profiles describe the historical matching definition**. They cannot be described as a completed calibration of the separate Detection component in the current architecture.

An [offline parameter fit using the revised labels](KRADAR_DETECTION_FIT_20261204.md) has now been completed for all three detectors. It retains the two-state generator and adds a separate estimation model for accepted associations, no-export frames and unresolved identities. Unknowns remain in the sequences and are summed over probabilistically; they are not converted to confirmed misses or removed from the sample. The report includes all parameter values, conditional bootstrap intervals and test-recording diagnostics.

These are assumption-dependent reference profiles. Free generation still overpredicts the unassigned share by about 3.6–5.0 percentage points on the test sample, and complete unassigned episodes are too long. The observation model has not independently established the identities of ambiguous boxes. Existing runtime defaults remain unchanged.

The next evidence needed is a targeted review of unresolved associations, especially long intervals, alongside examples where temporal recovery was accepted. This would help assess association precision and determine how much of the remaining unmatched population represents actual object absence. Any alternative association thresholds should be evaluated as sensitivity choices, not selected to improve controller outcomes.

This document describes the exported data and its association uncertainty; the linked fitting report provides the subsequent reference profiles. Controller experiments using these assumed profiles should continue to be described as **sensitivity results**, not measured sensor risk.

## 9. Verification and supporting material

The historical counts and metrics were recomputed from the stored per-frame matches for this report. Complete episode counts were checked with a separate episode scan. Current label counts and spatial/class groups were recomputed from the revised labels, retaining the same population. The class-agnostic geometric baseline matches the previous class-agnostic control row by row within the evaluation population.

The identity audit separately checked all 207 recovered rows, including raw-box presence, anchor uniqueness, continuity, three tracker IDs and one-to-one association. Raw inputs remained unchanged. The project test suite passed **135 tests**, including the identity-association checks. This report does not change model parameters or the runtime error generator.

The accompanying `figures/kradar_missing_detection_20261204/` directory contains the seven figures and the following evidence:

- [Historical full-data distributions and denominators](figures/kradar_missing_detection_20261204/historical_observed_summary.json).
- [Current association totals](figures/kradar_missing_detection_20261204/identity_summary.json) and [the frozen association protocol](figures/kradar_missing_detection_20261204/identity_protocol.json).
- [Current spatial and class aggregates, with recount checks](figures/kradar_missing_detection_20261204/report_data.json).
- [Independent recovery checks](figures/kradar_missing_detection_20261204/identity_verification.json), [example row identifiers](figures/kradar_missing_detection_20261204/identity_examples.json), and [source hashes](figures/kradar_missing_detection_20261204/source_hashes.json).
- [Project architecture and controller evaluation test plan](https://app.notion.com/p/Controller-evaluation-test-plan-4234f248a9b780039df7da3d98dfeb59).

To regenerate the figures and aggregates in the project workspace, with the audited local outputs available:

```bash
MPLCONFIGDIR=/private/tmp/tme180-matplotlib .venv/bin/python \
  tools/report_kradar_missing_detection.py \
  --assets docs/figures/kradar_missing_detection_20261204
```

When sharing this Markdown file, keep the accompanying `figures` directory in the same relative location so that the images and evidence links remain available.
