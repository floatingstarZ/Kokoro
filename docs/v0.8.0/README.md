# v0.8.0 · 星图里的原生 Subagent

在 Web 协作星图（`#network`）选中未关闭的 Agent，点「原生子代理」。圆形是当前 Agent，菱形和金色点线表示本轮 Codex 子代理及父子关系。右侧按时间倒序列出最近变化。点「收起子代理」回到原来的全图或团队。持久 Worker、分叉和协作消息仍按原规则计数，子代理没有投递或会话操作入口。

## 证据与边界

- 来源为当前 Space 已收到的 Codex App Server v2 `item/completed` 通知。服务根据 SQLite 中的 SID、原生线程、轮次归属核对事件，浏览器只能选择 SID。按最近一条有原生轮次的消息展示，换轮后不沿用上一轮节点。未启动、旧版、重启或未收到创建事件时可能为空。
- `collabAgentToolCall` 的 `spawnAgent` 必须成功，发送方须与通知线程一致。接收方只取新建的单一线程。子代理状态取自 `agentsStates`，工具完成或空等待均不代表子代理完成。`subAgentActivity` 使用 `started`、`completed`、`interrupted` 等明确变化，在同一线程和轮次的通知中按 `/root/…` 路径关联父子。只有子线程自己收到的事件不会从其他线程补读。
- 按 `completedAtMs` 排序并去重。状态是最近一次可核实的记录，缺少状态、同时刻更新矛盾或父轮结束后仅有运行证据时显示未知。缺失或有歧义的父路径不连线。完成仅指原生状态，不评价工作质量。
- Web 服务在内存保留最多 64 轮的最小事件字段，每轮 128 条，另留一条检测溢出。仅展开时才计算并返回子图，最多 24 节点、8 层和 12 条变化。超限可能省略节点，事件溢出时状态降为未知。子代理显示散列短码，不存提示词、推理、原始参数、结果或错误正文。不扫描会话目录，不启动或订阅其他线程，不写新日志或数据库。

## 隔离验收

在仓库根目录运行，需要 nightly 的 Python 依赖、Node、Playwright 与 Chromium。

```sh
nightly/.venv/bin/python -B exps/002_agent_network/subagent_checks.py -v
node --test exps/002_agent_network/subagent_checks.cjs exps/002_agent_network/network_checks.cjs exps/002_agent_network/flow_checks.cjs
```

浏览器回归创建临时 Space、空原生配置和随机本地端口，通过 Codex 消息分发与 Space 事件处理入口分批送入合成通知，读取真实 Web API。可将 `SUBAGENT_SHOTS` 设为本地报告目录保存四张截图。演示顺序为展开开发、出现一个运行节点、增加并行和嵌套节点、空等待、两个完成和一个失败、收起恢复 Worker 和分叉。样本依据 Codex CLI 0.178.0 在空 `CODEX_HOME` 通过 `codex app-server generate-json-schema --out …` 导出的 `v2/ItemCompletedNotification.json`，7 条演示通知参数通过 Draft 7 校验。没有使用真实模型或会话验证特定客户端会发出哪些通知。

macOS 26.6.2、Python 3.13.11、Playwright 1.58.2，7 项后端及 12 项浏览器测试通过。macOS 上模拟 Linux 访问密钥分支的 5 项 HTTP 检查通过。Docker 后端不可用，未在 Linux 实机执行。

## 独立复核与修正

首次复核构造了错路径完成通知、初始化后启动和 24 个并行节点。修正后，活动路径必须匹配创建路径，冲突的创建路径不挂子孙；初始化收到明确启动时进入运行中。多于 4 个子节点时可从完整状态清单点击定位，单层宽图分行展示。隔离演示在窄屏截图后还会追加一批节点并测试定位。

源码候选 `b8f0bc6` 的 9 项后端和 12 项浏览器回归通过。原生子代理通过真实 Web 入口独立复测上述反例，并检查桌面、窄屏和定位截图，结论通过。平台与数据边界同上。
