# K-Radar FN 参数拟合总结 / FN parameter-fit summary

**2026-12-01 · corrected set 2026-11-25 · FN only · exploratory fit**

> 2026-12-04：以下为历史同类 IoU 匹配口径，不能作为项目单独 Detection 模块的标定；[新的身份关联审计](KRADAR_DETECTION_IDENTITY_20261204.md)已分离部分分类和框误差。[保留未知身份的参考参数拟合](KRADAR_DETECTION_FIT_20261204.md)现已完成，仍依赖观测模型假设，并存在数据复现偏差。
>
> These historical parameters describe class-sensitive IoU matching failures, not isolated object availability. A [subsequent reference fit](KRADAR_DETECTION_FIT_20261204.md) now retains unresolved identities using an explicit observation model. It remains assumption-dependent and does not fully reproduce the test data.

## 中文总结

已完成三个新版检测器导出的全量解析、帧/坐标/轨迹审计、一对一匹配、参数拟合与录制级留出验证。使用用户确认配套的 P3 参考标签，未混用旧 candidates，原始数据未改动。

主定义为同帧、同类、置信度 ≥0.30、旋转 BEV IoU ≥0.50。仅评估 Sedan 和 BusOrTruck，参考框中心分析区域为 x∈[0,72] m、y∈[−16,16] m、z∈[−2,7.6] m。该区域是显式分析选择，不是已确认的各检测器有效 ROI。共 75,716 个有效参考目标帧。

按新版 README，将参考帧没有候选行解释为零导出框；另外做了非空输出帧对照。FN 状态沿参考 `track_id` 构造，不使用逐框候选 ID 或新增 tracker ID；缺帧、ROI 退出和轨迹结束截断连续状态。采样周期为文档规定的 0.1 s。

58 个 recordings 固定分为 35 训练、11 验证、12 测试，对应 50,670 / 11,393 / 13,653 个有效目标帧。训练集拟合，验证集选模型，测试集只用于冻结模型评估。每个检测器完成 100 次训练 recording bootstrap、2,000 次测试 recording bootstrap，以及 100 个 seed 的自由时序模拟。

三个检测器的验证集都选择了空间 Markov。它的测试集一步条件预测优于 IID 和固定 Markov，但自由运行的漏检率仍高估约 3.86–5.03 个百分点；模拟完整漏检段均值约 0.54–0.56 s，测试数据为 0.27–0.31 s。因此当前结论是：**拟合流程已完成，但模型整体时序复现不足，参数仍为离线候选，未替换仿真默认配置。**

## English summary

The audit, one-to-one matching, parameter fitting and recording-held-out validation are complete for ASF, L4DR and PV-RCNN++ from the **2026-11-25 corrected exports**, using the user-confirmed P3 reference. No old candidate export was mixed in, and all raw inputs remain unchanged.

The primary FN definition uses same-frame, same-class matching, confidence ≥0.30 and rotated BEV IoU ≥0.50. Evaluation covers Sedan and BusOrTruck reference centres within x∈[0,72] m, y∈[−16,16] m and z∈[−2,7.6] m, yielding 75,716 eligible reference-object frames. This is an explicit analysis region; the actual detector ROIs are unavailable.

Following the new README, an absent candidate row at a reference-present frame means zero exported boxes. A separate nonempty-output-frame analysis checks this convention's effect. FN sequences follow reference track IDs, with segments broken at missing reference frames, ROI exits and track ends. Candidate IDs and the supplied tracker IDs do not define FN continuity. The documented frame period is 0.1 s.

The 58 recordings are split into 35 training, 11 validation and 12 test recordings, with 50,670 / 11,393 / 13,653 eligible object frames. Parameters use training data only; validation selects the model; the test data evaluate the frozen fits. Each detector has 100 training-recording bootstrap fits, 2,000 test-recording bootstrap samples and 100 free-running simulation seeds.

Validation selects spatial Markov for all three detectors. Its one-step test predictions improve over IID and fixed Markov, but its free-running FN fraction is too high by 3.86–5.03 percentage points. Simulated complete miss episodes average approximately 0.54–0.56 s, versus 0.27–0.31 s in the test data. **The fitting workflow is complete, but temporal reproduction remains inadequate. These are offline candidate parameters; simulation defaults have not been replaced.**

## 参数 / Parameters

| Parameter / 参数 | ASF | L4DR | PV-RCNN++ |
| --- | ---: | ---: | ---: |
| `base_miss_rate` / 基础漏检概率 | 0.085405 | 0.018407 | 0.119383 |
| `range_slope_per_m` / 距离斜率 m⁻¹ | 0.004652 | 0.005244 | 0.003868 |
| `angle_slope_per_deg` / 方位角斜率 deg⁻¹ | 0.008052 | 0.006975 | 0.005910 |
| `miss_mean_s` / 基础平均漏检时长 s | 0.588977 | 0.613691 | 0.569295 |
| `recovery_range_decay_per_m` / 距离恢复衰减 m⁻¹ | 0 | 0 | 0 |
| `recovery_angle_decay_per_deg` / 方位角恢复衰减 deg⁻¹ | 0.006138 | 0.002354 | 0.003805 |

