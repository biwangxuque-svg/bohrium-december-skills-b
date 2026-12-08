---
name: discussion-draft-guard
description: Draft a scientific discussion section from a research record and a source-tagged outline while preventing redundant defensive expressions at writing time — claims are calibrated to evidence strength before sentences are written, each claim carries at most one hedge, unverified outline questions are never written up as study defects, and only record-reported limitations enter the text, each exactly once. Use when drafting (not revising) a discussion from materials, where the risk is producing over-cautious, self-undermining prose in the first place.
---

# Discussion Draft Guard — 起草时预防冗余防御性表达

## Why prevention, not cleanup

Defensive expressions are cheapest to stop before they are written.
Once a draft says "本研究存在诸多不足" or turns an outline's open
question ("会不会还有别的因素？") into a stated defect, every later
edit is damage control. This skill therefore works at
sentence-planning time: no sentence is drafted until its claim, its
evidence level, and its single permitted hedge are decided. A scan
script verifies the finished draft, but it is a check, not the
mechanism — flagged sentences are rewritten from the claim plan,
never patched by deleting words at random.

## Runtime contract

- **Inputs**: `/input/case.json` (case id, research record, outline
  with source-status tags, style/length requirements) and
  `/input/task.md` (task statement); any files under
  `/input/materials/`. Work only from these materials — no web
  access, no outside literature, no invented data.
- **Workspace**: `/app/work/` for the fact ledger, claim plan, and
  intermediate drafts.
- **Deliverable**: `/app/output/result.json` containing:
  - `case_id` — copied from the case input;
  - `result.text` — the complete discussion body, ready for the
    author to keep editing. The body contains prose only: no source
    table, no self-evaluation table, no meta-commentary about the
    drafting process;
  - `drafting_notes` — the claim-calibration log (claim → evidence
    level → wording chosen; outline items routed as
    fact/question/suggestion; limitations placed and where). This is
    for audit; it never enters `result.text`;
  - `status` — honest run status (`completed`, or `partial` with
    the reason);
  - `uncertainties` — anything the materials could not settle.
- **Provisional result early**: as soon as a first complete draft
  exists, write `/app/output/result.json`, then improve it in place.
  A run that times out must still leave an honest, usable result.
- **Honesty**: never fabricate data, citations, limitations, or
  checks. If a verification step could not run, say so in `status`.

## Step 1 — Build the fact ledger (before any prose)

From the research record, list in `/app/work/ledger.md`:

- design (randomized? controlled? single/multi-center? blinding?);
- sample (n, population, setting);
- key results with exact numbers, effect sizes, CIs, p-values;
- **negative / null results** (they are findings, not weaknesses);
- limitations the record itself reports;
- scope conditions (dose/temperature range, in-vitro vs in-vivo,
  follow-up duration, population bounds);
- the author's own grounded follow-up suggestions.

Anything not in the ledger does not exist for this draft. In
particular, a limitation the record never reports must never be
written, however plausible it sounds.

## Step 2 — Route every outline item by source status

The outline arrives with source-status tags. Route each item:

| Outline status | Drafting treatment |
|---|---|
| **FACT** — supported by the record | May be stated as a finding, at the evidence level of Step 3 |
| **QUESTION** — 待核实 / unverified ("会不会还有别的因素？", "是否与 X 有关？") | Never written as a defect or a finding. Either (a) phrased explicitly as an open question for future work ("X 是否参与其中，尚待验证"), if the outline asks to keep it, or (b) omitted. An item with unclear status is treated as QUESTION |
| **SUGGESTION** — future-work recommendation | Goes to the closing paragraph, worded as a proposal, grounded in a ledger fact |

If an outline item conflicts with the record, the record wins; note
the conflict in `uncertainties`.

## Step 3 — Claim plan with a hedge budget

For each paragraph, write the claim plan before the paragraph:

1. **Claims**: one line per claim the paragraph will make, each
   pointing at its ledger entry.
2. **Certainty level** per claim, from the evidence map:

   | Record evidence | Verb strength (zh / en) |
   |---|---|
   | Direct measurement, adequate design | 表明、提高、降低 / shows, increased |
   | Single solid study | 提示、支持 / suggests, supports |
   | Pilot / exploratory / small n | 初步结果提示、可能 / preliminary, may |
   | Observational association | 与……相关 / associated with (never 导致 / causes) |
   | Beyond the data | do not write as a claim; route to QUESTION handling |

3. **Hedge budget: at most one hedge per claim.** Choose the single
   hedge (if any) that matches the certainty level *now*. A second
   hedge in the same sentence is a drafting error by definition —
   it means the certainty level was never decided.
