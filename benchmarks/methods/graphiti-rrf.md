# Zep · Graphiti

按各条证据在不同候选列表里的名次融合结果，考察两路召回能否互补。

## 复现记录

### 2026-12-29 · 组件

调用 Graphiti 的 RRF 函数。图谱构建、关系失效和事件检索未运行。

原作核验为「部分」，统一评测为「组件」。

## 缺口与下一步

恢复原作写入和检索管线、读者与裁判。

## 来源与核验

[Zep: A Temporal Knowledge Graph Architecture for Agent Memory](https://arxiv.org/abs/2501.13956v1)

[对应版本](https://github.com/getzep/graphiti/tree/dddb835bc26cfe84eec5d9e83816bf904bf06f68)

[评测记录](http://127.0.0.1:8792/Notes/LabMethods.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/lab.py verify --run r3 --repeat r4`

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/leaderboard.py --check --extensions dec1 dec2`
