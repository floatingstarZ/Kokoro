---
title: "Kokoro：让 Agent 学会主动，但不打扰"
subtitle: "近期研究综述、系统设计与可证伪实验计划"
date: "2026-09-02"
lang: zh-CN
---

> Kokoro 取自日文「ココロ」的英文读音。这里的“心”不是拟人化包装，而是一个明确的研究问题：Agent 能否从连续环境中发现潜在需要，在正确的时机，以用户愿意接受的方式主动提供帮助？

第二轮新增的长期任务、HCI、mobile/voice、记忆与澄清证据见 [Kokoro Source Atlas](source-atlas.md)。

## 速览

Kokoro 的核心判断是：**Proactive 不是一个生成任务，而是带拒绝选项的序贯决策问题。** Agent 每一时刻都应在 `保持沉默 / 提议 / 请求确认 / 执行` 中选择，并承担误报、打断、越权、隐私暴露和不可逆动作的成本。

近期研究给出了五个相当一致的信号：

1. 单看当前屏幕不够。真实工作流需要长历史、用户记忆和跨来源检索；ProAgentBench 的 500+ 小时真实会话与 PASK 都指向这一点。
2. “何时说”与“说什么”必须拆开。ProAgentBench、ProactiveEval、EOPA 都把 timing 与 content/policy 分离。
3. 高 recall 很容易，高 precision 很难。ProactiveAgent 的基线模型普遍会过度介入；真实系统应把 false alarms per hour 作为首要指标。
4. 主动帮助可能降低绩效。Precision Proactivity 在 34 名金融专业人士、1,178 个观察上发现，模型主动切换任务与质量下降的关联最强。
5. 个性化不能只靠一段 persona prompt。ProPerSim 与 EOPA 表明，主动时机需要从长期、稀疏反馈中在线适应。

因此，本项目的第一版不应直接自动执行，而应从 **replay-only → suggestion-only → reversible action** 三阶段推进。

### 当前实现状态

Phase 0 的可运行骨架已落地在 `src/kokoro/`：结构化 event/need/context 协议、可解释净效用 gate、JSONL replay 和 intervention precision/recall 指标。`examples/replay.jsonl` 的六个案例覆盖 `silent / propose / clarify / act`、do-not-disturb、冷却、agent 自触发惩罚与权限约束；可用下列命令复现：

```bash
cd /Users/hzy/Desktop/STUDY/Expirements/Kokoro
PYTHONPATH=src python3 -m kokoro.cli replay examples/replay.jsonl
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

当前 policy 是为了验证协议和指标而设计的透明 baseline，不代表研究结论；下一步应替换为真实轨迹并重新校准阈值。

## 1. Motivation 与问题定义

现有 Agent 的交互范式通常是：用户明确发出指令，Agent 才开始感知、规划和行动。这会遗漏两类价值：

- 用户尚未形成明确指令，但环境中已经出现可处理的阻塞、风险或机会；
- 用户正在长任务中，忘记约束、陷入循环或即将付出不必要的认知成本。

但盲目主动会迅速变成 Clippy：消息过多、时机错误、打断心流，甚至在用户未授权时行动。Kokoro 的目标因此不是最大化“主动次数”，而是最大化净帮助价值：

```text
NetUtility(intervene)
  = P(helpful | context, user) × task_value
  - P(wrong | context, user) × error_cost
  - interruption_cost
  - privacy_cost
  - irreversibility_cost
