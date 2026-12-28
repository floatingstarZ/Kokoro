"""Synthetic Space and native RPC only. Exercise the production queue and peer boundary."""

import json
import os
import queue
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from kokoro.codex import memory_io
from kokoro.core import chat, chat_activity, long_memory, subscriptions
from kokoro.core.space import Space
from kokoro.errors import RequestError
from kokoro.web.server import Handler, WebServer


class Native:
    connected = True

    def __init__(self, space):
        self.s = space
        self.events = queue.Queue()
        self.starts = {}
        self.steers = []

    def request(self, method, params):
        if method == "thread/start":
            thread = str(uuid4())
            path = self.s.home / "sessions/2026/12/25" / f"rollout-2026-12-25T00-00-00-{thread}.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"type": "session_meta", "payload": {"id": thread}}) + "\n")
            return {"thread": {"id": thread}}
        if method == "thread/resume":
            return {"thread": {"id": params["threadId"], "name": "test"}}
        if method == "thread/name/set":
            return {}
        if method == "turn/steer":
            self.steers.append(params)
            return {"turnId": params["expectedTurnId"]}
        if method != "turn/start":
            raise AssertionError(method)
        turn = uuid4().hex
        self.starts[turn] = params["input"][0]["text"]
        self.events.put({"method": "turn/started", "params": {"threadId": params["threadId"], "turn": {"id": turn}}})
        self.events.put({"method": "item/started", "params": {"threadId": params["threadId"], "turnId": turn,
            "item": {"type": "userMessage", "id": "synthetic", "content": params["input"]}}})
        return {"turn": {"id": turn}}

    def drain(self):
        pass

    def disconnect(self):
        self.connected = False


