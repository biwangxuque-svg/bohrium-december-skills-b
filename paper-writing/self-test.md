# Self-test — evidence-grounded-paper-writing

All sample materials are constructed for this self-test (a fictional
photocatalyst study). They are illustrative only and are not case
answers. Outputs below are real runs of
`scripts/check_manuscript.py` (stdlib only, Python 3).

## Sample materials

- `sample/manifest.json` — materials manifest: 5 quantities
  (degradation efficiency 87.3%, 120 independent runs, 180 °C,
  p = 0.003, k = 0.042 per minute), 3 references (chen2021 lacks a
  venue in the "materials", on purpose), 1 glossary term
  (photocatalyst), 8 required sections, Figure 1–2, Table 1.
- `sample/draft-flawed.md` — a draft with planted defects.
- `sample/draft-corrected.md` — the same draft after fixing every
  error-class finding against the manifest.

## Run 1 — flawed draft (planted defects)

```
python3 scripts/check_manuscript.py sample/draft-flawed.md sample/manifest.json \
    --out sample/report-flawed.json --md sample/report-flawed.md
```

Result: **6 errors, 7 warnings, 1 placeholder, exit code 1.**
Every planted defect was caught:

| Planted defect | Checker finding |
|---|---|
| Abstract reports efficiency 83.7% (digits transposed vs source 87.3%) | `numeric_mismatch` [Abstract, line 5] |
| Methods reports 102 independent runs (manifest: 120) | `numeric_mismatch` [Methods, line 13] |
| Citation [wang2022] not in provided references | `unresolved_citation` [Introduction, line 9] |
| Reference-list entry [wang2022] with invented details | `phantom_reference_entry` [References, line 35] |
| Required "Data availability" section absent | `missing_section` |
| Text cites "Table 3", which does not exist | `undeclared_figure_table` [Results, line 17] |
| "37% lower treatment cost" — no material source | `untraceable_number` 37 [Discussion, line 21] |
| park2021 provided but never cited | `uncited_reference` |
| chen2021 venue missing in materials | `reference_field_missing` (flagged, not reconstructed) |
| "photo-catalyst" variant spelling | `term_variant` [Methods, line 13] |
| Figure 2 declared but never mentioned | `unmentioned_figure_table` |
| `[AUTHOR: confirm funding grant number]` | placeholder inventory [Funding, line 29] |

The two mismatched numbers (83.7, 102) are additionally flagged as
untraceable, which is correct: neither value exists in the
materials.

## Run 2 — corrected draft

```
python3 scripts/check_manuscript.py sample/draft-corrected.md sample/manifest.json \
    --out sample/report-corrected.json --md sample/report-corrected.md
```

Result: **0 errors, 1 warning, 1 placeholder, exit code 0.**

The surviving warning is deliberate: chen2021's venue is absent
from the provided materials, so the checker keeps flagging it for
the author instead of letting the draft reconstruct it. The
funding placeholder likewise remains inventoried as author input
still needed. Warnings and placeholders are reported, not hidden —
only errors block delivery.

## Run 3 — bad input and determinism

- Missing draft file → `bad input: ...`, exit code 2.
- Re-running Run 1 produces a byte-identical JSON report
  (`diff` clean).

## Written excerpt (from the corrected sample draft)

The corrected abstract shows the target register — every number
traceable to the manifest, claims at earned strength:

> We report a composite photocatalyst for the visible-light
> degradation of methylene blue. Across 120 independent runs, the
> catalyst achieved a degradation efficiency of 87.3% under the
> tested conditions, with a pseudo-first-order rate constant of
> k = 0.042 per minute. The improvement over the unmodified
> catalyst was statistically significant (p = 0.003). These
> results indicate that the composite is a promising candidate for
> dye wastewater treatment.

## Limits of the checker (stated honestly)

- The checker verifies numbers, citations, terminology, and
  structure mechanically. It cannot verify that a cited work
  actually supports the sentence it sits in — that binding is the
  agent's job in Step 4.2 of SKILL.md, audited via the claim map.
- Numeric matching uses each quantity's regex `pattern` when
  provided, else alias-line scanning; quantities reported in
  unusual phrasings may need a pattern added to the manifest.
