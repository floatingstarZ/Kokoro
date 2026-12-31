# 实验 003 · Luna 如何把证据交给 Main

同一道题，先固定历史答案检查判分，再固定读题模型与可见长度检查输入。另有一组把选证据的模型调用也对齐。所有缓存和原始语料都留在本机。

[结果与逐题账本](../../docs/v0.18.0/benchmark.md) · [交互报告](../../docs/v0.18.0/memory-workspace.html) · [产品协议与回退](../../docs/v0.18.0/README.md) · [来源、版本和授权](docs/sources.md)

## 准备依赖

离线重算分数只需 Python 3.11+ 与配套结果目录。重做检索或为运行版启用语义复核时，在实际使用的 Python 环境中安装下列依赖。以下命令从仓库根执行。本机试验使用 Python 3.12、Codex CLI 0.180.0 与 gpt-6-luna 的 low 档。

```sh
./nightly/setup.sh
export PYTHON="$PWD/nightly/.venv/bin/python"
"$PYTHON" -m pip install 'membukkit==0.1.1' 'onnxruntime==1.32.0' 'tokenizers==0.22.2' \
  'sentence-transformers==5.7.0' 'transformers==4.57.6'
```

源码安装已包含 `agentrecall-db==0.2.0`。wheel 也可通过 `memory-semantic` 可选依赖安装语义功能。默认程序只用关键词，语义模型文件不会在用户输入时自动联网下载。若只评测，可另建虚拟环境，使用相同依赖。

```sh
REV=ea104dacec62c0de699686887e3f920caeb4f3e3
export LUNA_BGE="$HOME/.cache/luna-bge/$REV"
mkdir -p "$LUNA_BGE"
BASE="https://huggingface.co/Xenova/bge-small-en-v1.5/resolve/$REV"
curl -fL "$BASE/onnx/model_quantized.onnx" -o "$LUNA_BGE/model_quantized.onnx"
curl -fL "$BASE/tokenizer.json" -o "$LUNA_BGE/tokenizer.json"
```

权重与 tokenizer 的 SHA-256 固定在 [semantic.py](../../src/kokoro/memory/semantic.py)。自定义目录时在启动 Web 前设置 `LUNA_BGE`。部署目录与实验结果目录分开使用。

## 在本机重放

取回[公开输入](docs/sources.md)，放在项目外部。实验只使用固定的 [34 个问题编号](panel.json)。输入会先做文件摘要核验。任何一步缺少缓存、ID 重复、旧输入不一致、候选越界或判分异常都应停止。缺失结果不会自动按零分补齐。

```sh
LAB="$PWD/experiments/003_luna_memory"
S="$HOME/kokoro-benchmark/longmemeval_s_cleaned.json"
AUDIT="$HOME/kokoro-benchmark/predictions_and_judgments.sanitized.jsonl"
OUT="$HOME/kokoro-benchmark/results"
# 仅用已保存的结果和模型回执复算，不读取原始问题
python3 -B "$LAB/summarize.py" "$OUT" --verify-cache
# 有原始语料时还可重建输入、比对哈希和重播每条流水线
sh "$LAB/scripts/replay.sh" "$S" "$AUDIT" "$OUT"
# 查看一道公开题的原包、原答、复核选择和证据位置
PYTHONPATH=src "$PYTHON" -B "$LAB/inspect_case.py" "$S" "$OUT" eeda8a6d --public "$AUDIT"
```

`inspect_case.py` 支持 `--repeat 2` 与 `--repeat 3`。用 `--positions` 代替题号（去掉 `--public` 选项）可重建首轮 `spans.json`。位置是从 0 开始的会话序号和消息序号。`marked` 取数据集的逐条标签，`intact` 只认整段话轮作为连续子串出现在包中。即使缺了几字也会记作不完整，不能据此断言关键信息缺失。完整重放在全部答题结束后执行这个步骤，随后核对入选来源数、完整显示数、整题覆盖以及哪些会话缺少逐条标注。

## 从头运行

仅以下命令调用模型。使用已登录的 Codex CLI 和新目录。它会对公开问题、候选与已公开回答发出数百次模型请求，涉及用量和等待时间。保留原目录用于对照。重新调用不保证得到相同答案。

```sh
FRESH=$(mktemp -d)
sh "$LAB/scripts/replay.sh" "$S" "$AUDIT" "$FRESH" --live "$LUNA_BGE"
```

