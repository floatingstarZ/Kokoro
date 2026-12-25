"""Index completed answers by arrival, independently of when a task was queued."""

import hashlib
import os
import uuid
from datetime import datetime

from kokoro.core.chat_activity import PREFIX as LISTENER_PREFIX


class Replies:
    def __init__(self, space, root):
        self.space = space
        self.scope = hashlib.sha256(os.fsencode(root)).hexdigest()[:24]
        self.version = uuid.uuid4().hex
        # Keep the existing transcript. Store a separate answer only if that
        # transcript also contains intermediate agent messages.
        space.db.execute("""CREATE TABLE IF NOT EXISTS replies(
            seq INTEGER PRIMARY KEY AUTOINCREMENT, message TEXT UNIQUE, finished REAL, answer TEXT)""")
        if not space.one("SELECT 1 FROM replies LIMIT 1"):
            self.seed()

    def seed(self):
        # Upgrade an existing Space from already parsed native turns. Never
        # guess a final answer from raw deltas or use enqueue time as finish time.
        recent = []
        for row in self.space.rows("""
            SELECT m.id,m.turn,a.thread FROM messages m JOIN agents a ON m.name=a.name
            WHERE m.state='completed' ORDER BY m.rowid DESC LIMIT 100"""):
            log = self.space.archive.rollouts.get(row["thread"])
            turn = log and log.conversation.turns.get(row["turn"])
            if turn and turn["status"] == "completed" and turn["completed_at"]:
                try:
                    finished = datetime.fromisoformat(turn["completed_at"]).timestamp()
                except (ValueError, OverflowError, OSError):
                    continue
                recent.append((finished, row["id"], turn["final"] or turn["legacy_final"] or ""))
        with self.space.db:
            for finished, message, answer in sorted(recent):
                self.add(message, finished, answer)

    def add(self, message, finished, answer):
        if message.startswith(LISTENER_PREFIX):
            return  # A private listening turn is not an answer, including on index rebuild.
        answer = answer.strip()
        if answer:
            self.space.db.execute("""
                INSERT OR IGNORE INTO replies(message,finished,answer)
                SELECT id,?,nullif(?,output) FROM messages WHERE id=? AND state='completed'
            """, (finished, answer, message))
            self.version = uuid.uuid4().hex

    def remove(self, name):
        self.space.db.execute("DELETE FROM replies WHERE message IN (SELECT id FROM messages WHERE name=?)", (name,))
        self.version = uuid.uuid4().hex

    def summary(self, version):
        result = dict(scope=self.scope, version=self.version)
        if version != self.version:
            result["items"] = self.space.rows("""
                SELECT r.seq,r.finished,a.sid,
                    CASE WHEN m.timer_id IS NOT NULL THEN 'timer' WHEN m.reply_to IS NOT NULL THEN 'reply'
                         WHEN m.sender='user' THEN 'user' ELSE 'peer' END AS source,
                    substr(coalesce(r.answer,m.output),1,161) AS preview
                FROM (SELECT * FROM replies ORDER BY seq DESC LIMIT 50) r
                JOIN messages m ON m.id=r.message JOIN agents a ON a.name=m.name
                WHERE m.state='completed' ORDER BY r.seq DESC""")
        return result

    def locate(self, name, seq, messages):
        row = self.space.one("""
            SELECT m.*,r.answer FROM replies r JOIN messages m ON m.id=r.message
            WHERE r.seq=? AND m.name=? AND m.state='completed'""", seq, name)
        if not row:
            return
        target = next((m for m in messages if not m.get("inherited") and m["id"] == row["id"]), None)
        if target is None:
            # Older than the normal 100-message window. Fetch just this one.
            target = dict(row, earlier=True)
            target.pop("answer")
            messages.insert(0, target)
        target.update(focus=seq, output=row["answer"] or row["output"])
