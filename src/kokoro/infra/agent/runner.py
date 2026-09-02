"""Agent runner combining the HAI 041 streaming wrapper and HAI 046 run bundle."""

from __future__ import annotations

import json
import os
import shlex
import signal
import subprocess
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..env import load_env_file, redact_mapping
from ..runlog import atomic_write_json, atomic_write_text, sha256_file, utc_now
from ..trajectory.events import normalize_native_event, summarize_trajectory

DEFAULT_MODEL = "gpt-5.6-luna"


@dataclass(frozen=True, slots=True)
class AgentRunConfig:
    workspace: Path
    runs_root: Path
    model: str = DEFAULT_MODEL
    reasoning_effort: str = "medium"
    sandbox: str = "workspace-write"
    timeout_sec: float = 900
    command: str | list[str] | None = None
    extra_args: list[str] = field(default_factory=list)
    extra_env: dict[str, str] = field(default_factory=dict)
    env_file: str | Path | None = None
    ephemeral: bool = True


@dataclass(frozen=True, slots=True)
class AgentRunResult:
    schema_version: str
    run_id: str
    run_dir: str
    status: str
    returncode: int | None
    timed_out: bool
    started_at: str
    finished_at: str
    duration_sec: float
    workspace: str
    prompt_sha256: str
    trajectory_summary: dict[str, Any]
    error: str = ""
    dry_run: bool = False

    @property
    def ok(self) -> bool:
        return self.status in {"succeeded", "dry_run"}

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def resolve_command(command: str | list[str] | None = None) -> list[str]:
    if isinstance(command, list):
        return [str(item) for item in command]
    return shlex.split(command or os.environ.get("KOKORO_AGENT_COMMAND") or "codex exec")


def build_command(config: AgentRunConfig, *, last_message: Path) -> list[str]:
    base = resolve_command(config.command)
    executable = Path(base[0]).name if base else ""
    is_codex = executable == "codex" and "exec" in base
    if is_codex:
        if "--json" not in base:
            base.append("--json")
        if config.ephemeral and "--ephemeral" not in base:
            base.append("--ephemeral")
        base.extend(["--model", config.model, "--config", f'model_reasoning_effort="{config.reasoning_effort}"', "--sandbox", config.sandbox, "--cd", str(config.workspace.resolve()), "--output-last-message", str(last_message)])
    base.extend(config.extra_args)
    if is_codex:
        base.append("-")
    return base


def _pump(stream: Any, raw_path: Path, normalized_path: Path | None, chunks: list[str], run_id: str) -> None:
    with raw_path.open("w", encoding="utf-8") as raw_handle:
        normalized_handle = normalized_path.open("w", encoding="utf-8") if normalized_path else None
        try:
            for line in iter(stream.readline, ""):
                chunks.append(line)
                raw_handle.write(line)
                raw_handle.flush()
                if normalized_handle is not None and line.strip():
                    try:
                        value = json.loads(line)
                        value = value if isinstance(value, dict) else {"value": value}
                    except json.JSONDecodeError:
                        value = {"type": "unparsed", "raw": line.rstrip("\n")}
                    normalized_handle.write(json.dumps(normalize_native_event(value, run_id=run_id).to_dict(), ensure_ascii=False, sort_keys=True) + "\n")
                    normalized_handle.flush()
        finally:
            if normalized_handle:
                normalized_handle.close()
            stream.close()


def run_agent(prompt: str, config: AgentRunConfig, *, run_id: str | None = None, dry_run: bool = False) -> AgentRunResult:
    if config.env_file is not None:
        load_env_file(config.env_file)
    run_id = run_id or f"agent_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
    run_dir = config.runs_root.resolve() / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    last_path = run_dir / "last_message.md"
    native_path, normalized_path, stderr_path = run_dir / "events.native.jsonl", run_dir / "trajectory.jsonl", run_dir / "stderr.log"
    atomic_write_text(run_dir / "prompt.md", prompt)
    command = build_command(config, last_message=last_path)
    command_record = {
        "argv": command[:-1] + ["<prompt-via-stdin>"], "workspace": str(config.workspace.resolve()),
        "model": config.model, "reasoning_effort": config.reasoning_effort, "sandbox": config.sandbox,
        "ephemeral": config.ephemeral, "environment": redact_mapping(config.extra_env),
    }
    atomic_write_json(run_dir / "command.json", command_record)
    started_at, started = utc_now(), time.monotonic()
    error, returncode, timed_out = "", None, False
    if dry_run:
        status = "dry_run"
        atomic_write_text(native_path, "")
        atomic_write_text(normalized_path, "")
        atomic_write_text(stderr_path, "")
    else:
        environment = {**os.environ, **{str(key): str(value) for key, value in config.extra_env.items()}}
        stdout_chunks: list[str] = []
        stderr_chunks: list[str] = []
        try:
            process = subprocess.Popen(command, cwd=str(config.workspace.resolve()), env=environment, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=1, start_new_session=True)
            assert process.stdin and process.stdout and process.stderr
            process.stdin.write(prompt)
            process.stdin.close()
            stdout_thread = threading.Thread(target=_pump, args=(process.stdout, native_path, normalized_path, stdout_chunks, run_id), daemon=True)
            stderr_thread = threading.Thread(target=_pump, args=(process.stderr, stderr_path, None, stderr_chunks, run_id), daemon=True)
            stdout_thread.start()
            stderr_thread.start()
            try:
                returncode = process.wait(timeout=config.timeout_sec)
            except subprocess.TimeoutExpired:
                timed_out, returncode = True, 124
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
                error = f"timeout after {config.timeout_sec}s"
            stdout_thread.join(timeout=5)
            stderr_thread.join(timeout=5)
            status = "succeeded" if returncode == 0 and not timed_out else "failed"
            if returncode not in (0, 124) and not error:
                error = f"agent exited {returncode}"
        except OSError as exc:
            status, error = "failed", f"{type(exc).__name__}: {exc}"
            atomic_write_text(native_path, "")
            atomic_write_text(normalized_path, "")
            atomic_write_text(stderr_path, error + "\n")
    summary = summarize_trajectory(normalized_path)
    finished_at = utc_now()
    result = AgentRunResult("kokoro-agent-run-v1", run_id, str(run_dir), status, returncode, timed_out, started_at, finished_at, round(time.monotonic() - started, 3), str(config.workspace.resolve()), sha256_file(run_dir / "prompt.md"), summary, error, dry_run)
    atomic_write_json(run_dir / "result.json", result.to_dict())
    manifest = {"schema_version": "kokoro-run-manifest-v1", "run_id": run_id, "files": {path.name: {"sha256": sha256_file(path), "size_bytes": path.stat().st_size} for path in sorted(run_dir.iterdir()) if path.is_file()}}
    atomic_write_json(run_dir / "manifest.json", manifest)
    return result
