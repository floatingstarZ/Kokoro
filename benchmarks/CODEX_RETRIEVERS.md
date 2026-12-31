# Codex 问答的检索对照 · 2026-12-29

本页记录提交给同一个 Codex 读者的发言排序。所有检索在本地执行，仅读取公开盲输入，不读取答案、私人记忆或历史实验的判分。脚本不调用 Codex，不连接线上服务。检索阶段只产出原文位置，问答得分由下游单独统计。

## 两组独立开发题

| 面板 | 输入与范围 | 排名入口 | 本地输出目录 |
|---|---|---|---|
| pm14 | [PersonaMem-v2](QA.md) 固定开发面板，14 问、14 份历史、3,199 条发言 | [codex_retrievers.py](codex_retrievers.py) | `.kokoro/benchmarks/codex-lab/retrievers/` |
| replay | [AMB](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f) 的 PersonaMem 32K，20 问、20 份历史、3,431 条发言 | [codex_replay_search.py](codex_replay_search.py) | `.kokoro/benchmarks/codex-lab/replay/` |

- **pm14** 读取 `.kokoro/benchmarks/lab/qa/blind/panel.json`，按 [qa.py](qa.py) 的规范化 JSON 摘要 `e2045039…` 验收。选取含 `choices` 的全部 14 道题。仅用 `question` 检索，候选为同一历史中的 user 和 assistant 发言，只按 content 排序。读者收到原角色与正文。
- **replay** 读取 `replay/blind.json`，核验文件 SHA-256 `ab327476a839d578687b4fb9dbb79772a73eb41e2aa2e27e6f58f20d302b64e7`。每道题使用去选项后的 `query`，与原题开头核对。候选保留原始位置和所有上游角色前缀，包括 [SYSTEM]。历史以普通资料呈现。检索不使用上游 Hindsight 返回的 `context`。不同面板的历史构成和问题不同，不合并分数。
- 两组均逐题独立建索引。返回最多五个从 0 开始、唯一、未越界的发言下标。记录格式为 `{题号: [下标, ...]}`。不向检索器提供选项和答案。由 [codex_reader.py](codex_reader.py) 拼接原文及问题选项，实施 Token 上限和读者隔离。

## 方法与版本

