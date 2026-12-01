# 七组 FN 小批量验证 / Seven-condition FN pilot

本实验在目标列表层研究 FN 的空间概率与时间连续性，使用 HiDrive 和 esmini native AEB。参数为假设值，结论属于选定 TASC 场景下的 sensitivity analysis。FP 不在本次 scope 中。本 pilot 早于新版 K-Radar 拟合，不能当作冻结参数后的最终 controller test plan 结果；最新拟合状态见 [中英文总结](KRADAR_FN_FIT_SUMMARY_ZH_EN.md)。

**完成状态（2026-11-25）：14,424/14,424 次主运行完成，运行失败和 FN 审计失败均为零。** 批量目录沿用启动日期 `output/fn_ablation_small_20261124/`。[批量验收](../output/fn_ablation_small_20261124/verification.json)与[独立复核](../output/fn_ablation_small_20261124/independent_verification.json)均通过；结果及解释见文末。

## 实验条件

| 组别 | 漏检比例 | 时间结构 | 插件 |
| --- | --- | --- | --- |
| R | 0 | 无注入参考，零概率门控保留审计日志 | spatial v1，基础概率和所有空间项为零 |
| A | 固定 10% | IID | detection / iid |
| B | 固定 10% | Markov，平均漏检 0.5 s | detection / markov |
| C | 空间概率 | IID | detection_spatial_iid |
| D | 空间概率 | Markov，平均漏检固定 0.5 s | spatial v1，恢复衰减为零 |
| E | 空间概率 | 空间持续性 | spatial v1 完整模型 |
| F | 固定 10% | 空间持续性 | spatial v1，概率斜率为零 |

所有组控制步为 0.01 s，感知周期为 0.05 s。空间概率使用：

\[
p(r,\theta)=\min\{0.5,0.1+0.0025(r-20)_++0.005(|\theta|-5)_+\}.
\]

E、F 的平均连续漏检时长使用：

\[
T(r,\theta)=0.5\exp\{(\ln2/10)(r-20)_++(\ln2/10)(|\theta|-5)_+\}.
\]

距离以米、角度以度计。保持现有 50% 上限和指数持续时间，不引入饱和函数、Logistic、Kalman filter 或新的状态恢复策略。

C 使用与原 IID 完全相同的 seed/frame/object-ID 随机流；当空间概率斜率为零时，逐帧退化为原 IID。每个感知帧只抽样一次，帧内缓存结果，`previous_detected` 留空。C 的平均连续漏检时长不是 0.5 s；固定几何下由 `sensor_period_s/(1-p)` 决定。R 额外与 `errors=[]` 的真正关闭注入运行比较车辆运动、真值、安全指标和 native 接口日志。

## 场景预检与选择

先对当前 149 个 TASC 场景、两个控制器执行 R 基准，共 298 次。预检全部完成，运行失败为零；16 个控制器运行对应 8 个初始接触场景，单独排除。初始接触没有有效干预窗口，不强行进行完整 FN 时序审计。

主批量候选要求两种控制器均无 t=0 接触，且各有至少 40 个有效目标帧。共有 123 个场景满足，另外 26 个不满足。选择只使用基准表现和几何覆盖，不使用 FN 处理组结果。

选择顺序为：保留原三个场景；覆盖两种控制器基准碰撞与否的组合；包含四个 car–cyclist 场景；再补充两种控制器均有较多角度项激活帧的场景。TASC 的 car–cyclist 是场景分类，不据此更改源文件中编码的检测类别。

