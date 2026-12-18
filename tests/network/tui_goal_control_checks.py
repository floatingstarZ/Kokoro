"""Keyboard Goal flows against a temporary Space and its HTTP API, without a runner."""

import json
import os
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from textual.containers import VerticalScroll
from textual.widgets import Button, Checkbox, Input, Static

from kokoro.core import decision
from kokoro.core.space import Space
from kokoro.tui.dashboard import Dashboard
from kokoro.tui.goals import GoalDetails, GoalForm
from kokoro.web.server import Handler


class GoalControl(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(
            patch.dict(os.environ, KOKORO_SPACES=str(work / "spaces"), KOKORO_NATIVE_HOME=str(work))
        )
        self.enterContext(patch.object(Space, "connect", side_effect=AssertionError("No model")))
        self.s = Space(work)
        self.addCleanup(self.s.close)
        self.other = self.s.sessions.create("同组")
        self.main = self.s.sessions.create("主会话")
        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        http.space, http.access = self.s, "test"
        http.bridge, http.stats = {"url": "ws://127.0.0.1:0"}, SimpleNamespace(latest={})
        self.addCleanup(http.server_close)
        thread = threading.Thread(target=http.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(http.shutdown)
        self.app = Dashboard(f"http://127.0.0.1:{http.server_port}/#key=test", work)
        self.calls = []
        api = self.app.api

        def record(action, **fields):
            self.calls.append((action, fields))
            return api(action, **fields)

        self.app.api = record
        self.pilot = await self.enterAsyncContext(self.app.run_test(size=(60, 18)))
        await self.press()
        await self.press("down")
        self.assertEqual(self.app.current["sid"], self.main["sid"])

    async def press(self, *keys):
        await self.pilot.press(*keys)
        await self.pilot.pause()
        await self.app.workers.wait_for_complete()
        await self.pilot.pause()

    @property
    def writes(self):
        return [c for c in self.calls if c[0] not in ("list", "state")]

    def text(self, key):
        return str(self.app.screen.query_one("#" + key, Static).content)

    def goal(self, sid):
        return json.loads(self.s.by_sid(sid)["goal"])

    async def open_goal(self):
        row = self.s.action({
            "action": "decision", "sid": self.main["sid"], "name": "复核",
            "goal": {"objective": "整理 [报告]", "focus": "简洁", "count": 1, "patrol": {}},
        })
        self.app.poll()
        await self.press()
        await self.press("down", "g")
        self.assertIsInstance(self.app.screen, GoalDetails)
        self.assertEqual(self.app.screen.sid, row["sid"])
        return row["sid"], self.goal(row["sid"])["patrol"]["sid"]

    async def test_fast_navigation_before_highlight_notification(self):
        self.app.rows.highlighted = 0
        self.app.action_goal()
        await self.press()
        self.assertEqual(self.app.screen.source["sid"], self.other["sid"])
        await self.press("escape")
        self.assertEqual(self.app.current["sid"], self.other["sid"])
        self.assertEqual(self.writes, [])

    async def test_pause_during_refresh(self):
        sid, _ = await self.open_goal()
        release = threading.Event()
        send = self.app.api

        def slow(action, **fields):
            if action == "list":
                release.wait(5)
            return send(action, **fields)

        self.app.api = slow
        self.app.screen.poll()
        try:
            await self.pilot.press("p", "p")
        finally:
            release.set()
        await self.press()
        self.assertTrue(self.goal(sid)["paused"])
        self.assertEqual(self.writes, [("goal-pause", {"sid": sid})])

    async def test_create_control_and_watch_by_sid(self):
        self.assertIn("Goal", self.text("keys"))
        await self.press("g", *"g/vwqprct", "enter", *"证据", "enter", "2", "enter", *"交付")
        self.assertIsInstance(self.app.screen, GoalForm)
        self.s.sessions.rename(self.main["sid"], "改名")
        self.s.sessions.create("主会话")
        await self.press("tab", "tab", "tab", "tab", "enter")
        lead = self.app.current
        sid = lead["sid"]
        self.assertEqual((lead["name"], lead["decision_sid"]), ("交付", self.main["sid"]))
        action, payload = self.writes[0]
        self.assertEqual((action, payload["sid"]), ("decision", self.main["sid"]))
        self.assertEqual(self.s.history("交付")[0]["id"], payload["request_id"])
        goal = self.goal(sid)
        self.assertEqual((goal["objective"], goal["focus"], goal["count"]), ("g/vwqprct", "证据", 2))
        watch = goal["patrol"]
        self.assertEqual((watch["minutes"], watch["search"]), (30, True))
        wid = watch["sid"]
        self.assertEqual(self.s.by_sid(wid)["patrol_sid"], sid)
        self.assertAlmostEqual(self.s.by_sid(wid)["patrol_due"], time.time() + 1800, delta=5)
        await self.press("g")
        self.assertIn("改名", self.text("goal-info"))
        self.assertIn("每 30 分钟", self.text("goal-patrol"))
        self.assertIn("下次", self.text("goal-patrol"))
        await self.press("c", "c")
        self.assertIn("排队中", self.text("goal-patrol"))
        check, = self.s.history(self.s.by_sid(wid)["name"])
        self.assertEqual((check["target_sid"], check["timer_id"]), (wid, "patrol:" + wid))
        await self.press("p", "p", "c")
        self.assertTrue(self.goal(sid)["paused"])
        self.assertIsNone(self.s.by_sid(wid)["patrol_due"])
        self.assertEqual(self.s.one("SELECT state FROM messages WHERE id=?", check["id"])[0], "cancelled")
        self.assertIn("已暂停", self.text("goal-progress"))
        self.assertNotIn("立即巡检", self.text("goal-keys"))
        await self.press("r", "r")
        self.assertFalse(self.goal(sid)["paused"])
        self.assertAlmostEqual(self.s.by_sid(wid)["patrol_due"], time.time() + 1800, delta=5)
        self.assertEqual(
            self.writes[1:], [(action, {"sid": sid}) for action in ("goal-check", "goal-pause", "goal-resume")]
        )
        await self.press("escape", "down", "g")
        self.assertEqual(self.app.screen.sid, sid)
        self.assertEqual(self.app.current["sid"], wid)
        await self.press("escape")
        self.assertEqual(self.app.current["sid"], wid)

    async def test_keep_invalid_fields_and_correct_only_the_error(self):
        await self.pilot.resize_terminal(40, 16)
        await self.press(
            "g", "space", "tab", "重", "tab", *"101", "tab", *"检查",
            "tab", "tab", "0", "tab", "space", "tab", "enter",
        )
        form = self.app.screen
        objective, focus, count, _name, minutes = form.query(Input)
        self.assertIs(self.app.focused, objective)
        self.assertIn("目标", self.text("goal-note"))
        self.assertEqual([f.value for f in form.query(Input)], [" ", "重", "101", "检查", "0"])
        self.assertFalse(form.query_one("#goal-search", Checkbox).value)
        for field, invalid, valid, label in (
            (objective, "测" * 1001, "核对", "目标"),
            (focus, "重" * 501, "优先终端", "重点"),
            (count, "1.5", "0", "数量"),
            (count, "101", "100", "数量"),
            (minutes, "0", "525601", "巡检"),
            (minutes, "525601", "525600", "巡检"),
        ):
            field.value = invalid
            await self.pilot.pause()
            form.query_one(Button).press()
            await self.press()
            self.assertIs(self.app.focused, field)
            self.assertEqual(field.value, invalid)
            self.assertIn(label, self.text("goal-note"))
            self.assertEqual(self.writes, [])
            field.value = valid
        await self.pilot.resize_terminal(100, 30)
        await self.press("tab", "tab", "enter")
        goal = self.goal(self.app.current["sid"])
        self.assertEqual((goal["objective"], goal["focus"], goal["count"]), ("核对", "优先终端", 100))
        self.assertEqual((goal["patrol"]["minutes"], goal["patrol"]["search"]), (525600, False))

    async def test_no_patrol_and_automatic_name(self):
        await self.press("g", "测", "tab", "tab", "tab", "tab", "space")
        self.assertFalse(self.app.screen.query_one("#goal-interval").display)
        await self.press("tab", "enter")
        goal = self.goal(self.app.current["sid"])
        self.assertNotIn("patrol", goal)
        self.assertEqual((goal["focus"], goal["count"]), ("", 1))
        self.assertEqual(len(self.s.agents()), 3)
        self.assertEqual(self.s.history("主会话")[0]["id"], self.app.current["naming_id"])
        await self.press("g", "c")
        self.assertIn("未启用", self.text("goal-patrol"))
        self.assertEqual(len(self.writes), 1)

    async def test_rejected_name_keeps_draft(self):
        await self.press(
            "g", *"目标", "tab", "重", "tab", "3", "tab", *"同组",
            "tab", "tab", *"15", "tab", "tab", "enter",
        )
        self.assertIn("名称已占用", self.text("goal-note"))
        self.assertEqual(self.app.focused.id, "goal-name")
        self.assertEqual([f.value for f in self.app.screen.query(Input)], ["目标", "重", "3", "同组", "15"])
        await self.press(*"新名", "tab", "tab", "tab", "tab", "enter")
        self.assertEqual(self.app.current["name"], "新名")
        self.assertEqual(self.goal(self.app.current["sid"])["patrol"]["minutes"], 15)

    async def test_same_payload_recovers_lost_receipt_once(self):
        await self.pilot.resize_terminal(40, 16)
        gate = threading.Event()
        send = self.app.api

        def drop_first(action, **fields):
            if action == "decision" and not self.writes:
                gate.wait(5)
                send(action, **fields)
                raise OSError("回执丢失" + "网络异常" * 35)
            return send(action, **fields)

        self.app.api = drop_first
        await self.press("g", *"测试g中文p输入r巡检c", "tab", *"重点gprc", "shift+tab", "shift+tab")
        self.assertEqual(self.writes, [])
        try:
            await self.pilot.press("enter", "enter", "escape")
            self.assertTrue(self.app.screen.sending)
        finally:
            gate.set()
        await self.press()
        self.assertIn("原样重试", self.text("goal-note"))
        self.assertIn("回执丢失", self.text("goal-note"))
        self.assertIsInstance(self.app.focused, Button)
        self.assertEqual(len(self.writes), 1)
        first = next(a for a in self.s.agents() if a["goal"])
        self.assertLess(self.app.focused.region.bottom, self.app.size.height)
        await self.press("shift+tab", "end")
        self.assertIs(self.app.focused, self.app.screen.query_one("#goal-note").parent)
        self.assertGreater(self.app.focused.scroll_y, 0)
        await self.press("tab", "enter")
        self.assertEqual(self.writes, [self.writes[0]] * 2)
        self.assertEqual(self.app.current["sid"], first["sid"])
        self.assertEqual(len([a for a in self.s.agents() if a["goal"]]), 1)
        self.assertEqual(len([a for a in self.s.agents() if a["patrol_sid"]]), 1)
        self.assertEqual(len(self.s.history("主会话")), 1)
        goal = self.goal(first["sid"])
        self.assertEqual((goal["objective"], goal["focus"]), ("测试g中文p输入r巡检c", "重点gprc"))

    async def test_edited_retry_never_claims_previous_goal(self):
        send = self.app.api
        created = []

        def drop_until_disabled(action, **fields):
            result = send(action, **fields)
            if action == "decision":
                created.append(result["sid"])
                if "patrol" in fields["goal"]:
                    raise OSError("回执丢失")
            return result

        self.app.api = drop_until_disabled
        await self.press("g", "原")
        form = self.app.screen
        for key, value in (
            ("objective", "原"), ("objective", "改"), ("focus", "重"), ("count", "2"),
            ("minutes", "15"), ("search", False), ("watch", False),
        ):
            form.query_one("#goal-" + key).value = value
            form.query_one(Button).press()
            await self.press()
        self.assertEqual(len(set(created)), 7)
        self.assertEqual(len({f["request_id"] for _, f in self.writes}), 7)
        self.assertEqual(self.app.current["sid"], created[-1])
        for sid, (_, fields) in zip(created, self.writes, strict=True):
            saved = self.goal(sid)
            saved.pop("accepted")
            saved.pop("paused")
            if "patrol" in saved:
                saved["patrol"].pop("sid")
            self.assertEqual(saved, fields["goal"])

    async def test_refresh_acceptance_and_completion(self):
        sid, wid = await self.open_goal()
        self.assertIn("[报告]", self.text("goal-info"))
        self.app.screen.poll()
        await self.press()
        self.assertEqual([c for c in self.calls if c[0] == "state"], [("state", {"sid": sid})])
        self.s.sessions.create("验收员", owner_sid=sid)
        with self.s.db:
            self.s.enqueue("task", "验收员", "复核", "检查", None, 1, auto=True)
            self.s.db.execute("UPDATE messages SET state='completed' WHERE id='task'")
        decision.accept(
            self.s, self.s.by_sid(sid), {"sid": sid, "sender": "验收员", "reply_to": "task"},
            {"title": "[编号]", "evidence": "验收记录" * 100},
        )
        self.app.screen.poll()
        await self.press()
        self.assertIn("已达成", self.text("goal-progress"))
        self.assertIn("1/1", self.text("goal-progress"))
        self.assertIn("[编号]", self.text("goal-evidence"))
        self.assertIsNone(self.s.by_sid(wid)["patrol_due"])
        await self.press("p", "r", "c", "end")
        self.assertGreater(self.app.screen.query_one(VerticalScroll).scroll_y, 0)
        self.assertEqual(self.writes, [])

    async def test_incomplete_goal_cannot_look_done_or_issue_commands(self):
        sid, _ = await self.open_goal()
        goal = self.goal(sid)
        for items in [[{}], []]:
            with self.s.db:
                self.s.db.execute("UPDATE agents SET goal=? WHERE sid=?",
                                  (json.dumps(dict(goal, accepted=items)), sid))
            self.app.screen.poll()
            await self.press()
            if items:
                self.assertIn("待核实", self.text("goal-progress"))
                self.assertFalse(self.app.screen.actions)
                self.assertFalse(self.text("goal-evidence"))
            else:
                self.assertIn("0/1", self.text("goal-progress"))
                self.assertIn("goal-pause", self.app.screen.actions)

    async def test_closed_removed_and_replaced(self):
        sid, wid = await self.open_goal()
        name = self.s.by_sid(wid)["name"]
        self.s.action({"action": "close", "sid": wid})
        self.app.screen.poll()
        await self.press()
        self.assertIn("已关闭", self.text("goal-patrol"))
        await self.press("c")
        self.s.action({"action": "delete", "sid": wid, "name": name})
        self.s.sessions.create(name)
        self.app.screen.poll()
        await self.press()
        self.assertIn("已移除", self.text("goal-patrol"))
        await self.press("c")
        self.s.action({"action": "close", "sid": sid})
        self.app.screen.poll()
        await self.press()
        self.assertIn("已关闭", self.text("goal-progress"))
        await self.press("p", "r", "c")
        self.assertEqual(self.writes, [])

    async def test_missing_and_mismatched_patrol_cannot_control_another_goal(self):
        sid, wid = await self.open_goal()
        await self.press("escape", "down", "g")
        self.assertEqual(self.app.current["sid"], wid)
        self.assertIn("立即巡检", self.text("goal-keys"))
        with self.s.db:
            self.s.db.execute("UPDATE agents SET patrol_sid=NULL WHERE sid=?", (wid,))
        self.app.screen.poll()
        await self.press()
        self.assertIn("巡检关系已变化", self.text("goal-status"))
        await self.press("p", "r", "c")
        self.assertEqual(self.writes, [])
        self.assertFalse(self.goal(sid)["paused"])

    async def test_stale_check_and_lost_pause_response(self):
        sid, wid = await self.open_goal()
        self.s.action({"action": "goal-check", "sid": sid})
        await self.press("c")
        self.assertIn("正忙", self.text("goal-status"))
        self.assertEqual(len(self.s.history(self.s.by_sid(wid)["name"])), 1)
        self.app.screen.poll()
        await self.press()
        self.assertNotIn("立即巡检", self.text("goal-keys"))
        send = self.app.api

        def drop(action, **fields):
            result = send(action, **fields)
            if action == "goal-pause":
                raise OSError("断连")
            return result

        self.app.api = drop
        await self.press("p")
        self.assertIn("待核对", self.text("goal-status"))
        self.assertTrue(self.goal(sid)["paused"])
        self.app.screen.poll()
        await self.press()
        self.assertIn("已暂停", self.text("goal-progress"))
        self.assertEqual(self.writes, [("goal-check", {"sid": sid}), ("goal-pause", {"sid": sid})])

    async def test_search_dialog_and_timers_keep_g(self):
        await self.press("/", "g")
        self.assertEqual(self.app.search.value, "g")
        await self.press("escape", "n", "g")
        self.assertEqual(self.app.focused.value, "g")
        await self.press("escape", "t", "tab", "tab", "g")
        self.assertEqual(self.app.focused.value, "g")
        await self.press("escape", "tab", "g")
        self.assertEqual(self.app.page, "timers")
        self.assertNotIsInstance(self.app.screen, GoalForm)
        self.assertEqual(self.writes, [])

    async def test_legacy_capabilities(self):
        self.app.data["supports_decisions"] = False
        self.app.draw()
        await self.press("g")
        self.assertNotIn("Goal", self.text("keys"))
        self.app.data.update(supports_decisions=True, supports_patrol=False)
        self.app.draw()
        await self.press("g")
        self.assertFalse(list(self.app.screen.query(Checkbox)))
        self.assertIn("不支持巡检", self.text("goal-note"))
        await self.press("测", "tab", "tab", "tab", "tab", "enter")
        self.assertNotIn("patrol", self.goal(self.app.current["sid"]))


if __name__ == "__main__":
    unittest.main()
