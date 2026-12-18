# 0.2.1-nightly 开发交接

从仓库根目录运行 `./nightly/check.sh --native`。测试在临时目录中启动 PTY 与 Runner，真实 Codex 测试使用独立配置和回环地址的模拟响应。不要对日常会话根目录注入故障。

| 变更 | 入口与约束 |
| --- | --- |
| 增加菜单动作 | `upper_requests.py` 的 `ACTIONS` 定义显示和键盘顺序，`UpperEditor` 处理编辑，`native_sessions.py` 执行动作。普通输入由 `native_controls.py` 和 `input_protocol.py` 透传。只有确认输入为空时按右方向键才进入命令模式。`runner_panel.py` 只在展开时读取工作会话规则与事件，不解析屏幕。 |
| 增加 Trigger | 在 `runner_rules.py` 校验定义并实现命中条件，补首次观测、重复信号、冷却和重启测试。保持 CLI、Upper 与菜单共用 RuleStore。不要在触发器里直接写 PTY。 |
| 修改输入框判断 | 前端与 Runner 共用 `input_protocol.InputDraft`。只计光标两边的字符数，未知状态保守处理。Runner 还需等待原生提交确认。修改时运行 `test_input.py` 的两端一致性检查。 |
| 跟进原生 CLI 格式 | `codex_adapter.py` 解析 JSONL，`runner_delivery.py` 根据输入状态和原生轮次确认回执。变更后同时回归草稿、审批、多行、限流与自动轮次去重。 |
| 改动进程与接入 | `runner_protocol.py`、`runner_service.py` 负责端点和输入权，`platform_support.py` 处理系统差异，`session.py` 管理 PTY。保持实例、代次和输入租约检查。 |
| 修改 Upper 说明 | `upper_context.py` 写入独立 home 的受管片段、上下文、skill 和示例。不要在启动时自动提交任务。 |

版本入口见 [版本索引](../docs/README.md)。当前没有 release。日常试用重点为真实审批与复制、长周期定时消息、外部模型下的管理指令以及机器休眠后的恢复。早期 Web 原型保留供历史查阅。当前 App Server 连接代码在 `app_transport.py`。


完整流程执行 `./nightly/check.sh --soak`。两版分别由真实 Upper 工具调用创建 10 秒 × 5 次规则，核对前台回复、原文、回执、异常恢复、断开后继续、取消和重连。测试以本地固定响应模拟模型决策。触发器与恢复预算都在 RuleStore 中。进程恢复归 Worker 所有，退出与重启不生成模型提示。