- Citation detection covers bracket keys (`[key]`, `[@key]`).
  Author–year citations in prose form ("Chen et al. (2021)") are
  not machine-checked; SKILL.md requires citation keys in the
  working draft so the checker can resolve them, with final
  formatting applied afterwards.

---

# v2 — contract driver, claim ledger, rigor gates (2026-12-08)

v2 keeps the v1 sample story and adds: a case driver
(`scripts/paper_writing.py`: init / validate-manifest / check /
finalize / verify) that fills the case `output_contract` into
`result.json`, a claim ledger (`sample/claims.json`, C1–C7),
derived-number recomputation, design-gated overclaim checks,
author-year and numbered citation resolution, reference-entry
detail checks, caption checks, structure upgrades, and a
SHA-256 verify gate. The v1 limit "author–year citations are not
machine-checked" is closed in v2.

## Run 4 — v2 checker on the extended sample

Sample extended for v2: manifest gains `design` (experimental,
RQ1), `baseline_efficiency` 61.0, derived `relative_improvement`
43.1 with formula `(degradation_efficiency - baseline_efficiency)
/ baseline_efficiency * 100`, abbreviation MB, declarations,
per-section word limit; flawed draft gains five new planted
defects (MB never defined, derived value misreported as 48.2%,
Figure 1 caption 83.7%, "no effect on solution pH", a hedge-stacked
sentence, a duplicated conclusion sentence).

Flawed draft (`sample/report-flawed.json`, exit 1):
**10 errors, 19 warnings, 1 placeholder**; claims 6/7 written,
7 anchored, 3 unanchored factual sentences. Errors:
`numeric_mismatch` ×4 (abstract 83.7 vs 87.3; 102 vs 120 runs;
derived 48.2 vs recomputed 43.114754; Figure 1 caption 83.7),
`caption_number_mismatch`, `declaration_missing` +
`missing_section` (Data availability), `phantom_reference_entry`,
`undeclared_figure_table` (Table 3), `unresolved_citation`
[wang2022]. Warnings include `absence_overclaim` (pH sentence),
`hedge_stacking` (4 hedges), `duplicate_sentence`,
`abbreviation_not_defined` (MB), `caption_missing` ×2,
`caption_number_not_supported`, `claim_not_written` (C5, because
the draft writes 48.2 where the ledger claim says 43.1),
`rq_not_stated`, `term_variant`, `uncited_reference`,
`unmentioned_figure_table`, `untraceable_number` ×5,
`unanchored_claims` (102-runs sentence, 37% cost sentence, pH
absence sentence). Derived recomputation: declared 43.1,
recomputed 43.11475409836065, tolerance 0.05 — OK.

Corrected draft (`sample/report-corrected.json`, exit 0):
**0 errors, 1 warning, 1 placeholder**; claims 7/7 written and
anchored, 0 unanchored; quantity-by-section table shows
degradation_efficiency = 87.3 in Abstract, Results, Discussion,
Conclusion. The one warning is the deliberate materials gap
(chen2021 venue) and the placeholder is the funding grant number —
both reported, not hidden.

## Run 5 — ground-truth suite (`sample/selftest_v2.py`)

63 assertions, all passing (real run, exit 0):

- T0 v1 regression: all v1 error classes still caught; corrected
  draft 0 errors.
- T1 derived mismatch (declared 50.0 vs formula) caught;
  proportion form 0.873 accepted only when `forms` declares it.
- T2 observational design: causal verbs, absence claim, p = 0.21
  claimed significant (error), hedge stacking, duplicate and
  over-long sentences all flagged; causal wording passes under
  the experimental design.
- T3 author-year phantom (Wang et al. (2022)) caught; narrative
  Park and Kim (2021) resolves; reference-entry year 2020 vs
  manifest 2021 caught (DOI `example.chen2021` no longer
  masquerades as the year); numbered citation [4] out of range
  caught.
- T4 conflicted quantity: silent single-value reporting →
  `conflict_not_surfaced`; both values + disagreement note passes.
- T5 caption reporting a real but unsupported quantity →
  warning only, no false error.
- T6 missing declaration, out-of-order sections, abstract without
  quantities, per-section word limit all caught.
- T7 claim anchored to a quantity absent from its section,
  causal claim under observational design, unanswered research
  question, discussion claim without results anchor all caught.
