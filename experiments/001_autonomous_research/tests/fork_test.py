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

    def test_steward_notes(self):
        from kokoro.core import delivery, pilot
        from kokoro.infra.app_server import AppServerRpcError

        s = self.s
        agents = {name: s.agent(name)["sid"] for name in ("Master", "Steward")}
        members = list(agents.values())
        room = s.action(dict(action="chat-create", members=members))["room"]
        other = s.action(dict(action="chat-create", members=members))["room"]
        desk = Path(os.environ["HOME"])
        (desk / "group.json").write_text(json.dumps(dict(room=room, agents=agents)))
        self.enterContext(patch.object(pilot, "DESK", desk))
        s.load = Mock(return_value="Master")

        def post(text, group=room):
            s.action(dict(action="chat-send", room=group, text=text), sender="Steward")

        def dispatch(key, sender="Servant", reply="job"):
            with s.db:
                s.enqueue(key, "Master", sender, "结果", None, 1, reply_to=reply)
            delivery.dispatch(s, s.one("SELECT * FROM messages WHERE id=?", key))
            return s.client.request.call_args.args[1]["input"][0]["text"]

        post("只查有效实例也会报错")
        post("另一个群", other)
        self.assertFalse(s.one("SELECT 1 FROM messages WHERE state='queued'"))
        post("@Master 单独通知")
        post("检查退出码")
        s.client.request.side_effect = AppServerRpcError("turn/start", -1, "rejected")
        dispatch("failed")
        self.assertFalse(s.one("SELECT 1 FROM lab_notes"))
        s.client.request.side_effect = None
        s.client.request.return_value = {"turn": {"id": "heartbeat"}}
        self.assertNotIn("Steward", dispatch("beat", sender="Master", reply=None))
        s.client.request.return_value = {"turn": {"id": "accepted"}}
        text = dispatch("first")
        self.assertIn("无需回复", text)
        self.assertLess(text.index("只查有效实例也会报错"), text.index("检查退出码"))
        self.assertNotIn("另一个群", text)
        self.assertNotIn("单独通知", text)
        self.assertEqual(s.one("SELECT body FROM messages WHERE id='first'")["body"], "结果")
        pilot.init(s.db)
        s.client.request.return_value = {"turn": {"id": "next"}}
        self.assertEqual(dispatch("second"), "[KoKoRo peer: Servant]\n结果")
        post("新的建议")
        s.client.request.return_value = {"turn": {"id": "third"}}
        text = dispatch("third")
        self.assertIn("新的建议", text)
        self.assertNotIn("检查退出码", text)

    def test_normal(self):
        self.finish()
        b = self.s.sessions.fork(self.s.agent("Servant"), "Regular", None)
        self.assertIsNone(b["owner_sid"])


if __name__ == "__main__":
    unittest.main()
