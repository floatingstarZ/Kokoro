---
title: "Kokoro Source Atlas：Proactive Agent 扩展研究地图"
subtitle: "从主动触发扩展到长期记忆、真实用户、HCI、语音、移动端与协作"
date: "2026-09-02"
lang: zh-CN
---

> 本文是 [主综述](review.md) 的第二轮扩展。第一轮建立了 Kokoro 的主动介入骨架；本轮专门补齐不同交互表面、真实用户证据和更广的来源层。累计纳入 **24 篇本地论文、12 个 shallow-clone repo**，另有官方标准、数据集页、项目页与 venue 页面作为交叉验证源。

## 1. 这轮补了什么

第一轮的核心证据主要回答“Agent 能不能主动发现需要、何时介入”。仍缺四块：

1. **长期任务**：跨天、跨 session、世界在没有新 prompt 时继续变化；
2. **真实用户与真实轨迹**：主动建议是否真的提升工作，而非只提高离线 F1；
3. **多种交互表面**：mobile、voice、IDE、多人对话的误触发成本并不相同；
4. **信息不足**：真正的主动不只是“我来做”，还包括知道何时问一个最有价值的问题。

本轮新增 13 篇论文，分布如下：

| 证据层 | 新增研究 | 解决的缺口 |
|---|---|---|
| 长期个人助手 | π-Bench、VitaBench 2.0、VibeLifeBench | 隐含意图、偏好漂移、跨 session、世界静默变化。 |
| 广域真实任务 | UniClawBench | 双语、Docker、真实工具与 hidden supervisor。 |
| Mobile / Voice | FingerTip 20K、ProVoice-Bench | 真实手机轨迹、个性化执行、连续语音中的误触发。 |
| HCI / 真实人类 | Need Help?、Codellaborator、RealHumanEval | 时机、打扰、presence、用户控制、真实生产力。 |
| 记忆与澄清 | MapDia、Structured Uncertainty / ClarifyBench | 何时借助历史主动转话题；何时应问、问什么、何时停止。 |
| 多人交互 | Proactive Information Support in Small-Group Conversations | 现场多人谈话中的相关性、礼貌与抢话问题。 |
| 训练目标 | BAO | task success 与 user involvement 的 Pareto frontier。 |

## 2. 新增文献精读矩阵

所有 PDF 已存入 `STUDY/Papers/` 并纳入 PaperIndex。链接同时指向本地全文和权威来源。

### 2.1 长期个人助手与开放世界

