"""Local lab checks use a disposable Git project and never connect to a model."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from examples.async_team import lab
from kokoro.core import delivery, heartbeat
from kokoro.core.space import Space
from kokoro.errors import RequestError


class LocalLab(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.tmp / "project"
        self.root.mkdir()
        self.dest = self.tmp / "checkpoints/0001"

    def repo(self):
        lab.git(self.root, "init", "-q")
        (self.root / "work").write_text("initial")
        (self.root / "old").touch()
        (self.root / "test.sh").write_text("cat work input; echo changed > work\n")
        lab.git(self.root, "add", ".")
        lab.git(self.root, "-c", "user.name=Demo", "-c", "user.email=example@example.org", "commit", "-qm", "base")
        (self.root / "old").unlink()
        (self.root / "work").write_text("new")
        (self.root / "input").write_text("input")
        (self.root / ".env").write_text("not part of this snapshot")

    def test_checkpoint(self):
        self.repo()
        result = lab.checkpoint(self.root, self.dest, "test.sh", ["input"])
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual((self.root / "work").read_text(), "new")
        self.assertEqual((self.dest / "check.log").read_text(), "newinput")
        with self.assertRaises(ValueError):
            lab.checkpoint(self.root, self.dest, "test.sh", [])
        original = self.root / "work"
        original.write_text("later")
        for run in (False, True):
            status = lab.replay(self.dest, run)
            copy = Path(status["restored"])
            self.addCleanup(shutil.rmtree, copy)
            self.assertEqual((copy / "work").read_text(), "changed\n" if run else "new")
            self.assertFalse((copy / "old").exists())
            self.assertFalse((copy / ".env").exists())
            if run:
                self.addCleanup(Path(status["log"]).unlink)
                self.assertTrue(status["matches"])
        self.assertEqual(original.read_text(), "later")

    def test_storage(self):
        self.repo()
        data = self.root / "input"
        data.write_bytes(b"a" * 2**20)
        second = self.dest.with_name("0002")
        first = lab.checkpoint(self.root, self.dest, "test.sh", ["input"])
        again = lab.checkpoint(self.root, second, "test.sh", ["input"])
        self.assertGreater(first["storage"]["new_object_bytes"], data.stat().st_size)
        self.assertEqual(again["storage"]["new_object_bytes"], 0)
        self.assertEqual(len(list((self.dest.parent / "objects").iterdir())), 3)
        self.assertTrue(lab.replay(self.dest, True, True)["matches"])
        self.assertEqual(len(lab.storage(self.dest.parent)["recent"]), 2)
        (self.root / "work").write_text("later")
        third = lab.checkpoint(self.root, self.dest.with_name("0003"), "test.sh", ["input"])
        self.assertEqual(third["storage"]["new_object_bytes"], 5)
        self.assertTrue(lab.replay(second, True, True)["matches"])
        with patch.object(lab.shutil, "disk_usage") as usage:
            usage.return_value.free = 1
            with self.assertRaises(ValueError):
                lab.checkpoint(self.root, self.dest.with_name("0004"), "test.sh", ["input"])
            self.assertFalse(self.dest.with_name("0004").exists())
            with self.assertRaises(ValueError):
                lab.replay(second, True)

    def test_bad_input(self):
        self.repo()
        (self.root / "link").symlink_to("work")
        for name in ("link", "../outside", ".git/config"):
            with self.assertRaises(ValueError):
                lab.checkpoint(self.root, self.dest, "test.sh", [name])
        lab.checkpoint(self.root, self.dest, "test.sh", ["input"])
        blob = self.dest.parent / "objects" / lab.fingerprint(self.root / "work")[0]
        blob.chmod(0o600)
        blob.write_text("corrupt")
        with self.assertRaises(ValueError):
            lab.replay(self.dest, True)

    def space(self, cleanup=True):
        self.enterContext(
            patch.dict(os.environ, KOKORO_SPACES=str(self.tmp / "s"), KOKORO_NATIVE_HOME=str(self.tmp))
        )
        s = Space(self.root)
        if cleanup:
            self.addCleanup(s.close)
        return s

    def test_team(self):
        s = self.space()

        def api(action, **kw):
            return s.action(dict(action=action, **kw), key=kw.get("request_id"))

        prompts = {n: n + " role" for n in ("Master", "Steward", "MasterPlus")}
        start = lab.start(api, prompts)
        with self.assertRaises(ValueError):
            lab.start(api, prompts)
        self.assertEqual([a["queued"] for a in s.agents()], [1, 1, 1])
        room = api("chat-inbox")["rooms"][0]
        self.assertEqual(room["id"], start["room"])
        self.assertEqual(set(room["members"]), set(start["agents"].values()) | {"user"})
        with s.db:
            s.db.execute("UPDATE agents SET thread='lead' WHERE name='Master'")
            s.db.execute("UPDATE messages SET state='running' WHERE name='Master'")
        worker = s.peer("lead", {"action": "worker", "name": "Servant"})
        self.assertEqual(worker["owner_sid"], start["agents"]["Master"])
        self.assertFalse(s.action({"action": "chat-inbox"}, sender="Servant")["rooms"])

    def test_observer(self):
        s = self.space(cleanup=False)

        def api(action, **kw):
            return s.action(dict(action=action, **kw), key=kw.get("request_id"))

        start = lab.start(api, {"Master": "private", "Steward": "audit", "MasterPlus": "align"})
        with s.db:
            s.db.execute("UPDATE agents SET thread=name")
            s.db.execute("UPDATE messages SET state='running'")

        def call(who, op, **kw):
            return s.peer(who, dict(action=op, **kw))

        worker = call("Master", "worker", name="Servant")
        call("Master", "heartbeat", seconds=900, text="private reminder")
        job = call("Master", "send", name="Servant", text="one task", worker=True, return_result=True)["id"]
        with s.db:
            s.db.execute("UPDATE agents SET thread=name WHERE name='Servant'")
            s.db.execute(
                "UPDATE messages SET state='running',turn='task',output='private tool log' WHERE id=?", (job,)
            )
        for who, op, fields in (
            ("Servant", "heartbeat", {"seconds": 30}),
            ("Servant", "timer", {"name": "Master"}),
            ("Servant", "read", {"name": "Master"}),
            ("Servant", "chat-inbox", {"room": start["room"]}),
            ("Servant", "send", {"name": "Steward", "text": "hello"}),
            ("Steward", "watch", {"name": "Servant"}),
            ("MasterPlus", "observe", {"name": "Servant", "observer": "Steward"}),
            ("Master", "observe", {"name": "Servant", "observer": "MasterPlus"}),
            ("Steward", "send", {"name": "Servant", "text": "do this", "return_result": True}),
            ("MasterPlus", "status", {"id": job}),
            ("Steward", "read", {"name": "Master"}),
        ):
            with self.subTest(who=who, op=op), self.assertRaises(RequestError):
                call(who, op, **fields)
        with self.assertRaises(RequestError):
            api("chat-add", room=start["room"], members=[worker["sid"]])
        self.assertEqual(call("Servant", "chat-inbox")["rooms"], [])
        self.assertEqual(call("Servant", "read", name="@me")[0]["body"], "one task")
        self.assertNotIn("private reminder", str(call("Servant", "list")))
        call("Master", "observe", name="Servant", observer="Steward")
        self.assertEqual(call("Steward", "watch", name="Servant")[0]["output"], "")
        self.assertEqual(call("Master", "status", id=job)["state"], "running")
        delivery.handle_event(
            s,
            {
                "method": "turn/completed",
                "params": {
                    "turn": {
                        "id": "task",
                        "status": "completed",
                        "items": [{"type": "agentMessage", "phase": "final_answer", "text": "done"}],
                    }
                },
            },
        )
        self.assertEqual(len(s.history("Steward")), 1)
        self.assertEqual(len(s.history("Master")), 2)
        s.close()
        s = self.space()
        with s.db:
            s.db.execute(
                "UPDATE messages SET state='running' WHERE name IN ('Steward','Master') AND sender='user'"
            )
        seen = call("Steward", "watch", name="Servant")
        self.assertEqual([r["body"] for r in seen], ["one task", "done"])
        self.assertEqual(seen[0]["output"], "done")
        self.assertEqual(seen[1]["reply_to"], job)
        self.assertNotIn("private", str(seen))
        call("Master", "observe", name="Servant", observer="Steward", off=True)
        with self.assertRaises(RequestError):
            call("Steward", "watch", name="Servant")
        call("Master", "observe", name="Servant", observer="Steward")
        with s.db:
            s.db.execute("UPDATE agents SET thread=NULL WHERE name='Servant'")
        call("Master", "release", name="Servant")
        with self.assertRaises(RequestError):
            call("Steward", "watch", name="Servant")

    def test_clock(self):
        s = self.space(cleanup=False)
        sid = s.sessions.create("Master")["sid"]
        user = {"sid": sid}
        pulse = heartbeat.configure(s, user, {"action": "heartbeat", "seconds": 600})
        self.assertEqual(s.schedules()[0]["remaining"], None)
        other = heartbeat.configure(s, user, {"action": "heartbeat", "seconds": 300})
        with self.assertRaises(RequestError):
            s.action({"action": "cancel", "timer_id": pulse["id"]})
        s.sessions.rename(sid, "Lead")
        self.assertEqual(s.schedules()[0]["name"], "Lead")
        s.action({"action": "close", "sid": sid})
        self.assertTrue(s.schedules()[0]["paused"])
        s.action({"action": "reopen", "sid": sid})
        s.close()
        s = self.space()
        self.assertEqual(s.schedules()[0]["id"], other["id"])
        with s.db:
            s.db.execute("UPDATE heartbeats SET due=0")
        delivery.timers(s)
        delivery.timers(s)
        self.assertEqual(len(s.history("Lead")), 1)
        s.action({"action": "cancel", "timer_id": other["id"]})
        self.assertEqual(s.history("Lead")[0]["state"], "cancelled")
        self.assertFalse(s.schedules())

    def test_retire_failed_native_turn(self):
        s = self.space()
        a = s.sessions.create("MasterPlus")
        with s.db:
            s.db.execute("UPDATE agents SET thread='test' WHERE name='MasterPlus'")
            s.index_native("test", "last")
        s.peer("test", {"action": "retire"})
        delivery.handle_event(
            s, {"method": "turn/completed", "params": {"turn": {"id": "last", "status": "failed"}}}
        )
        self.assertIsNone(s.by_sid(a["sid"])["closed_at"])
