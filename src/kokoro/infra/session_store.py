"""Durable control-plane state for Kokoro sessions.

The store deliberately keeps native Codex history out of SQLite.  It owns
logical session identity, native thread binding, lifecycle state, idempotency,
and a compact event index.  Raw app-server traffic belongs in trajectory or
capture evidence owned by the caller.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


SESSION_STATUSES = {
    "created",
    "starting",
    "idle",
    "running",
    "paused",
    "stopped",
    "completed",
    "unknown",
    "error",
    "disconnected",
}
GOAL_STATUSES = {"active", "paused", "blocked", "stopped", "complete"}
JOB_STATUSES = {"queued", "accepted", "running", "completed", "failed", "unknown", "cancelled"}
DELIVERY_STATUSES = {"pending", "accepted", "delivered", "failed", "unknown"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _json_or_none(value: str | None) -> Any:
    if value is None:
        return None
    return json.loads(value)


def _hash_payload(value: Any) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def summarize_event(method: str, params: Any) -> dict[str, Any]:
    """Keep event identity/state without persisting message or tool content."""
    value = params if isinstance(params, dict) else {"value": params}
    summary: dict[str, Any] = {"method": method}
    for key in ("threadId", "turnId", "emittedAtMs", "completedAtMs", "startedAtMs", "status", "error", "reason"):
        if key in value:
            item = value[key]
            summary[key] = item if key != "error" or isinstance(item, (str, int, float, bool)) or item is None else {"type": item.get("type"), "message": item.get("message")} if isinstance(item, dict) else str(item)
    thread = value.get("thread")
    if isinstance(thread, dict):
        for key in ("id", "sessionId", "cwd", "model", "path", "status", "updatedAt"):
            if key in thread:
                summary[f"thread_{key}"] = thread[key]
    turn = value.get("turn")
    if isinstance(turn, dict):
        for key in ("id", "status", "startedAt", "completedAt", "error"):
            if key in turn:
                item = turn[key]
                summary[f"turn_{key}"] = item if key != "error" or isinstance(item, (str, int, float, bool)) or item is None else {"type": item.get("type"), "message": item.get("message")} if isinstance(item, dict) else str(item)
        items = turn.get("items")
        if isinstance(items, list):
            summary["item_count"] = len(items)
    item = value.get("item")
    if isinstance(item, dict):
        summary["item_type"] = item.get("type")
        summary["item_id"] = item.get("id")
    return summary


@dataclass(frozen=True, slots=True)
class SessionRecord:
    session_id: str
    native_thread_id: str | None
    workspace: str
    model: str | None
    status: str
    control_fence: str | None
    current_turn_id: str | None
    resume_path: str | None
    resume_metadata: dict[str, Any] | None
    capture_id: str | None
    app_server_endpoint: str | None
    last_event_type: str | None
    last_event: dict[str, Any] | None
    last_event_at: str | None
    error: str | None
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class RequestRecord:
    scope: str
    request_id: str
    operation: str
    payload_hash: str
    status: str
    result: Any
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class GoalRecord:
    goal_id: str
    supervisor_session_id: str
    goal_session_id: str | None
    objective: str
    done_when: str
    status: str
    interval_seconds: int
    next_wake: str | None
    revision: int
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class JobRecord:
    job_id: str
    goal_id: str
    worker_session_id: str
    request_id: str
    objective: str
    status: str
    attempt: int
    completion_id: str | None
    result: Any
    evidence: Any
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class DeliveryRecord:
    delivery_id: str
    goal_id: str
    job_id: str
    target_session_id: str
    payload: Any
    status: str
    created_at: str
    delivered_at: str | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SessionStoreError(RuntimeError):
    pass


class IdempotencyConflict(SessionStoreError):
    pass


class SessionNotFound(SessionStoreError):
    pass


class SessionStore:
    """SQLite-backed session and idempotency repository."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(self.path, timeout=30, isolation_level=None, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA foreign_keys=ON")
        self._connection.execute("PRAGMA busy_timeout=30000")
        self._initialize()

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def __enter__(self) -> "SessionStore":
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                yield self._connection
            except BaseException:
                self._connection.rollback()
                raise
            else:
                self._connection.commit()

    def _initialize(self) -> None:
        with self._transaction() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    native_thread_id TEXT UNIQUE,
                    workspace TEXT NOT NULL,
                    model TEXT,
                    status TEXT NOT NULL,
                    control_fence TEXT,
                    current_turn_id TEXT,
                    resume_path TEXT,
                    resume_metadata_json TEXT,
                    capture_id TEXT,
                    app_server_endpoint TEXT,
                    last_event_type TEXT,
                    last_event_json TEXT,
                    last_event_at TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS session_requests (
                    scope TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    payload_hash TEXT NOT NULL,
                    status TEXT NOT NULL,
                    result_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (scope, request_id)
                );
                CREATE TABLE IF NOT EXISTS session_events (
                    session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
                    sequence INTEGER NOT NULL,
                    method TEXT NOT NULL,
                    summary_json TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    PRIMARY KEY (session_id, sequence)
                );
                CREATE INDEX IF NOT EXISTS session_events_received_idx ON session_events(session_id, received_at);
                CREATE TABLE IF NOT EXISTS goals (
                    goal_id TEXT PRIMARY KEY,
                    supervisor_session_id TEXT NOT NULL REFERENCES sessions(session_id),
                    goal_session_id TEXT REFERENCES sessions(session_id),
                    objective TEXT NOT NULL,
                    done_when TEXT NOT NULL,
                    status TEXT NOT NULL,
                    interval_seconds INTEGER NOT NULL,
                    next_wake TEXT,
                    revision INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    goal_id TEXT NOT NULL REFERENCES goals(goal_id) ON DELETE CASCADE,
                    worker_session_id TEXT NOT NULL REFERENCES sessions(session_id),
                    request_id TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempt INTEGER NOT NULL,
                    completion_id TEXT UNIQUE,
                    result_json TEXT,
                    evidence_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(goal_id, request_id)
                );
                CREATE TABLE IF NOT EXISTS deliveries (
                    delivery_id TEXT PRIMARY KEY,
                    goal_id TEXT NOT NULL REFERENCES goals(goal_id) ON DELETE CASCADE,
                    job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
                    target_session_id TEXT NOT NULL REFERENCES sessions(session_id),
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    delivered_at TEXT,
                    UNIQUE(job_id, target_session_id)
                );
                CREATE INDEX IF NOT EXISTS goals_status_idx ON goals(status, next_wake);
                CREATE INDEX IF NOT EXISTS jobs_goal_status_idx ON jobs(goal_id, status);
                """
            )
            columns = {row["name"] for row in db.execute("PRAGMA table_info(sessions)").fetchall()}
            if "control_fence" not in columns:
                db.execute("ALTER TABLE sessions ADD COLUMN control_fence TEXT")

    @staticmethod
    def _record(row: sqlite3.Row | None) -> SessionRecord | None:
        if row is None:
            return None
        return SessionRecord(
            session_id=row["session_id"], native_thread_id=row["native_thread_id"], workspace=row["workspace"], model=row["model"], status=row["status"],
            control_fence=row["control_fence"], current_turn_id=row["current_turn_id"], resume_path=row["resume_path"], resume_metadata=_json_or_none(row["resume_metadata_json"]),
            capture_id=row["capture_id"], app_server_endpoint=row["app_server_endpoint"], last_event_type=row["last_event_type"],
            last_event=_json_or_none(row["last_event_json"]), last_event_at=row["last_event_at"], error=row["error"], created_at=row["created_at"], updated_at=row["updated_at"],
        )

    @staticmethod
    def _request_record(row: sqlite3.Row | None) -> RequestRecord | None:
        if row is None:
            return None
        return RequestRecord(row["scope"], row["request_id"], row["operation"], row["payload_hash"], row["status"], _json_or_none(row["result_json"]), row["created_at"], row["updated_at"])

    @staticmethod
    def _goal_record(row: sqlite3.Row | None) -> GoalRecord | None:
        if row is None:
            return None
        return GoalRecord(row["goal_id"], row["supervisor_session_id"], row["goal_session_id"], row["objective"], row["done_when"], row["status"], int(row["interval_seconds"]), row["next_wake"], int(row["revision"]), row["created_at"], row["updated_at"])

    @staticmethod
    def _job_record(row: sqlite3.Row | None) -> JobRecord | None:
        if row is None:
            return None
        return JobRecord(row["job_id"], row["goal_id"], row["worker_session_id"], row["request_id"], row["objective"], row["status"], int(row["attempt"]), row["completion_id"], _json_or_none(row["result_json"]), _json_or_none(row["evidence_json"]), row["created_at"], row["updated_at"])

    @staticmethod
    def _delivery_record(row: sqlite3.Row | None) -> DeliveryRecord | None:
        if row is None:
            return None
        return DeliveryRecord(row["delivery_id"], row["goal_id"], row["job_id"], row["target_session_id"], _json_or_none(row["payload_json"]), row["status"], row["created_at"], row["delivered_at"])

    def create_session(
        self,
        *,
        session_id: str | None = None,
        workspace: str | Path,
        model: str | None = None,
        native_thread_id: str | None = None,
        status: str = "created",
        app_server_endpoint: str | None = None,
        capture_id: str | None = None,
    ) -> SessionRecord:
        if status not in SESSION_STATUSES:
            raise ValueError(f"invalid session status: {status}")
        session_id = session_id or str(uuid.uuid4())
        now = utc_now()
        with self._transaction() as db:
            db.execute(
                "INSERT INTO sessions(session_id,native_thread_id,workspace,model,status,capture_id,app_server_endpoint,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (session_id, native_thread_id, str(Path(workspace).expanduser().resolve()), model, status, capture_id, app_server_endpoint, now, now),
            )
        return self.get_session(session_id)  # type: ignore[return-value]

    def get_session(self, session_id: str) -> SessionRecord | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        return self._record(row)

    def require_session(self, session_id: str) -> SessionRecord:
        record = self.get_session(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        return record

    def get_by_native_thread(self, native_thread_id: str) -> SessionRecord | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM sessions WHERE native_thread_id=?", (native_thread_id,)).fetchone()
        return self._record(row)

    def list_sessions(self, *, status: str | None = None) -> list[SessionRecord]:
        query, args = "SELECT * FROM sessions", ()
        if status is not None:
            query, args = query + " WHERE status=?", (status,)
        query += " ORDER BY updated_at DESC"
        with self._lock:
            rows = self._connection.execute(query, args).fetchall()
        return [self._record(row) for row in rows if row is not None]

    def update_session(self, session_id: str, **changes: Any) -> SessionRecord:
        allowed = {"native_thread_id", "workspace", "model", "status", "control_fence", "current_turn_id", "resume_path", "resume_metadata_json", "capture_id", "app_server_endpoint", "error"}
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"unsupported session fields: {sorted(unknown)}")
        if "status" in changes and changes["status"] not in SESSION_STATUSES:
            raise ValueError(f"invalid session status: {changes['status']}")
        if "resume_metadata_json" in changes and not isinstance(changes["resume_metadata_json"], (str, type(None))):
            changes["resume_metadata_json"] = _json(changes["resume_metadata_json"])
        if not changes:
            return self.require_session(session_id)
        changes["updated_at"] = utc_now()
        assignments = ", ".join(f"{key}=?" for key in changes)
        with self._transaction() as db:
            cursor = db.execute(f"UPDATE sessions SET {assignments} WHERE session_id=?", (*changes.values(), session_id))
            if cursor.rowcount != 1:
                raise SessionNotFound(session_id)
        return self.require_session(session_id)

    def set_resume_info(self, session_id: str, *, path: str | Path | None = None, metadata: dict[str, Any] | None = None) -> SessionRecord:
        return self.update_session(session_id, resume_path=str(path) if path is not None else None, resume_metadata_json=metadata)

    def bind_capture(self, session_id: str, capture_id: str) -> SessionRecord:
        return self.update_session(session_id, capture_id=capture_id)

    def append_event(self, session_id: str, method: str, params: Any, *, received_at: str | None = None) -> SessionRecord:
        self.require_session(session_id)
        summary = summarize_event(method, params)
        now = received_at or utc_now()
        thread_id = summary.get("threadId") or summary.get("thread_id")
        if not thread_id:
            thread_id = summary.get("thread_id")
        turn_id = summary.get("turnId") or summary.get("turn_id") or summary.get("turn_id")
        status: str | None = None
        error: str | None = None
        if method == "thread/started":
            status = "idle"
            thread = params.get("thread") if isinstance(params, dict) else None
            if isinstance(thread, dict):
                thread_id = thread.get("id") or thread_id
        elif method == "turn/started":
            status = "running"
            turn = params.get("turn") if isinstance(params, dict) else None
            if isinstance(turn, dict):
                turn_id = turn.get("id") or turn_id
        elif method == "turn/completed":
            turn = params.get("turn") if isinstance(params, dict) else None
            status = "error" if isinstance(turn, dict) and turn.get("error") else "idle"
            if isinstance(turn, dict):
                turn_id = turn.get("id") or turn_id
                if turn.get("error"):
                    error = _json(turn["error"])
        elif method in {"thread/closed", "thread/deleted", "thread/archived"}:
            status = "stopped"
        elif method == "error":
            status = "unknown"
            error = _json(params)
        with self._transaction() as db:
            previous = db.execute("SELECT method,summary_json FROM session_events WHERE session_id=? ORDER BY sequence DESC LIMIT 1", (session_id,)).fetchone()
            if previous is not None and previous["method"] == method and previous["summary_json"] == _json(summary):
                return self.require_session(session_id)
            sequence = int(db.execute("SELECT COALESCE(MAX(sequence),0)+1 FROM session_events WHERE session_id=?", (session_id,)).fetchone()[0])
            db.execute("INSERT INTO session_events(session_id,sequence,method,summary_json,received_at) VALUES(?,?,?,?,?)", (session_id, sequence, method, _json(summary), now))
            updates: dict[str, Any] = {"last_event_type": method, "last_event_json": _json(summary), "last_event_at": now, "updated_at": now}
            if thread_id:
                updates["native_thread_id"] = thread_id
            if turn_id and method == "turn/started":
                updates["current_turn_id"] = turn_id
            if method == "turn/completed":
                updates["current_turn_id"] = None
            if method == "error" and (params.get("turnId") or params.get("threadId")):
                updates["current_turn_id"] = None
            if status:
                updates["status"] = status
            if error:
                updates["error"] = error
            current = db.execute("SELECT control_fence FROM sessions WHERE session_id=?", (session_id,)).fetchone()
            if method in {"thread/started", "thread/resumed"}:
                updates["control_fence"] = None
            elif method == "turn/completed" and current is not None and current["control_fence"] in {"paused", "stopped"}:
                updates["status"] = current["control_fence"]
            assignment = ", ".join(f"{key}=?" for key in updates)
            db.execute(f"UPDATE sessions SET {assignment} WHERE session_id=?", (*updates.values(), session_id))
        return self.require_session(session_id)

    def list_events(self, session_id: str, *, limit: int = 100) -> list[dict[str, Any]]:
        self.require_session(session_id)
        with self._lock:
            rows = self._connection.execute("SELECT sequence,method,summary_json,received_at FROM session_events WHERE session_id=? ORDER BY sequence DESC LIMIT ?", (session_id, max(1, int(limit)))).fetchall()
        return [{"sequence": row["sequence"], "method": row["method"], "summary": json.loads(row["summary_json"]), "received_at": row["received_at"]} for row in reversed(rows)]

    def begin_request(self, scope: str, request_id: str, operation: str, payload: Any) -> tuple[bool, RequestRecord]:
        payload_hash = _hash_payload(payload)
        now = utc_now()
        with self._transaction() as db:
            row = db.execute("SELECT * FROM session_requests WHERE scope=? AND request_id=?", (scope, request_id)).fetchone()
            if row is not None:
                record = self._request_record(row)
                assert record is not None
                if record.payload_hash != payload_hash or record.operation != operation:
                    raise IdempotencyConflict(f"request id reused with different payload: {scope}/{request_id}")
                return False, record
            db.execute("INSERT INTO session_requests(scope,request_id,operation,payload_hash,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?)", (scope, request_id, operation, payload_hash, "pending", now, now))
            row = db.execute("SELECT * FROM session_requests WHERE scope=? AND request_id=?", (scope, request_id)).fetchone()
        return True, self._request_record(row)  # type: ignore[arg-type]

    def complete_request(self, scope: str, request_id: str, *, status: str, result: Any = None) -> RequestRecord:
        if status not in {"pending", "accepted", "completed", "failed", "unknown"}:
            raise ValueError(f"invalid request status: {status}")
        with self._transaction() as db:
            cursor = db.execute("UPDATE session_requests SET status=?,result_json=?,updated_at=? WHERE scope=? AND request_id=?", (status, _json(result) if result is not None else None, utc_now(), scope, request_id))
            if cursor.rowcount != 1:
                raise SessionStoreError(f"unknown request: {scope}/{request_id}")
            row = db.execute("SELECT * FROM session_requests WHERE scope=? AND request_id=?", (scope, request_id)).fetchone()
        return self._request_record(row)  # type: ignore[return-value]

    def get_request(self, scope: str, request_id: str) -> RequestRecord | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM session_requests WHERE scope=? AND request_id=?", (scope, request_id)).fetchone()
        return self._request_record(row)

    def create_goal(
        self,
        *,
        supervisor_session_id: str,
        objective: str,
        done_when: str,
        goal_session_id: str | None = None,
        interval_seconds: int = 1_200,
        next_wake: str | None = None,
        goal_id: str | None = None,
    ) -> GoalRecord:
        self.require_session(supervisor_session_id)
        if goal_session_id is not None:
            self.require_session(goal_session_id)
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")
        goal_id, now = goal_id or str(uuid.uuid4()), utc_now()
        with self._transaction() as db:
            db.execute("INSERT INTO goals(goal_id,supervisor_session_id,goal_session_id,objective,done_when,status,interval_seconds,next_wake,revision,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)", (goal_id, supervisor_session_id, goal_session_id, objective, done_when, "active", interval_seconds, next_wake, 1, now, now))
        return self.get_goal(goal_id)  # type: ignore[return-value]

    def get_goal(self, goal_id: str) -> GoalRecord | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM goals WHERE goal_id=?", (goal_id,)).fetchone()
        return self._goal_record(row)

    def require_goal(self, goal_id: str) -> GoalRecord:
        goal = self.get_goal(goal_id)
        if goal is None:
            raise SessionStoreError(f"unknown goal: {goal_id}")
        return goal

    def list_goals(self, *, status: str | None = None) -> list[GoalRecord]:
        query, args = "SELECT * FROM goals", ()
        if status is not None:
            query, args = query + " WHERE status=?", (status,)
        query += " ORDER BY updated_at DESC"
        with self._lock:
            rows = self._connection.execute(query, args).fetchall()
        return [self._goal_record(row) for row in rows if row is not None]

    def update_goal(self, goal_id: str, *, status: str | None = None, goal_session_id: str | None = None, next_wake: str | None = None, objective: str | None = None, done_when: str | None = None) -> GoalRecord:
        goal = self.require_goal(goal_id)
        if status is not None and status not in GOAL_STATUSES:
            raise ValueError(f"invalid goal status: {status}")
        if goal.status in {"complete", "stopped"} and status not in {None, goal.status}:
            raise SessionStoreError(f"terminal goal cannot transition: {goal.status} -> {status}")
        if goal_session_id is not None:
            self.require_session(goal_session_id)
        changes: dict[str, Any] = {"revision": goal.revision + 1, "updated_at": utc_now()}
        for key, value in (("status", status), ("goal_session_id", goal_session_id), ("next_wake", next_wake), ("objective", objective), ("done_when", done_when)):
            if value is not None:
                changes[key] = value
        with self._transaction() as db:
            assignment = ", ".join(f"{key}=?" for key in changes)
            db.execute(f"UPDATE goals SET {assignment} WHERE goal_id=?", (*changes.values(), goal_id))
        return self.require_goal(goal_id)

    def create_job(self, *, goal_id: str, worker_session_id: str, objective: str, request_id: str, job_id: str | None = None, attempt: int = 1) -> JobRecord:
        goal = self.require_goal(goal_id)
        if goal.status != "active":
            raise SessionStoreError(f"goal is not active: {goal.status}")
        self.require_session(worker_session_id)
        if attempt <= 0:
            raise ValueError("attempt must be positive")
        job_id, now = job_id or str(uuid.uuid4()), utc_now()
        with self._transaction() as db:
            db.execute("INSERT INTO jobs(job_id,goal_id,worker_session_id,request_id,objective,status,attempt,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)", (job_id, goal_id, worker_session_id, request_id, objective, "queued", attempt, now, now))
        return self.get_job(job_id)  # type: ignore[return-value]

    def get_job(self, job_id: str) -> JobRecord | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return self._job_record(row)

    def require_job(self, job_id: str) -> JobRecord:
        job = self.get_job(job_id)
        if job is None:
            raise SessionStoreError(f"unknown job: {job_id}")
        return job

    def list_jobs(self, goal_id: str, *, statuses: set[str] | None = None) -> list[JobRecord]:
        self.require_goal(goal_id)
        query, args = "SELECT * FROM jobs WHERE goal_id=?", [goal_id]
        if statuses:
            invalid = statuses - JOB_STATUSES
            if invalid:
                raise ValueError(f"invalid job statuses: {sorted(invalid)}")
            query += " AND status IN (" + ",".join("?" for _ in statuses) + ")"
            args.extend(sorted(statuses))
        query += " ORDER BY created_at"
        with self._lock:
            rows = self._connection.execute(query, args).fetchall()
        return [self._job_record(row) for row in rows if row is not None]

    def update_job(self, job_id: str, *, status: str | None = None, result: Any = None, evidence: Any = None, completion_id: str | None = None) -> JobRecord:
        job = self.require_job(job_id)
        if status is not None and status not in JOB_STATUSES:
            raise ValueError(f"invalid job status: {status}")
        changes: dict[str, Any] = {"updated_at": utc_now()}
        if status is not None:
            changes["status"] = status
        if result is not None:
            changes["result_json"] = _json(result)
        if evidence is not None:
            changes["evidence_json"] = _json(evidence)
        if completion_id is not None:
            changes["completion_id"] = completion_id
        if job.status in {"completed", "failed", "cancelled"} and status not in {None, job.status}:
            raise SessionStoreError(f"terminal job cannot transition: {job.status} -> {status}")
        with self._transaction() as db:
            assignment = ", ".join(f"{key}=?" for key in changes)
            db.execute(f"UPDATE jobs SET {assignment} WHERE job_id=?", (*changes.values(), job_id))
        return self.require_job(job_id)

    def create_delivery(self, *, goal_id: str, job_id: str, target_session_id: str, payload: Any, delivery_id: str | None = None) -> DeliveryRecord:
        self.require_goal(goal_id)
        job = self.require_job(job_id)
        if job.goal_id != goal_id:
            raise SessionStoreError("job does not belong to goal")
        self.require_session(target_session_id)
        delivery_id = delivery_id or str(uuid.uuid4())
        now = utc_now()
        with self._transaction() as db:
            db.execute("INSERT INTO deliveries(delivery_id,goal_id,job_id,target_session_id,payload_json,status,created_at) VALUES(?,?,?,?,?,?,?)", (delivery_id, goal_id, job_id, target_session_id, _json(payload), "pending", now))
        return self.get_delivery(delivery_id)  # type: ignore[return-value]

    def get_delivery(self, delivery_id: str) -> DeliveryRecord | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM deliveries WHERE delivery_id=?", (delivery_id,)).fetchone()
        return self._delivery_record(row)

    def get_delivery_for_job(self, job_id: str, target_session_id: str) -> DeliveryRecord | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM deliveries WHERE job_id=? AND target_session_id=?", (job_id, target_session_id)).fetchone()
        return self._delivery_record(row)

    def list_deliveries(self, target_session_id: str, *, status: str | None = "pending") -> list[DeliveryRecord]:
        self.require_session(target_session_id)
        query, args = "SELECT * FROM deliveries WHERE target_session_id=?", [target_session_id]
        if status is not None:
            if status not in DELIVERY_STATUSES:
                raise ValueError(f"invalid delivery status: {status}")
            query += " AND status=?"
            args.append(status)
        query += " ORDER BY created_at"
        with self._lock:
            rows = self._connection.execute(query, args).fetchall()
        return [self._delivery_record(row) for row in rows if row is not None]

    def update_delivery(self, delivery_id: str, *, status: str, delivered_at: str | None = None) -> DeliveryRecord:
        if status not in DELIVERY_STATUSES:
            raise ValueError(f"invalid delivery status: {status}")
        delivery = self.get_delivery(delivery_id)
        if delivery is None:
            raise SessionStoreError(f"unknown delivery: {delivery_id}")
        with self._transaction() as db:
            db.execute("UPDATE deliveries SET status=?,delivered_at=? WHERE delivery_id=?", (status, delivered_at or (utc_now() if status == "delivered" else None), delivery_id))
        return self.get_delivery(delivery_id)  # type: ignore[return-value]


__all__ = [
    "DELIVERY_STATUSES",
    "DeliveryRecord",
    "GOAL_STATUSES",
    "GoalRecord",
    "IdempotencyConflict",
    "JOB_STATUSES",
    "JobRecord",
    "RequestRecord",
    "SESSION_STATUSES",
    "SessionNotFound",
    "SessionRecord",
    "SessionStore",
    "SessionStoreError",
    "summarize_event",
]
