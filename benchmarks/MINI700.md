# Mini700 · Clean Codex × Memory 操作手册

[实验主表](http://127.0.0.1:8792/leaderboard/) · [实验协议](http://127.0.0.1:8792/leaderboard/?view=protocol) · [结果与复算](http://127.0.0.1:8792/Notes/Mini700Result.md)

## 1　一次运行

在 kokoro-memory 工作树根目录执行。已准备好的工作树使用以下命令。首次运行需要本机 Codex 登录。已有有效记录会先核对摘要并复用。不会自动向外发布或登记定时任务。

```sh
./benchmarks/mini700 run
```

默认及硬上限均为 16 个共享模型请求槽，从 12 路开始逐步增加。要限制并发量，可用 `./benchmarks/mini700 run --workers 8`。实际并发受网络、服务吞吐和排队影响。每个请求使用独立临时 App Server，服务端返回的用量与时延单独记录。处理长文本时不要同时开多个独立运行器。相同实验使用文件锁防重入。一次运行依次完成准备、2,100 次作答、答案封存、评分、离线复算和本地报告。成功补测的请求复用最后一份有效输出，同时保留首试状态。

### 单独执行各阶段

| 命令 | 行为 | 产生模型请求 |
|---|---|---|
| `./benchmarks/mini700 help` | 列出操作 | 否 |
| `./benchmarks/mini700 prepare` | 从锁定公开数据重算题单和本地召回，核对已有文件 | 否 |
| `./benchmarks/mini700 infer` | 只补缺失的推理请求，生成 answers.json | 仅缺项 |
| `./benchmarks/mini700 judge` | 只读冻结答案，生成或恢复 judge-v1 | 仅缺项 |
| `./benchmarks/mini700 io` | 核验两个阶段的原始帧和逐次请求记录，输出 exchange.json | 否 |
| `./benchmarks/mini700 status` | 统计已完成、缺失、失败、token 和并发 | 否 |
| `./benchmarks/mini700 verify` | 用缓存重放两阶段，独立重建提示、重算分数 | 否 |
| `./benchmarks/mini700 inspect beam 6_abstention_1` | 打印一个公开问题的三组回答、判分依据和请求编号 | 否 |
| `./benchmarks/mini700 test` | 临时目录中模拟请求，检查断点、篡改、缺答案、重判和去重 | 否 |
| `./benchmarks/mini700 export` | 独立校验 v1，更新本地主榜汇总，不生成版本快照 | 否 |
| `./benchmarks/mini700 check` | 重算并核对网站数字 | 否 |

### 哪些情况需要重新运行

- **中断**。再次执行同一条命令。先校验清单和缓存。已经写入有效收据的请求不重发，尚未落盘的在途请求可能需要重发。已封存的阶段如丢失收据，需从备份还原，不自动重新调用。请用 status 看进度，避免用并发启动多个脚本的方式扩容。
- **怀疑加总错误**。运行 verify，依据原始输出重新计算。脚本发现摘要不符、缺少请求、覆盖不足、跨版本混用会退出，不自动付费补跑。
- **重判**。先核对 answers.json 的 digest。执行 `./benchmarks/mini700 judge --revision audit2` 会产生一批新的判分调用，仍使用原答案。再执行 `./benchmarks/mini700 verify --revision audit2`。新名字默认重复当前评分规则。改量规时需在新版本中同时修改评分器和独立校验，登记变更点。只有 v1 可直接写主表。
- **改变问题、记忆内容、Reader 或提示**。复制实验定义建立新版本。原题单、缓存和归档保留。禁止跳过摘要校验或针对低分请求选择性重试。
- **失败**。技术失败最多补一次。连续错误达到保护阈值、认证问题、额度问题或无效结构会停止。检查本地收据的错误类别和会话日志。两次均失败的题按零分计并报告失败。脚本的重试次数指独立调用次数，服务自身的底层重连无法逐次观测。

## 2　抽样与代表性

目标量是五个切分分别算题均分，五组各占 20%。每组 140 题，合计 700 题。若希望估计随便从 5,032 题抽一道的正确率，应按各组总题数另加权。不要把两种估计混在同一列。

| 数据切分 | 全集题数 | Mini | 覆盖历史 | 其中使用 Dev 同一历史的题数 | 最大题型占比偏差 |
|---|---:|---:|---:|---:|---:|
| LongMemEval-S | 500 | 140 | 140 | 0 | 0.29 个百分点 |
| LoCoMo 10 | 1,540 | 140 | 10 | 93 | 0.32 个百分点 |
| PersonaMem 32K | 589 | 140 | 37 | 79 | 0.38 个百分点 |
| BEAM 100K | 400 | 140 | 20 | 82 | 0.00 个百分点 |
| LifeBench EN | 2,003 | 140 | 10 | 140 | 0.19 个百分点 |

1. 预先排除 Dev 的 68 个题号。按全集题型比例分配 140 个名额。先取整数，余下按小数部分从大到小补齐，相同余数按题型名称排序。
2. 每个题型内部随机打乱用户顺序和各自题序，拼接成按用户分块的列表。使用一次随机起点和固定间隔系统抽样，减轻同一用户的问题扎堆。
3. 候选种子固定为 0 至 127。最小化用户题数对全集占比目标的绝对偏差和，另加两倍的拒答后缀或选择题结构数量偏差。仅 LongMemEval-S 和 LifeBench EN 使用该附加项。目标相同取最小种子。锁定种子依次为 6、127、69、24、116。整个选择过程不使用正确答案、检索结果或历史得分。
4. 冻结后单独检查旧 Hindsight 归档。归档的五组等权分由全集 83.62 变成样本 82.97。该检查只验证一组历史结果，不作为新分数或调种子的依据。题号隔离仍允许同一用户被看过，394 道题共享开发历史，不能声称跨用户独立泛化。
5. 题单摘要、源 Git 对象编号、各组配额和源文件摘要保存在 `benchmarks/mini700.lock.json`。事前设计为 `benchmarks/MINI700_PLAN.md`。正式面板和旧检索 mini-v1 分开。

## 3　推理与评测如何隔离

**推理**。读取 blind.json 的问题、最小日期和说话者信息、该方法证据。Reader 使用 Codex CLI 0.180.0 对应的 App Server、gpt-6-luna high、独立空目录和临时线程。禁用个人记忆、工具、MCP、项目提示、网络检索与历史注入。baseInstructions 与 developerInstructions 为空。按题型复用 AMB RAGMode 和 build_rag_prompt。输出保留 answer 或 choice 及 reasoning 字符串，后者只允许简短公开证据或空串。无需内部思维过程。传给裁判的只有题目、判分依据和最终回答。

**裁判**。推理全部落盘且 answers.json 摘要一致才启动。gpt-6.1-sol high 使用相同隔离设置。复用 AMB 的分题型模板、GeminiJudge 评分接口和 BEAM score_result 对应的量规请求。调度层先收集评分请求再并行执行。收集阶段的占位值和上游调试日志不参与计分，原始裁判输出、scores.json 和独立复算为准。相同裁判请求按完整输入和配置去重，避免相同答案被随机给出不同分数。

| 任务 | 正式判分 |
|---|---|
| LongMemEval-S | 类型专用语义裁判，0 或 1 |
| LoCoMo 10 | AMB 语义裁判，保留归档日期提示和完整对话。部分日期早于末段历史，单列风险 |
| PersonaMem 32K | 按选项字母自动核对。检索只用不带选项的问题 |
| BEAM 100K | 本样本每种题型 14 题，343 个细则。每条给 0、0.5、1，先题内取均值再按题平均 |
| LifeBench EN | 使用 AMB 语义评分，保留原选项和时间信息 |

**方法边界**。No Memory 不提供历史，正常答题和判分。KoKoRo 逐题建立独立 AgentRecall 索引，使用 Workspace 默认词法检索、rank、packet、score_packet 与 describe。保留原生三槽每槽 500 字符，默认一次取一个来源，关闭后台复核，不加载任何私库。双人对话按参与者语句处理，PersonaMem 系统段保留原标签并作为历史文本。Hindsight 使用上游归档 context，清除 LongMemEval-S 可能暴露答案位置的 chunk 元数据。没有本地重建图谱和抽取，也没有上游缺失的 raw_response。Memory Tokens 是按 cl100k_base 计的输入记忆正文，包含原生包装。方法内部限制保留，不再统一施加 4K 裁剪。不同证据长度下不能直接声称某个检索算法更优。

## 4　结果目录与证据链

本机目录为 `.kokoro/benchmarks/mini700/`。模型调用和私人配置不提交到 Git。只将脱敏的统计结果、公开题号与校验摘要写入版本库。

| 文件或目录 | 保存内容 |
|---|---|
| 各切分的 history.json、blind.json、gold.json | 历史、证据和单独的评测答案文件。blind 内可查来源、排名、槽位和耗时 |
| sample.json | 抽样覆盖和归档对照 |
| inference/manifest.json | 每个题号和方法对应的上下文摘要、记忆 token 和调用键 |
| inference/calls/ | 每次请求的输入摘要、模型、结构、尝试状态、结构化输出、用量和隔离回执 |
| answers.json | 全部结构化输出提取的终答、证据摘要和调用键，独立于裁判 |
| judge-v1/manifest.json | 绑定 answers.json 摘要，每题关联有序的判分请求 |
| judge-v1/calls/ | 每条判分、简短理由、耗时与用量 |
| judge-v1/scores.json | 每题得分、异常标志、推理和裁判调用键 |
| judge-v1/ledger.csv | 每题每方法一行。以 suite、qid、method 联接答案与分数，reader 和 judge 指向收据 |
| judge-v1/report.json | 五组得分、配对增益、区间、改好改差、时延、token、摘要和版本 |
| 各阶段 start.json、sessions.jsonl、throughput.jsonl | 初次启动、后续会话和吞吐窗口，支持识别调度调整 |

### 原始请求与响应

从 2026-12-29 17:28:57 的判分恢复批次起，按阶段、调用键和尝试编号保存原始 Codex App Server 消息。每次发送前记录完整 turn/start 帧，接收时保存未经重新序列化的最终 agentMessage 事件，解析前的回答位于 params.item.text。仅保留实验任务和可见回答。凭据、其他会话、隐藏推理和内部服务端 HTTP 流量都不在记录范围内。没有成功事件时不伪造响应。异常类别和尝试顺序保留在 calls 下。

- `raw/<调用键>/<尝试号>/request.json` 与 `response.json` 保存原始帧。文件仅当前用户可读写，未加入网页或 Git。未完成的孤立帧禁止覆盖，恢复前应单独核查。
- `exchange/<调用键>/<尝试号>.json` 统一保存输入正文、模型、输出结构、返回字段、收据和原始帧摘要。两阶段的 `exchange.json` 分别记录索引与总摘要。
- 首轮早期 2,100 个读者请求、598 个成功的裁判请求和 118 次失败早于原始帧记录。按冻结模板重新渲染输入并核对 SHA-256，标为 reconstructed。早期成功响应只存解析后的公开字段，标为 decoded。原始排版、线程编号和失败响应正文不可恢复。缺失响应标为 unavailable。后续批次以 original 标识原始帧，核查输入和实际返回，不用重发请求弥补缺失。
- 首轮早期推理和判分的调度上限分别到过 52、60 路。服务集中失败后暂停，随后按新的 16 路上限恢复。早期和当前时延不可当作同并发测量。前两段调度代码分别见 51c5731 和 d78ae38，判分首次启动复用后者的在内存代码。初版 start.json 的 code 字段记录当时磁盘文件摘要，阶段之间有脚本维护，后续改为进程启动时计算。锁定的输入、模型、输出字段和打分规则未变。

**复算口径**。主榜按有效回答得分和最终技术失败零分计算。报告另外给出按各题型全集占比重新加权的分数。对每个基准分别按历史整簇有放回抽取，保留三个方法同题配对，重复 5,000 次。各组差值等权合并，取第 2.5 和 97.5 百分位。该区间只描述当前样本聚类波动，不能代表模型重复运行、裁判变化或其他数据集的不确定性。BEAM 部分分增加和降低均按一次计。用量仅含有效回执，不把历史存档建库成本算作本次调用。延迟记录从 turn/start 至有效终答，受并发队列影响。

## 5　重建环境和更新网页

现有研究机已准备好依赖。新机器使用隔离的 Python 3.12 环境、Git、uv 和相同的项目版本。以下操作仅用于空实验目录。首次获取公开仓库和 tokenizer 需要网络。请勿复制账号凭据，模型调用使用本机正常登录。

```sh
set -eu
D=.kokoro/benchmarks
B=$D/alignment
A=$D/hindsight-review/amb.git
S=9905feb48f7f0a820629ac06a88b75ecfef77b7f
T=f98e7c5a78f61a1f63fbfde71189f4d21dfcfbf2
URL=https://github.com/hindsightai/agent-memory-benchmark
mkdir -p "$D/hindsight-review" "$B"
git init --bare "$A"
git -C "$A" remote add origin "$URL"
git -C "$A" config remote.origin.promisor true
git -C "$A" config remote.origin.partialclonefilter blob:none
git -C "$A" fetch --filter=blob:none origin "$S"
git -C "$A" archive "$S" src/memory_bench uv.lock pyproject.toml | tar -xf - -C "$B"
git init "$B/lineage"
git -C "$B/lineage" remote add origin "$URL"
git -C "$B/lineage" fetch --filter=blob:none origin "$T"
uv venv --python 3.12 "$B/env"
P=$B/env/bin/python
uv pip install --python "$P" -r benchmarks/mini700-requirements.txt
"$P" -B benchmarks/mini700_setup.py
./benchmarks/mini700 prepare
./benchmarks/mini700 test
```

更新榜单时先运行 verify，审核逐题异常，再执行 export。使用 `node benchmarks/check_leaderboard.cjs` 验证浏览器交互。当前研究机保存版本使用 `python3 -B benchmarks/board_versions.py --save 'Mini700 结果与评测版本'`，还会复核既有各版实验，本机需备齐对应历史收据。完成后执行 `python3 -B benchmarks/board_versions.py --check`。

[AMB 固定源码](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f) · [模板核对版本](https://github.com/hindsightai/agent-memory-benchmark/tree/f98e7c5a78f61a1f63fbfde71189f4d21dfcfbf2) · [RAGMode](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/modes/rag.py) · [Rubric 实现](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/beam.py)
