#!/usr/bin/env python3
"""Render a self-contained research report and held-out diagnostic figures."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('MPLCONFIGDIR', '/private/tmp/tme180-matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from pipeline.calibration import kradar as k


def table(headers, rows):
    return '\n'.join(['| ' + ' | '.join(headers) + ' |',
                      '| ' + ' | '.join(['---']*len(headers)) + ' |',
                      *['| ' + ' | '.join(map(str, row)) + ' |' for row in rows]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--document', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path,
                        help='copy aggregate JSON and figures here for versioned report links; no row-level data')
    args = parser.parse_args()
    folder = args.output.resolve()
    results = json.loads((folder/'fit/report.json').read_text())
    inventory = json.loads((folder/'inventory.json').read_text())
    split = json.loads((folder/'split.json').read_text())
    names = dict(asf='ASF', l4dr='L4DR', pvrcnn='PV-RCNN++')
    reference = pd.read_parquet(ROOT/'pipeline/sensor-data/KRadar/reference/kradar_P3.parquet')
    displacement = np.hypot(reference.x_est-reference.x_meas, reference.y_est-reference.y_meas)
    ordered = reference.sort_values(['recording_id','track_id','frame_idx'])
    groups = ordered.groupby(['recording_id','track_id'])
    adjacent = groups.frame_idx.diff().eq(1)
    step = np.hypot(groups.x_est.diff(), groups.y_est.diff())[adjacent]
    quality = dict(reference_smoothing_shift_quantiles_m=displacement.quantile([.5,.95,.99,1]).to_dict(),
                   adjacent_reference_step_quantiles_m=step.quantile([.5,.95,.99,1]).to_dict(),
                   adjacent_steps_above_10m=int((step>10).sum()), quality_exclusion_sensitivity={})
    fig, axes = plt.subplots(1, 3, figsize=(13, 4), layout='constrained')
    diagnostics, totals, sensitivity, parameters, uncertainty, temporal, comparisons = [], [], [], [], [], [], []
    for ax, (det, label) in zip(axes, names.items()):
        result = results['detectors'][det]
        matched = pd.read_parquet(folder/f'{det}_matches.parquet')
        eligible = matched[matched.eligible]
        # Audit-only sensitivity; these flags do not alter the primary fit.
        ids = eligible.reference_row.to_numpy()
        quality_keep = (displacement.iloc[ids].to_numpy()<=1.) & (reference.p_xx.iloc[ids].to_numpy()<1.)
        quality['quality_exclusion_sensitivity'][det] = dict(
            excluded_rows=int((~quality_keep).sum()), remaining_rows=int(quality_keep.sum()),
            original_fn=float(eligible.missed.mean()), filtered_fn=float(eligible.missed.to_numpy()[quality_keep].mean()))
        chosen = result['selected_by_validation']
        test = result['metrics']['test']
        totals.append([label, f'{eligible.missed.mean():.2%}',
                       f'{test[chosen]["observed_miss_rate"]:.2%}',
                       f'{test[chosen]["free_expected_miss_rate"]:.2%}', chosen])
        for model, score in test.items():
            comparisons.append([label, model, f'{score["nll"]:.5f}', f'{score["brier"]:.5f}',
                                f'{score["free_expected_miss_rate"]:.2%}'])
        for p, value in result['fits']['spatial_markov']['parameters'].items():
            parameters.append([label, p, f'{value:.8g}'])
        for p, ci in result['spatial_parameter_uncertainty']['intervals_95'].items():
            if p not in ('range_start_m', 'angle_start_deg', 'sensor_period_s'):
                uncertainty.append([label, p, f'[{ci[0]:.6g}, {ci[1]:.6g}]'])
        for rule in ('missed_iou_0.3', 'missed_iou_0.5', 'missed_iou_0.7',
                     'missed_score_0.5', 'missed_score_0.7', 'missed_center_2m', 'missed_class_agnostic'):
            sensitivity.append([label, rule, f'{eligible[rule].mean():.2%}'])
        for rule, subset in [('Sedan', eligible[eligible.class_name=='Sedan']),
                             ('BusOrTruck', eligible[eligible.class_name=='BusOrTruck']),
                             ('nonempty exports only', eligible[eligible.export_nonempty])]:
            sensitivity.append([label, rule, f'{subset.missed.mean():.2%}'])
        residual = result['training_match_residual_quantiles']
        diagnostics.append([label, *[f'{residual[c]["0.5"]:.4f}' for c in ('dx','dy','dz','match_iou')],
                            str(int((~eligible.export_nonempty).sum()))])
        o = result['observed']['test']
        sim = pd.read_parquet(folder/f'fit/{det}_test_simulations.parquet')
        temporal.append([label, f'{o["enter_rate"]:.4f}', f'{o["recovery_rate"]:.4f}',
                         f'{o["transition_implied_miss_mean_s"]:.3f}',
                         f'{o["complete_run_mean_s"]:.3f}', f'{sim.complete_run_mean_s.mean():.3f}',
                         f'{o["left_censored"]}/{o["right_censored"]}/{o["miss_runs"]}'])
        bins = pd.read_parquet(folder/f'fit/{det}_test_bins.parquet')
        bins = bins[bins.dimension=='range_bin']
        ax.plot(np.arange(len(bins)), bins.observed_miss_rate, 'o-', label='Observed test FN')
        ax.plot(np.arange(len(bins)), bins.predicted_free, 's--', label='Free model expectation')
        ax.set_xticks(np.arange(len(bins)), bins.bin, rotation=20)
        ax.set(xlabel='Reference range (m)', ylabel='Miss fraction', title=label, ylim=(0, 1))
        ax.grid(alpha=.2)
        ax.legend(fontsize=8)
    fig.suptitle('Recording-held-out FN check | BEV IoU >= 0.5, score >= 0.3 | exploratory')
    figure = folder/'fit/heldout_range.png'
    fig.savefig(figure, dpi=180)
    plt.close(fig)
    k.dump(folder/'reference_quality_audit.json', quality)
    fig, axes = plt.subplots(1, 3, figsize=(13, 4), layout='constrained')
    for ax, (det, label) in zip(axes, names.items()):
        result = results['detectors'][det]
        sim = pd.read_parquet(folder/f'fit/{det}_test_simulations.parquet')
        values = [result['observed']['test']['miss_rate']]
        values += [result['metrics']['test'][m]['free_expected_miss_rate'] for m in ('iid','fixed_markov','spatial_markov')]
        ax.bar(['Observed', 'IID', 'Fixed\nMarkov', 'Spatial\nMarkov'], values,
               color=['#263B56', '#B4C8DB', '#80A6C5', '#257A9C'])
        ax.set(title=label, ylabel='Test miss fraction', ylim=(0, .5))
        for i, v in enumerate(values):
            ax.text(i, v+.008, f'{v:.1%}', ha='center', fontsize=9)
        ax.grid(axis='y', alpha=.2)
    fig.suptitle('Free rollout uses held-out geometry; it does not use observed previous FN states')
    fig.savefig(folder/'fit/heldout_overall.png', dpi=180)
    plt.close(fig)

    rel = os.path.relpath(args.snapshot.resolve() if args.snapshot else folder, args.document.resolve().parent)
    header = '''# K-Radar corrected-set FN 标定与留出验证（2026-12-01）

已完成新版数据全量解析、帧/坐标/轨迹审计、一对一匹配、参数拟合和录制级留出验证。结果是**当前导出数据、分析区域和匹配定义下的探索性 FN 拟合**。没有替换仿真参数；不能将这些结果称为已验证的真实传感器风险。

## 1. 数据与边界

- 只使用 `pipeline/sensor-data/KRadar-new/` 的 2026-11-25 corrected set，以及用户确认配套的 `KRadar/reference/kradar_P3.parquet`。未读取旧 candidates 数据。
- 原始数据保留。三个新 Parquet 与 `_files.json` 的 SHA-256 一致；输入和说明文件的分析前后哈希一致。
- 参考表：114,971 个框、30,687 个实际出现帧、58 个 recordings、1,746 条参考轨迹。两种支持类别共 107,514 个参考框，分析 ROI 内为 75,716 个。
- 新候选：ASF 70,427 框/27,039 帧；L4DR 98,988 框/27,460 帧；PV-RCNN++ 71,536 框/26,613 帧。全部候选帧键均存在于参考表。
- 以 `(recording_id, frame_idx)` 连接，严格采用 README 的 0 起始标注索引与 0.1 s 周期。不把不同 recording 的同名帧混合。无 timestamp，无法独立验证物理采样时刻；`frame_idx*0.1` 仅为标注索引时间。
- 按用户要求遵循新版 README：参考帧没有候选行时记为零导出框。参考表自身也没有无标注物体帧，**不把索引间隙补成漏检样本**。没有额外推理清单，因此完整推理覆盖仅按导出约定解释。另做非空候选帧对照，该对照本身有选择偏差。
- 候选 `track_id` 均逐框唯一，不用于 FN 时序。新增三个 tracker ID 也不用于 FN；L4DR `track_id_simpletrack` 有 2,222 条同帧重复记录。参考 `track_id` 无同帧重复且类别沿轨迹不变。
- `visibility` 全部为 `unknown`，不能拟合遮挡/天气条件。参考速度有 128 行空值，与当前几何/FN 拟合无关。
- P3 的 `_est` 坐标已由提供方平滑、框尺寸和类别已修订。本工作直接使用提供的参考框；没有新增滤波器，也没有将任何 Kalman filter 加入控制器。
- 参考 `(x_est,y_est)` 与 `(x_meas,y_meas)` 的平面距离中位数为 0.0346 m，95% 分位为 0.2123 m，但最大达到 22.10 m；因此参考也不是无误差真值。附加审计排除平滑偏移>1 m 或 p_xx≥1 m² 的 176 个 ROI 目标帧后，三者 FN 比例只下降约 0.13–0.14 个百分点；此质量阈值仅做敏感性诊断，未重写主结果。相邻参考框的大位移分布另见 `reference_quality_audit.json`，未据此擅自修复轨迹或重新关联身份。

## 2. 坐标、ROI 与匹配定义

双方 README 均定义 x 前、y 左、z 上，中心坐标为米，yaw 为从 +x 逆时针的弧度，尺寸为完整长宽高。旋转 BEV 矩形天然对 yaw±π 等价，ASF/L4DR 超出 ±π 的角度可直接通过 sin/cos 得到同一几何；PV-RCNN++ 半周角度不影响 BEV 匹配。

主分析取参考框中心 `0≤x≤72, |y|≤16, −2≤z≤7.6`，仅 Sedan/BusOrTruck。该数值借用 [K-Radar 官方宽区域评估说明](https://github.com/kaist-avelab/K-Radar/blob/main/docs/detection.md)，是本次**分析选择**；并非三个导出检测器的已确认 ROI，也不声称复现官方 benchmark。

主匹配为同帧、同类、score≥0.30、旋转 BEV IoU≥0.50，一对一最大有效匹配数优先，再最大化 IoU 总和。先对所有支持类别参考框匹配，再按参考中心 ROI 选评估对象；候选不在边界裁剪，避免边缘框被人工删除。匹配到的参考为 detected，其余有效参考为 FN。类别错误在主定义中计入 FN；另报告忽略类别的控制结果。未匹配候选没有进入 FP 分析。

**z 策略：**主 BEV 匹配不使用 z，也没有对任何原始坐标做修正。仅 PV-RCNN++ 根据新版 README 做 `z−0.70 m` 后的附加 3D IoU 诊断。训练匹配对的 ASF/L4DR 也出现约 +0.7 m 残差，这是观察结果，不是套用旧修正的依据。表中的 3D 诊断仅针对 BEV 已匹配对，不是完整 3D FN 评估。

PV-RCNN++ 的 `yaw_deg` 与 `degrees(yaw)` 全量一致；训练 BEV 匹配对的 3D IoU 中位数从原始 z 的 0.4170 变为仅对 PV 修正后的 0.6769。这支持保留该 detector 专属诊断，但不用于改变主 BEV FN。

训练集 BEV 已匹配对残差中位数（候选减参考）：
'''
    sections = [header, table(['Detector','dx m','dy m','dz m','BEV IoU','ROI目标帧中零导出框'], diagnostics),
        '''
## 3. 拟合方法与留出原则

用固定 seed=20261201 将整段 recording 划为 35 训练、11 验证、12 测试，三检测器使用同一划分。轨迹不会跨集；仅训练集估计参数，验证集按平均负对数似然（NLL，越低越好）选模型，测试集仅报告冻结模型结果。

这是 **FN 统计模型的 recording 留出**。三个检测器的训练划分未知，P3 与 PV-RCNN++ 自动标注的独立性未知，不能称为对检测器未见数据的独立性能验证。

分别拟合常量 IID、固定 Markov、现有 `detection_spatial_v1` 的空间 Markov。现有公式保持不变：

```
dr = max(0, range - 20 m)
da = max(0, abs(bearing) - 5 degrees)
p  = min(0.5, base + range_slope*dr + angle_slope*da)
q  = (0.1 / miss_mean_s) * exp(-range_decay*dr - angle_decay*da)
P(M_t | D_{t-1}) = p*q/(1-p)
P(D_t | M_{t-1}) = q
```

20 m 和 5° 为预先固定的现有模型转折点，没有用测试集调节。六个空间参数用多起点有界最大似然拟合；保留非负斜率/衰减、p≤0.5、0.1≤miss_mean_s≤20 s。初始片段使用 stationary p；其后使用当前几何及上一帧 FN 状态的条件概率。此初始假设不等于验证了 ROI 进入时已处于平稳分布。

参考 track 缺帧、ROI 退出、轨迹结束都断开片段；没有跨缺帧构造转移，也不把片段结束视为恢复。漏检段标注左右删失。条件转移似然包括可观察的 M→M 生存转移；不把完整漏检段的简单均值当作真实平均时长。

参数区间为训练 recording 整块 bootstrap 100 次（95% percentile）；测试录制 bootstrap 2,000 次用于统计区间/模型差值。区间不包含参考标签误差、ROI/匹配选择或未知检测器训练重叠的不确定性。

留出检验同时包括一步条件 NLL/Brier，以及**不用真实上一帧状态**、只沿测试几何递推/模拟的自由运行统计（100 个 seed）。这可避免将“能预测下一次状态”误认为“能复现整段漏检行为”。

## 4. 主要结果
''', table(['Detector','全数据 FN','测试集 FN','空间模型自由期望 FN','验证集选择'], totals),
        f'\n![Held-out overall]({rel}/fit/heldout_overall.png)\n',
        table(['Detector','Model','Test NLL','Test Brier','Free expected FN'], comparisons),
        '''
三个检测器在验证集均选择空间 Markov。与固定 Markov 相比，测试 NLL 的 recording bootstrap 差值区间均低于零。但自由运行 FN 分别比测试数据高约 **5.03、3.86、4.49 个百分点**；完整漏检段模拟均值约 **0.54–0.56 s**，数据内对应值约 **0.27–0.31 s**。这不是单靠改变随机 seed 能解释的吻合。bootstrap 数据区间和模拟随机区间含义不同，不能混作一个误差条。

因此目前是“一步条件预测有改善，但整体时序复现不足”，**不能仅凭 NLL 降低就宣布标定通过**。距离恢复衰减三者都达到零边界，未支持原先假定的正距离衰减；这不是证明真实物理恢复不随距离变化。训练、验证、测试录制的类别/几何/环境组成不同，且模型有 p≤0.5 与单调性限制，可能共同造成失配。下面的测试范围图仅为诊断，没有反过来调整本轮参数。所有参数保持为离线候选，不写入现有 configs。
''', f'\n![Held-out range]({rel}/fit/heldout_range.png)\n',
        '''
空间模型的训练拟合参数（各检测器混合 Sedan/BusOrTruck；类别组成会影响参数）：
''', table(['Detector','Parameter','Estimate'], parameters),
        '\n六个自由参数的 recording bootstrap 95% 区间：\n',
        table(['Detector','Parameter','95% interval'], uncertainty),
        '''
转移与持续性（测试集）：`transition mean` 为 0.1/P(D|M) 的齐次转移解释，不是空间变化下的全局真实平均；`complete mean` 只含左右均未删失的段。模拟与实测使用同样的片段边界，完整段统计仍会偏向短段。
''', table(['Detector','D→M','M→D','Transition mean s','Observed complete mean s','Simulated complete mean s','Left/right/all runs'], temporal),
        '\n匹配与导出阈值敏感性（全体数据，用于审计，不用于测试集调参）：\n',
        table(['Detector','Rule / subset','FN fraction'], sensitivity),
        '''
IoU 阈值提高会把框定位/尺寸误差也计为 FN；因此结果是匹配规则下的“没有可接受目标框”，不是纯粹的物理未探测概率。置信度只能提高至导出 floor 以上，不能推断低于 0.30 的工作点。非空帧对照重新拟合的参数和留出分数保存在各 `*_fit.json` 的 `nonempty_only`。

## 5. 验证状态与后续边界

- 完成：全量解析、输入哈希一致、帧键覆盖检查、参考身份检查、坐标残差检查、显式 ROI、逐框匹配证据、录制级留出、约束拟合、bootstrap、时序自由模拟。
- 软件检查：新增测试覆盖旋转框/π 不变性、一对一匹配、阈值后的最大有效匹配数、缺行帧、类别错误、ROI 退出/缺帧删失、录制划分、解析梯度、已知 Markov 参数恢复，以及拟合公式与**现有空间 FN 插件**逐帧概率一致。最终测试结果另见 `verification.json`。
- 未完成/无法由包内数据确认：实际 detector ROI、独立推理完成清单、detector 训练重叠、P3 与自动标签的来源独立性、物理时间同步、遮挡条件。没有假定这些信息已知。
- 当前状态：可复现的探索性拟合已完成，尚不满足替换仿真默认参数的证据要求。若未来用在 TASC 闭环仿真，仍须称 sensitivity results，且只用 native AEB/HiDrive 验证。不能把 K-Radar 的 0.1 s 参数直接当作原配置 0.05 s 的时序标定。
- 本次没有 FP 建模、Kalman filter、控制器修改或闭环 AEB 试验；未访问 HiDrive 受限源码/对象文件/build.log。

## 6. 复现与产物

```bash
source .venv/bin/activate
python -m pip install -r pipeline/calibration/requirements.txt
python tools/calibrate_kradar_fn.py match --output output/kradar_fn_repeat
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \\
  python tools/calibrate_kradar_fn.py fit --output output/kradar_fn_repeat --bootstrap 100
python tools/report_kradar_fn.py --output output/kradar_fn_repeat \\
  --document output/kradar_fn_repeat/report.md
python -m unittest discover tests
```

匹配阶段拒绝复用已有目录；拟合阶段拒绝覆盖已有 `fit/`。报告仅生成派生文件。原始场景和传感器数据分别位于被 Git 忽略的 `pipeline/scenarios/data/`、`pipeline/sensor-data/`，完整分析输出位于 `output/`。报告可增加 `--snapshot docs/calibration/kradar_fn_corrected_20261201`，将聚合 JSON 和图表复制为可随代码合并的快照；不复制逐帧/逐框 Parquet。完整测试需要另行恢复本地场景数据。
''', f'\n本次输出：[分析目录]({rel}) · [机器可读完整报告]({rel}/fit/report.json) · [逐录制划分]({rel}/split.json) · [输入审计]({rel}/inventory.json) · [哈希]({rel}/input_hashes.json)\n',
        '\n具体留出列表：\n' + '\n'.join(f'- {s}: '+', '.join(sorted(n for n,v in split.items() if v==s)) for s in ('train','validation','test'))]
    args.document.parent.mkdir(parents=True, exist_ok=True)
    args.document.write_text('\n'.join(sections))
    sources = ['pipeline/calibration/__init__.py', 'pipeline/calibration/kradar.py',
               'pipeline/calibration/fit.py', 'pipeline/calibration/requirements.txt',
               'tools/calibrate_kradar_fn.py', 'tools/report_kradar_fn.py', 'tests/test_kradar_calibration.py']
    k.dump(folder/'analysis_code_hashes.json', {p: k.sha256(ROOT/p) for p in sources})
    if args.snapshot:
        # Explicit allowlist prevents raw data, per-object rows or full runs being published.
        files = ['input_hashes.json', 'inventory.json', 'split.json', 'protocol.json',
                 'input_integrity_after_match.json', 'reference_quality_audit.json',
                 'analysis_code_hashes.json', 'fit/report.json', 'fit/input_integrity.json',
                 'fit/heldout_range.png', 'fit/heldout_overall.png']
        files += [f'fit/{det}_fit.json' for det in names]
        if (folder/'verification.json').is_file():
            files.append('verification.json')
        for relative in files:
            destination = args.snapshot / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(folder/relative, destination)
    print(args.document.resolve())


if __name__ == '__main__':
    main()
