# 学术论文写作 Skill — 提交说明

## 好任务

用大模型写论文初稿最常见的失败不是文笔，而是事实失控：摘要里的数字和结果对不上、引用了一篇并不支撑该论断的文献、方法部分写了材料里从未做过的步骤、缺失的伦理批号被模型"顺手补全"。这些缺陷在投稿和同行评审环节代价最高，且事后逐条排查极其耗时。本题要解决的正是这个高频真实问题：**依据给定科研材料写出可进入修改环节的章节稿，同时让每条事实、数字和引用都能逐条回溯到材料**——写得实、引得对、全得起来、改得动。

## 好作品

本 Skill 采用"先盘点、后动笔、机检交付"的流程，把一致性从事后检查变成写作时的结构约束，并用脚本把严谨性变成可复核的门：

1. **证据盘点**：动笔前通读全部材料，列出研究设计、研究问题、逐条结果（含阴性结果）、图表、可用参考文献、期刊要求，以及材料缺口与冲突。
2. **材料清单（manifest）**：机器可读的唯一事实源——研究设计声明（是否允许因果措辞、研究问题关键词）、每个允许出现在稿件中的数字（值、单位、别名、来源位置、匹配模式）、派生数公式（百分比变化等由脚本复算而非信任声明值）、封闭的参考文献表、术语表与缩写表、必需章节顺序、声明字段、图表登记及其支撑的量、字数上限。`validate-manifest` 门强制每个数字有来源、公式可复算、设计已声明，不合格不许动笔。
3. **论断账本（claim ledger）**：每条事实性论断先登记再写作——所属章节、关键词、证据锚点（清单量/派生数/文献/图表）、强度等级（因果/关联/描述）。无锚论断删除或改写为开放问题；讨论论断必须锚定结果章已报告的量；研究问题须在引言提出、在结论回答。论证链（问题→方法→结果→讨论→结论）由此成为可机检结构，而非散文自觉。
4. **按规则起草**：数字逐字引用清单值；引用只放在它真正支撑的那句话上，且只能来自给定文献表；措辞强度与设计匹配（观察性设计禁用因果动词、"无影响"须有等效证据、"显著"须 p<0.05、单句至多一个弱化词）；图注只报告该图支撑的量；材料冲突时双值并列标注而非静默取舍；作者才能提供的信息写成显式 `[AUTHOR: ...]` 占位符。摘要最后写，数字从结果章复制。
5. **强制机检与修复循环**：随包检查脚本（纯标准库）核验——数值跨章节一致（摘要=结果=表格=图注，逐节数值表全量呈现）、派生数复算、百分比/比例双形式纪律、无来源数字、引用三样式双向解析（方括号键/作者-年份/编号式）、参考文献条目年份/DOI/标题与材料逐项比对、术语与缩写首现定义、过度声称门控、语言扫描（重复句/超长句/模糊句首/弱化词堆叠）、结构完整性（章节顺序、摘要要素、声明字段、逐节字数）、论断账本审计与无锚断言清单。错误清零才进入交付。
6. **契约化交付与验真门**：驱动脚本按案例 `output_contract` 逐字段填充 `result.json`（含 case_id、稿件全文、事实-来源映射含派生公式与复算结果、一致性摘要、诚实状态与不确定性、变更记录），无诚实来源的字段留空并显式列入 `unfilled_contract_fields` 并降为 partial；稿件以 SHA-256 与检查报告绑定，`verify` 门复跑检查器核对哈希、字段完整性与状态诚实性。动笔前先写临时完整产物集，任何失败都降级为诚实的部分交付，永不零产物退出。

输入：案例的 `case.json`/`task.md` 与科研材料（结果表、实验记录、图表、参考文献、期刊要求）。输出：可编辑稿件（Markdown，保留章节层级、图表编号与引用键）、`result.json`、材料清单、论断账本、一致性检查报告（JSON+Markdown），改稿任务另附变更记录。适用条件：从给定材料起草或补全论文/章节、改稿一致性复核；材料不足时交付带占位符的部分稿并明确标注缺口，不编造。

## 好效果

自测（构造的虚构光催化研究样例 + 63 条真值断言套件，真实运行输出见 `self-test.md` 与 `sample/selftest_v2.py`）：

