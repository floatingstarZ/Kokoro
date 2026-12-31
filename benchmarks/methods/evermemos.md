# EverMemOS

按事件边界把对话组织成 MemCell，再把相关经历聚成 MemScene。提问时检索相关场景，并检查证据是否足够。

## 复现记录

### 2026-12-30 · 原作路径登记

Hu 等的论文第 3 节描述情景形成、语义整合和重构式回忆。RAW-RAG 附录 D.3.2 在其通用评测中启用画像抽取，默认取 10 条，原生回答环节可能影响结果。表 3 的 LongMemEval 成绩不能直接填入本地 Codex 栏。

原作核验为「未跑」，统一评测为「未跑」。

## 缺口与下一步

已固定包含原始 evaluation 的 679f20e。接下来核查抽取、索引、混合检索、证据充分性与二次查询。为每份历史隔离命名空间。保存原始证据与完整耗时，交给统一 Reader 前停止原生作答。保留原作复跑与 Codex 改编两份记录。

## 来源与核验

[论文首投](https://arxiv.org/abs/2601.02163)

[ACL 正式版](https://aclanthology.org/2026.acl-long.2125/)

[旧版离线评测入口](https://github.com/EverMind-AI/EverOS/tree/679f20ee5fdffb0283066dec50b6a80ef997832f/evaluation)

[RAW-RAG 第 4、42 页](https://arxiv.org/pdf/2610.30755v1#page=42)
