# HAI Agent Infrastructure Migration

本次迁移把 HAI 中跨实验反复使用的 LLM / Agent 基建收敛为 Kokoro 的外围 harness。目标不是把 Kokoro 变成另一个 SWE benchmark runner，而是让主动能力可以观察、控制、暂停、回放任何 agent。

## 迁移结论

HAI 的相关实现分散在四代实验快照中：

| HAI lineage | 可迁移能力 | Kokoro 落点 |
|---|---|---|
| `040_HAI_STEG_v1_minimal_contract` | Codex OAuth bridge、lossless prefix-dedup proxy、Agent 日志 | `infra/trajectory/codex_oauth_proxy.py`、`capture_proxy.py` |
| `041_HAI_STEG_clean_pipeline` | provider pool、request gateway、Codex streaming runner、artifact/process abstraction、capture state | `infra/llm/`、`infra/agent/runner.py`、`artifacts.py`、`process.py` |
| `043_HAI_heterogeneous_independent_task_pipelines` | 并发安全 request id、thread/turn/tool-call linkage、terminal SSE、capture SHA binding | `capture_proxy.py`、`codex_oauth_proxy.py` |
| `046_HAI_fast_multi_taxonomy_factory` | 原子 runlog、标准 run bundle、child-agent 并行与 lineage | `runlog.py`、`agent/runner.py`、`agent/orchestration.py` |

没有迁移 HAI 的 STEG 状态机、taxonomy factory、任务 statement、repo-specific evaluator 和 benchmark case。它们属于具体实验语义，不是 Agent 调用基建。对应的通用机制——进程治理、证据、预算、trajectory、并发编排——均已迁移。

## 架构

```mermaid
flowchart LR
    E[Personal signals / user preference] --> G[Kokoro intervention gate]
    G -->|silent / propose / clarify / act| A[Agent runner]
    G --> L[LLM gateway]
    A --> N[Native JSONL trajectory]
    A --> C[Lossless transport capture]
    C --> O[Optional Hermes OAuth bridge]
    O --> U[Codex Responses upstream]
    L --> T[Trajectory observer hook]
    N --> R[Normalized run bundle]
    C --> R
    T --> R
    R --> M[Read-only monitor / replay / policy learning]
```

Kokoro 的 proactive capability 只需要依赖稳定接口：

- `AgentRunConfig -> AgentRunResult`：启动和约束 Agent。
- `TrajectoryRecorder.observe(type, payload)`：观察 LLM、工具、环境和干预事件。
- `summarize_trajectory(...)`：把原始事件投影为 thread、turn、tool、usage、error 统计。
- `RunLogger` / `ArtifactStore`：保留可验证证据。
- `AgentControlSession`：建立隔离 workspace、渲染 prompt、记录显式 activity、执行 request/token budget。
- `CaptureProxyState`：控制 request/token budget，并关联连续 prompt 前缀。

## Run bundle 协议

`kokoro agent run` 每次产生独立目录：

```text
runs/agents/<run-id>/
├── command.json               # 命令、模型、sandbox、脱敏环境
├── prompt.md                  # 实际输入
├── events.native.jsonl        # Agent CLI 原生事件，不改写
├── trajectory.jsonl           # Kokoro 标准 envelope，payload 保留原事件
├── stderr.log
├── last_message.md            # Codex 支持时产生
├── result.json                # 状态、耗时、usage/tool/error 投影
└── manifest.json              # 文件 SHA-256 与大小
```

标准 trajectory event 具有 `event_id / timestamp / source / type / run_id / thread_id / turn_id / parent_event_id / payload`。`payload` 是 lossless 的；标准字段只是索引，不替代原始事件。

## 三种调用层级

### 1. 普通 LLM 调用

```bash
PYTHONPATH=src python3 -m kokoro.cli llm readiness --env-file .env
PYTHONPATH=src python3 -m kokoro.cli llm call --prompt 'Return pong' --provider auto
```

支持 OpenAI-compatible、Azure OpenAI、QGenie、JSON provider pool、weighted auto、SSL 配置、超时、重试和 observer hook。凭据只来自环境或未跟踪的 `.env`。

### 2. Agent run bundle

```bash
PYTHONPATH=src python3 -m kokoro.cli agent run \
  --workspace /path/to/workspace \
  --runs-root runs/agents \
  --prompt-file task.md
```

默认命令为 `codex exec`，使用 `--json --ephemeral`、显式 model/reasoning/sandbox、prompt via stdin，并在 timeout 时回收整个进程组。也可以用 `--command` 接任意从 stdin 读取 prompt 的 CLI agent。

### 3. 完整 transport capture

需要复用 Hermes 已登录的 `openai-codex` OAuth runtime 时：

```bash
./scripts/codex-trajectory-capture.sh \
  --capture-dir runs/captures/demo \
  --workspace /path/to/workspace \
  --hermes-root /Users/hzy/Desktop/work/hermes-agent \
  --prompt 'Inspect the repository and report only.'
```

链路是 `Codex CLI -> prefix capture proxy -> Hermes OAuth bridge -> Codex Responses API`。默认保留所有 request/response；只有显式 `--delete-superseded` 才删除前缀链中的旧目录。

每个 request 记录：

- raw body、JSON view、脱敏 headers、SHA-256；
- model、stream、cache key、previous response、thread/turn/root-turn；
- input item types 与 tool `call_id`；
- response raw bytes、SSE event JSONL、terminal boundary；
- provider usage 或 token 近似、budget decision；
- prefix chain、duplicate/extend、capture request ID 与 OAuth trace binding。

## 可视化与查询

```bash
PYTHONPATH=src python3 -m kokoro.cli trajectory summarize runs/agents/<run-id>/trajectory.jsonl
PYTHONPATH=src python3 -m kokoro.cli trajectory serve runs/agents --port 8767
```

打开 `http://127.0.0.1:8767`。页面和 `/api/runs`、`/api/runs/<id>` 都是只读的；默认每五秒刷新，展示 run 状态、模型、耗时、事件量、工具调用和最近 trajectory。

## 安全边界

- header 名包含 `authorization / api-key / cookie / token / secret / credential` 时自动脱敏。
- OAuth token 由 Hermes 解析与刷新，不写入 Kokoro trace。
- `.env` 与 `runs/` 被 Git 忽略。
- monitor 默认只监听 `127.0.0.1`，没有写接口。
- transport capture 会保存 prompt、response 和工具结果，仍可能含个人数据或代码秘密；run 目录应视为敏感数据。
- prefix dedup 是索引优化，不改变 lossless payload；删除旧 capture 必须显式开启。

## 验证范围

离线测试覆盖 provider response、dotenv/redaction、content-addressed artifact、进程 evidence、任意 CLI agent 的原生与标准 trajectory、thread/tool linkage、prefix extension、terminal SSE、Codex `additional_tools` 兼容以及 malformed JSONL。真实 OAuth smoke 需要本机 Hermes 登录态，因此不放进自动测试。
