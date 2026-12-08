# Self-test — 文献知识图谱构建（最小调用示例）

## v2 自测（驱动脚本，真实运行）

样本在 `sample/`：虚构两篇论文的图谱输入 `graph-input.json`（10 实体、8 关系，
植入同名异物 attention 机制/认知一对、跨篇同名候选「光催化降解」一对、
跨篇 pH 条件差异两条 claim）、契约样本 `case.json`（12 个契约字段含别名命名）、
查询规格 `queries.json`、植入缺陷图谱 `graph-defects.json`。

Worked example（与 SKILL.md 逐字命令一致）：

```
$ python3 kg_build.py --init --case sample/case.json --out /tmp/kg-out
INIT: provisional artifact set written to /tmp/kg-out (status=partial)
$ python3 kg_build.py --build --case sample/case.json --graph sample/graph-input.json --queries sample/queries.json --out sample/out
BUILD: 10 entities, 8 relations, FLAGS 0, NOTES 1, status=ok
$ python3 kg_build.py --verify --out sample/out
... 11 项检查全 PASS ...
VERIFY: PASS
```

真实结果要点：12 个契约字段全填（含 knowledge_graph/nodes/edges/query_results
等别名映射）；4 个查询真实执行——邻域 3 条关系、路径 e002→e006 找到 stated
2 跳、证据审计 2 条 claim 分 2 来源呈现、跨篇对齐 1 个实体被双源锚定；
置信度按声明规则填充（stated 单锚 0.7/moderate、inferred 0.4/weak，16 条
填充全记 change_log）；覆盖率两源均 1.0；锚点覆盖率实体/stated 关系均 1.0；
同名异物以 rejected 决策保留分离、跨篇候选以 candidate 决策保留，均未误合并。
产物 10 件：result.json、graph.json、triples.csv、nodes.csv、graph.graphml、
graph.jsonld、graph.mmd、graph-summary.md、validation_report.json/.md。

植入缺陷图谱（`graph-defects.json`，真值：part_of 环、supports+contradicts
矛盾对、同条件数值冲突 80 vs 65、stated 缺锚、authored_by 类型违规、
未决同名候选、无锚实体、标题未覆盖）：

```
$ python3 kg_build.py --build --case sample/case.json --graph sample/graph-defects.json --out /tmp/kg-def
BUILD: 9 entities, 6 relations, FLAGS 8, NOTES 3, status=partial
 FLAG: entity e009 (无锚孤儿): no anchor
 FLAG: relation e001->e006 [uses]: stated relation without anchor (evidence missing)
 FLAG: relation e001->e006 [authored_by]: type constraint violation (method -> metric)
 FLAG: contradiction pair ['e004', 'e005']: both supports and contradicts asserted
 FLAG: claim value conflict: metric 'm' under same conditions has values ['65', '80'] across ['e004', 'e005']
 FLAG: cycle in part_of: e002 -> e003 -> e002
 FLAG: undecided merge candidate: normalized name '同名物' shared by ['e007', 'e008']
 FLAG: coverage: source paper-X heading '引言' not referenced by any anchor
```

8 类植入缺陷全部检出、无误报（NOTES 3 条为同名物/无锚实体的孤儿提示）。

其他实测：坏 JSON 与缺失图谱文件均走兜底写出 10 件 partial 产物（exit 0，
原因写入 uncertainties）；增量更新（--base 旧图 + 新论文图，新图复用 e001
编号）正确重映射新材料为 e011、同名同型 e002 保留并追加锚点、关系端点
同步重映射，change_log 逐条记录，FLAGS 0；未知契约字段 mystery_field_xyz
诚实列 unfilled 并降 partial，--verify 对应项 FAIL；篡改 result.json 计数
（entity_count=999）被 --verify 精确报 FAIL entity count reconciles；
重跑产物逐字节一致；按平台布局模拟（技能复制到独立 weekly-skill 目录、
SKILL.md 原文命令）同样 PASS。

