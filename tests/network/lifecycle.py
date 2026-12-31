"""Run only against isolated Codex homes, workspaces and a loopback model."""

import os
import shutil
import sys
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "nightly/tests"), str(ROOT / "nightly/scripts")]
from app_transport import endpoint, local_server  # noqa: E402
from native_smoke import FakeResponses, NativeSmoke  # noqa: E402
from runner_rules import RuleStore  # noqa: E402
from session_export import export_session  # noqa: E402


class SlowResponses(FakeResponses):
    def do_POST(self):
        self.server.started.set()
        if not self.server.release.wait(30):
            self.send_error(504)
            return
        try:
            super().do_POST()
        except (BrokenPipeError, ConnectionResetError):
            pass  # Ctrl+C can disconnect the caller before the delayed reply.


class Lifecycle(NativeSmoke):
    def setUp(self):
        super().setUp()
        server = self.server = ThreadingHTTPServer(("127.0.0.1", 0), SlowResponses)
        server.started, server.release = threading.Event(), threading.Event()
        server.requested = True
        server.times, server.calls = [], []
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(server.release.set)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.env = {
            k: v
            for k, v in self.env.items()
            if k
            in ("HOME", "TERM", "KOKORO_SESSION_ROOT", "KOKORO_NATIVE_HOME", "PATH", "TMPDIR", "LANG", "USER")
        }
        self.env.update(KOKORO_CODEX=shutil.which("codex"), NO_PROXY="127.0.0.1,localhost")
        home = self.work / "home"
        home.mkdir()
        (home / "config.toml").write_text(f'''model_provider = "offline"
model = "gpt-5.4"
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

    def launch(self):
        self.start("--new-session", "lab")
        self.drain(2.5)
        self.expect("OpenAI Codex")
        self.lab = self.store.get("lab")
        self.assertEqual(self.cli("status")["backend"], "app-server")
        self.before = self.processes()

    def processes(self):
        row = self.lab.manifest
        owner = psutil.Process(row["owner_identity"]["pid"])
        servers = []
        for child in owner.children():
            try:
                if "app-server" in child.cmdline() and child.cwd() == str(self.work):
                    servers.append(child)
            except psutil.NoSuchProcess:
                # A short-lived helper may exit between listing and inspection.
                continue
        self.assertEqual(len(servers), 1)
        (app,) = servers
        return (row["native_identity"]["pid"], app.pid)

    def state(self):
        status = self.cli("status")
        return next(s for s in status["sessions"] if s["sid"] == self.lab.sid)

    def begin(self):
        self.send("hold this test turn")
        self.drain(0.35)
        self.send("\r")
        self.drain(1.5)
        self.assertTrue(self.server.started.is_set())
        self.wait_for(lambda: self.state()["turn_status"] == "active")
        self.native_id = self.lab.manifest["native_id"]
        self.assertTrue(self.native_id)

    def test_detach_active(self):
        self.launch()
        self.begin()
        interval, count = (10, 5) if os.getenv("KOKORO_SOAK") else (2, 3)
        self.cli("timer", "lab", f"{interval}s", str(count), "这是个定时消息，你report一下当前时间。")
        self.detach()
        self.assertIsNone(self.state()["input_owner"])
        self.assertEqual(self.state()["turn_status"], "active")
        self.assertEqual(self.before, self.processes())
        self.server.release.set()
        self.wait_for(lambda: self.state()["turn_status"] == "completed")
        print("frontend gone, pending turn completed with same CLI and server", flush=True)
        events = RuleStore(self.sessions)
        self.wait_for(
            lambda: sum(r["status"] == "completed" for r in events.receipts(self.lab.sid)) == count,
            interval * count + 15,
        )
        self.assertEqual(self.processes(), self.before)
        self.assertEqual(len(self.server.times), count)
        for first, second in zip(self.server.times, self.server.times[1:]):
            self.assertAlmostEqual(second - first, interval, delta=1.5)
        self.assertIsNone(self.state()["input_owner"])
        self.start("--resume-session", "lab")
        self.drain(2)
        self.expect(f"clock-{count}")
        self.assertEqual(self.processes(), self.before)
        self.assertEqual(self.lab.manifest["native_id"], self.native_id)
        self.assertEqual(len(export_session(self.lab)["exchanges"]), count + 1)
        print(f"reattach reused both PIDs and the original thread with {count + 1} turns", flush=True)
        self.detach()

    def test_frontend_hangup(self):
        self.launch()
        self.begin()
        # Close only the lab's pseudo-terminal master, well before the reply.
        os.close(self.fd)
        self.children.remove((self.proc, self.fd))
        self.addCleanup(self.stop_frontend)
        self.proc.wait(timeout=8)
        self.wait_for(lambda: self.state()["input_owner"] is None)
        self.assertEqual(self.processes(), self.before)
        self.server.release.set()
        self.wait_for(lambda: self.state()["turn_status"] == "completed")
        self.assertEqual(self.processes(), self.before)
        print("terminal hangup left CLI and server running, turn completed", flush=True)

    def stop_frontend(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=4)

    def test_headless(self):
        # No native TUI or KoKoRo Runner. This process owns the server itself.
        import json

        from websockets.sync.client import unix_connect

        lab = self.store.create(self.work, "headless")
        home = self.work / "home"
        config = home / "config.toml"
        config.write_text("thread_unload_delay_secs = 2\n" + config.read_text())
        env = dict(self.env, CODEX_HOME=str(home))

        def connect():
            return unix_connect(str(endpoint(lab)), open_timeout=3, close_timeout=1)

        def rpc(ws, seq, method, **params):
            ws.send(json.dumps(dict(id=seq, method=method, params=params)))
            deadline = time.monotonic() + 6
            while True:
                msg = json.loads(ws.recv(timeout=max(0, deadline - time.monotonic())))
                if msg.get("id") == seq and "method" not in msg:
                    self.assertNotIn("error", msg, method)
                    return msg["result"]

        def init(ws):
            rpc(ws, 1, "initialize", clientInfo=dict(name="kokoro_lab", title="KoKoRo Lab", version="0.3.0"))
            ws.send(json.dumps({"method": "initialized", "params": {}}))

        with local_server(lab, self.env["KOKORO_CODEX"], env) as (_, app):
            with connect() as client:
                init(client)
                tid = rpc(client, 2, "thread/start", cwd=str(self.work))["thread"]["id"]
                turn = rpc(
                    client, 3, "turn/start", threadId=tid, input=[dict(type="text", text="headless test")]
                )["turn"]["id"]
                self.assertTrue(self.server.started.wait(4))
            # Release the model only after the sole client has gone away.
            time.sleep(0.5)
            self.server.release.set()

            def completed():
                for path in home.glob("sessions/**/*.jsonl"):
                    for line in path.read_text().splitlines():
                        payload = json.loads(line).get("payload", {})
                        if payload.get("type") == "task_complete" and payload.get("turn_id") == turn:
                            return payload.get("last_agent_message")

            self.assertEqual(self.wait_for(completed, 10), "offline-ok")
            self.assertIsNone(app.poll())
            print("zero clients, no native CLI, active turn completed", flush=True)
            with connect() as client:
                init(client)
                self.wait_for(lambda: tid not in rpc(client, 2, "thread/loaded/list")["data"], 10)
                print("unloaded idle thread, app-server alive", flush=True)
                thread = rpc(client, 3, "thread/resume", threadId=tid)["thread"]
                self.assertEqual(thread["id"], tid)
                self.assertIn("offline-ok", json.dumps(thread["turns"]))
                self.assertEqual(len(self.server.calls), 1)
                print("resume restored the same thread, no second request", flush=True)
                turn = rpc(
                    client, 4, "turn/start", threadId=tid, input=[dict(type="text", text="second test")]
                )["turn"]["id"]
                self.assertEqual(self.wait_for(completed, 10), "offline-ok")
                self.assertEqual(len(self.server.calls), 2)
                print("second turn completed on restored thread without a TUI", flush=True)

    def test_ctrl_c_active(self):
        self.launch()
        self.begin()
        self.send(bytes([3]))
        self.drain(0.5)
        self.wait_for(lambda: self.state()["turn_status"] == "interrupted")
        state = self.state()
        print("busy Ctrl+C", state["turn_status"], "closed", state["closed"], flush=True)
        self.server.release.set()
        self.assertEqual(state["turn_status"], "interrupted")
        self.assertEqual(self.before, self.processes())
        self.assertIsNone(self.proc.poll())
        self.detach()

    def test_ctrl_c_idle(self):
        self.launch()
        self.begin()
        self.server.release.set()
        self.drain(2)
        self.expect("offline-ok")
        self.wait_for(lambda: self.state()["turn_status"] == "completed")
        timer = self.cli("timer", "lab", "3s", "1", "这是个定时消息")["rule"]["id"]
        self.send(bytes([3]))
        self.drain(0.32)
        self.assertIsNone(self.proc.poll())
        self.assertFalse(self.state()["closed"])
        self.assertEqual(self.before, self.processes())
        print("first idle Ctrl+C kept both processes alive", flush=True)
        self.send(bytes([3]))
        self.wait_exit()
        self.wait_for(lambda: self.state()["closed"])
        self.assertTrue(self.cli("status")["reachable"])
        self.assertFalse(endpoint(self.lab).exists())
        self.assertFalse(any(psutil.pid_exists(p) for p in self.before))
        events = RuleStore(self.sessions)
        self.wait_for(lambda: events.receipts(self.lab.sid) and events.receipts(self.lab.sid)[0]["reason"])
        self.assertEqual(events.receipts(self.lab.sid)[0]["status"], "queued")
        # Codex may also make an auxiliary title request. Count only timer prompts.
        self.assertEqual(self.server.times, [])
        self.cli("cancel", "lab", timer)
        print("second idle Ctrl+C stopped both processes; timer stayed queued until cancelled", flush=True)
        self.start("--resume-session", "lab")
        self.drain(3)
        self.expect("offline-ok")
        self.assertEqual(self.lab.manifest["native_id"], self.native_id)
        self.assertTrue(set(self.before).isdisjoint(self.processes()))
        self.assertEqual(self.server.times, [])
        self.assertEqual(len(export_session(self.lab)["exchanges"]), 1)
        print("new CLI and server PIDs, original thread, no replay", flush=True)
        self.detach()


if __name__ == "__main__":
    names = sys.argv[1:] or [n for n in Lifecycle.__dict__ if n.startswith("test_")]
    suite = unittest.TestSuite(Lifecycle(n) for n in names)
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
