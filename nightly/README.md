# KoKoRo 0.2.1-nightly 使用说明

进入 0.2.1 请运行 `kokoro nightly`。默认使用 App Server 和原生 Codex 终端，空输入框按 `→` 打开底栏。普通输入里的 `upper` 和 `upper:` 会直接发给 Codex。只有用户主动配置的规则会自动投递。

## 启动与选择会话

需要 Python 3.11 以上、可用的本机 `codex` 命令和交互式终端。新环境在仓库根目录先执行 `./nightly/setup.sh`，再运行 `./nightly.sh nightly`。

- `kokoro nightly` 和 `kokoro --app-server` 打开同一组会话。旧版纯 CLI 会话通过 `kokoro --cli` 访问。Runner 管理命令也遵循相同的选择。
- 启动页按 Enter 新建，再按 Enter 自动命名。输入 `i 1` 查看第一条会话的详情，输入 `1` 恢复。也可使用名称或完整 SID。输入 `r 1` 改名，`l` 刷新，`q` 退出。
- 已在其他终端打开的会话，可以在原终端按 `→` 输入 `detach` 并回车后再接入。原生登录、信任提示和审批仍由 Codex 处理。

```sh
kokoro --new-session 论文实验 -C "$HOME/kokoro"
kokoro --list-sessions
kokoro --resume-session 论文实验
kokoro --export-session 论文实验 --export-format md
```

## 底栏命令

在空输入框按 `→`，底栏显示工作会话的 Triggers 和 Events，最多各两条。展开时每秒刷新。看到「命令 ›」后可以输入命令并按回车。输入 `menu` 打开完整菜单。Esc 或 Ctrl+C 收起命令栏。普通输入时 `←` 和 F3 由原生终端处理。

只要还有文字或空格，即使光标已到行首或行尾，右键仍交给 Codex。历史记录、粘贴、多行或附件等无法确认草稿状态时，也保留原生按键行为。等输入框完成提交后再按右键。KoKoRo 不读取屏幕内容。

| 命令 | 操作 |
| --- | --- |
| `upper` | 切换到配对的 Upper Agent。首次使用自动创建，之后复用其独立对话。 |
| `agent` | 在 Upper 中返回工作会话。空闲且没有草稿时也可以按 Ctrl+C 返回。正在执行时 Ctrl+C 仍交给原生 Codex。 |
| `menu` | 显示完整管理菜单，可用方向键选择。 |
| `saved`、`new`、`rename` | 切换或恢复、新建、改名。配对和规则跟随 SID。 |
| `timer` | 管理工作会话的规则，查看最近回执。直接在本地保存，无需模型。 |
| `note` | 将文字保存到当前会话的 `upper/` 目录，格式为 Markdown。 |
| `detach` | 断开本前端并释放输入权。Runner 保留已打开的原生进程。 |
| `close` | 确认目标并输入 `yes`，结束当前会话进程。保留已落盘的历史。 |

## 给原会话定时发消息

1. 在空白输入框按 `→`，输入 `upper` 并回车进入 Upper Agent。
2. 告诉它「每隔 10 秒给工作 Agent 发一次消息，共 5 次，原文是『这是个定时消息，你report一下当前时间。』」。确认保存并等 Upper 空闲后按 Ctrl+C。计时从保存时开始，前台连接和断开后都能投递。
3. 工作会话底部显示规则 ID、已生成次数和下次到期时间。按 `→` 输入 `timer` 并回车，空行回车刷新。输入 `cancel ID` 取消后续消息和仍在排队的事件。只有一个待发定时器时可输入 `cancel`。已交给 Codex 的请求由原生中断键处理。
4. 也可以直接在 `timer` 中输入 `10s 5 这是个定时消息，你report一下当前时间。` 并回车，按 Esc 返回。可用秒 s、分 m 或小时 h。支持 `pause ID` 和 `resume ID`。
5. 如需异常退出恢复，在 `timer` 输入 `restart 1`，授权最多重启一次。输入 `restart off` 关闭。默认关闭，不重发旧提示。

忙碌、草稿、状态不确定时延后，错过的周期合并，等待中的事件默认 24 小时过期。取消、过期或失败也占已生成次数。投递可能消耗本机模型额度。纯 CLI 首轮需重启空白 TUI，后续原生队列在本机实测可能有近 10 秒延迟。短周期建议沿用默认的 App Server。详见[双版本验收与管理命令](../docs/v0.2.1/README.md)。

## 复杂规则与排查

进入 Upper Agent 后可以直接提出管理需求，比如“父会话下次限流时，请你检查原因并给出建议，只触发一次，不重跑。保存后读回规则。”它使用与用户相同的管理命令。可用触发器包括周期、持续空闲、成功、失败、结构化限流。规则可选仅记录 `notify` 或就绪后发送 `auto_when_ready`。普通事件规则默认要求接收方进程已启动且前端断开。新建周期规则默认允许前台投递。

```sh
kokoro runner status --session 论文实验
kokoro runner rules list 论文实验
kokoro runner events 论文实验
kokoro runner receipts 论文实验
kokoro runner receipts 论文实验_Upper
```

- `delivery_blocker` 解释当前为何无法投递。处理审批或保留草稿后，先在原终端检查，确认可以清空输入时可按 Ctrl+U。
- `receipts` 按接收方查询。若看到 `unknown`，先核对原生历史和轮次 ID。Runner 不会盲目重发，未核实期间会阻止向同一目标继续投递。
- 断开后再次接入会复用存活进程。Runner 停止或机器重启后，用 `--resume-session` 恢复已保存的原生历史，在途进程和未提交草稿可能丢失。没有系统常驻服务。
- `kokoro runner stop` 会停止本会话根目录对应的 Runner 及其全部会话。单独退出一个会话用菜单的 `close`。`./nightly.sh --no-runner` 仅前台直连，不能后台投递或断开保活。

## 数据与验证

纯 CLI 的会话和 SQLite 默认保存在 `shared/state/sessions/`，App Server 版在 `shared/state/sessions-app/`。通过 `KOKORO_SESSION_ROOT` 可整体切换，管理命令与启动命令请用同一目录。`KOKORO_CODEX` 指定原生命令。`KOKORO_NATIVE_HOME` 默认取 `CODEX_HOME` 或 `~/.codex`。

新会话有独立的原生历史。首次准备时复制已有的 `config.toml` 和 `AGENTS.md`，通过符号链接复用已有登录、规则和技能。**登录资料可能共享，配置副本、历史和终端输出可能含敏感内容。** 默认按每次 PTY 启动保留最多 8 段录制，每段约 8 MiB。可在 [runner.toml](config/runner.toml) 把 `[recording]` 下的 `enabled` 设为 `false`，重启 Runner 生效。不要分享整个状态目录。

```sh
./nightly/check.sh             # 临时会话、离线规则和模拟终端
./nightly/check.sh --native    # 两种后端、真实 Codex、本地模拟响应
./nightly/check.sh --soak      # 两版分别执行 10 秒 × 5 次和故障恢复
```

本版基于用户提供的 BaseAgent 0.6.4-nightly 源码适配。参见[版本说明](../docs/v0.2.1/README.md)、[验证记录](../docs/v0.2.1/verification.json)和[开发交接](HANDOFF.md)。
