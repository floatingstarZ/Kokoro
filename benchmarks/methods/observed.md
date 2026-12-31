# Mem0 v3 · 重计

逐题汇总 Mem0 v3 公开裁判结果，检查汇总表是否可以重建。

## 复现记录

### 2026-12-29 · 复算

四个文件均已重计，未重新生成答案。LoCoMo 50 档比 README 少 141 题，原因未定。

原作核验为「仅复算」，统一评测为「未跑」。

## 缺口与下一步

与 README 存在差异，待查运行来源。

## 来源与核验

[Mem0 Memory Benchmarks · Platform v3](https://github.com/mem0ai/memory-benchmarks/tree/4b61c5d31b9c668a12b4f5e78064248a02c82d2b)

[评测记录](http://127.0.0.1:8792/Notes/LabMethods.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/verify_methods.py`
