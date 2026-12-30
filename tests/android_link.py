"""App + desktop protocol with no broker, device, or project access. Needs .[phone]."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch
import uuid
import zlib

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from kokoro.web.android import Devices, TRIAL, project_api, relay_config
from kokoro.web.phone import encode


class Accounts(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.sqlite"
        self.api = Mock()
        self.device = str(uuid.uuid4())
        self.manager = self.start()

    def start(self):
        self.dial = Mock()
        return Devices(self.path, dict(endpoint=TRIAL), self.api, self.dial)

    def tearDown(self):
        self.manager.close()
        self.api.assert_not_called()

    def issue(self):
        credentials = self.manager.create_account("test123")
        password = credentials["password"]
        self.assertNotIn(password.encode(), self.path.read_bytes())
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("password", self.manager.snapshot())
        self.assertEqual(self.manager.login.channel, "kokoro/login/" + hashlib.sha256(b"test123").hexdigest())
        keys = hashlib.pbkdf2_hmac("sha256", password.encode(), b"kokoro-login-v1/test123", 600_000, 64)
        self.tx, self.rx = AESGCM(keys[:32]), AESGCM(keys[32:])

    def packet(self, **extras):
        iv = os.urandom(12)
        body = dict(device=self.device, sent=int(time.time()), action="login") | extras
        return iv + self.tx.encrypt(iv, encode(body), None)

    def login(self, **extras):
        packet = self.packet(**extras)
        response = self.manager.login.exchange(packet)
        return json.loads(zlib.decompress(self.rx.decrypt(packet[:12], response, None)))

    def test_login_and_restart(self):
        self.issue()
        config = self.login()["config"]
        packet = self.packet()
        self.assertIsNotNone(self.manager.login.exchange(packet))
        self.assertTrue(self.manager.snapshot()["write"])
        self.manager.action("readonly")
        self.manager.close()
        self.manager = self.start()
        self.assertIsNone(self.manager.login.exchange(packet))
        self.assertEqual(self.login()["config"], config)
        self.assertFalse(self.manager.snapshot()["write"])
        self.assertIn("error", self.login(device=str(uuid.uuid4())))

    def test_wrong_key_expired_and_wrong_action(self):
        self.issue()
        for packet in (self.packet(sent=0), self.packet(action="send"), os.urandom(60),
                       self.packet()[:-1], self.packet(action="pair")):
            self.assertIsNone(self.manager.login.exchange(packet))
        self.assertIn("error", self.login(device="invalid"))
        self.assertIsNone(self.manager.current_link())
        self.assertEqual(self.manager.snapshot()["status"], "unpaired")

    def test_reset_and_revoke(self):
        self.issue()
        old, packet = self.manager.login, self.packet()
        self.issue()
        self.assertIsNone(old.exchange(packet))
        self.assertIsNone(self.manager.login.exchange(packet))
        self.login()
        with self.assertRaises(ValueError):
            self.manager.create_account()
        self.manager.action("pause")
        self.assertIn("error", self.login())
        self.manager.action("resume")
        self.assertIn("config", self.login())
        login = self.manager.login
        self.manager.action("revoke")
        self.assertIsNone(login.exchange(self.packet()))
        self.manager.close()
        self.manager = self.start()
        self.dial.assert_not_called()
        self.assertIsNone(self.manager.current_link())
        self.assertIsNone(self.manager.snapshot()["username"])

    def test_existing_installation_keeps_access(self):
        self.manager.provision(self.device)
        self.manager.action("write")
        link = self.manager.link
        self.issue()
        self.assertEqual(self.login()["config"]["channel"], link.channel)
        self.assertIs(link, self.manager.link)
        self.assertTrue(self.manager.snapshot()["write"])

    def test_no_implicit_public_login(self):
        private = Devices(":memory:", dict(endpoint="wss://example.org/mqtt"), self.api, self.dial)
        self.addCleanup(private.close)
        with self.assertRaises(ValueError):
            private.create_account()
        for name in ("a", "u/ser", "a"*33):
            with self.assertRaises(ValueError):
                self.manager.create_account(name)
        self.dial.assert_not_called()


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
        self.manager.provision(self.device)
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
        self.assertNotIn("config", self.manager.snapshot())
        self.assertIn("error", self.request("list", device=str(uuid.uuid4())))
        self.assertTrue(self.request("pair")["ok"])
        self.assertIn("error", self.request("pair", device=str(uuid.uuid4())))
        with self.assertRaises(ValueError):
            self.manager.provision(self.device)
        self.api.assert_not_called()

    def test_first_screen(self):
        self.api.return_value = dict(agents=[dict(name="A", sid="a", closed_at=None)], messages=[])
        data = self.request("pair", home=True)["home"]
        self.assertEqual(data["initial_sid"], "a")
        self.assertEqual(data["messages"], [])
        self.assertTrue(data["writable"])

    def test_rotation(self):
        self.manager.action("revoke")
        self.manager.provision(self.device)
        self.assertIsNone(self.request("pair"))
        self.api.assert_not_called()

    def test_history_readonly(self):
        self.manager.action("readonly")
        self.api.return_value = dict(agents=[dict(name="A", sid="a", closed_at=None)],
                                     messages=[dict(id="1", body="example", turn="private")])
        self.assertEqual(self.request("pair", home=True)["home"]["history_sync"], 1)
        self.assertEqual(self.request("history"), dict(history_sync=1, has_more=False, writable=False,
                         messages=[dict(record="msg:1", id="1", body="example")]))
        self.manager.action("pause")
        self.assertEqual(self.request("history")["access"], "paused")

    def test_write_gate(self):
        self.request("pair")
        self.manager.action("readonly")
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
        self.manager.provision(self.device)
        self.assertIsNone(self.request("pair"))
        self.api.assert_not_called()

    def test_restart_delivery(self):
        self.request("pair")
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