1. [audit.py](audit.py) 读取旧数值答案与 LongMemOS 的公开预测。盲提取看问题和答案文本。字面整数、空答由代码处理，自然语言才请求模型。最后按 ID 合并标准答案，执行同一个整数精确匹配。判断依据与分数来源分开。
2. [legacy.py](legacy.py) 从公开会话重建 v0.6 的检索与摘录。混合与原话两包共享同一批会话及其顺序。用 [historical.json](historical.json) 中的 68 枚历史输入摘要校验。夹具只有公开题号、历史槽所属会话序号、整数或空值、旧分与摘要。
3. [study.py](study.py) 重建用户话轮的两个候选索引，执行单路、融合、分组与 Luna 选择。首轮重跑两个旧组。第二、三轮复用冻结的检索排序，重跑原话组和三路选择器及答题器。读题请求按题号与组名组合的摘要排序派发，不按得分重试。
4. [controls.py](controls.py) 单独评估双角色冷启动、同选择器预算的三路对比、使用标注的诊断。`cold.json` 分别测只见首包和只见复核后的一包。`delivery.json` 模拟两份先后到达。没变化时沿用首包，有变化时两包合计最多 3000 字符，单列诊断。带标签的组最后运行，模型回执单独存储在 `oracle/`。诊断脚本不会把标注交给前面几组。
5. [model.py](model.py) 将模型、推理档、完整输入字符串与输出 schema 组成缓存键。每个不同的读题包启动一个临时 Codex，不读取已有记忆或项目配置。禁用网络搜索、分身，拒收出现工具调用的输出。相同的输入在同轮复用同一份结果。单次上限 120 秒，进程或格式错误最多重试一次。**实际 `--live` 调用会使用模型网络服务。**
6. [summarize.py](summarize.py) 独立核对分数、ID、正文总长、会话覆盖、配对翻转，以及答题与盲提取回执。结果目录下的 `reader/`、`selection/`、`normalize/` 是本机回执，`rank/` 是冻结排序。要核对每份输入和选择器调用，需提供原始语料执行完整重放。摘要只能发现漂移，无法证明第三方历史运行过程。

## 正确性检查

```sh
PYTHONPATH=src "$PYTHON" -B -m unittest tests.test_luna_study tests.test_luna_workspace
"$PYTHON" -B -m scripts.verify --quick
```

检查与主仓库同一入口执行。合成单元用例检查盲提取、整数与空答、缓存损坏、ID 和标签隔离、同轮投递、跨本体隔离、候选评分和回退。完整流程另由 [原生验收](../../tests/network/luna_checks.py) 覆盖。

## 独立研究分支 · 2026-12-29

`experiment/memory-research` 从 v0.18.0 开发线的 `1a76cd9` 分出。在独立工作树根目录执行。首次使用先运行 `./nightly/setup.sh` 安装基础依赖。

```sh
./scripts/memory-lab test
./scripts/memory-lab start
./scripts/memory-lab check
./scripts/memory-lab status
```

研究版页面左上角显示“记忆研究”，仅监听本机 8786。启动器通过本工作树的 `nightly.sh web start --global` 直接加载当前 `src/`，跳过项目副本。工作树内使用独立的 `.kokoro/`、`nightly/.venv/` 和 `runs/memory-lab/home/`。始终由上述脚本管理研究实例，普通启动器使用不同的 HOME，无法可靠发现研究服务。这里隔离数据目录和启动环境，不提供操作系统级沙箱。保留本地运行数据，不提交到 Git。

修改 Python 后，等研究任务空闲，执行 `./scripts/memory-lab stop`，再执行 start 与 check。重复 start 会复用进程。check 核对当前服务路径、端口、已加载的后端文件及页面标识，另在本地用一条合成记录校验记忆模块的交付与来源。对延迟导入的模块仍须跑目标测试。若 8786 已被其他程序占用，应先查明占用情况。

默认不带入外部会话、登录凭据或个人记忆。离线单测和页面检查无需模型登录。使用真实模型需要在隔离环境另行配置。研究分支的改动只在此处验证，产品合入另行评审。

## 完整平行工作树 · 2026-12-29 更正

上节描述的是早期空白研究环境。现用[独立桌面端](../../macos/memory/README.md)和标准 KoKoRo 界面。研究用的空白 HOME 只用于测试。日常启动采用本机标准身份，独立的 Space、Codex 运行目录和 Memory 会话使用当前工作树下的数据。原版不依赖此分支。检查平行版时以工作目录、服务端口、源码路径和数据库隔离为准。
