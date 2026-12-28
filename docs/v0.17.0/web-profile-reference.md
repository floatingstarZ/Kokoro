# Web 实验配置速查 · v0.17.0

在 Web 新建 Agent 或 Worker 时打开 **Experiment Profile**。选择 **Clean** 保留原生 Codex 指令、工具和多轮历史，在独立环境中开始。**Researcher** 以 Luna 和网页检索为起点。**Daily** 沿用当前 Space 的日常配置。

**先看四项**。要改变模型看到的身份，先看 `prompt_role`。控制上一轮是否保留，看 `history`。控制长期记忆，同时看 `memory` 和 `memories`。控制能否改本机文件，看 `sandbox`。Clean 的 Full Access 允许访问实验目录以外的文件。

**怎么读表**。共 60 个字段，含 1 个预设名。表中展示新建 Clean 时的取值。10 个带 ◆ 的字段是导入完整 Profile JSON 时的必需项。缺少的其余字段采用通用默认值，可能与 Clean 不同。想只改一项，先复制完整 Clean，再改对应值。创建后配置固定，要复用请勾选 Save as New Preset。

`true` 与 `false` 是开关。`""` 代表空文本，`[]` 代表空列表。三个 token 上限填 0 表示使用 Codex 默认值。模型和提供方可能不支持所有选项。

## 基本信息与接入能力

| JSON 字段 | Clean | 可选值 | 生效方式 |
| --- | --- | --- | --- |
| `name` ◆ | `Clean` | 预设名，1–32 字符 | 只在另存时指定。与 Agent 名字分开。修改后不另存时记作 Custom，不能覆盖内置预设。 |
| `model` ◆ | `gpt-6.3-astra` | 模型 ID，1–100 字符 | 选择实际调用的模型，例如 gpt-6.3-astra、gpt-6-luna。Web 接受 ID，服务端决定可用性。 |
| `effort` ◆ | `high` | none · minimal · low · medium · high · xhigh · max · ultra · persistent | 每次请求的推理强度。模型可能只支持其中一部分。 |
| `prompt` ◆ | `""` | 文本，最多 8000 字符 | Agent 的自定义任务说明或身份。放在哪一层由 prompt_role 决定。 |
| `project_docs` ◆ | `false` | 开 / 关 | 把项目根目录的 AGENTS.md 作为额外说明。自动向上发现关闭。缺失、超限或符号链接会报错。 |
| `preferences` ◆ | `false` | 开 / 关 | 挂载 kokoro-preferences 技能。查询后才可能把偏好正文带进模型请求。 |
| `skills` ◆ | `[]` | 技能名称列表 | 只挂载选中的额外技能。内置技能和偏好技能有独立开关。 |
| `mcp` ◆ | `[]` | 服务器名称列表 | 只连接 Space 已配置且启用的服务。私有记忆由 memory 注册。每种列表最多 32 项。 |
| `chat` ◆ | `false` | 开 / 关 | 允许接收 KoKoRo 聊天。要主动用聊天命令，还需选择 kokoro-space 并具备相应权限。 |
| `web_search` ◆ | `true` | 开 / 关 | 允许 Codex 搜索网页。关时传 disabled。Shell 能否联网另看权限。 |

## Context

| JSON 字段 | Clean | 可选值 | 生效方式 |
| --- | --- | --- | --- |
| `history` | `retain` | auto · fresh · retain | fresh 每轮新开。retain 保留历史。auto 有原生能力时保留，零工具时每轮重开。 |
| `tools` | `native` | auto · none · native | native 使用原生工具。none 禁用工具。auto 依据选中的能力选择路径。见下文联动条件。 |
| `replay_limit` | `0` | 0–10000 | 仅零工具且 retain 时限制回放的完整问答轮数。0 回放全部合格问答。原生线程不按这个值截断。 |
| `memory` | `false` | 开 / 关 | 为新建的空白私有库接入 KoKoRo 记忆工具和 Hook。即使 fresh，库仍可跨轮保留。 |
| `peer_envelope` | `off` | auto · on · off | 同伴派题时增加来源及必要的回传说明。auto 仅在原生工具路径添加。群聊另行处理。 |
| `builtin_skills` | `true` | 开 / 关 | 保留 Codex 已启用的系统级技能。即使 skills 为空也可生效。 |

## Instructions

