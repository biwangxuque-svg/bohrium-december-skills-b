---
name: literature-knowledge-graph
description: Build a queryable, evidence-anchored knowledge graph from one or more research papers — entities and typed relations are extracted only where the text supports them, every node and edge carries a source anchor (source_id, paragraph/section locator, short quote) plus a confidence and evidence-strength grade, aliases are merged only with a recorded decision and basis (undecided candidates stay separate), stated relations are kept separate from inferred ones, contradictions and cycles are mechanically detected, and a driver script exports JSON/CSV/GraphML/JSON-LD, executes at least three real queries, reconciles all counts, and fills the case output_contract into result.json. Use when research material must become a graph a reviewer can trace back to the papers, answer questions from, and extend with new papers without renumbering.
---

# Literature Knowledge Graph — 文献知识图谱构建

## Runtime contract (read first)

- Inputs live under `/input/` (`case.json`, `task.md`, plus the
  material files they reference — e.g. `corpus-manifest.json`,
  `material.json`, `primary-material.json`,
  `secondary-material.json`, publisher XML). Read the actual
  files; never infer content from file names or labels. When
  a manifest lists several papers, each paper keeps its own
  identity: the root DOI/title/authors belong to the paper
  they name and are never copied onto another paper.
- Work under `/app/work/`. Deliver under `/app/output/` — the
  driver script writes all of these; do not hand-assemble them:
  - `result.json` — `case_id` + every field the case's
    `output_contract` requires + `status`, `evidence`,
    `uncertainties`
  - `graph.json` — the normalized graph, the source of truth
  - `triples.csv` / `nodes.csv` — one row per relation-anchor /
    per entity, counts reconciled against `graph.json`
  - `graph.graphml` / `graph.jsonld` — standard exports other
    tools can consume directly
  - `graph.mmd` — Mermaid text preview (PNG/PDF rendering needs
    an external renderer; never claim a render that did not run)
  - `graph-summary.md` — scope, counts by type, key paths,
    merge/conflict records, executed queries, coverage
  - `validation_report.json` / `.md` — mechanical check results
- **Never fabricate entities, relations, page numbers or data
  the material does not contain.** Anchor to the locator scheme
  the material actually provides (JATS paragraph ID, section,
  table/figure); do not invent PDF page numbers for a package
  that has none, and never convert one locator scheme into
  another.

## The contract

1. **Every entity is anchored.** Each entity carries at least
   one anchor `{source_id, locator, quote}` — paper ID,
   paragraph/section/table locator, and a short verbatim
   fragment showing the entity in context — or it does not
   enter the graph. Concepts the model merely knows about
   the field are not entities. Add `section` to anchors when
   the material names sections (drives the coverage check).
2. **Every relation is typed, directed, anchored and graded.**
   Relations come from the closed set below; direction and
   applicability conditions follow the text. Co-occurrence
   in a paragraph is not a relation. Every relation carries
   `confidence` (0–1) and `evidence_strength`
   (strong/moderate/weak): supply them when you have a reasoned
   value, otherwise the driver fills them by the declared rule
   (stated ≥2 anchors incl. cross-source or table/figure = 0.9/
   strong; stated ≥2 anchors = 0.8/strong; stated single anchor
   = 0.7/moderate; stated missing anchor = 0.3/weak; inferred
   = 0.4/weak) and logs each fill in `change_log`.
3. **Stated and inferred never mix.** A relation the text
   asserts is `basis: "stated"` with anchors. A relation the
   graph-builder deduces (transitivity, cross-paper analogy)
   is `basis: "inferred"` with an `inference_note`, flagged
   everywhere it appears, and never used as evidence for
   further stated relations.
4. **Merges are decided, never silent.** Every normalized-name
   collision across distinct entities needs a
   `merge_decisions[]` record: `merged` (with `basis` + anchors,
   also entered in `merges[]`), `rejected` (with `reason`, e.g.
   homonym), or `candidate` (with `reason`, linked by
   `same_as_candidate`). Same generic term in two papers ≠ same
   sample, model instance, dataset or experimental condition.
   Undecided candidates block status `ok`.
5. **Claims keep their conditions.** A claim entity carries
   `conditions` (sample, setting, baseline) and `values`
   (numbers with units, verbatim) in its own fields; a claim
   stripped of its conditions is a defect. Numbers from
   different papers are never averaged or fused into one
   conclusion. Two claims with the same metric under the same
   conditions but different values must be recorded in
   `conflicts[]` — the graph records, never adjudicates.
