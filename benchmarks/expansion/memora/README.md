# Memora · LongMemEval-S 复现准备

2026-12-30 · **原作版本、输入和离线接口已核验。完整复现与统一测量均未运行，本地分数留空。** 优先复现 Memora (P)，用 Memora (S) 核对检索策略的影响。只准备了读写适配与离线核验工具，没有接入榜单。

## 先区分三个结果

[Memora 原文][paper] 于 2026-02-03 首发。以 [v2 §5.1 和表 2][table2] 为准，[v1 表 2][v1] 的 LongMemEval 数值相同。按 [RAW-RAG v1 附录 A.2.1][a21] 的顺序重排列名，以下均为论文报告的 LLM 裁判正确率（%）。

|来源与检索方式|用户 70|助手 56|偏好 30|跨会话 133|更新 78|时间 133|全 500|
|---|---:|---:|---:|---:|---:|---:|---:|
|Memora 表 2，S 语义检索|97.1|76.8|76.7|73.7|96.2|84.2|83.8|
|Memora 表 2，P 提示策略|98.6|78.6|83.3|78.2|97.4|89.5|87.4|
|[RAW-RAG 表 15][table15]，原文窗口加重排|100.00|98.21|100.00|77.69|91.03|81.45|87.53|

[表 15][table15] 沿用了 Xia 等公开的 P 行。**87.40% 只有一份原始来源。** RAW-RAG 的 87.53% 来自其自身读者和重复裁判，表面差 0.13 个百分点，无法据此做配对显著性判断。以每题一次二值判定为假设，S、P 的六列与 419/500、437/500 的舍入结果相符。这是算术校验，未获得原作逐题答案、裁判回执或当次配置。另见 [LoCoMo 表 10][table10]，该文自测的 Memora 80.61% 使用 GPT-4o-mini，GPT-4.1-mini 的 86.30% 仍来自原作。

## 固定材料

|对象|版本和核验依据|
|---|---|
|原作实现|[microsoft/Memora][commit]，MIT，2026-06-16 UTC 的 `dec3f8f2444eace7004fc084abe1be9f3d88270e`。与 [RAW-RAG 的 Memora 配置][everconfig] 固定的提交相同。公开提交不能证明当时实验用的工作树完全一致。|
|原作输入|[LongMemEval cleaned][dataset] 的 `98d7416c24c778c2fee6e6f3006e7a073259d48f`，`longmemeval_s_cleaned.json`，277,383,467 字节，SHA-256 为 `d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442`。[运行入口][run] 指定此文件名。论文报告 S、约 115k、500 题，未公布当次数据摘要。|
|官方判分参照|[xiaowu0162/LongMemEval][judge] 的 `9e0b455f4ef0e2ab8f2e582289761153549043fc`，与 [本库锁](../../2026-12.lock.json) 一致。|
|对照与统一输入|[Litmeb/RAW-RAG][rawmain] 固定为 `95639191e9547219b426710e50fe1a36235e26fc`。[AMB][amb] 固定为 `9905feb48f7f0a820629ac06a88b75ecfef77b7f`，仅用于还原 [Mini700](../../mini700.lock.json) 的 long 公开会话边界。|

[sources.lock.json](sources.lock.json) 固定两份代码归档及关键文件、三份 PDF、评测脚本和输入文件的 SHA-256。工具检查归档中的提交标识与文件内容。所有新增上游材料和自测记录仅在 `.kokoro/benchmarks/expansion/memora/`。原始 S 与 Mini700 使用工作树里已有的只读数据。

## 原作复现条件与实际代码

