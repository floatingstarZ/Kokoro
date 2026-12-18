"""Persistent rule revisions and event delivery receipts on the existing database."""

import hashlib
import json
import math
import time
import uuid

from runner_store import EventStore, dump, safe_id, stamp
from session_store import SessionStore, identity


def validate_message(message):
    if (
        not isinstance(message, str)
        or not message.strip()
        or len(message.encode()) > 60000
        or any(ord(c) < 32 and c not in "\n\t" for c in message)
        or "\x7f" in message
    ):
        raise ValueError("Message must be nonempty text, at most 60000 bytes, without terminal controls")


class RuleStore(EventStore):
    def __init__(self, root):
        super().__init__(root)
        self.sessions = SessionStore(root)
        with self.transaction() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS rules (sid TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL, definition TEXT NOT NULL, next_due REAL, signal TEXT, cooldown_until REAL NOT NULL DEFAULT 0, count INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(sid,id))"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS deliveries (id TEXT PRIMARY KEY, owner TEXT, rule_id TEXT, revision INTEGER, created REAL NOT NULL, expires REAL, attempt TEXT, epoch TEXT, native_turn TEXT, updated REAL NOT NULL, reason TEXT, submitted_message TEXT)"
            )

            if "previous_turn" not in {r[1] for r in db.execute("PRAGMA table_info(deliveries)")}:
                db.execute("ALTER TABLE deliveries ADD COLUMN previous_turn TEXT")

    def validate_rule(self, owner, value):
        self.sessions.get(owner)
        allowed = {
            "id",
            "enabled",
            "trigger",
            "target",
            "observe",
            "message",
            "delivery",
            "busy",
            "coalesce",
            "cooldown_seconds",
            "ttl_seconds",
            "max_events",
            "while_attached",
        }
        if not isinstance(value, dict) or set(value) - allowed:
            raise ValueError("Unknown rule fields")
        rule = dict(value)
        safe_id(rule.get("id"))
        trigger = rule.get("trigger")
        if trigger == {"type": "process_exited"}:
            if rule["id"] != "restart-on-exit" or set(rule) - {"id", "trigger", "max_events", "enabled"}:
                raise ValueError("Use recovery SESSION LIMIT for process exits")
            if type(rule.get("max_events")) is not int or not 1 <= rule["max_events"] <= 5:
                raise ValueError("Restart limit must be 1 to 5")
            if type(rule.get("enabled", True)) is not bool:
                raise ValueError("enabled must be boolean")
            return {
                **rule,
                "enabled": rule.get("enabled", True),
                "observe": owner,
                "target": owner,
                "delivery": "restart",
                "message": "异常退出时恢复原会话",
            }
        if rule["id"] == "restart-on-exit":
            raise ValueError("Reserved recovery rule ID")
        if (
            not isinstance(trigger, dict)
            or set(trigger) - {"type", "seconds"}
            or trigger.get("type")
            not in ("interval", "idle_for", "turn_completed", "turn_failed", "rate_limit_exceeded")
        ):
            raise ValueError("Invalid rule trigger")
        if trigger["type"] in ("interval", "idle_for"):
            seconds = trigger.get("seconds")
            if (
                type(seconds) not in (int, float)
                or not math.isfinite(seconds)
                or not 0.1 <= seconds <= 31536000
            ):
                raise ValueError("Trigger seconds must be between 0.1 and one year")
        elif "seconds" in trigger:
            raise ValueError("Turn trigger does not accept seconds")

        def target(name):
            if name == "parent":
                return owner
            if name == "upper_agent":
                return self.sessions.upper_agent(owner).sid
            return self.sessions.get(identity(name)).sid

        rule["target"] = target(rule.get("target", "parent"))
        rule["observe"] = target(rule.get("observe", "parent"))
        for name, default in (
            ("enabled", True),
            ("coalesce", True),
            ("while_attached", trigger["type"] == "interval"),
        ):
            rule.setdefault(name, default)
            if type(rule[name]) is not bool:
                raise ValueError(name + " must be boolean")
        rule.setdefault("delivery", "auto_when_ready")
        if rule["delivery"] not in ("auto_when_ready", "notify") or rule.get("busy", "wait") != "wait":
            raise ValueError("Delivery must be auto_when_ready/notify; busy policy is wait")
        rule["busy"] = "wait"
        message = rule.get("message")
        validate_message(message)
        for name, default in (("cooldown_seconds", 1), ("ttl_seconds", 86400)):
            rule.setdefault(name, default)
            if (
                type(rule[name]) not in (int, float)
                or not math.isfinite(rule[name])
                or not 0 <= rule[name] <= 31536000
            ):
                raise ValueError("Invalid " + name)
        rule.setdefault("max_events", 100)
        if type(rule["max_events"]) is not int or not 1 <= rule["max_events"] <= 100000:
            raise ValueError("max_events must be a positive integer")
        return rule

    def apply(self, owner, value, revision=None, now=None):
        owner = identity(owner)
        rule = self.validate_rule(owner, value)
        now = time.time() if now is None else now
        with self.transaction() as db:
            old = db.execute(
                "SELECT revision FROM rules WHERE sid=? AND id=?", (owner, rule["id"])
            ).fetchone()
            if old and revision != old["revision"]:
                raise ValueError("Rule revision changed or omitted; list it and pass --revision")
            if not old and revision not in (None, 0):
                raise ValueError("Rule does not exist at this revision")
            rev = old["revision"] + 1 if old else 1
            due = now + rule["trigger"]["seconds"] if rule["trigger"]["type"] == "interval" else None
            db.execute(
                "INSERT OR REPLACE INTO rules(sid,id,revision,definition,next_due) VALUES(?,?,?,?,?)",
                (owner, rule["id"], rev, dump(rule), due),
            )
            self.cancel_queued(db, owner, rule["id"], "rule_revised")
        return {"sid": owner, "revision": rev, "next_due": due, "rule": rule}

    def rules(self, owner=None):
        with self.transaction() as db:
            rows = db.execute(
                "SELECT * FROM rules" + (" WHERE sid=?" if owner else "") + " ORDER BY sid,id",
                (owner,) if owner else (),
            ).fetchall()
            return [{**dict(r), "rule": json.loads(r["definition"])} for r in rows]

    def cancel_queued(self, db, owner, rule_id, reason):
        db.execute(
            "UPDATE events SET status='cancelled' WHERE status='queued' AND id IN (SELECT id FROM deliveries WHERE owner=? AND rule_id=?)",
            (owner, rule_id),
        )
        db.execute(
            "UPDATE deliveries SET reason=? WHERE owner=? AND rule_id=? AND id IN (SELECT id FROM events WHERE status='cancelled')",
            (reason, owner, rule_id),
        )

    def change(self, owner, rule_id, action, revision=None):
        safe_id(rule_id)
        with self.transaction() as db:
            row = db.execute("SELECT * FROM rules WHERE sid=? AND id=?", (owner, rule_id)).fetchone()
            if not row:
                raise ValueError("Rule not found")
            if revision is not None and row["revision"] != revision:
                raise ValueError("Rule revision changed")
            self.cancel_queued(db, owner, rule_id, "rule_" + action)
            if action == "delete":
                db.execute("DELETE FROM rules WHERE sid=? AND id=?", (owner, rule_id))
            else:
                rule = json.loads(row["definition"])
                rule["enabled"] = action == "resume"
                due = (
                    time.time() + rule["trigger"]["seconds"]
                    if rule["trigger"]["type"] == "interval"
                    else None
                )
                db.execute(
                    "UPDATE rules SET definition=?,revision=revision+1,next_due=?,signal=NULL WHERE sid=? AND id=?",
                    (dump(rule), due, owner, rule_id),
                )
        return {"sid": owner, "id": rule_id, "action": action}

    def recovery(self, owner, limit):
        key = "restart-on-exit"
        row = next((r for r in self.rules(owner) if r["id"] == key), None)
        if row and row["rule"]["trigger"]["type"] != "process_exited":
            raise ValueError("Recovery ID is in use by another rule")
        if limit == "off":
            return self.change(owner, key, "pause", row["revision"]) if row else {"enabled": False}
        return self.apply(
            owner,
            {"id": key, "trigger": {"type": "process_exited"}, "max_events": int(limit)},
            revision=row["revision"] if row else 0,
        )

    def claim_restart(self, sid):
        with self.transaction() as db:
            row = db.execute(
                "SELECT definition,count FROM rules WHERE sid=? AND id='restart-on-exit'", (sid,)
            ).fetchone()
            if not row:
                return None
            rule = json.loads(row["definition"])
            if (
                rule["trigger"]["type"] != "process_exited"
                or not rule["enabled"]
                or row["count"] >= rule["max_events"]
            ):
                return None
            db.execute("UPDATE rules SET count=count+1 WHERE sid=? AND id='restart-on-exit'", (sid,))
            return row["count"] + 1

    def tick_rules(self, samples, now=None):
        now = time.time() if now is None else now
        made = []
        with self.transaction() as db:
            for r in db.execute("SELECT * FROM rules ORDER BY sid,id").fetchall():
                rule = json.loads(r["definition"])
                kind = rule["trigger"]["type"]
                if kind == "process_exited" or not rule["enabled"] or r["count"] >= rule["max_events"]:
                    continue
                sample = samples.get(rule["observe"], {})
                if kind != "interval" and (
                    not sample
                    or sample.get("closed")
                    or sample.get("native_observation_ready") is False
                    or sample.get("turn_status") == "unknown"
                ):
                    continue
                signal = f"{sample.get('turn_id')}:{sample.get('turn_status')}"
                due = False
                missed = 0
                token = signal
                if kind == "interval":
                    due = r["next_due"] is not None and r["next_due"] <= now
                    if due:
                        missed = int((now - r["next_due"]) // rule["trigger"]["seconds"])
                        token = str(r["next_due"])
                        db.execute(
                            "UPDATE rules SET next_due=? WHERE sid=? AND id=?",
                            (r["next_due"] + (missed + 1) * rule["trigger"]["seconds"], r["sid"], r["id"]),
                        )
                elif kind == "idle_for":
                    due = (
                        sample.get("turn_status") in ("idle", "completed")
                        and sample.get("idle_seconds", 0) >= rule["trigger"]["seconds"]
                        and signal != r["signal"]
                    )
                    if due:
                        db.execute(
                            "UPDATE rules SET signal=? WHERE sid=? AND id=?", (signal, r["sid"], r["id"])
                        )
                elif kind == "rate_limit_exceeded":
                    # Establish a baseline only from an actual Runner sample;
                    # absent workers and restored history must not replay errors.
                    if (
                        rule["observe"] not in samples
                        or sample.get("native_observation_ready") is False
                        or sample.get("turn_status")
                        not in ("idle", "active", "completed", "failed", "interrupted")
                    ):
                        continue
                    signal = f"{signal}:{sample.get('turn_error_code')}"
                    token = str(sample.get("turn_id"))
                    if signal != r["signal"]:
                        db.execute(
                            "UPDATE rules SET signal=? WHERE sid=? AND id=?", (signal, r["sid"], r["id"])
                        )
                        due = (
                            r["signal"] is not None
                            and bool(sample.get("turn_id"))
                            and sample.get("turn_status") == "failed"
                            and sample.get("turn_error_code") == "rate_limit_exceeded"
                        )
                        if db.execute(
                            "SELECT 1 FROM deliveries WHERE native_turn=?", (sample.get("turn_id"),)
                        ).fetchone():
                            due = False
                else:
                    if signal != r["signal"]:
                        db.execute(
                            "UPDATE rules SET signal=? WHERE sid=? AND id=?", (signal, r["sid"], r["id"])
                        )
                        due = r["signal"] is not None and sample.get("turn_status") == (
                            "completed" if kind == "turn_completed" else "failed"
                        )
                        # Do not let automatically generated turns trigger themselves.
                        if db.execute(
                            "SELECT 1 FROM deliveries WHERE native_turn=?", (sample.get("turn_id"),)
                        ).fetchone():
                            due = False
                if not due or now < r["cooldown_until"]:
                    continue
                pending = db.execute(
                    "SELECT 1 FROM deliveries d JOIN events e ON e.id=d.id WHERE d.owner=? AND d.rule_id=? AND e.status IN ('queued','sending','submitted','unknown')",
                    (r["sid"], r["id"]),
                ).fetchone()
                if pending and rule["coalesce"]:
                    continue
                key = hashlib.sha256(f"{r['sid']}:{r['id']}:{r['revision']}:{token}".encode()).hexdigest()[
                    :32
                ]
                event = {
                    "id": "rule-" + key,
                    "kind": "timer"
                    if kind == "interval"
                    else "completion"
                    if kind == "turn_completed"
                    else "alert"
                    if kind in ("turn_failed", "rate_limit_exceeded")
                    else "free",
                    "source": "runner.rule",
                    "target": rule["target"],
                    "at": stamp(),
                    "message": rule["message"],
                    "data": {
                        "owner_sid": r["sid"],
                        "rule_id": r["id"],
                        "revision": r["revision"],
                        "delivery": rule["delivery"],
                        "trigger": kind,
                        "while_attached": rule.get("while_attached", False),
                        "missed_count": missed,
                    },
                }
                if kind == "rate_limit_exceeded":
                    event["data"].update(
                        observe_sid=rule["observe"],
                        native_turn=sample["turn_id"],
                        error_code="rate_limit_exceeded",
                        confidence="confirmed",
                        signal_source="native_jsonl",
                    )
                if self._enqueue(db, event)["duplicate"]:
                    continue
                db.execute(
                    "INSERT OR IGNORE INTO deliveries(id,owner,rule_id,revision,created,expires,updated) VALUES(?,?,?,?,?,?,?)",
                    (
                        event["id"],
                        r["sid"],
                        r["id"],
                        r["revision"],
                        now,
                        now + rule["ttl_seconds"] if rule["ttl_seconds"] else None,
                        now,
                    ),
                )
                db.execute(
                    "UPDATE rules SET cooldown_until=?,count=count+1 WHERE sid=? AND id=?",
                    (now + rule["cooldown_seconds"], r["sid"], r["id"]),
                )
                made.append(event)
        return made

    def enqueue(self, event):
        auto = (
            isinstance(event, dict)
            and isinstance(event.get("data"), dict)
            and event["data"].get("delivery") == "auto_when_ready"
        )
        if auto:
            validate_message(event.get("message"))
        with self.transaction() as db:
            result = self._enqueue(db, event)
            if auto:
                db.execute(
                    "INSERT OR IGNORE INTO deliveries(id,created,updated) VALUES(?,?,?)",
                    (event["id"], time.time(), time.time()),
                )
        return result

    def claim(self, event_id, epoch, message, previous_turn=None):
        with self.transaction() as db:
            row = db.execute(
                "SELECT e.status,d.owner,d.rule_id,d.revision FROM deliveries d JOIN events e ON e.id=d.id WHERE d.id=?",
                (event_id,),
            ).fetchone()
            if not row or row["status"] != "queued":
                return False
            if row["owner"]:
                rule = db.execute(
                    "SELECT revision,definition FROM rules WHERE sid=? AND id=?",
                    (row["owner"], row["rule_id"]),
                ).fetchone()
                if (
                    not rule
                    or rule["revision"] != row["revision"]
                    or not json.loads(rule["definition"])["enabled"]
                ):
                    return False
            db.execute("UPDATE events SET status='sending' WHERE id=? AND status='queued'", (event_id,))
            db.execute(
                "UPDATE deliveries SET attempt=?,epoch=?,submitted_message=?,previous_turn=?,reason=NULL,updated=? WHERE id=?",
                (uuid.uuid4().hex, epoch, message, previous_turn, time.time(), event_id),
            )
        return True

    def receipts(self, sid=None, *, pending=False):
        with self.transaction() as db:
            query = "SELECT e.status,e.payload,d.* FROM deliveries d JOIN events e ON e.id=d.id WHERE 1=1"
            if sid:
                query += " AND e.sid=?"
            if pending:
                query += " AND e.status IN ('queued','sending','submitted','unknown')"
            rows = db.execute(query + " ORDER BY d.created", (sid,) if sid else ()).fetchall()
            return [{**dict(r), "event": json.loads(r["payload"])} for r in rows]

    def latest_receipt(self, sid):
        """Include rules owned here even when they send to the Upper Agent."""
        with self.transaction() as db:
            row = db.execute(
                """SELECT e.status,d.rule_id,d.reason,d.native_turn
                   FROM deliveries d JOIN events e ON e.id=d.id
                   WHERE d.owner=? OR e.sid=?
                   ORDER BY d.updated DESC, e.seq DESC LIMIT 1""",
                (sid, sid),
            ).fetchone()
            return dict(row) if row else None

    def update_delivery(self, event_id, status, **fields):
        allowed = {"attempt", "epoch", "native_turn", "reason", "submitted_message"}
        if set(fields) - allowed:
            raise ValueError("Unknown receipt fields")
        with self.transaction() as db:
            # A stale readiness check must not resurrect a paused/cancelled event.
            current = db.execute("SELECT status FROM events WHERE id=?", (event_id,)).fetchone()
            if not current:
                return
            if status in ("queued", "expired") and current[0] not in ("queued", "sending"):
                return
            if status == "queued" and current[0] == "sending":
                valid = db.execute(
                    "SELECT 1 FROM deliveries d LEFT JOIN rules r ON r.sid=d.owner AND r.id=d.rule_id WHERE d.id=? AND (d.owner IS NULL OR r.revision=d.revision)",
                    (event_id,),
                ).fetchone()
                if not valid:
                    status = "cancelled"
            db.execute("UPDATE events SET status=? WHERE id=?", (status, event_id))
            fields["updated"] = time.time()
            db.execute(
                "UPDATE deliveries SET " + ",".join(k + "=?" for k in fields) + " WHERE id=?",
                (*fields.values(), event_id),
            )

    def recover(self):
        with self.transaction() as db:
            db.execute("UPDATE events SET status='unknown' WHERE status IN ('sending','submitted')")
            db.execute(
                "UPDATE deliveries SET reason='runner_restarted; reconcile native history' WHERE id IN (SELECT id FROM events WHERE status='unknown')"
            )

    def acknowledge(self, sid, event_id):
        identity(sid)
        safe_id(event_id)
        with self.transaction() as db:
            row = db.execute("SELECT status FROM events WHERE sid=? AND id=?", (sid, event_id)).fetchone()
            if row and row["status"] in ("sending", "submitted", "unknown"):
                raise ValueError("Cannot acknowledge an unresolved delivery; inspect its receipt")
            if not row:
                raise ValueError("Event not found for this SID")
            if row["status"] != "queued":
                raise ValueError("Only queued events can be acknowledged")
            db.execute("UPDATE events SET status='acknowledged' WHERE sid=? AND id=?", (sid, event_id))
        return {"event_id": event_id, "status": "acknowledged"}
