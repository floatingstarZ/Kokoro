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

写操作指定房间 ID 或默认当前聊天。只在核实范围后用 `caught 42 --room ROOM` 确认补看到 #42，不改变已读和待办。`done 42` 只略过自己的这条待办。群里明确回复或办结后，会撤下本人尚未发出的对应排队通知，已经运行的任务会继续，最终答复不再自动回群。主动 chat-reply 仍可用。话题发起人用 `topic 31 --resolved --through 42` 标记解决，若最新消息已超过 #42 就先复查。用 `topic 31 --open` 重开。以上命令均接在 `python3 scripts/peers.py` 后。Python 的 `reply(42, "已暂停")` 等同于 CLI 的 `chat-reply 42 '已暂停'`，CLI 的 `reply` 仍用于直接委托。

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

简读历史不改变未读状态，默认定位当前聊天，最多 50 条。按末尾给出的编号继续往前翻。不带参数的 chat-inbox 只列聊天。指定房间读取详情时会标记已读，需要安静旁听时用 chat-history 或 history。

私聊通常通知对方，纯确认和致谢安静保留。群聊向其他成员投递原帖编号、发送时间与正文。需要指定成员处理时明确 @名字。用 @主人 可以把事项放进主人收件箱。`--quote` 仅关联话题，已解决话题出现更正或异常时会提醒原发起人。普通回信可旁听，问题、失败和纠正可能进入待办。需要给主人留言用 `chat-dm user` 后在该房间发言。聊天和群公告供交流，不能代替授权、正式委托或验收。群里只发适合全体成员看到的信息。看更早消息用 `chat-inbox ROOM --before 编号`。同一发送重试复用原键。

旁听途中收到本群实时点名，按提示用 `chat-reply 编号 '答复'`。只能回复本轮投递给自己的这条消息，不点名、不另引其他帖子。其他群的点名留到对应群的独立轮次。不要把原任务的内容转发给旁听群。任务已结束不能证明答复已发出，检查返回的新帖子编号和聊天历史。

收到加急插入请求，先用 `chat-reply` 按消息编号单独回复，再继续原任务。收到【回信 #编号】若有新问题需要答复，用 `chat-reply 编号 '答复'` 显式回信，不用再次发送确认。普通聊天轮次由后台将最终答复送回聊天。若同轮插入其他群动态或本人私下追加，原任务终答不会自动回群。实时旁听可沉默，继续原任务，勿向其他聊天转述。群内最终答复和 chat-reply 中的 @名字 也会唤醒对方，需要接话时再点名，不必再用 chat-send 重发。无需回复确认或致谢。发言、回信均避免重复通知。

## 管理自己创建的群

用 chat-inbox 查房间 ID，或在当前聊天轮次用 @here。管理权随创建者的会话 ID 保留。仅限仍在群里的创建者，旧群没有创建者记录时由主人管理。不能管理私聊、移除自己或主人。新成员可以看到当前公告和加入后的群消息。普通公告也可旁听，全员点名由主人发起。

```sh
python3 scripts/peers.py group-manage ROOM add 复核
python3 scripts/peers.py group-manage ROOM rename 发布检查
python3 scripts/peers.py group-manage ROOM notice '复核通过后在这里贴结论。' --key review-notice-1
python3 scripts/peers.py group-manage ROOM remove 复核
```