1. **Workspace** 使用 [mini.workspace](mini.py) 调用 [retrieval.lexical](../src/kokoro/memory/retrieval.py)。AgentRecall 仅启用词法检索，每题使用内存索引，关闭嵌入、时效和重要性加权。未运行 Luna、自动写入和语义记忆服务。
2. **BM25** 复用 [reproduce.bm25](reproduce.py)。BM25Okapi 将查询和文本按普通空格切分，沿用已有的大小写、标点和同分排序规则。
3. **Hindsight 两路 RRF 组件** 仅在 pm14 上执行。[lab_methods.py](lab_methods.py) 使用量化 [MiniLM](https://huggingface.co/Xenova/all-MiniLM-L6-v2/tree/751bff37182d3f1213fa05d7196b954e230abad9)，最多取前 256 个模型 Token，均值池化并归一化。取余弦与 BM25 各前十，使用固定源码的 [reciprocal_rank_fusion](https://github.com/vectorize-io/hindsight/blob/f96517530ee95852d5a47dcee320c6f61d1c493a/hindsight-api-slim/hindsight_api/engine/search/fusion.py#L49-L134) 合并。只验证该排序组件，未执行 Hindsight 原生的事实抽取、图和时序召回、神经重排、Reflect。原生服务和已有 AMB 上下文回放应另列。

首跑使用 CPython 3.12.13、agentrecall-db 0.2.0、rank-bm25 0.2.2、NumPy 1.26.4。两路融合另用 scikit-learn 1.8.0、tokenizers 0.22.2 和 ONNX Runtime 1.32.0 CPU。依赖见 [lab-requirements.txt](lab-requirements.txt)，上游代码与模型摘要见 [extensions.lock.json](extensions.lock.json)。

## 从空目录准备与运行

在仓库根目录执行。已存在相同盲输入和依赖环境时跳过准备，不重新生成数据。数据准备者与检索执行者分开。

```sh
P=.kokoro/benchmarks/lab/bench/bin/python
test -x "$P" || uv venv --python 3.12.13 .kokoro/benchmarks/lab/bench
uv pip install --python "$P" -r benchmarks/lab-requirements.txt

# 仅缺少 pm14 公开数据或组件时下载，由准备进程生成 QA 盲输入
"$P" -B benchmarks/lab_sources.py --fetch BEAM MemoryAgentBench PersonaMem-v2 mini-lm RAW-RAG hindsight
"$P" -B benchmarks/qa.py

# replay 需先准备固定 AMB 版本的 Git 对象，已有版本则跳过 fetch
G=.kokoro/benchmarks/hindsight-review/amb.git
if [ ! -d "$G" ]; then
  git init --bare "$G"
  git --git-dir="$G" remote add origin https://github.com/hindsightai/agent-memory-benchmark.git
fi
S=9905feb48f7f0a820629ac06a88b75ecfef77b7f
git --git-dir="$G" cat-file -e "$S^{commit}" || git --git-dir="$G" fetch --depth=1 --filter=blob:none origin "$S"
"$P" -B benchmarks/codex_replay.py
```

在已有盲输入上空跑，仅读取并检查资产和两套面板，不产生排名或调用模型。

```sh
P=.kokoro/benchmarks/lab/bench/bin/python
"$P" -B benchmarks/lab_sources.py mini-lm RAW-RAG hindsight
"$P" -B - <<'PYTHON'
import sys
sys.path.insert(0, "benchmarks")
from lab_sources import offline
from codex_retrievers import panel
from codex_replay_search import load_panel
offline()
for cases in (panel(), load_panel()):
    print(len(cases), sum(len(docs) for _, docs in cases.values()))
PYTHON
```

以下仅执行离线检索。首次无缓存时生成排名和回执。再次执行时核验源码、运行配置和输出摘要，匹配则直接打印 `cached`。显式复跑会重新构建索引并逐题逐位比较，不覆盖原回执。

```sh
P=.kokoro/benchmarks/lab/bench/bin/python
"$P" -B benchmarks/codex_retrievers.py
"$P" -B benchmarks/codex_replay_search.py
"$P" -B benchmarks/codex_retrievers.py --repeat
"$P" -B benchmarks/codex_replay_search.py --repeat
```

pm14 可用 `--arm workspace --arm bm25` 单独生成两条词法基线。输出文件为 `workspace.json`、`bm25.json` 和适用的 `rrf.json`，各配套同名 `.receipt.json`。报告含版本、面板、源码、结果 SHA-256、完成时刻和逐题耗时。缺回执的孤立输出、版本不匹配、结果摘要变化和重跑不一致均拒绝。条件改变后使用新实验目录并重新冻结协议。

## 首跑与独立复跑

下表 Token 数按 tiktoken 0.14.0 的 o200k_base 对发言原文以两个换行连接后计数，不含问题、指令和生成内容。这五组所有题均返回五条，最大上下文 1,459 Token，均未触及读者的 4,096 Token 上限。

| 面板 | 方法 | 题数 | 首跑总秒 | 平均记忆 Token | 排名文件 SHA-256 前 12 位 |
|---|---|---:|---:|---:|---|
| pm14 | Workspace | 14 | 0.246 | 664.4 | 32e4ee073dca |
| pm14 | BM25 | 14 | 0.055 | 637.6 | 9a5875d94732 |
| pm14 | Hindsight 两路 RRF 组件 | 14 | 18.776 | 591.4 | 251bb3daafd6 |
| replay | Workspace | 20 | 0.422 | 808.7 | 9d25bf7f755f |
| replay | BM25 | 20 | 0.098 | 782.8 | ed2b3206d91f |

总秒包括每题建索引与查询，另含两路融合约 1.31 秒的模型和依赖初始化。输入读取和回执写盘、读者、网络、判分均在计时之外。仅反映本机这次批量开发运行，不能解释为线上单次查询时延。五组重算均与首跑排序完全一致。重复运行只核对检索可复现性，样本量不加倍。
