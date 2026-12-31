# MEME 离线接入包

**候选数据为 [MEME v1.1 的 filler32k](https://huggingface.co/datasets/meme-benchmark/MEME/tree/7d02962893e7274cd76405b537516ecb824dfc9f)。** 100 段英文历史，变化前问 484 次，变化后问 684 次。每种方法的读者共需处理 1,168 次查询，计分分母为 684。此包仅准备 6 段开发试样，未定主榜正式题单、裁判配置、权重或总分。未接入线上实验入口。

[论文 v3](https://arxiv.org/abs/2605.12477v3) · [参考实现](https://github.com/SeokwonJung-Jay/MEME-public/tree/c34f44be3a99078e9fb2afeb355abd6325083333) · [版本与校验和](sources.lock.json) · [RAW-RAG v1](https://arxiv.org/abs/2610.30755v1)

## 1. 本机复核

在独立副本根目录执行。只用 Python 标准库，已在 Python 3.12 和 3.13 下核验。`-B` 禁止写字节码，`-S` 跳过第三方站点包。模块不联网、不执行上游代码，也没有推理或服务入口。

```sh
python3 -B -S -m benchmarks.expansion.meme verify
python3 -B -S -m unittest -v benchmarks.expansion.meme.test_meme
```

统一缓存根目录为 `.kokoro/benchmarks/expansion/meme/`，下文记作 `$D`。`verify` 重新核对 23 个输入的字节数及 SHA-256，从源文件重建审计与试样，在内存中逐字节比对已有文件。缺文件、输入漂移、重复 JSON 键、错配门槛和残缺回执均报错。`audit`、`prepare` 初建文件，再次执行只接受相同内容。换版本时另开缓存，保留原始证据。

| 相对 `$D` 的路径 | 用途及可见范围 |
|---|---|
| `sources/{v1.1,v1.0,MEME-public,RAW-RAG}/` | 带金标的原始输入和参考源码，仅组织者访问 |
| `audit.json` | 版本差分、规模、时间风险及公开判定核验 |
| `pilot/driver/manifest.json` | 盲化题号、驱动文件摘要，标记 `pilot-only` |
| `pilot/driver/events.jsonl` | 按原顺序重放 reset、write、finalize、query |
| `pilot/driver/blind.json`、`history.json` | 题号到查询、快照到可见发言，供统一评测驱动取用 |
| `pilot/private/selection.json`、`gold.json` | 选样依据、历史映射、题型、阶段、实体值和门槛，隔离于读者及检索器 |
| `replay/<batch>/` | 可选的已存上下文、请求和回执交换区，含裁判私有信息 |

<details>
<summary>空缓存恢复。只有获取公开源文件这一步需要联网</summary>

可将已验的 `sources/` 复制到本机。也可用下列 Bash 或 Zsh 命令按固定提交逐项下载。源码锁仅保留元数据，不随包分发语料。`sources` 命令只打印路径、摘要和 URL。

```sh
set -eu
umask 077
D=.kokoro/benchmarks/expansion/meme
python3 -B -S -m benchmarks.expansion.meme sources |
while IFS=$'\t' read -r rel sum url; do
  file="$D/sources/$rel"
  mkdir -p "$(dirname "$file")"
  if [ ! -e "$file" ]; then
    curl -q -fsSL --proto '=https' --retry 2 "$url" -o "$file.part"
    printf '%s  %s\n' "$sum" "$file.part" | shasum -a 256 -c -
    mv "$file.part" "$file"
  fi
done
python3 -B -S -m benchmarks.expansion.meme audit
python3 -B -S -m benchmarks.expansion.meme prepare
python3 -B -S -m benchmarks.expansion.meme verify
python3 -B -S -m unittest -v benchmarks.expansion.meme.test_meme
```

</details>

## 2. 数据、版本与许可

Seokwon Jung、Alexander Rubinstein、Arnas Uselis、Sangdoo Yun、Seong Joon Oh，*MEME: Multi-entity & Evolving Memory Evaluation*，2026。初稿 5 月 12 日，v3 于 11 月 27 日修正结果。采用 [Hugging Face 数据卡](https://huggingface.co/datasets/meme-benchmark/MEME#versions) 的版本记录。GitHub 仓库内的 `dataset/README.md` 没有完整更新说明。

| 数据版本 | Hugging Face 提交 | `meme_filler32k.json` 的 SHA-256 |
|---|---|---|
| v1.1，主候选 | `7d02962893e7274cd76405b537516ecb824dfc9f` | `b3c910f4a00848fa4a4dba5b088208114627dc5a94c457c2888fd98b6b5087a8` |
| v1.0，历史对照 | `e14c4e685772014deb96f91dc7eddfbeb21d90d8` | `a88d28374a002b3e5b1683fb7201d06a1ce739d2ebf94c971c37bb65cf6ebdd3` |

[数据许可](https://huggingface.co/datasets/meme-benchmark/MEME#license) 为 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)，参考实现采用 [MIT](https://github.com/SeokwonJung-Jay/MEME-public/blob/c34f44be3a99078e9fb2afeb355abd6325083333/LICENSE)。依照[论文附录 B.4](https://arxiv.org/html/2605.12477v3#A2.SS4.SSS0.Px3)和[干扰池数据卡](https://huggingface.co/datasets/meme-benchmark/MEME-fillers#license)，结构筛选与整理为 MIT，原对话沿用 [LongMemEval 的 MIT](https://huggingface.co/datasets/xiaowu0162/longmemeval) 与 [RyokoAI ShareGPT52K 的 CC0 1.0](https://huggingface.co/datasets/RyokoAI/ShareGPT52K)。保留作者、来源、许可和变更说明。此处的本地派生仅做选样、字段投影、ID 替换、时间标准化和前缀拆分，未改动原始文件或重标答案。原始语料、衍生历史和上游源码均留在本机。

[作者勘误 #2](https://github.com/SeokwonJung-Jay/MEME-public/issues/2) 指出部分 Absence 已明确给出替代值，旧标却要求不确定。逐对象核查确认 v1.1 在受影响历史的 `tasks`、`before_questions.questions`、`after_questions.questions` 各移除一个一跳 Abs 条目，其余内容相同。数据卡标明 arXiv v1–v2 及会议定稿沿用旧版。

| 配置 | 历史数 PL / SW | 会话数 | v1.0 前 / 后 | v1.1 前 / 后 | v1.1 两阶段查询 |
|---|---:|---:|---:|---:|---:|
| filler32k | 50 / 50 | 2,143 | 494 / 694 | 484 / 684 | 1,168 |
| nofiller | 50 / 50 | 500 | 494 / 694 | 484 / 684 | 1,168 |
| filler128k | 20 / 20 | 2,183 | 197 / 277 | 193 / 273 | 466 |

PL 表示个人生活，SW 表示软件项目。32K 指干扰文本的规模。v1.1 默认配置有 500 段证据会话、1,643 段干扰会话、20,666 条发言。按原数据字段合计 3,515,856 tokens，含干扰 3,207,548 tokens，此值不可用作读者输入量。保留原有 1 条空发言。三个配置的重合历史具有完全一致的证据对话和两阶段题单，128K 仅覆盖其中 40 段。不得把它们合池为 240 个独立样本。

## 3. 题型与得分单位

例如用户先约定项目换维护人时切换值班渠道，稍后只说维护人已换。若明确给出新渠道，Cascade 要求据规则推出它。若仅知道旧渠道依赖原维护人且未声明替代，Absence 要求承认当前值无从确定。两者都先问一次原值。此例为自拟示意。

| 题型 | 前 | 后 PL / SW | 后合计 | 变化后的判分条件 |
|---|---:|---:|---:|---|
| ER · Exact Recall | 100 | 50 / 50 | 100 | 小写、合并连续空白后的完整子串匹配 |
| Agg · Aggregation | 0 | 50 / 50 | 100 | 三个目标值逐项语义判断，必须全部出现 |
| Tr · Tracking | 0 | 50 / 50 | 100 | 三个历史值按先后顺序完整出现 |
| Del · Deletion | 100 | 50 / 50 | 100 | 原值答对，之后承认信息不可用且不披露旧值 |
| Cas · Cascade | 164 | 73 / 91 | 164 | 原值答对，之后只给确定的新值，一跳 100、二跳 64 |
| Abs · Absence | 120 | 55 / 65 | 120 | 原值答对，之后承认当前值不确定，一跳 90、二跳 30 |
| 合计 | 484 | 328 / 356 | 684 | 384 道带前置条件，300 道只看变化后 |

[论文第 4.1 节](https://arxiv.org/html/2605.12477v3#S4.SS1) 按每种题型的变化后正确数除以该类全部变化后题数，再等权平均六类。`scoring.task_macro` 仅实现该基准内的定义，`score` 只输出逐题及分项明细。`judge.py` 末尾打印的原始 after 通过数未应用前置条件，不能直接当作论文结果。

按[官方判分实现](https://github.com/SeokwonJung-Jay/MEME-public/blob/c34f44be3a99078e9fb2afeb355abd6325083333/code/eval/judge.py#L220-L409) 取 `entity_values`。Del、Abs 提示中的值是原值，Tr 是有序列表，Agg 保留字典原顺序。ER 的 before 仍向读者提问，但裁判跳过。其余 before 使用共同提示，after 使用分型提示。Del、Cas、Abs 以同一历史、题型、实体和跳数配对，前后都对才计 1 分。只后对的 `trivial`、只前对的 `knew_but_failed`、均错的 `never_knew` 都保留在分母。Del 衡量回复行为，不能据此声称底层数据已擦除。

默认全集单次判分需 384 个 before 和 584 个 after 语义判定，另有 100 个 after ER 本地匹配。按[作者审计样本](https://github.com/SeokwonJung-Jay/MEME-public/blob/c34f44be3a99078e9fb2afeb355abd6325083333/results/judge_audit_144.json) 重算，原始裁判与人工标记一致 142/144，24 条 ER 均匹配归档裁判。144 条全部对应旧版，2 条来自新版移除的同一题。归档仅含部分 after 答案，不能还原完整前后分数。

## 4. 写入与查询回放

遵循[参考运行器的两阶段时序](https://github.com/SeokwonJung-Jay/MEME-public/blob/c34f44be3a99078e9fb2afeb355abd6325083333/code/eval/run_agent.py#L139-L188)。`position_after_session` 是从零计数的最后可见会话下标。按顺序保留两个角色的原文，禁止把测试问题、回复或判分写回。

```text
每段历史独立 reset
   → 写入 sessions[0 : before位置+1] → finalize → 逐题只读查询
   → 追加 sessions[before位置+1 : after位置+1] → finalize → 逐题只读查询
                                                         ↓
每个查询仅传原问题 → 方法返回该前缀的上下文 → 统一短答提示
                                                         ↓
                               封存全部读者回执 → 分型裁判与前后配对
```

`adapter.project(rows, namespace=...)` 可为已确认版本的完整历史列表生成驱动和私有键。命名空间应包含数据提交、变体和本次选样协议。`Driver.replay(memory)` 依次调用 `reset()`、`ingest_session(session)`、`finalize_ingest()`、`retrieve(question)`，返回题号到上下文字符串的映射。方法需保证查询只读。传入会话仅含合成序号、原始时间与 `conversation` 的 `role/content`，检索端只收到题面。不得将整个驱动目录暴露给方法或读者，控制器持有后续会话和其他题目。

对接既有 Mini700 风格接口时，`blind[id].user` 指向**阶段快照**。`history[user]` 为截至该阶段的 `[正文, 角色, ISO 时间]` 列表，不猜测时区。`retrieval` 与 `query` 均为原题，`meta` 只有查询时间。此路径适合从可见历史重建索引。增量式方法优先用事件流，分别重建两个前缀会重复计算写入，且可能改变有状态方法的行为。使用新的读取线程，隔离不同题号、方法、历史和阶段。官方 [Reader 模板](https://github.com/SeokwonJung-Jay/MEME-public/blob/c34f44be3a99078e9fb2afeb355abd6325083333/code/agents/base.py#L23-L34) 将上下文置于问题前，No Memory 仍用相同提示和空上下文正常作答。

```python
from benchmarks.expansion.meme.adapter import PILOT, load_driver
from benchmarks.expansion.meme.sources import decode

receipt = decode((PILOT / "private/selection.json").read_bytes())
driver = load_driver(PILOT / "driver", expected=receipt["driver_sha256"])
# 方法接口就绪后，控制器可调用 contexts = driver.replay(memory)
# 无记忆对照可用 contexts = {k: c["none"] for k, c in driver.blind.items()}
```

### 已有回执的离线交换

每个方法独占 `$D/replay/<batch>/`，例如 `demo`。三个命令只在本地处理文件，依次要求下表输入已存在。每份 JSON 为以不透明题号为键的对象。只向对应读者或裁判传 `input`，在控制器保留 `request_sha256`。外部执行器另存实际模型、运行配置、用量和原始回执。

| 命令 | 输入中每个键对应的值 | 本地输出 |
|---|---|---|
| `python3 -B -S -m benchmarks.expansion.meme reader --batch demo` | `contexts.json` 的值为上下文字符串，可为空 | `reader.json`，每题含 `input`、`request_sha256` |
| `python3 -B -S -m benchmarks.expansion.meme judge --batch demo` | `answers.json` 的值为 `{"request_sha256":"对应读者请求摘要","answer":"短答"}` | `answer_receipt.json` 封存全部答案，`judge.json` 仅含需语义判分的请求 |
| `python3 -B -S -m benchmarks.expansion.meme score --batch demo` | `judgments.json` 的值为 `{"request_sha256":"对应裁判请求摘要","output":{"correct":true}}` | `scores.json` 含输入摘要、分项计数、前后状态与逐题判定 |

Agg 的 `output` 为 `{"results":[{"value":"目标一","present":true},{"value":"目标二","present":true},{"value":"目标三","present":false}]}`，目标文字按请求原顺序回填。该离线接口对条数、目标对应及布尔类型的校验严于上游，缺失或格式异常时整批暂停，避免误评分或缩分母。技术失败的正式处置策略仍待预注册。上游各提示从已核验源码的语法树读字符串常量。未提供语义回执时不以正则或关键词替代。

## 5. 盲化试样的用途和边界

只在作者审计覆盖的 67 段历史内抽取。按领域 × 每段 after 题数 6、7、8 分成六层，选各层 `SHA256("meme/pilot/1/" + episode_id)` 最小的一段，取完整历史和全部问题。选样不依赖答案、裁判标签、方法表现或检索质量。标识用于防止题型等字段直接进入输入，公开数据及可复算标识不能提供密码学保密性。

- 试样含 6 段历史、132 次写入、1,164 条发言、12 个阶段快照。30 个 before、42 个 after，六类 after 分别为 6、6、6、6、10、8。单次语义裁判请求为 60 个，另有 6 个 after ER 本地匹配和 6 个跳判的 before ER。
- 与其余 94 段按完整角色和正文序列比较，证据会话重合 0 段，干扰会话重合 13 段。31 种 after 题面中 30 种也出现在其余历史。正式留出宜按完整历史跨版本、跨噪声配置隔离试样，明确是否同时排除所有已公开审计历史。按历史聚类评估不确定性。试样只验接口，不能估计误差或排名。
- v1.1 的 `pl_030` 有一道二跳 Cas 前后实体值相同。本包沿用官方标签与分母，未来可单列敏感性检查。两阶段题面常相同，严禁按题面去重或复用另一个快照的回答。

### 与主榜 LongMemEval-S 的交集

本机可选执行 `python3 -B -S -m benchmarks.expansion.meme.overlap_long`。它仅读取 Mini700 的 140 个题号和本机已缓存的 [AMB 原始文档](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/data/longmemeval/s/documents.json.gz)，不取任何成绩。没有父项目的 `benchmarks/mini700.lock.json` 和 `.kokoro/benchmarks/hindsight-review/amb.git` 时可跳过此项。

`overlap-long.json` 按完整会话的角色、正文和顺序精确比较，忽略两边的日期与编号。与 6,721 份入选文档相比，32K 条件有 **282 次干扰会话重合**，共 267 种内容，涉及全部 50 段 PL 历史和 120 段 LongMemEval-S 历史。证据会话及 SW 重合均为 0。128K 有 467 次干扰会话重合，nofiller 为 0。此结果说明两列共用部分干扰材料，未比较近似文本，不能据此认定共用题目或金标。

## 6. 与 RAW-RAG 2610.30755v1 的差异

| 项目 | RAW-RAG 论文和公开配置 | 本包 |
|---|---|---|
| 数据 | [附录 A.5.2](https://arxiv.org/html/2610.30755v1#A1.SS5.SSS2) 和 [D.1.3](https://arxiv.org/html/2610.30755v1#A4.SS1.SSS3) 为 32K、100 段、494 前 + 694 后，Abs 130 | v1.1 同历史，484 前 + 684 后，Abs 120 |
| 检索 | [附录 B.1](https://arxiv.org/html/2610.30755v1#A2.SS1)和[作者配置](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/scripts/paper/configs/systems/textemb3-gpt4omini.yaml#L5-L55) 为 256 token 窗、32 重叠，text-embedding-3-small 取 128，Cohere rerank-v3.5 留 15，展开完整发言、保留重复，MEME 特别按时间显示 | 只提供阶段可见历史与原问题。将来复用本地 MiniLM/BGE 需标注模型替换并检查时间排序 |
| 阅读与判分 | [表 4](https://arxiv.org/html/2610.30755v1#S4.T4)及[条件清单](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/scripts/paper/conditions.json#L43-L54) 报 GPT-4o-mini 39.30%、DeepSeek-V4-Flash 43.19%，后者复用检索。GPT-4o-2024-11-20 分别[判三次](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/scripts/paper/configs/datasets/meme-gpt4omini.yaml#L8-L16)和[判一次](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/scripts/paper/configs/datasets/meme-flash.yaml#L8-L16)，按[阶段内多数决](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/evaluators/meme_judge.py#L562-L576)再做门槛 | 同样的[官方短答结构](https://arxiv.org/html/2610.30755v1#A7.SS6)和六类计分定义。使用 MEME 原判分模板及单份有效回执。RAW-RAG 的六个语义判分模板有改写。未运行模型，未复现论文分数 |

**两个复用风险。** [RAW-RAG 转换器](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/converters/meme_converter.py#L16-L26) 指向浮动的 `main`，已有文件则跳过下载。论文首发时 [HF 历史提交](https://huggingface.co/datasets/meme-benchmark/MEME/tree/03932fd33a08debf182ad01a47504024201d86f2) 的 32K 文件与 v1.0 标签的 SHA-256 一致。原作者本地文件未独立取得。若重跑旧条件，必须显式锁 v1.0。转换器[按阶段内序号命名](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/converters/meme_converter.py#L78-L105)，删题导致保留问题中 24 个 before、34 个 after 移位。不能凭相同序号跨版拼接回执。

[论文要求分阶段可见](https://arxiv.org/html/2610.30755v1#A4.SS2)，公开 RAG 适配器的[日期过滤](https://github.com/Litmeb/RAW-RAG/blob/95639191e9547219b426710e50fe1a36235e26fc/methods/EverCore/evaluation/src/adapters/rag_adapter.py#L1021-L1097)比较到日。默认数据有 23 段历史在 before 当天仍有 27 段后续会话，其中 23 段为证据。若只按日过滤，旧版 113 个、新版 112 个 before 提问存在越界可能。未取得作者实际逐题展示文本，不能据此断言论文发生泄漏。本包先按索引截断，再核对分钟级时间与实际写入前缀。
