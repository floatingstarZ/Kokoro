"""Local HTML control surface for sessions and Supervisor Goals."""

from __future__ import annotations

import argparse
import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .session_store import SessionStore
from .sessions import SessionController
from .supervisor import SupervisorHost


INDEX_HTML = Path(__file__).with_name("control_ui.html").read_text(encoding="utf-8")

def _json_body(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("Content-Length") or 0)
    if length <= 0:
        return {}
    value = json.loads(handler.rfile.read(length).decode("utf-8"))
    return value if isinstance(value, dict) else {}


def make_control_handler(store: SessionStore, controller: SessionController) -> type[BaseHTTPRequestHandler]:
    host = SupervisorHost(store, controller)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: Any) -> None:
            return

        def send_json(self, value: Any, status: int = 200) -> None:
            body = json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            try:
                if path == "/":
                    body = INDEX_HTML.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == "/api/sessions":
                    self.send_json(controller.list())
                elif path.startswith("/api/sessions/"):
                    parts = path.removeprefix("/api/sessions/").split("/")
                    session_id = parts[0]
                    if len(parts) > 1 and parts[1] == "thread":
                        record = store.require_session(session_id)
                        try:
                            value = controller.read(session_id, include_turns=True)
                        except Exception as exc:
                            # A newly-created persistent thread may not have a
                            # rollout file until its first turn. Keep the
                            # native session visible in the UI meanwhile.
                            value = {"thread": {"id": record.native_thread_id, "model": record.model, "cwd": record.workspace, "status": {"type": record.status}, "turns": []}, "read_error": f"{type(exc).__name__}: {exc}"}
                        self.send_json({"session": record.to_dict(), **value})
                    else:
                        record = store.require_session(session_id)
                        self.send_json({"session": record.to_dict(), "events": store.list_events(session_id)})
                elif path == "/api/goals":
                    self.send_json([goal.to_dict() for goal in store.list_goals()])
                elif path.startswith("/api/goals/"):
                    self.send_json(host.status(path.removeprefix("/api/goals/")))
                else:
                    self.send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self.send_json({"error": f"{type(exc).__name__}: {exc}"}, HTTPStatus.NOT_FOUND if isinstance(exc, KeyError) else HTTPStatus.BAD_REQUEST)

        def do_POST(self) -> None:
            path = urlsplit(self.path).path
            body = _json_body(self)
            try:
                if path == "/api/sessions/create":
                    workspace = str(body.get("workspace") or "").strip()
                    if not workspace:
                        raise ValueError("workspace is required")
                    value = controller.create(workspace=workspace, model=body.get("model"), request_id=body.get("request_id"))
                elif path.startswith("/api/sessions/"):
                    parts = path.removeprefix("/api/sessions/").split("/")
                    session_id, action = parts[0], parts[1] if len(parts) > 1 else ""
                    if action == "send":
                        value = controller.send(session_id, str(body.get("text") or ""), request_id=body.get("request_id"), wait=bool(body.get("wait", False)))
                    elif action == "resume":
                        value = controller.resume(session_id, request_id=body.get("request_id"))
                    elif action == "pause":
                        value = controller.pause(session_id, request_id=body.get("request_id"))
                    elif action == "stop":
                        value = controller.stop(session_id, request_id=body.get("request_id"))
                    elif action == "bind-capture":
                        value = controller.bind_capture(session_id, str(body["capture_id"]), request_id=body.get("request_id"))
                    else:
                        raise ValueError(f"unknown session action: {action}")
                elif path == "/api/goals/create":
                    value = host.create_goal(str(body["supervisor_session_id"]), str(body["objective"]), str(body["done_when"]), request_id=body.get("request_id"), interval_seconds=int(body.get("interval_seconds", 1200)))
                elif path.startswith("/api/goals/"):
                    parts = path.removeprefix("/api/goals/").split("/")
                    goal_id, action = parts[0], parts[1] if len(parts) > 1 else ""
                    if action == "dispatch":
                        value = host.dispatch_job(goal_id, str(body["worker_session_id"]), body.get("objective"), request_id=body.get("request_id"))
                    elif action == "complete":
                        value = host.complete_goal(goal_id, request_id=body.get("request_id"))
                    elif action == "pause":
                        value = host.pause_goal(goal_id, request_id=body.get("request_id"))
                    elif action == "stop":
                        value = host.stop_goal(goal_id, request_id=body.get("request_id"))
                    else:
                        raise ValueError(f"unknown goal action: {action}")
                elif path.startswith("/api/jobs/") and path.endswith("/deliver"):
                    job_id = path.removeprefix("/api/jobs/").removesuffix("/deliver")
                    value = host.deliver_job(job_id, wait=bool(body.get("wait", False)), request_id=body.get("request_id"))
                else:
                    self.send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                    return
                self.send_json(value)
            except Exception as exc:
                self.send_json({"error": f"{type(exc).__name__}: {exc}"}, HTTPStatus.BAD_REQUEST)

    return Handler


def serve_control(store: SessionStore, controller: SessionController, *, host: str = "127.0.0.1", port: int = 8770) -> None:
    server = ThreadingHTTPServer((host, port), make_control_handler(store, controller))
    print(f"Kokoro control UI: http://{host}:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve the Kokoro HTML control UI")
    parser.add_argument("--store", required=True)
    parser.add_argument("--app-server-command", default="codex app-server --stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8770)
    args = parser.parse_args(argv)
    from .app_server import AppServerClient, AppServerConfig
    import shlex

    store = SessionStore(args.store)
    client = AppServerClient(AppServerConfig(command=tuple(shlex.split(args.app_server_command))), store=store)
    try:
        serve_control(store, SessionController(store, client), host=args.host, port=args.port)
    finally:
        client.disconnect(mark_disconnected=False)
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
