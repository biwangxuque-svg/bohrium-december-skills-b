---
name: paper-logic-argumentation-review
description: Review a scientific paper's logic and argumentation — reconstruct the argument map first (claims, premises, evidence links, conclusion chain), steelman the strongest reading, then hunt typed defects (unsupported leaps, circular reasoning, equivocation, straw-man or unexcluded alternatives, scope drift, internal contradictions, abstract/conclusion claims exceeding results), each anchored to verbatim text, severity-graded by consequence for the main conclusion, and paired with a minimal repair. Distinguishes "the argument is invalid" from "the argument is valid but a premise is unproven" and routes the latter to methods/citation review instead of faulting the logic. Use when a manuscript's reasoning — not its prose, references format, or raw data — must be audited with evidence a second reviewer can re-check.
---

# Paper Logic & Argumentation Review — 论文逻辑与论证审查

## Principle

A paper can be fluent, correctly formatted and data-complete
and still not argue: the conclusion may be stronger than the
premises, a key term may change meaning mid-paper, results
about X may be concluded about Y. This skill audits the
*reasoning* — claims, premises, evidence links and the
conclusion chain — and leaves an argument map plus a findings
list in which every defect can be re-checked from the recorded
anchors alone.

Three disciplines govern everything below:

- **Map before verdict.** No defect is reported against a
  passage that has not first been placed in the argument map
  (Step 4). Most apparent contradictions dissolve once the
  claim's role — premise, reported view, hypothetical,
  control condition — is fixed; the rest become precise.
- **Steelman before faulting.** State the strongest reading
  of the argument first, supplying charitable implicit
  premises explicitly marked as charitable. Fault only what
  survives that reading. A defect that exists only under an
  uncharitable reading is not a finding; it is at most a
  presentational note that the text invites misreading.
- **Invalid ≠ unproven.** "The conclusion does not follow
  from these premises" (a logic defect) is a different
  verdict from "the conclusion follows *if* this premise
  holds, and the premise needs methods/citation review"
  (a routed premise). Conflating them manufactures false
  findings and buries real ones.

Boundaries (out of scope, recorded in the coverage checklist
rather than silently skipped): language polishing, plagiarism
or misconduct adjudication, reference-format compliance,
re-analysis of raw data or statistical recomputation, and
venue/submission strategy. Statistical and citation material
is examined only where it changes what a claim may assert
(e.g. a reported direction reversed in the conclusion, a
causal verb resting on a correlational design).

## Runtime contract

- Inputs: `/input/case.json` and `/input/task.md`; the
  manuscript and any supporting material under `/input/` in
  whatever form the case provides (PDF, text, tables,
  figures). Read the actual files; never infer manuscript
  content from labels, filenames, the title, or the abstract
  alone. Never invent manuscript content, quotations,
  numbers or section text that was not provided.
