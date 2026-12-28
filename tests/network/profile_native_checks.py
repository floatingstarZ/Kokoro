"""Inspect what native Codex actually sends to an offline Responses endpoint."""

import json
import os
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from lifecycle import FakeResponses

from kokoro.codex.client import Codex
from kokoro.core import profiles
from kokoro.core.space import Space


class NativeProfiles(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "HOME": str(root),
                    "PATH": os.environ["PATH"],
                    "KOKORO_SPACES": str(root / "spaces"),
                    "KOKORO_NATIVE_HOME": str(root / "native"),
                    "NO_PROXY": "127.0.0.1,localhost",
                },
                clear=True,
            )
        )
        server = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), FakeResponses))
        self.bodies = []
        server.calls = []
        server.final = lambda body: self.bodies.append(body) or "ok"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        connect = Codex.connect

        def offline(client):
            home = Path(client.env["CODEX_HOME"])
            self.assertFalse((home / "config.toml").exists())
            origin = f"http://127.0.0.1:{server.server_port}"
            client.env.update(HTTP_PROXY=origin, HTTPS_PROXY=origin, ALL_PROXY=origin)
            client.flags.extend(["--disable", "respect_system_proxy", "--disable", "system_proxy_fallback"])
            (home / "config.toml").write_text(f'''model_provider = "offline"
[model_providers.offline]
name = "offline"
base_url = "{origin}/v1"
wire_api = "responses"
supports_websockets = false
request_max_retries = 0
stream_max_retries = 0
[projects."{client.cwd}"]
trust_level = "trusted"
''')
            connect(client)

        self.enterContext(patch.object(Codex, "connect", offline))
        self.s = Space(root)
        self.addCleanup(self.s.close)
        (self.s.home / "AGENTS.md").write_text("personal-marker")
        (self.s.home / "config.toml").write_text('developer_instructions="personal-marker"')
        (root / "AGENTS.md").write_text("project-marker")

    def send(self, name, text):
        with self.s.db:
            self.s.enqueue(text, name, "user", text, None, 0)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            self.s.tick()
            message = self.s.one("SELECT state,output FROM messages WHERE id=?", text)
            if message["state"] not in ("running", "queued", "sending"):
                self.assertEqual(tuple(message), ("completed", "ok"))
                return self.bodies[-1]
            time.sleep(0.05)
        self.fail("local Codex turn did not complete")

    def test_clean_payload(self):
        self.s.action({"action": "create", "name": "CleanTrial", "profile": "Clean"})
        for text in ("first-only", "second-only"):
            body = self.send("CleanTrial", text)
            self.assertFalse(body.get("tools"))
            self.assertFalse(body.get("instructions"))
            self.assertEqual([i.get("role") for i in body["input"]], ["user"])
            self.assertEqual(body["input"][0]["content"], [{"type": "input_text", "text": text}])
        self.assertEqual(len(self.bodies), 2)
        self.assertEqual(len(self.s.snapshot("CleanTrial")["messages"]), 2)

    def test_opt_in(self):
        for name, fields, expected in (
            ("Prompt", {"prompt": "prompt-marker"}, {"prompt-marker"}),
            ("Docs", {"project_docs": True}, {"project-marker"}),
            ("Skills", {"skills": ["kokoro-space"]}, {"kokoro-space"}),
            ("Prefs", {"preferences": True}, {"kokoro-preferences"}),
            ("Research", {"web_search": True}, set()),
        ):
            with self.subTest(name=name):
                self.s.action({"action": "create", "name": name, "profile": dict(profiles.CLEAN, **fields)})
                body = json.dumps(self.send(name, name + "-one"))
                for marker in (
                    "personal-marker",
                    "project-marker",
                    "prompt-marker",
                    "kokoro-space",
                    "kokoro-preferences",
                ):
                    self.assertEqual(body.count(marker) > 0, marker in expected, marker)
                if name == "Prompt":
                    self.assertEqual(body.count("prompt-marker"), 1)
                if name == "Research":
                    self.assertIn("Research-one", json.dumps(self.send(name, "Research-two")))
