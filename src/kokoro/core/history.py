"""Read a bounded page of one transcript, under the Space lock."""

import re

from kokoro.errors import Conflict, RequestError


def history_page(space, sid, before, limit=100):
    """Return up to limit records strictly before a record key, oldest first.

    Local keys use message IDs, never timestamps or SQLite offsets. A fork's
    immutable prefix can contain several identical inputs in the same turn.
    Number it from the end, so even a partial suffix in state identifies its
    records without changing the state query or sending any extra fields.
    """
    if not isinstance(sid, str) or not sid or not isinstance(before, str):
        raise RequestError("请选择会话和起始记录")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise RequestError("每次可读取 1–100 条记录")
    agent = space.by_sid(sid)
    name = agent["name"]
    base = space.archive.inherited.get(agent["thread"], ()) if agent["parent_sid"] else ()
    end = len(base)
    rows = []
    more = False
    prefix = f"base:{sid}:"
    if before.startswith("msg:"):
        anchor = space.one("SELECT rowid FROM messages WHERE name=? AND id=?", name, before[4:])
        if not anchor:
            raise Conflict("当前会话中找不到起始记录")
        rows = space.rows("""
            SELECT m.*, r.answer FROM messages m LEFT JOIN replies r ON r.message=m.id
            WHERE m.name=? AND m.rowid<? ORDER BY m.rowid DESC LIMIT ?
        """, name, anchor[0], limit + 1)
        if len(rows) > limit:
            more = True
            rows.pop()
        for row in rows:
            # Keep the full Web transcript and the optional final-only TUI reply distinct.
            if row["answer"] is None:
                del row["answer"]
            row["record"] = "msg:" + row["id"]
            if row["turn"] in space.live:
                row.update({k: v for k, v in space.live[row["turn"]].items() if k != "final"})
    elif before.startswith(prefix) and re.fullmatch("[1-9][0-9]{0,14}", before[len(prefix):]):
        end -= int(before[len(prefix):])
        if end < 0:
            raise Conflict("当前会话中找不到继承记录")
    else:
        raise RequestError("记录位置无效")
    start = max(0, end - (limit - len(rows)))
    inherited = [
        dict(base[i], name=name, record=prefix + str(len(base) - i)) for i in range(start, end)
    ]
    return dict(messages=inherited + rows[::-1], has_more=more or start > 0)
