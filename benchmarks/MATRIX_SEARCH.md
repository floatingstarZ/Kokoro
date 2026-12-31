# matrix-v1 盲检索记录

2026-12-29，协议见 [MATRIX_PLAN.md](MATRIX_PLAN.md)。这一步只产出原始历史的排序索引。没有调用答题模型、加载金标或根据答题表现调整任何参数。完整的 KoKoRo 写入、Luna 复核与纠错不在本次测量范围内。

## 数据边界

[检索脚本](matrix_search.py) 接收已冻结的 `blind.json`。按题独立排序，检索只传 `query` 和 `history`。题号仅用于关联记录。不额外拼入 `question` 或上游返回的 `context`。PersonaMem 的检索问句已移除选项。[LifeBench 构建器](matrix_long.py#L162) 保留 AMB 原始 `query` 自带的 A–D 选项，三种本地方法均可见，未传正确选项标记。时间、说话人、分段沿用面板构建器的处理。每题至多 5 个不同的零基索引，未满不补。返回的单元保留全文。[阅读器](matrix_reader.py) 再用两个换行按排名拼接，按 o200k_base 取前 4096 token。即使排名长度相同，单元长度也会影响实际读到的证据量。

- **BM25** 沿用 [reproduce.py 的 bm25](reproduce.py#L34)。以单个空格拆词，BM25Okapi 默认参数，按 NumPy argsort 逆序取前五。大小写、标点、并列顺序均保留原实现。
- **KoKoRo Workspace** 沿用 [mini.workspace](mini.py#L32) 调用的 [retrieval.lexical](../src/kokoro/memory/retrieval.py#L32)。每题新建 AgentRecall 内存索引，关闭向量，重要性与新近性权重均为零，沿用源码的分词和长历史筛词。只测试本地词法检索路径。
- **Dense MiniLM** 复用 [Encoder 与 raw](lab_methods.py#L178)，[Xenova/all-MiniLM-L6-v2](https://huggingface.co/Xenova/all-MiniLM-L6-v2/tree/751bff37182d3f1213fa05d7196b954e230abad9) 的量化 ONNX。CPU 推理，单字符串编码，含特殊 token 至多 256，均值池化后归一化。调用 [RAW-RAG 的 cosine_similarity](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/adapters/evermemos/stage3_memory_retrivel.py) 做精确余弦相似度计算，并列按原索引稳定排序。本地仅复用该函数。跨题仅在同一面板的进程内缓存完全相同字符串的向量，各题候选范围不共享。

## 复用及复算

在工作树根目录运行。需要本地面板、`extensions.lock.json` 对应的 MiniLM 与 RAW-RAG 资产、已配置的 bench 环境。运行时禁用联网。Python 3.12.13、NumPy 1.26.4、rank-bm25 0.2.2、agentrecall-db 0.2.0、onnxruntime 1.32.0、tokenizers 0.22.2、scikit-learn 1.8.0。

```sh
py=.kokoro/benchmarks/lab/bench/bin/python
"$py" -B benchmarks/lab_sources.py mini-lm RAW-RAG
"$py" -B benchmarks/codex_replay_search.py
"$py" -B benchmarks/matrix_search.py replay --arms dense
"$py" -B benchmarks/matrix_search.py long locomo beam life --arms bm25 workspace
"$py" -B benchmarks/matrix_search.py long locomo beam life --arms dense
```

PersonaMem 32K 的盲输入、BM25、Workspace 沿用 `.kokoro/benchmarks/codex-lab/replay/`，其余排序放在 `.kokoro/benchmarks/matrix/{panel}/search/`。每臂生成 `{arm}.json` 和 `{arm}.receipt.json`。收据记录盲输入文件、依赖与脚本指纹、逐题耗时及输出 SHA-256。再次运行优先检查已有记录，输入或依赖不符会中止。对已有排名追加 `--repeat` 可逐题重算校验，不覆盖旧结果。需要重放旧版 PersonaMem BM25 与 Workspace 时使用上面的旧脚本。脚本与资产版本发生变化时，需留存旧面板和收据并另立版本。

### 本次验收

五组共 68 题，15 个面板与方法组合，包含沿用的 2 个旧组合。逐一核对了盲输入、源码、输出 SHA-256 以及收据中的题号与数量。204 份排序均含 5 个不同且范围有效的索引，共 1020 个位置。重复启动的缓存检查全部通过。额外在内存中模拟了缺题、重号、超长、负索引、越界、布尔索引和输入指纹变化，均被校验拒绝。没有重复调用模型验证数值稳定性。

## 检索阶段诊断

通过关闭 MiniLM tokenizer 的截断与填充，逐条以 `len(tokenizer.encode(text).ids) > 256` 计数。单位数按题累加，跨题重复历史会重复计数，68 条 query 均未触发截断。这个统计只衡量编码长度限制，不能判断丢掉的部分是否恰好含有必要证据。BEAM 与 LongMemEval 的编码截断比其他套更常见，建议后续单列分块编码对照，保持原始候选和读者预算不变。

| 面板 | 题数 | 历史单元 | MiniLM 编码截断数 | BM25 秒 | Workspace 秒 | Dense 秒 |
|---|---:|---:|---:|---:|---:|---:|
| LongMemEval-S | 12 | 7703 | 2711 | 0.233 | 0.629 | 77.127 |
| LoCoMo | 12 | 6900 | 0 | 0.038 | 0.259 | 13.819 |
| PersonaMem 32K | 20 | 3431 | 128 | 0.098 | 0.422 | 24.094 |
| BEAM 100K | 12 | 3464 | 1771 | 0.228 | 0.382 | 42.151 |
| LifeBench EN | 12 | 154249 | 673 | 2.760 | 11.813 | 575.177 |

秒数取各自收据的 total_seconds。包含该面板索引构建与查询，不含输入文件读取、依赖校验和答题。Dense 含模型初始化和编码，缓存命中后的相同文本无需重复编码。各面板可并行运行，旧版两项来自历史运行，不据此比较线上延迟或存储成本。

## 阅读预算核对

独立按 `len(tiktoken.get_encoding("o200k_base").encode_ordinary(text))` 检查裁剪前的文本。每格为超过 4096 token 的题数。前三列使用各自 Top-5 整段拼接，最后一列使用盲输入中的上游返回文本。统一的是证据 token 上限，实际输入长度和上游检索开销并不相同。

| 面板 | BM25 | Workspace | Dense | Hindsight 上游回放 |
|---|---:|---:|---:|---:|
| LongMemEval-S | 0 | 0 | 0 | 12 |
| LoCoMo | 0 | 0 | 0 | 12 |
| PersonaMem 32K | 0 | 0 | 0 | 20 |
| BEAM 100K | 0 | 1 | 1 | 12 |
| LifeBench EN | 0 | 0 | 0 | 12 |

LoCoMo 的 BM25、Workspace、Dense 每题平均仅用 223、251、275 个证据 token，而 Hindsight 的每条回放都要截断。若要分辨检索器的贡献和多读材料的贡献，下一版宜预先固定多档 token 上限，各方法分别记录实际使用量，保持题单和阅读器一致。