1. **分母和建库。** 500 题按题等权，含 30 道拒答，分属用户 6、跨会话 12、更新 6、时间 6。每题独立历史，双方消息均保留。[原作写入器][writer] 为每题建立 `question_<id>` 命名空间，逐会话按输入顺序写入，保留日期与消息角色。它不调用 LoCoMo 的会话分割器。原作对话内容只取 `role` 与 `content`，会话 ID 还会进入元数据。
2. **记忆构建。** [配置][config] 使用 GPT-4.1-mini、seed 42 和 text-embedding-3-small。用本地持久化 Chroma、余弦距离、查询阈值 0.4、更新阈值 0.8。先抽取情景摘要并保留原话，再生成事实的主抽象与线索，关联情景并判断合并更新。[构建器][builder] 对应 `use_segments_as_episodic=false`。论文未给出所有 SDK 选项及部署快照，本文将 YAML 默认值与论文声明分开记录。
3. **检索。** [分支][search] 中 P 调用 `advance_query(query, top_k=30, query_type="prompt")`，S 调用 `query` 并限定事实类型。两路默认均启用线索索引、BM25 与历史值。主索引 30、线索 20、BM25 10（阈值 0.4），[加权 RRF][rrf] 权重依次为 2、1、1，常数 60。默认不开查询增强、LLM 过滤、宽松扩展。S 在该实现中也有混合召回。P 初查后可选扩展、重查或停止，累积结果按索引去重，单次查询的 30 条上限不约束最终合并总数。
4. **读者。** [原作展示][format] 将分数保留两位，关联情景按 ID 去重并按最高分降序，展示用户原话和摘要。找不到用户行时保留原文。事实按时间戳和含历史的值去重、降序。只用原问检索，读者另外接收提问日期。GPT-4.1-mini 以温度 0、seed 42 作答，按 `FINAL ANSWER:` 提取。表 2 的 S 2.1k、P 2.9k 是报告的上下文长度，代码没有按这些数值截断。
5. **判分。** [论文附录 B][appb] 指向官方模板，指定 GPT-4o-mini 和 seed 42。[公开实现][evals] 默认每题调用一次题型裁判，温度 0、最多 10 token，转小写后含 yes 即通过，异常返回假。该调用没有传 seed，四种模板按题型分发，未按 `_abs` 单列拒答。官方脚本含专用拒答模板，[模型别名][judge] 对应 `gpt-4o-mini-2024-07-18`。不能把两套判分直接等同。后续如能取得授权，可封存同一批回答，分别用原实现与官方模板核对差异。

**容易误用的默认值**

- [run.sh][runsh] 最后一条命令强制选 S，直接运行 [run_memora.py][run] 则使用 YAML 的 P。README 中写的默认读者模板是 nemori，实际 YAML 指定 [longmemeval][answer]。复现 P 需明确这两个参数。
- YAML 写 `max_steps=4`，但 [客户端][client] 未传该参数，[检索器][steps] 默认 5。已用锁定代码验证调用参数和构造器默认值。整合策略时强制改成 4 步需另列。
- [add_memory][early] 在首个写入块成功后直接返回。超过 32 条消息的会话只写入第一块。写入异常可能跳过会话，[检索失败][search] 可能返回空列表，策略解析失败也会提前停止。已有持久化目录可跳过整轮建库，`skip_existing` 只检查集合非空。后续应使用独立空目录并逐块留收据，不能从目录存在推断成功。原作输出含金标和证据 ID，只能留给评审。

## 对照 RAW-RAG 的附录

