# Integrated synthesis — multi-document comparison

## Scope 范围

Documents: doc-A, doc-B, doc-C, doc-D. Fields compared: 6. Verdict counts: {"agree": 8, "conflict_open": 5, "noncomparable": 8, "conflict_explainable_by_conditions": 3, "complementary": 2}. Every statement below carries its statement ID and item provenance; numbers appear only with unit and conditions; noncomparable pairs are retained, never pooled.

## Where the documents agree 一致

- [S-01 · items A-02, B-03, C-02, D-03] Field `band_gap`: doc-A, doc-B, doc-C, doc-D agree (n=4 sources, strength contested); canonical values [3.18, 3.2].
- [S-07 · items A-01, D-02] Field `removal_efficiency`: doc-A, doc-D agree (n=2 sources, strength contested); canonical values [92.0].
- [S-14 · items A-04, B-04] Field `reusability_stability`: doc-A, doc-B agree (n=2 sources, strength moderate); same direction/value.

## Where they conflict 冲突

- [S-02 · items A-02, D-04] Field `band_gap`: doc-A A-02 (3.2 eV (material=TiO2 P25; task=photocatalytic dye removal) [A-02 · doc-A p-002]) vs doc-D D-04 (2.9 eV (material=TiO2 P25; task=photocatalytic dye removal) [D-04 · doc-D p-006]) — conflict_open; abs diff 0.3, rel diff 9.4%, ratio 1.103448; candidate explanations: none in materials; disposition: candidate_explanations_listed.
- [S-03 · items B-03, D-04] Field `band_gap`: doc-B B-03 (3.2 eV (material=TiO2 P25; task=photocatalytic dye removal) [B-03 · doc-B p-002]) vs doc-D D-04 (2.9 eV (material=TiO2 P25; task=photocatalytic dye removal) [D-04 · doc-D p-006]) — conflict_open; abs diff 0.3, rel diff 9.4%, ratio 1.103448; candidate explanations: none in materials; disposition: candidate_explanations_listed.
- [S-04 · items C-02, D-04] Field `band_gap`: doc-C C-02 (3.18 eV (material=TiO2 P25; task=photocatalytic dye removal) [C-02 · doc-C p-002]) vs doc-D D-04 (2.9 eV (material=TiO2 P25; task=photocatalytic dye removal) [D-04 · doc-D p-006]) — conflict_open; abs diff 0.28, rel diff 8.8%, ratio 1.096552; candidate explanations: none in materials; disposition: candidate_explanations_listed.
- [S-08 · items A-01, B-01] Field `removal_efficiency`: doc-A A-01 (92.0 % (duration_min=60; material=TiO2 P25; metric_definition=absorbance at 664 nm relative to initial concentration; pH=7.0; pollutant=methylene blue; task=photocatalytic dye removal) [A-01 · doc-A p-003]) vs doc-B B-01 (61.0 % (duration_min=60; material=TiO2 P25; metric_definition=absorbance at 664 nm relative to initial concentration; pH=3.0; pollutant=methylene blue; task=photocatalytic dye removal) [B-01 · doc-B p-003]) — conflict_explainable_by_conditions; abs diff 31.0, rel diff 33.7%, ratio 1.508197; candidate explanations: pH: 7.0 vs 3.0 (condition_difference, evidence direct); disposition: explained.
- [S-09 · items A-01, C-01] Field `removal_efficiency`: doc-A A-01 (92.0 % (duration_min=60; material=TiO2 P25; metric_definition=absorbance at 664 nm relative to initial concentration; pH=7.0; pollutant=methylene blue; task=photocatalytic dye removal) [A-01 · doc-A p-003]) vs doc-C C-01 (48.0 % (duration_min=60; material=TiO2 P25; metric_definition=absorbance at 664 nm relative to initial concentration; pH=7.0; pollutant=methylene blue; task=photocatalytic dye removal) [C-01 · doc-C p-003]) — conflict_open; abs diff 44.0, rel diff 47.8%, ratio 1.916667; candidate explanations: none in materials; disposition: unresolvable_from_materials.
- [S-10 · items B-01, C-01] Field `removal_efficiency`: doc-B B-01 (61.0 % (duration_min=60; material=TiO2 P25; metric_definition=absorbance at 664 nm relative to initial concentration; pH=3.0; pollutant=methylene blue; task=photocatalytic dye removal) [B-01 · doc-B p-003]) vs doc-C C-01 (48.0 % (duration_min=60; material=TiO2 P25; metric_definition=absorbance at 664 nm relative to initial concentration; pH=7.0; pollutant=methylene blue; task=photocatalytic dye removal) [C-01 · doc-C p-003]) — conflict_explainable_by_conditions; abs diff 13.0, rel diff 21.3%, ratio 1.270833; candidate explanations: pH: 3.0 vs 7.0 (condition_difference, evidence direct); disposition: candidate_explanations_listed.
- [S-11 · items B-01, D-02] Field `removal_efficiency`: doc-B B-01 (61.0 % (duration_min=60; material=TiO2 P25; metric_definition=absorbance at 664 nm relative to initial concentration; pH=3.0; pollutant=methylene blue; task=photocatalytic dye removal) [B-01 · doc-B p-003]) vs doc-D D-02 (0.92 fraction (duration_min=60; material=TiO2 P25; metric_definition=absorbance at 664 nm relative to initial concentration; pH=7.0; pollutant=methylene blue; task=photocatalytic dye removal) [D-02 · doc-D p-003]) — conflict_explainable_by_conditions; abs diff 31.0, rel diff 33.7%, ratio 0.663043; candidate explanations: pH: 3.0 vs 7.0 (condition_difference, evidence direct); disposition: candidate_explanations_listed.
- [S-12 · items C-01, D-02] Field `removal_efficiency`: doc-C C-01 (48.0 % (duration_min=60; material=TiO2 P25; metric_definition=absorbance at 664 nm relative to initial concentration; pH=7.0; pollutant=methylene blue; task=photocatalytic dye removal) [C-01 · doc-C p-003]) vs doc-D D-02 (0.92 fraction (duration_min=60; material=TiO2 P25; metric_definition=absorbance at 664 nm relative to initial concentration; pH=7.0; pollutant=methylene blue; task=photocatalytic dye removal) [D-02 · doc-D p-003]) — conflict_open; abs diff 44.0, rel diff 47.8%, ratio 0.521739; candidate explanations: none in materials; disposition: candidate_explanations_listed.

