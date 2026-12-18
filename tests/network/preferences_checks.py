"""Real Codex threads, simulated model, temporary shared preference directory."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import web_checks


class Preferences(web_checks.WebLab):
    def setUp(self):
        super().setUp()
        self.skills = self.s.skills
        skill = "kokoro-preferences"
        shutil.copytree(web_checks.PROJECT / "shared/skills" / skill, self.skills / skill)
        self.server.script = self.skills / skill / "scripts/preferences.py"
        self.root = self.skills.parent / "preferences"

    def run_skill(self, thread, *args, ok=True):
        env = dict(os.environ, KOKORO_PORT=str(self.http.server_port), CODEX_THREAD_ID=thread)
        result = subprocess.run([sys.executable, "-B", self.server.script, *args],
                                env=env, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout.strip()

    def hold(self, name):
        self.s.action(dict(action="send", name=name, text="hold"))
        self.until(lambda: self.s.history(name)[-1]["state"] == "running")
        return self.s.agent(name)["thread"]

    def test_roles(self):
        s = self.s
        self.server.release.set()
        s.sessions.create("reader", owner_sid=s.agent("dev")["sid"])
        self.server.plan = {"write-note": ["set", "通用 / 结构", "单一入口"],
                            "read-note": ["find", "结构"]}
        s.action(dict(action="send", name="dev", text="write-note"))
        self.until(lambda: self.done("dev", 1))
        path, = self.root.glob("*.md")
        self.assertIn("单一入口", path.read_text())
        self.assertIn("kokoro-preferences/SKILL.md", self.server.inputs[0])
        s.action(dict(action="send", name="reader", text="read-note"))
        self.until(lambda: self.done("reader", 1))
        items = json.loads(self.server.inputs[-1])["input"]
        self.assertTrue(any("单一入口" in item.get("output", "") for item in items))
        self.assertIn("kokoro-preferences", s.thread_options("reader")["developerInstructions"])
        self.server.plan = {"首次对齐": ["set", "项目 / 验收", "要证据"]}
        s.action(dict(action="decision", sid=s.agent("dev")["sid"], name="lead",
                      goal=dict(objective="verify", count=1)))
        self.until(lambda: self.done("lead", 1))
        self.assertIn("kokoro-preferences", s.thread_options("lead")["developerInstructions"])
        self.assertIn("要证据", next(self.root.glob("lead--*.md")).read_text())
        self.assertNotIn("要证据", path.read_text())
        self.assertEqual(s.snapshot("lead")["goal"]["accepted"], [])

    def test_cross_space(self):
        self.run_skill("no-thread", "set", "风格", "拒绝", ok=False)
        self.assertFalse(self.root.exists())
        tid = self.hold("dev")
        first = self.run_skill(tid, "set", "风格", "简洁")
        self.server.release.set()
        self.until(lambda: self.done("dev", 1))
        self.s.close()
        other = self.work / "another-project"
        other.mkdir()
        self.s = self.http.space = web_checks.Space(other, self.http.server_port)
        self.s.skills = self.skills
        self.s.sessions.create("dev")
        self.server.release.clear()
        tid = self.hold("dev")
        self.assertIn("简洁", self.run_skill(tid, "find", "风格"))
        self.assertNotIn("简洁", self.run_skill(tid, "mine"))
        second = self.run_skill(tid, "set", "风格", "新选择")
        self.assertNotEqual(first, second)
        self.assertNotIn("新选择", Path(first).read_text())
        self.assertEqual(len(list(self.root.glob("*.md"))), 2)
        self.server.release.set()

    def test_identity(self):
        s = self.s
        tid = self.hold("dev")
        path = self.run_skill(tid, "set", "界面", "先看草图")
        self.server.release.set()
        self.until(lambda: self.done("dev", 1))
        sid = s.agent("dev")["sid"]
        s.sessions.rename(sid, "renamed")
        s.action(dict(action="fork", sid=sid, name="renamed", new_name="branch"))
        self.server.release.clear()
        fork = self.hold("branch")
        self.assertNotIn("草图", self.run_skill(fork, "mine"))
        self.assertNotEqual(path, self.run_skill(fork, "set", "界面", "新方案"))
        self.server.release.set()
        self.until(lambda: s.history("branch")[-1]["state"] == "completed")
        s.close()
        self.start_space()
        self.server.release.clear()
        resumed = self.hold("renamed")
        self.assertEqual(tid, resumed)
        self.assertEqual(path, self.run_skill(tid, "set", "界面", "先看原型"))
        self.assertNotIn("草图", Path(path).read_text())
        self.assertIn("原型", Path(path).read_text())
        self.run_skill(tid, "forget", "界面")
        self.run_skill(fork, "set", "界面", "过期线程", ok=False)
        self.assertEqual(Path(path).read_text(), "")
        self.assertIn("新方案", self.run_skill(tid, "find", "界面"))
        self.server.release.set()

    def test_parallel_and_invalid(self):
        tid = self.hold("dev")
        with ThreadPoolExecutor(max_workers=5) as pool:
            paths = list(pool.map(lambda i: self.run_skill(tid, "set", str(i), "value"), range(5)))
        self.assertEqual(len(set(paths)), 1)
        path = Path(paths[0])
        self.assertEqual(len(path.read_text().splitlines()), 5)
        self.run_skill(tid, "set", "1", "x\ny", ok=False)
        self.run_skill(tid, "forget", "missing", ok=False)
        saved = path.rename(self.work / "backup")
        path.symlink_to(saved)
        self.run_skill(tid, "set", "1", "oops", ok=False)
        self.assertEqual(self.run_skill(tid, "find", "value"), "")
        self.assertEqual(len(saved.read_text().splitlines()), 5)
        self.server.release.set()

    def test_web_notes(self):
        from urllib.error import HTTPError
        from kokoro.tui.attach import api_client
        from kokoro.web.server import browser_url

        url = f"http://127.0.0.1:{self.http.server_port}"
        self.http.access = "test-only"
        with self.assertRaises(HTTPError) as rejected:
            api_client(url, self.work)("preferences")
        self.assertEqual(rejected.exception.code, 403)
        api = api_client(browser_url(url, self.http.access), self.work)
        self.assertEqual(api("preferences"), dict(notes=[], skipped=0))
        tid = self.hold("dev")
        path = Path(self.run_skill(tid, "set", "主题", "共享取舍"))
        secret = self.root / "private.md"
        secret.write_text("不要公开")
        (self.root / ("fake--" + "a"*32 + ".md")).symlink_to(secret)
        (self.root / ("fake--" + "b"*32 + ".md")).hardlink_to(secret)
        (self.root / ("fake--" + "c"*32 + ".md")).write_bytes(b"\xff")
        result = api("preferences", path=str(secret))
        self.assertEqual(result["skipped"], 3)
        self.assertEqual(result["notes"], [dict(name="dev", sid=self.s.agent("dev")["sid"],
                                               lines=path.read_text().splitlines())])
        self.run_skill(tid, "forget", "主题")
        self.assertEqual(api("preferences")["notes"], [])
        self.server.release.set()


if __name__ == "__main__":
    names = sys.argv[1:] or [n for n in Preferences.__dict__ if n.startswith("test_")]
    suite = unittest.TestSuite(Preferences(name) for name in names)
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
