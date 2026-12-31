# Mini 正式协议与 Full 用量估算

2026-12-29 · 离线估算 · 本轮未调用模型、未重建记忆、未启动 Full。详见[正式设计](http://127.0.0.1:8792/leaderboard/?view=protocol)与[用量计算器](http://127.0.0.1:8792/leaderboard/?view=protocol#fullCost)。

## 如何决定规模

Full 在这里指五个指定切分的全部题目。按 Hindsight 归档的返回长度估算，各方法共用四个请求槽。每题作答一次，判分一次或按量规分项判分。另列的 25% 用于排期，不能解释为统计置信区间。

| 情景 | 作答与判分 token | 理想耗时 | 含 25% 余量 |
|---|---:|---:|---:|
| Mini 每组 80 题，单方法 | 15.72 M | 32 分钟 | 40 分钟 |
| Mini 每组 80 题，Hindsight、KoKoRo、No Memory | 35.48 M | 1.60 小时 | 2.00 小时 |
| Full 单记忆方法 | 206.45 M | 6.34 小时 | 7.93 小时 |
| Full 单记忆方法和 No Memory | 251.83 M | 12.69 小时 | 15.86 小时 |
| Full Hindsight、KoKoRo、No Memory | 458.29 M | 19.03 小时 | 23.79 小时 |
| Full 九个记忆方法和 No Memory | 1,903.45 M | 63.44 小时 | 79.30 小时 |

M 表示百万。No Memory 用空历史正常作答，独立计一次。其他行按同等返回长度估计，KoKoRo 实际长度仍待测。若某方法每题平均多返回 10,000 个读者输入 token，Full 将多消耗 50.32 M。全历史对照需独立算长度。推荐先做 Mini，再挑选少数方法上 Full。Mini 400 只是情景，正式题号和数量尚未冻结。

## 单记忆方法的五组明细

| 切分 | 题目 | 模型判分 | 输入与输出 | 理想四路耗时 |
|---|---:|---:|---:|---:|
| LongMemEval-S | 500 | 500 | 26.07 M | 0.64 小时 |
| LoCoMo 10 | 1,540 | 1,540 | 68.51 M | 2.02 小时 |
| PersonaMem 32K | 589 | 0 | 9.53 M | 0.37 小时 |
| BEAM 100K | 400 | 1,051 | 16.32 M | 0.90 小时 |
| LifeBench EN | 2,003 | 2,003 | 86.03 M | 2.42 小时 |
| 合计 | 5,032 | 5,094 | 206.45 M | 6.34 小时 |

- **逐题可计**。取 [AMB 固定版](https://github.com/hindsightai/agent-memory-benchmark/tree/f98e7c5a78f61a1f63fbfde71189f4d21dfcfbf2) 的五份 Hindsight 输出，对照校准时保存的 Git 对象标识。每题用相应的 build_rag_prompt 分别渲染归档与空历史，按 o200k_base 计数。BEAM 的 single-query 历史输出只提供长度参照，逐题对照公开量规，按当前 [Rubric 实现](https://github.com/hindsightai/agent-memory-benchmark/blob/f98e7c5a78f61a1f63fbfde71189f4d21dfcfbf2/src/memory_bench/dataset/beam.py) 统计。PersonaMem 程序判分。
- **按样本估算**。Reader 03 C 的 24 次请求平均额外输入为 49 token。按五组分别用已有 68 次读者、66 次裁判的成功请求估算输出、裁判输入和时长。作答输入 162,668,892、输出 587,035，判分输入 42,955,206、输出 240,965。归档记忆正文的 cl100k_base 计数 162,741,019 单列，不能重复加进总量。空历史仅替换读者输入，沿用其余估计。Mini 对各组分别乘以抽样比例。
- **时长**。单方法作答 46,952 秒加判分 44,401 秒，串行约 25.38 小时。理想时长用总秒数除以共享并发。尚未计入重试、限流、长尾及新输出结构的变化，旧版 CLI 调用时长不能保证正式 App Server 吞吐。未扣缓存，token 量不等同现金费用。
- **另计原生记忆**。五份历史归档摄入计时合计 12.21 小时，逐题检索计时合计 1.72 小时。上游硬件、分批和并发有别，不能据此承诺本机耗时。若复用现成证据回放，这两项可省，但必须标为回放。原生写入、抽取、嵌入、检索及重排的内部 token 尚未知。Mini 若仍需整段历史，建库成本不能随题数等比缩减。

## 评测边界

- 预实验 68 题作 Dev。仅在 Dev 选公开实现或复现配置，记录所有候选并冻结胜出版本。Mini 按历史和题型分层，尽量留出用户。共享历史和 Full 与已见题的重叠单列。五组题均分等权，逐题与 No Memory 配对。完整流程通过后才填正式主榜。
- 核对 2026-12-22 的 AMB 版本与 9905feb。五组作答与评分关键函数、RAG 输出字段经语法树对照一致。沿用每个基准的任务提示和[输出字段](https://github.com/hindsightai/agent-memory-benchmark/blob/f98e7c5a78f61a1f63fbfde71189f4d21dfcfbf2/src/memory_bench/modes/rag.py)，reasoning 字段限定为简短可核查依据或空字符串，只判 answer 或 choice。No Memory 单独绕过[空上下文判错分支](https://github.com/hindsightai/agent-memory-benchmark/blob/f98e7c5a78f61a1f63fbfde71189f4d21dfcfbf2/src/memory_bench/runner.py#L279-L309)。正式端到端调用尚待验收。
- 原生返回格式和方法预算单独记录，读者窗口为硬边界，超窗不静默裁剪。记录请求摘要、首试、失败和技术重试。主表比较系统表现，不能直接推断等长度下的检索优势。

## 本地复算

工作树需备好 alignment 的 AMB 代码、lineage 中的固定提交、公开数据对象、已缓存的 tokenizer，以及校准与 Reader 02、03 记录。仓库只保存代码与汇总，不含调用日志。无本地校准记录时可用网页数据核对加总，无法复原实测时长样本。

```sh
.kokoro/benchmarks/alignment/env/bin/python -B benchmarks/full_cost.py --count
.kokoro/benchmarks/alignment/env/bin/python -B benchmarks/full_cost.py
python3 -B benchmarks/board_versions.py --check
```

第一条重新渲染 5,032 对输入并核验页面。第二条使用本机已计数的 inputs.json 复算。仅在有意修订时加 --write 更新 references.js 的 fullCost 字段，保留原始输入摘要、各组归档 SHA-256、模板摘要及上游版本，然后重新验收与存档。
