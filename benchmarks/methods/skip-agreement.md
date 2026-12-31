# KoKoRo 条件重排

当关键词和向量都把同一条排在第一时跳过重排，考察能否减少计算。

## 复现记录

### 2026-12-29 · 候选

在候选缓存上回放。两套主面板少算 280/1080 对，LoCoMo 少找齐一问，尚未作为默认策略。

原作核验为「自研」，统一评测为「检索」。

## 缺口与下一步

补真实读者、首包时延与错误注入。

## 来源与核验

[条件重排与全量重排对照](http://127.0.0.1:8792/Notes/MemoryLab.md)

[评测记录](http://127.0.0.1:8792/Notes/MemoryLab.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/lab.py verify --run r3 --repeat r4`

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/leaderboard.py --check --extensions dec1 dec2`
