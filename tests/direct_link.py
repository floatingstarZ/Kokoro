"""Real loopback WebSocket with synthetic Android packets. Requires .[phone]."""
import base64
import json
import os
import tempfile
import time
import unittest
import uuid
import zlib
from pathlib import Path
from unittest.mock import Mock

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect

from kokoro.web.android import Devices, direct_config, start_direct
from kokoro.web.phone import encode


class Direct(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "devices.sqlite"
        self.device = str(uuid.uuid4())
        self.api = Mock(return_value=dict(agents=[dict(name="A", sid="a", closed_at=None)], messages=[]))
        self.start()
        self.manager.provision(self.device)
        cfg = self.manager.profile(self.manager.device["config"])
        self.assertEqual(set(cfg), {"endpoint", "channel", "keys"})
        self.tx, self.rx = [AESGCM(base64.b64decode(key)) for key in cfg["keys"]]
        self.auth = {"Authorization": "Bearer " + cfg["channel"]}

    def start(self):
        self.manager = Devices(self.db, direct_config("wss://example.org/link"), self.api)
        self.server = start_direct(self.manager, 0)
        addr, port = self.server.socket.getsockname()
        self.assertEqual(addr, "127.0.0.1")
        self.base = f"ws://{addr}:{port}"

    def tearDown(self):
        self.server.shutdown()
        self.manager.close()

    def open(self, path="/link", auth=None, origin=None):
        return connect(self.base + path, additional_headers=self.auth if auth is None else auth,
                       proxy=None, open_timeout=2, close_timeout=1, origin=origin)

    def packet(self, action, **data):
        iv = os.urandom(12)
        msg = dict(device=self.device, action=action, sent=int(time.time()), sid="a") | data
        return iv + self.tx.encrypt(iv, encode(msg), None)

    def call(self, socket, packet):
        socket.send(packet)
        reply = socket.recv(timeout=2)
        self.assertEqual(reply[:12], packet[:12])
        return json.loads(zlib.decompress(self.rx.decrypt(packet[:12], reply[12:], None)))

    def test_entry(self):
        for invalid in ("http://x/link", "ws://x/link", "wss://x:99999/link", "wss://x:0/link",
                        "wss://x/mqtt", "wss://x/link?key=1", "wss://a@x/link"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                direct_config(invalid)
        for args in (dict(auth={}), dict(auth={"Authorization": "Bearer wrong"}),
                     dict(path="/api/write"), dict(path="/link?key=1"), dict(origin="https://example.org")):
            with self.subTest(args=args), self.assertRaises(InvalidStatus):
                self.open(**args)
        self.api.assert_not_called()

    def test_rotate_and_revoke(self):
        with self.open() as sock:
            self.manager.action("revoke")
            with self.assertRaises(InvalidStatus):
                self.open()
            with self.assertRaises(ConnectionClosed):
                self.call(sock, self.packet("pair"))
        self.manager.provision(self.device)
        with self.assertRaises(InvalidStatus):
            self.open()
        self.api.assert_not_called()

    def test_permissions_and_revoke(self):
        with self.open() as sock:
            data = self.call(sock, self.packet("pair", home=True))
            self.assertTrue(data["home"]["writable"])
            self.manager.action("readonly")
            self.api.reset_mock()
            self.assertIn("只读", self.call(sock, self.packet("send", text="test"))["error"])
            self.manager.action("pause")
            self.assertIn("暂停", self.call(sock, self.packet("list"))["error"])
            self.manager.action("resume")
            self.assertIn("error", self.call(sock, self.packet("terminal")))
            self.manager.action("revoke")
            with self.assertRaises(ConnectionClosed):
                self.call(sock, self.packet("state"))
        with self.assertRaises(InvalidStatus):
            self.open()
        self.api.assert_not_called()

    def test_restart_and_duplicate(self):
        with self.open() as sock:
            self.call(sock, self.packet("pair"))
            delivery = self.packet("send", text="测试", request_id="b"*32)
            self.assertTrue(self.call(sock, delivery)["ok"])
        self.server.shutdown()
        self.manager.close()
        self.start()
        with self.open() as sock, self.assertRaises(ConnectionClosed):
            self.call(sock, delivery)
        self.api.assert_called_once_with("send", sid="a", text="测试", request_id="phone-"+"b"*32)
        with self.open() as sock:
            self.assertTrue(self.call(sock, self.packet("pair"))["ok"])
            self.assertTrue(self.call(sock, self.packet("list"))["writable"])

    def test_bad_frames(self):
        for frame in ("hello", os.urandom(60), bytes(100_001)):
            with self.open() as sock, self.assertRaises(ConnectionClosed):
                sock.send(frame)
                sock.recv(timeout=2)
        self.api.assert_not_called()


if __name__ == "__main__":
    unittest.main()
