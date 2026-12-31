# KoKoRo Memory · 研究架构与实现参考

2026-12-31 · Research Architecture v1 修订稿　|　**[当前执行目标和 /goal](../MEMORY_GOAL.md)**　|　[采样、基线和计分](../../../benchmarks/mini200/README.md)

> **目标确定，技术方案开放。** 验收按 [Goal 与固定口径](../MEMORY_GOAL.md)。本手册收集可检验的设计，尤其是 Feedback、记忆分层、工具和研究方法。Research Agent 可以增删、替换、合并，也可以走一条手册里没有的路线。已有实验事实与新提案分别标注。

希望回答一个具体问题。**当模型参数固定、上下文有限时，系统能否从少量失败中学会把计算放在恰当的位置，并在下一次遇到相似场景时，只给 Agent 它还缺的证据和操作？**

这份手册整理早期研究讨论的十二个主题，保留原目录树和候选版本结构，补充算法、模块边界、成本模型、反例和可运行的教学示例。它是设计参考。提到的 `memory/` 是逻辑布局，现有工程继续用 `benchmarks/` 和本地研究库。这里实际新增的是文档。研究者按假设选取需要的组件，无须先搭齐所有目录。

## 按问题阅读

| 我现在要做什么 | 从哪里读 | 读后应该能做什么 |
|---|---|---|
| 给 Main 接工具 | [01　运行时与工具契约](runtime.md) | 从干净会话走完一次 search、open、停止和回放 |
| 设计文件、事件和记忆更新 | [02　存储、时间与多尺度记忆](storage.md) | 设计可回读的索引，处理例外、迟到更正、失效、再构建 |
| 提升搜索质量 | [03　搜索引擎和排序](retrieval.md) | 拆解词法、稠密、结构化和图检索，选择融合与排序基线 |
| 让 Main 少读、少查 | [04　上下文与计算复用](context.md) | 判断引用已经展示多少，设计增量回包、选段、停止和物化条件 |
| 查明某个错误来自哪里 | [05　反馈与反事实](feedback.md) | 将来源、展示、使用和判分分开，构造同前缀配对实验 |
| 让一个方案适配很多场景 | [06　程序性记忆与外层优化](evolution.md) | 让场景策略可学习、可选取、可组合、可撤销，由 Research Agent 亲自判断收益与退化 |
| 评估真实收益 | [07　指标、统计与四张图](evaluation.md) | 分离任务表现、机制和持续学习，复算成本与帕累托前沿 |
| 立刻设计实验 | [08　实验卡与研究路线](experiments.md) | 从 E01–E10 选一个可证伪问题，找到对照、负例和失败判据 |
| 追溯技术出处 | [09　原文与代码索引](sources.md) | 查最近工作、原始算法、可借鉴实现及其局限 |

**阅读捷径**　只接一项优化时，先读 [Goal](../MEMORY_GOAL.md)，再读一张实验卡和对应模块。实际评测以 Goal 和[冻结题单](../../../benchmarks/mini200/lock.json)为准。旧对话中的阶段编号、较早的操作上限和迭代额度只用于理解历史版本。

## 一张图看懂两种工作

```text
                   Main · 固定模型 + 当前轨迹 + 短 Skill
                        │ 想知道什么，缺少什么
                        ▼
            search / open             可选 trace / aggregate
                        │
┌───────────────────────▼───────────────────────────────────┐
│ Memory Runtime                                             │
│  视图与时间边界 → 索引召回 → 排序 → 原文核验 → 证据打包    │
│       Archive       State       Gist      Program          │
│        原文          事实版本     概览       已验证做法       │
└───────────┬────────────────────────────────────▲───────────┘
            │ 已执行的请求、回包、耗时、结果     │ 经过验收的版本
            ▼                                    │
┌────────────────────────────────────────────────┴───────────┐
│ Memory Research · 外层 Research Agent                      │
│  查错题与轨迹 → 改一处 → 同题对照 → 记下得失 → 保留或回滚 │
│  保存正例、反例、失败改动、证据、代码血缘和资源开销          │
└────────────────────────────────────────────────────────────┘
```

Main 的工作是解决当前任务。运行时程序让证据可寻、可核、可按需取用。外层可以花更多算力发现下一次能省下什么。两者共享版本和可审计的记录，运行中的 Main 读不到评测金标和外层的实验档案。

| 能力 | 实际决策 | 首先观察 |
|---|---|---|
| Formation 形成 | 留原文、抽事件、建视图，还是只做基础索引 | 写入成本、可回读性、更新后的错误 |
| Access 访问 | 查哪个索引、哪个时段、哪段原话 | 必要来源召回、证据密度、延迟 |
| Utilization 使用 | 是否搜索、如何补查、何时停止 | 缺证误答、重复操作、正确拒答 |
| Adaptation 适应 | 新事实、例外和环境改变如何生效 | 过期误用、修复时间、其他任务损失 |
| Evolution 改进 | 哪种改动能让以上四项更好 | 新场景收益、额外训练成本、可复现的退化 |

## 实验目录

保留讨论中的目录名供查阅。外层 Research Agent 自己负责研究决策。`gepa/`、`skillopt/` 可只存读书笔记，也可省略。无需安装框架或启动额外服务。

