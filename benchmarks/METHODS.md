# P1 / P2 方法证据 · 2026-12-29

[运行约定](LAB.md) · [版本及逐文件摘要](extensions.lock.json) · [接入检查](admissions.py) · [离线适配器](lab_methods.py)

**八个完整系统均未复现论文端到端成绩。** Mem0 有公开裁判记录可重计，另执行本地开源包的直接写入和查询。其余七项从锁定源码提取指定函数，使用本地索引或最小输入对象检查排序。进入内部组件对照的依据是固定构造例通过。原始服务、生成、写入加工和裁判流程未被这些检查覆盖。论文版本与仓库快照分列，仓库中的函数未必用于发表时的实验。

## P1

|方法与论文原始条件|本机执行证据|补齐整套复现还需要什么|
|---|---|---|
|[Mem0，页 5–9](https://arxiv.org/pdf/2504.19413v1#page=5) · LoCoMo 四类，GPT-4o-mini 抽取和更新|[托管 v3 公开记录](https://github.com/mem0ai/memory-benchmarks/tree/4b61c5d31b9c668a12b4f5e78064248a02c82d2b/results/platform)重计见下。另用 [mem0ai 2.2.1](https://pypi.org/project/mem0ai/2.2.1/) 和本地 Qdrant，infer=False 直接写入，禁用云服务、抽取与关键词扩展|先取得对应版本的作者运行配置和同批预测，分别核验原论文、托管 v3 和开源路径。分别计入抽取、更新、问答与判分成本|
|[Zep，页 5–7](https://arxiv.org/pdf/2501.13956v1#page=5) · DMR、LongMemEval-S，GPT-4o-mini 构图、BGE-m3 检索与重排|[Graphiti 的 rrf](https://github.com/getzep/graphiti/blob/dddb835bc26cfe84eec5d9e83816bf904bf06f68/graphiti_core/search/search_utils.py#L214-L235) 合并两路排名，首位从 0 起、常数 1|需重建时序图和失效边，分开实体、关系与事件召回，核对图数据库和阅读器。开源 Graphiti 的一个函数无法代表 Zep 服务|
|[A-MEM，页 5–6](https://arxiv.org/pdf/2502.12110v11#page=5) · LoCoMo、DialSim，all-MiniLM-L6-v2|[SimpleEmbeddingRetriever.search](https://github.com/WujiangXu/A-mem/blob/f9a173dec325d84fcc97e7828775c7b241c33466/memory_layer.py#L639-L660) 计算原始向量余弦排序|需补生成笔记、关联与演化。论文写 7,512 问，当前 LoCoMo 文件共 1,986 问，应先确认实际评测文件和筛选|
|[LightMem，页 6、17](https://arxiv.org/pdf/2510.18866v4#page=17) · LongMemEval-S、LoCoMo，MiniLM 索引和语言模型抽取|[Qdrant.search](https://github.com/zjunlp/LightMem/blob/80211869f55e9c2276a7e7f564356d6cb03b7d8c/src/lightmem/factory/retriever/embeddingretriever/qdrant.py#L126-L191) 查询内存中的余弦索引|需复跑压缩、主题切分、写入和离线更新，核对每阶段的调用量和增量历史顺序|

## P2

|方法与论文原始条件|本机执行证据|补齐整套复现还需要什么|
|---|---|---|
|[SimpleMem，页 4–5](https://arxiv.org/pdf/2601.02553v3#page=4) · LoCoMo、LongMemEval-S，Qwen3-Embedding-0.6B，三路检索|[优先去重辅助函数](https://github.com/aiming-lab/SimpleMem/blob/db80b6a7c591e0ea730a058e9f5fc4eb06572299/simplemem/core/hybrid_retriever.py#L326-L343)，本地关闭结构通道，语义路只给 3 条再用关键词补齐|[规划入口](https://github.com/aiming-lab/SimpleMem/blob/db80b6a7c591e0ea730a058e9f5fc4eb06572299/simplemem/core/hybrid_retriever.py#L95-L125) 实际调用另一函数 _merge_and_deduplicate_entries。需复跑压缩、结构索引、查询规划和反思，不能将辅助函数的分数称作默认实现成绩|
|[Hindsight，页 11、19–20](https://arxiv.org/pdf/2512.12818v1#page=11) · LongMemEval-S、LoCoMo，TEMPR 多路检索后交叉编码重排|[reciprocal_rank_fusion](https://github.com/vectorize-io/hindsight/blob/f96517530ee95852d5a47dcee320c6f61d1c493a/hindsight-api-slim/hindsight_api/engine/search/fusion.py#L49-L134) 仅语义、BM25，首位从 1 起、常数 60|需补事实提取、图与时间通道、重排以及选定的阅读模型|
|[MemOS，页 23–25](https://arxiv.org/pdf/2507.03724v4#page=24) · MemOS-1031，GPT-4o-mini，LoCoMo、LongMemEval、PreFEval、PersonaMem|[batch_cosine_similarity](https://github.com/MemTensor/MemOS/blob/6c63b6eb8c0345c3075d00014899736b527d9073/src/memos/memories/textual/tree_text_memory/retrieve/reranker.py#L9-L37)，按余弦直接排序|需对齐 MemOS-1031 发布版本、存储与调度配置，补树结构层级加权及读者|
|[RAW-RAG，页 5、16–18](https://arxiv.org/pdf/2610.30755v1#page=16) · LoCoMo、LongMemEval-S 等，含 Cohere Rerank-v3.5 和 Qwen3 独立配置|[作者余弦函数](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/adapters/evermemos/stage3_memory_retrivel.py#L67-L94) 取 10 条，再用本地量化 BGE 重排至 5 条|须按[论文运行配置](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/scripts/paper/README.md)恢复窗口、深度、嵌入、重排、读者及多次判分|

**组件的有效差异**　同样的向量和原文会使 Mem0 直接写入、A-MEM 余弦、LightMem Qdrant 和 MemOS 余弦退化为同一检索机制。应逐题核对排序，不能当成四种独立系统证据。早期 r1、r2 有补位池化问题，仅用于诊断，正式比较按修正后批次。

## Mem0 v3 文件审计

[同一提交的 README](https://github.com/mem0ai/memory-benchmarks/blob/4b61c5d31b9c668a12b4f5e78064248a02c82d2b/README.md#L155-L184) 与四个文件的总数相同，正确数全部有差异。每条判分重新计数均等于文件内 overall。两份 LoCoMo 中同一题均为 ERROR，保留在分母。未重新生成答案或重新调用裁判。

|基准|每题评估记忆条数|README 正确数|逐题重计|差值|
|---|---:|---:|---:|---:|
|LoCoMo|200|1425/1540|1410/1540|−15|
|LoCoMo|50|1414/1540|1273/1540|−141|
|LongMemEval|200|472/500|467/500|−5|
|LongMemEval|50|474/500|452/500|−22|

同库两份文件的 ID、问题和标准答案逐项一致。与本地相对照，LoCoMo 四类全同，LongMemEval 对 S cleaned 的 500 个 ID 和标准答案均相同，问题 eac54add 在公开输出把 buisiness 改为 business。未核实两者的历史内容一致。LoCoMo 的两份文件均记有合并题目字段。LongMemEval 50 档元数据中 top_k=200、evaluate_only=true，每题 memories_evaluated=50。50 档到 200 档，LoCoMo 有 164 题改对、27 题改错，LongMemEval 有 25 题改对、10 题改错。缺少同一运行的可验证谱系，不能将差异归因于检索深度。

在仓库根目录执行下面的命令。第一条只需已有公开文件和两个主榜的本地缓存。第二条可追加检查完整批次的四组件排序重合度，缺题即失败。

```sh
P=.kokoro/benchmarks/lab/bench/bin/python
"$P" -B benchmarks/verify_methods.py
"$P" -B benchmarks/verify_methods.py r3 r4
```