- [A.2.1][a21] 与[主配置][rawsystem]用 500 题、GPT-4.1-mini、text-embedding-3-small、Cohere Rerank-v3.5。窗口 256 token，重叠 32，向量取 128，重排取 15，展示时扩成完整发言、保留重复。问题日期进入[读者模板][rawreader]。[裁判配置][rawjudge] 对同一回答做三次 GPT-4o-mini 判定，按题与重复取平均。表 16 的 Qwen3 条件和表 17 的 470 道可答题另列。
- [D.3.9][d39] 和 [EverCore 实现][ever] 描述 RAW-RAG 团队另行测量 Memora 时的方案。普通对话先用 LLM 分段，整段作情景，按会话隔离持久化目录。提示策略最多 5 步，线索、BM25、事实历史、情景均启用。名义输出 20 条，有日期时实现可[先取至 100 条再过滤][temporal]。每条事实与所连情景一同展示，交给共享读者。[B.3][b3] 限制证据前 100,000 token。构建请求上限 10,000 字符，超长失败递归拆至 1,000 字符下限，超时 600 秒，SDK 重试 3 次，抽取温度 0、seed 42。其[消息转换][everformat]把发言者姓名写入正文并统一给 user 角色，与 LongMemEval 原作保留双方角色的方式不同。该协议不能用来解释引用的 87.40% 的具体参数。
- [表 4][table4] 另报了 Memora 在 MEME 和 MemoryAgentBench 上的结果。按 GPT-4o-mini、DeepSeek-V4-Flash 读者顺序，MEME 为 33.52%、36.36%，MemoryAgentBench 为 43.84%、47.88%。[D.3.9 后半段与 D.5][d5] 规定 MemoryAgentBench 直接逐块写入，略过额外分段，按四项能力宏平均。其[内嵌 LongMemEval 来源][d14] 与独立 S-500 的时间和评分口径不同。以上仅供核对文献。
- [A.4 表 20][table20] 给 RAW-RAG 的原生证据均值 11,355.6 个 o200k_base token，含格式但不含外层提示与问题。[表 23][table23] 的 5k 控制关闭整轮扩展，均值 4,144.4，得分 89.20%，只重跑了 RAW-RAG。没有 Memora 的同预算配对结果。[附录 E][rawreview] 讨论 Memora 原文的朴素 RAG 对照时使用 500 token、取 3 块，63.30% 属于 LoCoMo。LongMemEval 的 65.60% 属于全上下文。

## 离线入口

从独立副本根目录执行。前两条使用 Python 3.11+ 标准库。最后一条复用本机 Python 3.12 与 ijson 3.4.0.post0 做流式输入检查，无需安装 Memora。

```sh
M=benchmarks/expansion/memora
python3 -B -S "$M/selftest.py"
python3 -B -S "$M/selftest.py" --upstream
.kokoro/benchmarks/lab/bench/bin/python -B "$M/audit.py" --cleaned --mini --packages
```

- [selftest.py](selftest.py) 默认只用合成数据。加 `--upstream` 后从已验证的 `refs/memora.tar.gz` 选择原作写入、检索、RRF 融合、格式化和策略函数体，用内存假客户端和预设动作做差分核验。没有导入上游模块或调用模型。Python 审计钩子拒绝网络与子进程，不能充当系统沙箱。
- [audit.py](audit.py) 无参数时核对归档和论文，`--cleaned` 核对原作输入，`--mini` 逐条核对统一输入，`--packages` 只读运行环境包元数据。只打印汇总 JSON，材料缺失或摘要变化时失败。离线材料目录 `refs/` 应有 `memora.tar.gz`、`rawrag.tar.gz`、三个以版本号命名的 PDF、`evaluate_qa.py`、`longmemeval.md` 和用于 Mini 核对的 `amb-documents.json.gz`。后者取自 AMB 锁定提交的 `data/longmemeval/s/documents.json.gz`。
- [adapter.py](adapter.py) 只需标准库。可从 `benchmarks.expansion.memora` 导入 `adapter` 和 `audit`。原作输入通过 `adapter.cleaned_sessions(row)` 投影。统一输入通过 `audit.mini_inputs()` 迭代得到关联键、历史、检索问句和日期。关联键仅用于回填，按历史分配独立的匿名客户端。不要把题号、用户标识、会话 ID、题型、答案、证据标注或其他方法的上下文交给模型。
- 只检查写入计划可调用 `adapter.batches(sessions, policy=...)`。显式选 `first_block` 对齐原作首块成功路径，或 `all_blocks` 保留全部消息并标记为改编。两者都用顺序号替换带标签的原始 ID。适配器拒绝非空库并传播错误，不静默吞掉异常或缺失情景。
- `adapter.ingest(client, sessions, policy=...)` 返回写入次数、消息数、空结果数和漏写量。`adapter.context(client, query, strategy="prompt")` 返回原生记忆字符串，也支持 `semantic`。将字符串按关联键组装可对接 [Mini700 的 context.json 约定](../../COMPLETE_QA.md)。上述两个函数在传入真实客户端时会触发模型调用，离线命令只传假客户端。未提供自动联网、启动服务、作答、判分或发布入口。

