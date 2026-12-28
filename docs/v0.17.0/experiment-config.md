# 如何配置一个可重复的 KoKoRo 实验

实现版本 `386c143` · v0.17.0 · 2026-12-28

想知道一次回答有没有用到上一轮，最直接的办法是拿两个全新的 Agent，给相同的两道题，只改一个设置。旧版在开启搜索时也会保留历史，两个变量会一起变。现在可以分别选择历史、工具、偏好和记忆。**比较实验时，请明确指定历史和工具模式。** 两个 `auto` 保留旧版的联动行为。

## 一个可以直接试的对照

在 Web 的「新建 Agent」或「新建 Worker」里选择 Clean。点「编辑 JSON」，粘贴下面的配置，应用后勾选「另存为新预设」，填写唯一的预设名。也可以直接改表单。

```json
{
  "name": "RecallOne",
  "model": "gpt-6-luna",
  "effort": "high",
  "prompt": "",
  "preferences": false,
  "skills": [],
  "mcp": [],
  "project_docs": false,
  "chat": false,
  "web_search": false,
  "history": "retain",
  "tools": "none",
  "memory": false,
  "replay_limit": 0
}
```

第二个 Agent 只把 `history` 改成 `fresh`，另取一个名字。分别发第一题「请记住代号 F7Q，只答收到」，再发「我刚才给你的代号是什么？不知道就答不知道」。Web 两边都有历史，第二次模型请求中只有 retain 组带着旧问答。判断实验条件看请求记录，模型是否答对是另一个问题。

详情里的「查看实验配置」可复制完整 JSON。创建时冻结配置，改版通过新会话和新预设完成。Daily 走原有日常路径。实验配置只影响这次新建的 Agent 或 Worker，不改变负责人的环境。

## 四种组合

| history | tools | 下一轮怎么开始 | 能带过去的内容 |
| --- | --- | --- | --- |
| fresh | none | 临时隔离线程 | 当前输入和显式指令 |
| retain | none | 临时隔离线程，先调用 `thread/inject_items` | 同一 SID 成功完成的文本问答，按时间顺序回放 |
| fresh | native | 每轮新开临时原生线程 | 当前输入与所选原生能力 |
| retain | native | `thread/resume` | Codex 保存和管理的原生上下文 |

零工具回放按数据库插入序读取，略过定时、聊天、未完成、空输入或空回答。只回放 `body` 和 `output`，不重放工具事件、指令包裹或中间推理。`replay_limit` 为 0 时回放全部合格记录，正数限制为最近 N 轮。长会话仍受原生请求大小和上下文窗口限制。回放失败会停止本次投递。

`fresh` 只控制线程。若另外选择了持久工作目录、私有记忆或能访问外部数据的服务，它们仍可能跨轮带入信息。严格对照从 Clean 开始，关闭这些来源。需要单测偏好的影响时，两边都固定 `tools=native`、`history=fresh`，只改 `preferences`。还可关闭 `preference_guidance`，单独检查挂载偏好技能和主动提示查阅的差别。

## 配置清单

完整快照有 59 个键，包含预设名。原 10 个基础键仍必填，另 49 个键缺省时按服务端定义补全。打开「复制 JSON」可获取本机实际默认值。

| 范围 | 配置键 | 使用要点 |
| --- | --- | --- |
| 基础 | `name`、`prompt`、`model`、`effort`、`preferences`、`skills`、`mcp`、`project_docs`、`chat`、`web_search` | 技能和 MCP 按本机名称勾选。偏好和私有记忆各用独立开关 |
| 上下文 | `history`、`tools`、`replay_limit`、`memory`、`peer_envelope` | 私有记忆新建空库，不继承个人历史。委托前缀可独立开关 |
| 提示 | `prompt_role`、`default_prompt`、`developer_instructions`、`preference_guidance`、`chat_guidance`、`memory_guidance`、`project_doc_max_bytes` | developer 与 base 分开设置。三项 guidance 只控制引导文字 |
| 推理和输出 | `allow_provider_model_fallback`、`summary`、`model_verbosity`、`service_tier`、`model_context_window`、`model_auto_compact_token_limit`、`tool_output_token_limit`、`output_schema` | 数值 0 沿用原生设置。结构化输出填 JSON 对象文本，支持范围由模型决定 |
| 工具和权限 | `web_search_mode`、`search_mcp`、`shell_tool`、`unified_exec`、`hooks`、`agents_enabled`、`sandbox`、`approval_policy` | 搜索可选缓存或实时。只读为默认，完全访问允许改动主机文件 |
| 环境 | `workspace`、`auth`、`inherit_proxy`、`check_for_update_on_startup` | 持久工作目录按 SID 分开。代理开关仅控制环境变量。凭据可选自动、登录文件、环境 Key 或都不传 |
| Codex 特性 | `apps`、`plugins`、`memories`、`external_agent_memory_import`、`multi_agent`、`multi_agent_v2`、`goals`、`sleep_tool`、`image_generation`、`view_image`、`skill_mcp_dependency_install`、`browser_use`、`computer_use`、`shell_snapshot`、`statsig_gates`、`daemon_auto_start`、`tool_suggest` | 默认全关。原生 memories 和 KoKoRo 的 memory 分开。实际能力受 Codex 版本、账号和服务限制 |