6. **The graph is checkable, reconciled and queryable.** The
   driver mechanically checks anchors, closed type sets, type
   constraints, contradiction pairs, `part_of`/`derived_from`
   cycles, merge decisions, per-source heading coverage and
   anchor-coverage rates; `--verify` recomputes every count
   from the delivered files. At least three real queries are
   executed by the driver against the built graph.

## Entity types (closed set)

- `concept` — theoretical constructs, phenomena, variables
- `method` — methods, algorithms, protocols, instruments-as-used
- `material` — materials, compounds, samples, specimens
- `dataset` — datasets, corpora, benchmarks-as-data
- `metric` — metrics, measures, evaluation criteria
- `claim` — a result or assertion the paper makes, with its
  conditions and numbers attached
- `task` — research tasks/problems addressed
- `author` / `institution` — people and organizations, only
  when the task or text makes them relevant (authorship,
  affiliation, prior-work attribution)
- `paper` — a source document node (one per input paper)

Distinguish author-stated content from cited others' content:
a claim attributed to prior work gets a `cites` relation to
that work and is not presented as this paper's own result.

## Relation types (closed set)

- `uses` — method/paper uses a material, dataset or method
- `improves` — X improves metric Y (direction: improver →
  metric; keep the comparison baseline in `conditions`)
- `outperforms` — X outperforms Z on a metric (metric and
  baseline in `conditions` are mandatory)
- `measures` — metric measures a concept/claim/property
- `contradicts` — two claims/results disagree (keep both)
- `supports` — evidence/claim supports another claim
- `part_of` — component → whole (must stay acyclic)
- `derived_from` — X derived/built from Y (must stay acyclic)
- `cites` — paper/claim cites prior work or data
- `authored_by` — paper → author; `affiliated_with` —
  author → institution
- `addresses` — paper/method addresses a task
- `same_as_candidate` — cross-source identity *candidate*
  (always `inferred`, never a merge by itself)

Hard type constraints enforced by the checker: `authored_by`
paper→author, `affiliated_with` author→institution, `improves`
{method,material,concept,dataset}→metric, `measures`
metric→{concept,claim,material,method,task}, `addresses`
{paper,method,task}→{task,concept}. Direction sanity:
`improves`/`outperforms` run from the agent of improvement to
the metric/baseline; `part_of` runs component → whole;
`derived_from` runs derived → origin. When the text leaves
direction ambiguous, record it in `uncertainties` instead of
guessing.

## Procedure — run these steps in order

Set `SKILL_DIR` to the directory containing this SKILL.md
(the platform installs the skill under `/skills/weekly-skill`).
Always invoke scripts by full path `python3 "$SKILL_DIR/kg_build.py" …`;
a bare filename fails because your working directory is not
the skill directory.

### Step 0 — Write the provisional artifact set FIRST

Run exactly:

```
python3 "$SKILL_DIR/kg_build.py" --init --case /input/case.json --out /app/output
```

This writes a field-complete partial set (case_id + contract
fields present) so no later failure can leave an empty output.

### Step 1 — Inventory the corpus

Read `/input/case.json`, `/input/task.md` and every material
file they reference. Record per paper: its own `source_id`,
DOI, title, authors (never cross-copied), and its structural
headings into `source_headings`. Record the theme/question
the graph must answer and any queries the task names. Note
the locator scheme the material provides (paragraph IDs,
sections, tables) — anchors must use exactly that scheme.

### Step 2 — Extract entities with anchors

Read each paper fully before extracting. For every candidate
entity record: `id` (stable, e.g. `e001`), `name` (the
paper's own wording), `type`, `anchors` (≥1, each with
`source_id`, `locator`, short verbatim `quote`, and `section`
when known), and — for claims — `conditions` and `values`.
Skip decorative mentions. A name that appears only in a
reference list is a `cites` target at most, not a first-class
entity, unless the task asks for citation structure.

### Step 3 — Decide every merge candidate

- Collect surface forms (full name, abbreviation, case
  variants, synonyms) as `aliases` entries, each with its
  own anchor.
- Merge two surface forms into one entity only with a
  `merge_basis`: explicit textual warrant (e.g. "X (hereafter
  Y)", identical defining description, same cited source).
  Record it in `merges[]` (both anchors) AND as a
  `merge_decisions[]` entry `{pair, decision: "merged", basis}`.
- No basis → keep separate entities, link with
  `same_as_candidate` (inferred), and record
  `{pair, decision: "candidate", reason}`.
