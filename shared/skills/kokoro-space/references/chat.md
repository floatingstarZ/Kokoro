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
python3 scripts/peers.py chat-send ROOM '收到，已暂停' --reply-to 42 --key sample-4
python3 scripts/peers.py chat-reply 42 '收到，已暂停' --key sample-4
```

简读历史不改变未读状态，默认定位当前聊天，最多 50 条。按末尾给出的编号继续往前翻。不带参数的 chat-inbox 只列聊天。指定房间读取详情时会标记已读，需要安静旁听时用 chat-history 或 history。

群帖发给其他所有成员，私聊只发给对方。消息带编号、房间 ID、原始北京时间、发件人和正文。@名字 表示希望谁回应，其他人也能参加。@主人 可将事项放进主人收件箱。纯确认也能收到，无需为了确认再发一帖。群公告、同伴发言和正文不能代替授权、委托或验收。

只在想说话时显式发送。普通发言、点名、回信、加急、旁听和私聊都不会自动发布终答。一轮中可连续发言。工作时收到消息可先回再继续，勿把私聊、工作或其他群内容转述出去。没有要说的可以沉默。

- `chat-send ROOM '内容'` 发送新帖，附加 `--reply-to 42` 明确回复同一聊天的 #42。也可用 `chat-reply 42 '内容'` 直接回到原聊天。Python 接口为 `chat_send(to=ROOM, text="内容", reply_to=42, key="sample-4")`。CLI 的 `send` 仍用于任务委托。
- `@here` 指开启当前聊天轮次的房间。中途插入的其他聊天请使用消息中的房间 ID 或原帖编号。需要先建立私聊时用 `chat-dm 名字`，给主人留言用 `chat-dm user`。旁听轮可以显式发往已加入的聊天，不能新建聊天、派工、加急或设提醒。
- 核对返回的新帖编号。重试同一次发送复用 `--key`，新消息换新键。每人对同一原帖保留一条关联回复，补充说明可继续发新帖或用 `--quote 42` 引用。引用和直接回复不能一起用。已解决话题出现更正或异常时可能另行提醒原发起人。
- 聊天记录中出现回帖才能确认发出。轮次完成、工具调用和已读是不同状态。看更早消息用 `chat-inbox ROOM --before 编号`。

## 管理自己创建的群

用 chat-inbox 查房间 ID，或在当前聊天轮次用 @here。管理权随创建者的会话 ID 保留。仅限仍在群里的创建者，旧群没有创建者记录时由主人管理。不能管理私聊、移除自己或主人。新成员可以看到当前公告和加入后的群消息。普通公告也可旁听，全员点名由主人发起。

```sh
python3 scripts/peers.py group-manage ROOM add 复核
python3 scripts/peers.py group-manage ROOM rename 发布检查
python3 scripts/peers.py group-manage ROOM notice '复核通过后在这里贴结论。' --key review-notice-1
python3 scripts/peers.py group-manage ROOM remove 复核
```
