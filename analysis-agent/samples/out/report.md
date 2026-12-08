# 数据分析报告 — case sample-trial-case

## 1. 数据与口径
- `case.json`（SHA-256 e6c9b11de92a…, 227 bytes）
- `lab_measurements.csv`（SHA-256 cb2d4f36b769…, 348 bytes） → 表 `lab_measurements`（16 行）
- `null_case.csv`（SHA-256 67ecd23c4a81…, 201 bytes） → 表 `null_case`（20 行）
- `plan_faulty.json`（SHA-256 a39dd0f0b16f…, 1311 bytes）
- `plan_recovered.json`（SHA-256 e3a411b3f9e6…, 1316 bytes）
- `selftest_v3.py`（SHA-256 7d8cedd0a07e…, 13200 bytes）
- `selftest_v4.py`（SHA-256 a4e7dde8430e…, 11963 bytes）
- `task.md`（SHA-256 c62819b42de3…, 626 bytes）
- `trial.csv`（SHA-256 2d8448ba5c12…, 799 bytes） → 表 `trial`（33 行）
- `__pycache__/selftest_v4.cpython-312.pyc`（SHA-256 2f66e620b86b…, 21792 bytes）
- `out/result.json`（SHA-256 2e23a4fcd8d6…, 2577 bytes）

## 2. 清洗账目（守恒对账）
- 表 `lab_measurements`：16 = 16 + 0（rows_in = rows_cleaned + excluded），排除原因 无；异常值以 1.5×IQR 标记保留、不删除，标记数 1。
- 表 `null_case`：20 = 20 + 0（rows_in = rows_cleaned + excluded），排除原因 无；异常值以 1.5×IQR 标记保留、不删除，标记数 0。
- 表 `trial`：33 = 32 + 1（rows_in = rows_cleaned + excluded），排除原因 {'DUP_EXACT': 1}；异常值以 1.5×IQR 标记保留、不删除，标记数 2。

## 3. 描述统计
### 表 lab_measurements
- `dose`：n=16，mean=9.0625（95% CI [4.274763, 13.850237]），sd=8.984941，median=5.0，IQR=[0.0, 20.0]，range=[0.0, 20.0]，skew=0.360138，缺失=0
- `response`：n=14，mean=26.342857（95% CI [15.083705, 37.602009]），sd=19.500324，median=18.9，IQR=[14.2, 31.275]，range=[11.8, 87.9]，skew=2.383765，缺失=2
- `group`（分类）：{'control': 5, 'high': 6, 'low': 5}，缺失=0
- `batch`（分类）：{'B1': 8, 'B2': 8}，缺失=0
### 表 null_case
- `score`：n=20，mean=50.7（95% CI [50.053994, 51.346006]），sd=1.380313，median=51.0，IQR=[50.0, 52.0]，range=[48.0, 53.0]，skew=-0.059135，缺失=0
- `arm`（分类）：{'A': 10, 'B': 10}，缺失=0
### 表 trial
- `dose`：n=32，mean=5.15625（95% CI [3.67364, 6.63886]），sd=4.112211，median=5.0，IQR=[0.0, 10.0]，range=[0.0, 10.0]，skew=-0.056958，缺失=0
- `response`：n=30，mean=40.37（95% CI [21.457715, 59.282285]），sd=50.648029，median=26.1，IQR=[20.95, 48.65]，range=[18.7, 300.0]，skew=4.696222，缺失=2
- `biomarker`：n=32，mean=3.4125（95% CI [2.468958, 4.356042]），sd=2.617035，median=2.45，IQR=[1.3, 5.15]，range=[0.8, 12.4]，skew=1.472884，缺失=0
- `group`（分类）：{'control': 10, 'high': 11, 'low': 11}，缺失=0
- `batch`（分类）：{'A': 16, 'B': 16}，缺失=0
### 表 joined_analysis
- `dose`：n=32，mean=5.15625（95% CI [3.67364, 6.63886]），sd=4.112211，median=5.0，IQR=[0.0, 10.0]，range=[0.0, 10.0]，skew=-0.056958，缺失=0
- `response`：n=30，mean=40.37（95% CI [21.457715, 59.282285]），sd=50.648029，median=26.1，IQR=[20.95, 48.65]，range=[18.7, 300.0]，skew=4.696222，缺失=2
- `biomarker`：n=32，mean=3.4125（95% CI [2.468958, 4.356042]），sd=2.617035，median=2.45，IQR=[1.3, 5.15]，range=[0.8, 12.4]，skew=1.472884，缺失=0
- `lab_measurements.dose`：n=16，mean=9.0625（95% CI [4.274763, 13.850237]），sd=8.984941，median=5.0，IQR=[0.0, 20.0]，range=[0.0, 20.0]，skew=0.360138，缺失=16
- `lab_measurements.response`：n=14，mean=26.342857（95% CI [15.083705, 37.602009]），sd=19.500324，median=18.9，IQR=[14.2, 31.275]，range=[11.8, 87.9]，skew=2.383765，缺失=18
- `group`（分类）：{'control': 10, 'high': 11, 'low': 11}，缺失=0
- `batch`（分类）：{'A': 16, 'B': 16}，缺失=0
- `lab_measurements.group`（分类）：{'control': 5, 'high': 6, 'low': 5}，缺失=16
- `lab_measurements.batch`（分类）：{'B1': 8, 'B2': 8}，缺失=16

