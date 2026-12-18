"""Session control facade combining durable state with app-server compute."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .app_server import AppServerClient, AppServerDisconnected, AppServerTimeout
from .session_store import RequestRecord, SessionRecord, SessionStore


class SessionController:
    """Idempotent create/send/resume/pause/stop operations for one host."""

    def __init__(self, store: SessionStore, client: AppServerClient) -> None:
        self.store = store
        self.client = client
        if self.client.store is None:
            self.client.store = store

    def _ensure_connected(self) -> None:
        if not self.client.connected:
            self.client.connect()

    def ensure_connected(self) -> None:
        self._ensure_connected()

    @staticmethod
    def _request_id(request_id: str | None) -> str:
        return request_id or str(uuid.uuid4())

    def _existing_or_begin(self, scope: str, request_id: str, operation: str, payload: Any) -> tuple[bool, RequestRecord]:
        return self.store.begin_request(scope, request_id, operation, payload)

    def create(
        self,
        *,
        workspace: str | Path,
        model: str | None = None,
        session_id: str | None = None,
        request_id: str | None = None,
        capture_id: str | None = None,
        app_server_endpoint: str | None = None,
        **thread_options: Any,
    ) -> dict[str, Any]:
        request_id = self._request_id(request_id)
        payload = {"workspace": str(workspace), "model": model, "session_id": session_id, "capture_id": capture_id, "thread_options": thread_options}
        is_new, prior = self._existing_or_begin("create", request_id, "session.create", payload)
        if not is_new:
            return {"request_id": request_id, "idempotent_replay": True, "request": asdict(prior), "result": prior.result}
        session = self.store.create_session(session_id=session_id, workspace=workspace, model=model, status="starting", capture_id=capture_id, app_server_endpoint=app_server_endpoint)
        try:
            self._ensure_connected()
            result = self.client.start_thread(session.session_id, **thread_options)
            self.store.complete_request("create", request_id, status="completed", result=result)
            return {"request_id": request_id, "idempotent_replay": False, "result": result}
        except AppServerTimeout as exc:
            self.store.update_session(session.session_id, status="unknown", error=str(exc))
            result = {"session": self.store.require_session(session.session_id).to_dict(), "error": str(exc)}
            self.store.complete_request("create", request_id, status="unknown", result=result)
            return {"request_id": request_id, "idempotent_replay": False, "result": result}
        except Exception as exc:
            self.store.update_session(session.session_id, status="error", error=f"{type(exc).__name__}: {exc}")
            result = {"session": self.store.require_session(session.session_id).to_dict(), "error": f"{type(exc).__name__}: {exc}"}
            self.store.complete_request("create", request_id, status="failed", result=result)
            raise

    def send(
        self,
        session_id: str,
        text_or_input: str | list[dict[str, Any]],
        *,
        request_id: str | None = None,
        wait: bool = False,
        timeout_sec: float | None = None,
        **turn_options: Any,
    ) -> dict[str, Any]:
        request_id = self._request_id(request_id)
        payload = {"session_id": session_id, "input": text_or_input, "wait": wait, "turn_options": turn_options}
        is_new, prior = self._existing_or_begin(session_id, request_id, "session.send", payload)
        if not is_new:
            return {"request_id": request_id, "idempotent_replay": True, "request": asdict(prior), "result": prior.result}
        record = self.store.require_session(session_id)
        try:
            if record.status == "unknown":
                raise RuntimeError("session has an unknown prior outcome; explicitly resume or read it before sending another turn")
            if record.status in {"paused", "stopped", "completed"}:
                raise RuntimeError(f"session is not accepting turns in status {record.status}")
            self._ensure_connected()
            record = self.store.require_session(session_id)
            if record.status == "disconnected":
                self.client.resume_thread(session_id)
            elif not record.native_thread_id:
                self.client.start_thread(session_id)
            result = self.client.start_turn(session_id, text_or_input, timeout_sec=timeout_sec, **turn_options)
            turn = result.get("turn") if isinstance(result.get("turn"), dict) else {}
            if wait and turn.get("id"):
                completed = self.client.wait_for_turn(session_id, str(turn["id"]), timeout_sec=timeout_sec or 900.0)
                result = {**result, "session": completed.to_dict()}
                request_status = "completed" if completed.status == "idle" else completed.status
            else:
                request_status = "accepted"
            self.store.complete_request(session_id, request_id, status=request_status, result=result)
            return {"request_id": request_id, "idempotent_replay": False, "result": result}
        except AppServerTimeout as exc:
            self.store.update_session(session_id, status="unknown", error=str(exc))
            result = {"session": self.store.require_session(session_id).to_dict(), "error": str(exc)}
            self.store.complete_request(session_id, request_id, status="unknown", result=result)
            return {"request_id": request_id, "idempotent_replay": False, "result": result}
        except Exception as exc:
            self.store.complete_request(session_id, request_id, status="failed", result={"error": f"{type(exc).__name__}: {exc}"})
            raise

    def read(self, session_id: str, *, include_turns: bool = False, resume: bool = False) -> dict[str, Any]:
        self.store.require_session(session_id)
        self._ensure_connected()
        if resume or self.store.require_session(session_id).status == "disconnected":
            return self.client.resume_thread(session_id)
        return self.client.read_thread(session_id, include_turns=include_turns)

    def resume(self, session_id: str, *, request_id: str | None = None, **options: Any) -> dict[str, Any]:
        request_id = self._request_id(request_id)
        is_new, prior = self._existing_or_begin(session_id, request_id, "session.resume", {"session_id": session_id, "options": options})
        if not is_new:
            return {"request_id": request_id, "idempotent_replay": True, "request": asdict(prior), "result": prior.result}
        try:
            self._ensure_connected()
            result = self.client.resume_thread(session_id, **options)
            self.store.complete_request(session_id, request_id, status="completed", result=result)
            return {"request_id": request_id, "idempotent_replay": False, "result": result}
        except AppServerTimeout as exc:
            self.store.update_session(session_id, status="unknown", error=str(exc))
            result = {"session": self.store.require_session(session_id).to_dict(), "error": str(exc)}
            self.store.complete_request(session_id, request_id, status="unknown", result=result)
            return {"request_id": request_id, "idempotent_replay": False, "result": result}
        except Exception as exc:
            self.store.complete_request(session_id, request_id, status="failed", result={"error": f"{type(exc).__name__}: {exc}"})
            raise

    def pause(self, session_id: str, *, request_id: str | None = None) -> dict[str, Any]:
        return self._interrupt(session_id, request_id=request_id, target_status="paused", operation="session.pause")

    def stop(self, session_id: str, *, request_id: str | None = None) -> dict[str, Any]:
        return self._interrupt(session_id, request_id=request_id, target_status="stopped", operation="session.stop")

    def _interrupt(self, session_id: str, *, request_id: str | None, target_status: str, operation: str) -> dict[str, Any]:
        request_id = self._request_id(request_id)
        record = self.store.require_session(session_id)
        # The active turn may legitimately disappear between a first request
        # and an idempotent replay; it is execution state, not request
        # identity.
        payload = {"session_id": session_id, "target_status": target_status}
        is_new, prior = self._existing_or_begin(session_id, request_id, operation, payload)
        if not is_new:
            return {"request_id": request_id, "idempotent_replay": True, "request": asdict(prior), "result": prior.result}
        try:
            self._ensure_connected()
            record = self.store.require_session(session_id)
            if record.current_turn_id and record.native_thread_id:
                self.client.request("turn/interrupt", {"threadId": record.native_thread_id, "turnId": record.current_turn_id})
            updated = self.store.update_session(session_id, status=target_status, control_fence=target_status, current_turn_id=None)
            result = {"session": updated.to_dict()}
            self.store.complete_request(session_id, request_id, status="completed", result=result)
            return {"request_id": request_id, "idempotent_replay": False, "result": result}
        except AppServerTimeout as exc:
            self.store.update_session(session_id, status="unknown", error=str(exc))
            result = {"session": self.store.require_session(session_id).to_dict(), "error": str(exc)}
            self.store.complete_request(session_id, request_id, status="unknown", result=result)
            return {"request_id": request_id, "idempotent_replay": False, "result": result}
        except Exception as exc:
            self.store.complete_request(session_id, request_id, status="failed", result={"error": f"{type(exc).__name__}: {exc}"})
            raise

    def status(self, session_id: str) -> dict[str, Any]:
        return self.store.require_session(session_id).to_dict()

    def list(self, *, status: str | None = None) -> list[dict[str, Any]]:
        return [record.to_dict() for record in self.store.list_sessions(status=status)]

    def bind_capture(self, session_id: str, capture_id: str, *, request_id: str | None = None) -> dict[str, Any]:
        request_id = self._request_id(request_id)
        is_new, prior = self._existing_or_begin(session_id, request_id, "session.bind_capture", {"session_id": session_id, "capture_id": capture_id})
        if not is_new:
            return {"request_id": request_id, "idempotent_replay": True, "request": asdict(prior), "result": prior.result}
        result = {"session": self.store.bind_capture(session_id, capture_id).to_dict()}
        self.store.complete_request(session_id, request_id, status="completed", result=result)
        return {"request_id": request_id, "idempotent_replay": False, "result": result}


__all__ = ["SessionController"]