| JSON 字段 | Clean | 可选值 | 生效方式 |
| --- | --- | --- | --- |
| `prompt_role` | `native` | auto · base · developer · native | 决定保留、替换还是清空模型基础指令。具体组合见下表。 |
| `default_prompt` | `""` | 文本，最多 8000 字符 | 只有走 base 路径且 prompt 为空时使用。native 不读这条兜底文案。 |
| `developer_instructions` | `""` | 文本，最多 8000 字符 | 额外的开发者说明，可与项目文档及各项引导合并。 |
| `preference_guidance` | `false` | 开 / 关 | preferences 开启时追加查阅偏好的提示。关掉只移除提示。 |
| `chat_guidance` | `false` | 开 / 关 | 同时启用 chat 和 kokoro-space 时追加聊天操作说明。 |
| `memory_guidance` | `false` | 开 / 关 | memory 开启时追加记忆指引、身份和相关提示。关闭仍保留工具与 Hook。 |
| `project_doc_max_bytes` | `32768` | 1–1048576 | 项目根 AGENTS.md 大小上限，单位为字节。只在项目文档开启时检查。 |

## Reasoning & Output

| JSON 字段 | Clean | 可选值 | 生效方式 |
| --- | --- | --- | --- |
| `allow_provider_model_fallback` | `false` | 开 / 关 | 启动新线程时允许提供方模型回退。固定模型做实验时建议关闭。 |
| `summary` | `default` | default · auto · concise · detailed · none | 请求推理摘要的形式。none 不请求摘要。与回答篇幅分开。 |
| `model_verbosity` | `default` | default · low · medium · high | 回答的详略偏好。不会改变 effort。 |
| `service_tier` | `default` | default · fast · flex | 请求服务等级，受账号和服务支持限制。default 交给服务端。 |
| `model_context_window` | `0` | 0–100000000 | 覆盖模型上下文窗口，单位为 token。填大不保证扩展模型实际容量。 |
| `model_auto_compact_token_limit` | `0` | 0–100000000 | 覆盖自动压缩阈值，单位为 token。仍受模型窗口限制。 |
| `tool_output_token_limit` | `0` | 0–100000000 | 工具输出预算，控制回填的长度。具体截断由 Codex 执行。 |
| `output_schema` | `""` | 空串或 JSON 对象文本，最多 8000 字符 | 对最终输出施加结构约束。填 JSON Schema，留空可自由回答。 |

## Tools & Permissions

| JSON 字段 | Clean | 可选值 | 生效方式 |
| --- | --- | --- | --- |
| `web_search_mode` | `live` | live · cached | live 请求实时搜索，cached 请求缓存。完全访问且提供方允许时，Codex 0.180.0 可能把 cached 提升为 live。 |
| `search_mcp` | `auto` | auto · on · off | 搜索启用时是否请求 MCP 路由。auto 省略 useSearchMcp，由服务端选择。 |
| `shell_tool` | `on` | auto · on · off | 命令工具开关。auto 有额外挂载技能时沿用 Codex 默认，否则关闭。仅内置技能不触发此条件。 |
| `unified_exec` | `on` | auto · on · off | 统一命令执行与交互进程。auto 与 shell_tool 使用相同判断。 |
| `hooks` | `auto` | auto · on · off | Hook 功能总开关。auto 在私有记忆启用时沿用 Codex 默认，否则关闭。开启本身不会添加自定义脚本。 |
| `agents_enabled` | `true` | 开 / 关 | 映射到 agents.enabled，允许原生子智能体。与 KoKoRo Worker 管理分开。 |
| `sandbox` | `danger-full-access` | read-only · workspace-write · danger-full-access | 只读、允许写工作区、完全访问三档。完全访问允许修改实验目录以外的主机文件。 |
| `approval_policy` | `never` | never · on-request · untrusted | never 不请求交互审批。on-request 允许按需申请。untrusted 对不受信任的命令请求审批。权限仍受运行环境约束。 |

## Runtime

| JSON 字段 | Clean | 可选值 | 生效方式 |
| --- | --- | --- | --- |
| `workspace` | `temporary` | temporary · persistent | temporary 使用临时工作目录。persistent 为该会话保留文件。即使 fresh 也可能读到旧文件。 |
| `auth` | `auto` | auto · file · key · none | auto 使用可用凭据。file 只接入登录文件，key 只继承 API Key，none 不接入这两种凭据。不要在表单填写密钥。 |
| `inherit_proxy` | `true` | 开 / 关 | 向实验进程传递已有的代理环境变量。关闭不会修改系统代理。 |
| `check_for_update_on_startup` | `false` | 开 / 关 | 传给实验进程的 Codex 启动更新检查开关。不会修改主机系统更新设置。 |

