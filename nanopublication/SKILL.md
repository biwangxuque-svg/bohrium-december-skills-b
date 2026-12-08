---
name: nanopublication-claims
description: Turn a research paper's key conclusions into nanopublications — atomic, individually falsifiable assertions, each bound to the smallest supporting evidence fragment with a source locator, structured as subject–predicate–object with a controlled predicate vocabulary, hedges and conditions preserved, serialized as TriG nanopublications (Head/Assertion/Provenance/PublicationInfo) plus a JSON mirror, and validated by a checker script for missing provenance, compound assertions, ungrounded terms, strength upgrades and duplicates. Use when paper claims must become machine-readable knowledge units a reviewer can trace back to the exact paragraph, table or figure.
---

# Nanopublication — 断言拆分、证据绑定与结构化导出

## Runtime contract (read first)

- Inputs live under `/input/` (`case.json`, `task.md`, plus the
  material files they reference — papers as PDF/XML/text, claim
  lists, ontologies or vocabularies when provided). Read the
  actual files; never infer content from file names or labels.
  When a case supplies several papers, each paper keeps its own
  identity: title/authors/year/DOI belong to the paper they name
  and are never copied onto another paper.
- Work under `/app/work/`. Deliver under `/app/output/`:
  - `result.json` — `case_id` + every field the case's
    `output_contract` requires + `status`, `evidence`,
    `uncertainties`
  - `nanopubs.trig` — the nanopublications (TriG, four graphs
    each: Head, Assertion, Provenance, PublicationInfo)
  - `nanopubs.json` — JSON mirror of the same content for
    consumers that do not parse RDF
  - `validation_report.json` / `validation_report.md` — the
    checker output, verbatim
  - `claims.json` — the claim records the nanopubs were built
    from (the auditable intermediate)
- Write a provisional `result.json` early (case_id + contract
  fields + status), then improve. A partial result must name
  its limits. **Never fabricate claims, evidence fragments,
  locators, DOIs, authors or years the material does not
  contain.** Local URIs (`urn:nanopub:local:…`) are
  placeholders, not minted trusty URIs — say so wherever they
  appear. When the material gives paragraph IDs (e.g. JATS),
  anchor to those; do not invent PDF page numbers for a
  package that has none.

## The contract

1. **One assertion per nanopub.** Each nanopublication carries
   exactly one claim that can be judged true or false on its
   own. A paragraph is never stuffed into one "assertion"
   field; compound sentences are split (Step 3).
2. **Every assertion is evidence-bound.** Each claim carries
   ≥1 evidence anchor `{source_id, locator, quote,
   evidence_type}` — the smallest fragment that supports the
   claim, with its position in the source. No anchor, no
   nanopub (the claim is reported as unsupported instead).
3. **No claim is stronger than its source.** Hedges
   ("suggests", "may", "associated with"), conditions (dose,
   organism, n, baseline) and scope limits travel inside the
   assertion and its qualifiers. Association never becomes
   causation; "not significant" never becomes "no effect".
4. **Terms are grounded or flagged.** Subject/object terms use
   the source's own vocabulary or an ontology IRI the material
   provides. A term grounded in neither is marked
   `ungrounded` and reported — never silently dressed up with
   an invented IRI.
5. **The traceability chain is complete.** Assertion →
   evidence fragment → locator → paper → authors/year/version
   → identifier (DOI etc., only when the material gives one).
   A missing link is named as missing, not papered over.
6. **Everything is machine-checkable.** `nanopub.py` validates
   structure mechanically and serializes the output; its real
   report ships with the result. A claim the checker flags is
   fixed or explained in `uncertainties` — never shipped
   silently.

## Assertion granularity criteria （拆得细）

A claim is atomic when **all** of these hold:

- One subject, one predicate, one object (one triple). Two
  findings joined by "and/also/同时" are two claims.
- It can be judged true/false without judging any other
  claim. If falsifying part A leaves part B untouched, split.
- Its conditions are stated once, completely (organism,
  dose/time, sample, baseline, metric) — conditions are
  qualifiers, not separate claims, unless the source makes a
  claim *about* the condition itself.
- Causal chains split at each link: "X raised Y, which
  reduced Z" → X→Y and Y→Z, each with its own evidence; the
  chain relation, if claimed, is its own `supports` claim.
- Numbers stay attached to the claim they quantify (value,
  unit, p/CI verbatim in `qualifiers.value`); a bare number
  without its comparison is not a claim.

Over-splitting guard: do not atomize a single measurement
into "X was measured" + "the value was v" unless the task
asks for method claims. The unit is the smallest *judgeable*
statement, not the smallest phrase.

