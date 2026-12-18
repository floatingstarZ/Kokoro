from __future__ import annotations

import unittest
import json
import os
import tempfile
from pathlib import Path

from tui_wrapper import PyteTerminalScreen, discover_sessions
from web_terminal import build_codex_command


class PyteTerminalScreenTests(unittest.TestCase):
    def test_web_resume_uses_native_subcommand(self) -> None:
        self.assertEqual(build_codex_command("codex"), ["codex", "--yolo"])
        self.assertEqual(build_codex_command("codex", resume_id="abc"), ["codex", "--yolo", "resume", "abc"])
        self.assertEqual(build_codex_command("codex", fork_id="abc"), ["codex", "--yolo", "fork", "abc"])

    def test_cursor_and_truecolor(self) -> None:
        screen = PyteTerminalScreen(8, 2)
        screen.feed("hello\x1b[2;1H\x1b[38;2;12;34;56;48;2;200;210;220mworld")
        rendered = screen.rich_text().plain
        self.assertIn("hello", rendered)
        self.assertIn("world", rendered)
        cell = screen.screen.buffer[1][0]
        self.assertEqual(cell.fg, "0c2238")
        self.assertEqual(cell.bg, "c8d2dc")

    def test_discover_sessions_uses_metadata_and_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary) / "codex"
            path = home / "sessions" / "2026" / "11" / "14"
            path.mkdir(parents=True)
            record = {"type": "session_meta", "payload": {"session_id": "s1", "cwd": temporary, "originator": "codex-tui"}}
            (path / "rollout.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
            old = os.environ.get("CODEX_HOME")
            os.environ["CODEX_HOME"] = str(home)
            try:
                found = discover_sessions(Path(temporary))
                self.assertEqual([item.session_id for item in found], ["s1"])
                self.assertEqual(discover_sessions(Path(temporary) / "other"), [])
            finally:
                if old is None: os.environ.pop("CODEX_HOME", None)
                else: os.environ["CODEX_HOME"] = old


if __name__ == "__main__":
    unittest.main()
