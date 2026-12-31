# Clean Codex × Memory 的长历史面板

从 [AMB 固定提交 9905feb](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f) 重建题目、历史和 Hindsight 已保存的返回文本。两组数据都可用于同题换读者。这里没有运行模型、重建 Hindsight 索引或复现原作。

| 面板 | 公开题数 / 文档数 | 选题 / 独立历史 | 每题历史单元 | Hindsight 上游模式 | 本地计分入口 |
|---|---:|---:|---:|---|---|
| [BEAM 100K](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/data/beam/100k) | 400 / 170 | 12 / 12 | 200–392 个发言 | [single-query](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs/beam/hindsight/single-query/100k.json.gz) | 30 项要求，先逐题取均值 |
| [LifeBench EN](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/data/lifebench/en) | 2,003 / 3,605 | 12 / 10 | 3,251–15,672 个事件 | [rag](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs/lifebench/hindsight/rag/en.json.gz) | 4 道单选、8 道开放或拒答题 |

## 冻结与重建

从项目根目录运行 `python3 -B benchmarks/matrix_long.py`。需要已缓存的 AMB Git 仓库 `.kokoro/benchmarks/hindsight-review/amb.git` 和同目录模块 [codex_amb.py](codex_amb.py)。脚本核对固定提交的 Git 对象、问题与参考答案的一一对应及所有返回文本的非空性。相同输入可重复校验，已有文件发生变化则停止。变更抽样、分句或版本时请另立新版保留此版。

在 [matrix_long.py](matrix_long.py) 中先从完整题库抽题，再连接返回文本。分别按 `question_category` 和 `category` 的名称升序轮转，每轮每组取一题，组内优先本面板尚未抽过的 `user_id`，同优先级按 `sha256(utf8("matrix-v1/" + suite + "/" + qid))` 升序。suite 取 `beam` 或 `life`。不依赖参考答案、命中、上游得分或返回长度。BEAM 覆盖十类，其中 abstention 和 contradiction_resolution 各两题。LifeBench 覆盖五类，其中 information-extraction 和 multi-hop 各三题，其余各两题。两题共用历史时，应按历史聚类报告不确定性。此分层小样本不能估算全榜名次。

每个面板在 `.kokoro/benchmarks/matrix/{beam,life}/` 留下三份本地文件。

- `blind.json` 按原题 ID 连接。模型只接收问句与对应方法产出的证据。**禁止把外层 ID 传给模型**，BEAM 的 ID 含题型。检索用 `query`，回答用 `question`。LifeBench 保留原题选项，回答时附最后会话日期，已核实与同人文档最晚时间相同。所有方法使用同一问题。上游 `results[].context` 原样写入 `context`，未复制模型回答、评审结果、参考答案或 `gold_ids`。24 份文本交叉核查未见样本 ID 或分组名，`category` 字样仅见普通对话与财务表格。检索结果含有答题事实本就属于任务证据。
- `key.json` 单独保存 `gold`、`group` 和聚类键 `cluster`。只在回答完成后评分。BEAM 五题无单一参考答案，仍有逐项 `rubrics`。LifeBench 仅单选题带 `letter`。
- `receipt.json` 记录压缩源的路径、Git OID 和 SHA-256，附上游运行配置、抽样分布和本地脚本、盲题、评分键的 SHA-256。两次重建已逐字节核对。BEAM 与 LifeBench 的收据 SHA-256 分别为 `6c5310bdaf9a4767f5131b55412fbe1a7559583a893f281c10ea787a4d27909d` 和 `7f2b6f5d171e281614d73767f43245314f17a8b1e737c2733b3c96d1c07e4e26`。

## 历史范围与计分

本地历史完全取自该 `user_id` 的 AMB 文档，按原文件顺序拼接，绝不用标注证据选文档。[BEAM](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/beam.py#L213-L334) 保留原始日期锚点、Turn 序号、角色和多行正文，每人序号须从 0 连续。LifeBench 每个事件保留会话时间、dia_id、说话人和原文。[上游 LifeBench 代码](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/lifebench.py#L250-L297) 中的 gold_ids 仅标记支持会话。

[AMB 的 BEAM 连续评分](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/beam.py#L700-L786) 对每项要求独立取 0、0.5、1，每题先求均值，之后各题等权。event_ordering 中的裸主题按上游转成 “LLM response should mention” 要求，因此得分高也不能直接推断顺序完全正确。不能用上游二值 correct 计数替代连续得分。全量上游存档的 12 个排序分数与该公式不符，见[五组存档核对](MATRIX_UPSTREAM.md)。[LifeBench 上游裁判](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/lifebench.py#L186-L233) 对所有题使用宽松语义二值评判。如果本地单选采用 A–D 字母判分，须注明收紧了判据，其中一道有明确无法回答选项。

上游 `ingested_docs` 分别记为 6 和 2,877，低于打包文档数。[AMB runner 的续跑逻辑](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/runner.py#L290-L405) 可以复用已有结果，只对新写入的文档累计，因此这些计数既无法确认缺失文档，也无法证明上游与本地索引完全相同。上游上下文的构建成本、写入延迟、召回耗时均不能当作本地实测。