## Complementary coverage 互补

- [S-15 · items A-04, D-05] Field `reusability_stability`: doc-A A-04 and doc-D D-05 are complementary (same direction under disjoint scopes (cycles); coverage is complementary); no direct contradiction.
- [S-16 · items B-04, D-05] Field `reusability_stability`: doc-B B-04 and doc-D D-05 are complementary (same direction under disjoint scopes (cycles); coverage is complementary); no direct contradiction.

## Single-source findings 单源

- [S-18 · items A-03] Field `specific_surface_area`: reported only by doc-A (A-03); silent in doc-B, doc-C, doc-D.
- [S-19 · items C-03] Field `surface_area`: reported only by doc-C (C-03); silent in doc-A, doc-B, doc-D.

## Silence 沉默（未报告）

- [S-06 · items C-04, D-06] Field `catalyst_cost`: silent in doc-A, doc-B; silence is neither agreement nor disagreement.
- [S-17 · items A-04, B-04, D-05] Field `reusability_stability`: silent in doc-C; silence is neither agreement nor disagreement.

## What cannot be concluded 不可比与不可结论

- [S-05 · items C-04, D-06] Field `catalyst_cost`: 1 pair(s) noncomparable (blocking: budget); values retained side by side, never pooled.
- [S-13 · items A-01, B-01, B-02, C-01, D-01, D-02] Field `removal_efficiency`: 7 pair(s) noncomparable (blocking: metric_definition, pollutant); values retained side by side, never pooled.

## Comparison table 比较表

See `comparison-matrix.md` / `alignment-table.csv` for the cell-by-cell table; every cell carries conditions and its anchor. Field relations （一致/冲突/互补/缺失）:

- `band_gap`: conflict (relations: consensus, conflict; consensus n=4, strength contested)
- `catalyst_cost`: noncomparable (relations: noncomparable, silence; consensus n=0, strength weak)
- `removal_efficiency`: conflict (relations: consensus, conflict, noncomparable; consensus n=2, strength contested)
- `reusability_stability`: consensus+complementary (relations: consensus, complementary, silence; consensus n=2, strength moderate)
- `specific_surface_area`: single-source (relations: single_source, silence; consensus n=0, strength weak)
- `surface_area`: single-source (relations: single_source, silence; consensus n=0, strength weak)
