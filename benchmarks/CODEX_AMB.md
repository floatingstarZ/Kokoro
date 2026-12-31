# Hindsight AMB 公开判分和盲回放核查

2026-12-29 北京时间，按 [Hindsight 榜单脚注](https://benchmarks.hindsight.ai/benchmarks) 固定 [AMB 9905feb](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f)。证据级别为逐题复算和源码核对。未重新生成上游答案或调用裁判模型，未重建 Hindsight 服务。原始分数只用于核对，不参加本机 Codex 统一排名。

## 公开问答结果

每组逐题核对 ID、题面和金标一致。答题模型均为 Gemini 3.1 Pro Preview。前两组由 Gemini 2.5 Flash-Lite 判分。原版 PersonaMem 的运行元数据虽然列出该模型，但 [runner 的 MCQ 分支](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/runner.py#L239-L243) 在记忆非空时执行[字母匹配](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/runner.py#L27-L36)。复核两配置全部 1,178 条选择题记录，均与该规则一致。

|基准|Hindsight|Hybrid Search|Hindsight 独对 / 独错|平均返回 token，前者 / 后者|平均检索毫秒，前者 / 后者|
|---|---:|---:|---:|---:|---:|
|[LongMemEval-S](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs/longmemeval)|473/500|370/500|107 / 4|43624.5 / 23221.7|674.9 / 1599.5|
|[LoCoMo](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs/locomo)|1417/1540|1218/1540|246 / 47|36235.4 / 22156.5|964.1 / 219.3|
|[PersonaMem 32K](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs/personamem)|510/589|497/589|32 / 19|15811.6 / 24169.0|674.9 / 362.2|

返回量按上游 [cl100k_base](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/utils.py) 的上下文统计，未控制为相同预算。时延来自上游，不等同于本机耗时。LoCoMo 排除了类别 5。

## SDE-Bench 编程任务

[九份 Codex 结果](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs/sdebench) 都使用 GPT-5.4-mini。三轮各含相同的 61 个任务。根据 solved 为真且 interventions 为零计首次修复成功，根据 solved 单独计允许反馈后最终解决。183 次尝试不能解释为 183 个独立任务。记忆后端标签按榜单脚注，文件本身未证明服务端模型的完整配置。

|条件|各轮首次成功|首次成功|最终解决|
|---|---:|---:|---:|
|Codex 无插件|5、3、4|12/183|182/183|
|Codex + Hindsight，Flash-Lite|42、38、35|115/183|183/183|
|Codex + Hindsight，Gemma 4|25、30、28|83/183|183/183|

[无插件组](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/sdebench/harness/run.py#L1052-L1067) 可查 Git 及按条件放置的历史对话，未提示历史位置。插件通过 [UserPromptSubmit](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/sdebench/harness/run.py#L394-L409) 注入。编程模式没有可直接比较的纯检索耗时与上下文统计，因此摘要相应字段为空。

## PersonaMem 32K 的版本和回放边界

[AMB 题库](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/data/personamem/32k) 基于 [PersonaMem](https://huggingface.co/datasets/bowen-upenn/PersonaMem)。本地 [PM14-v1](CODEX_PLAN.md) 基于 [PersonaMem-v2](https://huggingface.co/datasets/bowen-upenn/PersonaMem-v2/tree/ed956dea41521fc4499acbc63f966e0fd3c053ba)，两套结果分别报告。对上游检索问题去掉可选的 User 姓名前缀，忽略大小写并折叠空白后与 14 个本地问题比对，文本交集为零。这一检查不能排除语义相似。

原版 589 道题按 ID 与 Hindsight 输出一一对应。题面包含四选项，检索使用不含选项的 [retrieval_query](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/personamem.py#L225-L240)。195 份历史按 37 个用户键分组。每题 gold_ids 恰为该用户的全部历史会话。按数字序号还原会话，不向答题模型提供会话 ID 或金标。保留原始角色前缀，历史中的 SYSTEM 行只作为资料。选中 20 题的历史和返回文本均未发现任何选项全文直接出现。

[AMB20-v1](CODEX_REPLAY_PLAN.md) 先按指定哈希排序，每个用户键选首题，共 20 问。第 11 题有两个选项文字相同，标准答案只接受其中一个字母。按原题单计算，再剔除重复选项题做敏感性分析。原版全量 589 问中存在 17 问标准选项文字重复，去除后 Hindsight 为 498/572，Hybrid Search 为 487/572。

|上游原模型与原始记忆|选中 20 问|去掉歧义题|
|---|---:|---:|
|Gemini 3.1 Pro Preview + Hindsight|19/20|18/19|
|Gemini 3.1 Pro Preview + Hybrid Search|19/20|18/19|

这些结果来自公开文件。把 context 交给 Codex 是更换读者的回放，无法还原重新写库或重新检索的表现。截取前缀也不能代替用较低预算运行服务。

## 重算

在工作树根目录运行。已有本机 AMB 部分克隆时跳过首次准备。摘要核对本地 14 问还需要 [qa-v1 盲面板](QA.md)，仅导出 AMB20 时不依赖本地 14 问。初次读取缺少的公开 Git 对象需要联网，之后可以设置 GIT_NO_LAZY_FETCH=1 复查。未执行上游代码。

```sh
repo=.kokoro/benchmarks/hindsight-review/amb.git
sha=9905feb48f7f0a820629ac06a88b75ecfef77b7f
if [ ! -d "$repo" ]; then
  git init --bare "$repo"
  git --git-dir="$repo" remote add origin https://github.com/hindsightai/agent-memory-benchmark.git
  git --git-dir="$repo" fetch --depth=1 --filter=blob:none origin "$sha"
fi
python3 -B benchmarks/codex_amb.py
python3 -B benchmarks/codex_replay.py
```

在项目根目录复算以上同题 20 问与 19 问两列。盲面板排序和选择依据全部来自预先固定的 query_id 与 user_id。

```sh
PYTHONPATH=benchmarks python3 -B - <<'PY'
import re
from codex_amb import blob, index, normalized
from codex_replay import build

panel, _ = build()
clean = set()
for qid, q in panel.items():
    options = re.split(r"(?m)^\([abcd]\)\s*", q["question"][len(q["query"]) + 2:])[1:]
    if len(set(map(normalized, options))) == 4:
        clean.add(qid)
for provider in ("hindsight", "hybrid-search"):
    data, _ = blob(f"outputs/personamem/{provider}/rag/32k.json.gz")
    rows = index(data["results"], "query_id")
    for ids in (panel, clean):
        assert all(rows[i]["query"] == panel[i]["question"] for i in ids)
        print(provider, sum(rows[i]["correct"] for i in ids), "/", len(ids))
PY
```

摘要位于 `.kokoro/benchmarks/codex-lab/amb/summary.json`，包含 15 份结果和两份题库文件的 Git 对象 ID、路径、SHA-256。摘要 SHA-256 为 `641c5a4d2df6852ea8319f78e6bd61ed8e29450a532346367f6ab7c5661854d2`。盲面板 `replay/blind.json` 为 `ab327476a839d578687b4fb9dbb79772a73eb41e2aa2e27e6f58f20d302b64e7`，答案 `replay/key.json` 为 `515866485eca21766ccb3dfd17d97896d1a6e37ba6350fb4fa8fa9455e28009c`。只允许向模型提供每题指定字段，禁止挂载整个回放目录。
