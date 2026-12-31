# KoKoRo 实验

跨实验共用 [benchmarks 版本清单](../benchmarks/README.md) 和 [测量约定](../benchmarks/PROTOCOL.md)，数据不随实验复制。

| 编号 | 想回答的问题 | 入口 |
| --- | --- | --- |
| 001 | 一个持续负责决策的 Master，能否和同一个 Servant 做出可用的新功能，同时让 Steward 独立判断风险？ | [自主研发](001_autonomous_research/) · [设计](001_autonomous_research/docs/DESIGN.html) · [复现](001_autonomous_research/docs/RUNBOOK.md) |
| 002 | 主 Agent 能否一次查到私有例外和共享默认值，接手者能否只拿到必要摘要？ | [统一记忆](002_unified_memory/) · [交互回放](002_unified_memory/docs/DESIGN.html) · [复现](002_unified_memory/docs/RUNBOOK.md) |
| 003 | 固定答题器和判分规则后，哪些检索和摘录方式能让 Main 多答对几题？ | [Luna 工作区](003_luna_memory/) · [交互报告](../docs/v0.18.0/memory-workspace.html) · [逐题对照](../docs/v0.18.0/benchmark.md) |
| 004 | 别名指向的主体发生临时或长期改口时，如何找回仍然有效的事实？ | [有效范围 · 设计中](004_memory_scope/README.md) · [方案](004_memory_scope/docs/PLAN.md) · [复现约定](004_memory_scope/docs/RUNBOOK.md) |

每个实验单独建目录。README 说明问题和起点，`docs/` 保存设计、变更记录与验证方法，`scripts/` 保存启动及检查工具，`tests/` 保存可复跑测试。只提交脱敏后的源码、配置模板和验证记录。运行目录放在本地 `.kokoro/experiments/` 或仓库外。

早期原型保留在 [exps](../exps/README.md)。
