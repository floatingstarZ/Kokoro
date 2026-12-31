# SimpleMem

优先选择语义相近的候选，再从关键词命中项中补足并去重。

## 复现记录

### 2026-12-29 · 组件

仅调用优先合并辅助函数，三条语义结果后用 BM25 补齐。原规划路径实际调用另一函数，不能当作默认流程。

原作核验为「部分」，统一评测为「组件」。

## 缺口与下一步

恢复原作写入和检索管线、读者与裁判。

## 来源与核验

[SimpleMem: Efficient Lifelong Memory for LLM Agents](https://arxiv.org/abs/2601.02553v3)

[对应版本](https://github.com/aiming-lab/SimpleMem/tree/db80b6a7c591e0ea730a058e9f5fc4eb06572299)

[评测记录](http://127.0.0.1:8792/Notes/LabMethods.md)

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/lab.py verify --run r3 --repeat r4`

`.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/leaderboard.py --check --extensions dec1 dec2`
