"""Run the real Web daemon from a disposable source copy and local Git repository."""

import os
import py_compile
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from lifecycle import Lifecycle

from kokoro.web.build import ROOT, backend_files
from kokoro.web.server import WEB_FILES


class VersionCheck(Lifecycle):
    def copy_source(self):
        root = self.work / "repo"
        paths = set(backend_files()) | {p.relative_to(ROOT) for p in WEB_FILES.values()}
        paths.update([Path("shared/AGENTS.md"), Path("src/kokoro/web/launcher.py")])
        for path in paths:
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / path, root / path)
        project = self.work / "project"
        project.mkdir()
        return root, project

    def test_symlinked_checkout(self):
        from kokoro.core import space

        alias = self.work / "checkout"
        alias.symlink_to(ROOT, target_is_directory=True)
        module = Path("src/kokoro/core/space.py")
        with patch.object(space, "__file__", str(alias / module)):
            self.assertIn(module, backend_files())

    def test_stale_bytecode(self):
        from kokoro.tui.attach import api_client

        root, project = self.copy_source()
        shutil.copy(ROOT / "nightly.sh", root)
        (root / "nightly").mkdir(exist_ok=True)
        (root / "nightly/.venv").symlink_to(ROOT / "nightly/.venv")
        env = dict(os.environ, **self.env, KOKORO_SPACES=str(self.work / "spaces"))
        env.pop("PYTHONPYCACHEPREFIX", None)
        python = root / "nightly/.venv/bin/python"
        src = root / "src/kokoro/core/space.py"
        original = src.read_bytes()
        # Pin the timestamp so the collision is independent of test speed.
        src.write_bytes(original.replace(b"agent_limit = 20", b"agent_limit = 18"))
        stamp = src.stat().st_mtime_ns
        with patch.object(sys, "pycache_prefix", None):
            cache = Path(py_compile.compile(
                str(src), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP
            ))
        stale = cache.read_bytes()
        src.write_bytes(original)
        os.utime(src, ns=(stamp, stamp))
        control = subprocess.check_output(
            [python, "-B", "-c", "from kokoro.core import space; print(space.Space.agent_limit)"],
            cwd=root / "src", env=env, text=True, timeout=10)
        self.assertEqual(control.strip(), "18")

        def web(action):
            return subprocess.check_output(
                [root / "nightly.sh", "web", action, "-C", project, "--port", "0"],
                env=env, text=True, timeout=15).strip()

        for _ in range(2):
            try:
                api = api_client(web("start"), project)
                self.assertEqual(api("state")["agent_limit"], 20)
                self.assertTrue(api("web-version")["backend_match"])
            finally:
                web("stop")
            self.assertEqual(cache.read_bytes(), stale)

    def test_browser(self):
        root, project = self.copy_source()
        self.server.release.set()
        env = dict({k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
                   **self.env, KOKORO_SPACES=str(self.work / "spaces"),
                   TEST_PYTHON=sys.executable, TEST_REPO=str(root), TEST_PROJECT=str(project),
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        try:
            subprocess.run(["node", Path(__file__).with_suffix(".cjs")], env=env, check=True, timeout=90)
        finally:
            subprocess.run([sys.executable, "-B", Path(__file__).resolve().parents[2] / "src/kokoro_web.py",
                            "stop", "-C", project], env=env, timeout=15, check=True)


if __name__ == "__main__":
    names = sys.argv[1:] or ["test_symlinked_checkout", "test_stale_bytecode", "test_browser"]
    suite = unittest.TestSuite(VersionCheck(name) for name in names)
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