- T8 platform-layout simulation (skill at `skills/weekly-skill`,
  inputs at `input/`, work/output under `app/`): init writes the
  provisional set with all contract fields; validate-manifest,
  check, finalize, verify all pass; `journal_submission_id` stays
  null + unfilled with `status: partial`; finalize twice is
  byte-identical; tampering with the delivered manuscript makes
  verify FAIL; finalize with a missing draft still writes an
  honest partial set whose integrity verify PASSes.
- T9 validate-manifest rejects a quantity without source and a
  derived formula naming an unknown id.

## Run 6 — sample finalize/verify

```
finalized: status=partial, errors=0, warnings=1, placeholders=1,
unfilled=['journal_submission_id']
verify: PASS (status=partial)
```

`sample/result.json` is that output: manuscript text inline,
fact-source mapping with the derived formula and recomputation,
hash-bound consistency summary, one declared unfilled field.

## v2 limits (stated honestly)

- The checker verifies consistency with the manifest, not the
  manifest's transcription accuracy against the materials;
  `validate-manifest` enforces sources and formula sanity only.
- Citation support (does the cited work say this?) remains a
  reading judgment in the section-checklist step; the checker
  resolves identity and details, and flags over-citation.
- Language gates are mechanical (verb/hedge lists, sentence
  length) in English and Chinese; unusual phrasings can evade
  them, and borderline causal verbs in experimental writing are
  allowed by design.
- Quantity matching prefers manifest `pattern`s; a quantity
  reported in a phrasing its pattern does not bridge is caught
  only by the untraceable-number scan if the value differs.

## v3 verification (2026-12-09) — mining pipeline, three-step path

v3 replaces v2's hand-written manifest/claims workflow with a
deterministic mining pass (`scripts/mine.py`) and a three-step main
path (`run-case` → checklist via `overrides.json` or direct
manuscript edits → `build` + `verify`). `scripts/check_manuscript.py`
is unchanged from v2; `finalize` remains as a thin wrapper over the
shared assembly. All numbers below are from real runs of
`python3 sample/selftest_v3.py` (61 passed, 0 failed) plus the v2
regression (`python3 sample/selftest_v2.py`: 63 passed, 0 failed).

### Chinese end-to-end case (observational, numbered citations)

Synthetic case: 8 required sections including 基金信息， numbered
citations, 3000-word cap; materials = CSV results table, Markdown
protocol with a reference list, BibTeX file, figure caption, a PDF
(with a FlateDecode text stream), and a DOCX.

- **Lazy-agent path**: one `run-case` call produced the complete
  deliverable set with **0 checker errors**; claims 32/32 written,
  32/32 anchored, 0 unanchored sentences. Status is an honest
  `partial`: three declarations (funding/ethics/conflicts) are
  absent from the materials and stay `[AUTHOR: ...]` placeholders;
  one contract field (`journal_submission_id`) has no honest source
  and is listed unfilled. Contract fields given in Chinese
  （稿件/摘要/事实来源映射/章节结构/覆盖对账） are filled by the
  two-level matcher.
- **Mining hits**: 16 quantities (12 high / 4 medium confidence)
  including the CSV table values, `p = 0.003`, `n = 120` runs,
  mean ± SD split into mean and SD quantities, a 95% CI pair,
  ranged endpoints, PDF-extracted 180 °C, DOCX-extracted 42 mg/L;
  1 derived relative change (43.11%, formula-recomputed); the
  prose-vs-table conflict on degradation efficiency (87.3 vs 85.1)
  is surfaced as a conflicted quantity with both values reported
  in the draft; 4 references (3 BibTeX + 1 reference-list line)
  with DOI mining; 1 figure + 1 table with supports; design
  detected as observational from the explicit statement, causal
  evidence sentences softened （提高了→高出， 证明→表明）, and the
  one over-strong significance sentence corrected because p = 0.12.
- **Overrides**: a quantity patch (42 → 45 mg/L) plus a section
  append produced a rebuilt draft with 45 mg/L, 0 errors, and both
  changes in `change_records`.
- **Agent-edit repair**: a hand-edited manuscript containing a
  wrong number (999), a phantom citation ([nonexistent2020]), and
  an absence overclaim was repaired by `build` to 0 errors with
  the phantom citation stripped and every repair recorded.
