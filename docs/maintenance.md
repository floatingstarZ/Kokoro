# KoKoRo 源码与故障排查

本文对应[v0.14.0 开发版](v0.14.0/README.md)。新用户请从[首次使用](guide.md)开始。早期 `main_test` 的验证记录保留在文末。

## 从入口找到实现

`./nightly.sh web` 与 `./nightly.sh tui` 经 [kokoro_web.py](../src/kokoro_web.py) 进入 [launcher.py](../src/kokoro/web/launcher.py)。安装版的 [kokoro.cli](../src/kokoro/cli.py) 也把这两个命令交给同一启动器。调试前先确认项目和实际加载的源码。

| 要确认什么 | 从哪里查 |
| --- | --- |
| 当前服务和共享目录 | `./nightly.sh web status -C "$P"` 和 `./nightly.sh web path -C "$P"`。单独查询不会创建或迁移 Space。 |
| 加载哪份源码 | `./nightly.sh web open -C "$P"` 会启动或复用服务，摘要中看 **Code**。默认使用项目副本。调试仓库本身时按[切换步骤](guide.md#更新已有项目的运行代码)从停服状态用 `--global` 启动。 |
| 服务记录与日志 | [runtime.py](../src/kokoro/runtime.py) 的 `machine_dir` 计算路径。默认布局下，服务控制信息和 `web.log` 留在本机 `~/.local/share/kokoro/runtime/` 下对应的子目录。优先看启动失败时给出的日志路径。 |

### 按现象定位

| 现象 | 入口与要核对的内容 |
| --- | --- |
| 项目移动后会话为空 | [runtime.py](../src/kokoro/runtime.py) 计算目录，[local.py](../src/kokoro/web/local.py) 检查项目代码来源。先看 `-C`、`KOKORO_SPACES` 和 `.kokoro/id`，再看 [archive.py](../src/kokoro/core/archive.py) 的会话导入。 |
| 状态或待办对不上 | [space.py](../src/kokoro/core/space.py) 生成快照，[attention.py](../src/kokoro/core/attention.py) 核对原任务、会话与审批，[server.py](../src/kokoro/web/server.py) 决定是否复用页面快照。写入时会再次校验。 |
| 回信没有对应委托 | [delivery.py](../src/kokoro/core/delivery.py) 处理完成事件，[network.js](../src/kokoro/web/static/network.js) 按双方 SID 画线，[trace.js](../src/kokoro/web/static/trace.js) 依消息 ID 查询委托与回信。避免按显示名称关联同名会话。 |
| 检索命中后位置跳动 | [history.py](../src/kokoro/core/history.py) 负责分页与继承记录标识，[reader.js](../src/kokoro/web/static/reader.js) 保存可见位置，[history-search.js](../src/kokoro/web/static/history-search.js) 处理命中与返回。 |
| 新页打开了终端 | [sessions.js](../src/kokoro/web/static/sessions.js) 渲染箭头，[app.js](../src/kokoro/web/static/app.js) 的 `openTab` 决定视图。检查使用的是 ↗ 还是沿用当前视图的菜单。 |
| 并排卡片缺失 | [watch.js](../src/kokoro/web/static/watch.js) 只在面板打开且有勾选时随状态请求传 SID。[watch.py](../src/kokoro/core/watch.py) 在同一快照内按名称索引读取，再核对 SID。检查后台是否有新版资源和对应独立消息。 |
| 记忆点或模板换端口后不可见 | [marks.js](../src/kokoro/web/static/marks.js) 与 [templates.js](../src/kokoro/web/static/templates.js) 使用浏览器本地存储，先回到原地址和项目。恢复记录草稿依赖同页 `sessionStorage`。 |
| 新手示例无法填入 | 在 [guide.js](../src/kokoro/web/static/guide.js) 中检查原草稿、会话身份和并发创建结果。实际发送仍走常规记录输入框。 |
| TUI 的选中行或表单异常 | [dashboard.py](../src/kokoro/tui/dashboard.py) 管导航，[rows.py](../src/kokoro/tui/rows.py) 管会话树，[inputs.py](../src/kokoro/tui/inputs.py) 管输入。记录与 Goal 分别见 [reader.py](../src/kokoro/tui/reader.py) 和 [goals.py](../src/kokoro/tui/goals.py)。 |

对应测试见[功能与套件](verification.md#功能与套件)。[当前验收](verification.md#本版验收)列出两端实测结果。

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

## 历史记录 · main_test

以下为从 v0.11.0 分出的 `main_test` 在合回主线前的记录，保留当时的分支状态和测试数字。

### 本次验证范围

在 `15e69f3` 上，macOS 通过 217 项检查，包含 Chromium 交互、原生终端、项目单元测试和 nightly。Linux ARM64 虚拟机通过 111 项检查，覆盖启动器、Web 服务、协作、决策、TUI 和后台版本识别。两端的用例有重叠。测试使用临时 Space 和本地模拟模型。

另在临时工作树中整合 v0.12.0（`fdc1934`），手动处理两处直接删除和异常分类的冲突后，偏好、删除、会话迁移、浏览器和版本检查共 17 项通过。后续整合仍需保留 v0.12.0 的删除条件，并把状态冲突映射为 `Conflict`。这些 v0.12.0 功能未并入本分支。

### Web 对照复验

以 `main` 的 `b51f330` 为基准，使用独立的临时 Space、Chromium、真实 Codex CLI 和本地模拟模型。复跑了会话、分叉、终端滚动、多标签页、Worker、协作回信、星图、决策分身、Goal、定时消息和触发器。原生子代理星图用合成事件验证。并发改名冲突仍提示用户重新打开窗口，HTTP 状态码由 400 细分为 409。

- 终端状态面板打开时，中断一次状态请求，保持终端数据不变。重连后表格和草稿都保留。连续中断 6 次后，两个版本都自动恢复。
- 星图先断线 5 次，再返回一次非 JSON 的 HTTP 503。恢复正常响应后重新显示实时连接。
- 360 × 740 下可看到完整 Goal 表单。320 × 568 下输入区可滚动，提交按钮保持可见。验收达标后不再显示暂停说明。

本轮 macOS 219 项、Linux ARM64 111 项检查通过，两个平台有重复用例。并行首轮中 macOS 有一次临时目录清理失败，Linux 有 4 个终端用例未在时限内显示首屏。单独复跑 macOS Web 组 42 项和 Linux 团队及终端组 15 项均通过。
