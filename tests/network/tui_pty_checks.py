"""80x24 end-to-end regression. Requires pyte for the test terminal only."""

import json
import os
import pty
import select
import subprocess
import sys
import tempfile
import termios
import threading
import time
import unittest
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import pyte
from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

from kokoro.runtime import space_dir


class Terminal(unittest.TestCase):
    def setUp(self):
        self.joins = []
        self.calls = []
        self.deletions = []
        self.messages = []

        def terminal(ws):
            self.joins.append(json.loads(ws.recv())["sid"])
            ws.send(b"JOIN-" + self.joins[-1].encode())
            with suppress(ConnectionClosed):
                for _ in ws:
                    pass

        bridge = serve(terminal, "127.0.0.1", 0)
        self.addCleanup(bridge.shutdown)
        threading.Thread(target=bridge.serve_forever, daemon=True).start()
        endpoint = dict(url=f"ws://127.0.0.1:{bridge.socket.getsockname()[1]}", token="mock")
        base = dict(closed_at=None, pinned=False, state="idle", terminal="none", queued=0, timer_count=0)
        self.agents = [
            dict(base, sid="root", name="团队"),
            dict(base, sid="b", name="校对", owner_sid="root", owner_name="团队"),
            *(
                dict(base, sid=sid, name=f"文档Qa-{i:02}", owner_sid="b", owner_name="校对")
                for i, sid in enumerate("cde", 1)
            ),
            dict(base, sid="last", name="独立"),
        ]
        lab = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                status = 200
                if self.path == "/control":
                    reply = {"ok": True}
                else:
                    lab.calls.append(data["action"])
                    reply = dict(agents=lab.agents, timers=[], terminal=endpoint, supports_team=True)
                    if data["action"] == "team":
                        reply = dict(members=lab.agents[:-1], messages=lab.messages)
                        if data.get("detail"):
                            key = data["selected"]
                            row = next(m for m in lab.messages if m["id"] == key)
                            output = f"完成-{key}" if row["state"] == "completed" else ""
                            reply["detail"] = dict(id=key, body=row["preview"], output=output)
                    if data["action"] == "delete":
                        lab.deletions.append(data)
                        status = 409
                        reply = dict(code="conflict", error="当前任务已变化")
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps(reply).encode())

        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        with patch.dict(os.environ, KOKORO_SPACES=str(work / "spaces"), KOKORO_NATIVE_HOME=str(work)):
            root = space_dir(work)
            root.mkdir(parents=True)
            (root / "service.json").write_text(json.dumps(dict(port=http.server_port, key="mock")))
            self.fd, slave = pty.openpty()
            self.addCleanup(os.close, self.fd)
            termios.tcsetwinsize(slave, (24, 80))
            cmd = [sys.executable, str(Path(__file__).resolve().parents[2] / "src/kokoro_web.py"), "tui", "-C", str(work)]
            self.proc = subprocess.Popen(
                cmd, stdin=slave, stdout=slave, stderr=slave, env=dict(os.environ, TERM="xterm-256color")
            )
            os.close(slave)
            self.addCleanup(self.proc.wait)
            self.addCleanup(self.proc.kill)
        self.screen = pyte.Screen(80, 24)
        self.stream = pyte.ByteStream(self.screen)
        self.expect("独立")

    def display(self):
        # pyte.display can fail on a partially redrawn wide cell.
        return "\n".join("".join(row[x].data for x in range(80)) for row in self.screen.buffer.values())

    def send(self, keys):
        os.write(self.fd, keys.encode())

    def drain(self, seconds, target=None):
        deadline = time.monotonic() + seconds
        while (left := deadline - time.monotonic()) > 0 and select.select([self.fd], [], [], left)[0]:
            self.stream.feed(os.read(self.fd, 65536))
            if target and target in self.display():
                return

    def expect(self, target):
        if target not in self.display():
            self.drain(4, target)
        self.assertIn(target, self.display())

    def burst(self, delay):
        self.send("/文档Q")
        self.drain(0.45)
        self.send("a\033[B" + ("" if delay else "\r"))
        if delay:
            self.drain(0.45)
            self.send("\r")
        self.expect("JOIN-")
        self.assertEqual(self.joins, ["d"])
        self.send("\x11")
        self.expect("已连接")

    def test_burst(self):
        self.burst(False)

    def test_delayed_enter(self):
        self.burst(True)

    def test_navigation_after_enter(self):
        self.send("/文档Q")
        self.drain(0.45)
        self.send("a\033[B\r\033[B")
        self.expect("JOIN-")
        self.assertEqual(self.joins, ["d"])

    def test_edit_after_navigation(self):
        self.send("/文档Q")
        self.drain(0.45)
        self.send("\033[Ba\r")
        self.expect("JOIN-")
        self.assertEqual(self.joins, ["c"])

    def test_delete_conflict(self):
        self.agents[0].update(active_id="first", state="running")
        self.expect("运行中")
        self.send("d")
        self.expect("中断并删除")
        self.send("\033")
        self.drain(0.4)
        self.assertNotIn("中断并删除", self.display())
        self.assertFalse(self.deletions)
        self.send("d")
        self.expect("中断并删除")
        self.agents[0]["active_id"] = "second"
        self.send("\r")
        self.expect("当前任务已变化")
        self.drain(0.4)
        self.assertEqual([a for a in self.calls if a != "list"], ["delete"])
        request, = self.deletions
        self.assertEqual((request["name"], request["sid"], request["id"]), ("团队", "root", "first"))
        self.assertIs(request["direct"], True)
        self.send("\r")
        self.expect("JOIN-root")

    def test_replacement(self):
        self.send("/文档Qa-02")
        self.expect("命中 1")
        old = self.agents.pop(3)
        self.expect("没有匹配")
        self.expect("重新选择")
        gone = self.display()
        self.agents.append(dict(old, sid="replacement"))
        self.expect("命中 1")
        self.send("\r")
        self.drain(0.5)
        self.assertEqual(self.joins, [])
        self.assertIn("重新选择", gone)
        self.assertIn("重新选择", self.display())
        self.send("\033[B\r")
        self.expect("JOIN-replacement")
        self.assertEqual(self.joins, ["replacement"])

    def test_reorder(self):
        self.send("/文档Qa\033[B")
        self.drain(0.45)
        self.agents[2:5] = [self.agents[i] for i in (3, 4, 2)]
        self.drain(1.7)
        self.send("\r")
        self.expect("JOIN-")
        self.assertEqual(self.joins, ["d"])

    def test_team(self):
        base = dict(
            sender_sid="b", target_sid="d", state="completed", return_result=1, preview="检查标题与编号"
        )
        self.messages = [
            dict(
                id="reply", sender_sid="d", target_sid="b", reply_to="one", state="queued", preview="已复核"
            ),
            dict(base, id="two", state="running"),
            dict(base, id="one"),
            dict(base, id="note", sender_sid="root", target_sid="b", return_result=0, preview="同步目录"),
        ]
        self.send("w")
        self.expect("无需回传")
        self.send("\033[D")
        self.drain(0.2)
        self.send("\r")
        self.expect("完成-one")
        self.send("\033[C")
        self.expect("（暂无结果）")
        self.send("s")
        self.expect("返回原树")
        self.send("\r")
        self.expect("JOIN-")
        self.assertEqual(self.joins, ["d"])

    def test_removed_while_locating(self):
        self.messages = [dict(id="task", sender_sid="b", target_sid="d", state="running", preview="校验任务")]
        self.send("w")
        self.expect("校验任务")
        self.agents[3] = dict(self.agents[3], sid="newd")
        self.send("g")
        self.expect("重新选择")
        self.send("\r")
        self.drain(.5)
        self.assertEqual(self.joins, [])
        self.send("\033")
        self.drain(.4)
        self.send("\r")
        self.expect("JOIN-root")
        self.assertEqual(self.joins, ["root"])

    def test_escape_and_shortcuts(self):
        self.send("\033[D")
        self.drain(0.25)
        self.send("/qxdnprftw\r")
        self.expect("没有匹配")
        self.send("\033")
        self.drain(0.4)
        self.assertNotIn("文档Qa", self.display())
        self.assertEqual(set(self.calls), {"list"})
        self.send("\r")
        self.expect("JOIN-")
        self.assertEqual(self.joins, ["root"])


if __name__ == "__main__":
    unittest.main()
