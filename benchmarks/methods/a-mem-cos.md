# A-MEM

A-MEM 将记忆组织成可相互关联的笔记。本地对照只比较向量的余弦相似度。

## 复现记录

### 2026-12-29 · 组件

核对原仓库 SimpleEmbeddingRetriever.search。未生成笔记、建立链接或演化旧记录。

原作核验为「部分」，统一评测为「组件」。

## 缺口与下一步

恢复原作写入和检索管线、读者与裁判。

## 来源与核验

[A-MEM: Agentic Memory for LLM Agents](https://arxiv.org/abs/2502.12110v11)

[对应版本](https://github.com/WujiangXu/A-mem/tree/f9a173dec325d84fcc97e7828775c7b241c33466)

[评测记录](http://127.0.0.1:8792/Notes/LabMethods.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/lab.py verify --run r3 --repeat r4`

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/leaderboard.py --check --extensions dec1 dec2`
