# FN 审计与离线验证 / FN audit and offline validation

这套工具检查现有 FN 实现及保存的运行日志。它不修改 FN 参数、随机流、控制器、仿真运行器或原始实验数据，也不进行 K-Radar 拟合。参数仍是假设值，输出用于 assumed-error sensitivity analysis。

当前支持单独启用的 `detection`（IID / fixed Markov，`lost_target=vanish`）、`detection_spatial_v1` 和 `detection_spatial_iid`；控制器限于 HiDrive 与 `native_aeb`。FP、预测补偿、多个 FN 插件和混合误差配置会明确拒绝。审计不依赖当前场景注册表，因此能够读取使用旧场景 ID 的 TASC 归档。空间 IID 保留相同空间概率函数，但逐帧独立抽样；`previous_detected` 留空，不作 Markov 状态解释。

## 1. 数据流与三个不同状态

| 字段 | 含义 |
| --- | --- |
| `missed` | FN 模型内部是否处于漏检状态 |
| `eligible` | 当前目标是否进入该控制器的有效感知范围 |
| `observation_available` | 控制器接口中是否提供该目标 |

FN-only 条件下，期望关系为 `observation_available = eligible and not missed`。

- **HiDrive：**以公开桥接提供的目标流为有效范围；`valid` 是桥接 SEEN 标志。有 `observations.csv` 时额外核对导出记录。不推断控制器内部目标选择，也不人为添加与 native 相同的 FoV。
- **native AEB：**`native/perceptions.csv` 确认理想传感器范围；`controller_input.csv` 确认实际提供的目标。内部 FN 状态在视场外也会更新。FoV 进入不等于状态初始化，FoV 离开不等于恢复检出。
- `eligible=null` 代表证据缺失；`eligible=false` 代表日志确认不可用，两者不同。

## 2. 审计已有运行

从仓库根目录执行，输出必须是一个不存在的新目录，且不能位于源运行目录内：

```bash
python tools/analyze_fn.py output/fn_audit_validation_20261124/hidrive_spatial \
  --output output/fn_audits/hidrive_seed18

python tools/analyze_fn.py output/fn_audit_validation_20261124/native_spatial \
  --output output/fn_audits/native_seed18
```

也可以替换成你自己的运行目录。首次生成新的 FN 运行可使用：

```bash
python -m pipeline run configs/detection_spatial_v1_seed18.json \
  --output output/my_hidrive_fn --no-plots
python -m pipeline run configs/native_aeb_spatial_fn_seed18.json \
  --output output/my_native_fn --no-plots
```

必需输入为 `config.json`、已完成的 `summary.json`、`truth.csv` 和 `perception_applied.tsv`。CSV/TSV 同时支持 `.gz`。native 额外需要理想传感器及控制器输入日志来完成全部检查。

工具执行以下检查：

1. 时间戳是否单调、是否落在控制步上，感知帧号与帧周期是否一致。
2. 同一目标、同一感知帧的重复控制步是否保持 FN 状态、采样几何和概率一致。
3. 根据保存的配置和采样距离/角度，独立重算局部稳态概率、进入概率 `alpha`、恢复概率 `beta` 和局部平均时长。
4. 核对日志中的上一状态、条件检出概率以及由 seed、目标 ID、帧号确定的随机结果。
5. 核对 native 的理想可见性、实际删除和控制器输入，以及帧内缓存一致性。

spatial v1 的恢复概率采用与现有实现等价的表达式：

\[
\beta=\frac{\Delta_s}{T_0}\exp(-k_rx_r-k_\theta x_\theta),\qquad
\alpha=\frac{p}{1-p}\beta.
\]

`p=0` 时遵循原实现的特例 `alpha=0, beta=1`。指数项数值下溢、恢复概率变为零时，报告 `duration_unbounded=true` 和空的有限平均时长；不会输出非标准 JSON 的 Infinity。

模型原有的 `p_max=0.5` 保持不变，审计记录触顶帧数。旧配置省略的字段会按当前插件默认值补齐，并明确列出；审计通过表示记录与当前公式一致，不代表历史代码版本完全相同。

## 3. 输出与统计口径

