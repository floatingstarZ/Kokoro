"""Small JSON-RPC client for the Codex app-server protocol.

The client owns transport and protocol framing only.  Session identity and
durable lifecycle state remain in :mod:`session_store`, so the app-server can
be disconnected and replaced without changing Kokoro's logical session IDs.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .session_store import SessionRecord, SessionStore


class AppServerError(RuntimeError):
    pass


class AppServerDisconnected(AppServerError):
    pass


class AppServerTimeout(AppServerError):
    pass


class ActiveTurnError(AppServerError):
    pass


class AppServerRpcError(AppServerError):
    def __init__(self, method: str, code: int | None, message: str, data: Any = None) -> None:
        self.method, self.code, self.message, self.data = method, code, message, data
        detail = f"{method} failed"
        if code is not None:
            detail += f" ({code})"
        super().__init__(f"{detail}: {message}")


@dataclass(frozen=True, slots=True)
class AppServerConfig:
    command: tuple[str, ...] = ("codex", "app-server", "--stdio")
    cwd: str | Path | None = None
    timeout_sec: float = 60.0
    client_name: str = "kokoro"
    client_title: str = "Kokoro Session Control"
    client_version: str = "0.1.0"
    experimental_api: bool = True


class AppServerClient:
    """Synchronous request API over a line-delimited app-server process."""

    def __init__(
        self,
        config: AppServerConfig | None = None,
        *,
        store: SessionStore | None = None,
        env: Mapping[str, str] | None = None,
        notification_sink: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.config = config or AppServerConfig()
        self.store = store
        self.env = dict(env) if env is not None else None
        self.notification_sink = notification_sink
        self._process: subprocess.Popen[bytes] | None = None
        self._reader: threading.Thread | None = None
        self._stop = threading.Event()
        self._write_lock = threading.Lock()
        self._state_lock = threading.RLock()
        self._next_request_id = 0
        self._pending: dict[str, queue.Queue[dict[str, Any] | BaseException]] = {}
        self._session_ids: dict[str, str] = {}
        self._last_disconnect: str | None = None

    @property
    def connected(self) -> bool:
        process = self._process
        return process is not None and process.poll() is None and not self._stop.is_set()

    @property
    def process(self) -> subprocess.Popen[bytes] | None:
        return self._process

    def connect(self) -> dict[str, Any]:
        if self.connected:
            return {"connected": True}
        command = list(self.config.command)
        environment = dict(os.environ)
        if self.env is not None:
            environment.update(self.env)
        self._stop.clear()
        self._process = subprocess.Popen(command, cwd=str(self.config.cwd) if self.config.cwd else None, env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self._reader = threading.Thread(target=self._read_loop, name="kokoro-app-server-reader", daemon=True)
        self._reader.start()
        result = self.request("initialize", {"clientInfo": {"name": self.config.client_name, "title": self.config.client_title, "version": self.config.client_version}, "capabilities": {"experimentalApi": self.config.experimental_api}})
        self.notify("initialized", {})
        return result

    def disconnect(self, *, mark_disconnected: bool = True) -> None:
        with self._state_lock:
            self._stop.set()
            process = self._process
            self._process = None
            pending = list(self._pending.values())
            self._pending.clear()
        error = AppServerDisconnected("app-server disconnected")
        for waiter in pending:
            waiter.put(error)
        if process is not None:
            if process.stdin is not None:
                try:
                    process.stdin.close()
                except OSError:
                    pass
            try:
                process.terminate()
                process.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    process.kill()
                except OSError:
                    pass
            if process.stdout is not None:
                try:
                    process.stdout.close()
                except OSError:
                    pass
            if self._reader is not None and self._reader is not threading.current_thread():
                self._reader.join(timeout=1)
        if mark_disconnected and self.store is not None:
            for session in self.store.list_sessions():
                if session.status in {"created", "starting", "idle", "running", "paused"}:
                    self.store.update_session(session.session_id, status="disconnected")

    def __enter__(self) -> "AppServerClient":
        self.connect()
        return self

    def __exit__(self, *_args: Any) -> None:
        self.disconnect()

    def _read_loop(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return
        try:
            for raw in iter(process.stdout.readline, b""):
                if self._stop.is_set():
                    break
                if not raw.strip():
                    continue
                try:
                    message = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if not isinstance(message, dict):
                    continue
                request_id = message.get("id")
                if request_id is not None and ("result" in message or "error" in message):
                    with self._state_lock:
                        waiter = self._pending.get(str(request_id))
                    if waiter is not None:
                        waiter.put(message)
                    continue
                method = message.get("method")
                if method:
                    self._handle_server_message(message)
        finally:
            if not self._stop.is_set():
                self._fail_pending(AppServerDisconnected("app-server process exited"))
                self._stop.set()
                self._last_disconnect = "reader_eof"
                if self.store is not None:
                    for session in self.store.list_sessions():
                        if session.status in {"created", "starting", "idle", "running", "paused"}:
                            try:
                                self.store.update_session(session.session_id, status="disconnected")
                            except Exception:
                                pass

    def _fail_pending(self, error: BaseException) -> None:
        with self._state_lock:
            pending = list(self._pending.values())
            self._pending.clear()
        for waiter in pending:
            waiter.put(error)

    def _handle_server_message(self, message: dict[str, Any]) -> None:
        request_id = message.get("id")
        method = str(message.get("method"))
        if request_id is not None:
            # Approval and elicitation requests are deliberately not guessed.
            # Replying with method-not-found leaves the turn's native error in
            # Codex instead of silently granting an unsafe capability.
            self._send_raw({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": "Kokoro has no handler for server request"}})
            return
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        self._record_notification(method, params)
        if self.notification_sink is not None:
            self.notification_sink(message)

    def _record_notification(self, method: str, params: dict[str, Any]) -> None:
        if self.store is None:
            return
        session_id = self._session_for_params(params)
        if session_id is None:
            return
        try:
            self.store.append_event(session_id, method, params)
        except Exception:
            # Event indexing must not terminate the transport reader. The raw
            # notification remains available through notification_sink.
            return

    def _session_for_params(self, params: dict[str, Any]) -> str | None:
        native = params.get("threadId")
        if not native and isinstance(params.get("thread"), dict):
            native = params["thread"].get("id")
        if native and self.store is not None:
            record = self.store.get_by_native_thread(str(native))
            if record is not None:
                return record.session_id
        if native:
            return self._session_ids.get(str(native))
        return None

    def _send_raw(self, message: dict[str, Any]) -> None:
        process = self._process
        if process is None or process.stdin is None or process.poll() is not None:
            raise AppServerDisconnected("app-server is not running")
        data = (json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        with self._write_lock:
            process.stdin.write(data)
            process.stdin.flush()

    def notify(self, method: str, params: Any = None) -> None:
        self._send_raw({"jsonrpc": "2.0", "method": method, "params": params if params is not None else {}})

    def request(self, method: str, params: Any = None, *, timeout_sec: float | None = None) -> dict[str, Any]:
        if not self.connected:
            raise AppServerDisconnected("connect() must be called before request()")
        with self._state_lock:
            self._next_request_id += 1
            request_id = str(self._next_request_id)
            waiter: queue.Queue[dict[str, Any] | BaseException] = queue.Queue(maxsize=1)
            self._pending[request_id] = waiter
        try:
            self._send_raw({"jsonrpc": "2.0", "id": int(request_id), "method": method, "params": params if params is not None else {}})
            try:
                message = waiter.get(timeout=self.config.timeout_sec if timeout_sec is None else timeout_sec)
            except queue.Empty as exc:
                raise AppServerTimeout(f"timeout waiting for {method}") from exc
            if isinstance(message, BaseException):
                raise message
            if "error" in message:
                error = message["error"] if isinstance(message["error"], dict) else {"message": str(message["error"])}
                raise AppServerRpcError(method, error.get("code"), str(error.get("message", "unknown app-server error")), error.get("data"))
            result = message.get("result")
            return result if isinstance(result, dict) else {"value": result}
        finally:
            with self._state_lock:
                self._pending.pop(request_id, None)

    def _ensure_store_session(self, session_id: str) -> SessionRecord:
        if self.store is None:
            raise AppServerError("SessionStore is required for session operations")
        return self.store.require_session(session_id)

    @staticmethod
    def _thread_from_result(result: dict[str, Any]) -> dict[str, Any]:
        thread = result.get("thread")
        if not isinstance(thread, dict) or not thread.get("id"):
            raise AppServerError("app-server response did not contain thread.id")
        return thread

    def start_thread(self, session_id: str, *, ephemeral: bool = False, **options: Any) -> dict[str, Any]:
        record = self._ensure_store_session(session_id)
        if record.native_thread_id:
            return {"thread": {"id": record.native_thread_id}, "session": record.to_dict(), "reused": True}
        self.store.update_session(session_id, status="starting")  # type: ignore[union-attr]
        params = {"cwd": record.workspace, "ephemeral": ephemeral, **{key: value for key, value in options.items() if value is not None}}
        if record.model and "model" not in params:
            params["model"] = record.model
        result = self.request("thread/start", params)
        thread = self._thread_from_result(result)
        native_id = str(thread["id"])
        self._session_ids[native_id] = session_id
        self.store.update_session(session_id, native_thread_id=native_id, model=thread.get("model") or record.model, status="idle", control_fence=None, resume_path=thread.get("path"), resume_metadata_json={"session_id": thread.get("sessionId"), "history_mode": thread.get("historyMode")})  # type: ignore[union-attr]
        self.store.append_event(session_id, "thread/started", {"thread": thread})  # type: ignore[union-attr]
        return {**result, "session": self.store.require_session(session_id).to_dict()}  # type: ignore[union-attr]

    def resume_thread(self, session_id: str, **options: Any) -> dict[str, Any]:
        record = self._ensure_store_session(session_id)
        if not record.native_thread_id:
            return self.start_thread(session_id, **options)
        self.store.update_session(session_id, status="starting")  # type: ignore[union-attr]
        params = {"threadId": record.native_thread_id, **{key: value for key, value in options.items() if value is not None}}
        if "path" not in params and record.resume_path and Path(record.resume_path).exists():
            params["path"] = record.resume_path
        result = self.request("thread/resume", params)
        thread = self._thread_from_result(result)
        native_id = str(thread["id"])
        self._session_ids[native_id] = session_id
        self.store.update_session(session_id, status="idle", control_fence=None, resume_path=thread.get("path"), resume_metadata_json={"session_id": thread.get("sessionId"), "history_mode": thread.get("historyMode")})  # type: ignore[union-attr]
        self.store.append_event(session_id, "thread/resumed", {"thread": thread})  # type: ignore[union-attr]
        return {**result, "session": self.store.require_session(session_id).to_dict()}  # type: ignore[union-attr]

    def read_thread(self, session_id: str, *, include_turns: bool = False) -> dict[str, Any]:
        record = self._ensure_store_session(session_id)
        if not record.native_thread_id:
            raise AppServerError("session has no native thread")
        return self.request("thread/read", {"threadId": record.native_thread_id, "includeTurns": include_turns})

    def fork_thread(self, session_id: str, *, new_session_id: str | None = None, **options: Any) -> dict[str, Any]:
        record = self._ensure_store_session(session_id)
        if not record.native_thread_id:
            raise AppServerError("session has no native thread")
        result = self.request("thread/fork", {"threadId": record.native_thread_id, **{key: value for key, value in options.items() if value is not None}})
        thread = self._thread_from_result(result)
        child_id = new_session_id or str(thread["id"])
        if self.store.get_session(child_id) is None:  # type: ignore[union-attr]
            self.store.create_session(session_id=child_id, workspace=record.workspace, model=thread.get("model") or record.model, native_thread_id=str(thread["id"]), status="idle", app_server_endpoint=record.app_server_endpoint, capture_id=record.capture_id)  # type: ignore[union-attr]
        self._session_ids[str(thread["id"])] = child_id
        self.store.append_event(child_id, "thread/forked", {"thread": thread})  # type: ignore[union-attr]
        return {**result, "session_id": child_id, "session": self.store.require_session(child_id).to_dict()}  # type: ignore[union-attr]

    def start_turn(self, session_id: str, text_or_input: str | list[dict[str, Any]], *, timeout_sec: float | None = None, **options: Any) -> dict[str, Any]:
        record = self._ensure_store_session(session_id)
        if not record.native_thread_id:
            raise AppServerError("session has no native thread")
        if record.current_turn_id:
            raise ActiveTurnError(f"session already has active turn {record.current_turn_id}")
        user_input = [{"type": "text", "text": text_or_input}] if isinstance(text_or_input, str) else text_or_input
        params = {"threadId": record.native_thread_id, "input": user_input, **{key: value for key, value in options.items() if value is not None}}
        metadata_patch = dict(params.get("responsesapiClientMetadataPatch") or {})
        metadata_patch["kokoro_session_id"] = session_id
        params["responsesapiClientMetadataPatch"] = metadata_patch
        try:
            result = self.request("turn/start", params, timeout_sec=timeout_sec)
        except AppServerTimeout:
            self.store.update_session(session_id, status="unknown", error="turn/start response timed out")  # type: ignore[union-attr]
            raise
        turn = result.get("turn") if isinstance(result.get("turn"), dict) else {}
        turn_id = turn.get("id")
        if not turn_id:
            raise AppServerError("app-server response did not contain turn.id")
        self.store.update_session(session_id, status="running", current_turn_id=str(turn_id), error=None)  # type: ignore[union-attr]
        self.store.append_event(session_id, "turn/started", {"threadId": record.native_thread_id, "turn": turn})  # type: ignore[union-attr]
        return {**result, "session": self.store.require_session(session_id).to_dict()}  # type: ignore[union-attr]

    def wait_for_turn(self, session_id: str, turn_id: str, *, timeout_sec: float = 900.0, poll_sec: float = 0.05) -> SessionRecord:
        deadline = time.monotonic() + timeout_sec
        while time.monotonic() < deadline:
            record = self._ensure_store_session(session_id)
            if record.status in {"idle", "error", "unknown", "stopped"} and record.current_turn_id in {None, turn_id}:
                return record
            time.sleep(poll_sec)
        raise AppServerTimeout(f"timeout waiting for turn {turn_id}")


__all__ = [
    "ActiveTurnError",
    "AppServerClient",
    "AppServerConfig",
    "AppServerDisconnected",
    "AppServerError",
    "AppServerRpcError",
    "AppServerTimeout",
]
