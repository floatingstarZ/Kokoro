# 源码验证

在仓库根目录运行。日常改动先跑 `--quick`，涉及原生会话、消息、浏览器或终端时再跑 `--full`。完整模式包含快速模式，两次的数字有重叠。

```sh
./nightly/setup.sh
P=nightly/.venv/bin/python
"$P" -Bu scripts/verify.py --quick
```

快速模式需要 macOS 或 Linux、Python 3.11 及以上、可用的伪终端和本机回环端口。[nightly/requirements.txt](../nightly/requirements.txt) 提供 psutil、websockets、PyYAML 和 Textual。保留源码树中的 `nightly/.venv`，部分启动脚本会直接调用它。快速模式使用模拟 CLI，无需登录或安装 Codex。

完整模式还需要 PATH 中的 Git、Codex CLI 和 Node.js，以及测试用的 pyte、Node 版 Playwright 和对应的 Chromium。可用以下命令准备测试依赖并运行。已有 Playwright 时可直接设置 `NODE_PATH` 指向其所在的 `node_modules`。Linux 还需备齐 Chromium 系统库。

```sh
P=nightly/.venv/bin/python
"$P" -m pip install pyte
PW_ROOT="$HOME/.local/share/kokoro-verify"
npm install --prefix "$PW_ROOT" --no-save --package-lock=false playwright
export NODE_PATH="$PW_ROOT/node_modules"
"$NODE_PATH/.bin/playwright" install chromium
"$P" -Bu scripts/verify.py --full
```

[验证入口](../scripts/verify.py) 自动将子进程的 `PYTHONPATH` 指向本树的 `src`。若浏览器安装到非默认目录，运行前将 `PLAYWRIGHT_BROWSERS_PATH` 设为安装时的绝对路径。完整模式会先试启动无头 Chromium，缺依赖时直接失败。

## 本版验收

v0.14.0 开发版 · 2026-12-21 · 运行源码与测试的最终提交为 `fef5c2c`。各平台分别计数。

| 环境 | 检查 | 结果 |
| --- | --- | --- |
| macOS | `--full` | 50 套、438 项通过 |
| Ubuntu 24.04.4 ARM64 虚拟机 | `--full` | 50 套、438 项通过 |
| 两端各自安装从 `06f1d26` 构建的同一个 wheel | [安装检查](../tests/installed.py) | CLI、3 项技能、TUI 样式、25 项 Web 资源和隔离 Space 通过 |

