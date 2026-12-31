# 06　程序性记忆与外层优化

[目录](README.md) · [反馈与归因](feedback.md) · [指标与统计](evaluation.md)

**外层 Research Agent 自己做优化。** Main 在单题中使用记忆，Research Agent 在实验轮次之间比较版本，根据允许的反馈修改下一版。目标是让新增场景的代价足够低，使旧经验在恰当的时机被重新使用。以下是可选路线。手写一条简单规则、替换整套架构或去掉无效的自动学习模块，都可以成为有价值的研究结果。

## 1　把一次经验变成下一次可用的操作

以“把预约日答成执行日”为例。

```text
一次经历      选对人和项目，结果只有计划，没有完成记录
   │
   ▼
局部做法      如果问实际执行，先找执行凭证。问预约时不要启用
   │
   ▼
程序组件      将动作状态、对象、日期和来源关联，支持核验相反证据
   │
   ▼
共享能力      证明在其他自然场景上也有用后，纳入通用操作
```

这四种对象可以并存。一次错误先保存为例外，重复出现时再提取可复用动作。一个场景长期低频，也可以只保留短 Skill。通用组件上线后，仍有必要保留适用条件、回退和失败记录，避免新的统一规则覆盖有意义的局部差异。

| 场景 | 可观察信号 | 局部动作 | 反例和退出条件 |
|---|---|---|---|
| 执行与计划 | 问实际发生，只有安排或意向 | 查执行、取消和后续凭证 | 问的就是计划时间，不补查 |
| 汇总与差额 | 目标量、已知量、单位同时出现 | 对齐字段后计算，列出依据 | 用户问的是门槛本身 |
| 偏好变化 | 先后陈述相反、带作用范围 | 取最近有效版本及改变原因 | 问旧偏好时保留历史 |
| 历史建议 | 用户明确追问先前回复 | 开助手原话及附近用户要求 | 问用户后来是否照做时不能用建议代替执行 |
| 复用程序 | 同一种输入、输出、验证流程重复出现 | 调用受测函数 | 数据字段、单位、权限或评价口径变了 |

## 2　按需选策略

一种简洁做法是“目录 → 少数候选 → 条件检查 → 执行”。索引只保存短描述、触发特征、预期结果、成本和禁用条件。可先用确定性字段和词法检索，再看向量召回能否提高改述鲁棒性。Main 只看到最终确有帮助的一小段说明。

```yaml
id: confirm-execution
revision: 2
parent: generic-event-check
scope: event_status
requires:
  - query_requests_completed_action
  - evidence_has_only_intent_or_schedule
exclude:
  - query_requests_plan
  - completion_receipt_already_visible
action:
  tool: search
  objective: verify_execution_or_cancellation
  max_extra_calls: 1
fallback: preserve_uncertainty
depends_on: [event-schema-v2, quote-reader-v1]
status: proposed
```

这是结构示意。`requires` 中的谓词需要实际实现和测量误触发。不要让规则接收数据集标签、题号、参考答案或历史评分。检索出来的自然语言可以提出操作建议，执行代码必须来自已验证的版本。

### 多条策略同时命中

1. 先检查授权、依赖、适用范围与预算。结果只剩一条也可以放弃使用。
2. 冲突规则优先考虑直接证据、精确的作用范围与显式更新。两种不同的补查可同时成立，但重复读取同一来源时先合并。
3. 可以建立候选动作的预期增量分、成本、风险三列。只有在训练中校准过且样本足够时才估计概率。低样本策略优先回退、收集反例。
4. 对不熟悉的场景预留空选。最相似的一条不一定适用。“退货未执行”和“退款未到账”属于相邻概念，动作、对象、执行人不同。
5. 冲突过多时，优先去掉低收益自动触发，将其保留为可按需查阅的做法。减少每次任务加载的配置量。

### 一个可运行的触发单元测试

这个极小程序假定动作类型和证据状态已被可靠解析，目的是验证作用域和退出条件。它不测自然语言理解，也不使用真实题号。

```python
def choose_actions(intent, target_id, events, remaining_calls):
    if not target_id or remaining_calls <= 0 or intent != "completed":
        return []
    states = {state for obj, state in events if obj == target_id}
    done = bool(states & {"received", "executed"})
    cancelled = "cancelled" in states
    if done and cancelled:
        return ["trace_conflict"]
    if not (done or cancelled) and states & {"planned", "required"}:
        return ["verify_completion"]
    return []

history = [("old", "required"), ("new", "received")]
assert choose_actions("completed", "old", history, 1) == ["verify_completion"]
assert choose_actions("planned", "old", history, 1) == []
assert choose_actions("completed", "old", history, 0) == []
history.append(("old", "received"))
assert choose_actions("completed", "old", history, 1) == []
history.append(("old", "cancelled"))
assert choose_actions("completed", "old", history, 1) == ["trace_conflict"]
```

补查的最终价值还取决于对象识别质量和模型是否使用结果。执行动作前先在混淆对上测谓词。已明确撤销、缺失对象和证据冲突要分别处理。“无动作”仅指这条策略不介入，Main 仍可自主搜索或说明未知。

## 3　把候选定义为一组相互依赖的选择

和[原目录](README.md)的 `Candidate/` 对应。下例是 V10 思路的描述性配置，未声明可以直接交给某个生产加载器。

