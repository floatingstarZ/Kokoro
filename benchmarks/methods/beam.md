# BM25 · BEAM

用 BM25 搜索长对话的单条发言，观察标注证据是否进入前五。

## 复现记录

### 2026-12-29 · 基线

20 问中仅 18 问有可用来源标注，未给开放回答打分。

原作核验为「自建对照」，统一评测为「局部任务」。

## 缺口与下一步

仅规则与检索基线，补生成评测。

## 来源与核验

[The Probabilistic Relevance Framework: BM25 and Beyond](https://doi.org/10.1561/1500000019)

[评测记录](http://127.0.0.1:8792/Notes/LabQA.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/verify_qa.py`