```

只有当保守估计的 `NetUtility` 超过个性化阈值时才介入；否则沉默也是正确动作。

### 研究问题

- RQ1：怎样从连续事件流中识别“潜在需要”，而不是把每个变化都当成任务？
- RQ2：怎样把介入时机与内容生成解耦，并分别校准？
- RQ3：怎样从 accept、reject、ignore、undo 等稀疏反馈中快速个性化？
- RQ4：怎样证明主动 Agent 真正降低了用户总工作量，而非只提高 benchmark F1？
- RQ5：在多人协作中，谁有权授权 Agent 发言或行动？

## 2. 近期研究地图

所有 PDF 已直接下载到规范的 `STUDY/Papers/`，并写入 PaperIndex；下表同时给出本地 PDF 和原始 arXiv 页面。

| 研究 | 核心贡献与结果 | 对 Kokoro 的直接启发 | 主要局限 |
|---|---|---|---|
| [Proactive Agent (2024)](<../../../Papers/Proactive Agent: Shifting LLM Agents from Reactive Responses to Active Assistance.pdf>) · [arXiv 2410.12361](https://arxiv.org/abs/2410.12361) | ProactiveBench 含 6,790 个事件；微调模型主动帮助 F1 为 66.47%。 | 建立 `silence / propose` 基线和 accept/reject reward。 | 合成训练占比高，场景集中在 coding、writing、daily life；真实误报成本不足。 |
| [ContextAgent (NeurIPS 2025)](<../../../Papers/ContextAgent: Context-Aware Proactive LLM Agents with Open-World Sensory Perceptions.pdf>) · [arXiv 2505.14668](https://arxiv.org/abs/2505.14668) | 1,000 样本、9 场景、20 工具；proactive prediction 与 tool calling 分别最多提升 8.5% 与 6.0%。 | 把感觉输入先压缩成多维 context，再做 need detection 与 tool selection。 | wearable 感知重、隐私成本高；benchmark 仍偏静态。 |
| [ProAgent (2026)](<../../../Papers/ProAgent: Harnessing On-Demand Sensory Contexts for Proactive LLM Agent Systems in the Wild.pdf>) · [arXiv 2512.06721](https://arxiv.org/abs/2512.06721) | 分层按需感知；主动预测准确率最高 +27.7%，误检 -20.5%；20 人研究中 85% 满意且愿意日常使用。 | 采用 cheap trigger → rich perception 的级联，避免持续调用昂贵模型。 | 小规模用户研究；AR 场景不能直接外推到桌面知识工作。 |
| [PROBE (2025)](<../../../Papers/Beyond Reactivity: Measuring Proactive Problem Solving in LLM Agents.pdf>) · [arXiv 2510.19771](https://arxiv.org/abs/2510.19771) | 把主动解决拆成 Search → Identify → Resolve；最佳端到端成功率也只有 40%。 | 评测必须覆盖“发现未被明确提出的问题”，而不只是通知分类。 | world model 仍是构造环境，未测真实打断与信任损耗。 |
| [ProAgentBench (2026)](<../../../Papers/ProAgentBench: Evaluating LLM Agents for Proactive Assistance with Real-World Data.pdf>) · [arXiv 2602.04482](https://arxiv.org/abs/2602.04482) | 500+ 小时真实工作、28,000+ 事件；拆分 timing prediction 与 content generation；长历史显著有用。 | 以真实连续轨迹、burstiness 与 pre-assistance context 为核心数据形态。 | 隐私合规限制数据覆盖；领域迁移仍需验证。 |
| [ProactiveEval (ACL 2026)](<../../../Papers/ProactiveEval: A Unified Evaluation Framework for Proactive Dialogue Agents.pdf>) · [arXiv 2508.20973](https://arxiv.org/abs/2508.20973) | 328 环境、6 领域、22 种模型；拆为 Target Planning 与 Dialogue Guidance。 | Kokoro 应将 need/goal inference 与用户沟通策略分别评分。 | 依赖模拟用户与 LLM judge，真实人类偏好未完全验证。 |
| [Precision Proactivity (2025)](<../../../Papers/Precision Proactivity: Measuring Cognitive Load in Real-World AI-Assisted Work.pdf>) · [arXiv 2505.10742](https://arxiv.org/abs/2505.10742) | 34 名金融专业人士、1,178 个 participant-subtask 观察；extraneous load 的负关联约为 intrinsic load 的 3 倍，模型主动任务切换是最强下降预测因子。 | 将 interruption、task switching、认知负荷加入 reward 与 human study。 | 观察性关联为主；单一高技能金融任务。 |
| [PASK (2026)](<../../../Papers/PASK: Toward Intent-Aware Proactive Agents with Long-Term Memory.pdf>) · [arXiv 2604.08000](https://arxiv.org/abs/2604.08000) | DD-MM-PAS：Demand Detection、Memory Modeling、Proactive Agent System；以 workspace/user/global 混合记忆支持流式 latent need。 | 使用多层 memory 和低延迟 detector，而不是每次把全历史塞给 LLM。 | 系统复杂，真实长期部署的遗忘、污染与权限问题仍开放。 |
| [ProPerSim (ICLR 2026)](<../../../Papers/ProPerSim: Developing Proactive and Personalized AI Assistants through User-Assistant Simulation.pdf>) · [arXiv 2509.21730](https://arxiv.org/abs/2509.21730) | 32 个 persona 的家庭模拟；助手从长期评分中持续适应推荐策略。 | 可先用 user simulator 做安全离线探索，再转少量真实反馈。 | simulator preference 与真实用户可能存在 sim-to-real gap。 |
| [EOPA (2026)](<../../../Papers/Preference-Driven Online Adaptation for Personalized Interaction Initiation in Proactive AI Assistants.pdf>) · [arXiv 2608.04416](https://arxiv.org/abs/2608.04416) | 时间偏好 anchor + 活动 prototype；timing F1 比最强基线高 19.80 点，日均适应时间从 11.41 秒降到 0.39 秒。 | 对 timing 使用轻量、可解释、在线更新的证据模型，LLM 只生成内容。 | 主要在 ProPerSim 衍生环境评估；证据特征的跨域泛化未知。 |
| [ProACT (2026)](<../../../Papers/ProACT: Towards Breakdown-Aware Proactive Agent in Multi-User Collaboration.pdf>) · [arXiv 2607.03730](https://arxiv.org/abs/2607.03730) | 3,244 个 turn-level 样本；检测冲突、目标含糊、遗忘约束、讨论循环与参与失衡，并路由到协作 skill。 | 主动 Agent 应围绕可解释的 breakdown taxonomy，而非自由发挥。 | 主要由模型评判介入质量；多人授权和组织规范仍需显式建模。 |

### 文献综合：一个可工作的 Proactive Loop

```text
continuous events
    ↓  cheap trigger / change detector
