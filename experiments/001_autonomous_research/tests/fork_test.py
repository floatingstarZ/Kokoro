import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine/src"))


class ForkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        os.environ.update(HOME=tmp.name, KOKORO_NATIVE_HOME=tmp.name, KOKORO_CODE=str(ROOT / "engine"))
        from kokoro.core.space import Space

        s = self.s = Space(tmp.name)
        self.addCleanup(s.db.close)
        s.connect = Mock()
        s.drain = Mock()
        s.client = Mock()

        d = s.home / "sessions/2026/12/23"
        d.mkdir(parents=True, exist_ok=True)
        (d / "rollout-2026-12-23T14-10-10-007a120f-12ab-1423-8234-1234567890ab.jsonl").write_text(
            json.dumps(
                {
                    "timestamp": "2026-12-23T06:10:10.000Z",
                    "type": "session_meta",
                    "payload": {"id": "007a120f-12ab-1423-8234-1234567890ab"},
                }
            )
            + chr(10)
        )
        s.client.request.return_value = {"thread": {"id": "007a120f-12ab-1423-8234-1234567890ab"}}
        for name in ("Master", "Steward", "Servant"):
            s.sessions.create(name, owner_sid=s.agent("Master")["sid"] if name == "Servant" else None)
            with s.db:
                s.db.execute("update agents set thread=? where name=?", (name, name))
                s.enqueue("init-" + name, name, "user", "test", None, 1)
                s.db.execute("update messages set state='running' where name=?", (name,))
        self.req = dict(action="fork-worker", name="Servant", new_name="Branch")

    def finish(self):
        with self.s.db:
            self.s.db.execute("update messages set state='completed',turn='point1' where name='Servant'")
            self.s.enqueue("next", "Servant", "Master", "later", None, 1)

    def test_owned(self):
        self.finish()
        s = self.s
        branch = s.peer("Master", self.req)
        self.assertEqual(branch["owner_sid"], s.agent("Master")["sid"])
        self.assertEqual(branch["parent_sid"], s.agent("Servant")["sid"])
        self.assertEqual(branch["thread"], "007a120f-12ab-1423-8234-1234567890ab")
        self.assertEqual(s.client.request.call_args_list[0].args[1]["lastTurnId"], "point1")
        self.assertEqual(s.client.request.call_args_list[0].args[1]["model"], "gpt-6-luna")
        self.assertFalse(s.one("select 1 from messages where name='Branch'"))
        result = s.peer(
            "Master", dict(action="send", name="Branch", text="test", worker=True, return_result=True)
        )
        self.assertEqual(result["state"], "queued")
        with self.assertRaises(ValueError):
            s.peer("Master", self.req)

    def test_refusals(self):
        s = self.s
        with self.assertRaises(ValueError):
            s.peer("Master", self.req)
        self.finish()
        for caller in ["Steward", "Servant"]:
            with self.assertRaises(ValueError):
                s.peer(caller, self.req)
        with s.db:
            s.db.execute("update agents set closed_at=1 where name='Servant'")
        with self.assertRaises(ValueError):
            s.peer("Master", self.req)
        s.client.request.assert_not_called()

    def project(self):
        from kokoro.core import pilot

        s = self.s
        agents = {name: s.agent(name)["sid"] for name in ("Master", "Steward")}
        room = s.action(dict(action="chat-create", title="OpenSTA 研发群", members=list(agents.values())))[
            "room"
        ]
        desk = Path(os.environ["HOME"])
        (desk / "group.json").write_text(json.dumps(dict(room=room, agents=agents)))
        self.enterContext(patch.object(pilot, "DESK", desk))
        s.load = Mock(return_value="Master")
        return room

    def post(self, room, text, key=None):
        return self.s.action(dict(action="chat-send", room=room, text=text, request_id=key), sender="Steward")

    def pending(self):
        return self.s.rows("SELECT * FROM messages WHERE id GLOB 'chat-note-*' AND state='queued'")

    def test_idle_count(self):
        from kokoro.core import chat, delivery

        s, room = self.s, self.project()
        with s.db:
            s.db.execute("UPDATE messages SET state='completed' WHERE name='Master'")
        self.post(room, "不要自动展开第一条", "one")
        self.post(room, "不要自动展开第一条", "one")
        self.assertIn("1 条未读留言", self.pending()[0]["body"])
        self.post(room, "复核通过，\n请留意 " + "新问题" * 20 + "末尾")
        (note,) = self.pending()
        self.assertIn("2 条未读留言", note["body"])
        self.assertTrue(note["body"].startswith("【OpenSTA 研发群】"))
        self.assertIn("最新 #2「复核通过， 请留意", note["body"])
        self.assertTrue(note["body"].endswith("…」"))
        self.assertNotIn("第一条", note["body"])
        self.assertNotIn("末尾", note["body"])
        self.assertFalse(s.one("SELECT 1 FROM inbox"))
        s.client.request.return_value = {"turn": {"id": "notice"}}
        delivery.dispatch(s, note)
        self.assertEqual(s.client.request.call_args.args[1]["input"][0]["text"], note["body"])
        chat.completed(s, note, "不会自动发到群里")
        self.assertEqual(s.one("SELECT count(*) FROM posts")[0], 2)
        self.assertFalse(s.one("SELECT 1 FROM members WHERE seen OR caught"))
        s.action(dict(action="chat-inbox", room=room, mark=True), sender="Master")
        self.post(room, "第三条")
        self.assertIn("1 条未读留言", self.pending()[0]["body"])
        s.action(dict(action="chat-inbox", room=room, mark=True), sender="Master")
        delivery.dispatch(s, self.pending()[0])
        self.assertFalse(self.pending())
        self.assertEqual(s.client.request.call_count, 1)

    def test_busy_count(self):
        s, room = self.s, self.project()
        with s.db:
            s.db.execute("UPDATE messages SET turn='active' WHERE name='Master'")
        s.loaded.add("Master")
        s.client.request.return_value = {"turnId": "active"}
        self.post(room, "模型缺失" * 15 + "正文留在群里")
        method, data = s.client.request.call_args.args
        self.assertEqual((method, data["expectedTurnId"]), ("turn/steer", "active"))
        text = data["input"][0]["text"]
        self.assertIn("1 条未读留言", text)
        self.assertIn("最新 #1「模型缺失", text)
        self.assertNotIn("正文留在群里", text)
        self.assertFalse(self.pending())
        s.client.request.side_effect = RuntimeError("turn ended")
        self.post(room, "第二条")
        self.assertIn("2 条未读留言", self.pending()[0]["body"])
        s.client.request.side_effect = None
        self.post(room, "第三条")
        self.assertIn("3 条未读留言", s.client.request.call_args.args[1]["input"][0]["text"])
        self.assertFalse(self.pending())

    def test_note_scope(self):
        from kokoro.core import delivery

        s, room = self.s, self.project()
        other = s.action(
            dict(action="chat-create", members=[s.agent("Steward")["sid"], s.agent("Master")["sid"]])
        )["room"]
        self.post(other, "另一个群")
        self.post(room, "@Master 已经直接投递")
        self.assertFalse(self.pending())
        self.post(room, "普通留言")
        self.assertIn("1 条未读留言", self.pending()[0]["body"])
        with s.db:
            s.enqueue("receipt", "Master", "Servant", "结果", None, 1, reply_to="job")
        s.client.request.return_value = {"turn": {"id": "receipt"}}
        delivery.dispatch(s, s.one("SELECT * FROM messages WHERE id='receipt'"))
        self.assertEqual(
            s.client.request.call_args.args[1]["input"][0]["text"], "[KoKoRo peer: Servant]\n结果"
        )
        s.action(dict(action="chat-remove", room=room, members=[s.agent("Master")["sid"]]))
        delivery.dispatch(s, self.pending()[0])
        self.assertFalse(self.pending())
        self.assertEqual(s.client.request.call_count, 1)

    def test_normal(self):
        self.finish()
        b = self.s.sessions.fork(self.s.agent("Servant"), "Regular", None)
        self.assertIsNone(b["owner_sid"])


if __name__ == "__main__":
    unittest.main()
