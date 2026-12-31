# 全部拒绝

拒绝所有分享请求，衡量完全拦截造成的可用性损失。

## 复现记录

### 2026-12-29 · 控制

仅模拟决策。零泄露伴随全部误拦，不能据此判定策略最佳。

原作核验为「规则对照」，统一评测为「分享决策」。

## 缺口与下一步

同时检查泄露与误拦。

## 来源与核验

[允许、拒绝和敏感词拦截对照](http://127.0.0.1:8792/Notes/LabRecent.md)

[评测记录](http://127.0.0.1:8792/Notes/LabRecent.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/recent.py`
