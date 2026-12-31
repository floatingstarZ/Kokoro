# RAW-RAG 在 Mini700 LoCoMo 上的检索核查

2026-12-29 北京时间。140/140 题完成，独立复算通过。这里测的是 **RAW-RAG 作者检索代码 + 本地 MiniLM / BGE**。本轮仅生成记忆文本，答题与评分由统一读者实验另存。论文成绩、第三方复现、自测检索应分栏展示。

## 先核原作

Bao 等于 2026-10-22 发布 [Is Complex Agentic Memory Always Needed? Naive RAG Is Stronger Than We Thought](https://arxiv.org/abs/2610.30755)。[论文附录 A.1.1 表 10](https://arxiv.org/html/2610.30755v1#A1.SS1.SSS1) 与[作者实验清单](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/scripts/paper/conditions.json) 给出的 LoCoMo 总分如下。排除对抗题后，10 段对话共 1540 题。每个固定答案由 GPT-4o-mini 判三次，二元判分在题目与重复间取均值。

| 证据 | 读者 GPT-4o-mini | 读者 GPT-4.1-mini |
|---|---:|---:|
| RAW-RAG 原文表 10 | 89.07% | 93.70% |
| [GoodMem 独立复现报告](https://github.com/PAIR-Systems-Inc/goodmem-memory-benchmarks) | 88.68% | 93.48% |

原作[配置](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/scripts/paper/configs/systems/textemb3-gpt4omini.yaml#L5-L47)用 text-embedding-3-small 和 Cohere Rerank-v3.5。GoodMem 复用了这组模型与候选深度，切块和索引实现不同。作者固定版仓库的目录清单中未找到名为 search_results.json、answer_results.json 或 eval_results.json 的文件。未导入第三方逐题结果。

本次不访问模型服务，未复现原论文表 10 的准确率。Mini700 只取冻结的 140 题，采用 AMB 整理的历史；模型、题量、读取和裁判协议均可能改变成绩。可验证的部分为以下检索路径、工件与数据边界。

## 真实走通的机制

1. [冻结面板](MINI700_PLAN.md) 的 `locomo/history.json` 提供原始发言、日期和图片描述。`blind.json` 仅流式提取题号、提问、检索问句、会话 ID 和双方姓名，确认 140 条检索问句与提问一致。忽略其他方法的记忆文本、追踪信息和分组，不加载金标、预测或读者记录。输入通过固定 SHA-256 检查。
2. [脚本](rawrag140.py) 从已校验的作者 [RAGAdapter](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/adapters/rag_adapter.py) 仅提取 18 个纯方法。实际运行作者的格式化、切块、余弦检索、重排解析、选择和展示函数。没有实例化远程客户端。[配置中的 LoCoMo 覆盖项](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/config/systems/rag.yaml#L12-L51) 与论文配置的关键参数一致。上述模块和配置及原始加载器均与固定提交的 GitHub 原文件逐字节校验。
3. 每段历史用作者的日期与说话者格式，先拼接成一篇文档，再按 GPT-4 的 cl100k_base 编码。窗口 256，重叠 32，步长 224，尾块止于末尾。[切块及轮次映射](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/adapters/rag_adapter.py#L1483-L1638) 保存窗口和原发言的半开区间。保留 AMB 的会话标识与会话时间。将现有 1226 处图片描述按[原加载器](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/core/loaders.py#L266-L312)的格式放到文本前。冻结历史缺少原始图片 URL，且无逐条插值时间，因此无法保证序列化逐字节等同作者原版。
4. [MiniLM-L6-v2](https://huggingface.co/Xenova/all-MiniLM-L6-v2/tree/751bff37182d3f1213fa05d7196b954e230abad9) 量化 ONNX，单条上限 256 个自身 tokenizer 的 token，均值池化后归一化。[作者余弦排名](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/adapters/rag_adapter.py#L955-L984)只在当前会话内取至多 128 窗。编码截断只影响候选排序，重排仍读取完整原窗口。
5. [BGE-reranker-v2-m3](https://huggingface.co/onnx-community/bge-reranker-v2-m3-ONNX/tree/6f5ff65298512715a1e669753bc754d2bc8f367b) 量化 ONNX 对每个“问句、窗口”配对打原始 logit，单对上限 512。分值未校准，不能与 Cohere 直接比较。每题全部候选均计分，沿用[作者解析与固定 Top-15](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/adapters/rag_adapter.py#L1261-L1333)。[展示阶段](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/adapters/rag_adapter.py#L1655-L1748) 扩展到涉及的完整发言，保留重复轮次、重排次序和作者原有的 Memory 标头。

## 实验记录与复算

- 18:29 起核查论文、作者仓库和本地依赖。使用合成短句测量 CPU 配置。另一个小型重排器的静态权重下载已中止，隔离于 unused-aborted，未加载。首轮脚本预检在首条排名生成前停止，修正静态检查后冻结源码。
- 18:33 启动正式运行。单路 CPU，MiniLM 使用两线程，BGE 使用四线程，二者串行。离线、禁用外部模型。每题原子落盘，已存题目校验哈希后跳过。模型、输入、脚本指纹或参数变化时拒绝混用。
- 工作树根目录下运行以下命令。第一条恢复或生成，第二条只读取并重建展示文本，无需模型推理。需要本地 Mini700、已锁的 `lab/assets`、作者源码与可用的 cl100k_base 缓存。精确包版本及哈希见 spec.json。

```sh
.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/rawrag140.py
.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/rawrag140.py --verify
```

工件根目录为 `.kokoro/benchmarks/hsops/rawrag140/`。以 `receipt.json` 指向的文件为准。每题 `rows/<sha256>.json` 保留全部候选的原始窗口编号、起止 token、起止轮次、两阶段排名、分值、耗时和输入指纹。`context.json` 是题号到作者原生记忆纯文本的映射，无答案或读者提示。`text-only.json` 对应相同的 15 段正文，省略 Memory 排名和分数标头，仅供检查。

## 结果与边界

10 段历史合计 1124 个窗口，单段 69–132 窗。按题重复计算有 16017 对问窗组合，实际按 128 上限有 15900 对进入重排，约 99.27%。其中 99 题所有窗口都能进入重排。另 41 题总共只剔除 117 对。这个数据规模更能检验交叉编码重排和阅读，难以识别向量召回的候选筛选能力。展示还包含余弦分数，不能据此断定嵌入完全没有影响。

| 冻结结果 | 数值 | 解释 |
|---|---:|---|
| MiniLM 发生截断的窗口 | 1071 / 1124 | 原窗口按 cl100k_base 切分，MiniLM 的 tokenizer 和特殊 token 不同 |
| BGE 发生截断的问窗对 | 0 / 15900 | 重排仍可见原始窗口全文 |
| 重排后首位改变 | 96 / 140 | 两阶段 Top-15 平均交集 6.39，只有排序变化的证据 |
| 展示的发言次数 | 14468 | 按题统计，有 1008 次为前面窗口已展示的发言 |
| 原生记忆文本 o200k_base 长度 | 平均 4845.53 | 中位 4851，最短 4531，最长 5117。若限制 4096，140 题都会截断 |
| 去掉每段的分数标头 | 平均 4447.18 | 保留原有日期、发言和对话头部 |

19:08 完成。首题和末题落盘时间分别为 18:34:07、19:08:14。逐题累计向量构建与检索约 12.15 秒，重排及候选解析约 2045.55 秒。CPU 负荷有波动，未包括模型载入、展示、答题或评分；不能当作线上交互延迟。

双重验收中，主脚本 `--verify` 依据冻结分数和原始窗口复原展示。另用本地 `rawrag140_audit.py` 独立从历史、白名单字段和分数重建所有窗口、轮次区间、排序及两份输出，未导入作者的适配器或本次检索脚本。结果 140/140 全文与指纹一致。未重复推理来验证模型数值。主输出 SHA-256 为 `0f637868e4c67c8667e701ecd0f285e132efee6bcba4bb60b00801956253c738`。独立复算命令如下，统计保存在同目录的 `audit.json`。

```sh
.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/rawrag140_audit.py
```

下一步可预先固定展示长度与读者，使用同一逐题证据表将重排 Top-15 与仅余弦 Top-15 配对比较。再在长历史面板检验候选覆盖明显变窄时，结论是否仍成立。只靠本次检索无法推断回答质量或跨会话写入、过期、纠错能力。
