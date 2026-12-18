"""Read native Codex rollout identity and incremental turn evidence."""

import json
from pathlib import Path


def native_identity(value):
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 128
        or any(not (c.isalnum() or c in "-_") for c in value)
    ):
        raise ValueError("Invalid native session ID")
    return value


def rollouts(home, native_id=None):
    result = []
    for folder in ("sessions", "archived_sessions"):
        for path in (Path(home) / folder).glob("**/rollout-*.jsonl"):
            try:
                with path.open("rb") as stream:
                    first = stream.readline(1024 * 1024)
                if not first.endswith(b"\n"):
                    continue
                row = json.loads(first)
                meta = row.get("payload", {})
                if row.get("type") == "session_meta" and meta.get("id"):
                    native_identity(meta["id"])
                    if native_id is None or meta["id"] == native_id:
                        result.append((path, meta))
            except (OSError, ValueError, AttributeError):
                continue
    return result


def find_rollout(home, native_id, workspace):
    matches = rollouts(home, native_id)
    if len(matches) != 1:
        raise ValueError("Native session history is missing or ambiguous; no new conversation was created")
    path, meta = matches[0]
    if meta.get("cwd") and Path(meta["cwd"]).resolve() != Path(workspace).resolve():
        raise ValueError("Native history workspace does not match the saved session")
    return path


class TurnCounter:
    """Count distinct turns with authoritative user submission evidence."""

    def __init__(self):
        self.turns = set()
        self.active = None
        self.legacy = 0
        self.native_id = None

    def start(self, identity):
        if identity:
            if self.active and self.active.startswith("legacy-turn-") and self.active in self.turns:
                self.turns.remove(self.active)
                self.turns.add(identity)
            self.active = identity

    def submit(self, identity):
        if identity:
            self.start(identity)
        if not self.active:
            self.legacy += 1
            self.active = f"legacy-turn-{self.legacy}"
        self.turns.add(self.active)

    def feed(self, row):
        payload = row.get("payload")
        if not isinstance(payload, dict):
            return
        if row.get("type") == "session_meta":
            self.native_id = payload.get("id")
            return
        if self.native_id and payload.get("thread_id") not in (None, self.native_id):
            return
        identity = payload.get("turn_id") or row.get("turn_id")
        identity = identity if isinstance(identity, str) and identity else None
        if row.get("type") == "turn_context":
            self.start(identity)
        elif row.get("type") == "event_msg":
            kind = payload.get("type")
            if kind == "task_started":
                self.start(identity)
            elif kind in ("user_message", "user_msg") and isinstance(
                payload.get("message", payload.get("text")), str
            ):
                self.submit(identity)
            elif kind == "item_completed" and isinstance(payload.get("item"), dict):
                item_type = payload["item"].get("type")
                if isinstance(item_type, str) and item_type.replace("_", "").lower() == "usermessage":
                    self.submit(identity)
            elif kind in ("task_complete", "turn_aborted", "turn_failed", "task_failed"):
                if identity is None or identity == self.active:
                    self.active = None

    @property
    def count(self):
        return len(self.turns)


class NativeObserver:
    def __init__(self, session, emit):
        self.session, self.emit = session, emit
        self.path, self.offset, self.pending = None, 0, b""
        self.status, self.turn_id = "idle", None
        self.warning = None
        self.error = None
        self.error_turn_id = None
        self.users = []
        self.outcomes = {}
        self.turns = TurnCounter()

    def scan(self):
        manifest = self.session.manifest
        if self.path is None:
            identity = manifest.get("native_id")
            matches = rollouts(self.session.home, identity)
            if not matches:
                return
            if len(matches) != 1:
                self.warning = "native_history_ambiguous"
                self.status = "unknown"
                return
            path, meta = matches[0]
            if meta.get("cwd") and Path(meta["cwd"]).resolve() != Path(manifest["workspace"]):
                self.warning = "native_workspace_mismatch"
                self.status = "unknown"
                return
            self.session.bind(meta["id"])
            self.path = path
            self.emit("session.bound", native_id=meta["id"])
        with self.path.open("rb") as stream:
            size = self.path.stat().st_size
            if size < self.offset:
                self.warning = "native_history_truncated"
                self.status = "unknown"
                return
            stream.seek(self.offset)
            data = stream.read(size - self.offset)
        self.offset += len(data)
        self.pending += data
        while b"\n" in self.pending:
            line, self.pending = self.pending.split(b"\n", 1)
            try:
                row = json.loads(line)
                self.turns.feed(row)
                payload = row.get("payload", {})
                if not isinstance(payload, dict):
                    continue
                if self.turns.native_id and payload.get("thread_id") not in (None, self.turns.native_id):
                    continue
                previous = (self.status, self.turn_id, self.error)
                if row.get("type") == "turn_context":
                    turn = payload.get("turn_id") or self.turn_id
                    if turn != self.turn_id:
                        self.error, self.error_turn_id = None, None
                    self.turn_id = turn
                if row.get("type") == "event_msg":
                    kind = payload.get("type")
                    if kind in ("task_started", "user_message", "user_msg"):
                        self.status = "active"
                        self.turn_id = payload.get("turn_id") or self.turn_id
                        self.error = None
                        self.error_turn_id = None
                    elif kind == "task_complete":
                        self.turn_id = payload.get("turn_id") or self.turn_id
                        self.error = payload.get("error") or None
                        self.error_turn_id = self.turn_id if self.error else None
                        self.status = "failed" if self.error else "completed"
                    elif kind == "turn_aborted":
                        self.turn_id = payload.get("turn_id") or self.turn_id
                        self.status = "interrupted"
                        self.error, self.error_turn_id = None, None
                    elif kind in ("turn_failed", "task_failed"):
                        self.turn_id = payload.get("turn_id") or self.turn_id
                        self.status = "failed"
                        self.error = payload.get("error") or None
                        self.error_turn_id = self.turn_id if self.error else None
                    text = None
                    if kind in ("user_message", "user_msg"):
                        text = payload.get("message", payload.get("text"))
                    elif kind == "item_completed" and isinstance(payload.get("item"), dict):
                        item = payload["item"]
                        if str(item.get("type", "")).replace("_", "").lower() == "usermessage":
                            from session_export import _text

                            text = _text(item)
                    if isinstance(text, str):
                        self.users.append((payload.get("turn_id") or self.turn_id, text))
                        self.users = self.users[-32:]
                    if kind in ("task_complete", "turn_failed", "task_failed", "turn_aborted"):
                        turn = payload.get("turn_id") or self.turn_id
                        self.outcomes[turn] = self.status
                        if len(self.outcomes) > 128:
                            self.outcomes.pop(next(iter(self.outcomes)))
                if previous != (self.status, self.turn_id, self.error):
                    extra = {"error": self.error} if self.error else {}
                    self.emit("turn.observed", status=self.status, turn_id=self.turn_id, **extra)
            except (ValueError, AttributeError):
                self.warning = "invalid_native_history_line"

    def final_status(self):
        return "interrupted" if self.status == "active" else self.status
