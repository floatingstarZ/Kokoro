from __future__ import annotations

import json
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import Mock
from urllib.request import urlopen

from kokoro.infra.app_server import AppServerClient, AppServerConfig, AppServerTimeout
from kokoro.infra.session_store import IdempotencyConflict, SessionStore
from kokoro.infra.sessions import SessionController
from kokoro.infra.supervisor import SupervisorHost
from kokoro.infra.control_ui import make_control_handler


FAKE_SERVER = textwrap.dedent(
    r'''
    import json, sys, time
    thread_id = "native-thread-1"
    turn_number = 0
    def emit(value):
        sys.stdout.write(json.dumps(value, separators=(",", ":")) + "\n")
        sys.stdout.flush()
    def thread():
        return {"id": thread_id, "sessionId": thread_id, "cwd": "/tmp", "model": "fake-model", "path": "/tmp/fake-rollout.jsonl", "historyMode": "paginated"}
    for raw in sys.stdin:
        if not raw.strip():
            continue
        message = json.loads(raw)
        method, request_id = message.get("method"), message.get("id")
        if method == "initialize":
            emit({"jsonrpc":"2.0", "id":request_id, "result":{"userAgent":"fake"}})
        elif method == "initialized":
            pass
        elif method == "thread/start":
            emit({"jsonrpc":"2.0", "id":request_id, "result":{"thread":thread(), "model":"fake-model"}})
            emit({"jsonrpc":"2.0", "method":"thread/started", "params":{"thread":thread()}})
        elif method == "thread/resume":
            emit({"jsonrpc":"2.0", "id":request_id, "result":{"thread":thread(), "model":"fake-model"}})
        elif method == "thread/read":
            emit({"jsonrpc":"2.0", "id":request_id, "result":{"thread":thread()}})
        elif method == "turn/start":
            turn_number += 1
            turn_id = "turn-%d" % turn_number
            turn = {"id":turn_id, "status":"inProgress", "items":[]}
            emit({"jsonrpc":"2.0", "id":request_id, "result":{"turn":turn}})
            emit({"jsonrpc":"2.0", "method":"turn/started", "params":{"threadId":thread_id,"turn":turn}})
            time.sleep(0.02)
            emit({"jsonrpc":"2.0", "method":"turn/completed", "params":{"threadId":thread_id,"turn":{"id":turn_id,"status":"completed","items":[]}}})
        elif method == "turn/interrupt":
            emit({"jsonrpc":"2.0", "id":request_id, "result":{}})
        else:
            emit({"jsonrpc":"2.0", "id":request_id, "error":{"code":-32601,"message":"unsupported"}})
    ''',
)


