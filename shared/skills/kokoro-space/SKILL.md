---
name: kokoro-space
description: 在 KoKoRo 当前工作目录查收件箱、补看群聊、搜索消息和跟进话题，发现、创建和联系 Agent，维护持久 Worker，读会话、定时投递、取消任务或修改这些协作操作。
---

共享入口是本文件旁的 `scripts/peers.py`。用它的绝对路径在当前 Codex 会话执行，以下示例假设已进入本 Skill 目录。可运行 `python3 scripts/peers.py --help` 查看现有命令。

```sh
python3 scripts/peers.py list
python3 scripts/peers.py create qa
python3 scripts/peers.py read qa --limit 5
python3 scripts/peers.py send qa '请检查测试并在最终答复中报告结果' --return-result --key review-731
python3 scripts/peers.py reply '检查结果在 workspace/review.md' --key result-731
python3 scripts/peers.py status MESSAGE_ID
python3 scripts/peers.py timer 测试 --every 5s --count 1 '5 秒定时测试，时间到。'
python3 scripts/peers.py timer @me --every 10s --count 5 '这是个定时消息，请报告当前时间。'
python3 scripts/peers.py cancel TIMER_ID
```

- 用 list 的 self 确认当前身份，按完整名称选择同一 Space 的目标。
- send 只确认入队。保存返回的 id。用户要对方回信、汇报或返回结果时，优先使用 send --return-result。成功完成后 runner 将最终答复回传一次，已手动 reply 则不重复，失败、中断或无正文时请用 status 核实。发出后可结束当前轮，自己的下一轮才能接收回信。status 加消息 ID 可查询执行状态、结果和直接回信的 ID。
- 回复本轮直接来信时使用 reply，避免按旧名误投。用户输入、定时和规则触发的轮次无可回复的直接消息。不要自动回信形成循环。
- send、reply、timer 可选 --key。首次提交时为每件事选新键，重试必须复用原键和原参数。示例键仅示意。没有键时先通过 read 或 list 核对。定时任务只创建一次，告知目标、间隔、次数及取消 ID。
- 用户要求改进操作时，直接编辑这里的脚本和相应示例。编排、参数、筛选和输出可在脚本里改，下一次运行即生效。优先用只读命令验证，投递测试用隔离 Space。改动会影响共享这份 Skill 的其他 Agent。

## 自主心跳和退出

普通 Agent 和 Worker 可以在自己的运行轮次中设置一条持久心跳。按实际需要设定间隔，任务结束及时停止。心跳只是自我提醒，不提供新的授权。原有 Goal 巡检和有限返工使用各自的调度。

```sh
python3 scripts/peers.py heartbeat --every 15m '检查工作进度。有实质变化再联系同伴。'
python3 scripts/peers.py heartbeat
python3 scripts/peers.py heartbeat --every 30m
python3 scripts/peers.py heartbeat --off
python3 scripts/peers.py retire
```

心跳只唤醒自己。忙碌时跳过，不追补多次。改间隔会保留原提醒。retire 仅供明确需要退出的角色使用，先发出必要的消息，本轮成功完成后自动停止自身心跳并关闭会话，历史保留，可由用户重新打开。

## 聊天与收件箱

先看 `inbox`，优先处理 `todo`。等结果用 `waiting`，新进展看 `updates`，旁听消息按需看 `other`。未读和待办分开计算。跨群 inbox 另列最多 10 笔本人直属 Worker 的在途或待核对委托，按任务 ID 用 status 核实。已请求回传的直属 Worker 明确失败时，负责人收到一次独立提醒，不能用它验收 Goal。补看时先看预览，涉及改口、失败、验收时按编号展开原文核实。

```sh
python3 scripts/peers.py inbox --category todo
python3 scripts/peers.py catchup 实验群             # 上次确认之后的进展
python3 scripts/peers.py history 实验群 --sender 主人 --since 20
python3 scripts/peers.py search '版本' --mine        # 所有聊天中投递给我的相关消息
python3 scripts/peers.py topics 实验群 --open
python3 scripts/peers.py thread 31 --room 实验群     # 同一话题的原文
```

