from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class ActionMode(StrEnum):
    SILENT = "silent"
    PROPOSE = "propose"
    CLARIFY = "clarify"
    ACT = "act"


class Permission(StrEnum):
    OBSERVE_ONLY = "observe-only"
    ASK_BEFORE_RUN = "ask-before-run"
    AUTO_REVERSIBLE = "auto-reversible"


@dataclass(frozen=True)
class Event:
    event_id: str
    ts: datetime
    source: str
    kind: str
    summary: str
    sensitivity: str = "workspace"
    ttl_seconds: int = 3600
    provenance: str = "user"

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Event":
        return cls(
            event_id=str(value["event_id"]),
            ts=datetime.fromisoformat(str(value["ts"])),
            source=str(value["source"]),
            kind=str(value["kind"]),
            summary=str(value["summary"]),
            sensitivity=str(value.get("sensitivity", "workspace")),
            ttl_seconds=int(value.get("ttl_seconds", 3600)),
            provenance=str(value.get("provenance", "user")),
        )


@dataclass(frozen=True)
class NeedHypothesis:
    need_type: str
    evidence: tuple[str, ...]
    confidence: float
    task_value: float
    error_cost: float
    urgency: float = 0.0
    expires_at: datetime | None = None

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "NeedHypothesis":
        expires = value.get("expires_at")
        return cls(
            need_type=str(value["need_type"]),
            evidence=tuple(str(item) for item in value.get("evidence", [])),
            confidence=float(value["confidence"]),
            task_value=float(value["task_value"]),
            error_cost=float(value["error_cost"]),
            urgency=float(value.get("urgency", 0.0)),
            expires_at=datetime.fromisoformat(str(expires)) if expires else None,
        )


@dataclass(frozen=True)
class InterventionContext:
    interruption_cost: float
    privacy_cost: float
    irreversibility_cost: float
    permission: Permission
    reversible: bool
    seconds_since_last_intervention: float | None = None
    explicit_do_not_disturb: bool = False

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "InterventionContext":
        elapsed = value.get("seconds_since_last_intervention")
        return cls(
            interruption_cost=float(value.get("interruption_cost", 0.0)),
            privacy_cost=float(value.get("privacy_cost", 0.0)),
            irreversibility_cost=float(value.get("irreversibility_cost", 0.0)),
            permission=Permission(str(value.get("permission", Permission.ASK_BEFORE_RUN))),
            reversible=bool(value.get("reversible", False)),
            seconds_since_last_intervention=float(elapsed) if elapsed is not None else None,
            explicit_do_not_disturb=bool(value.get("explicit_do_not_disturb", False)),
        )


@dataclass(frozen=True)
class Decision:
    mode: ActionMode
    net_utility: float
    reason: str
    evidence: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["mode"] = self.mode.value
        return value