- Homonyms (same name, different objects) stay separate with
  qualified names (e.g. `attention (mechanism)` vs
  `attention (cognitive)`) and `{pair, decision: "rejected",
  reason}` naming the different objects.
- Cross-paper alignment is stricter: generic method/material
  terms shared across papers are candidates, not identities.
  Different samples, model instances, datasets or conditions
  block merging even under identical names; record the
  blocking reason in the decision and in `conflicts[]`.

### Step 4 — Extract relations with anchors and grades

Add a relation only where a sentence, table or figure
caption supports it: `{from, to, type, basis, anchors,
conditions}` plus `confidence`/`evidence_strength` when you
have a reasoned value (otherwise the driver's declared rule
fills them). Review-style restatements ("X et al. showed…")
are `cites` + attributed claim, not direct evidence.
Comparisons need their metric and baseline in `conditions`;
causal wording is preserved verbatim and never upgraded from
correlation. Inferred relations are added only if the task
benefits, always with a one-line `inference_note`.

### Step 5 — Write the graph and the query spec

Write `/app/work/graph.json` in the schema below. Write
`/app/work/queries.json` with at least three queries the
task cares about, from these kinds:

```json
{"queries": [
  {"kind": "neighborhood", "entity": "e001", "depth": 1},
  {"kind": "path", "from": "e002", "to": "e006"},
  {"kind": "evidence_audit", "metric": "降解率"},
  {"kind": "cross_source"}
]}
```

Entities may be referenced by id or by name/alias. If you
omit the spec, the driver auto-generates defaults (top-degree
neighborhood, a path query, an evidence audit, cross-source)
— prefer an explicit spec matched to the task.

### Step 6 — Build (checks, queries, exports, contract fill)

Run exactly:

```
python3 "$SKILL_DIR/kg_build.py" --build --case /input/case.json --graph /app/work/graph.json --queries /app/work/queries.json --out /app/output
```

For an incremental update over an existing graph add
`--base /app/work/old-graph.json`: base IDs are preserved
(matched by id + name + type; new anchors are appended),
new entities get fresh IDs, duplicate triples are skipped,
and every change lands in `change_log`. Conflicting new
relations are added as `contradicts`, never overwritten.

Read the printed FLAGS. Fix each one in `/app/work/graph.json`
using the repair table, then re-run Step 6. Repeat at most
3 rounds; flags that remain after that stay in
`uncertainties` with status `partial` — never delete evidence
to silence a flag.

| Flag | Repair |
|---|---|
| entity/relation without anchor | find the supporting sentence/table and add the anchor; if none exists, remove the entity/relation or downgrade the relation to `inferred` with an `inference_note` |
| claim without conditions/values | copy sample/setting/baseline and numbers verbatim from the text; if the paper does not report them, write `conditions: "未报告"` and keep the flag explained in uncertainties |
| undecided merge candidate | add a `merge_decisions[]` record (merged+basis / rejected+reason / candidate+reason) per Step 3 |
| contradiction pair / claim value conflict | add a `conflicts[]` record with both anchors; keep both claims — never adjudicate or average |
| cycle in part_of/derived_from | re-read both edges' quotes; one direction is wrong or one edge is not part_of — fix the edge, not the checker |
| type constraint violation | re-read the quote; correct the relation type or the entity types to what the text says |
| coverage: heading not referenced | extract from that heading, or list it in the summary as deliberately excluded with a reason |
| dangling endpoint / duplicate triple / self-loop | fix the id or remove the duplicate edge |
| unfilled contract field | the field name has no honest source in the graph; add the missing content to the graph (do not fabricate) or accept `partial` |

### Step 7 — Direction and conflict pass (semantic, by you)

The checker is mechanical. Before finishing, re-read every
`improves`/`outperforms`/`part_of`/`derived_from` edge against
its anchor quote and confirm direction; confirm every
contradictory claim pair across papers has a `contradicts`
edge or a `conflicts[]` record; confirm no claim's numbers
were fused across papers. Orphan entities (NOTES) are
connected with a supported relation, kept with a stated
reason, or removed.

### Step 8 — Verify gate (mandatory before finishing)

Run exactly:

```
python3 "$SKILL_DIR/kg_build.py" --verify --out /app/output
```

