# RAG · 切片与笔记

在原始状态切片之外加入轨迹笔记，检验总结信息能否改善回答。

## 复现记录

### 2026-12-29 · 自报

仅核对官方表格，尚未复现笔记生成及原始检索环境。

原作核验为「仅自报」，统一评测为「未跑」。

## 缺口与下一步

已核表 2，缺同条件读者与整套环境。

## 来源与核验

[LongMemEval-V2: Evaluating Long-Term Agent Memory Toward Experienced Colleagues](https://arxiv.org/abs/2605.12493v1)

[对应版本](https://huggingface.co/datasets/xiaowu0162/longmemeval-v2/tree/f152293e235517d504809563c833d7190b8c713b)

[评测记录](http://127.0.0.1:8792/Notes/LabV2Sources.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/verify_v2.py`