class SessionTests(unittest.TestCase):
    def test_store_persists_metadata_event_index_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "sessions.sqlite"
            with SessionStore(path) as store:
                session = store.create_session(workspace=temporary, model="m")
                store.update_session(session.session_id, native_thread_id="native-1", status="idle")
                store.append_event(session.session_id, "item/completed", {"threadId": "native-1", "item": {"type": "agentMessage", "text": "secret history"}})
                created, request = store.begin_request(session.session_id, "req-1", "session.send", {"input": "hello"})
                self.assertTrue(created)
                store.complete_request(session.session_id, request.request_id, status="accepted", result={"turn_id": "turn-1"})
                self.assertEqual(store.get_request(session.session_id, "req-1").result, {"turn_id": "turn-1"})
                self.assertNotIn("secret history", json.dumps(store.require_session(session.session_id).last_event))
                with self.assertRaises(IdempotencyConflict):
                    store.begin_request(session.session_id, "req-1", "session.send", {"input": "different"})
            with SessionStore(path) as reopened:
                self.assertEqual(reopened.get_by_native_thread("native-1").model, "m")
                self.assertEqual(len(reopened.list_events(reopened.get_by_native_thread("native-1").session_id)), 1)

    def test_fake_app_server_create_send_idempotency_and_resume(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            script = Path(temporary) / "fake_app_server.py"
            script.write_text(FAKE_SERVER, encoding="utf-8")
            db = Path(temporary) / "sessions.sqlite"
            workspace = Path(temporary) / "workspace"
            workspace.mkdir()
            store = SessionStore(db)
            config = AppServerConfig(command=(sys.executable, str(script)), timeout_sec=5)
            client = AppServerClient(config, store=store)
            controller = SessionController(store, client)
            created = controller.create(workspace=workspace, model="fake-model", request_id="create-1")
            session_id = created["result"]["session"]["session_id"]
            sent = controller.send(session_id, "hello", request_id="send-1", wait=True, timeout_sec=2)
            self.assertEqual(sent["result"]["session"]["status"], "idle")
            replay = controller.send(session_id, "hello", request_id="send-1", wait=True, timeout_sec=2)
            self.assertTrue(replay["idempotent_replay"])
            self.assertEqual(store.require_session(session_id).native_thread_id, "native-thread-1")
            client.disconnect(mark_disconnected=True)
            store.close()

            reopened = SessionStore(db)
            second_client = AppServerClient(config, store=reopened)
            second_controller = SessionController(reopened, second_client)
            resumed = second_controller.resume(session_id, request_id="resume-1")
            self.assertEqual(resumed["result"]["session"]["native_thread_id"], "native-thread-1")
            second_client.disconnect(mark_disconnected=False)
            reopened.close()

    def test_timeout_replays_receipt_without_starting_another_turn(self) -> None:
        with tempfile.TemporaryDirectory() as root, SessionStore(Path(root) / "sessions.sqlite") as store:
            sid = store.create_session(workspace=root, native_thread_id="native", status="idle").session_id
            client = Mock(connected=True, store=store)
            client.start_turn.side_effect = AppServerTimeout("timeout")
            controller = SessionController(store, client)
            first = controller.send(sid, "hello", request_id="once")
            replay = controller.send(sid, "hello", request_id="once")
            self.assertEqual(first["result"]["session"]["status"], "unknown")
            self.assertEqual(replay["request"]["status"], "unknown")
            self.assertEqual(replay["result"], first["result"])
            client.start_turn.assert_called_once()

    def test_unknown_turn_is_not_retried_implicitly(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = SessionStore(Path(temporary) / "sessions.sqlite")
            session = store.create_session(workspace=temporary, native_thread_id="native", status="unknown")
            client = AppServerClient(AppServerConfig(command=(sys.executable, "-c", "")), store=store)
            controller = SessionController(store, client)
            with self.assertRaises(RuntimeError):
                controller.send(session.session_id, "retry", request_id="retry-1")
            self.assertEqual(store.get_request(session.session_id, "retry-1").status, "failed")
            store.close()

    def test_pause_fence_survives_late_turn_completion(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = SessionStore(Path(temporary) / "sessions.sqlite")
            session = store.create_session(workspace=temporary, native_thread_id="native", status="running")
            store.update_session(session.session_id, current_turn_id="turn-1", control_fence="paused")
            store.append_event(session.session_id, "turn/completed", {"threadId": "native", "turn": {"id": "turn-1", "status": "completed", "items": []}})
            self.assertEqual(store.require_session(session.session_id).status, "paused")
            store.close()

    def test_html_control_ui_exposes_session_and_goal_json(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = SessionStore(Path(temporary) / "sessions.sqlite")
            session = store.create_session(workspace=temporary, native_thread_id="native", status="idle")
            client = AppServerClient(AppServerConfig(command=(sys.executable, "-c", "")), store=store)
            server = ThreadingHTTPServer(("127.0.0.1", 0), make_control_handler(store, SessionController(store, client)))
            thread = __import__("threading").Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                html = urlopen(f"http://127.0.0.1:{server.server_port}/", timeout=3).read()
                sessions = json.load(urlopen(f"http://127.0.0.1:{server.server_port}/api/sessions", timeout=3))
                self.assertIn(b"KOKORO / SUPERVISOR", html)
                self.assertEqual(sessions[0]["session_id"], session.session_id)
            finally:
                server.shutdown()
                server.server_close()
                store.close()

    def test_goal_job_completion_and_delivery_receipt(self) -> None:
        class FakeClient:
            def __init__(self, store):
                self.store = store
                self.connected = False

            def fork_thread(self, parent_id, *, new_session_id, **_options):
                parent = self.store.require_session(parent_id)
                self.store.create_session(session_id=new_session_id, workspace=parent.workspace, model=parent.model, native_thread_id="goal-native", status="idle")
                return {"thread": {"id": "goal-native", "model": parent.model}}

        class FakeController:
            def __init__(self, store):
                self.store = store
                self.client = FakeClient(store)

            def ensure_connected(self):
                self.client.connected = True

            def send(self, session_id, text, *, request_id, wait=False):
                session = self.store.require_session(session_id)
                self.store.append_event(session_id, "item/completed", {"threadId": session.native_thread_id, "item": {"type": "agentMessage", "id": request_id}})
                return {"request_id": request_id, "result": {"session": self.store.require_session(session_id).to_dict(), "text": text}}

        with tempfile.TemporaryDirectory() as temporary:
            store = SessionStore(Path(temporary) / "sessions.sqlite")
            supervisor = store.create_session(workspace=temporary, native_thread_id="supervisor-native", status="idle")
            worker = store.create_session(workspace=temporary, native_thread_id="worker-native", status="idle")
            host = SupervisorHost(store, FakeController(store))
            created = host.create_goal(supervisor.session_id, "inspect", "evidence exists", request_id="goal-1")
            goal_id = created["result"]["goal"]["goal_id"]
            dispatched = host.dispatch_job(goal_id, worker.session_id, request_id="job-1")
            job_id = dispatched["result"]["job"]["job_id"]
            self.assertEqual(host.reconcile_job(job_id).status, "completed")
            delivery = host.deliver_job(job_id)
            self.assertEqual(delivery["delivery"]["status"], "accepted")
            completed = host.complete_goal(goal_id)
            self.assertEqual(completed["goal"]["status"], "complete")
            store.close()


if __name__ == "__main__":
    unittest.main()