`--verify` re-reads the delivered files and recomputes:
mechanical checks, entity/relation count reconciliation,
CSV row reconciliation, GraphML parseability, ≥3 executed
queries, no unfilled contract fields. Finish only when it
prints `VERIFY: PASS`, or when remaining FAILs are honestly
explained in `uncertainties` with status `partial`. Report
the real verify output in your final message; never claim a
check that did not happen.

## Worked example (runnable verbatim against the bundled sample)

The sample under `sample/` is fictional self-test material
(two invented papers with a planted homonym pair, a decided
candidate pair, and cross-paper condition differences):

```
python3 "$SKILL_DIR/kg_build.py" --init --case "$SKILL_DIR/sample/case.json" --out /tmp/kg-out
python3 "$SKILL_DIR/kg_build.py" --build --case "$SKILL_DIR/sample/case.json" --graph "$SKILL_DIR/sample/graph-input.json" --queries "$SKILL_DIR/sample/queries.json" --out /tmp/kg-out
python3 "$SKILL_DIR/kg_build.py" --verify --out /tmp/kg-out
```

Expected: `BUILD: 10 entities, 8 relations, FLAGS 0 … status=ok`
and `VERIFY: PASS`. The negative fixture
`sample/graph-defects.json` (planted part_of cycle,
supports+contradicts pair, same-conditions value conflict,
missing anchor, type violation, undecided candidate) must
produce 8 FLAGS and status `partial`. Pre-generated outputs
of the worked example are in `sample/out/`.

## Graph schema

```json
{
  "title": "graph title",
  "theme": "the question the graph answers",
  "sources": [
    {"source_id": "paper-1", "doi": "10.xxxx/…", "title": "…",
     "authors": ["…"], "source_headings": ["Introduction", "Methods"]}
  ],
  "entities": [
    {"id": "e001", "name": "…", "type": "method",
     "aliases": [{"name": "…", "anchors": [{"source_id": "paper-1",
        "locator": "p-012", "section": "Methods", "quote": "…"}]}],
     "anchors": [{"source_id": "paper-1", "locator": "p-012",
        "section": "Methods", "quote": "short verbatim fragment"}]},
    {"id": "e010", "name": "…", "type": "claim",
     "conditions": "n=120, baseline = …",
     "values": [{"metric": "accuracy", "value": "0.92", "unit": ""}],
     "anchors": [{"source_id": "paper-1", "locator": "Table 2",
        "section": "Results", "quote": "…"}]}
  ],
  "relations": [
    {"from": "e001", "to": "e010", "type": "supports",
     "basis": "stated", "confidence": 0.7,
     "evidence_strength": "moderate",
     "anchors": [{"source_id": "paper-1", "locator": "p-034",
        "section": "Results", "quote": "…"}],
     "conditions": ""}
  ],
  "merges": [
    {"into": "e001", "merged_names": ["…", "…"],
     "merge_basis": "text defines Y as abbreviation of X",
     "anchors": [{"source_id": "paper-1", "locator": "p-012",
        "section": "Methods", "quote": "…"}]}
  ],
  "merge_decisions": [
    {"pair": ["e007", "e008"], "decision": "rejected",
     "reason": "homonym: model mechanism vs cognitive state"}
  ],
  "conflicts": [
    {"between": ["e010", "e021"], "kind": "contradictory-claims",
     "note": "different samples; not merged"}
  ],
  "queries": [],
  "change_log": []
}
```

`queries` in the input graph may stay empty — the driver
executes the query spec and writes results into the delivered
`graph.json` and `result.json`.

## Failure handling

- Paper unreadable/missing → build the graph from what is
  readable, mark 部分完成， name the gap per source.
- Formulas/subscripts linearized in extracted text → verify
  affected entity names against the publisher XML when
  provided; flag names that could not be verified.
- Entity explosion → raise the extraction bar to
  load-bearing entities (those participating in relations
  or claims), list dropped candidates in the summary.
- Query with no stated path → the driver reports no-result
  honestly and labels any inferred path as inferred.
- Driver failure → the `--init` provisional set from Step 0
  is already in `/app/output`; fix `/app/work/graph.json`
  (the driver prints the parse error) and re-run Step 6.
  `graph_check.py` remains available standalone:
  `python3 "$SKILL_DIR/graph_check.py" /app/work/graph.json`.

## Configuration

Adaptable per run, recorded in `result.json`: entity/relation
type subsets required by the task, whether inferred relations
are included, query set, export set, label language (match
material). Configuration may narrow scope but never relaxes
anchoring (Steps 2–4), the merge-decision rule (Step 3), or
the verify gate (Step 8).