## 4. 分析链（逐步证据与对下一步的影响）
- **inventory**（passed）：目的：盘点全部输入并建立可复核的来源清单；方法：递归盘点、SHA-256、SQLite/XLSX/JSON/分隔文本解析；关键结果：{"files": 11, "tables": ["lab_measurements", "null_case", "trial"]}；对下一步的影响：决定哪些表进入后续分析；产物：—
- **dictionary**（passed）：目的：读取数据字典与字段语义；方法：字典行匹配、单位/范围/主键抽取；关键结果：{"fields_matched": 6, "sources": [{"path": "task.md", "fields_matched": 6}]}；对下一步的影响：为字段对齐、范围检查与角色判定提供依据；产物：artifacts/data_dictionary.json
- **profile**（passed）：目的：画像每张表的类型、缺失、分布与角色；方法：逐列类型/缺失/唯一值/日期/角色推断；关键结果：{"tables_profiled": ["lab_measurements", "null_case", "trial"], "roles": {"lab_measurements": {"numeric": ["dose", "response"], "group": ["group", "batch"], "identifier": ["sample_id"], "datetime": [], "target": ["response"], "text": []}, "null_case": {"numeric": ["score"], "group": ["arm"], "identifier": ["subject_id"], "datetime": [], "target": [], "text": []}, "trial": {"numeric": ["dose", "response", "biomarker"], "group": ["group", "batch"], "identifier": ["sample_id"], "datetime": [], "target": ["response"], "text": []}}}；对下一步的影响：决定清洗规则与可用分析变量；产物：artifacts/profile.json
- **field_alignment**（passed）：目的：对齐多表字段、单位与连接键；方法：规范名/同义词/类型/单位/取值重叠评分；关键结果：{"mappings": 9, "join_candidates": 3, "top_join": {"left_table": "lab_measurements", "left_column": "sample_id", "right_table": "trial", "right_column": "sample_id", "canonical": "sample_id", "name_score": 1.0, "type_match": true, "left_unit": null, "right_unit": null, "unit_dimension": null, "value_overlap": 16, "value_containment": 1.0, "left_distinct": 16, "right_distinct": 32, "join_type": "left", "confidence": 1.0}}；对下一步的影响：决定是否连接以及连接键；产物：artifacts/field_alignment.json
- **clean**（passed）：目的：清洗并保留守恒账目；方法：精确重复删除、IQR 异常标记、范围与键重复标记；关键结果：{"accounting": {"lab_measurements": {"rows_in": 16, "rows_cleaned": 16, "excluded_by_code": {}, "flagged_by_code": {"OUTLIER_IQR_FLAG": 1}, "key_duplicate_groups": [], "conservation": "16 = 16 + 0", "conservation_holds": true, "outlier_flags": 1}, "null_case": {"rows_in": 20, "rows_cleaned": 20, "excluded_by_code": {}, "flagged_by_code": {}, "key_duplicate_groups": [], "conservation": "20 = 20 + 0", "conservation_holds": true, "outlier_flags": 0}, "trial": {"rows_in": 33, "rows_cleaned": 32, "excluded_by_code": {"DUP_EXACT": 1}, "flagged_by_code": {"OUTLIER_IQR_FLAG": 2}, "key_duplicate_groups": [], "conservation": "33 = 32 + 1", "conservation_holds": true, "outlier_flags": 2}}}；对下一步的影响：形成可复算的清洗表与异常账目；产物：artifacts/cleaned_lab_measurements.csv, artifacts/cleaned_null_case.csv, artifacts/cleaned_trial.csv, artifacts/anomalies.json
- **join**（passed）：目的：把多表连接成分析数据集；方法：高置信键左连接、匹配/未匹配/重复键对账；关键结果：{"performed": true, "fact_table": "trial", "joined_tables": ["lab_measurements"], "accounting": {"lab_measurements": {"fact_table": "trial", "fact_key": "sample_id", "other_key": "sample_id", "matched": 16, "unmatched": 16, "duplicate_key_rows": 0, "confidence": 1.0}}, "rows": 32, "columns": ["sample_id", "group", "dose", "response", "biomarker", "batch", "lab_measurements.group", "lab_measurements.dose", "lab_measurements.response", "lab_measurements.batch"], "task_wants_join": false}；对下一步的影响：决定主分析表；产物：artifacts/joined_analysis.csv, artifacts/join_info.json
- **describe**（passed）：目的：描述分布与中心趋势；方法：均值/中位数/IQR/偏度/Jarque-Bera；关键结果：{"tables": ["joined_analysis", "lab_measurements", "null_case", "trial"]}；对下一步的影响：为方法选择与异常决策提供证据；产物：artifacts/describe.json
- **decisions**（passed）：目的：预计算关键分支备选；方法：异常/缺失/分组/检验/模型敏感性复算；关键结果：{"selected": {"outlier_policy": "keep_flagged", "missing_policy": "complete_case", "grouping_dimension": "auto", "test_family": "rule_selected", "model_choice": "cv_selected"}, "analysis_rows": 32, "policy_changes": 0, "headline": {"n_rows": 32, "dose_mean": 5.15625, "dose_median": 5.0, "headline_group_p": 0.0, "headline_group_test": "Kruskal-Wallis H test (tie-corrected)", "headline_spearman_rho": 0.943333}}；对下一步的影响：让 Agent 只需复核或推翻默认选择；产物：artifacts/analysis_dataset.csv, artifacts/decision_points.json, artifacts/policy_changes.json
- **assumptions**（passed）：目的：逐项核查统计前提；方法：正态性(JB)/方差齐性(Brown-Forsythe)/独立性(重复测量)/样本量与 MDE；关键结果：{"columns_checked": 5, "repeated_measure_candidates": 0}；对下一步的影响：为检验选择提供实测依据而非默认；产物：artifacts/assumptions.json
- **group_comparisons**（passed）：目的：检验组间差异并量化效应；方法：按假设规则选 Welch/Mann-Whitney/ANOVA/Kruskal-Wallis/卡方；关键结果：{"comparisons": 20, "categorical_pairs": 5}；对下一步的影响：形成可追溯的组间结论；产物：artifacts/group_comparisons.json
- **correlations**（passed）：目的：量化数值变量关联；方法：Pearson/Spearman 双报并按分布定标题系数；关键结果：{"pairs_computed": 10, "reported": 10}；对下一步的影响：形成关联结论与散点图依据；产物：artifacts/correlations.json
- **regression**（passed）：目的：建立可复核的回归模型；方法：OLS/岭回归 5 折 CV 比较；关键结果：{"target": "response", "r_squared": 0.933453}；对下一步的影响：形成预测与系数结论；产物：artifacts/regression.json
- **classification**（passed）：目的：评估分类能力；方法：分层 5 折 CV 比较质心/kNN/高斯朴素贝叶斯；关键结果：{"code": "NO_TARGET", "detail": "no categorical classification target identified"}；对下一步的影响：形成分类性能与特征排序结论；产物：—
- **time_series**（passed）：目的：分析时间趋势；方法：周期聚合与周期均值 OLS 趋势；关键结果：{"code": "NO_TARGET", "detail": "no datetime column identified"}；对下一步的影响：形成趋势结论与折线图依据；产物：—
- **sql_queries**（passed）：目的：用只读 SQL 对账数据库；方法：SELECT 行数与连接匹配计数；关键结果：{"queries": 0, "detail": "no SQLite inputs"}；对下一步的影响：核验数据库口径与连接结果；产物：—
- **charts**（passed）：目的：生成与统计同源的图表；方法：SVG + PNG（直方图/箱线图/散点图/折线图）；关键结果：{"charts": 11}；对下一步的影响：让结论可视化且可回算；产物：artifacts/charts/histogram_dose.svg, artifacts/charts/histogram_dose.png, artifacts/charts/histogram_response.svg, artifacts/charts/histogram_response.png, artifacts/charts/histogram_biomarker.svg, artifacts/charts/histogram_biomarker.png, artifacts/charts/histogram_lab_measurements.dose.svg, artifacts/charts/histogram_lab_measurements.dose.png, artifacts/charts/boxplot_dose_by_group.svg, artifacts/charts/boxplot_response_by_group.svg, artifacts/charts/boxplot_biomarker_by_group.svg, artifacts/charts/scatter_response_vs_dose.svg, artifacts/charts/scatter_response_vs_dose.png, artifacts/charts/errorbar_dose_by_group.svg, artifacts/charts/residuals_response.svg, artifacts/charts/correlation_heatmap.svg, artifacts/chart_data.json
- **conclusions**（passed）：目的：把统计结果转成逐条可追溯结论；方法：结论绑定产物与 JSON 指针；关键结果：{"conclusions": 31}；对下一步的影响：供报告与任务覆盖对账引用；产物：artifacts/conclusions.json
- **sensitivity**（passed）：目的：检验结论对分支选择的稳健性；方法：备选异常/缺失/检验策略下复算标题结论；关键结果：{"scenarios": ["exclude_iqr", "median_mode_impute", "winsorize_iqr"], "fragile": ["biomarker~lab_measurements.dose", "dose~lab_measurements.dose", "dose~lab_measurements.response"]}；对下一步的影响：标注 robust/fragile 结论；产物：artifacts/sensitivity.json
- **ablation**（passed）：目的：用朴素基线对照证明增益；方法：同数据无清洗无校正基线 vs 完整管线；关键结果：{"baseline_only_group": 1, "baseline_only_corr": 0}；对下一步的影响：量化假阳性削减与结论翻转；产物：artifacts/ablation.json
- **verification**（passed）：目的：双路径独立复算标题统计量；方法：异公式重算均值/相关/t/R² 并比对；关键结果：{"checks": 15, "disagree": 0}；对下一步的影响：不一致点名、一致给证据；产物：artifacts/verification.json
- **failure_branches**（passed）：目的：汇总失败与降级分支；方法：reason code + 处置 + 对结论影响；关键结果：{"branches": 2}；对下一步的影响：异常不静默、失败可定位；产物：artifacts/failure_branches.json
- **task_coverage**（passed）：目的：逐项核对任务问题是否被回答；方法：任务子问题抽取与证据映射；关键结果：{"asks": 5, "answered": 5, "partial": 0, "not_computable": 0}；对下一步的影响：暴露未答项与不可计算项；产物：artifacts/task_coverage.json

