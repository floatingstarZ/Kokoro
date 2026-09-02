"""Launch the complete Codex -> capture -> Hermes OAuth trajectory stack."""

from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from ..runlog import atomic_write_json, atomic_write_text, sha256_file, utc_now
from .events import normalize_native_event, summarize_trajectory


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_ready(process: subprocess.Popen[Any], port: int, label: str) -> None:
    for _ in range(100):
        if process.poll() is not None:
            raise RuntimeError(f"{label} exited before readiness with {process.returncode}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError(f"{label} did not become ready on port {port}")


def _stop(process: subprocess.Popen[Any] | None) -> None:
    if process is None or process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=5)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def run_stack(*, capture_dir: Path, prompt: str, workspace: Path, model: str, hermes_root: Path, python: str = sys.executable, codex_args: list[str] | None = None, local_api_key: str = "local-kokoro-capture", timeout_sec: float = 900, max_requests: int = 2_000, max_total_tokens: int = 40_000_000, delete_superseded: bool = False) -> dict[str, Any]:
    capture_dir, workspace = capture_dir.resolve(), workspace.resolve()
    capture_dir.mkdir(parents=True, exist_ok=False)
    requests_dir = capture_dir / "requests"
    requests_dir.mkdir()
    bridge_port, capture_port = _free_port(), _free_port()
    while capture_port == bridge_port:
        capture_port = _free_port()
    bridge_log = (capture_dir / "oauth_bridge.log").open("w", encoding="utf-8")
    capture_log = (capture_dir / "capture_proxy.log").open("w", encoding="utf-8")
    bridge: subprocess.Popen[Any] | None = None
    capture: subprocess.Popen[Any] | None = None
    started_at, started = utc_now(), time.monotonic()
    atomic_write_text(capture_dir / "prompt.md", prompt)
    try:
        bridge_command = [python, "-m", "kokoro.infra.trajectory.codex_oauth_proxy", "--host", "127.0.0.1", "--port", str(bridge_port), "--api-key", local_api_key, "--model", model, "--no-force-model", "--hermes-root", str(hermes_root), "--trace-path", str(capture_dir / "oauth_bridge_trace.jsonl")]
        capture_command = [python, "-m", "kokoro.infra.trajectory.capture_proxy", "--listen", f"127.0.0.1:{capture_port}", "--upstream", f"http://127.0.0.1:{bridge_port}", "--output-dir", str(requests_dir), "--max-requests", str(max_requests), "--max-total-tokens", str(max_total_tokens)]
        if delete_superseded:
            capture_command.append("--delete-superseded")
        package_src = str(Path(__file__).resolve().parents[3])
        existing_pythonpath = os.environ.get("PYTHONPATH", "")
        environment = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONPATH": package_src + (os.pathsep + existing_pythonpath if existing_pythonpath else "")}
        bridge = subprocess.Popen(bridge_command, env=environment, stdout=bridge_log, stderr=subprocess.STDOUT, start_new_session=True)
        _wait_ready(bridge, bridge_port, "OAuth bridge")
        capture = subprocess.Popen(capture_command, env=environment, stdout=capture_log, stderr=subprocess.STDOUT, start_new_session=True)
        _wait_ready(capture, capture_port, "capture proxy")
        local_base = f"http://127.0.0.1:{capture_port}/v1"
        codex_command = ["codex", "exec", "--json", "--ephemeral", "--model", model, "--cd", str(workspace), "--output-last-message", str(capture_dir / "last_message.md"), "-c", 'model_provider="kokoro_trajectory"', "-c", 'model_providers.kokoro_trajectory.name="Kokoro trajectory capture"', "-c", f'model_providers.kokoro_trajectory.base_url="{local_base}"', "-c", 'model_providers.kokoro_trajectory.env_key="KOKORO_AGENT_PROXY_KEY"', "-c", 'model_providers.kokoro_trajectory.wire_api="responses"', "-c", "model_providers.kokoro_trajectory.requires_openai_auth=false", *(codex_args or []), "-"]
        atomic_write_json(capture_dir / "commands.json", {"bridge": bridge_command, "capture": capture_command, "codex": codex_command[:-1] + ["<prompt-via-stdin>"], "ports": {"bridge": bridge_port, "capture": capture_port}})
        completed = subprocess.run(codex_command, input=prompt, text=True, capture_output=True, timeout=timeout_sec, env={**environment, "KOKORO_AGENT_PROXY_KEY": local_api_key}, check=False)
        atomic_write_text(capture_dir / "codex_events.native.jsonl", completed.stdout)
        atomic_write_text(capture_dir / "codex_stderr.log", completed.stderr)
        with (capture_dir / "trajectory.jsonl").open("w", encoding="utf-8") as handle:
            for line in completed.stdout.splitlines():
                try:
                    raw = json.loads(line)
                    raw = raw if isinstance(raw, dict) else {"value": raw}
                except json.JSONDecodeError:
                    raw = {"type": "unparsed", "raw": line}
                handle.write(json.dumps(normalize_native_event(raw, source="codex").to_dict(), ensure_ascii=False, sort_keys=True) + "\n")
        status, returncode, error = ("succeeded", completed.returncode, "") if completed.returncode == 0 else ("failed", completed.returncode, f"codex exited {completed.returncode}")
    except subprocess.TimeoutExpired as exc:
        atomic_write_text(capture_dir / "codex_events.native.jsonl", exc.stdout or "")
        atomic_write_text(capture_dir / "codex_stderr.log", exc.stderr or "")
        atomic_write_text(capture_dir / "trajectory.jsonl", "")
        status, returncode, error = "failed", 124, f"timeout after {timeout_sec}s"
    except Exception as exc:
        atomic_write_text(capture_dir / "stack_error.log", f"{type(exc).__name__}: {exc}\n")
        if not (capture_dir / "trajectory.jsonl").exists():
            atomic_write_text(capture_dir / "trajectory.jsonl", "")
        status, returncode, error = "failed", None, f"{type(exc).__name__}: {exc}"
    finally:
        _stop(capture)
        _stop(bridge)
        bridge_log.close()
        capture_log.close()
    result = {"schema_version": "kokoro-codex-capture-stack-v1", "status": status, "returncode": returncode, "error": error, "started_at": started_at, "finished_at": utc_now(), "duration_sec": round(time.monotonic() - started, 3), "capture_dir": str(capture_dir), "trajectory_summary": summarize_trajectory(capture_dir / "trajectory.jsonl")}
    atomic_write_json(capture_dir / "result.json", result)
    atomic_write_json(capture_dir / "manifest.json", {path.name: {"sha256": sha256_file(path), "size_bytes": path.stat().st_size} for path in capture_dir.iterdir() if path.is_file()})
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Codex behind Kokoro's lossless capture stack")
    parser.add_argument("--capture-dir", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--prompt")
    parser.add_argument("--prompt-file", type=Path)
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--hermes-root", type=Path, default=Path(os.environ.get("KOKORO_HERMES_ROOT", str(Path.home() / "Desktop/work/hermes-agent"))))
    parser.add_argument("--python", default=os.environ.get("KOKORO_CAPTURE_PYTHON", sys.executable))
    parser.add_argument("--timeout-sec", type=float, default=900)
    parser.add_argument("--max-requests", type=int, default=2000)
    parser.add_argument("--max-total-tokens", type=int, default=40_000_000)
    parser.add_argument("--delete-superseded", action="store_true")
    parser.add_argument("codex_args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    prompt = args.prompt_file.read_text(encoding="utf-8") if args.prompt_file else args.prompt if args.prompt is not None else sys.stdin.read()
    result = run_stack(capture_dir=args.capture_dir, prompt=prompt, workspace=args.workspace, model=args.model, hermes_root=args.hermes_root, python=args.python, codex_args=args.codex_args, timeout_sec=args.timeout_sec, max_requests=args.max_requests, max_total_tokens=args.max_total_tokens, delete_superseded=args.delete_superseded)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "succeeded" else 1


if __name__ == "__main__":
    raise SystemExit(main())
