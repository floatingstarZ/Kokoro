# 用飞书私聊自己的 KoKoRo Agent

在手机上发 `进度` 看一个固定 Agent 是否空闲，发 `任务 请只回复「收到」` 试一次派发。机器人会把这次任务的最终答复发回你的单聊。使用飞书企业自建应用和[官方 Python SDK](https://github.com/larksuite/oapi-sdk-python) 的出站长连接，无需开放公网端口。

> **先看权限。** 允许的飞书账号相当于本机 KoKoRo 用户。默认 Agent 有 Full Access，能执行命令、读写项目外文件、联网、查看其他会话，甚至读取同一系统用户的配置。固定 SID 只限制机器人把任务交给谁。Agent 仍可按指令调用工具、委托他人，把敏感信息写进最终答复。建议使用独立系统账号、专用项目和新 Agent，飞书应用可用范围只选自己。不要把密钥、带 `#key=` 的 Web 地址或机密内容发到飞书。

## 1. 准备本机

需要 macOS 或 Linux、Python 3.11+、已登录且能正常对话的 Codex CLI。以下命令在含此功能的 KoKoRo 源码根目录执行。请给 [`feishu` 可选依赖](../pyproject.toml) 单独建环境。已验证的 `lark-oapi 1.10.0` 要求 `websockets<16`，日常 Web、CLI、TUI 不需要飞书 SDK。

```sh
V="$HOME/.local/share/kokoro/venvs/feishu"
P="$HOME/kokoro-feishu-demo"
python3 -m venv "$V"
"$V/bin/python" -m pip install '.[feishu]'
mkdir -p "$P"
"$V/bin/kokoro" web start --global -C "$P" --port 0
```

在本机浏览器打开命令输出的完整地址，新建普通 Agent，取名「飞书助手」。先在 Web 试发一句话，确认能完成。然后在同一终端读取它的完整 32 位 SID。

```sh
S=$("$V/bin/kokoro" web path -C "$P")
"$V/bin/python" -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["sid"])' "$S/agents/飞书助手/manifest.json"
```

已有可信项目可把 `P` 换为对应路径。启动命令会复用现有 Web，该服务必须支持按 SID 限定查询。`--global` 仅在新启动时使用安装版代码，保留项目副本。升级前先看[项目运行代码说明](guide.md#更新已有项目的运行代码)。

## 2. 创建飞书应用，找到自己的 open_id

1. 进入[开发者后台](https://open.feishu.cn/app)，创建企业自建应用，添加[机器人能力](https://open.feishu.cn/document/faq/trouble-shooting/how-to-enable-bot-ability)。在「凭证与基础信息」找到 App ID 和 App Secret。群自定义 Webhook 机器人不能接收这种私聊。
2. 在「权限管理」仅申请下表两项应用身份权限。保持对外共享关闭。无需通讯录、群消息、聊天记录或用户身份权限。
3. 打开 [API 调试台](https://open.feishu.cn/api-explorer)，切到**同一个应用和环境**。找一个有 `user_id_type` 或 `member_id_type` 的接口，在查询参数里选择 `open_id`，点「复制 open_id」，选自己并复制成员 ID。只用复制工具，无需运行接口。应拿到 `ou_` 开头的值，同一个人在不同应用的值不同。[官方获取步骤](https://open.feishu.cn/document/faq/trouble-shooting/how-to-obtain-openid)

| 权限 | 用途 |
| --- | --- |
| `im:message.p2p_msg:readonly` | [接收用户发给机器人的单聊消息](https://open.feishu.cn/document/server-docs/im-v1/message/events/receive) |
| `im:message:send_as_bot` | [以应用身份给指定 open_id 发消息](https://open.feishu.cn/document/server-docs/im-v1/message/create) |

## 3. 写配置并启动

首次创建独立目录和空文件。已有配置时直接编辑原文件。目录须由本人持有、权限为 `700`，配置和待办库为本人独享的 `600` 普通文件，避开软链接和硬链接。

```sh
B="$HOME/.config/kokoro/feishu"
(umask 077 && mkdir -p "$HOME/.config/kokoro" && mkdir "$B" && touch "$B/config.toml")
```

用本机文本编辑器打开 `~/.config/kokoro/feishu/config.toml`，依次填入 App ID、App Secret、自己的 open_id 和上面查到的 Agent SID。空值会被拒绝。密钥只写在该文件，避免进入命令历史、项目仓库或日志。

```toml
app_id = ""
app_secret = ""
open_id = ""
sid = ""
```

先检查本地配置、Web 和 SID。检查不会连接飞书，也无法验证飞书凭据。通过后运行第二条命令，保持终端和 Web 在线。

```sh
"$V/bin/python" -I -m kokoro.feishu -C "$P" --check
"$V/bin/python" -I -m kokoro.feishu -C "$P"
```

## 4. 订阅、发布和试用

保持机器人运行。回到飞书后台「事件与回调 → 事件配置」，选择[使用长连接接收事件](https://open.feishu.cn/document/ukTMukTMukTM/uYDNxYjL2QTM24iN0EjN/event-subscription-configure-) 并保存。添加应用身份的「接收消息」`im.message.receive_v1`（事件结构 2.0）。无需配置回调 URL。进入「版本管理与发布」，创建版本，将可用范围限制为自己，按企业流程[提交审核并发布](https://open.feishu.cn/document/best-practices/intro-to-custom-app-review)。

在飞书中搜索已发布的机器人，**用自己的账号单聊**。

| 发送的文本 | 预期行为 |
| --- | --- |
| `进度` 或 `/status` | 返回固定 Agent 的状态和排队数，不显示问题、记录或其他 Agent 名单 |
| `任务 请只回复「收到」` | 收到带短编号的提交回执，随后收到同编号的最终答复 |
| `/send 用三句话描述当前项目` | 只将命令后的文字交给同一 SID，可换行 |
| `帮助`、普通文本或不完整命令 | 返回用法，不派发 |

只接受同租户、指定应用和指定 `open_id` 的用户私聊文本。其他账号、群聊、机器人、附件和身份不完整的事件会被忽略。消息不能切换目标或收件人。Agent 改名后仍认原 SID，删除再创建同名会话需要重新核对配置。

## 停用和故障排查

- **停用**　在机器人终端按 `Ctrl+C`。Web 和已提交任务会继续运行，取消任务请在 Web 操作。配置变更后重新启动才会生效。长期停用可在飞书后台停用应用或取消订阅并发布变更。密钥可能泄露时立即轮换。若示例项目已空闲且不再需要，可另行运行 `"$V/bin/kokoro" web stop -C "$P"`。
- **本地检查失败**　核对 `P`、四项配置、文件权限和 Web 是否运行。老项目副本可能缺少限定查询。保存草稿、待任务空闲后，再按升级说明重启对应 Web。已关闭的 Agent 要在本机核实后重新打开。
- **订阅保存失败或无回信**　先启动机器人，再保存长连接。「正在启动」只表示进程已开始连接，以上线后可保存订阅、收到「进度」回复为准。检查网络能否出站访问飞书 HTTPS/WSS，确认权限、订阅、发布审核和可用范围生效，核对自己在该应用下的 `open_id`。同一应用只运行一个客户端，多端连接会分流事件。程序隐藏 SDK 原始日志，可在飞书后台核查事件投递情况。
- **回执没到或状态不确定**　先查 Web，避免重复发任务。回调按 `message_id` 去重并落盘。投递开始后只按原请求 ID 和 SID 查询，超时或进程中断不会自动重派。提交回执尽力发送，回执失败仍查询结果。任务失败、中断或缺少最终答复时只报简短状态。长任务需等本轮完成，后续其他轮次的结果不会自动转发。
- **长消息或掉线**　任务正文上限 40000 个字符，超限整条拒绝。答复按每段最多 10000 个正文字符分段。每段用独立 UUID，失败后在首次尝试起 50 分钟内用同一 UUID 重试，超时后停止重试，终端会提示在 Web 核对。[发送接口](https://open.feishu.cn/document/server-docs/im-v1/message/create) 的 UUID 去重时限为一小时。离线时无法保证收到全新事件。
- **待办和隐私**　`config.toml` 旁的 `inbox.sqlite3` 保存未派发正文、待回传文字和去重记录。已提交的任务清除本地待发正文，回传结束后清空回传文字，保留去重标识。相同应用、账号、Space 和 SID 重启后恢复待办。勿分享、入库或随意删除这些文件。KoKoRo 和飞书各自仍会保存对话。机器人只读本次任务的最终答复，无法审查 Agent 写入其中的所有敏感内容。

<details>
<summary>可选的离线自测</summary>

安装后可在源码根目录运行。两组测试都使用临时 HOME、隔离 Space 和模拟身份，拦截外联。第二组用真实 SDK 和模拟飞书连接，验证从事件接收到回复发送的过程。无需先写真实配置或启动日常 Web。

```sh
PYTHONPATH="$PWD/src" "$V/bin/python" -B tests/test_feishu.py -v
PYTHONPATH="$PWD/src" "$V/bin/python" -B tests/feishu_sdk.py -v
```

</details>