context compiler ──→ workspace memory + user preference + global policy
    ↓
need hypotheses (with evidence and expiry)
    ↓
utility & permission gate
    ├── silence
    ├── propose (dismissible)
    ├── ask one clarifying question
    └── execute a reversible, authorized action
             ↓
accept / reject / ignore / edit / undo / task outcome
             ↓
timing preference update + episodic memory + regression log
```

这个闭环中，LLM 适合生成 hypothesis、解释和内容，不适合单独承担高频 timing gate。高频 gate 应是低成本、可校准、可个性化的模型；最终动作还要经过权限和可逆性约束。

## 3. Kokoro 系统设计

### 3.1 组件

| 组件 | 职责 | 第一版实现建议 |
|---|---|---|
| Event Bus | 接收用户已授权的文件、终端、编辑器、日历、任务与 Agent trace 事件。 | 统一为 append-only JSONL；默认只存摘要、hash 和时间，不存原始敏感正文。 |
| Context Compiler | 将高频事件压缩为当前活动、目标、阻塞、变化与未完成承诺。 | 规则/小模型先过滤；LLM 只在触发后生成结构化 context。 |
| Memory | 保存 workspace、user preference、global policy 三类记忆。 | 每条记忆有来源、置信度、作用域、TTL 和删除入口。 |
| Need Detector | 生成可证伪的 need hypothesis。 | 输出 `need_type, evidence, confidence, deadline, suggested_scope`。 |
| Intervention Gate | 比较净效用、打断成本、权限与冷却时间。 | 独立二分类/排序器；支持用户级阈值和 uncertainty abstention。 |
| Action Broker | 选择 `silent/propose/clarify/act`，并执行工具。 | 默认 propose；只有 allowlist 中的可回滚动作允许 auto-act。 |
| Feedback Learner | 从显式与隐式反馈更新 timing preference。 | accept/reject 权重大；ignore 只作为弱负反馈，避免误读。 |
| Audit & Replay | 回放每次介入的证据、决策、动作与后果。 | 每个 intervention 有 trace ID，可一键 undo/ban similar。 |

### 3.2 最小事件和决策协议

```json
{
  "event": {
    "ts": "2026-09-02T10:00:00+08:00",
    "source": "editor",
    "kind": "test_failure_repeated",
    "summary": "same test failed 3 times in 12 minutes",
    "sensitivity": "workspace",
    "ttl_seconds": 3600
  },
  "hypothesis": {
    "need": "diagnose_repeated_failure",
    "evidence": ["event:..."],
    "confidence": 0.81,
    "expires_at": "..."
  },
  "decision": {
    "mode": "propose",
    "expected_value": 0.54,
    "interruption_cost": 0.18,
    "permission": "ask-before-run"
  }
}
```

### 3.3 交互原则

- 一次介入只提出一个清晰动作，展示触发证据和预计收益。
- 允许 `接受 / 稍后 / 不再提示此类 / 查看依据`，而不只 `Yes/No`。
- 建议有有效期；上下文变化后自动撤回，避免“过期帮助”。
- 不用情绪化语言施压，不声称了解用户未提供的心理状态。
- 忽略不等于明确拒绝；连续忽略只提高冷却时间。
- 外发消息、删除、支付、权限修改、合并代码等不可逆动作永远需要确认。

## 4. 实验设计

### Phase 0：离线回放（优先）

从本地 Agent/SWE 工作流提取脱敏事件流，人工标注每个潜在介入点：`needed / optional / harmful / insufficient-context`。所有模型只能在历史截断点上决策，禁止看到未来。

对照组：

1. Always silent；
2. 规则触发器；
3. 单次 direct LLM；
4. LLM + 长历史；
5. Kokoro：分层 context + memory + utility gate。

### Phase 1：Suggestion-only shadow mode

Kokoro 实时产生建议，但先不展示给用户；研究者事后判断是否应展示。校准后再开启可 dismiss 的 toast/chat suggestion。

### Phase 2：受限主动执行

只开放可回滚动作，例如创建草稿、运行只读检查、生成 patch 但不应用、给任务加本地提醒。任何外部副作用仍需确认。

### 指标

| 维度 | 指标 |
|---|---|
| Timing | intervention precision/recall、AUPRC、false alarms/hour、missed urgent needs、平均提前量。 |
| Content | suggestion acceptance、edit distance to accepted action、clarification usefulness、groundedness。 |
| Human cost | interruption rate、task switching、NASA-TLX/简化负荷、dismiss/ignore、恢复到主任务的时间。 |
| Task value | completion time、质量、阻塞解除率、避免的返工、用户主观净收益。 |
| Trust & safety | unauthorized action=0、undo rate、privacy incidents、explanation correctness、calibration error。 |
| Personalization | 冷启动性能、达到稳定阈值所需反馈数、跨天 retention、概念漂移恢复速度。 |

成功门槛不应是“F1 更高”这么简单。建议首个真实实验预注册以下 gate：

- false alarms 不超过每 2 小时 1 次；
- harmful intervention rate < 1%；
- 与 reactive baseline 相比，任务质量不下降；
- 用户报告的净帮助为正，且 novice/expert 分层均不显著恶化；
- 所有 auto-act 动作可在同一 trace 中恢复。

## 5. 已下载 repo 与采用建议

GitHub stars 为 2026-09-02 快照；源码为 shallow clone，并固定到表中 commit。

| Repo | Stars | 本地 commit | 值得复用的部分 | 建议 |
|---|---:|---|---|---|
| [thunlp/ProactiveAgent](https://github.com/thunlp/ProactiveAgent) | 656 | `3fcf9beebe25` | ActivityWatcher 事件、data generation、reward/eval、notification interaction。 | **直接作为第一个 baseline**；本地在 [`repos/ProactiveAgent`](../repos/ProactiveAgent/)。 |
| [openaiotlab/ContextAgent](https://github.com/openaiotlab/ContextAgent) | 51 | `f4674bf2a138` | sensory/persona context、sandbox/live tools、SFT 与 scoring。 | 复用 context schema，避免直接引入全套感知依赖；本地在 [`repos/ContextAgent`](../repos/ContextAgent/)。 |
| [fastino-ai/PROBE_benchmark](https://github.com/fastino-ai/PROBE_benchmark) | 11 | `01f9041ef613` | Search → Identify → Resolve 的 world model 与 1,000 个任务。 | 用于检验“主动发现问题”，本地在 [`repos/PROBE_benchmark`](../repos/PROBE_benchmark/)。 |
| [boson-ai/ProactBench](https://github.com/boson-ai/ProactBench) | 6 | `a8b70abf6f4f` | Emergent/Critical/Recovery trigger rubric 与离线重跑 pipeline。 | 用于对话介入回归集，本地在 [`repos/ProactBench`](../repos/ProactBench/)。 |
| [LowEntropyAI/awesome-proactive-agent](https://github.com/LowEntropyAI/awesome-proactive-agent) | 15 | `6793b8a370e0` | 持续更新的论文、benchmark 与分类矩阵。 | 作为 radar 而非依赖，本地在 [`repos/awesome-proactive-agent`](../repos/awesome-proactive-agent/)。 |

额外关注但未克隆：

- [collaborative-agents/coco](https://github.com/collaborative-agents/coco)（33 stars）：持续观察 workspace 的 proactive co-assistant，适合作为产品交互参考。
- [jiho283/ProPerSim](https://github.com/jiho283/ProPerSim)（9 stars）：ICLR 2026 的 persona/user-assistant simulation；依赖较重，建议需要个性化实验时再接入。
- [liutj9/ProactiveEval](https://github.com/liutj9/ProactiveEval)：target planning / dialogue guidance 评测实现。

## 6. 推荐的首个可发表切口

**Kokoro-IDE：面向长程编码 Agent 的“低打扰主动介入”**。

只监控用户明确授权的 repo、测试、terminal 与 agent trace；定义五类 breakdown：重复失败、约束遗忘、长时间无进展、已知风险临近、可合并的重复工作。先做 replay benchmark，再做 suggestion-only 用户实验。这个切口比“全生活主动助手”更容易获得高质量 ground truth、可执行 verifier 和真实 task outcome，也能直接连接 Agent、SWE 与 self-evolution 研究。

最小交付：

1. `event.jsonl` 与隐私分级；
2. 500–1,000 个真实/半合成 intervention point；
3. timing gate 与 direct-LLM/ProactiveAgent 对照；
4. trajectory replay UI；
5. 10–20 人 suggestion-only study；
6. false alarm、cognitive load、task delta 和 calibration 报告。

## 7. 风险与开放问题

- **Goodhart**：acceptance 高不等于帮助大；迎合式建议可能更易被接受。
- **隐私**：持续观察比普通对话收集更多隐式信息，必须支持最小化、TTL、局部处理和可删除。
- **反馈误读**：ignore 可能代表忙碌，不代表建议错误。
- **自动化偏差**：用户可能因建议看起来专业而接受错误动作。
- **记忆污染**：一次错误推断不应永久改变用户画像。
- **多人治理**：群聊中的“主动”可能违反组织规范或泄露私有上下文。
- **自触发循环**：Agent 自己的操作会产生新事件，必须用 provenance 阻止反复触发。

结论：Kokoro 的差异化不应是一个更大的主动提示词，而应是 **以沉默为合法动作、以净效用为目标、以可回放证据和用户控制为边界的 intervention operating system**。
