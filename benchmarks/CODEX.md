# Codex × Memory · 首批统一问答

2026-12-29 北京时间 · [主榜](http://127.0.0.1:8792/leaderboard/?view=codex) · [20 问回放](http://127.0.0.1:8792/leaderboard/?view=codex&panel=replay) · [官方复算](http://127.0.0.1:8792/leaderboard/?view=codex#upstream)

两套公开偏好选择题，共 34 问、184 次独立 Codex 调用。每个配置每题一次。CLI 0.180.0，指定 gpt-6-luna 和 high。回传记录支持核对 CLI 请求配置，无法独立验证服务端内部权重快照。每次使用空工作目录、临时 HOME 和 CODEX_HOME，复用本机登录，跳过用户配置和规则，禁用记忆、搜索、应用、插件、Hooks、Shell 和子代理。一次性把题目、选项和历史文本交给 Codex。逐题事件仅出现 agent_message。这里测的是固定提示下的单次作答，没有主动调用记忆工具、长期写回或 Luna 复核。实验未接触个人记忆和日常聊天。

## PersonaMem-v2 · 14 问

[事前方案](CODEX_PLAN.md) · [检索实现](CODEX_RETRIEVERS.md) · [原生 Hindsight 写入和查询](HINDSIGHT_ALIGNMENT.md)

|方法|正确|较无历史改对 / 改错|平均记忆 token|
|---|---:|---:|---:|
|无历史|4/14|—|0|
|BM25|5/14|2 / 1|638|
|KoKoRo Workspace 词法|5/14|2 / 1|664|
|Hindsight 两路 RRF 组件|6/14|2 / 0|591|
|Hindsight 1.4.1 chunks|7/14|3 / 0|797|
|全部历史，单列参考|5/14|1 / 0|31,034|

检索按发言或原生块取前五，上限 4,096 token。Hindsight 真实跑通 14 个隔离库，3,199 条发言对应 3,261 个单元。召回与重排 369 个候选，给读者的只有各题前五。默认抽取和知识整合被关闭。本机检索中位耗时 6.58 秒，页面另报读者进程耗时。原版 AMB 适配器在隔离环境中缺 Gemini 凭据，未完成同条件复现。KoKoRo 仅测 Workspace 本地词法路径。

七类偏好每类两问。此固定面板的正确字母 A 出现 6 次，因此恒选 A 也可达到 6/14。这条事后诊断提示只看微小领先很不可靠。7/14 的 Wilson 95% 区间为 26.8%–73.2%，无法确认总体优势。

## AMB PersonaMem 32K · 20 问

[事前方案](CODEX_REPLAY_PLAN.md) · [官方逐题复算](CODEX_AMB.md)

|方法|正确|较无历史改对 / 改错|平均记忆 token|去歧义|
|---|---:|---:|---:|---:|
|无历史|9/20|—|0|9/19|
|BM25|15/20|6 / 0|783|14/19|
|KoKoRo Workspace 词法|11/20|5 / 3|809|10/19|
|Hindsight 已存文本前缀|12/20|4 / 1|4,096|12/19|
|Hindsight 已存文本全文|14/20|6 / 1|15,658|13/19|

上游 589 题中按固定哈希取 20 份不同历史。保留历史角色前缀。无历史与 BM25 各有一次未产出合规单字母，均按事前方案计错且不重跑。预选第 11 问两选项文字重复，单列去歧义结果。上游 Hindsight 只回放作者检索出的内容，不传作者回答或评语。前缀截断不能代表原生低预算检索。原作者用 Gemini 3.1 Pro Preview 在同一子集的两种配置均为 19/20，提示词、模型和判分细节不同，未并入本地表。

两块答题没有合并，暂不算五基准指数。下一轮优先核查 Workspace 比无历史改错的三题，另设留出集验证改进。此批不得用于调参后的独立验收。

## 复算与溯源

在工作树根目录执行。只复用原预测，离线复算需要本机保留的 AMB 快照、锁定的盲题、模型资产、回执与答题记录。读者环境为 Python 3.12 与 tiktoken 0.14.0，编码 o200k_base。主榜读者 P50、P95 含并行进程启动，不包含预先完成的写入与检索。没有推算 API 金额。

```sh
D=.kokoro/benchmarks/codex-lab
P="$D/env/bin/python"
python3 -B benchmarks/codex_amb.py
"$P" -B benchmarks/codex_score.py
"$P" -B benchmarks/verify_codex.py
python3 -B benchmarks/board_versions.py --check
```

判分器重建请求并核对协议、题号、选项、盲题摘要、返回内容与逐题回执。独立校验另算翻转、失败数和去歧义结果，模拟缓存命中及损坏。每行摘要涵盖逐题文件、请求清单、标签摘要和适用的检索回执。公开页面只打包脱敏数据，保存在 references.js 的 codex 字段，沿用现有静态文件清单。离线归档保留该版本的分数与配置说明。原有 scores.js 的 187 个分项值未修改。

需要补缺失运行时，先依据上述方法文档准备检索结果，使用 codex_replay.py 核对 AMB 导出，并保留协议时间记录。以下命令仅对缺失的请求调用 Codex。配置、代码或题集变化应另建版本，不能覆盖旧结果。原始不合规输出仅留事件摘要与状态，不能事后改用宽松判分。

```sh
"$P" -B benchmarks/codex_reader.py pm14 none bm25 workspace rrf full --jobs 6
"$P" -B benchmarks/codex_reader.py pm14 native --jobs 4
"$P" -B benchmarks/codex_reader.py replay none bm25 workspace upstream4k upstream --jobs 6
"$P" -B benchmarks/codex_score.py --write
```

[逐配置档案](codex_methods/) 保留实现和局限。实验时的脚本按原摘要保存，仅为代码风格的修改也会改变该摘要。
