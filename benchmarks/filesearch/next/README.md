# KoKoRo 文件记忆研究 · 第二轮

[结果与判断](REPORT.md) · [本机交互表](http://127.0.0.1:8792/leaderboard/?view=file-search&study=v2) · [v038 快照](http://127.0.0.1:8792/leaderboard/releases/v038/index.html?view=file-search&study=v2) · [研究依据](RESEARCH.md) · [公开成绩的口径](EXTERNAL.md) · [第一轮](../REPORT.md)

目标是在相同输出规则下，让 Agent 用尽量少的搜索和原文找到足够证据。每次只开放到问题时点为止的档案。索引保存定位信息，回答前回读文件，原话和模型解释分开。先测固定程序，再单独打开主动动作。正确率、原文送达率、查询耗时和新增调用各有独立账本。

## 按问题读代码

| 问题 | 设计与入口 |
|---|---|
| 题从哪里来，怎样防止训练和验收复用 | [取样计划](PLAN.md)、[reserve.py](reserve.py)、[MAB](reserve_mab.py)、[前缀校验](boundaries.py)、[另取 Z](ZPLAN.md) |
| 同一段原文换个读法有没有用 | [BRIEF.md](BRIEF.md)、[brief.py](brief.py)、[阶段选择](STAGE1.md) |
| 在相同的原文预算内查邻段 | [BUNDLES.md](BUNDLES.md)、[rerank.py](rerank.py)、[打包](bundles.py) |
| 谁发起补查，能看到什么 | [CATALOGUE.md](CATALOGUE.md)、[catalogue.py](catalogue.py)、[未读原文](RESIDUAL.md)、[显式打开](residual.py) |
| 从历史轨迹学习搜索条件 | [规则提案](AUTO.md)、[选择](evolve.py)、[运行期](compiled.py)、[按题约束](ACTION.md)、[重跑账本](verified_rules.py) |
| 先作答再决定是否补查 | [受控回放](DEFERRAL.md)、[触发器](defer_rule.py)、[成本与随机对照](deferral.py)、[两道实证](case_development.py) |
| 主动查找如何与当前轨迹共享原话 | [同问复用](SESSION.md)、[受限动作](address_session.py)、[重建检索与回答两次传输](session_probe.py) |
| 选择是否只靠文件形态 | [ROUTING.md](ROUTING.md)、[拆行反事实](routing.py)、[相同指令与正文检查](attribution.py) |
| 能否从原文标注学习排序 | [NAVIGATION.md](NAVIGATION.md)、[特征](navrank.py)、[最小二乘拟合](navfit.py)、[交叉评估](navigation.py)、[独立复算](navcheck.py) |
| 额外计算用在哪里，多少问回本 | [省一次检索](TIMING.md)、[复用日期统计](REUSE.md)、[倒排文件与回本](POSTINGS.md) |
| 选拔失败时如何保留完整反例 | [K100 规则](CHOICE.md)、[Y528 主比较](FINAL2.md)、[选择核查](finaldesign.py) |
| 相同 Reader 比较什么 | [时点风险](CUTOFF.md)、[Z200 比较](ZFINAL.md)、[上下文投影](zproject.py)、[实际请求](paircheck.py)、[独立验算](zaudit.py) |
| 模型到底看到了什么 | [原文核查](SUPPORT.md)、[按行重建](source2.py)、[标注与作答分开](examples2.py) |
| 模型能否只看差异就决定读多宽 | [开发试验](WINDOW.md)、[动作冻结与执行](window_study.py)、[复算](window_check.py)、[标签覆盖](window_inspect.py) |
| 追搜时能否省一次初检 | [双窗口复用](REUSE_ASK.md)、[一次请求](one_request.py)、[两轮计时与等价校验](one_request_check.py) |
| 结果对选择、缺标和证据长度是否敏感 | [多重比较](SENSITIVITY.md)、[整份历史置换](family_swap.py)、[缺标核对](PARTIAL_Y.md)、[逐行检查](partial_y.py)、[同 Reader 长度分组](zlength.py) |
| 还剩多少独立材料，下轮先验证什么 | [研究建议](FOLLOWUP.md)、[只统计余量](reserve_counts.py) |
| 账本与展示怎样复核 | [机制核验](verify2.py)、[独立成本脚本](audit_costs.py)、[汇总](rollup.py)、[表格复算](check_book.py)、[报告与四份导出](report_check.py)、[浏览器测试](ui2.py)、[本机封存](seal2.py) |

## 一次离线复核

在独立研究工作树运行。实验依赖本机隔离环境、第一轮索引与归档、原始公开语料、固定版 AMB、原始请求帧和冻结标签。源码提交不含这些数据。未持有材料时不能根据表格反向补出请求。

```sh
cd benchmarks/filesearch/next
./xn review2.py sealed
./xn review2.py all
```

- `sealed` 按本机清单逐文件验大小、摘要、快照、冻结样本、账本和报告。新增或修改受保护材料会停止。私有回执在根目录下 `.kokoro/shared/workspace/memory-research/fs900/v2/seals/`。以第一轮封存回执衔接旧输入。
- `unit` 运行单元、额度边界、前缀、开发规则与选择复核。`replay` 从原始帧逐组重新执行检索、打包、已存问答与判分，禁止提交缺失请求。`proof` 从已封存结果独立检查统计、来源、条件配对和导出。`all` 依次执行以上三步，有清单时验清单。耗时另用 `timing`，只复核输入与输出一致性，不能用新计时覆盖上次结果。
- 只读某一组可用 `./xn ledger2.py Y528`，以及 `./xn differences.py Y528`。网页当前版和归档分别用 `./xn ui2.py live` 与 `./xn ui2.py archive`。浏览器测试依赖研究工作树的本机静态预览服务。打开网址只读页面即可看表。
- 模型试验与验证严格分开。每个研究组需先冻结计划、样本、角色、实现、依赖和实际输入。正在进行的单组用 `flow.py run 组名 --part infer` 与 `--part judge` 分开进行。两者默认离线。Z 的入口为 `zflow.py run`，先封两边回答再核验实际请求，最后才判分。仅在新模型实验授权且额度经实时验证的情况下显式加 `--live`。已有完整收据不能再次在线运行。
- 当前并发上限为共享八路。只通过 [统一入口](protocol.py) 与[额度检查](../allowance.py)放行。Weekly 无法核实、余量不高于 20% 或存在停止通知时停止新增模型请求。21% 时逐次核验。额度停机退出状态为 10，不能据此推算余额。恢复前另查 `../run weekly.py`、停止原因与运行中作业。禁止自动恢复。源文件、输入和已发请求键未变时，只补尚未完成的工作。

## 存储与溯源

原始证据在 `.kokoro/benchmarks/fs-search/v2/`，下表为相对此目录的路径。原文、研究输出、执行快照及运行凭据不进入 Git。只有汇总导出放入本机网页。

| 位置 | 内容 |
|---|---|
| `panels/{k,y,z}/` | 问题与角色、可见前缀、独立答案区、题根与重合核验 |
| `index/` | 只读源文件、索引与行号映射，逐次校验原始内容 |
| `studies/组名/{source,lock.json,frozen.json,done.json}` | 源码、依赖、入组与全组完成凭证 |
| `studies/组名/arms/方法/` | 逐题 evidence、inference、first_time，整组 answers、scores、costs 和时间 |
| `rpc/{search,reader,judge}/calls/` 和 `raw/` | 按完整请求键保存每次尝试、原始请求响应、时间和用量。相同键共享一次实发 |
| `imports/` | 与首轮完全一致的请求引用及原归档摘要 |
| `proof/` | 双人复核、用量去重、上下文来源、消融、排序、独立统计及页面汇总 |
| `decisions/` | 开发小样 Window45 的冻结计划、38 次决策请求与原始响应、选择账本和逐题标签。独立于主批 RPC，实际合计时只加一次 |
| `proof/one-request/` | v038 之后的程序等价核验与两轮本地计时。复查只验证内容摘要，不替换首次耗时 |
| `logs/` | 仅运行进度，随复核追加，不作为判定成绩或校验的数据源 |

运行环境按每组 lock.json 的 runtime 核对。本次使用 arm64、Python 3.12.13、SQLite 3.50.4、NumPy 2.4.3、tiktoken 0.12.0。MAB 另用 Python 3.13.11。研究网页基于原榜单追加，首轮链接保持有效。方法封存不改变线上配置。


## 让 Agent 试用文件接口

`ArchiveSession` 是研究工具。应用先按身份和时间选好只读快照。Agent 只能提交下面三类动作。一个问题一个实例，换人、换前缀或者换轮次都要重新获得地址。额度限制只计原文与行标，不含工具外层元数据。调用方负责鉴权、回收旧实例和决定是否将结果交给模型。

```python
from address_session import ArchiveSession

with ArchiveSession(authorized_snapshot, limit=4, tokens=4096) as session:
    result = session.dispatch({"operation":"search", "text":"car maintenance mobile payment transaction", "limit":6})
    if result["addresses"]:
        first = next(iter(result["addresses"].values()))
        nearby = session.dispatch({"operation":"open", "address":first, "radius":1})
    session.dispatch({"operation":"stop"})
```

这段代码演示动作边界。实际开发题的主动检索词来自原始 Codex 搜索调用。使用新接口复核时用程序重放原词，未新增模型调用。例子可直接跑 `./xn -m unittest test_session`。搜索和判断始终由调用的 Agent 决定。
