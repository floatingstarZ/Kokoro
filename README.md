# Kokoro

Kokoro（ココロ的英文读音）是一个让 Agent 从“等待指令”走向“在合适时机主动帮忙”的实验。

核心目标不是让 Agent 更频繁地说话，而是学习三个决策：

1. 什么时候保持沉默；
2. 什么时候提出一个低打扰、可拒绝的建议；
3. 什么时候可以在授权边界内执行可回滚动作。

入口：

- [Kokoro Goal：个人化主动控制层](docs/goal/Kokoro.md)
- [热门工程实践：Hermes / OpenClaw / nanobot / Letta](docs/engineering-practices.md)
- [研究综述与实验设计（Markdown）](docs/review.md)
- [研究综述与实验设计（HTML）](docs/review.html)
- [扩展研究地图 / Source Atlas（Markdown）](docs/source-atlas.md)
- [扩展研究地图 / Source Atlas（HTML）](docs/source-atlas.html)
- [HAI LLM / Agent / Trajectory 基建迁移](docs/HAI_INFRA_MIGRATION.md)
- [已下载的核心 repo](repos/)
- 论文 PDF 统一存放在 [`STUDY/Papers/`](../../Papers/)，并已纳入 PaperIndex。

建议从 `docs/review.html` 开始阅读，再按文中的 Phase 0 回放实验落地。

## Phase 0 原型

当前目录包含一个无第三方依赖、可审计的 intervention gate。它根据预期帮助、错误、打断、隐私、不可逆性、冷却时间与权限，在 `silent / propose / clarify / act` 中决策。

```bash
cd /Users/hzy/Desktop/STUDY/Expirements/Kokoro
PYTHONPATH=src python3 -m kokoro.cli replay examples/replay.jsonl
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

核心代码：

- `src/kokoro/models.py`：事件、need hypothesis、权限与决策协议。
- `src/kokoro/gate.py`：可解释的净效用 gate。
- `src/kokoro/replay.py`：JSONL 回放与 precision/recall 指标。
- `examples/replay.jsonl`：六个最小标注案例。

## Agent Harness

HAI `040 / 041 / 043 / 046` 中可复用的 LLM 与 Agent 基建已经统一迁入 `src/kokoro/infra/`：provider gateway、retry/readiness、Codex 和任意 CLI agent runner、原子 runlog、content-addressed artifacts、进程组 timeout、并行 child agent、native/normalized trajectory、lossless prefix capture、Hermes Codex OAuth bridge，以及只读 trajectory monitor。

```bash
# 不执行 Agent，只检查最终命令与 run bundle
PYTHONPATH=src python3 -m kokoro.cli agent run \
  --prompt 'Inspect the repository' --workspace . --dry-run

# 执行并捕捉 Codex native JSONL
PYTHONPATH=src python3 -m kokoro.cli agent run \
  --prompt-file task.md --workspace . --runs-root runs/agents

# 查看 trajectory
PYTHONPATH=src python3 -m kokoro.cli trajectory serve runs/agents
```

完整的 request/response transport capture 与 Hermes OAuth 用法见 [迁移文档](docs/HAI_INFRA_MIGRATION.md)。
