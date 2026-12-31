# 09　原文与代码索引

[目录](README.md) · [执行目标](../MEMORY_GOAL.md) · [实验卡](experiments.md)

2026-12-31 核对。下列条目以论文摘要、作者项目和实现文档标出可追查的机制。候选实验是本项目的设想。引用不代表已经复现，文章中的成绩也不能直接填到本地榜单。

## 1　几个最接近的工作

| 研究问题 | 已有工作做到了哪里 | 还有什么值得测 |
|---|---|---|
| 逐层读记忆 | [APDMem](https://arxiv.org/abs/2610.02472) 让控制器按需从主题、事实、发言证据深入原文 | 在同一层内，根据 Main 当前可见的原文范围只补缺口，能否减少整条轨迹用量。见 E01–E03 |
| 文件系统能否承担记忆 | [Filesystem-Based Memory](https://arxiv.org/abs/2607.26637) 研究文件组织和演化。[Is Grep All You Need?](https://arxiv.org/abs/2605.15184) 把搜索放回 Agent 和工具设计中考察 | 保持文件和 Main 不变，分别换索引、目录提示和展开操作。与轻量字面搜索比较 |
| 简单方案能有多强 | [Is Complex Agentic Memory Always Needed?](https://arxiv.org/abs/2610.30755) 研究对原文进行稠密召回与重排的 Raw-RAG | 用相同回包和模型比较固定检索与主动检索，分开看一次取齐和逐次取证的收益 |
| 记忆结构能否由外层改变 | [ALMA](https://arxiv.org/abs/2602.07755) 用可执行代码表示记忆设计。[MemEvolve](https://arxiv.org/abs/2512.18746) 将记忆架构纳入演化范围 | 在同一组历史上比较预建、按需构建和更正后的增量维护，算清不同复用率的成本。见 E04 |
| 谁决定何时查 | [Memory as a Controlled Process](https://arxiv.org/abs/2607.13591) 研究自适应管理。[Remember When It Matters](https://arxiv.org/abs/2607.08716) 从长轨迹中的主动提醒切入 | 让 Main 自选、程序自动取证、显式提示缺口分别运行。测不该查时的额外动作。见 E05–E06 |
| 谁改进系统 | [Meta-Harness](https://arxiv.org/abs/2603.28052) 的外层 Agent 可查旧候选源码、成绩和轨迹并改程序 | 约束开发投入后，改整个系统比只改 Skill 好多少。局部做法能否迁移到此前未用来学它的场景。见 E07–E10 |

仅凭“文件系统 + 搜索”“分层读取”或“由 Agent 改代码”不足以主张首创。值得验证的增量是**同一条经验能否在少量反馈后被复用，且无关请求几乎不付成本**。专用方案有效、自动选择有效、合并后仍有效需要分别举证。

## 2　Research Agent 可以借鉴什么

- [GEPA](https://arxiv.org/abs/2507.19457) 从执行轨迹反思失败，保留互补候选。[MO-GEPA](https://arxiv.org/abs/2612.41428) 明确考虑质量与成本。这里直接由 Research Agent 择取有用的做法，不要求运行这些算法。
- [SkillOpt](https://arxiv.org/abs/2605.23904) 把修改约束到有限的增删替换，记录未接受的改动。可借鉴编辑方式。项目 Val50 仍只按原检查点开放。
- [Live-Evo](https://arxiv.org/abs/2602.02369) 讨论持续反馈下的记忆演化。[Waiting for Gödel](https://arxiv.org/abs/2612.06167) 提醒研究者单独检验改进能力是否提高。[PAST-Bench](https://arxiv.org/abs/2608.04003) 提供个人助手跨会话学习的评测切入点。固定小题集的提升只支持相应任务结论。

## 3　反馈为什么需要反例

| 原文入口 | 最小复核问题 |
|---|---|
| [What Is This Memory Useful For?](https://arxiv.org/abs/2611.03930) | 同一条记忆对两种不同问题的边际作用是否相反 |
| [STALE](https://arxiv.org/abs/2605.06527) | 得知更正后，旧值在什么时间范围还有效 |
| [Stale, Misattributed, or Late](https://arxiv.org/abs/2610.10265) | 在交给 Main 前，事实是否已经过时、认错对象或送达太晚 |
| [MERIT](https://arxiv.org/abs/2609.05441) | 记忆改变了哪一步行动，改变后是否更省、是否完成任务 |
| [Lost in the Middle](https://arxiv.org/abs/2307.03172) | 保持证据集合不动，只调顺序，答案是否变化 |

## 4　可用实现与本地对应物

- [Hindsight 论文](https://arxiv.org/abs/2512.12818) · [仓库](https://github.com/hindsightai/hindsight) · [本地原生预登记](../../../benchmarks/HINDSIGHT_NATIVE900_PLAN.md)。区分写入、检索和综合推断。只读上游已导出的文本不能模拟第二次自选查询。
- [Mem0 论文](https://arxiv.org/abs/2504.19413) · [仓库](https://github.com/mem0ai/mem0) · [本地适配](../../../benchmarks/methods/mem0-local.md)。核实抽取、更新、向量与搜索配置，以及同一快照实际摊销了几次。论文、托管产品和本地 OSS 成绩要分开。
- [MemGPT](https://arxiv.org/abs/2310.08560) 提供分层上下文管理视角。[A-MEM](https://arxiv.org/abs/2502.12110) 可参考笔记链接与更新。初次复核时要能从派生结果追溯到原文。
- [QMD](https://github.com/tobi/qmd)、[SQLite FTS5](https://www.sqlite.org/fts5.html) 和 [Faiss 索引](https://github.com/facebookresearch/faiss/wiki/Faiss-indexes) 分别可作本地文件检索、倒排和向量搜索参考。算法与索引开销见[检索章](retrieval.md)。
- 本库已有 [W2](../../../benchmarks/filesearch/wide2.py)、[分步搜索](../../../benchmarks/filesearch/matched.py)、[专用策略](../../../benchmarks/filesearch/special.py)、[只读工具原型](../../../benchmarks/filesearch/next/address_session.py)、[V7/V10 复现说明](../../../benchmarks/mini200/SEEDS.md)与[历史结果](../../../benchmarks/results/README.md)。运行前先确认历史边界、版本和预算。

## 5　基准出处

[LongMemEval](https://arxiv.org/abs/2410.10813) · [LoCoMo](https://arxiv.org/abs/2402.17753) · [PersonaMem](https://github.com/bowen-upenn/PersonaMem) · [BEAM](https://arxiv.org/abs/2510.27246) · [LifeBench](https://arxiv.org/abs/2603.03781) · [MEME 数据版本](https://huggingface.co/datasets/meme-benchmark/MEME/tree/7d02962893e7274cd76405b537516ecb824dfc9f) · [MemoryAgentBench 数据版本](https://huggingface.co/datasets/ai-hyz/MemoryAgentBench/tree/7ea066982b140a19337e17e60d45d4076e042faf)

题目范围和实现以本库的[数据 URL 与摘要](../../../benchmarks/results/datasets.json)、[抽样清单](../../../benchmarks/mini200/lock.json)、[AMB 适配说明](../../../benchmarks/CODEX_AMB.md)与[独立验收口径](../MEMORY_GOAL.md)为准。上游更新时记录新版本、受影响的任务与复核日期，保留旧分数的原始依赖。
