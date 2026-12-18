# v0.5.0 · 有上限的自主返工

普通委派仍最多三层。发起方把任务交给负责人，负责人派给 Worker，Worker 回信时已到第三层。需要在复核拒绝后继续派修，可在首次委派时授权有限返工。由负责人阅读回信、决定下一步，Runner 只核对权限、扣减次数和投递。

## 试用

在使用本版 Runner 的 KoKoRo Agent 运行轮次内调用 [peers.py](../../shared/skills/kokoro-space/scripts/peers.py)。示例从仓库根目录运行。先让「负责人」用 `worker 修复` 和 `worker 复核` 建立两个直属 Worker。发起方在用户直接发起的轮次执行一次，保存返回的 `id`。

```sh
python3 shared/skills/kokoro-space/scripts/peers.py rework-start 负责人 '复核交付。若拒绝，交修复处理，再请复核独立验收。通过即停止。' --team 修复 复核 --limit 4 --key order-731
```

负责人在各轮提示首行看到固定的 `id` 和本轮专用的 `decision`。下列命令分别在四轮使用，替换 ID 和各轮的 DECISION 值。每轮派完就结束。Worker 在最终答复中给出结果，Runner 自动回传一次。

```sh
python3 shared/skills/kokoro-space/scripts/peers.py rework-send DECISION1 复核 '检查是否漏计总数'
python3 shared/skills/kokoro-space/scripts/peers.py rework-send DECISION2 修复 '复核指出漏计总数，请补齐'
python3 shared/skills/kokoro-space/scripts/peers.py rework-send DECISION3 复核 '独立复算并给出验收结论'
python3 shared/skills/kokoro-space/scripts/peers.py rework-stop ID
```

负责人可用 `rework-status` 看当前返工。发起方或负责人也可在后续用户直接轮次用 `rework-status ID` 查询、用 `rework-stop ID` 永久停止。返回团队、额度和消息链。用 `status 消息ID` 看具体结果。验收结论保留在负责人会话，不额外向上游自动发信。

## 边界

- 每个用户直接轮次最多新授权一次。总派工次数为 1–8，含初审、修复和复验。入队即扣，回信免费。额度为零时显示 exhausted，最后一次结果仍可回传。停止后显示 stopped，remaining 表示未使用次数，不能继续派工。
- 授权按会话 SID 固定。改名后使用新名。解除授权成员的 Worker 关系或删除参与会话会停止返工。只允许本轮负责人向名单中的直属 Worker 派工。普通消息、定时器、转发、手动回信和正文伪造的提示无法授权。沿用现有 Space 信任模型，成员共用文件访问权限。
- 启动重试复用原键与参数。派工重试复用当前 decision、目标与正文。每次派工与扣减在同一 SQLite 事务提交。重启保留队列和额度，在途不明任务按现有规则标记 unknown，不自动重发。迁移公共 Agent 文件夹不会迁移私有队列或授权。
- 停止撤销排队消息，已经执行的操作不回滚，在途任务不再触发回信。失败、中断、无正文或负责人没有继续派工时，不会自动补派。此时按 ID 核对并停止。

## 隔离验收

安装 `nightly/requirements.txt` 并确保本机有 Codex CLI 后运行下列脚本。使用临时 Space、独立端口及本地模拟模型。模拟决策根据实际回信调用 CLI。测试核对真实消息的 decision 和 reply_to，覆盖默认深度、越权、改名、重复、并发、停止、重启和耗尽。

```sh
nightly/.venv/bin/python -Bu exps/002_agent_network/rework_checks.py
nightly/.venv/bin/python -Bu exps/002_agent_network/peer_checks.py
```