| 场景 | 类别 | HiDrive 有效帧 / 角度激活帧 | Native 有效帧 / 角度激活帧 | 无 FN 碰撞：HiDrive / Native |
| --- | --- | ---: | ---: | --- |
| 1549178 | car–car | 201 / 0 | 200 / 0 | 否 / 否 |
| 1554254 | car–car | 201 / 0 | 200 / 0 | 否 / 否 |
| 1554431 | car–car | 110 / 0 | 103 / 0 | 是 / 是 |
| 1593357 | car–car | 201 / 95 | 101 / 101 | 否 / 是 |
| 1554559 | car–cyclist | 90 / 79 | 93 / 85 | 是 / 否 |
| 1588450 | car–cyclist | 89 / 89 | 94 / 94 | 是 / 是 |
| 1559558 | car–cyclist | 201 / 94 | 92 / 88 | 否 / 是 |
| 1555622 | car–cyclist | 90 / 90 | 81 / 81 | 是 / 是 |
| 1580468 | car–car | 201 / 111 | 200 / 111 | 否 / 否 |
| 1573661 | car–car | 104 / 104 | 87 / 87 | 是 / 是 |
| 1604659 | car–car | 101 / 101 | 67 / 67 | 是 / 是 |
| 1600039 | car–car | 201 / 62 | 200 / 57 | 否 / 否 |

角度激活指有效目标帧中绝对方位角大于 5°。前三个场景提供历史衔接，其余九个提供角度项覆盖。基准碰撞数为 HiDrive 6/12、native AEB 7/12。

预检证据：`output/fn_ablation_preflight_20261124/preflight.json`、`selection.json`；冻结后的正式配置：`experiments/fn_ablation_small.json`。

## 随机重复与运行数量

- R 每个场景、控制器运行一次，共 24 次。
- A–F 各用 100 个重复，共 `12 × 2 × 6 × 100 = 14,400` 次。
- 主批量合计 **14,424 次**；另有 24 次关闭注入的 R 等价性验证，不计为新的处理组。
- 一场景、两重复的七组联调共 26 次，在正式批量之前通过。

每个重复的实际 seed 由 `SHA256("tme180-fn-ablation-v1:<scenario>:<replicate>")` 的前四字节取低 31 位得到，并检查碰撞。相同场景、重复编号的六个随机组和两种控制器共享 seed；不同场景使用不同流。R 无随机漏检，用 seed 0。

这是新批次的显式 seed 映射，不改变已有插件的随机数规则。`seed_map.csv` 保存映射。相同 seed 并不意味着 IID 和 Markov 使用同一逐帧 uniform 序列，也不保证闭环轨迹相同。

## 执行命令

从仓库根目录运行；输出应使用新的目录：

```bash
.venv/bin/python tools/run_fn_ablation.py preflight \
  --output output/my_fn_preflight --workers 8

.venv/bin/python tools/run_fn_ablation.py select \
  --preflight output/my_fn_preflight \
  --output experiments/my_fn_pilot.json --count 12 --repetitions 100

.venv/bin/python tools/run_fn_ablation.py run experiments/my_fn_pilot.json \
  --output output/my_fn_pilot --workers 8

.venv/bin/python tools/verify_fn_ablation.py output/my_fn_pilot

MPLCONFIGDIR=/private/tmp/tme180-fn-matplotlib \
  .venv/bin/python tools/plot_fn_ablation.py output/my_fn_pilot
```

也可直接运行已固定的 `experiments/fn_ablation_small.json`。重复运行同一命令时，仅接受计划、公开输入校验和、配置和已保存证据均一致的完成记录。未完成目录会被保留并报错，不自动覆盖原运行。

专用批量入口直接调用现有 `pipeline.run`。它保留压缩后的 `truth.csv`、`perception_applied.tsv`、`observations.csv`、控制与指标表，以及 `native/perceptions.csv`；随后逐次执行 FN 审计。只清理本批量新建运行目录中的回放二进制等非审计产物，不使用旧 grid 的默认压缩清理规则。

## 验收与产物

| 产物 | 用途 |
| --- | --- |
| `manifest.json` | 固定实验计划、公开代码和场景输入校验和 |
| `seed_map.csv` | 场景、重复编号、实际 seed |
| `runs/` | 每次运行的配置、结果、版本和压缩后的审计输入 |
| `audits/` | 每次 FN 审计、逐帧/漏检段/首次检出表；首个重复的回放检查 |
| `receipts/` | 完成记录与证据校验和，供安全续跑检查 |
| `results.csv` | 逐次运行的闭环结果和 FN 统计 |
| `scenario_summary.csv` | 每场景、控制器、组的汇总 |
| `paired_comparisons.csv` | B–A、C–A、D–C、F–B、E–D、E–F，以及各随机组相对 R 的配对差值 |
| `overall_summary.csv` | 选定 12 场景的描述性总体结果 |
| `zero_gate_parity.json` | 24 组 R 与关闭注入的等价性检查 |
| `verification.json` | 运行覆盖、审计、回放、基准一致性的总验收 |
| `independent_verification.json` | 不导入批量生产代码，独立核验证据、重算汇总与配对区间 |
| `collision_heatmap.png` | 两个控制器分开的逐场景碰撞比例；标明每组重复数 |

