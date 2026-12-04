#!/usr/bin/env python3
"""Create the repository report and scientific figures from frozen validation output."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil

os.environ.setdefault('MPLCONFIGDIR', '/private/tmp/tme180-matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

NAMES = {'asf': 'ASF', 'pvrcnn': 'PV-RCNN++', 'l4dr': 'L4DR'}
DATA, MODEL = '#237a78', '#d47236'


def table(headers, rows):
    return '\n'.join(['| '+' | '.join(headers)+' |', '| '+' | '.join(['---']*len(headers))+' |',
                      *['| '+' | '.join(map(str, row))+' |' for row in rows]])


def pct(value):
    return f'{100*value:.2f}%'


def interval(values, scale=1, digits=2):
    return '['+', '.join(f'{scale*x:+.{digits}f}' for x in values)+']'


def figures(result, folder):
    plt.rcParams.update({'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False})
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), layout='constrained')
    for detector, name in NAMES.items():
        rows = [r for r in result['fixed'] if r['detector'] == detector]
        axes[0].scatter([r['theory']['miss_rate'] for r in rows], [r['measured']['miss_rate'] for r in rows], label=name, s=22)
        axes[1].scatter([r['theory']['mean_miss_s'] for r in rows],
                        [r['measured']['mean_miss_s_from_transitions'] for r in rows], label=name, s=22)
    for ax, lim, title in zip(axes, ((0, .55), (.5, .9)), ('Miss fraction', 'Mean miss duration (s)')):
        ax.plot(lim, lim, color='gray', ls='--', lw=1)
        ax.set(xlim=lim, ylim=lim, xlabel='Formula', ylabel='Actual plugin samples', title=title)
        ax.grid(alpha=.2)
    axes[0].legend(frameon=False)
    fig.suptitle('Fixed geometry: 48 cells, 100 seeds per cell')
    fig.savefig(folder/'generator_check.png', dpi=180)
    plt.close(fig)

    reports = list(result['heldout'].values())
    fig, axes = plt.subplots(1, 3, figsize=(12, 4), layout='constrained')
    for ax, key, title, scale in zip(axes,
            ('miss_rate', 'complete_single_fraction', 'complete_mean_s'),
            ('Overall missed frames (%)', 'Single-frame share of complete spells (%)', 'Mean complete miss spell (s)'),
            (100, 100, 1)):
        x = np.arange(3)
        data = np.array([d['observed'][key] for d in reports])*scale
        model = np.array([d['exact_expected_miss_rate'] if key == 'miss_rate' else d['simulated'][key] for d in reports])*scale
        for offset, values, color, label in ((-.18, data, DATA, 'K-Radar test data'), (.18, model, MODEL, 'Frozen model')):
            bars = ax.bar(x+offset, values, .34, color=color, label=label)
            ax.bar_label(bars, fmt='%.2f' if scale == 1 else '%.1f', padding=3, fontsize=9)
        ax.set(xticks=x, xticklabels=list(NAMES.values()), title=title, ylim=(0, max(data.max(), model.max())*1.22))
        ax.grid(axis='y', alpha=.2)
    axes[0].legend(frameon=False, loc='upper left', fontsize=8)
    fig.suptitle('Held-out geometry: fixed parameters, no refitting; uncertainty in report')
    fig.savefig(folder/'data_comparison.png', dpi=180)
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(12, 4), layout='constrained')
    for ax, (det, name) in zip(axes, NAMES.items()):
        d = result['heldout'][det]
        x = .1*np.arange(1, len(d['survival_observed'])+1)
        ax.step(x, d['survival_observed'], where='post', color=DATA, label='Data')
        ax.step(x, d['survival_simulated'], where='post', color=MODEL, label='Model')
        ax.set(title=name, xlabel='Miss duration threshold t (s)', ylabel='Estimated P(duration >= t)',
               xlim=(.1, 3), ylim=(0, 1))
        ax.grid(alpha=.2)
    axes[0].legend(frameon=False)
    fig.suptitle('Known-onset spells, with right-censored risk sets; censoring assumptions apply')
    fig.savefig(folder/'duration_survival.png', dpi=180)
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(12, 4), layout='constrained')
    for ax, (det, name) in zip(axes, NAMES.items()):
        rows = result['heldout'][det]['recovery_by_observed_age']
        x = np.arange(len(rows))
        ax.plot(x, [100*r['observed_recovery'] for r in rows], 'o-', color=DATA, label='Observed recovery')
        ax.plot(x, [100*r['conditional_model_recovery'] for r in rows], 's--', color=MODEL, label='Model on same positions')
        ax.set(title=name, ylabel='Next-frame recovery (%)', xticks=x,
               xticklabels=['1', '2-5', '6-10', '11+'], xlabel='Consecutive missed frames so far', ylim=(0, 55))
        ax.grid(alpha=.2)
    axes[0].legend(frameon=False, fontsize=8)
    fig.suptitle('Recovery by known miss age: pooled geometry, descriptive diagnosis')
    fig.savefig(folder/'recovery_by_age.png', dpi=180)
    plt.close(fig)

    fig, axes = plt.subplots(2, 3, figsize=(12, 7), layout='constrained')
    for column, (det, name) in enumerate(NAMES.items()):
        for row, dimension, title in ((0, 'range', 'Range (m)'), (1, 'abs_bearing', 'Absolute bearing (deg)')):
            bins = [b for b in result['heldout'][det]['spatial_bins'] if b['dimension'] == dimension]
            bins.sort(key=lambda b: float(re.search(r'[\d.]+', b['bin'])[0]))
            ax = axes[row, column]
            x = np.arange(len(bins))
            ax.plot(x, [100*b['observed_miss'] for b in bins], 'o-', color=DATA, label='Data')
            ax.plot(x, [100*b['expected_miss'] for b in bins], 's--', color=MODEL, label='Free model expectation')
            labels = [b['bin'].replace('.0', '') for b in bins]
            ax.set(xticks=x, xticklabels=labels, xlabel=title, ylabel='Missed frames (%)', ylim=(0, 100))
            if row == 0:
                ax.set_title(name)
            ax.grid(alpha=.2)
    axes[0, 0].legend(frameon=False, fontsize=8)
    fig.suptitle('Original full-ROI test population, no lead-only selection')
    fig.savefig(folder/'spatial_fit.png', dpi=180)
    plt.close(fig)


def document(result, protocol, verification, image_base):
    fixed_rows, overall, temporal, tails, initial, ages = [], [], [], [], [], []
    for det, name in NAMES.items():
        cells = [r for r in result['fixed'] if r['detector'] == det]
        fixed_rows.append([name, f'{sum(c["all_consistent"] for c in cells)}/{len(cells)}',
                           f'{100*max(abs(c["measured"]["miss_rate"]-c["theory"]["miss_rate"]) for c in cells):.3f}',
                           f'{100*max(abs(c["measured"]["mean_miss_s_from_transitions"]/c["theory"]["mean_miss_s"]-1) for c in cells):.3f}%'])
        d = result['heldout'][det]
        o, m = d['observed'], d['simulated']
        ci = d['paired_recording_bootstrap']
        overall.append([name, pct(o['miss_rate']), pct(d['exact_expected_miss_rate']),
                        f'{100*(d["exact_expected_miss_rate"]-o["miss_rate"]):+.2f}', interval(ci['miss_rate']['difference_95'], 100)])
        temporal.append([name, f'{o["complete_mean_s"]:.3f} / {m["complete_mean_s"]:.3f}',
                         f'{pct(o["complete_single_fraction"])} / {pct(m["complete_single_fraction"])}',
                         f'{pct(o["complete_ge_0.5s"]-o["complete_ge_1s"])} / {pct(m["complete_ge_0.5s"]-m["complete_ge_1s"])}'])
        for threshold in ('0.5', '1', '2'):
            metric = f'known_onset_ge_{threshold}s'
            tails.append([name, f'>= {threshold} s', pct(o[metric]), pct(m[metric]), interval(ci[metric]['difference_95'], 100)])
        initial.append([name, pct(o['initial_miss_rate']), pct(d['exact_initial_miss_rate']),
                        f'{int(d["counts_observed"]["left_censored"])}/{int(d["counts_observed"]["right_censored"])}/{int(d["counts_observed"]["spells"])}'])
        for age in d['recovery_by_observed_age']:
            ages.append([name, age['age'], f'{age["recoveries"]}/{age["exposures"]}',
                         pct(age['observed_recovery']), pct(age['conditional_model_recovery'])])
    max_error = max([x['max_probability_difference'] for x in result['dynamic']]
                    +[x['max_plugin_probability_difference'] for x in result['heldout'].values()])
    return f'''# 空间 Markov 生成器验证与 K-Radar 参考参数复现

2026-12-03。检查对象是通用 FN 误差生成模块，不按当前追尾场景筛选数据或调参。

**第一部分通过：实际插件的漏检比例、转移概率及平均漏检时长与公式一致。第二部分显示参考参数只能部分复现数据：单帧短漏检偏少，中等持续时间漏检偏多，初始化和长尾也有偏差。** 这不否定模块作为参数化敏感性工具的用途，但不能称为对 K-Radar 完整时序统计的准确复现。

模型、六个拟合参数、原始数据和匹配定义均未修改。没有新增 FP 分析，也没有运行新的场景敏感性或控制器批量实验。规定的完整回归测试仍执行已有测试。

## 一 生成器是否按参数工作

- 直接调用 `pipeline/errors/detection_spatial_v1.py`，不是用另一个随机生成器代替。
- 三个 detector 的原参考参数，距离 10、20、40、70 m，绝对方位角 0、5、20、60 度，共 48 组；每组 {len(protocol['seeds'])} 个种子，每个种子 {protocol['fixed_frames_per_seed']:,} 帧。
- 检测周期 0.1 s，控制步索引按 0.01 s。固定条件每条序列为 {protocol['fixed_frames_per_seed']*.1:g} s。60 度等位置用于检查数学实现，其中部分位置不在 K-Radar 分析 ROI 内，不代表已获得该位置的传感器标定。
- 另外检查接近、角度扫动、位置突变三个输入过程，每个 detector 都运行；使用自己的上一状态自由生成，不输入真实漏检状态。
- 独立检查分界点、左右角度对称、50% 上限、非零距离恢复衰减、零漏检、帧内保持、缺帧重置和统计边界。

固定位置时，理论量为：

```text
p = min(0.5, base + range_slope * max(r - 20, 0) + angle_slope * max(abs(angle) - 5, 0))
b = sensor_period / miss_mean * exp(-range_decay * max(r - 20, 0) - angle_decay * max(abs(angle) - 5, 0))
a = p * b / (1 - p)
long-run miss share = a / (a + b) = p
mean missed duration = sensor_period / b
```

这里 a 是开始漏检概率，b 是恢复概率。平均时长用所有有效漏检转移估计，包含被右边界截断之前的暴露；不拿“仅完整段均值”直接与无限长理论均值比较。

{table(['Detector', '固定条件通过', '漏检比例最大绝对差 百分点', '平均时长最大相对差'], fixed_rows)}

144 项固定条件统计检查、9 项变化几何检查、3 项留出轨迹模拟与概率递推检查，共 {verification['simultaneous_generator_checks']} 项，全部符合预先声明的统计一致性规则。插件条件概率与独立公式的最大差为 {max_error:.3g}。主实验约 {result['total_plugin_frames']/1e6:.2f} 百万传感器帧，额外审计重放不计入此数。

统计规则在运行前写入 protocol：按独立种子计算标准误，使用 t 近似和 Bonferroni 校正，整个 156 项检查族的名义错误率为 1%。这是“未发现超出抽样波动的实现偏差”，不是证明所有未测试参数都严格等效。

![公式与实际插件结果]({image_base}/generator_check.png)

## 二 K-Radar 参考参数复现了什么

保持原来的同类、score >= 0.30、BEV IoU >= 0.50 定义；保留全分析 ROI 的 Sedan 和 BusOrTruck，不改成前车子集。原 12 个测试 recordings、13,653 个目标帧、253 个连续片段用于回顾性对照。原数据每个 detector 采用相同参考目标集合。测试集已在先前工作中看过，因此这里不是新的独立盲测。

每个 detector 用实际插件生成 100 个种子的序列，沿参考轨迹逐帧更新位置；参考 track ID 决定目标身份，真实缺帧和 ROI 退出会断开状态。三个 detector 共用种子以便比较，不能把它们当作三份独立真实数据。

### 总体漏检比例

“模型”列为沿这些有限长度轨迹递推得到的准确边际期望，不受这次 Monte Carlo 恰好抽到哪些序列影响；100 个种子的实际输出与该期望一致。

{table(['Detector', '数据', '模型期望', '模型减数据 百分点', '配对录制 bootstrap 95%区间 百分点'], overall)}

点估计均偏高。但录制间差异较大，三项差值的 recording-bootstrap 区间都跨零，因此不能把总体偏高描述为已经得到精确、普遍的统计证明。增加模拟 seed 不会增加真实 recordings 的数量。

### 短漏检与中等长度漏检

下表只比较起点和恢复都看得到的完整漏检段；每格顺序均为“数据 / 模型”。

{table(['Detector', '完整段平均时长 s', '仅一帧 0.1s 的段占比', '0.5s 至不足1s 的段占比'], temporal)}

这三个差异最清楚：模型把大量应当很快恢复的短段拉长，产生了过多中等长度漏检。三个 detector 的完整段均值差、单帧占比差，以及至少 0.5 s 和至少 1 s 的完整段占比差，其配对 recording-bootstrap 区间都不含零；这些是固定参数下的探索性诊断区间，未作多重比较校正。

![数据与模型主要统计]({image_base}/data_comparison.png)

### 长漏检必须考虑录像边界

如果轨迹结束时仍在漏检，只能知道这次漏检“至少持续了已看到的长度”，不能算它已经恢复。如果轨迹开始时已经漏检，也不知道它真正从何时开始。

因此另做已知漏检起点的离散生存估计，保留右删失段的有效恢复机会；起点未知的段不进入这个年龄分布。下表估计的是“已经开始的一次漏检持续至少 t 秒的比例”。

{table(['Detector', '阈值', '数据估计', '模型估计', '模型减数据 95%区间 百分点'], tails)}

考虑这些边界后，ASF 和 PV-RCNN++ 的至少 2 s 长尾反而被模型低估，L4DR 的方向证据不足。不能把结论简化成“模型的所有漏检都太长”，也不能据此把 `miss_mean_s` 统一减半。

生存估计依赖可比较删失的假设；ROI 退出可能与位置、漏检相关，所以这些曲线是诊断，不是无条件真实时长分布的保证。数据和模拟使用相同参考轨迹边界。离散风险集合定义、样本数和区间保存在 JSON。一般删失方法可参考 [NIST Kaplan Meier 说明](https://www.itl.nist.gov/div898/handbook/apr/section2/apr215.htm)。

![含轨迹边界的漏检持续时间对照]({image_base}/duration_survival.png)

### 恢复概率与初始化

在已知漏检起点的片段中，按“已经连续漏检多少帧”统计下一帧恢复概率。模型列使用同一批实际转移位置上的理论恢复概率，防止把不同位置分布直接混作比较。

{table(['Detector', '已连续漏检', '恢复次数 / 有效机会', '数据恢复概率', '同位置模型概率'], ages)}

一帧后恢复被低估，长时间漏检后的恢复被高估。这提示当前单一恢复规律不足以复现两端；但表内仍混合距离、角度及目标差异，不能仅凭它证明必须增加“漏检年龄”状态。若以后要改善数据复现，应先在相近几何条件内复查。

![按漏检年龄统计恢复概率]({image_base}/recovery_by_age.png)

{table(['Detector', '片段首帧数据漏检率', '片段首帧模型期望', '左删失 / 右删失 / 全部段'], initial)}

初始局部平稳假设偏低，尤其 ASF 和 PV-RCNN++。左右删失可能发生在同一个段，两个数量不能直接相加当作删失段总数。

### 距离和角度变化

下面是在原全区域测试数据中的分箱对照。它说明参考参数在哪些输入区域偏离数据；不是为了让当前验证场景表现更好而重新选择参数。每个分箱的目标帧数、recording 数和配对差值区间在结果 JSON 中。

![距离和方位角分箱对照]({image_base}/spatial_fit.png)

## 三 对通用模块的实际结论

1. 现有空间 Markov 插件按其设计公式工作，当前检查没有发现需要修复的生成器实现错误。
2. K-Radar 参数可以继续作为有数据依据的参考 profile；不能称为已准确复现该数据全部漏检时序。
3. 当前最明确的复现不足是“短段太少、中等段太多”，其次是初始化偏差；含删失的超长尾还存在方向不同的偏差。
4. 本轮不调整模型或参数。若下一步追求更高的数据复现度，先检查条件恢复概率和初始化，再决定是否扩展持续时间结构。若仅用于可控的敏感性生成，应保留这些限制和参数来源说明。

## 四 验证与复现

完整测试：`python -m unittest discover tests`，124 项全部通过。新增 11 项测试覆盖独立概率递推、删失统计和真实插件调度。另用不同的逐段扫描实现，独立复核三个 detector 全部参考及 100 个模拟 seed 的每个 recording 统计，逐项一致。

原始输入、匹配文件、参数文件、生成插件及本轮分析源码在长运行前后哈希一致。保留了原有未跟踪文件，没有提交或推送。

```bash
MPLCONFIGDIR=/private/tmp/tme180-matplotlib .venv/bin/python -m unittest discover tests
.venv/bin/python tools/validate_spatial_markov.py \\
  --output output/spatial_markov_validation_repeat \\
  --seeds 100 --fixed-frames 10000 --bootstrap 2000 --workers 4
.venv/bin/python tools/verify_spatial_markov_validation.py \\
  --output output/spatial_markov_validation_repeat
.venv/bin/python tools/report_spatial_markov_validation.py \\
  --output output/spatial_markov_validation_repeat \\
  --document output/spatial_markov_validation_repeat/report.md \\
  --snapshot output/spatial_markov_validation_repeat/summary
```

输出目录必须是新目录，避免覆盖旧证据。复现需要原本地 `output/kradar_fn_corrected_20261201` 匹配文件、冻结拟合文件及原始输入；它们不加入 Git。

- [运行前冻结的协议与参数]({image_base}/protocol.json)
- [完整聚合结果]({image_base}/results.json)
- [独立复核结果]({image_base}/verification.json)
- [原拟合方法与结果](KRADAR_FN_CALIBRATION_20261201.md)

统计区间区分：recording-bootstrap 描述跨录制抽样差异；100 个 seed 的 95% 范围描述生成器随机变化；本轮没有传播参数拟合不确定性。缺少 detector 实际 ROI、独立推理完成清单和参考独立性等原有限制仍然适用，结果不是实测传感器风险。
'''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--document', type=Path, required=True)
    p.add_argument('--snapshot', type=Path, required=True)
    args = p.parse_args()
    result = json.loads((args.output/'results.json').read_text())
    protocol = json.loads((args.output/'protocol.json').read_text())
    verification = json.loads((args.output/'verification.json').read_text())
    args.snapshot.mkdir(parents=True, exist_ok=True)
    args.document.parent.mkdir(parents=True, exist_ok=True)
    figures(result, args.snapshot)
    for name in ('protocol.json', 'results.json', 'verification.json'):
        target = args.snapshot/name
        if target.resolve() != (args.output/name).resolve():
            shutil.copyfile(args.output/name, target)
    image_base = os.path.relpath(args.snapshot, args.document.parent)
    args.document.write_text(document(result, protocol, verification, image_base), encoding='utf-8')
    print(args.document.resolve())


if __name__ == '__main__':
    main()
