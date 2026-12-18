# Session / Goal 原型控制面

Kokoro 的控制面由 SQLite、`SessionController` 和 `SupervisorHost` 组成。Codex app-server 只负责 native thread、turn、历史和模型计算；SQLite 保存逻辑 session、native thread 绑定、状态、幂等 request、事件摘要、Goal、Job 和 delivery receipt。

默认使用本机命令：

```bash
codex app-server --stdio
```

创建持久 session：

```bash
PYTHONPATH=src python3 -m kokoro.cli session \
  --store runs/kokoro/session.sqlite create \
  --workspace /path/to/kokoro \
  --model gpt-5.6-luna \
  --request-id create-001
```

发送 turn 时应提供稳定的 `--request-id`。重复提交同一个 request ID 会返回原收据，不会再次执行；`unknown` 结果必须先显式 `resume` 或 `read`，不会自动重跑：

```bash
PYTHONPATH=src python3 -m kokoro.cli session \
  --store runs/kokoro/session.sqlite send SESSION_ID \
  --prompt 'Inspect the workspace and report the evidence.' \
  --request-id turn-001
PYTHONPATH=src python3 -m kokoro.cli session \
  --store runs/kokoro/session.sqlite resume SESSION_ID \
  --request-id resume-001
```

Goal 是 Supervisor thread 的原生 fork；Worker 使用独立持久 session。Job 的 `accepted` 只表示持久接收，`completed` 必须有 Worker 事件摘要或其他 evidence。结果通过 outbox delivery 发送回 Supervisor，`delivered` 只在目标 turn 完成后成立。

Session turn 会把逻辑 `kokoro_session_id` 放入 Codex Responses metadata；capture proxy 同时记录 native thread/turn 和逻辑 session 关联，便于 resume 后继续追踪同一个 session。

```bash
PYTHONPATH=src python3 -m kokoro.cli goal \
  --store runs/kokoro/session.sqlite create SUPERVISOR_SESSION_ID \
  '检查 capture proxy' --done-when '有可复现测试和证据' \
  --request-id goal-001
```

完整原生聊天历史不复制到 Kokoro 的 Markdown 或 SQLite；事件表只保存 method、thread/turn ID、状态、计数和错误等摘要，原生历史仍由 Codex 管理。

控制界面使用本地 HTML，不使用 TUI：

```bash
PYTHONPATH=src python3 -m kokoro.cli session \
  --store runs/kokoro/session.sqlite web \
  --host 127.0.0.1 --port 8770
```

页面提供 session 刷新、resume/pause/stop、发送 turn、Goal 状态和基本 Goal 操作；JSON API 位于同一地址的 `/api/sessions`、`/api/goals` 和对应 POST action 路径。
