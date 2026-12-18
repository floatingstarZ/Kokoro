> 本文记录早期工作树。仓库内引用已更新，历史进度和命令以原阶段为准。见[归档索引](README.md)。

# Kokoro Handoff

> **2026-12-15**　新版本见 [0.2.1-nightly 开发交接](../../nightly/HANDOFF.md) 和[试用说明](../../nightly/README.md)。下文保留 005r 及之前的历史。

更新时间：2026-11-14（Asia/Shanghai）

## 工作目录

后续工作目录已经迁移到：

```text
/path/to/kokoro
```

原目录仍然保留：

```text
/path/to/legacy-checkout
```

迁移方式是完整目录复制，包含 `.git` 和当前未提交文件。之后不要再把 `/path/to/legacy-checkout` 当作主工作目录。

当前迁移后的 Git 状态：

- HEAD：`ad6f993 Migrate HAI agent infrastructure`
- 未跟踪文件：`docs/archive/IMPLEMENTATION_PLAN_CN_supervisor.html`
- 本次迁移没有修改已有源码。

## Kokoro 的产品目标

Kokoro 是位于底层 Agent 之外的个人化主动控制层。它负责学习用户的 timing、autonomy、communication、workflow、risk 和 context 偏好，并决定：

- 什么时候保持沉默、后台准备、询问或提醒；
- 给底层 Agent 注入哪些上下文、约束和技能；
- 允许底层 Agent 执行到哪一步，何时暂停、升级审批或否决；
- 如何根据用户的接受、修改、忽略、撤销和拒绝持续改进。

Kokoro 不是新的通用执行 Agent，也不是单纯的 cron、通知或 memory 插件。底层 Agent 可以替换，个人状态和控制策略应继续存在。

参考：

- `README.md`
- `docs/goal/Kokoro.md`
- `docs/archive/engineering-practices.md`

## 当前 011 设计方向

`docs/archive/IMPLEMENTATION_PLAN_CN_supervisor.html` 描述的是 Kokoro 的一个具体基建实验：持久 Supervisor / Worker。

- Supervisor 面向用户，理解目标、委托工作、核对证据、汇报结果。
- Worker 负责实际观察、修改、命令和测试。
- Host / SQLite 负责持久队列、状态、去重、定时唤醒、结果投递和恢复。
- Codex app-server 负责原生 thread、turn、历史、模型调用和终态事件。
- Goal 是 Supervisor 的原生 fork 分支；完成后停止自动推进，但主交互入口保留。
- `accepted` 只表示持久接收，不表示业务完成。
- `unknown` 结果不能盲目重试，因为实际动作可能已经发生。
- `record_learning` 只记录 observation / change / evidence，不自动部署。

当前方案是实验原型，不是生产部署。崩溃窗口、输入与后台派发竞态、真实 20 分钟周期、429/认证过期、跨实例资源租约、权限边界以及自动部署回滚仍需后续验收。

## 已有 HAI 基建

Kokoro 当前已经有一批从 `/path/to/HAI/infrastructure` 迁移的通用代码，主要位于：

```text
src/kokoro/infra/
├── agent/
│   ├── control.py          # AgentControlSession、预算、workspace、activity
│   ├── runner.py           # 任意 CLI Agent / Codex run bundle
│   └── orchestration.py
├── llm/
│   ├── gateway.py          # provider-neutral LLM gateway
│   └── readiness.py
├── trajectory/
│   ├── capture_proxy.py    # OpenAI-compatible lossless capture proxy
│   ├── codex_oauth_proxy.py
│   ├── events.py           # native / normalized trajectory
│   └── stack.py             # Codex -> capture -> OAuth stack
├── artifacts.py
├── process.py
└── monitor.py
```

迁移说明见 `docs/archive/HAI_INFRA_MIGRATION.md`。

### Capture proxy 当前能力

`capture_proxy.py` 已包含：

- 原始 request / response body 保存；
- header 脱敏；
- JSON 与 SSE 视图；
- terminal SSE 识别；
- request / thread / turn / tool-call linkage；
- token usage 与预算统计；
- prompt prefix chain 索引；
- duplicate / extend 识别；
- 默认保留 lossless evidence，删除 superseded capture 必须显式开启。

已有测试在 `tests/test_infra.py`，可运行：

```bash
cd /path/to/kokoro
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## 下一步实现目标

用户最新要求的优先级：

1. 先完善 capture proxy，确保 request / response 捕捉和去重可靠。
2. 使用 Codex app-server，而不是重新实现一套模型会话运行时。
3. 实现 session 控制与持久保存，并和计算进程解耦：
   - session metadata、绑定的 native thread/session ID、workspace、model、状态、最后事件和 resume 信息持久化；
   - app-server 作为可替换的计算服务；
   - Host / SQLite 作为控制与存储平面；
   - 支持断开、重启后按原 ID resume；
   - 不把完整聊天历史复制进 Kokoro 自己的 Markdown，原生历史由 Codex 管理，Kokoro 保存索引、状态和证据。
4. 补齐 session 控制 API / CLI 和测试：创建、发送 turn、读取、resume、暂停/停止、状态查询、capture 绑定、幂等 request ID。
5. 在实现完成后再做真实 Codex app-server smoke，优先验证本机 `codex-cli 0.169.0`。

## Codex app-server 现状

本机检查到：

```text
codex-cli 0.169.0
```

可用命令：

```bash
codex app-server --help
codex app-server generate-json-schema --out /tmp/kokoro-codex-schema --experimental
```

当前 app-server 支持 `stdio://`、`unix://`、`ws://` 等 transport，以及 `thread/start`、`thread/resume`、`thread/read`、`thread/fork`、`turn/start` 等协议。实现时应以本机生成的 schema 为准，不要依赖旧版 Codex API 名称。