诚实边界：驱动校验的是结构与证据存在性，不判断实体语义真伪与关系方向
是否符合原文（Step 7 人工方向复核不可替代）；置信度是声明式机械分级，
不是统计置信区间；契约填充按字段名语义映射，完全陌生的字段名诚实留
unfilled；同名候选检测基于规范化名称，语义同义但字面无关的别名仍靠
执行者 Step 3 识别。

## v1 自测记录（保留）

以下源材料为**自测虚构示例**（非正式案例），用于演示完整流程：
抽取 → 归一（带依据合并）→ 建边 → 校验 → 查询。

## 输入（虚构示例材料）

**paper-A（张三）**
- 方法 p-A2：「本研究以二氧化钛（TiO2）为光催化剂，以甲基橙为目标污染物，在紫外光照射下进行降解实验。」
- 结果 p-A5：「pH=5时，60分钟降解率达到92%。」

**paper-B（李四）**
- 结果 p-B3：「在本实验室独立重复条件下，pH=9时降解率为61%。」

## 调用方式

按 SKILL.md 流程：Step 2 抽实体（每实体带 source_id+locator+quote 锚点）
→ Step 3 归一（「二氧化钛」与「TiO2」因原文括号定义而合并，merge_basis 记录）
→ Step 4 建边（stated 必须带锚；跨篇对照记 inferred contradicts，不合并数值）
→ Step 5 运行校验 → Step 6 执行 3 个查询。

## 产出（示意）

图谱文件：`graph-good.json`（6 实体、4 关系、1 合并记录、3 查询）。
关键处置：
- 「二氧化钛/TiO2」合并：依据为原文括号化学式，合并记录保留双锚。
- paper-A 的 92%（pH=5）与 paper-B 的 61%（pH=9）是**两条独立 claim**，
  各自带条件；跨篇关系记为 inferred `contradicts`（条件差异），数值不合并。
- 查询 2 如实报告「e001→e004 无直接 stated 路径」，不编造路径。

校验输出（真实运行）：

```
$ python3 graph_check.py graph-good.json
Graph: 6 entities, 4 relations, 1 merges, 3 queries.
OK: no mechanical flags.
```

## 校验器负例（真实运行）

`graph-broken.json` 为故意损坏的图谱（无锚实体、claim 无条件、悬空端点、
same_as_candidate 误标 stated、自环、合并无依据、标题覆盖缺口、查询不足等）：

```
$ python3 graph_check.py graph-broken.json
Graph: 4 entities, 4 relations, 1 merges, 1 queries.
NOTES (1):
 - orphan entity e004 (神秘催化剂): degree 0 — connect, justify, or remove
FLAGS (14):
 - entity e001 (二氧化钛): no anchor
 - claim e003 (降解效果很好): no conditions recorded
 - entity e004: type 'unknown-type' not in closed set
 - entity e004: anchor missing source_id/locator/quote: {'locator': '', 'quote': '', 'source_id': 'paper-A'}
 - alias-merge candidate: normalized name '二氧化钛' shared by entities ['e001', 'e002'] — merge with recorded basis or keep separate with candidate link
 - relation e001->e999 [uses]: dangling endpoint
 - relation e002->e003 [supports]: stated relation without anchor
 - relation e001->e002 [same_as_candidate]: same_as_candidate must be basis=inferred
 - relation e003->e003 [supports]: self-loop
 - relation e003->e003 [supports]: inferred relation without inference_note
 - merge into e001: no merge_basis recorded
 - merge into e001: no anchors
 - coverage: source paper-A heading '讨论' not referenced by any anchor locator
 - only 1 executed queries recorded (need >= 3)
Note: flags are prompts for review, not verdicts.
```

校验器为机械检查（锚点存在性、闭集类型、悬空端点、别名碰撞、孤儿、
标题覆盖、查询数量）；实体是否真实、关系方向是否正确，仍由执行者
对照原文锚点复核（SKILL.md Step 5）。
