# 无历史 · 本地 · V2

不给历史，只让本地读者依据单选题作答，用于测量记忆带来的净变化。

## 复现记录

### 2026-12-29 · 控制

v2-mc10 两批同题，Qwen2.5-VL 7B 纯文本正确 1/10。不能外推到全量。

原作核验为「自建对照」，统一评测为「单选」。

## 缺口与下一步

小样本同题双跑，补全量题型。

## 来源与核验

[LongMemEval-V2 Small · v2-mc10 纯文本单选开发对照](http://127.0.0.1:8792/Notes/LabV2.md)

[评测记录](http://127.0.0.1:8792/Notes/LabV2.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/verify_v2.py --compare mc1 mc2`
