"""Exercise the chat attention API in an isolated, persistent Space without a model."""

import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from kokoro.core import delivery
from kokoro.core.space import Space
from kokoro.errors import RequestError
from kokoro.web.server import Handler, WebServer

LEAD = "负责人"
PEERS = ("安装", "校对", "界面", "复核")
CLI = Path(__file__).resolve().parents[2] / "shared/skills/kokoro-space/scripts/peers.py"


class Attention(unittest.TestCase):
    def setUp(self):
        root = self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(
            os.environ, clear=True, HOME=str(root), PATH=os.environ["PATH"],
            KOKORO_SPACES=str(root / "spaces"), KOKORO_NATIVE_HOME=str(root / "empty"),
        ))
        self.enterContext(patch.object(Space, "connect", side_effect=AssertionError("unexpected native access")))
        self.s = Space(root)
        self.addCleanup(lambda: self.s.close())
        self.ids = {name: self.s.sessions.create(name)["sid"] for name in (LEAD, *PEERS)}
        self.room = self.chat("create", title="版本讨论", members=list(self.ids.values()))["room"]

    def chat(self, action, who="user", **fields):
        return self.s.action(dict(action="chat-" + action, **fields), sender=who)

    def post(self, body, who="user", **fields):
        return self.chat("send", who, room=self.room, text=body, **fields)["id"]

    def focus(self, mode="inbox", who=LEAD, **fields):
        return self.chat("focus", who, mode=mode, **fields)

    def restart(self):
        self.s.close()
        self.s = Space(self.root)

    def test_away(self):
        # No dispatch loop. Only the other peers and owner post while the lead is away.
        requests = {
            1: "请检查是否需要升级依赖。",
            7: "明早按方案甲部署，请安排人手。",
            53: "请先看一下新手教程。",
            101: "更正，方案甲取消，按方案乙部署。",
            158: "请确认数据库迁移清单。",
            223: "请检查是否需要升级依赖。",
            249: "可以推迟到下周一吗？",
            275: "请确认本轮测试范围。",
            380: "请给新加入的同伴介绍一下项目。",
            443: "请确认交付时间。",
        }
        ambient = (
            "收到，谢谢。",
            "桌面浏览器的历史翻阅已经验证过了，窄屏下的滚动位置明天补测。",
            "两份快照都在工作目录中，重放脚本放在旁边了。",
            "已完成。",
            "我正在看上周的反馈，今天先把需要补充的教程截图列出来。",
            "这个版本的安装说明准备放在文档首页，保留旧版的升级链接。",
            "我刚才重新核对了发布目录，目前没有多余的临时文件。",
        )
        expected, bodies = {}, []
        for i in range(1, 501):
            who = PEERS[i % len(PEERS)]
            if i in requests:
                body = f"@{LEAD} {requests[i]}"
                post = self.post(body, "user" if i in (7, 101) else who, kind="urgent" if i == 101 else "normal")
                expected[post] = body
            else:
                body = ambient[i % len(ambient)]
                if i % 31 == 0:
                    body = f"@{PEERS[(i + 1) % len(PEERS)]} 请看第 {i} 号反馈。"
                self.post(body, who)
            bodies.append(body)
        self.restart()
        # Restore one active turn to query through the same peer gate used by the Skill.
        with self.s.db:
            self.s.db.execute("UPDATE agents SET thread='lead' WHERE name=?", (LEAD,))
            self.s.enqueue("resume", LEAD, "user", "补看进展", None, 0)
            self.s.db.execute("UPDATE messages SET state='running' WHERE id='resume'")
        page = self.s.peer("lead", {"action": "chat-focus", "mode": "inbox"})
        self.assertEqual(page["unread"], 500)
        self.assertEqual(page["counts"]["todo"], len(requests))
        entries = [p for p in page["items"] if p["category"] == "todo"]
        self.assertEqual(len(entries), len(requests))
        self.assertEqual({p["id"]: p["body"] for p in entries}, expected)
        # Charge the new view for all labels and previews, the old one for message bodies alone.
        http = self.enterContext(WebServer(("127.0.0.1", 0), Handler))
        self.addCleanup(http.terminal.shutdown)
        http.space = self.s
        threading.Thread(target=http.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(http.shutdown)
        first = subprocess.check_output(
            [sys.executable, "-B", CLI, "inbox"], text=True, timeout=10,
            env={**os.environ, "KOKORO_PORT": str(http.server_port), "CODEX_THREAD_ID": "lead"},
        )
        for body in expected.values():
            self.assertIn(body, first)
        original = sum(map(len, bodies))
        print(f"500 posts, 10 requests. Body characters {original}, inbox {len(first)}, "
              f"saved {1 - len(first) / original:.1%}")
        self.assertLessEqual(len(first) * 5, original)
        self.assertEqual(self.s.one("SELECT count(*) FROM inbox WHERE sid=?", self.ids[LEAD])[0], 10)
        # Quiet messages remain retrievable in full. Reading all pages must not mark them read.
        history, before = [], 2**53
        for _ in range(10):
            result = self.focus("search", room=self.room, before=before, limit=50)
            history.extend(p["body"] for p in result["items"])
            before = result["items"][-1]["id"]
        self.assertFalse(result["more"])
        self.assertEqual(history, bodies[::-1])
        self.assertEqual(self.chat("inbox", LEAD)["rooms"][0]["unread"], 500)
        self.chat("inbox", LEAD, room=self.room, mark=True)
        self.assertEqual(self.focus()["unread"], 0)
        self.assertEqual(self.focus()["counts"]["todo"], 10)

    def test_separate_cursors(self):
        objective = self.post("本轮目标是交付可回放的样例。", kind="notice")
        first = self.post("@负责人 @校对 你们各自审阅一份。")
        change = self.post("更正，按方案乙执行。")
        page = self.focus("catchup", room=self.room)
        self.assertEqual(page["through"], change)
        late = self.post("异常，安装测试失败。")
        self.chat("caught", LEAD, room=self.room, through=change)
        self.chat("caught", LEAD, room=self.room, through=first)
        self.restart()
        page = self.focus("catchup", room=self.room)
        self.assertEqual({p["id"] for p in page["items"]}, {first, late})
        self.assertEqual(page["goal"]["id"], objective)
        self.assertEqual(page["unread"], 4)
        self.assertIn(change, {p["id"] for p in self.focus("catchup", room=self.room, since=0)["items"]})
        self.chat("done", LEAD, room=self.room, post=first)
        self.assertEqual(self.focus()["counts"]["todo"], 0)
        self.assertEqual(self.focus(who="校对")["counts"]["todo"], 1)
        self.assertEqual(self.chat("inbox", LEAD)["rooms"][0]["unread"], 4)

    def test_thread(self):
        root = self.post("交付前做一次回放。", "校对")
        self.post("其他话题。")
        answer = self.post("回放已完成。", "复核", quote=root)
        with self.assertRaises(RequestError):
            self.chat("topic", "复核", room=self.room, post=root, resolved=True)
        self.chat("topic", "校对", room=self.room, post=root, resolved=True)
        thanks = self.post("谢谢。", quote=answer)
        resolved = self.focus("topics", room=self.room, resolved=True)["items"]
        self.assertEqual([p["root"] for p in resolved], [root])
        correction = self.post("更正，回放失败，需要返工。", "复核", quote=answer)
        with self.assertRaises(RequestError):
            self.chat("topic", room=self.room, post=root, resolved=True, through=thanks)
        self.assertFalse(self.focus("topics", room=self.room, resolved=True)["items"])
        thread = self.focus("thread", room=self.room, post=answer)["items"]
        self.assertCountEqual([p["id"] for p in thread], [root, answer, thanks, correction])
        self.assertTrue(all(p["root"] == root and not p["resolved"] for p in thread))
        updates = self.focus("catchup", room=self.room, category="updates")["items"]
        self.assertEqual([p["id"] for p in updates if p["root"] == root], [correction])
        self.assertIn("回放失败", next(p["body"] for p in updates if p["root"] == root))

    def test_search_and_membership(self):
        old = self.post("@负责人 甲版绝密", "复核")
        self.chat("remove", room=self.room, members=[self.ids[LEAD]])
        with self.assertRaises(RequestError):
            self.focus("catchup", room=self.room)
        self.assertFalse(self.focus("search", q="绝密")["items"])
        self.chat("add", room=self.room, members=[self.ids[LEAD]])
        private = self.chat("dm", "复核", name="校对")["room"]
        self.chat("send", "复核", room=private, text="乙版绝密")
        with self.assertRaises(RequestError):
            self.focus("thread", room=self.room, post=old)
        with self.assertRaises(RequestError):
            self.focus("search", as_sid=self.ids["校对"], q="绝密")
        self.assertFalse(self.focus("search", q="绝密")["items"])
        self.assertEqual(self.focus()["counts"]["todo"], 0)
        self.assertEqual(len(self.focus("search", "user", as_sid=self.ids["校对"], q="绝密")["items"]), 2)
        self.post("@负责人 请看", "校对")
        start = self.post("@负责人 请看", "复核")
        self.post("请看其他记录", "复核")
        ids = [self.post(f"@负责人 请看 {n}", "复核") for n in range(6)]
        query = {"author": "复核", "q": "请看", "mine": True, "since": start, "limit": 3}
        page = self.focus("search", **query)
        self.assertTrue(page["more"])
        rest = self.focus("search", before=page["items"][-1]["id"], **query)
        self.assertFalse(rest["more"])
        self.assertEqual([p["id"] for p in page["items"] + rest["items"]], ids[::-1])

    def test_receipts(self):
        def incoming():
            return self.s.one("SELECT count(*) FROM messages WHERE target_sid=?", self.ids[LEAD])[0]

        cases = [
            ("谢谢。", False), ("检查已完成。", False), ("需要保留这个文件吗？", True),
            ("完成 6/6，已停止心跳，没有异常。", False), ("零失败，但依赖安装仍然阻塞。", True),
            ("更正，测试失败。", True), ("@负责人 还需要你的意见。", True),
        ]
        for n, (body, wake) in enumerate(cases):
            post = self.post(f"@校对 请核验第 {n} 项。", LEAD)
            self.assertEqual(self.focus()["counts"]["waiting"], 1)
            before = incoming()
            self.chat("reply", "校对", post=post, text=body)
            self.assertEqual(incoming() - before, int(wake), body)
            self.assertEqual(self.focus()["counts"]["waiting"], 0)
        self.assertEqual(self.chat("inbox", LEAD)["rooms"][0]["unread"], len(cases))

    def test_long_reports(self):
        # Matching previews do not imply matching outcomes. A correction may only occur at the end.
        prefix = "进展报告\n" + "记录明细和当前数据。\n" * 20
        first = self.post(prefix + "甲版通过。", "校对")
        second = self.post(prefix + "乙版通过。", "校对")
        self.assertCountEqual([p["id"] for p in self.focus()["items"]], [first, second])
        task = self.post("@校对 请看测试记录。", LEAD)
        report = prefix + "更正，启动失败。"
        reply = self.chat("reply", "校对", post=task, text=report)["id"]
        todos = self.focus(category="todo")["items"]
        self.assertEqual([p["id"] for p in todos], [reply])
        self.assertIn("失败", todos[0]["body"])
        self.assertEqual(self.focus("thread", room=self.room, post=reply)["items"][0]["body"], report)
        self.post("这是一段话。" * 17 + "精确关键词" + "继续说明。" * 72, "复核")
        hits = self.focus("search", q="精确关键词")["items"]
        self.assertIn("精确关键词", hits[0]["body"])

    def test_quiet_dm(self):
        dm = self.chat("dm", sid=self.ids[LEAD])["room"]
        for who in ("user", LEAD):
            self.chat("send", who, room=dm, text="谢谢！")
        for who in ("user", LEAD):
            page = self.focus(who=who)
            self.assertEqual(page["unread"], 1)
            self.assertEqual(page["counts"]["todo"], 0)
        self.assertFalse(self.s.one("SELECT 1 FROM messages"))

    def test_worker_alert(self):
        self.s.sessions.create("执行", owner_sid=self.ids[LEAD])
        mid = self.s.action({"action": "send", "name": "执行", "text": "检查构建",
                             "worker": True, "return_result": True}, sender=LEAD)["id"]
        self.assertEqual(self.focus()["work"], [{"name": "执行", "state": "queued", "id": mid}])
        self.assertEqual(self.focus(who="校对")["work"], [])
        self.assertNotIn("work", self.focus("catchup", room=self.room))
        self.assertNotIn("work", self.focus(who="user", as_sid=self.ids[LEAD]))
        with self.s.db:
            self.s.db.execute("UPDATE messages SET state='running',turn='build' WHERE id=?", (mid,))
        for _ in range(2):
            delivery.handle_event(self.s, {"method": "turn/completed", "params": {
                "turn": {"id": "build", "status": "failed", "items": [], "error": {"message": "private"}}}})
        alerts = self.s.rows("SELECT * FROM messages WHERE target_sid=?", self.ids[LEAD])
        self.assertEqual(len(alerts), 1)
        self.assertIn(mid, alerts[0]["body"])
        self.assertNotIn("private", alerts[0]["body"])
        self.assertIsNone(alerts[0]["reply_to"])
        self.assertFalse(self.focus()["work"])
        self.assertFalse(self.focus("search")["items"])

    def test_followup_can_be_answered(self):
        question = self.post("@校对 看一下构建。", LEAD)
        follow = self.chat("reply", "校对", post=question, text="需要在 Linux 上跑吗？")["id"]
        job = self.s.one("SELECT * FROM messages WHERE id=?", f"chat-receipt-{follow}")
        self.assertIn(f"#{follow}", job["body"])
        self.assertEqual(job["target_sid"], self.ids[LEAD])
        with self.s.db:
            self.s.db.execute("UPDATE messages SET state='running',turn='follow' WHERE id=?", (job["id"],))
        delivery.handle_event(self.s, {"method": "turn/completed", "params": {
            "threadId": "lead", "turn": {"id": "follow", "status": "completed",
            "items": [{"type": "agentMessage", "text": "不能自动回群"}]}}})
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 2)
        self.chat("reply", LEAD, post=follow, text="需要。")
        self.assertEqual(self.focus()["counts"]["todo"], 0)
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 3)

    def test_closed_topic_notification(self):
        root = self.post("版本已经通过。", LEAD)
        self.chat("topic", LEAD, room=self.room, post=root, resolved=True)
        self.post("谢谢！", "安装", quote=root)
        self.assertFalse(self.s.one("SELECT 1 FROM messages"))
        for _ in range(2):
            change = self.post("更正，发现异常。", "安装", quote=root, request_id="correction")
        self.assertEqual(self.s.one("SELECT count(*) FROM messages")[0], 1)
        self.assertEqual(self.focus(category="todo")["items"][0]["id"], change)
        self.assertEqual(self.s.one("SELECT target_sid FROM messages")[0], self.ids[LEAD])
        self.chat("reply", LEAD, post=change, text="我来跟进")
        self.assertEqual(self.focus()["counts"]["todo"], 0)

    def test_quiet_turn(self):
        post = self.post("@负责人 @校对 给你们同步一下")
        self.chat("done", LEAD, room=self.room, post=post)
        self.chat("reply", "校对", post=post, text="处理完毕")
        replies = self.s.rows("SELECT author FROM posts WHERE reply=?", post)
        self.assertEqual(replies, [{"author": "校对"}])
        self.chat("reply", LEAD, post=post, text="确认新情况")
        self.assertEqual(self.s.one("SELECT count(*) FROM posts WHERE reply=?", post)[0], 2)

    def test_late_correction(self):
        post = self.post("@负责人 按原计划上线")
        self.post("收到", "安装", quote=post)
        change = self.post("更正，暂停上线。", quote=post)
        box = self.focus()
        self.assertEqual(box["items"][0]["change"], change)
        self.assertEqual(box["items"][0]["id"], post)
        self.assertEqual(box["items"][1]["id"], change)
        self.assertNotIn("change", box["items"][1])

    def test_same_report_keeps_originals(self):
        first = self.post("版本验收已完成。", "复核")
        second = self.post("版本验收已完成。", "复核")
        other = self.post("版本验收已完成。", "校对")
        page = self.focus("catchup", room=self.room)
        self.assertEqual([(p["id"], p["count"]) for p in page["items"]], [(other, 1), (second, 2)])
        self.assertEqual(page["unread"], 3)
        history = self.focus("search", q="已完成", author="复核")
        self.assertEqual([p["id"] for p in history["items"]], [second, first])

    def test_migration(self):
        old = self.post("已完成第一轮。")
        self.chat("inbox", LEAD, room=self.room, mark=True)
        new = self.post("开始第二轮。")
        with self.s.db:
            self.s.db.execute("ALTER TABLE members DROP COLUMN caught")
        self.restart()
        self.restart()
        self.assertEqual(self.s.one("SELECT caught FROM members WHERE room=? AND sid=?",
                                    self.room, self.ids[LEAD])[0], old)
        self.assertEqual([p["id"] for p in self.focus()["items"]], [new])

    def test_passive_worker(self):
        self.s.action({"action": "team-scope", "lead": self.ids[LEAD], "observer": self.ids["复核"]})
        self.s.sessions.create("执行", owner_sid=self.ids[LEAD])
        post = self.post("仅群内可见。")
        with self.s.db:
            for who in ("复核", "执行"):
                self.s.db.execute("UPDATE agents SET thread=name WHERE name=?", (who,))
                self.s.enqueue(who, who, LEAD, "查看进展", None, 1)
            self.s.db.execute("UPDATE messages SET state='running'")
        read = {"action": "chat-focus", "mode": "search", "room": self.room}
        self.assertEqual(self.s.peer("复核", read)["items"][0]["id"], post)
        with self.assertRaises(RequestError):
            self.s.peer("执行", read)
        for action, fields in (("caught", {"through": post}), ("topic", {"post": post, "resolved": True})):
            with self.assertRaises(RequestError):
                self.chat(action, room=self.room, as_sid=self.ids["复核"], **fields)


if __name__ == "__main__":
    unittest.main(verbosity=2)
