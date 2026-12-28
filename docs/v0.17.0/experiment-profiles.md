# KoKoRo 实验配置实现详解

**为什么 Web 记得上一题，Clean 却看不到它？**

代码基线 `d741173af781b3c7e59010c81254fa410ba2a16d` · KoKoRo v0.17.0 · 2026-12-28

本文的行号都对应上面的提交。文件链接从仓库的 `docs/v0.17.0/` 出发。

## 摘要

KoKoRo 把**用户看到的会话**和**模型使用的原生线程**分开管理。Web 用稳定的会话编号 SID 展示实验记录。Clean 每次投递都创建一个新的 Codex 线程，所以同一个 Agent 可以连续做多道题，默认每次只收到当前题目。Researcher 可以恢复自己的线程，适合连续追问。

实际控制发生在三个地方。创建时，KoKoRo 把实验配置写入 SQLite。投递时，它为实验单独启动 Codex App Server，指定临时目录和可用能力。在发送题目之前，它还要核对 Codex 对隔离请求的回执。默认 Clean 无需在提示词里要求模型“忘掉以前的对话”。

**研究上最值得注意的一点**是，打开偏好、技能、MCP、搜索、聊天或长期记忆中的任何一项，都会同时改变上下文保留方式。直接比较 Clean 和开启偏好的 Agent，无法把全部差异归因于偏好。第 7 节给出了更公平的对照设计。

## 1. 先看模型实际收到了什么

在一个临时 Space 中创建 `CleanTrial`，先发 `first-only`，再发 `second-only`。我用真实 Codex CLI 0.180.0 发请求，把服务地址指向本机模拟的 Responses 接口。模拟服务固定回复 `ok`。这样就能直接检查模型入口的消息，而不用根据回答猜测模型有没有记住上文。

| 观察位置 | 第一次 | 第二次 |
| --- | --- | --- |
| KoKoRo 会话 | 同一个 CleanTrial | 同一个 CleanTrial |
| 原生线程 | T1 | T2，实测两个 ID 不同 |
| 请求中的角色序列 | 只有 `user` | 只有 `user` |
| 用户文本 | `first-only` | `second-only` |
| 顶层 `tools`、`instructions` | 两个字段都未出现 | 两个字段都未出现 |
| Web 可回看的任务 | 1 条 | 2 条 |

下面摘出第二次请求中与本题有关的字段，省略消息 ID 和传输元数据。

```json
{
  "model": "gpt-6-luna",
  "reasoning": {"effort": "high", "context": "all_turns"},
  "input": [
    {
      "role": "user",
      "content": [{"type": "input_text", "text": "second-only"}]
    }
  ]
}
```

这里的 `all_turns` 很容易引起误会。在这次实测里，T2 从空白开始，里面只有当前一题。即使 Web 还能列出 T1 的消息，T1 的题目和答案也没有被拼到 T2 里。验证这一点要同时看**原生线程 ID** 和 **实际请求的 input**。