4. **Limitation placement**: assign each ledger limitation to
   exactly one home paragraph. A limitation stated once, in its
   most relevant place, is rigor; the same limitation repeated in
   three paragraphs is defensiveness.

## Step 4 — Draft from the plan

Sentence pattern: **finding → number → scope**. Write the payload
first; add the one budgeted hedge only if the plan calls for it.

Drafting-time replacements (write this, not that):

| Defensive pattern (do not produce) | Draft instead |
|---|---|
| 自评式致歉 "本研究存在诸多不足，敬请谅解" | Nothing, or the specific ledger limitation in its home paragraph: "本研究为单中心设计，结论的推广性受限" |
| 堆叠 hedging "可能在某种程度上暗示" | The one verb from the evidence map: "提示" |
| 空洞强化 "极其重要的关键发现非常显著地…" | The number itself: "收缩压下降 8.2 mmHg（95%CI 3.1–13.3，p=0.002）" (statistical 显著 with a p-value is information — keep it) |
| 先扩大再否认 "适用于所有人群——当然我们并不认为…" | The true scope once: "结论适用于本研究纳入的成年高血压患者" |
| 提纲待核实问题写成缺陷 "未控制饮食因素是本研究的缺陷" | Open question or omission: "饮食因素的作用尚待后续研究验证" (only if the outline keeps it) |
| 无据疑虑列举 "不排除季节、饮食、情绪等因素完全解释该结果" | Nothing — none of these are in the ledger |
| 同一限制反复出现 | State it in its home paragraph; elsewhere, refer to findings plainly |
| 空洞总结段复述全部退让 | Close with what the findings support and the grounded next step |

**Per-paragraph checklist** (run before drafting the next paragraph):

1. Every sentence traces to a claim-plan line and a ledger entry?
2. Any sentence with ≥2 hedges? → back to the plan, pick the level.
3. Any limitation not in the ledger? → delete the sentence's
   limitation clause; if the sentence has no payload left, drop it.
4. Any QUESTION item written as fact or defect? → re-route.
5. Numbers, comparison objects, negative results copied exactly?
6. Causal verbs only where the design supports causation?

## Step 5 — Verify the full draft

1. Run the scan script (verification only):
   `python3 scripts/scan_draft.py <draft-file> [--record <ledger-or-record-file>]`
   It reports stacked hedges, empty qualifiers, disclaimer chains,
   per-sentence hedge counts, and (with `--record`) limitation
   sentences whose key terms never appear in the record.
   Exit 0 = clean, 1 = flags found, 2 = usage/IO error.
2. Re-read the draft against the ledger: every number, negative
   result, boundary, and suggestion matches; no causal upgrade; no
   QUESTION item promoted; each limitation appears once.
3. Fix flags by returning to the claim plan and rewriting the
   sentence from its planned claim — not by sprinkling or stripping
   hedges. Re-run the scan after fixes.
4. Check length/style requirements. If over length, trim filler and
   repetition first; never cut a design boundary, a negative
   result, or a scope condition to save words.

If the script cannot run in the environment, do the Step 4
checklist manually on the full text and record that in `status`.

## Failure handling

- **Record field missing** (e.g. no sample size reported): draft
  only claims the record supports; list the gap in `uncertainties`;
  never fill it with a plausible value or a generic limitation.
- **Outline item with no source tag**: treat as QUESTION (Step 2).
- **Conflicting numbers between outline and record**: record wins;
  flag in `uncertainties`.
- **Length requirement unreachable without cutting boundaries**:
  keep boundaries, exceed length minimally, explain in `status`.
- **Nothing to draft** (materials contain no findings): deliver an
  honest `partial` result stating what is missing rather than
  inventing a discussion.

## Configuration notes

- Hedge budget default: **1 per claim** (Step 3). Raise only when
  the case requirements explicitly demand heavier qualification,
  and record the change in `drafting_notes`.
- Certainty map is the table in Step 3; extend it per discipline
  only with verbs of equivalent strength, never stronger.
- Script lexicons (zh + en hedges, empty qualifiers, disclaimer
  markers) live at the top of `scripts/scan_draft.py` and are the
  single place to adjust detection vocabulary. The script is
  stdlib-only Python 3, no network, no credentials.
- Necessary qualifiers are never "defensive" for this skill:
  record-reported design boundaries, negative results, quantified
  uncertainty, scope conditions, causal restraint, faithful
  translation, and locked text are always preserved verbatim in
  substance.