[版本日志](v0.14.0/README.md#验证记录)列出多窗口、草稿、记忆点、安装和状态查询的验证条件。

### v0.13.0 历史基线

公开 [PR #1](https://github.com/floatingstarZ/Kokoro/pull/1) 将 v0.13.0 合入 `main`。下表给出当时的结果。两端运行的是同一组用例，快速检查也包含在完整检查内。

| 环境 | 检查 | 结果 |
| --- | --- | --- |
| macOS · `28b07d1` | `--full` | 46 套、424 项通过 |
| Ubuntu 24.04 ARM64 虚拟机 · `28b07d1` | `--full` | 46 套、424 项通过 |
| macOS · 合并前干净副本 `e534e1c` | `--quick` | 15 套、130 项通过 |
| 两端各自安装同一个 wheel | [安装检查](../tests/installed.py) | CLI、3 项技能、TUI 样式、18 项 Web 资源和隔离 Space 通过 |

完整回归后至合并提交 `a0f1a7a` 仅追加版本文档。[版本记录](v0.13.0/README.md#维护简化与回归)列出了数据规模、查询次数与浏览器计时条件。要复核历史数字，请使用表中对应的提交。后续新增用例会改变汇总。

## 功能与套件

下表中网络套件都在 [tests/network](../tests/network/) 下，简称 `web` 对应 `web_checks.py`。浏览器脚本同样省略 `_checks.cjs`。每行列出运行该组所需的最低模式。

| 模式 | 套件 | 覆盖内容 |
| --- | --- | --- |
| quick | [tests](../tests/) 的 `test_gate.py`、`test_infra.py`、`test_sessions.py` | 干预策略、回放、代理采集、会话持久化、超时回执和恢复 |
| quick | `test_workspace.py`、`test_local_code.py` | 旧目录迁移、项目副本隔离、改名、复制后的信任检查与安装版恢复 |
| quick | `test_state_queries.py`、`test_web_refresh.py` | 读取 100 条记录的查询上限、队列索引、跨连接变化、快照失效、条件响应和消息归属 |
| quick | [nightly/tests](../nightly/tests/) 的 `test_input.py`、`test_resilience.py`、`test_rules.py`、`test_terminal.py` | 输入协议、故障恢复、定时与触发规则、模拟 CLI 的终端会话 |
| quick | `launcher`、`subagent` | 后台探测与端口处理、合成原生子代理事件的投影和去重 |
| quick | `team`、`tui_timer_flow` | Textual 团队导航、定时表单、重复提交与断线处理 |
| full | `nightly/tests/native_smoke.py` 分别运行 cli、app-server，`lifecycle.py`、`space_probe.py` | 真实 Codex 的定时投递、退出与重连、进程恢复、同服双线程隔离 |
| full | `web` | Web 服务、迁移、分叉、直接删除、权限、队列、文件触发、终端接入和 TUI |
| full | `peer`、`rework`、`preferences` | 委托回信、重试、返工上限、偏好读写与身份边界 |
| full | `decision`、`alignment`、`version` 及同名浏览器脚本 | 分身、Goal、巡检、对齐试验、版本提示与后台变更 |
| full | `watch` 及同名浏览器脚本 | 并排预览的条数、查询与正文上限，运行优先、掉线恢复、兼容旧后台 |
| full | Node 的 `guide`、`marks`、`composer` | 首次创建与慢响应，跨会话星标、备注与定位，模板、草稿与未确认投递 |
| full | `tabs` 驱动 `tabs`、`delete`、`preferences`、`reply`、`reply_window`、`history_scroll`，`reading_resume` 驱动同名脚本 | 多标签页、删除冲突、偏好展示、回信窗口、桌面与窄屏阅读位置 |
| full | `history_page`、`history_search`、`needs_attention` 及其浏览器脚本 | 翻页、分叉、上下文、审批替换、旧记录核对和重复点击 |
| full | `goal_summary` 及 Node 的 `goal_progress`、`font`、`refresh` | 验收证据、遗漏状态、字号、原生终端尺寸与多页刷新 |
| full | `star_summary` 及 Node 的 `star_navigation`、`network_trace` | 团队定位、同名会话、消息去向、回信链与异常数据 |
| full | `tui_reader`、`tui_goal_control` | 只读记录、分页、查找、创建 Goal 和巡检操作 |
| full | `tui_pty` | pyte 模拟 80×24 终端，验证按键、选中项、删除冲突和接入 |
| full | Node 的 `flow`、`flow_trace`、`network`、`subagent`、`compare` | Chromium 里的协作追溯、断线恢复、星图、原生子代理展示和分叉对比。`compare_checks.py` 准备临时数据并启动对应的 Node 测试 |

## 判读与扩展

- 以进程退出码和末尾汇总为准。每组打印路径和实跑数。缺必需文件或依赖时停止，运行中的组失败会继续收集其余组结果，最后列出失败组并返回非零。故障注入用例会主动产生 `runner.fault` 日志。
- Python 按本模块的 `unittest.TestCase` 直接定义的方法计数，含异步测试，排除导入和继承来的重复用例。Python 驱动的浏览器脚本随对应方法计一次。独立 Node 组按 TAP 测试数计，分叉对比只计 Node 结果。没有用例、子进程失败、缺少完成记录、跳过或未跑完都会使该组失败。
- 新用例可直接加到现有类或 Node 测试中。新增文件按 `tests/test_*.py`、`nightly/tests/test_*.py`、`tests/network/*_checks.py` 和 `tests/network/*_checks.cjs` 发现，前两类进入快速模式，后两类默认进入完整模式。独立 JS 文件用 `node:test`。Python 驱动的浏览器脚本在 `BROWSER` 登记启动方法，脚本应直接调用 `chromium.launch()`。新增必需套件时也要更新入口中的必需清单，以便检测整个文件被误删。
- 复现单项时优先看失败组名与方法名。部分文件的独立入口会省略浏览器测试，`team_checks.py` 没有独立执行入口。修复后重新运行对应模式确认汇总。

## 隔离与边界

每组使用临时 HOME、临时状态根和独立进程，保留工具搜索路径与浏览器缓存位置，不转发调用方的 Codex 会话、密钥或代理设置。模型请求由回环服务响应，浏览器使用无头 Chromium。启动器用例会模拟默认端口 8770 被占用，服务记录按临时工作目录隔离。版本用例只在临时副本中生成 Git 历史。建议串行执行，避免机器负载影响终端与浏览器时序。

每次执行只验证当前平台。跨平台验收需要在目标系统分别运行。安装包另用 [tests/installed.py](../tests/installed.py) 在源码目录外的全新安装环境验证。以上结果未覆盖真实远程 SSH 链路、实体手机、真实模型与账号、外网、其他浏览器、历史实验和 `nightly/check.sh --soak` 长时场景。原生子代理星图采用模拟事件，分身业务判断质量仍需单独验收。

## 合入前复验

v0.14.0 · 2026-12-22 · 运行源码与测试基线 `3e567b7`。前面的 438 项为较早的 Web 阶段结果，以下各组覆盖范围有重叠，分别计数。

- Ubuntu 24.04.4 ARM64 临时虚拟机运行 `scripts/verify.py --quick`，17 套、150 项通过。此次未重跑 Linux 全量浏览器和原生 Codex 检查。
- macOS 和 Ubuntu 各通过 15 项可选依赖检查。分别运行 `tests/direct_link.py`、`tests/android_link.py`、`tests/phone_link.py` 和 `tests/feishu_sdk.py`。使用隔离数据、回环服务和飞书 SDK 模拟事件，未向真实租户发送消息。
- 两端在全新环境安装同一份 wheel 并执行 `tests/installed.py`，CLI、3 项技能、TUI 样式、隔离项目和 25 项 Web 资源通过。
- Android 调试包与未签名发布包构建通过。两种构建的 lint 均为 0 错误、3 条警告，涉及 SDK 版本和备份声明。调试包签名校验通过。[手机断线恢复实测](v0.14.0/README.md#2026-12-22--手机断线恢复)单独记录。
- macOS 执行 `nightly/.venv/bin/python -Bu scripts/verify.py --full`，54 套、478 项通过，无跳过。覆盖原生 CLI 和 App Server、Web、TUI、手机管理页及移动界面。手机管理页 19 项和移动界面 1 项已包含在 478 项内。
