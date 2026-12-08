# 多文档比较与整合（文献阅读赛道）

## 好任务

同一研究问题下读多篇论文时，真正的困难不是读不懂单篇，而是
把多篇落到同一套字段上逐格对照：同一指标在不同论文里定义不同
（脱色率 vs 矿化率）、同一数值挂在不同条件上（pH、数据集版本、
评价口径）、某篇没报告的字段被误读成「无效果」、结论冲突时分不清
差异来自样本、方法还是条件。比较表一旦填错、并错、池化错，
错误会以结构化数据的面貌被引用和复用。本题的四个问题——对得齐
（统一字段定义）、填得准（取值来自标注的那篇、单位与口径随值记录）、
说得清（一致/冲突归因到具体条件差异）、查得回（每个单元格回到原文
位置）——正是多文档比较可信度的四道门槛，值得用一套可复核的
工作流系统解决。

## 好作品

本 Skill 是一条「先逐篇抽取、再对齐、后比较」的证据锚定工作流：

- **逐篇抽取**：每篇独立抽取 claim/方法/结果/条件，每条带精确锚点
  （source_document_id + paragraph_id + 原文短引），无锚不入表；
  数值强制携带单位与条件（材料、污染物/数据集、任务、指标定义、
  pH/温度/剂量/时长、预算），未报告的条件记 `not reported`，
  不借用其他论文补齐；作者自述与转引他人结果分开标记。
- **字段对齐**：先定义共同字段字典（对象、数据、方法、条件、指标、
  结论、局限）再抽取；精确匹配才对齐，近似匹配（如 BET 比表面积
  vs 方法未注明的「表面积」）只标记为 near-match 并记录阻断差异，
  不静默合并。
- **可比性测试（合成前置门）**：任何定量比较/池化之前先测任务、
  指标定义、单位、材料、污染物/数据集、预算六项阻断键；不过关的
  对记为 noncomparable 并保留在表中（不同染料、不同数据集永不
  池化）；次级条件（pH、温度、剂量、时长）不同则记
  comparable_with_condition_difference，差异先对照条件差异解读。
- **一致/冲突矩阵**：`compare_docs.py`（纯标准库）机械生成对齐表、
  两两判定（agree / partial / conflict_explainable_by_conditions /
  conflict_open / noncomparable）、沉默报告与溯源索引；沉默
  （某篇未报告）永不算一致或冲突；数值判定带显式容差（默认相对
  5%，可配置并记录）。
- **冲突分析与整合**：每个冲突给出候选解释（条件、样本、方法、
  定义、日期差异），只有材料本身能裁决时才裁决（须引用材料中的
  证据），否则作为开放冲突呈现双侧锚点；多数投票永不用作真相
  （3 比 1 只记为 3 比 1 及其条件）；整合报告每句话可追溯到
  文档与条目 ID，单源结论明确标注单源。

输入：/input/case.json + task.md + comparison-workorder.json +
全部语料文档；输出：/app/output/result.json（case_id +
output_contract 全部字段 + status/evidence/uncertainties）+
comparison-matrix.csv/.md、agreement-conflict-matrix.json、
synthesis.md、provenance-index.json 及逐篇 extractions/。
适用：5–10 篇同题论文的字段对齐、方法矩阵、冲突解释与主题整合；
限制：不可通约的文档只交付 noncomparable 矩阵与「为何不能整合」
的说明，不强行合成结论；缺失章节逐篇标注为抽取缺口而非猜测。

## 好效果

自测（三篇虚构示例，见 self-test.md）验证了核心增益点，均为
真实运行输出：

- **可解释冲突与真冲突被分开**：92%（pH 7.0）vs 61%（pH 3.0）
  判为 conflict_explainable_by_conditions 并给出候选解释
  `pH: 7.0 vs 3.0`（脚本只标候选，须由执行者引用 doc-B p-004
  的机理陈述才可称「已解释」）；92% vs 48%（同为 pH 7.0、同材料、
  同污染物、同指标定义）判为 conflict_open——这正是无 Skill 时
  基础 Agent 最容易犯的「把条件差异当结论冲突、把真冲突平均掉」
  两类错误。
- **不可比对被阻断而非池化**：亚甲基蓝 vs 罗丹明 B 的两对比较
  全部判 noncomparable 并注明阻断键 pollutant，88% 的罗丹明 B
  数值保留在表中但不进入任何定量判定。
- **沉默不被误读**：doc-C 未评估可重复性记为 silent（而非
  「不支持稳定性」），仅 doc-C 报告的催化剂成本标 single-source；
  近似字段 specific_surface_area / surface_area 被标记
  near-match 而未合并（BET vs 方法未注明）。
- **锚点校验拦截**：故意去掉一条抽取的锚点后脚本以退出码 2
  拒绝建表并点名条目，无锚数据无法进入比较结果。

正式效果以平台 3 个固定案例的基础 Agent / Skill Agent 对照
运行为准；本包不预制答案，自测材料为虚构示例并已明确标注，
判定计数为真实运行结果（agree 4、conflict_explainable 2、
noncomparable 2、conflict_open 1、near-match 候选 1）。
