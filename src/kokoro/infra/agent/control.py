"""Agent budget, activity log, prompt rendering, and isolated workspace control.

This is the task-neutral portion of HAI 040 `agent_workspace` and HAI 041
`agent_control`. It records explicit operational facts, never hidden reasoning.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from ..runlog import atomic_write_json, atomic_write_text, utc_now
from ..trajectory.events import TrajectoryRecorder

_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


@dataclass(slots=True)
class AgentBudget:
    max_requests: int = 2_000
    max_tokens: int = 40_000_000
    requests_used: int = 0
    tokens_used: int = 0

    def can_spend(self, *, requests: int = 1, tokens: int = 0) -> bool:
        return self.requests_used + requests <= self.max_requests and self.tokens_used + tokens <= self.max_tokens

    def spend(self, *, requests: int = 1, tokens: int = 0) -> None:
        if not self.can_spend(requests=requests, tokens=tokens):
            raise RuntimeError("agent budget exhausted")
        self.requests_used += requests
        self.tokens_used += tokens

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class AgentActivity:
    kind: str
    summary: str
    reason: str = ""
    expected_effect: str = ""
    files_changed: list[str] = field(default_factory=list)
    metrics: dict[str, int | float] = field(default_factory=dict)
    details: dict[str, Any] = field(default_factory=dict)
    actor: str = "agent"
    source: str = "manual"


def render_prompt_template(text: str, values: Mapping[str, Any], *, source: str = "prompt") -> str:
    """Replace simple `{identifier}` fields while preserving JSON braces."""

    missing = sorted({match.group(1) for match in _PLACEHOLDER_RE.finditer(text)} - set(values))
    if missing:
        raise ValueError(f"unknown placeholder(s) in {source}: {missing}")
    return _PLACEHOLDER_RE.sub(lambda match: str(values[match.group(1)]), text)


def _tree_digest(root: Path) -> tuple[str, int]:
    digest, count = hashlib.sha256(), 0
    for path in sorted(item for item in root.rglob("*") if item.is_file() and ".git" not in item.parts):
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
        count += 1
    return "sha256:" + digest.hexdigest(), count


class AgentControlSession:
    """Own one private workspace and its append-only activity trajectory."""

    def __init__(self, root: str | Path, *, session_id: str, budget: AgentBudget | None = None) -> None:
        self.root = Path(root).resolve()
        self.session_id = session_id
        self.budget = budget or AgentBudget()
        self.recorder = TrajectoryRecorder(self.root / "trajectory" / "activity.jsonl", run_id=session_id, source="agent-control")

    def bootstrap(self, *, prompt_template: str = "{objective}\n", values: Mapping[str, Any] | None = None, config: Mapping[str, Any] | None = None) -> Path:
        if self.root.exists() and any(self.root.iterdir()):
            raise RuntimeError(f"refusing to overwrite non-empty agent workspace: {self.root}")
        for relative in ("context", "workspace", "sessions", "trajectory/raw_capture", "artifacts", "final"):
            (self.root / relative).mkdir(parents=True, exist_ok=True)
        rendered = render_prompt_template(prompt_template, values or {"objective": "Complete the assigned task."})
        atomic_write_text(self.root / "PROMPT.md", rendered.rstrip() + "\n")
        atomic_write_json(self.root / "config.json", {"schema_version": "kokoro-agent-control-v1", "session_id": self.session_id, "budget": self.budget.to_dict(), "config": dict(config or {}), "created_at": utc_now()})
        self.record(AgentActivity("workspace.created", "Created isolated agent workspace.", details={"root": str(self.root)}))
        return self.root

    def snapshot_sources(self, source: str | Path, *, includes: Sequence[str], initialize_git: bool = False) -> dict[str, Any]:
        source_root, target = Path(source).resolve(), self.root / "workspace"
        if any(target.iterdir()):
            raise RuntimeError(f"refusing to overwrite workspace snapshot: {target}")
        ignore = shutil.ignore_patterns(".git", ".env", ".venv", "__pycache__", "*.pyc", ".pytest_cache", "runs", "outputs")
        for name in includes:
            src = source_root / name
            dst = target / name
            if src.is_dir():
                shutil.copytree(src, dst, ignore=ignore)
            elif src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        digest, file_count = _tree_digest(target)
        manifest = {"schema_version": "kokoro-workspace-snapshot-v1", "source_root": str(source_root), "includes": list(includes), "digest": digest, "file_count": file_count, "created_at": utc_now()}
        atomic_write_json(target / ".kokoro_snapshot.json", manifest)
        if initialize_git:
            for command in (["git", "init", "--quiet"], ["git", "config", "user.name", "Kokoro Agent"], ["git", "config", "user.email", "kokoro-agent@localhost"], ["git", "add", "-A"], ["git", "commit", "--quiet", "--no-gpg-sign", "-m", "Frozen private agent baseline"]):
                completed = subprocess.run(command, cwd=target, text=True, capture_output=True, check=False)
                if completed.returncode != 0:
                    raise RuntimeError(f"workspace git command failed: {command}: {completed.stderr.strip()}")
        self.record(AgentActivity("workspace.snapshot", "Created immutable-base-derived private snapshot.", details=manifest))
        return manifest

    def record(self, activity: AgentActivity) -> dict[str, Any]:
        payload = {"schema_version": "kokoro-agent-activity-v1", "time": utc_now(), **asdict(activity)}
        event = self.recorder.record("agent.activity", payload)
        atomic_write_json(self.root / "trajectory" / "activity_latest.json", payload)
        return event.to_dict()

    def spend(self, *, requests: int = 1, tokens: int = 0) -> None:
        self.budget.spend(requests=requests, tokens=tokens)
        atomic_write_json(self.root / "context" / "budget.json", self.budget.to_dict())
        self.record(AgentActivity("budget.spend", "Recorded agent budget usage.", metrics={"requests": requests, "tokens": tokens}, details=self.budget.to_dict(), source="runtime"))