建议设计成：

```text
Kokoro SessionStore / SQLite
        │  session metadata + idempotency + event index
        │
Kokoro AppServerClient
        │  JSON-RPC over stdio / unix / websocket
        │
Codex app-server
        │  native thread history + model computation
        │
Kokoro Capture / trajectory evidence
```

## DeepSeek SuperAgent 参考

已确认官方仓库名称：

```text
https://github.com/deepseek-ai/dsh-superagent-prototype
```

它的重点与 Kokoro 当前方向相关：router / worker 分离、单仓库工作流、每个任务独立 session 与目录、异步结果回到原始会话、持久状态和计算解耦。

已拉取到：

```text
/path/to/kokoro/repos/dsh-superagent-prototype
```

当前参考 commit：`8c32a9dc5d72c033816c6a8110b37f40cf94fba4`（2026-10-31，`feat: add the dsh-superagent research prototype`）。

仅作为架构参考和源码审计对象，不要直接把它的业务 GitHub/Feishu 逻辑混入 Kokoro 核心。

## 建议的实现顺序

1. 在新目录确认并锁定 `capture_proxy.py` 的 capture record、prefix chain、dedup 和 response terminal 语义。
2. 新增独立的 `session_store.py`：SQLite schema、原子状态更新、幂等 request、resume metadata、事件索引。
3. 新增 `app_server.py`：Codex app-server JSON-RPC transport、initialize、thread start/resume/read/fork、turn start、通知收集。
4. 新增 session CLI/API，将 storage plane 与 app-server client 分离。
5. 用 fake app-server 做离线测试，再用本机 Codex 做小型 smoke。
6. 将 capture request ID、thread ID、turn ID 和 session ID 做稳定关联，确保 resume 后不产生新的逻辑 session。
7. 最后再接 Supervisor / Worker / Goal，不要先扩展工具数量。

## 注意事项

- capture 中可能包含 prompt、代码和工具结果，`runs/` 应视为敏感数据。
- header 会脱敏，但 body 默认是 lossless，不应把 body 当作自动安全过滤结果。
- native session ID 是执行身份；显示名称不是身份。
- `accepted`、`running`、`completed`、`unknown` 和 `delivered` 必须保持不同语义。
- 同一个 native SID 只能有一个在途 turn；同一实际资源只能有一个 writer。
- 不要因为 `turn/start` 返回异常就自动重跑，先尝试通过原生收据或 `thread/read` 核实。
- 用户已要求后续工作只在 `/path/to/kokoro` 进行。

## 当前原型进展（2026-11-14 后续）

- capture proxy 已加固：持久 dedup/budget 状态、相邻 POST 前缀比较、chunked framing 校验、响应头脱敏、截断响应证据、动态端口 ready 文件。
- `src/kokoro/infra/session_store.py` 已提供 SQLite session、幂等 request、事件摘要、Goal、Job 和 delivery receipt。
- `src/kokoro/infra/app_server.py` 已按本机生成 schema 实现 JSON-RPC stdio client，默认命令为本机 `codex app-server --stdio`；支持 initialize、thread start/resume/read/fork、turn start/interrupt 和通知收集。
- `src/kokoro/infra/sessions.py` 已提供 session create/send/read/resume/pause/stop/status/capture binding 控制 API；`unknown` 不会盲目重试。
- `src/kokoro/infra/supervisor.py` 已提供最小 Supervisor/Goal/Worker Job 编排和结果投递。
- `src/kokoro/infra/control_ui.py` 和 `kokoro.cli session ... web` 提供本地 HTML 控制界面，不使用 TUI。
- fake app-server 离线测试、真实 thread/fork/resume smoke 和本地 HTML API smoke 已通过；真实 turn 曾遇到上游 response stream disconnect，已按 unknown 语义保留证据并验证原生 thread/path 可恢复。

## 当前 004r 实验进展（2026-11-16）

`exps/archive/001_004r_session_storage_capture` 在 003r Web PTY 外壳上接入了存储与 capture：

- 存储按钮可以切换 native `CODEX_HOME` 或 portable storage root；自定义 root 使用 `codex-home/sessions`，并桥接本机 `auth.json` / `config.toml`。
- Kokoro `SessionStore` 保存每个 Web PTY 的控制面记录，原生 Codex JSONL 仍由 Codex 管理。
- 每个 Web PTY 保存 raw output、input、resize、close 事件到 `captures/<web-session-id>/`。
- ZIP backup/load 包含 native sessions、SQLite 索引和 capture；载入前自动生成 `before-load` 备份。
- 存储摘要复用 `infra.trajectory.capture_proxy.summarize_capture_dir`，因此已有 transport capture 目录也能在面板中统计。
- 已通过主测试 20 项、004r 测试 5 项、Python/JavaScript 语法检查以及真实 HTTP/浏览器 smoke。
