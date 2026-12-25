# 如何复跑

在源码根目录使用现有 nightly 虚拟环境。要求 Python 3.11 以上、SQLite FTS5。原生回放另需本地 Codex 和仓库测试依赖。不要将实验适配器注册到日常会话。

```sh
lab=experiments/002_unified_memory
nightly/.venv/bin/python -B -m unittest discover -s "$lab/tests" -v
nightly/.venv/bin/python -B "$lab/scripts/native_check.py"
nightly/.venv/bin/python -B "$lab/scripts/bench.py"
nightly/.venv/bin/python -Bu -m scripts.verify --quick
```

native_check 以临时 HOME 和本机回环服务启动两个测试身份。只在测试进程将 long_memory.configure 替换为本实验的 configure。核验真实 Codex 加载的命令哈希，模拟服务按固定剧本发起 MCP 调用，重启 Space 并检查检索输出、终答、请求数。只运行脚本本身，勿直接传入内部子进程参数。

Linux 离线复现只复制所需源码，使用本机已有的 Python 镜像。编译仅发生在一次性容器中。

```sh
lab=experiments/002_unified_memory
COPYFILE_DISABLE=1 tar -cf - src/kokoro/{__init__,errors,models,gate}.py \
  src/kokoro/core/{__init__,long_memory}.py "$lab"/*.py "$lab"/scripts/*.py "$lab"/tests/*.py |
docker run -i --rm --pull=never --network none -w /work python:3.12-slim sh -ec '
  tar -xf -
  python -B -m unittest discover -s experiments/002_unified_memory/tests
  python -B experiments/002_unified_memory/scripts/bench.py
  python -m compileall -q /usr/local/lib/python3.12 /work
  python -B experiments/002_unified_memory/scripts/bench.py
'
```

## 追加 · 真实模型复测

下面的 --real 命令使用本机 Codex 登录，消耗模型额度。脚本在临时 CODEX_HOME 中引用已有登录，使用虚构资料，不载入日常历史。只在有授权且本机支持两种实验模型时执行。五题原生测试只允许实验 MCP 的 recall。输出目录每次新建，保留在仓库忽略的本地区域。

```sh
lab=experiments/002_unified_memory
py=nightly/.venv/bin/python
mkdir -p .kokoro/experiments
out=$(mktemp -d "$PWD/.kokoro/experiments/luna-XXXXXX")
"$py" -Bu "$lab/scripts/luna_trial.py" --real "$out/base"
"$py" -Bu "$lab/scripts/luna_trial.py" --real --feedback "$out/refined"
"$py" -Bu "$lab/scripts/rescue.py" --real "$out/refined/refined.json"
"$py" -Bu "$lab/scripts/native_paraphrase.py" --real "$out/plain"
"$py" -Bu "$lab/scripts/native_paraphrase.py" --real --aliases "$out/refined/aliases.json" "$out/enriched"
"$py" -B "$lab/scripts/paired.py" "$out/refined/aliases.json" "$out/plain" "$out/enriched"
```

最后一行离线重放两批查询。普通 unittest 也完全离线。每次输出、时延及命中可能不同。不要向以上脚本传入真实用户记录。批量对照用临时别名表合并候选，原生补测只修改实验副本内的私有 FTS 索引，避免将新内容发布到共享库。