## Minimal sufficient evidence criteria （对得上）

- The quote is the shortest verbatim fragment that, alone,
  supports the assertion — usually one sentence, or one table
  row + its header context. Whole-paragraph quotes are a
  smell: shrink until removing any part would break support.
- `evidence_type: "direct"` — the fragment states the claim.
  `"indirect"` — the claim is inferred from the fragment
  (cross-section support, arithmetic on reported values,
  figure reading). Indirect-only claims are labelled inferred
  in the assertion wording and confidence basis.
- Evidence spanning text + figure/table: cite both anchors
  (caption + the textual statement), each with its locator.
  A figure value read off a chart is an estimate and is
  recorded as such in `qualifiers.value`.
- If no fragment supports a candidate claim, the claim is
  dropped into `unsupported_claims` in the summary with the
  reason — it never enters the nanopub set with borrowed
  evidence.

## Controlled predicate vocabulary

Predicates come from this closed set (direction matters;
`nanopub.py` warns on anything outside it):

| predicate | meaning / direction |
|---|---|
| `increases` / `decreases` | subject raises / lowers object |
| `inhibits` / `activates` | subject inhibits / activates object activity |
| `associated_with` | association only — never upgrade to `causes` |
| `causes` | ONLY when the source itself claims causation |
| `improves` | subject improves metric object (baseline in qualifiers) |
| `outperforms` | subject outperforms object on a metric (metric in qualifiers) |
| `measures` | subject (metric/method/assay) measures object |
| `binds` | subject binds object |
| `treats` | subject treats object condition (efficacy wording per source) |
| `part_of` | component → whole |
| `derived_from` | derived → origin |
| `supports` | evidence/claim supports object claim |
| `contradicts` | claims disagree (keep both, never adjudicate silently) |

Mapping rule: choose the weakest predicate the evidence
supports. "X was associated with lower Y" → `associated_with`
(+ direction in assertion text), not `decreases`, unless the
source reports an intervention effect. When no vocabulary
predicate fits, keep the source's verb phrase as the label,
accept the checker warning, and record the mapping decision
in `uncertainties`.

## Procedure

### Step 1 — Fix scope and inventory the material

From `task.md`/`case.json` record: which papers/sections are
in scope, the claim types the task wants (results only, or
also methods/unknowns), any required output fields, and any
provided ontology/vocabulary. For each paper record its own
source metadata (title, authors, year, version, DOI) exactly
as given; missing fields stay empty and are reported.

### Step 2 — Read fully, mark claim-bearing passages

Read each in-scope paper end to end before extracting. Mark
passages that carry judgeable claims: results statements,
comparisons, method facts the task asks for, and explicit
unknowns ("remains unknown" is itself a claim worth a
nanopub with low confidence). Skip background restatements of
prior work unless the task wants citation claims — those get
attributed wording ("X et al. reported…") and are never
presented as this paper's findings.

### Step 3 — Atomize

Apply the granularity criteria. For each atomic claim draft:
`assertion_text` (one sentence, hedges and conditions
preserved, numbers verbatim), subject/predicate/object, and
qualifiers (organism, conditions, value, hedge). Subject
confusion check: the subject is the entity the evidence is
about — not the paper, not the authors, not a neighbouring
entity from the same paragraph.

### Step 4 — Bind evidence

For each claim find the minimal sufficient fragment; record
locator + verbatim quote + evidence_type. Re-read the
fragment against the assertion: does it support *this*
subject, *this* direction, *this* strength? A fragment that
supports a weaker or different claim sends you back to
Step 3, not into the nanopub. Claims with no fragment go to
`unsupported_claims`.

### Step 5 — Ground terms and set confidence

Ground subject/object to source vocabulary (`grounding:
"source"`) or to a provided ontology IRI (`"ontology"` +
IRI). Anything else is `"ungrounded"` and listed. Set
`confidence.level` + `basis`: high = direct numeric/statement
evidence with conditions; medium = direct but hedged or
single-mention; low = indirect, inferred, or explicit-unknown
claims. Confidence is about evidence strength, never a
probability the claim is true in nature.

### Step 6 — Deduplicate and merge

Same subject/predicate/object with the same qualifiers =
duplicate: merge into one claim keeping all evidence anchors,
record the merge. Same triple with different qualifiers
(dose, organism, time) = different claims; keep both and let
the qualifiers differentiate. Contradictory claims (within or
across papers) both stay, linked by a `contradicts` claim or
listed as a conflict pair — never averaged, never silently
resolved.

