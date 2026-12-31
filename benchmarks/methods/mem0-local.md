# Mem0 · Local

用生成模型抽取对话事实，在本机按用户隔离并检索。旧面板另保留不抽取的组件对照。

## 复现记录

### 2026-12-29 · 组件

使用 mem0ai 2.2.1 和 Qdrant，关闭抽取与关键词扩展。未复现托管平台的事实更新和回答链路。

原作核验为「部分」，统一评测为「组件」。

### 2026-12-29 · LoCoMo 140 题

先核 [Mem0 公开评测](https://github.com/mem0ai/memory-benchmarks/tree/4b61c5d31b9c668a12b4f5e78064248a02c82d2b)。1540 题的托管版记录在 top 200 与 top 50 下分别复算为 1410 与 1273，均低于同版 README 所列 1425 与 1414。这些数字仅用于查验来源。

本机使用 mem0ai 2.2.1 的 add(infer=True) 与 search(top_k=200)。把 5882 条发言按观测时间合为 272 批写入，显式提供双方姓名，Codex 负责抽取，MiniLM 向量写入 Qdrant。按时间展示召回文本，再用 Mini700 统一读者和裁判。不含可选 BM25、实体通路与平台更新策略。

本次答对 123/140，正确率 87.86%，判分无效 0 题。平均每题 7,135.1 个记忆 tokens。仅覆盖 Mini700 的一列。

原作核验为「部分」，统一评测为「改编」。

### 2026-12-30 · 核心五项

沿用 LoCoMo 的 140 份原答，其余四套共 560 题。每日分组或按输入顺序构建的 207 段历史合计写入 6,566 批，形成 92,571 条事实，写入耗费约 98.60 M tokens。长批次按原文顺序分割。未启用 spaCy 和 fastembed 相关检索。五项等权 76.29，比无记忆高 63.61 个百分点，分簇配对 95% 区间 [60.04, 67.19]。本机适配结果不能代表托管版。

原作核验为「部分」，统一评测为「改编」。

## 缺口与下一步

原论文、托管平台与本地 SDK 版本不同。下一步固定读者，单独测逐轮和会话合批的损失。

## 来源与核验

[Mem0: Building Production-Ready AI Agents with Scalable Long-Term Memory](https://arxiv.org/abs/2504.19413v1)

[对应版本](https://pypi.org/project/mem0ai/2.2.1/)

[评测记录](http://127.0.0.1:8792/Notes/LabMethods.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/lab.py verify --run r3 --repeat r4`

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/leaderboard.py --check --extensions dec1 dec2`

[公开凭据复核脚本](../verify_methods.py)

[同题结果和复现差异](http://127.0.0.1:8792/Notes/BenchmarkV1.md)

`./benchmarks/benchmark-v1 check`

[五组结果、用量和复核步骤](http://127.0.0.1:8792/Notes/Mini700Five.md)