| 输出文件 | 内容 |
| --- | --- |
| `audit.json` | 状态、配置、统计、问题、限制、输入及公开实现文件的 SHA-256 |
| `fn_frames.csv` | 每目标每感知帧一行，含内部状态、有效性、观测可用性、重算概率、初始化和漏检年龄 |
| `fn_episodes.csv` | 内部漏检段、有效范围内漏检段，以及左右边界截断标记 |
| `fn_first_detections.csv` | 每次连续有效观测区间的首次检出延迟或未检出截断记录 |

实际注入比例以**有效目标帧**为分母，而非控制步数，也非全部世界目标帧。内部状态比例另行报告。部分有效性证据缺失时，全窗口有效帧总数、实际漏检总数和比例为 `null`；已知子集统计使用 `known_...` 字段。

默认窗口截至 `summary.json.end_time_s`。HiDrive 某些日志会继续写出碰撞后的控制步，这些行被排除并计数。结束时刻之前的最后一帧仍计为一个采样帧，但它贡献的持续时间截断到实际结束时刻；`sampled_duration_s` 另存帧数乘帧周期。

漏检段的处理：

- 首帧已经漏检：`left_censored=true`，实际开始时刻未知。
- 最后仍在漏检：`right_censored=true`，包括碰撞或场景结束。
- 日志缺帧：结束旧段并标记截断；不会把缺帧解释为恢复。
- 离开有效区域：截断 **eligible** 段；内部 FN 段可继续。
- 返回有效区域时仍漏检：新 **eligible** 段标记左截断。

`complete_mean_s` 和 `complete_p95_s` 只描述观测到完整起止的段，可能存在选择偏差，不能作为无偏的总体持续时间估计。P95 使用 nearest-rank。最长观测时长包含截断段，因此可能只是实际最长持续时间的下界。

首次检出延迟相对于当前可观察的有效区间起点；`entry_observed=false` 表示未观察到从无效到有效的转换，不能宣称这是从目标真实进入时刻算起的延迟。`observation_unknown=true` 表示期间存在观测证据缺失。

退出码：

- `0 / passed`：具备所需证据，检查通过；零有效帧仍可以通过一致性检查，但报告明确说明无法评价注入 FN 效应。
- `1 / failed`：发现概率、随机序列、帧内状态或传递关系不一致。
- `2 / incomplete`：部分 native 可见性或传递日志缺失；或输入格式/配置不支持。

当前 grid 压缩流程可能删除 `native/perceptions.csv`。这样的归档仍可检查内部 FN，但不能凭缺少日志将可见性判为 false；工具返回 `incomplete`。本次没有修改 grid 保留规则。

## 4. 固定输入回放

```bash
python tools/replay_fn.py run output/my_native_fn \
  --output output/fn_replays/native_same_seed

python tools/replay_fn.py run output/my_native_fn --seed 19 \
  --output output/fn_replays/native_seed19
```

回放先审计原记录，然后直接调用现有 FN 插件。目标 ID、帧号、控制步和几何序列保持固定。

- 默认使用原 seed，逐目标帧比较 `missed`，不一致时失败。
- 指定新 seed，记录变化帧数；变化是新随机序列的结果，不是复现失败。
- 几何使用日志中的精确采样距离和方位角重建自车相对坐标；角度反算可能产生浮点舍入。因此验证的是 FN 标志重现，而不是所有浮点字段逐字节相等。
- 输入中的有效范围也被冻结。回放后的观测可用性是由 FN 状态推导的，不是新执行控制器所得结果。
- 如果原审计不完整，回放报告保留 `source_audit_status=incomplete`；它不能补出原先缺失的可见性。

运动轨迹的期望状态由

\[
q_t=(1-q_{t-1})\alpha_t+q_{t-1}(1-\beta_t)
\]

递推，历史中断时按 v1 规则重置为局部 `p`。这是固定输入条件下的理论值。闭环轨迹本身受历史漏检影响，不能把该递推值直接当成原闭环条件下的无条件统计期望。

## 5. 固定几何验证

```bash
python tools/replay_fn.py fixed \
  --config configs/native_aeb_spatial_fn_seed18.json \
  --range-m 60 --bearing-deg 0 --frames 20000 --seeds 8 \
  --output output/fn_checks/r60_a0
```

默认对 seed 0–7 各生成 20,000 个感知帧，调用现有插件，核对稳态漏检比例及两种转移频率。此模式不执行车辆或控制器，配置中的控制器名称只保留实验来源；合成目标 ID 固定为 1。

