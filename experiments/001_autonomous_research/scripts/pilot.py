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
    CREATE TABLE IF NOT EXISTS lab_notes(room TEXT PRIMARY KEY, through_id INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS lab_steps(turn TEXT,item TEXT,kind TEXT,signature TEXT,
      accepted INTEGER,finished REAL, PRIMARY KEY(turn,item));
    CREATE VIEW IF NOT EXISTS lab_round AS
    SELECT m.id AS job,m.turn AS work,m.name AS worker,r.id AS receipt,r.turn AS review,
           r.state AS state,r.rowid AS arrival FROM messages m
    JOIN messages r ON r.reply_to=m.id AND r.name='Master' AND r.sender=m.name
    WHERE m.sender='Master' AND m.name='Servant' AND m.return_result=1 AND m.state='completed'
    AND length(trim(r.body))>0 AND EXISTS(SELECT 1 FROM lab_steps s WHERE s.turn=m.turn AND accepted=1);
    """)


def steward_notes(space, message):
    """Carry ordinary project notes on Worker receipts without creating a chat job."""
    if not message["reply_to"] or message["name"] != "Master":
        return []
    try:
        group = json.loads((DESK / "group.json").read_text())
        room, master, steward = group["room"], group["agents"]["Master"], group["agents"]["Steward"]
    except (OSError, ValueError, KeyError, TypeError):
        return []  # A missing lab manifest must not block a Worker receipt.
    if message["target_sid"] != master:
        return []
    return space.rows("""
        SELECT p.room,p.id,p.body FROM posts p
        JOIN members m ON m.room=p.room AND m.sid=?
        JOIN agents w ON w.sid=? AND w.owner_sid=m.sid
        LEFT JOIN lab_notes n ON n.room=p.room
        WHERE p.room=? AND p.sid=? AND p.kind='normal'
          AND p.id>max(m.joined_after,m.caught,coalesce(n.through_id,0))
          AND NOT EXISTS (SELECT 1 FROM inbox i WHERE i.post=p.id AND i.sid=m.sid)
        ORDER BY p.id LIMIT 5
        """, master, message["sender_sid"], room, steward)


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
