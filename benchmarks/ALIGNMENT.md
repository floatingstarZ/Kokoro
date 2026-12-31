# AMB 校准 01 · 运行与复核

[五组结果](http://127.0.0.1:8792/leaderboard/?view=protocol#alignment) · [判分案例与版本核查](http://127.0.0.1:8792/Notes/Alignment.md) · [事前计划](ALIGNMENT_PLAN.md) · [上游文件](MATRIX_UPSTREAM.md)

直接使用 [AMB 9905feb](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f) 的 EvalRunner、RAGMode、五套 Dataset、GeminiJudge、BEAM 量规与选择题判分。仅接入本地 Codex LLM、冻结的公开样本、请求缓存和结果记录。适配层跳过未使用的第三方在线记忆库注册，按题号从上游已存结果构造输入，禁用文档摄入和按库调度。输出 schema 保留裁判给分和一句说明，读者只收最终答案。BEAM 内部异常默认给零，外层检测到任何此类异常都拒绝验收。Hindsight 未本地重建，原始提供方 JSON 缺失。此处的同题回放只用于对齐评测流程。

| 基准 | 题数 | A 原始 | J 同回答重判 | R Codex 重答 | J − A | R − J |
|---|---:|---:|---:|---:|---:|---:|
| LongMemEval-S | 12 | 83.33 | 91.67 | 83.33 | +8.33 | −8.33 |
| LoCoMo 10 | 12 | 75.00 | 75.00 | 66.67 | 0.00 | −8.33 |
| PersonaMem 32K | 20 | 95.00 | 95.00 | 65.00 | 0.00 | −30.00 |
| BEAM 100K | 12 | 60.63 | 70.83 | 41.25 | +10.21 | −29.58 |
| LifeBench EN | 12 | 66.67 | 75.00 | 83.33 | +8.33 | +8.33 |
| **五组等权** | **68** | **76.13** | **81.50** | **67.92** | **+5.38** | **−13.58** |

差值用未舍入的原分计算。15:56 完成。J 为原回答，R 为 gpt-6-luna high，语义题均由 gpt-6.1-sol high 评分，CLI 0.180.0。两阶段合计 68 次作答、132 次判分，首试全部有效。二元题符合率 94.44%，Wilson 95% 区间为 81.86% 至 98.46%。BEAM 平均绝对差 10.21 分，含版本变化。全程只用公开材料。

## 本地复核

在本机执行下列命令即可。使用本地已有缓存时不要加 --run。前两项按源码与每条请求验证，第三项比较历史源码，首次使用独立 history clone 时可能下载公开 Git 对象。最后一项使用人工构造的固定输入，验证空检索与逐项打分的行为。

```sh
P=.kokoro/benchmarks/alignment/env/bin/python
"$P" -B benchmarks/alignment_amb.py
"$P" -B benchmarks/verify_alignment.py
"$P" -B benchmarks/alignment_history.py
"$P" -B benchmarks/check_alignment.py
```

[独立复算](verify_alignment.py) 不调用评测运行器，使用锁定模板恢复请求，对照请求哈希和每次返回，独立计算逐题得分、五组均值、配对翻转、二元 κ、Wilson 区间和 BEAM 误差。仅 --write 将重算的汇总更新至 references.js。生成网页版本时自动检查与原证据一致。证据摘要包含运行清单、两阶段逐题文件哈希和各 CLI 请求尝试摘要。

## 仅在独立新环境重建

按 [MATRIX](MATRIX.md) 准备同一批 blind.json 及上游 Git 缓存。使用 Python 3.12、uv、CLI 0.180.0，保留原 Git 对象。各路径位于仓库根目录之下。只安装回放路径需要的依赖，版本从 AMB 的 uv.lock 提取。

```sh
set -eu
B=.kokoro/benchmarks/alignment
A=.kokoro/benchmarks/hindsight-review/amb.git
S=9905feb48f7f0a820629ac06a88b75ecfef77b7f
mkdir "$B"
git -C "$A" archive "$S" src/memory_bench uv.lock pyproject.toml | tar -xf - -C "$B"
uv venv --python 3.12 "$B/env"
P="$B/env/bin/python"
"$P" -c 'import sys,tomllib; print("\n".join(p["name"]+"=="+p["version"] for p in tomllib.load(open(sys.argv[1],"rb"))["package"] if p["name"]!="amb"))' "$B/uv.lock" > "$B/constraints.txt"
uv pip install --python "$P" -c "$B/constraints.txt" google-genai scipy rich python-dotenv tiktoken rank-bm25
uv pip freeze --python "$P" > "$B/installed.txt"
git init -q "$B/lineage"
git -C "$B/lineage" remote add origin https://github.com/hindsightai/agent-memory-benchmark
git -C "$B/lineage" fetch --filter=blob:none origin "$S"
```

首次新测使用 `"$P" -B benchmarks/alignment_amb.py --run`，这会消耗模型调用额度。请求按 prompt、CLI 配置、模型、结构、协议及绝对缓存路径标识。保留原目录可以断点恢复。换机或路径变化时保留旧证据，按独立运行管理。输出和耗时可能变化，不以复现旧分数为目标。

本地目录中 manifest.json 保存冻结时间、题号、压缩包与脚本指纹。reader 与 judge 保存请求及尝试，J 与 R 保存分组和逐题结果。原始材料、凭据和私聊均不进入榜单。复用缓存时也要核验来源，禁止用 v008 的分数补缺失值。

## Reader 02 · PersonaMem 12 题消融

[结果和逐题诊断](http://127.0.0.1:8792/Notes/Reader02.md) · [冻结计划](READER02_PLAN.md) · [网页](http://127.0.0.1:8792/leaderboard/?view=protocol#reader02)

2026-12-29 16:14:29 冻结。复用 R0 与 R1，新增 48 次单轮作答。上游 11/12。相同归档检索全文下 Codex 现版模板 8/12，历史模板 9/12。固定历史模板后，完整历史 10/12，无历史 5/12，人工精选原话 9/12。样本已经看过，单次差一题不作优劣判断。历史源码的 Gemini 调用没有显式温度，0 是后来锁定版的值。

用上述 P 环境执行 `"$P" -B benchmarks/reader02.py` 复用隔离缓存，`"$P" -B benchmarks/verify_reader02.py` 从公开归档核对同题输入、原始输出与 HTML 数据。只有 reader02.py 的 --run 会发起缺失调用。结果文件为 .kokoro/benchmarks/reader02/results.json。
