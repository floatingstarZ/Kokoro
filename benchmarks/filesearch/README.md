# Codex 主动文件检索

这是独立研究实验。运行环境、输入、历史前缀和模型请求与日用助手隔离。研究问题是，面对同一个可见档案，何时让模型多查一次值得，何时把程序找到的证据直接交给 Reader 更合适。

当前工作树使用 `memory/v0.00.0`。在仓库根目录进入 `benchmarks/filesearch`。相对路径 `../../.kokoro/benchmarks/fs-search` 是本机证据根目录，简称 `OUT`。协作记录位于 `$KOKORO_SPACE/workspace/memory-research/fs900`。原始请求响应、数据库、数据集、协作记录均留在本机。

## 从哪里开始

先读[本轮结论与完整表格](REPORT.md)。重点是同一批问题的 8K 程序检索、模型补查、模型选段和宽窗口直接读。主检验看 [711 问留出](http://127.0.0.1:8792/leaderboard/?view=file-search&sample=test)，重复方向看 [300 问追加](http://127.0.0.1:8792/leaderboard/?view=file-search&sample=confirm)。[Mini900](http://127.0.0.1:8792/leaderboard/?view=file-search&sample=all) 含开发题。

[本机文件记忆实验](http://127.0.0.1:8792/leaderboard/?view=file-search) 提供大表、方法、逐路开销、真实答题和失败案例。v035 首次存档的是开发集。[冻结与回放说明](REPLAY.md) 说明如何核查来源、继续断点、重新判分和读出预算。留出及追加的正式口径以 [FINAL.md](FINAL.md) 为准。

|问题|入口|
|---|---|
|实验前已有的约定|[PLAN.md](PLAN.md)、[CONFIRM.md](CONFIRM.md)|
|为什么做或舍弃一个变体|[DEV.md](DEV.md)，按北京时间追加|
|论文中的结果和本地结果能否直接比较|[RELATED.md](RELATED.md) 和 [公开账本的复核](REFERENCES.md)|
|样本与盲输入|[fsdata.py](fsdata.py)、[confirm_panel.py](confirm_panel.py)、[audit_data.py](audit_data.py)、[audit_confirm.py](audit_confirm.py)|
|原文、版本、分词、搜索|[library.py](library.py)、[retrieve.py](retrieve.py)、[directio.py](directio.py)|
|查询、选段与日期处理|[openfiles.py](openfiles.py)、[neighborhoods.py](neighborhoods.py)、[bounded.py](bounded.py)|
|控制检索后附加的提示|[matched.py](matched.py)、[check_match.py](check_match.py)|
|一次实验、一次判分、依赖与复算|[engine.py](engine.py)、[grade.py](grade.py)、[locked.py](locked.py)、[audit_eval.py](audit_eval.py)|
|检索与回答的花费|[cost.py](cost.py)、[meter.py](meter.py)、[check_times.py](check_times.py)、[receipts.py](receipts.py)|
|要不要主动检索|[cheap_signals.py](cheap_signals.py)、[rules.py](rules.py)、[pick.py](pick.py)、[check_gate.py](check_gate.py)|
|逐题定位缺失环节|[support.py](support.py)、[intervene.py](intervene.py)、[value.py](value.py)、[gate_diagnostics.py](gate_diagnostics.py)|
|服务故障与用量复核|[transport_campaign.py](transport_campaign.py)、[spec_checkpoint.py](spec_checkpoint.py)、[oflex_checkpoint.py](oflex_checkpoint.py)、[reconcile.py](reconcile.py)、[technical_view.py](technical_view.py)|
|多跳补查与原文覆盖|[设计](BRIDGE.md)、[结果](BRIDGE_RESULTS.md)、[独立复算](bridge_review.py)|
|LifeBench 记录级审计|[映射约定](LIFE_AUDIT.md)、[查询与位置](life_evidence.py)、[逐行复算](life_review.py)|
|个性化选项与原文|[OPTION_AUDIT.md](OPTION_AUDIT.md)、[option_audit.py](option_audit.py)|
|展示与导出|[results.py](results.py)、[tablebook.py](tablebook.py)、[dashboard.py](dashboard.py)、[attach.py](attach.py)、[ui_check.py](ui_check.py)|

## 研究设计

先在 189 问上做特化和错误诊断，之后冻结候选、环境和评分器。留出的 711 问用于本轮验收。追加 300 道公开问题看能否重复观察到相同趋势。Mini900 包含开发题，不充当独立证据。题单来自既有 AMB 和扩展适配。追加组没有重新请求外部服务来抽题。历史中的干扰对话、模板和来源可能重叠，尤其 MemoryAgentBench 按来源留题，未按整份历史隔开。LoCoMo 用末次对话日期。PersonaMem 只建当时可见历史，检索不见四个选项。LifeBench 保留 AMB 原问题中的选择项。

|套件|开发|留出|Mini900|追加|指标|
|---|---:|---:|---:|---:|---|
|LongMemEval-S|28|112|140|40|按题型做语义判断|
|LoCoMo|30|110|140|40|语义判断|
|PersonaMem 32K|29|111|140|40|四选一|
|BEAM 100K|32|108|140|40|每题先平均各条细则，再平均题目|
|LifeBench EN|30|110|140|40|语义判断|
|MEME|26|118|144|72|后测 15、69、84、42 问。六种任务等权，三类需要前后都对|
|MemoryAgentBench|14|42|56|28|每来源 1、3、4、2 问。先合来源再合四能力|

五个问答套件等权。两列扩展单列。以同一题号配对，同一份历史的多个问题一起重抽，五套分别计算后等权合并。MEME 仅保留六类任务都有数据的重抽，报告有效次数。MAB 来源很少，不给出伪精确置信区间。同一个区间不覆盖重复调用、裁判随机性和开发选优的全部不确定性。

## 原文如何到达 Reader

```text
可见前缀 ──► JSON 原文件 ──► SQLite FTS5
                                 │
当前请求 ────────────────────────►│
                                 ▼
                          初搜与覆盖估计
                            │         │
                  直接用程序结果      Agent 查看预览
                            │         ├──► 提补查词
                            │         └──► 点名文件地址
                            ▼              │
                    回读真实原文与邻段 ◄──┘
                            │
                      Codex Reader
                            │
                      答案封存与校验
                            │
                     独立裁判与离线复算
```

模型只能发出受限 JSON 指令，决定检索、拟词、可见地址及补查，程序执行文件操作。没有开放命令行、网络或任意路径。同一问题可有多个相互隔离的 Codex 调用，文件证据和指令显式衔接。报告实际调用量。比较臂中的“固定”仍有模型回答，省掉的是检索模型。8K 指的是最终证据 8,192 cl100k_base token 上限。搜索可预览更长原文，成本另外计入。

|方法|程序首搜|模型补查|模型选行实际参与组装|答题规则|
|---|---|---|---|---|
|F8|有|无|无|据固定证据触发|
|R8|有|有|无|据当前证据触发|
|A8|有|有|有|据当前证据触发|
|RM8|有|有|无|据 F8 固定证据触发|
|AM8|有|有|有|据 F8 固定证据触发|

短预览可直接读取，个别表格和日志由程序处理。R8 与 A8 的检索请求完全复用，包括丢弃地址选择的操作。RM8 与 AM8 也共享全部检索调用。原 A8 与 R8 的实际回答提示会随证据触发条件改变，控制组对齐了这部分。每题以完整原段填入，不为了平齐 token 伪造文本。用差异检查器区分检索、原文覆盖和作答。

## 离线检查和运行

脚本使用既有 `.kokoro/benchmarks/alignment/env`，依赖本机已核验的原始公开数据、固定版本的 AMB、Mini700 和扩展代码，以及 Python 3.13 的 MAB 评分依赖。仓库里的脚本不附带数据或密钥。在已经具备这些输入的工作树，用下列命令离线复核。单臂命令含 `--run` 时、整组使用 `partial_labels.py run` 时允许模型执行。两种入口都经过 Weekly 和停止标记，已有相同请求则验证与复用。正式评估使用 [续跑与回放说明](REPLAY.md) 的整组入口，保留 [判分中断的记录](INCIDENT.md) 和 [Spec 推理中断的记录](TRANSPORT.md)，不重复提交用完技术补试的键。

```sh
./run -m unittest discover -s . -p 'test_*.py'
./run results.py dev A8 R8 F8
./run compare.py dev A8 R8 F8
./run intervene.py dev
./run check_match.py dev F8 A8 R8
./run check_match.py dev F8 AM8 RM8
./run audit_eval.py dev A8 R8 F8
./run support.py dev A8 R8 F8
./run check_boundary.py bounded dev A8
./run receipts.py
```

新模型试验前执行 `./run weekly.py`。本研究 8 路。配额只在新的调用需求到来时读取，不设置心跳或定时。检查失败，或 Weekly 剩余 ≤20%，或收到限额通知，停止新增调用。限额文件为工作记录根目录的 `STOP`。无论额度是否已回升都要确认恢复后再恢复模型实验。离线读回已完成结果不受影响。

一次开发运行和独立计分使用不同命令。以下拿 A8 说明，生产评估用冻结入口。

```sh
./run allowance.py engine.py A8 dev bounded --run
./run allowance.py grade.py A8 dev --run
./run cost.py A8 dev --strict
```

如需无调用地验证历史请求、正文和模型输出，直接执行 `./run engine.py A8 dev bounded` 和 `./run grade.py A8 dev`。需要确认运行环境与当时的版本一致。每个实验 ID 的源码、方法、样本和协议不可替换。改动要使用新 ID。

## 复查一个问题

1. 在 `OUT/experiments/<方法>/<切分>/` 查 `manifest.json` 和 `code/`，确认方案、源码、题单摘要、时间前缀。
2. 打开 `evidence/<套件>__<题号>.json`，看 `trace.routes` 的每路查询、`open.preview_ids`、模型要求的行、拒收的行、补查和最后的 `ids`。最终文本为 `body`。未发生的操作没有对应字段。
3. `inference/` 和 `answers.json` 提供提交字段和搜索、作答调用键，`judgments/` 和 `scores.json` 是后置判分。不要用判分结果替换原答案。
4. 每个键对应 `OUT/rpc/<search|reader|judge>/calls/<键>.json` 的调用参数、模型、时间、token、尝试序列及摘要。原始帧在同阶段 `raw/<键>/<尝试号>/`。只在技术失败时允许一次补试。原始帧不在网页上发布。
5. 逐题串行模型用时是搜索与作答每次调用的用时相加。各题按升序取第 ceil(0.95n) 项作为 P95。逻辑成本包含复用的相同调用。实际去重开销看 receipts。新冻结运行另保留真实逐题用时，区分新发、部分复用和完全复用。
