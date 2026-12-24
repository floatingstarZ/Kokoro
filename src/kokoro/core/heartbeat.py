"""One durable, idle-only heartbeat per session. The existing runner owns delivery."""

import time

from kokoro.errors import RequestError
from kokoro.runtime import uid


def stop(s, sid):
    row = s.one("SELECT id FROM heartbeats WHERE sid=?", sid)
    if row:
        s.db.execute("UPDATE messages SET state='cancelled' WHERE timer_id=? AND state='queued'", (row["id"],))
        s.db.execute("DELETE FROM heartbeats WHERE sid=?", (sid,))


def schedule(s, sid, seconds, body="查看进展和待办，有必要再行动。"):
    s.db.execute(
        "INSERT INTO heartbeats(sid,id,seconds,body,due) VALUES(?,?,?,?,?)",
        (sid, "heartbeat-" + uid(), seconds, body, time.time() + seconds),
    )


def configure(s, active, data):
    sid = active["sid"]
    if any(k in data for k in ("sid", "name", "timer_id", "target_sid")):
        raise RequestError("只能管理自己的心跳")
    if data["action"] == "retire":
        with s.db:
            s.db.execute("UPDATE messages SET retire=1,target_sid=? WHERE id=?", (sid, active["id"]))
        return dict(retire="本轮成功结束后关闭，保留历史")
    row = s.one("SELECT * FROM heartbeats WHERE sid=?", sid)
    seconds = data.get("seconds")
    if data.get("off") is True:
        with s.db:
            stop(s, sid)
        return dict(enabled=False)
    if seconds is None and data.get("text") is None:
        return dict(row, enabled=True) if row else dict(enabled=False)
    if type(seconds) is not int or not 1 <= seconds <= 31536000:
        raise RequestError("心跳间隔应在 1 秒至 365 天之间")
    body = data.get("text")
    if body is None:
        body = row["body"] if row else "查看进展和待办，有必要再行动。"
    if not isinstance(body, str) or not 1 <= len(body.strip()) <= 4000:
        raise RequestError("请输入 1–4000 个字符的心跳提醒")
    if row and (seconds, body) == (row["seconds"], row["body"]):
        return dict(row, enabled=True)
    with s.db:
        stop(s, sid)
        schedule(s, sid, seconds, body)
    return dict(s.one("SELECT * FROM heartbeats WHERE sid=?", sid), enabled=True)


def tick(s, now):
    for row in s.rows(
        """SELECT h.*,a.name FROM heartbeats h JOIN agents a ON a.sid=h.sid
                         WHERE a.closed_at IS NULL AND NOT a.worker_paused AND h.due<=?""",
        now,
    ):
        # One check at most after downtime. Busy sessions skip this interval.
        s.db.execute("UPDATE heartbeats SET due=? WHERE sid=?", (now + row["seconds"], row["sid"]))
        if s.one(
            """SELECT 1 FROM messages WHERE name=?
                    AND state IN ('queued','running','sending','unknown')""",
            row["name"],
        ):
            continue
        s.enqueue(uid(), row["name"], row["name"], "【心跳】" + row["body"], row["id"], 1)
