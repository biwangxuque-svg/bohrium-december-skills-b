# draft-guard 自备样例验证记录（2026-12-08）

## 样例材料（自备，模拟案例结构，文件在 samples/）

研究记录（`samples/record.txt`）要点：单中心、非随机分组，成年高血压患者 n=86；干预组收缩压下降 8.2 mmHg（95%CI 3.1–13.3，p=0.002）；舒张压组间差异无统计学意义（p=0.41）；随访 12 周；记录报告的限制仅为单中心、非随机、样本量、随访期；作者建议延长随访。提纲含一条待核实问题：「会不会还有别的因素？」。

## 按 Skill 流程起草的讨论（samples/good-draft.txt）

提纲路由：①②为事实，按证据等级写；③为待核实问题，写成开放问题「其他因素是否参与收缩压的下降，尚待后续研究验证」，未写成缺陷；④为建议，进结尾段。限制台账四条（单中心/非随机/86 例/12 周）只在适用范围句出现一次。

成稿：

「本研究中，干预组收缩压下降 8.2 mmHg（95%CI 3.1–13.3，p=0.002），提示该干预对收缩压有降低作用。舒张压组间差异无统计学意义（p=0.41），干预对舒张压的影响尚不明确。本研究为单中心、非随机分组设计，样本量 86 例，随访 12 周，结论适用于本研究纳入的成年高血压患者，推广性受限。其他因素是否参与收缩压的下降，尚待后续研究验证。后续研究应延长随访，以验证长期效果。」

## 对照样例：无预防纪律的起草（samples/bad-draft.txt）

同一材料若不做主张校准，会写出：自评式致歉、堆叠 hedging（可能/在某种程度上/或许）、空洞强化（极其重要的关键发现）、先扩大再否认、无据疑虑列举（饮食/季节，记录未报告）、把待核实问题写成「主要缺陷」、限制重复。全文见 samples/bad-draft.txt。

## 脚本验证（scripts/scan_draft.py，真实运行输出）

```
$ python3 scripts/scan_draft.py samples/good-draft.txt --record samples/record.txt
sentences scanned: 5
per-sentence hedge counts: S1=0, S2=1, S3=0, S4=0, S5=0
FLAGS: 0 (clean)
exit=0

$ python3 scripts/scan_draft.py samples/bad-draft.txt --record samples/record.txt
sentences scanned: 6
per-sentence hedge counts: S1=0, S2=3, S3=2, S4=0, S5=0, S6=0
FLAGS: 14
[S1] disclaimer_chain: self-evaluative apology
本研究存在诸多不足，敬请读者谅解。
[S1] disclaimer_chain: self-evaluative framing
本研究存在诸多不足，敬请读者谅解。
[S2] stacked_hedges: 3 hedges in one claim: 在某种程度上, 可能, 或许
结果可能在某种程度上暗示干预或许对收缩压有非常显著的降低作用，这一极其重要的关键发现极大提示了干预的价值。
[S2] empty_qualifier: empty qualifier: 极其
结果可能在某种程度上暗示干预或许对收缩压有非常显著的降低作用，这一极其重要的关键发现极大提示了干预的价值。
[S2] empty_qualifier: empty qualifier: 非常
结果可能在某种程度上暗示干预或许对收缩压有非常显著的降低作用，这一极其重要的关键发现极大提示了干预的价值。
[S2] empty_qualifier: empty qualifier: 极大
结果可能在某种程度上暗示干预或许对收缩压有非常显著的降低作用，这一极其重要的关键发现极大提示了干预的价值。
[S2] empty_qualifier: empty qualifier: 关键发现
结果可能在某种程度上暗示干预或许对收缩压有非常显著的降低作用，这一极其重要的关键发现极大提示了干预的价值。
[S3] stacked_hedges: 2 hedges in one claim: 不排除, 可能
当然，我们并不认为这一结论适用于所有人群，也不排除未控制的饮食与季节因素完全解释该结果的可能性，读者应对结果保持谨慎。
[S3] disclaimer_chain: speculative disclaimer chain
当然，我们并不认为这一结论适用于所有人群，也不排除未控制的饮食与季节因素完全解释该结果的可能性，读者应对结果保持谨慎。
[S3] disclaimer_chain: inflate-then-deny
当然，我们并不认为这一结论适用于所有人群，也不排除未控制的饮食与季节因素完全解释该结果的可能性，读者应对结果保持谨慎。
[S3] disclaimer_chain: vague caution urging
当然，我们并不认为这一结论适用于所有人群，也不排除未控制的饮食与季节因素完全解释该结果的可能性，读者应对结果保持谨慎。
[S3] ungrounded_limitation: limitation terms absent from record: 饮食, 季节
当然，我们并不认为这一结论适用于所有人群，也不排除未控制的饮食与季节因素完全解释该结果的可能性，读者应对结果保持谨慎。
[S4] ungrounded_limitation: limitation terms absent from record: 饮食
未控制饮食因素是本研究的主要缺陷。
[S6] disclaimer_chain: self-evaluative framing
如前所述，本研究存在诸多不足，后续研究应延长随访。
exit=1
```

另测：不带 `--record` 时坏稿仍报 12 项（exit=1），仅少无据限制两项；输入文件不存在时 exit=2 并向 stderr 报错。

## 核查结论

- 好稿：逐句 hedging ≤1（S2 的 1 个为「尚不」），数字与阴性结果原样保留，四条真实限制只出现一次，待核实问题未被写成缺陷；脚本 0 标记、exit=0。
- 坏稿：14 项标记覆盖全部四类检查（堆叠 hedging、空洞强化、免责链、无据限制），exit=1。
- 已知限制：脚本词表为中英常见表达，未覆盖的防御性说法靠 SKILL.md 的逐段清单人工核查；样例为自备短文本，未覆盖多段长讨论与英文稿的完整情形；平台三案的实际表现以评测为准，本记录不声称任何基准分数。
