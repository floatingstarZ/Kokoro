# 提醒与记录

只等下一次变化时用 subscribe。提醒发给自己，触发一次即结束，重复订阅同一条件返回同一 ID。一次事件同时命中多条 Agent 订阅时，每位订阅者只收到一次提醒。跨重启保留。需要定期自查用 heartbeat，固定次数用 timer，已知某项委托需要结果优先用 send --return-result。

```sh
python3 scripts/peers.py subscribe agent 校对 --event turn.failed
python3 scripts/peers.py subscribe group ROOM
python3 scripts/peers.py subscribe file reports/result.json
python3 scripts/peers.py subscriptions
python3 scripts/peers.py unsubscribe SUBSCRIPTION_ID
```

Agent 事件可选 turn.completed、turn.failed、agent.crashed，省略则匹配三种中的下一次。提醒只含状态，不带任务正文，定时和订阅轮次不触发完成提醒。群订阅只看自己加入的群，下一条他人发言或回信只提示原文编号。已被点名时沿用原投递。文件路径相对共享 workspace，监听出现、变化或删除，禁止越界和符号链接。

## 有限次定时

```sh
python3 scripts/peers.py timer 测试 --every 5s --count 1 '5 秒定时测试，时间到。'
python3 scripts/peers.py timer @me --every 10s --count 5 '这是个定时消息，请报告当前时间。'
python3 scripts/peers.py cancel TIMER_ID
```
## 自主心跳和退出

普通 Agent 和 Worker 可以在自己的运行轮次中设置一条持久心跳。按实际需要设定间隔，任务结束及时停止。心跳只是自我提醒，不提供新的授权。原有 Goal 巡检和有限返工使用各自的调度。

```sh
python3 scripts/peers.py heartbeat --every 15m '检查工作进度。有实质变化再联系同伴。'
python3 scripts/peers.py heartbeat
python3 scripts/peers.py heartbeat '只改已有心跳的提醒文字，保留下次时间、间隔和截止时间'
python3 scripts/peers.py heartbeat --every 30m
python3 scripts/peers.py heartbeat --every 3h --until 2030-06-03T06:00:00+08:00
python3 scripts/peers.py heartbeat --off
python3 scripts/peers.py retire
```

用 `--until` 指定带时区的截止时间。到期后后台移除心跳和未开始的心跳消息，已经运行的轮次可正常收尾。调整间隔或提示时原截止时间保留。

心跳只唤醒自己。忙碌时跳过，不追补多次。改间隔会保留原提醒。retire 仅供明确需要退出的角色使用，先发出必要的消息，本轮成功完成后自动停止自身心跳并关闭会话，历史保留，可由用户重新打开。

## 共享记录

`$KOKORO_SPACE` 或 list 返回的 shared 是当前目录的公共空间。优先看 `agents/<名称>/conversation.jsonl` 最近 5 条和 `state.json`。按 turn_id 定位 `capture/index.jsonl` 的请求 id，再用 `python3 scripts/read_capture.py "$KOKORO_SPACE/agents/dev/capture" REQUEST_ID` 校验并恢复请求，附加 `--response` 获取响应。采集只在显式开启时可用。迁移时保留完整 Agent 目录和原生文件名。

用 `events/` 核实投递记录。规则定义在 `triggers/*.yaml`，执行进度与配置错误见 `triggers/status.json`。新建普通定时消息优先使用 timer，避免重复建规则。

用户要求在共享成果写好后唤醒同伴时，可在 `$KOKORO_SPACE/triggers/` 新建一个独立 YAML。先用 list 核对目标。下例只响应 `$KOKORO_SPACE/workspace/reports/result.json` 的下一次出现或更新，会附上路径。新建后核对 status.json 再交付文件。已有文件不会立即触发。

```yaml
when: {file: reports/result.json}
then: {send: qa, message: "请核对总额，在最终答复中写出结论。"}
```