### Step 7 — Validate and serialize

Write `claims.json` (schema in
`templates/claim-record.template.json`), run:

```
python3 nanopub.py claims.json --out-dir /app/output
```

Resolve every error flag (missing provenance, compound
assertion, strength upgrade, causal upgrade) by fixing the
claim record and re-running; warnings are fixed or explained
in `uncertainties`. The script writes `nanopubs.trig`,
`nanopubs.json` and the validation report. Never hand-edit
the .trig to hide a flag.

### Step 8 — Assemble result.json

`case_id`, all `output_contract` fields, `status`
（成功/部分完成/无法判断/失败 with reason), `evidence`
(checker summary + anchor scheme + counts: claims extracted,
publishable, flagged, unsupported), `uncertainties`
(ungrounded terms, indirect-only claims, conflicts,
material gaps), and a short human summary: the claim list
grouped by paper with locators, so a reviewer can spot-check
without parsing RDF.

## Field dictionary (claims.json)

| field | required | meaning |
|---|---|---|
| `case_id` | yes | case identifier from case.json |
| `source.source_id` | yes | stable per-paper id used by all anchors |
| `source.title/authors/year` | yes* | verbatim from material; *empty only if the material truly lacks them (reported) |
| `source.doi/version` | no | only when the material gives them; never invent |
| `claims[].id` | yes | stable claim id (`c001`…) |
| `claims[].assertion_text` | yes | one atomic claim sentence, hedges preserved |
| `claims[].subject/predicate/object` | yes | `{label, iri?, grounding}` |
| `claims[].qualifiers` | yes | organism / conditions / value / hedge as applicable |
| `claims[].evidence[]` | yes | `{source_id, locator, quote, evidence_type}` — ≥1 |
| `claims[].confidence` | yes | `{level, basis}` — evidence strength + why |
| `claims[].extra_triples` | no | extractor residue; checker flags it as compound — split instead |

## Serialization

Each claim becomes one nanopublication with four TriG graphs:
Head (`np:Nanopublication`, links the three graphs),
Assertion (the triple + labels + assertion text + qualifiers),
Provenance (`prov:wasDerivedFrom` + locator/quote/type per
anchor), PublicationInfo (source title/DOI/year/creators +
confidence). Supplied IRIs are used verbatim; missing IRIs
become `urn:nanopub:local:…` placeholders, explicitly not
trusty URIs. `nanopubs.json` mirrors the same content field
for field for non-RDF consumers.

## Failure handling

- **Scanned PDF, no text layer** → extract from whatever text
  is recoverable (OCR output if provided, captions, tables);
  claims whose evidence cannot be quoted verbatim are marked
  部分完成 with the gap named per paper. Never reconstruct
  "probably" text as a quote.
- **Source inaccessible / missing** → build nanopubs only
  from readable material; list the missing source in
  `uncertainties`; status 部分完成.
- **Evidence across figure + text** → dual anchors (Step 4);
  figure-read values labelled estimates.
- **Claim with no supporting fragment** → `unsupported_claims`,
  not a nanopub. Report the count; a high unsupported rate
  means re-read, not lower the bar.
- **Assertion–evidence conflict** (fragment contradicts the
  drafted claim) → fix the claim to what the fragment says,
  or record both readings as a conflict pair. Never ship the
  stronger reading.
- **Missing metadata fields** → empty + reported; the
  traceability chain names the missing link.
- **Checker unavailable** → run Steps 3–6 checks manually
  (atomicity, anchors, hedges, duplicates) and say so in
  `evidence`. Never claim a check that did not happen.
- **Ontology gaps** → source-vocabulary grounding +
  `ungrounded` flags; do not mint IRIs from memory.

## Configuration

Adaptable per run, recorded in `result.json`: claim types in
scope (results / methods / unknowns), whether indirect-only
claims are included (labelled) or held back, predicate
vocabulary extensions the task mandates, export set (TriG
always; JSON mirror default on), label language (match
material). Configuration may narrow scope but never relaxes
evidence binding (Step 4), strength fidelity (contract §3)
or the no-fabrication rule.

## Resources in this package

- `nanopub.py` — validator + TriG/JSON serializer (stdlib
  only, deterministic; exit 0 clean / 1 flags / 2 bad input)
- `templates/claim-record.template.json` — input schema
- `samples/` — synthetic self-test excerpt (fictional, labelled),
  a 5-claim set exercising every flag class, a clean 20-claim
  reusable sample set, and the real outputs of both runs
- `self-test.md` — the recorded runs and what they prove