固定值 / Fixed: `range_start_m=20`, `angle_start_deg=5`, `sensor_period_s=0.1`; `p_miss≤0.5`.

基础概率是 range≤20 m 且 |bearing|≤5° 时的模型参数，不是整个数据集的平均漏检率；`miss_mean_s` 是无空间恢复惩罚时的时长参数。三个距离恢复衰减都落在非负约束的零边界，不能据此证明真实恢复行为与距离无关。

The base rate applies at range≤20 m and |bearing|≤5°; it is not the dataset-wide FN fraction. `miss_mean_s` is the duration parameter before spatial recovery penalties. All range-recovery decay estimates reach the nonnegative boundary at zero; this does not establish that physical recovery is independent of distance.

Full-precision parameters and recording-bootstrap intervals / 完整精度参数和区间：
[report.json](calibration/kradar_fn_corrected_20261201/fit/report.json).

## 留出结果 / Held-out results

| Detector | Observed test FN / 测试 FN | Free-model expected FN / 自由期望 FN | Overestimate / 高估百分点 | Spatial test NLL |
| --- | ---: | ---: | ---: | ---: |
| ASF | 19.02% | 24.05% | 5.03 | 0.21428 |
| L4DR | 13.97% | 17.83% | 3.86 | 0.15736 |
| PV-RCNN++ | 19.86% | 24.35% | 4.49 | 0.24090 |

自由运行只使用测试几何和模型自身前一状态，不使用真实前一帧 FN。
Free rollout uses test geometry and the model's own previous state, rather than observed previous FN states.

![Held-out comparison](calibration/kradar_fn_corrected_20261201/fit/heldout_overall.png)

## 坐标与结论边界 / Coordinates and limits

- 主匹配使用 BEV，未统一修正 z。仅 PV-RCNN++ 按新 README 做 −0.70 m 的附加 3D 诊断。训练匹配对的 z 残差中位数为 ASF +0.7297 m、L4DR +0.7114 m、PV-RCNN++ +0.6957 m；前两者只是观测到的残差，没有套用旧修正。 / Primary matching uses BEV without a common z correction. Only PV-RCNN++ receives the documented −0.70 m shift in an additional 3D diagnostic. Median training-pair z residuals are +0.7297, +0.7114 and +0.6957 m respectively; the first two are observations, not applied corrections.
- 留出针对 FN 统计模型。检测器训练划分、实际 ROI、逐帧推理完成清单，以及 P3 与 PV-RCNN++ 自动标签的独立性未知。 / The holdout validates the FN statistical model. Detector training overlap, actual ROI, independent per-frame inference completeness and reference independence from PV-RCNN++ auto labels remain unknown.
- 结果依赖匹配阈值、类别和导出工作点，不能称为真实传感器风险。本轮没有 FP 拟合或闭环 AEB 标定。 / Results depend on matching, class and export operating point; they are not measured sensor-risk estimates. This round includes no FP fit or closed-loop AEB calibration.
- 后续模型修订应先在训练/验证集完成，并使用新的独立留出协议；不能反复利用本次测试集调参后仍称其为未见测试集。 / Further model revisions should use training/validation data and a new independent holdout protocol; repeatedly tuning against this test set would invalidate its unseen-test status.

## 合并与复现 / Merge and reproduction

按 [controller test-plan 提交范围](CONTROLLER_TEST_PLAN_SCOPE.md)，相关代码、测试、场景 registry、中英文文档和聚合结果快照随分支提交；独立 FP 实验配置、专题文档和专用验证脚本保留本地。149 组 `.xosc/.xodr` 场景、原始 K-Radar 数据和完整 `output/` 留在本地并由 `.gitignore` 排除；原有已跟踪场景文件取消跟踪。场景文件保持 category 子目录结构，详见 `pipeline/scenarios/scenarios.json`。

The branch includes code, tests, the scenario registry, bilingual documentation and aggregate result snapshots within the [controller test-plan publication scope](CONTROLLER_TEST_PLAN_SCOPE.md). Standalone FP experiments, topic documents and the dedicated FP verifier remain local. The 149 local `.xosc/.xodr` pairs, raw K-Radar inputs and full `output/` remain local and ignored. Previously tracked scenario files are removed from version control. Preserve the category subdirectory layout specified by `pipeline/scenarios/scenarios.json` when restoring local data.

父仓库后续合并该分支并更新相应 submodule commit 指针时，仍须单独提供本地场景/数据。此次不修改已有 `esmini` submodule 指针，也不自动执行其他仓库的 merge。

When parent repositories later merge this branch and update their submodule commit references, local scenario/data packages must still be supplied separately. This publication does not change the existing `esmini` submodule pointer or merge other repositories.

验证 / Verification: `python -m unittest discover tests` — **113 tests passed**. Legacy Markov random-stream parity is checked separately before publication. See [verification](calibration/kradar_fn_corrected_20261201/verification.json).

[详细方法与复现命令 / Detailed methods and commands](KRADAR_FN_CALIBRATION_20261201.md) · [聚合证据 / Aggregate evidence](calibration/kradar_fn_corrected_20261201/)
