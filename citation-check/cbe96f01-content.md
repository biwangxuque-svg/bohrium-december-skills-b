### 引用与事实核验：论文质量审查：发现问题，也给出证据

#### 1. 题目介绍

你需要围绕“引用与事实核验”制作一个可被 Agent 调用的 Skill，在组织方提供的 3 个固定科研案例上完成实际任务，并交付能够被复核的结果。  
对固定论文或科研材料完成质量、引用、事实、方法、统计、逻辑或规范审查，逐条给出证据和严重度。

组织方为本题准备 3 个固定案例。每个案例包含任务说明、科研材料、必要的输入约束和评分所需的证据范围；案例会以相同内容分别交给基础 Agent 和加载参赛 Skill 的 Agent。你不需要自带正式测试案例，也不需要提交预先写好的答案。

1. 按题目检查项逐条审查输入。
2. 为每个问题提供原文位置和判断依据。
3. 区分事实错误、证据不足、规范问题和建议性意见。
4. 对无法确认的条目标记待复核，不凭空补结论。

科研人员在"引用与事实核验"场景中，需要稳定完成三件事：引用是否支持结论、事实来源是否可靠、证据定位是否落得到原文。现有 AI Agent 或工具常见的问题是任务边界不清、输入输出不固定、过程不可复核、关键证据缺失、失败后无法定位或恢复，结果是审查结论看起来像模像样，却很难进入真实科研流程。

本课题聚焦引用是否支持结论、事实来源是否可靠以及证据定位；不负责论文润色、综述写作和数据分析建模，也不替代作者对研究结论的判断。文献阅读和数据分析可以为审查提供材料，但不替代本课题的审查结论；本课题只计问题发现、证据定位、严重度判断和修改建议。

判断本课题是否做对，不看报出了多少条问题、用了多少工具，而看三件事：每条结论是否能指到具体原文位置、判定是否与引文语义一致、换一个人按记录复核能否得到同一批结论。

本课题对输入、输出和底线的最小要求是：输入为围绕"引用与事实核验"的真实或合法脱敏任务，至少准备 3 个案例；输出为针对每个案例的可检查结论清单、原始输出、运行日志和评分表；必须保留事实核验、引用支持、方法设计、统计报告、论证链、学术规范六类问题对应的参考答案、金标准或操作记录；关键失败是结果不可复核、关键字段或证据遗漏、任务失败后无法恢复；主指标为正确性、完整性、可复现性和人工修改量。

可选择的突破方向：  
优先考虑以下六个方向，也允许提出其他具有明确科研价值的审查问题。

1. 引用支持判定： 区分子结论被完整支持、部分支持、不支持、无法判定四种情况，识别"结论超出引文范围"的过度推断。
2. 事实来源可靠性： 核对来源等级、出版状态、版本差异以及更正与撤稿信息，处理预印本与正式版本不一致的情况。
3. 证据定位： 把结论落到页、段、图表或数据集条目，形成可回查的定位串。
4. 数值与统计一致性： 检查正文、表格、图注与摘要之间的数字、样本量、显著性表述是否自相矛盾。
5. 论证链完整性： 识别结论跳跃、循环论证、以偏概全和缺少对照的推断。
6. 学术规范核查： 覆盖署名、重复发表、数据与代码可用性、伦理与利益冲突声明等规范性问题。

参赛者只需要选择一个明确问题，形成能够真实运行、独立验证、持续改进的最小成果。

平台固定运行 3 个案例，比较不加载 Skill 与加载参赛 Skill 时的实际结果。双方使用相同案例输入、任务要求和可比条件；需要相对比较的评分项使用组织方预先固定的白板。白板是对照结果，不是参赛者答案。

#### 2. 评分维度概要

原题满分 **100 分**。GitHub 公开作品链接为额外附加分，最高加 **5 分**。综合三个固定案例的实际表现和提交材料评分，各评分项只计一次；本节只展示评分维度、分值和考察内容，不展示内部详细分档。