- **Determinism**: two `run-case` runs produce byte-identical
  `result.json` and `manuscript.md`.
- **Platform layout**: skill copied to `skills/weekly-skill`,
  commands run via `bash -c` from cwd `/` with fresh shells (no
  shell variables), `verify` PASS.

### English end-to-end case (experimental, author-year citations)

- One `run-case` call reached **status=complete** (0 errors, no
  unfilled fields, no placeholders — all four declarations mined
  from the materials), claims 16/16 written and anchored,
  0 unanchored sentences, author-year citation "(Chen et al.,
  2021)" resolved, derived relative change present, `verify` PASS.

### Defects found by the v3 tests and fixed during development

- Checker claim keywords generated from CJK labels produced
  keywords absent from the draft (e.g. 温度）; keywords now derive
  from the generated sentence itself.
- Prose mining double-counted CSV table values; table files are
  excluded from prose mining.
- Numbered citations ([1]) were counted as untraceable numbers;
  citation ordinals are whitelisted under the numbered style.
- BibTeX last-field regex missed entries without trailing newline;
  DOI regex missed DOIs ending at line end.
- P-value pattern bridge (40 chars) failed on natural sentences;
  widened to 80 and the significance wording is stripped from the
  mined label.
- Declaration sentences and reference-list lines leaked into the
  evidence index (duplicate sentences); both are now excluded.
- Grant-number fragments (SRC-2024-118) were mined as quantities;
  identifier fragments and declaration sentences are skipped.
- The repair loop could append the same quantity sentence twice;
  guarded.

### Honest boundaries (v3)

- Mining is pattern-based: quantities phrased unusually, numbers
  existing only inside figure images, scanned PDFs without a text
  layer, and implicit definitions can be missed. The coverage
  reconciliation accounts for every material file and mined
  quantity, and misses surface in `review_checklist.md`.
- PDF extraction covers FlateDecode text streams (Tj/TJ); DOCX
  covers `word/document.xml` text. Images are registered as
  figures, not OCR'd.
- Causal softening is a word-list rewrite; it is recorded in
  `evidence.json` changes and the checklist for review.
- Design detection prefers explicit statements, else cue scoring;
  with no signal it defaults to observational (conservative
  gating) and the checklist asks for confirmation.

## v4 verification (2026-12-09) — argument structure, citation support, revision mode

### Version audit (v1 64.0 → v2 61.67 → v3 60.33)

- **v1** was agent-authored: the agent read the materials,
  hand-wrote the manifest and claim ledger, wrote the prose
  itself, and judged citation support by reading (claim map).
  Depth was real; delivery friction was the weakness
  (author-year citations unchecked, contract filling manual).
- **v2** kept agent authorship and added the case driver, derived
  recomputation, design gating, three citation styles, reference
  detail checks, and the hash verify gate — but lengthened the
  path (init → transcribe materials into a manifest → validate →
  write → check → finalize). Under a bounded replay budget the
  transcription burden consumed the writing budget.
- **v3** replaced authorship with mechanical mining + template
  draft generation. Delivery friction vanished and the checker
  passed by construction, but the manuscript became material
  stacking: formulaic abstract, one "X was Y" sentence per
  quantity, discussion restating numbers, and — worst — every
  uncited reference received an identical filler sentence
  ("related work provides background for this study [ref]"),
  a decorative citation by construction. Primary quantities were
  ranked alphabetically, background sentences were dumped into
  the Discussion, revision/bilingual/length-targeted tasks were
  unhandled, and PDF text extraction covered only plain
  FlateDecode Tj/TJ. The v3 self-test celebrated "0 checker
  errors" on a draft the checker was guaranteed to pass.

### v4 changes

Primary-outcome ranking (RQ linkage, derived involvement,
p-pairing, evidence mentions); Results as comparison narrative;
Discussion as principal finding → literature comparison →
interpretation → fact-based limitations; citations bound only
where content overlaps or evidence binds (unbound references
stay uncited and are checklist items); `argument_map.json/.md`
and `citation_audit.json` deliverables; `section_briefs.md`
rewrite briefs for Step 2; revision mode (prior draft as base,
excluded from evidence mining, ledger built from the draft's own
sentences); bilingual abstracts; word-limit evidence spending;
checker gates `decorative_citation`, `citation_support_weak`,
`abstract_missing_element`, `discussion_no_interpretation`,
`results_no_comparison`; abbreviation first-use insertion;
mixed-language sentence splitting; PDF hex-string TJ extraction
with kerning spaces. A latent crash was found and fixed:
derived quantities carry no `form` field, and the
quantity-not-reported repair crashed on them (exposed by the
revision case, where the prior draft legitimately lacks the
derived value).

### Real runs

`python3 sample/selftest_v4.py` — **44 passed, 0 failed**:

- Case A (Chinese observational, bracket citations): lazy-agent
  `run-case` reaches 0 errors; Results opens with the comparison
  sentence (87.3% vs 61%, derived 43.11%, p = 0.003); no
  decorative or weak-support findings; argument map carries
  primary/comparator/derived/significance roles; citation audit
  supported ≥ 1, unverified = 0; the unbound park2021 reference
  is not decoratively cited; observational limitations cite
  residual confounding from the design fact; verify PASS;
  two runs byte-identical.
- Case B (revision): the author's sentence "具有应用前景" survives,
  the planted 83.7 is repaired to the manifest 87.3, the phantom
  [wang2022] is stripped, errors = 0, change records name the
  revision mode, the ledger contains the draft's own 83.7 claim,
  and the prior draft's numbers create no quantity conflict.
- Case C (bilingual + 1200-word cap): both abstracts present and
  carrying 87.3; word count lands between 720 and 1200 (length
  targeting spends evidence instead of stubbing); errors = 0.
- Case D (checker gates): the planted draft triggers all five v4
  gates; the fixed draft clears all five with 0 errors.
- Case E (primary selection): with "absorbance" alphabetically
  first, the argument map still headlines degradation efficiency
  and the abstract carries 87.3 with the 43.11% derived change.
- Platform layout (skill at `skills/weekly-skill`, fresh shells,
  cwd `/`): run-case + verify PASS.

Regressions: `sample/selftest_v2.py` 63/63, `sample/selftest_v3.py`
61/61. The v2 sample reports were regenerated: the flawed draft
now shows 10 errors / 20 warnings (the new
`abstract_missing_element` gate catches its missing methods
element); the corrected draft is unchanged at 0 errors /
1 warning / 1 placeholder. The English end-to-end case reaches
status=complete with 17/17 claims anchored and 1 warning.

### Honest boundaries (v4)

- The mechanical draft is an argument-structured scaffold, not
  finished prose; Step 2's brief-guided rewrite is where voice
  is won, and a lazy replay that skips it delivers plain but
  correct, comparison-led text.
- Citation support is machine-verified for evidence binding and
  title overlap; semantic support beyond that — and all
  cross-language support — remains a reading judgment, surfaced
  per citation in `citation_audit.json`.
- Literature comparison framing follows agreement/contrast cues
  in the materials; without cues it stays neutral and the
  checklist asks for a full-text judgment.
- Mining remains pattern-based (PDF: FlateDecode text streams
  incl. hex strings; figure-image numbers are not OCR'd);
  misses surface in coverage and the checklist.

## v5 verification (2026-12-09) — defect repairs only, no new deliverable types

v5 is a conservative repair release: same three-step path, same
deliverable set, same argument pipeline. It fixes defects that
were confirmed by planted probes against the v4 code (each probe
reproduced the failure before the fix and passes after), completes
contract-field coverage, and hardens the existing artifacts. No
new file types were added.

### Confirmed defects and dispositions

- **D1 Chinese author–year parsing** (`check_manuscript.py`):
  "本研究于（2023）年启动" was reported as an unresolved citation
  error, and "研究表明陈等（2021）" captured "表明陈" and missed
  the real citation. Fixed with surname-anchored parsing
  (common-surname set; a bare surname needs 等 or a manifest
  surname match). 陈等（2021） now resolves; year prose is clean.
- **D2 Citation contradiction undetected**: "stability improved
  significantly [wang2020]" over bound evidence "no significant
  difference (p = 0.42)" passed every gate, and the audit even
  called it supported. New `citation_support_contradicted`
  warning + audit verdict `contradicted` (polarity patterns over
  bound evidence, else the reference title; mixed evidence with
  genuine support is not flagged). Repair replaces the sentence
  with the bound evidence wording, or strips only the citation
  when the sentence reports this study's own numbers.
- **D3 Decorative-citation surface too narrow + number exemption**:
  only five exact filler phrases were caught, and any number in
  the sentence exempted a zero-overlap citation. The phrase list
  grew to 16 (incl. Chinese filler), a structural test catches
  short generic sentences, and the number exemption now requires
  the number to appear in the bound evidence or title.
- **D4 Claim anchors verified per section, not per sentence**: a
  claim whose keywords sat in one sentence and its value in the
  next counted as anchored, violating the skill's own
  one-claim-one-anchor rule. Anchors are now verified inside the
  claim's sentence (`claim_anchor_not_in_sentence`); the repair
  appends the missing anchor to that sentence, preferring
  candidates that already carry part of the anchor so a bare
  assertion sharing the claim's keywords is not laundered into
  the claim sentence. Limitation claims no longer force a results
  quantity anchor.
- **D5 Sourceless property assertions invisible**: "该复合催化剂
  具有优异的长期运行稳定性，适合大规模工业应用。" produced no
  finding, and unanchored sentences had no repair path. Assertion
  cues （优异/适合/excellent/suitable for/…) now inventory such
  sentences in assertion-bearing sections (modal/future/meta and
  bounded-honesty sentences excluded). Disposal anchors a
  sentence when material evidence covers a substantial share of
  it (≥35% token coverage), anchors it to a manifest quantity it
  reports, keeps close paraphrases flagged for human anchoring,
  and removes unsupported assertions with a change record.
  Section resolution for the assertion gate goes through the
  manifest's alias-carrying requirements (a bare canon string
  never matched a Chinese heading, silently disabling the gate
  on Chinese drafts), and ledger coverage now requires the
  sentence to carry the claim (all keywords or ≥60% of the
  statement) instead of one shared topic word.
