"""Bounded transcript windows and on-demand search within one visible session."""

import re
import sqlite3
from contextlib import closing
from itertools import groupby

from kokoro.errors import Conflict, RequestError


def apply_live(row, live):
    """Apply local turn deltas without leaking final-only replies into the transcript."""
    if delta := live.get(row["turn"]):
        row.update({k: v for k, v in delta.items() if k != "final"})


def inherited_prefix(space, agent):
    return space.archive.inherited.get(agent["thread"], ()) if agent["parent_sid"] else ()


def _scope(space, sid):
    if not isinstance(sid, str) or not sid or re.search(r"[\ud800-\udfff]", sid):
        raise RequestError("请选择会话")
    agent = space.by_sid(sid)
    return agent, inherited_prefix(space, agent)


def _anchor(db, agent, base, record):
    """Return the local rowid (if any) and the end of the preceding prefix."""
    if not isinstance(record, str) or re.search(r"[\ud800-\udfff]", record):
        raise RequestError("记录位置无效")
    if record.startswith("input:"):
        parts = record.split(":", 2)
        if len(parts) != 3:
            raise RequestError("记录位置无效")
        row = db.execute(
            "SELECT m.rowid FROM messages m JOIN native_inputs i ON i.message_id=m.id "
            "WHERE m.name=? AND m.id=? AND i.id=?", (agent["name"], parts[1], parts[2]),
        ).fetchone()
        if not row:
            raise Conflict("当前会话中找不到起始记录")
        return row[0], len(base)
    if record.startswith("msg:"):
        row = db.execute("SELECT rowid FROM messages WHERE name=? AND id=?", (agent["name"], record[4:])).fetchone()
        if not row:
            raise Conflict("当前会话中找不到起始记录")
        return row[0], len(base)
    prefix = f'base:{agent["sid"]}:'
    if not record.startswith(prefix) or not re.fullmatch("[1-9][0-9]{0,14}", record[len(prefix):]):
        raise RequestError("记录位置无效")
    end = len(base) - int(record[len(prefix):])
    if end < 0:
        raise Conflict("当前会话中找不到继承记录")
    return None, end


def history_page(space, sid, before, limit=100, *, around=None, after=None):
    """Return one contiguous page, oldest first. Only 'around' includes its anchor.

    A fork's immutable prefix can contain identical inputs in the same turn.
    Number from the end so a partial suffix in state uses the same keys.
    """
    if type(limit) is not int or not 1 <= limit <= 100:
        raise RequestError("每次可读取 1–100 条记录")
    keys = [k for k in (before, around, after) if k is not None]
    if len(keys) != 1:
        raise RequestError("请选择一个记录位置")
    agent, base = _scope(space, sid)
    name = agent["name"]
    rowid, end = _anchor(space.db, agent, base, keys[0])

    def inherited(lo, hi):
        return [dict(base[i], name=name, record=f"base:{sid}:{len(base)-i}") for i in range(lo, hi)]

    older = limit if before is not None else limit // 2
    if after is not None:
        older = 0
    rows = []
    if after is None and rowid is not None:
        rows = space.rows("""
            SELECT m.*, r.answer FROM messages m LEFT JOIN replies r ON r.message=m.id
            WHERE m.name=? AND m.rowid<? ORDER BY m.rowid DESC LIMIT ?
        """, name, rowid, older + 1)
    # Fill any space left before the local rows with a suffix of the fork's prefix.
    missing = max(0, older - len(rows))
    start = max(0, end - missing)
    page = dict(messages=inherited(start, end) + rows[:older][::-1],
                has_more=after is not None or len(rows) > older or start > 0)
    if before is None:
        # Continue across the prefix/local seam. Read one extra row for the next button.
        newer = limit - older
        first = end + int(after is not None and rowid is None)
        tail = inherited(first, min(len(base), first + newer + 1))
        if len(tail) <= newer:
            op = ">" if after is not None else ">="
            lower = f" AND rowid{op}?" if rowid is not None else ""
            args = (rowid,) if rowid is not None else ()
            tail += space.rows(f"SELECT * FROM messages WHERE name=?{lower} ORDER BY rowid LIMIT ?",
                               name, *args, newer + 1 - len(tail))
        page.update(has_newer=len(tail) > newer)
        page["messages"].extend(tail[:newer])
    for row in page["messages"]:
        if not row.get("inherited"):
            if row.get("answer") is None:
                row.pop("answer", None)
            if not row.get("record"):
                row["record"] = "msg:" + row["id"]
            apply_live(row, space.live)
    page["messages"] = space.expand_native_inputs(page["messages"])
    return page


