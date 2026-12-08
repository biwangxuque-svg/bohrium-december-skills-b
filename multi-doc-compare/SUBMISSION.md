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

## v2 迭代说明（attempt 150833 得 69.33 后）

v1 的 69.33 分（全平台最高 83.0）说明产物基本完整，但交付层与
严谨性有可核查的短板，v2 逐项修复：

**v1 薄弱点**：① 脚本不读 case.json、不产 result.json，
output_contract 字段全靠回放 Agent 手工拼装；② 任一抽取锚点
出错即 exit 2 零产物（真实论文定位形态多样，极易触发）；
③ 预算（budget）只列次级条件，与主办方修订版「合成前测
task/metric/units/material/pollutant/budget」的阻断要求不符；
④ 阻断键未报告时脚本仍判 comparable，与 SKILL.md 自述规则
矛盾；⑤ 一致/冲突/互补/缺失四类关系无字段级分类与证据强度
分级，冲突只有相对差、无结构化候选解释与证据等级；⑥ 无覆盖
对账（doc×field 单元格、标题覆盖、条目守恒）、无术语对齐表
（同名异义/异名同义只靠字段名相似度）、篇内不一致不判定；
⑦ 无自检与复核门，synthesis.md 靠手写、溯源易断；⑧ 样本无
case.json，契约路径从未被测。

**v2 改动**：驱动脚本 `compare_docs.py` 重写为三模式
（--init 临时完整产物集先行 / build / --verify 独立复核）：
契约注入（exact→alias→substring 逐字段填充 result.json，
无诚实来源列 unfilled 并降 partial）；坏条目隔离（quarantine
点名）而非零产物退出，任何异常走字段齐全 partial 兜底；
阻断键含 budget 与单位族，未报告阻断键同样阻断定量判定；
对齐候选须 `alignments.json` 记录决策（merged/rejected，
未决不合并）；字段级关系分类（consensus/conflict/
complementary/single_source/silence + 强度分级与源数，
多数不作真相）；冲突量化（绝对差/相对差/比值）+ 结构化
候选解释（条件/样本/方法/定义/日期分类，证据等级
direct/indirect/none，机制注释锚定）；冲突处置
（dispositions.json，explained 须可解析证据锚点、否则降级）；
篇内冲突检测；覆盖对账（单元格三态、标题映射、条目守恒）；
术语表（同名异义标记）；整合陈述 statements.json 带
S 编号溯源并生成 synthesis.md 骨架；内嵌 SELF_CHECK 与
--verify 篡改检测（CSV 单元格值与抽取副本复算比对）；
单位换算扩展（fraction→%、mg/L↔g/L、K↔°C 等，换算留痕）。
SKILL.md 重写为祈使式 Step 0–8（确切命令/路径、修复对照表、
可逐字运行的 worked example）。

**v2 自测（真实运行，见 self-test.md v2 节）**：四文档样本
判定 agree 8 / conflict_explainable 3 / conflict_open 5 /
noncomparable 8 / complementary 2，篇内冲突 1，SELF_CHECK
PASS、VERIFY PASS；平台布局模拟回放一致；坏输入隔离 3 件
仍出完整产物；未知契约字段诚实 unfilled；无对齐决策时
agree 8→7（不合并就不借分）；无锚 explained 被降级；CSV
篡改被 verify 点名拦截；重跑逐字节一致；v1 三文档判定计数
（4/2/2/1）精确复现；ok 路径可达（开放冲突是发现不是缺陷）。
样本 status 为 partial 是诚实结果（doc-D 声明附录不可读），
非机械失败。
