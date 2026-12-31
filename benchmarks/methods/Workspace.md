# KoKoRo Workspace

按问题里的关键词找回工作区原文，观察词面检索能否直接找到关键证据。

## 复现记录

### 2026-12-29 · 自研

本地 AgentRecall 词法路径关闭嵌入。固定历史离线回放，未接实时写入或 Luna 复核。

原作核验为「自研」，统一评测为「检索」。

## 缺口与下一步

补真实读者、首包时延与错误注入。

## 来源与核验

[Workspace 与 Classic 词法检索对照](http://127.0.0.1:8792/Notes/LabLeader.md)

[评测记录](http://127.0.0.1:8792/Notes/MemoryLab.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/verify_mini.py .kokoro/benchmarks/mini-v1/runs/c0fcdcde3f441c1436050e500ca2273701c349541827df06925c33c271f76941`

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/recent.py`
