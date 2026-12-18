"""Short read-only snapshot for the expanded terminal footer."""

import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime

from timer_menu import describe_trigger


def panel_lines(root, sid):
    path = root / ".runner/events.sqlite3"
    # Never wait for a writer in the keyboard loop or initialize a second store.
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            rules = db.execute(
                """SELECT id,definition,next_due,count FROM rules WHERE sid=?
                ORDER BY (json_extract(definition,'$.enabled') AND count < json_extract(definition,'$.max_events')) DESC,
                         next_due IS NULL, next_due, rowid DESC LIMIT 2""",
                (sid,),
            ).fetchall()
            events = db.execute(
                """SELECT e.payload,e.status,d.rule_id,d.reason FROM events e
                LEFT JOIN deliveries d ON e.id=d.id
                WHERE e.sid=? OR d.owner=? ORDER BY e.seq DESC LIMIT 2""",
                (sid, sid),
            ).fetchall()
        lines = ["Triggers  ·  触发器" if rules else "Triggers  ·  暂无触发器"]
        for row in rules:
            rule = json.loads(row["definition"])
            maximum = rule["max_events"]
            state = "监听中"
            if not rule["enabled"]:
                state = "暂停"
            elif row["count"] >= maximum:
                state = "已达上限"
            elif row["next_due"]:
                state = "下次 " + time.strftime("%H:%M:%S", time.localtime(row["next_due"]))
            lines.append(
                f"  {row['id']}  {describe_trigger(rule['trigger'])}  {row['count']}/{maximum}  {state}  {rule['message'][:60]}"
            )
        lines.append("Events  ·  最近事件与回执" if events else "Events  ·  暂无事件")
        for row in events:
            event = json.loads(row["payload"])
            stamp = (
                datetime.fromisoformat(event["at"].replace("Z", "+00:00")).astimezone().strftime("%H:%M:%S")
            )
            detail = row["reason"] or event["message"]
            lines.append(f"  {stamp}  {row['status']}  {row['rule_id'] or event['kind']}  {detail[:80]}")
        return lines
    except (sqlite3.Error, ValueError, KeyError, TypeError, OSError):
        return ["Runner  ·  暂时无法读取事件与触发器"]
