"""Run explicitly with native Codex, isolated homes, local synthetic Responses API only."""

import json
import os
import select
import shutil
import shlex
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from test_terminal import TerminalTests, ROOT
from session_export import export_session
from runner_rules import RuleStore


class FakeResponses(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        inputs = json.dumps(body.get("input"), ensure_ascii=False)
        tools = [t.get("name") for t in body.get("tools", [])]
        reply = self.server.final(body) if hasattr(self.server, "final") else "offline-ok"
        create = False
        if tools and "请设置定时" in inputs and not self.server.requested:
            self.server.requested = True
            self.server.guided = "exec_command" in tools and "runner.sh" in str(body)
            create = True
        elif tools and "请设置定时" not in inputs and "这是个定时消息" in inputs:
            self.server.times.append(time.monotonic())
            reply = f"clock-{len(self.server.times)} " + time.strftime("%H:%M:%S")
            print(reply, flush=True)
        self.server.calls.append(self.path)
        item = {
            "type": "message",
            "id": "msg_1",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": reply, "annotations": []}],
        }
        if create:
            item = {
                "type": "function_call",
                "name": "exec_command",
                "arguments": json.dumps({"cmd": self.server.command}),
                "call_id": "call_timer",
                "id": "fc_timer",
                "status": "completed",
            }
        response = {
            "id": "resp_1",
            "status": "completed",
            "object": "response",
            "model": "gpt-5.4",
            "output": [item],
            "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
        }
        events = [
            {"type": "response.created", "response": {**response, "output": [], "status": "in_progress"}},
            {
                "type": "response.output_item.added",
                "output_index": 0,
                "item": {**item, "content": [], "status": "in_progress"},
            },
            {
                "type": "response.output_text.delta",
                "item_id": "msg_1",
                "output_index": 0,
                "content_index": 0,
                "delta": reply,
            },
            {"type": "response.output_item.done", "output_index": 0, "item": item},
            {"type": "response.completed", "response": response},
        ]
        if create:
            events.pop(2)
            events[1]["item"] = {**item, "arguments": "", "status": "in_progress"}
        out = "".join(
            "event: " + event["type"] + "\ndata: " + json.dumps(event) + "\n\n" for event in events
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


class NativeSmoke(TerminalTests):
    def drain(self, seconds):
        until = time.monotonic() + seconds
        while time.monotonic() < until and self.proc.poll() is None:
            if select.select([self.fd], [], [], 0.1)[0]:
                try:
                    r = os.read(self.fd, 65536)
                except OSError:
                    break
                if not r:
                    break
                self.buf += r
                if b"\x1b[6n" in r:
                    self.send(b"\x1b[2;1R")

    def test_native(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeResponses)
        server.calls = []
        server.times = []
        server.requested = False
        variant = "--" + os.getenv("KOKORO_TEST_MODE", "cli")
        interval, count = (10, 5) if os.getenv("KOKORO_SOAK") else ((10, 2) if variant == "--cli" else (3, 2))
        print(variant, interval, count, flush=True)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.env = {
            key: value
            for key, value in self.env.items()
            if key
            in ("HOME", "TERM", "KOKORO_SESSION_ROOT", "KOKORO_NATIVE_HOME", "PATH", "TMPDIR", "LANG", "USER")
        }
        self.env.update(
            KOKORO_CODEX=shutil.which("codex"), NO_PROXY="127.0.0.1,localhost",
            KOKORO_NO_BROWSER="1", KOKORO_SPACES=str(self.work / "spaces"),
        )
        folder = self.work / "home"
        folder.mkdir()
        (folder / "config.toml").write_text(f'''model_provider = "offline"
model = "gpt-5.4"
sandbox_mode = "workspace-write"
approval_policy = "never"
check_for_update_on_startup = false
[model_providers.offline]
name = "offline"
base_url = "http://127.0.0.1:{server.server_port}/v1"
wire_api = "responses"
supports_websockets = false
[projects."{self.work}"]
trust_level = "trusted"
[tui]
screen_reader_detection_done = true
''')
        self.start(variant)
        self.expect("选择会话")
        self.expect("暂无")
        self.expect("选择 > ")
        self.assertEqual(self.store.list(), [])
        self.send("\r")
        self.expect("新会话名称")
        self.send("real\r")
        self.drain(3)
        self.expect("OpenAI Codex")
        self.expect("→ 命令")
        self.send(b"\x1b[C")
        self.expect("Triggers")
        self.expect("Events")
        self.expect("命令 › ")
        self.send("oops\r")
        self.expect("未知命令")
        self.send(b"\x1b")
        self.drain(0.5)
        self.expect("→ 命令")
        self.assertEqual(server.calls, [])
        self.send(b"\x1b[Cuppr\x1b[De\r")
        self.drain(2.5)
        self.expect("OpenAI Codex")
        self.assertEqual(len([s for s in self.cli("status")["sessions"] if not s["closed"]]), 2)
        self.assertTrue((self.store.get("real_Upper").home / "upper-context.json").exists())
        managed = self.store.get("real")
        events = RuleStore(self.sessions)
        msg = "这是个定时消息，你report一下当前时间。"
        server.command = shlex.join(
            [
                str(ROOT / "runner.sh"),
                variant,
                "--session-root",
                str(self.sessions),
                "timer",
                managed.sid,
                f"{interval}s",
                str(count),
                msg,
            ]
        )
        self.send(f"请设置定时，每隔{interval}秒给agent发送{count}次消息，内容为{msg}")
        self.drain(0.35)
        self.send("\r")
        self.drain(2)
        self.expect("offline-ok")
        self.assertTrue(events.rules(managed.sid), self.buf[-800:])
        self.assertTrue(server.guided)
        self.send(b"\x1b[C")
        self.expect("Triggers")
        self.expect("timer-")
        self.expect("Events")
        self.send(b"\x1b")
        self.drain(0.3)
        self.send(b"\x03")
        self.drain(0.7)
        self.expect("real  ·")
        self.buf = b""
        deadline = time.monotonic() + interval * (count + 1) + 5
        while time.monotonic() < deadline:
            self.drain(0.25)
            if sum(r["status"] == "completed" for r in events.receipts(managed.sid)) == count:
                break
        self.drain(interval + 0.5)
        receipts = events.receipts(managed.sid)
        print(
            [
                (
                    r["status"],
                    r["reason"],
                    time.strftime("%H:%M:%S", time.localtime(r["created"])),
                    time.strftime("%H:%M:%S", time.localtime(r["updated"])),
                )
                for r in receipts
            ],
            flush=True,
        )
        self.assertEqual([r["status"] for r in receipts], ["completed"] * count)
        self.assertEqual(len(server.times), count)
        for i in range(1, count + 1):
            self.expect(f"clock-{i}", 1)
        for a, b in zip(server.times, server.times[1:]):
            self.assertAlmostEqual(b - a, interval, delta=1.8)
        exchanges = export_session(managed)["exchanges"]
        self.assertEqual([e["user"] for e in exchanges], [msg] * count)
        self.assertEqual(len({r["native_turn"] for r in receipts}), count)
        self.assertEqual({e["turn_id"] for e in exchanges}, {r["native_turn"] for r in receipts})
        native_id = managed.manifest["native_id"]
        self.assertTrue(native_id)
        self.buf = b""
        self.send(b"\x1b[C")
        self.drain(0.5)
        self.expect("Triggers")
        self.expect("Events")
        self.expect("completed")
        self.expect("这是个定时消息")
        self.send(b"\x03")
        self.drain(0.5)
        self.expect("→ 命令")
        self.assertEqual(len(server.times), count)
        # Recovery must keep this exact thread and never replay its first prompt.
        import psutil

        self.cli("recovery", managed.sid, "1")
        child = psutil.Process(managed.manifest["native_identity"]["pid"])
        self.assertEqual(child.cwd(), str(self.work))
        self.assertIn("codex", child.name().lower())
        self.buf = b""
        child.kill()
        self.drain(4)
        self.assertNotEqual(managed.manifest["native_identity"]["pid"], child.pid)
        self.assertEqual(managed.manifest["native_id"], native_id)
        self.assertEqual(len(export_session(managed)["exchanges"]), count)
        self.expect("已恢复 1 次")
        print("recovered native process, retained thread", flush=True)
        self.detach()
        if os.getenv("KOKORO_SOAK"):
            if variant == "--app-server":
                self.cli("recovery", managed.sid, "1")
                pid = managed.manifest["native_identity"]["pid"]
                supervisor = psutil.Process(managed.manifest["owner_identity"]["pid"])
                (server_proc,) = [
                    c
                    for c in supervisor.children()
                    if "app-server" in c.cmdline() and c.cwd() == str(self.work)
                ]
                server_proc.kill()
                self.wait_for(
                    lambda: (managed.manifest.get("native_identity") or {}).get("pid") not in (None, pid), 10
                )
                self.assertEqual(managed.manifest["native_id"], native_id)
                print("private app-server restart", flush=True)
            timer = self.cli("timer", managed.sid, "3s", "5", msg)["rule"]["id"]
            self.wait_for(
                lambda: (
                    len([r for r in events.receipts(managed.sid) if r["status"] == "completed"]) == count + 1
                ),
                20,
            )
            self.cli("cancel", managed.sid, timer)
            time.sleep(4)
            self.assertEqual(len(events.receipts(managed.sid)), count + 1)
            self.start(variant, "--resume-session", "real")
            self.drain(2)
            count += 1
            self.expect(f"clock-{count}")
            self.detach()
            print("detached, delivered once, cancelled, reattached", flush=True)
        self.cli("stop")
        self.start(variant)
        self.expect("[1] real")
        self.expect("选择 > ")
        self.send("i 1\r")
        self.expect("会话详情")
        self.expect(managed.sid)
        self.expect(native_id)
        self.expect("选择 > ")
        self.send("1\r")
        self.drain(3)
        self.expect(f"clock-{count}")
        self.assertEqual(managed.manifest["native_id"], native_id)
        self.buf = b""
        self.send("upper")
        self.drain(0.35)
        self.send(b"\x1b[D\x1b[C")
        self.drain(0.35)
        self.assertNotIn("命令 › ".encode(), self.buf)
        self.send("\r")
        self.drain(2)
        self.assertEqual(export_session(managed)["exchanges"][-1]["user"], "upper")
        self.detach()


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite([NativeSmoke("test_native")]))
    raise SystemExit(not result.wasSuccessful())