对应的测试在 [profile_native_checks.py 第 36–68 行](../../tests/network/profile_native_checks.py#L36-L68) 和 [第 83–92 行](../../tests/network/profile_native_checks.py#L83-L92)。下文用 T1、T2 指代实际生成的两个不同编号。

## 2. 哪一行代码决定它会不会记住上一题

先读 [profiles.py 第 9–23 行](../../src/kokoro/core/profiles.py#L9-L23)。Daily 在数据库中用 `NULL` 表示，另外两个预设的初始值如下。

```python
CLEAN = {
    "name": "Clean",
    "prompt": "",
    "model": "gpt-6-luna",
    "effort": "high",
    "skills": [],
    "mcp": [],
    "preferences": False,
    "project_docs": False,
    "chat": False,
    "web_search": False,
}
RESEARCH = dict(CLEAN, name="Researcher", web_search=True)
```

Researcher 初始只比 Clean 多开了 `web_search`。这一个差异会影响两个地方。它允许 Codex 使用网页搜索，也会让 [profiles.stateless()](../../src/kokoro/core/profiles.py#L119-L124) 返回 `False`。

```python
def stateless(agent):
    """A text-only trial has no environment. Web history is never passed to the next trial."""
    if not agent["profile"] or agent["memory"]:
        return False
    p = json.loads(agent["profile"]) if isinstance(agent["profile"], str) else agent["profile"]
    return not any(p[k] for k in ("preferences", "skills", "mcp", "web_search", "chat"))
```

这个函数检查**实际配置**。命名为 Researcher 的起点如果关掉搜索，且其余能力全部关闭，最终也会逐题隔离。相反，从 Clean 起步勾上技能，就会保留本会话上下文。编辑后的配置与原预设不一致、又没有另存时，后端会标成 `Custom`。

| 从空白实验开始，只改变一项 | 下一题恢复本会话历史吗 | 影响 |
| --- | --- | --- |
| 默认 Clean | 否 | 只发送本题 |
| 固定提示词、换模型或调推理强度 | 否 | 仍逐题开新线程 |
| 只启用项目文档 | 否 | 每题读取项目根部的 AGENTS.md，作为指令传入 |
| 打开搜索、聊天、偏好，或指定任一技能、MCP | 是 | 切换到可恢复的线程，可出现 Codex 内置工具 |
| 选择允许长期记忆的配置并显式勾选记忆 | 是 | 再增加独立的长期记忆库和记忆工具 |

真正执行选择的是 [Space.load() 第 296–330 行](../../src/kokoro/core/space.py#L296-L330)。第 303 行决定是否理会数据库中保存的旧线程 ID。

```python
client = self.connection(row, start=True)
tid = None if profiles.stateless(row) else row["thread"]
if tid in self.loaded:
    return tid
args = experiment.options(self, row, client) if row["profile"] else self.thread_options(name)
if tid:
    # Keep history off the shared control socket. Each CLI reads its own
    # turns over a separate connection when attached.
    result = client.request("thread/resume", dict(threadId=tid, excludeTurns=True, **args))
```

当 `tid` 为 `None` 时，[第 316–323 行](../../src/kokoro/core/space.py#L316-L323) 调用 `thread/start`，把新的 ID 写回 `agents.thread`，供本轮路由使用。下一题再次走到第 303 行时，Clean 依然选择 `None`。

可恢复的会话走 `thread/resume`。这里的 `excludeTurns=True` 只省去返回给 KoKoRo 控制连接的历史数据。测试中，Researcher 第二次发给模型的请求仍能看到第一题，见 [原生测试第 94–116 行](../../tests/network/profile_native_checks.py#L94-L116)。

## 3. 从 Web 勾选配置到 SQLite 落盘

### 3.1 Web 和 Worker 如何进入同一套逻辑

[Space._snapshot()](../../src/kokoro/core/space.py#L615-L623) 把可用预设发给前端。[sessions.js 第 344–427 行](../../src/kokoro/web/static/sessions.js#L344-L427) 负责显示字段、收集表单，并预测本次选择是否保留历史。最终判定在服务端。

Web 选择 Daily 时，`profileSubmission()` 返回空对象。选择实验模式时，它会把完整配置传给后端。下面是默认 Clean 的创建请求示例，省略通用 HTTP 字段。

```json
{
  "action": "create",
  "name": "Control",
  "profile": {
    "name": "Clean",
    "prompt": "",
    "model": "gpt-6-luna",
    "effort": "high",
    "preferences": false,
    "skills": [],
    "mcp": [],
    "project_docs": false,
    "chat": false,
    "web_search": false
  },
  "save_profile": false
}
```

新建 Worker 时，[sessions.js 第 429–460 行](../../src/kokoro/web/static/sessions.js#L429-L460) 改用 `action="worker"` 并传 `owner_sid`。在已有 KoKoRo 会话中，Agent 也可以通过技能脚本按名称创建 Worker。以下命令为使用示例，执行时会创建会话并派题。

```sh
python3 -B scripts/peers.py worker Control --profile Clean
python3 -B scripts/peers.py send Control '计算 37×43，只返回数字。' --worker --return-result --key trial-001
```

从新版 `kokoro-space` 技能目录运行。[peers.py 第 246–249 行](../../shared/skills/kokoro-space/scripts/peers.py#L246-L249) 增加了 `--profile`，回查 [第 374–376 行](../../shared/skills/kokoro-space/scripts/peers.py#L374-L376) 可以看到它会先检查后台是否支持实验配置。旧后台无法识别时，脚本会拒绝按普通会话创建。

### 3.2 预设与已创建的 Agent 如何分开

创建入口分别位于 [Space.action() 的 Worker 分支](../../src/kokoro/core/space.py#L759-L767) 和 [Agent 分支](../../src/kokoro/core/space.py#L853-L860)。两者都调用 [profiles.resolve()](../../src/kokoro/core/profiles.py#L45-L97)，然后进入 [Sessions.create()](../../src/kokoro/core/sessions.py#L17-L55)。

- Web 用户可以提交完整配置或预设名。同伴只能按名称选已有配置。未找到名称、缺字段、字段类型错误或技能越界都会报错。
- 普通 Agent 再次用同名创建时可以找回旧会话。实验配置要求新名字，防止把带有历史的旧 Agent 当成新样本。
- 只有显式选择另存时才写预设。长期记忆是单独的创建选项，复用预设不会复制旧记忆。

[数据库定义](../../src/kokoro/core/space.py#L113-L116) 和 [迁移字段](../../src/kokoro/core/space.py#L145-L151) 对应两份不同用途的数据。

| 位置 | 存什么 | 读取时机 |
| --- | --- | --- |
| `profiles(name, body)` | 用户另存的预设，内置预设由代码提供 | 打开创建面板或按名称创建 |
| `agents.profile` | 当前 SID 绑定的完整 JSON 配置 | 每轮加载、投递、展示详情 |
| `agents.memory` | 另行选择的长期记忆设置 | 创建私有库、配置记忆工具 |

[profiles.attach()](../../src/kokoro/core/profiles.py#L100-L106) 在创建会话的同一个 SQLite 事务中写入配置。

```python
def attach(space, sid, profile, save):
    body = json.dumps(profile, ensure_ascii=False, sort_keys=True)
    if save:
        if space.one("SELECT 1 FROM profiles WHERE name=?", profile["name"]):
            raise Conflict("此 Profile 已保存，请另取名称")
        space.db.execute("INSERT INTO profiles VALUES(?,?)", (profile["name"], body))
    space.db.execute("UPDATE agents SET profile=? WHERE sid=?", (body, sid))
```

因此可以重用配方，已开始的实验仍按自己的配置运行。一个容易忽略的边界是，快照保存的是文档开关和 MCP 名称。若磁盘上的 AGENTS.md 或同名 MCP 配置改变，下次启动时实际加载的内容也可能改变。

## 4. 一道题如何经过 Codex

以下时序图展示正常的直接投递。省略了队列轮询、界面刷新和失败处理。图里的模型端在本次验证中由本地服务代替。

```mermaid
sequenceDiagram
    participant U as Web 或派题者
    participant S as KoKoRo Space
    participant D as SQLite 和实验记录
    participant C as 实验 Codex App Server
    participant M as Responses 接口
    U->>S: 创建 Agent 或 Worker
    S->>D: 保存 SID 和配置快照
    loop 每道题
        U->>S: 投递题目
        S->>D: 写入 queued 和消息 ID
        S->>C: 按 SID 获取或启动独立进程
        alt 单轮实验或首次投递
            S->>C: thread/start
        else 保留历史且已有线程
            S->>C: thread/resume
        end
        C-->>S: 线程 ID 和配置回执
        S->>S: 单轮实验校验隔离字段
        S->>D: experiment.jsonl 关联消息和线程
        S->>C: turn/start
        C->>M: 发出模型请求
        M-->>C: 返回响应
        C-->>S: turn/completed
        S->>D: 记录状态和终答
        opt 委托要求回传且满足回传条件
            S->>D: 为委托人排入回信
        end
        S->>C: 空闲后断开并回收临时环境
    end
    U->>S: 打开记录页
    S->>D: 读取该会话历史
    D-->>S: 两道题和各自结果
    S-->>U: 展示完整记录
```

### 4.1 启动独立进程，控制继承的内容

日常模式走 [Space.connect()](../../src/kokoro/core/space.py#L230-L247) 和 [thread_options()](../../src/kokoro/core/space.py#L265-L294)，共享 App Server，注册 KoKoRo 技能目录，组装角色、共享说明及聊天指引。只关掉长期记忆，这些默认指令仍可能存在。

实验在 [Space.connection()](../../src/kokoro/core/space.py#L196-L205) 就分流。

```python
def connection(self, row, *, start=False):
    """Only daily sessions share Codex configuration and native terminals."""
    if not row["profile"]:
        if start:
            self.connect()
        return self.client
    sid = row["sid"]
    if start and sid not in self.experiments:
        self.experiments[sid] = experiment.start(self, row)
    return self.experiments.get(sid)
```

[experiment.start() 第 33–91 行](../../src/kokoro/core/experiment.py#L33-L91) 建立临时的 `HOME`、`CODEX_HOME` 和工作目录，按白名单保留路径、语言、证书、代理等环境变量。如果存在登录文件，它会链接到已有的 `auth.json`，也允许传入 `OPENAI_API_KEY`。不会把日常的 `config.toml` 整份复制过去。

启动时显式关闭插件、原生记忆、自动导入、原生多智能体等功能。无长期记忆时关闭 hooks，无获准技能时额外关闭 `shell_tool` 和 `unified_exec`。完整列表见 [experiment.py 第 12–30 行](../../src/kokoro/core/experiment.py#L12-L30)。[Codex.connect()](../../src/kokoro/codex/client.py#L43-L66) 最终用这些参数启动本机进程，通过 Unix socket 通信。

### 4.2 空技能列表和空工具列表有什么区别

Skill 是可加载的操作说明。模型还可能拿到 Codex 内置工具或 MCP 暴露的接口。光看 `skills=[]`，无法推断模型实际收到的工具列表。

**单轮实验**走 [experiment.options() 第 138–148 行](../../src/kokoro/core/experiment.py#L138-L148)。这是整套实现中最关键的一小段原生参数。

```python
if profiles.stateless(agent):
    # Some models repeat baseInstructions when developerInstructions is empty.
    # An explicit empty base also allows a genuine user-only control.
    args.update(
        ephemeral=True,
        isolatedDynamicTools=True,
        environments=[],
        dynamicTools=[],
        baseInstructions="",
        developerInstructions="\n".join(filter(None, [p["prompt"], *guidance])),
    )
```

- `ephemeral=True` 请求临时线程。逐题换线程还依赖上文的 `Space.load()`，两处缺一不可。
- `isolatedDynamicTools=True` 配合显式的空 `dynamicTools` 和 `environments`，用于建立无工具、无附加环境的线程。本次用实际请求检查了结果。
- `baseInstructions=""`，将显式提示和选中的文档合并到 `developerInstructions`。早期探针在另一种写法下捕获到两份相同提示。改成这样之后，默认 Clean 只有用户消息，自定义提示只出现一次。

[experiment.manifest() 第 154–164 行](../../src/kokoro/core/experiment.py#L154-L164) 在模型调用前检查服务端回执。

```python
def manifest(agent, args, result, client):
    """Keep declared capabilities separate from the server's actual response."""
    thread = result["thread"]
    isolated = bool(args.get("isolatedDynamicTools"))
    if isolated and (
        result.get("isolatedDynamicTools") is not True
        or thread.get("ephemeral") is not True
        or thread.get("environments") != []
    ):
        raise RequestError("Codex 未确认临时线程与工具隔离，已停止实验")
```

如果后端没有给出这三项确认，代码会在 `turn/start` 前退出。[拒绝路径单测](../../tests/test_profiles.py#L135-L144) 验证了只发生一次 `thread/start`，没有发题，也没有启动日常客户端。这里检查的是协议回执。完整请求内容由独立的原生回归测试验证。

**保留上下文的实验**则调用 [restrict_skills() 第 94–108 行](../../src/kokoro/core/experiment.py#L94-L108)。先请求 `skills/list` 强制刷新，对白名单之外的技能逐个调用 `skills/config/write` 禁用，再次刷新，并比较解析后的 `SKILL.md` 实际路径集合。集合不一致就停止。所有修改都落在临时配置里。这条路径仍可能包含原生内置工具。

### 4.3 用户偏好、记忆和聊天分别从哪里进入

| 能力 | 关闭时 | 开启时与代码入口 |
| --- | --- | --- |
| 用户偏好 | 不挂载偏好技能，不加入查阅指引 | [start()](../../src/kokoro/core/experiment.py#L65-L76) 加入 `kokoro-preferences`，[options()](../../src/kokoro/core/experiment.py#L119-L122) 加入查阅指引。是否实际读取仍由模型和工具执行决定 |
| 长期记忆 | 不调用记忆配置函数 | 显式选择后，经 [long_memory.configure()](../../src/kokoro/core/long_memory.py#L176-L227) 配置输入 hook、记忆 MCP 和指引。实验从空白库开始，不自动创建 Worker 或心跳 |
| 项目说明 | 禁止自动加载项目文档 | [options()](../../src/kokoro/core/experiment.py#L114-L118) 只读项目根部的普通文件 AGENTS.md，上限 32 KiB，拒绝符号链接 |
| MCP | 空名单直接返回 | [profiles.servers()](../../src/kokoro/core/profiles.py#L30-L42) 按名称解析已启用的本机配置，[options()](../../src/kokoro/core/experiment.py#L149-L151) 传给线程。记忆 MCP 有单独开关 |
| 聊天 | [加入检查](../../src/kokoro/core/chat.py#L109-L118) 和 [操作检查](../../src/kokoro/core/space.py#L1018-L1021) 拒绝访问 | 可接收聊天。发言还需要 `kokoro-space` 技能和可用连接。直接向 Worker 派题另走任务队列 |

开启偏好只说明允许读取。要证明某次回答受哪条偏好影响，需要另查实际工具调用和对照结果。

## 5. Clean 没有工具，为什么 Worker 还能自动回信

以 `send Control '计算 37×43，只返回数字。' --worker --return-result` 为例。派题者的身份、回传要求和题目正文分别保存在 [messages 表的入队记录](../../src/kokoro/core/space.py#L980-L992) 中。

[Space.tick()](../../src/kokoro/core/space.py#L1118-L1126) 在有空位时取同一会话排在最前面的任务。[delivery.dispatch() 第 53–71 行](../../src/kokoro/core/delivery.py#L53-L71) 对单轮实验省略通常会附加的同伴名称和回传提示。随后构造原生调用。

```python
params = dict(threadId=tid, input=[dict(type="text", text=text)])
if agent["profile"]:
    profile = json.loads(agent["profile"])
    params.update(model=profile["model"], effort=profile["effort"])
elif agent["memory"]:
    params["effort"] = json.loads(agent["memory"])["effort"]
elif agent["worker_model"]:
    params.update(model=agent["worker_model"], effort=agent["worker_effort"])
reply = client.request("turn/start", params)
```

所以在普通直接派题路径中，模型收到的是“计算 37×43，只返回数字。”。假设模型返回 `1591`，[完成事件处理](../../src/kokoro/core/delivery.py#L257-L279) 会核对任务完成、原发送者 SID 仍匹配、没有已有回信等条件，再把非空终答排进原发送者的队列。回传由 KoKoRo 执行，Worker 无需调用 `reply`。

这也给盲评划了一条边界。若派题者把自己的答案写在题干里，Clean 会原样看到。另有 [返工指引](../../src/kokoro/core/delivery.py#L67-L71) 等特殊消息路径。做盲评应使用普通直接派题，并事先固定题干。

## 6. 记录、重启和失败怎么处理

| 需要查的问题 | 查看位置 | 能确认什么 |
| --- | --- | --- |
| 当时给谁派了哪道题 | SQLite `messages`，Web 的[历史读取](../../src/kokoro/core/space.py#L493-L514) | 消息 ID、目标 SID、正文、任务状态和终答 |
| 这次用的哪条原生线程 | `agents/<名称>/experiment.jsonl`，见 [manifest 与 record](../../src/kokoro/core/experiment.py#L154-L185) | 用 `message` 关联消息 ID，查 `thread`、模型、档位、Codex 版本、隔离标记、指令、技能及 MCP 名称 |
| 下一次会恢复哪份历史 | [profiles.sessions()](../../src/kokoro/core/profiles.py#L113-L116) 和 [Archive.bind()](../../src/kokoro/core/archive.py#L376-L403) | 有状态实验的原生记录位于 Space 数据库同级的 `experiment-sessions/<SID>/`。单轮实验不把临时线程当成可恢复的原生记录 |

实验日志在 `turn/start` 之前写入。存在一行日志只能证明已经准备投递，成功与否仍要核对 `messages.state`。如果在启动或校验阶段就失败，可能还没有这行日志。日志含实际指令和显式加载的文档，记录 MCP 名称时不复制连接参数。不要把密钥写进提示词。

[Space.drain()](../../src/kokoro/core/space.py#L1074-L1089) 在该 SID 没有投递中或执行中的任务后回收实验进程。Researcher 下次恢复原生记录，Clean 下次创建新线程。独立进程会带来额外启动成本，本次没有测量吞吐量。

运行中断线、无法确认投递结果时，对应任务标成 `unknown`。[队列查询](../../src/kokoro/core/space.py#L1119-L1124) 会阻止同一会话的下一题越过它。[断线测试](../../tests/test_profiles.py#L170-L189) 还覆盖了日常连接断开时实验任务继续运行的情况。

为保持实验入口一致，Web [禁用终端并切到记录页](../../src/kokoro/web/static/app.js#L302-L307)，后台 [也检查终端入口](../../src/kokoro/core/space.py#L378-L404)。实验会话[不能直接分叉](../../src/kokoro/core/sessions.py#L162-L167)，[不能中途换模型或档位](../../src/kokoro/core/agent_tools.py#L93-L96)。迁移时要保留完整 Space，[只导入实验 Agent 文件夹会被拒绝](../../src/kokoro/core/archive.py#L201-L207)。

## 7. 研究中怎样做一次公平的对照

假设想验证“长期偏好能否让模型在用户没有重复说明时，仍选对报告格式”。

直接比较默认 Clean 和勾选偏好的 Agent，会同时改变偏好指引、可用技能、工具环境和历史保留方式。即使后一组得分更高，也很难解释究竟哪一项起了作用。建议分两步测。

**先测信息本身有没有用。** 两组都从 Clean 新建，模型和档位相同。甲的提示词只写“按任务要求整理周报”，乙多给一条合成偏好“我的周报默认用表格”。两组收到相同题目，同时加入明确要求“本周改用纯文本”的反例。这样能测出已知偏好对答案的影响，以及它会不会压过用户的当次改口。这个实验没有检验自动检索。

**再测 KoKoRo 能否自己找到并用对它。** 两组都从同一份 Researcher 配置开始，保持搜索等其余开关一致，每题每组使用全新 SID，只在乙组启用偏好。使用独立的合成偏好数据，并分别记录技能是否出现、是否实际读到目标记录、最终答案是否正确。这一轮评估的是整个偏好功能的效果，仍包含技能指引和工具可用性带来的差异。

若要在相同工具环境下单独比较“保留历史”和“每题重置”，当前界面没有独立的历史开关。现阶段可以让一组连续使用同一个 Researcher，另一组每道题新建一个同配置的 Researcher。实验报告还应单列启动成本和失败任务。

## 8. 如何复验这份说明

在仓库根目录运行。需要已安装的项目 Python 环境、Codex、Node.js、Playwright 和 Chromium。命令使用项目自带的验证器，它会为每套测试准备临时目录。

```sh
nightly/.venv/bin/python -Bu - <<'PY'
from scripts.verify import NET, UNIT, run
for suite, mode in [(UNIT / "test_profiles.py", ""),
                    (NET / "profile_native_checks.py", ""),
                    (NET / "profile_checks.cjs", "node")]:
    print(suite, run(suite, mode))
PY
```

本次在 macOS 和 Codex CLI 0.180.0 上复跑得到 17 项通过。

| 测试 | 数量 | 证据范围 |
| --- | ---: | --- |
| [test_profiles.py](../../tests/test_profiles.py#L34-L199) | 9 | 预设、路由、拒绝回退、日志、断线和重开。使用临时 Space 与模拟传输 |
| [profile_native_checks.py](../../tests/network/profile_native_checks.py#L19-L116) | 2 | 真实 Codex 发给本机模拟服务的请求。覆盖纯净输入、提示、文档、技能、偏好和 Researcher 历史 |
| [profile_checks.cjs](../../tests/network/profile_checks.cjs#L36-L105) | 6 | Chromium 对模拟 API 验证表单、模式切换、Worker、预设保存和详情入口 |

如果只想复核第 1 节，下面的命令会输出两次请求中的输入和工具字段，并核对实验记录中的两个线程 ID。它复用同一套临时测试环境，不读取现有会话内容。

```sh
PYTHONPATH="src:tests/network" nightly/.venv/bin/python -B - <<'PY'
from profile_native_checks import NativeProfiles
import json

case = NativeProfiles("test_clean_payload")
try:
    case.setUp()
    case.test_clean_payload()
    for body in case.bodies:
        print(body["input"], body.get("tools", "<absent>"))
    log = case.s.archive.agents / "CleanTrial" / "experiment.jsonl"
    runs = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(runs) == 2 and runs[0]["thread"] != runs[1]["thread"]
    print([(r["message"], r["thread"], r["isolated"]) for r in runs])
finally:
    case.doCleanups()
PY
```

测试证明的是这一版客户端在上述路径中构造了什么请求。外部模型服务如何处理请求、联网搜索是否成功、开启第三方工具后的资源访问范围，以及 Linux 上的行为，都需要另行验证。临时目录和只读沙箱也不能替代操作系统级的账户或网络隔离。

## 追加 · 386c143 的配置变更

上文基于 d741173。新版可独立选择历史与工具，允许零工具回放已完成的文本问答，也允许启用原生能力并每轮清空线程。原文中的单轮判断、固定沙箱、技能范围与记忆入口已经更新，详见[可配置实验与源码路径](experiment-config.md)。

### 2026-12-28 · Clean 预设变更

以上零工具 Clean 描述和演示对应早期版本。新版采用原生指令、系统技能、完全访问和保留历史的配置，见[最新配置与验证边界](experiment-config.md#clean-native)。复现历史零工具样本请使用原快照，协议测试入口为 `NativeProfiles.test_tool_free_payload`。
