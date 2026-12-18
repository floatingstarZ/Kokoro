from pathlib import Path
import os
import sys
import unittest
import tempfile
import subprocess
import base64

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from session_store import SessionStore  # noqa: E402


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.work = self.root / "test workspace"
        self.work.mkdir()
        self.store = SessionStore(self.root / "sessions")
        self.config_path = ROOT / "config/kokoro.toml"
        self.env = dict(
            os.environ,
            KOKORO_NATIVE_HOME=str(self.root / "home"),
            KOKORO_BACKEND="cli",
            KOKORO_CODEX=str(ROOT / "tests/mock_codex.py"),
            KOKORO_SESSION_ROOT=str(self.store.root),
        )

    def call(self, *args, entry="cli_start.sh"):
        return subprocess.run(
            [str(ROOT / entry), *args],
            cwd=self.work,
            env=self.env,
            text=True,
            capture_output=True,
            check=True,
            timeout=10,
        )


class Remote:
    def __init__(self, ep, sid):
        self.ep = ep
        opened = ep.call("open", sid=sid, width=100, rows=24, arguments=[], timeout=8)
        self.args = dict(sid=sid, lease=opened["lease"], epoch=opened["snapshot"]["epoch"])

    def send(self, data):
        self.ep.call("input", **self.args, data=base64.b64encode(data).decode())

    def close(self):
        self.ep.call("detach", **self.args)