- **D6 Missing-section insertion broke order**: a repaired
  Methods landed after Conclusion, leaving `section_out_of_order`
  unfixable. Insertion is now order-aware, with a reorder repair.
- **D7 Numeric repair corrupted text**: two wrong values on one
  line produced "across1202 independent runs" (stale offsets).
  Repairs now re-read the line per quantity and splice
  right-to-left; quantities without a pattern get a synthesized
  one. Digits inside bracket citation tokens ([chen2021]) are
  never captured as quantities, generic p-value patterns require
  a label keyword in the same sentence (other comparisons' p
  values are no longer "repaired" into this quantity's value),
  and `P_VALUE_RE` now matches Chinese-adjacent forms
  ("显示p = 0.42", "p为0.42") that a `\b` boundary silently
  missed.
- **D8 Caption repair replaced the wrong number**: "Degradation
  at 180 °C reached 83.7%" became "at 87.3 °C reached 83.7%".
  The repair now replaces only the token the finding names.
- **D9 Language warnings had no repair path** (causal wording,
  absence overclaims, hedge stacking, duplicates, long sentences,
  term variants): all now repaired in `build` (transitive causal
  verbs get an associational frame; absence claims rewrite to
  non-significance only with a grounding p ≥ 0.05, choosing the
  best-overlapping p quantity). Repairs locate sentences by the
  quoted text in the finding, not by line number, so earlier
  insertions cannot shift them onto the wrong text. Research
  questions and disclaimer uses ("rather than causal effects")
  no longer trigger the causal gate, and citations are never
  bound onto question sentences.
- **D10 Contract alias gaps**: 9 of 13 plausible topic-spec
  Chinese fields （目标产物/来源定位/证据定位/材料缺口/版本与边界/
  待核清单/人工确认项/可编辑稿件/修改差异） went unfilled. Aliases
  completed; `版本与边界` fills with a composite (change records
  + manual-confirmation items + material gaps) and `待核清单`
  with the review checklist, assembled to a fixpoint so the
  embedded checklist and the unfilled list agree.
- **D11 Evidence-empty sections could still read `complete`**:
  the empty-section list came from the mined draft, so an
  agent edit that emptied a section was invisible. Assembly now
  re-derives evidence-empty sections from the delivered draft
  (bounded statement, empty/stub body, result-bearing section
  with no anchor, or short anchorless section) and blocks
  `complete`; `verify` enforces the same.
- **D12 Sentence classification order** misrouted number-bearing
  gap/conclusion sentences to Results; reordered.
- **D13 Negative results were dropped**: "两组间无差异
  （p = 0.42）。" was skipped as an absence claim. With a p-value
  it is now retained, reworded as non-significance, and the
  rewrite is recorded; short numeric sentences are no longer
  dropped by the fragment length guard.
- **D14 Declaration mining over-claimed**: any cue sentence
  ("伦理问题备受关注") counted as a provided ethics declaration.
  Strong patterns (approval + committee/number, funding +
  grant/number, data availability + access route) are required
  for `provided`; weak cues become checklist candidates.
- **D15 Abbreviation expansion guard** accepted almost any
  preceding words; now requires the expansion's last word to end
  with the abbreviation's last letter plus subsequence initials.
- **D16 Evidence quantity linking** used substring matching
  ("efficiency" inside "inefficiency"); now word-boundary based.
- **D17 Undeclared figures/tables were registered as if real**
  with a fabricated caption ("Chart provided in the
  materials."). They are now registered as unconfirmed with an
  honest caption and a checklist MISSING item.
- **D18** Chinese descriptive 从X到Y changes were flagged causal
  (the exemption was English-only); **D19** the significance
  repair could produce double negatives; **D20** digit-to-word
  evidence rescue left no change record. All fixed.

### Real runs

`python3 sample/selftest_v5.py` — **42 passed, 0 failed**:

- Case F (planted ground truth): contradicted citation flagged
  and repaired to the evidence wording; ZH author–year traps
  clean; sourceless assertion inventoried and removed with a
  record; claim anchor moved into its sentence; caption token
  repaired precisely (180 kept, 83.7 → 87.3); decorative filler
  and the number-exemption trap both flagged; two wrong numbers
  on one line repaired intact; missing Methods inserted in
  declared order; causal wording softened transitively; absence
  claim rewritten with its p-value; duplicate removed; 13
  topic-spec contract fields all filled; negative result
  retained as 未见显著差异； ethics accepted only from the
  approval sentence, weak cue surfaced as candidate.
- Case G (Chinese end-to-end): 0 errors, no phantom ZH
  citations, contract fields 目标产物/事实与来源映射/版本与边界/
  待核清单/输入标识/来源定位 all filled (checklist embedded),
  ethics stays an honest placeholder with a CONFIRM candidate
  item, claims fully anchored, unanchored 0, verify PASS.
- Case H (agent-edit build): planted sourceless assertion and
  causal wording in a hand-edited manuscript are removed/
  softened by `build` with change records; verify PASS.
- Case I: evidence-empty sections block `complete`
  (status partial, sections named); verify PASS on the honest
  partial.
- Platform layout + determinism: skill at `skills/weekly-skill`,
  fresh shells, cwd `/`; two runs byte-identical.

Regressions with unchanged assertions: `sample/selftest_v2.py`
63/63, `sample/selftest_v3.py` 61/61, `sample/selftest_v4.py`
44/44. Sample reports regenerated: the flawed draft now shows
10 errors / **21 warnings** (the new `claim_anchor_not_in_sentence`
gate catches claim C5's misplaced anchor), claims 6/7 written,
6 anchored, 3 unanchored; the corrected draft is unchanged at
0 errors / 1 warning / 1 placeholder, claims 7/7 anchored.
`sample/result.json` regenerated via finalize + verify PASS
(status partial, `journal_submission_id` unfilled as before).

### Honest boundaries (v5)

- Contradiction detection is polarity-pattern based over bound
  evidence or the reference title; paraphrased contradictions
  and cross-language support remain reading judgments.
- `material` claim anchors are ledger assertions the checker
  cannot verify mechanically; quantity/reference/figure anchors
  are verified in-sentence.
- Assertion disposal deletes only sentences with no substantial
  evidence coverage and no reported manifest quantity; close
  paraphrases stay flagged for human anchoring. Every removal
  is recorded with the sentence text.
- Evidence-empty detection is structural (bounded statement,
  stub length, anchor presence), not a quality judgment: a long
  anchorless Methods section can still pass it, and the
  checklist remains the place where thin sections are judged.
- All v4 boundaries stand: mining is pattern-based, semantic
  citation support is a reading judgment, and the mechanical
  draft is a scaffold for Step 2 rewriting.
