# RAW-RAG

把原始对话切成重叠窗口，向量召回后重排，再还原命中的完整发言。

## 复现记录

### 2026-12-29 · 改编

采用 MiniLM 召回十条、BGE 重排五条。原始模型、窗口和读者条件未对齐。

原作核验为「部分」，统一评测为「改编」。

### 2026-12-29 · LoCoMo 140 题

原文附录 A.1.1 表 10 的 89.07% 和 93.70% 使用两种读者，排除对抗题后共 1540 题，每份答案判三次。未取得同条件逐题记录。

本机从作者固定提交 95639191 抽出原始切块、候选选择、重排解析与展示代码。窗口 256，重叠 32，候选上限 128，重排取 15。用本地 MiniLM 和 BGE 替代 text-embedding-3-small 与 Cohere Rerank-v3.5。99 道题所有窗口均进入重排，向量阶段的筛选能力尚未得到充分检验。

本次答对 127/140，正确率 90.71%，判分无效 0 题。平均每题 4,970.8 个记忆 tokens。仅覆盖 Mini700 的一列。

原作核验为「部分」，统一评测为「改编」。

### 2026-12-30 · 核心五项

沿用 LoCoMo 的 140 份原答，其余四套共 560 题。MiniLM 从 133,120 个历史窗口中按题召回，558 个去重查询实际重排 70,103 个候选。BGE 重排取前 15 窗，按发言边界展开。五项等权 74.27，比无记忆高 61.59 个百分点，分簇配对 95% 区间 [57.75, 65.33]。窗口大小、替代模型及裁判条件仍与论文有差异。

原作核验为「部分」，统一评测为「改编」。

## 缺口与下一步

用同一批窗口和读者对照纯向量与重排，再在长历史验证候选截断。

## 来源与核验

[Is Complex Agentic Memory Always Needed? Naive RAG Is Stronger Than We Thought](https://arxiv.org/abs/2610.30755v1)

[对应版本](https://github.com/Litmeb/RAW-RAG/tree/95639191e9547219b426710e50fe1a36235e26fc)

[评测记录](http://127.0.0.1:8792/Notes/LabMethods.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/lab.py verify --run r3 --repeat r4`

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/leaderboard.py --check --extensions dec1 dec2`

[论文附录 A.1.1](https://arxiv.org/html/2610.30755v1#A1.SS1.SSS1)

[同题结果和复现差异](http://127.0.0.1:8792/Notes/BenchmarkV1.md)

`./benchmarks/benchmark-v1 check`

[五组结果、用量和复核步骤](http://127.0.0.1:8792/Notes/Mini700Five.md)
