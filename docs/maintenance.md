# KoKoRo 源码与故障排查

`main_test` 从稳定版 v0.11.0（`b51f330`）分出。以下路径适用于源码工作树。Space 的目录计算、会话 ID 和迁移格式保持不变。

## 从入口找到实现

`./nightly.sh web` 与 `./nightly.sh tui` 经 [src/kokoro_web.py](../src/kokoro_web.py) 启动。Python 的 [kokoro.cli](../src/kokoro/cli.py) 也把显式的 `web` 和 `tui` 命令交给同一个启动器。旧的实验命令仍由原来的命令行解析器处理。

| 原先在 `exps/002_agent_network/` 中的文件 | 现在的位置与职责 |
| --- | --- |
| `web.py` | [launcher.py](../src/kokoro/web/launcher.py) 发现和复用服务，[server.py](../src/kokoro/web/server.py) 处理 HTTP 请求 |
| `space.py` | [space.py](../src/kokoro/core/space.py) 管理共享状态和调度，[sessions.py](../src/kokoro/core/sessions.py) 管理会话，[delivery.py](../src/kokoro/core/delivery.py) 投递消息和处理事件，[client.py](../src/kokoro/codex/client.py) 与 Codex 通信 |
| `app.js` | [web/static/](../src/kokoro/web/static/) 下的 `app.js` 协调页面，`api.js` 处理请求，`sessions.js` 管理会话菜单，`collaboration.js` 展示委托与回信，`network.js` 绘制星图 |
| `tui.py`、`team.py` | [tui/](../src/kokoro/tui/) 下的 `dashboard.py` 和 `team.py`，原生终端接入在 `attach.py` |
| `*_checks.py`、`*_checks.cjs` | [tests/network/](../tests/network/)，从仓库根目录按 [README](../README.md#运行隔离专项测试) 运行 |

原实验目录只为 `web.py` 和 `web_checks.py` 保留命令入口。例如以下专项检查仍可直接运行。

```sh
nightly/.venv/bin/python -Bu exps/002_agent_network/web_checks.py test_portable
```

## 为什么没有启动第二个后台

`kokoro web status` 读取当前工作目录的服务记录，再探测控制接口。没有记录或连接被拒绝时，启动器还要检查目录锁。锁空闲才判定未运行。锁被持有时，启动命令会等待服务就绪，状态查询会提示服务正在启动或停止。

记录损坏、读取权限不足、探测超时都会报告错误。先处理提示中的原因，再重试。只有默认端口 8770 被占用时才自动换端口。指定非零端口时绑定失败会终止启动，具体原因可在本机 `web.log` 查看。显式指定 `--port 0` 表示由系统分配。

## 从错误码判断下一步

业务逻辑只在能明确解释错误时抛出[请求异常](../src/kokoro/errors.py)。HTTP 层将异常转为状态码和 JSON，保留 `error` 文本，前端用 `code` 判断行为。原生终端保留 JSON-RPC 数字错误码。

| HTTP | code | 下一步 |
| --- | --- | --- |
| 400 | `invalid_request` | 检查请求参数或格式 |
| 404 | `session_missing` | 刷新会话列表，核对原会话是否存在 |
| 409 | `conflict` | 核对工作目录和会话当前状态 |
| 502 | `codex_rpc` | 按方法名和 Codex 返回码查本机日志 |
| 500 | `internal_error` | 查看本机 `web.log` 中的完整异常链 |

页面可见时，网络中断或 HTTP 5xx 不会停止状态轮询。连接恢复后，终端状态和星图会自动更新。后台标签页暂停轮询，切回时再刷新。状态轮询只读取数据，不会自动重发任务。提交任务后如果连接中断，先核对原委托、原生记录和实际产物。自动重发可能重复执行任务。

## 本次验证范围

在 `15e69f3` 上，macOS 通过 217 项检查，包含 Chromium 交互、原生终端、项目单元测试和 nightly。Linux ARM64 虚拟机通过 111 项检查，覆盖启动器、Web 服务、协作、决策、TUI 和后台版本识别。两端的用例有重叠。测试使用临时 Space 和本地模拟模型。

另在临时工作树中整合 v0.12.0（`fdc1934`），手动处理两处直接删除和异常分类的冲突后，偏好、删除、会话迁移、浏览器和版本检查共 17 项通过。后续整合仍需保留 v0.12.0 的删除条件，并把状态冲突映射为 `Conflict`。这些 v0.12.0 功能未并入本分支。

## Web 对照复验

以 `main` 的 `b51f330` 为基准，使用独立的临时 Space、Chromium、真实 Codex CLI 和本地模拟模型。复跑了会话、分叉、终端滚动、多标签页、Worker、协作回信、星图、决策分身、Goal、定时消息和触发器。原生子代理星图用合成事件验证。并发改名冲突仍提示用户重新打开窗口，HTTP 状态码由 400 细分为 409。

- 终端状态面板打开时，中断一次状态请求，保持终端数据不变。重连后表格和草稿都保留。连续中断 6 次后，两个版本都自动恢复。
- 星图先断线 5 次，再返回一次非 JSON 的 HTTP 503。恢复正常响应后重新显示实时连接。
- 360 × 740 下可看到完整 Goal 表单。320 × 568 下输入区可滚动，提交按钮保持可见。验收达标后不再显示暂停说明。

本轮 macOS 219 项、Linux ARM64 111 项检查通过，两个平台有重复用例。并行首轮中 macOS 有一次临时目录清理失败，Linux 有 4 个终端用例未在时限内显示首屏。单独复跑 macOS Web 组 42 项和 Linux 团队及终端组 15 项均通过。