合成自测在 Python 3.12.13 和 3.13.11 通过。7 项适配接口检查覆盖字段投影、长会话、隔离、时间和空结果等，5 项源码对照覆盖原始写入、两路检索及展示、三路加权 RRF、策略步数与分派、预设动作循环。未检验真实写入、向量质量、模型决策或判分。

### 已验证的输入差异

|只读核验|历史数|会话数|消息数|长会话影响|首块策略漏写|保留全部时写入块数|
|---|---:|---:|---:|---:|---:|---:|
|S cleaned|500|23,867|246,750|41 题 46 会话|791|23,928|
|Mini700 long|140|6,721|69,331|8 题 9 会话|255|6,736|

- S 有 211 段历史按分钟排序会改变顺序，76 题共 1,475 个会话的时间在提问当天但晚于提问时刻，其中 1 题所有会话均如此。没有跨日超前记录。原作按文件顺序保留这些会话。按分钟截断会改变输入，需单独登记。另有 13 个重复的会话 ID、948 个以 answer 开头的会话 ID 和 12 条空消息。首块漏写量由锁定代码与输入长度推得，不能据此断定原论文实际漏写或泄漏了答案。
- Mini 的 6,721 份文档时间都为 UTC 零时，同一历史下仅 1,763 个不同时间，1,107 组时间有并列。按 AMB 原文档稳定排序后，与冻结 `history.json` 的文本、角色、时间及顺序逐项匹配，保留 3 条空消息。拒绝未来日期或不匹配的历史。只从 `blind.json` 取 `user`、`retrieval` 和 `meta.query_timestamp`，未读取 `gold.json`。统一输入不能替代 S-500。

## 完整复现尚缺的条件

- **部署与凭据。** 未探测凭据或服务可达性。S、P 都需要事实、情景、线索、更新与答题用的 GPT-4.1-mini，向量用 text-embedding-3-small，裁判用 GPT-4o-mini。P 另用 GPT-4.1-mini 做策略决定。默认 Azure API 版本 `2024-12-01-preview`，[对话工厂][llm] 使用 Azure 托管身份。需要兼容结构化输出的部署和配额，并锁定部署快照。SDK 的[向量工厂][embedding]和部分聊天路径可用标准 OpenAI，但 [Reader][readerinit] 与 [Judge][judgeinit] 直接走 Azure 工厂。只切换 `api_type` 无法替换整条链路。上游还会将配置写到磁盘，凭据不得写入参数或日志。
- **环境。** 默认存储为进程内持久化 Chroma 和本地 BM25，无需另起 Memora HTTP 服务或 Redis 服务。[依赖表][reqs] 没有固定版本，归档根目录没有可用于 `pip install -e .` 的打包元数据。源码导入需让 `src` 在模块路径上。当前 lab 环境有 openai、rank-bm25，缺少 Hydra、OmegaConf、azure-identity、Chroma、torch、transformers、peft 等。读取包元数据只反映该解释器。未尝试安装或修改环境。
- **权重。** S 和 P 不需要本地训练策略权重，但 SDK 顶层会导入本地策略依赖。[原作评价工具][metrics] 导入时会尝试下载 NLTK 资源并加载 all-MiniLM-L6-v2，需单独准备资源或显式记录隔离该副作用的改编。该模型只涉及评价工具，原作检索编码器见上。[GRPO][grpo] 只在 LoCoMo 的 70/30 划分研究 Qwen2.5-1.5B。公开[本地检索器][local] 默认 Qwen2.5-7B-Instruct，锁定仓库未附对应的 LoRA 检查点，LongMemEval 路径也未向客户端传 `checkpoint_path`。不得用 GRPO 代替 P。
- **可复核性。** 获准运行后先冻结配置、数据、方法提交、环境、失败计分与时序口径。按块记录写入完整性、空结果、服务降级和检索轨迹，封存答案后再判分。原作复现与 Mini 统一读者分开登记，分别记录写入、检索、读者与裁判成本。没有配对原始回执时，只能比较条件与报告的总值。

