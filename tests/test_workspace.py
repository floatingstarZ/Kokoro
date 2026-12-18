"""Workspace discovery, upgrades and ordinary git usage, isolated from real Spaces."""

import fcntl
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kokoro import runtime
from kokoro.core.space import Space
from kokoro.web.launcher import control


class ProjectSpace(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.work = self.base / "新 project"
        self.work.mkdir()
        self.enterContext(patch.dict(os.environ, HOME=str(self.base), KOKORO_NATIVE_HOME=str(self.base / "native")))
        os.environ.pop("KOKORO_SPACES", None)
        self.enterContext(patch.object(runtime, "DATA", self.base / "data"))
        self.local = self.work / ".kokoro"

    def test_local(self):
        native = self.base / "native"
        native.mkdir()
        (native / "auth.json").write_text("synthetic")
        (native / "config.toml").write_text("")
        self.assertEqual(control(runtime.space_dir(self.work)), (None, {}))
        self.assertEqual(runtime.public_dir(self.work), self.local / "shared")
        self.assertFalse(self.local.exists())
        subprocess.run(["git", "init", "-q"], cwd=self.work, check=True)
        space = Space(self.work)
        try:
            self.assertEqual(space.archive.root, self.local / "shared")
            self.assertTrue((self.local / "state/space.sqlite").exists())
            self.assertFalse(space.home.is_relative_to(self.work))
            self.assertTrue((space.home / "auth.json").samefile(native / "auth.json"))
            self.assertFalse(list(self.local.rglob("auth.json")))
            self.assertFalse(list(self.local.rglob("config.toml")))
            self.assertFalse(list(self.local.rglob("service.json")))
            self.assertEqual(self.local.stat().st_mode & 0o077, 0)
            space.sessions.create("助手")
            (space.archive.root / "workspace/plan.md").write_text("private")
            status = subprocess.check_output(["git", "status", "--porcelain", "-uall"], cwd=self.work)
            self.assertEqual(status, b"")
        finally:
            space.close()
        alias = self.base / "alias"
        alias.symlink_to(self.work)
        self.assertEqual(runtime.public_dir(alias), self.local / "shared")
        other = self.work / "other"
        other.mkdir()
        space = Space(other)
        try:
            self.assertFalse(space.agents())
            self.assertEqual(space.archive.root, other / ".kokoro/shared")
        finally:
            space.close()

    def test_external_override(self):
        root = self.base / "external"
        os.environ["KOKORO_SPACES"] = str(root)
        space = Space(self.work)
        try:
            self.assertEqual(space.archive.root.parent, root / "public")
            self.assertEqual(space.home.parent.parent, root)
            self.assertFalse(self.local.exists())
        finally:
            space.close()

    def test_existing_directory(self):
        self.local.symlink_to(self.base)
        with self.assertRaisesRegex(ValueError, "符号链接"):
            runtime.prepare_workspace(self.work)
        self.local.unlink()
        self.local.mkdir()
        (self.local / "file").write_text("mine")
        with self.assertRaisesRegex(ValueError, "标识"):
            runtime.prepare_workspace(self.work)
        self.assertEqual((self.local / "file").read_text(), "mine")

    def test_legacy_upgrade(self):
        root, archive = runtime.legacy_paths(self.work)
        # Seed the v0.12 layout with the current schema, without writing credentials.
        with patch("kokoro.core.space.prepare_workspace", return_value=root):
            space = Space(self.work)
            try:
                self.assertEqual(space.archive.root, archive)
                sid = space.sessions.create("原会话")["sid"]
                space.action(dict(action="pin", sid=sid, pinned=True))
                space.action(dict(action="timer", name="原会话", text="later", seconds=900, count=2))
                (archive / "workspace/result").write_text("old")
                (space.home / "sessions").mkdir()
                (space.home / "sessions/sample").hardlink_to(archive / "workspace/result")
                (space.home / "auth.json").write_text("private")
            finally:
                space.close()
        with (root / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                runtime.prepare_workspace(self.work)
        self.assertFalse(self.local.exists())
        with patch("kokoro.runtime.shutil.copytree", side_effect=OSError("no space")):
            with self.assertRaisesRegex(OSError, "no space"):
                runtime.prepare_workspace(self.work)
        self.assertFalse(self.local.exists())
        self.assertFalse((root / "migrated").exists())
        space = Space(self.work)
        try:
            self.assertTrue(space.by_sid(sid)["pinned"])
            self.assertEqual(space.one("SELECT remaining FROM timers")["remaining"], 2)
            self.assertFalse(list(self.local.rglob("auth.json")))
            new = self.local / "shared/workspace/result"
            self.assertTrue(new.samefile(self.local / "state/sessions/sample"))
            self.assertEqual(new.read_text(), "old")
            new.write_text("new")
            self.assertEqual((archive / "workspace/result").read_text(), "old")
        finally:
            space.close()
        self.work.rename(self.base / "moved")
        self.work.mkdir()
        self.assertEqual(runtime.public_dir(self.work), self.local / "shared")
        space = Space(self.work)
        try:
            self.assertFalse(space.agents())
        finally:
            space.close()


if __name__ == "__main__":
    unittest.main()
