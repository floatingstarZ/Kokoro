# Last Write Wins

同一项事实发生更新时，以最后写入的值为准。

## 复现记录

### 2026-12-29 · 基线

在三个合成世界中运行。晚写入与事实真正生效的时间可能不同。

原作核验为「开发集」，统一评测为「合成策略」。

## 缺口与下一步

仅合成 dev，补误删与其他粒度。

## 来源与核验

[AgentForgetBench: A Benchmark for Deletion Granularity in Agent Memory](https://arxiv.org/abs/2612.33038)

[对应版本](https://github.com/QCLyu/agentforgetbench/tree/64f01cf9f5921cfd3195295f8f3d29c38735d9e9)

[评测记录](http://127.0.0.1:8792/Notes/LabLifecycle.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/forget_dev.py`
