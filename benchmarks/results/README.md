# KoKoRo Memory · v039 公开版

[下载单文件 HTML](https://github.com/floatingstarZ/Kokoro/blob/memory/v0.00.0/benchmarks/leaderboard/standalone.html?raw=1) · [主榜源码](../leaderboard/index.html) · [方法表](../memory_methods.tsv) · [数据清单](datasets.json) · [全部校验值](SHA256SUMS)

下载到本机后用 Chrome 打开。GitHub 的文件预览只显示源码或下载按钮，交互表格需要在浏览器中打开。也可以在完整工作树中直接打开 `benchmarks/leaderboard/index.html`。单文件包含 20 个脱敏结果文件，可断网查看和导出。讨论页提供三份公开研究摘要。原始对话、请求与响应、完整历史、凭据、向量库和旧版网页均未随分支发布。公开版本沿用 v039 的题单、得分与逐题文件。

## 获取公开版本

```sh
git clone --single-branch --branch memory/v0.00.0 https://github.com/floatingstarZ/Kokoro.git kokoro-memory
cd kokoro-memory
python3 -B benchmarks/memory_release.py
```

只看表格可以直接下载上面的 HTML。完整克隆还包含评测程序、实验报告和压缩逐题表。公开分支从研究工作树与主仓库的共同版本分出，采用单次快照发布，不含开发会话或未公开的提交历史。部分研究记录里的本机链接和旧提交标识仅用于溯源，独立验算只需要本分支的文件。

## 读表

- 研究主体是 Codex Agent + Memory。旧实验中，部分方法由程序检索，部分方法让一个独立模型选择搜索词或证据，再交给 Reader 回答。原提示对照保留检索结果，切换作答模板。
- **Track B · M 尚未实测**。同一个 Main 拿到 Skill 后选择是否调用 search 和 open，自行作答。计划每题至多 5 次记忆工具调用，所有返回合计至多 4,096 token，重复内容和元数据也计入。全程推理上限、选项可见性和各方法 Skill 对照仍需冻结。已有的 [ArchiveSession](../filesearch/next/address_session.py) 是独立原型，默认配置不同。
- Index 是 LongMemEval-S、LoCoMo、PersonaMem、BEAM、LifeBench 五项百分制得分的算术平均。BEAM 先逐题平均 Rubric。Gain 相对同题无记忆参考，缺少该参考时留空。分数用原始精度计算后保留两位，无法评价的格子标为 — 。
- 两个扩展项独立报告。MEME 保留前测行，前测用于判定后测是否能得分。只用后测分数计算六任务等权平均。MemoryAgentBench 先按来源聚合，测试时学习将推荐和 ICL 组各计一半，最终四项能力等权。
- 原生 Hindsight 完成写入与检索，修正了 LoCoMo 日期和 PersonaMem 截止点。回放用上游交付文本在本地重新作答。不同历史边界、提示或预算的数值供实用比较，不能解释成受控因果效应或公开 SOTA。各行的类型、协议、成本和引用可在主榜导出。

## Mini900

含 189 道开发题与 711 道留出题。全量展示会包含调参用题。前五套各 140 题，另有 MEME 144 题和 MemoryAgentBench 56 题。共 23 组有五套成绩，其中 17 组覆盖七套。交互页另列 9 项待测配置。

| 方法 | 方法类型 | Index | Long | LoCoMo | Persona | BEAM | Life | MEME | MAB |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Spec](../filesearch/special.py) | 套件特化 | 84.80 | 89.29 | 90.71 | 77.86 | 76.14 | 90.00 | 89.84 | 76.12 |
| [AM8](../filesearch/matched.py) | 分步搜索 | 83.19 | 89.29 | 92.14 | 72.14 | 73.09 | 89.29 | 70.40 | 60.42 |
| [W2](../filesearch/wide2.py) | 程序检索 | 82.90 | 90.71 | 92.86 | 70.00 | 73.06 | 87.86 | 77.38 | 71.66 |
| [Flex](../filesearch/flex.py) | 条件搜索 | 82.61 | 90.71 | 91.43 | 68.57 | 73.06 | 89.29 | 78.53 | 73.22 |
| [Scout8](../filesearch/scout8.py) | 条件搜索 | 82.41 | 87.86 | 91.43 | 69.29 | 74.19 | 89.29 | 59.37 | 60.42 |
| [Lite8](../filesearch/lite8.py) | 条件搜索 | 82.00 | 87.14 | 91.43 | 69.29 | 72.84 | 89.29 | 57.98 | 60.42 |
| [Gate8](../filesearch/gate8.py) | 条件搜索 | 82.00 | 87.14 | 91.43 | 69.29 | 72.84 | 89.29 | 57.98 | 60.42 |
| [RM8](../filesearch/matched.py) | 分步搜索 | 81.43 | 87.14 | 90.00 | 69.29 | 72.15 | 88.57 | 57.98 | 60.42 |
| [Q8](../filesearch/onehop.py) | 分步搜索 | 81.41 | 86.43 | 90.00 | 69.29 | 72.03 | 89.29 | 57.98 | 61.99 |
| [FlexF](../filesearch/flexfixed.py) | 程序检索 | 81.33 | 90.71 | 91.43 | 68.57 | 73.06 | 82.86 | 78.53 | 73.22 |
| [F8](../filesearch/bounded.py) | 程序检索 | 80.12 | 86.43 | 90.00 | 69.29 | 72.03 | 82.86 | 57.98 | 61.99 |
| [OLite8](../filesearch/official8.py) | 原提示对照 | 79.33 | 89.29 | 90.00 | 67.86 | 65.21 | 84.29 | 35.83 | 51.01 |
| [P8](../filesearch/onehop.py) | 程序检索 | 79.26 | 86.43 | 90.00 | 69.29 | 72.03 | 78.57 | 57.98 | 61.99 |
| [GF2](../filesearch/g2.py) | 程序检索 | 79.09 | 88.57 | 91.43 | 68.57 | 71.16 | 75.71 | 78.53 | 70.10 |
| [OFlex](../filesearch/official_flex.py) | 原提示对照 | 78.53 | 87.86 | 92.86 | 64.29 | 63.37 | 84.29 | 38.61 | 55.96 |
| [OF8](../filesearch/official8.py) | 原提示对照 | 78.05 | 87.14 | 90.71 | 66.43 | 64.53 | 81.43 | 35.83 | 54.13 |
| Hindsight · 回放 | 证据回放 | 76.54 | 87.14 | 92.14 | 65.71 | 56.96 | 80.71 | — | — |
| Mem0 OSS | 模型建库 | 76.29 | 84.29 | 87.86 | 68.57 | 67.17 | 73.57 | — | — |
| RAW-RAG | 程序检索 | 74.27 | 84.29 | 90.71 | 63.57 | 59.90 | 72.86 | — | — |
| Dense15 | 程序检索 | 65.80 | 69.29 | 78.57 | 69.29 | 54.70 | 57.14 | — | — |
| KoKoRo · 首包 | 程序检索 | 52.46 | 67.14 | 54.29 | 52.86 | 42.99 | 45.00 | — | — |
| Hindsight · 原生 | 模型建库 | 51.27 | 61.43 | 32.86 | 43.57 | 47.08 | 71.43 | 29.96 | 15.12 |
| No Memory | 无记忆 | 12.68 | 6.43 | 1.43 | 41.43 | 11.25 | 2.86 | — | — |

