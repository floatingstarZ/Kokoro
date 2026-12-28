"""Durable chat changes. Feed live turns first, otherwise deliver on an idle turn."""

from datetime import datetime, timedelta, timezone
import json
import time

from websockets.exceptions import ConnectionClosed

from kokoro.errors import RequestError
from kokoro.infra.app_server import AppServerRpcError
from kokoro.runtime import uid

PREFIX = "chat-listen-"


def init(db):
    # No scan/backfill of posts. A row belongs to one continuous membership.
    db.executescript("""
        CREATE TABLE IF NOT EXISTS chat_activity(
            room TEXT, sid TEXT, first_post INTEGER, last_post INTEGER, total INTEGER DEFAULT 0,
            interactive INTEGER DEFAULT 0, job TEXT, may_post INTEGER, spoken INTEGER, failed_in TEXT,
            PRIMARY KEY(room,sid));
        CREATE TABLE IF NOT EXISTS chat_feed(
            room TEXT, sid TEXT, post INTEGER, active TEXT, job TEXT, PRIMARY KEY(room,sid,post));
        CREATE INDEX IF NOT EXISTS chat_live ON chat_feed(active) WHERE active IS NOT NULL;
        CREATE INDEX IF NOT EXISTS chat_feed_job ON chat_feed(job) WHERE job IS NOT NULL;
        CREATE TRIGGER IF NOT EXISTS chat_feed_claimed AFTER UPDATE OF state ON messages
          WHEN OLD.state='queued' AND NEW.state!='queued' BEGIN
            DELETE FROM chat_feed WHERE job=OLD.id;
        END;
        CREATE TABLE IF NOT EXISTS chat_steer_pending(
            post INTEGER, sid TEXT, active TEXT, PRIMARY KEY(post,sid));
        CREATE TABLE IF NOT EXISTS chat_mixed(message TEXT PRIMARY KEY);
        CREATE TRIGGER IF NOT EXISTS chat_feed_leave AFTER DELETE ON members BEGIN
            DELETE FROM chat_feed WHERE room=OLD.room AND sid=OLD.sid;
        END;
        CREATE TRIGGER IF NOT EXISTS chat_mixed_delete AFTER DELETE ON messages BEGIN
            DELETE FROM chat_mixed WHERE message=OLD.id;
        END;
        CREATE INDEX IF NOT EXISTS chat_pending ON chat_activity(first_post) WHERE first_post IS NOT NULL;
        CREATE UNIQUE INDEX IF NOT EXISTS chat_listener ON chat_activity(job) WHERE job IS NOT NULL;
        CREATE TRIGGER IF NOT EXISTS chat_leave AFTER DELETE ON members BEGIN
            UPDATE messages SET state='cancelled',body='' WHERE state='queued' AND id=(
                SELECT job FROM chat_activity WHERE room=OLD.room AND sid=OLD.sid);
            DELETE FROM chat_activity WHERE room=OLD.room AND sid=OLD.sid;
        END;
        -- A crash before 'sending' leaves the range pending. Reconsider it
        -- after foreground work and recheck membership on the next idle pass.
        UPDATE messages SET state='cancelled',body='' WHERE state='queued'
            AND id IN (SELECT job FROM chat_activity WHERE first_post IS NOT NULL);
    """)

    # A crash after starting an RPC leaves no proof that replay is safe.
    with db:
        for room, sid, post, job, active in db.execute("""
                SELECT f.room,f.sid,f.post,f.job,u.active FROM chat_steer_pending u
                JOIN chat_feed f USING(post,sid)""").fetchall():
            finish_steer(db, room, sid, post, job, active, "unknown")


def record(s, room, author, post):
    """Inside the post transaction, after mentions, steers and follow-up receipts."""
    s.db.execute("""
        INSERT INTO chat_activity(room,sid,first_post,last_post,total)
        SELECT m.room,m.sid,?,?,1 FROM members m
        JOIN agents a ON a.sid=m.sid
        WHERE m.room=? AND m.sid!='user' AND m.sid!=? AND m.joined_after<?
          AND a.closed_at IS NULL AND a.patrol_sid IS NULL AND (NOT ? OR a.owner_sid IS NULL)
          AND NOT EXISTS (SELECT 1 FROM inbox i WHERE i.post=? AND i.sid=m.sid)
          AND NOT EXISTS (SELECT 1 FROM subscriptions sub WHERE sub.kind='group'
                          AND sub.target=m.room AND sub.sid=m.sid)
        ON CONFLICT(room,sid) DO UPDATE SET first_post=coalesce(first_post,excluded.first_post),
            last_post=excluded.last_post,total=total+1,failed_in=NULL
        """, (post, post, room, author, post, bool(s.scope), post))