- 在植入缺陷的样稿上，检查脚本抓出 **10 个错误、19 个警告**：摘要数字转置（83.7 vs 来源 87.3）、样本量矛盾（102 vs 120）、派生数误报（48.2% vs 公式复算 43.11%）、图注错数、杜撰引用 [wang2022] 及其参考文献条目、引用不存在的 Table 3、缺失数据可用性章节与声明、"对 pH 无影响"的过度声称、弱化词堆叠、重复句、缩写 MB 未定义、账本论断未写入、研究问题未提出、3 条无锚事实句——退出码 1。
- 按清单修正后的稿件：**0 错误**，论断账本 7/7 已写入且全部锚定、无锚句为 0，逐节数值表证明摘要/结果/讨论/结论四处同值。唯一保留的警告是材料本身缺失的 chen2021 期刊名——脚本持续标记待作者补充，而不是让稿件凭记忆补全，这正是"不编造"的预期行为。
- 63 条真值断言全过：观察性设计下因果动词/p=0.21 称显著/缺失性过度声称被门控、作者-年份幻影引用与条目年份不一致被抓（DOI 中的年份串不再冒充条目年份）、冲突量未暴露被抓、论断锚点不在本节/讨论无结果锚/研究问题未回答被抓；平台布局模拟中 init→validate→check→finalize→verify 全链通过，篡改交付稿后 verify 必 FAIL，重复 finalize 逐字节一致，缺稿时仍产出诚实的部分交付集。

与通用大模型直接写作相比，本 Skill 的增益在于把"数字从哪来、派生数算得对不对、引用撑不撑得住这句话、结论有没有超过证据、章节齐不齐"变成可机械复核的交付标准：作者拿到的是带来源映射、论断账本和检查报告的初稿，返工从"逐条排查"变成"处理清单上的标记项"。检查脚本、清单与账本模板、章节自查表均可独立复用。

## v3 update (2026-12-09)

v3 keeps the same checker and defect taxonomy, and replaces the
hand-written manifest/claims workflow with a deterministic mining
pipeline (`scripts/mine.py`): materials (text, Markdown/CSV tables,
JSON, BibTeX, HTML, PDF text streams, DOCX) are parsed into
quantities with sources and match patterns (conflicts surfaced with
both values), formula-checked derived numbers, references bound to
in-text citations, figure/table supports, study design, required
sections, declarations, and an evidence index of anchored material
sentences. The main path is three absolute-path commands —
`run-case` (mine + generate + repair + assemble), resolve the
printed `review_checklist.md` via `overrides.json` or direct
manuscript edits, then `build` + `verify` — with no shell-variable
dependence. Contract filling is two-level (exact/alias, then token
overlap including CJK bigrams). A mechanical repair loop (≤3 rounds)
corrects numeric mismatches to manifest values, inserts missing
sections/declarations/captions, surfaces conflicts, and completes
unreported quantities and unwritten claims, recording every change.
Self-test: `sample/selftest_v3.py` 61/61 (Chinese observational
case with numbered citations reaching 0 errors on the lazy-agent
path, English experimental case reaching `status=complete`,
overrides, agent-edit repair, determinism, platform layout) and the
v2 regression `sample/selftest_v2.py` 63/63. Boundaries are
unchanged in kind: mining is pattern-based, citation support
remains a reading judgment, and misses surface in the coverage
reconciliation and checklist rather than disappearing.

## v4 update (2026-12-09) — argument structure restored, decorative citations removed