- Work under `/app/work/`. Deliver under `/app/output/`,
  including `result.json` carrying `case_id` and **every**
  field of the case `output_contract` (copy the field names
  verbatim; map this skill's artifacts into them), plus the
  review report as an editable artifact (argument map,
  findings list, coverage checklist, status block).
- Write a provisional `result.json` early (case_id, contract
  fields, honest `status: partial`, claims inventoried so
  far), then improve it incrementally. Budget: 64 model
  requests / 900 s / 16384 tokens per response — spend it on
  the abstract, results, discussion and conclusion first,
  but account for every inventoried claim, checked or
  explicitly unchecked.
- Honest status always: `completed` only when every
  inventoried claim is placed in the argument map, every
  defect test in Step 5 has been run or explicitly marked
  not-run with a reason, and the coverage checklist
  (Step 6) is fully resolved; otherwise `partial` with the
  limits named. A truncated or partially parsed manuscript
  is never reported as a full-text review. Record sources
  used, uncertainties, unchecked items and the script run
  record. Never fabricate benchmark scores.

## Step 1 — Inventory materials and fix the review frame

1. List everything provided: manuscript file(s) and version,
   sections present, tables/figures and whether their
   content is readable, supplementary material. Assign the
   manuscript ID `MS`; supplementary items `SUP-01`, … .
2. Record the section inventory explicitly (abstract,
   introduction, methods, results, discussion, conclusion,
   tables, captions). A missing section is a frame fact, not
   a defect: cross-section tests that need it become
   `not_checked` with the reason, and conclusions depending
   on the missing section are marked indeterminate.
3. Detect truncation: if the text ends mid-sentence, page
   counts disagree, or sections referenced in text are
   absent, record `truncated: true` with the evidence. All
   later "absence" findings (e.g. unfulfilled commitments)
   must be re-examined against the possibility that the
   missing text was cut, and downgraded to indeterminate
   where truncation could explain the absence.
4. Declare the coverage checklist before judging (Step 6):
   factual verification, citation support, method design,
   statistical reporting, argument chain, academic norms.
   This skill owns the argument-chain class in depth; the
   other five end as checked-where-they-bear-on-the-argument,
   routed, not applicable, or not checked with a reason.
   Silence is not a verdict.

## Step 2 — Mechanical inventory (script layer)

Extract text from PDF first if needed (keep the extraction
method and any extraction losses in the work log), then run
the bundled script:

```
python3 logic_inventory.py <manuscript.txt> [--json inventory.json] [--terms term1,term2]
```

It assigns every sentence a stable anchor
(`MS §<section> ¶<paragraph> S<sentence>`), inventories
claim-like sentences (modal, causal, evidential or
conclusive markers) with a mechanical strength tag
(strong / hedged / mixed / neutral), flags
strength-escalation candidates (strong or absolute wording
in abstract/conclusion against hedged results language on
shared topic words), tracks repeated key terms for
divergent definitions or contexts (equivocation candidates),
and flags circularity candidates (a conclusion restating an
earlier claim with no number, table/figure or citation
marker between).

The script is an **inventory aid, not a verdict**. A flag
means "look here"; it becomes a finding only after the
steelman test (Step 4) and the typed defect tests
(Step 5). Equally, an empty flag list proves nothing: the
script cannot see semantic circularity, implicit premises
or design–claim mismatch. Record the script run (command,
exit code, counts) in the status block. If the manuscript's
language or structure defeats the script (e.g. no sentence
punctuation, table-only text), do the same inventory
manually and record that the script layer was substituted —
never report script results that did not run.

## Step 3 — Claim extraction and attribution

Work from the script inventory, corrected by reading.
Extract every unit that asserts something checkable:

- every claim-like sentence from Step 2, plus claims the
  markers missed (bare assertions, table/figure captions
  that assert a result, headings that assert a finding);
- compound sentences split into separate claims when their
  parts could have different support ("X improved and Y
  declined" is two claims);
- the same claim repeated in abstract, results, discussion
  and conclusion is a separate row per occurrence (the
  repetitions can disagree — that disagreement is itself
  testable in Step 6).

For each claim record: `claim_id` (C001, C002, … in
manuscript order), verbatim text, anchor, and **attribution**
— exactly one of:

- `author_claim` — the authors assert this in their own
  voice;
- `reported_view` — attributed to other authors, critics,
  prior literature ("Critics argue…", "Smith et al.
  reported…");
- `hypothetical` — explicitly conditional or counterfactual
  ("If motivation alone explained…, scores would…");
- `control_or_design` — a design element, control
  condition, or null expectation stated as such;
- `definition` — a stipulated meaning of a term.

Attribution is the main false-positive guard: a
`reported_view` that contradicts the authors' conclusion is
the dialectic working as intended, not an internal
contradiction; a `hypothetical` is tested for whether the
paper later *discharges* it, not for whether it is true; a
`control_or_design` null is not the authors contradicting
their own effect. Misattribution by the reviewer is the
single most common source of invented defects — when
attribution is ambiguous, record both readings and judge
under the charitable one, flagging the ambiguity itself as
at most a presentational finding.

Also record each claim's **qualifiers**: population,
setting, outcome, time frame, direction, and strength
wording (causal / associational / speculative). Qualifiers
are part of the claim; dropping one between results and
conclusion is a scope or strength change to be tested, not
a stylistic variant.

## Step 4 — Steelman reconstruction and the argument map

Before any defect test, reconstruct the argument in its
strongest form:

1. **Conclusion chain.** Identify the paper's main
   conclusion(s) (usually abstract + conclusion section)
   and the intermediate conclusions that feed them. Mark
   which claims are load-bearing: if this claim fell, the
   main conclusion would fall or shrink.
2. **Premises and evidence links.** For each conclusion,
   list the premises it rests on and the evidence link for
   each premise: a result (anchor + value as reported), a
   table/figure, a cited source, a definition, or an
   explicit assumption. A premise with no evidence link is
   recorded as such — it becomes either a routed premise
   (Step 5, type 9) or, if the text presents it as
   established, a leap candidate.
3. **Charitable implicit premises.** Where the chain needs
   a premise the text does not state but a reasonable
   author could intend (standard background, an obvious
   scope restriction), insert it marked
   `[charitable — not in text]`. The steelman is the chain
   *with* these insertions. Defect tests then ask: does the
   defect survive the steelman? If a charitable premise
   repairs the chain, the finding downgrades to
   presentational ("the premise must be stated; as written
   the chain invites the leap reading") with the repair
   "state premise P".
4. **Argument map artifact.** Emit the map as a structured
   table (schema in `argument-map.template.json`): nodes
   (claims, premises, evidence), edges (`supports`,
   `presupposes`, `contradicts`, `qualifies`), load-bearing
   marks, and per-chain verdicts (Step 5). The map is the
   review's spine: every finding in Step 5 cites map nodes,
   and a second reviewer must be able to re-derive each
   finding from the map plus the anchors.

## Step 5 — Defect hunt (typed tests)

Run every test below against the map. Record negative
results ("test run, no defect found on claims C001–C0xx") —
an unrun test and a passed test must be distinguishable in
the output. Each confirmed defect becomes a finding with:
`finding_id`, type, the anchor(s) that collide (verbatim
excerpts), the steelman note (why the charitable reading
does not repair it, or how it downgrades it), severity
(Step 7), and a minimal repair.

### Type 1 — Unsupported leap (`unsupported_leap`)

The conclusion asserts more than the premises, taken at
their strongest, can carry. Sub-cases: causal wording
("causes", "improves", "证明") resting on a correlational
or self-selected design; strength escalation (results say
"suggests / associated", abstract or conclusion says
"proves"); a premise presented as established with no
evidence link in the map; an effect claimed where the
reported result is null or direction-reversed.
*Test:* restate the conclusion at the strength the premises
actually support; if the printed conclusion is stronger,
the difference is the leap. *Repair:* narrow the claim to
the supported strength ("is associated with" for "causes"),
add the missing premise/evidence, or delete the excess.
*Example:* self-selected app users score higher →
"the app causes better learning" (leap); repair:
"app use was associated with higher scores; causation
untested under this design".

### Type 2 — Circular reasoning (`circular_reasoning`)

A premise restates the conclusion, or the conclusion is
used to support itself through a loop in the map (A
supports B supports A with no external evidence node).
*Test:* remove the conclusion node; if a premise loses
all support, the chain was circular. Definitional loops
("X is effective because effective users choose X") count.
*Repair:* replace the circular premise with an independent
evidence link, or downgrade the conclusion to the
observation actually made. *Guard:* a premise that merely
*resembles* the conclusion but carries its own evidence
link (a measurement, a cited result) is not circular.

### Type 3 — Equivocation (`equivocation`)

A key term changes meaning between premise and conclusion,
so the chain trades on the shift. *Test:* collect every
definition and load-bearing use of each key term (script
divergence candidates are the starting list); substitute
each local meaning into the conclusion — if the conclusion
holds under meaning 1 but the evidence supports only
meaning 2, the defect is confirmed. *Repair:* fix one
definition paper-wide, rename the second concept, or
restate the conclusion under the evidenced meaning.
*Example:* "efficiency" defined as minutes saved, measured
as minutes saved, then concluded as grade-per-tuition-cost
efficiency. *Guard:* an explicitly announced redefinition
("we now use X in the institutional sense") with the
conclusion restated accordingly is presentational at most.

### Type 4 — Straw man / misattributed position (`straw_man`)

The paper refutes or dismisses a position that its own
reported sources do not hold, or attributes to critics a
claim weaker than the one the cited material states.
*Test:* compare the attributed position (anchor) with the
position as stated in the provided cited material or the
paper's own earlier summary; if the refuted version is
materially weaker and the stronger version is unaddressed,
the defect stands. *Repair:* restate the opposing position
at its strongest, then address it or scope the conclusion
to exclude it. *Guard:* if the cited material was not
provided, the finding is indeterminate — record what
material would decide it; never reconstruct an opponent's
view from memory.

### Type 5 — Missing alternative explanation (`missing_alternative`)

A plausible alternative account of the evidence is neither
excluded by the design nor addressed, while the conclusion
proceeds as if the authors' account were the only one.
*Test:* name the alternative concretely (a specific
confound, selection effect, reverse causation, measurement
artifact — not "other explanations may exist"); check
whether design, analysis or discussion excludes it; a
dismissal without a test ("motivation cannot explain this,
because the gap appeared on every quiz" — when a stable
confound predicts exactly a stable gap) does not exclude
it. *Repair:* add the excluding analysis, measure the
confound, or qualify the conclusion to "consistent with
A; B not excluded". *Guard:* alternatives the design
genuinely excludes (randomization, blinding, negative
controls as reported) are recorded as excluded, not
flagged.

### Type 6 — Scope drift (`scope_drift`)

Results about X are concluded about Y: population
(undergraduates in one course → all learners), setting
(laboratory → workplace), outcome (quiz scores →
"learning"), time frame, or intervention version. *Test:*
line up the qualifiers recorded in Step 3 for the evidence
claims against the qualifiers of the conclusion claim;
every widened qualifier is a drift instance. *Repair:*
restore the qualifier in the conclusion, or add evidence
covering the wider scope. *Guard:* an explicitly framed
speculation ("whether this extends to workplaces is a
question for future work") is not drift; the same sentence
asserted as a finding is.

### Type 7 — Internal contradiction (`internal_contradiction`)

Two author claims cannot both hold: abstract vs results
numbers or directions, methods vs results口径 (outcome
defined one way, reported another), text vs table/figure
description, discussion asserting what results deny.
*Test:* quote both anchors; confirm both are
`author_claim` under the charitable attribution reading;
confirm they concern the same quantity/population (same
qualifiers) — different subgroups or time points are not
contradictions. *Repair:* correct the erroneous side to
match the evidence anchor, or state the distinction that
reconciles them. *Guard:* `reported_view` vs
`author_claim` tension, hypothetical vs finding, and
control-null vs effect are dialectic, not contradiction
(Step 3 attribution decides).

### Type 8 — Unfulfilled commitment (`unfulfilled_commitment`)

The introduction (or abstract) promises a question,
analysis or comparison that methods/results never deliver,
or methods describe an analysis whose results never
appear. *Test:* list commitments from introduction and
abstract; for each, find the delivering anchor in
methods/results/discussion; absent delivery (and not
explained by truncation, Step 1) is the defect. *Repair:*
deliver the analysis, or withdraw/narrow the commitment.
*Guard:* a commitment explicitly deferred to future work
in the text is fulfilled-as-deferred, noted not flagged.

### Type 9 — Valid form, unproven premise (`premise_unproven`)

The chain is valid *given* a premise, but the premise
itself rests on methods, statistics or citations outside
this skill's verdict scope. This is **not a logic defect**
and must not be reported as one. Record it as a routed
premise: the premise, its anchor, what would decide it
(e.g. "randomization audit", "cited source's actual
effect size"), and the consequence if it fails ("main
conclusion falls to associational"). Routed premises keep
the review honest about where logic ends and other reviews
begin, and they protect real logic defects from being
diluted by premise disputes.

### Per-chain verdicts

Each conclusion chain in the map receives exactly one:

- `sound_on_provided_evidence` — premises stated, evidence
  links present, no surviving defect;
- `valid_form_premise_unproven` — chain valid, ≥1 routed
  premise (type 9);
- `invalid` — ≥1 surviving defect of types 1–8 on a
  load-bearing edge;
- `indeterminate` — judgment needs material not provided
  (missing section, unreadable table, truncation); name
  the material.

## Step 6 — Cross-section consistency and coverage

1. **Abstract ↔ results ↔ conclusion alignment.** For each
   load-bearing claim, compare its occurrences across
   sections: same direction, same magnitude (as reported),
   same qualifiers, same strength wording. Every mismatch
   is typed under Step 5 (usually leap, drift or
   contradiction) — this step is the systematic sweep that
   feeds those tests, run even when the script flagged
   nothing.
2. **Text ↔ tables/figures.** Where table/figure content
   is readable, check that text claims about them match
   (direction, which group is higher, what is significant
   as reported). Unreadable tables/figures: mark the
   dependent claims indeterminate, never guess their
   content.
3. **Coverage checklist resolution.** Resolve the six
   classes: argument chain (checked in depth, Steps 3–5);
   factual verification and citation support (checked only
   where a fact/citation carries a premise — otherwise
   routed with the premise named); method design and
   statistical reporting (checked only where they change
   what a claim may assert — design–verb mismatch, reversed
   direction, significance language contradicting reported
   statistics; no recomputation); academic norms (visible
   signals only: missing ethics/funding/data-availability
   statements where the case material shows their absence,
   duplicate-publication signals in provided material).
   Each class ends checked / routed / not applicable /
   not checked + reason.

## Step 7 — Severity grading and minimal repairs

Grade by consequence for the manuscript's conclusions, not
by defect type alone:

- **S1 — breaks the argument.** A load-bearing chain is
  invalid: the main conclusion, as printed, does not
  follow (causal conclusion on a correlational design;
  equivocation on the term the conclusion trades on;
  contradiction reversing a reported direction). Repair
  requires changing the conclusion or adding decisive
  evidence.
- **S2 — weakens the argument.** The conclusion survives
  in narrowed form: scope drift beyond the studied
  population, an unexcluded alternative that qualifies
  (not voids) the claim, an unfulfilled secondary
  commitment, strength escalation in the abstract that the
  body itself states correctly. Repair is a rewrite or a
  bounded addition.
- **S3 — presentational.** The reasoning is intact under
  the charitable reading but the text invites misreading:
  an unstated premise a reader must supply, a term used
  loosely where the definition is recoverable, a
  commitment fulfilled but hard to locate. Repair is
  stating, renaming or signposting.

Every finding carries exactly one **minimal repair**, the
smallest change that removes the defect, chosen from:
narrow the claim (state the supported strength/scope);
state the missing premise; restore the dropped qualifier;
fix the term to one definition (or rename); address the
named alternative (analysis or explicit qualification);
correct the contradicting passage to the evidence anchor;
deliver or withdraw the commitment; replace the circular
premise with its evidence link. "Strengthen the
argumentation" and "add more discussion" are not repairs.
Where the honest repair is new evidence the authors may
not have, say so and give the fallback narrowing.

Distinguish in every finding: **error** (defect confirmed
against anchors), **insufficient evidence** (indeterminate
or routed premise — judgment suspended, deciding material
named), **advisory** (S3 precision improvements). Never
inflate an advisory into an error or bury a contradiction
as a suggestion.

## Step 8 — Assemble, self-audit, deliver

Deliverables per case (mapped into `output_contract`
fields):

1. **Argument map** (`argument-map.template.json` schema):
   nodes, edges, load-bearing marks, per-chain verdicts,
   charitable premises marked.
2. **Findings list**: every Step 5 finding — type, anchors
   with verbatim excerpts, steelman note, severity,
   minimal repair; plus the negative-test record (tests
   run with no defect) and routed premises (type 9).
3. **Claim inventory**: the Step 3 table (claim_id, text,
   anchor, attribution, qualifiers, map node, disposition:
   sound / defect-linked / routed / unchecked + reason).
4. **Coverage checklist**: six classes resolved (Step 6).
5. **Status block**: completed/partial, materials and
   truncation state, script run record, uncertainties,
   unchecked items.

Self-audit before finalizing:

- Inventory claims = map claim nodes (counts reconcile);
  every claim has a disposition or an explicit unchecked
  mark.
- Every finding quotes the anchor(s) that collide; every
  S1 names the main conclusion it breaks. No finding rests
  on a passage that was not provided.
- Every script flag is accounted for: became a finding,
  was cleared by the steelman/attribution test (reason
  recorded), or is listed unchecked. Script silence was
  not treated as clearance — the Step 5 tests and Step 6
  sweep ran regardless.
- Attribution re-check: no finding treats a
  `reported_view`, `hypothetical` or `control_or_design`
  passage as an author assertion.
- Severity follows consequence: re-read S1 items and
  confirm each survives the steelman; re-read S3 items and
  confirm none is a buried S1.
- Repairs are minimal and executable: each names the
  sentence or premise to change and the replacement
  strength/scope/wording, and none invents evidence,
  citations or numbers absent from the provided material.
- Re-running the review mentally from the map and anchors
  alone reproduces the same verdicts; if a finding needs
  unstated knowledge, the finding is incomplete — fix it
  or downgrade it to indeterminate.

## Failure handling

- **PDF unparseable / scanned without text layer** —
  review what is extractable, mark affected claims and
  tests indeterminate with the reason, deliver partial;
  never reconstruct text from the title or abstract.
- **Truncated manuscript** — record the truncation
  evidence (Step 1); absence-based findings
  (unfulfilled commitment, missing alternative discussion)
  become indeterminate where the cut could explain the
  absence; never claim a full-text review.
- **Missing section** (no discussion, no methods) — run
  the tests that remain decidable; chains depending on the
  missing section are indeterminate; the missing section
  itself is reported as a material gap, not a logic
  defect.
- **Unreadable tables/figures** — claims depending on them
  are indeterminate; text-internal consistency among the
  readable parts is still checked.
- **Ambiguous attribution or terminology** — judge under
  the charitable reading, record the alternative reading,
  flag the ambiguity as S3 at most.
- **Very long manuscripts** — prioritize abstract,
  conclusion, results, discussion; introduction and
  background claims still enter the inventory, possibly as
  unchecked with reason if budget runs out. Cross-section
  tests (Step 6) are never the part dropped silently:
  if they cannot run, status is partial and says so.
- **Budget exhaustion** — finalize the provisional result
  as partial with unchecked claims and unrun tests
  enumerated; an honest partial map beats a
  complete-looking one with guessed verdicts.

## Configuration notes

- **Claim granularity**: sentence-level by default; split
  compound sentences when parts have different support or
  qualifiers. Captions and headings that assert results
  are claims.
- **Key terms**: default tracking = defined terms +
  quoted terms + terms in the main conclusion; override
  or extend with the script's `--terms` and record the
  list used.
- **Section aliases**: English and Chinese headings are
  recognized by the script; unrecognized headings fall
  back to manual section assignment, recorded in the work
  log.
- **Severity calibration**: S1 requires a load-bearing
  edge; the same defect type on a side remark is S2/S3.
  State any deviation from Step 7 defaults in the status
  block.
- **Prioritization under budget**: main-conclusion chains
  first (abstract/conclusion claims and their premises),
  then results/discussion chains, then background claims.

## Hard rules

- No finding without anchor(s) and verbatim excerpt(s), or
  an explicit indeterminate mark naming the missing
  material.
- No defect verdict before the steelman: a finding must
  state why the strongest charitable reading does not
  repair it (or be downgraded to S3).
- Never fault logic for an unproven premise: route it
  (type 9) and state the consequence if it fails.
- Never invent manuscript content, quotations, numbers,
  cited-source content, or an opponent's position.
- Reported views, marked hypotheticals and control
  conditions are never reported as author contradictions.
- Script flags are candidates, never findings; script
  silence is never clearance.
- This review judges whether conclusions follow from the
  paper's own premises and evidence as provided; it does
  not re-adjudicate the underlying science and says so in
  the output.

## Bundled resources

- `logic_inventory.py` — mechanical argument inventory
  (anchors, claim-like sentences with strength tags,
  escalation / equivocation / circularity candidates).
  Stdlib only; an inventory aid, not a verdict.
- `argument-map.template.json` — argument-map and
  findings schema.
- `sample/sample-manuscript.md` — fictional self-test
  manuscript with planted defects; `sample/inventory.json`
  is the recorded script output on it.
- `self-test.md` — recorded run: script output, worked
  argument map, steelman, and findings covering the
  planted leap, equivocation, scope drift, circularity
  and missing alternative, plus the false-positive guards.
