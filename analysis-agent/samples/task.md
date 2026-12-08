# 任务：剂量—响应试验数据分析

材料：`trial.csv` 为一次三组剂量试验记录（control / low / high），字段：sample_id（样本编号）、group（组别）、dose（剂量）、response（响应值）、biomarker（生物标志物）、batch（实验批次）。

需要完成：
1. 清洗数据：处理缺失、重复与异常，账目可复核。
2. 比较三组 response 是否有差异，给出效应量与不确定度。
3. 分析 dose 与 response 的关系。
4. 建立回归模型预测 response，报告拟合质量。
5. 出图并写一份可交回的报告，结论逐条可追溯。
