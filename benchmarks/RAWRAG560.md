# RAW-RAG 本地检索 · Mini700 的四个补充面板

2026-12-30，北京时间。承接 [v017 LoCoMo 140](RAWRAG140.md)，沿用本树冻结的作者方法、MiniLM 与 BGE。本次只生成记忆文本供后续统一阅读。无新答题、评分或外部模型服务调用。题单见 [Mini700 计划](MINI700_PLAN.md)。

## 对齐到哪一步

[论文](https://arxiv.org/abs/2610.30755)与[作者正式实验清单](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/scripts/paper/conditions.json)的 LongMemEval-S 主配置给出 500 题、GPT-4.1-mini、87.53%。用的是 text-embedding-3-small 与 Cohere Rerank-v3.5。[作者配置](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/scripts/paper/configs/systems/textemb3-gpt41mini.yaml#L5-L44)规定 256 token、32 重叠、128 个候选、重排 15 个，展示扩展为整轮，保留重复，不改成时间顺序。作者[独立附录](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/scripts/paper/conditions.json#L120-L125)的 PersonaMem-v2 采用 Qwen3 模型，题型和样本也不同。BEAM-1M 有[顺序写入计时](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/README.md#L258)，没有据此推算 BEAM-100K 问答分数。在这份版本清单未见本轮 LifeBench EN、BEAM-100K 或 PersonaMem 原版 32K 的匹配答题结果。

[生成器](rawrag560.py)直接复用 [v017 适配器](rawrag140.py)中锁定的[作者 RAGAdapter](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/adapters/rag_adapter.py)，校验 18 个白名单方法所属完整源码的 SHA-256。原版 `rag.yaml` 的 LongMemEval 覆盖项仅调整保存频率，PersonaMem 原版覆盖答题提示与保存频率。实验继续用 v017 的 256/32、128→15、固定次序和完整发言展开，关闭动态 top-k。[原作者配置](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/config/systems/rag.yaml#L88-L105)没有为后两组新增检索特例。将这一机制移植到其他数据集只说明可以在同一读者下评估，无法据此声称复现论文准确率。

### 历史和时间

只对白名单字段 `user`、`retrieval`、`meta.query_timestamp` 做流式投影。题号仅用来关联产物。按冻结 `history.json` 的顺序取当前用户的全部发言，绝不拼入其他方法上下文、金标、预测或任何题型标签。四组共 560 个问句、207 段独立历史。展示沿用作者原生 Memory 标头与分数。会话头统一为 history，避免标识中隐含标签。

| 套件 | 历史段数 | 对齐处理与限制 |
|---|---:|---|
| LongMemEval-S | 140 | 日期取冻结会话时间。对每题确证最大时间不晚于查询，故无需截断。保留原始 user 与 assistant 角色。[作者数据转换器](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/converters/longmemeval_converter.py#L77-L96)在角色后带问题 ID，本次省略以防泄漏拒答后缀。 |
| PersonaMem 32K | 37 | 检索只用冻结的 retrieval，保留 System、User 和 Assistant，未补造日期。与[原作转换器](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/converters/personamem_converter.py#L109-L160)不同，冻结输入没有每题的 end_index，按 Mini700 取已提供的整段共享历史，含历史里的 System 发言。无法主张相对原始提问时刻严格隔离，可能包含后续信息。 |
| BEAM 100K | 20 | 核验 5732 个 Turn 的连续编号和双人角色，保留原编号，90 个已提供的日期转成 ISO，其余标 unknown date，无逐题截止时刻。按原轮展开，最长原始轮约 34.8 万字符。 |
| LifeBench EN | 10 | 保留事件 ID 和原文显示的真实发言者，避免将所有事件按外层 user 处理。按时间非降序检查每题历史的最后时间不晚于提问。使用原始检索问句，保留其中已有选项。 |

窗口按 cl100k_base 切分，向量编码用 [all-MiniLM-L6-v2](https://huggingface.co/Xenova/all-MiniLM-L6-v2/tree/751bff37182d3f1213fa05d7196b954e230abad9) 量化 ONNX，其自身 tokenizer 在 256 截断。余弦粗排后，每个窗口的原始文本和问句交给 [BGE-reranker-v2-m3](https://huggingface.co/onnx-community/bge-reranker-v2-m3-ONNX/tree/6f5ff65298512715a1e669753bc754d2bc8f367b)，配对上限 512。两者各自的编码上限会影响候选和排序。最终仍从历史取回重叠发言的完整正文，无统一 4096 截断，不做跨段去重。读者若另设限制或超窗失败，应在问答报告中单列。

## 运行、续跑与核验

09:12 核对冻结输入、作者配置及本地依赖。合成配对实测 BGE 4、5、6 线程每对分别约 111、114、115 毫秒，沿用 v017 的四线程。09:14:45 正式启动一条本地 CPU 流水。MiniLM 两线程和 BGE 四线程按顺序调用。保持逐对打分以复用量化实现的数值路径。进程内按原文缓存向量，每段独立历史另存向量矩阵，精确相同的历史和问句复用排序。各套隔离，按套独立完成。

工作树根目录下使用已配置的 Python 环境和本机已有 tiktoken 缓存。第一条运行并可断点续跑。已有记录逐项检查输入、源码、依赖、记录和内容摘要。第二条仅据已保存的模型输出重建检索和展示，不做新推理。第三条为[独立核查器](rawrag560_audit.py)，不导入上游适配器或生成器。它独立还原发言文本、切分窗口，从已保存向量按 float64 重新算余弦值并核对候选，容差 1e-10，再用全体候选的记录 logit 复算排序、完整轮次和上下文，逐字节比对。不会重新调用模型来判断模型本身是否确定。

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
py=.kokoro/benchmarks/lab/bench/bin/python
"$py" -B benchmarks/complete_raw.py replay beam long life
"$py" -B benchmarks/complete_raw.py replay beam long life --verify
"$py" -B benchmarks/rawrag560_audit.py replay beam long life
```

单套工件在 `.kokoro/benchmarks/complete/rawrag/<suite>/` 下。

- `context.json` 将冻结的 140 个题号映射到记忆纯文本。只在该套全部完成后生成。
- `spec.json` 固定输入、版本、脚本与资产。`receipt.json` 将每题指向原始排序文件，记录哈希、候选数、证据 token 和索引信息。
- 每个历史摘要目录内的 `vectors.npy` 和 `index.json` 固定索引和文档摘要。问句摘要 JSON 保留向量、全部候选的余弦与 logit、原始窗口和轮次范围、排序、截断及时间。按 `receipt.json` 的相对路径取用。
- `audit.json` 记录独立验收与统计。候选对总数按题累加，实际重排对数按去重后的完整检索请求累计。耗时仅计检索阶段，受机器负载影响。

## 验收记录

2026-12-30 已完成四套合计 560 题。归档的 blind_history 由 Python 元组序列化为 JSON 数组，直接使用冻结校验器会误报。上文命令通过 complete_raw.py 逐字节校验 spec 和摘要后统一此字段的类型，生成器保持原样。第二条命令校验排序回放，第三条独立复算向量召回和完整发言展开。所有原始请求与检索回执保留在本机。

单套出现 receipt.json 后即可单独核验。以下以 replay 为例，另外三组替换 suite 即可。核对两项命令均成功、`questions` 为 140、`context` 摘要与 receipt.json 一致，再交接读者。核验只重建窗口和排序，不调用实验模型。

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
py=.kokoro/benchmarks/lab/bench/bin/python
suite=replay
"$py" -B benchmarks/complete_raw.py "$suite" --verify &&
"$py" -B benchmarks/rawrag560_audit.py "$suite"
```