[paper]: https://arxiv.org/abs/2602.03315v2
[table2]: https://arxiv.org/pdf/2602.03315v2#page=7
[v1]: https://arxiv.org/pdf/2602.03315v1#page=7
[appb]: https://arxiv.org/pdf/2602.03315v2#page=16
[grpo]: https://arxiv.org/pdf/2602.03315v2#page=9
[a21]: https://arxiv.org/pdf/2610.30755v1#page=18
[table10]: https://arxiv.org/pdf/2610.30755v1#page=17
[table15]: https://arxiv.org/pdf/2610.30755v1#page=21
[table20]: https://arxiv.org/pdf/2610.30755v1#page=23
[table23]: https://arxiv.org/pdf/2610.30755v1#page=25
[b3]: https://arxiv.org/pdf/2610.30755v1#page=32
[d39]: https://arxiv.org/pdf/2610.30755v1#page=44
[rawreview]: https://arxiv.org/pdf/2610.30755v1#page=47
[rawreader]: https://arxiv.org/pdf/2610.30755v1#page=55
[dataset]: https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/tree/98d7416c24c778c2fee6e6f3006e7a073259d48f
[judge]: https://github.com/xiaowu0162/LongMemEval/blob/9e0b455f4ef0e2ab8f2e582289761153549043fc/src/evaluation/evaluate_qa.py#L11-L113
[amb]: https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/data/longmemeval/s
[commit]: https://github.com/microsoft/Memora/commit/dec3f8f2444eace7004fc084abe1be9f3d88270e
[reqs]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/requirements.txt
[run]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/app/longmemeval/run_memora.py#L47-L121
[runsh]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/app/longmemeval/run.sh#L59-L64
[config]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/app/longmemeval/conf/config.yaml#L35-L136
[answer]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/app/longmemeval/prompts.py#L46-L113
[writer]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/app/longmemeval/providers/memora/add.py#L165-L255
[early]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/app/longmemeval/providers/memora/add.py#L143-L163
[readerinit]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/app/longmemeval/providers/memora/search.py#L34-L46
[search]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/app/longmemeval/providers/memora/search.py#L104-L187
[format]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/app/longmemeval/providers/memora/search.py#L490-L639
[evals]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/app/longmemeval/evals.py#L86-L169
[judgeinit]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/app/longmemeval/evals.py#L246-L270
[metrics]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/app/longmemeval/metrics/utils.py#L21-L44
[builder]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/src/memora/builder/memory_builder.py#L203-L263
[rrf]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/src/memora/core/memory.py#L414-L535
[client]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/src/memora/memora_client.py#L145-L186
[steps]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/src/memora/retriever/prompted_policy_retriever.py#L117-L156
[llm]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/src/memora/utils/llm.py#L20-L89
[embedding]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/src/memora/utils/embedding.py#L14-L69
[local]: https://github.com/microsoft/Memora/blob/dec3f8f2444eace7004fc084abe1be9f3d88270e/src/memora/retriever/local_policy_retriever.py#L135-L171
[rawmain]: https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/scripts/paper/conditions.json#L36-L40
[rawsystem]: https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/scripts/paper/configs/systems/textemb3-gpt41mini.yaml
[rawjudge]: https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/scripts/paper/configs/datasets/longmemeval.yaml
[everconfig]: https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/config/systems/memora.yaml
[ever]: https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/adapters/memora_adapter.py#L750-L824
[temporal]: https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/adapters/online_base.py#L139-L151
[table4]: https://arxiv.org/pdf/2610.30755v1#page=6
[d14]: https://arxiv.org/pdf/2610.30755v1#page=40
[d5]: https://arxiv.org/pdf/2610.30755v1#page=45
[everformat]: https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/adapters/memora_adapter.py#L321-L337
