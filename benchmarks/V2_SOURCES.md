# LongMemEval-V2 · 论文与公开榜核对

2026-12-29。本文仅核查已有记录。KoKoRo 的检索覆盖率、回答准确率、在线时延须分别实测。旧 LongMemEval-S 以用户会话为历史，V2 的证据是环境操作轨迹，不能合并排名。

## 官方论文的六个对照

[Wu 等，2026-05-12，arXiv:2605.12493v1，第 9 页表 2](https://arxiv.org/pdf/2605.12493v1#page=9)。作者公布的总体准确率与平均记忆查询秒数，保留原表精度。耗时只覆盖查询阶段。

|方法|Small 准确率|查询秒|Medium 准确率|查询秒|
|---|---:|---:|---:|---:|
|不检索|1.3%|0|1.3%|0|
|RAG 原始切片|42.8%|0.1|38.1%|0.1|
|RAG 切片与笔记|51.0%|0.2|45.9%|0.3|
|AgentRunbook-R|58.6%|26.9|57.0%|25.8|
|Codex|69.9%|177.2|68.7%|185.8|
|AgentRunbook-C|74.9%|108.3|70.1%|139.9|

[第 6 页 §3.3](https://arxiv.org/pdf/2605.12493v1#page=6) 与[第 8 页 §§4–5](https://arxiv.org/pdf/2605.12493v1#page=8) 固定 Qwen3.5-9B 读者与 200K token 上限。RAG 系列使用 Qwen3-Embedding-8B，适用时由 Qwen3.5-9B 控制检索。代码代理组使用 GPT-5.4-mini xhigh。表 2 同一档内也有不同控制器与不同时间预算。Small 中切片加笔记到 R 提高 7.6 个百分点，查询时间增加 26.7 秒。C 相对 Codex 提高 5.0 个百分点，查询时间减少 68.9 秒。无法由此推算 KoKoRo 在线延迟。

[固定数据版本](https://huggingface.co/datasets/xiaowu0162/longmemeval-v2/tree/f152293e235517d504809563c833d7190b8c713b) 的两档共享 451 问。Small 每问 100 条轨迹。Medium 通常 500 条，部分 Web 问题更少。29 问附图，128 问含错误前提，两组在此版本中没有重叠。官方规则按题使用规范化匹配、选择题判分或模型裁判，具体看每条 eval_function。正式上榜还要遵循[提交规范](https://github.com/xiaowu0162/LongMemEval-V2/blob/2cc8c540bdb87fe6761629b585e727e1c4704520/leaderboard/README.md) 的双域覆盖、Qwen3.5-9B 读者和 GPT-5.2 裁判要求。纯文本小样本不能填入本表，不能用公开的四舍五入百分比倒算命中题号。

## 论文以外的公开记录

[官方动态榜](https://xiaowu0162.github.io/longmemeval-v2/#leaderboard) 的 [JSON](https://xiaowu0162.github.io/longmemeval-v2/static/data/leaderboard.json) 在核对时含 9 个系统。逐项比对上表六方法、两档、两指标，24 个数值吻合。以下三项只有 Small。日期取榜单 published 字段。

|公开日期|来源与配置|准确率|平均记忆查询秒|
|---|---|---:|---:|
|2026-08-09|[Equinox Labs · Perpetual Recall V3](https://xiaowu0162.github.io/longmemeval-v2/submissions/perpetual-recall-v3/submission_overview.json) fast_1p9s|53.22%|1.96|
|2026-08-09|[Alibaba Cloud · OPS-Agentic-Memory-v1](https://xiaowu0162.github.io/longmemeval-v2/submissions/ops-agentic-memory-v1/submission_overview.json) balanced|81.37%|153.64|
|未标|[AgentRunbook-C V2 Online](https://xiaowu0162.github.io/longmemeval-v2/agentrunbook-c-v2/) low / medium / xhigh|65.41% / 72.73% / 75.61%|26.11 / 56.68 / 130.54|

前两项按提交摘要的 overall_full_set 乘 100 与 memory_query_avg_seconds 重计，与榜单对应项一致。由摘要路径继续查找逐配置 metric_overview.json 得到 HTTP 404，尚不能逐题核查。第三项核对作者说明 §03，使用跨题更新策略笔记的完整系统。§01 的轻量执行框架图不含这一在线学习环节。官方另按延迟与准确率联合指标 LAFS 对提交评分，表内仅列工作点。

## 近期论文另列

[Wang 等，2026-11-02，StateGraph，附录 A.4 表 7，第 13 页](https://arxiv.org/pdf/2611.02912v1#page=13) 的 LME-V2 列报告 State Answer Accuracy。Mem0 14.1%，Zep / Graphiti 19.5%，A-MEM 11.7%，CUPMem 15.2%，StateGraph 22.7%。没有确认与官方相同的档位、读者和计分方式，论文也未给这组结果的显著性检验。只在此组内描述结果。

本轮按 LongMemEval-V2、LME-V2、AgentRunbook 检索 2026 年 11 至 12 月 arXiv 与公开仓库，并对照本地论文样本。未核实 12 月兼具可定位公开分数和相同官方口径的新增方法。此结论限于本次检索范围。

## 校验定位

本机核对资料在 `.kokoro/benchmarks/v2papers/`。论文 v1 PDF SHA-256 为 `5734ebfe844c4b8a846e2766fb7150aa8cbca62429c137935f3fbfc0ff2cd5c3`。榜单 JSON 的 SHA-256 为 `28f8f5659746bdd39f317ae09ab0f2f14c5e366df70b95738009bb8672518581`。榜单会变动，后续核对应保留本次快照并重取新版。
