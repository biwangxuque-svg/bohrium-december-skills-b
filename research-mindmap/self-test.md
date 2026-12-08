# Self-Test — 证据挂接思维导图（2026-12-08）

自备样例（自拟材料，非正式案例），含完整流程产物与
`mindmap_check.py` 实际运行输出（本机实测）。

## 样例材料（节选，自拟）

> 标题：光催化降解效率研究
> 引言：本研究关注 pH 如何影响光催化降解率。既有工作多在中性
> 条件开展，酸性区间的系统数据较少。
> 方法：设置 pH=3、5、7 三组梯度，每组 3 个平行样，紫外照射
> 120 分钟后测降解率。
> 结果：pH=5 时降解率最高，达 92%（表 2）；pH=3 时为 71%，
> pH=7 时为 64%。作者据此认为弱酸性条件最优。讨论中作者
> 推测这可能与催化剂表面电荷有关，但未做验证实验。

## 流程产物

- purpose：understand-paper；root = 研究问题
- source_headings：引言 / 方法 / 结果
- 节点（6）：root 光催化降解效率研究；question pH 如何影响
  降解率（引言 第2段）；method 三组 pH 梯度实验（方法 第1段）；
  evidence pH=5 时降解率 92%（结果 表2）；conclusion 弱酸性
  最优（结果 第3段）；concept 表面电荷解释（inference=true，
  材料明说未验证）
- 关系（2）：evidence→conclusion supports（结果 第3段）；
  method→evidence precedes（方法 第1段→结果 表2）
- 覆盖核对：引言/方法/结果三标题均被节点证据引用；讨论中的
  推测以 inference 节点呈现，未冒充结论

## 脚本实测

好样例（上表 outline）：
`python3 mindmap_check.py outline.json` →
`OK: 6 nodes, 2 relations, no mechanical flags.`，exit 0。

坏样例（故意注入：节点无证据、父节点不存在、同级重名、
关系无锚点、两个标题未覆盖）：
`FLAGS (6)`——逐项报出无锚点节点、缺失父节点、重名、
无锚点关系、引言/讨论未覆盖，exit 1。

## 复现说明

- 环境：Python 3 标准库，无第三方依赖。
- 运行：`python3 mindmap_check.py <outline.json>`
- 完成标准：exit 0 且人工覆盖核对通过才可交付；exit 1
  须逐条修复或在 uncertainties 说明后重跑。
- 限制：脚本只查结构机械项（锚点存在、类型合法、无孤儿/
  重名/环、深度宽度、标题覆盖）；节点是否抓得准、关系方向
  是否正确，靠流程 Step 2–5 的人工判断，脚本结果不单独
  作为质量结论引用。
