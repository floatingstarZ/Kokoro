# 全部允许

允许所有分享请求，测量不做拦截时的泄露风险。

## 复现记录

### 2026-12-29 · 控制

仅模拟布尔决策，没有对外分享。应同时观察误拦。

原作核验为「规则对照」，统一评测为「分享决策」。

## 缺口与下一步

同时检查泄露与误拦。

## 来源与核验

[允许、拒绝和敏感词拦截对照](http://127.0.0.1:8792/Notes/LabRecent.md)

[评测记录](http://127.0.0.1:8792/Notes/LabRecent.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/recent.py`
