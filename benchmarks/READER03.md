# Reader 03 · KoKoRo 默认指令与环境隔离

[HTML](http://127.0.0.1:8792/leaderboard/?view=protocol#reader03) · [冻结计划](READER03_PLAN.md) · [逐题结果](http://127.0.0.1:8792/Notes/Reader03.md) · [C 组配置](reader03_profile.json)

2026-12-29 16:27:52 北京时间冻结。使用 KoKoRo 的 [Experiment Profile](../src/kokoro/core/experiment.py#L117-L194) 和 [TOOL_FREE](../src/kokoro/core/profiles.py#L9-L41)。三组都固定模型 gpt-6-luna high、fresh 历史、独立临时 HOME、read-only、空技能、空 MCP、关命令工具与搜索。使用同一 AMB 历史选择题模板与 choice 输出结构。每次对话用临时 App Server，记录服务器确认的模型、推理档位、隔离状态、事件类型和输入量。未改正在运行的会话或默认设置。

A 省略两层指令，B 显式传空 baseInstructions 和 developerInstructions。C 在 B 基础上使用 tools=none，隔离动态工具并传空环境。C 的 JSON 是一个可复用的四选一专用配置，依赖本机文件登录。不得用于普通聊天，因其限制回答格式。三组均关闭项目文档和个人记忆。原 CLI 条件仅供历史参照。使用本地测试端点观察模拟输入角色，线上只取服务自身计量，没有抓取线上系统消息。配置差固定，真实内部输入细节无法完全核验。

## 结果

| 组 | 有记忆输入 | 无记忆输入 | 有记忆答对 | 无记忆答对 | 加记忆改对 / 改错 |
|---|---:|---:|---:|---:|---:|
| 旧 CLI | 23,427 | 7,827 | 9/12 | 5/12 | 5 / 1 |
| A 原生指令 | 22,258 | 6,657 | 7/12 | 5/12 | 3 / 1 |
| B 空指令 | 18,717 | 3,117 | 8/12 | 7/12 | 4 / 3 |
| C 空指令与隔离 | 16,132 | 532 | 8/12 | 8/12 | 2 / 2 |

输入为 Codex 上报的首个有效请求的平均 input tokens，独立取整。未计失败尝试，不能视为计费总量。A 到 B 有记忆平均减少 3,540，B 到 C 再减少 2,586。与旧 CLI 相比 C 少 7,295，约 31.1%。C 仍保留用户任务、文档、四个选项和结构化输出。模拟端点的 A、B、C 输入角色分别为 3 条开发者和 2 条用户、2 条开发者和 2 条用户、1 条用户。模拟未携带真实认证，不能从这一结果倒推服务端所有消息。

72 格均有有效答案。B、C 各在无历史 18a6e2f5 首试时未通过单字母校验，按计划各重试一次，第二次都答对。未保留不合规的原文，不能判定是否仅格式问题。作为补充敏感性分析，若首试失败记零，A、B、C 无记忆分别为 5、6、7 题，有记忆分别 7、8、8 题。C 的记忆净增由零变为 1 题。旧 CLI 相比 A 还更换了调用路径，不能把二者差异都归为默认指令。

C 下有两题从错转对、两题从对转错。09575047 团建题无记忆时选对 D，加入检索文本后选错 A。不能因总分相同就认为记忆没起作用。单次 12 题，样本已见，不能据此选择更高分的预设。若目标是隔离 Reader 评估，C 是更接近单条用户输入的配置。正式选型应另外冻结未见用户和重试口径。

## 验证

仓库根目录，使用 [校准 01](ALIGNMENT.md) 环境和 Reader 02 缓存。第一条只重放已有证据，第二条独立检查 72 份结果与网页数字，第三条复核模拟请求。模拟测试依赖单独安装的 psutil 和 PyYAML，放在 .kokoro/benchmarks/reader03/extras 下。

```sh
P=.kokoro/benchmarks/alignment/env/bin/python
"$P" -B benchmarks/reader03.py
python3 -B benchmarks/verify_reader03.py
"$P" -B benchmarks/probe_reader03.py
```

新环境先以 uv pip install --python "$P" --target .kokoro/benchmarks/reader03/extras psutil pyyaml 准备测试端点，再跑 probe_reader03.py。仅 reader03.py --run 会请求真实模型，缺失调用使用新的空线程。verify_reader03.py --write 更新网页汇总。对代码漂移或证据不符停止验收。原始证据在 .kokoro/benchmarks/reader03/，包含 manifest.json、probe.json、calls/ 和 receipt.json。
