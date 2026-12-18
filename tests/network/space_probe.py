"""Exercise two independent threads in one disposable local Codex App Server."""

import json
import os
import pty
import subprocess
import termios
import unittest

from lifecycle import Lifecycle, endpoint, local_server
from websockets.sync.client import unix_connect


class SharedSpace(Lifecycle):
    def call(self, method, **params):
        self.seq += 1
        self.ws.send(json.dumps(dict(id=self.seq, method=method, params=params)))
        while True:
            msg = json.loads(self.ws.recv(timeout=6))
            if msg.get("id") == self.seq and "method" not in msg:
                self.assertNotIn("error", msg, method)
                return msg["result"]

    def connect(self, session):
        self.ws = unix_connect(str(endpoint(session)), open_timeout=3, close_timeout=1)
        self.seq = 0
        self.call("initialize", clientInfo=dict(name="space_lab", title="Space Lab", version="0.3.0"))
        self.ws.send(json.dumps({"method": "initialized", "params": {}}))
        return self.ws

    def send_to(self, name, text):
        result = self.call("turn/start", threadId=self.ids[name], input=[dict(type="text", text=text)])
        return result["turn"]["id"]

    def history(self, name):
        return self.call("thread/read", threadId=self.ids[name], includeTurns=True)["thread"]["turns"]

    def check_history(self, name, count):
        def done():
            turns = self.history(name)
            if len(turns) == count and all(t["status"] == "completed" for t in turns):
                return json.dumps(turns)

        data = self.wait_for(done)
        self.assertIn(f"{name}-only", data)
        other = "test" if name == "dev" else "dev"
        self.assertNotIn(f"{other}-only", data)
        return data

    def attach(self, url, name, env):
        master, slave = pty.openpty()
        try:
            termios.tcsetwinsize(slave, (32, 125))
            self.proc = subprocess.Popen(
                [env["KOKORO_CODEX"], "--remote", url, "resume", self.ids[name]],
                stdin=slave,
                stdout=slave,
                stderr=slave,
                cwd=self.work,
                env=env,
                start_new_session=True,
            )
        finally:
            os.close(slave)
        self.fd, self.buf = master, b""
        self.children.append((self.proc, master))
        self.drain(2)
        self.expect(f"{name}-only")
        self.assertIsNone(self.proc.poll())

    def test_space(self):
        space = self.store.create(self.work, "shared")
        env = dict(self.env, CODEX_HOME=str(self.work / "home"))
        binary = env["KOKORO_CODEX"]
        print(subprocess.check_output([binary, "--version"], env=env, text=True).strip())
        # Inspect only the isolated lab's model requests, before FakeResponses reads them.
        import io
        from unittest.mock import patch

        from lifecycle import SlowResponses

        self.inputs = []
        original = SlowResponses.do_POST

        def capture(request):
            stream = request.rfile
            data = stream.read(int(request.headers["Content-Length"]))
            body = json.loads(data)
            if body.get("tools"):
                self.inputs.append(json.dumps(body))
            request.rfile = io.BytesIO(data)
            try:
                original(request)
            finally:
                request.rfile = stream

        self.enterContext(patch.object(SlowResponses, "do_POST", capture))
        self.ids = {}
        with local_server(space, binary, env) as (_, app), self.connect(space):
            for name in ("dev", "test"):
                self.ids[name] = self.call(
                    "thread/start",
                    cwd=str(self.work),
                    developerInstructions=f"Your KoKoRo session is kk-{name}-identity.",
                )["thread"]["id"]
                self.send_to(name, f"{name}-only")
            self.assertEqual(len(set(self.ids.values())), 2)
            for name in self.ids:
                self.wait_for(lambda: self.history(name)[-1]["status"] == "inProgress")
            print("two active threads in one server")
            self.server.release.set()
            for name in self.ids:
                self.check_history(name, 1)
            print("both completed, separate histories")
        self.assertIsNotNone(app.poll())
        with local_server(space, binary, env) as (url, app), self.connect(space):
            tid = self.ids["test"]
            self.assertEqual(self.call("thread/resume", threadId=tid)["thread"]["id"], tid)
            self.send_to("test", "after-restart")
            self.assertIn("after-restart", self.check_history("test", 2))
            print("cold restart, named target resumed without opening a CLI")
            self.attach(url, "dev", env)
            self.send_to("dev", "live-delivery")
            self.drain(1)
            self.expect("live-delivery")
            self.assertIn("live-delivery", self.check_history("dev", 2))
            self.assertNotIn("live-delivery", self.check_history("test", 2))
            print("native CLI displayed the targeted message sent through a second connection")
            self.send(bytes([3]))
            self.drain(0.3)
            self.send(bytes([3]))
            self.wait_exit()
            self.assertIsNone(app.poll())
            self.server.started.clear()
            self.server.release.clear()
            active = self.send_to("test", "attach-in-flight")
            self.assertTrue(self.server.started.wait(5))
            self.attach(url, "test", env)
            self.expect("after-restart")
            self.expect("attach-in-flight")
            self.assertEqual(self.history("test")[-1]["status"], "inProgress")
            self.server.release.set()
            self.drain(1)
            self.expect("offline-ok")
            self.assertIn(active, self.check_history("test", 3))
            print(
                "switched to another thread during execution, saw the ongoing turn finish in the native CLI"
            )
            self.send("from-cli")
            self.drain(0.35)
            self.send(bytes([13]))
            self.drain(1.5)
            self.check_history("test", 4)
            self.assertEqual(len(self.inputs), 6)
            for body in self.inputs:
                for name in self.ids:
                    self.assertEqual(f"kk-{name}-identity" in body, f"{name}-only" in body)
            print("per-thread instructions kept separate across restart and native CLI input")


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(SharedSpace("test_space"))
    raise SystemExit(not result.wasSuccessful())
