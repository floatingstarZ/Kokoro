"""On-demand views over chat posts. A read, a catch-up and a decision are independent."""

import re

from kokoro.errors import Conflict, RequestError

QUOTE = re.compile(r"^「引用 #([1-9][0-9]{0,15})」\n")
ACK = re.compile(r"(?:收到|好[的哒]?|谢谢[你啦]?|感谢|明白了?|了解|辛苦了|ok|thanks?|👍|[\s，,。.！!])+",
                 re.IGNORECASE)
ALERT = re.compile(r"更正|纠正|改为|改成|取消|撤回|作废|推翻|暂停|停止|失败|异常|阻塞|卡住|返工|报错|"
                   r"\b(?:failed|failure|blocked|error|correction|cancelled|reverted)\b", re.IGNORECASE)
QUESTION = re.compile(r"[?？]|请(?:你|确认|看|检查|回复|处理|决定)|能否|怎么|是否|怎么办|\bplease\b", re.IGNORECASE)
UPDATE = re.compile(r"完成|通过|已修|已合|已发布|结论|决定|目标|计划|方案|进展|开始|上线|"
                    r"\b(?:done|completed|fixed|merged|released|decision|goal)\b", re.IGNORECASE)
CATEGORIES = ("todo", "waiting", "updates", "other")


NORMAL = re.compile(r"(?:没有|未见|未发现|无|零|(?<!\d)0[ 项个次]*)(?:异常|失败|阻塞|报错)|"
                    r"(?:已)?(?:停止|取消|关闭)(?:了)?(?:临时|定时)?(?:心跳|提醒|定时器)")
GOAL = re.compile(r"^(?:【目标】|目标|当前目标|本轮目标|实验目标|这次的目标|goal[:：])", re.IGNORECASE)


def preview(body, tag, query):
    if len(body) <= 180:
        return body
    match = body.casefold().find(query.casefold()) if query else -1
    if match < 0 and tag in ("alert", "question"):
        hit = (ALERT if tag == "alert" else QUESTION).search(body)
        match = hit.start() if hit else -1
    if 0 <= match < 103:
        return body[:179] + "…"
    start = min(len(body) - 105, match - 30) if match >= 103 else len(body) - 105
    return body[:72] + "…" + body[start:start + 105] + ("…" if start + 105 < len(body) else "")


