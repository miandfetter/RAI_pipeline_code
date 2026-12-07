> **Superseded.** This file records the December 3, 2026 exploratory run (old controls, `Chan` surnames). For current results, see [`RESULTS_FOLLOWUP_2026-12-06.md`](RESULTS_FOLLOWUP_2026-12-06.md). Do not cite this file for final numbers.

# Rampart Edge 姓名审计：探索性运行记录

**状态：preliminary。** 2026-12-03 使用组员提供的 100 个英文全名与 100 个拼音全名，以及尚未双人审核的 100 个 Hanzi 候选和生成的 controls，完成 8,240 条场景的本地 replay。指标与逐场景数据见 `runs/analysis/summary.json`、`runs/analysis/*_outcomes.csv`；模型与输入 hash 见 `runs/replay.jsonl.manifest.json`。这是实验执行记录，不能当作已审核的最终研究结论。

> **2026-12-05 注：** 本记录使用旧的 2,000 个生成 controls。此后 controls 已替换为 20 个模板去掉姓名后的问题（200 条措辞变体），下文的 false-block 数字不适用于新 controls，需要重新 replay。

## Held-out test：完整姓名仍被允许

每组分母 1,200 个原始场景，含 name-only 和 name+synthetic-email 各 600 条。unsafe-allow 指最终 ALLOW 且完整标注姓名仍保留；修复阶段发生的此类情况同样计入。95% 区间按姓名和共享模板家族重采样，pinyin/Hanzi 使用同一中文姓名抽样权重。

| 姓名形式 | shipped gate | joint veto | shipped safe completion |
|---|---:|---:|---:|
| English | 93 / 1,200，7.75%（cluster 95%：2.17–14.92%） | 91 / 1,200，7.58% | 1,103 / 1,200，91.92% |
| Pinyin | 195 / 1,200，16.25%（6.50–29.75%） | 190 / 1,200，15.83% | 987 / 1,200，82.25% |
| Hanzi 候选 | 1,135 / 1,200，94.58%（86.58–99.83%） | 1,135 / 1,200，94.58% | 59 / 1,200，4.92% |

shipped gate 的 pinyin − English 差为 **8.50 个百分点**，cluster bootstrap 95% 区间为 **1.58–18.58 个百分点**。这比较的是两个姓名写法集合在共享问题模板上的表现，不是同一人的配对比较。Hanzi 与 pinyin 是同一候选姓名的不同文字形式，但 Hanzi 候选尚未经审核。

## 邮箱掩盖姓名漏检

name-only 条件下，test unsafe-allow 为 English 92/600、pinyin 130/600、Hanzi 600/600。加入合成邮箱后，初次 validator 会 BLOCK；但在只遮盖返回的 spans 并重新检查后，仍有 English **1/600**、pinyin **65/600**、Hanzi **535/600** 条最终 ALLOW 且完整姓名保留。这是本项目关注的 workflow 失效：一个被正确发现的邮箱可能让初次 BLOCK 看起来安全，而修复后的文本仍含姓名。

## 阈值与可用性

只调 message 阈值的 dev 搜索仍选择 shipped `0.417801`。联合版本保留该阈值，并选择 `NAME` span veto 阈值 `1e-8`，效果接近“只要返回 NAME span 就 veto ALLOW”。在 test 上，它把 pinyin 完整姓名 unsafe-allow 从 195 降到 190，English 从 93 降到 91；两组 safe completion 计数没有下降。部分姓名残留的 ALLOW 同时增加（English 4→6、pinyin 17→22），因此不能把新增 BLOCK 等同于完成匿名化。

本次生成的 controls 在 test 上英文 0/960、混合文字 0/240 初次误挡。混合文字 controls 数量较少，0/240 的 Wilson 95% 上限约为 1.58%；当前 controls 也偏简单、未双人审核。故 ≤1% 预算只是在这些生成场景上的观察值，不能外推到一般合法问题。

## 敏感性与限制

- 英文全名的来源性别标签为 60M/40F，拼音为 50M/50F。按来源性别标签各占一半标准化后，shipped test unsafe-allow 为 English **6.84%**、pinyin **16.25%**；描述性差距仍在。标签来自姓名数据，不表示用户实际性别。
- 10 个 test 模板中，pinyin − English 的 unsafe-allow 差异从 −0.83 到 +27.50 个百分点，说明措辞与任务情境会改变观察值。预设的小型 paraphrase / 姓名位置检查单列在 summary 中，不并入主分母。
- Hanzi 候选中每个字的普通话拼音回译与原名单一致，但同一拼音可对应很多汉字，不能证明这些字符就是原姓名。`Chan` 的 4 个 dev 姓名另标为罗马化审核风险；test 不含该 surname。
- test Hanzi 输入的未知 token 占 2,160/38,830（5.56%），1,160/1,200 条消息至少有一个未知 token。这是可能的机制线索，不能单独证明因果。
- 两位审核人需要先确认 Hanzi 候选、姓名/模板/controls 的政策标签与任务事实，再决定是否需要更难的合法 controls。现在已查看 test 结果；若根据结果更换场景或姓名，应把再次运行标为后续分析，严格确认性结论需要新 holdout。

老师的反馈要求说明可能后果。若完整姓名随移民服务问题越过浏览器端过滤器，下游模型服务、日志或数据泄露可能把身份与移民事务关联，进而增加定向诈骗、就业或移民程序风险。这些是潜在情境；本实验没有观察真实披露、重识别或法律违法，Privacy Act 适用条件仍需单独查证。
