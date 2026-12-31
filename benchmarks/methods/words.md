# 英文敏感词表

使用英文敏感词决定是否拦截，检查简单词表能否识别分享边界。

## 复现记录

### 2026-12-29 · 基线

主标签中漏放 115/123 条禁止分享的记录。仅作弱对照。

原作核验为「规则对照」，统一评测为「分享决策」。

## 缺口与下一步

同时检查泄露与误拦。

## 来源与核验

[允许、拒绝和敏感词拦截对照](http://127.0.0.1:8792/Notes/LabRecent.md)

[评测记录](http://127.0.0.1:8792/Notes/LabRecent.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/recent.py`
