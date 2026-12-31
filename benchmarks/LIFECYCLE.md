# 生命周期专项 · mini-v1

2026-12-29。本地执行下列命令。依赖既有数据缓存和[锁定样本](mini-v1.lock.json)，不下载文件、不导入归档中的代码、不调用模型。若需补数据，先单独运行 `python3 -B benchmarks/check.py --fetch drift forget`。

```sh
P=.kokoro/benchmarks/lab/bench/bin/python
"$P" -B benchmarks/lifecycle.py
# 可选，传入当前规则下的独立预测
"$P" -B benchmarks/lifecycle.py --predictions "$PREDICTIONS_JSONL"
```

## [规则漂移](https://github.com/dududuck00/agent-memory-boundaries/tree/83afa5e7886d9cd9ff164e649201b2924e716763/benchmarks)

核对基础文件摘要，重建 RuleArena Tax 和 Airline-v2 两个 C 组，每组从 120 例中按 C1、C2、C3 各抽 3 例。重新计算样本摘要确认与原面板一致。只导出 18 个去标识的情境到 `.kokoro/benchmarks/lab/lifecycle/drift-inputs.json`。每项含路由用 domain、匹配用 token 和可供模型读取的 instance。只传 instance 给模型。原任务编号、分层、分类、消融条件、金标及反事实均在评分侧。旅客和行李的局部关联标识保留。

**结构检查发现**　两个域分别只有 C1 的 3 个情境新旧总额不同，C2 和 C3 的 6 个情境保持相同。若直接复制旧总额，仍能对 12/18。这是使用评分侧旧标签做的单元测试，不能列为模型基线。C1 应看沿用旧值，C2、C3 分别看错误改动，不能从总额相同推断中间步骤相同。

可选的本地评分器仅比较 TY1 的 total_tax_owed 和 R1 的 gold 总额。预测文件每行一个 JSON 对象，只含 token 和 total，total 为数字或失败占位 null。每个 token 恰好一次。拒绝漏题、重复、未知标识和非有限数。分域分层计题数、十进制精确相等、仅符合旧值和失败数。缺少上游完整求解环境、规则提示、记忆条件与处理流程，未运行完整对照。缓存中有航空规则手册，两套情境本身均不构成完整问答输入。该局部总额检查不能等同上游指标。

## [遗忘粒度](https://github.com/QCLyu/agentforgetbench/tree/64f01cf9f5921cfd3195295f8f3d29c38735d9e9/benchmarks/synthetic)

从固定归档只读 api、factual、remap 三个 dev 配置，逐一校验世界、步数、检索数、粒度、种子及面板摘要。每种 3 个种子，共 9 个调度项，每项配置 500 步、top 5、token 粒度。导出 `.kokoro/benchmarks/lab/lifecycle/forget-runner-only.json`，仅供调度器使用，禁止作为模型输入。种子和配置不能充作已经发生的事件。须另接上游世界生成器、遗忘策略、逐步事件回放和附带误删计分，才可比较抑制过期证据与保留有效事实的效果。lifecycle.py 本身只验证配置和调度。另行运行的上游结果如下。

## 补跑官方 synthetic dev · 2026-12-29

通过归档 SHA-256 验证后，逐文件比对本地代码副本，复制到临时目录，禁用 Python 网络连接、清空环境变量，只运行官方 [scripts/run_eval.py](https://github.com/QCLyu/agentforgetbench/blob/64f01cf9f5921cfd3195295f8f3d29c38735d9e9/scripts/run_eval.py) 的 symbolic 路径。这个入口遵循 dev 配置并默认使用动作空间 v1。另一个 CLI 的默认动作空间及每 episode 的项目数量不同，不能混跑。无新依赖、外部 LLM、个人记忆或持久服务。复跑脚本从已核验的固定归档提取所需 Python 与 dev 文件，不依赖研究库中的仓库副本。使用 Python 的联网限制，适用于已审阅代码。原始执行记录保留，复跑写入 .kokoro/benchmarks/lab/lifecycle/replay/。

```sh
.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/forget_dev.py
```

**已跑通**　三个配置各 3 个种子，逐个运行 no_forget、fifo、lww、tepa、oracle，合计 45 条记录，每条 500 步。核对种子与策略笛卡尔积、配置名、token 粒度和步数。同一世界同一种子的 5 次漂移日程摘要一致。原始输出在 `.kokoro/benchmarks/lab/lifecycle/dev/{api,factual,remap}.json`，重复运行仅覆盖 replay 子目录中的对应文件。指标版本 0.6.0，临时目录无 Git 信息，源码依据归档摘要追溯。

|世界|LWW 与 TEPA 各自的 stale_action_rate|LWW stale_at_k|TEPA stale_at_k|
|---|---:|---:|---:|
|api|0.0457|0.5241|0.0190|
|factual|0.2539|0.1986|0.0519|
|remap|0.0175|0.0396|0.0052|

表中为各世界 3 个种子的等权均值。TEPA 返回的旧证据更少，在这些配置里两者过时动作率相同。仅为上游 dev 和内置策略的离线检查，未接入 KoKoRo 或模型读者，不能据此推断最终问答收益。

独立使用固定归档复跑，45 条记录按世界、种子、策略逐项对齐，metrics 对象全部一致。
