# GrepMem · 单次

把历史当作可搜索的文本，按需查找关键词出现的位置。

## 复现记录

### 2026-12-29 · 改编

调用作者 grep_history，选择两个低频候选词，仅一次查询。S 有 47/48 问没有返回五个不同来源，未运行原多轮策略。

原作核验为「部分」，统一评测为「改编」。

## 缺口与下一步

补原作代理和多步搜索。

## 来源与核验

[Forget Freely, Grep Later: Lossless, Index-Free Memory for Long-Horizon LLM Agents](https://arxiv.org/abs/2611.25123v1)

[对应版本](https://github.com/limenlp/GrepMem/blob/b7e3744c2f7489feac4060b379be6936960dc7bd/agents/common.py#L187-L267)

[评测记录](http://127.0.0.1:8792/Notes/LabFresh.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/fresh_method.py`
