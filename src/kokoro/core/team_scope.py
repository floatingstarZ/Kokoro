"""Opt-in peer message boundaries for a new, dedicated async team Space."""

from kokoro.errors import RequestError


def enable(s, data):
    roles = (data.get("lead"), data.get("observer"))
    if not all(isinstance(sid, str) and sid for sid in roles) or roles[0] == roles[1]:
        raise RequestError("请指定不同的负责人和观察者")
    for sid in roles:
        s.by_sid(sid)
    if (
        s.scope
        or s.one("SELECT 1 FROM messages LIMIT 1")
        or s.one("SELECT 1 FROM agents WHERE thread IS NOT NULL OR owner_sid IS NOT NULL OR profile IS NOT NULL")
    ):
        raise RequestError("只能在未投递任务的新实验空间启用")
    with s.db:
        s.db.execute("INSERT INTO team_scope VALUES(?,?)", roles)
    s.scope = roles
    return {"enabled": True}


def transcript(s, condition, args, limit):
    # Never include raw turns, partial output or private commentary. A return
    # receipt is visible, but its recipient's next decision is not part of it.
    if type(limit) is not int or not 1 <= limit <= 100:
        raise RequestError("条数应为 1–100")
    return s.rows(
        f"""
        SELECT m.id,m.sender,m.name,m.ts,m.body,m.state,m.reply_to,
               CASE WHEN m.state='completed' AND r.seq IS NOT NULL AND m.reply_to IS NULL
                    THEN coalesce(r.answer,m.output) ELSE '' END AS output
        FROM messages m LEFT JOIN replies r ON m.id=r.message
        WHERE m.id NOT GLOB 'chat-*' AND ({condition})
        ORDER BY m.rowid DESC LIMIT ?""",
        *args,
        limit,
    )[::-1]


def peer(s, agent, data):
    """Return a scoped response, or None to run an allowed standard operation."""
    op, name = data.get("action"), data.get("name")
    sid, owner = agent["sid"], agent["owner_sid"]
    lead, observer = s.scope
    if op == "list":
        result = s.action({"action": "list"}, agent["name"])
        result["timers"] = [t for t in result["timers"] if t["name"] == agent["name"]]
        keys = ("name", "sid", "owner_sid", "owner_name", "state", "queued", "closed_at")
        result["agents"] = [{k: a[k] for k in keys} for a in result["agents"]]
        return result
    if op in ("read", "status"):
        if op == "read" and name in ("@me", agent["name"]):
            return transcript(s, "target_sid=?", (sid,), data.get("limit", 5))
        if op == "status":
            rows = transcript(s, "m.id=? AND (sender_sid=? OR target_sid=?)", (data.get("id"), sid, sid), 1)
            if rows:
                return rows[0]
        raise RequestError("只可读取本人消息，旁观请用 watch")
    if owner:
        # No timers, group membership, independent outgoing work or delegation.
        if op == "chat-inbox" and not data.get("room"):
            return {"rooms": [], "people": {}, "states": {}}
        raise RequestError("实验 Worker 只能被动接单，由系统回传最终结果")
    if op in ("chat-inbox", "chat-send", "chat-reply",
              "chat-focus", "chat-topic", "chat-caught", "chat-done", "retire"):
        return None
    if op == "heartbeat" and sid in (lead, observer):
        return None
    if op in ("worker", "release") and sid == lead:
        return None
    if op in ("watch", "observe", "send"):
        worker = s.agent(name)
        if worker["owner_sid"] == lead:
            if op == "send" and sid == lead and data.get("return_result") is True:
                return None
            if op == "observe" and sid == lead and s.agent(data.get("observer"))["sid"] == observer:
                grant = None if data.get("off") else observer
                with s.db:
                    s.db.execute("UPDATE agents SET observer_sid=? WHERE sid=?", (grant, worker["sid"]))
                return {"worker": name, "observing": bool(grant)}
            if op == "watch" and sid == observer == worker["observer_sid"]:
                wid = worker["sid"]
                return transcript(
                    s,
                    """(sender_sid=? AND target_sid=?) OR
                                        (sender_sid=? AND target_sid=?)""",
                    (lead, wid, wid, lead),
                    data.get("limit", 10),
                )
    raise RequestError("此操作超出实验角色的消息范围")