验收要求覆盖恰好 14,424 个唯一运行键；全部仿真完成；每次 FN 审计通过；每场景、控制器、组的首个重复回放通过（共 168 次）；R 与关闭注入的比较全部一致。已有道路几何警告单独记录，`completed_with_warnings` 不计作运行失败，也不宣称场景警告已经消除。

## 解释边界

1. 比较在同一控制器、同一场景和同一重复编号内进行。HiDrive 和 native AEB 的感知范围、基准碰撞率不同，不用总体碰撞率直接评判控制器优劣。
2. 每组同时报告实际注入漏检比例。D 与 E 的局部稳态概率函数相同，但闭环轨迹和状态持续性会改变实际比例；不能把差值全解释为持续时间的因果效应。
3. `pooled_miss_fraction` 以所有有效目标帧为分母；总体碰撞比例则是所选场景的等权平均，两者统计权重不同。
4. 配对碰撞差值的 95% 区间使用每个固定场景内的 seed 配对 bootstrap（2,000 次，固定统计随机种子）。这是逐项区间，未作多重比较调整。全零差值时 bootstrap 会退化，因此另存退化标记和零不一致对数的单侧二项上界；100 对全一致不能证明真实差异为零。
5. 制动延迟仅在双方都制动的配对中计算，碰撞速度差仅在双方都碰撞时计算，分母单独列出。未制动和零有效帧次数另行报告，不作零值填补。
6. 这 12 个场景按覆盖选取，不是随机抽取的道路交通样本，不能外推为现实事故率。当前只固定 `p0=0.1`、`T0=0.5 s`，其他概率/时长扫描属于下一阶段。

## 已完成结果（2026-11-25）

以下数值来自 [overall_summary.csv](../output/fn_ablation_small_20261124/overall_summary.csv)。碰撞比例为这 12 个场景的等权平均；实际漏检比例使用有效目标帧合并后的分母。R 每个控制器 12 次，A–F 每组、每个控制器各 1,200 次。

| 组别 | HiDrive 碰撞比例 | HiDrive 实际漏检比例 | Native AEB 碰撞比例 | Native AEB 实际漏检比例 |
| --- | ---: | ---: | ---: | ---: |
| R：零 FN | 50.00% | 0.00% | 58.33% | 0.00% |
| A：固定 IID | 50.08% | 10.08% | 59.08% | 10.10% |
| B：固定 Markov | 53.08% | 9.45% | 61.08% | 9.37% |
| C：空间 IID | 50.08% | 12.27% | 59.25% | 12.42% |
| D：空间概率、固定持续性 | 53.33% | 11.60% | 61.33% | 11.62% |
| E：空间概率与持续性 | 53.50% | 11.93% | 61.75% | 12.08% |
| F：固定概率、空间持续性 | 53.42% | 9.51% | 61.00% | 9.43% |

![Selected TASC scenario collision fractions](../output/fn_ablation_small_20261124/collision_heatmap.png)

### 这轮实验说明了什么

