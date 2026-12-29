"""Failure cases for the local supervisor. Never connect to a real Space."""
import errno
import fcntl
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from kokoro.web import launcher, server


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.record = self.root / "service.json"

    def test_absent_and_in_progress(self):
        self.assertEqual(launcher.control(self.root), (None, {}))
        with (self.root / "lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaisesRegex(RuntimeError, "启动或停止"):
                launcher.control(self.root)

    def test_bad_record(self):
        for value, reason in [("{", "line 1"), ("{}", "port"), ('{"port": 12}', "key"),
                              ("null", "service.json"), ('{"port": -1, "key": "x"}', "port")]:
            self.record.write_text(value)
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, reason):
                launcher.control(self.root)
        with patch.object(Path, "read_text", side_effect=PermissionError("denied")):
            with self.assertRaisesRegex(PermissionError, "denied"):
                launcher.control(self.root)

    def test_probe_failure(self):
        self.record.write_text(json.dumps(dict(port=8000, key="test")))
        with patch.object(launcher, "build_opener") as opener:
            call = opener.return_value.open
            call.side_effect = URLError(TimeoutError("timeout"))
            with self.assertRaisesRegex(URLError, "timeout"):
                launcher.control(self.root)
            call.side_effect = URLError(ConnectionRefusedError())
            self.assertEqual(launcher.control(self.root), (None, {}))
            call.side_effect = None
            call.return_value.__enter__.return_value.read.return_value = '{"ok":false}'
            with self.assertRaisesRegex(ValueError, "控制接口"):
                launcher.control(self.root)

    def test_tutorial_api_failure_does_not_print_access_key(self):
        from kokoro.tui import attach

        address = "http://127.0.0.1:8000/#key=private"
        with patch.object(launcher, "control", return_value=(address, {"supports_tutorial": True})), \
             patch.object(attach, "api_client") as api, patch.object(launcher.os, "umask"), \
             patch("builtins.print") as output:
            api.return_value.side_effect = ValueError(address)
            with self.assertRaises(SystemExit) as failure:
                launcher.main(["open", "--tutorial", "-C", str(self.root)])
            self.assertNotIn("private", str(failure.exception))
            self.assertIn("Tutorial", str(failure.exception))
            output.assert_not_called()

    def test_slow_cold_start(self):
        ready = ("http://127.0.0.1:1234", {"ok": True})
        with patch.object(launcher, "control", side_effect=[launcher.ServiceBusy(), ready]), \
             patch.object(launcher.time, "sleep"), \
             patch.object(launcher.time, "monotonic", side_effect=[0, 1, 7]):
            self.assertEqual(launcher.wait_ready(self.root), ready)

    def test_port(self):
        with patch.object(server, "WebServer") as factory:
            for port, err in [(None, errno.EACCES), (8770, errno.EADDRINUSE)]:
                factory.side_effect = OSError(err, "bind failed")
                with self.assertRaisesRegex(OSError, "bind failed"):
                    server.listen(port)
                factory.assert_called_once()
                factory.reset_mock()
            factory.side_effect = [OSError(errno.EADDRINUSE, "busy"), "listening"]
            self.assertEqual(server.listen(None), "listening")
            self.assertEqual(factory.call_args.args[0], ("127.0.0.1", 0))


if __name__ == "__main__":
    unittest.main()
