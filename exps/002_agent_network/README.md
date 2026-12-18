# 002 · 工作目录与平级 Agent

[使用说明](../../docs/v0.3.0/README.md) · 仓库根目录运行 `./nightly.sh web`。

> 本页保留实验时的命令和结果。当前运行代码在 [src/kokoro](../../src/kokoro/)，专项测试在 [tests/network](../../tests/network/)。新命令见[开发与验证](../../README.md#开发与验证)。

## 旧源码路径对照

历史版本文档中的 `exps/002_agent_network/` 指向当时的目录。下表可用于定位现行实现。

| 原文件 | 当前入口 |
| --- | --- |
| `space.py` | [Space](../../src/kokoro/core/space.py) · [会话](../../src/kokoro/core/sessions.py) · [投递](../../src/kokoro/core/delivery.py) |
| `decision.py`、`triggers.py`、`archive.py` | [决策](../../src/kokoro/core/decision.py) · [触发器](../../src/kokoro/core/triggers.py) · [归档](../../src/kokoro/core/archive.py) |
| `native_pty.py`、`capture.py`、`terminal.js` | [原生终端](../../src/kokoro/codex/native_pty.py) · [采集](../../src/kokoro/codex/capture.py) · [浏览器终端](../../src/kokoro/web/static/terminal.js) |
| `peer_checks.py`、`space_probe.py`、`lifecycle.py` | [协作](../../tests/network/peer_checks.py) · [共享服务](../../tests/network/space_probe.py) · [生命周期](../../tests/network/lifecycle.py) |

## 真实模型验收 · 2026-12-17

独立临时工作目录、独立 Space、关闭采集，使用本机已登录的 Codex CLI。输入均为合成数据。下表记录单轮实验观察，时间偏差不构成调度保证。

| 场景 | 操作与观察 |
| --- | --- |
| 订单漏信 | 让调度委托核算统计 paid 订单 31.20 和 48.35。两次要求对方手动 reply 都出现算对却没回信的情况。新会话只要求计算并回报，审计自行选用 `--return-result`。财务最终答复 79.55，审计收到了唯一一条关联回信，也输出 79.55。 |
| 委托后改名 | 仓库统计库存 (90 − 8) + (51 − 11)。请求发出后将计划改名为排程，122 仅送到排程一次。 |
| 共享文件交接 | 仓库写入 `workspace/check.json`，核算从文件获取数量 17 和单价 23，最终回复 391。重启后规则仍显示已投递和对应的执行结果。 |
| 后台时钟 | 无浏览器连接，设置 10 秒一次、共 5 次。相对首条入队时间为 0、10.04、20.08、30.00、40.05 秒。5 轮都成功调用本机时钟并给出最终答复。 |

Chrome 实机检查了规则创建、停用、重新监听、查看结果、协作记录和窄屏布局。故障注入、并发与异常重启由下面的隔离回归覆盖。用户直接发起的 Codex 轮次收到 HTTP 400 后，失败通知进入 qa，目标关闭时保留可见错误。模型在文字里报告“测试失败”且正常结束的轮次仍然是 completed。

## Agent2Agent 验收

[框架图与时序](../../docs/v0.3.0/architecture.html) · [测试源码](../../tests/network/peer_checks.py) · [14 项测试记录](peer_checks.log) · [5 轮并发复测](peer_stress.log)

2026-12-17，在 macOS、Codex CLI 0.178.0、Python 3.13 下执行。测试在临时工作目录中使用独立 Space 和本地模型端点。双向回信用例让模拟模型发出两次真实 Shell 工具调用。其余协作用例由测试程序在真实轮次中运行共享脚本，通过本地 HTTP 访问 Space。没有向日常 Agent 投递任务。用例验证消息链路，不能衡量真实模型是否理解自然语言请求或会选择正确的 Skill。

```sh
nightly/.venv/bin/python -Bu exps/002_agent_network/peer_checks.py
for i in 1 2 3 4 5
do
  nightly/.venv/bin/python -Bu exps/002_agent_network/peer_checks.py test_concurrent_retry test_fan_in || break
done
```

| 用例 | 核心观察 |
| --- | --- |
| `test_round_trip` | dev 发给 qa，qa 使用 reply 回给 dev，两个 thread 完成三轮，回信关联可双向追溯。 |
| `test_return_result` | 自动回传最终答复，回信关联原消息。改名和旧名复用不影响路由。 |
| `test_manual_reply_wins` | 目标已经手动 reply 时，runner 不重复发送。 |
| `test_concurrent_retry` | 6 个工作线程发起 12 次同键请求，仅一条队列记录和一次目标执行。换正文被拒绝。 |
| `test_fan_in` | 两个发送者复用相同键名，同时提交共 10 条消息，全部按实际入队顺序开始。 |
| `test_reply_after_rename` | 双方改名且发件人旧名被占用，回信仍进入原会话。同键回信只入队一次。 |
| `test_retry_after_restart` | 重启后仍可查询原回执。复用旧名指向新 SID 时拒绝，使用新名称可取回原回执。 |
| `test_deliberate_repeat` | 两次发送相同多行中文、表情和类似来源标签的正文，均保留，来源保持正确。 |
| `test_crash_in_flight` | 执行中断连，同键重试返回 unknown，下一条等待人工核对，原任务不补发。 |
| `test_cancelled_receipt` | 已撤回的排队消息重试返回 cancelled，没有额外的模型调用。 |
| `test_three_hops` | 连续三次直接转发后拒绝第四次发送、回信和衍生定时器。 |
| `test_timer_retry` | 改名后 @me 仍指向自己。变更次数报冲突，取消后重试不重新启用。 |
| `test_reject_non_peer_reply` | 用户和定时器轮次无直接来信，reply 被拒绝。不存在的消息 ID 明确报错。 |
| `test_closed_and_reopened` | 关闭时保留旧回执，拒绝新消息，重新打开后可重试被拒绝的请求。 |

首次排查复现了重试重复投递和旧名回信误投。首轮并发测试还暴露了测试程序直接跨线程读取 SQLite 连接的问题。现按服务端相同的锁规则读取调用方身份，脚本启动和 HTTP 请求保持并行。修正后的两个并发用例额外重复了 5 轮。


## Web 和共享 App Server

2026-12-17，macOS，Codex CLI 0.178.0，Python 3.13，隔离目录和本地模拟模型。

```sh
nightly/.venv/bin/python -Bu exps/002_agent_network/space_probe.py
KOKORO_SOAK=1 nightly/.venv/bin/python -Bu exps/002_agent_network/web_checks.py
```

- [Web 测试](../../tests/network/web_checks.py)和[运行记录](web_checks.log)涵盖重命名与旧名称复用、冷启动和原生终端的 Full Access 默认值、浏览器终端接入、拒绝无效凭据和跨域连接、调整尺寸、中文输入、恢复同一 CLI、原生定时消息、同目录互发、原生 Skill 发现、旧工具迁移、脚本热更新、重启后再次调用脚本、关闭恢复、置顶、队列和定时器暂停、系统指标、目录隔离、后台服务复用与重启、跨来源拒绝、并行与队列去重、定时投递和取消、异常退出及中断。
- [共享服务实验](../../tests/network/space_probe.py)和[运行记录](space_probe.log)单独验证本地 Unix socket 下的原生 CLI 接入，包含多个 thread 并行、历史与身份指令隔离、冷恢复和任务中途切换。
- 另用 Chrome 在临时 Space 新建 dev 和 qa，确认跨 Agent 投递、草稿切换、刷新保留历史、详情和定时器，取消后未出现第 4、5 条。
- 原生终端另用 Chrome 验证了显示原生状态栏、中文草稿、切换 Agent、刷新、缩放、F2、Ctrl+C 退出与重新接入。当时复用 002r 的 xterm.js、CSS 和 FitAddon，现统一存放在 [vendor](../../src/kokoro/web/static/vendor/)。另测铅笔改名和原生 `/rename` 双向同步、刷新后保持选中。原生 `/permissions` 显示 Full Access。

### 共享空间验收

本机隔离环境的 20 个 Web 用例通过，含 10 秒间隔 5 次长周期测试。新增的 5 个用例分别验证了以下行为。

- `test_portable` 只复制会话文件夹到新项目，重建空索引并恢复原 thread，检查前一轮进入模型上下文、续写和冷启动。
- `test_bad_copy` 重复 SID 和损坏清单不会覆盖已有会话。
- `test_file_triggers` 热加载 YAML，错误配置暂停，重启保留剩余次数，事件触发避免循环，目标改名和取消同步。
- `test_restart_rule` 进程异常后恢复原 thread，不重放未确认的轮次。
- `test_capture` 两个 Agent 并行采集，请求重建与模型端收到的 JSON 一致，SSE 响应、用量及轮次关联保留。把还原脚本移入 Skill 后单独复测通过。

Chrome 检查了共享空间的事件、触发器和会话标签页，含 390 像素宽度。该轮没有使用真实付费模型或第二台物理机器。

### Web 动态工具版检查点

`history/experiments/nightly/web-tools-v0.3.0-20261216T071735Z/` 保存迁移到共享 Skill 前的源码、依赖清单、测试和 Web 资源。进入该目录运行 `shasum -a 256 -c SHA256SUMS` 即可核验。解压 `KoKoRo-0.3.0-web-tools.tar.gz` 至空目录后，执行其中的 `./nightly/setup.sh` 和 `./nightly.sh web`。归档不含会话、凭据和虚拟环境。

## 旧版 CLI 生命周期

2026-12-16，macOS，Codex CLI 0.177.4，Python 3.13.11。使用真实 Codex 进程和本地模拟模型，临时工作目录、配置、会话和 Runner。实验不会使用日常会话。执行入口是仓库根目录下的以下命令。

```sh
nightly/.venv/bin/python -Bu exps/002_agent_network/lifecycle.py
KOKORO_SOAK=1 nightly/.venv/bin/python -Bu exps/002_agent_network/lifecycle.py
```

需要已安装的 `codex` 和 [nightly 依赖](../../nightly/requirements.txt)。第一条使用 2 秒 × 3 次，第二条使用 10 秒 × 5 次。可在命令末尾加单个用例名，如 `test_headless`。详见[实验脚本](../../tests/network/lifecycle.py)和[长周期运行记录](lifecycle.log)。

| 用例 | 检查方法与结果 |
| --- | --- |
| `test_detach_active` | 模型收到请求后先不回复。设好定时器，执行 detach，确认前端退出后再放行。当前轮完成，后台 5 条消息均有完成回执。重连后的进程号、线程 ID 不变，共 6 轮。 |
| `test_frontend_hangup` | 直接关闭测试用伪终端的主端，确认前端退出后放行。原生 CLI 和服务仍在，任务完成。没有模拟系统注销、休眠或断电。 |
| `test_ctrl_c_active` | 真实发送 Ctrl+C，执行状态变为 interrupted，进程存活。 |
| `test_ctrl_c_idle` | 空闲连按两次 Ctrl+C，两个进程退出。定时器到期进入队列，取消后重新打开，恢复同一线程，未重发。只计算定时消息，避开 CLI 自动生成标题的请求。 |
| `test_headless` | 实验脚本单独持有 App Server，全程没有原生 CLI 或 Runner。唯一客户端断开后放行模型，按轮次 ID 确认完成。实验将空闲卸载时间临时设为 2 秒。确认线程卸载后服务仍存活，再恢复历史并发送第二轮。 |

前四项验证现版，最后一项验证下一版的可行性。模拟模型没有触发工具审批或真实网络故障。无人值守期间的审批、异常恢复和跨 Agent 投递仍需另测，见[后续设计与验证](../../docs/v0.3.0/README.md)。

## 当前版本检查点

本地归档 ID 为 `commands-v0.2.1-20261216T055719Z`，含当时的 nightly 源码、启动脚本、配置、测试和相关文档。运行数据、凭据和虚拟环境不在归档中。归档位于 Git 忽略的本地目录。可从仓库根目录校验并解压到新目录。

```sh
(
  set -e
  cd history/experiments/nightly/commands-v0.2.1-20261216T055719Z
  shasum -a 256 -c SHA256SUMS
  dest=$(mktemp -d)
  tar -xzf KoKoRo-0.2.1-nightly.tar.gz -C "$dest"
  printf '%s\n' "$dest"
)
```
