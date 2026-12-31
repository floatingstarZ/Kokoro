# 数据、引擎及复核边界

## 输入

| 来源 | 本次用途 | 校验 |
| --- | --- | --- |
| [LongMemEval-S cleaned](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/main/longmemeval_s_cleaned.json) · [原项目](https://github.com/xiaowu0162/LongMemEval) | 题目、会话、日期和评分时的答案标签 | SHA-256 `d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442` |
| [LongMemOS 审计包](https://github.com/LongmemOS/longmemos-benchmarks/tree/7d0c4aa2474e70ca8c6d804bbd9e65b428905ef9) · [逐题预测](https://raw.githubusercontent.com/LongmemOS/longmemos-benchmarks/7d0c4aa2474e70ca8c6d804bbd9e65b428905ef9/public-audit-kit/longmemeval/predictions_and_judgments.sanitized.jsonl) | 只取 S 的 34 份公开预测和原判，另用本实验规则提取并重算 | SHA-256 `a025a651a7358e64f470d634eb13e113df6da937c9754c242fc14ea8bbbeb851` |
| KoKoRo Luna v0.6 的冻结回执 | 两组各 34 份历史数值答案和输入校验值，未复制私有会话 | [historical.json](../historical.json) |

LongMemOS 审计数据由 LongMemOS 按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 发布。此处列出的整数是对公开预测的提取结果，得分由本实验重新计算。原仓库代码使用 Apache-2.0。作者在 [RUN_LOCK](https://github.com/LongmemOS/longmemos-benchmarks/blob/7d0c4aa2474e70ca8c6d804bbd9e65b428905ef9/public-audit-kit/longmemeval/RUN_LOCK.sanitized.json) 记录的答题器为 `deepseek-v4-1-flash-261017`，裁判为 `gpt-4o-2024-08-06`。引擎闭源，无法重跑其内部检索或限制在本实验的展示预算。

## 本机执行的开源组件

- [AgentRecall](https://github.com/shaxzodbek-uzb/agentrecall) · `agentrecall-db==0.2.0`。调用 `Memory.add_many` 和 `Memory.search`，关闭嵌入、重要性和新近性加权。对中文做相邻双字展开，对每段文本取去重检索词。每轮从原始账本取回正文。
- [MemBukkit](https://github.com/memseekai/membukkit) · `membukkit==0.1.1`。使用 `MemorySystem.ingest_facts` 和 `search`。直接把一条话轮当成一条输入事实，`select=none`、`bucket_mode=flat`、`union=false`，不调用作者的云端蒸馏、交叉编码器或完整问答管线。日期保持在引擎外部，避免展示顺序替换相关性顺序。
- [Xenova/bge-small-en-v1.5](https://huggingface.co/Xenova/bge-small-en-v1.5/tree/ea104dacec62c0de699686887e3f920caeb4f3e3) · 量化 ONNX，最长 512 token，取首 token 并按 L2 归一化。查询有检索前缀。模型和词表按固定摘要离线加载。
- [KoKoRo 本地程序](../../../src/kokoro/memory/) · 复用同一选择器与展示器，公开实验不读用户私库，不复用个人反馈或持续会话。

组件仅作为依赖使用。仓库不分发模型权重、私有索引、第三方完整语料或长答案。下载前应核对各项目的授权。
