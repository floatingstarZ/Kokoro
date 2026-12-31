# Clean Codex × Memory · matrix-v1

2026-12-29 北京时间 · [五组主榜](http://127.0.0.1:8792/leaderboard/?view=matrix) · [本版快照](http://127.0.0.1:8792/leaderboard/releases/v008/index.html?view=matrix) · [首轮试验](CODEX.md)

## 证据和问题

[事前协议](MATRIX_PLAN.md) 14:33 固定。[对话面板](MATRIX_CHAT.md)、[长历史面板](MATRIX_LONG.md)、[PersonaMem](CODEX_REPLAY_PLAN.md) 都来自 AMB 9905feb。14:35 起并行作答。所有分数回答同一个问题，在固定单轮 Codex 中加入各类记忆文本，能否比不给历史更准确。24 道严格字母题、44 道开放题。读者只见题目与匿名文本，不能调用工具。判分端才接触参考答案，独立进程中的 gpt-6.1-sol 按回答原文 SHA-256 排序及反序各判一次，完全相同回答共享分数。它们是同一模型的两次调用，不构成两位独立人类评审。不同题型原始分值均归一到 0–1，组内等题权，五组再等权换算到 100 分。BEAM 可给部分分，不能把所有分值理解为答对题数。

[检索实现与实际消耗](MATRIX_SEARCH.md) · [Hindsight 全量与同题存档核对](MATRIX_UPSTREAM.md)。上游原环境缺 Gemini 凭据和完整索引快照。五组只使用已保存的结果文本，无法还原原始实体等输入、摄入覆盖及检索开销。主榜的 4K 前缀只限制读者可见文本。上游的原始花费与本机排序成本不相等。原生 Hindsight 1.4.1 的独立运行只覆盖 [PersonaMem-v2 14 题](HINDSIGHT_ALIGNMENT.md)，不能替换本版的 PersonaMem 原版 32K。项目路径只含 Workspace 词法读取，不含 Main 主动调用、Luna 复核和记忆写回。

## 失败与可解释性

原始读者只允许 agent_message 与 reasoning。遇到 CLI error 与 agent_message 共存，统一归类为 tool 并丢弃文本，即便进程退出码为零。这是保守拒收标记，不能据此断定使用了工具。原始错误原因不在留存字段中，时间聚集无法证明是限流或网络问题。[14:39 固定的补充诊断](MATRIX_REPAIR.md) 不改首轮。已知 PersonaMem 结果和部分运行异常使其只适合敏感性分析。补测按同题原文去重，若某批既有新答案又有首轮相同答案，判分请求可能同时含二者，计分仅用新答案的补评分，旧答案保留首轮判分。一次汇总检测发现相同文本累积了四份判分，脚本拒绝汇总，修正去重后复用缓存，未重抽结果。

LoCoMo 反例能解释为什么返回关键词仍然失分。conv-49_q109 问的是七月的活动。Workspace 的前五条里出现了滑雪，日期为八月十九日。唯一的七月记录只提到一项活动，没写活动名。读者拒答，Hindsight 4K 回放答对。conv-41_q57 要汇总四类公益活动，Workspace 只给到了反家暴，读者复述这一项仍被判错。conv-30_q9 的题干人物与历史的 Gina、Jon 拼名也不一致，且仅一人的发言提到去过罗马。conv-50_q67 的上游完整回放答到日本而未答东京，宽松语义判分仍给分。应分别看来源覆盖、时间与人名、限定信息完整度和判分宽松度。不能把全部失分都归结为检索或模型。

## 复算与缓存

在仓库根目录执行。环境沿用 [v007](CODEX.md)，以带固定 AMB 对象的本机副本为准。以下只核验，不请求模型。

```sh
P=.kokoro/benchmarks/codex-lab/env/bin/python
"$P" -B benchmarks/matrix_score.py
python3 -B benchmarks/verify_matrix.py
python3 -B benchmarks/board_versions.py --check
node benchmarks/check_leaderboard.cjs http://127.0.0.1:8792/leaderboard/
```

源数据依次由 matrix_chat.py、matrix_long.py、codex_replay.py 导出。matrix_search.py 在 lab/bench 环境中运行。原始盲面板及键分开，检索只传 query 和 history。复用时逐项核对输入、来源、输出和请求摘要。下列是需要重建缺失请求时的入口，可能产生调用成本。

```sh
"$P" -B benchmarks/matrix_reader.py replay dense
for s in long locomo beam life
do
  "$P" -B benchmarks/matrix_reader.py "$s" none bm25 workspace dense upstream4k upstream --workers 3
  "$P" -B benchmarks/matrix_judge.py "$s" --run
  "$P" -B benchmarks/matrix_repair.py read "$s"
  "$P" -B benchmarks/matrix_repair.py judge "$s"
done
"$P" -B benchmarks/matrix_score.py --write
```

本机 `.kokoro/benchmarks/matrix/` 存 plan.sha、repair.sha、分组 blind/key/receipt、search、requests、judgments 和逐题 ledger.json。reader、judge、repair、repair-judge 以请求摘要索引，保留尝试与事件摘要，不存推理全文。旧记录在 codex-lab/replay。主表 SHA-256 可追到面板、检索收据和逐题读者与判分记录。仅保存摘要不等于可从哈希恢复数据。读者计时包含启动，排除建库与检索。错误记录可能没有用量回执，页面单独给出可计量分母。重放本地记录应精确一致，重新调用同名云端模型未必逐字相同。后续换模型、面板、提示或预算应另立实验版本，禁止回写这批主记录。

## 结果与方法档案

五组按 LongMemEval-S、LoCoMo、PersonaMem 32K、BEAM 100K、LifeBench EN 排列。每行链接对应方法的配置、限制和证据摘要。

|方法|Long 12|LoCoMo 12|Persona 20|BEAM 12|Life 12|首轮|净增 95% 区间|共同有效|补测后|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|[Dense MiniLM](matrix_methods/dense.md)|58.33|16.67|65.00|35.42|41.67|43.42|+24.42 [12.91, 35.53]|46.95|43.42|
|[KoKoRo Workspace](matrix_methods/workspace.md)|58.33|0.00|55.00|41.25|41.67|39.25|+20.25 [7.97, 31.17]|51.76|44.25|
|[BM25](matrix_methods/bm25.md)|41.67|0.00|75.00|22.92|41.67|36.25|+17.25 [6.79, 27.48]|39.06|37.33|
|[Hindsight 4K 回放](matrix_methods/upstream4k.md)|50.00|8.33|60.00|20.00|33.33|34.33|+15.33 [4.50, 25.79]|42.12|36.00|
|[无历史](matrix_methods/none.md)|8.33|0.00|45.00|25.00|16.67|19.00|+0.00 [0.00, 0.00]|27.61|19.00|
|[Hindsight 完整回放](matrix_methods/upstream.md)|41.67|41.67|70.00|21.67|58.33|46.67|+27.67 [16.00, 38.33]|55.31|55.00|

首轮共 408 条记录，100 条来自 v007。39 条出现 CLI 错误事件，另有 12 条无效。共同有效 46 题，各组依次保留 7、8、17、8、6 题。补测仍有 2 条请求没有有效响应。首轮净增区间按历史簇重采样，只刻画这批题的抽样波动，不含模型和判分系统性误差。

本机逐题账本 SHA-256 为 `72b3e2a198b1d95e8df59ba96d387ffdabecb4c7eb605de29955d34e4e205e3f`。

### 维护判断

4K 以内 Dense 首轮 43.42，Workspace 39.25。仅保留六种配置都有效的 46 题后为 46.95 和 51.76，补测异常后为 43.42 和 44.25。两种敏感性分析都改变了次序。净增区间是相对空证据的区间，不能解释为两种检索之间的置信区间。补测后仍失败的两条来自 Workspace 的 BEAM 题，未补第三次。另 12 条无效选择题含 PersonaMem 三条未按规定输出大写字母，LifeBench 九条输出信息不足。严格判零保留了问题与提示之间的冲突。首轮 88 份判分请求实际有 100 次尝试，补充判分 28 份。两处正反序分歧取均值，未人工改判。

Hindsight 首轮整段返回平均 27,320 token，相比 4K 回放高约 12.33 分，两个口径均有运行异常。LongMemEval-S 上整段返回反而更低。对话历史长不保证证据更好。后续可在独立题单上固定相同读者、实际返回量与检索粒度，比较前五条与相邻发言扩展，并记录能否找到对应时间的完整证据。现在不据开发集调整参数或换默认检索器。
