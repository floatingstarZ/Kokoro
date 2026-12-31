> **[Research Agent · 记忆优化目标与可复制的 /goal](docs/v0.00.1/MEMORY_GOAL.md)**　·　memory/v0.00.1
>
> 先逐套优化，再让一套主动搜索系统按需复用场景策略，合计最多 100 轮。目标为 Test100 五套均分 ≥85、题均 Agent ≤3,500 token。
> **[技术手册与实验目录](docs/v0.00.1/memory/README.md)** · [Mini200-Hard 与 Fresh50](benchmarks/mini200/README.md) · [八组同题基线](benchmarks/mini200/baselines.csv) · [V7 / V10 的检索与 Skill](benchmarks/mini200/SEEDS.md) · 下方 v0.00.0 保留历史成绩。

![KoKoRo · 主 Agent 创建决策分身，分身调度 Worker 并接收回信](docs/v0.11.0/kokoro.svg)

<p align="center">
  <strong>把目标交给熟悉你的 Codex 团队。</strong><br>
  在本机分工、跟进和验收，随时从浏览器或 SSH 接手。
</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#同时看几个-agent">多窗口</a> ·
  <a href="#系统架构">系统架构</a> ·
  <a href="#会话关系">会话关系</a> ·
  <a href="#试一次-goal">Goal 时序</a> ·
  <a href="#终端与-ssh">TUI / SSH</a>
</p>
<p align="center">
  <a href="#数据与迁移">数据与迁移</a> ·
  <a href="android/README.md">Android 连接</a> ·
  <a href="docs/v0.18.0/memory-workspace.html">Luna 时序与评测</a> ·
  <a href="#开发与验证">开发与验证</a> ·
  <a href="docs/guide.md">首次使用与排障</a> ·
  <a href="docs/feishu.md">飞书自用机器人</a> ·
  <a href="docs/v0.18.0/README.md">v0.18.0 开发记录</a>
</p>

