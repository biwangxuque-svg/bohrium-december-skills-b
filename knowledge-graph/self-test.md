# Self-test — 文献知识图谱构建（最小调用示例）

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
