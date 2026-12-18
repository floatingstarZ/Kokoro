"""Exercise the real browser, WebSocket, native CLI and queue in one disposable Space."""

import os
import secrets
import subprocess
import sys
import time
import unittest
from pathlib import Path

import web_checks


class Tabs(web_checks.WebLab):
    def run_browser(self, script, *, release=True):
        if release:
            self.server.release.set()
        # Require the Linux credential on both platforms.
        self.http.access = secrets.token_urlsafe(32)
        url = f"http://127.0.0.1:{self.http.server_port}"
        env = dict(os.environ, TAB_KEY=self.http.access)
        with subprocess.Popen(["node", Path(__file__).with_name(script), url], env=env) as node:
            try:
                self.until(lambda: node.poll() is not None, timeout=75)
                self.assertEqual(node.returncode, 0)
            finally:
                if node.poll() is None:
                    node.kill()

    def test_delete(self):
        self.s.action(dict(action="send", name="dev", text="hold"))
        self.until(self.server.started.is_set)
        self.s.action(dict(action="send", name="dev", text="never start"))
        self.run_browser("delete_checks.cjs", release=False)
        self.assertFalse(self.s.agents())
        self.assertFalse(self.s.terminals)
        self.assertEqual(len(self.server.inputs), 1)
        self.assertEqual(len(list(self.s.archive.root.glob(".trash/*/agent/manifest.json"))), 2)

    def test_preferences(self):
        root = self.s.skills.parent / "preferences"
        root.mkdir()
        (root / f"旧名--{self.s.agent('dev')['sid']}.md").write_text(
            "- **通用 / 工程风格** 明确：优先简单实现，减少长期维护成本。 （2026-12-18）\n"
            "- **项目 / 交付** 观察：先看可运行的原型。 （2026-12-17）\n")
        (root / ("dev--" + "f"*32 + ".md")).write_text(
            "- **通用 / 文字** 推测：保留 <img src=x> 原文。 （2026-12-16）\n")
        self.run_browser("preferences_checks.cjs")

    def test_replies(self):
        self.server.release.set()
        self.s.action(dict(action="send", name="dev", text="old-task"))
        self.until(lambda: self.done("dev", 1))
        self.server.final = lambda body: "验证完成，3 项通过。<test>"
        self.run_browser("reply_checks.cjs")
        self.assertEqual([r["body"] for r in self.s.history("dev")], ["old-task", "dev-cli"])
        self.assertEqual([r["body"] for r in self.s.history("复核")], ["first-qa", "second-qa"])

    def test_browser(self):
        self.run_browser("tabs_checks.cjs")
        for name in ("dev", "qa"):
            rows = self.s.history(name)
            self.assertEqual([r["body"] for r in rows], [name + "-cli", name + "-log"])
            self.assertTrue(self.done(name, 2))
        self.assertNotEqual(self.s.agent("dev")["thread"], self.s.agent("qa")["thread"])

    def test_reply_window(self):
        self.server.release.set()
        for i in range(5):
            self.s.action(dict(action="send", name="dev", text=f"earlier-{i}"))
        self.until(lambda: self.done("dev", 5))

        def answer(body):
            prompt = str(body["input"][-1])
            if "ask-next" in prompt:
                time.sleep(2)  # expose the running state to the ordinary Web refresh
            return "long answer\n" * 60 if "ask-long" in prompt else "offline-ok"

        self.server.final = answer
        self.run_browser("reply_window_checks.cjs")

    def test_history_scroll(self):
        self.server.release.set()

        def answer(body):
            prompt = str(body["input"][-1])
            if "ordinary-101" in prompt:
                time.sleep(3)  # let the other pages receive a running update
            return "long first reply\n" * 120 if "long-head" in prompt else "offline-ok"

        self.server.final = answer
        for i in range(1, 101):
            self.s.action(dict(action="send", name="dev", text="long-head" if i == 1 else f"ordinary-{i}"))
        self.until(lambda: self.done("dev", 100), timeout=90)
        self.run_browser("history_scroll_checks.cjs")


if __name__ == "__main__":
    names = sys.argv[1:] or ["test_browser", "test_delete", "test_preferences", "test_replies", "test_reply_window", "test_history_scroll"]
    suite = unittest.TestSuite(Tabs(name) for name in names)
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
