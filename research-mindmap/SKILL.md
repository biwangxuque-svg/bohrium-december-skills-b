---
name: research-mindmap
description: Turn research material (papers, reviews, experiment plans, project docs, meeting notes) into an evidence-anchored mind map — every node and every typed relation traces back to a page, paragraph, table or task record, facts are separated from inferences, and the map ships as an editable outline JSON plus Mermaid and OPML exports validated by a checker script. Use when the user wants material organized into a mind map, structure map, research roadmap or knowledge outline that a reviewer can audit against the source.
---

# Research Mind Map — 证据挂接思维导图

## Runtime contract (read first)

- Inputs live under `/input/` (`case.json`, `task.md`, plus the
  material files they reference). Read the actual files; never
  infer content from file names or labels.
- Work under `/app/work/`. Deliver under `/app/output/`:
  `result.json` (with `case_id` and every field the case's
  `output_contract` requires), `mindmap-outline.json`,
  `mindmap.mmd` (Mermaid), `mindmap.opml`, `mindmap.md`
  (readable outline), and a rendered preview (`mindmap.png`
  or `.pdf`) when rendering tools are available.
- Write a provisional `result.json` early (case_id + contract
  fields + status), then improve. A partial result must name
  its limits in `status`/`uncertainties`. Never fabricate
  nodes, relations, page numbers or data the material does
  not contain.

## The contract

1. **Every node is anchored.** Each node carries an evidence
   anchor — page, section/paragraph, table/figure, quote
   fragment, or task-record ID — or is explicitly marked
   `inference: true`. Unanchored, unmarked nodes are defects.
2. **Every relation is typed and anchored.** Relations use
   the closed type set (causes, depends_on, contrasts,
   precedes, supports, conflicts, cites, part_of) and each
   carries its own evidence anchor. A connection the material
   does not support does not get drawn, however plausible.
3. **Facts, summaries and inferences stay separate.** Node
   text distinguishes what the material states, what it
   summarizes, and what the map-maker inferred. Inference
   nodes are labelled and never promoted to conclusions.
4. **The map is editable and checkable.** The outline JSON is
   the source of truth; Mermaid/OPML/Markdown are exports of
   it. `mindmap_check.py` validates structure mechanically
   before delivery.

## Procedure

### Step 1 — Fix the map's job

From `task.md` and the material, record: purpose (understand
a paper / plan research / track a project / record decisions /
build a knowledge体系）, target reader, material scope, and
required output format if the case names one. Choose the
root accordingly: the research question for paper maps, the
goal for plans, the decision for meeting maps. If the case
does not name a sub-scenario, pick the one the material best
supports and state the choice in `result.json`.

### Step 2 — Extract candidate nodes with anchors

Read the whole material first. List its structural headings
into `source_headings` (used later for coverage checking).
Then extract candidates, each with anchor and type:

- **question**: research questions, hypotheses, open problems
- **concept**: key concepts, variables, definitions
- **method**: methods, steps, controls, parameters
- **evidence**: data, results, figures, tables, citations
- **conclusion**: claims the material itself draws
- **task**: actions, deliverables, owners, deadlines
- **risk**: risks, limitations, failure modes, open issues
- **resource**: datasets, tools, budgets, references
- **decision**: decisions taken, with who/when if stated

Decorative wording ("important", "novel", section filler) is
not a node. Numbers keep their units and conditions inside
the evidence node text.

### Step 3 — Build the hierarchy

- One root. Depth ≤ 5; siblings ≤ 9 (group or split beyond
  that). Sibling nodes share granularity: do not mix a whole
  method with one of its parameters at the same level.
- Order siblings by the material's logic (question → method
  → evidence → conclusion; goal → milestone → task), not by
  extraction order.
- Merge duplicates: same concept under two wordings becomes
  one node keeping both anchors. Cross-cutting concepts get
  one home branch plus a `part_of` or `cites` relation to the
  other branch — never two copies.
- Important information must not be buried: if a conclusion
  or risk sits deeper than level 3, promote it or add a
  summary node near the root that points to it.

### Step 4 — Type the relations

Add relations only where the material supports them:

