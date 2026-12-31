# 五组 Hindsight 上游存档核对

**证据等级为存档逐题复算。** 固定 [Agent Memory Benchmark 提交 9905feb48f7f0a820629ac06a88b75ecfef77b7f](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f)，按题 ID 核对原始压缩包与 [汇总清单](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/results-manifest.json)。没有重新摄入、检索、生成或裁判。下表两列都来自上游，最后一列只取本地面板冻结的同一批题 ID，便于分辨抽题与换读者的影响。Clean Codex 回放使用独立预算、回答和评分流程，不能将差值直接归因于记忆能力。

五组均记录 `memory_provider=hindsight`、`oracle=false`、`answer_llm=gemini:gemini-3.1-pro-preview` 和 `judge_llm=gemini:gemini-2.5-flash-lite`。PersonaMem 实际走字母匹配。BEAM 模式名为 `single-query`，其余四组为 `rag`。原始文件列是仓库内相对路径，点击可定位固定版本。均值指上游存档的每题 context tokens / 检索毫秒，不计入本地成本。

| 面板 | 全量上游 | 上游均值 | 同题上游子集 | 原始文件 |
|---|---:|---:|---:|---|
| LongMemEval-S | 473 / 500 · 94.60% | 43,624.5 / 674.9 | 10 / 12 · 83.33% | [outputs/longmemeval/hindsight/rag/s.json.gz](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs/longmemeval/hindsight/rag/s.json.gz) |
| LoCoMo 10 | 1,417 / 1,540 · 92.01% | 36,235.4 / 964.1 | 9 / 12 · 75.00% | [outputs/locomo/locomo-hindsight/rag/locomo10.json.gz](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs/locomo/locomo-hindsight/rag/locomo10.json.gz) |
| PersonaMem 32K | 510 / 589 · 86.59% | 15,811.6 / 674.9 | 19 / 20 · 95.00% | [outputs/personamem/hindsight/rag/32k.json.gz](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs/personamem/hindsight/rag/32k.json.gz) |
| BEAM 100K | 293.46309634 / 400 · 73.37% | 17,654.6 / 6,379.4 | 7.275 / 12 · 60.63% | [outputs/beam/hindsight/single-query/100k.json.gz](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs/beam/hindsight/single-query/100k.json.gz) |
| LifeBench EN | 1,433 / 2,003 · 71.54% | 34,324.2 / 705.2 | 8 / 12 · 66.67% | [outputs/lifebench/hindsight/rag/en.json.gz](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs/lifebench/hindsight/rag/en.json.gz) |

## 判分与对齐边界

- [LongMemEval-S](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/longmemeval.py#L170-L255) 按题型使用相应语义裁判。原始上下文可能含 `_answer_` 或 `_abs` 的块 ID，本地 [盲化脚本](matrix_chat.py) 剥离该标记，表中引用上游原判。
- [LoCoMo](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/locomo.py#L51) 排除第 5 类对抗题。[裁判提示](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/locomo.py#L172-L193) 允许宽松同主题、同日期或时间段的回答。
- [PersonaMem 32K](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/runner.py#L27-L36) 对首字母归一化匹配。复算 589 题全与原判一致。[目标选项文本检查](codex_amb.py) 检出 17 题存在重复目标文本，20 题小样本含 1 题。保留原标签和原分母。
- [BEAM 100K](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/runner.py#L449-L456) 使用逐题连续 score 的算术均值。逐行验证 `correct == (score >= 0.5)`，得到的 326 / 400 是另一个统计量。[当前评分代码](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/beam.py#L742-L786) 按每项 0、0.5、1 取均值，但全量 12 道 event_ordering 的存档分数不可能按此生成。例如 `6_event_ordering_0` 有 6 项却得 0.67320508，乘以 12 不为整数。原始逐项判断和评分时的精确版本不可据此恢复。本地仍按固定提交的现有代码解释要求，避免宣称还原上游裁判。
- [LifeBench EN](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/lifebench.py#L215-L232) 使用宽松二值语义裁判，允许等价日期及无法回答。字母单选精确匹配属于本地收紧。BEAM 和 LifeBench 的摄入计数可能受续跑影响，详见 [长历史说明](MATRIX_LONG.md)。存档没有完整的上游索引快照及全部部署参数，不能从均值反推出统一的上下文上限或全流程成本。

## 本机只读复核

项目根目录执行下列命令。依赖已固定的 Git 缓存、[校验函数](codex_amb.py) 与五组本地盲题文件。先从固定提交校验 Git 对象，再按未舍入数值计算。百分数展示采用十进制四舍五入。

```sh
PYTHONPATH=benchmarks python3 -B - <<'PY'
import json, statistics, subprocess
from codex_amb import LAB, REVIEW, SHA, blob, index
manifest = index(json.loads(subprocess.check_output(
    ["git", "show", SHA + ":results-manifest.json"], cwd=REVIEW/"amb.git"
)), "path")
for suite, part in [
    ("long", "longmemeval/hindsight/rag/s"),
    ("locomo", "locomo/locomo-hindsight/rag/locomo10"),
    ("replay", "personamem/hindsight/rag/32k"),
    ("beam", "beam/hindsight/single-query/100k"),
    ("life", "lifebench/hindsight/rag/en"),
]:
    path = f"outputs/{part}.json"
    cache = {"long":"hindsight.gz", "locomo":"locomo-hindsight.gz"}.get(suite)
    data, ref = blob(path + ".gz", cache)
    root = LAB / ("codex-lab" if suite == "replay" else "matrix")
    panel = json.loads((root/suite/"blind.json").read_bytes())
    rows = index(data["results"], "query_id")
    assert len(rows) == data["total_queries"] == manifest[path]["total_queries"]
    assert sum(r["correct"] for r in rows.values()) == data["correct"] == manifest[path]["correct"]
    assert all(r["context"].strip() for r in rows.values())
    assert data["oracle"] is False and data["memory_provider"] == "hindsight"
    assert data["answer_llm"] == "gemini:gemini-3.1-pro-preview"
    assert data["judge_llm"] == "gemini:gemini-2.5-flash-lite"
    assert data["mode"] == part.split("/")[2]
    for field in ("context_tokens", "retrieve_time_ms"):
        assert round(statistics.mean(r[field] for r in rows.values()), 1) == data["avg_"+field]
    if suite == "beam":
        assert all(r["correct"] == (r["score"] >= .5) for r in rows.values())
        grid = {k:2 * len(r["meta"]["rubric"]) * r["score"] for k,r in rows.items()}
        off = [k for k,v in grid.items() if abs(v-round(v)) > 1e-6]
        assert len(off) == 12 and all("event_ordering" in k for k in off)
    if suite == "replay":
        assert all(r["correct"] == (r["answer"].strip().lower().strip("(). ")[:1]
                                   == r["gold_answers"][-1]) for r in rows.values())
    score = {k:r["score" if suite == "beam" else "correct"] for k,r in rows.items()}
    assert abs(sum(score.values())/len(rows) - data["accuracy"]) < 1e-12
    assert manifest[path]["accuracy"] == data["accuracy"]
    assert len(panel) == (20 if suite == "replay" else 12)
    print(suite, sum(score.values()), len(rows), sum(score[k] for k in panel), len(panel), ref["sha256"])
PY
```
