# Hindsight 操作与 SDE Mini12 · v1

2026-12-29，运行前固定。已看过上游汇总和个别样本，本轮是配对试点，不作独立验收。
上游榜单 9d57668，操作测试 7b46a07，AMB 28b644b，数据 afcce15，boltons 979fa9b。
操作图按 Retain / Consolidation / Reflect / Refresh pages 的通过率，等权均值，逐模型按实际重复数计。无决策模型，直接核验上游计数。不用成本混合分，不补造 KoKoRo 操作分。LoCoMo-fixed 全集只做归档核验。

SDE 主终点为同题首次补丁通过全部测试。按 tier × source 分层，planted 的会话、历史、改口分别 4、4、2，real-function 会话、历史各 1；层内 SHA256("sde-mini12-v1/"+task_id) 升序取，无替换。三个条件各一次，记录按来源分解和配对胜负，不用上游成绩选题。保留相同完整 Git 和可访问会话，同一 AMB base 提示及 provided 注入位置。No Memory 不主动注入；KoKoRo 调用与 Mini700 相同的 Workspace 首包，读每题的对话和最新 40 条 Git 摘要与截断 diff；Hindsight 回放 hindsight-codex-1 的 context，只接受 Memory 正文，空缺不补。不得用轨迹、评语、隐藏测试构造提示。上游记忆库规模与提取时间不可完全核验。比较首轮信息对修复的影响，不测插件实时性、成本或跨任务自学习。
采用统一 Codex，优先按上游 gpt-5.4-mini 在 Docker 独立实例执行；若环境不兼容，单列兼容协议。先存请求、响应、源码 diff，再在独立干净副本复用上游三层测试，不回灌失败。基础设施失败缺测可续跑，正常错误不重试。不因结果调规则。并发总计 ≤16。小样本区间仅描述，不当作全量排名。

18:13 兼容修订（任何有效 SDE 答案生成前）。容器首次未接通，修复代理后上游 gpt-5.4-mini 明确返回当前 ChatGPT 登录不支持。保留两次失败记录，全部三组改用 Mini700 的 gpt-6-luna high、Codex CLI 0.180.0，关掉 apps。独立 Docker 中使用原生编码工具，区别于只读问答；继续只判第一次提交。
