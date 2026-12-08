# Self-test — Experiment Design

All outputs below are real runs of `scripts/validate_design.py`
(stdlib-only) on 2026-12-08. The mini-design is an illustrative
fixture (`templates/mini-design.example.json`), not a formal
case answer.

## Worked mini-design

Question: how does incubation temperature (25/37/45 °C) affect
enzyme X initial-rate activity in a provided assay?

What the design does, mapped to the six required elements:

1. **假设与变量** — falsifiable hypothesis (peak at 37 °C);
   variables carry roles, operational definitions, units and
   measurement methods; background absorbance is declared as a
   confounder monitored via blanks.
2. **对照组** — blank control excludes substrate/buffer
   background; positive control excludes dead-reagent false
   negatives. Each control names its job.
3. **设备材料** — steps reference declared equipment (EQ1
   incubator with 20–50 °C range, EQ2 plate reader) and
   materials with substitutability rules (enzyme lot not
   substitutable without re-running the control band).
4. **时间成本** — real arithmetic: 3 groups × 16 replicates ×
   1 repeat = 48 wells; budget 240 + 180 + 60 = 480 CNY against
   a 600 cap; step durations sum to 4.5 h and the critical path
   is the full serial chain, 4.5 h.
5. **参数范围** — temperature 37 °C inside the provided domain
   [20, 50] (basis `provided`); total incubation 120 min
   `derived` with the arithmetic shown; substrate concentration
   `to-be-determined` with a pilot as its decision point — no
   invented value presented as settled.
6. **风险和异常** — contamination, no-signal and
   poor-repeatability risks each carry an indicator, mitigation
   and a quantitative stop point; outlier/missing/failed-control
   rules are pre-registered.

Variant comparison: A (three temperatures) vs B (five
temperatures). B is marked infeasible — its 6.5 h critical path
violates the 2 h incubator booking window and its 720 CNY cost
exceeds the cap — rather than merely "scoring lower". The
sensitivity note names the substrate pilot as the assumption
that could invert the ranking.

## Run 1 — sound design

Command: `python3 scripts/validate_design.py templates/mini-design.example.json`

```text
SUMMARY errors=0 warnings=0
exit=0
```

`--strict` also passes (`errors=0 warnings=0`, exit 0).

Note: the first authoring pass declared `critical_path_hours:
3.5`; the validator recomputed the serial chain
0.5+0.5+2.0+1.0+0.5 = 4.5 and rejected it
(`ERROR schedule.critical_path_hours: declared 3.5 != computed
critical path 4.5`). The design was corrected to 4.5 — the
checker was not loosened. This is the intended workflow:
prose/JSON claims are recomputed, not trusted.

## Run 2 — deliberately broken design

Nine defects were injected into a copy of the mini-design
(empty operational definition; temperature 55 °C outside its
[20, 50] domain; basis tag `gut-feeling`; controls removed;
step referencing undeclared equipment `EQ99`; budget total
999 vs line sum 480; sample total 40 vs 3×16×1=48; risk
without stop point; decision points emptied — the last is
masked by the invalid basis tag, which is itself reported).

Command: `python3 scripts/validate_design.py /tmp/broken-design.json`

```text
ERROR variables[0]: variable 'incubation_temperature' has no operational_definition
ERROR parameters[0]: parameter 'incubation_temperature' value 55 outside declared domain [20, 50]
ERROR parameters[1]: parameter 'substrate_concentration' basis must be one of ['derived', 'provided', 'standard-practice', 'to-be-determined'], got 'gut-feeling'
ERROR comparisons[0]: comparison 'Activity at 37C vs 25C and 45C' has no controls
ERROR steps[2]: step 'S3' references undeclared equipment 'EQ99' (orphan step)
ERROR samples.total: declared 40 != groups*replicates*repeats = 48
ERROR budget.total: declared 999.0 != sum of lines 480.0
ERROR risks[0]: risk 'Contamination of wells (microbial or carry-over)' missing stop_point
SUMMARY errors=8 warnings=0
exit=1
```

## Run 3 — unreadable input

```text
ERROR input: cannot read design JSON: [Errno 2] No such file or directory: '/nonexistent.json'
exit=2
```

## What this proves and does not prove

Proves: the validator enforces operational definitions, basis
tags, finite domains, control coverage, orphan-step freedom,
pre-registered readout/risks, and recomputed arithmetic; the
mini-design satisfies all of them. Does not prove: scientific
correctness of any real case's content — that depends on the
case material, which is why the skill forbids values without a
basis in provided material and converts gaps into decision
points instead of filling them.