## 5. 任务覆盖对账
- [answered] 1. 清洗数据：处理缺失、重复与异常，账目可复核。（证据：artifacts/analysis_dataset.csv, artifacts/anomalies.json）
- [answered] 2. 比较三组 response 是否有差异，给出效应量与不确定度。（证据：C01, C02, C03）
- [answered] 3. 分析 dose 与 response 的关系。（证据：C21, C22, C23）
- [answered] 4. 建立回归模型预测 response，报告拟合质量。（证据：artifacts/regression.json, report.md）
- [answered] 5. 出图并写一份可交回的报告，结论逐条可追溯。（证据：artifacts/charts/histogram_biomarker.svg, artifacts/charts/histogram_dose.svg, artifacts/charts/histogram_response.svg, report.md）

## 6. 决策点（已预计算备选与当前选择）
- **outlier_policy** 当前选择 `keep_flagged`（declared default (flag-and-keep) unless the agent overrides）；备选效果：keep_flagged: {"n_rows": 32, "response_mean": 40.37, "response_median": 26.1, "headline_group_p": 2e-06, "headline_group_test": "Kruskal-Wallis H test (tie-corrected)", "headline_spearman_rho": 0.943333}; exclude_iqr: {"n_rows": 30, "response_mean": 31.625, "response_median": 26.1, "headline_group_p": 6e-06, "headline_group_test": "Kruskal-Wallis H test (tie-corrected)", "headline_spearman_rho": 0.942954}; winsorize_iqr: {"n_rows": 32, "response_mean": 33.376667, "response_median": 26.1, "headline_group_p": 2e-06, "headline_group_test": "Kruskal-Wallis H test (tie-corrected)", "headline_spearman_rho": 0.943333}
- **missing_policy** 当前选择 `complete_case`（declared default (complete-case) unless the agent overrides）；备选效果：complete_case: {"n_rows": 32, "response_mean": 40.37, "response_median": 26.1, "headline_group_p": 2e-06, "headline_group_test": "Kruskal-Wallis H test (tie-corrected)", "headline_spearman_rho": 0.943333}; median_mode_impute: {"n_rows": 32, "response_mean": 39.478125, "response_median": 26.1, "headline_group_p": 2e-06, "headline_group_test": "Kruskal-Wallis H test (tie-corrected)", "headline_spearman_rho": 0.919492}
- **grouping_dimension** 当前选择 `group`（task-named grouping first, else first viable grouping）；备选效果：group: {"levels": 3, "headline_p": 2e-06}; batch: {"levels": 2, "headline_p": 0.067384}; lab_measurements.group: {"levels": 3, "headline_p": 0.004922}; lab_measurements.batch: {"levels": 2, "headline_p": 0.993731}
- **test_family** 当前选择 `rule_selected`（declared normality heuristic per comparison; both families are reported in sensitivity where computable）；备选效果：rule_selected: {"rule": "|skew|<=1 and |excess kurtosis|<=2 -> parametric"}; parametric: {"rule": "Welch/ANOVA regardless of heuristic"}; nonparametric: {"rule": "Mann-Whitney/Kruskal-Wallis regardless of heuristic"}
- **model_choice** 当前选择 `cv_selected`（deterministic cross-validation comparison）；备选效果：cv_selected: {"rule": "lowest CV error / highest balanced accuracy"}; ols_only: {"rule": "OLS without ridge fallback"}; ridge_only: {"rule": "ridge with CV lambda"}

