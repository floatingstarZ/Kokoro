"""Process-group-safe command execution with immutable output evidence."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from .artifacts import ArtifactRef, ArtifactStore


@dataclass(frozen=True, slots=True)
class ProcessResult:
    argv: list[str]
    cwd: str | None
    returncode: int
    timed_out: bool
    elapsed_sec: float
    stdout: ArtifactRef
    stderr: ArtifactRef

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    def to_evidence(self) -> dict:
        return {"command": self.argv, "cwd": self.cwd, "returncode": self.returncode, "timed_out": self.timed_out, "elapsed_sec": self.elapsed_sec, "artifacts": [self.stdout.to_dict(), self.stderr.to_dict()]}


class ProcessRunner:
    def __init__(self, artifacts: ArtifactStore | str | Path) -> None:
        self.artifacts = artifacts if isinstance(artifacts, ArtifactStore) else ArtifactStore(artifacts)

    def run(self, argv: list[str], *, cwd: str | Path | None = None, timeout_sec: float = 60, env: Mapping[str, str] | None = None, logical_prefix: str = "process", stdin: str | None = None) -> ProcessResult:
        started = time.monotonic()
        process = subprocess.Popen([str(item) for item in argv], cwd=str(cwd) if cwd else None, env={**os.environ, **dict(env)} if env else None, text=True, stdin=subprocess.PIPE if stdin is not None else None, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        timed_out = False
        try:
            stdout, stderr = process.communicate(input=stdin, timeout=timeout_sec)
            returncode = int(process.returncode)
        except subprocess.TimeoutExpired:
            timed_out, returncode = True, 124
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                stdout, stderr = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                stdout, stderr = process.communicate()
            stderr = (stderr or "") + f"\n[TIMEOUT after {timeout_sec}s; killed process group]\n"
        prefix = logical_prefix.strip("/") or "process"
        return ProcessResult([str(item) for item in argv], str(cwd) if cwd else None, returncode, timed_out, time.monotonic() - started, self.artifacts.put_text(stdout or "", logical_name=f"{prefix}/stdout.log"), self.artifacts.put_text(stderr or "", logical_name=f"{prefix}/stderr.log"))
