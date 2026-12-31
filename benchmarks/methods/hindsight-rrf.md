# Hindsight

融合多路候选的倒数排名，让同时出现在不同检索结果中的证据获得更高分。

## 复现记录

### 2026-12-29 · 组件

只保留语义与 BM25 两路。未运行事实提取、图检索、时序通道或交叉编码重排。

原作核验为「部分」，统一评测为「组件」。

## 缺口与下一步

恢复原作写入和检索管线、读者与裁判。

## 来源与核验

[Hindsight is 20/20: Building Agent Memory that Retains, Recalls, and Reflects](https://arxiv.org/abs/2512.12818v1)

[对应版本](https://github.com/vectorize-io/hindsight/tree/f96517530ee95852d5a47dcee320c6f61d1c493a)

[评测记录](http://127.0.0.1:8792/Notes/LabMethods.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/lab.py verify --run r3 --repeat r4`

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/leaderboard.py --check --extensions dec1 dec2`
