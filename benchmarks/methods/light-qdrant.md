# LightMem

通过向量相近程度搜索已存条目，单独测量 LightMem 的检索环节。

## 复现记录

### 2026-12-29 · 组件

只使用本地 Qdrant 查询，未复现分段、压缩和离线更新。

原作核验为「部分」，统一评测为「组件」。

## 缺口与下一步

恢复原作写入和检索管线、读者与裁判。

## 来源与核验

[LightMem: Lightweight and Efficient Memory-Augmented Generation](https://arxiv.org/abs/2510.18866v4)

[对应版本](https://github.com/zjunlp/LightMem/tree/80211869f55e9c2276a7e7f564356d6cb03b7d8c)

[评测记录](http://127.0.0.1:8792/Notes/LabMethods.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/lab.py verify --run r3 --repeat r4`

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/leaderboard.py --check --extensions dec1 dec2`