- `supports`: evidence → the conclusion it backs
- `conflicts`: results or claims that disagree (keep both)
- `causes`: only when the material asserts causation, not
  mere correlation — correlation gets `supports` at most,
  with the wording preserved
- `depends_on`: task/method prerequisites
- `precedes`: temporal or procedural order
- `contrasts`: compared alternatives, groups, conditions
- `cites`: claim → its citation or dataset
- `part_of`: component → whole across branches

Direction matters: `supports` runs evidence → conclusion,
`depends_on` runs dependent → prerequisite. When direction
is ambiguous in the material, record the ambiguity in
`uncertainties` instead of guessing.

### Step 5 — Coverage and honesty pass

- Walk `source_headings`: every heading's substance should
  be reachable from some node's evidence. Uncovered headings
  either gain nodes or are listed as deliberately excluded
  (with reason) in `uncertainties`.
- Walk the case's required coverage (concepts, questions,
  methods, evidence, conclusions, tasks, risks as applicable
  to the sub-scenario). Missing categories are stated, not
  silently absent.
- Contradictions inside the material become `conflicts`
  relations with both anchors kept. The map does not
  adjudicate.

### Step 6 — Validate and export

1. Write `mindmap-outline.json` (schema below).
2. Run `python3 mindmap_check.py mindmap-outline.json`.
   Resolve every flag or explain it in `uncertainties`;
   attach the real checker output to the evidence record.
   The checker is mechanical (anchors present, types valid,
   no orphans/dupes/cycles, depth/breadth, heading coverage);
   it cannot judge whether a node is *right* — that remains
   the Step 2–5 judgement, re-read once against the material.
3. Export `mindmap.mmd` (Mermaid `mindmap` syntax),
   `mindmap.opml` (OPML 2.0 outlines), and `mindmap.md`
   (indented outline with anchors in brackets). All three
   derive from the same JSON; relations that trees cannot
   express are listed in a "relations" section of the
   Markdown export and as Mermaid edges where supported.
4. Render a preview image/PDF if a renderer is available
   (e.g. mermaid-cli, graphviz); if not, state that in
   `status` — the editable exports are the deliverable.
5. Finish `result.json`: `case_id`, all `output_contract`
   fields, `status` （成功/部分完成/无法判断/失败 with reason),
   `evidence` (checker output + anchor scheme), and
   `uncertainties` (excluded headings, ambiguous directions,
   material gaps).

## Outline schema

```json
{
  "title": "map title",
  "purpose": "understand-paper | research-plan | project | meeting | knowledge",
  "source_headings": ["引言", "方法", "结果"],
  "nodes": [
    {"id": "n0", "label": "root label", "type": "root",
     "parent": null, "evidence": "标题"},
    {"id": "n1", "label": "…", "type": "evidence",
     "parent": "n0", "evidence": "结果 表2"},
    {"id": "n2", "label": "…", "type": "concept",
     "parent": "n1", "inference": true}
  ],
  "relations": [
    {"from": "n1", "to": "n2", "type": "supports",
     "evidence": "结果 第3段"}
  ]
}
```

Node labels: short noun phrases for concepts, full mini-
propositions for evidence/conclusions (keep numbers and
directions: "pH=5 时降解率 92%", not "降解率结果").

## Failure handling

- Material unreadable or missing → deliver the map of what
  is readable, mark 部分完成， name the gap. Never invent
  the missing part.
- Node explosion (hundreds of candidates) → raise the
  extraction bar to load-bearing nodes, group the rest under
  summary nodes, and record the grouping rule. A map nobody
  can read has failed its purpose.
- Unsupported format (scanned images without text, etc.) →
  state the limitation, extract what is extractable, mark
  affected nodes' anchors as approximate.
- Checker unavailable → run the Step 5 pass manually and
  say in `evidence` that the mechanical check was not run.
  Never claim a check that did not happen.

## Configuration

Adaptable per run, recorded in `result.json`: sub-scenario,
max depth (default 5), language of labels (match material),
export set. Defaults are the rules above; configuration may
narrow scope but never relaxes anchoring (Steps 2 and 4).
