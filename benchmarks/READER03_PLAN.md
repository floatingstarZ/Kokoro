# Reader 03 · KoKoRo 基础指令消融

2026-12-29，北京时间。冻结后测试。复用 Reader 02 的 12 位 PersonaMem 用户，任务文本逐字匹配 R2 与 R4。每人两种证据，即 Hindsight 归档全文和空历史。均用历史 AMB 选择题模板、同一选项顺序与 choice schema。旧 CLI 记录只作参照。用 KoKoRo 自带 experiment.start、options、turn_options、manifest 在临时目录逐题启动独立 App Server。模型 gpt-6-luna high，使用 0.180.0。无历史、无自选工具、技能、项目指令、联网搜索、个人记忆或聊天，无模型回退。不修改在用的服务、默认预设和对话。

|组|tools|prompt_role|对照|
|---|---|---|---|
|A|native|native|省略 base 与 developer，保留原生默认行为|
|B|native|developer|仅改 prompt_role，显式传空 base 与 developer|
|C|none|developer|同 B，额外启用 isolatedDynamicTools，空环境和空工具|

三组均以 TOOL_FREE 为底，显式关闭命令工具。仅 tools 模式开关不同不代表发生了调用。协议拒绝在零工具隔离时省略两层指令，因此不做缺失的第四格。运行前用本地模拟端点检查三组实际角色和工具数。真实环境不代理流量，只记录 App Server 返回模型、隔离确认、CLI 统计、调用状态、最终选项和任务摘要。禁止在发生工具调用、输出错误或缺计量时静默给分。每格首个合规结果固定，有失败则记录并至多重试一次，不按得分重试。

主要比较 B 对 A 的输入量、同题改对改错、选项变化与正确率。其次比较 C 对 B、C 对 A 以及各配置有无历史的净增。按原始选项判分，空历史正常作答。按题轮转运行顺序，四路并发。共 72 次计划内作答。每格每题仅一次，旧题已知，差一两道不作稳定提升的结论。若输入量无实质变化，不声称清除了实际负担。若有历史正确率下降或无历史同时等幅提高，不把减少输入等同于提高记忆利用。保留原榜，仅诊断。
