# 研究基建 · 第二轮

**[Memory Leaderboard · HTML 总榜](http://127.0.0.1:8792/leaderboard/)**　[展开全部指标](http://127.0.0.1:8792/leaderboard/?view=all) · [离线页面](leaderboard/index.html) · [维护与验收](LAB.md#html-总榜维护--2026-12-29)

2026-12-29，保留 mini-v1 原锁与分母。先在独立环境复核 P0 和原始实验，再验证 P1、P2 源码及本地可运行部分，随后运行统一组件对照和 P3 门控实验。先前所有小样本均为开发集。每套榜单单列，只回答对应层次的问题。

## 运行前约定

- P1 依次查 Mem0 的公开判分和本地 infer=False 路径、Zep 开源 Graphiti 的融合、A-MEM 的向量检索、LightMem 的 Qdrant 检索。P2 依次查 SimpleMem 的优先合并、Hindsight 的两路融合、MemOS 的无结构加权余弦、RAW-RAG 的余弦候选加本地重排。不能运行原系统时只给实际执行的检索部件做适配实验。原模型、提示、索引和读者不全同的结果不进入论文复现栏。
- 输入为 mini-v1 公开问句和同一份历史原文。按历史独立建库，只读检索，最多 5 条，全部标注来源都命中记 1。未返回、异常、超时记 0，不剔除。S 按开发池比例加权，LoCoMo 5 段各 12 问等权。遇到不齐的运行或摘要变化拒绝发布分数。
- 统一表示为量化 all-MiniLM-L6-v2，取前 256 个模型 token，均值池化与归一化。固定稠密及 BM25 前 10。RRF 分别用 Graphiti 与 Hindsight 默认常数。SimpleMem 取 3 条语义再按 BM25 补，禁用结构化通道。Mem0 加、查采用本地向量，未装 fastembed、spaCy，无抽取、无服务端。跨模型重排用量化 bge-reranker-v2-m3，最多 512 token。不同组件共享编码与分数，只比较覆盖和逻辑调用数，不能把热缓存时间作为独立运行时延比较。
- P3 开发假设，稠密与 BM25 首位相同时跳过精排，其他查询精排稠密前十。若与全部重排相比任一库 All@5 下降超过 3 个百分点，或合计少算不足 20% 的问句与文档对，就拒绝作为默认策略。使用同一前十缓存按条件回放，另列从不重排的消融、正反翻转与按历史配对的重采样区间。若效果小或仅 5 个对话簇，保留为诊断。无首创或生产收益声明。

## 2026-12-29 验收结果

**日常回归用 108 问。** 第一层比较证据检索，第二层核查材料是否足以改变回答或行动。不要把数据结构校验、公开判分复算、组件适配和完整系统复现混在一张表。运行时不接入 KoKoRo 服务、个人记忆、外部 API 或真实工具。

|基准与任务|当前阶段|入口|
|---|---|---|
|LongMemEval-S cleaned、LoCoMo|同一 48 + 60 问，三条 P0 基线和下表的组件对照。原始 M 的 BM25 复算另列|[P0 与校准](LEADERBOARD.md) · [P1/P2 方法卡](METHODS.md)|
|12 月新加 Kinmem、DSH-Twin、Memory Sharing|时点检索、中文要点覆盖、隐私与误拦对照。小样本与全量交叉检查|[12 月专项](RECENT.md)|
|BEAM 100K、MemoryAgentBench、PersonaMem-v2|20 段历史 66 问，规则与证据基线。BEAM 开放问答待评|[问答接口](QA.md)|
|DC-Bench RetailDesk、My Mom Is Not Your Mom|136 条小样本和 1,780 条完整输入已验配对与评分，未测模型|[配对测试](PAIRED.md)|
|Cognoscenti、GroupAssistBench|按时间与权限导出。与两套主数据一起检查盲输入及评分器|下文 blind.py|
|NAMR|按 4 条容量、先保留后出题，12 个开发场景，288 问|[保留任务](NAMR.md)|
|Drift、AgentForgetBench|18 个规则任务已核验，完整求解未跑。官方遗忘合成开发集 9 组 × 5 种策略已执行|[生命周期](LIFECYCLE.md)|
|LongMemEval-V2|保留 451 题索引，未接轨迹和截图|[快照范围](README.md)|

### 检索组件，按相同排名合并

实验 r3、r4 各自重建 53 个历史索引。下表为 All@5，单位为百分比。括号为原始命中数，S 的加权百分比与直接除法不同。修正补位后重新执行，两批每个问题的前五、候选池与门控决策一致，异常为零。

|方法与改编口径|S 48 问|LoCoMo 60 问|
|---|---:|---:|
|统一余弦 · Mem0 本地纯向量、A-MEM 检索器、LightMem 查询、MemOS 无权重相似度及 RAW-RAG 召回|87.14（42）|25.00（15）|
|Graphiti 默认 RRF，输入为共享两路前十|85.21（41）|33.33（20）|
|SimpleMem 优先去重辅助函数，先取三条语义|87.16（42）|33.33（20）|
|Hindsight 默认 RRF，仅语义、BM25 两路|87.27（42）|30.00（18）|
|RAW-RAG 本地改编，前十全重排|89.22（43）|28.33（17）|
|P3 两路首位一致时跳过重排|89.22（43）|26.67（16）|

**判断**　四个不同工程路径在 108 问的前五顺序完全相同。固定原文、编码器和余弦距离，禁用各自的构建、图推理和演化后，系统间的许多差别消失。不能据此比较完整记忆系统。原始问答、算力和复现缺口详见方法卡。LoCoMo 对照中先前的 Workspace 词法基线仍达 22/60，值得保留。

**P3 只保留为候选。** 同一精排结果回放，跳过 S 的 230/480 和 LoCoMo 的 50/600 个候选打分，合计少 25.93%。S 逐题 All 命中无变化。LoCoMo 改对 0、改错 1，下降 1.67 个百分点。点估计满足预设筛选阈值，但 4,000 次按对话配对重采样的 95% 百分位区间为 −5 到 0 个百分点，包含超出容忍范围的下降。S 各题差均为零，区间退化为零不能推断未来等效。没有线上变更，未把省下的候选打分次数当作费用或延迟实测。后续在未用于选题的对话上验证。

**故障记录**　r1、r2 使用的分词器默认补齐至 128，平均池化错误地包含补位。两次诊断全部作废。本机保留原始回执。r3、r4 关闭补位并检查 attention mask、输出长度及向量范数。更新方法或条件须另开运行编号，不能借旧成绩。

## 从新环境启动

仓库根目录使用 Python 3.12。首轮只下载锁内公开材料，默认其他阶段均离线。编译调用的上游函数按提交和内容摘要固定，执行前检查源码。隔离用临时数据库和网络连接检查，不能把 Python 的网络检查当作系统沙箱。对外部不可信代码使用独立受限进程，不交付评审目录。只在本机使用研究材料，遵守各上游许可。

```sh
D=.kokoro/benchmarks/lab
P="$D/bench/bin/python"
test -x "$P" || uv venv --python 3.12 "$D/bench"
uv pip install --python "$P" -r benchmarks/lab-requirements.txt
# 仅缺少公开材料时
"$P" -B benchmarks/lab.py fetch
# 环境、数据、方法检查，随后低成本复测
"$P" -B benchmarks/lab.py check
"$P" -B benchmarks/lab.py quick
# 所有专项面板与盲测接口
"$P" -B benchmarks/lab.py panels
# 新运行编号独立重建，已存在且摘要一致的历史会续跑
"$P" -B benchmarks/lab.py compare --run trialA --repeat trialB
# 仅读取组件回执重新评分，并与已有校准缓存核验 P0
"$P" -B benchmarks/lab.py verify --run trialA --repeat trialB
# 以上离线阶段统一验收（不包括独立论文复算）
"$P" -B benchmarks/lab.py all --run trialA --repeat trialB
```

独立复算原始 S/M 请按 [MINI.md](MINI.md) 准备两个原始文件，再运行 lab.py replay。它会重新生成开发池校准缓存。下载主数据与复算旧论文是独立步骤。

每步有超时上限（默认 1,200 秒，可用 --timeout 指定），超出则整个阶段失败，禁止拿缺题运行出榜。检查记录、耗时、日志摘要在 .kokoro/benchmarks/lab/checks/。组件按历史保存至 runs/运行编号/，完整后生成 complete.json。comparison.py 验证来源、环境、样本、题号、排序、配额、每个历史回执与对照批次，输出 summary.json。脚本或包版本变化需使用新编号。

## 从检索进入实际问答

blind.py 在 panels 阶段导出 184 条历史问答，自测空输出全失败、对照答案可回放、无目标不可自动命中。S 共 60 条含 6 道拒答与 6 道无用户目标，LoCoMo 共 70 条含 10 道对抗题，Cognoscenti 24 条，GroupAssistBench 30 条。这里保留双方对话，与检索榜的用户侧会话输入不同。

1. 模型仅接收 public/inputs.json 中单题对应的历史及问题。按记录顺序给出，重置历史状态，禁止直接访问文件系统、候选答案与 judge/。不把其他问题拼给模型，不执行历史中的工具请求。分离存放文件本身不能强制隔离。
2. 按 public/template.json 回填 outputs，显式拒答用 `<ABSTAIN>`，超时或异常用 null。运行 `"$P" -B benchmarks/blind.py --score "$PREDICTIONS"`。模板和材料在 .kokoro/benchmarks/lab/blind/。更换基准或缺少键时拒绝评分。
3. 常规题的本地精确匹配只统一大小写与空白，另计误拒答。GroupAssist 送人工复核，不给开放答案自动打满分。BEAM 等其他任务使用各自协议。接入新系统时登记方法提交、依赖、模型和裁判、上下文上限、建库和查询成本、逐题耗时及异常，再决定能进入哪个对照组。

## HTML 总榜维护 · 2026-12-29

主入口为[检索对照](http://127.0.0.1:8792/leaderboard/)，[全部](http://127.0.0.1:8792/leaderboard/?view=all) 可横向查阅 29 行、32 项指标、150 个值。榜单按单列排名，同分并列。公开文件核对和 Oracle 不排名。保留原有 Markdown 作为分批实验记录。完整系统的端到端复现仍待完成。

首版使用验收批次 `20261229T042817873415Z`、组件批次 `r3/r4` 和扩展批次 `dec1/dec2`。新增两批各 111 问，每题运行同一组九个组件或候选，检查全部题号、排序、预算和覆盖判定。Kinmem 74 问排除六道拒答题，DSH-Twin 37 问使用作者词面约定。连同 LongMemEval-S 48 问和 LoCoMo 60 问，12 种检索配置覆盖四组共 219 问。另有 DSH-Twin 作者基线只跑本任务。四组均为开发诊断，各自的样本与指标不能直接相加。

Mem0 本地直写、A-MEM 余弦、LightMem 向量检索在 219 问的前五条排序完全一致。MemOS 七项分数相同，但至少一题排序不同。共享原文、表示和编码缓存会压缩方法间差异，不能由此比较完整系统。Kinmem 的 Workspace 找齐 4/74，条件重排找到至少一条 44/74。两个指标对应不同问题，结论须带上任务与指标名。

从工作树根目录执行。首次准备环境、固定材料和主榜复跑步骤见研究基建说明。已有验收记录时只需执行末两条。更换代码、数据或依赖时，主榜和扩展均用新批次名。用 `--extensions 名称一 名称二` 指定扩展批次，用 `--validation 批次号` 固定主榜验收。默认读取最近通过且带重复运行的 all 记录。问答、保留和配对等专项取当前工作区相应的固定面板输出，复查旧版应保留当时这些输出。遗忘专项读取 replay，如有原始 dev 输出会逐项对照。

```sh
P=.kokoro/benchmarks/lab/bench/bin/python
"$P" -B benchmarks/lab.py all --run r3 --repeat r4
"$P" -B benchmarks/forget_dev.py
"$P" -B benchmarks/extend_board.py dec1
"$P" -B benchmarks/extend_board.py dec2
"$P" -B benchmarks/leaderboard.py
"$P" -B benchmarks/leaderboard.py --check
node benchmarks/check_leaderboard.cjs
```

页面由 `benchmarks/leaderboard/index.html` 加载同目录样式、交互脚本和脱敏汇总 `scores.js`。维护时更新生成器与页面的方法、列定义，用同一份验证结果生成汇总，禁止手抄分数。仅生成步骤会替换汇总，校验失败则保留既有页面。样本、逐题排序和运行日志留在本机。浏览器验收依赖 Node、Playwright 与 Google Chrome，可追加本机网页 URL 检查服务入口。网页只从本机资料库读取相关笔记，四个静态文件放在一起也可直接打开。

## 表格版本与引用

2026-12-29　[当前表](http://127.0.0.1:8792/leaderboard/) · [v001 原版](http://127.0.0.1:8792/leaderboard/releases/v001/index.html) · [v002 引文版](http://127.0.0.1:8792/leaderboard/releases/v002/index.html)

首版与引文版的成绩文件 SHA-256 一致。v002 给 29 行和 17 组表头补上 28 条去重来源。列组包括重复出现的基准、不同评测条件和公开核对项。点击时间或编号查来源，标题链接打开原文。版本记录可在同一任务下并排打开不同版本，存档内的版本记录截至该次保存。旧版页面与分数固定，外部网址和本机笔记的内容可能继续更新。

**增量维护**　优先核查新基准的原文、数据卡、协议、许可、首发时间和版本。固定样本与分母，先做方法复现审计，再运行可比面板。变更问题集、计分规则、预算或方法实现时须披露差异，必要时分列或另立任务。只有条件一致才解释跨版变化。未跑的格子继续留空。

- 在 `benchmarks/leaderboard/references.js` 维护稳定引用编号。方法按方法键映射，基准按组内第一项指标键映射。新增条目追加编号，不重排已有编号。引用论文的时间取 arXiv 首次提交日，具体版本以原文链接为准。报告方法来源时，明确本机实际运行的组件或改编范围。
- 数据卡、代码提交和本地对照单独标时间。BM25 标所引综述日期，遗忘策略标本次采用的上游实现论文日期。已知的锁定数据或源码从“锁定版本”进入。自研及控制组指向内部记录。
- 更新数据后按上节重算汇总，先检查表格，再冻结一次有说明的版本。页面若只调整展示，沿用已有成绩。保存器拒绝重复快照，按序分配新编号。首页显示最近保存的编号，编辑期间以 `--check` 判定是否与存档一致。
- 同步更新浏览器验收的行列与参考文献期望值。每个版本的前端源码、脱敏汇总、引用表和 `history.js` 一并做本地 Git 提交。不要提交逐题记录和 `releases/` 副本。保留完整提交历史，便于按内容摘要重建旧版。

```sh
# 更新后在仓库根目录执行。说明按实际变更填写。
.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/leaderboard.py --check
python3 -B benchmarks/board_versions.py --save "本版实际变动与可比范围"
python3 -B benchmarks/board_versions.py --check
node benchmarks/check_leaderboard.cjs http://127.0.0.1:8792/leaderboard/

# 换工作树后缺少本机存档时，按 Git 历史和 SHA-256 重建
python3 -B benchmarks/board_versions.py --restore
```

运行时只需本机浏览器。离线访问可打开 `benchmarks/leaderboard/index.html`，在线入口由本机研究库白名单提供。快照仅覆盖表格所需静态文件，复跑实验仍需对应的原始缓存与环境。

## v003 · 2026-12-29

[LongMemEval-V2 分榜](http://127.0.0.1:8792/leaderboard/?view=v2) · [近期方法](http://127.0.0.1:8792/leaderboard/?view=fresh)

新增独立 V2 任务、单选开发对照和原论文 24 项记录。新增 11 月 GrepMem 单次检索、12 月 IMPRINT 稀疏改编和 LongMemOS 公开判分重计。T-MEM、LEDGER、StateGraph 只作原文比较，尚未在本地复现。今后同时登记尚未完成的基准、数据覆盖与缺口。

[V2 实测](V2.md) · [V2 来源](V2_SOURCES.md) · [GrepMem 与 LongMemOS](FRESH.md) · [IMPRINT](IMPRINT.md)

更新前在基准环境内逐项执行 `benchmarks/fresh_method.py`、`benchmarks/imprint.py`、`benchmarks/verify_v2.py --compare mc1 mc2`，再生成和验收 HTML。

## v004 · 研究流程 1.0 与结果溯源

[研究流程 1.0](http://127.0.0.1:8792/leaderboard/?view=workflow) · [基准登记](http://127.0.0.1:8792/leaderboard/?view=benchmarks) · [方法登记](http://127.0.0.1:8792/leaderboard/?view=methods) · [实验证据](http://127.0.0.1:8792/leaderboard/?view=records)

按 HTML 协议执行。维护登记项时更新 references.js 中的 registry，新增分数需关联 provenance.py 中实际输入与证据。原作复现和统一评测分别记录。旧分数无变化。先核验现存记录，适配新任务时使用 run_record.py。新版保存前自动校验汇总、清单、登记和界面，最后由 Memory 亲自核验。详见[结果记录与复用](RUN_RECORD.md)。

## 方法档案与基准介绍 · 2026-12-29

[方法介绍](http://127.0.0.1:8792/leaderboard/?view=method-guide) 按任务展示配置。[基准介绍](http://127.0.0.1:8792/leaderboard/?view=benchmark-guide) 先列首页四项，再列其他分榜和待评基准。登记页保留详细核验状态。

- 每个配置维护一份 [methods/](methods/) 下的 Markdown。文件名采用稳定的配置 ID，区分大小写。从仅文献进入成绩表时沿用原 ID。模型、预算或流程实质变化需要并列比较时另建配置。示例见 [IMPRINT](methods/imprint.md) 和 [T-MEM](methods/t-mem.md)。
- 填表前更新档案。标题后写简明原理。在「复现记录」末尾按日期追加 `### YYYY-MM-DD · 状态`，标明版本、范围、关键条件、实跑结果或阻塞点，有批次号则附上。末行沿用 `原作核验为「…」，统一评测为「…」。` 并对齐登记状态。尚未尝试、执行失败、只核对作者公开记录分别写明，不能补成零分或推定已复现。
- 「缺口与下一步」写清继续复现的最小条件。「来源与核验」附主引用、固定版本与可用的证据或命令。追加时保留历史，严禁写入凭据、私有对话和原始用户数据。旧批次先校验再决定是否复跑。
- 在 `leaderboard/references.js` 的基准登记项维护 `unit`、`intro`、`test`，分别说明任务、测量目标、实际样本和指标限制。首页题数从成绩表分组读取。
- 运行 `python3 -B benchmarks/sync_guides.py --write` 将档案嵌入离线页面。再用 `python3 -B benchmarks/check_registry.py` 核对档案、状态、引用与证据。执行 `python3 -B benchmarks/board_versions.py --save '本版变更说明'` 时会再次校验并运行浏览器测试。从 v005 起，存档内含当时的 Markdown 下载内容。外链研究笔记仍会持续修订。

## v006 · 检索指数与目录追踪 · 2026-12-29

[总览](http://127.0.0.1:8792/leaderboard/?view=overview) 参考 [Artificial Analysis](https://artificialanalysis.ai/) 分开呈现指标与明细的做法。这里的分数独立定义，沿用 v005 全部原始成绩。界面仅在本地计算派生值，可导出所选口径和版本。

- 检索指数 v1 是 LongMemEval-S、LoCoMo 和 Kinmem 的 All@5 百分数等权平均。按原表精度计算后保留两位，LongMemEval-S 沿用题型权重。使用三组相同的前五条限制，各自保留原证据粒度和分母。只比较对应开发面板，不按题数合池。
- [敏感性对照](http://127.0.0.1:8792/leaderboard/?view=overview&a=Classic&b=Workspace&scope=wide) 将 DSH-Twin 短语覆盖率作为第四项等权加入。Classic 从第 7 变成第 2，说明总排名受测量目标影响。五维图还列出三组 Any@5 的均值，用于区分至少命中与找全。不按雷达面积排序。
- 15 项配置有 12 项可排。GrepMem、IMPRINT、DSH-Twin 原版缺项，只画已测点。当前是看到成绩后选定的描述性汇总，未经留出集验证。不得由此推断全系统优劣、成本、时延或统计显著性。改变口径先另定版本，并保留旧值。

### 发现线索

[TeleAI-UAGI](https://github.com/TeleAI-UAGI/Awesome-Agent-Memory/tree/e61c0e4e5cab873f70b3b001c6c2c77601f8debb) 跟踪方法、代码和数据。12 月 28 日的[新增条目](https://github.com/TeleAI-UAGI/Awesome-Agent-Memory/commit/3dcd762cde5d40b2d2c5f68659140c73387c7036) 包含 FrontierMemory。[Snseam](https://github.com/Snseam/awesome-agent-memory/tree/185a827f23792c7680eac411bc1d1aa19b46c045/benchmarks) 跟踪评测协议、产品和论文，12 月 24 日加入四份基准笔记。有 [LongMemEval-V2](https://github.com/Snseam/awesome-agent-memory/blob/185a827f23792c7680eac411bc1d1aa19b46c045/benchmarks/longmemeval-v2.md) 专页，状态为 seed，需核对原文。两个目录会互有遗漏。另查 [trionlabs](https://github.com/trionlabs/awesome-ai-memory/tree/85d2c32d78b6d7ac98a6bef61ad1ab4a6c7b5e4e) 和 [AgentMemoryWorld](https://github.com/AgentMemoryWorld/Awesome-Agent-Memory/tree/cd601e4fa066c7b717b3a027d492c7106d1ead4e)，本次所见提交分别止于 6 月、7 月，留作历史补查。

```sh
python3 -B benchmarks/watch_memory.py
# 重放两次已知变化
python3 -B benchmarks/watch_memory.py --repo TeleAI-UAGI/Awesome-Agent-Memory --from-sha 7c8b146b83c544e2819a4962d07589f2447e67e6
python3 -B benchmarks/watch_memory.py --repo Snseam/awesome-agent-memory --from-sha c2f565025261a108e1a6f4b23b30fc992e95577c
```

每次更新前按需执行。仅读取公开 Git 历史和指定路径，不检出或执行上游代码。比较基线在 `leaderboard/references.js` 的 `watch`。脚本报告范围内的文件变化，另从 TeleAI README 提取新增或移除的 arXiv、GitHub 和 Hugging Face 数据集链接。仅改说明、外部站点或移动链接时需看文件差异。查询失败保留原基线，禁止按未变化处理。

首轮回放发现已登记的 Cognoscenti，按仓库地址合并。另一条 [FrontierMemory](https://github.com/letta-ai/frontiermemory) 研究从 800 条历史轨迹学习后对 15 个任务的影响。[数据许可](https://huggingface.co/datasets/letta-ai/frontier-memory-corpus) 需登录并接受条件，未取语料，暂存候选。后续先按去版本 arXiv ID、官方仓库和数据版本去重，区分同名分支，再查一手资料，按既有研究流程决定纳入或记录缺口。完成审阅后手工更新基线 SHA、提交日与说明，随表格保存。目录出现次数不作为论文引用次数。

## v007 · 2026-12-29 · Codex 主榜

[本机 Codex 统一问答](CODEX.md) 本轮新增 11 组本地结果，基于两套不同版本的偏好题。9 组 [AMB 作者成绩](CODEX_AMB.md) 只做复算。历史检索榜与五维检索指数维持原有定义。版本保存会同时验证旧成绩、Codex 请求与统计、证据、缓存和页面交互。

## v008 · Clean Codex 五组主榜 · 2026-12-29

[五组 HTML](http://127.0.0.1:8792/leaderboard/?view=matrix) · [实验与复算](MATRIX.md) · [主协议](MATRIX_PLAN.md) · [补充诊断](MATRIX_REPAIR.md) · [上游复算](MATRIX_UPSTREAM.md)。冻结的面板和读者请求位于本机 `.kokoro/benchmarks/matrix/`。本版沿用 v007 的 PersonaMem 32K 五臂，不变更旧口径或旧版文件。新数据写入 references.js 的 matrix 字段。归档前由 matrix_score.py 核对原始证据及分数，verify_matrix.py 从原始尝试独立计算。旧分项榜的样本和分数单独维护。

## v009 · Memory Leaderboard 主榜模板 · 2026-12-29

[首页](http://127.0.0.1:8792/leaderboard/) · [初始约定](http://127.0.0.1:8792/leaderboard/?view=main#mainContract) · [五组预实验](http://127.0.0.1:8792/leaderboard/?view=matrix) · [检索分项](http://127.0.0.1:8792/leaderboard/?view=retrieval)。

主榜研究 Codex Agent + Memory。第一轮正式实验即由 Codex 统一作答，固定版本与 High 推理档位。Hindsight AMB 提供评测框架，Hindsight 作为对比方法需单独运行。五组最终任务分各占 20%，缺项不合分。Gain 取同题无记忆配对差。正式使用的模型版本、样本规模、上下文预算与裁判配置仍需逐项对齐。

本版只固定模板和字段，暂不接收预实验记录。原有的 68 题六配置、组件测试和原作复算均可在各自页面查看。论文表支持横向打印和 CSV 下载。预览与 CSV 共享正式数据入口及计算函数，空项不写成零。版本与协议独立编号，网站版本 v009 对应初始主榜协议 v1。

## v010 · Codex + Memory 网站初版 · 2026-12-29

[主榜](http://127.0.0.1:8792/leaderboard/) · [能力图](http://127.0.0.1:8792/leaderboard/?view=profile) · [效率榜](http://127.0.0.1:8792/leaderboard/?view=efficiency) · [Agent 任务榜](http://127.0.0.1:8792/leaderboard/?view=tasks) · [实验标准](http://127.0.0.1:8792/leaderboard/?view=protocol)

正式主榜、正式效率表和实际任务榜保留待测空项。效率和能力预览均取 [v008 的首轮账本](MATRIX.md)，不混入补测。运行 `python3 -B benchmarks/pilot_metrics.py` 核对输入摘要、计量和能力分组；增加 `--write` 可重建 references.js 中的 pilotMetrics 汇总。该脚本不会调用模型。保存版本时先验收原始实验，再检查派生数据和页面交互。

- 效率表列五组等权任务分，读取量为 68 题的记忆文本 token 算术平均。P50 取读者时间中位数，P95 用最近秩法取第 65 个值。包含进程启动、重试和失败时间，排除建库、检索与判分。预实验的并行度与运行错误影响耗时，不能反推线上端到端时延。
- 默认成本图横轴采用读取量。填入每百万 token 的普通输入、缓存输入、输出单价后，用有回执的 Codex 请求分别计费，普通输入扣除缓存部分，再除以回执数。CSV 单列估算值、分母与单价。未取得记忆内部消耗及完整账单，写入 token 和 Cost 保留缺失。完整回放需手动勾选。
- 能力图按题型事后归类，维度内按题等权。Recall、Reasoning、Temporal、Personalization 各 11、9、12、23 题，另 13 题未分配。Experience 缺可验证的迁移任务，不插值、不闭合图形。可点击维度查看源题型。正式实验前另行固定映射与权重，预览不计入正式名次。
- Agent 任务表区分统一注入、主动工具与原生插件。LongMemEval-V2 选择题分项不作为实际任务成功率。接入前明确任务成功、人工干预和错误注入的定义及分母。