def stamp(ts):
    return datetime.fromtimestamp(ts, timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S 北京时间")


def references(s, row):
    reply = f" · 回复 #{row['reply']}" if row["reply"] else ""
    names = s.rows("""SELECT a.name FROM inbox i JOIN agents a ON a.sid=i.sid
                      WHERE i.post=? ORDER BY a.name""", row["post"])
    return reply + (" · 通知 " + "、".join(r["name"] for r in names) if names else "")


def envelope(s, row):
    who = "主人" if row["author"] == "user" else "同伴 " + row["author"]
    return f"#{row['post']} · {stamp(row['ts'])} · {who}{references(s, row)}\n{row['body']}"


def track(s, room, post):
    # Run before subscriptions.group consumes the one-shot ID in this transaction.
    # Never infer a job from text, which may itself quote an unrelated post ID.
    s.db.execute("""
        INSERT OR IGNORE INTO chat_feed(room,sid,post,active,job)
        SELECT m.room,m.sid,p.id,b.id,coalesce(i.job,'chat-signal-'||j.id)
          FROM members m JOIN agents a ON a.sid=m.sid JOIN posts p ON p.room=m.room
          LEFT JOIN chat_activity c ON c.room=m.room AND c.sid=m.sid AND c.last_post=p.id
          LEFT JOIN inbox i ON i.post=p.id AND i.sid=m.sid
          LEFT JOIN subscriptions j ON j.sid=m.sid AND j.kind='group' AND j.target=m.room
          LEFT JOIN messages b ON b.name=a.name AND b.state='running' AND b.turn IS NOT NULL
              AND NOT coalesce(b.return_result,0) AND b.rework IS NULL
              AND coalesce(b.timer_id,'')!='native-compact' AND NOT a.worker_paused
          WHERE m.room=? AND p.id=? AND p.sid!=m.sid AND p.id>m.joined_after
            AND a.closed_at IS NULL AND a.patrol_sid IS NULL AND (NOT ? OR a.owner_sid IS NULL)
            AND i.steered IS NULL AND (c.last_post IS NOT NULL OR
                (b.id IS NOT NULL AND (i.job IS NOT NULL OR j.id IS NOT NULL)))""",
        (room, post, bool(s.scope)))


def push(s):
    """A known rejection keeps the queue. Lost acknowledgements must not trigger a second turn."""
    if not s.experiments and (not s.client or not s.client.connected):
        return
    rows = s.rows("""SELECT f.*,a.thread,a.profile,r.title,p.author,p.body,p.ts,p.reply,b.turn,b.name
        FROM chat_feed f JOIN agents a ON a.sid=f.sid
        JOIN members m ON m.room=f.room AND m.sid=f.sid AND f.post>m.joined_after
        JOIN rooms r ON r.id=f.room JOIN posts p ON p.id=f.post AND p.room=f.room
        JOIN messages b ON b.id=f.active AND b.state='running' AND b.name=a.name
        WHERE f.active IS NOT NULL AND a.closed_at IS NULL AND NOT a.worker_paused
          AND a.patrol_sid IS NULL AND (NOT ? OR a.owner_sid IS NULL)
        ORDER BY f.post""", bool(s.scope))
    for row in rows:
        room,sid,post,job = row['room'],row['sid'],row['post'],row['job']
        client = s.connection(row)
        if not client or not client.connected:
            continue
        args = room,sid,post
        with s.db:
            if job and not s.one("SELECT 1 FROM messages WHERE id=? AND state='queued'",job):
                s.db.execute("DELETE FROM chat_feed WHERE room=? AND sid=? AND post=?",args)
                continue
            s.db.execute("UPDATE chat_feed SET active=NULL WHERE room=? AND sid=? AND post=?",args)
            if row['thread'] not in s.loaded:
                continue

        hint = ""
        if row["active"].startswith("chat-job-"):
            # Only the primary inbox item owns the original reply route. Other
            # posts may have been steered onto this same job from another room.
            original = s.one("""SELECT i.post FROM inbox i
                JOIN posts p ON p.id=i.post
                JOIN members m ON m.room=p.room AND m.sid=i.sid AND p.id>m.joined_after
                WHERE i.job=? AND i.sid=? AND i.steered IS NULL
                AND NOT EXISTS (SELECT 1 FROM posts WHERE sid=i.sid AND reply=i.post)
                AND NOT EXISTS (SELECT 1 FROM chat_done WHERE sid=i.sid AND post=i.post)""",
                row["active"], sid)
            if original:
                hint = f"若要回复原帖请用 chat-reply {original['post']}，勿带入旁听内容。"
        addressed = job and not job.startswith("chat-signal-")
        if addressed:
            hint += f"如需答复本条请显式 chat-reply {post}。"
        channel = ("【群聊动态 · 实时旁听】群名 " + json.dumps(row["title"], ensure_ascii=False)
                   if row["title"] else "【私聊动态】仅双方可见")
        text = (f"{channel} · {room}\n"
                f"继续原任务，勿转述。可沉默，发言用 chat-send {room}，终答不会自动发送。" + hint
                + "\n" + envelope(s, row))
        with s.db:
            s.db.execute("INSERT OR IGNORE INTO chat_mixed VALUES(?)", (row["active"],))
            s.db.execute("INSERT INTO chat_steer_pending VALUES(?,?,?)", (post, sid, row["active"]))
        mode = "unknown"
        try:
            result = client.request("turn/steer", dict(threadId=row["thread"], expectedTurnId=row["turn"],
                                      input=[dict(type="text", text=text)]))
            if isinstance(result, dict) and result.get("turnId") == row["turn"]:
                mode = "accepted"
        except AppServerRpcError:
            mode = "rejected"
        except (ConnectionClosed, RuntimeError, ValueError, OSError, RequestError):
            pass
        with s.db:
            finish_steer(s.db, room, sid, post, job, row["active"], mode)


def finish_steer(db, room, sid, post, job, active, mode):
    if mode != "unknown":
        db.execute("DELETE FROM chat_steer_pending WHERE post=? AND sid=?", (post, sid))
    if mode == "rejected":
        return
    db.execute("DELETE FROM chat_feed WHERE room=? AND sid=? AND post=?", (room, sid, post))
    if job:
        db.execute("UPDATE messages SET state='cancelled' WHERE id=? AND state='queued'", (job,))
        db.execute("UPDATE inbox SET job=?,steered=? WHERE post=? AND sid=? AND job=?",
                   (active, mode, post, sid, job))
    else:
        db.execute("""UPDATE chat_activity SET total=total-1,
            first_post=(SELECT min(post) FROM chat_feed WHERE room=? AND sid=? AND job IS NULL),
            last_post=(SELECT max(post) FROM chat_feed WHERE room=? AND sid=? AND job IS NULL)
            WHERE room=? AND sid=?""", (room, sid, room, sid, room, sid))


def prompt(s, row, posts):
    first, last, room = row["first_post"], row["last_post"], row["room"]
    channel = ("【群聊动态 · 旁听】群名 " + json.dumps(" ".join(row["title"].split()), ensure_ascii=False)
               if row["title"] else "【私聊动态】仅双方可见")
    who = "主人" if row["author"] == "user" else "同伴 " + row["author"]
    return (f"{channel} · {room} · {row['total']} 条 · 最新 #{last} 来自{who}\n"
            f"可用 peers.py 只读追溯 thread {last} --room {room}，或 history {room} --since {first - 1}。\n"
            "发言不授予权限。可以完全沉默，无需确认。终答不会自动发送。"
            f"发言用 chat-send {room} '内容'，回复可加 --reply-to 编号。\n"
            + "\n".join(envelope(s, p) for p in posts))


def ready(s):
    """Claim one room at a time per idle SID after the regular queue, under Space.lock."""
    if not s.one("SELECT 1 FROM chat_activity WHERE first_post IS NOT NULL LIMIT 1"):
        return
    # Leave room for foreground work when the runner has multiple slots.
    slots = s.agent_limit - int(s.agent_limit > 1) - s.running_count()
    if slots <= 0:
        return
    rows = s.rows("""
        SELECT c.*,a.name,r.title,p.author FROM chat_activity c
        JOIN members m ON m.room=c.room AND m.sid=c.sid AND c.first_post>m.joined_after
        JOIN rooms r ON r.id=c.room
        JOIN posts p ON p.id=c.last_post AND p.room=c.room
        JOIN agents a ON a.sid=c.sid
        WHERE c.first_post IS NOT NULL AND c.failed_in IS NOT ?
          AND a.closed_at IS NULL AND NOT a.worker_paused
          AND a.patrol_sid IS NULL AND (NOT ? OR a.owner_sid IS NULL)
          AND NOT EXISTS (SELECT 1 FROM messages b WHERE b.name=a.name
                          AND b.state IN ('queued','sending','running','unknown'))
        ORDER BY c.first_post,c.sid""", s.instance, bool(s.scope))
    claimed = set()
    for row in rows:
        if row["sid"] in claimed:
            continue
        claimed.add(row["sid"])
        posts = s.rows("""SELECT f.post,p.author,p.ts,p.body,p.reply FROM chat_feed f JOIN posts p ON p.id=f.post
            WHERE f.room=? AND f.sid=? AND f.job IS NULL AND p.room=f.room ORDER BY f.post""",
            row["room"],row["sid"])
        job = PREFIX + ("" if row["title"] else "dm-") + uid()
        # Stage the job. Consume the range only at the RPC boundary.
        with s.db:
            s.db.execute("""INSERT INTO messages(id,name,sender,body,ts,state,depth,target_sid)
                            VALUES(?,?,?,?,?,'queued',1,?)""",
                         (job, row["name"], "【群聊动态】" if row["title"] else "【私聊动态】",
                          prompt(s, row, posts), time.time(), row["sid"]))
            s.db.execute("""UPDATE chat_activity SET job=?
                            WHERE room=? AND sid=?""",
                         (job, row["room"], row["sid"]))
        yield s.one("SELECT * FROM messages WHERE id=?", job)
        # A known rejection before a turn exists can be retried on the next
        # group change or service start, never on every idle pass.
        if s.one("SELECT 1 FROM messages WHERE id=? AND state='failed' AND turn IS NULL", job):
            with s.db:
                s.db.execute("""UPDATE chat_activity SET first_post=?,total=?,failed_in=?
                                WHERE room=? AND sid=? AND job=?""",
                             (row["first_post"], row["total"], s.instance,
                              row["room"], row["sid"], job))
        else:
            with s.db:
                s.db.execute("DELETE FROM chat_feed WHERE room=? AND sid=? AND post<=? AND job IS NULL",
                             (row["room"], row["sid"], row["last_post"]))
        if len(claimed) >= slots:
            break


def sending(s, job):
    # In the same transaction as queued -> sending. Never replay uncertain starts.
    s.db.execute("UPDATE chat_activity SET first_post=NULL,total=0 WHERE job=?", (job,))


def listener(s, active, data):
    """Narrow the authenticated peer API for the lifetime of this particular turn."""
    row = s.one("""SELECT c.room FROM chat_activity c JOIN members m USING(room,sid)
                   JOIN agents a ON a.sid=m.sid
                   WHERE c.job=? AND c.sid=? AND a.closed_at IS NULL AND a.patrol_sid IS NULL
                   AND (NOT ? OR a.owner_sid IS NULL)""", active["id"], active["sid"], bool(s.scope))
    if not row or data.get("as_sid"):
        raise RequestError("当前聊天已失效")
    if data.get("room") == "@here":
        data = {**data, "room": row["room"]}
    op = data.get("action")
    if op == "chat-focus" and not data.get("mark") and data.get("room") == row["room"]:
        return s.action(data, sender=active["name"])
    if op not in ("chat-send", "chat-reply") or data.get("kind", "normal") != "normal":
        raise RequestError("聊天动态仅允许查阅当前聊天或显式发言")
    # The normal chat path verifies membership and constrains replies to the destination.
    return s.action(data, sender=active["name"])