```yaml
candidate: example-episode-v1
parents: [hybrid-sentence, brief-skill]
storage:
  layout: session_files
  passage_max_tokens: 450
  address: revision_and_range
index:
  lexical: fts5
  dense: minilm_384
  granularity: [passage, user_sentence]
retrieval:
  channels: [lexical, dense, date]
  fusion: weighted_rank_and_similarity
  rerank: episode
  top_k: 6
presentation:
  format: dated_quote
  expansion: previous_same_speaker
agent:
  skill: skill.md
  tools: [search, open]
protocol_ref: mini200-hard-v1-M20
```

可变部分包括文件布局、特征、索引、写入、检索、打包、函数、工具描述和 Skill。评测层提供题单、历史截止、参考、Judge、版本验证、工具上限和独立计量。候选只能引用协议。即使实验允许优化代码，也不能改动外部评分和访问边界。

**兼容性优先。** 切块变了，旧向量行号和原文偏移会失效。新增一个函数，工具说明与可见字段要同步。更换编码器，老缓存不能继续计为命中。做交叉组合时，先把输入输出字段、版本、不变量、构建依赖列入清单，再决定能否拼接。

## 4　每轮只做四件事

1. **看错题。** 从 Train 找一条失败轨迹和一条相似成功轨迹。先区分没找到、没展示、没用对和判分有争议。
2. **改一处。** 写下可以推翻的解释。例子是“限定词在命中句的上一句”。先只改展开范围，保持检索和 Skill 不动。
3. **跑对照。** 同题看旧版和新版，查修复、退化、调用与总用量。收益值得追，再在其他训练场景复查。若证据都齐了仍错，就换一个解释。
4. **记得失。** 保留有用改动，撤回有害改动。有的版本更准，有的更省，可以同时留作参照。下一轮由 Research Agent 判断最值得验证的问题。

[Goal](../MEMORY_GOAL.md) 约定 R0 是基线，R1 到 R100 是整个项目共用的上限。Val50 只在三个检查点看汇总。允许提前结束。

## 5　只借鉴有用的想法

[GEPA](https://arxiv.org/abs/2507.19457) 提醒我们从具体失败中反思，保留长处互补的版本。[SkillOpt](https://arxiv.org/abs/2605.23904) 提供小范围编辑和记住失败改动的思路。这些都可以由 Research Agent 直接做。没有安装、接入或另外训练一个优化器的要求。

判断“系统变好了”只需同条件下比较新旧系统。判断“研究方法变好了”更难。要给同一个 Research Agent 同一初版、同等开发预算和不同的新任务，比较两种研究方法分别带来的提升，并防止后一组继承前一组的答案。单次高分只支持前一个判断。

## 6　给下一轮留一句有证据的记录

> 旧 G20 · V9 → V10。只改 Skill，17/20 → 18/20，题均 Agent token 增 23.9%。多得分的一题存在冲突，另有两版都对却从 2 步增到 7 步的反例。保留两版对照，暂不把短 Skill 当作省成本的依据。[复核依据](../../../benchmarks/mini200/SEEDS.md)

这条记录连同版本、原始回执位置和复跑命令就足够恢复研究。失败也保留，标明当时的预算和适用条件，避免下次重复实验或把一次失败当作永久禁令。

## 7　规模化场景特化到底要付多少

可以把策略 $j$ 的净节省写成下面的近似账本，各项先换算为同一单位。质量、成本和时间仍然分别报告。

$$
G_j=n_{used}(C_{base}-C_{use})-C_{learn}-C_{maintenance}
     -n_{all} C_{route}-n_{false} C_{undo}
$$

这里 $n_{used}$ 是正确命中次数，$C_{use}$ 不含已单列的选择开销。$C_{route}$ 是加入这条策略后每次请求增加的选路成本，$C_{undo}$ 是错误触发相对基线额外造成的处理成本。未触发的场景也会承担路由开销。若多个策略共享一次检索，按整个策略库再算一次，不能对每条都重复扣整次成本。错误导致的准确率损失单列。

**算一个临界点。** 假设 1,000 道题中有 80 次正确命中，每次净省 400 token，开发和维护合计 12,000，选路每题新增 12，10 次误触各损失 200。系统合计净省 6,000。若每题都附加 40 个 token 的说明，且替代原 12-token 选路开销，净变化为多花 22,000。两者复用了同一做法，区别在于是否让无关请求也支付完整成本。

### 如何判断可扩展

- 按新增真实场景的数量逐步扩库，固定旧题、无关题和故意相似的干扰。测目录搜索、策略读取、工具成本、旧题得分和误触发。
- 将策略库变大与同时激活的策略数分开。新增库条目可能只增加存储，额外注入 Main 的文本却可能在后续多次模型调用中被重复读取。
- 在相同新场景上比较从零开始、只复用公共组件、复用最相近的旧做法后少量修改。报告达到同一质量需要多少反馈和重建成本。少数场景上效果好，不足以证明任意规模可扩展。
- 对时间敏感或昂贵的场景可以保留人工选定版本作为诊断上界。自动选择和人工选择之间的差距是识别场景的代价，不能把人工入口的成绩填给自动系统。

[继续阅读评测设计 →](evaluation.md)
