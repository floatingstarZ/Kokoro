# MemOS

在 MemOS 的文本记忆重排环节，以问题与记录的余弦相似度决定次序。

## 复现记录

### 2026-12-29 · 组件

仅跑余弦计算，未对齐树层级加权、调度与原论文的端到端配置。

原作核验为「部分」，统一评测为「组件」。

## 缺口与下一步

恢复原作写入和检索管线、读者与裁判。

## 来源与核验

[MemOS: A Memory OS for AI System](https://arxiv.org/abs/2507.03724v4)

[对应版本](https://github.com/MemTensor/MemOS/tree/6c63b6eb8c0345c3075d00014899736b527d9073)

[评测记录](http://127.0.0.1:8792/Notes/LabMethods.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/lab.py verify --run r3 --repeat r4`

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/leaderboard.py --check --extensions dec1 dec2`
