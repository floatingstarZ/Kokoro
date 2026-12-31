# Mini200-Hard v1 与 Fresh50

[外层 Research Agent 的目标和协议](../../docs/v0.00.1/MEMORY_GOAL.md) · [主动搜索种子](SEEDS.md) · [已锁题单](panel.csv) · [历史分数与记忆用量](baselines.csv) · [校验清单](lock.json)

2026-12-31 北京时间。先冻结候选资格与题单，再聚合参照成绩。此目录无需在线模型即可核验。`panel.py` 复算旧成绩，`score.py` 汇总新实验已经判好的逐题账本，两者都不会启动推理、Judge 或改变题单。

## 从干净检出开始

Python 3.11+，仅标准库。在仓库根目录运行。

```bash
python3 -B benchmarks/mini200/panel.py check
python3 -B -m unittest discover -s benchmarks/mini200 -p 'test_*.py'
```

预期看到 `250 questions, 200 x 8 historical scores, 0 Fresh scores`。默认用已提交的 [Mini700 来源索引](../mini700.lock.json)、[旧方法逐题表](../results/baselines.csv.gz) 和 [文件记忆逐题表](../results/file-memory.csv.gz) 校验 32 行汇总和成员关系。题单 SHA-256 为 `cda833e6e3bce6ee3a4eeeae3a38d96953eccb66e5bb0492a4747270c83fbfd7`。

### 从原始材料重做选择

准备 [Hindsight AMB 固定提交](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f) 的本地检出或含该提交的裸 Git 仓库。`AMB` 指向含 `data/` 的根目录或裸仓库。仅复原题单需要五个 `queries.json.gz`。[清单](../results/datasets.json) 列出了各套件的 URL、版本、问题文件和历史文件校验值。只取数据也可按下表保存到本地，保留原始压缩字节。

| 代码 | AMB 下的相对目录 | Train / Val / Test / Fresh 题数 | 对应历史数 | 前三组难度优先题数 |
|---|---|---|---|---|
| long | `data/longmemeval/s` | 10 / 10 / 20 / 10 | 10 / 10 / 20 / 10 | 7 / 6 / 10 |
| locomo | `data/locomo/locomo10` | 10 / 10 / 20 / 10 | 2 / 2 / 4 / 2 | 8 / 6 / 12 |
| replay | `data/personamem/32k` | 10 / 10 / 20 / 10 | 7 / 8 / 12 / 10 | 8 / 6 / 12 |
| beam | `data/beam/100k` | 10 / 10 / 20 / 10 | 4 / 4 / 5 / 7 | 8 / 6 / 12 |
| life | `data/lifebench/en` | 10 / 10 / 20 / 10 | 2 / 2 / 4 / 2 | 8 / 6 / 12 |
| 合计 | | **50 / 50 / 100 / 50** | **25 / 26 / 45 / 31** | **39 / 30 / 58** |

```bash
python3 -B benchmarks/mini200/panel.py check --amb "$AMB"
python3 -B benchmarks/mini200/panel.py check --amb "$AMB" --long-raw "$LONG_RAW"
```

第二条可选。`LONG_RAW` 指向 [LongMemEval 清洗版](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/tree/98d7416c24c778c2fee6e6f3006e7a073259d48f) 的 `longmemeval_s_cleaned.json`。完整检查按会话 ID 和整段角色与文本序列重建 409 对候选冲突，核对映射与 SHA。版本不符要保留错误，换回锁定数据。命令不下载缺失文件。

只在隔离的评测端运行导出。`ids train` 每行仅含 `suite,key,qid`。用 `suite,qid` 从对应 AMB 数据取题，用 `key` 连接实验账本。请将文件写入私有目录，禁止将题单、原题号、历史标签或参考答案传给被测程序或 Main。

```bash
umask 077
RUN_DIR=$(mktemp -d)
python3 -B benchmarks/mini200/panel.py ids train > "$RUN_DIR/train.jsonl"
wc -l "$RUN_DIR/train.jsonl"
```

`val`、`test` 采用同一命令的对应分区。`fresh` 需要额外提供 `--amb "$AMB"`。这仅是数据准备入口。训练期间不要把含评测金标、旧答案、历史得分和验收题面的仓库挂进优化器或 Main 的工作区。优化器只拿到允许的训练材料和约定的汇总。哈希可重算，不提供访问控制。

## Test100 历史分项

每列 20 题。BEAM 使用原始部分分。保留 W2 的一道无效题，按 0 计入 BEAM 和总分。不同方法的输入量与评测适配有差异，不能用下表代替新协议的同预算主动对照。

| 方法 | Long | LoCoMo | PersonaMem | BEAM | LifeBench | Index |
|---|---:|---:|---:|---:|---:|---:|
| No Memory | 0.000 | 5.000 | 30.000 | 10.000 | 0.000 | 9.000 |
| RAW-RAG | 85.000 | 65.000 | 40.000 | 53.167 | 55.000 | 59.633 |
| Mem0 OSS | 90.000 | 80.000 | 50.000 | 75.625 | 45.000 | 68.125 |
| Hindsight 原生 | 65.000 | 35.000 | 40.000 | 49.375 | 55.000 | 48.875 |
| Hindsight 回放 | 100.000 | 75.000 | 45.000 | 57.667 | 65.000 | 68.533 |
| W2 | 100.000 | 75.000 | 70.000 | 71.417 | 85.000 | 80.283 |
| AM8 | 90.000 | 70.000 | 60.000 | 78.375 | 75.000 | 74.675 |
| Spec | 95.000 | 75.000 | 60.000 | 82.750 | 75.000 | 77.550 |

