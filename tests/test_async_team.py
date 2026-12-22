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

    def test_bad_input(self):
        self.repo()
        (self.root / "link").symlink_to("work")
        for name in ("link", "../outside", ".git/config"):
            with self.assertRaises(ValueError):
                lab.checkpoint(self.root, self.dest, "test.sh", [name])
        lab.checkpoint(self.root, self.dest, "test.sh", ["input"])
        (self.dest / "source/work").write_text("corrupt")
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
        worker = s.peer("lead", dict(action="worker", name="Servant"))
        self.assertEqual(worker["owner_sid"], start["agents"]["Master"])
        self.assertFalse(s.action(dict(action="chat-inbox"), sender="Servant")["rooms"])

    def test_clock(self):
        s = self.space(cleanup=False)
        sid = s.sessions.create("Master")["sid"]
        user = dict(sid=sid)
        pulse = heartbeat.configure(s, user, dict(action="heartbeat", seconds=600))
        self.assertEqual(s.schedules()[0]["remaining"], None)
        other = heartbeat.configure(s, user, dict(action="heartbeat", seconds=300))
        with self.assertRaises(RequestError):
            s.action(dict(action="cancel", timer_id=pulse["id"]))
        s.sessions.rename(sid, "Lead")
        self.assertEqual(s.schedules()[0]["name"], "Lead")
        s.action(dict(action="close", sid=sid))
        self.assertTrue(s.schedules()[0]["paused"])
        s.action(dict(action="reopen", sid=sid))
        s.close()
        s = self.space()
        self.assertEqual(s.schedules()[0]["id"], other["id"])
        with s.db:
            s.db.execute("UPDATE heartbeats SET due=0")
        delivery.timers(s)
        delivery.timers(s)
        self.assertEqual(len(s.history("Lead")), 1)
        s.action(dict(action="cancel", timer_id=other["id"]))
        self.assertEqual(s.history("Lead")[0]["state"], "cancelled")
        self.assertFalse(s.schedules())

    def test_retire_failed_native_turn(self):
        s = self.space()
        a = s.sessions.create("MasterPlus")
        with s.db:
            s.db.execute("UPDATE agents SET thread='test' WHERE name='MasterPlus'")
            s.index_native("test", "last")
        s.peer("test", dict(action="retire"))
        delivery.handle_event(s, dict(method="turn/completed", params=dict(turn=dict(id="last", status="failed"))))
        self.assertIsNone(s.by_sid(a["sid"])["closed_at"])
