"""Isolated tests for the team snapshot and Textual keyboard navigation."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kokoro.core.space import Space


class TeamLab(unittest.TestCase):
    def setUp(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(os.environ, KOKORO_SPACES=str(work / "spaces"), KOKORO_NATIVE_HOME=str(work))
        )
        self.s = Space(work)
        self.addCleanup(self.s.close)
        self.root = self.s.sessions.create("负责人")["sid"]
        self.middle = self.s.sessions.create("编写", owner_sid=self.root)["sid"]
        self.leaf = self.s.sessions.create("校验", owner_sid=self.middle)["sid"]
        self.outside = self.s.sessions.create("分叉")["sid"]
        self.s.db.execute("UPDATE agents SET parent_sid=? WHERE sid=?", (self.root, self.outside))

    def send(self, key, reply=None, state="completed", auto=False):
        sender, target = ("校验", "编写") if reply else ("编写", "校验")
        with self.s.db:
            self.s.enqueue(key, target, sender, "检查同一份文档", None, 2, reply, auto)
            self.s.db.execute(
                "UPDATE messages SET state=?, ts=123, output=? WHERE id=?", (state, "结果" + key, key)
            )

    def snapshot(self, selected=None):
        return self.s.action(dict(action="team", sid=self.root, selected=selected, detail=bool(selected)))

    def test_window(self):
        self.send("old")
        self.send("active", state="running", auto=True)
        self.send("waiting", auto=True)
        self.send("back", "waiting", "queued")
        self.send("first", auto=True)
        for i in range(50):
            self.send(str(i))
        self.send("late", "first")
        for sender, timer in [("user", None), ("编写", "timer"), ("分叉", None)]:
            self.s.enqueue("other-" + sender, "校验", sender, "无关", timer, 1)
        rows = self.snapshot()
        self.assertEqual({a["sid"] for a in rows["members"]}, {self.root, self.middle, self.leaf})
        self.assertEqual([m["id"] for m in rows["messages"]][40:], ["first", "back", "waiting", "active"])
        self.assertNotIn("detail", rows)
        self.assertEqual(self.snapshot("old")["detail"]["output"], "结果old")
        self.assertNotIn("detail", self.snapshot("other-分叉"))
        self.assertEqual(self.snapshot("active")["detail"]["output"], "")

    def test_identity(self):
        self.send("one", auto=True)
        self.send("two", auto=True)
        self.send("answer", "one")
        self.s.sessions.rename(self.middle, "新名字")
        self.s.sessions.create("编写", owner_sid=self.root)
        rows = self.snapshot()["messages"]
        self.assertEqual(rows[0]["reply_to"], "one")
        self.assertEqual(rows[1]["sender_sid"], self.middle)
        self.s.action(dict(action="release", sid=self.middle, name="新名字"))
        self.assertEqual(self.snapshot("one")["messages"], [])
        self.s.action(dict(action="close", sid=self.root))
        self.assertEqual(self.snapshot()["members"], [])

    def run_ui(self, test, *, legacy=False):
        import asyncio

        from kokoro.tui.dashboard import Dashboard

        app = Dashboard("http://localhost:0", self.s.cwd)
        self.actions = []

        def api(action, **fields):
            self.actions.append(action)
            result = self.s.action(dict(action=action, **fields))
            if legacy:
                result.pop("supports_team", None)
            return result

        app.api = api

        async def run():
            async with app.run_test(size=(80, 24)) as pilot:

                async def press(*keys):
                    await pilot.press(*keys)
                    await app.workers.wait_for_complete()
                    await pilot.pause()

                await press()
                await test(app, press)

        asyncio.run(run())

    def test_navigation(self):
        from kokoro.tui.team import Team

        self.send("one", auto=True)
        self.send("two", auto=True)
        self.send("answer", "one", "queued")

        async def check(app, press):
            await press("right", "left", "left", "left")
            self.assertEqual(app.folded, {self.middle, self.root})
            self.assertEqual(set(self.actions), {"list"})
            await press("w")
            team = app.screen
            self.assertIsInstance(team, Team)
            self.assertEqual(team.selected, "answer")
            await press("left", "enter")
            self.assertEqual(team.detail_id, "one")
            self.assertIn("结果one", str(team.query_one("#team-text").content))
            await press("right")
            self.assertEqual(team.detail_id, "answer")
            self.assertIn("结果answer", str(team.query_one("#team-text").content))
            await press("escape", "down")
            self.assertEqual(team.selected, "two")
            self.send("new")
            team.poll()
            await press()
            self.assertEqual(team.selected, "two")
            await press("tab")
            self.assertEqual(team.rows.option_count, 3)
            await press("tab")
            self.assertEqual(team.selected, "two")
            await press("g")
            self.assertEqual(app.current["sid"], self.leaf)
            self.assertFalse(app.folded)
            await press("escape")
            self.assertEqual(app.folded, {self.middle, self.root})
            self.assertEqual(app.current["sid"], self.root)
            await press("w", "escape")
            self.assertEqual(app.folded, {self.middle, self.root})
            self.assertEqual(app.current["sid"], self.root)

        self.run_ui(check)

    def test_live(self):
        async def check(app, press):
            await press("w")
            team = app.screen
            self.assertTrue(team.query_one("#team-empty").display)
            self.send("a", state="running", auto=True)
            team.poll()
            await press()
            self.assertIn("编写 等 校验", str(team.query_one("#team-summary").content))
            await press("enter")
            for state, expected in [
                ("queued", "排队"),
                ("cancelled", "已取消"),
                ("running", "已接收"),
                (None, "未知"),
            ]:
                if not team.replies["a"]:
                    self.send("r", "a", state)
                else:
                    self.s.db.execute("UPDATE messages SET state=? WHERE id='r'", (state,))
                team.poll()
                await press()
                self.assertIn("回信  " + expected, str(team.query_one("#team-text").content))
                self.assertEqual(team.detail_id, "a")
            self.s.action(dict(action="release", sid=self.middle, name="编写"))
            team.poll()
            await press()
            self.assertIsNone(team.detail_id)
            self.assertTrue(team.query_one("#team-empty").display)
            await press("escape")
            self.assertIs(app.focused, app.rows)

        self.run_ui(check)

    def test_old_server(self):
        async def check(app, press):
            await press("w")
            self.assertIs(app.focused, app.rows)
            self.assertEqual(set(self.actions), {"list"})

        self.run_ui(check, legacy=True)

    def test_receipts(self):
        from kokoro.tui.team import receipt

        self.assertEqual(receipt({}, []), "未知")
        for state in [None, "", "future", "unknown", "failed"]:
            self.assertEqual(
                receipt({"return_result": 1, "state": state}, []), "未知" if state != "failed" else "未回"
            )
            self.assertEqual(receipt({}, [{"state": state}]), "未知")
        self.assertEqual(receipt(dict(return_result=0), []), "无需回传")
        self.assertEqual(receipt(dict(state="completed", return_result=1), []), "未回")
        self.assertEqual(receipt({}, [dict(state="failed", started=True)]), "已接收")