def signal(body):
    body = QUOTE.sub("", body)
    if ACK.fullmatch(body):
        return "ack"
    if ALERT.search(NORMAL.sub("", body)):
        return "alert"
    if QUESTION.search(body):
        return "question"
    return "update" if UPDATE.search(body) else ""


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS chat_done(post INTEGER, sid TEXT, PRIMARY KEY(post,sid));
        CREATE TABLE IF NOT EXISTS chat_closed(root INTEGER PRIMARY KEY, through INTEGER);
    """)
    if "caught" not in {r[1] for r in db.execute("PRAGMA table_info(members)")}:
        with db:
            db.execute("ALTER TABLE members ADD COLUMN caught INTEGER NOT NULL DEFAULT 0")
            db.execute("UPDATE members SET caught=seen")


def retire_notification(s, post, sid):
    """Skip redundant group notifications. Preserve the separate DM delivery contract."""
    s.db.execute(
        """UPDATE messages SET state='cancelled'
           WHERE id=(SELECT i.job FROM inbox i JOIN posts p ON p.id=i.post
                     JOIN rooms r ON r.id=p.room WHERE i.post=? AND i.sid=?
                     AND i.steered IS NULL AND r.title IS NOT NULL)
             AND state='queued' AND turn IS NULL AND target_sid=?
             AND (id GLOB 'chat-job-*' OR id GLOB 'chat-receipt-*')""",
        (post, sid, sid),
    )


def number(value, low=1, high=2**53-1):
    if type(value) is not int or not low <= value <= high:
        raise RequestError("消息编号或范围无效")
    return value


def visible(s, room, post):
    if not s.one("SELECT 1 FROM posts WHERE room=? AND id=? AND id>?",
                 room["id"], number(post), room["joined_after"]):
        raise RequestError("该消息在当前聊天中不可见")
    return post


def closed_origin(s, room, ref, before):
    """Follow only this quote chain, never load a whole room on the send path."""
    while room["joined_after"] < ref < before:
        row = s.one("""SELECT p.sid,p.reply,substr(p.body,1,32),c.root
                       FROM posts p LEFT JOIN chat_closed c ON c.root=p.id
                       WHERE p.id=? AND p.room=?""", ref, room["id"])
        if not row:
            break
        if row[3]:
            return ref, row[0]
        quote = QUOTE.match(row[2])
        before, ref = ref, row[1] or (int(quote[1]) if quote else 0)
    return None, None


def classify(p, sid, parent, owner, tag, dest):
    """Addressed work wins over heuristics. A quote answers only its own parent."""
    if p["sid"] == sid:
        if parent and parent["sid"] != sid:
            parent["answered"] = True
        pending = [v for v in dest.values() if v not in ("answered", "cancelled", "removed")]
        issues = [v for v in pending if v not in ("running", "queued", "accepted", "sending")]
        p["state"] = (issues or pending or [""])[0]
        p["category"] = "todo" if issues else "waiting" if pending else ""
        p["direct"] = False
        return

    body = p["body"]
    user_dm = not p["title"] and p["kind"] != "reply"
    to_user = sid == "user" and tag != "ack" and (user_dm or re.search(r"(?<![\w@])@主人(?![\w.-])", body))
    feedback = parent and parent["sid"] == sid
    p["direct"] = sid in dest or bool(to_user)
    p["state"] = dest.get(sid, "")
    addressed = p["direct"] and p["state"] not in ("answered", "cancelled", "removed")
    followup = feedback and not p["state"] and (tag == "alert" or tag == "question" and "@" not in body)
    if addressed or followup:
        p["category"] = "todo"
    elif tag != "ack" and (feedback or tag in ("update", "alert") or p["kind"] in ("notice", "announce")
                           or parent and owner == sid):
        p["category"] = "updates"
    else:
        p["category"] = "other"


def context(s, sid, room, query):
    # Build threads only after applying membership. A guessed quote, another room
    # or a pre-join parent must never contribute its text, status or other children.
    scope = " AND p.room=?" if room else ""
    args = (sid, room["id"]) if room else (sid,)
    targets = {}
    for row in s.db.execute("""
        SELECT i.post,i.sid,CASE
          WHEN a.id IS NOT NULL THEN 'answered'
          WHEN i.steered IS NULL THEN coalesce(j.state,'removed')
          WHEN i.steered='unknown' THEN 'unknown'
          WHEN j.state='running' THEN 'accepted' ELSE 'unanswered' END
        FROM members m JOIN posts p ON p.room=m.room AND p.id>m.joined_after
        JOIN inbox i ON i.post=p.id LEFT JOIN messages j ON j.id=i.job
        LEFT JOIN posts a ON a.sid=i.sid AND a.reply=p.id
        WHERE m.sid=? AND (i.sid=m.sid OR (p.sid=m.sid AND i.job NOT GLOB 'chat-receipt-*'))""" + scope, args):
        targets.setdefault(row[0], {})[row[1]] = row[2]
    posts, topics = {}, {}
    # Posts are append-only. Cache just the signal, never names, text or membership.
    signals = s.chat_signals
    rows = s.db.execute("""
        SELECT p.id,p.room,r.title,p.sid,p.author,p.ts,p.kind,p.reply,p.body,
            m.seen,m.caught,c.through,d.post done, r.notice
        FROM members m JOIN rooms r ON r.id=m.room JOIN posts p ON p.room=m.room AND p.id>m.joined_after
        LEFT JOIN chat_done d ON d.post=p.id AND d.sid=m.sid LEFT JOIN chat_closed c ON c.root=p.id
        WHERE m.sid=?""" + scope + " ORDER BY p.id", args)
    for row in rows:
        p = dict(row)
        key, body = p["id"], p["body"]
        p["hit"] = not query or query.casefold() in body.casefold()
        p["goal"] = key == p.pop("notice") or bool(GOAL.match(body))
        quote = QUOTE.match(body)
        ref = p["reply"] or (int(quote[1]) if quote else None)
        parent = posts.get(ref)
        if not parent or parent["room"] != p["room"]:
            parent = None
        root = p["root"] = parent["root"] if parent else key
        if root == key:
            topics[root] = {"count": 0, "owner": p["sid"], "subject": body[:64], "resolved": bool(p["through"])}
        info = topics[root]
        info["count"] += 1
        info["latest"] = key
        if key not in signals:
            if len(signals) >= 32768:
                signals.clear()
            signals[key] = signal(body)
        tag = signals[key]
        if tag == "alert":
            info["change"] = key
        if info["resolved"] and key != root and key > posts[root]["through"] and tag != "ack":
            info["resolved"] = False
        classify(p, sid, parent, info["owner"], tag, targets.get(key, {}))
        p["body"] = preview(body, tag, query)
        posts[key] = p
    return posts, topics


def handle(s, sid, room, data):
    op, mode = data["action"], data.get("mode", "inbox")
    if mode not in ("inbox", "catchup", "topics", "thread", "search"):
        raise RequestError("未知收件箱视图")
    if not room and (op != "chat-focus" or mode not in ("inbox", "search")):
        raise RequestError("请选择聊天")
    if op == "chat-caught":
        through = visible(s, room, data.get("through"))
        with s.db:
            s.db.execute("UPDATE members SET caught=max(caught,?) WHERE room=? AND sid=?", (through, room["id"], sid))
        return {"through": max(room["caught"], through)}
    query, author = data.get("q", ""), data.get("author", "")
    if not all(isinstance(t, str) and len(t) <= 500 for t in (query, author)):
        raise RequestError("请输入有效的关键词或发言人")
    for field in ("resolved", "mine", "include_other"):
        if field in data and type(data[field]) is not bool:
            raise RequestError("筛选条件无效")
    before = number(data.get("before", 2**53), high=2**53)
    limit = number(data.get("limit", 20), high=50)
    since = number(data["since"], low=0) if "since" in data else None
    category = data.get("category")
    if category is not None and category not in CATEGORIES:
        raise RequestError("未知收件箱分类")
    selected = visible(s, room, data.get("post")) if mode == "thread" or op != "chat-focus" else None
    posts, topics = context(s, sid, room, query)
    if op == "chat-topic":
        root = posts[selected]["root"]
        topic = topics[root]
        if sid not in ("user", topic["owner"]) or "resolved" not in data:
            raise RequestError("仅主人或话题发起者可更改状态")
        if "through" in data and number(data["through"]) != topic["latest"]:
            raise Conflict("话题有新消息，请重新查看")
        with s.db:
            if data["resolved"]:
                s.db.execute("INSERT OR REPLACE INTO chat_closed VALUES(?,?)", (root, topic["latest"]))
            else:
                s.db.execute("DELETE FROM chat_closed WHERE root=?", (root,))
        return {"root": root, "resolved": data["resolved"]}

    buckets = {k: [] for k in CATEGORIES}
    rows, folded = [], {}
    unread, goal = 0, None
    summary = mode in ("inbox", "catchup")
    # The Web catch-up is a timeline. Keep the concise, folded view for CLI
    # callers unless they explicitly request every incoming post.
    timeline = mode == "catchup" and data.get("include_other", False)
    for key, p in reversed(posts.items()):
        topic = topics[p["root"]]
        unread += p["sid"] != sid and key > p["seen"]
        del p["seen"]
        cutoff = p["caught"] if since is None else since
        del p["caught"]
        p.pop("through")
        done, answered = p.pop("done"), p.pop("answered", False)
        direct, hit = p.pop("direct"), p.pop("hit")
        group = p["category"]
        if group == "todo" and (done or answered):
            group = p["category"] = "other"
        if op == "chat-done" and key == selected:
            if not done and group != "todo":
                raise RequestError("这不是你的待办")
            with s.db:
                s.db.execute("INSERT OR IGNORE INTO chat_done VALUES(?,?)", (key, sid))
                retire_notification(s, key, sid)
            return {"post": key}
        p.update(topic)
        if key >= p.get("change", 0):
            p.pop("change", None)
        if p.pop("goal") and mode == "catchup" and goal is None:
            goal = dict(p)
        if summary:
            if not group or (group in ("updates", "other") and key <= cutoff):
                continue
            p["count"] = 1
            if group == "updates" and not timeline:
                token = (p["room"], p["root"] if topic["count"] > 1 or len(p["body"]) > 176
                         else (p["sid"], p["body"]))
                if token in folded:
                    folded[token]["count"] += 1
                    continue
                folded[token] = p
            buckets[group].append(p)
            if timeline and group in ("updates", "other"):
                rows.append(p)
        elif mode == "topics":
            if key == topic["latest"] and topic["resolved"] == data.get("resolved", topic["resolved"]):
                rows.append(p)
        elif mode == "thread":
            if p["root"] == posts[selected]["root"]:
                rows.append(p)
        elif hit and (not author or p["author"] == author) and (
                not data.get("mine") or direct) and key > (since or 0):
            rows.append(p)
    if summary:
        recent = rows if timeline else buckets["updates"]
        rows = buckets[category] if category else buckets["todo"] + buckets["waiting"] + recent
    if "before" in data:
        if summary and not category:
            pos = next((i for i, p in enumerate(rows) if p["id"] == before), None)
            if pos is None:
                raise Conflict("收件箱已变化，请刷新")
            rows = rows[pos + 1:]
        else:
            rows = [p for p in rows if p["id"] < before]
    page = rows[:limit]
    if mode == "thread" and page:
        ids = [p["id"] for p in page]
        params = ",".join("?" for _ in ids)
        bodies = dict(s.db.execute(f"SELECT id,body FROM posts WHERE id IN ({params})", ids))
        for p in page:
            p["body"] = bodies[p["id"]]
    return {"items": page, "goal": goal, "counts": {k: len(v) for k, v in buckets.items()},
            "unread": unread, "more": len(rows) > limit, "through": max(posts, default=0)}
