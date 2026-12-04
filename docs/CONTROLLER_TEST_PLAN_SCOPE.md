# Controller test plan: publication scope / 提交范围

Source / 来源：[Controller evaluation test plan](https://app.notion.com/p/Controller-evaluation-test-plan-4234f248a9b780039df7da3d98dfeb59). Page last edited 2026-11-27; reviewed for this publication on 2026-12-01.

This publication prepares the existing FN work and controller-validation infrastructure for integration. It does **not** declare the architecture frozen, all submodules merged, or the end-to-end plan completed.

本次提交整理已有 FN 工作和控制器验证基础设施，供后续集成使用。它**不表示**架构已冻结、所有 submodule 已合并或端到端 test plan 已完成。

## Included / 提交内容

| Plan need / 计划需求 | Included files / 提交内容 | Status and limits / 状态与边界 |
| --- | --- | --- |
| Fit detection on K-Radar / 检测模型拟合 | `pipeline/calibration/`, `tools/calibrate_kradar_fn.py`, `tools/report_kradar_fn.py`, calibration tests and bilingual reports | Exploratory fit and recording holdout completed; temporal mismatch remains. Not promoted to frozen simulation defaults. / 已完成探索性拟合与留出验证，尚未冻结为仿真参数。 |
| Check FN state and observation delivery / 核对 FN 状态与观测传递 | `pipeline/fn_audit.py`, `fn_validation.py`, `detection_spatial_iid.py`, audit/replay tools and tests | Separates sensor eligibility, injected misses and controller observation availability. / 区分传感器有效目标、注入漏检和控制器实际观测。 |
| Establish controller baselines / 控制器基线 | native AEB runner, Python/native bridge, controller registration, no-error/FN configs and tests | HiDrive and native AEB are the permitted validation controllers here. Native AEB is only the ReferenceDriver AEB component, not the complete ALKS controller. / 此处只验证 HiDrive 和 native AEB，后者不是完整 ALKS。 |
| Reproducible model comparisons / 可复现模型对照 | Existing grid/config migrations and FN ablation tooling | Earlier assumed-parameter sensitivity evidence and infrastructure; not the final frozen-model evaluation. / 属于历史假设参数分析及基础设施，不是最终评估。 |
| Mergeable scenario references / 可合并场景索引 | `pipeline/scenarios/scenarios.json`, category IDs, corresponding config/test updates, `.gitignore` | Registry shared; 149 local scenario pairs distributed separately. / 共享 registry，场景数据另行提供。 |
| Shared interface compatibility / 共用接口兼容 | Existing optional object-generation transport, `false_positive.py`, associated regression tests | Retained with the already-integrated bridge to avoid changing that implementation during publication. No FP experiment or FP calibration is added to this test plan. / 保留现有桥接兼容实现及回归测试，本计划不增加 FP 实验或拟合。 |

## Left local / 保留在本地

- `configs/false_positive_seed18.json`
- `configs/detection_spatial_fp_seed18.json`
- `docs/DETECTION_FALSE_POSITIVE_V1.md`
- `docs/DETECTION_FALSE_POSITIVE_DATAFLOW.md`
- `docs/HIDRIVE_FP_INTEGRATION.md`
- `pipeline/verify_fp.py`

The files above are not deleted; they are excluded from this publication. Raw `pipeline/scenarios/data/`, `pipeline/sensor-data/`, runtime builds, full output tables and `.DS_Store` files are ignored. Small aggregate fit JSON and diagnostic figures are versioned under `docs/calibration/`.

以上文件不删除，只排除出本次提交。原始场景、传感器数据、编译产物和完整输出由 `.gitignore` 排除；小型拟合 JSON 与诊断图在 `docs/calibration/` 中随代码共享。

## Plan work still outstanding / 计划尚待完成

1. **OU fitting and joint freeze / OU 拟合及联合冻结：** existing OU perturbation code is available, but this publication adds no K-Radar OU fit. FN still overpredicts held-out free-running miss rate and duration.
2. **Sensor front end / 传感器前置层：** the plan puts FoV and range before object corruption. K-Radar analysis ROI is not a sensor preset; `range_factors.json` changes range-error settings, not physical sensor range. Unified presets and sweeps remain integration work.
3. **Controller matrix / 控制器矩阵：** the plan targets HiDrive on CCR and VRU-CB, ACC on moving/braking CCR, and ALKS on CCR. Do not equate this branch's native AEB reference with a fully integrated ACC/ALKS matrix. Historical pilot runs are not certification evidence or completion of this matrix.
4. **Freeze then evaluate / 先冻结后评估：** compare no-error baselines with one frozen error model, then vary FoV/range. Do not silently substitute the exploratory 0.1 s K-Radar fit into existing 0.05 s configurations.
5. **Merge coordination / 合并协调：** the Notion page mentions `BLOCKS.md`, but that file was not found at the repository root or under the checked `docs/`, `pipeline/`, `simulation-studio/` paths in refreshed `origin/main` and `origin/feature/esmini-perception`. The page's `http://BLOCKS.md` link is not a usable GitHub file URL. No merge-complete claim is made. Parent repositories must later update their submodule commit references; the existing `esmini` gitlink is unchanged here.

The example brand-labelled FoV/range values in the plan are user-defined experiment settings, not verified product specifications. No sensor preset has been inferred from those labels.

计划中的品牌标签和 FoV/range 示例按用户定义实验设置理解，不作为已核实的产品规格，本次没有据此写入传感器预设。

## Evidence / 验证证据

- Full local suite before publication filtering: **113 tests passed**.
- Exact staged-index export after excluding the six standalone FP files: **113 tests passed** (local scenario data and built runtimes linked into the temporary checkout).
- Legacy Markov generator comparison: **800 sequences / 160,000 flags identical**.
- [Fit and validation summary / 拟合验证总结](KRADAR_FN_FIT_SUMMARY_ZH_EN.md).
- [Machine-readable calibration evidence / 标定证据](calibration/kradar_fn_corrected_20261201/verification.json).

Full integration tests require separately supplied local TASC data and built runtimes. Ignoring those files is intentional; a fresh clone alone does not provide the data or compiled controllers.
