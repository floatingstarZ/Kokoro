"""Offline round trip with the optional phone dependencies installed."""
import json
import os
import time
import unittest
from unittest.mock import Mock
import zlib

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from kokoro.tui.attach import ApiError
from kokoro.web.phone import Link, encode


class PhoneLink(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.link = Link(self.api)
        self.sender, self.receiver = map(AESGCM, self.link.keys)

    def packet(self, age=0):
        nonce = os.urandom(12)
        data = dict(sent=int(time.time()) - age, action="send", sid="a",
                    text="你好", request_id="1" * 32)
        return nonce + self.sender.encrypt(nonce, encode(data), None)

    def test_round_trip(self):
        packet = self.packet()
        reply = self.link.exchange(packet)
        plain = self.receiver.decrypt(packet[:12], reply, None)
        self.assertEqual(json.loads(zlib.decompress(plain)), {"ok": True, "id": "phone-" + "1" * 32})
        self.assertIsNone(self.link.exchange(packet))
        self.api.assert_called_once_with("send", sid="a", text="你好", request_id="phone-" + "1" * 32)

    def test_ambiguous_errors_are_not_rejections(self):
        for error, rejected in [(ApiError(dict(code="conflict", error="closed")), True),
                                (ApiError(dict(code="internal_error", error="unknown")), False),
                                (TimeoutError(), False)]:
            self.api.side_effect = error
            packet = self.packet()
            plain = self.receiver.decrypt(packet[:12], self.link.exchange(packet), None)
            self.assertEqual(json.loads(zlib.decompress(plain)).get("rejected", False), rejected)

    def test_expired(self):
        self.assertIsNone(self.link.exchange(self.packet(age=180)))
        self.api.assert_not_called()


if __name__ == "__main__":
    unittest.main()
