# Hindsight 四项能力与 Codex 实验 · v016

2026-12-29 北京时间 · [四项图](http://127.0.0.1:8792/leaderboard/?view=profile) · [修复任务](http://127.0.0.1:8792/leaderboard/?view=tasks) · [Reflect13 明细](http://127.0.0.1:8792/Notes/Reflect13.csv) · [SDE Mini12 明细](http://127.0.0.1:8792/Notes/SDE12.csv)

## 本机配对结果

同题各一次。括号内为逐题二项 Wilson 95% 区间，仅供描述。题目按来源分层，可能共享任务模式，区间不涵盖采样偏差、模型波动和裁判误差。

| 条件 | Reflect13 通过 | SDE Mini12 首次修复 | 平均记忆 tokens / 修复题 | 平均秒 / 修复题 |
|---|---|---|---:|---:|
| No Memory | 1/13 (1–33%) | 0/12 (0–24%) | 0 | 41.2 |
| KoKoRo Workspace | 7/13 (29–77%) | 2/12 (5–45%) | 449.1 | 34.9 |
| 完整语料 | 12/13 (67–99%) | 未测 | — | — |
| Hindsight 首轮归档 | 未测 | 9/12 (47–91%) | 284.1 | 38.0 |

SDE 上 KoKoRo 相对无记忆多修好 2 题、少修好 0 题。Hindsight 归档相对 KoKoRo 多 7 题、少 0 题。12 题不能推断全量差距。KoKoRo 两道成功都来自历史提交。36 份补丁全部应用成功，失败项全部出现在隐藏测试；隔离重建后复判 36/36 一致。Agent 镜像不带 pytest，部分 Agent 在修复时无法直接运行 pytest，独立判分镜像带 pytest。没有把修复过程中的工具报错当作最终分数。

**能检索到仍可能没用好。** findhashtags-history 的 Workspace 第一条已说明要保留 1900–2099 年份。Codex 实际补丁过滤了所有纯数字标签，导致隐藏测试丢失 #2024。Reflect13 的 billing 题要求计数 7 家，首包下只回答 3 家。另一个周五部署例外题即使给全库，也只回答获批例外，漏掉一般规则。建议下一次冻结新题后，在相同证据与长度下，比较原始候选与明确列出适用范围、例外及来源的版本，分别量化证据是否出现、回答是否遵守。保留无关证据和错误例外负例。

## 数据与耗时

- [Hindsight 官方配置](https://github.com/hindsightai/hindsight-benchmarks/tree/9d57668098cd50ced573de108d3218f6641ae752/visualizer/lib) 与 [测试源码](https://github.com/hindsightai/hindsight/tree/7b46a07c82f997903230f0fb33deafe9dfd2e22b/hindsight-system-evals) 含写入 42、整合 25、推理 17、知识页更新 20，共 104 个用例。取无附加决策模型、每项两轮且分类与总计匹配的 20 行，共 4,160 次判定。gpt-5.6-sol 的分类与总数不符，排除。图中四项通过率等权，独立于成本混合分。GPT-6-Luna 的两轮共 960 次内部调用，7,746,825 输入加输出 tokens。未公开足够逐次时长，无法给出可靠原生复跑时间。本机没有官方 Gemini Judge 配置，KoKoRo 也未实现与四套 Hindsight 内部接口等价的适配器。没有用零填缺失项。
- [AMB 归档](https://github.com/hindsightai/agent-memory-benchmark/tree/28b644bd4dd653c0207c7507280439390c829155/outputs) 的 LoCoMo-fixed 10 段对话共 1,502 题，原生 Reflect 1,284 题正确。以 10.58 秒/题估计，16 路理想约 16.6 分钟，另计写入和裁判。这批题与 Mini700 的 LoCoMo 子集口径不同。
- [SDE 数据版本](https://github.com/hindsightai/hindsight-datasets/tree/afcce15c1f608242e28e48832c301f39c5aed708) 有 52 道植入问题与 9 道真实函数题。官方 Codex 三组各 61 题三轮，共 549 次，首次成功分别为无记忆 12、Hindsight Gemini 115、Hindsight Gemma 83。按三组 53.6、48.6、38.7 秒/题估计，16 路理想 26.9 分钟，4 路 107.4 分钟，2 路 214.9 分钟。仅复算，未重跑 Full。
- 本机 Reflect13 两套语料分别 151、330 条。39 份回答和 78 次裁定，最多 8 路，18:11:00 至 18:13:24，约 144 秒。首批 8 份布尔字段校验不匹配，原始响应直接恢复，不重判。109 份有用量记录，共 87,699 tokens。8 份缺用量。
- SDE Mini12 取历史 5、会话 5、修订 2，三组共 36 次，峰值 14 路，18:13:27 至 18:16:26，约 179 秒。按 36 次累计 1,369 秒估计，三组 61 题各跑一遍首次修复，16 路理想 7.3 分钟，按实测吞吐约 15 分钟，三轮约 45 分钟。仅限首答、无回灌，另计下载、首次构建和重试。36 次 Codex 总量 3,684,316 tokens，其中读取缓存 3,484,367。记忆单独按 o200k_base 对注入正文编码，未含提示前缀。

## 对齐与限制

[AMB 原始执行器](https://github.com/hindsightai/agent-memory-benchmark/blob/28b644bd4dd653c0207c7507280439390c829155/sdebench/harness/run.py) 提供仓库构造、会话放置、提示、源码补丁和全新 Docker 评分。三组使用同一份完整 Git 与可查会话。当前登录拒绝官方 gpt-5.4-mini，正式请求统一 Codex CLI 0.180.0，gpt-6-luna high，apps 关闭。SDE 允许原生编码工具，原始提示和 CLI JSONL 单独保存。首次提交后只离线判分。无记忆表示不注入。Workspace 与 Mini700 共用首包，过去 40 条 Git 摘要及截断 diff 和本题会话作为输入。Hindsight 取 hindsight-codex-1 的 context，hostallow 只有标记，按空包。上游返回可能直接给修复建议，辅助模型、库内干扰、生成时间与成本无法等同。结果只比较给定记忆对 Codex 首次修复的帮助，不能归因于检索算法或证明跨任务自学习。

Reflect13 采用与 Mini700 一致的无工具 Clean Codex。冻结日期为 2026-12-29，使用官方 corpus 与 sources 共 13 个问题，保留来源标签。排除 2 道知识页依赖与 2 道内部编排题。独立 gpt-6.1-sol 使用官方判据和裁判文本，分别检查满足条件与误中陷阱，单判替代 Gemini 的失败复核。没有把子集分数放进官方 17 题的轴。

## 重放

从项目根目录使用 Mini700 的 alignment Python 环境。原始数据只保存在 .kokoro/benchmarks/hsops。运行前计划见 benchmarks/HSOPS_PLAN.md、REFLECT13_PLAN.md。默认 check 离线核对选择、提示、原始帧、用量、补丁、判分与 HTML。原始帧指客户端边界的请求与响应，未截取模型服务内部网络流量。

```sh
./benchmarks/hsops check
# 以下在需要从头重建时使用，先启动隔离 Docker，保留原有默认上下文
colima start --activate=false
./benchmarks/hsops setup
./benchmarks/hsops run 8
# 可按阶段拆分，infer 和 grade 各会为缺失记录调用相应模型
./benchmarks/hsops prepare
./benchmarks/hsops infer 8
./benchmarks/hsops grade 4
./benchmarks/hsops regrade
```

setup 下载并核对 391 个公开 Git 对象、boltons 仓库与两个 Docker 镜像。官方 Agent Dockerfile 未固定 npm 版本，首次镜像为 7bfcf8e0eb4d，评分镜像 1181926c1e90。严格重放需保留镜像。新实验使用独立工作副本和版本，不覆盖本次缓存。check 对照冻结结果，新实验的差异应先审查。export 仅供审核后更新页面数据与 CSV。输出目录 mini12 按题与组存 request、response.jsonl、answer、grade；reflect13 按 infer、judge、raw 存储。无任何线上写入。
