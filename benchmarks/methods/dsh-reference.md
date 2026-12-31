# DSH-Twin 原版

使用 DSH-Twin 随数据发布的词面基线，检查前五条原文能否覆盖必要短语。

## 复现记录

### 2026-12-29 · 基线

已按作者脚本重跑，36/37，MRR 0.8928。输出与公开基线逐字节一致，仅适用于这项任务。

原作核验为「已复现」，统一评测为「检索」。

## 缺口与下一步

仅限作者 37 问词面基线。

## 来源与核验

[Twin Memory Retrieval Eval (Synthetic, zh+en)](https://huggingface.co/datasets/kabuda2004/dsh-twin-memory-retrieval-eval/tree/b952de7b9c86432d9696138c7488ff2840c4b443)

[评测记录](http://127.0.0.1:8792/Notes/LabRecent.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/recent.py`
