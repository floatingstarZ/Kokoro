# KoKoRo Workspace · V2

将工作区检索用于环境操作轨迹，观察补入历史是否改变读者选择。

## 复现记录

### 2026-12-29 · 自研

同一组十题最多展示五条观察，正确 3/10。相对无历史改对两问，未出现改错。只覆盖两组共享轨迹。

原作核验为「自建对照」，统一评测为「单选」。

## 缺口与下一步

小样本同题双跑，补全量题型。

## 来源与核验

[LongMemEval-V2 Small · v2-mc10 纯文本单选开发对照](http://127.0.0.1:8792/Notes/LabV2.md)

[评测记录](http://127.0.0.1:8792/Notes/LabV2.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/verify_v2.py --compare mc1 mc2`
