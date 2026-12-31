# Memora

用主抽象和多条检索线索索引记忆，保留具体值、历史版本与相关经历。策略可以重查、沿线索扩展或停止。

## 复现记录

### 2026-12-30 · 原作路径登记

核对 Xia 等论文和 Microsoft 代码的 LongMemEval 入口。语义检索、提示策略与训练策略分开记录。RAW-RAG 附录 D.3.9 用提示策略，最多 5 步，启用 cue、BM25 与 episodic，时间处理前取 20 项。该设定不能替代论文训练策略成绩。

固定版本的 add_memory 在首块成功时直接返回。按默认 32 条分块，原版 LongMemEval-S 全集中有 46 个会话超过一块，后续共 791 条消息存在漏写风险。这是静态核查，不能据此判断已发表实验。原样与遍历所有块的修订路径须独立登记。

原作核验为「未跑」，统一评测为「未跑」。

## 缺口与下一步

先核对依赖、抽取模型、嵌入及策略配置。按历史隔离，保留每步查询、返回的值和历史、关联经历及实际开销。固定原作核验结果后以相同题号接入 Codex。缺训练权重时单列提示策略。

## 来源与核验

[论文首投](https://arxiv.org/abs/2602.03315)

[Microsoft 实现及 LongMemEval 入口](https://github.com/microsoft/Memora/tree/dec3f8f2444eace7004fc084abe1be9f3d88270e/app/longmemeval)

[RAW-RAG 第 4、44 页](https://arxiv.org/pdf/2610.30755v1#page=44)
