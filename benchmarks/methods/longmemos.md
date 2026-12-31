# LongMemOS

以确定性规则写入长期记忆，研究减少写入阶段模型调用的可能性。

## 复现记录

### 2026-12-29 · 复算

重计公开判分 S 477/500、M 462/500。S 题号一致但输入摘要不同，未确认历史完全相同。

原作核验为「仅复算」，统一评测为「未跑」。

## 缺口与下一步

待取得完整运行配置和历史。

## 来源与核验

[LongMemOS: Zero-LLM-Write Deterministic Long-Term Memory for Enterprise AI Agents](https://arxiv.org/abs/2612.04831v1)

[对应版本](https://github.com/LongmemOS/longmemos-benchmarks/tree/7d0c4aa2474e70ca8c6d804bbd9e65b428905ef9/public-audit-kit/longmemeval)

[评测记录](http://127.0.0.1:8792/Notes/LabFresh.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/fresh_method.py`
