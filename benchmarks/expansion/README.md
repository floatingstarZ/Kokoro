# Mini900 · 本地扩展验证

[主榜与抽样](http://127.0.0.1:8792/leaderboard/?view=main#sample900) · [抽样方案](MINI900.md) · [冻结清单](mini900.lock.json)

本目录分成两个写入适配器和两个基准。各子目录中的 sources.lock.json 记录上游来源。原始请求、上下文、标签、第三方源码与数据集留在 .kokoro/benchmarks/expansion。下列命令从项目根目录执行。只做离线检查，不调模型，不写线上状态。

| 模块 | 已验证边界 | 还需实测 |
|---|---|---|
| [EverMemOS](evermemos/) | 旧版 evaluation 的输入、时间、分组与原生返回校验 | 真实提取、聚类、检索与 Codex 作答 |
| [Memora](memora/) | 会话切分、批次行为与检索返回格式 | 策略、嵌入、服务环境、历史写入和作答 |
| [MEME](meme/) | 版本、前后快照、六项题型与前测门槛 | 校准裁判并保留原始判分 |
| [MemoryAgentBench](mab/) | 指定版 14 来源、增量事件、各来源判分接口 | 汇总前核验分类、推荐、摘要及多跳证据 |

## 本机检查

```sh
./benchmarks/mini900
.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/expansion/check_inputs.py
python3 -B benchmarks/expansion/evermemos/offline.py
python3 -B benchmarks/expansion/evermemos/test_offline.py
python3 -B benchmarks/expansion/memora/selftest.py --upstream
python3 -B -m unittest benchmarks.expansion.meme.test_meme
PYTHONPATH=.kokoro/benchmarks/expansion/mab/deps python3.13 -B -m unittest benchmarks.expansion.mab.test_mab
```

跨方法核查对 140 份 LongMemEval-S 历史逐条比较，涉及 69,331 条发言。Memora 原样按首块返回时，8 份历史合计减少 255 条。遍历所有分块与 EverMemOS 的输入适配器都保留 69,331 条。此检查止于传入写入器的消息序列。它无法说明下游实际保存多少，能否召回或答对。正式运行需为首块行为和全块修订分别登记，避免误归因。

## 复算与发布

`benchmarks/reader_cases.py` 用于核对现有方法案例。Mini900 核对的是试卷与本地词面查找通路，两者均不触发新模型调用。复用核心五项成绩时保留原方法、版本与归档边界。新增方法先锁定原作配置与差异，再以冻结的同题输入和统一 Reader 测试。扩展列须单独记录样本摘要、读写隔离、用量、失败、判分与人工复查。未完成的列保留空值。
