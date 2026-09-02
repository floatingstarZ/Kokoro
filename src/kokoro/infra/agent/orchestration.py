"""Generic parallel child-agent orchestration extracted from HAI 046."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from ..runlog import atomic_write_json, utc_now
from .runner import AgentRunConfig, AgentRunResult, run_agent


@dataclass(frozen=True, slots=True)
class AgentTask:
    task_id: str
    prompt: str
    metadata: dict[str, Any] | None = None


def run_parallel(tasks: list[AgentTask], config_factory: Callable[[AgentTask], AgentRunConfig], *, orchestration_dir: str | Path, max_workers: int = 4) -> dict[str, Any]:
    root = Path(orchestration_dir).resolve()
    root.mkdir(parents=True, exist_ok=False)
    started_at = utc_now()
    results: dict[str, AgentRunResult] = {}
    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(tasks) or 1))) as executor:
        future_map = {executor.submit(run_agent, task.prompt, config_factory(task), run_id=task.task_id): task for task in tasks}
        for future in as_completed(future_map):
            task = future_map[future]
            results[task.task_id] = future.result()
    payload = {
        "schema_version": "kokoro-orchestration-v1", "started_at": started_at, "finished_at": utc_now(),
        "status": "succeeded" if all(item.ok for item in results.values()) else "failed",
        "children": [{"task": asdict(task), "result": results[task.task_id].to_dict()} for task in tasks],
    }
    atomic_write_json(root / "orchestration.json", payload)
    return payload
