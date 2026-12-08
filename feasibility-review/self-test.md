# Self-test — feasibility-review

All outputs below are real runs of `scripts/check_feasibility.py`
(stdlib-only Python 3) on the bundled examples. Example values are
illustrative, not formal case answers.

## 1. Feasible example

Input: `examples/feasible.example.json` — budget lines 3×800 + 8×150
under a 5000 cap; step DAG S1→S2→S3→S4 (24+48+8+16 h) plus a parallel
branch; medium 200 mL × 12 runs × 1.1 wastage vs 4000 mL available;
samples 4 groups × 6 replicates × 3 repeats vs 100 available; both
parameters inside their domains; outsourced plate reader lead 48 h
vs first use at 72 h.

Command: `python3 scripts/check_feasibility.py examples/feasible.example.json`

```
INFO budget: recomputed total = 3600, cap = 5000, headroom = 1400
INFO schedule: recomputed critical path = 96h (S1 -> S2 -> S3 -> S4)
INFO materials[0]: 'Culture medium B': required 2640mL, available 4000mL
INFO samples: recomputed sample total = 72
INFO equipment[1]: 'Plate reader (example model)': lead 48h <= first use at 72h
--- dimension verdicts (arithmetic only) ---
cost: feasible
time: feasible
materials: feasible
samples: feasible
parameters: feasible
equipment: feasible
summary: blockers=0 majors=0 minors=0 infos=5
exit=0
```

Verdict excerpt (as it would appear in the report's §1 table):
cost `feasible` — "recomputed total 3600 vs cap 5000, headroom 1400";
time `feasible` — "critical path S1→S2→S3→S4 = 96 h ≤ window 120 h".

## 2. Infeasible example

Input: `examples/infeasible.example.json` — the same plan after
careless edits: claimed totals no longer match the lines, a second
exposure round stretches the critical path, runs double without
more medium, sample demand exceeds the allocation, incubation
temperature leaves its SOP domain, a to-be-purchased imager's lead
time overshoots first use, and two items' availability is unstated.

Command: `python3 scripts/check_feasibility.py examples/infeasible.example.json`

```
MAJOR budget.lines[1]: line 'Culture medium B (500 mL)': claimed 1500 but 150 x 12 = 1800
MAJOR budget.claimed_total: claimed total 4800 but recomputed sum of lines = 7000 (difference -2200)
INFO budget: recomputed total = 7000, cap = 5000, headroom = -2000
BLOCKER budget: recomputed total 7000 exceeds cap 5000 by 2000
MAJOR schedule.claimed_critical_path_hours: claimed critical path 110h but recomputed = 192h (S1 -> S2 -> S3 -> S4 -> S5)
INFO schedule: recomputed critical path = 192h (S1 -> S2 -> S3 -> S4 -> S5)
BLOCKER schedule: critical path 192h exceeds window 120h by 72h
MAJOR materials[0]: material 'Culture medium B': claimed required 4800 but 200 x 24 x (1+0.1) = 5280
INFO materials[0]: 'Culture medium B': required 5280mL, available 4000mL
BLOCKER materials[0]: material 'Culture medium B' shortfall: required 5280mL > available 4000mL (short 1280mL)
MAJOR materials[1]: material 'Antibody C' has no stated available quantity; 'not written' is not 'sufficient'
MAJOR samples.claimed_total: claimed sample total 60 but 4 x 6 x 3 = 72
INFO samples: recomputed sample total = 72
BLOCKER samples: sample shortfall: required 72 > available 50 (short 22)
BLOCKER parameters[0]: parameter 'Incubation temperature' = 38.5degC outside declared domain [36.5, 37.5]
BLOCKER equipment[1]: equipment 'High-content imager (example model)' lead time 720h exceeds earliest start of first-use step 'S3' at 96h
MAJOR equipment[2]: equipment 'Ultracentrifuge (example model)' availability unknown; 'not written' is not 'available'
--- dimension verdicts (arithmetic only) ---
cost: infeasible
time: infeasible
materials: infeasible
samples: infeasible
parameters: infeasible
equipment: infeasible
summary: blockers=6 majors=7 minors=0 infos=4
exit=1
```

Verdict excerpts with minimal changes (report §3/§4 style):

- **F-01 cost, S1** — recomputed 7000 vs cap 5000 (claimed 4800 is
  arithmetically wrong). Minimal change inside constraints: drop
  one assay-kit unit (−800) and the unpriced antibody line is
  priced from the contract before any cut is finalized; if the
  antibody is required, no fix within the 5000 cap — gap +2000.
- **F-02 time, S1** — critical path 192 h vs window 120 h
  (claimed 110 h). Minimal change: run the repeat exposure round
  (S4) only on a reduced replicate set, or drop S4; keeping S4 as
  written needs +72 h of window — no fix within stated window.
- **F-03 materials, S1** — medium short 1280 mL. Minimal change:
  24→18 runs needs 200×18×1.1 = 3960 mL ≤ 4000 mL (recomputed).
  This does not by itself fix F-04: sample demand is set by
  groups×replicates×repeats, not by runs.
- **F-04 samples, S1** — required 72 vs available 50 (claimed 60
  is also wrong). Minimal change: replicates 6→4 gives
  4×4×3 = 48 ≤ 50 (recomputed); replicates 6→5 gives 60, still
  short — reported as insufficient rather than rounded down.
- **F-05 parameters, S1** — 38.5 °C outside SOP domain
  [36.5, 37.5]. Minimal change: 37.0 °C (domain center) unless
  the design supplies a domain basis for 38.5.
- **F-06 equipment, S1** — imager lead 720 h vs first use 96 h.
  Minimal change: outsource imaging (status change with a booked
  slot) or move S3 after delivery; purchase-as-written has no
  fix within the window.
- **F-07 materials/equipment, S2** — Antibody C availability and
  ultracentrifuge status unstated → `cannot-judge-from-materials`
  for those items until inventory/equipment-list anchors exist.

## 3. Dependency-cycle case

Feasible example with S1 made to depend on S4:

```
BLOCKER schedule: dependency cycle: S1 -> S4 -> S3 -> S2 -> S1; the plan as written can never start
time: infeasible
```

A cyclic plan is S1 by construction: no resequencing inside the
stated dependencies fixes it; the dependency itself must change.

## 4. What the self-test does and does not show

It shows the arithmetic layer: totals recomputed rather than
trusted, claimed-vs-recomputed mismatches surfaced as MAJOR,
blockers dominating cannot-judge in dimension verdicts, and
lead-time placement on the same timeline as the critical path.
It does not show the prose-layer judgments (control adequacy,
readout validity, ethics path) — those are argued from anchors
in the report per SKILL.md Steps 2–3 and cannot be reduced to a
checker. The formal comparison on the platform's 3 fixed cases
(base agent vs skill-loaded agent) is run by the organizer; this
package contains no prepared case answers and no self-reported
scores.
