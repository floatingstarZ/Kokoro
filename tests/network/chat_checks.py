"""Isolated group, inbox and browser checks, without model traffic."""

import sqlite3
from pathlib import Path
import subprocess
import threading
from unittest.mock import Mock

from kokoro.core import chat, delivery
from kokoro.errors import RequestError
import watch_checks


class Chats(watch_checks.Watch):
    def setUp(self):
        super().setUp()
        self.room = self.do("create", title="发布前夜", members=["a", "b"])["room"]

    def do(self, op, sender="user", **fields):
        return self.s.action(dict(action="chat-" + op, **fields), sender=sender)

    def post(self, body, **fields):
        return self.do("send", room=self.room, text=body, **fields)["id"]

    def finish(self, job, final):
        tid = job["turn"] or "test-" + job["id"]
        if not job["turn"]:
            with self.s.db:
                self.s.db.execute("UPDATE messages SET turn=?,state='running' WHERE id=?", (tid, job["id"]))
        turn = dict(id=tid, status="completed", items=[dict(type="agentMessage", text=final)])
        delivery.handle_event(self.s, dict(method="turn/completed", params=dict(
            threadId=self.s.agent(job["name"])["thread"], turn=turn)))

    def test_handled_posts_do_not_wake_the_same_member_again(self):
        def state(post, sid="a"):
            return self.s.one("""SELECT m.state FROM messages m JOIN inbox i ON i.job=m.id
                                 WHERE i.post=? AND i.sid=?""", post, sid)[0]

        post = self.post("@向导 @安装检查 都能看到吗？")
        other = self.post("@向导 另一件事")
        self.do("inbox", "向导", room=self.room, mark=True)
        self.assertEqual(state(post), "queued")
        self.do("reply", "向导", post=post, text="可以")
        self.assertEqual(state(post), "cancelled")
        self.assertEqual(state(post, "b"), "queued")
        self.assertEqual(state(other), "queued")
        self.assertIn(dict(sid="a", state="answered"), self.do("inbox", room=self.room)["posts"][0]["targets"])
        self.do("done", "安装检查", room=self.room, post=post)
        self.assertEqual(state(post, "b"), "cancelled")
        with self.s.db:
            self.s.db.execute("UPDATE messages SET state='running' WHERE id=(SELECT job FROM inbox WHERE post=?)",
                              (other,))
        self.do("reply", "向导", post=other, text="在跟进")
        self.assertEqual(state(other), "running")

        question = self.post("@安装检查 请确认", sender="向导")
        receipt = self.do("reply", "安装检查", post=question, text="你想确认哪个版本？")["id"]
        self.assertEqual(state(receipt), "queued")
        self.do("reply", "向导", post=receipt, text="当前版本")
        self.assertEqual(state(receipt), "cancelled")

    def test_web_catchup_keeps_quiet_and_repeated_posts(self):
        def read(**opts):
            return self.do("focus", room=self.room, mode="catchup", **opts)

        first = self.post("已完成", sender="向导")
        quiet = self.post("我有个建议", sender="安装检查")
        second = self.post("已完成", sender="向导")
        self.assertEqual([p["id"] for p in read()["items"]], [second])
        page = read(include_other=True, limit=2)
        self.assertEqual([p["id"] for p in page["items"]], [second, quiet])
        self.assertEqual(page["unread"], 3)
        self.assertTrue(page["more"])
        self.assertEqual([p["id"] for p in read(include_other=True, before=quiet)["items"]], [first])
        self.do("caught", room=self.room, through=first)
        self.assertEqual([p["id"] for p in read(include_other=True)["items"]], [second, quiet])
        self.assertEqual(read(include_other=True)["unread"], 3)
        with self.assertRaises(RequestError):
            read(include_other="false")

    def test_owner_steer_does_not_publish_a_mixed_turn_final(self):
        post = self.post("@向导 想听听你的意见")
        job = self.s.one("SELECT job FROM inbox WHERE post=?", post)[0]
        with self.s.db:
            self.s.db.execute("UPDATE messages SET turn='steered-chat',state='running' WHERE id=?", (job,))
        self.s.capture_native_input("thread-a", "steered-chat", {
            "type": "userMessage", "id": "steer", "clientId": "owner-terminal",
            "content": [{"type": "inputText", "text": "只私下说"}],
        })
        row = self.s.one("SELECT * FROM messages WHERE id=?", job)
        self.finish(row, "不对群公开的答复")
        self.assertFalse(self.s.one("SELECT 1 FROM posts WHERE reply=?", post))
        self.do("reply", "向导", post=post, text="单独回复到群里的话")
        self.assertEqual(self.s.one("SELECT body FROM posts WHERE reply=?", post)[0], "单独回复到群里的话")

    def test_personal_inbox(self):
        self.post("随便聊聊")
        self.post("群里的 <说明>", kind="notice")
        self.assertFalse(self.s.rows("SELECT * FROM inbox"))
        self.assertFalse(self.do("inbox", "文档校对")["rooms"])
        self.assertEqual(self.do("inbox", "向导")["rooms"][0]["unread"], 2)
        self.do("inbox", as_sid="a", room=self.room, mark=True)
        self.assertEqual(self.do("inbox", "向导")["rooms"][0]["unread"], 2)
        for params in [dict(room=self.room), dict(as_sid="a")]:
            with self.assertRaises(RequestError):
                self.do("inbox", "文档校对", **params)
        self.do("inbox", "向导", room=self.room, mark=True)
        self.assertFalse(self.do("inbox", "向导")["rooms"][0]["unread"])
        self.assertEqual(self.do("inbox", "安装检查")["rooms"][0]["unread"], 2)

    def test_delayed_read(self):
        first = self.post("已显示")
        other = self.do("create", title="另一组", members=["a"])["room"]
        foreign = self.do("send", room=other, text="另一组的消息")["id"]
        for i in range(55):
            last = self.post(str(i))

        def mark(post):
            self.do("inbox", "向导", room=self.room, mark=True, seen_through=post)

        def unread():
            return next(r["unread"] for r in self.do("inbox", "向导")["rooms"] if r["id"] == self.room)

        for invalid in (foreign, last + 1, True, None):
            with self.assertRaises(RequestError):
                mark(invalid)
        self.assertEqual(unread(), 56)
        mark(first)
        self.assertEqual(unread(), 55)
        mark(last)
        mark(first)
        self.assertEqual(unread(), 0)

    def test_mention(self):
        self.post("通知", kind="notice")
        msg = self.post("@向导 @向导 看看", request_id="once")
        self.assertEqual(msg, self.post("@向导 @向导 看看", request_id="once"))
        with self.assertRaises(RequestError):
            self.post("@安装检查 看看", request_id="once")
        with self.assertRaises(RequestError):
            self.post("@向导 @文档校对 都看看")
        self.assertEqual(len(self.s.rows("SELECT * FROM inbox")), 1)
        row = self.s.one("SELECT * FROM messages WHERE name='向导'")
        self.assertEqual(row["body"], "【群聊 · 发布前夜】主人\n@向导 @向导 看看")
        legacy = dict(row, body="【聊天 #1】旧通知")
        self.assertIn(f"直接通知 #{msg}", chat.delivery_text(self.s, legacy))
        self.assertIn("北京时间", chat.delivery_text(self.s, legacy))
        self.assertEqual(chat.delivery_text(self.s, legacy).split("\n", 1)[1], "@向导 @向导 看看")
        self.assertEqual(chat.delivery_text(self.s, dict(legacy, id="pasted")), legacy["body"])
        self.assertEqual(self.do("inbox", "向导", room=self.room)["notice"], "通知")
        self.finish(row, "答复")
        self.finish(row, "答复")
        self.assertFalse(self.s.one("SELECT 1 FROM posts WHERE reply=?", msg))
        self.do("reply", "向导", post=msg, text="明确答复")
        data = self.do("inbox", room=self.room)
        self.assertEqual(data["posts"][-1]["reply"], msg)
        self.assertEqual(data["posts"][-2]["targets"], [dict(sid="a", state="answered")])
        self.post("面向全组", kind="announce")
        self.assertEqual(len(self.s.rows("SELECT * FROM inbox")), 3)

    def test_crossed_mentions(self):
        first = self.post("@向导 给 @安装检查 介绍新功能")
        for _ in range(2):
            self.do("reply", "向导", post=first, text="@安装检查 看看这个。@安装检查")
            self.do("reply", "安装检查", post=first, text="@向导 可以举个例子吗？")
        posts = self.do("inbox", room=self.room)["posts"]
        self.assertEqual([p["reply"] for p in posts], [None, first, first])
        self.assertEqual(posts[1]["targets"], [dict(sid="b", state="queued")])
        self.assertEqual(posts[2]["targets"], [dict(sid="a", state="queued")])
        self.assertEqual(self.s.one("SELECT count(*) FROM inbox")[0], 4)
        self.assertFalse(self.s.one("SELECT 1 FROM messages WHERE id GLOB 'chat-receipt-*'"))
        job = self.s.one("SELECT * FROM messages WHERE sender='向导' AND name='安装检查'")
        self.assertIn("看看这个", job["body"])
        self.do("reply", "安装检查", post=posts[1]["id"], text="明白了。")
        self.assertEqual(self.do("inbox", room=self.room)["posts"][1]["targets"][0]["state"], "answered")
        self.assertFalse(self.s.one("SELECT 1 FROM messages WHERE id GLOB 'chat-receipt-*'"))

    def test_mention_original_author_once(self):
        first = self.post("@安装检查 你好", sender="向导")
        reply = dict(post=first, text="@向导，请再举个例子。")
        one = self.do("reply", "安装检查", **reply)
        self.assertEqual(one, self.do("reply", "安装检查", **reply))
        jobs = self.s.rows("SELECT * FROM messages WHERE sender='安装检查'")
        self.assertEqual(len(jobs), 1)
        self.assertTrue(jobs[0]["id"].startswith("chat-job-"))
        self.assertEqual(jobs[0]["body"], "【群聊 · 发布前夜】同伴 安装检查\n@向导，请再举个例子。")

    def test_reply_scoped(self):
        self.do("add", room=self.room, members=["c"])
        first = self.post("@向导 你好")
        with self.s.db:
            self.s.db.execute("UPDATE agents SET closed_at=1 WHERE sid='c'")
        self.do("reply", "向导", post=first, text="@向导 @体验复核 @文档校对 @所有人 a@安装检查 @安装检查 明白")
        posts = self.do("inbox", room=self.room)["posts"]
        self.assertEqual(posts[-1]["targets"], [dict(sid="b", state="queued")])
        dm = self.do("dm", sid="a")["room"]
        private = self.do("send", room=dm, text="你好")["id"]
        self.do("reply", "向导", post=private, text="@安装检查 仅作示例")
        self.assertFalse(self.do("inbox", room=dm)["posts"][-1]["targets"])

    def test_dm(self):
        a = self.do("dm", "向导", name="安装检查")["room"]
        self.assertEqual(a, self.do("dm", "安装检查", name="向导")["room"])
        self.do("send", "向导", room=a, text="私聊")
        self.assertNotIn(a, [r["id"] for r in self.do("inbox")["rooms"]])
        for member in ("文档校对", "user"):
            with self.assertRaises(RequestError):
                self.do("inbox", member, room=a)
        with self.assertRaises(RequestError):
            self.do("send", "向导", room=a, kind="announce", text="oops")
        with self.s.db:
            self.s.db.execute("UPDATE agents SET name='新名' WHERE sid='a'")
            self.s.db.execute("INSERT INTO agents(sid,name) VALUES ('new','向导')")
        self.assertFalse(self.do("inbox", "向导")["rooms"])
        self.assertEqual(self.do("inbox", "新名", room=a)["posts"][0]["body"], "私聊")

    def test_busy(self):
        s = self.s
        s.loaded.add("thread-b")
        s.client = Mock(connected=True)
        s.client.request.return_value = {"turnId": "check"}
        msg = self.post("@安装检查 请先告诉我状态", kind="urgent")
        s.client.request.assert_called_once()
        self.assertEqual(s.client.request.call_args.args[1]["expectedTurnId"], "check")
        self.assertEqual(len(self.do("inbox", room=self.room)["posts"]), 1)
        with self.assertRaises(RequestError):
            self.do("reply", "文档校对", post=msg, text="冒名")
        first = self.do("reply", "安装检查", post=msg, text="在跑了")
        self.assertEqual(first, self.do("reply", "安装检查", post=msg, text="在跑了"))
        self.assertEqual(len(self.do("inbox", room=self.room)["posts"]), 2)
        s.client.request.side_effect = TimeoutError()
        self.post("@安装检查 第二条", kind="urgent")
        self.assertEqual(self.do("inbox", room=self.room)["posts"][-1]["targets"][0]["state"], "unknown")
        self.assertFalse(s.one("SELECT 1 FROM messages WHERE id GLOB 'chat-*'"))

        self.finish(s.one("SELECT * FROM messages WHERE id='check'"), "原任务私有结果")
        self.assertEqual(len(self.do("inbox", room=self.room)["posts"]), 3)

    def test_pages_and_trace(self):
        for i in range(51):
            self.post(str(i))
        page = self.do("inbox", room=self.room)
        self.assertTrue(page["more"])
        self.assertEqual(self.do("inbox", room=self.room, before=page["posts"][0]["id"])["posts"][0]["body"], "0")
        with self.s.db:
            self.s.enqueue("peer1", "向导", "安装检查", "委托", None, 1)
            self.s.enqueue("peer2", "向导", "文档校对", "其他人", None, 1)
        self.assertEqual([e["id"] for e in self.do("trace", room=self.room)["events"]], ["peer1"])

    def test_room_boundaries(self):
        private = self.do("create", "向导", title="内部", members=["安装检查"])["room"]
        self.assertIn(private, [r["id"] for r in self.do("inbox")["rooms"]])
        detail = self.do("inbox", "向导", room=private)
        self.assertEqual(detail["people"], {"a": "向导", "b": "安装检查", "user": "user"})
        self.assertEqual(detail["states"], {"a": "idle", "b": "running", "user": "offline"})
        self.do("inbox", room=private, mark=True)
        self.assertEqual(self.do("inbox", "安装检查")["states"]["user"], "offline")
        self.do("send", "向导", room=private, text="@安装检查 请回复")
        job = self.s.one("SELECT job FROM inbox")[0]
        for op, params in [
            ("status", dict(id=job)),
            ("chat-trace", dict(room=private)),
            ("chat-send", dict(room=private, text="误投")),
        ]:
            with self.assertRaises(RequestError):
                self.s.action(dict(action=op, **params), sender="文档校对")
        rows = self.s.action(dict(action="read", name="安装检查"), sender="文档校对")
        self.assertNotIn(job, [r["id"] for r in rows])
        with self.assertRaises(RequestError):
            self.do("trace", as_sid="a", room=private)
        self.assertEqual(len(self.do("inbox", as_sid="a", room=private)["posts"]), 1)
        self.assertFalse(self.do("trace", room=self.room)["events"])

    def test_agent_inbox(self):
        s = self.s
        room = self.do("dm", "向导", name="user")["room"]
        self.do("send", "向导", room=room, text="在吗")
        self.assertEqual(self.do("inbox", room=room)["posts"][0]["body"], "在吗")
        self.assertFalse(s.rows("SELECT * FROM inbox"))
        self.do("send", room=room, text="在的")
        self.assertEqual(s.one("SELECT sid FROM inbox")[0], "a")
        self.post("保留的历史", sender="向导")
        with s.db:
            chat.remove_member(s, "a")
        self.assertFalse(self.do("inbox", "向导")["rooms"])
        self.assertFalse(s.one("SELECT 1 FROM posts WHERE room=?", room))
        self.assertFalse(s.rows("SELECT * FROM inbox"))
        self.assertEqual(self.do("inbox", room=self.room)["posts"][0]["author"], "向导")

    def test_peer_chat(self):
        s = self.s
        self.assertEqual(s.peer("thread-b", dict(action="chat-inbox"))["self"], "b")
        with self.assertRaises(RequestError):
            s.peer("thread-b", dict(action="chat-inbox", as_sid="a"))
        s.peer("thread-b", dict(action="chat-send", room=self.room, text="@向导 你好"))
        msg = s.one("SELECT * FROM messages WHERE id LIKE 'chat-job-%'")
        self.finish(msg, "未发送")
        self.do("reply", "向导", post=self.s.one("SELECT post FROM inbox WHERE job=?", msg["id"])[0], text="你好呀")
        self.assertFalse(s.one("SELECT 1 FROM messages WHERE id LIKE 'chat-receipt-%'"))
        self.assertEqual(len(self.do("inbox", room=self.room)["posts"]), 2)

    def test_upgrade(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        self.s.db.backup(db)
        db.execute("ALTER TABLE members DROP COLUMN joined_after")
        db.execute("UPDATE members SET seen=7 WHERE sid='a'")
        chat.init(db)
        chat.init(db)
        self.assertEqual(db.execute("SELECT seen,joined_after FROM members WHERE sid='a'").fetchall(), [(7, 0)])

    def test_membership(self):
        self.post("入群前")
        self.post("置顶", kind="notice")
        for _ in range(2):
            self.do("add", room=self.room, members=["c", "c", "a"])
        history = self.do("inbox", "文档校对", room=self.room)
        self.assertEqual(history["notice"], "置顶")
        self.assertEqual([p["kind"] for p in history["posts"]], ["membership"])
        self.assertFalse(self.do("inbox", "文档校对", room=self.room, before=history["posts"][0]["id"])["posts"])
        msg = self.post("@文档校对 请看")
        job = self.s.one("SELECT * FROM messages WHERE id LIKE 'chat-job-%'")
        self.do("remove", room=self.room, members=["c"])
        self.assertEqual(self.s.one("SELECT state FROM messages WHERE id=?", job["id"])[0], "cancelled")
        with self.assertRaises(RequestError):
            self.do("inbox", "文档校对", room=self.room)
        self.do("add", room=self.room, members=["c"])
        with self.assertRaises(RequestError):
            self.do("reply", "文档校对", post=msg, text="迟到的回信")
        self.finish(job, "之前的结果")
        self.assertEqual(len(self.do("inbox", "文档校对", room=self.room)["posts"]), 1)
        self.assertFalse(self.s.one("SELECT 1 FROM posts WHERE reply=?", msg))

    def test_manage_permissions(self):
        dm = self.do("dm", sid="a")["room"]
        for op in ["add", "remove", "rename"]:
            for room, sender in [(dm, "user"), (self.room, "向导")]:
                with self.assertRaises(RequestError):
                    self.do(op, sender, room=room, members=["c"], title="新")
        for op, ids in [("remove", ["user"]), ("remove", ["a", "b"]), ("add", ["c", "missing"])]:
            with self.assertRaises(RequestError):
                self.do(op, room=self.room, members=ids)
        self.assertCountEqual(self.do("inbox")["rooms"][-1]["members"], ["a", "b", "user"])

    def test_browser(self):
        with self.s.db:
            self.s.db.executemany(
                "INSERT INTO agents(name,sid,thread) VALUES(?,?,?)",
                [(f"测评{i:03}", f"x{i}", f"thread-x{i}") for i in range(110)],
            )
        intro = self.post("@向导 介绍一下")
        with self.s.db:
            self.s.db.execute("UPDATE messages SET state='running',turn='intro' WHERE id GLOB 'chat-job-*'")
        self.do("reply", "向导", post=intro, text="大家好！@安装检查 请看")
        turn = dict(
            id="intro", status="completed", items=[dict(type="agentMessage", text="终答不公开")]
        )
        delivery.handle_event(self.s, dict(method="turn/completed", params=dict(threadId="thread-a", turn=turn)))
        quiet = self.post("@向导 可以不回")
        with self.s.db:
            self.s.db.execute("UPDATE messages SET state='completed' WHERE id=(SELECT job FROM inbox WHERE post=?)", (quiet,))
        self.post("聊一聊今天的进展", kind="notice")
        self.post("你好，今天轮到我了。", sender="安装检查")
        self.run_browser("chat")

    def test_browser_usage(self):
        self.s.archive.last.update({
            "向导": dict(model="gpt-6.3-astra", usage=dict(
                input_tokens=100000, cached_input_tokens=90000, output_tokens=10000,
                reasoning_output_tokens=9000, total_tokens=110000)),
            "安装检查": dict(model="gpt-6-luna", usage_groups=[
                dict(model="gpt-6-luna", input_tokens=100000, output_tokens=5000),
                dict(model="gpt-6.3-astra", input_tokens=300000, long=True,
                     cached_input_tokens=100000, output_tokens=10000)]),
            "文档校对": dict(model="unknown", usage=dict(input_tokens=100, output_tokens=1)),
        })
        self.run_browser("usage")

    def test_browser_entry(self):
        changes = self.s.db.total_changes
        self.run_browser("entry")
        self.assertEqual(self.s.db.total_changes, changes)

    def test_browser_first_group(self):
        with self.s.db:
            self.s.db.execute("DELETE FROM members WHERE room=?", (self.room,))
            self.s.db.execute("DELETE FROM rooms WHERE id=?", (self.room,))
        self.run_browser("first")

    def test_browser_history(self):
        self.do("create", title="另一组", members=["c", "d"])
        private = self.do("dm", "向导", name="安装检查")["room"]
        self.do("send", "向导", room=private, text="仅限双方的私聊")
        question = self.post("@向导 @安装检查 跨页提问")
        with self.s.db:
            for i in range(61):
                self.s.enqueue(f"formal-{i}", "向导", "安装检查", f"核对协作项 {i+1}", None, 1)
            self.s.enqueue("peer-in", "向导", "安装检查", "两位成员的协作", None, 1)
            self.s.enqueue("peer-out", "向导", "文档校对", "其他组的协作", None, 1)
        for i in range(125):
            self.post(f"第 {i:03} 条记录" + ("\n长段落" * 90 if i == 118 else ""), sender="安装检查")
        self.do("reply", "向导", post=question, text="跨页答复")
        self.run_browser("history")

    def test_browser_members(self):
        with self.s.db:
            self.s.db.executemany(
                "INSERT INTO agents(name,sid,thread) VALUES(?,?,?)",
                [(f"验收人员{i:03}", f"x{i}", f"thread-x{i}") for i in range(127)],
            )
        self.post("当前群里的置顶内容", kind="notice")
        self.post("聊聊接下来的进度", sender="安装检查")
        other = self.do("create", title="另一组", members=["c", "d"])["room"]
        self.do("send", room=other, text="只在另一组可见的公告", kind="notice")
        large = self.do("create", title="批量空群", members=["b", "c"])["room"]
        self.do("add", room=large, members=[f"x{i}" for i in range(100)])
        for i in range(13):
            self.do("create", title=f"其他群 {i}", members=["e"])
        self.run_browser("members")

    def test_browser_short_feed(self):
        self.do("add", room=self.room, members=["d"])
        self.post("@向导 旧点名")
        for i in range(70):
            self.post(f"短屏记录 {i}", sender="安装检查")
        self.run_browser("short")

    def test_browser_composer(self):
        with self.s.db:
            self.s.db.executemany(
                "INSERT INTO agents(name,sid,thread) VALUES(?,?,?)",
                [(f"验收协作组-数据清理.记录核验_{i}", f"r{i}", None) for i in range(2)]
                + [("前端设计", "f", None), ("前端复核", "g", None), ("前端设计-移动端", "h", None)],
            )
            for sid in ("r0", "r1", "f", "g", "h"):
                self.s.archive.bind(self.s.by_sid(sid))
            self.s.db.execute("INSERT INTO agents(name,sid,thread) VALUES('所有人','z','thread-z')")
        self.do("add", room=self.room, members=["r0", "r1", "z", "f", "g", "h"])
        self.post("容易误点的同名成员", sender="所有人")
        self.post("入群前的记录，@向导 请查收", sender="安装检查")
        self.do("add", room=self.room, members=["c"])
        self.run_browser("compose")

    def test_browser_first_scroll(self):
        with self.s.db:
            for i in range(62):
                self.s.enqueue(f"formal-{i}", "向导", "安装检查", f"核对协作项 {i+1}", None, 1)
        self.run_browser("first-scroll")

    def test_browser_quick_return(self):
        for i in range(24):
            self.post(f"集合安排 {i}")
        self.run_browser("quick-return")

    def test_browser_focus(self):
        self.run_browser("focus")

    def run_browser(self, mode):
        threading.Thread(target=self.http.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(self.http.shutdown)
        subprocess.run(
            ["node", Path(__file__).with_name("chat_focus_checks.cjs" if mode == "focus" else "chat_checks.cjs"), f"http://127.0.0.1:{self.http.server_port}", mode],
            timeout=60,
            check=True,
        )
        self.s.terminal.assert_not_called()