```text
memory/
│
├── runtime/
│   ├── agent/
│   ├── tools/
│   ├── storage/
│   ├── retrieval/
│   ├── ranking/
│   ├── context/
│   ├── formation/
│   └── policy/
│
├── components/
│   ├── lexical/
│   ├── dense/
│   ├── graph/
│   ├── temporal/
│   ├── structured/
│   ├── compression/
│   ├── multiscale/
│   └── functions/
│
├── evolution/
│   ├── gepa/
│   ├── skillopt/
│   ├── mutation/
│   ├── crossover/
│   ├── selection/
│   ├── diagnosis/
│   └── archive/
│
├── feedback/
│   ├── events/
│   ├── attribution/
│   ├── counterfactual/
│   └── validation/
│
├── evaluation/
│   ├── benchmark/
│   ├── mechanism/
│   ├── continual/
│   ├── metrics/
│   ├── statistics/
│   └── replay/
│
├── candidates/
│   ├── V10/
│   ├── V15/
│   ├── V18/
│   └── ...
│
└── dashboard/
    ├── leaderboard/
    ├── pareto/
    ├── evolution/
    ├── architecture/
    └── cases/
```

### 每个目录负责什么

| 目录 | 输入和输出 | 隔离边界 |
|---|---|---|
| `runtime/` | 一个问题、一份授权快照和一份程序配置，产出工具回包与审计记录 | 禁止从训练账本、题号或金标中取答案 |
| `components/` | 通用算法库。模块声明输入类型、输出保证、能力、耗时、依赖和替代实现 | 只消费宿主允许的记录，不能自行换用户或打开完整库 |
| `evolution/` | 读训练反馈和候选源代码，生成差异、父版本、分数与决策 | 可变模块与评测宿主分开，生成程序先隔离验证 |
| `feedback/` | 对任务、证据、动作、表示、策略、版本追加带来源和时间的观察 | 标注、假设与经验证结论分别保留 |
| `evaluation/` | 管理样本、截止、题面、判分、成本、配对比较和重放 | 在候选外部计量，冻结后不随候选修改 |
| `candidates/` | 保存可重建的配置、代码和血缘，用摘要引用共享产物 | 版本发布后有变化就产生新版本 |
| `dashboard/` | 读取脱敏的聚合数据，提供榜单、曲线、结构和案例 | 图表不能驱动重跑或改变原分母 |

`runtime/retrieval` 决定一次查询调用哪些算法。`components/lexical` 实现其中一种算法。`runtime/policy` 使用已经验证的选择规则。`evolution/selection` 负责比较候选版本。`evolution/archive` 保留研究过程，和用户历史 Archive 分开。

### 每个候选的目录

```text
Candidate/
├── manifest.yaml
├── skill.md
├── implementation/
├── hypothesis.md
├── parents.json
├── changes.diff
├── tests/
└── results/
```

`implementation/` 可只列代码引用和局部改动。`results/` 在源码库中只留脱敏摘要、校验值和复核命令。完整历史、私有索引、凭据与原始模型回执留在隔离实验目录。后续发现失败时能从一个点追到父版本、改动、原始轨迹和对应的判分。

## 手边已有的东西

| 实现情况 | 可从哪里接 | 直接复用前检查 |
|---|---|---|
| 已有代码 | [历史切块与建库](../../../benchmarks/filesearch/library.py)、[FTS5 检索](../../../benchmarks/filesearch/retrieve.py)、[文件回读](../../../benchmarks/filesearch/directio.py) | 上游格式、快照前缀和本机路径绑定 |
| 已有实验 | [W2 等七套对照](../../../benchmarks/filesearch/REPORT.md)、[Index / Ask 后续对照](../../../benchmarks/filesearch/next/REPORT.md) | 交互方式、查看过的题、预算和评分口径 |
| 已有原型 | [只读地址会话](../../../benchmarks/filesearch/next/address_session.py)、[已见原文复用](../../../benchmarks/filesearch/next/SESSION.md) | 能还原传输内容，不保证新会话模型保留前文 |
| 有设计和本地历史记录 | [V7/V10 原 Skill、算法和摘要](../../../benchmarks/mini200/SEEDS.md) | 旧实验为 LongMemEval。五套移植需核对快照、分词、工具与回包 |
| 已锁定 | [Mini200-Hard + Fresh50](../../../benchmarks/mini200/README.md)、[已判分账本计分](../../../benchmarks/mini200/score.py) | 不生成新答案，不会替你证明两份账本协议相同 |
| 待验证 | 多尺度按需物化、场景策略库、由 Research Agent 改进整个 Harness、连续学习 | 先做最小干预，再决定是否值得做成通用设施 |

**最值得先验证的判断**　若检索找对了对话，却只展示“换了尺码”，Agent 仍可能缺少“旧货是否退回”的条件。此时增加召回数量可能完全无效。先在同一份证据上比较摘句、展开和提示，再决定改索引还是改使用方式。详细操作见 [E01–E03](experiments.md)。

## 原讨论索引

原来的总体目标和目录保留在本页。模块库分解到 01–03，多尺度与三个创新假设展开在 02、04、06。自进化和分层反馈见 05–06。原来关于四张图、五类指标和三种 Benchmark 的内容合并到 07。执行路线与八个实验保留在 08，另加场景特化和迁移压力测试。09 提供正面近邻对照。当前采用最多 100 轮的全项目上限，验证按产物触发。手册中的教学样例、备选接口和扩展实验不会自动变成验收要求。
