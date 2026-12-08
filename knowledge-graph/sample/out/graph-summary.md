# 示例图谱：光催化降解（自测用虚构材料）

主题：光催化剂对有机污染物的降解效果与条件

## 规模与对账（脚本复算）

- 实体 10（按类型：{'claim': 2, 'concept': 1, 'material': 2, 'method': 2, 'metric': 1, 'task': 2}）
- 关系 8（按类型：{'addresses': 1, 'contradicts': 1, 'measures': 2, 'same_as_candidate': 1, 'uses': 3}；按 basis：{'inferred': 2, 'stated': 6}）
- 实体锚点覆盖率 1.0；stated 关系锚点覆盖率 1.0
- 孤儿实体 1；合并候选 2

## 来源覆盖

- paper-A: 覆盖率 1.0，未覆盖标题 []
- paper-B: 覆盖率 1.0，未覆盖标题 []

## 关键路径（stated 边）

- e007 -uses-> e001
- e002 -uses-> e001 ; e002 -addresses-> e009
- e002 -uses-> e001 ; e001 -uses-> e006
- e002 -uses-> e001 ; e007 -uses-> e001
- e003 -measures-> e004

## 合并与决策记录

- 合并入 e001：['二氧化钛', 'TiO2']，依据：原文以括号形式给出化学式：二氧化钛（TiO2）
- 决策 ['e007', 'e008']：rejected，同名异物：e007 是模型注意力机制，e008 是实验员认知状态，原文语境不同，不得合并
- 决策 ['e009', 'e010']：candidate，跨篇同名通用任务术语；两篇样品与条件不同，无同一对象依据，保留为候选不合并

## 冲突记录（图谱记录，不裁决）

- ['e004', 'e005']（condition-difference）：不同论文、不同pH、不同样品批次，数值不可合并

## 已执行查询

- 邻域查询：e001（e001）参与了哪些关系？ → 3 条关系，涉及 4 个实体
- 路径查询：e002 到 e006 的最短路径？ → 找到 stated 路径，共 2 跳
- 证据审计：关于指标 降解率 的全部结论（按来源分组，不合并）？ → 2 条 claim，分布于 2 个来源（条件与数值分开呈现，不合成结论）
- 跨篇对齐视图：哪些实体被多个来源共同锚定？ → 1 个实体被 ≥2 个来源锚定

## 校验

- FLAGS 0；NOTES 1（详见 validation_report.md）

导出：graph.json / triples.csv / nodes.csv / graph.graphml / graph.jsonld / graph.mmd（Mermaid 文本预览；PNG 需外部渲染器，本包不伪造渲染结果）。
