"""Pair native user messages with their turn final; adapted from Codex 0.4.0 export.

Reads native JSONL independently of the model provider and the terminal UI.
"""

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def _kind(value):
    return value.replace("_", "").lower() if isinstance(value, str) else ""


def _text(item):
    if isinstance(item.get("text"), str):
        return item["text"]
    content = item.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            c["text"]
            for c in content
            if isinstance(c, dict)
            and isinstance(c.get("text"), str)
            and _kind(c.get("type")) in {"text", "inputtext", "outputtext"}
        )
    return None


def _timestamp(value):
    if isinstance(value, str):
        return value
    if type(value) in {int, float}:
        try:
            seconds = value / 1000 if value > 100_000_000_000 else value
            return datetime.fromtimestamp(seconds, timezone.utc).isoformat().replace("+00:00", "Z")
        except (ValueError, OverflowError, OSError):
            pass
    return None


class Conversation:
    def __init__(self):
        self.turns = {}
        self.active = None
        self.sequence = 0
        self.warnings = []
        self.native_id = None

    def warn(self, message):
        if message not in self.warnings:
            self.warnings.append(message)

    def turn(self, identity=None):
        identity = identity if isinstance(identity, str) and identity else self.active
        if not identity:
            identity = f"legacy-turn-{len(self.turns) + 1}"
        if identity not in self.turns:
            self.turns[identity] = {
                "id": identity,
                "users": {},
                "weak_users": [],
                "final": None,
                "legacy_final": None,
                "status": "running",
                "completed_at": None,
            }
        self.active = identity
        return self.turns[identity]

    def start(self, identity):
        identity = identity if isinstance(identity, str) and identity else None
        # Older rollouts may log the user before recording the turn context.
        if identity and self.active and self.active.startswith("legacy-turn-") and identity not in self.turns:
            old = self.turns.pop(self.active)
            old["id"] = identity
            self.turns[identity] = old
        return self.turn(identity)

    def user(self, turn, text, timestamp, item_id=None, client_id=None, weak=False):
        if text is None:
            return
        row = {"user": text, "user_timestamp": timestamp, "item_id": item_id if isinstance(item_id, str) else None,
               "client_id": client_id if isinstance(client_id, str) else None,
               "_sequence": self.sequence}
        if weak:
            turn["weak_users"].append(row)
            return
        key = item_id if isinstance(item_id, str) and item_id else f"event-{self.sequence}"
        if key in turn["users"]:
            row["_sequence"] = turn["users"][key]["_sequence"]
        turn["users"][key] = row

    def item(self, turn, item, timestamp):
        kind = _kind(item.get("type"))
        text = _text(item)
        if kind == "usermessage":
            # Typed user items represent actual submitted messages, not injected context.
            self.user(turn, text if text is not None else "", timestamp, item.get("id"),
                      item.get("client_id") or item.get("clientId"))
        elif kind in {"agentmessage", "assistantmessage"} and text is not None:
            if item.get("phase") == "final_answer":
                turn["final"] = text
            elif item.get("phase") is None:
                turn["legacy_final"] = text

    def feed(self, row):
        self.sequence += 1
        payload = row.get("payload")
        if not isinstance(payload, dict):
            return
        row_type = row.get("type")
        if row_type == "session_meta":
            self.native_id = payload.get("id")
            return
        if (
            self.native_id
            and payload.get("thread_id") is not None
            and payload.get("thread_id") != self.native_id
        ):
            return
        explicit = payload.get("turn_id") or row.get("turn_id")
        stamp = _timestamp(row.get("timestamp"))
        if row_type == "turn_context":
            self.start(explicit)
            return
        if row_type == "event_msg":
            kind = payload.get("type")
            if kind == "task_started":
                self.start(explicit)
            elif kind == "item_completed" and isinstance(payload.get("item"), dict):
                self.item(self.turn(explicit), payload["item"], stamp)
            elif kind in {"user_message", "user_msg"}:
                message = payload.get("message", payload.get("text"))
                if isinstance(message, str):
                    self.user(self.turn(explicit), message, stamp, payload.get("id"),
                              payload.get("client_id") or payload.get("clientId"))
            elif kind == "agent_message":
                text = payload.get("message", payload.get("text"))
                if isinstance(text, str):
                    turn = self.turn(explicit)
                    if payload.get("phase") == "final_answer":
                        turn["final"] = text
                    elif payload.get("phase") is None:
                        turn["legacy_final"] = text
            elif kind == "task_complete":
                turn = self.turn(explicit)
                turn["status"] = "failed" if payload.get("error") else "completed"
                turn["completed_at"] = _timestamp(payload.get("completed_at")) or stamp
                for field in ("last_agent_message", "last_assistant_message"):
                    if isinstance(payload.get(field), str):
                        turn["final"] = payload[field]
                        break
                if self.active == turn["id"]:
                    self.active = None
            elif kind in {"turn_aborted", "turn_failed"}:
                turn = self.turn(explicit)
                turn["status"] = "interrupted" if kind == "turn_aborted" else "failed"
                if self.active == turn["id"]:
                    self.active = None
        elif row_type == "response_item" and payload.get("type") == "message":
            role = payload.get("role")
            if role == "user":
                self.user(self.turn(explicit), _text(payload), stamp, payload.get("id"),
                          payload.get("client_id") or payload.get("clientId"), weak=True)
            elif role == "assistant":
                text = _text(payload)
                if text is not None:
                    turn = self.turn(explicit)
                    if payload.get("phase") == "final_answer":
                        turn["final"] = text
                    elif payload.get("phase") is None:
                        turn["legacy_final"] = text

    def result(self):
        exchanges = []
        for turn in self.turns.values():
            users = list(turn["users"].values())
            if not users and turn["weak_users"]:
                # Old response-only logs cannot distinguish injected user-role context.
                users = turn["weak_users"][-1:]
                self.warn(
                    "response_item_user_fallback: only the last user-role message per legacy turn is used"
                )
            if len(users) > 1:
                self.warn("multiple_user_messages_share_turn_final")
            answer = None
            if turn["status"] == "completed":
                answer = turn["final"] if turn["final"] is not None else turn["legacy_final"]
                if answer is None and users:
                    self.warn("completed_turn_without_final_answer")
            for user in users:
                exchanges.append(
                    {
                        **user,
                        "turn_id": turn["id"],
                        "assistant": answer,
                        "status": turn["status"],
                        "completed_at": turn["completed_at"],
                    }
                )
        exchanges.sort(key=lambda r: r["_sequence"])
        for row in exchanges:
            row.pop("_sequence")
        return {"exchanges": exchanges, "warnings": list(self.warnings)}


