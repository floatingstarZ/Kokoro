"""Conditional Web reads over real loopback HTTP and a disposable SQLite Space."""

import json
import os
import sqlite3
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import quote

from kokoro.core.archive import Rollout
from kokoro.core.space import Space
from kokoro.runtime import space_dir
from kokoro.web.server import Handler, WebServer


class WebRefresh(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        home = str(root / "empty")
        self.enterContext(patch.dict(os.environ, HOME=home, KOKORO_SPACES=str(root / "state"),
                                     KOKORO_NATIVE_HOME=home, CODEX_HOME=home))
        http = self.http = WebServer(("127.0.0.1", 0), Handler)
        self.addCleanup(http.server_close)
        self.addCleanup(http.terminal.shutdown)
        http.stopping = threading.Event()
        http.stats = SimpleNamespace(latest=None)
        s = self.s = http.space = Space(root)
        self.addCleanup(lambda: http.space.close())
        s.connect = s.terminal = lambda *args: self.fail("unexpected native access")
        with s.db:
            s.db.execute("INSERT INTO agents(name,sid) VALUES('甲','a'),('乙','b')")
            s.db.execute("""INSERT INTO messages(id,name,sender,state,body,output,turn,ts)
                            VALUES('m','甲','乙','completed','问题','原文','turn',1)""")
            s.replies.add("m", 1, "原文")
        worker = threading.Thread(target=http.serve_forever, args=(0.01,), daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(http.shutdown)

    def read(self, status=200, **fields):
        conn = HTTPConnection("127.0.0.1", self.http.server_port, timeout=5)
        try:
            conn.request("POST", "/api", json.dumps(dict(action="state", **fields)),
                         {"X-KoKoRo": "1", "X-Space-Key": self.http.access, "Content-Type": "application/json"})
            response = conn.getresponse()
            result = json.loads(response.read())
            self.assertEqual(response.status, status, result)
            return result
        finally:
            conn.close()

    def upload(self, name="一 张图片.png", body=b"\x89PNG\x00", **overrides):
        conn = HTTPConnection("127.0.0.1", self.http.server_port, timeout=5)
        headers = {"X-KoKoRo": "1", "X-Space-Key": self.http.access, "Content-Type": "application/octet-stream",
                   "X-KoKoRo-Cwd": quote(str(self.s.cwd)), "X-KoKoRo-Name": quote(name)}
        try:
            conn.request("POST", "/attachment", body, {**headers, **overrides})
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def test_attachment_names_and_bytes(self):
        status, result = self.upload()
        self.assertEqual(status, 200)
        path = Path(result["path"])
        self.assertEqual(path.parent.parent, space_dir(self.s.cwd) / "attachments")
        self.assertEqual(path.name, "一 张图片.png")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        second = Path(self.upload(body=b"second")[1]["path"])
        self.assertNotEqual(path, second)
        self.assertEqual(path.read_bytes(), b"\x89PNG\x00")
        self.assertEqual(second.read_bytes(), b"second")
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 1)

    def test_attachment_boundaries(self):
        self.http.access = "token"
        for header in [{"X-Space-Key": ""}, {"X-KoKoRo": ""}, {"Origin": "https://other.test"}]:
            self.assertEqual(self.upload(**header)[0], 403)
        for name in ("", ".", "..", "../escape", "sub/file", "x\ry", "a"*256):
            self.assertEqual(self.upload(name)[0], 400)
        self.assertEqual(self.upload(**{"X-KoKoRo-Cwd": "/different"})[0], 400)
        self.assertEqual(self.upload(**{"Content-Length": str(32*1024*1024+1)})[0], 400)
        root = space_dir(self.s.cwd) / "attachments"
        root.symlink_to(self.s.cwd, target_is_directory=True)
        self.assertEqual(self.upload()[0], 400)

    def stable(self, **view):
        first = self.read(**view)
        if first["history_version"]:
            view["history_version"] = first["history_version"]
        if "replies" in first:
            view["reply_version"] = first["replies"]["version"]
        full = self.read(**view, state_version=None)
        version = full.pop("state_version")
        self.assertEqual(full, self.read(**view))  # Old callers retain the full response shape.
        view["state_version"] = version
        self.assertEqual(self.read(**view), dict(unchanged=True, system=self.http.stats.latest))
        return view

    def test_scope_and_missing_cursors(self):
        view = self.stable(panel="", sid="a", reply_version=None)
        for changed in (dict(sid="b"), dict(panel="members"), dict(flow=True), dict(reply=1),
                        dict(subagents="a"), dict(history_version=None), dict(reply_version=None),
                        dict(state_version=[]), dict(state_version="other")):
            with self.subTest(changed=changed):
                self.assertIn("agents", self.read(**(view | changed)))
        self.assertEqual(self.read(**(view | dict(sid="missing")), status=404)["code"], "session_missing")
        self.assertEqual(self.read(**view, cwd="/elsewhere", status=409)["code"], "conflict")
        self.assertEqual(self.read(**(view | dict(reply=-1)), status=400)["code"], "invalid_request")

    def test_reopen_space_with_same_port_and_bridge(self):
        view = self.stable(panel="")
        self.s.close()
        self.http.space = Space(self.s.cwd)
        self.http.space.connect = self.http.space.terminal = self.s.connect
        self.assertIn("agents", self.read(**view))

    def test_external_commit_updates_history_and_inbox(self):
        view = self.stable(panel="", sid="a", reply_version=None)
        db = sqlite3.connect(space_dir(self.s.cwd) / "space.sqlite")
        self.addCleanup(db.close)
        with db:
            db.execute("UPDATE messages SET output='新结果' WHERE id='m'")
        state = self.read(**view)
        self.assertEqual(state["messages"][0]["output"], "新结果")
        self.assertEqual(state["replies"]["items"][0]["preview"], "新结果")

    def test_live_turn_and_approval_without_sql(self):
        s = self.s
        with s.db:
            s.db.execute("UPDATE messages SET state='running',started=2 WHERE id='m'")
            s.db.execute("UPDATE agents SET thread='t' WHERE sid='a'")
        s.live["turn"] = dict(output="一", activity="读取")
        total = s.db.total_changes
        view = self.stable(panel="", sid="a")
        s.live["turn"]["output"] += "二"
        state = self.read(**view)
        self.assertEqual(state["messages"][0]["output"], "一二")
        view["state_version"] = state["state_version"]
        s.live["turn"]["activity"] = "检查"
        state = self.read(**view)
        self.assertEqual(state["messages"][0]["activity"], "检查")
        view["state_version"] = state["state_version"]
        s.approvals["甲"] = dict(id=1, kind="test", token="test", details={"threadId": "t", "turnId": "turn", "value": 1})
        state = self.read(**view)
        self.assertEqual(state["agents"][0]["state"], "waiting")
        view["state_version"] = state["state_version"]
        s.approvals["甲"]["details"]["value"] = 2
        self.assertEqual(self.read(**view)["approval"]["details"]["value"], 2)
        self.assertEqual(s.db.total_changes, total)

    def test_terminal_and_system_without_sql(self):
        tty = SimpleNamespace(viewer=False, length=20, clipped=False,
                              process=SimpleNamespace(poll=lambda: None), close=lambda: None)
        self.s.terminals["甲"] = tty
        view = self.stable(panel="terminals", sid="a")
        for sample in (dict(cpu=[1]), dict(cpu=[2]), None):
            self.http.stats.latest = sample
            self.assertEqual(self.read(**view), dict(unchanged=True, system=sample))
        for obj, key, value, field, expected in (
            (tty, "viewer", True, "terminal", "attached"),
            (tty, "length", 30, "replay_bytes", 30),
            (tty, "clipped", True, "clipped", True),
            (tty.process, "poll", lambda: 0, "terminal", "exited"),
        ):
            setattr(obj, key, value)
            state = self.read(**view)
            self.assertEqual(state["agents"][0][field], expected)
            view["state_version"] = state["state_version"]
        self.http.bridge = dict(self.http.bridge, token="new")
        self.assertEqual(self.read(**view)["terminal"]["token"], "new")

    def test_prices_use_individual_requests_and_own_thread(self):
        log = Rollout()
        path = Path(self.s.cwd) / "meter.jsonl"

        def event(model, tokens, tid="child"):
            return json.dumps(dict(type="token_usage_record", payload=dict(
                model=model, thread_id=tid, usage=dict(input_tokens=tokens,
                cached_input_tokens=500, output_tokens=75)))) + "\n"

        path.write_text(event("astra", 300000, "parent"))
        log.read(path, "child")
        self.assertEqual(log.stats["usage_groups"], [])
        with path.open("a") as f:
            f.write(event("astra", 272000))
        log.read(path, "child")
        first = log.stats["usage_groups"]
        with path.open("a") as f:
            f.write(event("astra", 200000) + event("astra", 272001) + event("luna", 1000))
        log.read(path, "child")
        log.read(path, "child")
        self.assertEqual(first[0]["input_tokens"], 272000)
        self.assertEqual([(g["model"], g["long"], g["input_tokens"], g["cached_input_tokens"])
                          for g in log.stats["usage_groups"]],
                         [("astra", False, 472000, 1000), ("astra", True, 272001, 500),
                          ("luna", False, 1000, 500)])

    def test_panels_and_board_without_sql(self):
        s = self.s
        view = self.stable(panel="events")
        s.archive.recent.append(dict(type="agent.closed", agent="甲"))
        self.assertEqual(self.read(**view)["events"][0]["agent"], "甲")
        view = self.stable(panel="members")
        s.archive.last["甲"] = dict(model="synthetic")
        self.assertEqual(self.read(**view)["activity"]["甲"]["model"], "synthetic")
        view = self.stable(panel="rules")
        s.triggers.last["errors"] = {"sample": "模拟错误"}
        self.assertEqual(self.read(**view)["triggers"]["errors"]["sample"], "模拟错误")
        view = self.stable(panel="")
        s.warning = "模拟断线"
        self.assertEqual(self.read(**view)["warning"], "模拟断线")
        view = self.stable(panel="")
        board = s.archive.root / "workspace" / "绘心" / "index.html"
        board.parent.mkdir()
        board.write_text("synthetic")
        self.assertEqual(self.read(**view)["board"], self.http.board_url)
        view = self.stable(panel="network", subagents="a", flow=True)
        with patch.object(s.native_stars, "view", return_value=dict(sid="a", nodes=[{"id": "1"}])):
            self.assertEqual(self.read(**view)["subagents"]["nodes"], [{"id": "1"}])


if __name__ == "__main__":
    unittest.main()
