# 公开参照与可证伪点

核对时间 2026-12-30。只用可定位的论文或官方项目。这里的外部数字均由作者报告；复算已有输出时另列版本、题目覆盖及指标，不能当作自己复现了作者的服务器。

|参照|定位|值得比较的机制与边界|
|---|---|---|
|Hindsight AMB|[官方合集](https://benchmarks.hindsight.ai/benchmarks) 及 [公开运行归档](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs)|官网显示 LongMemEval-S 94.6、LoCoMo 92.0、PersonaMem 32K 86.6、BEAM 100K 73.4、LifeBench EN 71.5。用 public.py 从归档按题号过滤重算。原 Reader 为 Gemini 3.1 Pro Preview，Judge 为 Gemini 2.5 Flash-Lite，选择题例外。原始归档、用原检索文本另接 Codex、原生重建各算一行。|
|LongMemOS|[论文摘要](https://arxiv.org/abs/2612.04831)，2026-12|已有确定性、无 LLM 写入和证据保留路线。报 LongMemEval-S 477/500、LoCoMo Cat 1–4 92.86。MAB 上的 75.92 是微平均，论文分组且 R@5 为 63.64。其 PersonaMem-v2 和长 BEAM 切分与本项目不同。|
|MEME|[原论文表 2 与 4](https://arxiv.org/pdf/2605.12477#page=6)，[v1.1 数据](https://huggingface.co/datasets/meme-benchmark/MEME)|作者 MD-flat 默认六任务均值 42%，更强内部模型的小样本约 55%。不能把后一项视作全集标杆。必须诊断前测会、后测失效及前测不会、后测猜对，分别看条件后继值、缺失与移除。|
|MemoryAgentBench|[v4 表 3](https://arxiv.org/pdf/2507.05257v4#page=8) 及 [作者评分仓库](https://github.com/HUST-AI-HYZ/MemoryAgentBench/tree/477003a471ba343a0ca54058c5dff2545656aae0)|论文中 GPT-5-mini 400K 的分项合计 60.6。小样 R@5、精确匹配、摘要裁判的尺度不同，按四能力先分组；扩展问答仅每源四问，不能称为同题同口径公开排名。|
|直接搜文件|[Is Grep All You Need?](https://arxiv.org/abs/2605.15184)，实验 1、2|已有 Codex、grep 对比向量、返回内文或先给路径的研究。文件和工具搜索本身不足以主张创新。这里额外考察能否由代理控制二次回读、保留原文地址及其全链成本。|
|证据选择与规则执行|[Reliable Post-Retrieval Assembly](https://arxiv.org/abs/2606.01435) 摘要、[SPECTRA](https://arxiv.org/abs/2612.44151) 摘要|按显式序号解决冲突、用指针编译证据都有先例。这里待验证的组合是条件链接、可见前缀、按需回读与统一代理协议。即使成功也只是这一实现和小样本的实证。|

基准版本与事实边界另见 [Mini900 采样](../expansion/MINI900.md)、[MEME 对齐](../expansion/meme/README.md) 和 [MAB 对齐](../expansion/mab/README.md)。重复裁判、同题跨模型回放或改模板不增加独立样本数。

## 追加核对 · 检索式文件组织的近邻

- [SoMem 原文摘要](https://arxiv.org/abs/2611.11929) 和 [表 2–4，第 5 至 7 页](https://arxiv.org/pdf/2611.11929#page=5)。作者已有以关联文档组织记忆，Agent 按需搜索、从文档链接回读证据的做法。GPT-6 Luna 同时作写入与回答模型，在不启用回答推理档位、GPT-4o-mini 评分时，全文三组是 LongMemEval-S 76.50、LoCoMo 88.96 和 BEAM 100K 54.02（细则均分，另有 61.50 通过率）。换 DeepSeek V4 Flash 后前两项为 90.20 和 92.73。这里无模型的文件写入、查询侧按需回读和各步留痕可以作为实现差异，单凭文档链接或 Agent 主动搜索不足以声称新颖性。我们的推理档位、判分模型、抽样和成本均不同。
- [ContextStream 一手实验页](https://www.contextstream.io/benchmarks)，页面标记 2026-10-27。作者报告 484/500 的 LongMemEval-S（96.80），用于选型的一半与留出的一半分别为 245/251、239/249。Reader 为 Claude Opus 5.5，Judge 为 GPT-4o。另有 LoCoMo 1,474/1,540（95.7）。这是厂商自报的外部参照。将整组和留出分别写出，并避免把调整过的问题当成独立确认，是本项目对应的实验约束。
