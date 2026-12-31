# KoKoRo Memory 评测基准

**[Research Agent 从这里开始 · /goal 与实验设计](../docs/v0.00.1/MEMORY_GOAL.md)**

[记忆系统技术手册](../docs/v0.00.1/memory/README.md) · [锁定的 Mini200-Hard 与 Fresh50](mini200/README.md) · [Hindsight、Mem0 等八组同题基线](mini200/baselines.csv) · [主动搜索种子](mini200/SEEDS.md) · [逐题账本计分](mini200/score.py)

**[Memory Leaderboard · Codex Agent + Memory · Mini700 主榜](http://127.0.0.1:8792/leaderboard/)** · [初始约定 v1](http://127.0.0.1:8792/leaderboard/?view=main#mainContract)

[统一评测 v017](http://127.0.0.1:8792/Notes/BenchmarkV1.md) · [LoCoMo 140 题 × 5 组](http://127.0.0.1:8792/Notes/LoCoMo140.csv) · [编码任务 61 题 × 3 轮 × 3 组](http://127.0.0.1:8792/Notes/SDE61.csv) · [冻结版网页](http://127.0.0.1:8792/leaderboard/releases/v017/index.html)

[Mini700 结果与独立复算](http://127.0.0.1:8792/Notes/Mini700Result.md) · [一键评测手册](http://127.0.0.1:8792/Notes/Mini700.md) · [逐题得分 CSV](http://127.0.0.1:8792/Notes/Mini700-v1.csv)

[能力图](http://127.0.0.1:8792/leaderboard/?view=profile) · [效率榜](http://127.0.0.1:8792/leaderboard/?view=efficiency) · [Agent 任务榜](http://127.0.0.1:8792/leaderboard/?view=tasks) · [统一实验标准](http://127.0.0.1:8792/leaderboard/?view=protocol)

[Hindsight 四项能力及复算](http://127.0.0.1:8792/Notes/HindsightOps.md) · [SDE Mini12](http://127.0.0.1:8792/Notes/SDE12.csv) · [Reflect13](http://127.0.0.1:8792/Notes/Reflect13.csv)

[Mini 正式协议](http://127.0.0.1:8792/leaderboard/?view=protocol) · [Full 用量计算器](http://127.0.0.1:8792/leaderboard/?view=protocol#fullCost) · [用量估算与复算](http://127.0.0.1:8792/Notes/FullCost.md)

[Reader 03 · 清空默认指令](http://127.0.0.1:8792/leaderboard/?view=protocol#reader03) · [Reader 02 · 12 题消融](http://127.0.0.1:8792/leaderboard/?view=protocol#reader02) · [AMB 裁判校准与 Codex 重答](http://127.0.0.1:8792/leaderboard/?view=protocol#alignment) · [逐题分歧和复算](http://127.0.0.1:8792/Notes/Alignment.md)

[五组预实验](http://127.0.0.1:8792/leaderboard/?view=matrix) · [68 题研究记录](http://127.0.0.1:8792/Notes/Matrix.md)

[首轮试验](http://127.0.0.1:8792/leaderboard/?view=codex) · [20 题回放](http://127.0.0.1:8792/leaderboard/?view=codex&panel=replay) · [实验记录](http://127.0.0.1:8792/Notes/CodexPilot.md)

[五组面板与复算](MATRIX.md) · [Hindsight 五组官方记录对齐](MATRIX_UPSTREAM.md) · [盲检索](MATRIX_SEARCH.md)

**[检索及其他分项榜](http://127.0.0.1:8792/leaderboard/?view=retrieval)**　[展开全部指标](http://127.0.0.1:8792/leaderboard/?view=all) · [离线页面](leaderboard/index.html) · [维护与验收](LAB.md#html-总榜维护--2026-12-29) · [表格版本与引用](LAB.md#表格版本与引用)

[检索指数与五维对比](http://127.0.0.1:8792/leaderboard/?view=overview) · [更新来源](http://127.0.0.1:8792/leaderboard/?view=overview#discovery) · [方法介绍与复现档案](http://127.0.0.1:8792/leaderboard/?view=method-guide) · [基准介绍与样本口径](http://127.0.0.1:8792/leaderboard/?view=benchmark-guide)

[研究流程 1.0](http://127.0.0.1:8792/leaderboard/?view=workflow) · [基准登记](http://127.0.0.1:8792/leaderboard/?view=benchmarks) · [方法登记](http://127.0.0.1:8792/leaderboard/?view=methods) · [实验证据](http://127.0.0.1:8792/leaderboard/?view=records)

[LongMemEval-V2 分榜](http://127.0.0.1:8792/leaderboard/?view=v2) · [近期方法](http://127.0.0.1:8792/leaderboard/?view=fresh)

**研究入口**　[研究基建与双批次验收](LAB.md) · [方法与复现边界](METHODS.md) · [新增 12 月专项](RECENT.md) · [问答](QA.md) · [配对行动与归属](PAIRED.md) · [保留](NAMR.md) · [生命周期](LIFECYCLE.md)

**内部评测**　[双基准小榜与方法复现记录](LEADERBOARD.md) · [抽样协议与离线复跑](MINI.md) · [样本锁](mini-v1.lock.json)

**2026-12 快照** · 2026-12-29 核查。[固定版本与文件摘要](2026-12.lock.json) · [离线检查](check.py) · [测量约定](PROTOCOL.md) · [实验 004](../experiments/004_memory_scope/README.md)

先看同一句话指谁、哪条事实仍有效，再看证据能否改变 Main 的行动。优先采用 2026 年 11–12 月首次公开、有实际数据的任务。下表日期为论文初次提交日，匿名材料用数据首次公开日。锁中是实际取得的文件范围，包含上游版本和逐文件 SHA-256。校验通过表示资料一致，模型开发结果见各自独立分榜。

## 论文使用情况

[32 篇论文的评测记录](usage-2026-12.csv) · 2026-12-29 核查。仅统计主要问答实验，含子集，每篇每系列最多一次。新作 8 篇中 7 篇用 LongMemEval-S，5 篇用 LoCoMo，4 篇兼用。另选 8 篇经典系统，LongMemEval 系列、LoCoMo、两者兼用分别为 5、7、4 篇。两组均为定向样本，不能推断全领域占比。其余 16 篇用于补充与界定范围。

新作从 arXiv 首次提交于 2026-09-29 至 12-29、标题含 memory 或 memories、摘要含 agent、agents 或 conversational 的 663 条中选取。OpenAlex 匹配 658 条，累计被引至少 5 的 51 条中选取跨会话问答研究。CSV 的 cumulative 是作品累计被引，citing_works_in_window 是窗口内发表的施引作品数。main 两列的 1、0、- 分别指计入、未计入、不在统计组。原文用版本号和 PDF 摘要固定。论文使用情况不改变实验锁。

## 正式研究先用哪几组

|用途与代号|首次公开|本次固定范围|适合回答的问题|
|---|---|---|---|
|004 指代 · `referent`|12-16|[My Mom Is Not Your Mom](https://arxiv.org/abs/2612.25673) · [main 题集](https://github.com/jarkeeper/my-mom-is-not-your-mom/tree/b0cdf4fc5ebd5423b3cab3e15ac77ac2939a080e/data/probes/main) · 170 对、340 段历史、1,380 问|两个说话人都说“我妈妈”，资料会串到同一个人吗？对照明确姓名的版本。措辞改变还增加了姓名，不能把差异全归因于代词。|
|004 时效 · `cognoscenti`|12-19|[Cognoscenti](https://arxiv.org/abs/2612.32428) · [team-seed-0](https://github.com/Achiral-AI/cognoscenti/tree/83eb80a4ed73ddc07869dcf6c109afbbf9a34640/datasets/generated/team-seed-0) · 202 事件、64 问|更新后还能查历史时点吗？旧值、来源链和成员离开如何处理？这是团队合成子集，不能代表完整私有访问评测。|
|行动依赖 · `dc-retail`|12-01|[DC-Bench](https://arxiv.org/abs/2612.01503) · [RetailDesk](https://huggingface.co/datasets/dc-bench-memory/dc-bench/tree/52512929c51b722a80d0b452dd6af67c07d3f8c7/retaildesk) · 100 对，各 200 条 L1、L2|保持当前观察相同，只翻转早先一次工具结果。分别测 Luna 留住了什么、Main 会不会换动作。全套 800 对只取总览，正式测量限 RetailDesk。|
|中文协作 · `groupassist`|11-03|[GroupAssistBench](https://arxiv.org/abs/2611.04867) · [中文原始历史与题目](https://huggingface.co/datasets/tencent/GroupAssistBench/tree/a2f96cdc11087b4f8c18a2ebb2cab76f3ab77e4e/dataset) · 50 群、2,395 问|多成员的冲突记忆能否用于实际协助？分开报告 1,374 道回忆题和 1,021 道开放题。按数据卡 CC BY-NC 4.0，仅限非商业研究，本机隔离。|

## 12 月专项诊断

|代号|首次公开|本次固定范围|边界|
|---|---|---|---|
|`namr`|12-27|[NAMR-Bench 1.5.0-review](https://huggingface.co/datasets/agent-mem-lab-101/namr-bench-review/tree/dd9c2ed75103771daca2623bdc4f6c7d4f89d9f2/data/namr_bench/v1) · v1 的 11 个分组，1,664 个合成场景|不知道下一题时只保留 K 项，测互补证据是否一起留下。匿名评审材料，确认集为 256 个场景，其余含开发、消融和稳健性组，不能合并报分。|
|`drift`|12-23|[When Useful Experience Fails Silently](https://arxiv.org/abs/2612.38409) · [作者冻结任务](https://github.com/dududuck00/agent-memory-boundaries/tree/83afa5e7886d9cd9ff164e649201b2924e716763/benchmarks) · RuleArena 两面板的 C 组各 120 题|一条工具规则改变，旧经验是否仍被套用？仅固定任务、卡片和相关清单，未包含上游执行环境或 CLBench。|
|`forget`|12-20|[AgentForgetBench](https://arxiv.org/abs/2612.33038) · [作者归档](https://github.com/QCLyu/agentforgetbench/tree/64f01cf9f5921cfd3195295f8f3d29c38735d9e9) · 67 项上游摘要|删一项时，是否误删同一事件的其他事实，或从摘要中重新读到？上游 NOTICE 另列第三方条款。此前 CPU 冒烟通过，不含外部语料和完整模型跑分。|

## 观察与历史回归

- [Auth2State](https://arxiv.org/abs/2612.40465)（12-24）跟踪授权收窄、过期、撤回与按编号直读。作者提供匿名评审入口，本次访问具体数据目录返回 HTTP 401。未固定题目，暂不报分。普通事实改口和权限撤回必须分开。
- [LangState](https://arxiv.org/abs/2612.21429)（12-14）检查新值是否过早生效、未改变的事实能否保留。可借鉴成对时间探针，尚未核到可固定的数据版本。
- [DyadMem](https://arxiv.org/abs/2610.03020)（10-02）区分用户事实和双方合作约定。核查时[项目页](https://renaissancet.github.io/DyadMem/)的代码和数据按钮指向占位地址。仅保留为长期协作选题。
- `longmemeval-s` 固定 [S cleaned](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/tree/98d7416c24c778c2fee6e6f3006e7a073259d48f) 500 问，包含实验 003 的 34 个已见 ID。仅做历史回归。
- `longmemeval-v2` 固定 [451 个问题与 small 轨迹索引](https://huggingface.co/datasets/xiaowu0162/longmemeval-v2/tree/f152293e235517d504809563c833d7190b8c713b)。已追加 1,870 条文本轨迹与 10 题本地单选开发对照，截图与完整问答复现待做。V2 测环境经验，与 S 不能纵向比高低。

## 复现

Python 3.11+ 标准库。在仓库根目录执行，默认离线。全套缓存约 390 MiB，位于 `.kokoro/benchmarks/data/2026-12/`。按各项目许可使用，不提交原始数据或对话，不执行第三方仓库代码。

```sh
python3 -B benchmarks/check.py referent cognoscenti
python3 -B benchmarks/check.py
# 在没有缓存的工作树按需补齐指定基准
python3 -B benchmarks/check.py --fetch referent cognoscenti
```

每个代号固定到不可变提交并核对摘要。缺件时明确失败，下载仅补缺失文件，现有文件不匹配时拒绝覆盖。新版本另建带日期的锁与缓存路径，保留旧版本和旧检查程序的 Git 提交。每次实验记录具体锁摘要、代号、筛选、代码提交、预算和原始输出位置。

## 日用记忆评测 · 2026-12-30

[recall-v1 的标签、统计口径和本地复算](RECALL_FEEDBACK.md) 记录真实的自动召回和本体逐条评价。私人样本留在本机，与公开题单、榜单计分和方法训练分开。
