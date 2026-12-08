# Terminology alignment table

同名异义 = same field name, different metric definitions (cross-definition pairs are noncomparable). 异名同义 candidates are merged only with a recorded alignment decision.

## `band_gap`
- labels: {"doc-A": ["Band gap"], "doc-B": ["Band gap"], "doc-C": ["Band gap"], "doc-D": ["Band gap (Table 2)", "Band gap (abstract)"]}
- metric definitions: {}

## `catalyst_cost`
- labels: {"doc-C": ["Catalyst cost"], "doc-D": ["Catalyst cost"]}
- metric definitions: {}

## `removal_efficiency`
- labels: {"doc-A": ["Removal efficiency"], "doc-B": ["Removal efficiency"], "doc-C": ["Removal efficiency"], "doc-D": ["Degradation efficiency", "Removal efficiency (TOC basis)"]}
- metric definitions: {"doc-A": ["absorbance at 664 nm relative to initial concentration"], "doc-B": ["absorbance at 664 nm relative to initial concentration"], "doc-C": ["absorbance at 664 nm relative to initial concentration"], "doc-D": ["absorbance at 664 nm relative to initial concentration", "toc removal (mineralization) relative to initial toc"]}
- ⚠ homonym risk: same field name carries >1 metric definition （同名异义）; cross-definition pairs are noncomparable

## `reusability_stability`
- labels: {"doc-A": ["Reusability stability"], "doc-B": ["Reusability stability"], "doc-D": ["Reusability stability (cycles 6-10)"]}
- metric definitions: {}

## `specific_surface_area`
- labels: {"doc-A": ["Specific surface area (BET)"]}
- metric definitions: {"doc-A": ["bet specific surface area"]}

## `surface_area`
- labels: {"doc-C": ["Surface area (method not stated)"]}
- metric definitions: {}

## Alignment candidates & decisions

- `degradation_efficiency` vs `removal_efficiency`: merged — Identical metric_definition (absorbance at 664 nm relative to initial concentration), same material, pollutant and task; label difference only （异名同义）.
- `specific_surface_area` vs `surface_area`: rejected — doc-A value is BET-measured; doc-C measurement method not stated — definitions not established as identical （同名近义、方法口径不同）, kept in separate rows.