第一轮预设比较为留出 711 题上的 Lite8 与 F8。追加 X300 单列，不与原题合并。[第一轮报告](../filesearch/REPORT.md) · [冻结口径](../filesearch/FINAL.md) · [成绩与成本](FileSearch-fs900-final1.csv) · [同题配对](FileSearch-fs900-final1-paired.csv) · [验算记录](FileSearch-fs900-final1-checks.csv)

## 第二轮留出 Y528

五核心各 80 题，MEME 72 题，MemoryAgentBench 56 题。开发、选拔与留出各自分开。预设的 Ask 相对 W2 高 1.72 分，按历史分簇的 95% 配对区间为 [−0.75, +4.34]。Index 的领先属于事后观察。Z200 标准提示对照只在四套 160 道适配的题上回放 Hindsight 证据，PersonaMem 截止不匹配。

| 方法 | 方法类型 | Index | Long | LoCoMo | Persona | BEAM | Life | MEME | MAB |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Index](../filesearch/next/catalogue.py) | 程序检索 | 82.88 | 90.00 | 97.50 | 68.75 | 75.66 | 82.50 | 76.53 | 54.82 |
| [Ask](../filesearch/next/catalogue.py) | 条件搜索 | 81.61 | 90.00 | 96.25 | 67.50 | 73.04 | 81.25 | 76.53 | 54.82 |
| [Flex](../filesearch/flex.py) | 条件搜索 | 80.14 | 90.00 | 96.25 | 66.25 | 69.46 | 78.75 | 70.42 | 56.38 |
| [FlexF](../filesearch/flexfixed.py) | 程序检索 | 79.89 | 90.00 | 96.25 | 66.25 | 69.46 | 77.50 | 70.42 | 56.38 |
| [W2](../filesearch/wide2.py) | 程序检索 | 79.89 | 90.00 | 96.25 | 61.25 | 69.46 | 82.50 | 74.86 | 54.82 |

[第二轮报告](../filesearch/next/REPORT.md) · [预注册](../filesearch/next/FINAL2.md) · [结果](FileSearch-fs2-y528.csv) · [同题配对](FileSearch-fs2-y528-pairs.csv) · [回放边界](../filesearch/next/CUTOFF.md)

## 数据 URL