Version audit (v1=64.0 → v2=61.67 → v3=60.33): v1 let the agent
read the materials, hand-write the manifest/claim ledger, and
write the prose itself, judging citation support by reading. v2
kept that authorship but lengthened the path (transcribe →
validate → write → check → finalize), so under the replay budget
the transcription burden ate the writing budget. v3 removed the
friction with a deterministic mining pipeline and a mechanically
generated draft — and that is where the depth went: the draft was
template assembly (formulaic abstract, one "X was Y" sentence per
quantity, discussion restating numbers), every uncited reference
received the same filler sentence ("related work provides
background for this study [ref]") — the decorative-citation
failure the rubric names — the "primary" quantities were picked
alphabetically, background sentences were dumped into the
Discussion, and revision/bilingual/length-targeted tasks were
not handled. The checker passed by construction, which is not
the same as a manuscript a reviewer can use.

v4 keeps the v3 delivery machinery (mining, three-step path,
repair loop, verify gate) and restores the argument:

- **Primary-outcome ranking** by research-question linkage,
  derived-change involvement, p-value pairing, and results-evidence
  mentions; comparators are detected as comparators, not primaries.
- **Results as comparison narrative**: primary vs comparator +
  formula-recomputed derived change + paired significance first,
  secondary quantities grouped, negative results explicit,
  figure/table mentions tied to supported quantities, captions
  composed from supported values.
- **Discussion as interpretation**: principal finding → literature
  comparison (only sentences that genuinely relate, framed by the
  agreement/contrast cues in the materials) → interpretation →
  fact-based limitations (design type, sample size, missing
  external validation) → bounded implications.
- **Citations bound, never decorative**: references are cited only
  on sentences whose content overlaps their title or that are
  evidence-bound in the materials; unbound references stay uncited
  and are named in the checklist. `citation_audit.json` gives every
  citation a support verdict; the checker flags
  `decorative_citation` and `citation_support_weak` (cross-language
  support is left to reading judgment, not token overlap).
- **Argument map + section briefs**: `argument_map.json/.md`
  exposes RQ → design → primary-outcome chain → discussion claims
  with anchors; `section_briefs.md` gives the agent per-section
  rewrite briefs (purpose, must-include claims, evidence, length
  target) so Step 2 restores fluent prose on top of the scaffold.
- **Task shapes**: revision tasks use the prior draft as the base
  (its numbers are excluded from evidence mining so they cannot
  manufacture conflicts; the ledger is built from the draft's own
  sentences; repairs are itemized); bilingual abstracts are
  generated from the same facts; word limits trigger evidence
  spending toward ~75% of the limit instead of stub sections.
- **Checker gates added**: `abstract_missing_element`,
  `discussion_no_interpretation`, `results_no_comparison`, plus
  abbreviation first-use insertion and mixed-language sentence
  splitting. A latent crash (derived quantities lacking a `form`
  field in the repair path) was found by the revision case and fixed.

Self-test: `sample/selftest_v4.py` 44/44 (argument-structure case,
revision mode with a planted wrong number and phantom citation,
bilingual abstract with length targeting, planted
decorative/mismatched citations caught and cleared, primary
selection beating alphabetical order, platform layout), with the
v2 (63/63) and v3 (61/61) suites still passing. Boundaries:
mining remains pattern-based; semantic citation support beyond
binding/overlap remains a reading judgment; the mechanical draft
is a scaffold whose prose the agent is briefed to rewrite.

## v5 update (2026-12-09) — verified defect repairs, same deliverable shell

v5 changes no deliverable types and no pipeline structure. Every
change repairs a defect that was first reproduced with a planted
probe against the v4 code:

- **Citation–claim alignment is now mechanical**: a citation whose
  bound evidence contradicts its sentence ("improved
  significantly" over a null result, p = 0.42) is flagged
  `citation_support_contradicted` and repaired to the evidence
  wording; a stray number no longer exempts an unrelated citation
  from the support check; decorative-filler detection covers
  Chinese filler and short generic sentences. Chinese author–year
  citations resolve by surname （陈等（2021）), and year prose
  （本研究于（2023）年启动） is no longer a phantom citation error.
- **Anchors are verified in the claim's own sentence**, not merely
  in its section; misplaced anchors are moved into the claim
  sentence. Sourceless property assertions ("具有优异的长期运行
  稳定性，适合大规模工业应用") are inventoried and disposed of —
  anchored when material evidence genuinely covers them, removed
  with a change record when nothing supports them — and one
  shared topic word no longer launders an assertion into an
  anchored sentence.
- **Repair integrity**: missing sections insert in declared order
  (v4 appended Methods after Conclusion); two wrong numbers on
  one line no longer corrupt the text ("across1202 runs" in v4);
  caption repair replaces only the wrong token; citation-key
  digits and other comparisons' p-values are never captured as
  quantities; language warnings (causal wording, absence
  overclaims, hedges, duplicates, long sentences) now have
  repairs that locate sentences by content, immune to line shifts.
- **Mining honesty**: negative results are retained as
  non-significance instead of dropped; declarations count as
  provided only from strong patterns (approval + committee/number),
  weak cues become checklist candidates; undeclared figures are
  registered as unconfirmed rather than captioned as if real.
- **Contract coverage**: topic-spec Chinese fields （目标产物/
  来源定位/证据定位/材料缺口/版本与边界/待核清单/人工确认项/
  可编辑稿件/修改差异） now fill, with 版本与边界 carrying change
  records + confirmation items + material gaps and 待核清单 the
  review checklist. Evidence-empty sections are re-derived from
  the delivered draft and block `complete` even after agent edits.

Self-test: `sample/selftest_v5.py` 42/42 (planted contradicted
and decorative citations, wrong-sentence anchor, sourceless
assertion, ZH author–year traps, missing-section order, caption
and dual-number repair integrity, contract fields, negative-
result retention, declaration patterns, evidence-empty gating,
platform layout, determinism), with v2 (63/63), v3 (61/61), and
v4 (44/44) regressions passing on unchanged assertions.
Boundaries: contradiction detection is polarity-pattern based;
`material` anchors remain ledger assertions; assertion disposal
keeps close paraphrases flagged for human anchoring rather than
deleting them.
