"""Local experiment only. Observe native task receipts and hold dispatch for a human review."""

import hashlib
import json
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
DESK = ROOT / "desk"


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS lab_steps(turn TEXT,item TEXT,kind TEXT,signature TEXT,
      accepted INTEGER,finished REAL, PRIMARY KEY(turn,item));
    CREATE VIEW IF NOT EXISTS lab_round AS
    SELECT m.id AS job,m.turn AS work,m.name AS worker,r.id AS receipt,r.turn AS review,
           r.state AS state,r.rowid AS arrival FROM messages m
    JOIN messages r ON r.reply_to=m.id AND r.name='Master' AND r.sender=m.name
    WHERE m.sender='Master' AND m.name='Servant' AND m.return_result=1 AND m.state='completed'
    AND length(trim(r.body))>0 AND EXISTS(SELECT 1 FROM lab_steps s WHERE s.turn=m.turn AND accepted=1);
    """)


def note_status(space, master, steward, room=None):
    """Show only a short excerpt of the most recent unread project note."""
    try:
        group = json.loads((DESK / "group.json").read_text())
        if (master, steward) != (group["agents"]["Master"], group["agents"]["Steward"]):
            return ""
        project = group["room"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    if room is not None and room != project:
        return ""
    row = space.one(
        """
        SELECT count(*) OVER () AS unread,r.title,p.id,substr(p.body,1,81) AS excerpt
        FROM posts p JOIN members m ON m.room=p.room JOIN rooms r ON r.id=p.room
        WHERE m.sid=? AND p.room=? AND p.sid=? AND p.kind='normal'
          AND p.id>max(m.joined_after,m.seen,m.caught)
          AND NOT EXISTS (SELECT 1 FROM inbox i WHERE i.post=p.id AND i.sid=m.sid)
        ORDER BY p.id DESC LIMIT 1
        """,
        master,
        project,
        steward,
    )
    if not row:
        return ""
    title = " ".join(row["title"].split())
    excerpt = " ".join(row["excerpt"].split())
    preview = excerpt[:40] + ("…" if len(excerpt) > 40 or len(row["excerpt"]) == 81 else "")
    return f"【{title}】Steward 有 {row['unread']} 条未读留言 · 最新 #{row['id']}「{preview}」"


def remind_master(space, room, steward, post, master):
    if (
        not master
        or master["closed_at"]
        or space.one("SELECT 1 FROM inbox WHERE post=? AND sid=?", post, master["sid"])
    ):
        return
    text = note_status(space, master["sid"], steward, room)
    if not text:
        return
    active = space.one("SELECT turn FROM messages WHERE target_sid=? AND state='running'", master["sid"])
    thread = master["thread"]
    if (
        active
        and active["turn"]
        and thread in space.loaded
        and space.client
        and space.client.connected
        and not gate(space)
    ):
        try:
            reply = space.client.request(
                "turn/steer",
                dict(threadId=thread, expectedTurnId=active["turn"], input=[dict(type="text", text=text)]),
            )
            if reply.get("turnId") == active["turn"]:
                # A successful count supersedes an earlier queued fallback.
                with space.db:
                    space.db.execute(
                        "UPDATE messages SET state='cancelled' WHERE target_sid=? AND id GLOB 'chat-note-*' AND state='queued'",
                        (master["sid"],),
                    )
                return
        except (RuntimeError, ValueError, OSError):
            pass  # The turn may have just ended. Keep the latest count queued.
    with space.db:
        pending = space.db.execute(
            "UPDATE messages SET body=? WHERE target_sid=? AND id GLOB 'chat-note-*' AND state='queued'",
            (text, master["sid"]),
        )
        if not pending.rowcount:
            space.enqueue(f"chat-note-{post}", "Master", "Steward", text, None, 1)


def observe(space, event):
    if event.get("method") == "item/completed":
        p = event["params"]
        item = p["item"]
        kind = item["type"]
        if kind in {"commandExecution", "fileChange", "mcpToolCall", "webSearch", "dynamicToolCall"}:
            ok = item.get("status", "completed") == "completed" and item.get("exitCode") in (None, 0)
            command = item.get("command", "")
            trivial = re.fullmatch(
                r"(?:\S*(?:bash|zsh|sh) -[a-z]+ )?['\"]?\s*(?:sleep [0-9.]+|true|:|pwd|date)\s*['\"]?",
                command,
            )
            action = [item.get(k) for k in ("command", "tool", "arguments", "changes", "query")]
            sig = hashlib.sha256(json.dumps(action, sort_keys=True).encode()).hexdigest()
            with space.db:
                space.db.execute(
                    "INSERT OR IGNORE INTO lab_steps VALUES (?,?,?,?,?,?)",
                    (p["turnId"], item["id"], kind, sig, int(ok and not trivial), time.time()),
                )


def status(db):
    rounds = db.execute("select job,receipt,state from lab_round order by arrival").fetchall()
    steps = db.execute(
        "select count(distinct signature) from lab_steps join lab_round on turn=work where accepted=1"
    ).fetchone()[0]
    return dict(
        rounds=len(rounds),
        reviews=sum(x[2] == "completed" for x in rounds),
        steps=steps,
        paused=(DESK / "PAUSED").exists(),
    )


def gate(s):
    return "paused" if (DESK / "PAUSED").exists() else ""


def options(s, name, opts):
    role = name if name in ("Master", "Steward", "织心") else "Worker"
    text = (ROOT / "roles" / (role + ".md")).read_bytes()
    if hashlib.sha256(text).hexdigest() != json.loads((DESK / "roles.json").read_text())[role]:
        raise ValueError("Role changed during experiment")
    model = "gpt-6.3-astra" if role in ("Master", "Steward") else "gpt-6-luna"
    opts.update(
        model=model,
        config={"model_reasoning_effort": "high"},
        developerInstructions=opts["developerInstructions"] + "\n" + text.decode(),
    )
    return opts
