"""Offline Skill calls through the actual Space boundary, never the daily service."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_chat_tools import peers

from kokoro.core import agent_tools, delivery
from kokoro.core.space import Space
from kokoro.errors import RequestError


class AgentTools(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                clear=True,
                HOME=str(self.root),
                PATH=os.environ["PATH"],
                KOKORO_SPACES=str(self.root / "spaces"),
                KOKORO_NATIVE_HOME=str(self.root / "empty"),
            )
        )
        self.enterContext(
            patch.object(Space, "connect", side_effect=AssertionError("unexpected native access"))
        )
        s = self.s = Space(self.root)
        self.addCleanup(lambda: self.s.close())
        self.owner = s.sessions.create("负责人")["sid"]
        self.worker = s.sessions.create("复核", owner_sid=self.owner)["sid"]
        self.other = s.sessions.create("旁观")["sid"]
        self.active("负责人")
        self.enterContext(
            patch.object(
                peers, "call", lambda action, **args: self.s.peer("active", dict(action=action, **args))
            )
        )

    def active(self, name):
        with self.s.db:
            self.s.db.execute("UPDATE agents SET thread='active' WHERE name=?", (name,))
            self.s.enqueue("turn-" + name, name, "user", "测试", None, 0)
            self.s.db.execute("UPDATE messages SET state='running' WHERE id=?", ("turn-" + name,))

    def cli(self, *args):
        output = io.StringIO()
        with patch.object(sys, "argv", ["peers.py", *args]), redirect_stdout(output):
            peers.main()
        return json.loads(output.getvalue())

    def test_owner(self):
        for args in (
            ("pause", "旁观"),
            ("resume", "旁观"),
            ("fork-worker", "旁观", "副本"),
            ("rename", "旁观", "新名"),
            ("compact", "旁观"),
            ("set-model", "旁观", "bad"),
            ("context", "旁观"),
            ("pause", "@me"),
            ("fork-self", "尚无完成轮次"),
        ):
            with self.subTest(args=args), self.assertRaises(RequestError):
                self.cli(*args)
        with self.assertRaises(RequestError):
            self.s.peer("forged", dict(action="pause", name="复核"))
        with self.assertRaises(RequestError):
            self.s.action(dict(action="pause", name="复核"))
        with self.s.db:
            self.s.db.execute("UPDATE messages SET rework='active' WHERE state='running'")
        with self.assertRaises(RequestError):
            self.cli("pause", "复核")

    def test_adjust_effort_and_switch_model(self):
        models = {
            "gpt-6-luna": {"default": "medium", "efforts": ["low", "xhigh"]},
            "gpt-6.3-astra": {"default": "high", "efforts": ["medium", "high"]},
        }
        self.enterContext(patch.object(agent_tools, "models", return_value=models))
        with self.assertRaises(RequestError):
            self.cli("set-effort", "复核", "low")
        with self.s.db:
            self.s.db.execute("UPDATE agents SET thread='pinned' WHERE sid=?", (self.worker,))
        self.cli("set-model", "复核", "gpt-6-luna", "--effort", "xhigh")
        self.cli("set-effort", "复核", "low")
        self.assertEqual(self.cli("context", "复核")["next_effort"], "low")
        self.cli("set-model", "复核", "gpt-6.3-astra", "--effort", "high")
        for who in ("复核", "旁观", "@me"):
            with self.assertRaises(RequestError):
                self.cli("set-effort", who, "xhigh")
        worker = self.s.by_sid(self.worker)
        self.assertEqual((worker["thread"], worker["worker_model"], worker["worker_effort"]),
                         ("pinned", "gpt-6.3-astra", "high"))
        main = self.s.action(dict(action="create", name="本体", memory={"identity": "保留"}))
        with self.s.db:
            self.s.db.execute("UPDATE agents SET thread=NULL WHERE sid=?", (self.owner,))
        self.active("本体")
        self.cli("set-effort", "@me", "medium")
        self.assertEqual(self.cli("context")["next_effort"], "medium")
        self.assertEqual(json.loads(self.s.by_sid(main["sid"])["memory"])["identity"], "保留")
        with self.assertRaises(RequestError):
            self.cli("set-model", "@me", "gpt-6-luna")

    def test_pause_restart_resume(self):
        self.cli("pause", "复核")
        job = self.cli("send", "复核", "保留委托", "--worker")
        self.s.close()
        self.s = Space(self.root)
        self.assertTrue(self.s.agent("复核")["worker_paused"])
        with patch.object(delivery, "dispatch") as dispatch:
            self.s.tick()
            dispatch.assert_not_called()
            with self.s.db:
                self.s.db.execute("UPDATE messages SET state='running' WHERE id='turn-负责人'")
            self.cli("resume", "复核")
            self.s.tick()
            self.assertEqual(dispatch.call_args.args[1]["id"], job["id"])
        self.cli("pause", "复核")
        self.cli("release", "复核")
        self.assertFalse(self.s.agent("复核")["worker_paused"])
        with self.assertRaises(RequestError):
            self.cli("pause", "复核")

    def test_handoff(self):
        args = ("handoff", "复核", "项目已构建，请核对证据", "--key", "same")
        job = self.cli(*args)
        self.assertEqual(job, self.cli(*args))
        self.assertEqual(self.s.one("SELECT count(*) FROM messages WHERE name='复核'")[0], 1)
        self.assertIn("项目交接", self.cli("status", job["id"])["body"])
        self.assertEqual(self.cli("rename", "复核", "复核二")["sid"], self.worker)
        self.assertEqual(self.cli("handoff", "复核二", *args[2:]), job)

    def test_group(self):
        group = self.cli("chat-create", "进展", "复核")["room"]
        self.cli("group-manage", group, "rename", "第一组")
        self.cli("group-manage", group, "notice", "公告", "--key", "notice")
        self.cli("group-manage", group, "add", "旁观")
        self.assertEqual(self.s.one("SELECT title FROM rooms WHERE id=?", group)[0], "第一组")
        self.assertEqual(self.s.one("SELECT sid FROM posts WHERE kind='notice'")[0], self.owner)
        self.assertEqual(self.s.one("SELECT sid FROM posts WHERE kind='membership'")[0], self.owner)
        self.assertFalse(self.s.one("SELECT 1 FROM messages WHERE state='queued'"))
        with self.assertRaises(RequestError):
            self.cli("group-manage", group, "remove", "负责人")
        self.cli("group-manage", group, "remove", "旁观")
        self.assertFalse(self.s.one("SELECT 1 FROM members WHERE room=? AND sid=?", group, self.other))
        for room in (
            self.s.action(dict(action="chat-create", title="主人建群", members=[self.owner]))["room"],
            self.cli("chat-dm", "复核")["room"],
        ):
            with self.assertRaises(RequestError):
                self.cli("group-manage", room, "notice", "越权")
        with self.assertRaises(RequestError):
            self.s.peer("active", dict(action="chat-send", kind="announce", room=group, text="全员"))

    def test_group_subscription(self):
        room = self.cli("chat-create", "进展", "复核")["room"]
        args = ("subscribe", "group", room)
        self.assertEqual(self.cli(*args), self.cli(*args))
        self.cli("chat-send", room, "自己说")
        self.assertEqual(len(self.cli("subscriptions")), 1)
        post = self.s.action(dict(action="chat-send", room=room, text="同伴留言"))
        self.s.action(dict(action="chat-send", room=room, text="第二条"))
        row = self.s.one("SELECT * FROM messages WHERE state='queued'")
        self.assertIn("thread ", row["body"])
        self.assertIn(f"#{post['id']} ", row["body"])
        self.assertIn("北京时间", row["body"])
        self.assertTrue(row["body"].endswith("\n同伴留言"))
        self.assertNotIn("第二条", row["body"])
        peer_history = self.s.action(dict(action="read", name="负责人"), sender="复核")
        self.assertNotIn("同伴留言", str(peer_history))
        self.assertEqual(self.cli("subscriptions"), [])
        self.cli(*args)
        self.s.action(dict(action="chat-send", room=room, text="@负责人 请查收"))
        self.assertEqual(self.cli("subscriptions"), [])
        self.assertEqual(self.s.one("SELECT count(*) FROM messages WHERE state='queued'")[0], 2)
        self.cli(*args)
        self.s.action(dict(action="chat-remove", room=room, members=[self.owner]))
        self.assertFalse(self.s.one("SELECT 1 FROM messages WHERE state='queued'"))
        self.assertEqual(self.cli("subscriptions"), [])
        with self.assertRaises(RequestError):
            self.cli(*args)

    def test_overlapping_subscriptions(self):
        self.cli("subscribe", "agent", "复核")
        self.cli("subscribe", "agent", "复核", "--event", "agent.crashed")
        self.cli("subscribe", "agent", "复核", "--event", "turn.failed")
        self.s.triggers.pending.append(("agent.crashed", "复核", None))
        self.s.triggers.fire()
        self.assertEqual([r["event"] for r in self.cli("subscriptions")], ["turn.failed"])
        self.assertEqual(self.s.one("SELECT count(*) FROM messages WHERE state='queued'")[0], 1)

    def test_release_before_compact(self):
        self.cli("pause", "复核")
        request = self.cli("compact", "复核")
        work = self.cli("send", "复核", "继续既有委托", "--worker")
        self.cli("release", "复核")
        self.assertEqual(self.cli("status", work["id"])["state"], "queued")
        self.assertEqual(self.cli("status", request["id"])["state"], "cancelled")

    def test_delete_owner_before_compact(self):
        self.cli("pause", "复核")
        request = self.cli("compact", "复核")
        with self.s.db:
            self.s.db.execute("UPDATE agents SET worker_model='demo',worker_effort='high' WHERE sid=?", (self.worker,))
            self.s.db.execute("UPDATE messages SET state='completed' WHERE state='running'")
        self.s.sessions.delete(self.s.by_sid(self.owner), direct=True)
        worker = self.s.by_sid(self.worker)
        self.assertFalse(worker["worker_paused"])
        self.assertIsNone(worker["worker_model"])
        self.assertIsNone(worker["worker_effort"])
        self.assertEqual(self.s.one("SELECT state FROM messages WHERE id=?", request["id"])[0], "cancelled")

    def test_file(self):
        for path in ("../private", "/etc/passwd"):
            with self.assertRaises(RequestError):
                self.cli("subscribe", "file", path)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.cli("subscribe", "file", "file", "--event", "turn.failed")
        self.cli("subscribe", "file", "result")
        (self.s.archive.root / "workspace" / "result").write_text("new")
        self.s.close()
        self.s = Space(self.root)
        self.s.triggers.poll(force=True)
        self.assertEqual(self.s.one("SELECT count(*) FROM messages WHERE state='queued'")[0], 1)
        self.assertFalse(self.s.one("SELECT * FROM subscriptions"))

    def test_agent_subscription(self):
        sub = self.cli("subscribe", "agent", "复核", "--event", "turn.failed")
        self.cli("rename", "复核", "复核二")
        self.assertEqual(self.cli("subscriptions")[0]["target"], "复核二")
        self.assertFalse(self.cli("unsubscribe", "wrong")["cancelled"])
        self.assertTrue(self.cli("unsubscribe", sub["id"])["cancelled"])
        self.cli("subscribe", "agent", "复核二", "--event", "agent.crashed")
        self.s.triggers.pending.extend([("agent.crashed", "复核二", None)] * 2)
        self.s.triggers.fire()
        self.assertEqual(self.cli("subscriptions"), [])
        self.assertEqual(self.s.one("SELECT count(*) FROM messages WHERE state='queued'")[0], 1)


if __name__ == "__main__":
    unittest.main()
