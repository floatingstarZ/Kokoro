"""Explicit optional-dependency test. Real SDK frames and API models, no external I/O."""

import asyncio
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import logging
import os
import sqlite3
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from kokoro import feishu
from test_feishu import CONFIG, LocalSpace, event


def response(**fields):
    return NS(status_code=200, headers={}, content=json.dumps(fields).encode())


class FeishuSDK(LocalSpace):
    def test_sdk_websocket_to_real_space_and_back(self):
        # LocalSpace has already set an empty HOME and blocked non-loopback sockets.
        from lark_oapi.ws import client
        from lark_oapi.ws.pb.pbbp2_pb2 import Frame

        frames, acks, requests = [], [], []
        private = "private-test-secret"
        answer = "中文 and English 😀\n" * 1300 + "end"
        group, bot, stranger = (event(number=i) for i in (2, 3, 4))
        group.event.message.chat_type = "group"
        bot.event.sender.sender_type = "bot"
        stranger.event.sender.sender_id.open_id = "ou_stranger"
        duplicate = event()
        duplicate.header.event_id = "changed-event"
        for data in (group, bot, stranger, event(), event(), duplicate):
            frame = Frame(SeqID=1, LogID=1, service=1, method=1)
            for key, value in dict(type="event", message_id="frame", trace_id="fake", sum="1", seq="0").items():
                header = frame.headers.add()
                header.key, header.value = key, value
            frame.payload = json.dumps(data, default=vars).encode()
            frames.append(frame.SerializeToString())

        receive = feishu.Bot.receive
        def disk_full_once(bridge, data):
            if data.event.message.message_id == "om_1" and not getattr(self, "retried", False):
                self.retried = True
                raise sqlite3.OperationalError(private)
            receive(bridge, data)

        async def recv():
            if frames:
                return frames.pop(0)
            await asyncio.Future()

        async def send(packet):
            frame = Frame()
            frame.ParseFromString(packet)
            if frame.method == 1:
                headers = {h.key: h.value for h in frame.headers}
                acks.append((json.loads(frame.payload)["code"], int(headers.get("biz_rt", "0"))))

        def http(method, url, **kwargs):
            if url.endswith("/auth/v3/tenant_access_token/internal"):
                return response(code=0, tenant_access_token="fake-token", expire=7200)
            requests.append((method, url, kwargs))
            if len(requests) == 1:
                self.complete(answer)
                return response(code=230013, msg=private)  # Failed ack must not suppress the final reply.
            return response(code=0, data=dict(message_id="om_reply"))

        async def until_finished():
            async with asyncio.timeout(8):
                while len(acks) < 6 or not self.bot.sql("SELECT 1 FROM jobs WHERE stage='done'"):
                    await asyncio.sleep(0.01)

        async def cleanup():
            tasks = asyncio.all_tasks() - {asyncio.current_task()}
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

        loop = client.loop
        self.addCleanup(lambda: loop.run_until_complete(cleanup()))
        self.addCleanup(logging.disable, logging.root.manager.disable)
        self.addCleanup(os.umask, os.umask(0o077))
        url = "wss://example.invalid/ws?device_id=1&service_id=1&secret=" + private
        logs = io.StringIO()
        with (patch("requests.post", return_value=response(code=0, data=dict(URL=url))) as bootstrap,
              patch("requests.request", side_effect=http), patch("websockets.connect", return_value=NS(recv=recv, send=send),
                                                                 new_callable=AsyncMock),
              patch.object(client.Client, "_reconnect", side_effect=AssertionError("unexpected reconnect")),
              patch.object(client, "_select", until_finished), patch.object(feishu.Bot, "receive", disk_full_once),
              patch.object(sys, "argv", ["feishu", "-C", str(self.cwd)]), redirect_stdout(logs), redirect_stderr(logs)):
            feishu.main()
        self.assertEqual(bootstrap.call_count, 1)
        self.assertEqual([c for c, _ in acks], [200, 200, 200, 500, 200, 200])
        self.assertLess(max(ms for _, ms in acks), 3000)
        self.assertEqual(self.space.one("SELECT count(*) FROM messages")[0], 1)
        self.assertEqual(self.space.client.request.call_count, 1)
        texts, ids = [], set()
        for method, target, options in requests:
            self.assertEqual((method, target), ("POST", "https://open.feishu.cn/open-apis/im/v1/messages"))
            self.assertEqual(dict(options["params"]), {"receive_id_type": "open_id"})
            self.assertLess(len(options["data"]), 150000)
            body = json.loads(options["data"])
            self.assertEqual((body["msg_type"], body["receive_id"]), ("text", CONFIG.open_id))
            self.assertRegex(body["uuid"], "^[0-9a-f]{32}$")
            texts.append(json.loads(body["content"])["text"])
            ids.add(body["uuid"])
        self.assertEqual(len(ids), len(texts))
        self.assertIn("已提交", texts[0])
        self.assertEqual("".join(t.split("\n", 1)[1] for t in texts[1:]).split("\n", 1)[1], answer)
        for value in (private, CONFIG.open_id, "fake-token", "PRIVATE-DELTA", "测试", "wss://"):
            self.assertNotIn(value, logs.getvalue())


if __name__ == "__main__":
    unittest.main()
