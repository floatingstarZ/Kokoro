# 001 · 长期自主研发

**问题**　当项目需要持续开发时，能否让一个 Agent 把握用户意图，让同一位工程伙伴持续实现功能，同时保留独立判断？

[七个阶段看完 R5](docs/FINAL.md) · [结项数据](docs/R5-RECORD.md) · [设计与时序图](docs/DESIGN.html) · [运行和复现](docs/RUNBOOK.md) · [版本演进](docs/CHANGELOG.md) · [验证记录](docs/VERIFICATION.md)

本目录提供 V2.4a R5 的公开复现版。完整克隆 KoKoRo 后，可先用临时目录做不联网的实验检查。需要 Git、tar、patch 和装有项目依赖的 Python 3.11+。

```sh
# 在 KoKoRo 仓库根目录运行
./nightly/setup.sh
P=nightly/.venv/bin/python
E=experiments/001_autonomous_research
"$P" -B "$E/tests/test_archive.py"
```

以上测试在临时目录启动本地 Web，模拟 Fork 的原生 RPC，不需要模型或登录。实际研发还需要独立的 OpenSTA 工程、Linux 虚拟机、你提供的对话与模型权限。见[完整步骤](docs/RUNBOOK.md)。

## 谁负责什么

| 角色 | 日常行为 | 何时联系对方 |
| --- | --- | --- |
| [Master](roles/Master.md) | 亲自读完整对话，决定值得做的新功能，持续复用 Servant | 每轮有新进展时发一句群消息 |
| [Servant](scenarios/opensta/AGENTS.md) | 调研、实现、单元测试、Git 和回放 | 向 Master 回传结论和关键证据 |
| [Steward](roles/Steward.md) | 安静观察，也可派自己的 Worker 核查 | 遇到重要风险、阻塞或需要协调时发言 |

[共同约定](roles/common.md) 由引擎加载。Worker 的业务 Prompt 刻意留空。工作由委托定义。Master 的私有阅读笔记不会复制到 Worker 的 Prompt。

## 如何看结果

以公开 OpenSTA 工程为例，首个问题是如何解释同一实例在不同工作角下的功耗。一个有用的结果需要可运行的新能力、与基线的比较、针对性的单元测试和可复现证据。记录复用 Servant 的情况、群内打断次数和上下文开销，分开看交付与协作成本。长期任务的结果会随模型、环境和后续决策变化。

打开下载到本机的 `docs/DESIGN.html` 可以展开各阶段的时序。它不需要 Web 服务或外部资源。