## 7. 组间比较、相关与模型结论
- [C01] dose across group groups (control, high, low): statistically significant difference (Kruskal-Wallis H test (tie-corrected), p=<0.001); epsilon-squared 1.0（证据：artifacts/group_comparisons.json #/numeric_by_group/0）
- [C02] response across group groups (control, high, low): statistically significant difference (Kruskal-Wallis H test (tie-corrected), p=<0.001); epsilon-squared 0.88172（证据：artifacts/group_comparisons.json #/numeric_by_group/1）
- [C03] biomarker across group groups (control, high, low): statistically significant difference (Kruskal-Wallis H test (tie-corrected), p=<0.001); epsilon-squared 0.882163（证据：artifacts/group_comparisons.json #/numeric_by_group/2）
- [C04] lab_measurements.dose across group groups (control, low): statistically significant difference (Mann-Whitney U test (normal approx., tie-corrected), p=<0.001); Hodges-Lehmann median difference -17.5 (95% CI [-20.0, -15.0]), rank-biserial r -1.0（证据：artifacts/group_comparisons.json #/numeric_by_group/3）
- [C05] lab_measurements.response across group groups (control, low): statistically significant difference (Mann-Whitney U test (normal approx., tie-corrected), p=0.002); Hodges-Lehmann median difference -17.6 (95% CI [-20.8, -13.1]), rank-biserial r -1.0（证据：artifacts/group_comparisons.json #/numeric_by_group/4）
- [C06] dose across batch groups (A, B): no statistically significant difference detected (Welch two-sample t-test, p=0.051); mean difference -2.8125 (95% CI [-5.642845, 0.017845]), Cohen's d -0.717517（证据：artifacts/group_comparisons.json #/numeric_by_group/5）
- [C07] response across batch groups (A, B): no statistically significant difference detected (Mann-Whitney U test (normal approx., tie-corrected), p=0.067); Hodges-Lehmann median difference -5.45 (95% CI [-25.9, 0.3]), rank-biserial r -0.392857（证据：artifacts/group_comparisons.json #/numeric_by_group/6）
- [C08] biomarker across batch groups (A, B): statistically significant difference (raw p<0.05 but NOT significant after Holm family correction) (Mann-Whitney U test (normal approx., tie-corrected), p=0.013); Hodges-Lehmann median difference -1.5 (95% CI [-3.8, -0.2]), rank-biserial r -0.515625（证据：artifacts/group_comparisons.json #/numeric_by_group/7）
- [C09] lab_measurements.dose across batch groups (A, B): no statistically significant difference detected (Welch two-sample t-test, p=0.793); mean difference -1.363636 (95% CI [-13.026211, 10.298939]), Cohen's d -0.147011（证据：artifacts/group_comparisons.json #/numeric_by_group/8）
- [C10] lab_measurements.response across batch groups (A, B): no statistically significant difference detected (Mann-Whitney U test (normal approx., tie-corrected), p=0.697); Hodges-Lehmann median difference -5.3 (95% CI [-17.5, 13.9]), rank-biserial r -0.151515（证据：artifacts/group_comparisons.json #/numeric_by_group/9）
- [C11] dose across lab_measurements.group groups (control, high, low): statistically significant difference (Kruskal-Wallis H test (tie-corrected), p=<0.001); epsilon-squared 1.0（证据：artifacts/group_comparisons.json #/numeric_by_group/10）
- [C12] response across lab_measurements.group groups (control, high, low): statistically significant difference (One-way ANOVA, p=<0.001); eta-squared 0.918216（证据：artifacts/group_comparisons.json #/numeric_by_group/11）
- [C13] biomarker across lab_measurements.group groups (control, high, low): statistically significant difference (One-way ANOVA, p=<0.001); eta-squared 0.866453（证据：artifacts/group_comparisons.json #/numeric_by_group/12）
- [C14] lab_measurements.dose across lab_measurements.group groups (control, high, low): statistically significant difference (Kruskal-Wallis H test (tie-corrected), p=<0.001); epsilon-squared 1.0（证据：artifacts/group_comparisons.json #/numeric_by_group/13）
- [C15] lab_measurements.response across lab_measurements.group groups (control, high, low): statistically significant difference (Kruskal-Wallis H test (tie-corrected), p=0.003); epsilon-squared 0.857143（证据：artifacts/group_comparisons.json #/numeric_by_group/14）
- [C16] dose across lab_measurements.batch groups (B1, B2): no statistically significant difference detected (Welch two-sample t-test, p=1.000); mean difference 0.0 (95% CI [-2.775081, 2.775081]), Cohen's d 0.0（证据：artifacts/group_comparisons.json #/numeric_by_group/15）
- [C17] response across lab_measurements.batch groups (B1, B2): no statistically significant difference detected (Welch two-sample t-test, p=0.994); mean difference 0.0125 (95% CI [-3.339184, 3.364184]), Cohen's d 0.003999（证据：artifacts/group_comparisons.json #/numeric_by_group/16）
- [C18] biomarker across lab_measurements.batch groups (B1, B2): no statistically significant difference detected (Welch two-sample t-test, p=0.972); mean difference -0.0125 (95% CI [-0.752581, 0.727581]), Cohen's d -0.018166（证据：artifacts/group_comparisons.json #/numeric_by_group/17）
- [C19] lab_measurements.dose across lab_measurements.batch groups (B1, B2): no statistically significant difference detected (Welch two-sample t-test, p=0.895); mean difference -0.625 (95% CI [-10.594895, 9.344895]), Cohen's d -0.067246（证据：artifacts/group_comparisons.json #/numeric_by_group/18）
- [C20] lab_measurements.response across lab_measurements.batch groups (B1, B2): no statistically significant difference detected (Mann-Whitney U test (normal approx., tie-corrected), p=0.406); Hodges-Lehmann median difference -1.1 (95% CI [-18.8, 12.5]), rank-biserial r -0.265306（证据：artifacts/group_comparisons.json #/numeric_by_group/19）
- [C21] dose vs response: spearman coefficient 0.943333 (95% CI [0.883242, 0.972942], p=<0.001, n=30); BH q=0.0（证据：artifacts/correlations.json #/top/0）
- [C22] dose vs biomarker: spearman coefficient 0.943274 (95% CI [0.886003, 0.972196], p=<0.001, n=32); BH q=0.0（证据：artifacts/correlations.json #/top/1）
- [C23] response vs biomarker: spearman coefficient 0.910426 (95% CI [0.818695, 0.956847], p=<0.001, n=30); BH q=0.0（证据：artifacts/correlations.json #/top/2）
- [C24] dose vs lab_measurements.dose: pearson coefficient 0.973852 (95% CI [0.924396, 0.991106], p=<0.001, n=16); BH q=0.0（证据：artifacts/correlations.json #/top/3）
- [C25] dose vs lab_measurements.response: spearman coefficient 0.859338 (95% CI [0.60431, 0.954644], p=<0.001, n=14); BH q=0.000102（证据：artifacts/correlations.json #/top/4）
- [C26] biomarker vs lab_measurements.dose: pearson coefficient 0.914155 (95% CI [0.765223, 0.970206], p=<0.001, n=16); BH q=1e-06（证据：artifacts/correlations.json #/top/5）
- [C27] response vs lab_measurements.dose: pearson coefficient 0.940016 (95% CI [0.832013, 0.979364], p=<0.001, n=16); BH q=0.0（证据：artifacts/correlations.json #/top/6）
- [C28] response vs lab_measurements.response: spearman coefficient 0.758242 (95% CI [0.380947, 0.919064], p=0.002, n=14); BH q=0.001859（证据：artifacts/correlations.json #/top/7）
- [C29] biomarker vs lab_measurements.response: spearman coefficient 0.678416 (95% CI [0.231027, 0.888986], p=0.008, n=14); BH q=0.007649（证据：artifacts/correlations.json #/top/8）
- [C30] lab_measurements.dose vs lab_measurements.response: spearman coefficient 0.937614 (95% CI [0.810004, 0.980442], p=<0.001, n=14); BH q=1e-06（证据：artifacts/correlations.json #/top/9）
- [C31] OLS regression of response on dose, biomarker, lab_measurements.dose, lab_measurements.response: R²=0.933453 (adj. 0.906734), RMSE=0.772958, n=14; significant predictors at 0.05: none; diagnostics: collinearity: dose VIF=28.123272, biomarker VIF=7.090299, lab_measurements.dose VIF=22.559616; log1p transform of ['lab_measurements.response'] improves CV RMSE by 70.622264% (adopted as sensitivity headline); removing the most influential row (Cook D=111.526691) shifts standardized coefficients by at most 4.180401（证据：artifacts/regression.json #）

