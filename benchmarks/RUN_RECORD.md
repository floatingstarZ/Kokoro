# 新实验的运行记录与去重

2026-12-29 · 适用于本地、已审阅、只读声明输入的 Python 单进程实验。旧脚本须先适配输入与输出约定。记录入口不改历史验收批次，也不自动把结果发布上榜。

## 可直接复跑的示例

从工作树根目录运行，Python 3.11+，macOS 或 Linux。示例只用标准库，三次调用依次展示首跑、复用和独立复跑。在输入文件已存在且内容相同的情况下直接沿用原文件。

```sh
P=.kokoro/benchmarks/lab/bench/bin/python
D=.kokoro/benchmarks/record-demo
"$P" -B - <<'PY'
from pathlib import Path
import json
d = Path(".kokoro/benchmarks/record-demo")
d.mkdir(parents=True, exist_ok=True)
cfg = {"dataset":"demo-v1","model":"none","budget":{"k":2},"seed":42,
       "inputs":[str(d/"values.json")],"dependencies":[],"outputs":["result.json"]}
script = """import json, os
from pathlib import Path
cfg = json.loads(os.environ["RUN_CONFIG"])
values = json.loads(Path(cfg["inputs"][0]).read_text())
Path("result.json").write_text(json.dumps(sorted(values)[:cfg["budget"]["k"]]))
"""
for name, text in [("values.json", "[9,3,4]"), ("cfg.json", json.dumps(cfg)), ("demo.py", script)]:
    file = d/name
    if file.exists():
        if file.read_text() != text:
            raise ValueError(file)
    else:
        file.write_text(text)
PY
"$P" -B benchmarks/run_record.py --config "$D/cfg.json" "$D/demo.py"
"$P" -B benchmarks/run_record.py --config "$D/cfg.json" "$D/demo.py"
"$P" -B benchmarks/run_record.py --config "$D/cfg.json" --repeat "$D/demo.py"
```

选项置于脚本之前，脚本之后的所有参数原样传给实验。默认超时 300 秒，可用 `--timeout 600` 更改。入口输出状态和批次路径。成功与有效命中都返回 0，失败返回非零。

## 记录契约

- 必填 `dataset`、`model`，建议写明确切版本，无模型填 `none`。非空 `budget` 对象写清取回条数、token、调用次数等。整数 `seed` 为实验种子。入口透传这些约定，实验脚本负责执行预算、设置随机源与判定数值合法性。
- `inputs` 至少列一个输入文件，`dependencies` 列全本地代码、模型权重及配置依赖，可为空。逐文件声明工作树相对路径，不接受目录、符号链接和父目录跳转。脚本及已声明文件按原相对路径复制至临时工作目录，使用 `json.loads(os.environ["RUN_CONFIG"])` 获取配置。结果直接写到工作目录下 `outputs` 指定的非空文件列表。其他中间产物在正常退出后清除。
- 键为规范化 JSON 的 SHA-256。包括运行器、脚本、输入和依赖的内容摘要、路径、参数、完整配置、超时、Python 可执行文件摘要与版本、平台、架构和已安装包版本。不会自动推断未声明依赖，硬件驱动与本地修改过的包应单列。每次批量调研前先锁定数据与代码，并写入引用定位和所用协议版本。
- `.kokoro/benchmarks/records/runs/<key>/<UTC批次>/` 中，`manifest.json` 记录键依据，`run.log` 合并标准输出与错误，`status.json` 记录开始结束、状态、退出码和摘要，`results/` 存放成功脚本声明的产物。结果草稿不应离开本机。参数和配置会以明文记录，禁止传入凭据和私人材料。
- 同键进程用文件锁串行。检查时从新到旧寻找状态完整、退出码为 0、清单一致且日志和全部声明输出摘要匹配的成功批次。遇到未完成、残缺、失败或被改动的批次会跳过，仍可命中更早的有效批次。若无有效批次则新建，绝不覆盖。强制 `--repeat` 仍按原键归档，保留每个独立批次。独立重跑是否产生相同结果须另做比较。
- 仅用于信任的本机实验。使用精简环境和 Python 审计钩子阻止一般网络请求、子进程和越界写入。原生扩展、未声明读取及恶意脚本不在隔离保证内。文件摘要用于发现内容漂移，不能证明外部来源真实性或评估正确性。

## 验收

```sh
.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/test_run_record.py
```

临时项目中的 15 次调用覆盖并发去重、强制重跑、损坏文件跳过、连续失败、缺失结果、越界写入、套接字创建拒绝、超时，以及参数、种子、依赖代码和数据改动。所有故意篡改都局限于临时项目。2026-12-29 首次验收通过。

## 既有实验的查找、重计与恢复

[实验证据目录](http://127.0.0.1:8792/leaderboard/?view=records) 和分数详情可查到清单 SHA-256。目录把一个有相同证据来源的结果组关联到原始批次和统计入口。清单包含对应方法与指标、聚合值、输入锁、当时可取得的配置、归档时的代码与逐文件摘要。相同内容只存一次。原始证据只留在本机 `.kokoro/benchmarks/records/evidence/`。只有目录、摘要和统计进入网页。v004 之前的历史按现存文件回填，归档时的代码不必然等于原实验运行代码。只有原批次明确记录的版本才可作原始环境证据。未保存的预测、耗时或成本不从汇总反推。

```sh
# 只查本机清单与归档完整性，不跑模型
python3 -B benchmarks/provenance.py
# 只对选中的清单还原证据文件，另建 review 目录，不覆盖实验
python3 -B benchmarks/provenance.py "$MANIFEST_SHA256" --extract
# V2 按当前榜单关联的 mc1 与 mc2 原始输出重计并核对旧锁
.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/rescore_v2.py
```

V2 示例读取 10 题的三种条件各两次，检查两批一致性后只计一次。父清单摘要写入配置和结果。无模型推理，已验证重复调用直接命中相同的成功批次。加 `--repeat` 只重做判分，不会生成新的模型预测。若模型、检索输入或提示改变，须单独开预测批次。只改评分逻辑时应另存新评分版本，不篡改历史锁。还原文件不含全量数据、环境或模型权重，相关资源按数据锁和对应实验文档准备。请妥善备份本机证据库，Git 中的表格快照不含原始证据。

## 版本验收

从工作树根目录运行 `python3 -B benchmarks/board_versions.py --save "本版变更"` 会先执行汇总重算检查、证据与登记校验和本地 Chrome 验收。任一步失败均不新增正式版本。入榜前先按各实验文档复核专项，使用专用 Python 运行 `benchmarks/leaderboard.py` 生成脱敏汇总及证据归档。若只查旧结果先用上方证据命令，无需生成新批次。旧版表格仍可从版本记录进入。时间、预算、泄漏风险与结论边界由 Memory 最后人工复查。
