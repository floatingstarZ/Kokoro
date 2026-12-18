from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from control_plane import ControlPlane
from storage_manager import StorageManager
from web_terminal import SessionManager


class ControlPlaneTests(unittest.TestCase):
    def test_primary_memory_and_approval_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            control = ControlPlane(Path(temporary))
            self.assertEqual(len(control.profiles()), 3)
            profile = control.create_profile(name="Test role", workspace=temporary, mode="Think")
            control.set_primary(profile["id"])
            self.assertTrue(control.profile(profile["id"])["primary"])
            memory = control.add_memory(profile["id"], "Always show evidence")
            self.assertEqual(control.profile(profile["id"])["memory"][0]["id"], memory["id"])
            approval = control.create_approval(session_id="web-test", title="Review diff", summary="Approve the change")
            self.assertEqual(control.to_dict()["pending_approvals"], 1)
            self.assertEqual(control.decide_approval(approval["id"], "approved")["status"], "approved")
            self.assertEqual(control.to_dict()["pending_approvals"], 0)

    def test_profile_mode_and_redirect_are_bound_to_native_pty(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fake = root / "fake-codex"
            fake.write_text("#!/bin/sh\nprintf 'ready\\n'\nsleep 5\n", encoding="utf-8")
            fake.chmod(0o755)
            storage = StorageManager(root / "portable", config_path=root / "config.json")
            manager = SessionManager(codex=str(fake), storage=storage)
            profile = manager.control.create_profile(name="Test role", workspace=str(root), mode="Think")
            session = manager.create(root, profile_id=profile["id"])
            deadline = time.monotonic() + 1.0
            while session.to_dict()["bytes"] == 0 and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertEqual(session.to_dict()["profile_id"], profile["id"])
            self.assertEqual(session.to_dict()["mode"], "Think")
            self.assertEqual(manager.set_mode(session.session_id, "DeepSearch")["mode"], "DeepSearch")
            manager.interject(session.session_id, "redirect")
            manager.stop(session.session_id)
            time.sleep(0.2)
            manager.close()


if __name__ == "__main__":
    unittest.main()
