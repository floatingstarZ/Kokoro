# 公开目标和可比边界

2026-12-31 北京时间复核。记录可追溯的高分和最接近路线，不从不同实验的最大数字拼一个通用 SOTA。按证据类型分别处理。

| 来源 | 核查到的数字或设计 | 能比较到哪一步 |
|---|---|---|
| [AMB](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs) 与 [Hindsight 官网](https://benchmarks.hindsight.ai/benchmarks) | 公开非 oracle 同题逐项输出。问答模型为 Gemini 3.1 Pro Preview，裁判为 Gemini 2.5 Flash-Lite。官网部分其他系统行来自各自独立报告 | 在本机重算全量与 Y 同题原分。再从 Z 中只投影符合要求的检索文本。不同 Reader 及上游证据版本的差异仍在 |
| [MemoryHub](https://memoryhub.ai/benchmark/) | LongMemEval 500 题，报告 v1.30.0 单跑 480/500 即 96.0%，多次投票 96.6%。采用结构化事实、时间线和事件账本 | 产品方自报，未在本机跑服务。单跑与 maj@5 分开。不能据此断言跨套领先 |
| [Synap 的评测仓库](https://github.com/maximem-ai/memory_and_context_eval_harness) 与 [实验说明](https://www.maximem.ai/blog/synap-number-one-longmemeval) | LongMemEval-S 清洗版 478/500，95.6%。仓库给出 Gemini 3.8 Flash，实验说明写 GPT-4o 裁判。另列检索 Recall@20 | 这是公开工具与产品方测量。问答准确率不能替换成来源召回率 |
| [LongMemOS 摘要](https://arxiv.org/abs/2612.04831) | 写入时不用 LLM，确定性文件存储及索引。LongMemEval-S 477/500，95.40%。还有不同长度的 PersonaMem 和 BEAM | 保留原始历史、确定性入库已有先例。本研究的 W2 不能单凭低写入成本声称新颖 |
| [SelfMem 表 1，第 7 页](https://arxiv.org/pdf/2607.03726#page=7) | BEAM 100K 的通过率为 59.00%，平均分为 0.504。GPT-5.4-nano 作答，GPT-5.4-mini 判分 | 本地采用细则平均。阈值通过率与逐题细则均分不能直接作差 |
| [Do Conversational Agents Need Explicit Memory?](https://arxiv.org/abs/2610.24671) | 专门控制原始历史检索、显式记忆与运行时上下文预算。收益和问题类型、预算相关 | 支持保留强原文搜索对照、分离来源覆盖和 Reader 使用。是对“文件检索就够了”和“结构化必胜”的共同压力测试 |

## 还差什么

真正的对比需要同批可见历史、历史截止、任务输入、访问预算、检索动作、模型、解码配置、评审及拒答规则。只复用一份发布的检索证据，可以隔离 Reader 改动，无法验证服务保留历史的边界、构建成本、延迟或它会不会响应当前 Agent 的追问。新证据按版本号、题目键、代码与数据摘要追加，不覆盖这些历史记录。
