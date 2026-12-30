"""Real SSH loopback, synthetic phone and isolated project. Requires .[phone]."""
import asyncio
import base64
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock
import uuid
import zlib

import asyncssh
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from kokoro.web.android import Devices
from kokoro.web.phone import encode
from kokoro.web.phone_ssh import Tunnel, ssh_config


class PhoneTunnel(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.api = Mock(return_value=dict(agents=[], messages=[]))
        self.device = str(uuid.uuid4())
        self.start()
        self.manager.provision(self.device)
        cfg = self.manager.profile(self.manager.device["config"])
        self.assertEqual(cfg["hostKey"], self.key.export_public_key().split()[1].decode())
        self.token = cfg["channel"]
        self.tx, self.rx = (AESGCM(base64.b64decode(key)) for key in cfg["keys"])

    def start(self):
        cfg, self.key = ssh_config("localhost", 18782, self.root/"host")
        self.manager = Devices(self.root/"devices.sqlite", cfg, self.api)
        self.tunnel = Tunnel(self.manager, self.key, "127.0.0.1", 0)

    def stop(self):
        if self.tunnel:
            self.tunnel.shutdown()
            self.tunnel = None
        if self.manager:
            self.manager.close()
            self.manager = None

    def tearDown(self):
        self.stop()

    def connect(self, *, key=None, password=None):
        host = (key or self.key).convert_to_public()
        return asyncssh.connect("127.0.0.1", self.tunnel.server.get_port(), username="kokoro",
                                known_hosts=([host], [], []), password=password or self.token,
                                client_keys=[], agent_path=None, config=None, login_timeout=3)

    def packet(self, action, **fields):
        nonce = os.urandom(12)
        data = dict(device=self.device, action=action, sent=int(time.time()), sid="a", **fields)
        return nonce + self.tx.encrypt(nonce, encode(data), None)

    async def call(self, stream, packet):
        reader, writer = stream
        writer.write(len(packet).to_bytes(4, "big") + packet)
        async with asyncio.timeout(3):
            size = int.from_bytes(await reader.readexactly(4), "big")
            response = await reader.readexactly(size)
        self.assertEqual(response[:12], packet[:12])
        return json.loads(zlib.decompress(self.rx.decrypt(packet[:12], response[12:], None)))

    async def test_only_phone_channel(self):
        async with self.connect() as client:
            with self.assertRaises(asyncssh.ChannelOpenError):
                await client.create_session(asyncssh.SSHClientSession)
            with self.assertRaises(asyncssh.ChannelOpenError):
                await client.open_connection("127.0.0.1", 8771)
            with self.assertRaises(asyncssh.ChannelOpenError):
                await client.open_connection("example.invalid", 18781)
            with self.assertRaises(asyncssh.ChannelListenError):
                await client.forward_remote_port("127.0.0.1", 0, "127.0.0.1", 18781)
            stream = await client.open_connection("127.0.0.1", 18781)
            with self.assertRaises(asyncssh.ChannelOpenError):
                await client.open_connection("127.0.0.1", 18781)
            self.assertTrue((await self.call(stream, self.packet("pair")))["ok"])
        self.api.assert_not_called()

    async def test_credentials(self):
        with self.assertRaises(asyncssh.HostKeyNotVerifiable):
            async with self.connect(key=asyncssh.generate_private_key("ecdsa-sha2-nistp256")):
                self.fail("unexpected host")
        with self.assertRaises(asyncssh.PermissionDenied):
            async with self.connect(password="wrong"):
                self.fail("unexpected credential")
        self.manager.action("revoke")
        with self.assertRaises(asyncssh.PermissionDenied):
            async with self.connect():
                self.fail("revoked access")

    async def test_controls(self):
        async with self.connect() as client:
            stream = await client.open_connection("127.0.0.1", 18781)
            self.assertTrue((await self.call(stream, self.packet("pair")))["ok"])
            self.manager.action("readonly")
            self.assertIn("只读", (await self.call(stream, self.packet("send")))["error"])
            self.manager.action("pause")
            self.assertIn("暂停", (await self.call(stream, self.packet("list")))["error"])
            self.manager.action("resume")
            self.manager.action("write")
            self.assertIn("error", await self.call(stream, self.packet("terminal")))
            self.manager.action("revoke")
            with self.assertRaises(EOFError):
                await self.call(stream, self.packet("list"))
        self.api.assert_not_called()
        with self.assertRaises(asyncssh.PermissionDenied):
            async with self.connect():
                self.fail("revoked credential")

    async def test_live_restart_no_duplicate_writes(self):
        async with self.connect() as client:
            stream = await client.open_connection("127.0.0.1", 18781)
            await self.call(stream, self.packet("pair"))
            self.manager.action("write")
            packet = self.packet("send", text="test", request_id="1"*32)
            self.assertTrue((await self.call(stream, packet))["ok"])
            old_pin = self.key.export_public_key()
            await asyncio.wait_for(asyncio.to_thread(self.stop), 3)
            await asyncio.to_thread(self.start)
            self.assertEqual(self.key.export_public_key(), old_pin)
        async with self.connect() as client:
            stream = await client.open_connection("127.0.0.1", 18781)
            self.assertTrue((await self.call(stream, self.packet("pair")))["ok"])
            with self.assertRaises(EOFError):
                await self.call(stream, packet)
        self.api.assert_called_once_with("send", sid="a", text="test", request_id="phone-"+"1"*32)

    async def test_invalid_frame(self):
        for size in (0, 27, 100001):
            async with self.connect() as client:
                reader, writer = await client.open_connection("127.0.0.1", 18781)
                writer.write(size.to_bytes(4, "big"))
                self.assertEqual(await asyncio.wait_for(reader.read(1), 2), b"")
        self.api.assert_not_called()

    def fallback(self):
        self.manager.action("revoke")
        self.stop()
        cfg, _ = ssh_config("localhost", 18782, self.root/"host")
        cfg["fallback"] = dict(endpoint="wss://example.invalid/mqtt", user="demo", password="example")
        dial = Mock()
        self.manager = Devices(self.root/"devices.sqlite", cfg, self.api, dial)
        self.manager.provision(self.device)
        return cfg, dial, self.manager.profile(self.manager.device["config"])

    def test_independent_topics_and_credentials(self):
        config, dial, profile = self.fallback()
        backup = profile["fallback"]
        self.assertNotEqual(backup["channel"], profile["channel"])
        self.assertNotIn("password", profile)
        self.assertNotIn("password", self.manager.device["config"]["fallback"])
        self.assertEqual(backup["password"], "example")
        dial.assert_called_once_with(self.manager.link, topic=backup["channel"], wait=False, **config["fallback"])
        self.manager.action("revoke")
        self.manager.provision(self.device)
        self.assertNotEqual(backup["channel"], self.manager.profile(self.manager.device["config"])["fallback"]["channel"])
        dial.return_value.disconnect.assert_called_once()

    async def test_shared_permissions_and_replay_guard(self):
        config, dial, profile = self.fallback()
        self.tx, self.rx = (AESGCM(base64.b64decode(key)) for key in profile["keys"])
        self.token = profile["channel"]
        backup = dial.call_args.args[0]
        self.assertIsNotNone(backup.exchange(self.packet("pair")))
        self.tunnel = await asyncio.to_thread(Tunnel, self.manager, self.key, "127.0.0.1", 0)
        async with self.connect() as client:
            stream = await client.open_connection("127.0.0.1", 18781)
            self.manager.action("readonly")
            self.assertIn("只读", (await self.call(stream, self.packet("send")))["error"])
            self.manager.action("write")
            packet = self.packet("send", text="single", request_id="b"*32)
            self.assertTrue((await self.call(stream, packet))["ok"])
            self.assertIsNone(backup.exchange(packet))
            self.api.assert_called_once()
            self.manager.action("revoke")
            self.assertIsNone(self.manager.current_link())
            dial.return_value.disconnect.assert_called_once()

    def test_background_reconnect_does_not_rotate_keys(self):
        config, dial, profile = self.fallback()
        self.tx, self.rx = (AESGCM(base64.b64decode(key)) for key in profile["keys"])
        self.manager.link.exchange(self.packet("pair"))
        self.stop()
        with self.assertRaisesRegex(ValueError, "备用入口"):
            Devices(self.root/"devices.sqlite", dict(config, fallback={"endpoint": "wss://other.invalid/mqtt"}), self.api, dial)
        second = Devices(self.root/"devices.sqlite", config, self.api, dial)
        self.addCleanup(second.close)
        self.assertEqual(dial.call_args.kwargs["topic"], profile["fallback"]["channel"])
        self.assertEqual(second.link.channel, profile["channel"])
        self.assertEqual(second.device["id"], self.device)

    def test_config(self):
        self.assertEqual(ssh_config("::1", 22, None)[0]["endpoint"], "ssh://[::1]:22/link")
        for address in ("host:22", "ssh://host", "user@host", "0.0.0.0", ""):
            with self.assertRaises(ValueError):
                ssh_config(address, 22, None)
        with self.assertRaises(ValueError):
            ssh_config("localhost", 0, None)


if __name__ == "__main__":
    unittest.main()
