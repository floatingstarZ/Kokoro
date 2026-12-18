from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from storage_manager import StorageManager
from web_terminal import SessionManager


class StorageTests(unittest.TestCase):
    def test_backup_and_load_round_trip_native_sessions_and_capture(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "source"
            target = Path(temporary) / "target"
            first = StorageManager(source, config_path=source / "config.json")
            session_file = first.paths.sessions / "2026" / "11" / "sample.jsonl"
            session_file.parent.mkdir(parents=True)
            session_file.write_text('{"type":"session_meta"}\n', encoding="utf-8")
            capture = first.paths.captures / "web-test"
            capture.mkdir(parents=True)
            (capture / "output.bin").write_bytes(b"ansi")
            archive = first.backup("roundtrip")["path"]

            second = StorageManager(target, config_path=target / "config.json")
            result = second.load(archive)
            self.assertEqual(result["restored_sessions"], 1)
            self.assertTrue((second.paths.sessions / "2026" / "11" / "sample.jsonl").exists())
            self.assertTrue((second.paths.captures / "web-test" / "output.bin").exists())

    def test_native_pty_writes_capture_and_index(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fake = root / "fake-codex"
            fake.write_text("#!/bin/sh\nprintf 'ready\\n'\nsleep 10\n", encoding="utf-8")
            fake.chmod(0o755)
            storage = StorageManager(root / "portable", config_path=root / "config.json")
            manager = SessionManager(codex=str(fake), storage=storage)
            session = manager.create(root, name="capture smoke")
            deadline = time.monotonic() + 1.5
            while session.to_dict()["bytes"] == 0 and time.monotonic() < deadline:
                time.sleep(0.05)
            manager.stop(session.session_id)
            time.sleep(0.3)
            manager.close()
            capture = storage.paths.captures / session.session_id
            self.assertTrue((capture / "output.bin").exists())
            self.assertIn(b"ready", (capture / "output.bin").read_bytes())
            self.assertTrue(storage.paths.database.exists())


if __name__ == "__main__":
    unittest.main()
