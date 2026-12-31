# AgentRunbook-R

围绕当前问题，在多个证据池中检索相关操作经验。

## 复现记录

### 2026-12-29 · 自报

原论文 Small 准确率 58.6%，平均查询 26.9 秒。仅核对公开结果。

原作核验为「仅自报」，统一评测为「未跑」。

## 缺口与下一步

已核表 2，缺同条件读者与整套环境。

## 来源与核验

[LongMemEval-V2: Evaluating Long-Term Agent Memory Toward Experienced Colleagues](https://arxiv.org/abs/2605.12493v1)

[对应版本](https://huggingface.co/datasets/xiaowu0162/longmemeval-v2/tree/f152293e235517d504809563c833d7190b8c713b)

[评测记录](http://127.0.0.1:8792/Notes/LabV2Sources.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/verify_v2.py`