## 8. 图表清单（与统计产物同源）
- `artifacts/charts/histogram_dose.svg`：histogram，数据见 chart_data，规格 {"type": "histogram", "column": "dose", "bins": 12, "n": 32, "x_range": [0.0, 10.0], "y_starts_at_zero": true, "selection_rationale": "single numeric distribution: shape/skew/outliers before choosing tests"}
- `artifacts/charts/histogram_response.svg`：histogram，数据见 chart_data，规格 {"type": "histogram", "column": "response", "bins": 12, "n": 30, "x_range": [18.7, 300.0], "y_starts_at_zero": true, "selection_rationale": "single numeric distribution: shape/skew/outliers before choosing tests"}
- `artifacts/charts/histogram_biomarker.svg`：histogram，数据见 chart_data，规格 {"type": "histogram", "column": "biomarker", "bins": 12, "n": 32, "x_range": [0.8, 12.4], "y_starts_at_zero": true, "selection_rationale": "single numeric distribution: shape/skew/outliers before choosing tests"}
- `artifacts/charts/histogram_lab_measurements.dose.svg`：histogram，数据见 chart_data，规格 {"type": "histogram", "column": "lab_measurements.dose", "bins": 12, "n": 16, "x_range": [0.0, 20.0], "y_starts_at_zero": true, "selection_rationale": "single numeric distribution: shape/skew/outliers before choosing tests"}
- `artifacts/charts/boxplot_dose_by_group.svg`：boxplot，数据见 chart_data，规格 {"type": "boxplot", "group_column": "group", "value_column": "dose", "groups": ["control", "high", "low"], "y_range": [-0.8, 10.8], "note": "red dots = points beyond 1.5*IQR fences", "selection_rationale": "group comparison distribution view: median/IQR/outliers per group, complements the test statistic"}
- `artifacts/charts/boxplot_response_by_group.svg`：boxplot，数据见 chart_data，规格 {"type": "boxplot", "group_column": "group", "value_column": "response", "groups": ["control", "high", "low"], "y_range": [-3.804, 322.504], "note": "red dots = points beyond 1.5*IQR fences", "selection_rationale": "group comparison distribution view: median/IQR/outliers per group, complements the test statistic"}
- `artifacts/charts/boxplot_biomarker_by_group.svg`：boxplot，数据见 chart_data，规格 {"type": "boxplot", "group_column": "group", "value_column": "biomarker", "groups": ["control", "high", "low"], "y_range": [-0.128, 13.328], "note": "red dots = points beyond 1.5*IQR fences", "selection_rationale": "group comparison distribution view: median/IQR/outliers per group, complements the test statistic"}
- `artifacts/charts/scatter_response_vs_dose.svg`：scatter，数据见 chart_data，规格 {"type": "scatter", "x": "dose", "y": "response", "n": 30, "ols_slope": 5.471, "ols_intercept": 13.015, "x_range": [-0.6, 10.6], "y_range": [1.822, 316.878], "selection_rationale": "strongest correlation pair: linearity and leverage visible before trusting the coefficient"}
- `artifacts/charts/errorbar_dose_by_group.svg`：errorbar_mean_ci95，数据见 chart_data，规格 {"type": "errorbar_mean_ci95", "group_column": "group", "value_column": "dose", "selection_rationale": "group comparison headline: means with 95% CI show effect size and precision, complementing the boxplot distribution view"}
- `artifacts/charts/residuals_response.svg`：residuals_vs_fitted，数据见 chart_data，规格 {"type": "residuals_vs_fitted", "target": "response", "selection_rationale": "regression diagnostic: funnel/curvature in residuals exposes heteroscedasticity and nonlinearity that R² hides"}
- `artifacts/charts/correlation_heatmap.svg`：correlation_heatmap，数据见 chart_data，规格 {"type": "correlation_heatmap", "columns": ["dose", "response", "biomarker", "lab_measurements.dose", "lab_measurements.response"], "selection_rationale": ">=3 numeric variables: matrix view exposes collinearity blocks that pairwise tables hide"}

