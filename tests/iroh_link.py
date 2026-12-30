"""Real loopback QUIC with discovery/relays disabled. Run with the phone-iroh extra."""
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import secrets
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
import uuid
import zlib

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import iroh

from kokoro.web.android import Devices
from kokoro.web.phone_iroh import IrohServer, LINK, LOGIN
from kokoro.web.phone_login import new_account


def frame(keys, **body):
    nonce = secrets.token_bytes(12)
    data = json.dumps(dict(sent=int(time.time()), **body)).encode()
    return nonce + AESGCM(keys[0]).encrypt(nonce, data, None)


async def exchange(conn, keys, **body):
    packet = frame(keys, **body)
    stream = await conn.open_bi()
    send = stream.send()
    await send.write_all(packet)
    await send.finish()
    reply = await asyncio.wait_for(stream.recv().read_to_end(65536), 4)
    assert packet[:12] == reply[:12]
    return json.loads(zlib.decompress(AESGCM(keys[1]).decrypt(reply[:12], reply[12:], None)))


class PhoneIroh(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.device = str(uuid.uuid4())
        self.api = Mock(return_value={"agents": []})
        self.dial = Mock(side_effect=AssertionError("unexpected MQTT"))
        self.transport = IrohServer(self.root / "key")
        self.manager = self.devices(self.transport)
        self.addCleanup(self.manager.close)

    def devices(self, transport):
        return Devices(self.root / "devices.sqlite", {"endpoint": transport.endpoint},
                       self.api, self.dial, iroh=transport)

    def test_credentials_and_restart(self):
        first = self.manager.create_account()
        old = self.manager.login
        current = self.manager.create_account()
        self.assertNotEqual(first["username"], current["username"])
        self.assertIsNone(old.handle(dict(action="login", device=self.device), b"x"*12))
        with patch.object(self.transport, "relay_url", return_value="https://example.test/"):
            self.assertIsNotNone(self.manager.login.handle(dict(action="login", device=self.device), b"x"*12))
        self.manager.close()
        self.assertNotIn(current["password"].encode(), (self.root / "devices.sqlite").read_bytes())
        other = IrohServer(self.root / "key")
        self.assertEqual(other.endpoint, self.transport.endpoint)
        restored = self.devices(other)
        self.addCleanup(restored.close)
        self.assertEqual(restored.username, current["username"])
        self.assertTrue(restored.snapshot()["write"])
        self.assertIsNotNone(restored.current_link())
        self.dial.assert_not_called()

    def test_adb_only_provisions_public_address(self):
        self.transport.loop = Mock()
        self.transport.ep = Mock()
        self.transport.ep.addr.return_value.relay_url.return_value = "https://aps1-1.relay.n0.iroh.link./"
        with patch("asyncio.run_coroutine_threadsafe"), patch("subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "Broadcast completed: result=-1"
            self.transport.configure_android()
            args = run.call_args.args[0]
            self.assertEqual(args[-6:], ["--es", "endpoint", self.transport.endpoint, "--es", "hint",
                                         "https://aps1-1.relay.n0.iroh.link./"])
            run.return_value.stdout = "Broadcast completed: result=0"
            with self.assertRaises(ValueError):
                self.transport.configure_android()

    def test_ssh_upgrade_is_explicit_and_reversible(self):
        self.manager.close()
        db = self.root / "devices.sqlite"
        ssh = dict(endpoint="ssh://localhost:18782/link", hostKey="pin",
                   fallback=dict(endpoint="wss://example.test/mqtt"))
        with_ssh = Devices(db, ssh, self.api, Mock())
        with_ssh.provision(self.device)
        with_ssh.action("write")
        original = with_ssh.device["config"]
        with_ssh.close()
        with self.assertRaises(ValueError):
            self.devices(self.transport)
        upgraded = Devices(db, dict(endpoint=self.transport.endpoint), self.api,
                           self.dial, iroh=self.transport, reuse_ssh=True)
        binding = hashlib.sha256(original["channel"].encode()).hexdigest()
        self.assertEqual(upgraded.ssh_binding, binding)
        with patch.object(self.transport, "relay_url", return_value="https://example.test/"):
            profile = upgraded.profile(upgraded.device["config"])
        self.assertEqual(profile, dict(endpoint=self.transport.endpoint, keys=original["keys"],
                                       channel=original["channel"], irohRelay="https://example.test/"))
        self.assertTrue(upgraded.snapshot()["write"])
        upgraded.action("pause")
        upgraded.close()
        restored = Devices(db, ssh, self.api, Mock())
        self.assertEqual(restored.snapshot()["status"], "paused")
        self.assertEqual(restored.device["config"], original)
        restored.close()
        self.dial.assert_not_called()

    def issue_qr(self):
        import segno
        with patch("segno.make_qr", wraps=segno.make_qr) as encode:
            result = self.manager.create_qr()
        payload = json.loads(encode.call_args.args[0])
        self.assertEqual(list(payload), ["v", "endpoint", "hint", "user", "password"])
        self.assertEqual(payload["v"], "kokoro-pair-1")
        self.assertEqual(payload["endpoint"], self.transport.endpoint)
        self.assertEqual(payload["hint"], self.transport.relay_url())
        self.assertEqual(self.manager.snapshot()["qr_id"], result["qr_id"])
        self.assertNotIn("qr_rows", self.manager.snapshot())
        self.assertTrue(all(len(row) == len(result["qr_rows"]) for row in result["qr_rows"]))
        self.assertNotIn(payload["password"].encode(), (self.root / "devices.sqlite").read_bytes())
        key = hashlib.pbkdf2_hmac("sha256", payload["password"].encode(),
                                  ("kokoro-login-v1/" + payload["user"]).encode(), 600_000, 64)
        return [key[:32], key[32:]]

    def test_qr_invalidation(self):
        def scan(keys):
            return self.manager.exchange_login(frame(keys, action="login", device=self.device))
        with patch.object(self.transport, "relay_url", return_value="https://test.relay.n0.iroh.link/"):
            old = self.issue_qr()
            current = self.issue_qr()
            self.assertIsNone(scan(old))
            self.manager.action("qr-cancel")
            self.assertIsNone(scan(current))
            for deadline in ("deadline", "wall_deadline"):
                key = self.issue_qr()
                setattr(self.manager.qr, deadline, 0)
                self.assertIsNone(scan(key))
                self.assertIsNone(self.manager.snapshot()["qr_id"])
            key = self.issue_qr()
            self.manager.create_account()
            self.assertIsNone(scan(key))
            key = self.issue_qr()
            self.manager.action("revoke")
            self.assertIsNone(scan(key))
            key = self.issue_qr()
            self.manager.close()
            restarted = self.devices(self.transport)
            self.addCleanup(restarted.close)
            self.assertIsNone(restarted.exchange_login(frame(key, action="login", device=self.device)))
            self.assertIsNone(restarted.current_link())

    def test_qr_single_use_race_and_password_fallback(self):
        with patch.object(self.transport, "relay_url", return_value="https://test.relay.n0.iroh.link/"):
            self.manager.create_account()
            account = self.manager.login
            keys = self.issue_qr()
            packets = [frame(keys, action="login", device=str(uuid.uuid4())) for _ in range(2)]
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(self.manager.exchange_login, packets))
            self.assertEqual(sum(reply is not None for reply in results), 1)
            self.assertIs(self.manager.login, account)
            self.assertTrue(self.manager.snapshot()["write"])
            self.assertFalse(self.manager.snapshot()["can_qr"])
            self.assertIsNone(self.manager.snapshot()["qr_id"])
            self.assertIsNone(self.manager.exchange_login(packets[0]))
            with self.assertRaises(ValueError):
                self.manager.create_qr()
            self.manager.action("pause")
            with self.assertRaises(ValueError):
                self.manager.create_qr()
            self.manager.action("revoke")
            self.assertIsNone(self.manager.exchange_login(frame(keys, action="login", device=self.device)))
            self.assertTrue(self.manager.snapshot()["can_qr"])
        self.dial.assert_not_called()

    async def local_client(self):
        bind = iroh.Endpoint.bind

        async def local(options):
            options.preset = iroh.preset_minimal()
            options.bind_addr = "127.0.0.1:0"
            return await bind(options)

        with patch.object(iroh.Endpoint, "bind", local):
            self.transport.start(self.manager)
        self.addCleanup(self.transport.shutdown)
        self.assertIsNone(self.transport.ep.addr().relay_url())
        addr = self.transport.ep.addr()
        client = await local(iroh.EndpointOptions())
        self.addAsyncCleanup(client.close)
        return client, addr

    async def test_quic_qr_pair(self):
        client, addr = await self.local_client()
        login = await asyncio.wait_for(client.connect(addr, LOGIN), 5)
        with patch.object(self.transport, "relay_url", return_value="https://test.relay.n0.iroh.link/"):
            key = await asyncio.to_thread(self.issue_qr)
            result = await exchange(login, key, action="login", device=self.device)
        self.assertIsNone(self.manager.login)
        self.assertIsNone(self.manager.snapshot()["username"])
        keys = [base64.b64decode(k) for k in result["config"]["keys"]]
        conn = await asyncio.wait_for(client.connect(addr, LINK), 5)
        self.assertTrue((await exchange(conn, keys, action="pair", device=self.device))["ok"])
        args = dict(action="send", device=self.device, sid="one", text="test", request_id="a"*32)
        self.assertTrue((await exchange(conn, keys, **args))["ok"])
        self.api.assert_called_once_with("send", sid="one", text="test", request_id="phone-" + "a"*32)
        self.manager.action("readonly")
        self.assertIn("只读", (await exchange(conn, keys, **args))["error"])
        self.api.assert_called_once()
        self.manager.action("revoke")
        self.assertIsNone(self.manager.current_link())
        self.dial.assert_not_called()

    async def test_quic_phone(self):
        client, addr = await self.local_client()
        user, password, key = new_account()
        with patch("kokoro.web.android.new_account", return_value=(user, password, key)):
            self.manager.create_account()
        login = await asyncio.wait_for(client.connect(addr, LOGIN), 5)
        with patch.object(self.transport, "relay_url", return_value="https://example.test/"):
            result = await exchange(login, [key[:32], key[32:]], action="login", device=self.device)
        self.assertEqual(result["config"]["irohRelay"], "https://example.test/")
        keys = [base64.b64decode(k) for k in result["config"]["keys"]]
        conn = await asyncio.wait_for(client.connect(addr, LINK), 5)
        async def call(action, **kw):
            return await exchange(conn, keys, action=action, device=self.device, **kw)
        self.assertTrue((await call("pair", home=True))["ok"])
        self.assertEqual((await call("list"))["agents"], [])
        agents = [dict(name="A", sid="one", closed_at=None)]
        self.api.return_value = dict(agents=agents, selected="A", messages=[dict(id=str(i)) for i in range(32)])
        self.manager.action("readonly")
        tail = await call("history", sid="one")
        self.assertFalse(tail["writable"])
        self.assertTrue(tail["has_more"])
        self.api.side_effect = [dict(agents=agents), dict(messages=[dict(id="0"), dict(id="1")], has_more=False)]
        first = await call("history", sid="one", before=tail["messages"][0]["record"])
        self.api.side_effect = None
        self.api.assert_called_with("history", sid="one", before="msg:2", limit=30)
        self.assertFalse(first["has_more"])
        home = (await call("pair", home=True, delta=1))["home"]
        self.assertNotIn("messages", home)
        self.assertEqual(home["delta"], 1)
        initial = await call("sync", sid="one", foreground=True)
        self.assertFalse(initial["writable"])
        self.assertEqual(initial["messages"], tail["messages"])
        same = await call("sync", sid="one", cursor=initial["cursor"])
        self.assertEqual(same, dict(unchanged=True, writable=False))
        self.api.return_value["messages"].append(dict(id="32", body="new"))
        changed = await call("sync", sid="one", cursor=initial["cursor"])
        self.assertEqual(changed["messages"], [dict(id="32", body="new", record="msg:32")])
        self.assertEqual([m["record"] for m in first["messages"] + tail["messages"]],
                         [f"msg:{i}" for i in range(32)])
        args = dict(sid="one", text="hi", request_id="a"*32)
        self.assertIn("只读", (await call("send", **args))["error"])
        self.manager.action("write")
        self.assertTrue((await call("send", **args))["ok"])
        self.api.assert_called_with("send", sid="one", text="hi", request_id="phone-" + "a"*32)
        self.manager.action("pause")
        self.assertIn("暂停", (await call("list"))["error"])
        self.manager.action("resume")
        self.assertTrue((await call("state", sid="one"))["writable"])
        self.manager.action("revoke")
        with self.assertRaises(iroh.IrohError):
            await call("list")
        self.dial.assert_not_called()


if __name__ == "__main__":
    unittest.main()
