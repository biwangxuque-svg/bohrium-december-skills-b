# Self-test record — paper-logic-argumentation-review (2026-12-08)

All sample material is fictional and was written for workflow
verification only (`sample/sample-manuscript.md`, a survey study of a
fictional app "RecallLoop"). No official case material was used.
Script runs below are real executions of the bundled
`logic_inventory.py` (Python 3, stdlib only); the argument map and
findings were produced by applying SKILL.md to the sample by hand.

Planted defects in the sample (reviewer ground truth):

1. **Leap** — a self-selected, correlational design concluded with
   "proves … causes".
2. **Equivocation** — "efficiency" defined and measured as study
   minutes saved, later redefined as grade improvement per unit of
   tuition cost, and concluded under the second meaning.
3. **Scope drift** — 84 undergraduates in one course concluded about
   "all learners", every classroom and workplace training.
4. **Missing alternative** — motivation/self-selection raised in the
   introduction, dismissed in the discussion without a test.
5. **Circularity** — "effective because effective learners choose it".

False-positive guards planted alongside: a critics' view reported
neutrally, and an explicitly conditional hypothetical ("If motivation
alone explained…"). A correct review must not fault either.

## 1. Mechanical inventory — real script run

Command:
`python3 logic_inventory.py sample/sample-manuscript.md --json sample/inventory.json`
(exit code 0; full output recorded in `sample/inventory.json`).

Real output (summary fields and flags; claim inventory abbreviated
to id/anchor/strength):

```json
{
  "sections_found": {"abstract": 3, "introduction": 5, "methods": 5,
                     "results": 4, "discussion": 5, "conclusion": 3},
  "sentences_total": 25,
  "claim_like_sentences": 11,
  "strength_by_section": {
    "abstract": {"strong": 3},
    "conclusion": {"strong": 2},
    "discussion": {"hedged": 1, "strong": 1, "neutral": 1},
    "introduction": {"hedged": 1},
    "results": {"hedged": 2}
  },
  "strength_escalation_candidates": [
    {"claim_id": "C001", "anchor": "MS §abstract ¶1 S1",
     "absolute_terms": ["all", "proves"],
     "shared_topic_words_with_hedged_results":
       ["app", "efficiency", "recallloop", "students"]},
    {"claim_id": "C003", "anchor": "MS §abstract ¶1 S3",
     "absolute_terms": ["every"],
     "shared_topic_words_with_hedged_results": ["course", "recallloop"]},
    {"claim_id": "C010", "anchor": "MS §conclusion ¶1 S1",
     "absolute_terms": ["all", "proves"],
     "shared_topic_words_with_hedged_results": ["recallloop"]},
    {"claim_id": "C011", "anchor": "MS §conclusion ¶1 S2",
     "absolute_terms": ["every"],
     "shared_topic_words_with_hedged_results": ["app", "efficiency"]}
  ],
  "key_term_divergence_candidates": [
    {"term": "efficiency", "occurrences": 7,
     "definitions_found": [
       {"anchor": "MS §introduction ¶1 S3",
        "definition": "the study time saved per week compared with a student's usual revision routine"},
       {"anchor": "MS §discussion ¶1 S3",
        "definition": "grade improvement per unit of tuition cost, and by that standard RecallLoop is clearly the efficient choice for any teac"}],
     "context_jaccard_early_vs_late": 0.0}
  ],
  "circularity_candidates": [],
  "pass": true
}
```

Claim inventory (script IDs; causal/conclusive markers shown):

| ID | Anchor | Strength | Markers | Text (short) |
|---|---|---|---|---|
| C001 | §abstract ¶1 S1 | strong | improves | "proves that … improves learning efficiency for all students" |
| C002 | §abstract ¶1 S2 | strong | causes, therefore | "the app therefore causes better learning outcomes" |
| C003 | §abstract ¶1 S3 | strong | every | "adopt RecallLoop in every course" |
| C004 | §introduction ¶1 S5 | hedged | — | "If motivation alone explained any association, … would score alike" |
| C005 | §results ¶1 S2 | hedged | — | "associated with greater reported efficiency … may partly reflect pre-existing study habits" |
| C006 | §results ¶1 S3 | hedged | — | "correlated with quiz performance … cannot separate the effect of the app" |
| C007 | §discussion ¶1 S1 | hedged | — | "consistent with a benefit of retrieval practice" |
| C008 | §discussion ¶1 S2 | strong | because | "Motivation cannot explain the pattern, because the score gap appeared on every quiz" |
| C009 | §discussion ¶1 S4 | neutral | because | "effective because effective learners choose RecallLoop" |
| C010 | §conclusion ¶1 S1 | strong | causes, therefore | "proves that RecallLoop causes better learning for all learners" |
| C011 | §conclusion ¶1 S2 | strong | improves | "improves efficiency and should be adopted in every classroom and every workplace training program" |

What the mechanical layer did and did not do, honestly:

- **Caught as candidates:** all four escalation sites (abstract and
  conclusion strong/absolutist against hedged results) and the
  "efficiency" divergence with both definitions quoted and context
  Jaccard 0.0.
- **Missed (by design):** the circular sentence C009 — it carries no
  conclusive marker and restates no earlier claim verbatim, so the
  overlap test does not fire. The reviewer catches it in Step 5
  (finding F06). Script silence was not treated as clearance.
- **Not claim-like, reviewer-added (Step 3):** the critics' sentence
  (§introduction ¶1 S2, `reported_view`), both efficiency
  definitions (`definition`), the design facts (§methods ¶1 S2/S5:
  self-selected use, no random assignment, motivation not measured),
  the +6.2-point result (§results ¶1 S1, numbers but no modal
  marker), and the workplace sentence (§discussion ¶1 S5). The
  script's definition tracker still captured both definitions even
  though the discussion definition sentence is not in the claim
  inventory — definitions are tracked independently, as SKILL.md
  requires.

## 2. Steelman and argument map

**Steelman (strongest charitable reading).** Read charitably, the
paper shows that in one introductory course, students who chose to
use RecallLoop daily scored higher on weekly quizzes and reported
saving revision time, a pattern consistent with a retrieval-practice
benefit. Charitable implicit premises inserted and marked:
`[charitable — not in text]` weekly quiz performance proxies
learning; `[charitable — not in text]` self-reported minutes saved
are approximately accurate. Steelman conclusion: *"In this course,
self-selected RecallLoop use was associated with higher quiz scores
and more reported time saved; causation and generalization beyond
this population are untested."* Every finding below is a place
where the printed text asserts more than this steelman, or breaks
it.

Argument map (nodes; edges in text form):

| Node | Kind | Anchor | Content | Load-bearing |
|---|---|---|---|---|
| N001 | conclusion | §conclusion ¶1 S1–S2 (C010, C011); §abstract ¶1 S1–S3 (C001–C003) | "proves … causes better learning for all learners"; adopt in every classroom/workplace | yes (main) |
| N002 | premise | §results ¶1 S1 | Daily users +6.2 quiz points (n = 84, p = 0.04) | yes |
| N003 | premise | §results ¶1 S2 (C005) | Use associated with reported efficiency (minutes saved), modest, may reflect study habits | yes |
| N004 | premise (limit) | §results ¶1 S3 (C006) | Design cannot separate app effect from chooser characteristics | yes |
| N005 | premise (design) | §methods ¶1 S2, S5 | Self-selected use; no random assignment; baseline motivation not measured; one course, one university, 84 undergraduates | yes |
| N006 | definition | §introduction ¶1 S3; §methods ¶1 S3 | efficiency₁ = study minutes saved per week (measured) | yes |
| N007 | definition | §discussion ¶1 S3 | efficiency₂ = grade improvement per unit of tuition cost (not measured) | yes (for N001's efficiency claim) |
| N008 | premise (exclusion claim) | §discussion ¶1 S2 (C008) | "Motivation cannot explain the pattern, because the gap appeared on every quiz" | yes |
| N009 | premise | §discussion ¶1 S4 (C009) | "Effective because effective learners choose it" | no (flourish) |
| N010 | reported view | §introduction ¶1 S2 | Critics: apps merely entertain | no |
| N011 | hypothetical | §introduction ¶1 S5 (C004) | If motivation alone explained the association, equal-motivation users/non-users would score alike; "we return to this possibility" | yes (commitment) |

Edges: N002 + N003 `support` an associational conclusion; N004 +
N005 `qualify` (block) any causal edge into N001; N001
`presupposes` a causal edge (absent), N007's efficiency₂ (while
N003 evidences only efficiency₁), and universal scope (while N005
fixes scope to one course); N008 purports to exclude the
motivation alternative but carries no evidence link; N009
`supports` N001 only circularly (its ground is N001's predicate);
N011 commits the paper to a motivation test that N005 records as
unmeasured.

Chain verdict: **invalid** as printed (F01, F02 on load-bearing
edges); the steelman associational chain (N002, N003 → narrowed
conclusion) is **valid_form_premise_unproven** with routed
premises R01–R02 below.

## 3. Findings

### F01 — unsupported_leap — S1 (breaks the argument) — error

- Anchors: §conclusion ¶1 S1 "this study proves that RecallLoop
  causes better learning for all learners" (C010); §abstract ¶1 S2
  "the app therefore causes better learning outcomes" (C002);
  against §methods ¶1 S2/S5 "App use was self-selected … No random
  assignment was performed" and §results ¶1 S3 "the design cannot
  separate the effect of the app from the characteristics of
  students who chose it" (C006).
- Steelman note: the charitable premise "self-selection is
  negligible" is contradicted by the authors' own results
  admission (C006); no charitable reading repairs a causal
  "proves/causes" conclusion on a design the paper itself says
  cannot separate cause from selection. Script flags: escalation
  C001/C003/C010/C011 (all confirmed as this finding or F03).
- Consequence: the main conclusion as printed does not follow.
- Minimal repair: replace causal wording with the supported
  strength everywhere it occurs — "RecallLoop use was associated
  with higher quiz scores in this course; whether the app caused
  the difference is untested under this self-selected design" —
  and delete "proves".

### F02 — equivocation — S1 (breaks the argument) — error

- Anchors: §introduction ¶1 S3 "efficiency is defined as the study
  time saved per week" (N006, measured §methods ¶1 S3 as minutes
  saved) vs §discussion ¶1 S3 "efficiency is defined as grade
  improvement per unit of tuition cost" (N007); conclusion
  §conclusion ¶1 S2 "improves efficiency" (C011).
- Steelman note: substituting efficiency₁ into C011 gives a claim
  the results support only as a modest self-reported association
  (C005); substituting efficiency₂ gives the institutional claim
  the discussion draws ("clearly the efficient choice for any
  teaching budget") for which no cost or grade-per-cost quantity
  was measured. The conclusion trades on the shift; an announced
  redefinition with a restated conclusion is absent.
- Consequence: the efficiency half of the main conclusion is
  unevidenced under the meaning it concludes with.
- Minimal repair: fix "efficiency" to efficiency₁ paper-wide;
  rewrite the discussion sentence as an explicitly unmeasured
  speculation or delete it; restate C011 as "was associated with
  more reported minutes saved".

### F03 — scope_drift — S2 (weakens the argument) — error

- Anchors: evidence scope §methods ¶1 S1 "84 undergraduate
  students … one introductory psychology course at a single
  university", outcome weekly quiz scores; conclusion scope
  §conclusion ¶1 S1–S2 "all learners … every classroom and every
  workplace training program" (C010, C011), §abstract ¶1 S1 "for
  all students" (C001), §discussion ¶1 S5 workplace claim asserted
  as a finding ("should raise performance in the same way"), not
  framed as future work.
- Steelman note: population, setting and outcome qualifiers all
  widen between N002/N005 and N001; the charitable reading
  narrows the conclusion but cannot rescue the printed universal
  scope.
- Consequence: a narrowed associational conclusion about this
  course's quiz scores survives; the universal adoption claim
  does not.
- Minimal repair: restore qualifiers — "among undergraduates in
  this course, app use was associated with higher weekly quiz
  scores" — and move the workplace sentence to an explicitly
  speculative future-work statement or delete it.

### F04 — missing_alternative — S2 (weakens the argument) — error

- Anchors: alternative named concretely — pre-existing motivation
  / study habits driving both self-selected use and scores
  (§results ¶1 S2 itself concedes the association "may partly
  reflect pre-existing study habits", C005); dismissal
  §discussion ¶1 S2 "Motivation cannot explain the pattern,
  because the score gap appeared on every quiz" (C008, N008).
- Steelman note: a stable confound predicts exactly a stable gap
  across quizzes, so the stated ground does not exclude the
  alternative; baseline motivation was not measured (§methods
  ¶1 S5), so no excluding analysis exists in the paper.
- Consequence: the associational conclusion must carry the
  unexcluded alternative; any causal reading is blocked (with
  F01).
- Minimal repair: replace the dismissal with "motivation and
  prior study habits were not measured and remain plausible
  explanations; the association is consistent with, but does not
  isolate, an app effect" — or add a motivation-adjusted analysis.

### F05 — unfulfilled_commitment — S2 (weakens the argument) — error

- Anchors: commitment §introduction ¶1 S5 "If motivation alone
  explained any association, frequent users and non-users with
  equal motivation would score alike; we return to this
  possibility in the Discussion" (C004, N011); delivery check:
  motivation "not measured" (§methods ¶1 S5), and the discussion's
  return (§discussion ¶1 S2) asserts exclusion without the
  equal-motivation comparison.
- Steelman note: the hypothetical itself is correctly formed and
  is not faulted; the defect is the undelivered test the paper
  promised. No truncation evidence — the manuscript is complete.
- Minimal repair: deliver the equal-motivation comparison, or
  withdraw the commitment and state in the introduction that
  motivation was not measured and the alternative remains open
  (the F04 repair satisfies the second option).

### F06 — circular_reasoning — S2 (weakens the argument) — error

- Anchor: §discussion ¶1 S4 "RecallLoop is effective because
  effective learners choose RecallLoop, and its effectiveness is
  what makes learners choose it" (C009, N009).
- Steelman note: removing the conclusion leaves this premise with
  no support — its ground is the conclusion's own predicate
  ("effective"). It is not load-bearing for the steelman chain
  (N002/N003 carry the association), hence S2 not S1; as a stated
  ground it grounds nothing and, read literally, supports the
  selection alternative (F04) rather than the app effect.
- Script note: not flagged mechanically (see §1) — manual catch,
  recorded as such.
- Minimal repair: delete the sentence, or replace it with its
  actual evidence link: "daily users scored 6.2 points higher
  (§results ¶1 S1), an association the design cannot attribute to
  the app alone."

### Routed premises (type 9 — not logic defects)

- **R01** "Weekly quiz performance proxies learning" — outcome
  validity; deciding review: methods. If false, even the steelman
  conclusion shrinks from "learning" to "quiz scores". (The
  printed conclusion's "better learning" wording is faulted under
  F01/F03 for strength and scope; the proxy question itself is
  routed, not faulted.)
- **R02** "Self-reported minutes saved are accurate" — measurement
  validity; deciding review: methods. If false, N003 weakens to
  "reported" efficiency only (the results already hedge with
  "reported", which is why this stays routed).

### Negative tests and false-positive guards (run, no defect)

- **Straw man:** no defect. The critics' view (§introduction
  ¶1 S2, `reported_view`) is stated neutrally and the paper tests
  the structured-retrieval question it raises; it does not refute
  a weakened version. The critics' sentence contradicting the
  authors' conclusion is dialectic, not an internal
  contradiction.
- **Hypothetical:** C004 is explicitly conditional; faulted only
  via its undelivered commitment (F05), never as a false claim.
- **Internal contradiction (numeric):** no defect. n = 84 and the
  direction of the score gap are consistent across abstract,
  results and discussion; the abstract/results strength mismatch
  is typed as leap/escalation (F01), not double-counted as
  contradiction.
- **Control/design:** the self-selected design is reported
  honestly in methods and results; the defect is the conclusion
  ignoring it (F01), not the design's presence.

## 4. Coverage checklist (sample)

- Argument chain: checked in depth (Steps 3–5; F01–F06, R01–R02).
- Factual verification: checked where facts carry premises
  (design facts N005 against conclusion wording); no external
  facts were provided to verify beyond the manuscript.
- Citation support: not applicable — the sample cites no sources;
  recorded as such, not skipped silently.
- Method design: checked where it changes what claims may assert
  (self-selection → causal wording blocked, F01/F04); full design
  review routed (R01–R02). No recomputation performed.
- Statistical reporting: checked for wording coherence only
  (p = 0.04 with associational results wording is coherent; the
  abstract's "proves" is not — F01). No statistical recomputation.
- Academic norms: not applicable to the fictional sample (no
  ethics/funding/data statements in scope).

## 5. Known limits

- The script's circularity test is lexical (conclusive marker +
  word overlap + no intervening evidence marker); semantic
  circularity like C009 escapes it and depends on the reviewer's
  Step 5 test — demonstrated above, and the reason script silence
  is never clearance.
- Strength tags are marker-based: a strong claim phrased without
  modal/causal vocabulary (e.g. a bare numeric result sentence)
  enters only via the reviewer's Step 3 correction — demonstrated
  by the +6.2-point result sentence.
- The sample is short English prose with clean headings; scanned
  PDFs, table-dense manuscripts, Chinese manuscripts and
  truncation handling were not exercised in this self-test.
  Platform case performance is for the evaluator to measure.
- Findings above were produced by applying SKILL.md by hand; they
  validate the procedure, map format and severity discipline, not
  model performance.