## Codex Feature Flags

| JSON 字段 | Clean | 可选值 | 生效方式 |
| --- | --- | --- | --- |
| `apps` | `false` | 开 / 关 | 应用连接器支持，实际连接需要相应授权。 |
| `plugins` | `false` | 开 / 关 | 插件发现和加载。实验的临时 HOME 不会自动继承个人插件目录。 |
| `memories` | `false` | 开 / 关 | Codex 原生记忆特性。与 KoKoRo 的 memory 独立，临时 HOME 不会直接复用个人记忆库。 |
| `external_agent_memory_import` | `false` | 开 / 关 | 允许原生外部智能体记忆导入功能。打开不代表已经导入记录。 |
| `multi_agent` | `true` | 开 / 关 | 原生协作开关，0.180.0 标为 deprecated。不会自动创建 KoKoRo Worker。 |
| `multi_agent_v2` | `false` | 开 / 关 | 原生第二版多智能体机制。是否可用取决于版本。 |
| `goals` | `true` | 开 / 关 | 原生目标管理能力。打开不会自动设置目标或心跳。 |
| `sleep_tool` | `true` | 开 / 关 | 允许使用原生等待工具。与后台定时任务分开。 |
| `image_generation` | `true` | 开 / 关 | 允许模型使用图像生成能力。 |
| `view_image` | `true` | 开 / 关 | 允许模型查看本地图片。 |
| `skill_mcp_dependency_install` | `false` | 开 / 关 | 允许技能依赖的 MCP 服务安装流程。关闭可减少实验中途引入新服务。 |
| `browser_use` | `true` | 开 / 关 | 浏览器操作能力。与 Web Search 分开。 |
| `computer_use` | `true` | 开 / 关 | 计算机交互能力。是否具备实际执行环境另看客户端。 |
| `shell_snapshot` | `true` | 开 / 关 | 允许 Codex 捕获并复用 Shell 环境快照。 |
| `statsig_gates` | `false` | 开 / 关 | 允许 Codex 使用远程特性控制。关闭可减少远端开关对实验的影响。 |
| `daemon_auto_start` | `false` | 开 / 关 | 允许 Codex 自动启动相关后台进程。 |
| `tool_suggest` | `true` | 开 / 关 | 启用原生工具推荐能力，实际推荐取决于运行时。 |

## 如何控制 Base Instructions

| prompt_role | 基础指令 | 自定义 prompt |
| --- | --- | --- |
| `native` | 省略 baseInstructions，保留 Codex 默认指令 | 非空时追加到 developerInstructions |
| `base` | 直接替换 | 取 prompt，留空时取 default_prompt。两者都空时清空基础指令 |
| `developer` | 显式传空字符串 | 追加到 developerInstructions |
| `auto` | 依据工具模式 | 原生工具走 base，零工具走 developer |

`baseInstructions` 和 `developerInstructions` 是 KoKoRo 组装出的线程参数，未单独占用表单字段。清空基础指令后，工具、权限和协作信息仍可能出现在请求中。想保留原生指令并增加研究角色，选 native 并填写 Prompt 即可。

## 做对照时最容易混淆的三个设置

1. **每轮重开**。把 history 改成 fresh。若还启用了长期记忆、持久目录或外部服务，信息仍可能跨轮出现。
2. **零工具**。仅把 Clean 的 tools 改成 none 会报冲突。先关闭偏好、自选和内置技能、MCP、搜索、聊天、私有记忆、agents_enabled 以及全部 Feature Flags。将 hooks、shell_tool、unified_exec 设为 off。要保留最近两轮问答，选 retain 并将 replay_limit 设为 2。
3. **关闭记忆**。同时关闭 memory 和 memories。若还要求不带入用户习惯，另关 preferences、项目说明及相关技能。完全访问时工具仍可能主动读取文件。

## 从界面到请求

[表单与 JSON 导入](../../src/kokoro/web/static/sessions.js) → [字段与校验](../../src/kokoro/core/profile_options.py) → [预设与快照](../../src/kokoro/core/profiles.py) → [进程、线程、轮次请求](../../src/kokoro/core/experiment.py)

Profile 只接收已登记字段。任意启动参数、原始凭据和自定义 Hook 命令不在该表单中。