def _snippet(text, needle):
    if not text:
        return None
    folded = text.casefold()
    start = folded.find(needle)
    if start < 0:
        return None
    end = start + len(needle)
    # Folding can expand a single character, e.g. ß. Return original text, never HTML.
    if len(folded) != len(text):
        offset = 0
        for index, char in enumerate(text):
            width = len(char.casefold())
            if offset <= start < offset + width:
                first = index
            offset += width
            if offset >= end:
                start, end = first, index + 1
                break
    left, right = max(0, start - 36), end + 48
    return [("…" if left else "") + text[left:start], text[start:end],
            text[end:right] + ("…" if right < len(text) else "")]


def _records(db, agent, base, live, start):
    # Inclusive cursor to the first hit of a page, unaffected by newer arrivals.
    rowid, end = _anchor(db, agent, base, start) if start is not None else (None, len(base))
    if start is not None and rowid is None:
        end += 1
    else:
        sql = """SELECT m.id,m.turn,m.ts,m.body,m.output,i.id AS input_id,
                        i.body AS input_body,i.ts AS input_ts
                 FROM messages m LEFT JOIN native_inputs i
                   ON i.message_id=m.id AND i.primary_input=0
                 WHERE m.name=?"""
        args = [agent["name"]]
        if rowid is not None:
            sql += " AND m.rowid<=?"
            args.append(rowid)
        rows = db.execute(sql + " ORDER BY m.rowid DESC,i.rowid DESC", args)
        # The cursor can land on any addition or on the original itself. Only
        # the newest visible input in a turn carries its output, even on resume.
        cursor = start
        for parent_id, group in groupby(rows, key=lambda r: r["id"]):
            for index, row in enumerate(group):
                if row["input_id"] is None:
                    break
                key = f"input:{parent_id}:{row['input_id']}"
                if cursor and cursor != key:
                    continue
                cursor = None
                item = dict(id="native-input-" + row["input_id"], turn=row["turn"],
                            ts=row["input_ts"] or row["ts"], body=row["input_body"])
                yield key, item, live.get(row["turn"], row["output"]) if index == 0 else ""
            cursor = None
            output = live.get(row["turn"], row["output"]) if row["input_id"] is None else ""
            yield "msg:" + parent_id, row, output
    for i in range(end - 1, -1, -1):
        yield f'base:{agent["sid"]}:{len(base)-i}', base[i], base[i]["output"]


def search_history(space, sid, query, start=None):
    query = query.strip() if isinstance(query, str) else ""
    if not 0 < len(query) <= 160 or re.search(r"[\ud800-\udfff]", query):
        raise RequestError("请输入 1 至 160 个字符")
    needle = query.casefold()
    hits, more = [], None
    # Pin a WAL snapshot together with the visible deltas. Do not hold the
    # Space lock during a possibly long scan, or materialize the full log.
    with closing(sqlite3.connect(space.database.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        with space.lock:
            agent, base = _scope(space, sid)
            db.execute("BEGIN")
            db.execute("SELECT 1 FROM agents WHERE sid=?", (sid,)).fetchone()
            live = {turn: view["output"] for turn, view in space.live.items() if "output" in view}
        for record, row, output in _records(db, agent, base, live, start):
            question, answer = _snippet(row["body"], needle), _snippet(output, needle)
            if not question and not answer:
                continue
            if len(hits) == 20:
                more = record
                break
            hits.append(dict(record=record, ts=row["ts"], question=question, answer=answer))
    with space.lock:
        if space.by_sid(sid)["thread"] != agent["thread"]:
            raise Conflict("会话已变化，请重新搜索")
    return dict(hits=hits, next=more)
