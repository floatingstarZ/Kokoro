# Mini700 v1 · 2026-12-29 · 推理前登记

目标是逼近 AMB 五个切分各自的题均分与五组等权 Memory Index。每组 140 题，同题比较，不跑 Full。排除 alignment 的 68 个 Dev 题号。为保留全集的历史分布，允许共享历史，按历史聚类，不声称用户独立留出。全集与 Mini 题型按最大余数分配，按用户分块随机排序，在各题型内做等距系统抽样。用预定 128 个种子，仅按历史边际、LongMemEval 拒答后缀和 LifeBench 选项结构的偏差选择最接近全集的一份。不得使用正确答案、检索质量或方法表现选题。保存完整题号、分布、源摘要和种子。主分数为题均值，按题型全集比例复权另作敏感性检查。按历史在每组内配对重采样 5000 次，报告 95% 百分位区间及改对改错。历史少时区间仅供描述。

三组分别为 No Memory、KoKoRo Workspace 默认前台首包、Hindsight 上游记忆文本回放。KoKoRo 复用本地 AgentRecall、默认 rank、packet、score_packet 与 describe，单题独立、无历史反馈、无后台 Luna 或私库。历史对话按原时间和说话者，双人对话均作为参与者语句。Hindsight 去掉 LongMemEval 带题号或标签的 chunk 元数据，保留文本，不使用归档答案。LoCoMo 采用 AMB 完整会话与原题日期提示，已知日期字段有偏差。只比较固定证据下的问答，不代表完整在线系统复现。无统一裁剪。若方法未命中按 AMB 零分，No Memory 例外，正常答题评分。

复用锁定 9905feb 上与 f98e7c5 核对一致的 AMB 模板、RAGMode、选项匹配、GeminiJudge 和 BEAM 逐条 score_result。Codex 0.180.0，Reader 03 C，gpt-6-luna high，裁判 gpt-6.1-sol high。保留结构字段，reasoning 只允许公开简短证据或空串。按输入摘要去重。每个请求至多一次技术补试，失败保留并以零计，另报有效率。先冻结所有推理输出再开始判分，原始数据仅本机留存。逐批调高共享并发，失败或排队时回退。不得按得分重试。