## 9. 方法选择依据
- dose by group: normality heuristic failed -> Kruskal-Wallis
- response by group: normality heuristic failed -> Kruskal-Wallis
- biomarker by group: normality heuristic failed -> Kruskal-Wallis
- lab_measurements.dose by group: at least one group fails the normality heuristic -> Mann-Whitney U (rank-based, no normality assumption)
- lab_measurements.response by group: at least one group fails the normality heuristic -> Mann-Whitney U (rank-based, no normality assumption)
- dose by batch: both groups pass the declared normality heuristic (|skew|<=1, |excess kurtosis|<=2) -> Welch t-test
- response by batch: at least one group fails the normality heuristic -> Mann-Whitney U (rank-based, no normality assumption)
- biomarker by batch: at least one group fails the normality heuristic -> Mann-Whitney U (rank-based, no normality assumption)
- lab_measurements.dose by batch: both groups pass the declared normality heuristic (|skew|<=1, |excess kurtosis|<=2) -> Welch t-test
- lab_measurements.response by batch: at least one group fails the normality heuristic -> Mann-Whitney U (rank-based, no normality assumption)
- dose by lab_measurements.group: normality heuristic failed -> Kruskal-Wallis
- response by lab_measurements.group: all groups pass normality heuristic -> one-way ANOVA
- biomarker by lab_measurements.group: all groups pass normality heuristic -> one-way ANOVA
- lab_measurements.dose by lab_measurements.group: normality heuristic failed -> Kruskal-Wallis
- lab_measurements.response by lab_measurements.group: normality heuristic failed -> Kruskal-Wallis
- dose by lab_measurements.batch: both groups pass the declared normality heuristic (|skew|<=1, |excess kurtosis|<=2) -> Welch t-test
- response by lab_measurements.batch: both groups pass the declared normality heuristic (|skew|<=1, |excess kurtosis|<=2) -> Welch t-test
- biomarker by lab_measurements.batch: both groups pass the declared normality heuristic (|skew|<=1, |excess kurtosis|<=2) -> Welch t-test
- lab_measurements.dose by lab_measurements.batch: both groups pass the declared normality heuristic (|skew|<=1, |excess kurtosis|<=2) -> Welch t-test
- lab_measurements.response by lab_measurements.batch: at least one group fails the normality heuristic -> Mann-Whitney U (rank-based, no normality assumption)
- regression: target 'response'; OLS/ridge compared by deterministic 5-fold CV

