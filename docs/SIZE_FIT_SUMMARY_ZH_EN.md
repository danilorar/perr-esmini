# K-Radar 尺寸误差拟合总结 / Size-error fit summary

**2026-12-03 · corrected set 2026-11-25 · size (length, width) only · `size_bearing` plugin**

## 中文总结

用修正后的 K-Radar 表（2026-11-25）为 ASF、PV-RCNN++、L4DR 三个检测器拟合了 `size_bearing` 的全部参数：长宽误差的均值、散布、相关时间 τ 和长宽相关。误差定义为 ln(检测尺寸 / 参考尺寸)。配对、测试帧和参考标签检查直接使用 `Aron-dev` 的 `pipeline/fit_kradar.py`（`befd07f`）：中心距离 3 m 内最近优先配对；该脚本标为参考故障的 3 段录像（`kradar_003`、`041`、`052`）和 1 条前车轨迹不参与拟合。原始数据未改动，也不进 Git。

分两种样本拟合：**前车**（本车道正前方最近的 Sedan，与 Aron 的 `lead_size` 和感知单元一致，约 5,100–5,300 个框、93–99 辆车）和**所有车**（前方 |方位角| ≤ 60° 的全部 Sedan，约 22,000 个框、550–570 辆车）。前车结果与 Aron 的 `lead_size` 逐位一致。

比较了四种模型：常数、距离、距离二次项（检验"中距离散布最大"）、距离加方位角。用两种按整段录像的留出划分打分：Aron 按天气组对半分，以及 Zhuo Ma 的 35/11/12 划分（在训练加验证录像上拟合，在测试录像上评分）。只有在两种划分下都提升的项才保留。区间来自按录像 500 次 bootstrap。

结论：

- 误差基本无偏；前车长度散布 0.074–0.082，宽度 0.098–0.106；所有车略大（长度 0.094–0.101，宽度 0.112–0.115）。
- **前车宽度散布随距离增大**：0–25 m 约 0.06–0.075，45–72 m 约 0.11–0.12。距离项在两种划分下都提升的是 PV-RCNN++ 和 L4DR，ASF 在一种划分下打平、另一种下提升。插件可直接表示这一规律。
- 前车长度"中距离最大"的形状统计上不稳定（区间重叠，只有 PV-RCNN++ 两种划分都提升），长度保持常数。方位角对宽度只有弱影响，不加角度项。
- 误差很持久：τ 约 9–15 s，OU 部分占 72–88%，65–96% 的方差在车与车之间；长宽相关 0.46–0.58。
- 前车比所有车误差小，朝向和遮挡解释不了这个差别，因此仿真前车使用前车拟合值。

**尺寸误差是实测的；它是否传到测距（camera 链路）仍是假设。** 在不改测距的设定下，小组的实验（`unit_kradar_width`、`sensor_breakdown`）中尺寸误差没有改变任何一次碰撞结果。网格 `size_bearing_kradar_fit`（L4DR，2,058 次运行，2026-12-10）检验假设的 camera 链路（宽度误差传到测距），判定规则在运行前写入 `docs/EXPERIMENTS.md`：在无误差时安全的 81 个案例中，宽度散布为常数时 6.5% 的运行碰撞（按案例 bootstrap 4.2–9.1%），用拟合的宽度距离规律时降到 2.8%（1.1–5.2%）。配对比较中，30 次只在常数下碰撞，0 次只在距离规律下碰撞（p = 1.9×10⁻⁹）。也就是说：如果传感器真的用宽度测距，尺寸误差的危险程度与 L4DR 的漏检（1.4%）相当或略高；而用对宽度规律能去掉一半以上的碰撞。

## English summary

All `size_bearing` parameters are fitted for ASF, PV-RCNN++ and L4DR on the **2026-11-25 corrected K-Radar tables**: mean and spread of the length and width errors, correlation time τ and the length–width correlation. The error is ln(detected / reference). Pairing, test frames and reference checks come unchanged from `Aron-dev`'s `pipeline/fit_kradar.py` (`befd07f`): nearest centres first within 3 m; the three recordings (`kradar_003`, `041`, `052`) and one lead track that the script flags as reference faults are left out. Raw data are unchanged and stay out of Git.

