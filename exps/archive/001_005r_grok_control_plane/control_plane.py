"""Small durable control-plane records inspired by long-lived Bot UX.

The native Codex transcript remains in CODEX_HOME.  These records describe the
human-facing role, memory, approval, and mode around a native session.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


class ControlPlane:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "kokoro-control.json"
        self._data: dict[str, Any] = {"profiles": [], "approvals": []}
        self._load()

    def _load(self) -> None:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(value, dict):
                self._data.update(value)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass
        if not self._data["profiles"]:
            now = time.time()
            self._data["profiles"] = [
                {"id": "primary-supervisor", "name": "Primary Supervisor", "label": "主入口", "color": "cyan", "workspace": "", "mode": "Think", "approval": "confirm external effects", "primary": True, "memory": [], "created_at": now, "updated_at": now},
                {"id": "code-review", "name": "Code Review", "label": "代码审查", "color": "blue", "workspace": "", "mode": "Fast", "approval": "draft changes", "primary": False, "memory": [], "created_at": now, "updated_at": now},
                {"id": "capture-research", "name": "Capture Research", "label": "证据研究", "color": "amber", "workspace": "", "mode": "DeepSearch", "approval": "confirm writes", "primary": False, "memory": [], "created_at": now, "updated_at": now},
            ]
            self._save()

    def _save(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self._data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.path)

    def reload_for_root(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.path = self.root / "kokoro-control.json"
        self._data = {"profiles": [], "approvals": []}
        self._load()

    def profiles(self) -> list[dict[str, Any]]:
        return sorted((dict(item) for item in self._data["profiles"]), key=lambda item: (not item.get("primary", False), item.get("name", "")))

    def profile(self, profile_id: str) -> dict[str, Any]:
        for item in self._data["profiles"]:
            if item["id"] == profile_id:
                return dict(item)
        raise KeyError(profile_id)

    def create_profile(self, *, name: str, workspace: str = "", mode: str = "Fast", label: str = "", approval: str = "confirm external effects") -> dict[str, Any]:
        if not name.strip():
            raise ValueError("profile name is required")
        now = time.time()
        item = {"id": _id("profile"), "name": name.strip(), "label": label.strip(), "color": "blue", "workspace": workspace, "mode": mode, "approval": approval, "primary": False, "memory": [], "created_at": now, "updated_at": now}
        self._data["profiles"].append(item)
        self._save()
        return dict(item)

    def set_primary(self, profile_id: str) -> dict[str, Any]:
        self.profile(profile_id)
        for item in self._data["profiles"]:
            item["primary"] = item["id"] == profile_id
            item["updated_at"] = time.time()
        self._save()
        return self.profile(profile_id)

    def add_memory(self, profile_id: str, text: str, *, source: str = "user") -> dict[str, Any]:
        if not text.strip():
            raise ValueError("memory text is required")
        for item in self._data["profiles"]:
            if item["id"] == profile_id:
                memory = {"id": _id("memory"), "text": text.strip(), "source": source, "created_at": time.time()}
                item.setdefault("memory", []).append(memory)
                item["updated_at"] = time.time()
                self._save()
                return dict(memory)
        raise KeyError(profile_id)

    def remove_memory(self, profile_id: str, memory_id: str) -> None:
        for item in self._data["profiles"]:
            if item["id"] == profile_id:
                item["memory"] = [memory for memory in item.get("memory", []) if memory.get("id") != memory_id]
                item["updated_at"] = time.time()
                self._save()
                return
        raise KeyError(profile_id)

    def approvals(self, *, status: str | None = None) -> list[dict[str, Any]]:
        values = self._data.get("approvals", [])
        if status:
            values = [item for item in values if item.get("status") == status]
        return sorted((dict(item) for item in values), key=lambda item: item.get("created_at", 0), reverse=True)

    def create_approval(self, *, session_id: str | None, title: str, summary: str, details: str = "", action: str = "review") -> dict[str, Any]:
        if not title.strip():
            raise ValueError("approval title is required")
        item = {"id": _id("approval"), "session_id": session_id, "title": title.strip(), "summary": summary.strip(), "details": details, "action": action, "status": "pending", "created_at": time.time(), "updated_at": time.time()}
        self._data.setdefault("approvals", []).append(item)
        self._save()
        return dict(item)

    def decide_approval(self, approval_id: str, status: str) -> dict[str, Any]:
        if status not in {"approved", "rejected", "cancelled"}:
            raise ValueError("invalid approval status")
        for item in self._data.get("approvals", []):
            if item["id"] == approval_id:
                item["status"] = status
                item["updated_at"] = time.time()
                self._save()
                return dict(item)
        raise KeyError(approval_id)

    def to_dict(self) -> dict[str, Any]:
        return {"profiles": self.profiles(), "approvals": self.approvals(), "pending_approvals": len(self.approvals(status="pending")), "path": str(self.path)}

