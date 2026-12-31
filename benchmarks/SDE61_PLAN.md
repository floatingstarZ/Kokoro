# SDE61 v1 · 2026-12-29 18:28 北京时间

预先固定 61 题全体 × No Memory、Workspace 首包、Hindsight 归档 × 3 轮，首个提交通过全部 AMB 测试为主终点。复用第一轮同一协议的 Mini12 三组共 36 项，另报此前没有本机修复的 49 题。沿用 HSOPS_PLAN，独立 Docker，Codex 原生指令保留，CLI 0.180.0、gpt-6-luna high、关闭 apps。AMB 官方 base 任务与 provided 插入点。各轮分别取对应 hindsight-codex-1/2/3 的 context，不取成功标记或后续轨迹。仅标记的 6/10/12 题保留空包。固定 Workspace 读第一轮同一任务的对话和 Git 记录。每轮更换顺序。每轮所有回答先存再判，失败补丁不重答，技术失败保留原始记录并限次恢复。置信区间按题聚类，3 轮不可视为独立题。分组提供来源与首次通过数，记录 memory tokens 和耗时，不比较检索成本。61 题是编码任务轨道，问答主榜仍报 Mini700。
