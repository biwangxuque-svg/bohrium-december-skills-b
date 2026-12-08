# 实验结果解释与异常分析报告 — <case / experiment name>

- 数据来源：<files / sheets / trace sets, with versions>
- 判读依据：<design / paper locations for criteria and thresholds>
- 阈值配置：<echo analyzer config: iqr_k, z, batch tolerance, min replicates>
- 状态：<complete / partial + what is missing>

## 1. 结果清点（Result inventory）

<Per condition (× batch/channel/time where structured): n, mean,
median, SD, min–max, IQR, CV%. State the extraction rule for
trace/curve features. Every number recomputable from source rows.>

| Condition | n | Mean | Median | SD | Min–Max | IQR | CV% |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

数据质量账本：<missing values with locations; non-numeric entries;
saturation readings; unit inconsistencies as stated; conditions
declared but absent. Nothing dropped at this stage.>

## 2. 预期对照（Expectation comparison）

| Criterion (source) | Expected | Observed | Deviation | Verdict |
|---|---|---|---|---|
| | | | | within / outside tolerance / precondition failed |

<Control checks listed separately from treatment expectations.
Criteria formed after seeing data are marked post-hoc.>

## 3. 结果趋势（Trend）

<Direction, turning points, plateaus, amplitudes — each with the
interval, reference control/baseline, fitting method or "medians
only", and replicate-scatter uncertainty. No claim beyond the
measured range.>

## 4. 异常点（Anomalies）

<The anomaly register table: ID, type, severity, location
(sample/batch/channel/well/time), value, rule + threshold,
evidence. Mirrors anomaly-register.json.>

| ID | Type | Severity | Location | Value | Rule | Evidence |
|---|---|---|---|---|---|---|
| | | | | | | |

## 5. 可能原因（Candidate causes, ranked by evidence）

<Per anomaly or cluster: candidate → mechanism in one sentence →
supporting evidence (rows/logs/records) → excluding evidence →
correlation-vs-causation flag → rank. Plausibility-only candidates
labeled speculation.>

## 6. 复核步骤（Recheck steps / discrimination tests）

<Per test: exact action (file/field/rows or added replicate) →
expected outcome under each candidate cause → cost/time or
to-be-determined → anomaly IDs resolved.>

## 7. 后续实验建议（Next-experiment recommendations）

<Each tied to anomaly IDs and the evidence gap it closes: added
control, denser sampling, parameter-range change, more replicates,
batch randomization — and what each change discriminates.>

## 8. 排除账本（Exclusions ledger）

| Point (ID / location) | Reason | Rule applied | Conclusion sensitivity (with vs without) |
|---|---|---|---|
| | | | |

<Every excluded point appears here. "No exclusions" is stated
explicitly when the ledger is empty.>

## 9. 结论校准（Conclusion calibration）

- **已确立（Established）**：<statements following from the
  inventory under stated rules>
- **有提示但未确立（Suggested）**：<consistent with data; live
  alternatives named>
- **未确立（Not established）**：<claims the data cannot carry,
  with the reason>
- **判定**：<“结果与假设矛盾” only if controls pass, the needed
  comparison exists, and the effect is absent/opposite beyond the
  pre-registered threshold; otherwise “实验未能检验假设” with the
  failed precondition named>

## 10. 确认项（Confirmation items）

<Safety, ethics, equipment availability, expert confirmations the
recommendations depend on — listed as confirmations, never as
settled facts.>

## 附：不确定性与歧义（Uncertainties & source ambiguities）

<Unit/method/threshold ambiguities retained verbatim; which reading
was used where, and what would resolve each ambiguity.>