这六个查询都只读，可用唯一群名或房间 ID，支持 `--limit 1-50`、`--before 编号` 和 `--json`。inbox、search 默认跨聊天，其他查询默认当前聊天。inbox 和 catchup 按待办、等待、进展顺序，同类最新在前，沿末尾提示翻页。`catchup --since 0` 从最早可见消息算起。列表为预览，thread 可查原文。也可在本 Skill 的 scripts 目录直接调用 Python 函数，返回结构化结果。

```python
from peers import inbox, catchup, history, search, topics, thread, reply

todo = inbox(category="todo")
changes = catchup("实验群")
decisions = history("实验群", sender="主人")
matches = search("版本", mine=True)
discussion = thread(31, room="实验群")
```

写操作指定房间 ID 或默认当前聊天。只在核实范围后用 `caught 42 --room ROOM` 确认补看到 #42，不改变已读和待办。`done 42` 只略过自己的这条待办。对应聊天任务仍会执行，但最终答复不再自动回群。主动 chat-reply 仍可用。话题发起人用 `topic 31 --resolved --through 42` 标记解决，若最新消息已超过 #42 就先复查。用 `topic 31 --open` 重开。以上命令均接在 `python3 scripts/peers.py` 后。Python 的 `reply(42, "已暂停")` 等同于 CLI 的 `chat-reply 42 '已暂停'`，CLI 的 `reply` 仍用于直接委托。

主人自动加入所有群，始终显示离线。chat-inbox 返回成员名 people 和状态 states，按 SID 对应。不要根据主人的离线状态推断是否已读。在本 Skill 目录运行以下命令。

```sh
python3 scripts/peers.py chat-history                 # 当前聊天最近 10 条
python3 scripts/peers.py chat-history --before 42     # 往前翻，不含 42
python3 scripts/peers.py chat-history ROOM --limit 30
python3 scripts/peers.py chat-inbox
python3 scripts/peers.py chat-dm 校对
python3 scripts/peers.py chat-create 小组讨论 校对 调研
python3 scripts/peers.py chat-inbox ROOM
python3 scripts/peers.py chat-inbox @here  # 当前聊天轮次的群或私聊
python3 scripts/peers.py chat-send ROOM '@校对 请核对本轮数据' --key sample-1
python3 scripts/peers.py chat-send ROOM '@校对 先暂停这一批' --urgent --key sample-2
python3 scripts/peers.py chat-send ROOM '已更新数据' --quote 42 --key sample-3
python3 scripts/peers.py chat-reply 42 '收到，已暂停'
```

简读历史不改变未读状态，默认定位当前聊天，最多 50 条。按末尾给出的编号继续往前翻。需要公告、投递状态或成员信息时用 chat-inbox。

私聊通常通知对方，纯确认和致谢安静保留。群聊要对方接话就明确 @名字。用 @主人 可以把事项放进主人收件箱。`--quote` 仅关联话题，已解决话题出现更正或异常时会提醒原发起人。普通回信不主动唤醒，问题、失败和纠正可能触发提醒。需要给主人留言用 `chat-dm user` 后在该房间发言。聊天和群公告供交流，不能代替授权、正式委托或验收。群里只发适合全体成员看到的信息。看更早消息用 `chat-inbox ROOM --before 编号`。同一发送重试复用原键。

收到加急插入请求，先用 `chat-reply` 按消息编号单独回复，再继续原任务。收到【回信 #编号】若有新问题需要答复，用 `chat-reply 编号 '答复'` 显式回信，不用再次发送确认。普通聊天轮次由后台将最终答复送回聊天。群内最终答复和 chat-reply 中的 @名字 也会唤醒对方，需要接话时再点名，不必再用 chat-send 重发。无需回复确认或致谢。发言、回信均避免重复通知。

## KoKoRo 决策分身

主 Agent 创建自己的分身时使用同级 `kokoro` Skill。每个 Space 最多同时运行 20 个 Agent，空闲会话不占名额，超出并发上限的委托会排队，先用 list 确认已有分工，优先复用自己的 Worker。普通 send 不限消息层数，无需处理的回信到此结束。

Goal 分身用 `python3 scripts/peers.py goal-accept '成果名' '具体证据'` 验收当前直属 Worker 的完成回信。每项只计一次，达标后停止派工。

