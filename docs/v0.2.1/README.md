# KoKoRo 0.2.1-nightly · 后台 Runner

> 2026-12-16 的 nightly 已更新入口。运行 `kokoro` 默认进入 App Server，空输入框按 `→` 输入 `upper` 并回车。原始快照和下文的验证流程保留发布时的行为。当前操作见[使用说明](../../nightly/README.md)。

KoKoRo 负责在 Agent 外面执行用户授权的规则。工作会话和 Upper 各自持有独立的原生历史。Upper 接受管理指令，Runner 保存和执行规则，前端可随时离开。日常输入直接交给原生 Codex。没有默认定时消息，没有自主决策，没有 Web 界面。

## 验收路径

在终端执行 `kokoro --app-server --new-session clock`。完成原生登录或工作区信任提示后，单独键入 `upper`，连续按两次 Enter。向 Upper 提出下面的请求。

> 每隔 10 秒给工作 Agent 发一次消息，共 5 次。消息内容是「这是个定时消息，你report一下当前时间。」设置好后把规则 ID 告诉我。

确认 Upper 已经保存规则并空闲，按一次 Ctrl+C 返回。规则从保存时开始计时。工作会话空闲时，约在第 10、20、30、40、50 秒依次收到原文。底栏显示最近到期的规则、计数与下次时间。每条消息和回复都出现在原生会话中。实际回复时间受模型和工具执行耗时影响。

- **检查和取消**　键入 `upper` 回车，选 `timer`。输入 `cancel timer-xxxxxxxx` 并回车。只有一个运行中的定时器时可直接输入 `cancel`。取消会删除规则并撤销仍在排队的事件。已经交给 Codex 的请求需要在工作会话里按原生中断键处理。
- **不经过模型**　在同一菜单输入 `10s 5 这是个定时消息，你report一下当前时间。` 并回车，按 Esc 返回。任选一种创建方式，避免重复创建。
- **断开**　选 `detach` 后后台继续运行。用 `kokoro --app-server --resume-session clock` 接回。选 `close` 会关闭对应的原生进程。Runner 由会话启动，未安装系统自启服务。
- **异常恢复**　默认关闭。在 timer 菜单输入 `restart 1` 授权一次，`restart off` 关闭。上限可选 1 到 5。正常退出、显式关闭和用户中断不会启动恢复。重复配置会重设预算。

## 两个运行方式

| 入口 | 实际投递方式 | 使用边界 |
| --- | --- | --- |
| `kokoro --app-server` | 每个会话独立的本机 Unix socket。TUI 通过 `--remote` 连接，Runner 核对加载的线程并调用 `turn/start` | 推荐用于定时任务。空白首轮保留原进程。默认数据目录为 `shared/state/sessions-app/` |
| `kokoro` 或 `kokoro --cli` | 原生 CLI。已保存的会话使用 `codex queue --thread` | 保留默认入口和已有会话。新建空白会话尚无可排队的原生 ID，首次消息作为首轮提示重新启动空白 TUI，保留 KoKoRo SID。实测 3 秒周期可能约 10 秒后才被原生 CLI 接收 |

两个目录相互隔离。使用 `--session-root` 覆盖时请勿同时把两种后端指向同一目录。未启用 Runner 的 `--no-runner` 仅适合前台使用。纯 CLI 的队列命令和初始提示可能短暂出现在本机进程参数中，避免把密钥写入规则。旧规则缺少 `while_attached` 字段时保留原有断开后投递的行为。

## 管理命令

以下命令针对 App Server 版。纯 CLI 版去掉 `--app-server`。把 clock 和规则 ID 换成实际值。

```sh
kokoro --app-server runner status --session clock
kokoro --app-server runner timer clock 10s 5 '这是个定时消息，你report一下当前时间。'
kokoro --app-server runner rules list clock
kokoro --app-server runner receipts clock
kokoro --app-server runner cancel clock timer-xxxxxxxx
kokoro --app-server runner recovery clock 1
kokoro --app-server runner observations clock
kokoro --app-server runner recovery clock off
```

## 外层控制与故障边界

1. **规则**　Upper、菜单和命令共用 SQLite 的规则版本、计数与回执。触发条件包括间隔、持续空闲、轮次完成或失败、明确的限流错误以及原生进程异常退出。新增触发条件时保持采样和动作分离，避免自动轮次再次触发自己。
2. **投递**　按保存时间计算下一次到期。正在执行、草稿未提交、待审批或历史状态不确定时等待。错过的周期合并，默认等待 24 小时后过期。上限按已生成事件计数，取消或过期也占用名额。无法保证忙碌时依然每 10 秒完成一轮。只读取键盘输入状态和原生记录，不读取屏幕内容，不把定时消息粘贴到输入框。
3. **回执**　原生线程、轮次 ID 与正文关联每次投递。CLI 还校验投递前的上一轮，防止相同正文重复匹配。提交结果无法确认时记为 `unknown`，阻止自动重发。请先核对原生历史。投递给模型的消息可能按本机配置调用工具和消耗额度。
4. **恢复**　进程异常退出后原子扣除一次预算，沿用 SID、工作区和可核实的原生线程重新启动。App Server 意外退出也由启动器报告。不会重放初始提示、未确认的轮次或未提交草稿。普通模型错误、限流、卡住但未退出的进程不触发重启。Runner 本身或机器退出后需手动重新接入。

[使用说明](../../nightly/README.md) · [验证记录](verification.json) · [来源与校验](provenance.json) · [上一版](../v0.2.0/README.md)