| 评分维度 | 分值 | 评分点及分值 | 考察内容 |
|-|-|-|-|
| 实际效果 | 40 分 | 任务完成度 15 分；结果正确性 15 分；结果完整性 5 分；结果可核验性 5 分 | ** 评价是否真正把一条"引用与事实核验"任务做成可交付的审查结果，即给出条目化的问题清单（位置、原文、判定、严重度、修改建议），而不是只给一段总体评价。**；** 评价判定是否与引文语义一致、来源是否真实、证据定位是否准确、严重度是否与问题性质匹配；核心是区分"引用存在"与"引用支持结论"。**；** 评价是否覆盖任务要求的事实核验、引用支持、方法设计、统计报告、论证链、学术规范六类问题，以及方法、结果、讨论等关键章节。**；** 评价每条结论能否被他人按记录回查：定位串、原文摘录、来源链接或快照、判定依据与版本。** |
| 使用增益 | 25 分 | 质量增益 15 分；效率增益 5 分；增益可验证性 5 分 | ** 评价相同材料、相同工具权限下加载成果后，相比基础 Agent 的审查质量是否提升，重点看召回、定位精度与误报控制三者的净变化。**；** 评价是否减少逐条回查、重复检索、人工返工或综合资源成本。**；** 评价是否通过同输入公平对照证明质量或效率改善。** |
| 创新增益 | 15 分 | 新增能力 5 分；方法改进 5 分；创新证据 5 分 | ** 评价是否形成基础 Agent 或现有方案不具备、或难以稳定实现的能力，例如引文与结论的语义对齐、段落级证据定位、来源版本与撤稿状态核验、严重度分级。**；** 评价判定规则、证据组织方式与分级策略是否带来实质改进。**；** 评价是否证明创新点相对已有方案的边界与价值。** |
| 可靠体验 | 10 分 | 调用与易用性 3 分；运行稳定性 4 分；异常处理 3 分 | ** 评价 Agent 是否能正确触发和调用，用户是否能按说明独立完成一次审查。**；** 评价在不同材料形态（电子全文、扫描 PDF、仅摘要）、不同学科文本和重复运行下能否持续产出可复核结论。**；** 评价对原文取不到、PDF 无法解析、引文严重歧义、来源撤稿或版本不一致、数据库权限不足等情况的识别与处置。** |
| 生态贡献 | 10 分 | 文档完整性 3 分；资源可复用性 4 分；分享推广价值 3 分 | ** 评价使用说明、依赖、配置、示例、适用范围、限制与维护信息是否齐全。**；** 评价作品本体、判定规则、定位模板、题集与金标准能否被他人复跑。**；** 评价是否沉淀可分享的审查案例、判定经验、题集和真实应用价值。** |

质量与增益以平台固定案例、基础 Agent/Skill Agent 对照结果和可核验记录为依据；文字自述不能替代实际运行证据。

**GitHub 公开作品链接（5 分）**　提交本题作品的 GitHub 公开链接。评审无需登录即可打开链接并找到本次提交的作品，得 5 分。缺交或经核实链接无效，本项得 0 分，其他评分项按原规则计分。

#### 3. 交付要求

**提交材料**

参赛者只提交 Skill 及其必要资源；平台统一使用本题固定的 3 个案例运行 Skill。

| 材料 | 必需内容 | 交付标准 |
|-|-|-|
| Skill 本体 | `SKILL.md`，以及实际使用的提示、规则或处理流程；写清用途、适用条件、调用方式、输入输出和异常处理。 | 平台能据此加载并执行给定案例，不能用预制答案代替实际运行。 |
| 运行必需的脚本与资源 | 实际依赖的脚本、配置、模板、词表或其他资源；写清版本、安装方式、路径、来源和使用条件。 | 文件齐备、路径有效，不依赖作者未说明的个人文件或手工操作。 |
| 使用与方法说明 | 完整调用步骤、输入输出解释、关键方法、适用场景、限制、失败处理和自查方法。 | 其他人或 Agent 可按说明独立使用，说明与提交版本一致。 |
| 最小调用示例 | 至少一组输入、调用方式和示意输出；示意输出须标明为示例。 | 足以说明接口和完整使用流程，不冒充正式案例结果。 |