漏检比例检查考虑 Markov 自相关，而不是将所有帧误当成独立样本。转移检查使用上一帧状态对应的全部可观察转移；边界漏检段也能贡献有效转移样本。固定几何的平均漏检时长通过恢复概率估计 `Delta_s / beta_hat`。

采用六标准误差的宽容差进行随机实现检查。转移事件的期望数量不足 30 时返回 `inconclusive`（退出码 2），不能把“没有足够样本”当作通过。这个阈值是工具的验证标准，不是物理参数约束。极长时长设定应增加序列长度或 seed 数。

## 6. 测试与边界

```bash
.venv/bin/python -m unittest discover tests
```

新增测试覆盖错误日志识别、传递口径、首尾截断、FoV 进出、缺帧、帧内保持、同 seed 复现、零空间项退化、固定几何统计以及变化几何下的概率递推。原有完整测试仍运行，验证控制器只使用 HiDrive 与 native AEB。

实现位于 `pipeline/fn_audit.py`、`pipeline/fn_validation.py`，命令入口位于 `tools/`。审计阶段无需修改原生产模型、`pipeline/run.py` 和 `pipeline/results.py`。后续七组实验新增独立的空间 IID 插件，见第 8 节。原始输入只读，结果必须写入新目录。

## 7. 2026-11-24 验证记录

本次使用仓库 `.venv` 运行完整测试：92 项通过，其中新增 24 项 FN 审计与验证测试。默认系统 Python 缺少 matplotlib，完整测试应使用已有 `.venv`；这两个新命令本身只使用标准库。

实际运行日志的检查结果：

| 运行 | 内部目标帧 | 有效目标帧 | 内部漏检帧 | 实际注入漏检帧 | 同 seed 回放 |
| --- | ---: | ---: | ---: | ---: | --- |
| HiDrive spatial v1 | 104 | 104 | 10 | 10 | 全部一致 |
| Native AEB spatial v1 | 89 | 89 | 19 | 19 | 全部一致 |
| Native AEB cut-in spatial v1 | 95 | 0 | 38 | 0 | 全部一致 |
| Native AEB fixed Markov | 89 | 89 | 19 | 19 | 全部一致 |
| HiDrive IID | 201 | 201 | 31 | 31 | 全部一致 |

五份审计均无一致性问题。cut-in 的实际注入比例为 `null`，因为分母为零；不能据此认为 FN 没有效应。实际仿真沿用原场景的道路几何警告，运行状态为 `completed_with_warnings`；审计通过不表示这些场景警告已消除。

固定几何检查均使用 20,000 帧 × 8 个 seed：

| 距离、方位角 | 理论漏检比例 | 实际比例 | 理论平均时长 | 恢复概率估计的平均时长 |
| --- | ---: | ---: | ---: | ---: |
| 20 m、0° | 0.10 | 0.103906 | 0.5 s | 0.501932 s |
| 60 m、0° | 0.20 | 0.217175 | 8.0 s | 8.118224 s |
| 20 m、25° | 0.20 | 0.200812 | 2.0 s | 1.980764 s |

三组均通过考虑相关性的随机验证容差。长漏检链的有效独立样本数远小于帧数，因此不能用 IID 的标准误差判断 60 m 组的比例偏差。

HiDrive 和 native AEB 的 spatial v1 前后重复运行中，真值、车辆运动、观测、指标和 FN 日志逐字节一致；native 的控制和感知接口日志也一致。六个已有公开生产 Python 文件及预先记录的原始运行文件校验和均未改变。

本地详细记录：`output/fn_audit_validation_20261124/verification.json`。这些结果是工具验证与假设误差实验，不是实测传感器风险。

## 8. 七组小批量验证已完成（2026-11-25）

后续新增 `detection_spatial_iid` 作为空间概率与时间相关性的分离对照，现有 IID、固定 Markov 和 spatial v1 的生产行为保持一致。七组定义、12 个场景的选择依据、执行命令和最终结果见 [FN_ABLATION_SMALL.md](FN_ABLATION_SMALL.md)。

正式批量共 14,424 次，全部完成并通过 FN 审计；168 次首重复回放一致，24 对零 FN/关闭注入运行的 108 个输出表内容一致。`tools/verify_fn_ablation.py` 独立复核了保存证据与汇总，完整仓库测试现为 102 项通过。验收报告见 [independent_verification.json](../output/fn_ablation_small_20261124/independent_verification.json)。本节是后续实验状态，第 7 节保留审计工具首次验证时的 92 项测试记录。
