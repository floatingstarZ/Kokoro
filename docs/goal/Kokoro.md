---
title: "Kokoro Goal"
date: "2026-09-02"
status: "aligned"
lang: zh-CN
---

# Kokoro Goal

## 一句话目标

**Kokoro 是包裹在任意 Agent 外部的个人化主动控制层：它持续理解用户的偏好、状态与长期目标，在合适的时机决定保持沉默、提前准备、补充上下文、询问、提醒、授权、修改、暂停或阻止底层 Agent 的行为。**

英文定位：

> A model-agnostic personal agency layer that learns how you want agents to behave.

## 为什么需要 Kokoro

现有 Agent 主要优化“收到任务后怎样完成”。但个人长期使用中还有另一组没有被底层 Agent 稳定解决的问题：

- 用户没有明确下令时，是否已经出现值得处理的需要、风险或机会；
- 当前是否适合打扰用户，还是应该先在后台准备；
- 哪些个人偏好、历史约束和经验应该进入本轮上下文；
- Agent 可以自主执行到哪一步，何时必须询问、暂停或请求授权；
- 用户的接受、修改、撤销、忽略和拒绝，怎样转化为下一次更好的行为；
- 当底层 Agent、模型或工作环境更换后，这些个人化能力怎样继续存在。

Kokoro 的价值不在于替代 Codex、Claude Code、Browser Agent 或 SWE Agent，而在于让这些可替换的执行器逐渐学会“怎样为这个人工作”。

## 系统边界

```text
用户、项目与环境事件
          ↓
Kokoro
  ├── personal state / preference
  ├── need and timing policy
  ├── context and skill injection
  ├── permission and action governor
  └── feedback, audit and replay
          ↓
可替换的底层 Agent
          ↓
文件、终端、浏览器、消息与外部系统
```

底层 Agent 负责推理、规划和执行任务；Kokoro 负责决定：

1. **When**：现在是否应该介入；
2. **What**：应该补充什么偏好、记忆、约束或 skill；
3. **How far**：允许 Agent 做到哪一步，是否需要修改、升级审批、暂停或否决。

## Kokoro 的两组决策

### 面向用户的主动决策

| 决策 | 含义 |
|---|---|
| `SILENT` | 当前没有足够净收益，保持沉默。 |
| `PREPARE` | 在后台检索、验证或生成候选产物，但不打扰用户。 |
| `ASK` | 信息价值足够高时，只问一个能改变决策的问题。 |
| `PROPOSE` | 给出低打扰、可拒绝、带依据和有效期的建议。 |
| `NOTIFY` | 对已确认的重要变化或风险发出提醒。 |

### 面向底层 Agent 的控制决策

| 决策 | 含义 |
|---|---|
| `INJECT` | 向当前轮次注入相关偏好、记忆、约束或 skill。 |
| `ALLOW` | 在现有权限和风险边界内继续。 |
| `MODIFY` | 改写 prompt、tool arguments、计划或执行范围。 |
| `ESCALATE` | 请求用户批准，或转交给更合适的 Agent / harness。 |
| `PAUSE` | 暂停执行，等待环境变化、更多证据或用户反馈。 |
| `VETO` | 阻止高风险、不可逆或明显违背偏好的行为。 |

主动帮助不等于主动打扰。Kokoro 应允许大量低风险 `PREPARE`，对 `PROPOSE/NOTIFY` 使用更高阈值，对外发、删除、支付、权限修改、合并代码等动作使用显式授权和可恢复机制。

## 个人化模型

Kokoro 需要学习的不是一段泛化 persona，而是可追踪、可修正的行为偏好：

- **Timing**：什么时候可以介入，什么时候应保持沉默；
- **Autonomy**：不同任务和风险等级下可以自主做到哪一步；
- **Communication**：希望看到摘要、diff、选项还是详细解释；
- **Workflow**：偏好的工具、顺序、检查、验证和交付方式；
- **Risk**：对隐私、外发、不可逆操作和成本的容忍度；
- **Context**：当前项目、长期目标、未完成承诺和正在形成的习惯。

每条推断出的偏好都应带有来源、作用域、置信度、时间、有效期和可删除入口。一次行为不能轻易变成永久画像；显式表达和重复出现的证据应高于单次隐式反馈。

## 工程原则

1. **Model-agnostic**：个人状态和 policy 不绑定某个模型或 Agent。
2. **Silence is an action**：沉默是正式决策，不是系统没有运行。
3. **Prepare before interrupting**：能后台准备的，不立即打扰。
4. **Policy outside the executor**：偏好、权限和介入 policy 位于底层 Agent 外。
5. **Least context**：只注入当前决策真正需要的个人信息。
6. **Least authority**：权限按任务、工具和风险逐步获得，而不是一次性全开。
7. **Reversible by default**：自动行动优先选择草稿、patch、checkpoint 和其他可回滚形式。
8. **Consent-aware learning**：个人画像、memory 和 skill 的自动更新应可审阅、拒绝和撤销。
9. **Auditable**：每次介入和阻断都能回答“因为什么证据、依据哪条偏好、执行了什么”。
10. **User outcome first**：优化用户净收益，而不是消息数量、Agent 活跃度或表面接受率。

## 成功标准

Kokoro 成功，不是因为它“看起来更主动”，而是因为它能在跨 session、跨项目和更换底层 Agent 后持续做到：

- 降低用户完成任务所需的轮次、重复说明和纠正成本；
- 提高真正有帮助的介入比例，同时把 false alarms/hour 控制在个人可接受范围；
- 从 `accept / edit / dismiss / ignore / undo / veto` 中逐步改善 timing、autonomy 和 workflow policy；
- 对高风险动作保持零未授权执行；
- 对每次 context 注入、工具修改、审批和否决提供可回放记录；
- 允许用户查看、修正、删除和导出自己的偏好与行为规则；
- 至少控制两种不同底层 Agent，而不复制各自的完整运行时。

## 非目标

Kokoro 不是：

- 一个新的通用执行 Agent；
- 一个更爱发消息的 chatbot；
- 单纯的 cron、通知系统或 memory/RAG 插件；
- 通过保存全部历史来假装理解用户；
- 以最大自主权或最大任务成功率为唯一目标的 agent harness；
- 对用户心理、情绪或意图进行无依据推断的拟人化“心”。

## 当前最重要的研究命题

> 能否在不修改底层 Agent 模型的前提下，通过一个长期学习个人偏好的外部控制层，同时改善介入时机、上下文选择和行动边界，并且让这种改善在不同 Agent 之间迁移？

这个命题把 Kokoro 与现有 proactive assistant、memory agent 和 auto-harness 区分开：现有工作通常只解决 timing、memory、skill evolution 或 safety 中的一部分；Kokoro 的目标是把它们收敛成一个属于用户、可以控制多个 Agent 的 personal control plane。

工程调研和首个 Hermes 宿主方案见 [热门工程实践](../archive/engineering-practices.md)。