**Skill 运行后的输出要求**

每个案例返回一份结构化结果，保留输入标识、主结果、证据/来源定位、运行状态和不确定性。

| 内容 | 字段与要求 |
|-|-|
| 审查报告 | 逐条问题、位置、严重度和修改建议；完成标准：覆盖题目要求的检查项 |
| 依据与边界 | 稿件原文、引用/数据/方法证据及待复核项；完成标准：区分错误、证据不足和建议 |
| 结果状态 | 通过、问题、待复核和未检查项；完成标准：不凭空补齐缺失信息 |

正式测试案例、白板和测评结果由平台提供或生成，参赛者无须另交三个测试案例、白板或预先生成的正式答案。材料缺失、无法判断和运行失败要分别说明。

**本题作品的 GitHub 公开链接**　请在提交材料中填写作品所在的 GitHub 仓库、目录或文件链接。如一个仓库包含多个作品，请直接链接到本题作品所在位置，或在链接旁注明目录或文件名。提交前请用未登录 GitHub 的浏览器窗口打开一次，确认能看到作品。

请在提交目录根路径放置 `GITHUB_URL.txt`，第一行写 GitHub 链接。如需指定作品文件，可在第二行写本次提交目录中的相对文件路径。

## 提交说明

请在提交包根目录放置一个 `SUBMISSION.md`，用文本说明本次作品，至少写清三块内容：

- **好任务**：这道题解决什么真实问题，为什么值得做。
- **好作品**：方案或 Skill 怎么用，关键流程、输入输出和适用条件。
- **好效果**：有无对比（如与基础 Agent、原始方案对照），效果如何。

提交包只收文本类文件；提交 pdf、docx、pptx 等二进制文档按提交包不合法处理。`SUBMISSION.md` 及任何提交文件中不得写入账号凭证或 API Key。

## Harbor技术提交约定

# Runtime contract
This is a Skill authoring task. Create /app/submission/SKILL.md and any required text resources. Use valid name/description YAML frontmatter. Do not submit prepared answers or formal test outputs. The evaluator installs the actual Skill under /skills/weekly-skill, then runs official DeepSeek Harness on each fixed original case.

At execution time original input is /input/case.json and task.md. Material and artifacts are provided according to the topic; PDF parsing receives the actual PDF without a pre-extracted answer layer. Read actual files instead of assuming source content from labels. Work under /app/work; final actual results and editable artifacts belong under /app/output, including result.json with all original output_contract fields and case_id. Include honest status, sources, uncertainty and change records. Editable Office/slide/diagram outputs should also have real rendered PDF/PNG previews for inspection. A partial result must identify its limits. Do not fabricate missing software state or scientific data.

Model, source/case versions, runtime, budgets and actual native traces are recorded by the platform; do not invent benchmark scores. Execution budget: 64 model requests, 900 seconds, 16384 tokens per response including reasoning. Save honest partial deliverables early and improve incrementally. Three cases, three repetitions per condition; actual service failures are paused separately. The platform provides/generates any required comparison; participants do not provide hidden tests or whiteboards. Skill resources: at most 50 UTF-8 text files, 500KB each and 2MB total, no symlinks. Runtime artifacts may be binary and are retained independently of final JSON validity.

实际输入文件和原论文是事实依据；不依据错误的领域标签补造数据。


Provided resources and preinstalled tools are listed in `environment/resources.yaml`.


## Concrete source-bound audit
Actual full scientific text replaces the legacy short audit excerpt. Each task has its own concrete review facets, typed findings and evidence/revision requirements; no forced or planted defect verdicts. Scientific source and original16rubric unchanged; new cases require a matching comparison.
