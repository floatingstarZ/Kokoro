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

    def test_clean_native_request_and_retained_context(self):
        self.s.action({"action": "create", "name": "Native", "profile": "Clean"})
        body = self.send("Native", "native-first")
        tid = self.s.agent("Native")["thread"]
        self.assertEqual(body["model"], "gpt-6.3-astra")
        self.assertEqual(body["reasoning"]["effort"], "high")
        text = json.dumps(body, ensure_ascii=False)
        self.assertIn("You are Codex", text)
        self.assertIn("tools.exec_command", text)
        self.assertIn("danger-full-access", text)
        self.assertIn("<skills_instructions>", text)
        for marker in (
            "project-marker",
            "personal-marker",
            "kokoro_memory",
            "kokoro-space",
            "kokoro-preferences",
        ):
            self.assertNotIn(marker, text)
        followup = self.send("Native", "native-next")
        self.assertEqual(tid, self.s.agent("Native")["thread"])
        self.assertIn("native-first", json.dumps(followup))
        self.s.action({"action": "create", "name": "Separate", "profile": "Clean"})
        self.assertNotIn(
            "native-first", json.dumps(self.send("Separate", "independent"))
        )

    def test_clean_live_search_with_hosted_search_model(self):
        profile = dict(profiles.CLEAN, model="gpt-5.4")
        self.s.action({"action": "create", "name": "Live", "profile": profile})
        body = self.send("Live", "search-enabled")
        search = next(
            tool for tool in body["tools"] if tool["type"].startswith("web_search")
        )
        self.assertTrue(search["external_web_access"])

    def test_tool_free_payload(self):
        self.s.action(
            {"action": "create", "name": "CleanTrial", "profile": profiles.TOOL_FREE}
        )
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

    def test_tutorial_waits_for_questions_and_only_replays_dialogue(self):
        self.s.action({"action": "tutorial"})
        self.s.tick()
        self.assertFalse(self.bodies or self.s.client or self.s.experiments)
        self.send("Tutorial", "tutorial-first")
        body = self.send("Tutorial", "tutorial-next")
        self.assertEqual(len(self.bodies), 2)
        self.assertFalse(body.get("tools") or any(i.get("tools") for i in body["input"]))
        text = json.dumps(body, ensure_ascii=False)
        self.assertIn("tutorial-first", text)
        self.assertIn("Tutorial", text)
        for marker in ("project-marker", "personal-marker", "kokoro-preferences", "kokoro-space/SKILL.md"):
            self.assertNotIn(marker, text)

    def test_retain_without_tools(self):
        profile = dict(
            profiles.TOOL_FREE,
            history="retain",
            tools="none",
            replay_limit=1,
            developer_instructions="trial-developer",
        )
        self.s.action(dict(action="create", name="Retain", profile=profile))
        self.send("Retain", "past-user")
        first = self.s.agent("Retain")["thread"]
        self.s.action(dict(action="create", name="Other", profile="Clean"))
        self.send("Other", "other-user")
        body = self.send("Retain", "now-user")
        self.assertNotEqual(first, self.s.agent("Retain")["thread"])
        self.assertFalse(body.get("tools") or any(i.get("tools") for i in body["input"]))
        self.assertNotIn("other-user", json.dumps(body))
        dialogue = [i for i in body["input"] if i.get("role") in ("user", "assistant")]
        self.assertEqual([i["role"] for i in dialogue], ["user", "assistant", "user"])
        self.assertEqual([i["content"][0]["text"] for i in dialogue], ["past-user", "ok", "now-user"])
        self.assertEqual(json.dumps(body).count("trial-developer"), 1)

        latest = self.send("Retain", "last-user")
        self.assertNotIn("past-user", json.dumps(latest))
        self.assertIn("now-user", json.dumps(latest))

    def test_fresh_with_native_search(self):
        profile = dict(
            profiles.RESEARCH,
            tools="native",
            history="fresh",
            web_search_mode="cached",
            model_verbosity="high",
            summary="detailed",
        )
        self.s.action(dict(action="create", name="Fresh", profile=profile))
        self.send("Fresh", "fresh-before")
        first = self.s.agent("Fresh")["thread"]
        body = self.send("Fresh", "fresh-after")
        self.assertNotEqual(first, self.s.agent("Fresh")["thread"])
        self.assertNotIn("fresh-before", json.dumps(body))
        self.assertTrue(body.get("tools") or any(i.get("tools") for i in body["input"]))
        self.assertEqual(body["reasoning"]["summary"], "detailed")
        self.assertEqual(body["text"]["verbosity"], "high")

    def test_native_search_mode_and_output_schema(self):
        schema = {
            "type": "object",
            "properties": {"answer": {"type": "string"}},
            "required": ["answer"],
            "additionalProperties": False,
        }
        profile = dict(
            profiles.RESEARCH,
            model="gpt-5.4",
            history="fresh",
            web_search_mode="cached",
            output_schema=json.dumps(schema),
        )
        self.s.action(dict(action="create", name="Search", profile=profile))
        body = self.send("Search", "query")
        search = next(tool for tool in body["tools"] if tool["type"].startswith("web_search"))
        self.assertIs(search["external_web_access"], False)
        self.assertEqual(body["text"]["format"]["schema"], schema)