> **KoKoRo Memory · 公开研究分支 memory/v0.00.0**
>
> [查看主榜、实验记录和数据 URL](benchmarks/results/README.md) · [下载离线 HTML](https://github.com/floatingstarZ/Kokoro/blob/memory/v0.00.0/benchmarks/leaderboard/standalone.html?raw=1) · [浏览各方案实现](benchmarks/filesearch/README.md)
>
> 本分支提供 v039 研究快照，基于 KoKoRo v0.17.0 分出。这里收录 Mini900 七套问答、第二轮留出结果和独立编码任务。打开 HTML 可按题单和方法类型筛选，查看执行时序、证据差异与成本。Track B 的同一 Agent 自主搜索保留为待测设计。已下载仓库时可直接打开 `benchmarks/leaderboard/standalone.html`，在根目录运行 `python3 -B benchmarks/memory_release.py` 离线复算。

**KoKoRo** 是在本机或服务器上运行的 Codex 协作工作空间。你可以在新建 Agent 时启用 **KoKoRo 长期记忆**，让它从之前的讨论接着工作。也可以从对话记录创建 **Goal 代理**，让它把目标拆给各有独立上下文的 **Worker**，再根据回信决定下一步。

**[Luna 工作区](docs/v0.18.0/README.md)** 是 v0.18 的可选记忆模式。本地先把候选原文交给主 Agent，Luna 在后台复核，主 Agent 可以逐条评分和追评。打开已有本体的 **记忆助手** 即可启用或恢复经典模式。[交互时序和 34 道题](docs/v0.18.0/memory-workspace.html) 可下载后离线浏览，也可直接看[逐题差异](docs/v0.18.0/benchmark.md)。

默认的**经典联想**仍能使用。[下载 v0.17 记忆设计图](https://raw.githubusercontent.com/floatingstarZ/Kokoro/main/docs/v0.17.0/memory-design.html) 可查看原有记忆图、Luna 选择记录和主 Agent 查阅原文的流程。[经典模式说明](docs/v0.17.0/README.md)

比如发布前，你只问了一句「第一次用的人，能顺利收到第一条回复吗？」发布助手可以分头检查安装、窄屏界面和 README。下图里，安装和文档已查完，**还差手机上能否点到发送按钮**。点「界面体验」就能看它的原始记录。

![并排看中的模拟发布检查。左上是决策分身，其余三格分别是安装检查、界面体验和文档校对。](docs/v0.14.0/parallel.png)

*真实 Web 界面，示例任务与数据均为模拟。截图中的用时和答复仅演示工作流。*

## 同时看几个 Agent

| 想怎么用 | 在 Web 上这样做 |
| --- | --- |
| 两个窗口分别跟进不同会话 | 点侧栏会话名旁的 **↗**，新标签页直接打开「记录」。拖出标签页就能放到另一块屏幕上。 |
| 和多个 Agent 聊天 | 点 **聊天** 建群或私聊，切换成员视角，查看运行状态。见 [v0.15.0 聊天指南](docs/v0.15.0/README.md)。 |
| 离开一阵后追进展 | 在 **聊天 → 收件箱** 看谁在等你，进群点 **补看** 查目标与新进展，按话题回到原文。[收件箱与 Agent 工具](docs/v0.16.0/README.md) |
| 一个窗口看整个小组 | 点 **并排看**，勾选 1–4 位 Agent。摘要只读，点卡片标题看原文。窄屏上下排列。 |
| 从昨天的结论接着做 | 在问答旁点 **☆**，打开 **记忆点** 写一句备注。下次按备注找回原文和相邻讨论。 |
| 看一条记忆为什么出现 | 在独立本体的 **记忆助手** 打开 Luna 工作区，查看来源、首包、修订和每条反馈。[协议与回退](docs/v0.18.0/README.md) |
| 反复交代相同的验收要求 | 在 **记录 → 任务模板** 选「独立验收」，或把自己的草稿保存为模板。内容会追加到输入框，修改后再发送。 |

**[v0.17.0](docs/v0.17.0/README.md)** · [v0.14.0 macOS 与 Linux 验收范围](docs/verification.md#合入前复验) · [新手入门与六项变化](docs/v0.14.0/README.md) · [多开与草稿的边界](docs/guide.md#多开和并排看) · [核对正在运行的版本](docs/guide.md#更新已有项目的运行代码)

<details>
<summary>想看团队的分工、委托和验收证据？展开协作星图</summary>

![v0.13.0 协作星图。发布助手收到了安装检查的回信，测试核对和文档校对仍在进行。](docs/v0.13.0/star-map.png)

*模拟发布检查 · 右侧「消息动态」里，安装检查已回信，两条橙色箭头指向还在工作的 Worker。点「追踪」可核对原委托、回信和接收方的处理结果。*

| 想做什么 | 从这里开始 |
| --- | --- |
| 追一笔委托 | 在 **协作星图** 搜索负责人名称或 SID，点 **聚焦团队**，从一笔委托或回信查看完整关联。展开分身的 **Goal** 还能看到验收依据和原委托。 |
| 集中处理阻塞 | 在侧栏打开 **需要我处理**。逐条审批，或先核实未确认任务的实际结果，再解除阻塞。 |
| 找回几百轮前的讨论 | 在 **记录 → 搜索记录** 查当前会话的全部问答。按需翻到最近 100 条之前，点 **回到原处** 继续阅读。右上角 **Aa** 可分别调记录和终端字号。 |
| 在 SSH 上推进项目 | [TUI](#终端与-ssh) 列表里按 `v` 查读记录、`g` 创建或管理 Goal、`w` 看团队。Web 与 TUI 共用会话、队列与进度。 |
| 把项目搬到另一台机器 | 停服后带走整个 [`.kokoro/`](#数据与迁移)，包括项目专用代码、会话和协作材料。登录配置和跨项目偏好单独管理。 |

</details>

## 快速开始

准备 macOS 或 Linux、Python 3.11+（含 `venv` 和 pip），以及已配置、能正常对话的 [Codex CLI](https://github.com/openai/codex)。[如何取得源码](docs/guide.md#准备源码) · [已有服务先看这里](docs/guide.md#升级与回退)

> [!IMPORTANT]
> Web 和 TUI 默认使用 **Full Access**。Agent 可以在项目外读写文件、联网和执行命令，同一 Space 的 Agent 可以互读历史。只在可信环境运行，保护端口和完整访问地址。提示词中的「只读」无法限制系统权限。

以下命令获取公开稳定版。本文的聊天与收件箱操作需要 v0.16.0 或更新源码。如果手头已有本版源码，直接在仓库根目录从 `python3 --version` 开始。下例会在 KoKoRo 源码目录创建 `.kokoro/`。要用空项目和独立状态试跑，见[第一次使用](docs/guide.md#第一次使用)。

```sh
git clone --branch main https://github.com/floatingstarZ/Kokoro.git
cd Kokoro
python3 --version
codex --version
./nightly/setup.sh
P="$PWD"
./nightly.sh web start -C "$P" --port 0
```

1. 打开输出的完整地址，Linux 上须保留 `#key=` 及其后的内容。在左下角核对版本，点 **检查** 确认页面和后台是否同步。`--port 0` 让系统为新服务选端口，已有服务会被复用。
2. 点 **新手入门 → 打个招呼 → 创建并填入草稿**。看清要发的内容再点发送。旧版可点 **新建 Agent**，取名「向导」，切到 **记录** 发送「请只回复『收到』。」等到 **已完成**，核对回复。
3. 在同一终端运行 `./nightly.sh tui -C "$P"`。选中「向导」，按 `Enter` 接入，`Ctrl+Q` 返回列表，`q` 退出。网页和后台仍可用。
4. 继续体验分身时，告诉「向导」你的取舍，例如「优先 Web，发布检查请附文件和行号」。等回复完成，再点 **… → 创建 KoKoRo**。结束试用时，确认任务空闲并保存草稿，用 `./nightly.sh web stop -C "$P"` 停止整个 Space。

| 模式 | 适合什么时候用 | 创建后会发生什么 |
| --- | --- | --- |
| [普通](docs/v0.11.0/guide.md#先让分身说说它理解了什么) | 先确认它是否理解你的取舍 | 分身复述目标、计划和疑问，等你反馈 |
| [Goal](#试一次-goal) | 目标明确，希望它自主推进 | 分身立即派工，按验收通过的成果数推进 |

> **更新后还是旧界面？** 先看 [运行代码的位置](docs/guide.md#更新已有项目的运行代码)。已有项目的 `.kokoro/code/` 会保留本地修改，拉取源码不会自动替换它。

## 多个 Agent 怎么配合

| 项目里的问题 | 可以怎么做 | 你能检查什么 |
| --- | --- | --- |
| 每次派工都要重讲背景 | 从熟悉项目的会话创建普通分身 | 核对它复述的计划、偏好和仍需你决定的事 |
| 两种方案都值得试 | 从有共识的那一轮 Fork | 并排对照两边的答复，选取片段带回草稿 |
| 实现者说「修好了」 | 让另一位 Worker 复现旧问题，独立验收 | 对照原委托、复现步骤、结果和回信状态 |
| 需要离开电脑一会儿 | 设置 Goal，或让文件变化触发一次复核 | 回来后从「最新回复」跳到具体轮次，查看成果依据 |

## 系统架构

KoKoRo 把**同一个工作目录和状态根**下的会话、队列与文件组织成一个 Space。一个 Space 只运行一个本地 Web 服务。打开第二个标签页、进入 TUI、从 SSH 接入终端，操作的都是这批会话。默认从项目的 `.kokoro/code/` 运行程序，`.kokoro/state/` 保存状态，`.kokoro/shared/` 保存协作材料。

![系统架构图。Web、TUI 与协作脚本接入本地服务，消息队列和原生终端共用一个 Codex App Server。](docs/v0.11.0/architecture.svg)

### 从点击发送到 Codex 开始工作

| 入口 | 请求经过哪里 | 20 个并发名额用完时 |
| --- | --- | --- |
| 「记录」里的消息 | Web → HTTP 接口 → SQLite 消息队列 → Runner | 留在队列里，轮到它时自动投递 |
| Agent 委托与回信 | 协作脚本通过 `/peer` 派工，后台校验身份。自动回信由 Runner 入队 | 等待名额和接收方空闲，不打断正在运行的轮次 |
| 原生终端输入 | Web 或 SSH → WebSocket → 伪终端（PTY）→ Codex CLI | 本次启动请求会被拒绝。检查记录后可改从「记录」排队 |

**任务怎么调度？** 后台的 Runner 持续处理 Codex 事件，检查触发器和到期的定时消息，再从各个空闲 Agent 的队列中选出最早的一条。一个 Agent 按顺序处理自己的任务，多个 Agent 可以同时工作。20 个名额统计正在投递或执行的受管 Agent，包含等待审批的轮次。建了多少会话、开了多少空闲终端都不影响这个数字。

**终端和记录怎么保持一致？** 后台按需启动 Codex App Server，通过本机 Unix 套接字与它通信。Runner 投递任务时启动或恢复目标线程。打开终端时，KoKoRo 用 `codex --remote … resume` 接入同一个线程。终端发起新轮次也要通过并发检查。Codex 返回的事件让后台知道哪一轮开始、完成或中断。

**关掉标签页会怎样？** 浏览器断开后，后台仍能收回信、运行队列和触发任务。同一 Agent 的原生终端同时只有一个输入方。若终端已被占用，第二个 Web 标签页会进入「记录」，仍能阅读和发消息。TUI 可以主动接管终端。同页刷新时，记录会尝试恢复未发送的草稿。原生终端输入和关页后的内容请提前另存。[多窗口操作](docs/guide.md#多开和并排看) · [并发与队列](docs/v0.11.0/guide.md#分清会话终端和并发)

## 会话关系

星图里有两类线。**关系线**说明谁从哪段会话创建、谁归谁负责。**消息箭头**说明这一次谁给谁发了什么。下图只画发布检查中与两项验收有关的会话，省略了消息流和文档校对。

![会话关系图。向导创建发布助手和方案对照。发布助手有两位直属 Worker，分别负责安装检查与测试核对。](docs/v0.11.0/relationships.svg)

| 角色 | 从哪里获得上下文 | 适合承担什么 |
| --- | --- | --- |
| 主 Agent | 你与它长期积累的原生对话 | 讨论目标、约束和关键取舍 |
| 启用 KoKoRo 的 Agent | 可从空白开始，或从已有会话继承一份独立快照 | 回看经历、记录判断和意向，按需委托自己的执行 Worker |
| 分身 | 继承最近一轮已完成的原生上下文，以直接对话建立自己的长期记忆 | 和来源本体平级协作，独立积累经验与判断 |
| Goal 代理（原决策分身） | 创建时带入主会话已完成的问答，此后独立积累记录 | 选任务、派发给自己的 Worker、按证据验收 |
| Goal 巡检员 | 定时收到检查提醒，按需查看团队状态与已有材料 | 检查团队异常、评价进展并向分身提供建议。在 Web 创建 Goal 时可勾选启用 |
| 持久 Worker | 从空白对话开始，后续复用自己的历史 | 长期负责某类工作，例如实现、验收或文档 |
| Fork | 继承选定轮次及之前的原生对话 | 从相同前提探索另一条路线 |
| Codex 原生子代理 | 由 Codex 在执行过程中创建 | 临时拆分任务。星图按可核实的事件展示，不能从这里直接派工 |

**可复用的分工。** 在负责人菜单选 **新建 Worker**。Worker 首次收件或接入时才启动。解除关联后，它仍保留自己的历史和普通任务。要长期跟进某项工作，可以继续使用同一位 Worker。[Worker 与有限返工](docs/v0.5.0/README.md)

**创建平级分身。** 在已启用记忆的独立本体菜单里选 **… → 分身**，填写新名字。分身可再创建分身。原生历史可能包含私人资料，创建前请核对来源。双方共用工作区，各自写入自己的记忆库。来源的私有笔记库、群成员资格、Worker 和心跳不会自动复制。

**可回看的分歧。** 在 **分叉 Fork** 中选一轮已完成的讨论。原会话和分叉各写一份方案，用 **Fork 方案对照** 选取片段，追加到输入框后确认发送。两边共用项目文件和 Git 工作树。若要并行开发，先约定各自修改的文件，或准备独立的 Git 工作树。[方案对照](docs/v0.7.0/README.md)

### 怎么判断 Goal 代理理解了你

普通模式适合先试一次。打开分身的 **首次对齐 → 查看带入的记录**。创建时会带入已完成的提问、来源与最终答复。超过 10 万字符时，保留最早 2 万和最近 8 万字符。主会话后续收到的要求需要另外告诉分身。

可以用一个会影响决策的问题来校准它。比如你刚说过「保持简单，优先 Web」，可以这样问。

> 有人建议为 SSH 单独开发一套后台，理由是以后加功能更方便。你会先做什么？

看它是否会先让 Worker 核实 TUI 能否复用现有服务，能否说清多维护一套后台的代价，以及什么证据会让它改变判断。你也可以用[决策对齐试验](docs/v0.6.0/README.md)隐藏一条过去的回答，让试答 Agent 先预测你的选择，再揭晓原话。试答会调用配置的模型服务，投递前请预览要分享的历史。

### 不同项目怎样共享你的取舍

每个 Agent 在本机维护一份 Markdown。比如告诉一个 Agent「做交互先给可运行的原型，方便我实际试用」，再让另一个 Agent 查阅「交互」主题，它就能参考这次取舍，并指出记录来源。

在 Web 左侧点 **共享空间** 右边的 **偏好**，可以跨项目查看各位 Agent 写的记录，按作者筛选、搜索关键词，区分明确表达、观察和推测。点 **刷新** 读取最新笔记。

同一套 KoKoRo 安装的所有 Space 都能读取这些文件。请只记录可跨项目分享的偏好。当前明确要求优先，过去的许可不自动延续。[使用与验证](docs/v0.12.0/README.md) · [偏好 Skill](shared/skills/kokoro-preferences/SKILL.md)

## 让 Agent 管理自己的团队

可以直接跟负责人说「把复核从最近完成的轮次分叉成复核二，先别派工。复核下一次失败时再提醒我。」负责人能保留 Worker 的工作背景、按需选择模型，也能只关注一次事件。你可以在 Web 看到新会话的归属和派工暂停状态。

[v0.17.0 用法和升级说明](docs/v0.17.0/README.md) · [Agent 命令目录](shared/skills/kokoro-space/SKILL.md)

## 试一次 Goal

在 KoKoRo 仓库里，给「向导」创建 **Goal** 分身。也可以直接把下面这段发给「向导」，让它用 [`$kokoro` 技能](shared/skills/kokoro/SKILL.md) 创建。

> 用 $kokoro 创建「发布助手」，以 Goal 模式做两项发布前检查。请 Worker 分别核对安装步骤和 nightly 默认测试入口。只读检查，每项都要给出脚本路径和行号。找不到依据就不要算完成。

打开 **协作星图** 看委托与回信，再到「发布助手」的 **记录** 展开 Goal。这里可以自己核对两项依据。

| 成果 | 对照仓库源码 |
| --- | --- |
| 安装步骤 | [nightly/setup.sh](nightly/setup.sh) 检查 Python 版本，创建虚拟环境并安装依赖 |
| nightly 默认测试入口 | [nightly/check.sh 第 13 行](nightly/check.sh#L13)通过 `unittest` 发现并运行测试 |

### 一条委托怎么变成一项成果

假设「安装检查」已经通过，Goal 进度为 **1/2**。现在「发布助手」还需要知道 nightly 默认测试入口在哪。下面是一条成功路径，右侧标出了证据不足时的处理方式。

![Goal 时序图。发布助手派发检查，Runner 返回消息 ID，Worker 完成后回信重新入队。分身收到证据并登记，进度从 1/2 变为 2/2。](docs/v0.11.0/goal-flow.svg)

1. **派工。** 分身把任务发给自己的直属 Worker，获得委托 ID。它可以并行派发多项任务，发完就结束当前轮。等待期间不需要占着一轮持续询问进度。
2. **回传。** Worker 成功完成且有最终答复时，Runner 创建另一条消息，用 `reply_to` 指向原委托。回信也要排队。已有手动回信时，Runner 不会再自动发一份。
3. **验收。** 回信开启分身的新一轮。若只收到「已检查」，分身可以要求 Worker 补文件位置。若证据充分，分身用 `goal-accept` 登记成果名和依据。
4. **收尾。** 后台核对当前回信是否来自直属 Worker，以及原委托是否已完成。同一委托或同名成果只计一次。进度到 **2/2** 后停止新派工，已派出的任务仍可能继续运行。

系统能核对消息关联和重复计数。**证据是否足以证明目标达成，由分身判断。** 对重要任务，可以明确要求由另一位 Worker 复现并报告结果。Goal 数量限制的是已验收成果，尝试次数、运行时间和费用仍需单独关注。[Goal 设置与暂停](docs/v0.11.0/guide.md#用-goal-做一次发布前检查)

### 实际案例 · 修复阅读位置跳动

在 v0.11.0 的一次迭代中，记录页只保留最近 100 条。用户正在读第 92 轮时，另一个标签页发出第 101 轮。首条长消息移出窗口，原来正在读的内容也跟着跳出了视口。

| 验收环节 | 当时做了什么 |
| --- | --- |
| 复现 | 用隔离会话构造首轮 120 行的长回复，在另一标签页追加消息 |
| 修改 | 刷新前记住可见消息的身份与相对位置，刷新后找到仍存在的消息并恢复位置 |
| 验证 | 第 92 轮答复的顶部原在视口下方 13.56 像素，修复前更新后不可见，修复后为 13.28 像素 |
| 检查副作用 | 滚到底部再追问，确认能跟随新答复。另测 320 像素窄屏和连续追加消息 |

如果把这件事交给分身，验收条件就可以写成「跨过第 100 条后，阅读位置偏差不超过 1 像素，主动滚到底部仍能跟随」。[完整测量记录](docs/v0.11.0/README.md#满窗口记录的阅读位置修复) · [浏览器回归用例](tests/network/history_scroll_checks.cjs)

## 怎么跟进和接管任务

| 你看到的现象 | 判断依据 | 建议操作 |
| --- | --- | --- |
| Worker 已完成，分身还没回答 | 原委托和回信有各自的状态 | 从[星图](docs/guide.md#追踪委托与回信)打开原委托，查看回信。排队中或已取消都不能证明分身已接收 |
| 收到两封回信，仍然是 1/2 | 一封可能是补充说明，或证据没有被采纳 | 展开 Goal 查看成果名和依据，再检查对应委托 |
| 一直没收到回信 | 任务失败、中断或没有最终正文时，可能没有自动回信 | 先查原委托的执行结果。即使「待回信」为零也要核对 |
| 断连后显示「待核对」 | 后台无法确认在途任务是否执行，暂时阻塞该 Agent 的后续队列 | 检查原生记录和实际产物，再点「核对并解除阻塞」。需要补发时另行提交 |
| 需要马上停下来 | 暂停 Goal 阻止后续派工，已在途的任务仍独立执行 | 先暂停，再逐项撤回排队消息、中断当前轮，检查定时消息和触发器 |

**想少盯着聊天窗口？** 在「定时消息」设间隔和次数，例如每 30 分钟检查一次，共 48 次。忙时同一定时器最多保留一条待发消息。也可以在报告写入前设置「文件出现或更新一次」，让复核 Agent 收到提醒。[触发器示例](docs/v0.11.0/guide.md#安排稍后检查) · [跨 Agent 查看最新回复](docs/v0.11.0/guide.md#跨-agent-查看最新回复)

## 终端与 SSH

在仓库根目录的交互式终端中运行 `./nightly.sh tui --port 0` 即可进入终端界面，无需浏览器。使用相同的工作目录和状态根时，Web 与 TUI 共用同一组会话。

- 按 `/` 搜索，窄屏优先显示名称首尾。`←` 和 `→` 浏览会话树，`Enter` 接入原生 Codex。
- 按 `Ctrl+Q` 回到列表，选中负责人后按 `w` 查看团队进度。
- 按 `v` 只读查看记录，按 `/` 搜索正文，`n` 和 `N` 前后跳转。
- 按 `g` 从所选 Agent 创建 Goal。选中分身后再按 `g`，可以看进度和验收依据，按 `p` 暂停、`r` 恢复、`c` 立即巡检。
- 使用 VS Code Remote‑SSH 时，可在「端口」面板转发 Web 输出的端口，在本机打开完整地址，保留可能出现的 `#key=` 片段。[SSH 与终端指南](docs/guide.md#在终端接着用)

<details>
<summary>换一个项目、找回地址或停止服务</summary>

在 KoKoRo 仓库根目录执行。将 `P` 换成目标项目的绝对路径，即可在那个项目中使用 KoKoRo。

```sh
P="$PWD"
./nightly.sh web open -C "$P"
./nightly.sh web status -C "$P"
./nightly.sh web agents -C "$P"
./nightly.sh web path -C "$P"
```

关闭网页后后台仍会工作。保存草稿并确认任务空闲后，用 `./nightly.sh web stop -C "$P"` 停止整个工作空间。[找不到会话时](docs/guide.md#排障) · [判断是否需要重启](docs/guide.md#更新已有项目的运行代码)

</details>

## 数据与迁移

在项目目录运行 `kokoro`，首次启动会自动创建隐藏目录 `.kokoro/`。源码版和安装包使用相同的项目布局。运行 `kokoro web path` 或 `./nightly.sh web path -C "$P"` 查看共享目录。

```text
项目目录/.kokoro/
├── code/                             这个项目运行的代码和技能（$KOKORO_CODE）
├── state/
│   ├── space.sqlite                  会话索引、消息队列、定时器和 Goal
│   └── sessions/                     Codex 原生会话
└── shared/                           Agent 使用的 $KOKORO_SPACE
    ├── agents/<名称>/
    │   ├── manifest.json             会话身份、来源、负责人和 Goal
    │   ├── rollout-*.jsonl           原生会话文件
    │   └── conversation.jsonl        从原生会话整理的对话记录
    ├── events/                       运行事件
    ├── triggers/                     触发规则
    └── workspace/                    报告、检查结果等协作成果
```

**重命名后怎么找到原来的 Agent？** KoKoRo 用稳定的 `sid` 标识会话，以 Codex 的线程 ID 接入原生历史。Fork 来源、Worker 归属和分身来源都指向会话 ID。即使名字一样，删除后新建的会话也不会接管旧关系。

**如何删除会话？** 在 Web 点会话旁的 **… → 删除会话**，或在 TUI 列表按 `d`，无需先关闭。运行中的任务会提示「中断并删除」。确认后会话移入本机回收目录，未发送的草稿、排队消息和相关定时任务会被移除。分叉、Worker、决策分身、偏好和工作文件保留。[删除与关闭的区别](docs/v0.12.0/README.md#直接删除会话)

**移动整个项目。** 先保存草稿，运行 `kokoro web stop`，连同 `.kokoro/` 一起移动目录，再从新位置启动。该目录默认被 Git 忽略，重新克隆不会带上本地修改与会话。复制到新位置后请先检查副本，确认可信再用 `kokoro web open --local` 启用。旧版用户先在原目录完成升级。显式设置 `KOKORO_SPACES` 仍使用外部存储。登录凭据和跨项目偏好留在本机。[迁移与备份](docs/v0.13.0/README.md)

**迁移一组会话。** 先在两端停稳相关服务，分别准备好项目文件、兼容的 Codex 和登录环境。复制完整的 `agents/<名称>/`，连同需要保留的来源会话、负责人和 Worker。保留原生文件名，遇到同名或 ID 冲突先备份双方。目标服务启动后，检查关系和未完成的 Goal，再决定是否继续。

原生会话与共享目录中的 `rollout` 在同一环境中通过硬链接指向同一份内容。请勿直接编辑。单独复制 Agent 目录不会带走消息队列、定时器、触发器或项目代码。按需另存 `workspace/` 中的成果。会话、密钥、数据库和工作成果都应保留在本机。[升级、备份与回退](docs/guide.md#升级与回退)

## 开发与验证

### 从一条消息读懂源码

| 想追踪的行为 | 代码入口 | 重点看什么 |
| --- | --- | --- |
| 启动、复用和关闭服务 | [nightly.sh](nightly.sh) → [launcher.py](src/kokoro/web/launcher.py) → [local.py](src/kokoro/web/local.py) → [server.py](src/kokoro/web/server.py) | 项目副本选择、目录锁、端口与服务复用 |
| 管理会话 | [space.py](src/kokoro/core/space.py) · [sessions.py](src/kokoro/core/sessions.py) | Space 状态、会话创建、分叉与恢复 |
| 发消息、收回信 | [peers.py](shared/skills/kokoro-space/scripts/peers.py) → [space.py](src/kokoro/core/space.py) → [delivery.py](src/kokoro/core/delivery.py) | `peer` 核验身份，`tick` 调度，`dispatch` 启动轮次，`handle_event` 处理完成事件 |
| 创建决策分身与巡检 | [decision.py](src/kokoro/core/decision.py) · [patrol.py](src/kokoro/core/patrol.py) | `briefing` 取对话记录，`guidance` 补充进度，`accept` 校验成果 |
| 接入 Codex 和终端 | [client.py](src/kokoro/codex/client.py) · [native_pty.py](src/kokoro/codex/native_pty.py) · [terminal.js](src/kokoro/web/static/terminal.js) | 轮次事件、终端输入权、断开与重连 |
| 翻阅与搜索记录 | [history.py](src/kokoro/core/history.py) · [reader.js](src/kokoro/web/static/reader.js) · [history-search.js](src/kokoro/web/static/history-search.js) · [reader.py](src/kokoro/tui/reader.py) | 分页、分叉继承、命中定位和阅读位置 |
| 处理待办和 Goal | [attention.py](src/kokoro/core/attention.py) · [attention.js](src/kokoro/web/static/attention.js) · [goals.js](src/kokoro/web/static/goals.js) | 审批身份核实、解除阻塞和验收证据 |
| 跟踪协作状态 | [network.js](src/kokoro/web/static/network.js) · [trace.js](src/kokoro/web/static/trace.js) · [collaboration.js](src/kokoro/web/static/collaboration.js) | 星图、逐条追踪、委托与回信 |
| 管理终端工作台 | [dashboard.py](src/kokoro/tui/dashboard.py) · [rows.py](src/kokoro/tui/rows.py) · [inputs.py](src/kokoro/tui/inputs.py) · [goals.py](src/kokoro/tui/goals.py) | 快捷键、会话树、表单和 Goal 控制 |
| 恢复历史和自动化 | [archive.py](src/kokoro/core/archive.py) · [triggers.py](src/kokoro/core/triggers.py) | 线程绑定、会话清单、事件及文件触发 |

遇到启动失败或页面与后台不一致时，先看[维护与排障](docs/maintenance.md)。本次变化见[版本日志](docs/v0.18.0/README.md)。

### 运行隔离专项测试

安装源码依赖后，在仓库根目录任选一种检查。快速检查适合首次确认环境。完整检查包含快速检查，还需 Git、Codex、pyte、Node.js、Playwright 和 Chromium。先按[验证说明](docs/verification.md)准备依赖，缺依赖时不能把未运行的用例计为通过。

```sh
nightly/.venv/bin/python -B scripts/verify.py --quick
nightly/.venv/bin/python -B scripts/verify.py --full
```

复现上文的阅读位置案例可单独运行以下浏览器用例。使用临时 Space 和本地模拟模型。流程测试无法评价模型在真实项目里的判断。

```sh
PYTHONPATH="$PWD/src" nightly/.venv/bin/python -Bu tests/network/tabs_checks.py test_history_scroll
```

## 仓库导航

| 你想做什么 | 从哪里开始 |
| --- | --- |
| 启动 Web 或 TUI | [源码启动器](nightly.sh) · [安装、升级与排障](docs/guide.md) |
| 理解消息、会话和调度 | [core](src/kokoro/core/) · [Codex 接入](src/kokoro/codex/) |
| 改界面 | [Web](src/kokoro/web/) · [TUI](src/kokoro/tui/) |
| 调整 Agent 的行为 | [通用约定](shared/AGENTS.md) · [技能](shared/skills/) |
| 复现自主研发实验 | [实验 001](experiments/001_autonomous_research/) · [运行手册](experiments/001_autonomous_research/docs/RUNBOOK.md) |
| 跑回归或查旧设计 | [验证指南](docs/verification.md) · [版本记录](docs/README.md) · [实验归档](exps/README.md) |

## 版本与开发

[稳定分支 main](https://github.com/floatingstarZ/Kokoro/tree/main) · [全部分支](https://github.com/floatingstarZ/Kokoro/branches/all) · [版本索引](docs/README.md) · [开发约定](AGENTS.md)

`main` 提供当前稳定版。每版从公开 `main` 创建独立的 `version/vX.Y.Z` 分支，完成验收后用 Pull Request 合入。

- **验证**　[本版验证入口](docs/verification.md) · [隔离实验](exps/README.md) · [排障](docs/guide.md#排障) · [本版验收](docs/verification.md#合入前复验) · [v0.13.0 验收记录](docs/v0.13.0/README.md#公开主线验收)
- **扩展**　[创建分身](shared/skills/kokoro/SKILL.md) · [协作脚本](shared/skills/kokoro-space/SKILL.md) · [旧版 nightly](nightly/README.md)
- **研究**　[项目目标](docs/goal/Kokoro.md) · [历史研究与设计归档](docs/archive/README.md)

---

[第三方前端资源及许可](THIRD_PARTY_NOTICES.md)

*KoKoRo 的名字来自镜音铃的《ココロ》。*
