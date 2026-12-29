"""Exercise the normal project launcher without connecting to a real Space."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from urllib.request import ProxyHandler, build_opener

from kokoro.runtime import MODULES, WEB_VERSION
from kokoro.tui.attach import api_client


class LocalCode(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.a, self.b = self.base / "项目 A", self.base / "B"
        self.a.mkdir()
        self.b.mkdir()
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.base), KOKORO_NO_BROWSER="1",
                        KOKORO_NATIVE_HOME=str(self.base / "empty"), LANG="en_US.UTF-8")
        self.code = self.a / ".kokoro/code"

    def web(self, project, command, *options, check=True):
        return subprocess.run(
            [sys.executable, "-B", MODULES / "kokoro_web.py", command, "-C", project, *options],
            env=self.env, capture_output=True, text=True, timeout=20, check=check,
        )

    def start(self, project, *options):
        url = self.web(project, "start", "--port", "0", *options).stdout.strip()
        self.addCleanup(self.web, project, "stop")
        return url, api_client(url, project)

    def test_tutorial_start_open_and_restart(self):
        url, api = self.start(self.a, "--tutorial")
        if sys.platform.startswith("linux"):
            self.assertIn("/#key=", url)
        self.assertEqual(self.web(self.a, "status").stdout.strip(), url)
        self.assertEqual(self.web(self.a, "open", "--tutorial", "--port", "0").stdout.strip(), url)
        agent, = api("list")["agents"]
        self.assertEqual(agent["name"], "Tutorial")
        self.assertEqual(agent["profile"]["name"], "Tutorial")
        self.assertIsNone(agent["thread"])
        self.assertFalse(api("read", sid=agent["sid"]))
        self.assertFalse(api("list")["timers"])
        self.web(self.a, "stop")
        _, restarted = self.start(self.a, "--tutorial")
        self.assertEqual(restarted("list")["agents"], [agent])
        self.assertFalse(restarted("read", sid=agent["sid"]))

    def test_tutorial_skips_existing_sessions(self):
        for project, name in ((self.a, "Alice"), (self.b, "Tutorial")):
            with self.subTest(name=name):
                url, api = self.start(project)
                original = api("create", name=name)
                if name == "Tutorial":
                    api("close", name=name, sid=original["sid"])
                before = api("list")["agents"]
                self.assertEqual(self.web(project, "start", "--tutorial").stdout.strip(), url)
                self.assertEqual(api("list")["agents"], before)
                self.assertIsNone(before[0]["profile"])

    def test_tutorial_rejects_old_service_and_old_local_launcher(self):
        self.start(self.a)
        self.web(self.a, "stop")
        web = self.code / "src/kokoro/web"
        server = web / "server.py"
        server.write_text(server.read_text().replace('"supports_tutorial": True,', ''))
        _, api = self.start(self.a)
        result = self.web(self.a, "open", "--tutorial", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)
        self.assertIn("--global", result.stderr)
        self.assertFalse(api("list")["agents"])
        self.web(self.a, "stop")
        launcher = web / "launcher.py"
        launcher.write_text(launcher.read_text().replace('p.add_argument("--tutorial"', 'p.add_argument("--old"'))
        result = self.web(self.a, "start", "--tutorial", "--port", "0", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)
        self.assertIn("--tutorial", result.stderr)

    def test_isolation(self):
        url, first = self.start(self.a)
        _, other = self.start(self.b)
        self.assertIn(str(self.code), self.web(self.a, "open").stdout)
        sid = first("create", name="样本")["sid"]
        self.assertFalse(other("list")["agents"])
        self.assertTrue((self.code / "shared/skills/kokoro-space/scripts/peers.py").is_file())
        skill = self.code / "shared/skills/kokoro-space"
        for name in ("sessions", "team", "chat", "roles", "events"):
            doc = f"references/{name}.md"
            self.assertIn(doc, (skill / "SKILL.md").read_text())
            self.assertTrue((skill / doc).is_file())
        self.assertTrue((self.code / "src/kokoro/tui/tui.tcss").is_file())
        for name in ("preferences", "sessions", "auth.json", "service.json", ".venv", "__pycache__"):
            self.assertFalse(list(self.code.rglob(name)))
        # A static edit is visible on the next request. A backend edit needs a restart.
        page = self.code / "src/kokoro/web/static/index.html"
        page.write_text(page.read_text() + "<!-- local-page -->")
        opener = build_opener(ProxyHandler({}))
        with opener.open(url.split("/#")[0] + "/", timeout=5) as response:
            self.assertIn(b"local-page", response.read())
        runtime = self.code / "src/kokoro/runtime.py"
        runtime.write_text(runtime.read_text() + '\nWEB_VERSION = "local-test"\n')
        self.assertFalse(first("web-version")["backend_match"])
        self.web(self.a, "stop")
        _, changed = self.start(self.a)
        self.assertEqual(changed("web-version")["version"], "local-test")
        self.assertEqual(changed("list")["agents"][0]["sid"], sid)
        self.assertEqual(other("web-version")["version"], WEB_VERSION)
        self.assertTrue(other("web-version")["backend_match"])
        self.assertNotIn("local-test", (MODULES / "kokoro/runtime.py").read_text())
        # Control and recovery commands must work even with broken local Python.
        runtime.write_text("broken = ")
        self.web(self.a, "stop")
        _, recovered = self.start(self.a, "--global")
        self.assertEqual(recovered("web-version")["version"], WEB_VERSION)
        self.assertEqual(recovered("list")["agents"][0]["sid"], sid)
        self.assertEqual(runtime.read_text(), "broken = ")

    def test_copied_code(self):
        self.start(self.a)
        self.web(self.a, "stop")
        shutil.copytree(self.a / ".kokoro", self.b / ".kokoro")
        entry = self.b / ".kokoro/code/src/kokoro_web.py"
        probe = self.b / "executed"
        entry.write_text(f'from pathlib import Path\nPath({str(probe)!r}).touch()\n' + entry.read_text())
        result = self.web(self.b, "start", "--port", "0", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--local", result.stderr)
        self.assertFalse(probe.exists())
        self.start(self.b, "--local")
        self.assertTrue(probe.exists())
        self.web(self.b, "stop")
        self.start(self.b)

    def test_no_install_on_query_or_custom_space(self):
        for action in ("path", "status", "agents", "stop"):
            self.web(self.a, action)
        self.assertFalse(self.code.parent.exists())
        self.env["KOKORO_SPACES"] = str(self.base / "custom")
        self.start(self.a)
        self.assertFalse(self.code.parent.exists())


if __name__ == "__main__":
    unittest.main()
