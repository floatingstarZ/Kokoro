"""App + desktop protocol with no broker, device, or project access. Needs .[phone]."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch
import uuid
import zlib

from kokoro.web.android import Devices, project_api, relay_config
from kokoro.web.phone import encode


class Android(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "devices.sqlite"
        self.relay = dict(endpoint="wss://example.invalid/mqtt", user="test", password="fake")
        self.api = Mock()
        self.dial = Mock()
        self.device = str(uuid.uuid4())
        self.start()
        self.manager.action("pair")
        self.link = self.manager.link

    def start(self):
        self.manager = Devices(self.db, self.relay, self.api, self.dial)

    def tearDown(self):
        self.manager.close()

    def request(self, action, **args):
        iv = os.urandom(12)
        data = dict(action=action, device=self.device, sent=int(time.time()), sid="a") | args
        packet = iv + self.link.rx.encrypt(iv, encode(data), None)
        self.last = packet
        answer = self.manager.link.exchange(packet)
        if answer is None:
            return None
        return json.loads(zlib.decompress(self.link.tx.decrypt(iv, answer, None)))

    def test_one_device(self):
        self.assertTrue(self.manager.snapshot()["qr"].startswith("data:image/png;base64,"))
        self.assertIn("error", self.request("list"))
        self.assertTrue(self.request("pair")["ok"])
        self.assertFalse(self.manager.snapshot()["qr"])
        self.assertIn("error", self.request("pair", device=str(uuid.uuid4())))
        with self.assertRaises(ValueError):
            self.manager.action("pair")
        self.api.assert_not_called()

    def test_first_screen(self):
        self.api.return_value = dict(agents=[dict(name="A", sid="a", closed_at=None)], messages=[])
        data = self.request("pair", home=True)["home"]
        self.assertEqual(data["initial_sid"], "a")
        self.assertEqual(data["messages"], [])
        self.assertFalse(data["writable"])

    def test_expiration_and_rotation(self):
        self.manager.deadline = 0
        self.assertFalse(self.manager.snapshot()["qr"])
        self.assertIn("error", self.request("pair"))
        self.manager.action("pair")
        self.assertIsNone(self.request("pair"))
        self.api.assert_not_called()

    def test_write_gate(self):
        self.request("pair")
        for action in ["send", "goal-pause", "goal-resume"]:
            self.assertIn("只读", self.request(action)["error"])
        self.api.assert_not_called()
        self.manager.action("write")
        self.assertTrue(self.request("send", request_id="a"*32, text="test")["ok"])
        self.manager.action("readonly")
        self.assertIn("error", self.request("goal-resume"))
        self.api.assert_called_once()

    def test_pause_resume_revoke(self):
        self.request("pair")
        self.manager.action("pause")
        for action in ["list", "pair", "state", "send"]:
            self.assertIn("暂停", self.request(action)["error"])
        self.manager.close()
        self.start()
        self.assertEqual(self.manager.snapshot()["status"], "paused")
        self.manager.action("resume")
        self.assertTrue(self.request("pair")["ok"])
        self.manager.action("revoke")
        self.manager.close()
        self.start()
        self.assertEqual(self.manager.snapshot()["status"], "revoked")
        self.assertIsNone(self.manager.link)
        self.manager.action("pair")
        self.assertIsNone(self.request("pair"))
        self.api.assert_not_called()

    def test_restart_delivery(self):
        self.request("pair")
        self.manager.action("write")
        self.request("send", text="test", request_id="a"*32)
        self.manager.close()
        self.start()
        self.assertIsNone(self.manager.link.exchange(self.last))
        self.api.assert_called_once()

    def test_rediscover_web_without_resending(self):
        root = self.db.parent
        record = root / "service.json"
        record.touch()
        old, new = Mock(side_effect=ConnectionError), Mock(return_value={"ok": True})
        with patch("kokoro.web.android.control", side_effect=[("old", {"runner": True}), ("new", {"runner": True})]), \
                patch("kokoro.web.android.api_client", side_effect=[old, new]):
            api = project_api(root, root)
            with self.assertRaises(ConnectionError):
                api("send", sid="a")
            os.utime(record, (1000, 1000))
            self.assertTrue(api("list")["ok"])
            old.assert_called_once_with("send", sid="a")
            new.assert_called_once_with("list")

    def test_private_profile(self):
        profile = self.db.with_suffix(".json")
        profile.write_text(json.dumps(self.relay))
        profile.chmod(0o644)
        with self.assertRaises(ValueError):
            relay_config(profile)
        profile.chmod(0o600)
        self.assertEqual(relay_config(profile), self.relay)
        profile.write_text(json.dumps(dict(self.relay, loopback_port=1234)))
        self.assertEqual(relay_config(profile)["loopback_port"], 1234)
        profile.write_text(json.dumps(dict(self.relay, password="")))
        with self.assertRaises(ValueError):
            relay_config(profile)


if __name__ == "__main__":
    unittest.main()
