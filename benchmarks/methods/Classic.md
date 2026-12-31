# KoKoRo Classic

用 KoKoRo 经典联想检索历史原文，作为现有行为的参照。

## 复现记录

### 2026-12-29 · 自研

SQLite 临时库逐题重建。只核对原文检索，未跑线上服务。

原作核验为「自研」，统一评测为「检索」。

## 缺口与下一步

补真实读者、首包时延与错误注入。

## 来源与核验

[Workspace 与 Classic 词法检索对照](http://127.0.0.1:8792/Notes/LabLeader.md)

[评测记录](http://127.0.0.1:8792/Notes/MemoryLab.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/verify_mini.py .kokoro/benchmarks/mini-v1/runs/c0fcdcde3f441c1436050e500ca2273701c349541827df06925c33c271f76941`

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/recent.py`