`tools=none` 与显式开启原生能力冲突时，后端列出冲突项并拒绝创建。私有记忆需要 Hooks。控制面只导出实验参数，不接受任意启动命令、Hook 路径、任意环境变量和整份个人 config.toml。选中的服务仍会在本机使用自己的连接信息。提示词和手填内容会留在快照与日志里，请勿填写密钥。

## 代码路径与证据

| 环节 | 源码和函数 | 可以检查什么 |
| --- | --- | --- |
| Web 表单 | [sessions.js](../../src/kokoro/web/static/sessions.js#L386) 的 `profileField`、`bindProfileEditor`、`create` | 按服务端 schema 生成表单、读写 JSON、提交 Agent 和 Worker |
| 可选项 | [profile_options.py](../../src/kokoro/core/profile_options.py#L37) 的 `FIELDS` 与 [validate](../../src/kokoro/core/profile_options.py#L142) | 类型、默认值、枚举、范围与冲突条件 |
| 快照 | [profiles.py](../../src/kokoro/core/profiles.py#L65) 的 `schema`、`resolve`、`attach` | 可用名称、旧配置补全、保存配置。仅用户提交自定义对象，Agent 使用命名预设 |
| 进程 | [experiment.py](../../src/kokoro/core/experiment.py#L13) 的 `flags`、`start`、`restrict_skills` | 临时 HOME、环境变量筛选、原生特性和实际技能核对 |
| 线程 | [space.py](../../src/kokoro/core/space.py#L296) 的 `load` 和 [experiment.py](../../src/kokoro/core/experiment.py#L117) 的 `options`、`manifest`、`replay` | 决定启动或恢复。原生服务确认隔离后才能回放 |
| 请求 | [delivery.py](../../src/kokoro/core/delivery.py#L53) 的 `dispatch` 和 [turn_options](../../src/kokoro/core/experiment.py#L174) | 在 `turn/start` 传递模型、推理强度、摘要与输出约束 |

每次实验的 `experiment.jsonl` 记录请求配置、线程、模型、沙箱、技能、MCP 名称，零工具回放另记历史消息编号。配置快照表示请求的设置，无法证明所有原生特性都生效。模型请求可用[原生协议测试](../../tests/network/profile_native_checks.py)中的本地模拟端点核对。

本次验证覆盖 13 项后端单测、5 项原生协议测试、11 项 Chromium 测试。使用本机 Codex 0.180.0，未请求外部模型。复跑命令见[原实现导读](experiment-profiles.md)的验证部分。

## 追加 · Web 英文术语

Agent 和 Worker 的实验面板现名为 **Experiment Profile**。选择预设后用 **Edit JSON** 编辑，点 **Apply JSON** 应用。勾选 **Save as New Preset** 可另存。打开会话详情里的 **View Profile** 查看英文标签及对应的 Profile JSON 键，使用 **Copy JSON** 复制。

**KoKoRo Private Memory** 对应 `memory`，控制 KoKoRo 的独立记忆库。**Codex Feature Flags** 下的 `memories` 是 Codex 原生开关。该组 17 项沿用原始 flag 名称。已有预设、键名、默认值和可选值都保持不变。

<a id="clean-native"></a>
## 2026-12-28 · 内置 Clean 与原生配置

新版覆盖前文对内置 Clean 的描述。只影响按名称新建的 Clean。日常路径、Researcher、旧实验快照和显式传入的旧 JSON 均保留旧行为。

| 位置 | 新建 Clean 的有效设置 |
| --- | --- |
| Profile | `gpt-6.3-astra`、`high`、`history=retain`、`tools=native`。不同实验请分开创建。 |
| App Server | `shell_tool=on`、`unified_exec=on`，保留启用中的系统技能。自选技能和 MCP 为空。偏好、聊天、私有记忆、原生记忆、插件、项目说明和 Hook 默认关闭。 |
| thread/start | `prompt_role=native` 省略 `baseInstructions`。只有额外内容才发送 `developerInstructions`。显式选择旧的 `developer` 仍会传空基础指令。 |
| 权限 | `danger-full-access`、`approvalPolicy=never`。临时工作目录用于避免带入实验上下文，命令仍可读写目录外的文件。 |
| 搜索 | `config.web_search=live`。Codex 0.180.0 在完全访问下可能把 cached 升为 live。禁用搜索工具请关闭 Web Search。Shell 联网权限另计。 |

[配置入口](../../src/kokoro/core/profiles.py) · [请求构造](../../src/kokoro/core/experiment.py) · [协议测试](../../tests/network/profile_native_checks.py)

使用真实 App Server 连接本机模拟 Responses 服务，核验 Astra 的原生指令、命令工具、同会话历史和新线程隔离。在 gpt-5.4 请求中验证搜索工具允许外部访问。Astra 样本未见独立搜索工具声明，未验证真实联网搜索。
