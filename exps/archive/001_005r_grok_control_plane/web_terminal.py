#!/usr/bin/env python3
"""Browser wrapper for the real Codex TUI.

The browser does not receive a transcript.  It attaches to a native PTY and
renders the same ANSI/VT stream that a local terminal would render.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import dataclasses
import fcntl
import http.server
import json
import os
import pty
import signal
import struct
import subprocess
import threading
import time
import termios
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from storage_manager import StorageManager
from control_plane import ControlPlane
from kokoro.infra.session_store import SessionStore


ROOT = Path(__file__).resolve().parent
ASSETS = ROOT.parents[2] / "src/kokoro/web/static/vendor"
MAX_HISTORY = 4 * 1024 * 1024


@dataclasses.dataclass(slots=True)
class SavedSession:
    session_id: str
    cwd: str
    model: str
    originator: str
    updated_at: float
    title: str
    cli_version: str
    parent_id: str | None
    fork_ordinal: int | None

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def discover_saved_sessions(workspace: Path, codex_home: Path | None = None) -> list[SavedSession]:
    codex_home = (codex_home or Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))).expanduser()
    root = codex_home / "sessions"
    if not root.exists():
        return []
    target = str(workspace.expanduser().resolve())
    found: dict[str, SavedSession] = {}
    for path in root.rglob("*.jsonl"):
        try:
            with path.open("r", encoding="utf-8") as handle:
                first = json.loads(handle.readline())
            if first.get("type") != "session_meta":
                continue
            payload = first.get("payload") or {}
            if str(payload.get("cwd") or "") != target:
                continue
            session_id = str(payload.get("session_id") or payload.get("id") or "")
            if not session_id:
                continue
            found[session_id] = SavedSession(
                session_id=session_id,
                cwd=target,
                model=str(payload.get("model") or payload.get("model_provider") or "native"),
                originator=str(payload.get("originator") or "codex-tui"),
                updated_at=path.stat().st_mtime,
                title=_session_title(path, session_id),
                cli_version=str(payload.get("cli_version") or ""),
                parent_id=str(payload.get("forked_from_id") or "") or None,
                fork_ordinal=int(payload["forked_from_ordinal_exclusive"]) if payload.get("forked_from_ordinal_exclusive") is not None else None,
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            continue
    return sorted(found.values(), key=lambda item: item.updated_at, reverse=True)


def _session_title(path: Path, session_id: str) -> str:
    """Find a short human label without loading or replaying the transcript."""
    try:
        with path.open("r", encoding="utf-8") as handle:
            for _ in range(160):
                line = handle.readline()
                if not line:
                    break
                record = json.loads(line)
                payload = record.get("payload") or {}
                text = ""
                if record.get("type") == "response_item" and payload.get("role") == "user":
                    content = payload.get("content") or []
                    text = " ".join(str(item.get("text") or "") for item in content if isinstance(item, dict))
                elif record.get("type") == "event_msg" and (payload.get("item") or {}).get("type") == "UserMessage":
                    content = (payload.get("item") or {}).get("content") or []
                    text = " ".join(str(item.get("text") or "") for item in content if isinstance(item, dict))
                text = " ".join(text.split())
                if text and not text.startswith("<environment_context>") and not text.startswith("<turn_"):
                    return text[:72] + ("…" if len(text) > 72 else "")
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass
    return f"Session {session_id[:8]}"


def build_codex_command(codex: str, *, resume_id: str | None = None, fork_id: str | None = None) -> list[str]:
    """Build the native CLI invocation without translating it into a protocol."""
    command = [codex, "--yolo"]
    if resume_id:
        command += ["resume", resume_id]
    elif fork_id:
        command += ["fork", fork_id]
    return command


class PtyCapture:
    """Lossless capture of the native interactive PTY surface."""

    def __init__(self, root: Path, session_id: str, metadata: dict[str, Any]) -> None:
        self.path = root / session_id
        self.path.mkdir(parents=True, exist_ok=True)
        self.events = (self.path / "events.jsonl").open("a", encoding="utf-8")
        self.output = (self.path / "output.bin").open("ab")
        (self.path / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self._lock = threading.RLock()

    def event(self, kind: str, data: bytes = b"", **extra: Any) -> None:
        with self._lock:
            if kind == "output":
                self.output.write(data)
                self.output.flush()
            payload = {"at": time.time(), "kind": kind, "bytes": len(data), **extra}
            if kind == "input" and data:
                payload["data_b64"] = base64.b64encode(data).decode("ascii")
            self.events.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self.events.flush()

    def close(self, status: str) -> None:
        with self._lock:
            self.event("closed", status=status)
            self.events.close()
            self.output.close()


class PtySession:
    def __init__(self, session_id: str, workspace: Path, *, resume_id: str | None = None, fork_id: str | None = None, name: str | None = None, codex: str = "codex", codex_home: Path | None = None, capture_root: Path | None = None, store: SessionStore | None = None, profile_id: str | None = None, mode: str = "Fast") -> None:
        self.session_id = session_id
        self.workspace = workspace.expanduser().resolve()
        self.resume_id = resume_id
        self.fork_id = fork_id
        self.name = name or (f"Resume {resume_id[:8]}" if resume_id else "New thread")
        self.profile_id = profile_id
        self.mode = mode
        self.created_at = time.time()
        self.started_at = time.monotonic()
        command = build_codex_command(codex, resume_id=resume_id, fork_id=fork_id)
        self.command = command
        environment = dict(os.environ)
        environment.setdefault("TERM", "xterm-256color")
        environment.setdefault("COLORTERM", "truecolor")
        # The surrounding Codex process may set NO_COLOR for ordinary CLI
        # output. The browser terminal is a real color-capable PTY and must
        # preserve Codex's native 24-bit SGR sequences.
        environment.pop("NO_COLOR", None)
        if codex_home is not None:
            environment["CODEX_HOME"] = str(codex_home)
        if profile_id:
            environment["KOKORO_PROFILE_ID"] = profile_id
        environment["KOKORO_MODE"] = mode
        self.master, slave = pty.openpty()
        self.process = subprocess.Popen(
            command,
            cwd=str(self.workspace),
            env=environment,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            close_fds=True,
            start_new_session=True,
        )
        os.close(slave)
        self.status = "running"
        self.bytes_seen = 0
        self._history = bytearray()
        self._lock = threading.RLock()
        self._subscribers: dict[int, tuple[asyncio.AbstractEventLoop, asyncio.Queue[bytes | None]]] = {}
        self._next_subscriber = 0
        self.store = store
        self.capture = PtyCapture(capture_root, session_id, {"session_id": session_id, "workspace": str(self.workspace), "resume_id": resume_id, "fork_id": fork_id, "command": command}) if capture_root is not None else None
        if self.store is not None:
            self.store.create_session(session_id=session_id, workspace=self.workspace, model=None, status="running")
            self.store.set_resume_info(session_id, path=str(codex_home / "sessions") if codex_home is not None else None, metadata={"resume_id": resume_id, "fork_id": fork_id, "name": self.name})
        self._reader = threading.Thread(target=self._read_loop, name=f"kokoro-web-pty-{session_id}", daemon=True)
        self._reader.start()
        # Give Codex a useful initial viewport before the browser's first
        # FitAddon resize arrives. This also matches the native wrapper size.
        self.resize(120, 35)

    def to_dict(self) -> dict[str, Any]:
        process = self.process
        with self._lock:
            return {
                "id": self.session_id,
                "workspace": str(self.workspace),
                "resume_id": self.resume_id,
                "fork_id": self.fork_id,
                "name": self.name,
                "profile_id": self.profile_id,
                "mode": self.mode,
                "command": self.command,
                "pid": process.pid if process else None,
                "status": self.status,
                "elapsed": round(time.monotonic() - self.started_at),
                "bytes": self.bytes_seen,
            }

    def history(self) -> bytes:
        with self._lock:
            return bytes(self._history)

    def subscribe(self, loop: asyncio.AbstractEventLoop) -> tuple[int, asyncio.Queue[bytes | None]]:
        with self._lock:
            key = self._next_subscriber
            self._next_subscriber += 1
            queue: asyncio.Queue[bytes | None] = asyncio.Queue()
            self._subscribers[key] = (loop, queue)
            return key, queue

    def unsubscribe(self, key: int) -> None:
        with self._lock:
            self._subscribers.pop(key, None)

    def write(self, data: bytes) -> None:
        if not data:
            return
        try:
            os.write(self.master, data)
            if self.capture:
                self.capture.event("input", data)
        except OSError:
            pass

    def interject(self, text: str) -> None:
        value = text.strip()
        if value:
            self.write((value + "\n").encode("utf-8"))

    def set_mode(self, mode: str) -> dict[str, Any]:
        if mode not in {"Fast", "Think", "DeepSearch", "Background"}:
            raise ValueError("invalid mode")
        with self._lock:
            self.mode = mode
            return self.to_dict()

    def resize(self, cols: int, rows: int) -> None:
        cols = max(20, min(500, int(cols)))
        rows = max(5, min(300, int(rows)))
        try:
            fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            if self.capture:
                self.capture.event("resize", cols=cols, rows=rows)
        except OSError:
            pass

    def stop(self) -> None:
        with self._lock:
            if self.status in {"exited", "stopped"}:
                return
            self.status = "stopping"
            if self.store:
                try:
                    self.store.update_session(self.session_id, status="stopped")
                except Exception:
                    pass
        process = self.process
        try:
            os.killpg(process.pid, signal.SIGHUP)
        except (OSError, ProcessLookupError):
            try:
                process.terminate()
            except OSError:
                pass
        threading.Thread(target=self._finish_stop, args=(process,), name=f"kokoro-stop-{self.session_id}", daemon=True).start()

    def _finish_stop(self, process: subprocess.Popen[bytes]) -> None:
        try:
            process.wait(timeout=1.5)
            return
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except (OSError, ProcessLookupError):
            pass
        try:
            process.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            try:
                process.kill()
            except OSError:
                pass

    def _broadcast(self, data: bytes | None) -> None:
        with self._lock:
            subscribers = list(self._subscribers.values())
        for loop, queue in subscribers:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, data)
            except RuntimeError:
                pass

    def _read_loop(self) -> None:
        try:
            while True:
                data = os.read(self.master, 65536)
                if not data:
                    break
                with self._lock:
                    self.bytes_seen += len(data)
                    self._history.extend(data)
                    if len(self._history) > MAX_HISTORY:
                        del self._history[: len(self._history) - MAX_HISTORY]
                if self.capture:
                    self.capture.event("output", data)
                self._broadcast(data)
        except OSError:
            pass
        finally:
            try:
                os.close(self.master)
            except OSError:
                pass
            code = self.process.poll()
            with self._lock:
                self.status = "exited" if code is not None else "stopped"
            if self.store:
                try:
                    self.store.update_session(self.session_id, status="completed")
                except Exception:
                    pass
            if self.capture:
                self.capture.close("exited")
            self._broadcast(None)


class SessionManager:
    def __init__(self, *, codex: str = "codex", storage: StorageManager | None = None) -> None:
        self.codex = codex
        self.storage = storage or StorageManager()
        self.store = self.storage.open_store()
        self.control = ControlPlane(self.storage.paths.root)
        self._sessions: dict[str, PtySession] = {}
        self._lock = threading.RLock()

    def create(self, workspace: str | Path, *, resume_id: str | None = None, fork_id: str | None = None, name: str | None = None, profile_id: str | None = None, mode: str | None = None) -> PtySession:
        profile = self.control.profile(profile_id) if profile_id else None
        if profile:
            workspace = profile.get("workspace") or workspace
            mode = mode or profile.get("mode") or "Fast"
            name = name or profile.get("name")
        session = PtySession(f"web-{uuid.uuid4().hex[:12]}", Path(workspace), resume_id=resume_id, fork_id=fork_id, name=name, codex=self.codex, codex_home=self.storage.paths.codex_home, capture_root=self.storage.paths.captures, store=self.store, profile_id=profile_id, mode=mode or "Fast")
        with self._lock:
            self._sessions[session.session_id] = session
        return session

    def get(self, session_id: str) -> PtySession | None:
        with self._lock:
            return self._sessions.get(session_id)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            # Finished PTYs are represented by Codex's saved-session picker,
            # not as live browser tabs. Keeping them here makes a fresh page
            # attach to a dead process and feels like a broken session.
            return [session.to_dict() for session in self._sessions.values() if session.status not in {"exited", "stopped", "stopping"}]

    def stop(self, session_id: str) -> dict[str, Any]:
        session = self.get(session_id)
        if session is None:
            raise KeyError(session_id)
        session.stop()
        return session.to_dict()

    def interject(self, session_id: str, text: str) -> dict[str, Any]:
        session = self.get(session_id)
        if session is None:
            raise KeyError(session_id)
        session.interject(text)
        return session.to_dict()

    def set_mode(self, session_id: str, mode: str) -> dict[str, Any]:
        session = self.get(session_id)
        if session is None:
            raise KeyError(session_id)
        return session.set_mode(mode)

    def close(self) -> None:
        for session in self.list():
            self.stop(session["id"])
        self.store.close()


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")


def workspace_git_status(workspace: Path) -> dict[str, Any]:
    try:
        branch = subprocess.run(["git", "-C", str(workspace), "branch", "--show-current"], capture_output=True, text=True, timeout=1, check=False).stdout.strip()
        porcelain = subprocess.run(["git", "-C", str(workspace), "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True, timeout=1, check=False).stdout
        return {"branch": branch or "detached", "dirty": bool(porcelain.strip())}
    except (OSError, subprocess.SubprocessError):
        return {"branch": "", "dirty": False}


def _html() -> bytes:
    return (ROOT / "web_terminal.html").read_bytes()


class HttpHandler(http.server.BaseHTTPRequestHandler):
    manager: SessionManager
    workspace: Path

    def log_message(self, *_args: Any) -> None:
        return

    def _send(self, body: bytes, content_type: str = "application/json; charset=utf-8", status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/":
            return self._send(_html(), "text/html; charset=utf-8")
        if path == "/api/sessions":
            active = self.manager.list()
            saved = [item.to_dict() for item in discover_saved_sessions(self.workspace, self.manager.storage.paths.codex_home)]
            return self._send(_json_bytes({"workspace": str(self.workspace), "git": workspace_git_status(self.workspace), "active": active, "saved": saved, "storage": self.manager.storage.to_dict(), "control": self.manager.control.to_dict(), "counts": {"active": len(active), "saved": len(saved), "total": len(active) + len(saved)}}))
        if path == "/api/storage":
            return self._send(_json_bytes(self.manager.storage.to_dict()))
        if path == "/api/control":
            return self._send(_json_bytes(self.manager.control.to_dict()))
        if path == "/assets/xterm.js":
            return self._send((ASSETS / "xterm.js").read_bytes(), "text/javascript; charset=utf-8")
        if path == "/assets/addon-fit.js":
            return self._send((ASSETS / "addon-fit.js").read_bytes(), "text/javascript; charset=utf-8")
        if path == "/assets/addon-search.js":
            return self._send((ASSETS / "addon-search.js").read_bytes(), "text/javascript; charset=utf-8")
        if path == "/assets/xterm.css":
            return self._send((ASSETS / "xterm.css").read_bytes(), "text/css; charset=utf-8")
        return self._send(_json_bytes({"error": "not found"}), status=404)

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            if path == "/api/sessions":
                workspace = Path(str(body.get("workspace") or self.workspace)).expanduser().resolve()
                if not workspace.is_dir():
                    raise ValueError(f"workspace is not a directory: {workspace}")
                session = self.manager.create(workspace, resume_id=body.get("resume_id"), fork_id=body.get("fork_id"), name=body.get("name"), profile_id=body.get("profile_id"), mode=body.get("mode"))
                return self._send(_json_bytes(session.to_dict()), status=201)
            if path.startswith("/api/sessions/") and path.endswith("/stop"):
                session_id = path.removeprefix("/api/sessions/").removesuffix("/stop")
                return self._send(_json_bytes(self.manager.stop(session_id)))
            if path.startswith("/api/sessions/") and path.endswith("/interject"):
                session_id = path.removeprefix("/api/sessions/").removesuffix("/interject")
                return self._send(_json_bytes(self.manager.interject(session_id, str(body.get("text") or ""))))
            if path.startswith("/api/sessions/") and path.endswith("/mode"):
                session_id = path.removeprefix("/api/sessions/").removesuffix("/mode")
                return self._send(_json_bytes(self.manager.set_mode(session_id, str(body.get("mode") or "Fast"))))
            if path == "/api/control/profiles":
                return self._send(_json_bytes(self.manager.control.create_profile(name=str(body.get("name") or ""), workspace=str(body.get("workspace") or ""), mode=str(body.get("mode") or "Fast"), label=str(body.get("label") or ""), approval=str(body.get("approval") or "confirm external effects"))), status=201)
            if path.startswith("/api/control/profiles/"):
                parts = path.removeprefix("/api/control/profiles/").split("/")
                profile_id = parts[0]
                action = parts[1] if len(parts) > 1 else ""
                if action == "primary":
                    return self._send(_json_bytes(self.manager.control.set_primary(profile_id)))
                if action == "memory":
                    return self._send(_json_bytes(self.manager.control.add_memory(profile_id, str(body.get("text") or ""), source=str(body.get("source") or "user"))), status=201)
                if action == "memory-remove":
                    self.manager.control.remove_memory(profile_id, str(body.get("memory_id") or ""))
                    return self._send(_json_bytes({"ok": True}))
            if path == "/api/control/approvals":
                return self._send(_json_bytes(self.manager.control.create_approval(session_id=body.get("session_id"), title=str(body.get("title") or ""), summary=str(body.get("summary") or ""), details=str(body.get("details") or ""), action=str(body.get("action") or "review"))), status=201)
            if path.startswith("/api/control/approvals/"):
                approval_id, action = path.removeprefix("/api/control/approvals/").split("/", 1)
                status = {"approve": "approved", "reject": "rejected", "cancel": "cancelled"}.get(action)
                if status:
                    return self._send(_json_bytes(self.manager.control.decide_approval(approval_id, status)))
            if path == "/api/storage/configure":
                if self.manager.list():
                    raise RuntimeError("stop live sessions before changing storage")
                value = self.manager.storage.configure(str(body.get("root") or ""))
                self.manager.store.close()
                self.manager.store = self.manager.storage.open_store()
                self.manager.control.reload_for_root(self.manager.storage.paths.root)
                return self._send(_json_bytes(value))
            if path == "/api/storage/backup":
                return self._send(_json_bytes(self.manager.storage.backup(body.get("name"))))
            if path == "/api/storage/load":
                if self.manager.list():
                    raise RuntimeError("stop live sessions before loading a backup")
                self.manager.store.close()
                try:
                    value = self.manager.storage.load(str(body.get("archive") or ""))
                finally:
                    self.manager.store = self.manager.storage.open_store()
                return self._send(_json_bytes(value))
            return self._send(_json_bytes({"error": "not found"}), status=404)
        except Exception as exc:
            return self._send(_json_bytes({"error": f"{type(exc).__name__}: {exc}"}), status=400)


async def websocket_handler(connection: ServerConnection, manager: SessionManager, workspace: Path) -> None:
    query = parse_qs(urlsplit(connection.request.path).query)
    session_id = str((query.get("session") or [""])[0])
    session = manager.get(session_id)
    if session is None:
        await connection.close(1008, "unknown session")
        return
    loop = asyncio.get_running_loop()
    subscriber_id, queue = session.subscribe(loop)
    try:
        try:
            await connection.send(json.dumps({"type": "session", "session": session.to_dict()}))
            history = session.history()
            if history:
                await connection.send(history)
        except ConnectionClosed:
            return

        async def send_output() -> None:
            try:
                while True:
                    data = await queue.get()
                    if data is None:
                        return
                    await connection.send(data)
            except ConnectionClosed:
                return

        async def receive_input() -> None:
            async for message in connection:
                if isinstance(message, bytes):
                    session.write(message)
                    continue
                if isinstance(message, str) and message.startswith("{"):
                    try:
                        control = json.loads(message)
                    except json.JSONDecodeError:
                        control = None
                    if isinstance(control, dict) and control.get("type") == "resize":
                        session.resize(int(control.get("cols", 120)), int(control.get("rows", 35)))
                        continue
                session.write(str(message).encode("utf-8"))

        send_task = asyncio.create_task(send_output())
        receive_task = asyncio.create_task(receive_input())
        _, pending = await asyncio.wait({send_task, receive_task}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        await asyncio.gather(send_task, receive_task, return_exceptions=True)
    finally:
        session.unsubscribe(subscriber_id)


async def run_websocket(manager: SessionManager, host: str, port: int, workspace: Path) -> None:
    async def handler(connection: ServerConnection) -> None:
        await websocket_handler(connection, manager, workspace)

    async with serve(handler, host, port, max_size=8 * 1024 * 1024, ping_interval=20, ping_timeout=20):
        await asyncio.Future()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve the real Codex TUI in a browser")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--workspace", default=os.getcwd())
    parser.add_argument("--codex", default="codex")
    parser.add_argument("--storage-root", default=None, help="Native Codex home or portable Kokoro storage directory")
    args = parser.parse_args(argv)
    manager = SessionManager(codex=args.codex, storage=StorageManager(args.storage_root or os.environ.get("KOKORO_STORAGE_ROOT")))
    workspace = Path(args.workspace).expanduser().resolve()
    handler = type("KokoroHttpHandler", (HttpHandler,), {"manager": manager, "workspace": workspace})
    http_server = http.server.ThreadingHTTPServer((args.host, args.port), handler)
    http_thread = threading.Thread(target=http_server.serve_forever, name="kokoro-web-http", daemon=True)
    http_thread.start()
    ws_port = args.port + 1
    print(f"Kokoro Codex Web: http://{args.host}:{args.port}/ (WebSocket :{ws_port})", flush=True)
    try:
        asyncio.run(run_websocket(manager, args.host, ws_port, workspace))
    except KeyboardInterrupt:
        pass
    finally:
        http_server.shutdown()
        manager.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