class Activity(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, clear=True, HOME=str(self.root), PATH=os.environ["PATH"],
            KOKORO_SPACES=str(self.root / "spaces"), KOKORO_NATIVE_HOME=str(self.root / "empty")))
        self.enterContext(patch("kokoro.core.space.Codex", side_effect=AssertionError("no live Codex")))
        self.start()
        self.addCleanup(lambda: self.s.close())
        self.ids = {name: self.s.sessions.create(name)["sid"] for name in ("甲", "乙", "丙", "外")}
        self.room = self.create("讨论组", "甲乙丙")

    def start(self):
        self.s = Space(self.root)
        self.native = self.s.client = Native(self.s)

    def restart(self):
        self.s.close()
        self.start()

    def create(self, title, people):
        return self.s.action({"action": "chat-create", "title": title, "members": [self.ids[n] for n in people]})["room"]

    def send(self, text, sender="user", **kw):
        room = kw.pop("room", self.room)
        return self.s.action(dict(action="chat-send", room=room, text=text, **kw), sender=sender)["id"]

    def peer(self, name, action, /, **kw):
        return self.s.peer(self.s.agent(name)["thread"], dict(action=action, **kw))

    def running(self, name):
        return self.s.one("SELECT * FROM messages WHERE name=? AND state='running'", name)

    def finish(self, name, final=""):
        row = self.running(name)
        self.assertTrue(row)
        turn = {"id": row["turn"], "status": "completed", "items": [{"type": "agentMessage", "text": final}]}
        self.native.events.put({"method": "turn/completed",
                                    "params": {"threadId": self.s.agent(name)["thread"], "turn": turn}})
        self.s.drain()

    def tick(self):
        self.s.tick()
        self.s.drain()
        self.assertFalse(self.s.rows("SELECT id,output FROM messages WHERE state='failed'"))

    def listen(self, name):
        row = self.running(name)
        self.assertTrue(row and row["id"].startswith(chat_activity.PREFIX), name)
        self.assertNotEqual(row["sender"], "user")
        self.assertIsNone(row["timer_id"])
        self.assertEqual(row["depth"], 1)
        self.assertEqual(row["body"], self.native.starts[row["turn"]])
        self.assertFalse(long_memory.private_input(row["body"]))
        return row["body"]

    def test_idle_owner_post_is_private_and_silent(self):
        post = self.send("计划已经更新，私密样例勿转发", request_id="once")
        self.assertEqual(post, self.send("计划已经更新，私密样例勿转发", request_id="once"))
        self.assertFalse(self.s.one("SELECT 1 FROM messages"))
        self.tick()
        self.assertEqual(len(self.native.starts), 3)
        self.assertIsNone(self.running("外"))
        for name in "甲乙丙":
            body = self.listen(name)
            for label in ("旁听", "讨论组", "主人", f"#{post}", f"thread {post} --room {self.room}"):
                self.assertIn(label, body)
            self.assertIn("私密样例", body)
            self.assertIn("北京时间", body)
            thread = self.peer(name, "chat-focus", mode="thread", post=post, room="@here")
            self.assertIn("私密样例", thread["items"][0]["body"])
            self.assertEqual(thread["counts"]["todo"], 0)
            self.finish(name, "@外 仅作内部输出")
        self.tick()
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 1)
        self.assertFalse(self.s.one("SELECT 1 FROM members WHERE seen OR caught"))
        for table in ("inbox", "chat_done", "replies", "timers", "heartbeats"):
            self.assertFalse(self.s.one("SELECT 1 FROM " + table), table)
        self.assertFalse(self.s.action({"action": "read", "name": "乙"}, sender="甲"))
        self.assertEqual(len(self.native.starts), 3)

    def test_running_member_receives_text_and_time_without_an_extra_turn(self):
        self.s.action({"action": "send", "name": "甲", "text": "原任务"})
        self.tick()
        turn = self.running("甲")["turn"]
        ids = [self.send(body, "乙") for body in ("普通消息", "@甲 第二条")]
        self.tick()
        self.assertEqual(self.running("甲")["turn"], turn)
        self.assertEqual(len(self.native.steers), 2)
        for rpc, post in zip(self.native.steers, ids):
            self.assertEqual(rpc["expectedTurnId"], turn)
            text = rpc["input"][0]["text"]
            item = self.s.one("SELECT body,ts FROM posts WHERE id=?", post)
            self.assertIn(f"#{post} · {chat_activity.stamp(item['ts'])}", text)
            self.assertIn(item["body"], text)
            self.assertFalse(long_memory.private_input(text))
        self.assertIn("普通消息", self.listen("丙"))
        self.assertIn("第二条", self.listen("丙"))
        self.finish("甲", "只回答原工作")
        self.finish("丙")
        self.tick()
        self.assertFalse(self.running("甲"))
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 2)
        self.assertFalse(self.s.action({"action":"read","name":"甲"},sender="外")[0]["output"])

    def test_busy_merge_offline_resume_and_regular_queue_priority(self):
        self.s.action({"action": "send", "name": "甲", "text": "原任务"})
        self.tick()
        turn = self.running("甲")["turn"]
        # Unavailable native routes must still deliver all posts on resume.
        self.s.loaded.clear()
        for i in range(30):
            last = self.send(f"普通发言 {i}", "乙")
            self.s.loaded.clear()
            self.tick()
        self.assertEqual(self.running("甲")["turn"], turn)
        self.assertFalse(self.native.steers)
        self.assertFalse(self.running("乙"))
        self.assertEqual(self.s.one("SELECT total FROM chat_activity WHERE sid=?", self.ids["甲"])[0], 30)
        self.finish("甲")
        self.finish("丙")
        self.s.action({"action": "send", "name": "甲", "text": "优先任务"})
        self.restart()
        self.tick()
        self.assertEqual(self.running("甲")["body"], "优先任务")
        self.assertIn("29 条", self.listen("丙"))
        self.finish("甲")
        self.finish("丙")
        self.tick()
        text = self.listen("甲")
        self.assertIn("30 条", text)
        self.assertIn(f"#{last} 来自同伴 乙", text)
        self.assertEqual(len(self.peer("甲", "chat-focus", room=self.room, mode="search", since=0, limit=50)["items"]), 30)
        self.finish("甲")
        self.restart()
        self.tick()
        self.assertFalse(self.native.starts)

    def test_subscription_body_cannot_claim_the_next_post(self):
        subscriptions.manage(self.s, self.s.agent("甲"), {"action": "subscribe", "kind": "group", "target": self.room})
        self.s.action({"action": "send", "name": "甲", "text": "其他任务"})
        self.tick()
        first = self.send("下一条会是 #2 吗", "乙")
        second = self.send("后续内容", "乙")
        self.assertEqual((first, second), (1, 2))
        self.tick()
        texts = [x["input"][0]["text"] for x in self.native.steers]
        self.assertEqual(len(texts), 2)
        self.assertIn("下一条会是", texts[0])
        self.assertIn("后续内容", texts[1])
        self.assertFalse(self.s.one("SELECT 1 FROM chat_feed WHERE sid=?", self.ids["甲"]))
        self.assertFalse(self.s.one("SELECT 1 FROM chat_activity WHERE sid=? AND first_post IS NOT NULL", self.ids["甲"]))

    def test_direct_subscribed_and_reply_routes(self):
        for name in "乙丙":
            subscriptions.manage(self.s, self.s.agent(name), {"action": "subscribe", "kind": "group", "target": self.room})
        post = self.send("@乙 @乙 请核对", "甲")
        self.tick()
        self.assertIsNone(self.running("甲"))
        job = self.running("乙")
        self.assertTrue(job["id"].startswith("chat-job-"))
        self.assertIn(f"直接通知 #{post}", self.native.starts[job["turn"]])
        self.assertTrue(self.running("丙")["id"].startswith("chat-signal-"))
        self.assertIn("同伴 甲", self.running("丙")["body"])
        self.assertFalse(long_memory.private_input(self.running("丙")["body"]))
        self.assertFalse(self.s.one("SELECT 1 FROM chat_activity WHERE first_post IS NOT NULL"))
        self.finish("丙")
        self.peer("乙", "chat-reply", post=post, text="请确认下一步？")
        self.finish("乙", "私有终答")
        self.tick()
        receipt = self.running("甲")
        self.assertTrue(receipt["id"].startswith("chat-receipt-"))
        self.assertIn("同伴 乙", self.listen("丙"))
        self.assertFalse(self.running("乙"))
        self.finish("丙")
        self.finish("甲", "不会自动回群")
        self.tick()
        self.assertEqual(len(self.native.starts), 4)
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 2)

    def test_first_reply_does_not_hide_the_second_members_reply_route(self):
        post = self.send("@所有人 请各自回复")
        self.tick()
        turn = self.running("乙")["turn"]
        self.peer("甲", "chat-send", room="@here", reply_to=post, text="先到")
        self.finish("甲", "不发到群里")
        self.tick()
        steer = next(x for x in self.native.steers if x["expectedTurnId"] == turn)
        text = steer["input"][0]["text"]
        self.assertIn("先到", text)
        self.assertIn(f"chat-reply {post}", self.native.starts[turn])
        self.assertIn(f"原帖请用 chat-reply {post}", text)
        self.assertIn("不会自动", text)
        reply = self.peer("乙", "chat-reply", post=post, text="后到")["id"]
        self.finish("乙", "这句不公开")
        self.finish("丙", "沉默者的私有终答")
        posts = self.s.rows("SELECT id,body FROM posts WHERE reply=? ORDER BY id", post)
        self.assertEqual([row["body"] for row in posts], ["先到", "后到"])
        self.assertEqual(posts[-1]["id"], reply)
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 3)

    def test_private_primary_and_incoming_group_keep_separate_reply_ids(self):
        dm = self.s.action({"action": "chat-dm", "sid": self.ids["甲"]})["room"]
        original = self.send("私聊原文", room=dm)
        self.tick()
        follow = self.send("@甲 群里也有个问题", "乙")
        self.tick()
        text = self.native.steers[0]["input"][0]["text"]
        self.assertIn(f"原帖请用 chat-reply {original}", text)
        self.assertIn(f"chat-reply {follow}", text)
        self.assertNotIn("私聊原文", text)
        self.peer("甲", "chat-reply", post=follow, text="仅给群里")
        self.peer("甲", "chat-reply", post=original, text="仅给私聊")
        self.send("又一条群消息", "乙")
        self.tick()
        steers = [x["input"][0]["text"] for x in self.native.steers
                  if x["threadId"] == self.s.agent("甲")["thread"]]
        self.assertIn("又一条群消息", steers[-1])
        self.assertNotIn("chat-reply", steers[-1])
        self.finish("甲", "混合终答不得转发")
        self.assertEqual(self.s.one("SELECT body FROM posts WHERE room=? AND reply=?", dm, original)[0], "仅给私聊")
        self.assertEqual(self.s.one("SELECT body FROM posts WHERE room=? AND reply=?", self.room, follow)[0], "仅给群里")
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 5)

    def test_group_handled_while_busy_stays_handled_after_restart(self):
        post = self.send("@甲 @乙 @丙 留一个意见")
        self.s.action({"action": "chat-reply", "post": post, "text": "同意"}, sender="甲")
        self.s.action({"action": "chat-done", "post": post, "room": self.room}, sender="乙")
        self.restart()
        self.tick()
        # 乙 can still hear about 甲's new reply, but cannot rerun the original.
        self.assertIsNone(self.running("甲"))
        self.assertTrue(self.running("乙")["id"].startswith("chat-listen-"))
        self.assertTrue(self.running("丙")["id"].startswith("chat-job-"))
        self.assertEqual(len(self.native.starts), 2)

    def test_explicit_reply_mentions_and_private_room(self):
        private = self.s.action({"action": "chat-dm", "name": "乙"}, sender="甲")["room"]
        dm = self.send("私信内容", "甲", room=private)
        self.s.action({"action": "chat-reply", "post": dm, "text": "私聊答复"}, sender="乙")
        self.tick()
        self.assertEqual(len(self.native.starts), 2)
        self.assertIn("私聊答复", self.listen("甲"))
        self.finish("甲")
        self.finish("乙")
        post = self.send("@甲 请看看")
        self.tick()
        reply = self.peer("甲", "chat-reply", post=post, text="@乙 看看")["id"]
        self.assertEqual(reply, self.peer("甲", "chat-reply", post=post, text="@乙 看看")["id"])
        self.finish("甲", "绝不重复发言")
        for name in "乙丙":
            self.assertNotIn("私信", self.listen(name))
            with self.assertRaises(RequestError):
                self.peer(name, "chat-focus", mode="thread", room="@here", post=dm)
            self.finish(name)
        self.tick()
        self.assertTrue(self.running("乙")["id"].startswith("chat-job-"))
        self.assertIn(f"#{reply}", self.listen("丙"))
        self.assertFalse(self.running("甲"))
        self.assertEqual(self.s.one("SELECT count(*) FROM inbox WHERE post=?", reply)[0], 1)

    def test_live_invitation_during_listener_keeps_both_reply_routes(self):
        early = self.send("先旁听", "乙")
        self.tick()
        self.listen("甲")
        turn = self.running("甲")["turn"]
        post = self.send("@所有人 需要明确回帖")
        self.tick()
        text = next(x["input"][0]["text"] for x in self.native.steers if x["expectedTurnId"] == turn)
        self.assertIn(f"chat-reply {post}", text)
        for params in (dict(post=post, room="other"), dict(post=post, quote=early),
                       dict(post=post, as_sid=self.ids["丙"])):
            with self.subTest(params=params), self.assertRaises(RequestError):
                self.peer("甲", "chat-reply", **{"text": "测试", **params})
        self.peer("甲", "chat-reply", post=early, text="@乙 先回应你")
        answer = self.peer("甲", "chat-reply", post=post, text="我能回了？")
        self.assertEqual(answer, self.peer("甲", "chat-reply", post=post, text="我能回了？"))
        self.assertFalse(self.s.one("SELECT 1 FROM inbox WHERE post=?", answer["id"]))
        with self.assertRaises(RequestError):
            self.peer("甲", "chat-reply", post=post, text="不能重复")
        self.finish("甲", "旁听终答不公开")
        self.tick()
        self.assertFalse(self.running("甲"))
        self.assertEqual(self.s.one("SELECT body FROM posts WHERE reply=?", post)[0], "我能回了？")
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 4)

    def test_other_room_invitation_can_be_answered_in_place(self):
        other = self.create("另外一组", "甲乙")
        self.send("先旁听", "乙")
        self.tick()
        self.listen("甲")
        turn = self.running("甲")["turn"]
        post = self.send("@甲 需要明确回帖", room=other)
        self.tick()
        text = next(x["input"][0]["text"] for x in self.native.steers if x["expectedTurnId"] == turn)
        self.assertIn(other, text)
        self.assertIn(f"chat-reply {post}", text)
        with self.assertRaises(RequestError):
            self.peer("甲", "chat-send", room="@here", reply_to=post, text="不能串群")
        self.peer("甲", "chat-send", room=other, reply_to=post, text="我能回了")
        self.finish("甲", "旁听终答不公开")
        self.tick()
        self.assertFalse(self.running("甲"))
        self.assertEqual(self.s.one("SELECT body FROM posts WHERE reply=?", post)[0], "我能回了")
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 3)

    def test_multiple_explicit_posts_without_delegation_or_automatic_echo(self):
        post = self.send("大家好")
        other = self.create("另一组", "外")
        self.tick()
        for name in "甲乙丙":
            self.listen(name)
            for action, fields in [
                ("send", {"name": "外", "text": "派工"}), ("timer", {"name": "甲", "text": "任务"}),
                ("heartbeat", {"seconds": 1}), ("worker", {"name": "新人"}),
                ("chat-done", {"post": post, "room": "@here"}),
                ("chat-caught", {"room": self.room, "through": post}), ("chat-inbox", {"room": "@here", "mark": True}),
                ("chat-focus", {"room": other, "mode": "search"}), ("chat-send", {"room": other, "text": "串群"}),
                ("chat-send", {"room": "@here", "text": "冒充", "kind": "announce"}),
                ("chat-send", {"room": "@here", "text": "@外 唤醒"}),
                ("chat-send", {"room": "@here", "text": "越权加急", "kind": "urgent"}),
            ]:
                with self.subTest(action=action, fields=fields), self.assertRaises(RequestError):
                    self.peer(name, action, **fields)
            message = {"room": "@here", "text": "自主接话", "request_id": "speak"}
            result = self.peer(name, "chat-send", **message)
            self.assertEqual(self.peer(name, "chat-send", **message), result)
            self.peer(name, "chat-send", room=self.room, text="再次接话", quote=post)
            self.finish(name, "不应出现")
        self.tick()
        for name in "甲乙丙":
            self.assertIn("再次接话", self.listen(name))
            self.finish(name, "@甲 接力")
        for _ in range(4):
            self.tick()
        self.assertEqual(len(self.native.starts), 6)
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 7)
        self.assertFalse(self.s.one("SELECT 1 FROM inbox"))
        self.assertFalse(self.s.one("SELECT 1 FROM members WHERE seen OR caught"))

    def test_leave_rejoin_clears_pending_and_revokes_running_listener(self):
        def rejoin(name):
            for op in ("chat-remove", "chat-add"):
                self.s.action({"action": op, "members": [self.ids[name]], "room": self.room})
        old = self.send("退群前的敏感内容")
        rejoin("丙")
        self.tick()
        self.assertFalse(self.running("丙"))
        self.listen("甲")
        rejoin("甲")
        with self.assertRaises(RequestError):
            self.peer("甲", "chat-send", room="@here", text="过期的接话权")
        new = self.send("重新入群后")
        with self.assertRaises(RequestError):
            self.peer("甲", "chat-focus", room=self.room, mode="thread", post=new)
        self.finish("甲")
        self.tick()
        for name in "甲丙":
            self.assertIn(f"#{new}", self.listen(name))
            self.assertNotIn(f"#{old} ", self.listen(name))
            with self.assertRaises(RequestError):
                self.peer(name, "chat-focus", room=self.room, mode="thread", post=old)
            seen = self.peer(name, "chat-focus", room="@here", mode="search", since=0)
            self.assertNotIn("退群前", str(seen))

    def test_migration_does_not_replay_old_posts_and_does_not_move_read_cursors(self):
        old = self.send("迁移前")
        with self.s.db:
            self.s.db.execute("DROP TRIGGER chat_leave")
            self.s.db.execute("DROP TABLE chat_activity")
            self.s.db.execute("UPDATE members SET seen=?,caught=?", (old, old))
        self.restart()
        chat.init(self.s.db)
        self.tick()
        self.assertFalse(self.native.starts)
        new = self.send("迁移后")
        self.restart()
        self.tick()
        self.assertIn("1 条", self.listen("乙"))
        self.assertIn(f"#{new}", self.listen("乙"))
        self.assertFalse(self.s.one("SELECT 1 FROM members WHERE seen!=? OR caught!=?", old, old))

    def test_paused_busy_closed_and_scoped_members(self):
        with self.s.db:
            self.s.db.execute("UPDATE agents SET worker_paused=1 WHERE name='甲'")
            self.s.db.execute("UPDATE agents SET closed_at=1 WHERE name='乙'")
            self.s.db.execute("UPDATE agents SET patrol_sid=? WHERE name='丙'", (self.ids["甲"],))
        self.send("第一轮")
        self.tick()
        self.assertFalse(self.native.starts)
        self.s.scope = (self.ids["甲"], self.ids["外"])
        with self.s.db:
            self.s.db.execute("UPDATE agents SET worker_paused=0,closed_at=NULL,patrol_sid=NULL")
            self.s.db.execute("UPDATE agents SET owner_sid=? WHERE name='乙'", (self.ids["甲"],))
        self.tick()
        self.listen("甲")
        self.assertFalse(self.running("乙"))
        self.assertFalse(self.running("丙"))
        self.send("第二轮")
        self.tick()
        self.assertIn("1 条", self.listen("丙"))
        self.assertFalse(self.running("乙"))
        self.assertEqual(len(self.native.starts), 2)

    def test_urgent_steer_and_everyone_announcements_are_not_duplicated(self):
        self.s.action({"action": "send", "name": "乙", "text": "正在执行"})
        self.tick()
        turn = self.running("乙")["turn"]
        post = self.send("@乙 请核对", kind="urgent")
        self.assertEqual(len(self.native.steers), 1)
        self.assertIn(f"#{post}", self.native.steers[0]["input"][0]["text"])
        self.assertEqual(self.running("乙")["turn"], turn)
        self.finish("乙")
        self.tick()
        self.assertFalse(self.running("乙"))
        for name in "甲丙":
            self.listen(name)
            self.finish(name)
        self.send("全员通知", kind="announce")
        self.tick()
        for name in "甲乙丙":
            self.assertTrue(self.running(name)["id"].startswith("chat-job-"))
            self.finish(name)
        self.tick()
        self.assertEqual(len(self.native.starts), 6)
        self.assertFalse(self.s.one("SELECT 1 FROM chat_activity WHERE first_post IS NOT NULL"))

    def test_idle_waits_for_uncertain_job_then_respects_slot_limit_and_room_order(self):
        self.s.agent_limit = 1
        other = self.create("单独讨论", "甲")
        with self.s.db:
            self.s.enqueue("unknown", "甲", "user", "等待核实", None, 0)
            self.s.db.execute("UPDATE messages SET state='unknown' WHERE id='unknown'")
        self.send("较早")
        self.send("较晚", room=other)
        self.tick()
        self.assertFalse(self.running("甲"))
        self.assertEqual(self.s.running_count(), 1)
        for name in "乙丙":
            if self.running(name):
                self.finish(name)
        with self.s.db:
            self.s.db.execute("UPDATE messages SET state='unconfirmed' WHERE id='unknown'")
        turns = []
        for _ in range(3):
            self.tick()
            self.assertEqual(self.s.running_count(), 1)
            name = self.s.one("SELECT name FROM messages WHERE state='running'")[0]
            if name == "甲":
                turns.append(self.listen(name))
            self.finish(name)
        self.assertIn(self.room, turns[0])
        self.assertIn(other, turns[1])

    def test_deletion_name_reuse_and_one_shot_agent_subscription(self):
        subscriptions.manage(self.s, self.s.agent("外"),
                             {"action": "subscribe", "kind": "agent", "target": "甲", "event": "turn.completed"})
        self.send("不应暴露")
        self.s.action({"action": "delete", "name": "乙", "sid": self.ids["乙"], "direct": True})
        new = self.s.sessions.create("乙")
        self.assertNotEqual(new["sid"], self.ids["乙"])
        self.tick()
        self.assertFalse(self.running("乙"))
        self.finish("甲", "静默")
        self.tick()
        self.assertFalse(self.running("外"))
        self.assertTrue(self.s.one("SELECT 1 FROM subscriptions WHERE target=?", self.ids["甲"]))
        self.assertFalse(self.s.one("SELECT 1 FROM chat_activity WHERE sid=?", self.ids["乙"]))

    def test_claim_survives_crash_before_dispatch_and_leave_cancels_claim(self):
        self.send("已入队")
        claimed = list(chat_activity.ready(self.s))
        self.assertEqual(len(claimed), 3)
        self.s.action({"action": "chat-remove", "room": self.room, "members": [self.ids["乙"]]})
        self.s.action({"action": "chat-add", "room": self.room, "members": [self.ids["乙"]]})
        self.restart()
        self.tick()
        self.assertEqual(len(self.native.starts), 2)
        self.assertFalse(self.running("乙"))
        for name in "甲丙":
            self.listen(name)
            self.finish(name)
        self.tick()
        self.assertEqual(len(self.native.starts), 2)

    def test_restart_rechecks_staged_claims_after_normal_work_and_permissions(self):
        self.send("中断前")
        self.assertEqual(len(list(chat_activity.ready(self.s))), 3)
        self.restart()
        self.s.scope = (self.ids["甲"], self.ids["外"])
        with self.s.db:
            self.s.db.execute("UPDATE agents SET owner_sid=? WHERE name='乙'", (self.ids["甲"],))
            self.s.db.execute("UPDATE agents SET patrol_sid=? WHERE name='丙'", (self.ids["甲"],))
        self.s.action({"action": "send", "name": "甲", "text": "优先任务"})
        self.send("中断后")
        self.tick()
        self.assertEqual(self.running("甲")["body"], "优先任务")
        self.finish("甲")
        self.tick()
        self.assertIn("2 条", self.listen("甲"))
        self.assertEqual(len(self.native.starts), 2)

    def test_restart_after_sending_never_replays_an_uncertain_start(self):
        self.send("确认丢失")
        for row in chat_activity.ready(self.s):
            with self.s.db:
                self.s.db.execute("UPDATE messages SET state='sending' WHERE id=?", (row["id"],))
                chat_activity.sending(self.s, row["id"])
        self.restart()
        with self.s.db:
            self.s.db.execute("UPDATE messages SET state='unconfirmed' WHERE state='unknown'")
        self.tick()
        self.assertFalse(self.native.starts)
        self.assertFalse(self.s.one("SELECT 1 FROM chat_activity WHERE first_post IS NOT NULL"))

    def test_rejected_start_no_spin_then_recover_without_replaying_other_members(self):
        self.send("离线期间")
        load = self.s.load

        def offline(name):
            if name == "甲":
                raise RequestError("offline")
            return load(name)

        with patch.object(self.s, "load", side_effect=offline):
            for _ in range(4):
                self.s.tick()
        self.assertEqual(self.s.one("SELECT count(*) FROM messages WHERE state='failed'")[0], 1)
        for name in "乙丙":
            self.finish(name)
        self.restart()
        self.s.tick()  # Keep the first, failed attempt in the audit history.
        self.s.drain()
        self.listen("甲")
        self.assertEqual(len(self.native.starts), 1)

    def test_real_skill_http_and_no_delegation_in_flow(self):
        post = self.send("合成群聊正文")
        self.tick()
        http = self.enterContext(WebServer(("127.0.0.1", 0), Handler))
        self.addCleanup(http.terminal.shutdown)
        http.space = self.s
        http.stats = SimpleNamespace(latest=None)
        http.stopping = threading.Event()
        threading.Thread(target=http.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(http.shutdown)
        cli = Path(__file__).resolve().parents[1] / "shared/skills/kokoro-space/scripts/peers.py"

        def command(*args):
            return subprocess.check_output([sys.executable, "-B", cli, *args], text=True, timeout=10,
                env={**os.environ, "KOKORO_PORT": str(http.server_port),
                     "CODEX_THREAD_ID": self.s.agent("甲")["thread"]})

        self.assertIn("合成群聊正文", command("thread", str(post), "--room", self.room))
        self.assertIn("合成群聊正文", command("history", "@here", "--since", "0"))
        self.assertFalse(self.s.one("SELECT 1 FROM members WHERE seen OR caught"))
        result = json.loads(command("chat-send", "@here", "主动发言", "--key", "reply"))
        self.assertEqual(self.s.one("SELECT body FROM posts WHERE id=?", result["id"])[0], "主动发言")
        for panel in ("network", "flow"):
            with closing(HTTPConnection("127.0.0.1", http.server_port, timeout=5)) as conn:
                conn.request("POST", "/api", json.dumps({"action": "state", "panel": panel, "flow": True}),
                    {"X-Space-Key": http.access, "Content-Type": "application/json", "X-KoKoRo": "1"})
                self.assertEqual(json.load(conn.getresponse())["flow"], [])

    def test_everyone_sees_each_post_once_with_busy_idle_listener_and_private_interruption(self):
        self.s.action({"action": "send", "name": "甲", "text": "原任务"})
        self.tick()
        self.send("准备", "乙")
        self.tick()
        self.listen("丙")
        self.assertIsNone(self.running("乙"))
        original = self.send("@所有人 请回应")
        self.tick()
        turns = {n: self.running(n)["turn"] for n in "甲乙丙"}
        dm = self.s.action({"action": "chat-dm", "sid": self.ids["丙"]})["room"]
        private = self.send("仅限双方的提示", room=dm)
        self.tick()
        for name in "乙甲丙":
            fields = dict(room=self.room, text=f"{name}到", reply_to=original, request_id="reply")
            result = self.peer(name, "chat-send", **fields)
            self.assertEqual(result, self.peer(name, "chat-send", **fields))
            if name == "丙":
                with self.assertRaises(RequestError):
                    self.peer(name, "chat-send", room=self.room, reply_to=private, text="不能串群")
                with self.assertRaises(RequestError):
                    self.peer(name, "chat-send", room=dm, reply_to=private, text="重用键", request_id="reply")
                self.peer(name, "chat-send", room=dm, reply_to=private, text="只给你")
            self.tick()
        posts = self.s.action(dict(action="chat-inbox", room=self.room))["posts"]
        self.assertEqual([p["reply"] for p in posts], [None, None, original, original, original])
        self.assertEqual([p["body"] for p in posts[2:]], ["乙到", "甲到", "丙到"])
        self.assertEqual([p["state"] for p in posts[1]["targets"]], ["answered"] * 3)
        for name, turn in turns.items():
            self.assertEqual(turn, self.running(name)["turn"])
            inputs = [self.native.starts[turn]] + [rpc["input"][0]["text"] for rpc in self.native.steers
                                                   if rpc["expectedTurnId"] == turn]
            for item in posts[1:]:
                received = [text for text in inputs if item["body"] in text]
                self.assertEqual(len(received), int(item["author"] != name))
                for text in received:
                    self.assertIn(self.room, text)
                    self.assertIn(f"#{item['id']} · {chat_activity.stamp(item['ts'])}", text)
                    if item["reply"]:
                        self.assertIn(f"回复 #{original}", text)
            messages = [text for text in inputs if "仅限双方的提示" in text]
            self.assertEqual(len(messages), int(name == "丙"))
            if messages:
                self.assertIn(dm, messages[0])
            self.finish(name, "原工作私有终答")
        self.tick()
        self.assertEqual(self.s.one("SELECT output FROM messages WHERE turn=?", turns["甲"])[0], "原工作私有终答")
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 7)
        self.assertFalse(self.s.running_count())
        self.assertFalse(self.s.one("SELECT 1 FROM chat_feed"))

    def test_standalone_finals_never_publish_and_dm_ack_reaches_only_recipient(self):
        dm = self.s.action({"action": "chat-dm", "sid": self.ids["甲"]})["room"]
        for body in ("普通私聊", "谢谢！"):
            post = self.send(body, room=dm)
            self.tick()
            text = self.native.starts[self.running("甲")["turn"]]
            for value in (dm, f"#{post}", "北京时间", body, "私聊"):
                self.assertIn(value, text)
            self.assertEqual(self.s.running_count(), 1)
            self.finish("甲", "私有终答")
        self.send("@所有人 可以沉默")
        self.tick()
        for name in "甲乙丙":
            self.finish(name, "@甲 终答不触发投递")
        self.tick()
        self.assertFalse(self.s.running_count())
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 3)

    def test_uncertain_steers_do_not_replay_but_known_rejection_keeps_queue(self):
        from kokoro.infra.app_server import AppServerRpcError

        self.s.action({"action": "send", "name": "甲", "text": "原任务"})
        self.tick()
        for body, error in (("未知", TimeoutError()), ("@甲 未知点名", TimeoutError()),
                            ("@甲 被拒绝", AppServerRpcError("turn/steer", -1, "turn ended"))):
            self.send(body, "乙")
            with patch.object(self.native, "request", side_effect=error):
                chat_activity.push(self.s)
        self.finish("甲")
        self.restart()
        self.tick()
        text = self.native.starts[self.running("甲")["turn"]]
        self.assertIn("被拒绝", text)
        self.assertNotIn("未知", text)
        self.assertEqual(self.s.one("SELECT count(*) FROM chat_steer_pending")[0], 2)
        self.finish("甲")
        self.tick()
        self.assertIsNone(self.running("甲"))

    def test_crash_in_steer_keeps_unconfirmed_post_out_of_idle_queue(self):
        self.s.action({"action": "send", "name": "甲", "text": "原任务"})
        self.tick()
        post = self.send("@甲 待核对", "乙")
        with patch.object(self.native, "request", side_effect=SystemExit), self.assertRaises(SystemExit):
            chat_activity.push(self.s)
        self.restart()
        self.assertEqual(self.s.one("SELECT steered FROM inbox WHERE post=?", post)[0], "unknown")
        self.assertFalse(self.s.one("SELECT 1 FROM chat_feed WHERE post=? AND sid=?", post, self.ids["甲"]))
        self.assertFalse(self.s.one("SELECT 1 FROM messages WHERE name='甲' AND state='queued'"))
        self.assertTrue(self.s.one("SELECT 1 FROM chat_steer_pending WHERE post=?", post))

    def test_no_private_memory_or_native_owner_input(self):
        self.s.load("甲")
        graph = long_memory.graph_path(self.s, self.ids["甲"])
        long_memory.initialize(graph, [])
        with self.s.db:
            self.s.db.execute("UPDATE agents SET memory=? WHERE name='甲'",
                              (json.dumps({"effort": "high", "count": 0, "source": None}),))
        self.send("作为主人发帖也不授予权限")
        self.tick()
        prompt = self.listen("甲")
        row = self.running("甲")
        with closing(sqlite3.connect(graph / "graph.db")) as db:
            memory_io.hook(db, {"prompt": prompt, "turn_id": row["turn"]}, self.s.home, graph)
            self.finish("甲", "不应记入私人经历")
            self.assertFalse(db.execute("SELECT 1 FROM node").fetchone())
        if self.s.one("SELECT 1 FROM sqlite_master WHERE name='native_inputs'"):
            self.assertFalse(self.s.one("SELECT 1 FROM native_inputs WHERE message_id=?", row["id"]))
        self.assertFalse(self.s.one("SELECT 1 FROM replies WHERE message=?", row["id"]))

    def test_listener_speech_consumes_one_subscription_without_duplicate(self):
        self.send("起点", "甲")
        self.tick()
        subscriptions.manage(self.s, self.s.agent("甲"), {"action": "subscribe", "kind": "group", "target": self.room})
        self.peer("乙", "chat-send", room=self.room, text="一次发言")
        self.finish("乙")
        self.finish("丙")
        self.tick()
        self.assertFalse(self.s.one("SELECT 1 FROM subscriptions"))
        self.assertTrue(self.running("甲")["id"].startswith("chat-signal-"))
        self.assertIn("一次发言", self.running("甲")["body"])
        self.finish("甲", "终答不回群")
        self.tick()
        self.assertFalse(self.running("甲"))
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 2)
