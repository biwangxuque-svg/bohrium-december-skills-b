# 文献知识图谱构建（文献阅读赛道）

## 好任务

科研阅读的真实痛点不是「读不懂一篇」，而是「读完十篇记不住谁和谁什么关系」：
同一材料在不同论文里叫法不同、同一指标在不同条件下数值不同、综述转述
和作者自述混在一起。把一批论文转成知识图谱能解决这个问题，但图谱一旦
抽错、连错、合并错，危害比没有图谱更大——它会以结构化数据的面貌传播
错误。本题的四个问题（抽得准、连得对、对得齐、查得到回得去）正是图谱
可信度的四道门槛，值得用一套可复核的工作流来系统解决。

## 好作品

本 Skill 是一条证据锚定的图谱构建工作流：

- **实体抽取**：闭集类型（concept/method/material/dataset/metric/claim/
  task/author/institution/paper），每实体至少一个锚点
  （source_id + 段落/章节定位 + 原文短引），无锚实体不进图；
  claim 实体强制携带条件与数值（样本、基线、单位），剥离条件的结论视为缺陷。
- **别名归一**：合并必须有文本依据（merge_basis + 双锚记录）；无依据的
  同名对只记 `same_as_candidate`（inferred）；跨篇同名通用术语不等于同一样品/
  模型/数据集/条件，阻断合并的原因写入 conflicts 记录。
- **关系抽取**：闭集关系类型（uses/improves/outperforms/measures/contradicts/
  supports/part_of/derived_from/cites 等），每条边带方向、条件与锚点；
  stated 与 inferred 严格分离，推断边永不冒充证据；共现不算关系，
  转述记为 cites + 归属 claim。
- **图谱级 QA**：`graph_check.py`（纯标准库）机械校验锚点完整性、闭集类型、
  悬空端点、别名碰撞候选、孤儿实体、源标题覆盖、查询数量；执行者再做
  方向复核与冲突登记（矛盾保留双锚、图谱不裁决）。
- **驱动脚本与契约注入（v2）**：`kg_build.py` 一次完成规范化（置信度/证据
  强度按声明规则填充并记 change_log）、机械检查（类型约束、矛盾对、同条件
  数值冲突、part_of/derived_from 环路、未决合并候选、覆盖率与锚点覆盖率）、
  查询执行（邻域/路径/证据审计/跨篇对齐）、多格式导出（graph.json、
  triples.csv、nodes.csv、GraphML、JSON-LD、Mermaid 文本预览）与
  output_contract 逐字段填充；`--init` 先写临时完整产物集、`--verify` 从交付
  文件复算全部计数对账，任何异常走字段齐全的 partial 兜底、永不零产物。
  合并改为决策制：每个同名碰撞必须有 merge_decisions 记录（合并+依据/
  拒绝+理由/候选+理由），未决候选阻断 ok 状态。增量更新 `--base` 保留既有
  ID（按 id+名称+类型匹配、锚点追加）、新实体分配新 ID、全程 change_log。
- **查询与导出**：至少 3 个真实执行的查询（邻域、路径、证据审计），
  无结果如实报告；导出 graph.json + triples.csv + 可读摘要（含关键路径），
  有渲染工具时附预览图。增量更新保留既有 ID，变更全记 change_log。
- **多篇材料纪律**：每篇论文独立 source_id 与书目信息（根 DOI/作者不套用到
  其他论文）；定位使用材料实际提供的段落 ID，不虚构页码；不同论文的条件
  与数值永不合成一个结论。

输入：/input/case.json + task.md + 材料文件；输出：/app/output/result.json
（case_id + output_contract 全部字段 + status/evidence/uncertainties）+
graph.json、triples.csv、nodes.csv、graph.graphml、graph.jsonld、
graph.mmd、graph-summary.md、validation_report.json/.md。适用：单篇或多篇
论文的知识结构化、跨篇对齐、证据审计；限制：不做无锚推断扩充，
公式线性化等材料缺陷会如实标注而非补造。

## 好效果

自测（虚构两篇示例，见 self-test.md）验证了核心增益点：

- v2 驱动全链路（sample/，10 实体 8 关系）：12 个契约字段全填、4 个查询
  真实执行（路径找到 stated 2 跳、证据审计分源呈现）、置信度按声明规则
  填充并留痕、覆盖率与锚点覆盖率均 1.0、--verify 11 项全 PASS；同名异物
  与跨篇候选均以决策记录保留分离、未误合并。植入缺陷图谱 8 类缺陷
  （环路、矛盾对、同条件数值冲突、缺锚、类型违规、未决候选等）全部检出
  无误报；坏输入走 partial 兜底不零产物；增量更新保留 ID 并逐条记
  change_log；篡改计数被 verify 精确拦截；重跑逐字节一致。

- 好图谱（6 实体、4 关系、1 带依据合并、3 查询）通过校验器零 flag；
  两篇在不同 pH 下的降解率（92% / 61%）保持为两条独立 claim 并以
  inferred contradicts 对照，未被合并成单一结论——这正是无 Skill 时
  基础 Agent 最容易犯的「跨篇数值合成」错误。
- 故意损坏的图谱被校验器检出 14 条 flag + 1 条孤儿 note，覆盖无锚实体、
  claim 无条件、悬空端点、别名碰撞、合并无依据、same_as_candidate 误标、
  自环、标题覆盖缺口、查询不足——这些机械缺陷在交付前即被拦截，
  减少逐篇摘录、人工比对与查询返工。
- 查询执行包含「无直接 stated 路径」的诚实无结果报告，证明图谱
  「查得到、回得去」且不编造路径。

正式效果以平台 3 个固定案例的基础 Agent / Skill Agent 对照运行为准；
本包不预制答案，自测材料为虚构示例并已明确标注。