Two samples: the **lead** (nearest Sedan ahead in the ego lane, as Aron's `lead_size` and the perception unit; about 5,100–5,300 boxes, 93–99 cars) and **all cars** (every Sedan ahead within |azimuth| ≤ 60°; about 22,000 boxes, 550–570 cars). The lead values reproduce Aron's `lead_size` exactly.

Four models are compared: constant, distance, distance squared (to test whether the spread peaks at mid range) and distance plus azimuth. They are scored on two recording-held-out splits: Aron's halves per weather group, and Zhuo Ma's 35/11/12 split (fit on training and validation recordings, score on test recordings). A term is kept only if it wins on both. Intervals come from 500 bootstraps over recordings.

Findings:

- The error is close to unbiased. Lead spread: length 0.074–0.082, width 0.098–0.106. All cars are a little wider (length 0.094–0.101, width 0.112–0.115).
- **The lead's width spread grows with distance**: about 0.06–0.075 at 0–25 m and 0.11–0.12 at 45–72 m. The distance term wins on both splits for PV-RCNN++ and L4DR; for ASF it ties on one split and wins on the other. The plugin represents this law directly.
- The lead length's mid-range peak is not stable (overlapping intervals; it wins on both splits only for PV-RCNN++), so length stays constant. Azimuth has only a weak effect on width; no azimuth term.
- The error persists: τ about 9–15 s, OU part 72–88%, 65–96% of the variance between cars; length–width correlation 0.46–0.58.
- The lead's error is smaller than the other cars'; heading and occlusion do not explain the gap, so configurations for the car ahead use the lead values.

**The size error is measured; whether it reaches the range (camera link) is still assumed.** Where the range is left alone, the size error changes no crash outcome in the team's runs (`unit_kradar_width`, `sensor_breakdown`). The grid `size_bearing_kradar_fit` (L4DR, 2,058 runs, 2026-12-10) tests the assumed camera link (the width error passed to the range), with rules written before running in `docs/EXPERIMENTS.md`. Of the 81 cases safe without error, 6.5% of runs crash with a constant width spread (case bootstrap 4.2–9.1%) and 2.8% with the fitted width law (1.1–5.2%). Paired, 30 runs crash only with the constant spread and none only with the law (p = 1.9×10⁻⁹). So if a sensor did range from the width, the size error would be about as dangerous as L4DR's misses (1.4%) or more, and the right width law removes more than half of those crashes.

## 参数 / Parameters

前车，常数模型 / Lead, constant model:

| Parameter / 参数 | ASF | PV-RCNN++ | L4DR |
| --- | ---: | ---: | ---: |
| `length_mu[0]` / 长度均值 | −0.00282 | −0.00676 | 0.00946 |
| `length_sigma_ref` / 长度散布 | 0.07826 | 0.08236 | 0.07394 |
| `width_mu[0]` / 宽度均值 | 0.01503 | 0.01710 | 0.02046 |
| `width_sigma_ref` / 宽度散布 | 0.10392 | 0.10562 | 0.09807 |
| `correlation_time_s` / τ (s) | 12.03 | 10.98 | 8.74 |
| `length_width_correlation` / 长宽相关 | 0.565 | 0.477 | 0.579 |

宽度随距离变化（`configs/size_bearing_kradar_fit.json` 使用 L4DR 一列，长度、τ 和长宽相关取上表 L4DR 一列；感知单元使用 PV-RCNN++ 一列）/ Width growing with distance (`configs/size_bearing_kradar_fit.json` uses the L4DR column, with length, τ and correlation from L4DR above; the perception unit uses PV-RCNN++):

| Parameter / 参数 | ASF | PV-RCNN++ | L4DR |
| --- | ---: | ---: | ---: |
| `width_mu` [0, 1] | 0.00317, 0.01890 | −0.01792, 0.05771 | −0.00081, 0.03563 |
| `width_sigma_ref` | 0.06286 | 0.05047 | 0.05730 |
| `width_sigma_log[1]` | 0.83025 | 1.18806 | 0.87989 |
| 15 m / 60 m 处散布 / spread at 15 m / 60 m | 0.078 / 0.121 | 0.069 / 0.129 | 0.072 / 0.115 |

其余系数为 0；72 m 以外为外推。/ Other coefficients are 0; beyond 72 m the law is extrapolated.

所有车的数值和全部区间 / Values for all cars and all intervals: [parameters.csv](size_fit/parameters.csv).

## 留出结果 / Held-out results

相对常数模型的提升（每个框的负对数似然，正值更好；Aron 对半 / Zhuo Ma 划分）。
Gain over the constant model (negative log-likelihood per box, positive is better; Aron's halves / Zhuo Ma's split).

| Test / 检验 | ASF | PV-RCNN++ | L4DR |
| --- | ---: | ---: | ---: |
| 前车宽度，距离项 / Lead width, distance | −0.000 / +0.043 | +0.001 / +0.084 | +0.037 / +0.048 |
| 前车长度，二次项 / Lead length, distance squared | −0.052 / +0.054 | +0.033 / +0.107 | −0.083 / +0.054 |
| 所有车长度，距离项 / All-car length, distance | +0.009 / +0.002 | +0.005 / +0.009 | +0.002 / +0.001 |

所有模型和划分 / All models and splits: [model_comparison.csv](size_fit/model_comparison.csv).

![Spread by distance and azimuth](size_fit/detectors.png)

a：前车宽度散布随距离变化，线为拟合规律；b：前车长度散布；c：所有同向、无遮挡车辆的宽度散布随方位角变化。误差棒为按录像 bootstrap 的 95% 区间。
a: lead width spread by distance, lines the fitted law; b: lead length spread; c: width spread of all same-direction cars in clear view by azimuth. Bars are 95% bootstrap intervals over recordings.

## 闭环结果 / Closed-loop result

![Camera link, L4DR](size_fit/camera_link.png)

a：81 个无误差时安全的 TASC 案例中碰撞的运行比例，误差棒为按案例 bootstrap 的 95% 区间；b：同一案例和种子在两种宽度模型下的配对结果。假设的 camera 链路：宽度误差传到测距。
a: share of runs that crash in the 81 TASC cases safe without error, bars 95% bootstrap over cases; b: the same case and seed under both width models. Assumed camera link: the width error is passed to the range.

## 结论边界 / Limits

- 插件没有逐帧白噪声项；实测 12–28% 的白噪声方差并入 OU，长宽共用长度的 τ（与 `lead_size` 相同）。/ The plugin has no white part; the measured 12–28% of white variance is folded into the OU part, with the length's τ for both dimensions (as `lead_size`).
- 长度误差有厚尾（超额峰度 3.5–13），高斯模型低估极端值。/ The length error has heavy tails (excess kurtosis 3.5–13); the Gaussian model understates extremes.
- 只用 Sedan、只用 K-Radar 测试帧；参考标签本身也有误差。/ Sedans and K-Radar test frames only; the reference labels have errors of their own.
- 匹配用 3 m 中心距离，与 Zhuo Ma 的漏检拟合（IoU ≥ 0.5）口径不同。/ Pairing uses the 3 m centre gate, not the IoU ≥ 0.5 matching of Zhuo Ma's miss fit.
- Zhuo Ma 的测试录像已用于本次评分，后续修改模型不应再用它调参。/ Zhuo Ma's test recordings have now scored these models; later revisions should not tune against them.
- 用假设值的闭环结果是敏感性结果，不是实测的传感器风险。/ Closed-loop results with assumed links are sensitivity results, not measured sensor risk.

## 复现 / Reproduction

方法、完整数值与判定规则：[SIZE_BEARING.md, "K-Radar fit"](SIZE_BEARING.md) · [EXPERIMENTS.md](EXPERIMENTS.md)。拟合在 notebook 中运行，读取老师的表（不进 Git）；`Aron-dev` 合并后放入 `fit_kradar.py`。

Method, full values and decision rules: [SIZE_BEARING.md, "K-Radar fit"](SIZE_BEARING.md) · [EXPERIMENTS.md](EXPERIMENTS.md). The fit runs in a notebook on the teacher's tables (not in Git); it goes into `fit_kradar.py` once `Aron-dev` is merged.

运行网格 / Run the grid: `python -m pipeline grid experiments/size_bearing_kradar_fit.json --workers 8`
