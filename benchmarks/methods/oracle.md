# Oracle

借助额外真值信息识别应淘汰的内容，作为诊断参照。

## 复现记录

### 2026-12-29 · 控制

使用普通策略不可见的信息，不能部署，也不参与排名。

原作核验为「开发集」，统一评测为「合成策略」。

## 缺口与下一步

仅合成 dev，补误删与其他粒度。

## 来源与核验

[AgentForgetBench: A Benchmark for Deletion Granularity in Agent Memory](https://arxiv.org/abs/2612.33038)

[对应版本](https://github.com/QCLyu/agentforgetbench/tree/64f01cf9f5921cfd3195295f8f3d29c38735d9e9)

[评测记录](http://127.0.0.1:8792/Notes/LabLifecycle.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/forget_dev.py`
