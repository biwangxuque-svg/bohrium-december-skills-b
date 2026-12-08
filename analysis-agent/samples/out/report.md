# 数据分析报告 — case sample-trial-case

## 1. 数据与口径
- `case.json`（SHA-256 e6c9b11de92a…, 227 bytes）
- `task.md`（SHA-256 c62819b42de3…, 626 bytes）
- `trial.csv`（SHA-256 2d8448ba5c12…, 799 bytes） → 表 `trial`（33 行）

## 2. 清洗账目（守恒对账）
- 表 `trial`：33 = 32 + 1（rows_in = rows_cleaned + excluded），排除原因 {'DUP_EXACT': 1}；异常值以 1.5×IQR 标记保留、不删除，标记数 2。

## 3. 描述统计
### 表 trial
- `dose`：n=32，mean=5.15625（95% CI [3.67364, 6.63886]），sd=4.112211，median=5.0，IQR=[0.0, 10.0]，range=[0.0, 10.0]，skew=-0.056958，缺失=0
- `response`：n=30，mean=40.37（95% CI [21.457715, 59.282285]），sd=50.648029，median=26.1，IQR=[20.95, 48.65]，range=[18.7, 300.0]，skew=4.696222，缺失=2
- `biomarker`：n=32，mean=3.4125（95% CI [2.468958, 4.356042]），sd=2.617035，median=2.45，IQR=[1.3, 5.15]，range=[0.8, 12.4]，skew=1.472884，缺失=0
- `sample_id`（分类）：32 个不同取值（ID 型高基数列，明细见 describe.json），缺失=0
- `group`（分类）：{'control': 10, 'high': 11, 'low': 11}，缺失=0
- `batch`（分类）：{'A': 16, 'B': 16}，缺失=0

## 4. 组间比较与相关
- dose across group groups (control, high, low): statistically significant difference (Kruskal-Wallis H test (tie-corrected), p=<0.001); epsilon-squared 1.0（证据：artifacts/group_comparisons.json）
- response across group groups (control, high, low): statistically significant difference (Kruskal-Wallis H test (tie-corrected), p=<0.001); epsilon-squared 0.88172（证据：artifacts/group_comparisons.json）
- biomarker across group groups (control, high, low): statistically significant difference (Kruskal-Wallis H test (tie-corrected), p=<0.001); epsilon-squared 0.882163（证据：artifacts/group_comparisons.json）
- dose across batch groups (A, B): no statistically significant difference detected (Welch two-sample t-test, p=0.051); mean difference -2.8125 (95% CI [-5.642845, 0.017845]), Cohen's d -0.717517（证据：artifacts/group_comparisons.json）
- response across batch groups (A, B): no statistically significant difference detected (Mann-Whitney U test (normal approx., tie-corrected), p=0.067); Hodges-Lehmann median difference -5.45 (95% CI [-25.9, 0.3]), rank-biserial r -0.392857（证据：artifacts/group_comparisons.json）
- biomarker across batch groups (A, B): statistically significant difference (Mann-Whitney U test (normal approx., tie-corrected), p=0.013); Hodges-Lehmann median difference -1.5 (95% CI [-3.8, -0.2]), rank-biserial r -0.515625（证据：artifacts/group_comparisons.json）
- dose vs response: spearman coefficient 0.943333 (95% CI [0.883242, 0.972942], p=<0.001, n=30)（证据：artifacts/correlations.json）
- dose vs biomarker: spearman coefficient 0.943274 (95% CI [0.886003, 0.972196], p=<0.001, n=32)（证据：artifacts/correlations.json）
- response vs biomarker: spearman coefficient 0.910426 (95% CI [0.818695, 0.956847], p=<0.001, n=30)（证据：artifacts/correlations.json）
- OLS regression of response on dose, biomarker: R²=0.830184 (adj. 0.817605), RMSE=21.630634, n=30; significant predictors at 0.05: dose, biomarker（证据：artifacts/regression.json）

## 5. 图表清单（与统计产物同源）
- `artifacts/charts/histogram_dose.svg`：histogram，数据见 chart_data，规格 {"type": "histogram", "column": "dose", "bins": 12, "n": 32, "x_range": [0.0, 10.0], "y_starts_at_zero": true}
- `artifacts/charts/histogram_response.svg`：histogram，数据见 chart_data，规格 {"type": "histogram", "column": "response", "bins": 12, "n": 30, "x_range": [18.7, 300.0], "y_starts_at_zero": true}
- `artifacts/charts/histogram_biomarker.svg`：histogram，数据见 chart_data，规格 {"type": "histogram", "column": "biomarker", "bins": 12, "n": 32, "x_range": [0.8, 12.4], "y_starts_at_zero": true}
- `artifacts/charts/boxplot_dose_by_group.svg`：boxplot，数据见 chart_data，规格 {"type": "boxplot", "group_column": "group", "value_column": "dose", "groups": ["control", "high", "low"], "y_range": [-0.8, 10.8], "note": "red dots = points beyond 1.5*IQR fences"}
- `artifacts/charts/boxplot_response_by_group.svg`：boxplot，数据见 chart_data，规格 {"type": "boxplot", "group_column": "group", "value_column": "response", "groups": ["control", "high", "low"], "y_range": [-3.804, 322.504], "note": "red dots = points beyond 1.5*IQR fences"}
- `artifacts/charts/boxplot_biomarker_by_group.svg`：boxplot，数据见 chart_data，规格 {"type": "boxplot", "group_column": "group", "value_column": "biomarker", "groups": ["control", "high", "low"], "y_range": [-0.128, 13.328], "note": "red dots = points beyond 1.5*IQR fences"}
- `artifacts/charts/scatter_response_vs_dose.svg`：scatter，数据见 chart_data，规格 {"type": "scatter", "x": "dose", "y": "response", "n": 30, "ols_slope": 5.471, "ols_intercept": 13.015, "x_range": [-0.6, 10.6], "y_range": [1.822, 316.878]}

## 6. 方法选择依据
- dose by group: normality heuristic failed -> Kruskal-Wallis
- response by group: normality heuristic failed -> Kruskal-Wallis
- biomarker by group: normality heuristic failed -> Kruskal-Wallis
- dose by batch: both groups pass the declared normality heuristic (|skew|<=1, |excess kurtosis|<=2) -> Welch t-test
- response by batch: at least one group fails the normality heuristic -> Mann-Whitney U (rank-based, no normality assumption)
- biomarker by batch: at least one group fails the normality heuristic -> Mann-Whitney U (rank-based, no normality assumption)
- regression: target 'response' identified from task/column naming

## 7. 异常、限制与不确定性

## 8. 复现说明
- 每一步的输入/方法/输出/校验见 `step_ledger.json`；产物血缘见 `lineage.json`；运行日志见 `run_log.json`；自检结果见 `self_check.json`（verify 子命令可独立复核）。
- 本报告所有数字均由脚本从产物文件回填，与 `artifacts/` 下 JSON/CSV 同源。