## 选择方法和暴露范围

1. [pool.json](pool.json) 是冻结的候选资格。按五个 AMB 文件的原顺序，`D` 表示开发可用，`E` 表示既有核心题的验收候选，`F` 表示新题候选，`-` 为排除。候选资格来自既有开发与验收分工、旧问答清单、已知试题暴露、PersonaMem 截止位置及会话冲突。既往 Hard10 的已标记题只能进训练。Fresh 排除已登记的历史问答题根、同文与已知目标泄漏。公开复跑从该资格表起步。私有旧任务日志不发布，外部无法独立重建项目的全部接触史。
2. 在原核心 700 题上，筛选损失为 `1 − mean(Workspace, Dense15, F8)`，用 [0,1] 的原始分，BEAM 允许部分分。三个筛选器均无无效记录，八个参照方法不参与这个排序。开发池的早期来源可能已有其他方法的选题偏好。题单先锁定再查参照成绩，禁止据结果换题。
3. 先为各分区划不同用户，按题型和历史分配名额。每套训练、验证、测试优先挑 8、6、12 道有失分的题，再按覆盖补齐，BEAM 优先覆盖十个能力。Long 为避免共享完整会话，先保留 Fresh，随后用 96 种确定性次序联合分配。长历史受约束，实际偏难名额为 7、6、10。并列使用固定种子 `KoKoRo/mini200-hard/v1/20261231` 和 SHA-256。完整优先级在 [panel.py](panel.py)。
4. `panel.csv` 每行是分区、套件、题目摘要、用户历史摘要、题型和入选方式。`hard` 表示优先选入且有筛选损失，`coverage` 也可能很难。200 题中有 150 题至少一个筛选器失分，102 题平均失分不低于一半，48 题三者都为零。三个分区的筛选器全错题为 15、11、22。`replay` 是 PersonaMem 的内部套件名，历史方法 `upstream` 才是 Hindsight 回放。
5. 250 个规范化检索问句与题根均未重复。跨分区用户分离，Long 也无完整共享会话。分区内部仍有 4 / 4 / 10 / 2 对 Long 问题共享会话，按[连通分组](long-groups.json)合并后分别有 6 / 6 / 10 / 8 簇。该题单的 Long 没有 `_abs` 题，拒答结论要在其他套件和后续回归核实。
6. **Test100 是本次迭代留出，旧实验已经答过。Fresh50 是问句迁移检查。** Fresh 在现有对照中无成绩，40 道非 Long 问题对应的用户曾在原核心集出现。Fresh 的 10 道 Long 里有 9 道做过纯检索校准。不要声称从未接触语料、独立随机样本或全新用户泛化。

## 新实验的计分接口

[score.py](score.py) 接受已判分的 CSV，每题一行。字段顺序固定，以下是表头。实际记录以完整精度写入，保留原始请求、模型回执和逐条 Rubric 作为私有旁证。

```csv
key,score,invalid,agent_tokens,judge_tokens,memory_tokens,skill_tokens,tool_calls,model_calls,elapsed_ms
```

- `score` 为 0 或 1，唯有 BEAM 可填题内 Rubric 平均值。`invalid` 为 1 时必须计零，有效答错记 `0,0`。禁止缺题、跨分区或重复题。
- `agent_tokens` 是整次在线作答模型用量，含辅助模型、缓存输入和最终输出。`judge_tokens` 含匹配缓存的逻辑判分用量，选择题填 0。记忆回包不再加进 QA 总量。`skill_tokens` 为该题实际挂载的完整 Skill 长度。
- `tool_calls` 包括搜索、展开、空查与拒绝。`model_calls` 为在线生成式模型请求次数，不含 Judge。`elapsed_ms` 为交付问题到终答的毫秒数。所有计数为非负整数。发生无效请求时原样保留可核算用量，缺失量单列下界，不能据下界宣称成本达标。
- 默认核验 M20 的 20 次、4,096 回包和 512 Skill 上限。宿主必须在发送前控制预算。实际超限的运行不能归入 M20。`--track Open` 只用于另列的开放预算实验。传入两个 CSV 前要自行校验模型、协议摘要、题单、预算与计量环境一致。

准备好实际账本后，从仓库根目录运行。示例文件名由接手者写入对应实验目录。

```bash
python3 -B benchmarks/mini200/score.py train "$RUN_DIR/candidate.csv"
python3 -B benchmarks/mini200/score.py train "$RUN_DIR/candidate.csv" --against "$RUN_DIR/reference.csv"
```

输出仅含汇总。按题计算差值，BEAM 的部分分也参与胜平负。每套独立地按历史有放回配对抽样，保留所抽历史下所有题，先求套件均分，再五套等权。固定随机种子 `20261231`，重复 10,000 次，取第 250 和 9,750 个顺序统计量。`shared_session_sensitivity` 额外合并 Long 共享会话后重算。小样本的区间只描述这批题的敏感性。
