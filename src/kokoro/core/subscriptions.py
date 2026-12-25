"""One-shot reminders, bound to identities, never to recycled display names."""

from kokoro.errors import RequestError
from kokoro.runtime import uid


def manage(s, actor, data):
    sid, op = actor["sid"], data["action"]
    if op == "subscriptions":
        return s.rows(
            """SELECT sub.id,kind,coalesce(a.name,target) AS target,event FROM subscriptions sub
                         LEFT JOIN agents a ON sub.kind='agent' AND a.sid=sub.target WHERE sub.sid=?""",
            sid,
        )
    if op == "unsubscribe":
        with s.db:
            count = s.db.execute(
                "DELETE FROM subscriptions WHERE sid=? AND id=?", (sid, data.get("id"))
            ).rowcount
        return dict(cancelled=bool(count))
    target, kind, event = data.get("target"), data.get("kind"), data.get("event")
    if not isinstance(target, str) or not 0 < len(target.strip()) <= 500:
        raise RequestError("请指定订阅目标")
    baseline = None
    if event is not None and kind != "agent":
        raise RequestError("只有 Agent 订阅支持 --event")
    if kind == "agent":
        target = s.agent(target)["sid"]
        if target == sid or event not in (None, "turn.completed", "turn.failed", "agent.crashed"):
            raise RequestError("请选择其他 Agent 和有效事件")
    elif kind == "file":
        baseline = s.triggers.fingerprint(target)
    elif kind == "group":
        if not s.one(
            """SELECT 1 FROM rooms JOIN members ON id=room
                        WHERE room=? AND sid=? AND title IS NOT NULL""",
            target,
            sid,
        ):
            raise RequestError("只能订阅本人已加入的群")
    else:
        raise RequestError("请选择 agent、group 或 file")
    with s.db:
        args = sid, kind, target, event or ""
        s.db.execute(
            """INSERT OR IGNORE INTO subscriptions(id,sid,kind,target,event,baseline)
                        VALUES(?,?,?,?,?,?)""",
            (uid(), *args, baseline),
        )
        return dict(
            s.one("SELECT id FROM subscriptions WHERE sid=? AND kind=? AND target=? AND event=?", *args)
        )


def notify(s, row, text, *, room=None):
    s.db.execute("DELETE FROM subscriptions WHERE id=?", (row["id"],))
    key = "chat-signal-" + row["id"] if room else uid()
    trigger = "subscription-group-" + room if room else "subscription-" + row["id"]
    label = "【群聊动态 · 订阅】" if room else "【订阅提醒】"
    s.enqueue(key, row["name"], row["name"], label + text, trigger, 1)


def agent(s, sid, name, event, job=None):
    matched = set()
    for row in s.rows(
        """SELECT sub.id,sub.sid,a.name FROM subscriptions sub JOIN agents a ON a.sid=sub.sid
                         WHERE kind='agent' AND target=? AND event IN ('',?) AND a.closed_at IS NULL""",
        sid,
        event,
    ):
        if row["sid"] in matched or job and s.one(
            """SELECT 1 FROM messages WHERE target_sid=? AND (reply_to=? OR id=?)""",
            row["sid"],
            job,
            "worker-alert-" + job,
        ):
            s.db.execute("DELETE FROM subscriptions WHERE id=?", (row["id"],))
        else:
            notify(s, row, f"{name} · {event}")
        matched.add(row["sid"])


def group(s, room, sender, post):
    for row in s.rows(
        """SELECT sub.id,a.name,a.sid,r.title,p.author,p.ts,p.body,p.reply,p.id AS post FROM subscriptions sub JOIN agents a ON a.sid=sub.sid
                         JOIN members m ON m.room=target AND m.sid=sub.sid
                         JOIN rooms r ON r.id=m.room AND r.title IS NOT NULL
                         JOIN posts p ON p.room=r.id AND p.id=? AND p.id>m.joined_after
                         WHERE sub.kind='group' AND target=? AND sub.sid!=? AND a.closed_at IS NULL
                           AND a.patrol_sid IS NULL AND (NOT ? OR a.owner_sid IS NULL)""",
        post,
        room,
        sender,
        bool(s.scope),
    ):
        if s.one("SELECT 1 FROM inbox WHERE post=? AND sid=?", post, row["sid"]):
            s.db.execute("DELETE FROM subscriptions WHERE id=?", (row["id"],))
        else:
            title = " ".join(row["title"].split())
            author = "主人" if row["author"] == "user" else "同伴 " + row["author"]
            from kokoro.core.chat_activity import references, stamp
            notify(s, row, f"群「{title}」#{post} 来自{author} · {stamp(row['ts'])}{references(s, row)}，只读追溯 thread {post} --room {room}。终答不会自动发送，发言请用 chat-send {room}。\n{row['body']}", room=room)


def files(s, fingerprint):
    for row in s.rows("""SELECT sub.*,a.name FROM subscriptions sub JOIN agents a ON a.sid=sub.sid
                         WHERE kind='file' AND a.closed_at IS NULL"""):
        try:
            current = fingerprint(row["target"])
        except (OSError, ValueError):
            notify(s, row, "文件已不可监听，订阅停止。")
            continue
        if current != row["baseline"]:
            notify(s, row, f"共享 workspace 文件变化 · {row['target']}")
