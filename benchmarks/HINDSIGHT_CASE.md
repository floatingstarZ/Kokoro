# Hindsight 的一条记忆如何参与回答

2026-12-30 · [方法介绍中的实测案例](http://127.0.0.1:8792/leaderboard/?view=method-guide&atlas=cases&case=4dfccbf8&arm=hindsight)

用 [AMB 固定版本](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/data/longmemeval/s) 的 LongMemEval-S 公开题 4dfccbf8 做单题诊断。选择它是因为有两个涉及 Rachel 的不同场景，还需要解析相对时间。选择时已经看过题目，不能用来估算方法的准确率。主榜 Hindsight 回放继续保留原结果。本页原生运行无权替代主榜配置。

## 证据链

1. 只取该用户的 43 个会话，按时间排好，保留 455 条发言。问句与提问日只在 Recall 阶段提供。Hindsight API Slim 1.4.1 使用独立 PostgreSQL 实例和本地 socket，6 批 Retain 耗时约 176 秒。43 次 GPT-6-Luna low 抽取记录了 253,122 输入和 13,827 输出 tokens。库中 43 份文档、36 个块、108 条 world、13 条 experience、303 个实体、525 组实体关联和 2,081 条有向边。BGE-M3 ONNX 输出 1,024 维。F 编号由本次表快照排序生成，跨运行请按原文与来源对应。
2. 提问日为 2023-04-01。MID、4,096 tokens、enable_trace。四路依次命中 118、12、84、71 条。逐类型的 rank 和合并类型后的 source_ranks 分别保存，后者用于 RRF。按原生结果保留所有通道候选与精排分量。全链路 Recall 约 1.122 秒，其中并行检索 34 ms，BGE-reranker-v2-m3 ONNX 精排 1.032 秒。阶段时长会嵌套。
3. 16 条事实全部进入 Reader，事实预算计数 811 tokens，AMB 格式化后 1,496 tokens。无原文附件。Reader 和 Judge 分别使用 Mini700 的模型与提示模板，Reader 产出后才给 Judge 标准答案。回答正确描述了活动，未确认具体星期三。单一 1/1 无法证明时间推理可靠。
4. Reflect 另行调用，未指定提问日，其工具记录与答案独立展示。归纳发生在问答结束后的离线库副本中，首轮处理 100 条后查到 146 条 Observation，第二轮后共有 178 条，121 条来源都有覆盖。用 consolidated_at、consolidation_failed_at 和 source_memory_ids 核对。1.4.1 的 MemoryEngine.run_consolidation 返回计数字段均为 0，无法用于估算实际写入量。此题 Recall 时没有 Observation。

## 图路为什么没有 F112

本次检索实际使用的图扩展规则可查安装包 hindsight_api/engine 下的 memories/pg/recall.py、memories/pg/link_expansion.py 与 db/ops_postgresql.py。语义和图的默认阈值均为 0.3，每类最多取 20 个语义起点，实体和语义扩展排除起点本身。库大小小于每实体 200 的上限与本次 300 的预算。F010 与 F112 都是起点。

导出器用 unit_entities 的实体 ID 和 memory_links 双向语义邻居复算每个候选。实体分为 tanh(0.5 × 不同共享实体数)，语义分取最强连接，因果边数为零。84 个候选的集合与各自分数全部吻合。F113 共享 Joe、Taylor GS Mini 和 user，最强语义邻居是 F119。计算结果给出了支持分数的关联，无法还原逐跳调用顺序。memory_engine.py 中 trace.entry_points 取语义前十，trace.visits 在综合打分后写入，不能当作逐跳记录。

## 本机复验

原始数据留在忽略目录 .kokoro/benchmarks/hs-case/。source、write、tables、recall、reflect、merged、merged-final 以及 context、reader、judge 分别封存。Reader 与 Judge 的原始请求和响应在 raw 下，逐份核对哈希。页面只嵌入这道公开题的展示字段和校验值，不含私有记忆、凭据、数据库或运行路径。

在已准备好的研究副本根目录离线运行下列命令。第二条逐条检验来源、名次、RRF、图扩展、重排交付、提示词和回执，并比对网页内嵌数据。加 --write 可从本次封存记录重建展示数据。

```sh
.kokoro/benchmarks/alignment/env/bin/python -B benchmarks/hindsight_case_qa.py
python3 -B benchmarks/hindsight_case_export.py
node benchmarks/check_leaderboard.cjs http://127.0.0.1:8792/leaderboard/
```

以下为原运行顺序，在有固定 AMB 缓存、Mini700 题单和本机模型的干净独立研究副本执行。带 --run 的步骤会调用模型。原库已封存，避免在原目录重做。重新运行的事实 ID、内容和排名可能变化，导出器会拒绝与本页叙述不一致的新结果。

```sh
.kokoro/hindsight/env/bin/python -I -B benchmarks/hindsight_case.py --run
.kokoro/hindsight/env/bin/python -I -B benchmarks/hindsight_case_bank.py
.kokoro/benchmarks/alignment/env/bin/python -B benchmarks/hindsight_case_qa.py --run
.kokoro/hindsight/env/bin/python -I -B benchmarks/hindsight_case_merge.py --run
```

## 榜单版本复核

原 Codex 与 matrix 检索收据记录了旧版 long_memory.py 和 retrieval.py 的内容哈希。日常应用切换 Hindsight 后，直接读取当前工作树会出现 retrieval source drift。board_versions.py 仅对这两组历史复核在临时目录取出 f23c28d08fa44b1c5822545957dc0be8929e0acd 的这两份文件，仍由原评分脚本逐项核对哈希。其余检查使用当前工作树。发布前须保留该 Git 对象和本机封存数据。历史检查不会重新建库或运行模型。

验证已保存的页面可用 `python3 -B benchmarks/board_versions.py --check`。页面数据跟随版本封存，浏览时不需要实际运行 Hindsight。

## 同题架构图与其他方法（v027）

[实测案例](http://127.0.0.1:8792/leaderboard/?view=method-guide&atlas=cases) 的第一行选题，第二行切换方法。图按本题执行顺序标明程序、向量模型、重排模型、Codex 和裁判的分工。原生 Hindsight 的图只画进入本次 Reader 的路径。回放图从收到上游文本开始，无法从文本推断原始检索排名。

LongMemEval-S 三道题各有 No Memory、KoKoRo 首包、Hindsight 回放与 Dense15 的判分记录。Rachel 题另有原生诊断。LoCoMo 的 [Oliver 题](http://127.0.0.1:8792/leaderboard/?view=method-guide&atlas=cases&case=conv-26_q125&arm=mem0) 增加 Mem0 和 RAW-RAG。共 18 条存档作答与 1 条原生实测。Dense15 是独立消融，页面没有更改主榜。未核验的方法或题目不填入推测结果。

- KoKoRo 按历史行号对应 A、B、C，显示原文长度、交付正文长度和程序分数。长度按字符统计，不含前置时间和角色。
- Mem0 从 19 份 stored.json 读取 137 条模型提取的事实，按会话和写入次序给出页面编号。以相同事实文本对应 search.json 的 12 条结果和实际 Reader 输入行。编号 M080 对应向量第 1、按日期交付第 5 的事实。不能据此推断其他会话库的顺序。
- RAW-RAG 和 Dense15 在 Oliver 题上核对了相同的 88 个窗口、原文范围、向量名次及余弦分。显示的行号从 1 开始、含首尾，窗口 ID 保留原编号。两者都用了排在第一的 53 号窗口，此题不能证明重排对整体成绩的影响。
- 可通过 `python3 -B benchmarks/reader_cases.py` 离线校验。脚本读取本机 mini700、hsops 和 ablation700 下已封存的结果，检查作答、判分、输入、摘录及排名。加 `--write` 仅更新 references.js 的 readerCases 字段。原生 Rachel 案例继续由 hindsight_case_export.py 单独校验。