以下为本次运行对应的上游快照。问答核心五套取 AMB 转换版。[datasets.json](datasets.json) 另列题目、历史和扩展文件的 URL 与 SHA-256。SDE-Bench 为独立编码任务榜。数据须从各自上游按许可获取，仓库不附原始语料。

| 基准 | 题量 | 固定版本数据 URL |
|---|---:|---|
| LongMemEval-S | 140 | <https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/data/longmemeval/s> |
| LoCoMo 10 | 140 | <https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/data/locomo/locomo10> |
| PersonaMem 32K | 140 | <https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/data/personamem/32k> |
| BEAM 100K | 140 | <https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/data/beam/100k> |
| LifeBench EN | 140 | <https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/data/lifebench/en> |
| MEME v1.1 · 32K | 144 | <https://huggingface.co/datasets/meme-benchmark/MEME/tree/7d02962893e7274cd76405b537516ecb824dfc9f> |
| MemoryAgentBench | 56 | <https://huggingface.co/datasets/ai-hyz/MemoryAgentBench/tree/7ea066982b140a19337e17e60d45d4076e042faf> |
| SDE-Bench · 独立编码任务 | 61 | <https://github.com/hindsightai/hindsight-datasets/tree/afcce15c1f608242e28e48832c301f39c5aed708> |

抽样与来源见 [Mini700](../mini700.lock.json)、[扩展 Mini900](../expansion/mini900.lock.json)、[MEME](../expansion/meme/sources.lock.json)、[MemoryAgentBench](../expansion/mab/sources.lock.json)、[第一轮分组](../filesearch/fsdata.py) 与 [第二轮分组](../filesearch/next/PLAN.md)。

## 逐题文件与分母

| 文件 | 行数 | 范围 |
|---|---:|---|
| [file-memory.csv.gz](file-memory.csv.gz) | 27,866 | 第一轮 70 份账本共 22,313 行，第二轮 34 份共 5,553 行。含开发、留出及复用。14 条无效记录保留为零分 |
| [baselines.csv.gz](baselines.csv.gz) | 5,100 | 五组 Mini700、Dense15、原生 Hindsight 900。旧版三组与 LoCoMo 子表已包含在内 |
| [native-retrieval.csv.gz](native-retrieval.csv.gz) | 900 | 单题四路召回、融合、重排、交付及时间，不含返回文本 |
| [receipts.csv](receipts.csv) | 104 | 题量及每次运行回答、判分、成本记录的 SHA-256 摘要 |
| [replay-routes.csv](replay-routes.csv) | 279 | Auto 开发选择 189 次，WindowRule 与 WindowAgent 各 45 次。仅索引复用的已有路径 |
| [window-choices.csv](window-choices.csv) | 45 | 模型选窗新增成本，38 次实际选择调用，其余无需调用 |
| [sde61.csv](sde61.csv) | 549 | 61 个编码任务 × 3 组 × 3 轮，含复用标志 |
| [sde12.csv](sde12.csv) / [reflect13.csv](reflect13.csv) | 36 / 39 | 早期诊断，小样与其他题单分开 |

`study + method + suite + qid` 标识一次记录。`history` 是该账本内稳定的历史组代号，跨轮配对请使用同题标识。LifeBench 的原始题号含模拟姓名，发布为 `life-` 加题号 UTF-8 字节的 SHA-256 前 24 位。题量含重复使用的题和回放，不能把行数当独立样本数。

`score` 取 0 到 1，MEME 前测留空。`memory_tokens` 是给 Reader 的证据量。文件实验按 search、reader、judge 分开记录逻辑调用、尝试、失败、输入、输出和秒数。单题总 token 是三阶段输入和输出之和。P95 是搜索与回答的模型耗时相加后取第 ⌈0.95n⌉ 小值。复用结果会携带逻辑成本，直接累加不等于实际账单。建库费另计。老基线的字段沿用原始统计，缺失项不补零。

## 离线验算

在仓库根目录运行。Python 3.11 或以上，仅使用标准库，无需模型或本机实验目录。

```sh
python3 -B benchmarks/memory_release.py
(cd benchmarks/results && shasum -a 256 -c SHA256SUMS)
```

第一条命令检查原始汇总摘要、52 份方法说明、37 条示例关联、全部 151 行面板数据、929 个套件分数，以及单文件中每个附件的实际字节。按表中已提供的成本字段复算。可用 `python3 -B benchmarks/memory_release.py --bundle` 重建单文件。安装了 Node Playwright 和 Chrome 后可另运行 `node benchmarks/check_memory_release.cjs` 检查断网交互。

这些校验可以从本分支的逐题分数重算聚合，不能凭脱敏记录重新生成回答或重新判分。本机完整存档的维护者可先用 `python3 -B benchmarks/memory_atlas.py` 核对证据链，再用 `python3 -B benchmarks/memory_release.py --build --bundle` 重建发布包。两个脚本均只整理已有记录，不发请求。
