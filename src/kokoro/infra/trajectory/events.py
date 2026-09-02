"""Canonical trajectory event format and Codex event projection."""

from __future__ import annotations

import json
import threading
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..env import redact_mapping
from ..runlog import append_jsonl, read_jsonl, utc_now


@dataclass(frozen=True, slots=True)
class TrajectoryEvent:
    event_id: str
    timestamp: str
    source: str
    type: str
    run_id: str | None = None
    thread_id: str | None = None
    turn_id: str | None = None
    parent_event_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _identifier(raw: dict[str, Any], key: str) -> str | None:
    direct = raw.get(key)
    if direct is not None:
        return str(direct)
    for container_name in ("thread", "turn", "item", "response", "client_metadata"):
        container = raw.get(container_name)
        if isinstance(container, dict) and container.get(key) is not None:
            return str(container[key])
    return None


class TrajectoryRecorder:
    """Thread-safe append-only recorder that preserves full raw payloads."""

    def __init__(self, path: str | Path, *, run_id: str | None = None, source: str = "kokoro") -> None:
        self.path = Path(path)
        self.run_id = run_id
        self.source = source
        self._lock = threading.Lock()

    def record(self, event_type: str, payload: dict[str, Any] | None = None, *, source: str | None = None, thread_id: str | None = None, turn_id: str | None = None, parent_event_id: str | None = None, redact: bool = True) -> TrajectoryEvent:
        raw = payload or {}
        event = TrajectoryEvent(
            event_id=f"evt_{uuid.uuid4().hex}",
            timestamp=utc_now(),
            source=source or self.source,
            type=event_type,
            run_id=self.run_id,
            thread_id=thread_id or _identifier(raw, "thread_id"),
            turn_id=turn_id or _identifier(raw, "turn_id"),
            parent_event_id=parent_event_id,
            payload=redact_mapping(raw) if redact else raw,
        )
        with self._lock:
            append_jsonl(self.path, event.to_dict())
        return event

    def observe(self, event_type: str, payload: dict[str, Any]) -> None:
        self.record(event_type, payload)


def read_trajectory(path: str | Path) -> list[dict[str, Any]]:
    return read_jsonl(path, tolerate_invalid=True)


def _raw_payload(event: dict[str, Any]) -> dict[str, Any]:
    payload = event.get("payload")
    return payload if isinstance(payload, dict) else event


def summarize_trajectory(path_or_events: str | Path | list[dict[str, Any]]) -> dict[str, Any]:
    events = read_trajectory(path_or_events) if not isinstance(path_or_events, list) else path_or_events
    event_counts: dict[str, int] = {}
    threads: set[str] = set()
    turns: set[str] = set()
    tool_calls: list[dict[str, Any]] = []
    messages: list[str] = []
    usage: dict[str, int] = {}
    errors: list[str] = []
    for event in events:
        payload = _raw_payload(event)
        event_type = str(event.get("type") or payload.get("type") or "unknown")
        event_counts[event_type] = event_counts.get(event_type, 0) + 1
        for key, target in (("thread_id", threads), ("turn_id", turns)):
            value = event.get(key) or _identifier(payload, key)
            if value:
                target.add(str(value))
        item = payload.get("item") if isinstance(payload.get("item"), dict) else payload
        item_type = str(item.get("type") or "")
        if item_type in {"command_execution", "mcp_tool_call", "function_call", "tool_call", "web_search"}:
            tool_calls.append({"type": item_type, "name": item.get("name") or item.get("command"), "status": item.get("status"), "call_id": item.get("call_id") or item.get("id")})
        if item_type in {"agent_message", "assistant_message", "message"}:
            value = item.get("text") or item.get("content")
            if isinstance(value, str):
                messages.append(value)
        if event_type.endswith("error") or payload.get("error"):
            errors.append(str(payload.get("error") or payload.get("message") or event_type))
        possible_usage = payload.get("usage")
        if not isinstance(possible_usage, dict) and isinstance(payload.get("response"), dict):
            possible_usage = payload["response"].get("usage")
        if isinstance(possible_usage, dict):
            for key, value in possible_usage.items():
                if isinstance(value, (int, float)):
                    usage[key] = usage.get(key, 0) + int(value)
    return {
        "schema_version": "kokoro-trajectory-summary-v1",
        "event_count": len(events),
        "event_types": event_counts,
        "thread_ids": sorted(threads),
        "turn_ids": sorted(turns),
        "tool_call_count": len(tool_calls),
        "tool_calls": tool_calls,
        "assistant_message_count": len(messages),
        "last_assistant_message": messages[-1] if messages else "",
        "usage": usage,
        "errors": errors,
    }


def normalize_native_event(raw: dict[str, Any], *, run_id: str | None = None, source: str = "codex") -> TrajectoryEvent:
    """Wrap a native agent JSONL event without throwing any source fields away."""

    return TrajectoryEvent(
        event_id=f"evt_{uuid.uuid4().hex}", timestamp=utc_now(), source=source,
        type=str(raw.get("type") or "native.event"), run_id=run_id,
        thread_id=_identifier(raw, "thread_id"), turn_id=_identifier(raw, "turn_id"), payload=raw,
    )
