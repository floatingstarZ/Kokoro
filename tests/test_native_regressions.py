"""Regression checks for local native-thread and terminal boundaries."""

import json
import os
import queue
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import unix_connect
from websockets.sync.server import unix_serve

from kokoro.codex import client as codex_client, memory_io, native_pty
from kokoro.core.space import Space


class NativeRegressions(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, HOME=str(self.root), KOKORO_SPACES=str(self.root / "spaces"),
                                     CODEX_HOME=str(self.root / "empty"), KOKORO_NATIVE_HOME=str(self.root / "empty")))
        self.space = Space(self.root)
        self.addCleanup(self.space.close)

    def rollout(self, thread_id):
        filename = f"rollout-2026-12-24T00-00-00-{thread_id}.jsonl"
        path = self.space.home / "sessions" / "2026" / "12" / "24" / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"type": "session_meta", "payload": {"id": thread_id}}) + "\n")

    def test_resume_excludes_history_and_other_running_turn_completes(self):
        s = self.space
        old_thread = "11111111-1111-4111-8111-111111111111"
        busy_thread = "22222222-2222-4222-8222-222222222222"
        old = s.sessions.create("历史")
        other = s.sessions.create("进行中")
        with s.db:
            s.db.execute("UPDATE agents SET thread=? WHERE sid=?", (old_thread, old["sid"]))
            s.db.execute("UPDATE agents SET thread=? WHERE sid=?", (busy_thread, other["sid"]))
        self.rollout(old_thread)
        running_id = "busy-message"
        s.enqueue(running_id, "进行中", "user", "仍在执行", None, 1)
        with s.db:
            s.db.execute("UPDATE messages SET state='running',turn='busy-turn' WHERE id=?", (running_id,))

        class Client:
            connected = True

            def __init__(self):
                self.events = queue.SimpleQueue()
                self.calls = []

            def request(self, method, params):
                self.calls.append((method, params))
                if method == "thread/resume":
                    self.events.put({"method": "turn/completed", "params": {
                        "threadId": busy_thread,
                        "turn": {"id": "busy-turn", "status": "completed",
                                 "items": [{"type": "agentMessage", "text": "已完成"}]},
                    }})
                    return {"thread": {"id": old_thread}}
                return {}

            def drain(self):
                pass

            def disconnect(self):
                pass

        client = s.client = Client()
        s.connect = lambda: None
        self.assertEqual(s.load("历史"), old_thread)
        self.assertTrue(client.calls[0][1]["excludeTurns"])
        self.assertEqual(client.calls[1], ("thread/name/set", {"threadId": old_thread, "name": "历史"}))
        s.drain()
        result = s.one("SELECT state,output FROM messages WHERE id=?", running_id)
        self.assertEqual((result["state"], result["output"]), ("completed", "已完成"))

    def test_luna_resume_excludes_existing_thread_turns(self):
        root = self.root
        home = root / "agent-home"
        folder = root / "agents" / "本体"
        folder.mkdir(parents=True)
        private = home.parent / "luna" / folder.name
        rollout = private / "sessions" / "one" / "two" / "three" / "rollout-old-luna-thread.jsonl"
        rollout.parent.mkdir(parents=True)
        rollout.touch()
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT)")
        db.execute("INSERT INTO meta VALUES('luna','luna-thread')")

        class Client:
            instances = []

            def __init__(self, *_args):
                self.events = queue.SimpleQueue()
                self.calls = []
                self.__class__.instances.append(self)

            def connect(self):
                pass

            def request(self, method, params):
                self.calls.append((method, params))
                if method == "thread/resume":
                    return {"thread": {"id": "luna-thread"}}
                if method == "turn/start":
                    self.events.put({"method": "item/completed", "params": {
                        "threadId": "luna-thread", "item": {"type": "agentMessage", "text": '{"ids":[]}'}
                    }})
                    self.events.put({"method": "turn/completed", "params": {
                        "threadId": "luna-thread", "turn": {"id": "luna-turn", "status": "completed"}
                    }})
                return {}

            def drain(self):
                pass

            def disconnect(self):
                pass

        with patch.object(memory_io, "Codex", Client):
            self.assertEqual(memory_io.associate(db, home, folder, "prompt"), [])
        resume = Client.instances[0].calls[0]
        self.assertEqual(resume[0], "thread/resume")
        self.assertTrue(resume[1]["excludeTurns"])

    def test_app_server_client_uses_large_reply_limit(self):
        with patch.dict(os.environ, KOKORO_CODEX="fake-codex"):
            client = codex_client.Codex(self.root, self.root, 0)
        self.addCleanup(client.directory.cleanup)
        process = Mock()
        process.poll.return_value = None
        with patch.object(codex_client.subprocess, "Popen", return_value=process), \
                patch.object(codex_client, "unix_connect") as connect, \
                patch.object(type(client.path), "is_socket", return_value=True), \
                patch.object(client, "request"):
            client.connect()
        self.assertEqual(codex_client.APP_SERVER_MAX_SIZE, 128 * 1024 * 1024)
        connect.assert_called_once_with(
            str(client.path), open_timeout=4, close_timeout=1, max_size=128 * 1024 * 1024
        )

    def test_native_title_rollback_rename_conflict_and_warning_scope(self):
        s = self.space
        thread_id = "33333333-3333-4333-8333-333333333333"
        agent = s.sessions.create("原名")
        occupied = s.sessions.create("已占用")
        with s.db:
            s.db.execute("UPDATE agents SET thread=? WHERE sid=?", (thread_id, agent["sid"]))
        self.rollout(thread_id)
        s.warning = "已有的连接告警"

        class Client:
            current = "bad/title"

            def __init__(self):
                self.calls = []

            def request(self, method, params):
                self.calls.append((method, params))
                if method == "thread/read":
                    return {"thread": {"name": self.current}}
                if method == "thread/name/set":
                    self.current = params["name"]
                return {}

            def disconnect(self):
                pass

        s.client = Client()
        s.sessions.native_name({"threadId": thread_id, "threadName": "bad/title"})
        self.assertEqual(s.client.calls[-1], ("thread/name/set", {"threadId": thread_id, "name": "原名"}))
        self.assertEqual(s.warning, "已有的连接告警")
        self.assertEqual(s.by_sid(agent["sid"])["name"], "原名")

        s.client.current = "新名"
        s.sessions.native_name({"threadId": thread_id, "threadName": "新名"})
        self.assertEqual(s.by_sid(agent["sid"])["name"], "新名")
        self.assertEqual(s.warning, "")

        s.client.current = "已占用"
        s.sessions.native_name({"threadId": thread_id, "threadName": "已占用"})
        self.assertEqual(s.by_sid(agent["sid"])["name"], "新名")
        self.assertEqual(s.warning, "未能重命名，此名称已被其他 Agent 使用")
        self.assertEqual(s.client.calls[-1], ("thread/name/set", {"threadId": thread_id, "name": "新名"}))
        self.assertEqual(s.by_sid(occupied["sid"])["name"], "已占用")

    def test_terminal_proxy_enforces_simulated_upstream_limit(self):
        upstream_path = self.root / "upstream.sock"
        proxy_client = type("ProxyClient", (), {"path": upstream_path})()
        payloads = {"small": b"x" * (48 * 1024), "large": b"x" * (96 * 1024)}

        def upstream(ws):
            key = json.loads(ws.recv())["method"]
            ws.send(payloads[key])

        upstream_server = unix_serve(upstream, str(upstream_path), compression=None, max_size=None)
        thread = threading.Thread(target=upstream_server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(upstream_server.shutdown)
        proxy_server, _ = native_pty.terminal_socket(proxy_client, lambda *_: {})
        self.addCleanup(proxy_server.shutdown)
        terminal_path = proxy_client.path.with_name("terminal.sock")

        with patch.object(native_pty, "APP_SERVER_MAX_SIZE", 64 * 1024):
            # The handler reads the module constant when a client connects.
            for key, accepted in (("small", True), ("large", False)):
                with self.subTest(reply_size=len(payloads[key])):
                    try:
                        with unix_connect(str(terminal_path), compression=None, max_size=128 * 1024,
                                          open_timeout=3) as client:
                            client.send(json.dumps({"method": key}))
                            if accepted:
                                self.assertEqual(client.recv(timeout=3), payloads[key])
                            else:
                                with self.assertRaises(ConnectionClosed):
                                    client.recv(timeout=3)
                    except ConnectionClosed:
                        if accepted:
                            raise


if __name__ == "__main__":
    unittest.main()