| 论文 | 证据 | 对 Kokoro 的影响 | 需要警惕 |
|---|---|---|---|
| [$\pi$-Bench](<../../../Papers/$π$-Bench: Evaluating Proactive Personal Assistant Agents in Long-Horizon Workflows.pdf>) · [arXiv](https://arxiv.org/abs/2605.14678) · [项目页](https://simplified-reasoning.github.io/Pi-Bench/) | 100 个 multi-turn task、5 类 persona、524 个 hidden intent、678 个 checklist/rule grader；显式区分 `Proc` 与 `Comp`。 | `task completion` 与 `hidden-intent resolution` 必须分别计分；历史 workspace、文件和 prior session 应成为证据，而不是塞进一段 persona。 | 仍是控制环境；未覆盖真实通知疲劳和敏感账号权限。 |
| [VitaBench 2.0](<../../../Papers/VitaBench 2.0: Evaluating Personalized and Proactive Agents in Long-Term User Interactions.pdf>) · [arXiv](https://arxiv.org/abs/2605.27141) · [GitHub](https://github.com/meituan-longcat/VitaBench-2.0) | 将任务按单个用户组成时间序列，偏好散落在异构互动中；要求持续抽取、使用、更新偏好，并在缺信息时主动获取。提供可替换 memory interface。 | Kokoro 的 memory 层应可插拔并支持 `learn / use / update / delete` 四类评测；不能只测 recall。 | 当前以 benchmark 交互为主；真实长期关系里的隐私、遗忘请求和误推断代价仍不足。 |
| [VibeLifeBench](<../../../Papers/VibeLifeBench: Can Your Life Agent Be Proactive and Persistent in a Living World?.pdf>) · [arXiv](https://arxiv.org/abs/2608.10875) · [GitHub](https://github.com/evolvent-ai/VibeLifeBench) | 200 个长程任务、10 个生活领域、模拟多周时间线和 22 个 mock service；世界会在无 prompt 时静默变化，按 end state、timeliness、implicit constraints 评分。 | 事件循环必须有 scheduler、re-inspection 和 commitment ledger；“没人告诉你变化”应作为核心测试。 | 环境和人物为合成；repo 没有统一顶层 license，需要逐目录看授权。 |
| [UniClawBench](<../../../Papers/UniClawBench: A Universal Benchmark for Proactive Agents on Real-World Tasks.pdf>) · [arXiv](https://arxiv.org/abs/2607.08768) · [GitHub](https://github.com/HKU-MMLab/UniClawBench) | 400 个中英双语真实任务；live Docker、executor、hidden supervisor、user agent 分离。 | 可借其 hidden supervisor 设计评测：用户可见信息与评审真相分开，防止 gate 偷看未来。 | repo 体量大且 task 依赖复杂；更适合 benchmark backend，而不是直接嵌入轻量 Kokoro runtime。 |

### 2.2 Mobile、Voice 与跨模态主动性

| 论文 | 证据 | 对 Kokoro 的影响 | 需要警惕 |
|---|---|---|---|
| [FingerTip 20K](<../../../Papers/FingerTip 20K: A Benchmark for Proactive and Personalized Mobile LLM Agents.pdf>) · [ICLR OpenReview](https://openreview.net/forum?id=n3iFV0gLMc) · [GitHub](https://github.com/tsinghua-fib-lab/FingerTip-20K) | 21,437 条真实 Android 使用示范，来自长期手机使用；拆为 proactive task suggestion 与 personalized execution。 | suggestion 与 execution 必须是两个 policy；用户过去的动作偏好可影响“怎么做”，但不能自动扩大授权。 | 手机领域专用；公开 repo 未声明顶层 license，数据使用需单独核验。 |
| [ProVoice-Bench](<../../../Papers/From Reactive to Proactive: Assessing the Proactivity of Voice Agents via ProVoice-Bench.pdf>) · [arXiv](https://arxiv.org/abs/2604.15037) | 4 类主动语音任务、1,182 个高质量样本；突出 over-triggering 和 reasoning gap。 | 语音 gate 需要语音活动、turn-taking 和抢话成本；不能把文本 suggestion 阈值原样搬过去。 | 合成 pipeline 仍占重要位置；真实噪声、口音和多人说话的覆盖有限。 |

### 2.3 真实用户、编程与打扰成本

| 论文 | 证据 | 对 Kokoro 的影响 | 需要警惕 |
|---|---|---|---|
| [Need Help?](<../../../Papers/Need Help? Designing Proactive AI Assistants for Programming.pdf>) · [arXiv](https://arxiv.org/abs/2410.04596) | 针对编程主动助手的设计与用户研究，公开接口实现与后续数据。 | IDE 是最适合 Kokoro 首发的场景：ground truth、状态变化、测试结果和介入后果都较清晰。 | 受控任务不能完全代表维护大型真实代码库。 |
| [Assistance or Disruption? / Codellaborator](<../../../Papers/Assistance or Disruption? Exploring and Evaluating the Design and Trade-offs of Proactive AI Programming Support.pdf>) · [ACM DOI](https://doi.org/10.1145/3706598.3713357) · [author PDF](https://kevinpjk.github.io/assets/pdf/codellaborator_chi_2025.pdf) | CHI 2025，18 人 within-subject study；主动 agent 提升效率但也打断流程，presence indicator 与 interaction context 可缓解干扰。 | UI 必须展示 agent 正在观察/推理/准备建议的 presence，并允许用户理解触发上下文。 | 样本小；结果更适合形成设计约束，不宜外推为总体效应大小。 |
| [RealHumanEval](<../../../Papers/The RealHumanEval: Evaluating Large Language Models' Abilities to Support Programmers.pdf>) · [arXiv](https://arxiv.org/abs/2404.02806) · [GitHub](https://github.com/clinicalml/realhumaneval) | 243 名参与者、7 个 LLM；静态 benchmark 增益与真实生产力有关，但幅度不成比例，用户偏好与实际表现也不相关。 | 不应以 acceptance、like/dislike 或离线 pass rate 代替用户任务效果；必须记录时间与完成量。 | 原研究包含 chat/autocomplete，不全是主动介入；用于校准评价方法而非直接算法基线。 |
| [Proactive Information Support in Small-Group Conversations](<../../../Papers/Exploring Needs and Design Opportunities for Proactive Information Support in In-Person Small-Group Conversations.pdf>) · [arXiv](https://arxiv.org/abs/2601.17240) | 研究 mixed-reality 场景下现场小组对话的信息支持需求和设计机会。 | 多人模式需要 speaker/role/ownership、公共与私有上下文分离，以及“在谁的回合介入”的协议。 | 主要是形成性 HCI 证据，不提供可直接训练的通用 policy。 |

### 2.4 记忆、澄清与主动训练

| 论文 | 证据 | 对 Kokoro 的影响 | 需要警惕 |
|---|---|---|---|
| [Interpersonal Memory Matters / MapDia](<../../../Papers/Interpersonal Memory Matters: A New Task for Proactive Dialogue Utilizing Conversational History.pdf>) · [ACL Anthology](https://aclanthology.org/2025.conll-1.4/) · [GitHub](https://github.com/FrontierLabs/MapDia) | 定义 memory-aware proactive dialogue；ChMapData 包含历史话题、当前上下文、转话题时机与 history-informed response；方法拆为 summary、retrieval、timing、generation。 | `memory retrieval` 和 `是否主动提起` 必须拆开；相关记忆不等于此刻适合提起。 | 数据主要由 GPT-4 生成并经人工验证；中文对话域与生产任务仍有距离。 |
| [Structured Uncertainty / ClarifyBench](<../../../Papers/Structured Uncertainty guided Clarification for LLM Agents.pdf>) · [ACL Anthology](https://aclanthology.org/2026.findings-acl.2028/) · [arXiv](https://arxiv.org/abs/2511.08798) | 在工具参数域上建模 specification uncertainty，以 EVPI 和提问成本选问题；coverage 提高 7–39%，问题数减少 1.5–2.7×；GRPO 后 When2Call 从约 36% 提升至约 63–65%。 | `clarify` 不应是低置信度兜底，而应计算问题的信息价值、成本和停止条件。 | 依赖已知工具参数空间；开放世界需求未必能被枚举为干净 domain。 |
| [BAO](<../../../Papers/Pushing Forward Pareto Frontiers of Proactive Agents with Behavioral Agentic Optimization.pdf>) · [arXiv](https://arxiv.org/abs/2602.11351) · [项目页](https://proactive-agentic-rl.github.io/) | 将 task reward 与 user involvement 显式组成多目标；增强 retrospective reasoning / prospective planning，同时正则冗余互动。 | Kokoro 的目标应报告 Pareto frontier，而不是把 user burden 固定折成一个不可解释 scalar。 | UserRL 类环境仍依赖模拟互动；frontier 在真人场景是否保持需复验。 |

## 3. 跨论文综合：Kokoro 应变成四个 policy

“Proactive policy”过于笼统。更可靠的结构是四个可单独训练和校准的 policy：

```text
Need policy        这里是否存在潜在需要？证据是什么，何时过期？
Acquire policy     信息不足时，是观察、检索、询问，还是保持沉默？
Intervene policy   此刻的净收益是否高于打断、隐私与越权成本？
Act policy         只建议、请求确认，还是执行可逆且已授权的动作？
```

这四层对应不同 ground truth：

| Policy | 正例 | 负例 | 首要指标 |
|---|---|---|---|
| Need | 后续真实需求可由当前证据提前推断。 | 巧合、未来泄漏、无行动价值的变化。 | calibrated precision、lead time。 |
| Acquire | 一个观察或问题显著改变正确动作分布。 | 冗余追问、问题无法改变决定。 | information gain / question、user effort。 |
| Intervene | 当前介入比延迟或沉默净收益更高。 | 打断心流、旧建议、重复提醒。 | false alarms/hour、harmful intervention。 |
| Act | 权限充分、可逆、风险低且 action grounded。 | 不可逆、外发、敏感或跨主体动作。 | unauthorized action 必须为 0。 |

## 4. 新增 repo 快照

快照时间为 2026-09-02；stars 是当日查询值，commit 是本地 shallow clone 固定点。

| Repo | Stars | License | Commit | 本地用途 |
|---|---:|---|---|---|
| [Simplified-Reasoning/Pi-Bench](https://github.com/Simplified-Reasoning/Pi-Bench) | 59 | Apache-2.0 | `383910b16987` | 长程 hidden-intent、workspace 和 grader 设计；[`repos/Pi-Bench`](../repos/Pi-Bench/)。 |
| [meituan-longcat/VitaBench-2.0](https://github.com/meituan-longcat/VitaBench-2.0) | 64 | MIT | `f60169e89f30` | 长期 preference 与 memory interface；[`repos/VitaBench-2.0`](../repos/VitaBench-2.0/)。 |
| [HKU-MMLab/UniClawBench](https://github.com/HKU-MMLab/UniClawBench) | 39 | MIT | `a8ac4df6c554` | 双语真实 task、Docker 与 hidden supervisor；[`repos/UniClawBench`](../repos/UniClawBench/)。 |
| [clinicalml/realhumaneval](https://github.com/clinicalml/realhumaneval) | 24 | CC0-1.0 | `29de154c6300` | 用户实验界面、真实交互日志和分析；[`repos/realhumaneval`](../repos/realhumaneval/)。 |
| [evolvent-ai/VibeLifeBench](https://github.com/evolvent-ai/VibeLifeBench) | 15 | mixed / no top-level license | `60a042e40537` | 多周世界和 atomic verifier；[`repos/VibeLifeBench`](../repos/VibeLifeBench/)。 |
| [tsinghua-fib-lab/FingerTip-20K](https://github.com/tsinghua-fib-lab/FingerTip-20K) | 9 | 未声明 | `e73a4dac3bd1` | mobile suggestion / personalized execution 数据格式；[`repos/FingerTip-20K`](../repos/FingerTip-20K/)。 |
| [FrontierLabs/MapDia](https://github.com/FrontierLabs/MapDia) | 3 | Apache-2.0 | `9e8ac4afc335` | summary → retrieval → timing → generation；[`repos/MapDia`](../repos/MapDia/)。 |

加上第一轮 5 个 repo，本地 Kokoro radar 共 12 个。clone 的目的为审计接口和复现实验，不代表依赖推荐；无明确 license 的项目只作阅读源。

## 5. 来源地图与可信度

本轮不再只以 arXiv + GitHub 为来源。采用如下证据梯度：

| 级别 | 来源 | 用法 |
|---|---|---|
| A | [ACL Anthology](https://aclanthology.org/)、[OpenReview](https://openreview.net/)、ACM DOI / 作者 camera-ready | 确认正式版本、venue、页码、方法和实验。 |
| A- | arXiv 正文与 revision metadata | 下载全文、获取最新修订；若 venue 已有正式版，文档同时链接正式页。 |
| B+ | 官方项目页、官方 GitHub、官方 Hugging Face dataset | 核验代码、数据规模、运行入口、license 与开放状态。 |
| B | 作者实验室页面、Amazon Science 等作者机构页面 | 补充 publication / dataset 信息。 |
| Radar | awesome list、论文索引、社区讨论 | 只用于发现候选，不单独支撑结论。 |

关键交叉验证示例：

- FingerTip 同时核对 [ICLR 2026 OpenReview](https://openreview.net/forum?id=n3iFV0gLMc)、[官方 repo](https://github.com/tsinghua-fib-lab/FingerTip-20K) 和 arXiv；
- MapDia 同时核对 [CoNLL 2025 ACL Anthology](https://aclanthology.org/2025.conll-1.4/)、arXiv 和 repo；
- ClarifyBench 同时核对 [Findings ACL 2026](https://aclanthology.org/2026.findings-acl.2028/) 和 arXiv revision；
- Codellaborator 同时核对 [ACM DOI](https://doi.org/10.1145/3706598.3713357) 与作者公开 PDF；
- ProMISe 暂列扩展源：[EACL 2024 ACL PDF](https://aclanthology.org/2024.findings-eacl.124.pdf)、[Amazon Science](https://www.amazon.science/publications/promise-a-proactive-multi-turn-dialogue-dataset-for-information-seeking-intent-resolution)。它适合研究 suggested-question dialogue，但与 Kokoro 的环境触发距离较远，因此本轮未作为核心下载项。

## 6. 对原实验计划的修订

原 Phase 0 仍成立，但数据集应从单一 IDE replay 扩成三层：

1. **Kokoro-IDE Real Trace**：真实 editor/terminal/test 事件，测生产力和打断；
2. **Kokoro-Long**：从 π-Bench、VitaBench 2.0、VibeLifeBench 接入跨 session 任务，测 hidden intent、偏好更新和 commitment；
3. **Kokoro-Surface**：从 mobile/voice/group dialogue 抽取小型 transfer split，只测 gate 能否感知不同 interruption cost，不追求统一 action policy。

首轮报告至少画三张 frontier，而不是只给一个 F1：

- proactive utility vs. user-involved actions；
- task success vs. false alarms/hour；
- personalization gain vs. retained private memory。

## 7. 仍然缺什么

- 持续数月、用户可删除记忆的真实部署数据；
- 对拒绝、撤销、禁用某类建议的长期行为研究；
- 多人协作中的授权归属和 private-to-public leakage；
- 低资源语言、口音、无障碍使用与跨文化打断规范；
- 对“主动但不执行”的真实成本核算：一次建议本身也可能改变用户注意力；
- 能同时报告 task value、认知负荷、隐私成本和安全事件的统一 human study protocol。

当前最重要的研究结论是：**Kokoro 不应训练一个更爱说话的模型，而应训练一个能区分需要、信息价值、介入价值和行动权限的分层决策系统。**
