"""Exercise the Skill against a disposable Space. No service or model is started."""

import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from kokoro.core.space import Space
from kokoro.errors import RequestError

script = Path(__file__).resolve().parents[1] / "shared/skills/kokoro-space/scripts/peers.py"
spec = importlib.util.spec_from_file_location("peers", script)
peers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(peers)


class ChatTools(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(
            os.environ, clear=True, HOME=str(root), PATH=os.environ["PATH"],
            KOKORO_SPACES=str(root / "spaces"), KOKORO_NATIVE_HOME=str(root / "empty"),
        ))
        self.enterContext(patch.object(Space, "connect", side_effect=AssertionError("unexpected native access")))
        s = self.s = Space(root)
        self.addCleanup(s.close)
        a, b = (s.sessions.create(name)["sid"] for name in ("设计", "开发"))
        room = self.room = s.action({"action": "chat-create", "title": "实验", "members": [a, b]})["room"]
        self.other = s.action({"action": "chat-create", "title": "旁组", "members": [b]})["room"]
        self.post(self.other, "不可见")
        self.first = self.post(room, "初版")
        self.question = self.post(room, "@设计 有新方案吗？")
        with s.db:
            s.db.execute("UPDATE agents SET thread='active' WHERE sid=?", (a,))
            s.db.execute("UPDATE messages SET state='running' WHERE target_sid=?", (a,))

        def request(action, **fields):
            return s.peer("active", {"action": action, **fields})

        self.enterContext(patch.object(peers, "call", request))

    def post(self, room, body):
        return self.s.action({"action": "chat-send", "room": room, "text": body})["id"]

    def cli(self, *args):
        output = io.StringIO()
        with patch.object(sys, "argv", ["peers.py", *args]), redirect_stdout(output):
            peers.main()
        return output.getvalue()

    def test_legacy(self):
        # The displayed time is the original post time, even across a date boundary.
        with self.s.db:
            self.s.db.execute("UPDATE posts SET ts=64800 WHERE id=?", (self.question,))
        self.assertEqual(self.cli("chat-history", "--limit", "1").splitlines(),
                         [f"#{self.question} 1970-01-02 02:00:00 北京时间 主人 · @设计 有新方案吗？",
                          f"更早消息  --before {self.question}"])
        self.assertEqual(json.loads(self.cli("chat-inbox"))["rooms"][0]["unread"], 2)
        self.cli("chat-inbox", "@here")
        self.assertEqual(json.loads(self.cli("chat-inbox"))["rooms"][0]["unread"], 0)

    def test_inbox(self):
        self.assertIn("待我处理 1", self.cli("inbox"))
        self.assertEqual(json.loads(self.cli("inbox", "--category", "todo", "--json")),
                         peers.inbox(category="todo"))
        self.assertEqual(peers.inbox()["unread"], 2)
        self.cli("done", str(self.question))
        self.assertEqual(peers.inbox()["counts"]["todo"], 0)
        self.assertEqual(peers.inbox()["unread"], 2)

    def test_catchup(self):
        page = peers.catchup("实验")
        self.assertEqual(page["through"], self.question)
        self.assertIn(f"#{self.question}", self.cli("catchup"))
        self.post(self.room, "周末愉快")
        self.cli("caught", str(self.question), "--room", self.room)
        self.assertEqual(peers.catchup()["counts"]["other"], 1)
        self.assertGreater(peers.catchup(since=0)["counts"]["other"], 1)
        self.assertEqual(peers.inbox()["unread"], 3)
        with self.assertRaises(RequestError):
            peers.caught(self.question, room=self.other)

    def test_filters_and_pagination(self):
        self.assertFalse(peers.search("不可见")["items"])
        with self.assertRaises(RequestError):
            peers.history(self.other)
        self.assertIn("初版", self.cli("search", "初", "--room", "实验"))
        page = self.cli("history", "--sender", "主人", "--limit", "1")
        self.assertIn(f"--before {self.question}", page)
        older = peers.history(before=self.question, sender="主人")
        self.assertEqual([p["id"] for p in older["items"]], [self.first])
        mine = json.loads(self.cli("history", "--mine", "--since", str(self.first), "--json"))
        self.assertEqual([p["id"] for p in mine["items"]], [self.question])

    def test_cross_room(self):
        room = self.s.action({"action": "chat-create", "title": "实验",
                              "members": [self.s.agent("设计")["sid"]]})["room"]
        self.post(room, "@设计 请核对")
        text = self.cli("inbox")
        self.assertIn(f"[1] 实验 · {room}", text)
        self.assertIn(f"[2] 实验 · {self.room}", text)
        self.assertNotIn(self.other, text)
        with self.assertRaises(RequestError):
            peers.history("实验")

    def test_explicit_reply_keys_and_membership(self):
        post = peers.chat_send(self.room, "讨论初版", reply_to=self.first, key="review")
        self.assertEqual(post, peers.reply(self.first, "讨论初版", key="review"))
        retry = self.cli("chat-send", "@here", "讨论初版", "--reply-to", str(self.first), "--key", "review")
        self.assertEqual(json.loads(retry), post)
        with self.assertRaises(RequestError):
            peers.chat_send(self.room, "讨论初版", reply_to=self.question, key="review")
        with self.assertRaises(RequestError):
            peers.chat_send(self.other, "不能串群", reply_to=self.first)
        self.assertEqual(self.s.one("SELECT count(*) FROM posts WHERE reply=?", self.first)[0], 1)

    def test_topics(self):
        reply = peers.reply(self.question, "有两个选项")
        self.assertEqual(reply, json.loads(self.cli("chat-reply", str(self.question), "有两个选项")))
        self.assertIn("有两个选项", self.cli("thread", str(self.question)))
        self.assertEqual(len(peers.thread(reply["id"])["items"]), 2)
        post = json.loads(self.cli("chat-send", "@here", "做个演示", "--key", "demo"))["id"]
        last = json.loads(self.cli("chat-send", "@here", "准备演示", "--quote", str(post)))["id"]
        self.assertEqual(len(peers.thread(post)["items"]), 2)
        with self.assertRaises(RequestError):
            peers.topic(post, True, through=post)
        self.cli("topic", str(post), "--resolved", "--through", str(last))
        self.assertIn("已解决", self.cli("topics", "--resolved"))
        peers.topic(post, False)
        self.assertFalse(peers.topics(resolved=True)["items"])
        self.assertIn("准备演示", self.cli("topics", "--open"))


if __name__ == "__main__":
    unittest.main()