def read_rollout(path, native_id=None):
    conversation = Conversation()
    with Path(path).open("rb") as stream:
        remaining = os.fstat(stream.fileno()).st_size
        number = 0
        while remaining:
            line = stream.readline(remaining)
            remaining -= len(line)
            number += 1
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("Expected an object")
            except (ValueError, UnicodeDecodeError):
                conversation.warn("incomplete_tail" if remaining == 0 else f"invalid_json_line:{number}")
                continue
            conversation.feed(row)
    if native_id and conversation.native_id != native_id:
        raise ValueError("Native session identity differs from rollout metadata")
    return conversation.result()


def export_session(session):
    from codex_adapter import find_rollout

    manifest = session.manifest
    native_id = manifest.get("native_id")
    content = {"exchanges": [], "warnings": ["session_not_started"]}
    if native_id:
        content = read_rollout(find_rollout(session.home, native_id, manifest["workspace"]), native_id)
    return {
        "schema_version": 1,
        "session_id": session.sid,
        "session_name": manifest["name"],
        "native_id": native_id,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "source": "native_rollout" if native_id else None,
        **content,
    }


def format_export(report, format="json"):
    if format == "json":
        return json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if format not in ("markdown", "md"):
        raise ValueError("Export format must be json or markdown")
    lines = ["# 对话导出", "", f"Session: {report['session_name']} ({report['session_id']})", ""]
    for number, row in enumerate(report["exchanges"], 1):
        lines += [
            f"## 第 {number} 条输入",
            "",
            f"Turn: {row['turn_id']} · {row['status']}",
            "",
            "### 用户",
            "",
            row["user"],
            "",
            "### Agent 最终回复",
            "",
            row["assistant"] if row["assistant"] is not None else "（尚无最终回复）",
            "",
        ]
    if report["warnings"]:
        lines += ["## 说明", "", *[f"- {warning}" for warning in report["warnings"]], ""]
    return "\n".join(lines)


def write_export(path, text):
    path = Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".export-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        # Hard linking publishes the complete file and refuses to overwrite an existing one.
        os.link(temporary, path)
    finally:
        os.unlink(temporary)
    return path