1. **当前设定下，IID 改为固定 Markov 的总体变化较大。** B–A 的碰撞比例差为 HiDrive **+3.00 个百分点**、native AEB **+2.00 个百分点**。配对中分别有 37/1、32/8 对表现为仅 B 碰撞 / 仅 A 碰撞。B 的实际漏检比例反而略低，因此总漏检比例一个指标不足以解释闭环结果；仍不能把有限场景中的差值解释为普适效应。
2. **本轮空间概率增量对总体碰撞指标的影响较小。** C–A 为 HiDrive 0、native AEB +0.17 个百分点。HiDrive 的 1,200 对碰撞标志完全一致，但这并不意味着逐帧感知、制动和碰撞速度都一致，更不能证明模型等价。
3. **总体差值可能掩盖局部变化。** E–D 总体为 HiDrive +0.17、native AEB +0.42 个百分点；在 native AEB 的 cyclist 场景 1554559 中，D 为 12/100、E 为 18/100，配对差 +6 个百分点，逐场景 95% bootstrap 区间为 −3 至 +15 个百分点。该场景有 14 对仅 E 碰撞、8 对仅 D 碰撞，不能由总体净差很小就判断空间持续性没有作用。
4. **必须区分新增碰撞与原本已碰撞的严重程度。** E 相对 R，在两控制器各自基准可避免碰撞的场景中，分别产生 42/600（HiDrive，6 个场景）和 41/500（native AEB，5 个场景）次新增碰撞。场景 1554431 在所有组均碰撞；E 相对 R 的平均碰撞时 ego 速度差仍为 HiDrive **+5.43 km/h**、native AEB **+3.70 km/h**，各 100 对。此处为 ego 速度，不是碰撞相对速度或 delta-v。
5. **先保留七组作为结构对照，再做参数筛查。** 下一阶段优先扫描 `T0=0.1/0.5/1.0 s`，以及持续时间距离翻倍尺度 `Lr=∞/40/20/10 m`；先在固定轨迹回放中检查漏检段与实际比例，再在本轮敏感场景上闭环复核。具体参数仍为探索设定，不是 K-Radar 拟合结果；这部分尚未运行。

逐场景数值见 [scenario_summary.csv](../output/fn_ablation_small_20261124/scenario_summary.csv)，完整配对分母、条件制动/碰撞速度差和区间见 [paired_comparisons.csv](../output/fn_ablation_small_20261124/paired_comparisons.csv)。上述总体百分点差为描述性结果，不使用逐场景区间拼接成总体显著性结论。

### 验收证据与剩余限制

| 检查 | 已验证结果 |
| --- | --- |
| 主批量覆盖 | 14,424 个唯一运行，缺失和重复均为 0 |
| 运行 / FN 审计 | 运行失败 0；14,424 次 FN 审计通过；零有效帧运行 0 |
| 固定轨迹同 seed 回放 | 每场景、控制器、组的首个重复，共 168 次通过 |
| R 与关闭注入一致性 | 24 对运行、108 个运动/真值/指标及 native 接口表，解压内容逐字节一致 |
| 独立完整性复核 | 59 项公开输入、108,348 项保存证据校验和一致 |
| 独立统计复核 | 1,200 个 seed 映射、168 行场景汇总、14 行总体汇总、288 行配对比较及区间一致 |
| 验收工具反例 | 重复运行、改动 seed、公开输入校验和不一致均被拒绝 |
| 原模型回归 | 与前一审计阶段比较，HiDrive/native spatial 共 13 个输出文件内容一致 |
| 仓库测试 | `.venv/bin/python -m unittest discover tests`：102 个测试通过 |

独立验收读取保存的审计报告并检查其输入证据，没有再次逐帧运行全部 FN 审计；168 次回放是首重复覆盖检查，不是 14,424 次闭环重跑。公开输入校验和应与正式批量 manifest 一致，否则验收拒绝通过；早期 26 次联调使用更早版本的批量工具，其历史通过记录不代表可在当前代码下直接续跑。

**道路几何警告仍存在。** 全部 14,424 次运行均记录了 esmini 道路几何警告，状态为 `completed_with_warnings`；没有将它们记为运行失败，也没有修复 TASC 道路输入。结论适用于当前保存的场景与运行条件，不能表述为无警告的场景验证或真实传感器风险。

更多证据：[工具反例检查](../output/fn_ablation_small_20261124/verifier_negative_checks.json)、[单元测试日志](../output/fn_ablation_small_20261124/unit_tests.log)、[原模型回归检查](../output/fn_ablation_legacy_parity_20261124/verification.json)。