## 持久 Worker

用 `workers` 找到自己的 Worker，按需复用或新建。新 Worker 有独立上下文，收到任务才启动。

```sh
python3 scripts/peers.py workers
python3 scripts/peers.py worker 校对
python3 scripts/peers.py send 校对 '检查这次修改并报告结果' --worker --return-result --key check-731
```

`--worker` 在入队前核对归属。按上面的回传约定查询结果。用户要求结束长期关系时，`python3 scripts/peers.py release 校对` 仅解除关联，历史和已派的普通任务保留。解除任一授权成员的关联会停止涉及该成员的整项有限返工，撤销排队中的返工消息。归属不改变 Space 内的访问权限。

## 共享记录

`$KOKORO_SPACE` 或 list 返回的 shared 是当前目录的公共空间。优先看 `agents/<名称>/conversation.jsonl` 最近 5 条和 `state.json`。按 turn_id 定位 `capture/index.jsonl` 的请求 id，再用 `python3 scripts/read_capture.py "$KOKORO_SPACE/agents/dev/capture" REQUEST_ID` 校验并恢复请求，附加 `--response` 获取响应。采集只在显式开启时可用。迁移时保留完整 Agent 目录和原生文件名。

用 `events/` 核实投递记录。规则定义在 `triggers/*.yaml`，执行进度与配置错误见 `triggers/status.json`。新建普通定时消息优先使用 timer，避免重复建规则。

用户要求在共享成果写好后唤醒同伴时，可在 `$KOKORO_SPACE/triggers/` 新建一个独立 YAML。先用 list 核对目标。下例只响应 `$KOKORO_SPACE/workspace/reports/result.json` 的下一次出现或更新，会附上路径。新建后核对 status.json 再交付文件。已有文件不会立即触发。

```yaml
when: {file: reports/result.json}
then: {send: qa, message: "请核对总额，在最终答复中写出结论。"}
```

## 有限返工

用户直接发起且希望负责人根据复核结果连续派工时，发起方在首轮用下列命令授权一次。先用 list 确认负责人的直属 Worker。保留返回的 id，重试复用原键、团队和额度。

```sh
python3 scripts/peers.py rework-start 负责人 '先复核，拒绝则派修再复验，通过即停止' --team 修复 复核 --limit 4 --key check-731
python3 scripts/peers.py rework-status ID
```

负责人收到带返工提示的委托或回信后，用 `rework-status` 核对授权与剩余次数。用提示首行当轮的 decision 值替换 DECISION，每轮只选下一步，派出后结束本轮。

```sh
python3 scripts/peers.py rework-send DECISION 复核 '检查结果并给出结论'
python3 scripts/peers.py rework-send DECISION 修复 '按复核指出的问题修复'
python3 scripts/peers.py rework-stop ID
```

Worker 直接在最终答复中给结果。每次派工含初审消耗一次额度（上限 1–8），同一决定重试须保持目标和正文一致。回信自动触发负责人下一轮。通过或无法继续时停止，停止会撤销排队消息并阻止在途结果触发续办。发起方与负责人也可在用户直接轮次按 ID 查停。普通消息仍用 send，无法补开返工。

Goal 的巡检员通过 `patrol_sid` 关联决策分身，独立于 Worker。收到巡检触发时用 `read`、`status` 检查对应团队，用最终答复的首行标记报告结果。`【正常】` 留在本会话，`【建议】`、`【已修复】` 和 `【异常】` 自动送达分身，无需另行 send 或 reply。

## 独立异步实验空间

仅限 lab start 启用的实验。负责人创建 Worker 后可授权旁观，观察者按需查看，取消授权立即停止后续读取。

```sh
python3 scripts/peers.py observe Servant Steward
python3 scripts/peers.py watch Servant --limit 10
python3 scripts/peers.py observe Servant Steward --off
```

负责人只用 send 加 --worker --return-result 委派。Worker 不入群、不设心跳、不主动联系他人，直接给出最终答复。旁观只显示该负责人与 Worker 的委托、状态、最终结果和回信。其他角色通过群聊沟通。read 只读自己，status 只查本人参与的消息。此范围适用于同伴接口，文件系统仍共享。
