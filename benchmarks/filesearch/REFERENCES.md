# 公开成绩的复核范围

2026-12-30 补查。正式设计以 [FINAL.md](FINAL.md) 为准，原有近邻定位见 [RELATED.md](RELATED.md)。这一轮在方案冻结后补外部证据，未使用外部成绩调整实验、重新采样或更换候选。

## 五套 AMB

[官方汇总](https://benchmarks.hindsight.ai/benchmarks) 有两类记录，包含 AMB 的实验和各系统自己的报告。我们只把固定到 [9905feb 的 Hindsight 结果文件](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs) 当成可匹配题目的外部记录。用 [public.py](public.py) 逐项核 SHA、题目 ID、原问题和模型，再按原题抽取评分。核过的是已公开的判断，没有调用 Gemini 或重建服务。

|套件|全集数|原输出全集|与 Mini900 同题|与留出同题|与追加同题|
|---|---:|---:|---:|---:|---:|
|LongMemEval-S|500|94.60|92.86|94.64|97.50|
|LoCoMo|1,540|92.01|89.29|88.18|90.00|
|PersonaMem 32K|589|86.59|89.29|90.99|85.00|
|BEAM 100K|400|73.37|72.71|73.95|75.56|
|LifeBench EN|2,003|71.54|70.71|70.00|67.50|
|五套等权|5,032|83.62|82.97|83.55|83.11|

五套等权是本项目计算，分母分别为 5,032、700、551、200。Gemini 3.1 Pro Preview 作答，使用模型判断的题由 Gemini 2.5 Flash-Lite 评分。Mini900 的旧 Hindsight 回放使用归档记忆再接 Codex。原生重建是第三种条件，使用同一组历史重新写入、检索、作答和判分。三个结果不得混称。

[ContextStream 2026-10-27 报告](https://www.contextstream.io/benchmarks) 的 LongMemEval-S 用 Claude Opus 5.5、GPT-4o 裁判，500 题命中 484，其中选型外的 249 问命中 239。LoCoMo 为 1,474/1,540。它没有与此处同一份独立留出卷。另见 [MemoryHub](https://memoryhub.ai/benchmark/)，其 LongMemEval 96.6 为每题五答投票，单次为 96.0。都不当作单次 Codex 的同条件结果。

## MEME

[Trinity 的 2026-11-10 记录](https://usetrinity.ai/blog/trinity-on-meme) 与本项目同属 GPT-6-Luna，作者说明为 extra-high 档和 GPT-4o 裁判。100 个 32K 干扰情境中计 694 道后测，前测 394 道参与门控。作者报六任务等权 81.1，逐题汇总是 554/694 即 79.8。这里只按公开汇总核算，无法由一次题量反推其数据提交号。本机 [v1.1](../expansion/meme/README.md) 有 684 道后测，Mini900 只取 84 道，另有 60 道前测。门控任务的通过需要同一问题变化前后都命中。

### 可复验的评分差异

来源为 [GRIFFai 的公开实验页](https://www.griffhq.com/benchmarks)、[清单](https://www.griffhq.com/meme-evidence-manifest.json) 和 [证据包](https://www.griffhq.com/meme-evidence-pack.zip)，2026-08-17 生成。仅在本机读取，引用以下聚合分析。外部材料只作复核，不进入搜索库或 Codex 上下文，也不执行包内程序。

核对所有 23 个成员的字节和哈希，另验证压缩包自带的清单与官网相同。六组共 7,048 条独立哈希的记录，60 个阶段与任务组合的原始统计逐个与元数据一致。以下两个均分均是本地从其记录计算。第一列均分对后测的原始 pass 按任务取均值。第二列仍用其原判断，对 Abs、Del、Cas 以同一情境、任务和原问题精确匹配前测，要求变化前也通过。没有替换裁判或弥补缺答。

|公开运行 ID|可见后测|报错情境|后对前错|后测均分|附加前测条件|
|---|---:|---:|---:|---:|---:|
|armA_native_filler32k|688|1|30|26.72|22.83|
|armA_native_full|694|0|13|42.72|41.24|
|armB_governed_full|694|0|19|66.52|64.28|
|armB_v4_nofiller|636|11|7|58.74|57.76|
|armB_v5_nofiller|694|0|7|51.83|50.92|
|armB_v6_nofiller|694|0|11|66.54|65.21|

五组使用没有填充的历史。唯一 filler32k 记录的原始数据摘要与本地 v1.0 相同，涉及一个报错情境。各组用 GPT-4.1-mini 作答、GPT-4o 判分。表中 armB_governed_full 有 19 道后测命中了答案但同题前测未通过，按未舍入的比率计算，附加门控会使六任务等权均分降低 2.23 分。它说明汇总口径的重要性，不能证明任一项目复现了另一方的结果。

将上述网页的原始 ZIP 和清单按原文件名放在工作记录的 `public/griff/`，在本目录运行 `./run external_meme.py`。脚本先检查两份输入的固定摘要。逐条记录和原始材料只留本机，输出的聚合核查位于 `OUT/analysis/external-meme-griff.json`。页面引用的外部报告不计入本项目获胜题数。

## MemoryAgentBench

[LongMemOS 表 4，第 6 页](https://arxiv.org/pdf/2612.04831#page=6) 同一批 2,071 题按逐题均值为 75.9210，切为论文子任务分组与 ReDial@10 后为 64.7529，改 ReDial@5 为 63.6383。最后一项最接近本地的汇总方式。仍有实现、题单、模型、裁判和多轮设置差异。[本地计分程序](grade.py) 先合并同一来源，测试时学习能力将五类 ICL 来源的平均和 ReDial 各占一半，再对四能力等权。Mini900 每个来源仅四问，公开结果只作参照，不作胜负声明。
