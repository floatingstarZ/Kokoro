"""Durable observations, idempotent Events and phase-preserving cruise timers."""

import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from session_store import identity

KINDS = {"free", "timer", "completion", "alert", "recovery", "startup", "control"}
FIELDS = {"id", "kind", "source", "target", "at", "message", "data"}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def safe_id(value):
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value)
        or value in (".", "..")
    ):
        raise ValueError("Invalid Event or schedule ID")
    return value


class EventStore:
    def __init__(self, session_root):
        self.root = Path(session_root).resolve() / ".runner"
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.root.is_symlink() or self.root.stat().st_uid != os.getuid():
            raise ValueError("Runner data directory has an unexpected owner")
        self.root.chmod(0o700)
        self.path = self.root / "events.sqlite3"
        with self.transaction() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, sid TEXT NOT NULL, payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued')"
            )
            db.execute("CREATE INDEX IF NOT EXISTS event_target ON events(sid,status,seq)")
            db.execute(
                "CREATE TABLE IF NOT EXISTS observations (seq INTEGER PRIMARY KEY AUTOINCREMENT, sid TEXT NOT NULL, at TEXT NOT NULL, code TEXT NOT NULL, confidence TEXT NOT NULL, payload TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS schedules (sid TEXT NOT NULL, id TEXT NOT NULL, interval REAL NOT NULL, next_due REAL NOT NULL, enabled INTEGER NOT NULL, pending_id TEXT, coalesced_count INTEGER NOT NULL DEFAULT 0, generation INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(sid,id))"
            )
        self.path.chmod(0o600)

    @contextmanager
    def transaction(self):
        # Service calls run storage operations in a worker thread: SQLite lock
        # waits never prevent PTY reads, keyboard routing or heartbeat work.
        db = sqlite3.connect(self.path, timeout=0.5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def validate(self, event):
        if not isinstance(event, dict) or set(event) != FIELDS:
            raise ValueError("Event must contain exactly seven fields")
        safe_id(event["id"])
        identity(event["target"])
        if event["kind"] not in KINDS:
            raise ValueError("Unknown Event kind")
        if not isinstance(event["source"], str) or not event["source"] or len(event["source"]) > 128:
            raise ValueError("Invalid Event source")
        if not isinstance(event["message"], str) or len(event["message"].encode()) > 65536:
            raise ValueError("Event message exceeds 64 KiB")
        if not isinstance(event["data"], dict) or len(dump(event).encode()) > 131072:
            raise ValueError("Invalid or oversized Event data")
        try:
            at = datetime.fromisoformat(event["at"].replace("Z", "+00:00"))
        except (ValueError, AttributeError, TypeError):
            raise ValueError("Invalid Event time") from None
        if at.tzinfo is None:
            raise ValueError("Event time needs a timezone")

    def _enqueue(self, db, event):
        self.validate(event)
        prior = db.execute("SELECT payload,status FROM events WHERE id=?", (event["id"],)).fetchone()
        if prior:
            saved = json.loads(prior["payload"])
            if {k: v for k, v in saved.items() if k != "at"} != {k: v for k, v in event.items() if k != "at"}:
                raise ValueError("Event ID already belongs to different content")
            return {"event_id": event["id"], "status": prior["status"], "duplicate": True}
        db.execute(
            "INSERT INTO events(id,sid,payload) VALUES(?,?,?)", (event["id"], event["target"], dump(event))
        )
        return {"event_id": event["id"], "status": "queued", "duplicate": False}

    def enqueue(self, event):
        with self.transaction() as db:
            return self._enqueue(db, event)

    def events(self, sid, limit=100):
        identity(sid)
        with self.transaction() as db:
            return [
                {"seq": r["seq"], "event": json.loads(r["payload"]), "status": r["status"]}
                for r in db.execute(
                    "SELECT * FROM events WHERE sid=? ORDER BY seq DESC LIMIT ?",
                    (sid, min(1000, max(1, int(limit)))),
                )
            ][::-1]

    def acknowledge(self, sid, event_id):
        identity(sid)
        safe_id(event_id)
        with self.transaction() as db:
            row = db.execute("SELECT status FROM events WHERE sid=? AND id=?", (sid, event_id)).fetchone()
            if row is None:
                raise ValueError("Event not found for this SID")
            db.execute("UPDATE events SET status='acknowledged' WHERE sid=? AND id=?", (sid, event_id))
        return {
            "event_id": event_id,
            "status": "acknowledged",
            "note": "User acknowledgement; no model submission.",
        }

    def pending_counts(self):
        with self.transaction() as db:
            return {
                r["sid"]: r["count"]
                for r in db.execute(
                    "SELECT sid,count(*) AS count FROM events WHERE status='queued' GROUP BY sid"
                )
            }

    def observe(self, sid, code, confidence, data):
        identity(sid)
        with self.transaction() as db:
            db.execute(
                "INSERT INTO observations(sid,at,code,confidence,payload) VALUES(?,?,?,?,?)",
                (sid, stamp(), code, confidence, dump(data)),
            )

    def observations(self, sid, limit=100):
        identity(sid)
        with self.transaction() as db:
            return [
                {**dict(r), "data": json.loads(r["payload"])}
                for r in db.execute(
                    "SELECT * FROM observations WHERE sid=? ORDER BY seq DESC LIMIT ?",
                    (sid, min(1000, max(1, int(limit)))),
                )
            ][::-1]

    def schedule(self, sid, schedule_id, interval, enabled=True, now=None, only_missing=False):
        identity(sid)
        safe_id(schedule_id)
        if not isinstance(interval, (float, int)) or not 0.1 <= interval <= 365 * 86400:
            raise ValueError("Schedule interval must be between 0.1 seconds and one year")
        now = time.time() if now is None else now
        with self.transaction() as db:
            prior = db.execute("SELECT * FROM schedules WHERE sid=? AND id=?", (sid, schedule_id)).fetchone()
            if prior and only_missing:
                return dict(prior)
            generation = prior["generation"] + 1 if prior else 1
            db.execute(
                "INSERT OR REPLACE INTO schedules(sid,id,interval,next_due,enabled,generation) VALUES(?,?,?,?,?,?)",
                (sid, schedule_id, interval, now + interval, bool(enabled), generation),
            )
        return {
            "sid": sid,
            "id": schedule_id,
            "interval": interval,
            "next_due": now + interval,
            "enabled": bool(enabled),
            "generation": generation,
        }

    def schedules(self):
        with self.transaction() as db:
            return [dict(r) for r in db.execute("SELECT * FROM schedules ORDER BY sid,id")]

    def tick(self, now=None, samples=None):
        now = time.time() if now is None else now
        created = []
        with self.transaction() as db:
            for r in list(db.execute("SELECT * FROM schedules WHERE enabled=1 AND next_due<=?", (now,))):
                slots = int((now - r["next_due"]) // r["interval"]) + 1
                next_due = r["next_due"] + slots * r["interval"]
                pending = (
                    db.execute("SELECT status FROM events WHERE id=?", (r["pending_id"],)).fetchone()
                    if r["pending_id"]
                    else None
                )
                if pending and pending["status"] == "queued":
                    db.execute(
                        "UPDATE schedules SET next_due=?,coalesced_count=coalesced_count+? WHERE sid=? AND id=?",
                        (next_due, slots, r["sid"], r["id"]),
                    )
                    continue
                suffix = hashlib.sha256(
                    f"{r['sid']}:{r['id']}:{r['generation']}:{r['next_due']:.6f}".encode()
                ).hexdigest()[:32]
                event = {
                    "id": "timer-" + suffix,
                    "kind": "timer",
                    "source": "runner.timer",
                    "target": r["sid"],
                    "at": stamp(),
                    "message": "定时巡航：已采样会话状态；自动模型提交未启用。",
                    "data": {
                        "schedule_id": r["id"],
                        "scheduled_at": datetime.fromtimestamp(r["next_due"], timezone.utc).isoformat(),
                        "missed_count": slots - 1,
                        "observation": (samples or {}).get(r["sid"], {}),
                        "model_submitted": False,
                    },
                }
                self._enqueue(db, event)
                db.execute(
                    "UPDATE schedules SET next_due=?,pending_id=?,coalesced_count=? WHERE sid=? AND id=?",
                    (next_due, event["id"], slots - 1, r["sid"], r["id"]),
                )
                created.append(event)
        return created