## 10. 统计前提核查与多重比较校正
- 方法选择规则：Welch t / ANOVA when every group passes the declared normality heuristic (|skew|<=1, |excess kurtosis|<=2) with Jarque-Bera reported alongside; otherwise Mann-Whitney / Kruskal-Wallis; variance homogeneity measured by Brown-Forsythe and recorded per comparison
- 多重比较：组间比较 Holm step-down across all numeric-by-group tests in the run (family), plus Holm pairwise within significant omnibus tests；相关 Benjamini-Hochberg FDR across all computed pairs; conclusions report raw p and q；回归 classical p reported with HC3 robust p; flips flagged in diagnostics。
- 独立性：未检出重复标识行（无重复测量候选）。
- 正态性启发未通过的列：response, biomarker, lab_measurements.response（逐列 JB/偏度/峰度见 assumptions.json）。

## 11. 回归诊断与结论稳健性
- VIF：{"dose": 28.123272, "biomarker": 7.090299, "lab_measurements.dose": 22.559616, "lab_measurements.response": 1.854418}（>5 中度共线、>10 严重）。
- 异方差：Breusch-Pagan LM=4.219316，p=0.377138，异方差=False；HC3 稳健 SE 与经典 SE 对照见 regression.json（显著性翻转项已标记）。
- 影响点：Cook D 超过 4/n 阈值的行 2 个（前五见 regression.json）；剔除最具影响行后标准化系数最大位移 4.180401。
- 非线性筛查：log1p 变换 ['lab_measurements.response'] 的 CV RMSE 1.21284 vs 线性 4.128433（改善 70.622264%，采纳=True，规则：adopt log model as sensitivity headline only if CV RMSE improves >=2%）。
- 结论稳健性：3 headline conclusion(s) flip under alternative policies — flagged fragile, read with the scenario table（场景 ['exclude_iqr', 'median_mode_impute', 'winsorize_iqr']，逐条翻转表见 sensitivity.json）。
- 双路径复算：15 项标题统计量经异公式独立重算，all second-path recomputations agree（明细见 verification.json）。
- 消融对照（朴素基线 vs 完整管线）：基线多报的组间结论 ['biomarker by batch']；基线多报的相关结论 []。claims the naive baseline reports but the pipeline's assumption-checked, multiplicity-corrected analysis does not support — these are the false-positive-prone claims the pipeline removes; claims both report are supported under both readings

## 12. 异常分支处置记录
- [NO_TARGET] classification ：no categorical classification target identified；影响：classification conclusions absent by design, not by failure
- [NO_TARGET] time_series ：no datetime column identified or too few periods；影响：trend conclusions absent by design, not by failure

## 13. 异常、限制与不确定性
- 方法选择使用声明式启发规则（|skew|≤1 且 |超额峰度|≤2 视为近似正态），Jarque-Bera 结果一并报告；启发规则不是正态性证明。
- 异常与缺失处理按 decision_points.json 的已选策略执行；备选策略的标题指标已预计算，可据此复核敏感性。

## 14. 复现说明
- 每一步的输入/方法/输出/校验见 `step_ledger.json`；产物血缘见 `lineage.json`；运行日志见 `run_log.json`；自检结果见 `self_check.json`（verify 子命令可独立复核）。
- 本报告所有数字均由脚本从产物文件回填，与 `artifacts/` 下 JSON/CSV 同源。
